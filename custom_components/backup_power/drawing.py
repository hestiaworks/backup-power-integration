"""What's drawing: the devices the battery carries during an outage, and how much each takes.

Nothing to pick. A device is on the reserve line when it stays reachable while the grid is off:
three minutes into an outage, every device still reachable is remembered as on it, every one
gone unavailable as grid-only (Zigbee2MQTT needs a minute or two to notice), and the next
outage corrects either. Until then, early in an outage, only devices already known show.

A device with its own power meter (a sensor in W or kW) shows what it measures. One without (a
TV, an LED strip) shows the typical draw the owner typed for it, else "?", until it has switched
on or off during an outage while the rest stayed put: the jump in the battery's output is its
draw, averaged over the last few, and that wins over the typed one. Whatever the battery gives
beyond the known draws is "not accounted for": ordinary sockets, chargers, a lamp on no smart
switch. Devices on those the owner can add by hand (a fridge, routers, a camera), each with an
average draw in W or a monthly or yearly energy; they count as always on.

`Knowledge` is pure; `gather()` reads Home Assistant's registries.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

SETTLE = timedelta(minutes=3)  # into an outage: who is still reachable is on the reserve line
LEARN_AFTER = timedelta(seconds=15)  # a switch's effect on the battery output, read this long after
QUIET_W = 10.0  # measured devices may move this much meanwhile and the reading still counts
LEARN_KEEP = 5  # the learned draw averages the last this-many readings
_ON_DOMAINS = ("light", "switch", "fan", "media_player")
_NOT_ON = ("off", "standby", "unavailable", "unknown", "")
# The house's own software: a heating module's "heat output" is heat into the floor, not a socket's
# draw, and its switches move nothing on the battery line. (The boiler itself is its outlet.)
_SOFTWARE = ("mobile_app", "backup_power", "underfloor_heating", "room_thermostat", "ebus_boiler")
_WATTS = {"w": 1.0, "kw": 1000.0}


@dataclass(frozen=True)
class Dev:
    id: str  # the device registry id
    name: str
    area: str | None
    reachable: bool
    metered: bool  # has its own power sensor
    w: float | None  # measured W, when metered and reporting
    on: bool  # any of its switches, lights, players is on


_HOURS = {"w": None, "kwh_month": 730.0, "kwh_year": 8760.0}  # an energy over this many hours is a W


def _manual_exact(m: dict) -> float:
    hours = _HOURS[m["unit"]]
    return float(m["value"]) if hours is None else float(m["value"]) * 1000 / hours


def manual_watts(m: dict) -> float:
    """A hand-added device's average draw: W as given, or its energy spread over its month or year."""
    return round(_manual_exact(m), 1)


def _manual_rows(manual: list[dict] | None) -> list[dict]:
    return [{"id": f"manual:{m['id']}", "name": m["name"], "area": m.get("area"), "w": int(_manual_exact(m) + 0.5),
             "kind": "manual", "outages": None} for m in manual or []]


def _iso(t: datetime) -> str:
    return t.isoformat()


