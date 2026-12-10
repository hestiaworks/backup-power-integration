"""What the Backup power page asks for.

`subscribe` pushes the coordinator's data on every update; the rest are one-off
reads and writes. History numbers come from the module's own records; energy
and the battery curve are read from the recorder, in its executor.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_custom_components
from homeassistant.util import dt as dt_util

from .const import DOMAIN, VERSION
from . import energy
from .asking import panel_devices
from .coordinator import TestRefused
from .energy import series as _series
from .services import LINKABLE
from .view import _win, iso

MAX_POINTS = 1500
GROUPS = ("day", "week", "month")

# role -> (domains, device classes; None = any). Only domain and device class are matched.
CANDIDATES: dict[str, tuple[tuple[str, ...], tuple[str, ...] | None]] = {
    "grid_entity": (("switch", "binary_sensor"), None),
    "grid_voltage_entity": (("sensor",), ("voltage",)),
    "reference_entity": (("switch", "binary_sensor", "sensor"), None),
    "ac_entity": (("switch",), None),
    "level_entity": (("sensor",), ("battery",)),
    "charger_entity": (("switch",), None),
    "battery_temp_entity": (("sensor",), ("temperature",)),
    "inverter_temp_entity": (("sensor",), ("temperature",)),
    "health_entity": (("sensor",), None),
    "cycles_entity": (("sensor",), None),
    "power_in_entity": (("sensor",), ("power",)),
    "power_out_entity": (("sensor",), ("power",)),
    "time_to_full_entity": (("sensor",), ("duration",)),
    "time_left_entity": (("sensor",), ("duration",)),
    "max_charge_entity": (("number", "sensor"), None),
    "min_discharge_entity": (("number", "sensor"), None),
    "ac_timeout_entity": (("select", "number", "sensor"), None),
    "connection_entity": (("binary_sensor", "sensor"), None),
    "reconnect_entity": (("button",), None),
}


def _runtime(hass: HomeAssistant):
    from . import runtime_of

    runtime = runtime_of(hass)
    if runtime is None:
        raise ValueError("Backup power is not set up")
    return runtime


# ---- subscribe ---------------------------------------------------------------------------------


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass, connection, msg) -> None:
    coordinator = _runtime(hass).coordinator

    @callback
    def push() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], coordinator.data))

    unsub = coordinator.async_add_listener(push)

    @callback
    def closed() -> None:
        """The entry unloads: end the subscription with an error, so the page subscribes again."""
        if connection.subscriptions.pop(msg["id"], None) is not None:
            connection.send_message(websocket_api.error_message(msg["id"], "closed", "Backup power was unloaded"))

    unsub_stop = coordinator.async_on_stop(closed)

    @callback
    def stop() -> None:
        unsub()
        unsub_stop()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    push()


# ---- history -----------------------------------------------------------------------------------


def _when(value: str, end: bool) -> datetime:
    """A moment, or a local day (a date alone: the day's start, or for `end` the day's end)."""
    if "T" not in value and " " not in value:
        day = dt_util.parse_date(value)
        if day is None:
            raise ValueError(value)
        start = dt_util.start_of_local_day(day)
        return start + timedelta(days=1) if end else start
    moment = dt_util.parse_datetime(value)
    if moment is None:
        raise ValueError(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=dt_util.get_default_time_zone())


def _kind(rec: dict) -> str:
    if rec.get("no_cut"):
        return "removed" if rec.get("removed") else "no_cut"
    return "planned" if rec.get("planned") else "unplanned"


def _outage(rec: dict) -> dict:
    used = None
    if rec.get("level_at_start") is not None and rec.get("level_at_end") is not None:
        used = round(rec["level_at_start"] - rec["level_at_end"], 1)
    return {
        "kind": _kind(rec), "started": iso(rec["started"]), "ended": iso(rec["ended"]),
        "minutes_out": rec.get("minutes_out", 0), "planned": bool(rec.get("planned")),
        "ac_kept_on": bool(rec.get("ac_kept_on")), "answered_by": rec.get("answered_by"),
        "decision": rec.get("decision"), "approximate": bool(rec.get("approximate")),
        "level_at_start": rec.get("level_at_start"), "level_at_end": rec.get("level_at_end"),
        "battery_used": used, "planned_start": iso(rec.get("planned_start")),
        "not_asked": bool(rec.get("not_asked")), "closed_at": iso(rec.get("closed_at")),
    }


def _bucket_start(day: datetime, group: str) -> datetime:
    """The local midnight that opens the bucket holding `day`."""
    local = dt_util.as_local(day)
    d = local.date()
    if group == "week":
        d -= timedelta(days=d.weekday())
    elif group == "month":
        d = d.replace(day=1)
    return dt_util.start_of_local_day(d)


def _next_bucket(start: datetime, group: str) -> datetime:
    d = dt_util.as_local(start).date()
    if group == "day":
        d += timedelta(days=1)
    elif group == "week":
        d += timedelta(days=7)
    else:
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return dt_util.start_of_local_day(d)


def bars(records: list[dict], start: datetime, end: datetime, group: str) -> list[dict]:
    """Minutes without power per bucket, split planned/unplanned, in local time.

    An outage over a midnight (or a week or month end) is split at it."""
    buckets: dict[datetime, dict] = {}
    cursor = _bucket_start(start, group)
    while cursor < end:
        buckets[cursor] = {"start": iso(cursor), "planned_min": 0, "unplanned_min": 0, "no_cut": 0}
        cursor = _next_bucket(cursor, group)
    for rec in records:
        if rec.get("no_cut"):
            b = buckets.get(_bucket_start(rec["started"], group))
            if b is not None:
                b["no_cut"] += 1
            continue
        key = "planned_min" if rec.get("planned") else "unplanned_min"
        at, stop = dt_util.as_local(rec["started"]), dt_util.as_local(rec["ended"])
        while at < stop:
            opens = _bucket_start(at, group)
            closes = _next_bucket(opens, group)
            part = min(stop, closes)
            b = buckets.get(opens)
            if b is not None:
                b[key] += (part - at).total_seconds() / 60
            at = part
    out = list(buckets.values())
    for b in out:
        b["planned_min"], b["unplanned_min"] = round(b["planned_min"]), round(b["unplanned_min"])
    return out


def downsample(points: list[tuple[float, float]], limit: int = MAX_POINTS) -> list[tuple[float, float]]:
    """At most `limit` points: the last value in each equal slice of time."""
    if len(points) <= limit:
        return points
    first, last = points[0][0], points[-1][0]
    width = (last - first) / limit or 1
    out: dict[int, tuple[float, float]] = {}
    for t, v in points:
        out[min(limit - 1, int((t - first) / width))] = (t, v)
    return [out[i] for i in sorted(out)]


async def _history(hass: HomeAssistant, runtime, start: datetime, end: datetime, group: str) -> dict[str, Any]:
    c, s = runtime.coordinator, runtime.coordinator.settings
    now = dt_util.utcnow()
    records = c.history.outages(start, end)
    real = [r for r in records if not r.get("no_cut") and r.get("minutes_out", 0) > 0]
    cut = [r for r in records if r.get("no_cut")]

    # --- tiles
    longest = max(real, key=lambda r: r["minutes_out"], default=None)
    total = sum(r["minutes_out"] for r in real)
    days = max(1, math.ceil((min(end, now) - start).total_seconds() / 86400))
    answered = real + [r for r in cut if r.get("decision")]
    kept = sum(1 for r in answered if r.get("ac_kept_on"))
    gone = [r for r in answered if not r.get("ac_kept_on")]
    by_you = sum(1 for r in gone if r.get("answered_by"))
    not_asked = sum(1 for r in gone if r.get("not_asked"))
    no_answer = sum(1 for r in gone if not r.get("answered_by") and r.get("decision") and not r.get("not_asked"))
    offsets = [(r["started"] - r["planned_start"]).total_seconds() / 60
               for r in real if r.get("planned_start") is not None]

    from_battery = None
    if s.get("power_out_entity") and real:
        # one recorder read per outage, never the whole period
        total_kwh = await energy.kwh(hass, s["power_out_entity"], [(r["started"], r["ended"]) for r in real])
        from_battery = None if total_kwh is None else round(total_kwh, 2)

    charged = None
    if s.get("charger_entity"):
        spans = c.history.charges(start, end)
        known = [x["kwh"] for x in spans if x.get("kwh") is not None]
        if s.get("power_in_entity"):
            for x in spans:
                if x.get("kwh") is None:
                    extra = await energy.kwh(hass, s["power_in_entity"], [(x["started"], x["ended"])])
                    if extra is not None:
                        known.append(extra)
        charged = {"kwh": round(sum(known), 2) if known else None, "count": len(spans)}
        for reason in ("after_outage", "top_up", "level"):
            charged[reason] = sum(1 for x in spans if x["reason"] == reason)

    kpis = {
        "outages": {"count": len(real), "planned": sum(1 for r in real if r.get("planned")),
                    "unplanned": sum(1 for r in real if not r.get("planned"))},
        "total_minutes": total, "per_day_min": round(total / days) if real else None,
        "no_cut": {"count": len(cut), "dates": [iso(r["started"]) for r in sorted(cut, key=lambda r: r["started"])]},
        "longest": None if longest is None else {
            "minutes": longest["minutes_out"], "started": iso(longest["started"]), "ended": iso(longest["ended"])},
        "ac_kept_on": None if not answered else {
            "kept": kept, "total": len(answered), "off_no_answer": no_answer, "off_by_you": by_you,
            "not_asked": not_asked, "already_off": len(gone) - by_you - no_answer - not_asked},
        "from_battery_kwh": from_battery,
        "charged": charged,
        "planned_vs_real_start_min": round(sum(offsets) / len(offsets), 1) if offsets else None,
    }

    # --- battery
    level = None
    if s.get("level_entity"):
        series = await _series(hass, s["level_entity"], start, min(end, now))
        level = [[t, v] for t, v in await hass.async_add_executor_job(downsample, series)]
    return {
        "range": [iso(start), iso(end)], "group": group,
        "outages": [_outage(r) for r in sorted(records, key=lambda r: r["started"], reverse=True)],
        "bars": bars(records, start, end, group),
        "kpis": kpis,
        "log": [{**e, "at": iso(e["at"])} for e in c.history.log(start, end)],
        "battery": {"level": level, "grid_off": [
            {"start": iso(r["started"]), "end": iso(r["ended"]), "planned": bool(r.get("planned")),
             "ac_kept_on": bool(r.get("ac_kept_on"))} for r in sorted(real, key=lambda r: r["started"])]},
    }


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/history", vol.Required("start"): str, vol.Required("end"): str,
    vol.Optional("group", default="day"): vol.In(GROUPS),
})
@websocket_api.async_response
async def ws_history(hass, connection, msg) -> None:
    try:
        start, end = _when(msg["start"], False), _when(msg["end"], True)
    except ValueError:
        connection.send_error(msg["id"], "invalid_format", "start and end are ISO dates or times")
        return
    if end <= start:
        connection.send_error(msg["id"], "invalid_format", "The period must end after it starts")
        return
    connection.send_result(msg["id"], await _history(hass, _runtime(hass), start, end, msg["group"]))


# ---- settings ----------------------------------------------------------------------------------


def _candidates(hass: HomeAssistant) -> dict[str, list[dict]]:
    states = hass.states.async_all()
    out: dict[str, list[dict]] = {}
    for role, (domains, classes) in CANDIDATES.items():
        rows = [
            {"entity_id": st.entity_id, "name": st.attributes.get("friendly_name") or st.entity_id}
            for st in states
            if st.domain in domains and (classes is None or st.attributes.get("device_class") in classes)
        ]
        out[role] = sorted(rows, key=lambda r: (r["name"].casefold(), r["entity_id"]))
    return out


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/get"})
@callback
def ws_settings_get(hass, connection, msg) -> None:
    connection.send_result(msg["id"], {"settings": dict(_runtime(hass).coordinator.settings),
                                       "candidates": _candidates(hass)})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/save", vol.Required("settings"): dict})
@websocket_api.async_response
async def ws_settings_save(hass, connection, msg) -> None:
    errors = await _runtime(hass).coordinator.save_settings(msg["settings"])
    if errors:
        # The field rides in the code, so the page can mark it; the message stays plain.
        field = next(iter(errors))
        connection.send_error(msg["id"], errors[field], f"Check {', '.join(errors)}")
        return
    connection.send_result(msg["id"], {"ok": True})


# ---- schedule and questions --------------------------------------------------------------------


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/find_queue",
    vol.Required("city"): str, vol.Required("street"): str, vol.Required("house"): str,
})
@websocket_api.async_response
async def ws_find_queue(hass, connection, msg) -> None:
    result = await _runtime(hass).coordinator.find_queue(
        {"city": msg["city"], "street": msg["street"], "house": msg["house"]})
    day = dt_util.start_of_local_day()  # today in HA's time zone (a UTC datetime would give its UTC date)
    tomorrow, after = day + timedelta(days=1), day + timedelta(days=2)
    connection.send_result(msg["id"], {
        "ok": result.ok, "error": result.error, "updated_at": iso(result.updated_at),
        "rows": [{"street": r.street, "houses": r.houses, "queue": r.queue, "day": r.day.isoformat(),
                  "windows": [{"start": a.strftime("%H:%M"), "end": "24:00" if b is None else b.strftime("%H:%M")}
                              for a, b in r.windows]} for r in result.matched],
        "queues": sorted({r.queue for r in result.matched}),
        "today": [_win(w) for w in result.windows if w.start < tomorrow and w.end > day],
        "tomorrow": [_win(w) for w in result.windows if w.start < after and w.end > tomorrow],
    })


@websocket_api.require_admin
@websocket_api.websocket_command({
    # question_id None: Keep AC on while an unasked turn-off is being retried
    vol.Required("type"): f"{DOMAIN}/answer", vol.Required("question_id"): vol.Any(str, None),
    vol.Required("answer"): vol.In(["keep", "off"]),
})
@websocket_api.async_response
async def ws_answer(hass, connection, msg) -> None:
    by = connection.user.name or "the page"
    if not await _runtime(hass).coordinator.answer(msg["question_id"], msg["answer"], by):
        connection.send_error(msg["id"], "no_question", "That question is already closed")
        return
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/check_schedule"})
@websocket_api.async_response
async def ws_check_schedule(hass, connection, msg) -> None:
    result = await _runtime(hass).coordinator.check_schedule()
    if result is None:
        connection.send_result(msg["id"], {"ok": False, "error": "Enter the address first", "rows_found": None})
        return
    connection.send_result(msg["id"], {"ok": result.ok, "error": result.error, "rows_found": result.rows_found})


# ---- links -------------------------------------------------------------------------------------


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/links"})
@websocket_api.async_response
async def ws_links(hass, connection, msg) -> None:
    """The Linked modules section: the installed modules and whether each is linked (linked · none)."""
    runtime = _runtime(hass)
    links = runtime.store.extra.get("links") or {}
    installed = await async_get_custom_components(hass)
    modules = []
    for domain in LINKABLE:
        integration = installed.get(domain)
        if integration is None and domain not in links and not hass.config_entries.async_entries(domain):
            continue
        version = str(integration.version) if integration is not None and integration.version else None
        row = {"domain": domain, "state": "linked" if domain in links else "none", "version": version,
               "needs": None, "newer": None, "facts": {"at": None}}
        if domain == "nspanel_companion":
            # The page's "used for questions · <version> · <n> panels": each panel is a device of its own.
            panels = panel_devices(hass)
            row["panels"] = len(panels)
            row["panel_devices"] = [{"id": d.id, "name": d.name_by_user or d.name or d.id} for d in panels]
        modules.append(row)
    connection.send_result(msg["id"], {"self": DOMAIN, "version": VERSION, "modules": modules})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/link", vol.Required("domain"): str})
@websocket_api.async_response
async def ws_link(hass, connection, msg) -> None:
    runtime, domain = _runtime(hass), msg["domain"]
    if domain not in LINKABLE:
        connection.send_error(msg["id"], "unknown_module", f"Backup power does not link to {domain}")
        return
    if not hass.services.has_service(domain, "link"):
        connection.send_error(msg["id"], "cant_link", "This module can’t be linked yet")
        return
    try:
        answer = await hass.services.async_call(
            domain, "link", {"domain": DOMAIN, "entry_id": runtime.entry.entry_id, "version": VERSION},
            blocking=True, return_response=True)
    except Exception as err:  # noqa: BLE001 - the other module's own words
        connection.send_error(msg["id"], "refused", str(err))
        return
    if not isinstance(answer, dict) or not answer.get("entry_id") or not answer.get("version"):
        connection.send_error(msg["id"], "refused", f"{domain} did not answer the link properly")
        return
    runtime.store.extra.setdefault("links", {})[domain] = {"entry_id": answer["entry_id"], "version": answer["version"]}
    await runtime.store.async_save()
    connection.send_result(msg["id"], {"linked": domain})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/unlink", vol.Required("domain"): str})
@websocket_api.async_response
async def ws_unlink(hass, connection, msg) -> None:
    runtime, domain = _runtime(hass), msg["domain"]
    if domain not in LINKABLE:
        connection.send_error(msg["id"], "unknown_module", f"Backup power does not link to {domain}")
        return
    if hass.services.has_service(domain, "unlink"):
        try:
            await hass.services.async_call(domain, "unlink", {"domain": DOMAIN}, blocking=True, return_response=True)
        except Exception as err:  # noqa: BLE001
            # Forgetting the link here while the other module keeps it would leave the two disagreeing.
            connection.send_error(msg["id"], "refused", f"{domain} did not unlink: {err}")
            return
    if runtime.store.extra.setdefault("links", {}).pop(domain, None) is not None:
        await runtime.store.async_save()
    connection.send_result(msg["id"], {"unlinked": domain})


# ---- test question -----------------------------------------------------------------------------


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/test_question"})
@websocket_api.async_response
async def ws_test_question(hass, connection, msg) -> None:
    """Send a test question to the saved targets; nothing is switched by its answer."""
    try:
        test = await _runtime(hass).coordinator.send_test()
    except TestRefused as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    connection.send_result(msg["id"], {"ok": True, "test": test})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/test_question/cancel"})
@websocket_api.async_response
async def ws_test_question_cancel(hass, connection, msg) -> None:
    if not await _runtime(hass).coordinator.cancel_test():
        connection.send_error(msg["id"], "no_test", "No test question is waiting.")
        return
    connection.send_result(msg["id"], {"ok": True})


COMMANDS = (ws_subscribe, ws_history, ws_settings_get, ws_settings_save, ws_find_queue, ws_answer,
            ws_check_schedule, ws_links, ws_link, ws_unlink, ws_test_question, ws_test_question_cancel)


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in COMMANDS:
        websocket_api.async_register_command(hass, command)
