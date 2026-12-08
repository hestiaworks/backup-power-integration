"""Checking settings from the page before they are saved."""

from __future__ import annotations

import math
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .asking import PHONE_ALERTS
from .store import _DETAIL_ENTITIES, _DEVICE_ENTITIES, default_settings

_MINUTES = ("refresh_min", "lead_min", "keep_answer_min", "off_wait_min", "off_answer_min", "back_answer_min", "back_after_min",
            "steady_grid_min", "grid_undetectable_min", "startup_grace_min")
_RANGES: dict[str, tuple[float, float]] = {
    **{k: (1, 240) for k in _MINUTES},
    "keep_after_min": (0, 60),  # 0: at once, as before 0.5.3
    "stale_hours": (1, 72), "loss_debounce_s": (0, 600), "grid_voltage_threshold": (0, 400),
    "charge_start_below": (0, 100), "charge_stop_at": (0, 100), "topup_hours": (0, 24),
    "battery_hot_c": (-40, 100), "battery_cold_c": (-40, 100), "battery_health_pct": (0, 100),
    "near_removed_every_min": (1, 60), "doubt_min": (1, 60), "timer_reset_min": (5, 720),
    "quick_every_s": (10, 300), "quick_draw_w": (10, 500), "command_verify_s": (1, 60), "command_tries": (1, 5),  # at most ~10 min under the pass lock
}
_BOOLS = ("use_schedule", "back_ask", "off_ask", "charge_wait_ac", "ask_ha", "ask_panels", "ask_keep", "manage_charging", "quick_check", "quick_on_draw",
          "near_checks", "cloud_recheck", "timer_reset")


_SOLVER_URL = re.compile(r"^https?://[A-Za-z0-9._\-\[\]:]+(:\d{1,5})?(/v1)?/?$")


def _number(v: Any, lo: float, hi: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi


_MANUAL_KEYS = {"id", "name", "area", "value", "unit"}
_MANUAL_MAX = {"w": 3000, "kwh_month": 2200, "kwh_year": 26000}  # each about 3 kW on average


def _manual_ok(v: Any) -> bool:
    """What's drawing: devices on plain sockets of the battery line, added by hand."""
    if not isinstance(v, list) or len(v) > 50:
        return False
    ids = set()
    for m in v:
        if not isinstance(m, dict) or set(m) != _MANUAL_KEYS:
            return False
        if not (isinstance(m["id"], str) and 0 < len(m["id"]) <= 40 and m["id"] not in ids):
            return False
        ids.add(m["id"])
        if not (isinstance(m["name"], str) and 0 < len(m["name"].strip()) <= 60):
            return False
        if not (m["area"] is None or (isinstance(m["area"], str) and len(m["area"]) <= 60)):
            return False
        if m["unit"] not in _MANUAL_MAX or not _number(m["value"], 0, _MANUAL_MAX[m["unit"]]):
            return False
    return True


def _draws_ok(v: Any) -> bool:
    """What's drawing: id (a device's, or a model's) → {"on": W or None, "off": W or None}."""
    return isinstance(v, dict) and len(v) <= 300 and all(
        isinstance(k, str) and 0 < len(k) <= 200 and isinstance(f, dict) and set(f) <= {"on", "off"}
        and all(x is None or _number(x, 0, 3000) for x in f.values()) for k, f in v.items())


def _hidden_ok(v: Any) -> bool:
    return isinstance(v, list) and len(v) <= 300 and len(set(map(str, v))) == len(v) and all(
        isinstance(x, str) and 0 < len(x) <= 200 for x in v)


def validate_settings(hass: HomeAssistant, s: dict[str, Any], changed) -> dict[str, str]:
    known = default_settings()
    reg = er.async_get(hass)
    errors: dict[str, str] = {}

    def bad(key: str) -> None:
        errors.setdefault(key, f"invalid:{key}")

    for key in changed:
        v = s[key]
        if key not in known:
            bad(key)
        elif key in _RANGES:
            if not _number(v, *_RANGES[key]):
                bad(key)
        elif key in _DEVICE_ENTITIES + _DETAIL_ENTITIES:
            if v is not None and (not isinstance(v, str) or (
                    hass.states.get(v) is None and reg.async_get(v) is None)):
                bad(key)
        elif key in _BOOLS:
            if not isinstance(v, bool):
                bad(key)
        elif key == "manual_devices":
            if not _manual_ok(v):
                bad(key)
        elif key in ("draws", "model_draws"):
            if not _draws_ok(v):
                bad(key)
        elif key == "hidden":
            if not _hidden_ok(v):
                bad(key)
        elif key == "phone_alert":
            if v not in PHONE_ALERTS:
                bad(key)
        elif key == "charge_ac_kept":
            if v not in ("anyway", "wait"):
                bad(key)
        elif key in ("keep_answer", "off_answer", "back_answer"):
            if v not in ("keep", "off"):
                bad(key)
        elif key == "flaresolverr_url":
            if not isinstance(v, str) or (v != "" and not _SOLVER_URL.match(v)):
                bad(key)
        elif key in ("city", "street", "house"):
            if not isinstance(v, str):
                bad(key)
        elif key == "phones":
            if not isinstance(v, list) or not all(isinstance(p, str) and p for p in v):
                bad(key)
        elif key == "panels":  # "all" (new panels too), or the device ids of the panels that are asked
            if v != "all" and not (isinstance(v, list) and all(isinstance(p, str) and p for p in v)):
                bad(key)
        elif key == "capacity_wh":
            if v is not None and not _number(v, 1, 1_000_000):
                bad(key)
    if not errors:
        if s["charge_start_below"] >= s["charge_stop_at"]:
            bad("charge_start_below" if "charge_start_below" in changed else "charge_stop_at")
        if s["battery_cold_c"] >= s["battery_hot_c"]:
            bad("battery_cold_c" if "battery_cold_c" in changed else "battery_hot_c")
    return errors
