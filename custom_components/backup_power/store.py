"""Everything the module remembers across restarts.

The flow snapshot and the outage note are written at once: when AC is turned
off for an outage, Home Assistant may lose power seconds later. History is
not safety-critical and is saved with a short delay.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import const

STORE_VERSION = 1
STORE_KEY = "backup_power"
HISTORY_KEY = "backup_power.history"
HISTORY_SAVE_DELAY = 10
LOG_KEEP = timedelta(days=35)
_DATETIME_KEYS = ("started", "ended", "at", "planned_start", "closed_at")

_DEVICE_ENTITIES = (
    "grid_entity", "grid_voltage_entity", "reference_entity",
    "ac_entity", "level_entity", "charger_entity",
)
_DETAIL_ENTITIES = (
    "battery_temp_entity", "inverter_temp_entity", "health_entity", "cycles_entity",
    "power_in_entity", "power_out_entity", "time_to_full_entity", "time_left_entity",
    "max_charge_entity", "min_discharge_entity", "ac_timeout_entity", "connection_entity", "reconnect_entity",
)


def default_settings() -> dict[str, Any]:
    settings: dict[str, Any] = {
        name[len("DEFAULT_"):].lower(): getattr(const, name)
        for name in dir(const)
        if name.startswith("DEFAULT_")
    }
    settings["use_schedule"] = True
    for key in _DEVICE_ENTITIES + _DETAIL_ENTITIES:
        settings[key] = None
    settings.update(
        phones=[], ask_ha=True, ask_panels=True, panels="all", phone_alert="time_sensitive", capacity_wh=None,
        # What's drawing, fresh each time (never const's): device id → {"on", "off"} W, the same per
        # model ("manufacturer|model"), and the devices hidden from the tab.
        draws={}, model_draws={}, hidden=[],
        manual_devices=[],  # What's drawing: devices on plain sockets, added by hand
    )
    return settings


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is not None and parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.UTC)
    return parsed


def _dump(rec: dict[str, Any]) -> dict[str, Any]:
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in rec.items()}


def _load(rec: dict[str, Any]) -> dict[str, Any]:
    out = dict(rec)
    for key in _DATETIME_KEYS:
        if key in out and (parsed := _parse(out[key])) is not None:
            out[key] = parsed
    return out


class BackupPowerStore:
    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self.settings: dict[str, Any] = default_settings()
        self.flow: dict | None = None
        self.charging: dict | None = None
        self.schedule: dict | None = None
        self.note: dict | None = None
        self.last_seen: datetime | None = None
        self.clean_stop: bool = False
        self.extra: dict[str, Any] = {}  # coordinator-owned odds and ends

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        saved = dict(data.get("settings") or {})
        # Replaced by phone_alert in 0.2.0; the owner chose time-sensitive for existing installs too.
        saved.pop("critical_keep", None)
        # 0.3.0's "show on Now" switch; What's drawing is a tab of its own since 0.4.0.
        saved.pop("drawing_show", None)
        # Never on the page before 0.4.10, so a stored value was never chosen: the defaults apply.
        saved.pop("ac_off_after_restore", None)
        # 0.4.10's one switch became ask / wait / if nobody answers in 0.4.11; its choice carries over.
        old = saved.pop("ac_off_after_outage", None)
        if isinstance(old, bool):
            saved.setdefault("back_answer", "off" if old else "keep")
        # 0.5.3: when the power comes back, AC is decided after its own time, until then Charging's steady grid.
        if "back_after_min" not in saved and isinstance(saved.get("steady_grid_min"), (int, float)):
            saved["back_after_min"] = saved["steady_grid_min"]
        # 0.5.0: every draw shows (no 20 W limit), and a typical draw is the device's figure when on.
        saved.pop("drawing_min_w", None)
        typical = saved.pop("typical_w", None)
        if isinstance(typical, dict) and "draws" not in saved:
            saved["draws"] = {k: {"on": w, "off": None} for k, w in typical.items()}
        self.settings = {**default_settings(), **saved}
        self.flow = data.get("flow")
        self.charging = data.get("charging")
        self.schedule = data.get("schedule")
        self.note = data.get("note")
        self.last_seen = _parse(data.get("last_seen"))
        self.clean_stop = bool(data.get("clean_stop", False))
        self.extra = dict(data.get("extra") or {})

    def _data(self) -> dict[str, Any]:
        return {
            "settings": deepcopy(self.settings),
            "flow": deepcopy(self.flow),
            "charging": deepcopy(self.charging),
            "schedule": deepcopy(self.schedule),
            "note": deepcopy(self.note),
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "clean_stop": self.clean_stop,
            "extra": deepcopy(self.extra),
        }

    async def async_save(self) -> None:
        await self._store.async_save(self._data())


class HistoryStore:
    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, HISTORY_KEY)
        self._outages: list[dict[str, Any]] = []
        self._charges: list[dict[str, Any]] = []
        self._log: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self._outages = [_load(r) for r in data.get("outages") or []]
        self._charges = [_load(r) for r in data.get("charges") or []]
        self._log = [_load(r) for r in data.get("log") or []]

    def _data(self) -> dict[str, Any]:
        return {
            "outages": [_dump(r) for r in self._outages],
            "charges": [_dump(r) for r in self._charges],
            "log": [_dump(r) for r in self._log],
        }

    def _save_later(self) -> None:
        self._store.async_delay_save(self._data, HISTORY_SAVE_DELAY)

    async def async_flush(self) -> None:
        """Write now; for shutdown."""
        await self._store.async_save(self._data())

    async def add_outage(self, rec: dict) -> None:
        self._outages.append(dict(rec))
        self._save_later()

    async def add_charge(self, rec: dict) -> None:
        """A finished charge: {started, ended, reason: after_outage|top_up|level, kwh|None}. Kept for good."""
        self._charges.append(dict(rec))
        self._save_later()

    def charges(self, start: datetime, end: datetime) -> list[dict]:
        return [dict(r) for r in self._charges if start <= r["started"] < end]

    async def drop_no_cut(self, planned_start: datetime) -> None:
        """The cut came after all: a "didn't come" record for the same window is no longer true."""
        keep = [r for r in self._outages if not (r.get("no_cut") and r.get("planned_start") == planned_start)]
        if len(keep) != len(self._outages):
            self._outages = keep
            self._save_later()

    async def update_outage(self, question_id: str, **fields: Any) -> None:
        """Fill in a record opened before its answer was known (a planned cut that did not come)."""
        for rec in self._outages:
            if rec.get("question_id") == question_id:
                rec.update(fields)
                self._save_later()
                return

    async def add_log(self, at: datetime, kind: str, text: str, why: str | None = None) -> None:
        entry: dict[str, Any] = {"at": at, "kind": kind, "text": text}
        if why:
            entry["why"] = why
        # Kept in time order: a row may be dated back (Power back, when the grid came back).
        i = len(self._log)
        while i and self._log[i - 1]["at"] > at:
            i -= 1
        self._log.insert(i, entry)
        cutoff = at - LOG_KEEP
        self._log = [e for e in self._log if e["at"] >= cutoff]
        self._save_later()

    def outages(self, start: datetime, end: datetime) -> list[dict]:
        return [dict(r) for r in self._outages if start <= r["started"] < end]

    def log(self, start: datetime, end: datetime) -> list[dict]:
        return [dict(e) for e in self._log if start <= e["at"] < end]
