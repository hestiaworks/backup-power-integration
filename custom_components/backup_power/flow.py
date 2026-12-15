"""The outage flow: when the battery's AC output goes on or off, and when to ask.

Pure: no Home Assistant imports, no I/O, no clock reads. The coordinator passes
`now` in, executes the returned actions in list order, and stores `snapshot()`.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal, Union

from .const import (
    DEFAULT_BACK_ANSWER,
    DEFAULT_BACK_ANSWER_MIN,
    DEFAULT_BACK_ASK,
    DEFAULT_ASK_KEEP,
    DEFAULT_DOUBT_MIN,
    DEFAULT_KEEP_ANSWER,
    DEFAULT_KEEP_ANSWER_MIN,
    DEFAULT_LEAD_MIN,
    DEFAULT_OFF_ANSWER,
    DEFAULT_OFF_ANSWER_MIN,
    DEFAULT_OFF_WAIT_MIN,
    DEFAULT_BACK_AFTER_MIN,
    DEFAULT_KEEP_AFTER_MIN,
    DEFAULT_OFF_ASK,
    DEFAULT_TIMER_RESET,
    DEFAULT_TIMER_RESET_MIN,
    EVENT_OUTAGE_STARTED,
    EVENT_RESTORED,
)
from .grid import GridReading
from .volyn import Window

PLANNED_SLACK = timedelta(minutes=30)  # the operator's times shift 20-30 min
AFTER_RESTORE_CLEAR = timedelta(minutes=60)  # no cut this soon → AC may go off
RETRY_EVERY = timedelta(minutes=2)  # a failed AC command is tried again this often
NOTICE_ON_BATTERY = "running_on_battery"
RECHECK_WAIT = timedelta(seconds=90)  # after asking the battery's cloud again, its answer is in by then
RECHECK_FRESH = timedelta(minutes=5)  # a recheck this recent still counts: not asked again

Answer = Literal["keep", "off"]


class State(StrEnum):
    STANDBY = "standby"
    ARMED = "armed"
    WAITING_FOR_CUT = "waiting_for_cut"
    ASKING_KEEP = "asking_keep"
    ASKING_OFF = "asking_off"
    ASKING_BACK = "asking_back"  # the power is back: "turn AC off?"
    ON_BATTERY = "on_battery"
    RESTORING = "restoring"


@dataclass
class FlowSettings:
    use_schedule: bool = True
    lead_min: int = DEFAULT_LEAD_MIN
    keep_answer_min: int = DEFAULT_KEEP_ANSWER_MIN
    keep_default: Answer = DEFAULT_KEEP_ANSWER
    no_cut_wait_min: int = DEFAULT_OFF_WAIT_MIN
    off_answer_min: int = DEFAULT_OFF_ANSWER_MIN
    off_default: Answer = DEFAULT_OFF_ANSWER
    # When the power comes back: the grid steady this long closes the outage and decides AC (its own
    # setting since 0.5.3; Charging's steady grid only decides charging).
    back_after_min: int = DEFAULT_BACK_AFTER_MIN
    # When the power goes: asked (or, not asking, keep_default applied) this long into the outage; 0 = at once.
    # Power back before then: nothing is switched.
    keep_after_min: int = DEFAULT_KEEP_AFTER_MIN
    # When a planned outage doesn't come: off, off_default applies at the time, nobody is asked.
    off_ask: bool = DEFAULT_OFF_ASK
    back_ask: bool = DEFAULT_BACK_ASK  # off: back_default applies once the grid is steady, nobody is asked
    back_answer_min: int = DEFAULT_BACK_ANSWER_MIN
    back_default: Answer = DEFAULT_BACK_ANSWER
    ask_keep: bool = DEFAULT_ASK_KEEP  # off: keep_default applies when the power goes, nobody is asked
    doubt_min: int = DEFAULT_DOUBT_MIN  # AC reading off by itself is trusted after this (no cloud recheck)
    timer_reset: bool = DEFAULT_TIMER_RESET  # switch AC off and on while waiting, so its own timer never ends it
    timer_reset_min: int = DEFAULT_TIMER_RESET_MIN


@dataclass
class Question:
    id: str
    kind: Literal["keep", "off"]
    asked_at: datetime
    deadline: datetime
    default: Answer
    reason: str = "no_cut"  # an "off" question: "no_cut" (the cut didn't come), "removed" (taken off the schedule) or "back" (the power came back)


@dataclass
class OutageNote:
    started: datetime
    planned: bool
    ac_off_by_module: bool = False
    decision: str | None = None
    answered_by: str | None = None
    level_at_start: float | None = None
    planned_start: datetime | None = None  # the schedule window this cut belongs to, resolved at its start
    not_asked: bool = False  # AC went off by the keep answer with asking switched off


# --- actions, executed by the coordinator in list order ----------------------


@dataclass(frozen=True)
class AcOn:
    reason: str


@dataclass(frozen=True)
class AcOff:
    reason: str


@dataclass(frozen=True)
class Ask:
    question: Question


@dataclass(frozen=True)
class CloseQuestion:
    id: str
    result: Literal["keep", "off", "cancelled"]
    by: str | None


@dataclass(frozen=True)
class NotAsked:
    """Asking is off and the default applied: the power went (reason "outage", keep_default), or a planned
    outage didn't come or was taken off the schedule ("no_cut" / "removed", off_default; its window given)."""

    result: Answer
    reason: str = "outage"
    start: datetime | None = None
    end: datetime | None = None