class Knowledge:
    """Kept across restarts: who is on the reserve line, and the learned draws."""

    def __init__(self, saved: dict | None = None) -> None:
        saved = saved or {}
        self.reserve: dict[str, str] = dict(saved.get("reserve") or {})
        self.grid_only: dict[str, str] = dict(saved.get("grid_only") or {})
        self.learned: dict[str, dict[str, Any]] = {k: dict(v) for k, v in (saved.get("learned") or {}).items()}
        self._was_on: dict[str, bool] = {}
        self._pending: list[dict[str, Any]] = []
        self._last_out: float | None = None
        self._last_metered: float | None = None

    def snapshot(self) -> dict:
        return {"reserve": dict(self.reserve), "grid_only": dict(self.grid_only),
                "learned": {k: dict(v) for k, v in self.learned.items()}}

    def end_outage(self) -> None:
        self._was_on, self._pending, self._last_out, self._last_metered = {}, [], None, None

    def observe(self, now: datetime, since: datetime, devs: list[Dev], out_w: float | None) -> None:
        """One pass during an outage that started at `since`, the battery giving `out_w`."""
        if now - since >= SETTLE:
            for d in devs:
                if d.reachable:
                    self.reserve[d.id] = _iso(now)
                    self.grid_only.pop(d.id, None)
                elif d.id in self.reserve or d.id not in self.grid_only:
                    self.grid_only[d.id] = _iso(now)
                    self.reserve.pop(d.id, None)
        metered = sum(d.w or 0.0 for d in devs if d.metered and d.reachable)
        self._learn(now, devs, out_w, metered)
        self._last_out, self._last_metered = out_w, metered

    def _learn(self, now: datetime, devs: list[Dev], out_w: float | None, metered: float) -> None:
        unmetered = {d.id: d.on for d in devs if not d.metered and d.reachable}
        flipped = [k for k, on in unmetered.items() if k in self._was_on and self._was_on[k] != on]
        if flipped:
            # another switch spoils the reading still waiting; two at once can't be told apart
            self._pending = []
            if len(flipped) == 1 and self._last_out is not None and self._last_metered is not None:
                k = flipped[0]
                self._pending = [{"id": k, "on": unmetered[k], "at": now,
                                  "out": self._last_out, "metered": self._last_metered}]
        self._was_on = unmetered
        keep = []
        for p in self._pending:
            if now - p["at"] < LEARN_AFTER:
                keep.append(p)
                continue
            if out_w is None or unmetered.get(p["id"]) != p["on"] or abs(metered - p["metered"]) > QUIET_W:
                continue
            jump = (out_w - p["out"]) * (1 if p["on"] else -1)
            if jump >= 1.0:
                cur = self.learned.get(p["id"]) or {"w": 0.0, "n": 0}
                n = min(int(cur["n"]), LEARN_KEEP - 1)
                self.learned[p["id"]] = {"w": round((cur["w"] * n + jump) / (n + 1), 1), "n": int(cur["n"]) + 1}
        self._pending = keep

    def table(self, now: datetime, since: datetime, devs: list[Dev], out_w: float | None, min_w: float,
              typical: dict[str, float] | None = None, manual: list[dict] | None = None) -> dict:
        """What the Now page shows."""
        typical = typical or {}
        settled = now - since >= SETTLE
        rows = []
        for d in devs:
            if not d.reachable or d.id in self.grid_only:
                continue
            if d.id not in self.reserve and not settled:
                continue  # not known yet: grid-only devices still look reachable this early
            if d.metered:
                if d.w is None or d.w < 0.5:
                    continue
                w, kind = round(d.w), "measured"
            elif d.on:
                got = self.learned.get(d.id)
                w, kind = ((round(got["w"]), "learned") if got
                           else (round(typical[d.id]), "typical") if d.id in typical else (None, "unknown"))
            else:
                continue
            rows.append({"id": d.id, "name": d.name, "area": d.area, "w": w, "kind": kind,
                         "outages": (self.learned.get(d.id) or {}).get("n")})
        rows += _manual_rows(manual)
        rows.sort(key=lambda r: (r["w"] is None, -(r["w"] or 0), r["name"].lower()))
        big = [r for r in rows if r["w"] is None or r["w"] >= min_w]
        small = [r for r in rows if r not in big]
        known = sum(r["w"] for r in rows if r["w"] is not None)
        total = None if out_w is None else round(out_w)
        return {
            "mode": "outage", "total_w": total, "known_w": known,
            "other_w": None if total is None else max(0, total - known),
            "min_w": min_w, "rows": big, "small": small, "small_w": sum(r["w"] for r in small),
            "settled": settled, "over": total is not None and known > total,
        }


def unmetered(k: Knowledge, devs: list[Dev]) -> list[dict]:
    """The devices on the battery line with no meter: Settings asks for their typical draw."""
    out = []
    for d in devs:
        if d.id in k.reserve and not d.metered:
            got = k.learned.get(d.id)
            out.append({"id": d.id, "name": d.name, "area": d.area,
                        "learned_w": round(got["w"]) if got else None, "outages": (got or {}).get("n")})
    return sorted(out, key=lambda r: r["name"].lower())


