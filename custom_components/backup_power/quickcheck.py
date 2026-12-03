"""Asking the grid device directly, so a cut shows before Zigbee2MQTT's own timer does. Pure.

A device that loses power says nothing: it goes quiet, and Zigbee2MQTT marks it unavailable
only after a minute or more of silence. While the battery's AC is on, Backup power asks the
grid device and the reference device for their state through Zigbee2MQTT — every 30 s, and
back to back while the battery gives more than 30 W. The grid device not answering twice in a
row, while the reference answers, means it has no power. Nobody answering means the radio
network, not the grid, and counts for nothing.

This only adds to the usual detection, it never replaces it: whatever the device's state in
Home Assistant says still counts, and without Zigbee2MQTT devices nothing is asked at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

CHECK_EVERY = timedelta(seconds=30)
REPLY_WAIT = timedelta(seconds=10)
DRAW_W = 30.0  # the battery giving more than this: ask again at once
MISSES = 2  # unanswered asks in a row that make a cut


@dataclass
class _Round:
    sent_at: datetime
    grid: bool = False  # the grid device answered
    reference: bool = False


class QuickCheck:
    def __init__(self, every_s: float = CHECK_EVERY.total_seconds(), draw_w: float | None = DRAW_W) -> None:
        self.configure(every_s, draw_w)
        self._round: _Round | None = None
        self._last_sent: datetime | None = None
        self._misses = 0
        self._first_miss: datetime | None = None
        self.silent_since: datetime | None = None  # the grid device stopped answering, since

    @property
    def waiting(self) -> datetime | None:
        """When the round now out ends, if one is."""
        return self._round.sent_at + REPLY_WAIT if self._round is not None else None

    def heard(self, who: str) -> None:
        """A message from "grid" or "reference" arrived."""
        if who == "grid":
            self._misses, self._first_miss, self.silent_since = 0, None, None
            if self._round is not None:
                self._round.grid = True
        elif self._round is not None:
            self._round.reference = True

    def configure(self, every_s: float, draw_w: float | None) -> None:
        """Settings › Devices: how often to ask, and the battery output that asks at once (None: never)."""
        self._every = timedelta(seconds=every_s)
        self._draw_w = None if draw_w is None else float(draw_w)

    def reset(self) -> None:
        self.__init__(self._every.total_seconds(), self._draw_w)

    def step(self, now: datetime, ac_on: bool | None, out_w: float | None, device_down: bool) -> bool:
        """Ends a round that has waited long enough; True when a new one should go out now.

        `device_down`: the device's own state in Home Assistant already reads as no grid
        (unavailable, off, low voltage), so the usual detection has it and asking would only
        fill Zigbee2MQTT's log. Not set by this check's own finding: a device that stopped
        answering is still asked, every 30 s, so it clears as soon as it answers again.
        """
        if self._round is not None and now - self._round.sent_at >= REPLY_WAIT:
            r, self._round = self._round, None
            if not r.grid:
                if r.reference:
                    self._misses += 1
                    self._first_miss = self._first_miss or r.sent_at
                    if self._misses >= MISSES:
                        self.silent_since = self._first_miss
                else:  # nobody answered: the radio network, not the grid
                    self._misses, self._first_miss = 0, None
        if self._round is not None:
            return False
        if ac_on is not True or device_down:
            return False
        drawing = self._draw_w is not None and out_w is not None and out_w > self._draw_w
        if self.silent_since is not None:
            gap = self._every  # already found: only watching for it to answer again
        else:
            gap = REPLY_WAIT if drawing or self._misses else self._every
        if self._last_sent is not None and now - self._last_sent < gap:
            return False
        self._round = _Round(now)
        self._last_sent = now
        return True
