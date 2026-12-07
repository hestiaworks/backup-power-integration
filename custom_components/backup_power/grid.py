"""Grid detection from a device on a grid-only circuit. Pure: no Home Assistant imports."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from .const import (
    DEFAULT_GRID_UNDETECTABLE_MIN,
    DEFAULT_GRID_VOLTAGE_THRESHOLD,
    DEFAULT_LOSS_DEBOUNCE_S,
    DEFAULT_STARTUP_GRACE_MIN,
)

GridState = Literal["present", "lost", "unknown"]


@dataclass(frozen=True)
class GridInputs:
    grid_state: str | None  # None = entity missing
    grid_is_binary: bool
    voltage: float | None  # None = not picked or unavailable
    reference_state: str | None  # None = no reference device picked
    silent_since: datetime | None = None  # the device stopped answering direct asks (quickcheck.py)


@dataclass(frozen=True)
class GridReading:
    state: GridState
    since: datetime  # when the reported state last changed
    rebooted: bool  # present returned after a raw-lost run shorter than the debounce
    undetectable: bool


class GridDetector:
    """Turns raw device states into present / lost / unknown, with a loss debounce."""

    def __init__(
        self,
        started_at: datetime,
        debounce_s: int = DEFAULT_LOSS_DEBOUNCE_S,
        min_voltage: float = DEFAULT_GRID_VOLTAGE_THRESHOLD,
        undetectable_s: int = DEFAULT_GRID_UNDETECTABLE_MIN * 60,
        grace_s: int = DEFAULT_STARTUP_GRACE_MIN * 60,
    ) -> None:
        self._started_at = started_at
        self._debounce_s = debounce_s
        self._min_voltage = min_voltage
        self._undetectable_s = undetectable_s
        self._grace_s = grace_s
        self._raw: GridState = "unknown"
        self._raw_since = started_at
        self._state: GridState = "unknown"
        self._since = started_at
        self.present_since: datetime | None = None

    def configure(self, debounce_s: int, min_voltage: float, undetectable_s: int) -> None:
        """New thresholds from the settings; what was seen so far is kept."""
        self._debounce_s = debounce_s
        self._min_voltage = min_voltage
        self._undetectable_s = undetectable_s

    def device_says(self, inputs: GridInputs) -> GridState:
        """What the device's state in Home Assistant alone says, without the direct asks."""
        return self._raw_state(replace(inputs, silent_since=None))

    def _raw_state(self, inputs: GridInputs) -> GridState:
        if inputs.silent_since is not None:
            return "lost"
        if inputs.voltage is not None and inputs.voltage < self._min_voltage:
            return "lost"
        state = inputs.grid_state
        if inputs.grid_is_binary:
            if state == "on":
                return "present"
            if state == "off":
                return "lost"
            return "unknown"
        if state is None or state == "unknown":
            return "unknown"
        if state == "unavailable":
            if inputs.reference_state == "unavailable":
                return "unknown"  # the radio network is down, not the grid
            return "lost"
        return "present"

    def update(self, now: datetime, inputs: GridInputs) -> GridReading:
        raw = self._raw_state(inputs)
        in_grace = (now - self._started_at).total_seconds() < self._grace_s
        rebooted = False
        missed_cut_since: datetime | None = None
        if raw != self._raw:
            if self._raw == "lost" and raw == "present" and not in_grace:
                run = (now - self._raw_since).total_seconds()
                if run < self._debounce_s:
                    # a blip: only a reboot if we were reporting present
                    rebooted = self._state == "present"
                elif self._state != "lost":
                    # a real cut that no update saw: report it before present
                    missed_cut_since = self._raw_since + timedelta(
                        seconds=self._debounce_s
                    )
            self._raw = raw
            self._raw_since = now

        if missed_cut_since is not None:
            new: GridState = "lost"
        elif in_grace:
            new = "unknown"
        elif raw == "lost":
            if inputs.silent_since is not None:
                new = "lost"  # the unanswered asks were the wait: the device is gone since the first
            elif (now - self._raw_since).total_seconds() >= self._debounce_s:
                new = "lost"
            else:
                new = self._state  # not lost yet: keep what we reported
        elif raw == "unknown" and self._state != "unknown" and (now - self._raw_since).total_seconds() < self._undetectable_s:
            # The device can't be read for a moment (a Zigbee hiccup, the radio restarting): what it
            # last said still holds, until it has been unreadable long enough to count as undetectable.
            new = self._state
        else:
            new = raw

        if new != self._state:
            self._state = new
            quiet = inputs.silent_since if new == "lost" and not in_grace else None
            self._since = missed_cut_since or quiet or now

        if self._state != "present":
            self.present_since = None
        elif self.present_since is None or rebooted:
            self.present_since = now

        clock = max(self._raw_since, self._started_at + timedelta(seconds=self._grace_s))
        undetectable = (
            not in_grace
            and raw == "unknown"
            and (now - clock).total_seconds() >= self._undetectable_s
        )
        return GridReading(self._state, self._since, rebooted, undetectable)