def idle(k: Knowledge, devs: list[Dev], typical: dict[str, float] | None = None, manual: list[dict] | None = None) -> dict:
    """With the grid on: the devices known to be on the battery line, and what they draw now."""
    typical = typical or {}
    rows = []
    for d in devs:
        if d.id not in k.reserve:
            continue
        got = k.learned.get(d.id)
        learned = round(got["w"]) if got else None
        if d.metered:
            w = round(d.w) if d.reachable and d.w is not None else None
            state, kind = ("on" if w else "off"), "measured"
        else:
            state = "on" if d.on else "off" if d.reachable else "unknown"
            usual = learned if got else round(typical[d.id]) if d.id in typical else None
            w = usual if d.on else None
            kind = "learned" if got else "typical" if d.id in typical else "unknown"
        rows.append({"id": d.id, "name": d.name, "area": d.area, "state": state, "w": w, "kind": kind,
                     "learned_w": learned, "outages": (got or {}).get("n")})
    rows += [{**r, "state": "on", "learned_w": None} for r in _manual_rows(manual)]
    rows.sort(key=lambda r: (-(r["w"] or 0), r["name"].lower()))
    last = max(k.reserve.values(), default=None)
    return {"mode": "idle", "rows": rows, "on_w": sum(r["w"] or 0 for r in rows), "learned_at": last,
            "unmetered": unmetered(k, devs)}


def gather(hass, exclude_entities: set[str]) -> list[Dev]:
    """Every device with a power sensor, a light, a switch, a fan or a player, from the registries.

    Left out: devices holding any of `exclude_entities` (the battery itself), phones, and the house's
    own software (_SOFTWARE). A meter is a power sensor in W or kW, diagnostic or not (Zigbee2MQTT
    marks some outlets' meters so); config and diagnostic switches don't count.
    """
    from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

    ents, devs, areas = er.async_get(hass), dr.async_get(hass), ar.async_get(hass)
    by_dev: dict[str, list] = {}
    for e in ents.entities.values():
        if e.device_id and not e.disabled_by and e.entity_category in (None, er.EntityCategory.DIAGNOSTIC):
            by_dev.setdefault(e.device_id, []).append(e)
    skip = {e.device_id for e in ents.entities.values() if e.entity_id in exclude_entities and e.device_id}
    out: list[Dev] = []
    for dev_id, es in by_dev.items():
        if dev_id in skip or any(e.platform in _SOFTWARE for e in es):
            continue
        meters, switches = [], []
        for e in es:
            domain = e.entity_id.split(".", 1)[0]
            if domain == "sensor" and (e.device_class or e.original_device_class) == "power":
                st = hass.states.get(e.entity_id)
                unit = str((st.attributes.get("unit_of_measurement") if st else None) or e.unit_of_measurement or "").lower()
                if unit in _WATTS:
                    meters.append(e.entity_id)  # in W or kW: a pump level or a percentage is no draw
            elif domain in _ON_DOMAINS and e.entity_category is None:
                switches.append(e.entity_id)
        if not meters and not switches:
            continue
        states = [hass.states.get(x) for x in meters + switches]
        reachable = any(st is not None and st.state != "unavailable" for st in states)
        w = None
        for x in meters:
            st = hass.states.get(x)
            try:
                v = float(st.state) if st is not None else None
            except (TypeError, ValueError):
                v = None
            if v is not None:
                w = (w or 0.0) + v * _WATTS.get(str(st.attributes.get("unit_of_measurement") or "w").lower(), 1.0)
        on = any((st := hass.states.get(x)) is not None and st.state not in _NOT_ON for x in switches)
        device = devs.async_get(dev_id)
        if device is None or device.entry_type is not None:
            continue  # a service (a weather feed, a music account), not a thing on a socket
        area_id = device.area_id or next((e.area_id for e in es if e.area_id), None)
        area = areas.async_get_area(area_id) if area_id else None
        out.append(Dev(dev_id, device.name_by_user or device.name or dev_id, area.name if area else None,
                       reachable, bool(meters), w, on))
    return out