@dataclass(frozen=True)
class StopRetry:
    """Keep AC on: a failing off with no question to close (after_restore) was dropped."""

    reason: str
    by: str | None


@dataclass(frozen=True)
class WriteNote:
    note: OutageNote | None


@dataclass(frozen=True)
class RecordOutage:
    started: datetime
    ended: datetime
    planned: bool
    ac_kept_on: bool
    answered_by: str | None
    approximate: bool
    level_at_start: float | None
    level_at_end: float | None
    planned_start: datetime | None = None
    not_asked: bool = False


@dataclass(frozen=True)
class FireEvent:
    event_type: str
    data: dict = field(hash=False)


@dataclass(frozen=True)
class Notice:
    key: str
    data: dict = field(hash=False)


@dataclass(frozen=True)
class AcAlreadyOff:
    """A planned window closed without asking: AC read off since it was turned on (window start, end).

    `removed`: it closed because the window was taken off the schedule (else: the cut didn't come)."""
    start: datetime | None
    end: datetime | None
    removed: bool = False


@dataclass(frozen=True)
class Recheck:
    """Ask the battery's cloud for a fresh reading: "off" (AC read off by itself) or "before_ask"."""
    reason: str


@dataclass(frozen=True)
class ResetTimer:
    """Switch AC off and on again: the battery's own AC timeout starts over (grid present)."""
    minutes_on: int


Action = Union[AcOn, AcOff, Ask, CloseQuestion, NotAsked, StopRetry, WriteNote, RecordOutage, FireEvent, Notice,
               AcAlreadyOff, Recheck, ResetTimer]

WindowKey = tuple[str, str]  # (start, end) isoformat


