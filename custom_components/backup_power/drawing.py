"""What's drawing: the devices the battery carries during an outage, and how much each takes.

Nothing to pick. A device is on the reserve line when it stays reachable while the grid is off:
three minutes into an outage, every device still reachable is remembered as on it, every one
gone unavailable as grid-only (Zigbee2MQTT needs a minute or two to notice), and the next
outage corrects either. Until then, early in an outage, only devices already known show.

A device with its own power meter (a sensor in W or kW) shows what it measures. One without (a
TV, an LED strip) shows what the owner set for it: a draw when on and one when off (a Zigbee LED
controller stays on the network with its light off, so it always takes a little). A dimmable light's
"on" figure is at full brightness and counts at the brightness it has now. A figure can be set once
for a model, for every device of it, and per device over that. With no "on" figure of the owner's,
what an outage taught stands in: a device switching on or off while the rest stays put moves the
battery's output by its draw (for a dimmed light, scaled up to full brightness). A device with no
number at all isn't a row: it is named under "not accounted for", which is whatever the battery
gives beyond the known draws: ordinary sockets, chargers, a lamp on no smart switch. Devices on those
the owner can add by hand (a fridge, routers, a camera); they count as always on.

The same TV kept by three integrations is one device here: entries with the same name (in the same
room, or one with no room) or a MAC address in common are joined. A device the owner hides never
shows; its draw stays in "not accounted for". Zigbee2MQTT's own bridge is left out without asking.

`Knowledge` and the table functions are pure; `gather()` reads Home Assistant's registries.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

SETTLE = timedelta(minutes=3)  # into an outage: who is still reachable is on the reserve line
LEARN_AFTER = timedelta(seconds=15)  # a switch's effect on the battery output, read this long after
QUIET_W = 10.0  # measured devices may move this much meanwhile and the reading still counts
LEARN_KEEP = 5  # the learned draw averages the last this-many readings
MIN_LEVEL = 0.05  # a light dimmed below this teaches nothing: scaled up, the reading would be noise
MEASURED_MIN_W = 0.5  # a meter reading less is drawing nothing
_ON_DOMAINS = ("light", "switch", "fan", "media_player")
_NOT_ON = ("off", "standby", "unavailable", "unknown", "")
# The house's own software: a heating module's "heat output" is heat into the floor, not a socket's
# draw, and its switches move nothing on the battery line. (The boiler itself is its outlet.)
_SOFTWARE = ("mobile_app", "backup_power", "underfloor_heating", "room_thermostat", "ebus_boiler")
_WATTS = {"w": 1.0, "kw": 1000.0}
# What the owner knows each integration as, for "joined from" lines.
_SOURCES = {"cast": "Google Cast", "androidtv_remote": "Android TV Remote", "braviatv": "Sony Bravia",
            "dlna_dmr": "DLNA", "apple_tv": "Apple TV", "androidtv": "Android TV", "webostv": "LG webOS",
            "samsungtv": "Samsung TV", "mqtt": "MQTT", "esphome": "ESPHome", "zha": "ZHA",
            "nspanel_companion": "NSPanel Companion", "switch_as_x": "Change device type"}
_NO_LEVEL = {"onoff", "unknown"}  # a light with only these colour modes can't be dimmed


@dataclass(frozen=True)
class Dev:
    id: str  # the device registry id; joined: the smallest of them
    name: str
    area: str | None
    reachable: bool
    metered: bool  # has its own power sensor
    w: float | None  # measured W, when metered and reporting
    on: bool  # any of its switches, lights, players is on
    model: str | None = None  # "manufacturer|model": devices of one model share figures
    model_name: str | None = None
    dimmable: bool = False
    level: float | None = None  # brightness 0–1 while on, for a dimmable light
    kind: str = "Device"
    ids: tuple[str, ...] = ()  # joined: every registry id; empty = just id
    sources: tuple[str, ...] = ()  # joined: one line per entry, "Sony Bravia (BRAVIA KD-75X75WL)"
    macs: tuple[str, ...] = ()

    @property
    def all_ids(self) -> tuple[str, ...]:
        return self.ids or (self.id,)


def _first(mapping: dict, d: Dev) -> Any:
    """A setting or a learned value kept under any of a joined device's ids, its own first."""
    for i in (d.id, *d.all_ids):
        if i in mapping:
            return mapping[i]
    return None


