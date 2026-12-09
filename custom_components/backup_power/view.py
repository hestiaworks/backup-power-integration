"""What the coordinator reads from the house, and the `data` it hands out.

`build_data(coordinator, now)` returns (JSON-friendly; datetimes are local ISO strings):
  configured               grid, AC and level entities are all picked
  state, state_since       the flow's state and since when
  question                 open question {id, kind, title, message, asked_at, deadline, default} or None
  grid                     {state, since, undetectable, outage, outage_since}
  note                     the open outage note as stored, or None
  battery                  {level, ac_on, runtime_min, power_in, power_out, battery_temp,
                            inverter_temp, health, cycles, time_to_full, time_left,
                            max_charge, min_discharge, ac_timeout, connection,
                            reachable, unreachable_since, last_seen, off_retrying,
                            off_retry_question_id, off_retry_reason (outage, no_cut,
                            after_restore)}
  charging                 {entity, outlet_on, commanding, last_commanded, override, prev_level}
  next_window              {start, end, queues} or None
  windows_today, windows_tomorrow   lists of {start, end, queues}
  schedule                 {use, ok, fetched_at, updated_at, error, stale, stale_since,
                            last_good_at, rows_found, queues}
  problems                 [{key, severity, title, detail, since}]
  counts                   {outages_today, outages_this_month, hours_off_this_month}: real
                            outages only (planned cuts that did not come are left out)
  log                      today's last entries [{at, kind, text, why?}]; kind is the
                            canvas "source" (Schedule, Grid, You, No answer, Event, Charging, Battery)
  diagnostics              {ha_off_gap_min, lines, started_at, booted, clean_stop, last_seen}
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .flow import CloseQuestion, Question
from .problems import AC_IDLE_BELOW_W, ProblemContext, evaluate, readings_old
from .volyn import Window

if TYPE_CHECKING:
    from .coordinator import BackupPowerCoordinator

LOG_TAIL = 400  # today's whole log, as a rule: Now folds and trims it
REQUIRED = ("grid_entity", "ac_entity", "level_entity")
CANCELLED_TEXT = "Question closed — no longer needed"
_DOWN = {"unavailable", "unknown", "", "off", "disconnected", "offline", "false"}
_DETAIL_KEYS = {
    "power_in": "power_in_entity", "power_out": "power_out_entity",
    "battery_temp": "battery_temp_entity", "inverter_temp": "inverter_temp_entity",
    "health": "health_entity", "cycles": "cycles_entity", "time_to_full": "time_to_full_entity",
    "time_left": "time_left_entity", "max_charge": "max_charge_entity",
    "min_discharge": "min_discharge_entity",
}


# ---- reading entities -------------------------------------------------------------


def to_float(state) -> float | None:
    if state is None:
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None



POWER_IN_FRESH = timedelta(minutes=2)
#: Above this the battery is giving or taking power, so its readings should keep moving.
ACTIVE_W = 10


def fresh(st, now: datetime, within: timedelta) -> float | None:
    """A reading the entity reported within `within` of now; None when older (or none)."""
    if st is None:
        return None
    seen = getattr(st, "last_reported", None) or st.last_updated
    return to_float(st) if now - seen <= within else None


def battery_readings(hass, s: dict) -> tuple[datetime | None, bool]:
    """When the battery's level or watts last moved, and whether it gives or takes power.

    last_changed, not last_reported: the battery's integration rewrites an unchanged value every few
    seconds even while its cloud sends nothing new."""
    sts = [state_of(hass, s, k) for k in ("level_entity", "power_out_entity", "power_in_entity")]
    seen = [st.last_changed for st in sts if st is not None and to_float(st) is not None]
    watts = [watts_of(state_of(hass, s, k)) for k in ("power_out_entity", "power_in_entity")]
    return (max(seen) if seen else None), any(w is not None and w > ACTIVE_W for w in watts)


def watts_of(st) -> float | None:
    """A power sensor's reading in W; kW read as watts."""
    w = to_float(st)
    if w is not None and str(st.attributes.get("unit_of_measurement") or "").lower() == "kw":
        w *= 1000
    return w