def _key(w: Window) -> WindowKey:
    return (w.start.isoformat(), w.end.isoformat())


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class Flow:
    """Planned cuts, the keep / off questions, and the restore."""

    def __init__(self, settings: FlowSettings, snapshot: dict | None = None) -> None:
        self.settings = settings
        self.state = State.STANDBY
        self.since: datetime | None = None
        self.question: Question | None = None
        self.note: OutageNote | None = None
        self._armed: WindowKey | None = None  # the window AC was turned on for
        self._done: set[WindowKey] = set()  # windows never to arm again
        self._keep_until: datetime | None = None  # "keep" to "turn AC off?"
        self._present_since: datetime | None = None
        self._turned_on: bool = False  # the module switched AC on for the window
        self._seen_on: bool = False  # AC read on since arming (lagging entity)
        self._pending_off: str | None = None  # AC off decided while AC unknown
        self._pending_until: datetime | None = None  # a "no_cut" off expires here
        self._off_failed: bool = False  # the pending off is a retry of a failed command
        self._pending_here: bool = False  # the pending off was decided in this run (not carried over)
        self._on_failed: bool = False  # the planned AC on failed: tried again until the window ends
        self._on_retry_at: datetime | None = None
        self._on_retried: bool = False  # a retried planned AC on is out: its success is watched
        self._grid: str | None = None  # last grid state read in this run (None: not yet)
        self._approx: bool = False  # a carried note met an unknown grid at boot: its end was not seen
        self._retry_at: datetime | None = None  # not before this
        self._off_qid: str | None = None  # the question whose "off" is being carried out
        self._off_by: str | None = None  # who answered it (None: nobody)
        self._returned_at: datetime | None = None  # first return after the loss
        self._ac: bool | None = None  # last AC reading
        self._doubt_until: datetime | None = None  # AC read off by itself: nothing decided on it before this
        self._off_trusted: bool = False  # that off reading held through the doubt
        self._checked_at: datetime | None = None  # the battery's cloud was last asked again
        self._on_since: datetime | None = None  # AC on (so the battery's own timer running) since
        self.recheck_ready: bool = False  # set before each step: a cloud recheck can be asked for now
        if snapshot:
            self._load(snapshot)

    # --- public ---------------------------------------------------------------

    def step(
        self,
        now: datetime,
        grid: GridReading,
        ac_on: bool | None,
        level: float | None,
        windows: list[Window],
    ) -> list[Action]:
        self._ac = ac_on
        self._grid = grid.state
        acts: list[Action] = []
        if grid.state == "present":
            if self._present_since is None:
                self._present_since = grid.since
            if grid.rebooted:
                self._present_since = now  # the steady wait starts again
            acts += self._grid_present(now, ac_on, level, windows)
            acts += self._timer_reset(now, ac_on)
        elif grid.state == "lost":
            self._present_since = None
            self._approx = False  # the outage is seen live after all
            self._returned_at = None
            self._on_failed, self._on_retry_at, self._on_retried = False, None, False  # nothing to turn on
            acts += self._grid_lost(now, grid, ac_on, level, windows)
        else:
            self._present_since = None  # steady means continuously present
        acts += self._flush_pending_off(now, ac_on, grid)
        if self.question is not None and now >= self.question.deadline and not (
            self.question.reason == "back" and grid.state != "present"
        ):  # "power is back": only decided on a grid read present, never on a hiccup that may be a new cut
            acts += self._apply(now, self.question.default, None)
        return acts

    def _flush_pending_off(self, now: datetime, ac_on: bool | None, grid: GridReading) -> list[Action]:
        reason = self._pending_off
        if reason is None:
            return []
        stale = (
            self.note is None
            if reason == "outage"
            else self.state is not State.STANDBY
            or (self._pending_until is not None and now >= self._pending_until)
        )
        if stale:
            self._clear_pending()
            return []
        if ac_on is False:
            self._clear_pending()  # off already, or the owner switched it: never fought
            return []
        if ac_on is None:
            return []
        if reason == "outage" and grid.state != "lost":
            return []  # the grid is back: AC stays on; dropped when the outage closes
        if reason == "after_restore" and grid.state != "present":
            return []  # HA may be on the battery again: only with the grid read present
        if self._off_failed and self._retry_at is not None and now < self._retry_at:
            return []
        until, here = self._pending_until, self._pending_here
        self._clear_pending()
        acts = self._ac_off(reason)
        self._pending_until = until  # should this off fail again, it still expires
        self._pending_here = here
        return acts

    def _clear_pending(self) -> None:
        self._pending_off = None
        self._pending_until = None
        self._off_failed = False
        self._retry_at = None
        self._pending_here = False

    def ac_off_failed(self, now: datetime, reason: str) -> list[Action]:
        """The AC off command failed: keep the decision and try again later."""
        self._pending_off = reason
        self._off_failed = True
        self._pending_here = True
        self._retry_at = now + RETRY_EVERY
        if self.note is None:
            return []
        self.note.ac_off_by_module = False  # until an off succeeds
        return [self._write()]

    def ac_on_failed(self, now: datetime) -> list[Action]:
        """The planned AC on failed: tried again every 2 min until the window ends."""
        if self.state in (State.ARMED, State.WAITING_FOR_CUT):
            self._on_failed = True
            self._on_retry_at = now + RETRY_EVERY
        return []

    def retry_now(self) -> None:
        """The battery answers again: a failed command may be retried at once."""
        self._retry_at = None
        self._on_retry_at = None

    @property
    def retrying(self) -> bool:
        return self._off_failed and self._pending_off is not None

    @property
    def off_retry_reason(self) -> str | None:
        """Why the failing off was decided: outage, no_cut or after_restore."""
        return self._pending_off if self.retrying else None

    @property
    def on_retrying(self) -> bool:
        return self._on_failed

    @property
    def off_question_id(self) -> str | None:
        """The question whose "off" is being carried out (kept while retried)."""
        return self._off_qid

    @property
    def off_answered_by(self) -> str | None:
        return self._off_by

    def answer(
        self,
        now: datetime,
        question_id: str | None,
        answer: Answer,
        by: str,
        ac_on: bool | None = None,
        grid: GridReading | None = None,
    ) -> list[Action]:
        """`ac_on`, `grid`: the readings now (an answer may come before the first step after a restart)."""
        if ac_on is not None:
            self._ac = ac_on
        if grid is not None:
            self._grid = grid.state
        if self.question is not None and self.question.id == question_id:
            return self._apply(now, answer, by, hold=self._grid != "lost")
        if (
            answer == "keep"
            and self.retrying
            and self._pending_off in ("no_cut", "after_restore")
            and question_id in (None, self._off_qid)
        ):
            # the off keeps failing; Keep AC on drops it and leaves AC as it is
            reason, qid = self._pending_off, self._off_qid
            self._clear_pending()
            self._off_qid = self._off_by = None
            return [CloseQuestion(qid, "keep", by)] if qid else [StopRetry(reason, by)]
        if (
            question_id is None
            and answer == "keep"
            and self.note is not None
            and self.retrying
            and self._pending_off == "outage"
            and self._off_qid is None
        ):
            # an unasked off keeps failing: Keep AC on stops it, with no question to close
            self._keep(by)
            self.note.not_asked = False
            self._go(State.ON_BATTERY, now)
            return [self._write()]
        if (
            answer == "keep"
            and question_id is not None
            and self.note is not None
            and self.retrying
            and self._pending_off == "outage"
            and question_id == self._off_qid
        ):
            # the off keeps failing; the owner stops it without cutting HA's power
            self._keep(by)
            self._go(State.ON_BATTERY, now)
            return [CloseQuestion(question_id, "keep", by), self._write()]
        return []

    def _keep(self, by: str | None) -> None:
        """AC stays on for this outage: nothing may still be trying to turn it off."""
        self.note.decision = "keep"
        self.note.answered_by = by
        self._keep_until = None
        self._clear_pending()
        self._off_qid = self._off_by = None

    def boot(
        self,
        now: datetime,
        grid: GridReading,
        ac_on: bool | None,
        level: float | None,
        windows: list[Window] | None = None,
    ) -> list[Action]:
        """Called once after the startup grace, before the first `step`."""
        self._ac = ac_on
        self._grid = grid.state
        acts: list[Action] = []
        if self.note is not None and grid.state == "unknown":
            self._approx = True  # should the grid first read present, the end was not seen
        if self.note is not None and grid.state == "present":
            # HA was off for this outage: it ended some time before now
            if self.question is not None:
                acts.append(CloseQuestion(self.question.id, "cancelled", None))
                self.question = None
            if ac_on is False:
                acts += self._close_outage(now, now, level, True, windows or [])
                self._go(State.STANDBY, now)
                return acts
            self._back_unseen(now)
            return acts
        if self.question is not None and self.question.kind == "off" and grid.state == "lost":
            # the planned cut came while HA was down: the question is moot
            back = self.question.reason == "back"
            acts.append(CloseQuestion(self.question.id, "cancelled", None))
            self.question = None
            self._go(State.STANDBY if back else State.WAITING_FOR_CUT, now)
        if self.question is not None:
            if now >= self.question.deadline:
                acts += self._apply(now, self.question.default, None)
            return acts  # otherwise the countdown simply resumes
        if self.state is State.ON_BATTERY and self.note is not None and self.note.decision == "keep":
            return acts  # already accepted: nothing to repeat
        if self._pending_off is not None and self._pending_here:
            # decided in this run (answered during the startup grace): carried out by the steps
            return acts
        if self.note is not None and self._pending_off == "outage" and grid.state != "present":
            # An outage off still pending (failed or held) and HA is up: HA runs on the
            # battery's AC, so AC is on — someone turned it back on. Never turn it off again.
            self._keep(None)
            self._go(State.ON_BATTERY, now)
            acts.append(self._write())
            acts.append(Notice(NOTICE_ON_BATTERY, {"level": level}))
            return acts
        if grid.state == "lost" and ac_on is True:
            # Option A: someone turned AC on while HA was down → keep it on.
            # With a failed off still pending, that someone switched it off and on again.
            if self.note is None:
                acts += self._open_note(grid, level, windows or [])
            self._keep(self.note.answered_by if self.note.decision == "keep" else None)
            self._go(State.ON_BATTERY, now)
            acts.append(self._write())
            acts.append(Notice(NOTICE_ON_BATTERY, {"level": level}))
        return acts

    def snapshot(self) -> dict:
        q, n = self.question, self.note
        return {
            "state": self.state.value,
            "since": _iso(self.since),
            "question": None
            if q is None
            else {
                "id": q.id,
                "kind": q.kind,
                "asked_at": q.asked_at.isoformat(),
                "deadline": q.deadline.isoformat(),
                "default": q.default,
                "reason": q.reason,
            },
            "note": None
            if n is None
            else {
                "started": n.started.isoformat(),
                "planned": n.planned,
                "ac_off_by_module": n.ac_off_by_module,
                "decision": n.decision,
                "answered_by": n.answered_by,
                "level_at_start": n.level_at_start,
                "planned_start": _iso(n.planned_start),
                "not_asked": n.not_asked,
            },
            "armed": list(self._armed) if self._armed else None,
            "done": sorted([list(k) for k in self._done]),
            "keep_until": _iso(self._keep_until),
            "present_since": _iso(self._present_since),
            "turned_on": self._turned_on,
            "seen_on": self._seen_on,
            "pending_off": self._pending_off,
            "pending_until": _iso(self._pending_until),
            "off_failed": self._off_failed,
            "retry_at": _iso(self._retry_at),
            "off_qid": self._off_qid,
            "off_by": self._off_by,
            "returned_at": _iso(self._returned_at),
            "on_failed": self._on_failed,
            "on_retry_at": _iso(self._on_retry_at),
            "on_retried": self._on_retried,
            "approx": self._approx,
            "doubt_until": _iso(self._doubt_until),
            "off_trusted": self._off_trusted,
            "checked_at": _iso(self._checked_at),
            "on_since": _iso(self._on_since),
        }

    # --- grid present ---------------------------------------------------------

    def _grid_present(self, now, ac_on, level, windows) -> list[Action]:
        acts: list[Action] = []
        if self.note is not None and self._approx and self.state is not State.RESTORING:
            # carried over a restart and never seen lost: it ended some time before now
            if self.question is not None:
                acts.append(CloseQuestion(self.question.id, "cancelled", None))
                self.question = None
            if ac_on is False:
                acts += self._close_outage(now, now, level, True, windows)
                self._go(State.STANDBY, now)
                return acts
            self._back_unseen(now)
        if self.note is not None and self.state is not State.RESTORING:
            if self.question is not None:
                acts.append(CloseQuestion(self.question.id, "cancelled", None))
                self.question = None
            self._go(State.RESTORING, now)
            self._returned_at = self._present_since
        st = self.state
        if st is State.RESTORING:
            if now - self._present_since >= timedelta(minutes=self.settings.back_after_min):
                turned_on = self._turned_on
                ended = self._returned_at or self._present_since
                acts += self._close_outage(ended, now, level, self._approx, windows)
                self._go(State.STANDBY, now)
                after = self._arm(now, ac_on, windows)
                if not after and self._should_off_after_restore(now, ac_on, windows, turned_on):
                    after = self._after_restore(now)
                acts += after
            return acts
        if st is State.ASKING_BACK:
            return acts + self._asking_back(now, ac_on, windows)
        if ac_on is True:
            self._seen_on = True
            self._doubt_until, self._off_trusted = None, False
            if self._armed is not None and self._on_since is None:
                self._on_since = now
        if st is State.STANDBY:
            return acts + self._arm(now, ac_on, windows)
        if st in (State.ARMED, State.WAITING_FOR_CUT, State.ASKING_OFF) and ac_on is False and self._seen_on:
            # AC reads off after it was on: by hand, the battery's own timeout, or its cloud reporting
            # late (3 Dec: wrong for 35 min). Never switched back on, but the outage is still waited
            # for; while it reads off there is nothing to ask, and once the "turn AC off?" moment
            # comes (or the window ends, or it is taken off the schedule) the window closes quietly.
            # 4 Dec: the cloud said off for 5 min, then on again — so an off reading is first doubted:
            # nothing is decided on it until it holds (90 s after asking the cloud again, else doubt_min).
            if not self._off_trusted:
                if self._doubt_until is None:
                    acts += self._start_doubt(now)
                if now < self._doubt_until:
                    return acts
                self._off_trusted, self._doubt_until, self._on_since = True, None, None
            start, end = self._armed_times()
            if self.question is not None:
                acts.append(CloseQuestion(self.question.id, "cancelled", None))
                self.question = None
            listed = not self.settings.use_schedule or any(w.start.isoformat() == self._armed[0] for w in windows) \
                if self._armed is not None else True
            ask_at = None if start is None else start + timedelta(minutes=self.settings.no_cut_wait_min)
            if not listed or (ask_at is not None and now >= ask_at) or (end is not None and now >= end):
                if listed:
                    self._window_done()
                else:
                    self._armed = None  # put back on the schedule later, it is armed again
                self._go(State.STANDBY, now)
                return acts + [AcAlreadyOff(start, end, not listed)]
            waiting = start is None or now >= start
            if st is State.ASKING_OFF or (st is State.ARMED and waiting):
                self._go(State.WAITING_FOR_CUT if waiting else State.ARMED, now)
            return acts
        if self.settings.use_schedule and self._armed is not None:
            listed = any(w.start.isoformat() == self._armed[0] for w in windows)
            q = self.question
            if (st in (State.ARMED, State.WAITING_FOR_CUT) and not listed and ac_on is True
                    and self._keep_until is None and not self._on_failed):
                # taken off the schedule: asked now, as there is no planned start left to wait for
                if self._hold_for_check(now, acts):
                    return acts
                acts += self._ask_off(now, "removed")
                return acts
            if st is State.ASKING_OFF and q is not None and q.reason == "removed" and listed:
                # put back on the schedule: the question goes and the window is waited for again
                acts.append(CloseQuestion(q.id, "cancelled", None))
                self.question = None
                start, _ = self._armed_times()
                self._go(State.ARMED if now < start else State.WAITING_FOR_CUT, now)
                return acts
        start, end = self._armed_times()
        if st is State.ARMED and start is not None and now >= start:
            self._go(State.WAITING_FOR_CUT, now)
            st = self.state
        if self._on_failed and st in (State.ARMED, State.WAITING_FOR_CUT) and end is not None and now >= end:
            # the planned on never worked: AC is off and the window is over, nothing to ask
            self._window_done()
            self._go(State.STANDBY, now)
            return acts
        if self._on_retried and ac_on is True:
            # a retried on worked at last; too late for "turn AC off?": AC stays as it is
            self._on_retried = False
            wait = timedelta(minutes=self.settings.no_cut_wait_min)
            if st is State.WAITING_FOR_CUT and end is not None and now > end - wait:
                self._keep_until = end
        if self._on_failed:
            if ac_on is True or st not in (State.ARMED, State.WAITING_FOR_CUT) or (
                end is not None and now >= end
            ):
                self._on_failed, self._on_retry_at = False, None  # on, moved on, or too late
            else:
                if ac_on is False and (self._on_retry_at is None or now >= self._on_retry_at):
                    self._on_failed, self._on_retry_at = False, None  # set again if this fails too
                    acts.append(AcOn("planned"))
                    self._on_retried = True
                return acts  # AC is not on: nothing to ask about turning it off
        if st is State.WAITING_FOR_CUT:
            if self._keep_until is not None:
                if now >= self._keep_until:
                    self._window_done()
                    self._go(State.STANDBY, now)  # AC left as it is
            elif start is not None and now >= start + timedelta(
                minutes=self.settings.no_cut_wait_min
            ) and not self._hold_for_check(now, acts):
                acts += self._ask_off(now, "no_cut")
        return acts

    def _start_doubt(self, now: datetime) -> list[Action]:
        if self._checked_at is not None and now - self._checked_at < RECHECK_FRESH:
            self._doubt_until = max(now, self._checked_at + RECHECK_WAIT)  # just asked: its answer counts
            return []
        if self.recheck_ready:
            self._checked_at = now
            self._doubt_until = now + RECHECK_WAIT
            return [Recheck("off")]
        self._doubt_until = now + timedelta(minutes=self.settings.doubt_min)
        return []

    def _hold_for_check(self, now: datetime, acts: list[Action]) -> bool:
        """Before "Turn AC off?": the cloud is asked once whether AC is really on. True while its answer is due."""
        if self._checked_at is not None and now - self._checked_at < RECHECK_FRESH:
            return now < self._checked_at + RECHECK_WAIT
        if not self.recheck_ready:
            return False
        self._checked_at = now
        acts.append(Recheck("before_ask"))
        return True

    def _timer_reset(self, now: datetime, ac_on: bool | None) -> list[Action]:
        """While a planned cut is waited for with the grid there, AC carries nothing, so the battery's own
        timeout would end it before the cut: switched off and on again every timer_reset_min."""
        s = self.settings
        if not s.timer_reset or self.state not in (State.ARMED, State.WAITING_FOR_CUT) or self._armed is None:
            return []
        if ac_on is not True or self._on_since is None or self._on_failed or self._doubt_until is not None:
            return []
        if now - self._on_since < timedelta(minutes=s.timer_reset_min):
            return []
        minutes = round((now - self._on_since).total_seconds() / 60)
        self._on_since = now
        return [ResetTimer(minutes)]

    def _arm(self, now, ac_on, windows) -> list[Action]:
        if not self.settings.use_schedule or ac_on is None:
            return []
        lead = timedelta(minutes=self.settings.lead_min)
        due = sorted(
            (w for w in windows if w.start - lead <= now < w.end and not self._is_done(w)),
            key=lambda w: w.start,
        )
        if not due:
            return []
        self._armed = _key(due[0])
        self._clear_pending()
        self._on_failed, self._on_retry_at, self._on_retried = False, None, False
        self._keep_until = None
        self._turned_on = not ac_on
        self._seen_on = ac_on
        self._on_since = now
        self._doubt_until, self._off_trusted = None, False
        self._go(State.ARMED, now)
        return [] if ac_on else [AcOn("planned")]

    def _is_done(self, w: Window) -> bool:
        """Handled already. The same start is the same window: the site often moves only the end."""
        start = w.start.isoformat()
        return any(k[0] == start for k in self._done)

    def _back_unseen(self, now: datetime) -> None:
        """The power came back while HA was down, and AC is (or may be) on.

        15 Dec 2026: the grid's return blinked the reserve line and restarted HA; closing the outage
        at boot skipped "When the power comes back", so AC stayed on and charging started beside it.
        Now it goes the usual way: the grid steady from this run's first present read, then AC
        decided. The end is recorded as when HA first saw the grid, marked approximate. A restart
        during that wait keeps the end already found.
        """
        if self.state is not State.RESTORING or self._returned_at is None:
            self._approx = True
            self._returned_at = now
        self._present_since = now
        self._go(State.RESTORING, now)

    def _should_off_after_restore(self, now, ac_on, windows, turned_on) -> bool:
        """AC the module turned on for the outage, still on, and no planned cut near: it may go off."""
        return bool(turned_on and ac_on) and not self._cut_near(now, windows)

    def _cut_near(self, now, windows) -> bool:
        return self.settings.use_schedule and any(
            w.start - AFTER_RESTORE_CLEAR <= now < w.end and not self._is_done(w)
            for w in windows
        )

    def _after_restore(self, now) -> list[Action]:
        """Asked, or the answer applied at once with nobody asked."""
        if self.settings.back_ask:
            return [self._ask(now, "off", "back")]
        if self.settings.back_default == "keep":
            return []
        self._off_qid = self._off_by = None
        return [AcOff("after_restore")]

    def _asking_back(self, now, ac_on, windows) -> list[Action]:
        """"Turn AC off?" with the power back: moot once AC reads off or a planned cut comes near."""
        if ac_on is True and not self._cut_near(now, windows):
            return []
        if ac_on is None:
            return []
        acts: list[Action] = [CloseQuestion(self.question.id, "cancelled", None)]
        self.question = None
        self._go(State.STANDBY, now)
        if ac_on:
            acts += self._arm(now, ac_on, windows)
            self._turned_on = self._armed is not None  # still the module's own on, from the outage
        return acts

    # --- grid lost ------------------------------------------------------------

    def _grid_lost(self, now, grid, ac_on, level, windows) -> list[Action]:
        acts: list[Action] = []
        if self.state is State.ASKING_OFF:
            acts.append(CloseQuestion(self.question.id, "cancelled", None))
            self.question = None
            self._go(State.WAITING_FOR_CUT, now)
        if self.state is State.ASKING_BACK:
            acts.append(CloseQuestion(self.question.id, "cancelled", None))
            self.question = None
            self._go(State.STANDBY, now)
        if self.note is None:
            acts += self._open_note(grid, level, windows)
        st = self.state
        if st in (State.ASKING_KEEP, State.ON_BATTERY):
            return acts
        if st is State.RESTORING:
            if self.note.decision == "keep":
                self._go(State.ON_BATTERY, now)
                return acts
            self._go(State.STANDBY, now)
        if ac_on is None:
            return acts  # hold until the battery reads again
        if ac_on and self.note.decision is None:
            if now - self.note.started < timedelta(minutes=self.settings.keep_after_min):
                return acts  # not yet: a cut shorter than this switches nothing
            acts += [self._ask(now, "keep")] if self.settings.ask_keep else self._not_asked(now)
        elif self.state is not State.STANDBY:
            self._go(State.STANDBY, now)  # AC is off: HA is alive anyway
        return acts

    def _open_note(self, grid, level, windows) -> list[Action]:
        started = grid.since
        planned = self.state in (State.ARMED, State.WAITING_FOR_CUT, State.ASKING_OFF) or any(
            w.start - PLANNED_SLACK <= started <= w.end + PLANNED_SLACK for w in windows
        )
        armed = self.armed_window[0] if self.armed_window else None
        matched = min((w.start for w in windows
                       if w.start - PLANNED_SLACK <= started <= w.end + PLANNED_SLACK),
                      key=lambda t: abs(t - started), default=None)
        self.note = OutageNote(started=started, planned=planned, level_at_start=level,
                               planned_start=(armed or matched) if planned else None)
        return [
            self._write(),
            FireEvent(EVENT_OUTAGE_STARTED, {"started": started.isoformat(), "planned": planned}),
        ]

    def _close_outage(self, ended, now, level, approximate, windows) -> list[Action]:
        n = self.note
        # HA was up through the outage only if AC stayed on (an off that never succeeded)
        kept = n.decision == "keep" or (not approximate and self._ac is True)
        used = (
            round(n.level_at_start - level, 1)
            if n.level_at_start is not None and level is not None
            else None
        )
        self._window_done()
        for w in windows:  # the window this cut belonged to is over
            if w.start - PLANNED_SLACK <= n.started <= w.end + PLANNED_SLACK:
                self._done.add(_key(w))
        self._done = {k for k in self._done if datetime.fromisoformat(k[1]) > now - timedelta(days=1)}
        self.note = None
        self._off_qid = self._off_by = None
        self._keep_until = None
        self._returned_at = None
        self._approx = False
        if self._pending_off == "outage":
            self._clear_pending()
        return [
            RecordOutage(n.started, ended, n.planned, kept, n.answered_by, approximate,
                         n.level_at_start, level, n.planned_start, n.not_asked),
            FireEvent(
                EVENT_RESTORED,
                {
                    "started": n.started.isoformat(),
                    "ended": ended.isoformat(),
                    "minutes_out": round((ended - n.started).total_seconds() / 60),
                    "planned": n.planned,
                    "ac_kept_on": kept,
                    "answered_by": n.answered_by,
                    "battery_used": used,
                    "approximate": approximate,
                },
            ),
            WriteNote(None),
        ]

    # --- questions --------------------------------------------------------------

    def _ask(self, now: datetime, kind: Literal["keep", "off"], reason: str = "no_cut") -> Ask:
        s = self.settings
        minutes, default = (
            (s.keep_answer_min, s.keep_default) if kind == "keep"
            else (s.back_answer_min, s.back_default) if reason == "back"
            else (s.off_answer_min, s.off_default)
        )
        self.question = Question(
            id=f"{kind}-{int(now.timestamp())}",
            kind=kind,
            asked_at=now,
            deadline=now + timedelta(minutes=minutes),
            default=default,
            reason=reason,
        )
        self._go(State.ASKING_KEEP if kind == "keep" else State.ASKING_BACK if reason == "back"
                 else State.ASKING_OFF, now)
        return Ask(self.question)

    def _apply(self, now: datetime, result: Answer, by: str | None, hold: bool = False) -> list[Action]:
        """`hold`: an outage off is only decided, and carried out by the steps while the grid reads lost."""
        q = self.question
        self.question = None
        acts: list[Action] = [CloseQuestion(q.id, result, by)]
        if q.kind == "keep":
            if result == "keep":
                self._keep(by)
                self._go(State.ON_BATTERY, now)
                return acts + [self._write()]
            self.note.decision = result
            self.note.answered_by = by
            self._off_qid, self._off_by = q.id, by
            self._go(State.STANDBY, now)
            if hold:
                # answered with the grid not read lost in this run (not booted yet, back, or
                # unknown): never turned off with the grid back
                self._pending_off = "outage"
                self._pending_here = True
                return acts + [self._write()]
            return acts + self._ac_off("outage")
        if q.reason == "back":
            self._go(State.STANDBY, now)
            if result == "keep":
                return acts
            self._off_qid, self._off_by = q.id, by
            if self._grid != "present":
                self._pending_off, self._pending_here = "after_restore", True  # carried out once it reads present
                return acts
            return acts + self._ac_off("after_restore")
        # "turn AC off?" — the planned cut did not come
        if result == "keep":
            _, self._keep_until = self._armed_times()
            self._go(State.WAITING_FOR_CUT, now)
            return acts
        _, end = self._armed_times()
        if q.reason == "removed":
            self._armed = None  # not done: put back on the schedule later, it is armed again
        else:
            self._window_done()
        self._go(State.STANDBY, now)
        self._off_qid, self._off_by = q.id, by
        acts += self._ac_off("no_cut")
        self._pending_until = end  # a held or failed "no_cut" off expires with the window
        return acts

    def _ask_off(self, now: datetime, reason: str) -> list[Action]:
        """"Turn AC off?" about a planned outage that didn't come (or was taken off the schedule); asking
        off: its default applies now, as a passed deadline would, with nobody asked."""
        if self.settings.off_ask:
            return [self._ask(now, "off", reason)]
        start, end = self._armed_times()
        told = NotAsked(self.settings.off_default, reason, start, end)
        if self.settings.off_default == "keep":
            self._keep_until = end
            self._go(State.WAITING_FOR_CUT, now)
            return [told]
        if reason == "removed":
            self._armed = None  # not done: put back on the schedule later, it is armed again
        else:
            self._window_done()
        self._go(State.STANDBY, now)
        self._off_qid = self._off_by = None
        acts: list[Action] = [told, *self._ac_off("no_cut")]
        self._pending_until = end  # a held or failed off expires with the window
        return acts

    def _not_asked(self, now: datetime) -> list[Action]:
        """Asking is off: the keep default applies as a passed deadline would, with nobody asked."""
        if self.settings.keep_default == "keep":
            self._keep(None)
            self._go(State.ON_BATTERY, now)
            return [NotAsked("keep"), self._write()]
        self.note.decision = "off"
        self.note.answered_by = None
        self.note.not_asked = True
        self._off_qid = self._off_by = None
        self._go(State.STANDBY, now)
        return [NotAsked("off"), *self._ac_off("outage")]

    def _ac_off(self, reason: str) -> list[Action]:
        """AC off; during an outage the note is written first (HA dies next)."""
        if self._ac is None:
            self._pending_off = reason
            self._pending_here = True
            return [self._write()] if self.note is not None else []
        acts: list[Action] = []
        if self.note is not None:
            self.note.ac_off_by_module = bool(self._ac)
            acts.append(self._write())
        if self._ac:
            acts.append(AcOff(reason))
        return acts

    # --- helpers ----------------------------------------------------------------

    def _write(self) -> WriteNote:
        return WriteNote(replace(self.note))  # a copy: later changes don't leak in

    def _go(self, state: State, now: datetime) -> None:
        if state is not self.state:
            self.state = state
            self.since = now

    @property
    def armed_window(self) -> tuple[datetime, datetime] | None:
        """The planned window being waited for (start, end), if any."""
        start, end = self._armed_times()
        return None if start is None else (start, end)

    def planned_off_at(self) -> datetime | None:
        """When this flow itself will turn AC off with the grid still there, if nobody answers; None when it won't.

        Only a planned cut that doesn't come has such an end: asked at start + wait, off at the answer deadline
        when no answer means off. "Keep on", an outage that ended with AC left on, and AC on by hand have none.
        """
        s = self.settings
        if self.state in (State.ASKING_OFF, State.ASKING_BACK) and self.question is not None:
            return self.question.deadline if self.question.default == "off" else None
        if self.state in (State.ARMED, State.WAITING_FOR_CUT) and self._keep_until is None and s.off_default == "off":
            start, _ = self._armed_times()
            return None if start is None else start + timedelta(
                minutes=s.no_cut_wait_min + (s.off_answer_min if s.off_ask else 0))
        return None

    def _armed_times(self) -> tuple[datetime | None, datetime | None]:
        if self._armed is None:
            return None, None
        return datetime.fromisoformat(self._armed[0]), datetime.fromisoformat(self._armed[1])

    def _window_done(self) -> None:
        if self._armed is not None:
            self._done.add(self._armed)
        self._armed = None
        self._keep_until = None
        self._seen_on = False
        self._turned_on = False
        self._on_failed, self._on_retry_at, self._on_retried = False, None, False
        self._doubt_until, self._off_trusted, self._on_since = None, False, None

    def _load(self, snap: dict) -> None:
        self.state = State(snap.get("state", State.STANDBY))
        self.since = _dt(snap.get("since"))
        q = snap.get("question")
        if q:
            self.question = Question(
                q["id"], q["kind"], _dt(q["asked_at"]), _dt(q["deadline"]), q["default"], q.get("reason", "no_cut")
            )
        n = snap.get("note")
        if n:
            self.note = OutageNote(
                _dt(n["started"]), n["planned"], n["ac_off_by_module"], n["decision"],
                n["answered_by"], n["level_at_start"], _dt(n.get("planned_start")),
                n.get("not_asked", False),
            )
        armed = snap.get("armed")
        self._armed = tuple(armed) if armed else None
        self._done = {tuple(k) for k in snap.get("done", [])}
        self._keep_until = _dt(snap.get("keep_until"))
        self._present_since = _dt(snap.get("present_since"))
        self._turned_on = bool(snap.get("turned_on", False))
        self._seen_on = bool(snap.get("seen_on", False))
        self._pending_off = snap.get("pending_off")
        self._pending_until = _dt(snap.get("pending_until"))
        self._off_failed = bool(snap.get("off_failed", False))
        self._retry_at = _dt(snap.get("retry_at"))
        self._off_qid = snap.get("off_qid")
        self._off_by = snap.get("off_by")
        self._returned_at = _dt(snap.get("returned_at"))
        self._on_failed = bool(snap.get("on_failed", False))
        self._on_retry_at = _dt(snap.get("on_retry_at"))
        self._on_retried = bool(snap.get("on_retried", False))
        self._approx = bool(snap.get("approx", False))
        self._doubt_until = _dt(snap.get("doubt_until"))
        self._off_trusted = bool(snap.get("off_trusted", False))
        self._checked_at = _dt(snap.get("checked_at"))
        self._on_since = _dt(snap.get("on_since"))
