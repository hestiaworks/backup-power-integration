"""Ties the pure modules to Home Assistant.

A 15 s tick and every state change of a picked entity ask for a pass; passes
run one at a time under a lock and changes that arrive meanwhile are folded
into a single rerun. A pass: the grid detector reads the grid device, the flow
steps (or boots, once, after the startup grace), its actions run strictly in
order, the charger rule runs, and `data` is rebuilt (see view.py for its keys).

AC commands run inside the pass: the note is saved before AC goes off, and a
failed command is handed back to the flow, which retries it (every 2 min, at
once when the battery answers again). Charger commands, schedule reads and
passes run as background tasks, so they never hold up Home Assistant's start.

The schedule is read every `refresh_min`, on a settings save and on
`check_schedule()`; `last_seen` is saved every minute.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later, async_track_state_change_event, async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import battery, energy
from .asking import CLOSE_TITLE, TEST_NOTIFICATION, AskTargets, Asker, panel_devices
from .charging import ChargeSettings, Charging
from .drawing import Knowledge, devices, gather, idle
from .flow import (
    AcAlreadyOff, AcOff, AcOn, Ask, CloseQuestion, FireEvent, Flow, FlowSettings, NotAsked, Notice, Question,
    Recheck, RecordOutage, ResetTimer, State, StopRetry, WriteNote,
)
from .grid import GridDetector, GridInputs, GridReading
from .problems import _duration
from .quickcheck import REPLY_WAIT, QuickCheck
from .schedule import Address, FetchResult, ScheduleKeeper, VolynSource, changes, next_check, removed_near
from .settings import validate_settings
from .store import _DETAIL_ENTITIES, _DEVICE_ENTITIES, BackupPowerStore, HistoryStore
from .view import (
    answer_log, ask_text, build_data, hm, iso, nobody_answered_off_log, question_kind, reachable,
    result_text, runtime_min, state_of, switch_of, to_float, watts_of,
)
from .volyn import Window
from .zigbee import ZigbeeLink, target_of

_LOGGER = logging.getLogger(__name__)

TICK = timedelta(seconds=15)
HEARTBEAT = timedelta(seconds=60)
GAP = timedelta(minutes=2)  # last_seen older than this at start: Home Assistant was off
_ON_OFF = ("on", "off")
RECHECK_GAP = timedelta(minutes=15)  # the battery's cloud is asked again at most this often

# Settings › Who is asked › Send a test question: asked like a real "keep" question, answered by
# the first copy, and never handed to the flow — nothing is switched, logged or counted.
TEST_PREFIX = "test-"
TEST_TTL = timedelta(minutes=10)
TEST_TITLE = "Test question"
TEST_MESSAGE = "Test — nothing will be switched. Keep the battery’s AC on?"
_ANSWER_TEXT = {"keep": "Keep on", "off": "Turn off"}


class TestRefused(Exception):
    """A test question can't go out now; `code` for the page, the message to show."""

    __test__ = False  # not a pytest class

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _test_idle() -> dict[str, Any]:
    return {"status": "idle", "sent_at": None, "answered_by": None, "answer": None, "answered_at": None}


def _stub(question_id: str, now: datetime) -> Question:
    """A closed question known only by its id (enough to clear and answer it on phones)."""
    return Question(question_id, question_kind(question_id), now, now, "off")


def _note_dict(note) -> dict | None:
    if note is None:
        return None
    d = asdict(note)
    d["started"] = note.started.isoformat()
    d["planned_start"] = note.planned_start.isoformat() if note.planned_start else None
    return d


# States where AC is on for a planned outage still to come: the top-up before it goes on regardless.
_AC_FOR_OUTAGE = (State.ARMED, State.WAITING_FOR_CUT, State.ASKING_KEEP, State.ON_BATTERY)


def charge_hold(state: State, ac: bool | None, s: dict) -> bool:
    """Whether charging waits for the battery's AC to go off (Settings › Charging).

    The grid back but not settled, or a question about turning AC off still waiting: wait, so AC off
    and charging start together. AC kept on (an answer, or turned on by hand) with the grid steady:
    as the owner chose. AC on for a planned outage still to come: never, the top-up goes on.
    """
    if not s.get("charge_wait_ac", True) or ac is not True or state in _AC_FOR_OUTAGE:
        return False
    if state in (State.RESTORING, State.ASKING_BACK, State.ASKING_OFF):
        return True
    return s.get("charge_ac_kept", "anyway") == "wait"


#: After the power comes back the schedule is read at once and once more this much later.
BACK_RECHECK = timedelta(minutes=15)