def minutes_of(state) -> float | None:
    value = to_float(state)
    if value is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement") or "min").lower()
    return value * {"h": 60, "hr": 60, "s": 1 / 60, "d": 1440}.get(unit, 1)


def state_of(hass: HomeAssistant, s: dict, key: str):
    eid = s.get(key)
    return hass.states.get(eid) if eid else None


def switch_of(hass: HomeAssistant, s: dict, key: str) -> bool | None:
    st = state_of(hass, s, key)
    return None if st is None or st.state not in ("on", "off") else st.state == "on"


def reachable(hass: HomeAssistant, s: dict) -> bool:
    conn = state_of(hass, s, "connection_entity")
    return switch_of(hass, s, "ac_entity") is not None and (
        conn is None or str(conn.state).strip().lower() not in _DOWN
    )


class RuntimeCheck:
    """The battery's own time left, checked against its charge and load.

    EcoFlow's cloud now and then sends a time left far too low: 8 Dec 2026, 46 min at 70 % and 337 W,
    between 285 min at 76 % and 232 min at 60 % at the same load, and "won't last" stood for 40 minutes.
    Each reading under load says how many Wh the battery holds per percent; one that says less than
    half of what the battery has shown (or of the capacity in Settings) is replaced by that figure's
    own estimate. Until two readings agree, and with little load, a reading is taken as it is.
    """

    MIN_LOAD_W = 50.0  # under this, the battery's figure swings into the thousands of minutes anyway
    KEEP = 6

    def __init__(self) -> None:
        self._seen: list[float] = []
        self._last: tuple | None = None

    def _ref(self, cap_wh: float | None) -> float | None:
        if cap_wh:
            return cap_wh / 100
        if len(self._seen) < 2:
            return None
        xs = sorted(self._seen)
        return xs[len(xs) // 2]

    def minutes(self, left: float, level: float | None, out_w: float | None, cap_wh: float | None) -> float:
        if level is None or level <= 0 or out_w is None or out_w < self.MIN_LOAD_W:
            return left
        per_pct = left * out_w / 60 / level
        ref = self._ref(cap_wh)
        if ref is not None and per_pct < ref / 2:
            return level * ref / out_w * 60
        if (left, level, out_w) != self._last and (ref is None or per_pct <= ref * 2):
            self._seen = (self._seen + [per_pct])[-self.KEEP:]
            self._last = (left, level, out_w)
        return left


def runtime_min(hass: HomeAssistant, s: dict, level: float | None, check: RuntimeCheck | None = None) -> float | None:
    """Time left entity (checked against the charge and load, see RuntimeCheck); else level × capacity
    / power out; else unknown.

    A time left of 0 is not trusted: EcoFlow reports 0 whenever nothing draws from the battery.
    """
    left = minutes_of(state_of(hass, s, "time_left_entity"))
    cap, out = s.get("capacity_wh"), to_float(state_of(hass, s, "power_out_entity"))
    if left is not None and left > 0:
        return left if check is None else check.minutes(left, level, out, cap)
    if level is None or not cap or out is None or out <= 0:
        return None
    return level / 100 * cap / out * 60


def power_on_behavior(hass: HomeAssistant, s: dict) -> str | None:
    """The charger outlet's power-on select, found on the same device."""
    eid = s.get("charger_entity")
    if not eid:
        return None
    reg = er.async_get(hass)
    found = f"select.{eid.split('.', 1)[1]}_power_on_behavior"
    ent = reg.async_get(eid)
    if ent is not None and ent.device_id:
        for e in er.async_entries_for_device(reg, ent.device_id):
            if e.domain == "select" and e.entity_id.endswith("power_on_behavior"):
                found = e.entity_id
                break
    st = hass.states.get(found)
    return None if st is None or st.state in ("unavailable", "unknown") else st.state


# ---- words ------------------------------------------------------------------------


def iso(value: datetime | None) -> str | None:
    return None if value is None else dt_util.as_local(value).isoformat()


def local(value: datetime | None) -> datetime | None:
    return None if value is None else dt_util.as_local(value)


def hm(value: datetime) -> str:
    return dt_util.as_local(value).strftime("%H:%M")


def _win(w: Window) -> dict:
    return {"start": iso(w.start), "end": iso(w.end), "queues": sorted(w.queues)}


def ask_text(q: Question) -> tuple[str, str]:
    n = max(1, math.ceil((q.deadline - q.asked_at).total_seconds() / 60))
    tail = (
        f"AC turns off in {n} min unless you answer."
        if q.default == "off"
        else f"AC stays on unless you answer within {n} min."
    )
    if q.kind == "keep":
        return "Power is out", f"Keep the battery’s AC on? {tail}"
    if q.reason == "back":
        return "The power is back", f"Turn the battery’s AC off? {tail}"
    if q.reason == "removed":
        return "The planned outage was taken off the schedule", f"Turn AC off? {tail}"
    return "The planned outage didn’t come", f"Turn AC off? {tail}"


def result_text(a: CloseQuestion, failed_on: bool | None) -> str:
    if failed_on is not None:
        return "Couldn’t turn AC on" if failed_on else "Couldn’t turn AC off"
    if a.result == "cancelled":
        return CANCELLED_TEXT
    if a.by:
        return f"Kept on — answered on {a.by}" if a.result == "keep" else f"AC turned off — answered on {a.by}"
    return "No answer — AC kept on" if a.result == "keep" else "No answer — AC turned off"


def answer_log(a: CloseQuestion, kind: str, off_wait_min: int, reason: str = "no_cut") -> tuple[str, str | None, str]:
    """(what, why, source) for the activity log, in the canvas's shape."""
    if a.result == "cancelled":
        why = "The power came back" if kind == "keep" else "The power went out"
        return CANCELLED_TEXT, why, "Grid"
    if a.by:
        what = "You kept AC on" if a.result == "keep" else "You turned AC off"
        return what, f"Answered on {a.by}", "You"
    if a.result == "keep":
        why = "As set" if kind == "keep" or reason == "back" else "Until the planned outage ends, as set"
        return "AC kept on — nobody answered", why, "No answer"
    return "No answer — turning AC off", "As set", "No answer"


def nobody_answered_off_log(kind: str, off_wait_min: int, removed: bool = False, reason: str = "no_cut") -> tuple[str, str, str]:
    """The row once AC really went off after an unanswered question."""
    why = (
        "Home Assistant went off with it, as set"
        if kind == "keep"
        else "The power was back and the grid steady"
        if reason == "back"
        else "The planned outage was taken off the schedule"
        if removed or reason == "removed"
        else f"The power was still on {off_wait_min} min after the planned start"
    )
    return "Battery AC turned off — nobody answered", why, "No answer"


def question_kind(question_id: str) -> str:
    """Flow question ids are "<kind>-<timestamp>"."""
    kind = question_id.split("-", 1)[0]
    return kind if kind in ("keep", "off") else "keep"


# ---- problems and data ----------------------------------------------------------------


def real_outages(records: list[dict]) -> list[dict]:
    """The power really went: planned cuts that did not come are records too, with no minutes out."""
    return [r for r in records if not r.get("no_cut") and r.get("minutes_out", 0) > 0]


def problems(c: BackupPowerCoordinator, now: datetime, level: float | None, runtime: float | None) -> list[dict]:
    hass, s, ex = c.hass, c.settings, c.store.extra
    read_at, active = battery_readings(hass, s)
    charger = state_of(hass, s, "charger_entity")
    outlet_on = None if charger is None or charger.state not in ("on", "off") else charger.state == "on"
    ttf = minutes_of(state_of(hass, s, "time_to_full_entity"))
    outages = real_outages(c.history.outages(now - timedelta(days=40), now + timedelta(minutes=1)))
    la = ex.get("last_nobody_answered")
    good = c.keeper.last_good()
    timeout = state_of(hass, s, "ac_timeout_entity")
    w = c.next_window(now)
    # Since when AC has been on with almost nothing drawn: the only time the battery's own timeout can fire.
    load = watts_of(state_of(hass, s, "power_out_entity"))
    if switch_of(hass, s, "ac_entity") and load is not None and load < AC_IDLE_BELOW_W:
        c.ac_idle_since = c.ac_idle_since or now
    else:
        c.ac_idle_since = None
    ctx = ProblemContext(
        now=local(now), grid=c.reading,
        next_window=None if w is None else Window(local(w.start), local(w.end), w.queues),
        runtime_min=runtime, battery_unreachable_since=local(c.unreachable_since),
        battery_last_seen=local(c.battery_last_seen),
        ac_timeout=None if timeout is None or timeout.state in ("unavailable", "unknown") else timeout.state,
        schedule_stale_since=local(c.schedule_stale_since(now)),
        schedule_read_at=local(good.fetched_at if good else None), refresh_min=s["refresh_min"],
        battery_temp=to_float(state_of(hass, s, "battery_temp_entity")),
        health=to_float(state_of(hass, s, "health_entity")), outlet_on=outlet_on,
        outlet_on_since=local(charger.last_changed) if outlet_on else None,
        # A reading the battery hasn't refreshed lately is stale, not "0 W": its cloud goes quiet for minutes.
        power_in=fresh(state_of(hass, s, "power_in_entity"), now, POWER_IN_FRESH),
        level=to_float(state_of(hass, s, "level_entity")),
        charge_limit=min([x for x in (s.get("charge_stop_at"), to_float(state_of(hass, s, "max_charge_entity")))
                          if x is not None], default=None),
        outlet_power_on_behavior=power_on_behavior(hass, s),
        # An output power that isn't reporting tells nothing: warn as if there were none.
        load_w=load, load_known=load is not None, ac_idle_since=local(c.ac_idle_since),
        planned_off_at=local(c.flow.planned_off_at()),
        charging_until=local(now + timedelta(minutes=ttf)) if ttf else None,
        answer_timeout_min=s["keep_answer_min"],
        power_back_at=local(outages[-1]["ended"]) if outages else None,
        last_nobody_answered=local(dt_util.parse_datetime(la)) if la else None,
        readings_at=local(read_at), readings_active=active,
        since={k: local(v) for k, v in c.problem_since.items()},
        thresholds={"hot_c": s["battery_hot_c"], "cold_c": s["battery_cold_c"],
                    "health_pct": s["battery_health_pct"]},
    )
    found = evaluate(ctx)
    keys = {p.key for p in found}
    for p in found:
        c.problem_since.setdefault(p.key, p.since)
    for k in list(c.problem_since):
        if k not in keys:
            del c.problem_since[k]
    return [{"key": p.key, "severity": p.severity, "title": p.title, "detail": p.detail,
             "since": iso(p.since)} for p in found]


def build_data(c: BackupPowerCoordinator, now: datetime) -> dict[str, Any]:
    hass, s = c.hass, c.settings
    level, ac = to_float(state_of(hass, s, "level_entity")), switch_of(hass, s, "ac_entity")
    runtime = runtime_min(hass, s, level, c.runtime_check)
    q, r = c.flow.question, c.reading
    read_at, active = battery_readings(hass, s)
    day = dt_util.start_of_local_day(now)
    tomorrow, after = day + timedelta(days=1), day + timedelta(days=2)
    windows = c.windows()
    good, last = c.keeper.last_good(), c.keeper.last_result()
    month = day.replace(day=1)
    outs = real_outages(c.history.outages(month, now + timedelta(minutes=1)))
    conn, timeout = state_of(hass, s, "connection_entity"), state_of(hass, s, "ac_timeout_entity")
    nxt = c.next_window(now)
    stale_since = c.schedule_stale_since(now)
    note = c.flow.note
    planned = next((w for w in windows if r.state == "lost" and note is not None and w.start == note.planned_start), None)
    # cuts that overlap today, one that began yesterday included; the one still running has no end yet
    actual_today = [{"start": iso(o["started"]), "end": iso(o["ended"])}
                    for o in real_outages(c.history.outages(day - timedelta(days=2), now + timedelta(minutes=1)))
                    if o["ended"] > day]
    if r.state == "lost":
        actual_today.append({"start": iso(r.since), "end": None})
    return {
        "configured": all(s.get(k) for k in REQUIRED),
        "state": c.flow.state.value,
        "state_since": iso(c.flow.since),
        "question": None if q is None else {
            "id": q.id, "kind": q.kind, "reason": q.reason, "title": ask_text(q)[0], "message": ask_text(q)[1],
            "asked_at": iso(q.asked_at), "deadline": iso(q.deadline), "default": q.default,
        },
        "grid": {"state": r.state, "since": iso(r.since), "undetectable": r.undetectable,
                 "outage": r.state == "lost", "outage_since": iso(r.since) if r.state == "lost" else None},
        "drawing": c.drawing_table,
        "quick_check": {"on": bool(s.get("quick_check", True)), **c.quick_ready},
        "reconnect_found": c.reconnect_entity(),
        "planned_window": None if planned is None else {"start": iso(planned.start), "end": iso(planned.end)},
        "actual_today": actual_today,
        "note": c.store.note,
        "battery": {
            "level": level, "ac_on": ac, "runtime_min": runtime,
            "read_at": iso(read_at), "old": readings_old(read_at, active, now),
            **{k: to_float(state_of(hass, s, v)) for k, v in _DETAIL_KEYS.items()},
            "ac_timeout": timeout.state if timeout is not None else None,
            "connection": conn.state if conn is not None else None,
            "reachable": c.unreachable_since is None,
            "unreachable_since": iso(c.unreachable_since), "last_seen": iso(c.battery_last_seen),
            "off_retrying": c.flow.retrying,
            "off_retry_question_id": c.flow.off_question_id if c.flow.retrying else None,
            "off_retry_reason": c.flow.off_retry_reason,
        },
        "charging": {"entity": s.get("charger_entity"), "outlet_on": switch_of(hass, s, "charger_entity"),
                     "commanding": c.charger_busy, "waits_for_ac": c.charging.waits_for_ac, **c.charging.snapshot()},
        "next_window": None if nxt is None else _win(nxt),
        "windows_today": [_win(w) for w in windows if w.start < tomorrow and w.end > day],
        "windows_tomorrow": [_win(w) for w in windows if w.start < after and w.end > tomorrow],
        "schedule": {
            "use": s["use_schedule"], "ok": None if last is None else last.ok,
            "fetched_at": iso(last.fetched_at) if last else None,
            "next_at": iso(c.next_read_at(now)),
            "updated_at": iso(good.updated_at) if good else None,
            "error": last.error if last else None,
            "via": last.via if last else None,
            "stale": stale_since is not None, "stale_since": iso(stale_since),
            "last_good_at": iso(good.fetched_at) if good else None,
            "rows_found": good.rows_found if good else None,
            "queues": sorted({row.queue for row in good.matched}) if good else [],
        },
        "problems": problems(c, now, level, runtime),
        "counts": {
            "outages_today": sum(1 for o in outs if o["started"] >= day),
            "outages_this_month": len(outs),
            "hours_off_this_month": round(sum(
                (min(o["ended"], now) - max(o["started"], month)).total_seconds() for o in outs
            ) / 3600, 2),
        },
        "log": [{**e, "at": iso(e["at"])} for e in c.history.log(day, now + timedelta(seconds=1))][-LOG_TAIL:],
        "test": dict(c.test),
        "diagnostics": {
            "ha_off_gap_min": c.ha_off_gap_min, "lines": list(c.diagnostics),
            "started_at": iso(c.started_at), "booted": c.booted,
            "clean_stop": c.clean_stop_at_start, "last_seen": iso(c.last_seen_at_start),
        },
    }
