"""Charger outlet rules. Pure: no Home Assistant imports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from .const import (
    DEFAULT_CHARGE_START_BELOW,
    DEFAULT_CHARGE_STOP_AT,
    DEFAULT_STEADY_GRID_MIN,
    DEFAULT_TOPUP_HOURS,
)
from .grid import GridReading
from .volyn import Window


@dataclass
class ChargeSettings:
    start_pct: float = DEFAULT_CHARGE_START_BELOW
    stop_pct: float = DEFAULT_CHARGE_STOP_AT
    steady_min: float = DEFAULT_STEADY_GRID_MIN
    topup_h: float = DEFAULT_TOPUP_HOURS


class Charging:
    """Decides when the charger outlet should switch; the coordinator does it."""

    def __init__(self, settings: ChargeSettings, snapshot: dict | None = None) -> None:
        self._s = settings
        snap = snapshot or {}
        last = snap.get("last_commanded")
        self._last: str | None = last if last in ("on", "off") else None
        self._override = bool(snap.get("override", False))
        prev = snap.get("prev_level")
        self._prev: float | None = float(prev) if prev is not None else None
        # the planned outage (its start) whose top-up already reached the stop level
        self._topped: str | None = snap.get("topped_for")
        # Charging is wanted but waits for the battery's AC to go off (see coordinator.charge_hold).
        self.waits_for_ac = False

    def commanded(self, state: Literal["on", "off"]) -> None:
        self._last = state

    def forget(self) -> None:
        """Home Assistant started again: what the outlet did meanwhile isn't known, so its state now is
        no sign of the owner's hand (8 Dec 2026: a 2-minute cut took Home Assistant down, the plug came
        back off, and that read as the owner turning it off). A hold set before stays."""
        self._last = None

    def snapshot(self) -> dict:
        return {
            "last_commanded": self._last,
            "override": self._override,
            "prev_level": self._prev,
            "topped_for": self._topped,
        }

    def step(
        self,
        now: datetime,
        grid: GridReading,
        present_since: datetime | None,
        level: float | None,
        outlet_on: bool | None,
        next_window: Window | None,
        ac_hold: bool = False,
    ) -> Literal["on", "off"] | None:
        s = self._s
        self.waits_for_ac = False
        prev_before = self._prev
        if level is not None:
            self._prev = level

        crossed = (
            level is not None
            and prev_before is not None
            and self._crossed(prev_before, level)
        )
        if grid.state == "lost":
            # outage: no manual inference until commanded()
            self._override = False
            self._last = None
        elif self._override and crossed:
            self._override = False
            self._last = None if outlet_on is None else ("on" if outlet_on else "off")
        elif outlet_on is None or grid.rebooted:
            # blip, or the grid plug (often the outlet itself) restarted: the returning state is not
            # a manual switch; a hold stays
            self._last = None

        if outlet_on is None or level is None:
            return None

        if not self._override and self._last is not None:
            if outlet_on != (self._last == "on"):
                self._override = True
        if self._override:
            return None

        start = s.start_pct
        topping = (
            next_window is not None
            and next_window.start - timedelta(hours=s.topup_h) <= now < next_window.start
        )
        if topping and self._topped != next_window.start.isoformat():
            start = s.stop_pct  # top up once: a battery reading a point lower after it stops is no reason to start again

        if level >= s.stop_pct:
            if topping:
                self._topped = next_window.start.isoformat()
            want = "off"
        elif level < start:
            steady = (
                grid.state == "present"
                and present_since is not None
                and now - present_since >= timedelta(minutes=s.steady_min)
            )
            if not steady:
                return None
            want = "on"
        else:
            return None

        if want == "on" and outlet_on:
            return None
        if want == "on" and ac_hold:
            self.waits_for_ac = True  # AC off and charging start together (owner, 8 Dec 2026)
            return None
        if want == "off" and not outlet_on:
            return None
        return want

    def _crossed(self, prev: float, level: float) -> bool:
        s = self._s
        return (prev >= s.start_pct and level < s.start_pct) or (
            prev < s.stop_pct and level >= s.stop_pct
        )