class BackupPowerCoordinator:
    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: BackupPowerStore, history: HistoryStore
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.store = store
        self.history = history
        now = dt_util.utcnow()
        self.started_at = now
        s = store.settings
        self.detector = GridDetector(now, grace_s=s["startup_grace_min"] * 60, **self._grid_kw())
        self.flow = Flow(self._flow_settings(), store.flow)
        self.charging = Charging(self._charge_settings(), store.charging)
        stale = timedelta(hours=s["stale_hours"])
        self.keeper = (
            ScheduleKeeper.from_dict({**store.schedule, "stale_after_s": stale.total_seconds()})
            if store.schedule else ScheduleKeeper(stale)
        )
        self.source = VolynSource(hass)
        self.asker = Asker(hass, self.answer)
        self.reading = GridReading("unknown", now, False, False)
        self.data: dict[str, Any] = {}
        self.booted = False
        self.problem_since: dict[str, datetime] = {}
        self.ac_idle_since: datetime | None = None  # AC on with almost nothing drawn, since
        self.unreachable_since: datetime | None = None
        self.battery_last_seen: datetime | None = None
        self.ha_off_gap_min: int | None = None
        self.diagnostics: list[str] = []
        self.last_seen_at_start = store.last_seen
        self.clean_stop_at_start = store.clean_stop
        self._command_failed_at: datetime | None = None
        self._schedule_fail_since: datetime | None = None
        self._off_failing = self.flow.retrying  # an AC off failed and the flow is retrying it
        self._on_failing = self.flow.on_retrying  # the planned AC on failed and is being retried
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._on_stop: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []
        self._watch: list[Callable[[], None]] = []
        self._refresh_unsub: Callable[[], None] | None = None
        self._near_unsub: Callable[[], None] | None = None  # the next extra read near a planned outage
        self._watched: list[Window] = []  # taken off near their start: read often until their old end
        self._rechecked_at: datetime | None = None  # the battery's Reconnect was last pressed
        self._last_read: datetime | None = None  # the schedule was last read (ok or not)
        self._reset_until: datetime | None = None  # a timer reset's off and on are ours until then
        self._tasks: set[asyncio.Task] = set()
        self._run_task: asyncio.Task | None = None
        self._dirty = False
        self._charger_task: asyncio.Task | None = None
        self._stopped = False
        self._saved: dict | None = None
        self.test: dict[str, Any] = _test_idle()  # what the page shows under Who is asked
        self._test_q: Question | None = None  # the test question waiting for an answer
        self._test_targets: AskTargets | None = None
        self._test_send: asyncio.Task | None = None  # the test's ask, still going out
        self.quick = QuickCheck(s["quick_every_s"], s["quick_draw_w"] if s["quick_on_draw"] else None)  # asking the grid device directly (quickcheck.py)
        self.quick_ready: dict[str, bool] = {"grid": False, "reference": False}  # both on Zigbee2MQTT?
        self.zigbee = ZigbeeLink(hass, self._heard)
        self._reply_unsub: Callable[[], None] | None = None
        self.drawing = Knowledge(store.extra.get("drawing"))  # what the battery carries (drawing.py)
        self.drawing_table: dict | None = None
        self._charge_waited = False  # charging waited for AC last pass (a "waits" line once per wait)
        self.problem_pending: dict = {}  # problems waiting out their hold (problems.held)
        self._ac_cmd: tuple[bool, datetime] | None = None  # our own AC command: (on?, expected by)
        self._device_down = False  # the grid device's own state read as no grid at the last pass

    # ---- settings → modules ---------------------------------------------------

    @property
    def settings(self) -> dict[str, Any]:
        return self.store.settings

    @property
    def charger_busy(self) -> bool:
        return self._charger_task is not None and not self._charger_task.done()

    def _grid_kw(self) -> dict[str, Any]:
        s = self.settings
        return {"debounce_s": s["loss_debounce_s"], "min_voltage": s["grid_voltage_threshold"],
                "undetectable_s": s["grid_undetectable_min"] * 60}

    def _flow_settings(self) -> FlowSettings:
        s = self.settings
        return FlowSettings(
            use_schedule=s["use_schedule"], lead_min=s["lead_min"],
            keep_answer_min=s["keep_answer_min"], keep_default=s["keep_answer"],
            no_cut_wait_min=s["off_wait_min"], off_answer_min=s["off_answer_min"],
            off_default=s["off_answer"], back_after_min=s["back_after_min"],
            keep_after_min=s["keep_after_min"], off_ask=s["off_ask"],
            back_ask=s["back_ask"], back_answer_min=s["back_answer_min"], back_default=s["back_answer"],
            ask_keep=s["ask_keep"],
            doubt_min=s["doubt_min"], timer_reset=s["timer_reset"], timer_reset_min=s["timer_reset_min"],
        )

    def _charge_settings(self) -> ChargeSettings:
        s = self.settings
        return ChargeSettings(s["charge_start_below"], s["charge_stop_at"], s["steady_grid_min"], s["topup_hours"])

    def _targets(self) -> AskTargets:
        s = self.settings
        chosen = s["panels"]
        if chosen != "all":  # a panel removed since it was ticked drops out here; the saved choice is not rewritten
            present = {d.id for d in panel_devices(self.hass)}
            chosen = [p for p in chosen if p in present]
        return AskTargets(list(s["phones"]), bool(s["ask_ha"]), bool(s["ask_panels"]), s["phone_alert"],
                          None if chosen == "all" else chosen)

    def _address(self) -> Address | None:
        s = self.settings
        parts = [str(s.get(k) or "").strip() for k in ("city", "street", "house")]
        return Address(*parts) if all(parts) else None

    def windows(self) -> list[Window]:
        return self.keeper.windows() if self.settings["use_schedule"] else []

    def next_window(self, now: datetime) -> Window | None:
        return next((w for w in self.windows() if w.end > now), None)

    def schedule_stale_since(self, now: datetime) -> datetime | None:
        if not self.settings["use_schedule"] or self._address() is None:
            return None
        good = self.keeper.last_good()
        if good is not None:
            return good.fetched_at if self.keeper.stale(now) else None
        since = self._schedule_fail_since
        if since is not None and now - since >= timedelta(hours=self.settings["stale_hours"]):
            return since
        return None

    # ---- life cycle -------------------------------------------------------------

    async def async_start(self) -> None:
        self.asker.async_start()
        # a test notification left from before a restart has nothing waiting behind it
        await self.asker.dismiss(TEST_NOTIFICATION)
        self._watch_entities()
        self._unsubs += [
            async_track_time_interval(self.hass, self._tick, TICK),
            async_track_time_interval(self.hass, self._heartbeat, HEARTBEAT),
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._on_ha_stop),
        ]
        self._schedule_refresh()
        if self._address() is not None:
            self._spawn(self.check_schedule())
        await self._run()

    def _cancel_timers(self) -> None:
        for unsub in self._unsubs + self._watch:
            unsub()
        self._unsubs, self._watch = [], []
        if self._refresh_unsub is not None:
            self._refresh_unsub()
            self._refresh_unsub = None
        if self._near_unsub is not None:
            self._near_unsub()
            self._near_unsub = None
        if self._reply_unsub is not None:
            self._reply_unsub()
            self._reply_unsub = None
        self.zigbee.stop()

    async def async_stop(self) -> None:
        self._stopped = True
        self._cancel_timers()
        self.asker.async_stop()
        for task in list(self._tasks):
            task.cancel()
        self._listeners.clear()
        for closer in list(self._on_stop):
            closer()
        self._on_stop.clear()
        await self._save_all(last_seen=True)
        await self.history.async_flush()

    async def _on_ha_stop(self, _event: Event) -> None:
        self._stopped = True
        self._cancel_timers()
        for task in list(self._tasks):
            task.cancel()
        self.store.clean_stop = True
        await self._save_all(last_seen=True)
        await self.history.async_flush()

    def _watch_entities(self) -> None:
        for unsub in self._watch:
            unsub()
        ids = sorted({e for e in (self.settings.get(k) for k in _DEVICE_ENTITIES + _DETAIL_ENTITIES) if e})
        self._watch = [async_track_state_change_event(self.hass, ids, self._changed)] if ids else []

    def next_read_at(self, now: datetime) -> datetime | None:
        """When the schedule is read next: the regular read or an extra one near a planned outage."""
        if not self.settings["use_schedule"] or self._refresh_unsub is None:
            return None
        step = timedelta(minutes=self.settings["refresh_min"])
        start = getattr(self, "_refresh_from", None) or now
        regular = start + step * (int((now - start) / step) + 1)
        near = getattr(self, "_near_at", None)
        return min(regular, near) if near is not None and near > now else regular

    def _schedule_refresh(self) -> None:
        if self._refresh_unsub is not None:
            self._refresh_unsub()
            self._refresh_unsub = None
        if self.settings["use_schedule"] and not self._stopped:
            self._refresh_from = dt_util.utcnow()  # the regular reads fall every refresh_min from here
            self._refresh_unsub = async_track_time_interval(
                self.hass, self._refresh_tick, timedelta(minutes=self.settings["refresh_min"])
            )

    @callback
    def _spawn(self, coro, name: str = "backup_power") -> asyncio.Task | None:
        """Tracked, so unloading cancels it; background, so Home Assistant's start never waits on it."""
        if self._stopped:
            coro.close()
            return None
        task = self.hass.async_create_background_task(coro, name, eager_start=False)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @callback
    def _request_run(self) -> None:
        """At most one pass waiting: changes during a pass fold into one rerun."""
        if self._run_task is not None and not self._run_task.done():
            self._dirty = True
            return
        self._run_task = self._spawn(self._run_loop())

    async def _run_loop(self) -> None:
        while True:
            self._dirty = False
            await self._run()
            if not self._dirty or self._stopped:
                return

    @callback
    def _changed(self, event: Event) -> None:
        if event.data.get("entity_id") == self.settings.get("ac_entity"):
            old, new = event.data.get("old_state"), event.data.get("new_state")
            if new is not None and new.state in _ON_OFF:
                self._command_failed_at = None  # the battery reads again
                if old is None or old.state not in _ON_OFF:
                    self.flow.retry_now()  # back from unavailable: a failed off goes now
                elif old.state != new.state:
                    self._ac_moved(new.state == "on")
        self._request_run()

    @callback
    def _ac_moved(self, on: bool) -> None:
        """AC switched between on and off: logged when Backup power didn't do it."""
        now = dt_util.utcnow()
        if self._reset_until is not None and now <= self._reset_until:
            return  # the timer reset's own off and on: logged where it was done
        cmd = self._ac_cmd
        if cmd is not None and cmd[0] == on and now <= cmd[1]:
            self._ac_cmd = None  # ours: logged where it was done
            return
        if on:
            why = "By its app or by hand — or its cloud reporting late"
        else:
            why = "By its app, its own AC timeout or by hand — or its cloud reporting late"
            w = self.flow.armed_window
            if w is not None and self.flow.state.value in ("armed", "waiting_for_cut", "asking_off"):
                why += f" · still waiting for the {hm(w[0])}–{hm(w[1])} outage; not switched back on"
        self._spawn(self._log(now, f"Battery AC turned {'on' if on else 'off'} — not by Backup power", why, "Battery"))

    @callback
    def _heard(self, who: str) -> None:
        found = self.quick.silent_since is not None
        self.quick.heard(who)
        if found and who == "grid":
            self._request_run()  # the grid device answers again

    @callback
    def _reply_due(self, _now) -> None:
        self._reply_unsub = None
        self._request_run()

    async def _ask_directly(self, now: datetime, inputs: GridInputs, ac: bool | None) -> None:
        """The extra, faster check of quickcheck.py: only when both devices are Zigbee2MQTT ones."""
        s = self.settings
        self.quick_ready = {"grid": target_of(self.hass, s.get("grid_entity")) is not None,
                            "reference": target_of(self.hass, s.get("reference_entity")) is not None}
        self.quick.configure(s["quick_every_s"], s["quick_draw_w"] if s["quick_on_draw"] else None)
        if not s["quick_check"] or not await self.zigbee.resolve(s.get("grid_entity"), s.get("reference_entity")):
            if not s["quick_check"]:
                self.zigbee.stop()
            self.quick.reset()
            return
        down = self.detector.device_says(inputs) == "lost"
        if self._device_down and not down:
            self.quick.reset()  # back in Home Assistant: whatever it said before no longer holds
        self._device_down = down
        was = self.quick.silent_since
        if self.quick.step(now, ac, watts_of(state_of(self.hass, s, "power_out_entity")), down):
            await self.zigbee.ask()  # a failed send ends as a round nobody answered
        if was is None and self.quick.silent_since is not None:
            _LOGGER.info("Backup power: the grid device stopped answering at %s while the reference answers",
                         self.quick.silent_since.isoformat())
        due = self.quick.waiting
        if due is not None and self._reply_unsub is None and not self._stopped:
            self._reply_unsub = async_call_later(
                self.hass, max(0.0, (due - now).total_seconds()) + 0.5, self._reply_due)

    @callback
    def _tick(self, _now) -> None:
        self._expire_test(dt_util.utcnow())
        self._request_run()

    async def _heartbeat(self, _now) -> None:
        self.store.last_seen = dt_util.utcnow()
        await self.store.async_save()

    @callback
    def _refresh_tick(self, _now) -> None:
        if self._address() is not None:
            self._spawn(self.check_schedule())

    @property
    def stopped(self) -> bool:
        return self._stopped

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)

        def remove() -> None:
            if update in self._listeners:
                self._listeners.remove(update)

        return remove

    @callback
    def async_on_stop(self, closer: Callable[[], None]) -> Callable[[], None]:
        """Called when the coordinator is stopped (the entry unloads): lets the page's subscriptions end."""
        self._on_stop.append(closer)

        def remove() -> None:
            if closer in self._on_stop:
                self._on_stop.remove(closer)

        return remove

    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    async def _save_all(self, last_seen: bool = False) -> None:
        self.store.flow = self.flow.snapshot()
        self.store.charging = self.charging.snapshot()
        self.store.schedule = self.keeper.as_dict()
        if last_seen:
            self.store.last_seen = dt_util.utcnow()
        self._saved = {"flow": self.store.flow, "charging": self.store.charging, "schedule": self.store.schedule}
        await self.store.async_save()

    # ---- one pass -------------------------------------------------------------------

    def _grid_inputs(self) -> GridInputs:
        s = self.settings
        eid = s.get("grid_entity")
        st, ref = state_of(self.hass, s, "grid_entity"), state_of(self.hass, s, "reference_entity")
        return GridInputs(
            grid_state=st.state if st is not None else None,
            grid_is_binary=bool(eid) and eid.startswith("binary_sensor."),
            voltage=to_float(state_of(self.hass, s, "grid_voltage_entity")),
            reference_state=ref.state if ref is not None else None,
        )

    async def _run(self) -> None:
        async with self._lock:
            if self._stopped:
                return
            now = dt_util.utcnow()
            s = self.settings
            inputs = self._grid_inputs()
            await self._ask_directly(now, inputs, switch_of(self.hass, s, "ac_entity"))
            was = self.reading.state
            self.reading = self.detector.update(now, replace(inputs, silent_since=self.quick.silent_since))
            if not s.get("grid_entity"):
                self.reading = replace(self.reading, undetectable=False)  # nothing picked yet
            if was == "lost" and self.reading.state == "present" and s["use_schedule"] and self._address() is not None:
                # The provider often corrects the schedule after a cut ends early (11 Dec 2026): read it
                # now, and once more BACK_RECHECK later (_plan_near).
                self._back_at = now
                self._spawn(self.check_schedule())
            level = to_float(state_of(self.hass, s, "level_entity"))
            ac = switch_of(self.hass, s, "ac_entity")
            self.flow.recheck_ready = self._recheck_ready(now)
            if not self.booted:
                if now - self.started_at >= timedelta(minutes=s["startup_grace_min"]):
                    await self._boot(now, ac, level)
            else:
                prev = self.flow.question
                await self._execute(self.flow.step(now, self.reading, ac, level, self.windows()), prev)
                self._charge(now, level)
            await self._close_stale_charge(now)
            if self._off_failing and not self.flow.retrying:
                self._off_failing = False  # abandoned, kept on, or the outage closed
                self.store.extra.pop("nobody_answered_held", None)
            if self._on_failing and not self.flow.on_retrying and self.flow.state.value not in ("armed", "waiting_for_cut"):
                self._on_failing = False  # the window ended or was left
            self._drawing(now)
            self._update_data(now)
            snap = {"flow": self.flow.snapshot(), "charging": self.charging.snapshot(),
                    "schedule": self.keeper.as_dict()}
            if snap != self._saved:
                await self._save_all()
        self._notify()

    def _drawing(self, now: datetime) -> None:
        """What's drawing: during an outage with AC on, who the battery carries, learned as it goes;
        otherwise what the devices known to be on the battery line draw now. Both carry the Devices
        view's list, where the owner sets the draws."""
        s = self.settings
        battery = {s.get(k) for k in ("ac_entity", "level_entity", *_DETAIL_ENTITIES)} - {None}
        left_out: list[dict] = []
        try:
            devs = gather(self.hass, battery, left_out)
        except Exception:  # noqa: BLE001 - only a view: the outage handling goes on without it
            _LOGGER.exception("Backup power: reading the devices for What's drawing failed")
            return
        figs = (s.get("draws") or {}, s.get("model_draws") or {}, s.get("manual_devices") or [], s.get("hidden") or [])
        if self.reading.state != "lost" or switch_of(self.hass, s, "ac_entity") is not True:
            if self.drawing_table is not None and self.drawing_table.get("mode") == "outage":
                self.drawing.end_outage()
            table = idle(self.drawing, devs, *figs)
        else:
            out_w = watts_of(state_of(self.hass, s, "power_out_entity"))
            self.drawing.observe(now, self.reading.since, devs, out_w)
            table = self.drawing.table(now, self.reading.since, devs, out_w, *figs)
        self.drawing_table = {**table, **devices(self.drawing, devs), "left_out": left_out}
        snap = self.drawing.snapshot()
        if self.store.extra.get("drawing") != snap:
            self.store.extra["drawing"] = snap
            self._spawn(self.store.async_save())

    async def _boot(self, now: datetime, ac: bool | None, level: float | None) -> None:
        self.booted = True
        self.charging.forget()  # the outlet's state now says nothing of the owner's hand
        last = self.last_seen_at_start
        if last is not None and self.flow.note is None and self.started_at - last > GAP:
            self.ha_off_gap_min = round((self.started_at - last).total_seconds() / 60)
            self.diagnostics.append(f"Home Assistant was off {self.ha_off_gap_min} min")
        prev = self.flow.question
        await self._execute(self.flow.boot(now, self.reading, ac, level, self.windows()), prev)
        self.store.clean_stop = False
        await self._save_all()

    async def _execute(self, acts: list, prev: Question | None) -> None:
        questions = {prev.id: prev} if prev is not None else {}
        pending: CloseQuestion | None = None
        not_asked = False  # the off below is the default applied unasked, logged with it
        for i, a in enumerate(acts):
            try:
                now = dt_util.utcnow()
                if isinstance(a, Ask):
                    questions[a.question.id] = a.question
                    await self._ask(now, a.question)
                elif isinstance(a, CloseQuestion):
                    q = questions.get(a.id) or _stub(a.id, now)
                    questions[a.id] = q
                    await self._closed(now, a, q)
                    if any(isinstance(b, (AcOn, AcOff)) for b in acts[i + 1:]):
                        pending = a  # the result depends on whether AC actually switches
                    else:
                        await self._close(a, q, None)
                elif isinstance(a, NotAsked):
                    not_asked = True
                    what = "keeping AC on" if a.result == "keep" else "turning AC off"
                    if a.reason == "outage":
                        await self._log(now, "Power went out", f"Not asked, as set — {what}", "Grid")
                    else:
                        await self._no_cut_not_asked(now, a, what)
                elif isinstance(a, WriteNote):
                    self.store.note = _note_dict(a.note)
                    await self._save_all()
                elif isinstance(a, StopRetry):
                    self.store.extra.pop("nobody_answered_held", None)
                    await self._log(now, "You kept AC on", f"Answered on {a.by}" if a.by else None, "You")
                elif isinstance(a, (AcOn, AcOff)):
                    was_retry = self._off_failing
                    try:
                        ok = await self._switch_ac(now, a)
                    except Exception as err:  # noqa: BLE001 - the decision stands: retried like a refusal
                        _LOGGER.exception("Backup power: switching AC failed")
                        ok = False
                        await self._command_failed(dt_util.utcnow(), a, str(err) or type(err).__name__,
                                                   was_retry if isinstance(a, AcOff) else self._on_failing)
                    if not ok and not_asked and not was_retry and isinstance(a, AcOff) and self.flow.retrying:
                        # nobody was asked, so no question carries the failure to the phones
                        await self.asker.notice(CLOSE_TITLE, "Couldn’t turn AC off · trying again every 2 min",
                                                self._targets())
                    if ok and pending is None and not was_retry and not not_asked and isinstance(a, AcOff) \
                            and a.reason in ("outage", "no_cut"):
                        await self._log_held_off(dt_util.utcnow(), a.reason)
                    if pending is not None:
                        q, on = questions[pending.id], isinstance(a, AcOn)
                        if ok and not on and pending.by is None and pending.result == "off":
                            await self._log(dt_util.utcnow(), *nobody_answered_off_log(
                                q.kind, self.settings["off_wait_min"], reason=q.reason))
                        await self._close(pending, q, None if ok else on)
                        pending = None
                elif isinstance(a, RecordOutage):
                    await self._record(now, a)
                elif isinstance(a, FireEvent):
                    self.hass.bus.async_fire(a.event_type, a.data)
                    restored = a.event_type.endswith("restored")
                    why = f"Grid steady for {self.settings['back_after_min']} min" if restored else "Power went out"
                    await self._log(now, f"{a.event_type} fired", why, "Event")
                elif isinstance(a, Notice):
                    await self._notice(a)
                elif isinstance(a, AcAlreadyOff):
                    await self._already_off(now, a)
                elif isinstance(a, Recheck):
                    await self._recheck(now, a)
                elif isinstance(a, ResetTimer):
                    await self._reset_timer(now, a)
            except Exception:  # noqa: BLE001 - one failing action must not drop a later AcOff
                _LOGGER.exception("Backup power: action %s failed", a)
        if pending is not None:
            await self._close(pending, questions[pending.id], None)

    async def _already_off(self, now: datetime, a: AcAlreadyOff) -> None:
        """A window closed without asking: logged, and kept in Outages as taken off / didn't come."""
        what = "the planned outage" if a.start is None else f"the {hm(a.start)}–{hm(a.end)} outage"
        if a.removed:
            why = f"{what[0].upper()}{what[1:]} was taken off the schedule; AC read off since it was turned on for it"
        else:
            why = f"It read off since it was turned on for {what}"
        await self._log(now, "Nothing to ask — AC is already off", why, "Schedule")
        known = a.start is not None and any(
            r.get("planned_start") == a.start for r in self.history.outages(a.start - timedelta(hours=1), a.end))
        if a.start is not None and not known:  # one row per window: an asked one already has its row
            await self.history.add_outage({
                "started": a.start, "ended": a.end, "planned": True, "no_cut": True, "ac_kept_on": False,
                "answered_by": None, "approximate": False, "level_at_start": None, "level_at_end": None,
                "minutes_out": 0, "decision": None, "planned_start": a.start, "was_off": True, "closed_at": now,
                **({"removed": True} if a.removed else {}),
            })

    def reconnect_entity(self) -> str | None:
        """The battery integration's Reconnect button: picked in Battery details, else found on the AC switch's device."""
        picked = self.settings.get("reconnect_entity")
        if picked:
            return picked
        ac = self.settings.get("ac_entity")
        reg = er.async_get(self.hass)
        entry = reg.async_get(ac) if ac else None
        if entry is None or entry.device_id is None:
            return None
        found = [e.entity_id for e in er.async_entries_for_device(reg, entry.device_id)
                 if e.domain == "button" and "reconnect" in e.entity_id and not e.disabled_by]
        return found[0] if len(found) == 1 else None

    def _recheck_ready(self, now: datetime) -> bool:
        if not self.settings["cloud_recheck"] or self.reconnect_entity() is None:
            return False
        return self._rechecked_at is None or now - self._rechecked_at >= RECHECK_GAP

    async def _recheck(self, now: datetime, a: Recheck) -> None:
        """Press the battery's Reconnect: its cloud sends every reading again (the flow waits 90 s for it)."""
        eid = self.reconnect_entity()
        if eid is None:
            return
        self._rechecked_at = now
        w = self.flow.armed_window
        what = "the planned outage" if w is None else f"the {hm(w[0])}–{hm(w[1])} outage"
        why = (f"AC read off by itself while waiting for {what}" if a.reason == "off"
               else "Before asking whether to turn AC off — is it really on?")
        await self._log(now, "Asked the battery’s cloud again", why, "Battery")
        try:
            await self.hass.services.async_call("button", "press", {"entity_id": eid}, blocking=False)
        except Exception as err:  # noqa: BLE001 - only a check: the flow decides on what it reads anyway
            _LOGGER.warning("Backup power: pressing %s failed: %s", eid, err)

    async def _reset_timer(self, now: datetime, a: ResetTimer) -> None:
        """Off and on again with the grid there: the battery's own AC timeout starts over."""
        s = self.settings
        if not s.get("ac_entity") or self.reading.state != "present":
            return
        w = self.flow.armed_window
        what = "the planned outage" if w is None else f"the {hm(w[0])}–{hm(w[1])} outage"
        tries, verify = s["command_tries"], s["command_verify_s"]
        self._reset_until = dt_util.utcnow() + timedelta(seconds=2 * (verify * tries + 60))
        self._ac_cmd = (False, dt_util.utcnow() + timedelta(seconds=verify * tries + 60))
        off = await battery.command(self.hass, s["ac_entity"], False, verify_s=verify, tries=tries)
        if not off.ok:
            await self._log(dt_util.utcnow(), "Couldn’t restart the battery’s AC timer", off.error, "Battery")
            return
        self._ac_cmd = (True, dt_util.utcnow() + timedelta(seconds=verify * tries + 60))
        on = await battery.command(self.hass, s["ac_entity"], True, verify_s=verify, tries=tries)
        done = dt_util.utcnow()
        if not on.ok:
            # AC is off now: retried every 2 min like a planned on, until the window ends
            await self._command_failed(done, AcOn("planned"), on.error, False)
            return
        await self._log(done, "Battery AC switched off and on again",
                        f"On {a.minutes_on} min while waiting for {what}; "
                        "its own timeout starts over", "Battery")

    async def _log_held_off(self, now: datetime, reason: str) -> None:
        """An off decided while AC read unknown went through later."""
        by = self.flow.off_answered_by
        if by is None:
            kind = "keep" if reason == "outage" else "off"
            await self._log(now, *nobody_answered_off_log(kind, self.settings["off_wait_min"]))
        else:
            await self._log(now, "Battery AC turned off — you chose off", f"Answered on {by}", "You")

    async def _ask(self, now: datetime, q: Question) -> None:
        title, message = ask_text(q)
        if q.kind == "off" and q.reason != "back":
            await self._record_no_cut(q)
        if q.kind == "keep":
            await self._log(now, "Power went out", "Asked whether to keep AC on", "Grid")
        elif q.reason == "back":
            await self._log(now, "Asked whether to turn AC off", "The power is back and the grid is steady", "Grid")
        elif q.reason == "removed":
            w = self.flow.armed_window
            what = "The planned outage" if w is None else f"The {hm(w[0])}–{hm(w[1])} outage"
            await self._log(now, "Asked whether to turn AC off", f"{what} was taken off the schedule", "Schedule")
        else:
            await self._log(now, "Asked whether to turn AC off",
                            f"The power is still on {self.settings['off_wait_min']} min after the planned start",
                            "Schedule")
        await self.asker.ask(q, title, message, self._targets())
        if self._test_q is not None:
            # a real question replaces a waiting test: its copies go, so only the real one is answered
            test = self._test_q
            self._test_q = None
            self._set_test(status="cancelled", reason="A real question was asked")
            self._spawn(self._close_test(test, "Test question cancelled — a real question was asked",
                                         self._test_send, self._test_targets))

    async def _no_cut_not_asked(self, now: datetime, a: NotAsked, what: str) -> None:
        """A planned outage that didn't come (or was taken off the schedule), with asking off: logged, and
        kept in Outages with the default as its decision, as an answered question's row is."""
        removed = a.reason == "removed"
        text = "The planned outage was taken off the schedule" if removed else "The planned outage didn’t come"
        await self._log(now, text, f"Not asked, as set — {what}", "Schedule")
        if a.start is None:
            return
        await self.history.add_outage({
            "started": a.start, "ended": a.end, "planned": True, "no_cut": True, "ac_kept_on": a.result == "keep",
            "answered_by": None, "approximate": False, "level_at_start": None, "level_at_end": None,
            "minutes_out": 0, "decision": a.result, "planned_start": a.start, "not_asked": True, "closed_at": now,
            **({"removed": True} if removed else {}),
        })

    async def _record_no_cut(self, q: Question) -> None:
        """A planned cut that did not come is a history record too (no minutes out), so the page can list it."""
        window = self.flow.armed_window
        if window is None:
            return
        start, end = window
        await self.history.add_outage({
            "started": start, "ended": end, "planned": True, "no_cut": True, "ac_kept_on": False,
            "answered_by": None, "approximate": False, "level_at_start": None, "level_at_end": None,
            "minutes_out": 0, "decision": None, "planned_start": start, "question_id": q.id,
            **({"removed": True} if q.reason == "removed" else {}),
        })

    async def _closed(self, now: datetime, a: CloseQuestion, q: Question) -> None:
        ex = self.store.extra
        if q.kind == "off" and a.result in ("keep", "off"):
            await self.history.update_outage(
                a.id, decision=a.result, ac_kept_on=a.result == "keep", answered_by=a.by, closed_at=now)
        if a.by is None and q.kind == "keep" and a.result == "off":
            ex["last_nobody_answered"] = now.isoformat()
            ex["last_nobody_answered_id"] = a.id
        if a.result == "keep":
            ex.pop("nobody_answered_held", None)  # a keep ends any retry
        await self._log(now, *answer_log(a, q.kind, self.settings["off_wait_min"], q.reason))

    async def _close(self, a: CloseQuestion, q: Question, failed_on: bool | None) -> None:
        ex = self.store.extra
        if failed_on is not None and ex.get("last_nobody_answered_id") == a.id:
            # AC stayed on, so Home Assistant did not go off with it (yet: a retry restores it)
            ex["nobody_answered_held"] = ex.pop("last_nobody_answered", None)
            ex.pop("last_nobody_answered_id", None)
        keep_action = failed_on is False and q.kind == "keep"  # stop the retry without cutting HA's power
        text, targets = result_text(a, failed_on), self._targets()
        await self.asker.close(q, text, targets, keep_action=keep_action)
        if failed_on is not None:
            # an off answered on a panel already cleared it there, so the failure goes out as a notice
            await self.asker.panel_notice(text, targets)

    async def _switch_ac(self, now: datetime, a: AcOn | AcOff) -> bool:
        on = isinstance(a, AcOn)
        s = self.settings
        retry = self._off_failing and not on
        if retry and a.reason == "outage":
            self.reading = self.detector.update(dt_util.utcnow(), self._grid_inputs())
            if self.reading.state != "lost":
                # the grid came back during this pass: AC stays on; dropped when the outage closes
                await self._execute(self.flow.ac_off_failed(dt_util.utcnow(), a.reason), None)
                return False
        if not on:
            await self._save_all()  # the note and the snapshot first: HA may lose power next
        if not s.get("ac_entity"):
            return False
        on_retry = on and self._on_failing
        self._ac_cmd = (on, dt_util.utcnow() + timedelta(seconds=s["command_verify_s"] * s["command_tries"] + 60))
        res = await battery.command(self.hass, s["ac_entity"], on,
                                    verify_s=s["command_verify_s"], tries=s["command_tries"])
        done = dt_util.utcnow()
        if not res.ok:
            await self._command_failed(done, a, res.error, retry or on_retry)
            return False
        self._command_failed_at = None
        self._on_failing = False
        if retry:
            await self._retry_worked(done)
        elif a.reason == "planned":
            w = self.next_window(now)
            why = "Planned outage" if w is None else (
                f"Planned outage {hm(w.start)}–{hm(w.end)} in "
                f"{max(0, round((w.start - now).total_seconds() / 60))} min"
            )
            await self._log(done, "Battery AC turned on", why, "Schedule")
        elif a.reason == "after_restore":
            r = self.reading
            since = f" since {hm(r.since)}" if r.state == "present" and r.since is not None else ""
            await self._log(done, "Battery AC turned off",
                            f"Grid steady for {s['back_after_min']} min{since} · no outage due within an hour", "Grid")
        return True

    async def _command_failed(self, done: datetime, a: AcOn | AcOff, error: str | None, retry: bool) -> None:
        """The battery did not follow: the problem shows, and the flow tries again."""
        on = isinstance(a, AcOn)
        self._command_failed_at = done
        self.unreachable_since = self.unreachable_since or done
        if not retry:
            await self._log(done, f"Couldn’t turn AC {'on' if on else 'off'}", error, "Battery")
        if on:
            self._on_failing = True
            await self._execute(self.flow.ac_on_failed(done), None)
        else:
            self._off_failing = True
            await self._execute(self.flow.ac_off_failed(done, a.reason), None)

    async def _retry_worked(self, now: datetime) -> None:
        """A failed off went through: say so, and send the result that was held back."""
        self._off_failing = False
        await self._log(now, "Battery AC turned off — after retrying", "The battery answers again", "Battery")
        ex = self.store.extra
        qid, by = self.flow.off_question_id, self.flow.off_answered_by
        held = ex.pop("nobody_answered_held", None)
        if held and qid is not None and by is None:
            ex["last_nobody_answered"], ex["last_nobody_answered_id"] = held, qid
        if qid is not None:
            text = result_text(CloseQuestion(qid, "off", by), None)
            targets = self._targets()
            await self.asker.close(_stub(qid, now), text, targets)
            # the question's copy on panels is already cleared, so its result goes out as a notice
            await self.asker.panel_notice(text, targets)
        await self._save_all()

    async def _record(self, now: datetime, a: RecordOutage) -> None:
        minutes = round((a.ended - a.started).total_seconds() / 60)
        if a.planned_start is not None:
            await self.history.drop_no_cut(a.planned_start)  # the cut came: it did not fail to come
        await self.history.add_outage({
            **asdict(a), "minutes_out": minutes, "decision": (self.store.note or {}).get("decision"),
        })
        if a.approximate:
            await self._log(a.ended, "Power back · Home Assistant started",
                            f"Out {_duration(minutes)}. Recorded from when Home Assistant stopped and started",
                            "Grid")
            return
        why = f"Out {_duration(minutes)}"
        if a.level_at_end is not None:
            why += f" · battery {a.level_at_end:g} %"
        # Dated when the grid came back, not when its steady wait ended (9 Dec 2026: back at 19:57,
        # logged at 20:02 beside AC off, so the wait looked skipped).
        await self._log(a.ended, "Power back", why, "Grid")

    async def _notice(self, a: Notice) -> None:
        level = a.data.get("level")
        runtime = runtime_min(self.hass, self.settings, level)
        parts = ["Running on battery", "AC on"]
        if level is not None:
            parts.append(f"{round(level)} %")
        if runtime is not None:
            parts.append(f"about {_duration(runtime)}")
        await self.asker.notice(CLOSE_TITLE, " · ".join(parts), self._targets())
        await self._log(dt_util.utcnow(), "Running on battery", "AC was on when Home Assistant started", "Grid")

    def _charge(self, now: datetime, level: float | None) -> None:
        """Decide under the lock; switch beside it, one command at a time."""
        s = self.settings
        eid = s.get("charger_entity")
        if not eid or self.charger_busy or not s.get("manage_charging", True):
            # Off: the outlet is the owner's (open charges still close when it goes off). While a
            # command is in flight, the outlet's state is ours, not the owner's.
            return
        w = self.next_window(now)
        hold = charge_hold(self.flow.state, switch_of(self.hass, s, "ac_entity"), s)
        want = self.charging.step(now, self.reading, self.detector.present_since, level,
                                  switch_of(self.hass, s, "charger_entity"), w, ac_hold=hold)
        waited, self._charge_waited = self._charge_waited, self.charging.waits_for_ac
        if self.charging.waits_for_ac and not waited and self.flow.state != State.RESTORING:
            # Said once per wait; the seconds between AC off going out and charging aren't worth a line.
            asked = self.flow.state in (State.ASKING_BACK, State.ASKING_OFF)
            self._spawn(self._log(now, "Charging waits for the battery’s AC to go off",
                                  ("A question about turning AC off is waiting" if asked else "AC is kept on")
                                  + ("" if level is None else f" · battery {level:g} %"), "Charging"))
        if want is None:
            return
        if want == "on" and w is not None and level is not None and level >= s["charge_start_below"]:
            why = f"Topping up before the {hm(w.start)} outage · battery {level:g} %"
        else:
            why = "Battery" + ("" if level is None else f" {level:g} %")
            if want == "on" and waited:
                why += " · the battery’s AC is off"
        self._charger_task = self._spawn(self._charger_command(eid, want, level, why), "backup_power charger")

    async def _charger_command(self, eid: str, want: str, level: float | None, why: str) -> None:
        s = self.settings
        try:
            res = await battery.command(self.hass, eid, want == "on",
                                        verify_s=s["command_verify_s"], tries=s["command_tries"])
            now = dt_util.utcnow()
            if not res.ok:
                await self._log(now, f"Couldn’t turn the charger outlet {want}", res.error, "Charging")
            elif want == "on":
                self.charging.commanded("on")
                await self._close_charge(now)  # one left open from before ends here
                self.store.extra["charge_open"] = {
                    "started": now.isoformat(), "reason": self._charge_reason(now, why)}
                await self._log(now, "Charging started", why, "Charging")
            else:
                self.charging.commanded("off")
                await self._close_charge(now)
                lvl = "" if level is None else f" at {level:g} %"
                await self._log(now, f"Charging stopped{lvl}", "Reached the stop level", "Charging")
        finally:
            self._charger_task = None
            if not self._stopped:
                self._request_run()

    def _charge_reason(self, now: datetime, why: str) -> str:
        """top_up before a planned outage; after_outage within 3 h of one ending; else the level rule."""
        if why.startswith("Topping up"):
            return "top_up"
        recent = self.history.outages(now - timedelta(days=1), now + timedelta(seconds=1))
        return "after_outage" if any(not r.get("no_cut") and now - r["ended"] <= timedelta(hours=3)
                                     for r in recent) else "level"

    async def _close_charge(self, ended: datetime) -> None:
        """Keep the open charge, ended at `ended`, with the energy it took if power in is picked."""
        opened = self.store.extra.pop("charge_open", None)
        if not opened:
            return
        started = dt_util.parse_datetime(opened["started"])
        if started is None:
            return
        ended = max(ended, started)
        kwh = None
        if self.settings.get("power_in_entity"):
            kwh = await energy.kwh(self.hass, self.settings["power_in_entity"], [(started, ended)])
            kwh = None if kwh is None else round(kwh, 3)
        await self.history.add_charge({"started": started, "ended": ended, "reason": opened["reason"], "kwh": kwh})
        await self.store.async_save()

    async def _close_stale_charge(self, now: datetime) -> None:
        """A charge is open but the outlet is off (or gone past the debounce): it ended when it went."""
        if "charge_open" not in self.store.extra or self.charger_busy:
            return
        st = state_of(self.hass, self.settings, "charger_entity")
        if st is None:
            if not self.settings.get("charger_entity"):
                await self._close_charge(now)
            return
        if st.state == "off":
            await self._close_charge(st.last_changed)
        elif st.state not in _ON_OFF and now - st.last_changed >= timedelta(seconds=self.settings["loss_debounce_s"]):
            await self._close_charge(st.last_changed)

    async def _log(self, at: datetime, text: str, why: str | None, kind: str) -> None:
        await self.history.add_log(at, kind, text, why)

    def _update_data(self, now: datetime) -> None:
        s = self.settings
        if not s.get("ac_entity"):
            self.unreachable_since = None
        elif reachable(self.hass, s) and self._command_failed_at is None:
            self.battery_last_seen = now
            self.unreachable_since = None
        elif self.unreachable_since is None and (self.booted or self._command_failed_at):
            self.unreachable_since = now  # entities come up late at start: not counted in the grace
        self.data = build_data(self, now)

    # ---- what the page and the services call ----------------------------------------------

    async def answer(self, question_id: str | None, answer: str, by: str) -> bool:
        if self._stopped or answer not in ("keep", "off"):
            return False
        if question_id is not None and question_id.startswith(TEST_PREFIX):
            return await self._test_answer(question_id, answer, by)  # never reaches the flow
        task = self._spawn(self._answer(question_id, answer, by))
        return False if task is None else await task

    async def _answer(self, question_id: str | None, answer: str, by: str) -> bool:
        async with self._lock:
            if self._stopped:
                return False
            prev = self.flow.question
            ac = switch_of(self.hass, self.settings, "ac_entity")  # an answer may come before the first step
            self.flow.recheck_ready = self._recheck_ready(dt_util.utcnow())
            acts = self.flow.answer(dt_util.utcnow(), question_id, answer, by, ac_on=ac, grid=self.reading)
            await self._execute(acts, prev)
            self._update_data(dt_util.utcnow())
            if acts:
                await self._save_all()
        self._notify()
        return bool(acts)

    # ---- the test question ------------------------------------------------------------------

    def _set_test(self, **change: Any) -> None:
        """A new status replaces the test's state (waiting, idle) or adds to it (answered, expired)."""
        base = _test_idle() if change.get("status") in ("idle", "waiting") else {**self.test, "question_id": None, "deadline": None}
        self.test = {**base, **change}
        if self.data:
            self.data = {**self.data, "test": dict(self.test)}
        self._notify()

    async def send_test(self) -> dict[str, Any]:
        """Ask the saved targets a test question; raises TestRefused when it can't go out now."""
        async with self._lock:
            if self._stopped:
                raise TestRefused("stopped", "Backup power is stopping.")
            if self.flow.question is not None:
                raise TestRefused("question_open", "A real question is open — answer that first.")
            if self.flow.retrying:
                raise TestRefused("off_retrying", "AC is being turned off after a failed try — wait for that to finish.")
            if self._test_q is not None:
                raise TestRefused("test_waiting", "A test question is already waiting for an answer.")
            targets = self._targets()
            if not (targets.phones or targets.ha or targets.panels):
                raise TestRefused("nobody", "Nobody is ticked under Who is asked — tick someone and save first.")
            now = dt_util.utcnow()
            q = Question(f"{TEST_PREFIX}{int(now.timestamp())}", "keep", now, now + TEST_TTL, "off")
            self._test_q, self._test_targets = q, targets
            # Its id and deadline let the Now page show it and answer it, as it does a real question.
            self._set_test(status="waiting", sent_at=iso(now), question_id=q.id, deadline=iso(q.deadline))
        send = self._test_send = asyncio.ensure_future(
            self.asker.ask(q, TEST_TITLE, TEST_MESSAGE, targets, notification_id=TEST_NOTIFICATION,
                           countdown_label="Answer within"))  # nothing is switched, whatever the default
        try:
            await asyncio.shield(send)
        finally:
            if self._test_send is send and send.done():
                self._test_send = None
        return dict(self.test)

    async def _close_test(self, q: Question, text: str, send: asyncio.Task | None = None,
                          targets: AskTargets | None = None) -> None:
        """Clear the test everywhere, once its own send has finished (or the clear could come first).

        `send` and `targets` are the test's own, captured by the caller: a newer test may replace them.
        The wait is bounded by `_call`'s 20 s timeout per target.
        """
        send = send if send is not None else self._test_send
        if send is not None and not send.done():
            await asyncio.wait([send])
        await self.asker.close(q, text, targets if targets is not None else self._test_targets, notification_id=TEST_NOTIFICATION)

    async def _test_answer(self, question_id: str, answer: str, by: str) -> bool:
        q = self._test_q
        if q is None or q.id != question_id:
            return False
        self._test_q = None
        self._set_test(status="answered", answered_by=by, answer=answer, answered_at=iso(dt_util.utcnow()))
        await self._close_test(q, f"Test answered on {by} · {_ANSWER_TEXT[answer]}")
        return True

    async def cancel_test(self) -> bool:
        q = self._test_q
        if q is None:
            return False
        self._test_q = None
        self._set_test(status="idle")
        await self._close_test(q, "Test question cancelled")
        return True

    @callback
    def _expire_test(self, now: datetime) -> None:
        q = self._test_q
        if q is None or now < q.deadline:
            return
        self._test_q = None
        self._set_test(status="expired")
        self._spawn(self._close_test(q, "Test question: no answer in 10 min", self._test_send, self._test_targets))

    async def check_schedule(self) -> FetchResult | None:
        address = self._address()
        if address is None:
            return None
        result = await self.source.fetch(address, dt_util.utcnow(), self.settings.get("flaresolverr_url") or None)
        async with self._lock:
            if self._stopped:
                return result
            now = dt_util.utcnow()
            first = self.keeper.last_good() is None
            before = (self.keeper.windows(), (self.keeper.last_result() or result).ok)
            was_via = (self.keeper.last_good() or result).via if not first else None
            self.keeper.apply(result, now, self.reading.state == "lost")
            if result.ok:
                self._schedule_fail_since = None
            elif self._schedule_fail_since is None:
                self._schedule_fail_since = now
            if result.ok:
                if not before[1] and not first:
                    await self._log(now, "Schedule read again", "The site answers again", "Schedule")
                if result.via and not was_via:
                    await self._log(now, "Schedule read through FlareSolverr",
                                    "The site asks for a browser check (Cloudflare)", "Schedule")
                elif was_via and not result.via:
                    await self._log(now, "Schedule read directly again", "The site’s browser check is off", "Schedule")
                await self._log_changes(now, before[0], result, first)
            elif before[1]:
                await self._log(now, "Couldn’t read the schedule", result.error, "Schedule")
            self._last_read = now
            self._plan_near(now)
            self._update_data(now)
            await self._save_all()
        self._notify()
        return result

    async def _log_changes(self, now: datetime, before: list[Window], result: FetchResult, first: bool) -> None:
        """Say what the read changed: a new outage, one taken off, one with a new end."""
        site = f"Site updated {hm(result.updated_at)}" if result.updated_at else None
        found = changes(before, self.keeper.windows(), now)
        if first:
            ahead = [w for w in self.keeper.windows() if w.end > now]
            await self._log(now, "Schedule read", f"{len(ahead)} planned outages ahead"
                            if ahead else "No planned outages ahead", "Schedule")
            return
        for c in found:
            w = c.window
            span = f"{hm(w.start)}–{hm(w.end)}"
            if c.kind == "added":
                text = f"New planned outage {span}"
            elif c.kind == "removed":
                text = f"{span} taken off the schedule"
                if removed_near(c, now) and self.settings["near_checks"]:
                    self._watched = [x for x in self._watched if x.start != w.start] + [w]
            else:
                text = f"{hm(c.was.start)}–{hm(c.was.end)} now ends {hm(w.end)}"
            local = dt_util.as_local(w.start)
            day = "" if local.date() == dt_util.as_local(now).date() else f" · {local.day} {local.strftime('%b')}"
            await self._log(now, text + day, site, "Schedule")

    @callback
    def _plan_near(self, now: datetime) -> None:
        """The next extra read: around each planned start, and often after one is taken off near its start."""
        if self._near_unsub is not None:
            self._near_unsub()
            self._near_unsub = None
        s = self.settings
        self._watched = [w for w in self._watched if w.end > now]
        self._near_at = None
        if self._stopped or not s["use_schedule"] or self._address() is None:
            return
        at = next_check(self.windows(), self._watched if s["near_checks"] else [], now,
                        self._last_read, s["near_checks"], s["near_removed_every_min"])
        back = getattr(self, "_back_at", None)
        if back is not None:
            follow = back + BACK_RECHECK
            if follow <= now:
                self._back_at = None
            elif at is None or follow < at:
                at = follow
        if at is None:
            return
        self._near_at = at

        @callback
        def due(_now) -> None:
            self._near_unsub = None
            self._near_at = None
            self._spawn(self.check_schedule())

        self._near_unsub = async_call_later(self.hass, max(1.0, (at - now).total_seconds()), due)

    async def find_queue(self, address: Address | dict) -> FetchResult:
        if not isinstance(address, Address):
            address = Address(*(str(address.get(k) or "").strip() for k in ("city", "street", "house")))
        return await self.source.fetch(address, dt_util.utcnow(), self.settings.get("flaresolverr_url") or None)

    async def save_settings(self, settings: dict[str, Any]) -> dict[str, str]:
        """Validate and save; returns {} or {field: "invalid:<field>"} with nothing saved."""
        settings = {k: (None if v == "" and k.endswith("_entity") else v) for k, v in settings.items()}
        merged = {**self.settings, **settings}
        errors = validate_settings(self.hass, merged, settings.keys())
        if errors:
            return errors
        async with self._lock:
            if merged.get("charger_entity") != self.settings.get("charger_entity"):
                await self._close_charge(dt_util.utcnow())  # the old outlet is no longer ours to watch
            self.store.settings = merged
            self.flow.settings = self._flow_settings()
            self.charging = Charging(self._charge_settings(), self.charging.snapshot())
            self.detector.configure(**self._grid_kw())
            self.keeper = ScheduleKeeper.from_dict(
                {**self.keeper.as_dict(), "stale_after_s": merged["stale_hours"] * 3600}
            )
            await self._save_all()
        self._watch_entities()
        self._schedule_refresh()
        self._spawn(self.check_schedule())
        self._request_run()
        return {}