# ---- joining the same device kept by several integrations ------------------------------------------

def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def join(devs: list[Dev]) -> list[Dev]:
    """One device per thing on a socket: same name (same room, or one with none) or a MAC in common."""
    parent = list(range(len(devs)))

    def top(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        parent[top(a)] = top(b)

    # An entry with no room joins its namesakes only when they are all in one room: two "TV"s in two
    # rooms stay two, whichever room the third was never given.
    rooms: dict[str, set] = {}
    for d in devs:
        if d.area:
            rooms.setdefault(_norm(d.name), set()).add(d.area)
    by_mac: dict[str, int] = {}
    for i, d in enumerate(devs):
        for m in d.macs:
            if m in by_mac:
                union(i, by_mac[m])
            else:
                by_mac[m] = i
        for j in range(i):
            o = devs[j]
            if _norm(o.name) == _norm(d.name) and (
                    o.area == d.area or ((o.area is None or d.area is None) and len(rooms.get(_norm(d.name), ())) <= 1)):
                union(i, j)
    groups: dict[int, list[Dev]] = {}
    for i, d in enumerate(devs):
        groups.setdefault(top(i), []).append(d)
    return [g[0] if len(g) == 1 else _merge(g) for g in groups.values()]


def _merge(g: list[Dev]) -> Dev:
    names = Counter(d.name for d in g)
    areas = Counter(d.area for d in g if d.area)
    name = max(names, key=lambda n: (names[n], -len(n)))
    metered = [d.w for d in g if d.metered and d.w is not None]
    kinds = [d.kind for d in g if d.kind not in ("Device", "Player", "Switch")]
    models = {d.model for d in g}
    levels = [d.level for d in g if d.level is not None]
    sources = []
    for d in sorted(g, key=lambda d: (d.name != name, d.sources)):
        for s in d.sources or ("",):
            line = s if d.name == name else f"{s} ({d.name})" if s else d.name
            if line and line not in sources:
                sources.append(line)
    ids = tuple(sorted(i for d in g for i in d.all_ids))
    one = len(models) == 1 and None not in models
    return Dev(
        id=ids[0], name=name, area=areas.most_common(1)[0][0] if areas else None,
        reachable=any(d.reachable for d in g), metered=any(d.metered for d in g),
        w=sum(metered) if metered else None, on=any(d.on for d in g),
        model=g[0].model if one else None, model_name=g[0].model_name if one else None,
        dimmable=any(d.dimmable for d in g), level=max(levels) if levels else None,
        kind=kinds[0] if kinds else g[0].kind, ids=ids, sources=tuple(sources),
        macs=tuple(sorted({m for d in g for m in d.macs})),
    )


# ---- figures: what a device without a meter draws -----------------------------------------------

def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def figures(d: Dev, draws: dict, models: dict, learned: dict) -> dict:
    """The owner's figures for a device, the model's under them, and what an outage taught.

    on: W when on (a dimmable light: at full brightness), on_src yours | learned | model | None;
    off: W when off, off_src yours | model | None. A learned "on" is the jump in the battery's
    output, so it is on top of the off figure; the owner's is the whole draw.
    """
    own = _first(draws, d) or {}
    mdl = (models.get(d.model) if d.model else None) or {}
    got = _first(learned, d)
    off, off_src = ((_num(own.get("off")), "yours") if _num(own.get("off")) is not None
                    else (_num(mdl.get("off")), "model") if _num(mdl.get("off")) is not None else (None, None))
    if _num(own.get("on")) is not None:
        on, on_src = _num(own.get("on")), "yours"
    elif got:
        on, on_src = float(got["w"]) + (0.0 if d.dimmable else (off or 0.0)), "learned"
    elif _num(mdl.get("on")) is not None:
        on, on_src = _num(mdl.get("on")), "model"
    else:
        on, on_src = None, None
    return {"on": on, "on_src": on_src, "off": off, "off_src": off_src,
            "learned_w": round(float(got["w"]), 1) if got else None, "outages": (got or {}).get("n")}


def _fmt(w: float) -> str:
    return f"{w:.1f}".rstrip("0").rstrip(".") if w < 10 else f"{round(w)}"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _now_draw(d: Dev, f: dict) -> tuple[float | None, str]:
    """What an unmetered device draws now, and how we know; None when it isn't known."""
    if d.on:
        if f["on"] is None:
            return None, ""
        if d.dimmable:
            lvl = 1.0 if d.level is None else d.level
            off = f["off"] or 0.0
            pre = {"learned": "learned ", "model": "the model’s "}.get(f["on_src"], "")
            how = f"{pre}{_fmt(f['on'])} W at full" + (f" × {round(lvl * 100)} %" if d.level is not None else "")
            return round(f["on"] * lvl + off, 1), how + (f" + {_fmt(off)} W off" if off else "")
        how = {"yours": "your figure when on", "model": "the model’s figure when on"}.get(
            f["on_src"], f"learned in {_plural(f['outages'] or 1, 'outage', 'outages')}")
        return round(f["on"], 1), how
    if f["off"]:
        return round(f["off"], 1), "your figure when off" if f["off_src"] == "yours" else "the model’s figure when off"
    return None, ""


def _sub(d: Dev) -> str:
    if d.dimmable and d.on and d.level is not None:
        return f"dimmable · at {round(d.level * 100)} %"
    if len(d.all_ids) > 1:
        return f"one device, joined from {len(d.all_ids)} entries"
    return ""


# ---- the devices added by hand --------------------------------------------------------------------

_HOURS = {"w": None, "kwh_month": 730.0, "kwh_year": 8760.0}  # an energy over this many hours is a W


def _manual_exact(m: dict) -> float:
    hours = _HOURS[m["unit"]]
    return float(m["value"]) if hours is None else float(m["value"]) * 1000 / hours


def manual_watts(m: dict) -> float:
    """A hand-added device's average draw: W as given, or its energy spread over its month or year."""
    return round(_manual_exact(m), 1)


def _manual_rows(manual: list[dict] | None) -> list[dict]:
    return [{"id": f"manual:{m['id']}", "name": m["name"], "area": m.get("area"), "w": manual_watts(m),
             "kind": "manual", "how": "your estimate", "sub": "on a plain socket", "state": "Always on",
             "members": None} for m in manual or [] if _manual_exact(m) > 0]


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
        self._level: dict[str, float] = {}
        self._pending: list[dict[str, Any]] = []
        self._last_out: float | None = None
        self._last_metered: float | None = None

    def snapshot(self) -> dict:
        return {"reserve": dict(self.reserve), "grid_only": dict(self.grid_only),
                "learned": {k: dict(v) for k, v in self.learned.items()}}

    def end_outage(self) -> None:
        self._was_on, self._level, self._pending, self._last_out, self._last_metered = {}, {}, [], None, None

    def adopt(self, devs: list[Dev]) -> None:
        """A device newly joined from several entries keeps what was known under any of them."""
        for d in devs:
            if len(d.all_ids) < 2:
                continue
            for book in (self.reserve, self.grid_only, self.learned):
                others = [i for i in d.all_ids if i != d.id and i in book]
                if others and d.id not in book:
                    book[d.id] = book[others[0]]
                for i in others:
                    book.pop(i)
            if d.id in self.reserve:
                self.grid_only.pop(d.id, None)

    def observe(self, now: datetime, since: datetime, devs: list[Dev], out_w: float | None) -> None:
        """One pass during an outage that started at `since`, the battery giving `out_w`."""
        self.adopt(devs)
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
        unmetered = {d.id: d for d in devs if not d.metered and d.reachable}
        flipped = [k for k, d in unmetered.items() if k in self._was_on and self._was_on[k] != d.on]
        if flipped:
            # another switch spoils the reading still waiting; two at once can't be told apart
            self._pending = []
            if len(flipped) == 1 and self._last_out is not None and self._last_metered is not None:
                k = flipped[0]
                d = unmetered[k]
                # a light turned off is scaled by the brightness it had; one turned on, by the one it has
                lvl = (d.level if d.on else self._level.get(k)) if d.dimmable else None
                self._pending = [{"id": k, "on": d.on, "at": now, "out": self._last_out,
                                  "metered": self._last_metered, "level": lvl}]
        self._was_on = {k: d.on for k, d in unmetered.items()}
        for k, d in unmetered.items():
            if d.on and d.level is not None:
                self._level[k] = d.level
        keep = []
        for p in self._pending:
            if now - p["at"] < LEARN_AFTER:
                keep.append(p)
                continue
            d = unmetered.get(p["id"])
            if out_w is None or d is None or d.on != p["on"] or abs(metered - p["metered"]) > QUIET_W:
                continue
            if p["on"] and d.dimmable and d.level is not None and p["level"] is not None and abs(d.level - p["level"]) > 0.02:
                continue  # dimmed meanwhile: the jump is at neither brightness
            jump = (out_w - p["out"]) * (1 if p["on"] else -1)
            lvl = 1.0 if p["level"] is None else p["level"]
            if jump >= 1.0 and lvl >= MIN_LEVEL:
                full = jump / lvl
                cur = self.learned.get(p["id"]) or {"w": 0.0, "n": 0}
                n = min(int(cur["n"]), LEARN_KEEP - 1)
                self.learned[p["id"]] = {"w": round((cur["w"] * n + full) / (n + 1), 1), "n": int(cur["n"]) + 1}
        self._pending = keep

    def _rows(self, devs: list[Dev], draws: dict, models: dict, hidden: set[str],
              keep) -> tuple[list[dict], list[str], int]:
        """Every device that draws something now: rows; the ones on with no number: names; the rest: a count."""
        rows: list[dict] = []
        no_draw: list[str] = []
        quiet = 0
        standby: dict[str, list[tuple[Dev, float]]] = {}
        for d in devs:
            if not keep(d) or any(i in hidden for i in d.all_ids):
                continue
            if d.metered:
                if d.w is None or d.w < MEASURED_MIN_W:
                    quiet += 1
                    continue
                rows.append(self._row(d, round(d.w, 1), "measured", "measured"))
                continue
            f = figures(d, draws, models, self.learned)
            w, how = _now_draw(d, f)
            if w is None:
                if d.on:
                    no_draw.append(d.name)
                else:
                    quiet += 1
                continue
            if not d.on and f["off_src"] == "model" and d.model:
                standby.setdefault(d.model, []).append((d, w))
                continue
            rows.append(self._row(d, w, "learned" if d.on and f["on_src"] == "learned" else "figure", how))
        for key, members in standby.items():
            if len(members) == 1:
                d, w = members[0]
                rows.append(self._row(d, w, "figure", "the model’s figure when off"))
                continue
            rooms = sorted({d.area for d, _ in members if d.area})
            each = members[0][1]
            rows.append({
                "id": f"model:{key}", "name": f"{members[0][0].model_name or 'Devices'} · {len(members)}",
                "area": rooms[0] if len(rooms) == 1 else _plural(len(rooms), "room", "rooms") if rooms else None,
                "w": round(sum(w for _, w in members), 1), "kind": "figure", "state": "Off",
                "how": f"{_fmt(each)} W each, set once for the model", "sub": "off, on standby",
                "members": sorted((d.name for d, _ in members), key=str.lower), "model": key,
            })
        return rows, sorted(no_draw, key=str.lower), quiet

    @staticmethod
    def _row(d: Dev, w: float, kind: str, how: str) -> dict:
        state = "On" if d.on or d.metered else "Off"
        if d.on and d.dimmable and d.level is not None:
            state = f"On · {round(d.level * 100)} %"
        return {"id": d.id, "name": d.name, "area": d.area, "w": w, "kind": kind, "how": how, "sub": _sub(d),
                "state": state, "members": None}

    def table(self, now: datetime, since: datetime, devs: list[Dev], out_w: float | None,
              draws: dict | None = None, models: dict | None = None, manual: list[dict] | None = None,
              hidden: list[str] | None = None) -> dict:
        """What the tab shows while the battery carries the house: every draw, however small."""
        self.adopt(devs)
        settled = now - since >= SETTLE

        def keep(d: Dev) -> bool:
            # early on, grid-only devices still look reachable: only the ones already known count
            return d.reachable and d.id not in self.grid_only and (d.id in self.reserve or settled)

        rows, no_draw, _ = self._rows(devs, draws or {}, models or {}, set(hidden or ()), keep)
        rows += _manual_rows(manual)
        rows.sort(key=lambda r: (-r["w"], r["name"].lower()))
        known = round(sum(r["w"] for r in rows))
        total = None if out_w is None else round(out_w)
        return {
            "mode": "outage", "total_w": total, "known_w": known,
            "other_w": None if total is None else max(0, total - known),
            "rows": rows, "no_draw": no_draw, "settled": settled, "over": total is not None and known > total,
        }


def idle(k: Knowledge, devs: list[Dev], draws: dict | None = None, models: dict | None = None,
         manual: list[dict] | None = None, hidden: list[str] | None = None) -> dict:
    """With the grid on: what the devices known to be on the battery line draw now."""
    k.adopt(devs)
    rows, no_draw, quiet = k._rows(devs, draws or {}, models or {}, set(hidden or ()),
                                   lambda d: d.id in k.reserve and d.reachable)
    rows += _manual_rows(manual)
    rows.sort(key=lambda r: (-r["w"], r["name"].lower()))
    last = max(k.reserve.values(), default=None)
    return {"mode": "idle", "rows": rows, "on_w": round(sum(r["w"] for r in rows)), "learned_at": last,
            "no_draw": no_draw, "quiet": quiet}


def devices(k: Knowledge, devs: list[Dev]) -> dict:
    """The Devices view: every device on the battery line (hidden ones too: the page has the list),
    and the models more than one device without a meter shares."""
    out = []
    for d in devs:
        if d.id not in k.reserve:
            continue
        got = k.learned.get(d.id)
        out.append({
            "id": d.id, "ids": list(d.all_ids), "name": d.name, "area": d.area, "kind": d.kind,
            "metered": d.metered, "w": None if d.w is None else round(d.w, 1), "on": d.on,
            "reachable": d.reachable, "dimmable": d.dimmable,
            "level": None if d.level is None else round(d.level * 100), "model": d.model,
            "sources": list(d.sources) if len(d.all_ids) > 1 else [],
            "learned_w": round(got["w"], 1) if got else None, "outages": (got or {}).get("n"),
        })
    out.sort(key=lambda r: ((r["area"] or "￿").lower(), r["name"].lower()))
    by_model: dict[str, list[dict]] = {}
    names: dict[str, str] = {}
    for d in devs:
        if d.id in k.reserve and not d.metered and d.model:
            by_model.setdefault(d.model, []).append(d)
            names[d.model] = d.model_name or d.model
    mdl = [{"key": key, "name": names[key], "n": len(g), "dimmable": all(x.dimmable for x in g),
            "names": sorted((x.name for x in g), key=str.lower)}
           for key, g in by_model.items() if len(g) > 1]
    mdl.sort(key=lambda m: (-m["n"], m["name"].lower()))
    return {"devices": out, "models": mdl}


# ---- reading Home Assistant -----------------------------------------------------------------------

def _kind(domains: dict[str, list], platforms: set[str], metered: bool, dimmable: bool) -> str:
    if "nspanel_companion" in platforms:
        return "Panel"
    for cls in domains.get("media_player", []):
        if cls == "tv":
            return "TV"
        if cls == "speaker":
            return "Speaker"
    if "media_player" in domains:
        return "Player"
    if "light" in domains:
        return "Dimmable light" if dimmable else "Light"
    if "fan" in domains:
        return "Fan"
    if metered:
        return "Switch with meter" if "switch" in domains else "Meter"
    return "Switch"


def gather(hass, exclude_entities: set[str], left_out: list[dict] | None = None) -> list[Dev]:
    """Every device with a power sensor, a light, a switch, a fan or a player, from the registries,
    one per thing on a socket (see join()).

    Left out: devices holding any of `exclude_entities` (the battery itself), phones, the house's
    own software (_SOFTWARE), and Zigbee2MQTT's bridge (its permit-join switch is no socket); the
    bridge is named in `left_out` when given. A meter is a power sensor in W or kW, diagnostic or not
    (Zigbee2MQTT marks some outlets' meters so); config and diagnostic switches don't count.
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
        domains: dict[str, list] = {}
        for e in es:
            domain = e.entity_id.split(".", 1)[0]
            if domain == "sensor" and (e.device_class or e.original_device_class) == "power":
                st = hass.states.get(e.entity_id)
                unit = str((st.attributes.get("unit_of_measurement") if st else None) or e.unit_of_measurement or "").lower()
                if unit in _WATTS:
                    meters.append(e.entity_id)  # in W or kW: a pump level or a percentage is no draw
            elif domain in _ON_DOMAINS and e.entity_category is None:
                switches.append(e.entity_id)
                st = hass.states.get(e.entity_id)
                domains.setdefault(domain, []).append(
                    e.device_class or e.original_device_class or (st.attributes.get("device_class") if st else None))
        if not meters and not switches:
            continue
        device = devs.async_get(dev_id)
        if device is None or device.entry_type is not None:
            continue  # a service (a weather feed, a music account), not a thing on a socket
        name = device.name_by_user or device.name or dev_id
        if (device.manufacturer or "").lower() == "zigbee2mqtt":
            if left_out is not None:
                left_out.append({"name": name, "why": "Zigbee2MQTT’s own entry, not a device on a socket"})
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
        dimmable, level = False, None
        for x in switches:
            if not x.startswith("light."):
                continue
            st = hass.states.get(x)
            modes = set((st.attributes.get("supported_color_modes") if st else None) or [])
            if modes - _NO_LEVEL:
                dimmable = True
                b = st.attributes.get("brightness") if st.state == "on" else None
                if isinstance(b, (int, float)) and not isinstance(b, bool):
                    level = max(level or 0.0, min(1.0, max(0.0, b / 255)))
        area_id = device.area_id or next((e.area_id for e in es if e.area_id), None)
        area = areas.async_get_area(area_id) if area_id else None
        platforms = {e.platform for e in es}
        main = next((e.platform for e in es if e.entity_id in switches), next(iter(sorted(platforms)), ""))
        model = device.model or device.model_id
        mkey = f"{device.manufacturer}|{model}" if device.manufacturer and model else None
        mname = None
        if mkey:
            mname = model if str(model).lower().startswith(device.manufacturer.lower()) else f"{device.manufacturer} {model}"
        macs = tuple(sorted(str(v).lower() for k, v in device.connections if k == dr.CONNECTION_NETWORK_MAC))
        out.append(Dev(dev_id, name, area.name if area else None, reachable, bool(meters), w, on,
                       model=mkey, model_name=mname, dimmable=dimmable, level=level if on else None,
                       kind=_kind(domains, platforms, bool(meters), dimmable),
                       sources=(_SOURCES.get(main, main),) if main else (), macs=macs))
    return join(out)
