"""The coordinator against mocked switches and sensors, with a frozen clock."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import EventBus
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.backup_power.const import DOMAIN, EVENT_OUTAGE_STARTED, EVENT_RESTORED
from custom_components.backup_power.schedule import FetchResult
from custom_components.backup_power.store import BackupPowerStore
from custom_components.backup_power.volyn import Window

UTC = timezone.utc
T0 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
GRID = "switch.grid_plug"
AC = "switch.battery_ac"
LEVEL = "sensor.battery_level"
CHARGER = "switch.charger_outlet"
TEMP = "sensor.battery_temperature"
PHONE = "mobile_app_phone"

BASE = {
    "grid_entity": GRID,
    "ac_entity": AC,
    "level_entity": LEVEL,
    "phones": [PHONE],
    "ask_ha": False,
    "ask_panels": False,
}
ADDRESS = {"city": "Луцьк", "street": "Ковельська", "house": "12"}


class Switches:
    """switch.turn_on/off that record the call and set the state; some refuse."""

    def __init__(self, hass, order=None):
        self.hass = hass
        self.calls: list[tuple[str, str]] = []
        self.failing: set[str] = set()
        self.order = order if order is not None else []
        hass.services.async_register("switch", "turn_on", self._handle)
        hass.services.async_register("switch", "turn_off", self._handle)

    async def _handle(self, call):
        eid = call.data["entity_id"]
        eid = eid[0] if isinstance(eid, list) else eid
        self.calls.append((call.service, eid))
        self.order.append(call.service)
        if eid in self.failing:
            raise HomeAssistantError("The battery's cloud does not answer")
        self.hass.states.async_set(eid, "on" if call.service == "turn_on" else "off")


def storage(hass_storage, settings=None, extra=None, **data):
    hass_storage["backup_power"] = {
        "version": 1,
        "minor_version": 1,
        "key": "backup_power",
        "data": {"settings": {**BASE, **(settings or {})}, **({"extra": extra} if extra else {}), **data},
    }


def fetched(windows, now=T0):
    return FetchResult(True, now, now, (now.date(),), 1, (), tuple(windows), None)


async def start(hass, freezer, fetch=None):
    entry = MockConfigEntry(domain=DOMAIN, title="Backup power", unique_id=DOMAIN, data={})
    entry.add_to_hass(hass)
    mock = AsyncMock(return_value=fetch or fetched([]))
    with patch("custom_components.backup_power.coordinator.VolynSource.fetch", mock):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    coord = hass.data[DOMAIN][entry.entry_id].coordinator
    coord.source.fetch = mock  # later refreshes use the same mock
    return entry, coord


async def advance(hass, freezer, seconds, background=True):
    for _ in range(int(seconds // 15)):
        freezer.tick(timedelta(seconds=15))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=background)


def house(hass, grid="on", ac="off", level=80, charger=None):
    hass.states.async_set(GRID, grid)
    hass.states.async_set(AC, ac)
    hass.states.async_set(LEVEL, str(level), {"unit_of_measurement": "%"})
    if charger is not None:
        hass.states.async_set(CHARGER, charger)


def problem(coord, key):
    return next((p for p in coord.data["problems"] if p["key"] == key), None)


@pytest.fixture
def notify(hass):
    return async_mock_service(hass, "notify", PHONE)


@pytest.fixture
def at_t0(freezer):
    freezer.move_to(T0)
    return freezer


# --- the brief's tests ---------------------------------------------------------


async def test_end_to_end_planned_cut_kept_on(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=2), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    sw = Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    assert c.data["next_window"]["start"] == dt_util.as_local(w.start).isoformat()
    await advance(hass, freezer, 150)  # startup grace → boot
    assert c.data["state"] == "standby"
    await advance(hass, freezer, 18 * 60)  # 12:20:30, 10 min before
    assert sw.calls == [("turn_on", AC)]
    assert c.data["state"] == "armed"
    assert c.data["log"][-1]["text"] == "Battery AC turned on"
    start_hm = dt_util.as_local(w.start).strftime("%H:%M")
    end_hm = dt_util.as_local(w.end).strftime("%H:%M")
    assert c.data["log"][-1]["why"] == f"Planned outage {start_hm}–{end_hm} in 10 min"
    assert c.data["log"][-1]["kind"] == "Schedule"
    await advance(hass, freezer, 11 * 60)  # past the planned start
    assert c.data["state"] == "waiting_for_cut"
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert c.data["state"] == "asking_keep"
    q = c.data["question"]
    assert notify[-1].data["title"] == "Power is out"
    assert notify[-1].data["message"] == (
        "Keep the battery’s AC on? AC turns off in 5 min unless you answer."
    )
    assert await c.answer(q["id"], "keep", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["state"] == "on_battery" and c.data["question"] is None
    assert notify[-1].data["message"] == "Kept on — answered on Alex’s iPhone"
    assert sw.calls == [("turn_on", AC)]  # never turned off
    await advance(hass, freezer, 10 * 60)
    assert c.data["state"] == "on_battery"


async def test_end_to_end_no_answer_turns_off_and_saves_note_first(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    storage(hass_storage)
    order: list[str] = []
    sw = Switches(hass, order)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    real_save = BackupPowerStore.async_save

    async def save(store):
        order.append(("save", store.note is not None and store.note.get("ac_off_by_module")))
        await real_save(store)

    await advance(hass, freezer, 150)
    with patch.object(BackupPowerStore, "async_save", save):
        hass.states.async_set(GRID, "unavailable")
        await advance(hass, freezer, 45)
        assert c.data["state"] == "asking_keep"
        order.clear()
        await advance(hass, freezer, 5 * 60)
    assert ("turn_off", AC) in sw.calls
    first_off = order.index("turn_off")
    assert ("save", True) in order[:first_off], order
    note = hass_storage["backup_power"]["data"]["note"]
    assert note["ac_off_by_module"] is True and note["decision"] == "off"
    assert notify[-1].data["message"] == "No answer — AC turned off"
    assert problem(c, "nobody_answered") is not None
    row = next(e for e in c.data["log"] if e["text"] == "Battery AC turned off — nobody answered")
    assert row["why"] == "Home Assistant went off with it, as set" and row["kind"] == "No answer"


async def test_failed_ac_off_keeps_state_and_raises_problem(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    q = c.data["question"]
    assert await c.answer(q["id"], "off", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls.count(("turn_off", AC)) == 3  # tried three times
    assert hass.states.get(AC).state == "on"
    assert c.data["battery"]["ac_on"] is True
    assert c.data["battery"]["unreachable_since"] is not None
    p = problem(c, "battery_unreachable")
    assert p is not None and p["severity"] == "critical"
    assert notify[-1].data["message"] == "Couldn’t turn AC off"
    assert problem(c, "nobody_answered") is None
    assert c.data["log"][-1]["text"] == "Couldn’t turn AC off"


async def test_restored_event_fired_with_data(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass, ac="on", level=90)
    started = async_capture_events(hass, EVENT_OUTAGE_STARTED)
    restored = async_capture_events(hass, EVENT_RESTORED)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert len(started) == 1 and started[0].data["planned"] is False
    await c.answer(c.data["question"]["id"], "keep", "Living room panel")
    await advance(hass, freezer, 30 * 60)
    hass.states.async_set(LEVEL, "70")
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 15)
    assert c.data["state"] == "restoring"
    await advance(hass, freezer, 5 * 60 + 15)
    assert c.data["state"] == "standby"
    assert len(restored) == 1
    d = restored[0].data
    assert d["ac_kept_on"] is True and d["answered_by"] == "Living room panel"
    assert d["planned"] is False and d["approximate"] is False
    assert d["battery_used"] == 20
    assert 30 <= d["minutes_out"] <= 32
    assert c.data["counts"]["outages_today"] == 1
    assert c.history.outages(T0, T0 + timedelta(days=1))[0]["ac_kept_on"] is True


async def test_boot_records_approximate_outage_from_note(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    note = {
        "started": (T0 - timedelta(hours=1)).isoformat(),
        "planned": False,
        "ac_off_by_module": True,
        "decision": "off",
        "answered_by": None,
        "level_at_start": 80,
    }
    storage(
        hass_storage,
        flow={"state": "standby", "since": (T0 - timedelta(hours=1)).isoformat(), "note": note},
        note=note,
        last_seen=(T0 - timedelta(minutes=55)).isoformat(),
    )
    Switches(hass)
    house(hass, level=78)
    restored = async_capture_events(hass, EVENT_RESTORED)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    assert len(restored) == 1
    d = restored[0].data
    assert d["approximate"] is True and d["ac_kept_on"] is False
    assert d["started"] == note["started"]
    assert c.data["diagnostics"]["ha_off_gap_min"] is None  # it was an outage, not a gap
    assert hass_storage["backup_power"]["data"]["note"] is None
    assert len(c.history.outages(T0 - timedelta(days=1), T0 + timedelta(days=1))) == 1


async def test_boot_gap_without_note_is_diagnostics_only(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, last_seen=(T0 - timedelta(minutes=12)).isoformat(), clean_stop=True)
    Switches(hass)
    house(hass)
    restored = async_capture_events(hass, EVENT_RESTORED)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    diag = c.data["diagnostics"]
    assert diag["ha_off_gap_min"] == 12
    assert "Home Assistant was off 12 min" in diag["lines"]
    assert restored == []
    assert c.history.outages(T0 - timedelta(days=1), T0 + timedelta(days=1)) == []
    assert hass_storage["backup_power"]["data"]["clean_stop"] is False


async def test_question_deadline_passed_during_restart(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    started = T0 - timedelta(minutes=10)
    note = {"started": started.isoformat(), "planned": False, "ac_off_by_module": False,
            "decision": None, "answered_by": None, "level_at_start": 80}
    question = {"id": "keep-1", "kind": "keep", "asked_at": started.isoformat(),
                "deadline": (started + timedelta(minutes=5)).isoformat(), "default": "off"}
    storage(hass_storage, flow={"state": "asking_keep", "since": started.isoformat(),
                                "question": question, "note": note}, note=note)
    sw = Switches(hass)
    house(hass, grid="unavailable", ac="on")
    entry, c = await start(hass, freezer)
    assert c.data["question"]["id"] == "keep-1"
    await advance(hass, freezer, 150)
    assert sw.calls == [("turn_off", AC)]
    assert [n.data["message"] for n in notify if "title" in n.data and n.data.get("data")] == []
    assert notify[-1].data["message"] == "No answer — AC turned off"
    assert c.data["question"] is None


async def test_question_resumes_after_restart(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    started = T0 - timedelta(minutes=1)
    note = {"started": started.isoformat(), "planned": False, "ac_off_by_module": False,
            "decision": None, "answered_by": None, "level_at_start": 80}
    question = {"id": "keep-1", "kind": "keep", "asked_at": started.isoformat(),
                "deadline": (T0 + timedelta(minutes=4)).isoformat(), "default": "off"}
    storage(hass_storage, flow={"state": "asking_keep", "since": started.isoformat(),
                                "question": question, "note": note}, note=note)
    sw = Switches(hass)
    house(hass, grid="unavailable", ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    assert c.data["state"] == "asking_keep" and c.data["question"]["id"] == "keep-1"
    assert sw.calls == [] and notify == []  # not asked again
    await advance(hass, freezer, 90)
    assert sw.calls == [("turn_off", AC)]


async def test_charger_follows_levels(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER})
    sw = Switches(hass)
    house(hass, level=80, charger="off")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    assert sw.calls == []  # grid not steady yet
    await advance(hass, freezer, 5 * 60)
    assert sw.calls == [("turn_on", CHARGER)]
    assert c.charging.snapshot()["last_commanded"] == "on"
    assert hass_storage["backup_power"]["data"]["charging"]["last_commanded"] == "on"
    hass.states.async_set(LEVEL, "95")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls[-1] == ("turn_off", CHARGER)
    assert c.data["charging"]["last_commanded"] == "off"
    assert c.data["log"][-1]["text"] == "Charging stopped at 95 %"


async def test_settings_save_validates(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer)
    assert await c.save_settings({"lead_min": 0}) == {"lead_min": "invalid:lead_min"}
    assert await c.save_settings({"charge_start_below": 96}) == {
        "charge_start_below": "invalid:charge_start_below"
    }
    assert await c.save_settings({"ac_entity": "switch.nothing_here"}) == {
        "ac_entity": "invalid:ac_entity"
    }
    assert await c.save_settings({"keep_answer": "maybe"}) == {
        "keep_answer": "invalid:keep_answer"
    }
    assert await c.save_settings({"no_such_setting": 1}) == {
        "no_such_setting": "invalid:no_such_setting"
    }
    assert await c.save_settings({"phone_alert": "loud"}) == {"phone_alert": "invalid:phone_alert"}
    assert await c.save_settings({"critical_keep": True}) == {"critical_keep": "invalid:critical_keep"}
    for level in ("critical", "normal", "time_sensitive"):
        assert await c.save_settings({"phone_alert": level}) == {}
    # a command is retried under the pass lock: verify × tries stays within minutes
    assert await c.save_settings({"command_verify_s": 61}) == {"command_verify_s": "invalid:command_verify_s"}
    assert await c.save_settings({"command_tries": 6}) == {"command_tries": "invalid:command_tries"}
    assert c.store.settings["lead_min"] == 10  # nothing saved
    c.source.fetch.reset_mock()
    assert await c.save_settings({"lead_min": 20, "capacity_wh": 2048, **ADDRESS}) == {}
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass_storage["backup_power"]["data"]["settings"]["lead_min"] == 20
    assert c.flow.settings.lead_min == 20
    c.source.fetch.assert_awaited()  # the schedule is read again on save


# --- carry-file rules -----------------------------------------------------------


async def test_option_a_at_boot_keeps_ac_on_and_only_notifies(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"capacity_wh": 2048, "power_out_entity": "sensor.battery_out"})
    sw = Switches(hass)
    house(hass, grid="unavailable", ac="on", level=78)
    hass.states.async_set("sensor.battery_out", "512", {"unit_of_measurement": "W"})
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    assert c.data["state"] == "on_battery"
    assert c.data["question"] is None and sw.calls == []
    assert notify[-1].data["message"] == "Running on battery · AC on · 78 % · about 3 h 7 min"
    assert c.data["battery"]["runtime_min"] == pytest.approx(78 / 100 * 2048 / 512 * 60)


async def test_problem_since_is_first_seen_and_dropped_on_close(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"battery_temp_entity": TEMP})
    Switches(hass)
    house(hass)
    hass.states.async_set(TEMP, "50")
    entry, c = await start(hass, freezer)
    first = problem(c, "battery_hot")["since"]
    await advance(hass, freezer, 60)
    assert problem(c, "battery_hot")["since"] == first
    hass.states.async_set(TEMP, "30")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert problem(c, "battery_hot") is None
    await advance(hass, freezer, 60)
    hass.states.async_set(TEMP, "50")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert problem(c, "battery_hot")["since"] != first


async def test_listeners_and_unload_leave_nothing_running(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer)
    seen = []
    remove = c.async_add_listener(lambda: seen.append(1))
    hass.states.async_set(LEVEL, "81")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert seen
    remove()
    qid = "keep-1"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await c.answer(qid, "keep", "x") is False
    await hass.async_block_till_done(wait_background_tasks=True)
    seen.clear()
    hass.states.async_set(LEVEL, "82")
    await advance(hass, freezer, 60)
    assert seen == []
    assert hass_storage["backup_power"]["data"]["last_seen"] is not None


async def test_battery_unreachable_only_after_grace_and_when_picked(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass, ac="unavailable")
    entry, c = await start(hass, freezer)
    assert problem(c, "battery_unreachable") is None  # still starting up
    await advance(hass, freezer, 150)
    p = problem(c, "battery_unreachable")
    assert p is not None and p["severity"] == "warning"
    hass.states.async_set(AC, "off")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert problem(c, "battery_unreachable") is None
    assert await c.save_settings({"ac_entity": ""}) == {}
    hass.states.async_set(AC, "unavailable")
    await advance(hass, freezer, 30)
    assert problem(c, "battery_unreachable") is None


async def test_failed_schedule_keeps_windows_and_logs(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(hours=3), T0 + timedelta(hours=5), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    c.source.fetch.return_value = FetchResult(False, T0, None, (), 0, (), (), "HTTP 503")
    result = await c.check_schedule()
    assert result.ok is False
    assert c.data["next_window"] is not None
    assert c.data["schedule"]["error"] == "HTTP 503"
    assert c.data["log"][-1]["text"] == "Couldn’t read the schedule"


# --- fix round 1 ---------------------------------------------------------------


async def failed_off(hass, hass_storage, freezer, notify):
    storage(hass_storage)
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass, ac="on", level=90)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert await c.answer(c.data["question"]["id"], "off", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls.count(("turn_off", AC)) == 3
    note = hass_storage["backup_power"]["data"]["note"]
    assert note["ac_off_by_module"] is False and note["decision"] == "off"
    return sw, c


async def test_failed_ac_off_retries_when_battery_recovers(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    sw, c = await failed_off(hass, hass_storage, freezer, notify)
    await advance(hass, freezer, 60)
    assert sw.calls.count(("turn_off", AC)) == 3  # not every tick
    await advance(hass, freezer, 75)
    assert sw.calls.count(("turn_off", AC)) == 6  # every 2 min while the grid is lost
    sw.failing.clear()
    hass.states.async_set(AC, "unavailable")
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(AC, "on")  # the battery answers again: retried at once
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls.count(("turn_off", AC)) == 7
    assert hass.states.get(AC).state == "off"
    assert hass_storage["backup_power"]["data"]["note"]["ac_off_by_module"] is True
    assert notify[-1].data["message"] == "AC turned off — answered on Alex’s iPhone"
    assert problem(c, "battery_unreachable") is None


async def test_failed_ac_off_retry_abandoned_when_owner_turns_ac_on(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    sw, c = await failed_off(hass, hass_storage, freezer, notify)
    hass.states.async_set(AC, "off")  # from the battery's own app
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(AC, "on")
    await hass.async_block_till_done(wait_background_tasks=True)
    sw.failing.clear()
    await advance(hass, freezer, 5 * 60)
    assert sw.calls.count(("turn_off", AC)) == 3
    assert hass.states.get(AC).state == "on"


async def test_ac_kept_on_true_when_off_never_succeeded(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    restored = async_capture_events(hass, EVENT_RESTORED)
    sw, c = await failed_off(hass, hass_storage, freezer, notify)
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 6 * 60)
    assert sw.calls.count(("turn_off", AC)) == 3  # never retried with the grid back
    assert len(restored) == 1 and restored[0].data["ac_kept_on"] is True
    assert c.history.outages(T0, T0 + timedelta(days=1))[0]["ac_kept_on"] is True


async def test_grid_loss_processed_while_charger_command_hangs(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER})
    sw = Switches(hass)
    release = asyncio.Event()

    async def hang(call):
        sw.calls.append((call.service, CHARGER))
        await release.wait()
        hass.states.async_set(CHARGER, "on")

    house(hass, ac="on", level=80, charger="off")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.services.async_register("switch", "turn_on", hang)
    await advance(hass, freezer, 5 * 60, background=False)
    assert ("turn_on", CHARGER) in sw.calls  # in flight, not answered
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45, background=False)
    assert c.data["state"] == "asking_keep"
    assert notify[-1].data["title"] == "Power is out"
    assert c.charger_busy
    release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls.count(("turn_on", CHARGER)) <= 3  # one command (its own retries), never two


async def test_no_grid_entity_is_not_configured_and_never_undetectable(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    storage(hass_storage, {"grid_entity": None})
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 10 * 60)
    assert problem(c, "grid_undetectable") is None
    assert c.data["configured"] is False
    assert await c.save_settings({"grid_entity": GRID}) == {}
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["configured"] is True


async def test_state_changes_coalesce_while_a_pass_runs(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer)
    passes = []
    seen = c.async_add_listener(lambda: passes.append(1))
    async with c._lock:
        for n in range(10):
            hass.states.async_set(LEVEL, str(50 + n))
        await asyncio.sleep(0)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert 1 <= len(passes) <= 2
    seen()


async def test_one_failing_action_does_not_stop_the_rest(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    real_fire = EventBus.async_fire

    def fire(bus, event_type, *args, **kwargs):
        if event_type == EVENT_OUTAGE_STARTED:
            raise RuntimeError("listener broke")
        return real_fire(bus, event_type, *args, **kwargs)

    with patch.object(EventBus, "async_fire", fire):
        hass.states.async_set(GRID, "unavailable")
        await advance(hass, freezer, 45)
    assert c.data["state"] == "asking_keep"
    assert notify[-1].data["title"] == "Power is out"


# --- fix round 2 ---------------------------------------------------------------


async def test_keep_ac_on_action_during_retry_stops_it(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    sw, c = await failed_off(hass, hass_storage, freezer, notify)
    qid = c.data["battery"]["off_retry_question_id"]
    assert qid is not None and c.data["battery"]["off_retrying"] is True
    msg = notify[-1].data
    assert msg["message"] == "Couldn’t turn AC off"
    assert msg["data"]["actions"] == [{"action": f"BACKUP_POWER_KEEP_{qid}", "title": "Keep AC on"}]
    hass.bus.async_fire("mobile_app_notification_action",
                        {"action": f"BACKUP_POWER_KEEP_{qid}", "sourceDeviceName": "Alex’s iPhone"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["state"] == "on_battery" and c.data["battery"]["off_retrying"] is False
    assert notify[-1].data["message"] == "Kept on — answered on Alex’s iPhone"
    sw.failing.clear()
    await advance(hass, freezer, 5 * 60)
    assert sw.calls.count(("turn_off", AC)) == 3


async def test_restart_during_retry_never_turns_ac_off_after_keep(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    sw, c = await failed_off(hass, hass_storage, freezer, notify)
    entry = c.entry
    assert hass_storage["backup_power"]["data"]["flow"]["off_failed"] is True
    assert await hass.config_entries.async_unload(entry.entry_id)
    sw.failing.clear()  # any off now would go through
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c2 = hass.data[DOMAIN][entry.entry_id].coordinator
    await advance(hass, freezer, 150)
    assert c2.data["state"] == "on_battery"
    assert notify[-1].data["message"].startswith("Running on battery")
    await advance(hass, freezer, 10 * 60)
    assert sw.calls.count(("turn_off", AC)) == 3
    assert hass.states.get(AC).state == "on"


async def test_successful_retry_after_restart_is_logged_and_reported(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    flow = {
        "state": "standby", "since": (T0 - timedelta(minutes=5)).isoformat(),
        "pending_off": "no_cut", "pending_until": (T0 + timedelta(hours=1)).isoformat(),
        "off_failed": True, "retry_at": (T0 - timedelta(minutes=1)).isoformat(),
        "off_qid": "off-1", "off_by": None,
    }
    storage(hass_storage, flow=flow)
    sw = Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 180)
    assert sw.calls == [("turn_off", AC)]
    row = next(e for e in c.data["log"] if e["text"] == "Battery AC turned off — after retrying")
    assert row["kind"] == "Battery"
    assert notify[-2].data == {"message": "clear_notification", "data": {"tag": "backup_power_off-1"}}
    assert notify[-1].data["message"] == "No answer — AC turned off"


async def test_a_retry_that_works_reaches_new_panels_as_a_notice(hass, hass_storage, at_t0, notify):
    from .test_asking import add_panels

    panel = async_mock_service(hass, "nspanel_companion", "notify")
    clear = async_mock_service(hass, "nspanel_companion", "clear_notification")
    (device,) = add_panels(hass, "kitchen")
    flow = {
        "state": "standby", "since": (T0 - timedelta(minutes=5)).isoformat(),
        "pending_off": "no_cut", "pending_until": (T0 + timedelta(hours=1)).isoformat(),
        "off_failed": True, "retry_at": (T0 - timedelta(minutes=1)).isoformat(),
        "off_qid": "off-1", "off_by": None,
    }
    storage(hass_storage, {"ask_panels": True}, flow=flow)
    Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, at_t0)
    await advance(hass, at_t0, 180)
    assert clear[-1].data["tag"] == "backup_power_off-1"
    d = panel[-1].data
    assert d["message"] == "No answer — AC turned off" and d["importance"] == "normal"
    assert "tag" not in d and "actions" not in d and d["device_id"] == [device]


async def test_no_answer_failed_off_logs_decision_and_restores_on_retry(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    storage(hass_storage)
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    await advance(hass, freezer, 5 * 60)  # nobody answers; the off fails
    texts = [e["text"] for e in c.data["log"]]
    assert "No answer — turning AC off" in texts
    assert "Battery AC turned off — nobody answered" not in texts
    assert problem(c, "nobody_answered") is None
    sw.failing.clear()
    hass.states.async_set(AC, "unavailable")
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(AC, "on")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(AC).state == "off"
    assert "Battery AC turned off — after retrying" in [e["text"] for e in c.data["log"]]
    assert problem(c, "nobody_answered") is not None
    assert notify[-1].data["message"] == "No answer — AC turned off"


async def test_retry_skipped_when_grid_returns_during_the_pass(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    sw, c = await failed_off(hass, hass_storage, freezer, notify)
    sw.failing.clear()
    real_inputs, real_step = c._grid_inputs, c.flow.step
    back = []

    def step(*args):
        acts = real_step(*args)
        if any(type(a).__name__ == "AcOff" for a in acts):
            back.append(1)  # the grid returns between the step and the command
        return acts

    def inputs():
        got = real_inputs()
        return replace(got, grid_state="on") if back else got

    c.flow.step, c._grid_inputs = step, inputs
    await advance(hass, freezer, 135)
    assert back  # a retry was due
    assert sw.calls.count(("turn_off", AC)) == 3  # never sent with the grid back
    assert hass.states.get(AC).state == "on"
    assert hass_storage["backup_power"]["data"]["note"]["ac_off_by_module"] is False


async def test_held_off_that_later_succeeds_is_logged(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    sw = Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    hass.states.async_set(AC, "unavailable")  # the battery's cloud drops out
    await advance(hass, freezer, 5 * 60)  # nobody answers: the off is held
    assert sw.calls == []
    hass.states.async_set(AC, "on")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls == [("turn_off", AC)]
    row = next(e for e in c.data["log"] if e["text"] == "Battery AC turned off — nobody answered")
    assert row["kind"] == "No answer"


async def test_held_off_answered_by_owner_is_logged(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    sw = Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    hass.states.async_set(AC, "unavailable")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert await c.answer(c.data["question"]["id"], "off", "Alex’s iPhone")
    assert sw.calls == []
    hass.states.async_set(AC, "on")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls == [("turn_off", AC)]
    row = next(e for e in c.data["log"] if e["text"] == "Battery AC turned off — you chose off")
    assert row["why"] == "Answered on Alex’s iPhone" and row["kind"] == "You"


async def test_planned_cut_that_did_not_come_is_recorded(hass, hass_storage, at_t0, notify):
    """The page's history lists "planned, didn't come": it needs a record, not only a log row."""
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # AC on, armed
    await advance(hass, freezer, 11 * 60 + 30 * 60 + 30)  # the cut never came; asked after 30 min
    assert c.data["state"] == "asking_off"
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert rec["no_cut"] is True and rec["planned"] is True
    assert rec["started"] == w.start and rec["ended"] == w.end and rec["minutes_out"] == 0
    assert rec["ac_kept_on"] is False and rec["answered_by"] is None and rec["decision"] is None
    qid = c.data["question"]["id"]
    assert await c.answer(qid, "keep", "Boss")
    await hass.async_block_till_done(wait_background_tasks=True)
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert rec["question_id"] == qid and rec["decision"] == "keep"
    assert rec["ac_kept_on"] is True and rec["answered_by"] == "Boss"


async def test_outage_record_carries_the_decision_and_planned_start(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    await advance(hass, freezer, 11 * 60)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert await c.answer(c.data["question"]["id"], "keep", "Boss")
    await advance(hass, freezer, 30 * 60)
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 10 * 60)
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert not rec.get("no_cut") and rec["ac_kept_on"] is True
    assert rec["decision"] == "keep" and rec["planned_start"] == w.start


async def test_charge_is_recorded_with_reason_and_energy(hass, hass_storage, at_t0, notify):
    from custom_components.backup_power import energy

    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER, "power_in_entity": "sensor.power_in"})
    sw = Switches(hass)
    house(hass, level=70, charger="off")
    hass.states.async_set("sensor.power_in", "0")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 6 * 60)  # steady grid, below 88 %: charging starts
    assert ("turn_on", CHARGER) in sw.calls
    assert c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1)) == []  # still charging
    await advance(hass, freezer, 30 * 60)
    seen = {}

    async def series(hass_, entity_id, s, e):
        seen["span"] = (s, e)
        return [(0.0, 2000.0)]

    hass.states.async_set(LEVEL, "96", {"unit_of_measurement": "%"})
    with patch.object(energy, "series", series):
        await advance(hass, freezer, 60)
    [ch] = c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert ch["reason"] == "level" and ch["ended"] > ch["started"]
    assert ch["kwh"] == pytest.approx(2.0 * (ch["ended"] - ch["started"]).total_seconds() / 3600, abs=0.01)
    assert ("turn_off", CHARGER) in sw.calls


async def test_charge_without_power_entity_has_null_energy_and_top_up_reason(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(hours=1), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, {**ADDRESS, "charger_entity": CHARGER})
    Switches(hass)
    house(hass, level=92, charger="off")
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 6 * 60)
    assert c.charging.snapshot() and c.store.extra.get("charge_open", {}).get("reason") == "top_up"
    hass.states.async_set(LEVEL, "96", {"unit_of_measurement": "%"})
    await advance(hass, freezer, 60)
    [ch] = c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert ch["reason"] == "top_up" and ch["kwh"] is None


async def test_no_cut_then_cut_counts_once(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    await advance(hass, freezer, 11 * 60 + 30 * 60 + 30)
    assert c.data["state"] == "asking_off"
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert rec["no_cut"] is True
    hass.states.async_set(GRID, "unavailable")  # the cut comes late
    await advance(hass, freezer, 45)
    await advance(hass, freezer, 30 * 60)
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 10 * 60)
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert not rec.get("no_cut") and rec["planned_start"] == w.start


async def _charging(hass, hass_storage, at_t0, extra=None, level=70):
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER, **(extra or {})})
    sw = Switches(hass)
    house(hass, level=level, charger="off")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 6 * 60)
    assert "charge_open" in c.store.extra
    return entry, c, sw


async def test_manual_off_closes_the_open_charge_when_it_went_off(hass, hass_storage, at_t0, notify):
    entry, c, sw = await _charging(hass, hass_storage, at_t0)
    off_at = dt_util.utcnow()
    hass.states.async_set(CHARGER, "off")
    await advance(hass, at_t0, 60)
    assert "charge_open" not in c.store.extra
    [ch] = c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert ch["ended"] == off_at and ch["kwh"] is None


async def test_unavailable_outlet_closes_only_after_the_debounce(hass, hass_storage, at_t0, notify):
    entry, c, sw = await _charging(hass, hass_storage, at_t0)
    hass.states.async_set(CHARGER, "unavailable")
    await advance(hass, at_t0, 15)
    assert "charge_open" in c.store.extra  # a blip
    await advance(hass, at_t0, 60)
    assert "charge_open" not in c.store.extra
    assert len(c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))) == 1


async def test_restart_with_outlet_off_closes_the_stale_charge(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {"charger_entity": CHARGER},
            extra={"charge_open": {"started": (T0 - timedelta(hours=1)).isoformat(), "reason": "level"}})
    Switches(hass)
    house(hass, level=95, charger="off")
    entry, c = await start(hass, at_t0)
    await advance(hass, at_t0, 150)
    assert "charge_open" not in c.store.extra
    [ch] = c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert ch["started"] == T0 - timedelta(hours=1) and ch["ended"] >= ch["started"]


async def test_new_on_closes_a_stale_open_charge_first(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {"charger_entity": CHARGER},
            extra={"charge_open": {"started": (T0 - timedelta(hours=5)).isoformat(), "reason": "level"}})
    sw = Switches(hass)
    house(hass, level=70, charger="on")  # on, so the pass does not close it; the rule says on
    entry, c = await start(hass, at_t0)
    stale = c.store.extra["charge_open"]
    hass.states.async_set(CHARGER, "off")
    c.charging.commanded("off")
    await c._charger_command(CHARGER, "on", 70, "Battery 70 %")
    assert c.store.extra["charge_open"]["started"] != stale["started"]
    [ch] = c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert ch["started"] == T0 - timedelta(hours=5)


async def test_unpicking_the_charger_closes_the_open_charge(hass, hass_storage, at_t0, notify):
    entry, c, sw = await _charging(hass, hass_storage, at_t0)
    assert await c.save_settings({"charger_entity": None}) == {}
    assert "charge_open" not in c.store.extra
    assert len(c.history.charges(T0 - timedelta(days=1), T0 + timedelta(days=1))) == 1


async def test_ask_keep_off_turns_ac_off_without_asking(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"ask_keep": False})
    sw = Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    sent = len(notify)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 60)
    assert ("turn_off", AC) in sw.calls
    assert c.data["question"] is None
    assert len(notify) == sent  # nobody was asked, nobody is told "no answer"
    assert problem(c, "nobody_answered") is None
    row = next(e for e in c.data["log"] if e["text"] == "Power went out")
    assert row["why"] == "Not asked, as set — turning AC off"
    assert hass_storage["backup_power"]["data"]["note"]["decision"] == "off"


async def test_manage_charging_off_never_commands_the_outlet(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER, "manage_charging": False})
    sw = Switches(hass)
    house(hass, level=80, charger="off")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 10 * 60)
    assert sw.calls == []
    hass.states.async_set(CHARGER, "on")  # by hand: still recorded as it goes off
    await advance(hass, freezer, 30)
    hass.states.async_set(LEVEL, "96")
    await advance(hass, freezer, 60)
    assert sw.calls == []


async def test_no_cut_answer_records_when_it_was_closed(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    await advance(hass, freezer, 11 * 60 + 30 * 60 + 30)
    assert c.data["state"] == "asking_off"
    await advance(hass, freezer, 10 * 60 + 30)  # nobody answers: AC off
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert rec["decision"] == "off" and rec["closed_at"] is not None
    assert rec["started"] < rec["closed_at"] <= dt_util.utcnow()


# --- whole-branch review fixes ------------------------------------------------------


def grace_answer_storage(hass_storage):
    started = T0 - timedelta(minutes=1)
    note = {"started": started.isoformat(), "planned": False, "ac_off_by_module": False,
            "decision": None, "answered_by": None, "level_at_start": 80}
    question = {"id": "keep-1", "kind": "keep", "asked_at": started.isoformat(),
                "deadline": (T0 + timedelta(minutes=4)).isoformat(), "default": "off"}
    storage(hass_storage, flow={"state": "asking_keep", "since": started.isoformat(),
                                "question": question, "note": note}, note=note)


async def test_off_answered_during_the_startup_grace_turns_ac_off_once_grid_reads_lost(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    grace_answer_storage(hass_storage)
    sw = Switches(hass)
    house(hass, grid="unavailable", ac="on")  # the plug lost power
    entry, c = await start(hass, freezer)
    assert not c.booted
    assert await c.answer("keep-1", "off", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls == []  # the grid reads unknown in the grace: held until it reads lost
    await advance(hass, freezer, 150)
    assert c.booted and sw.calls == [("turn_off", AC)]
    assert notify[-1].data["message"] == "AC turned off — answered on Alex’s iPhone"
    assert c.data["state"] != "on_battery"
    assert not any(n.data.get("message", "").startswith("Running on battery") for n in notify)


async def test_off_answered_during_the_startup_grace_with_grid_back_leaves_ac_on(
    hass, hass_storage, at_t0, notify
):
    freezer = at_t0
    grace_answer_storage(hass_storage)
    sw = Switches(hass)
    house(hass, grid="on", ac="on")
    entry, c = await start(hass, freezer)
    assert await c.answer("keep-1", "off", "Alex’s iPhone")
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 5 * 60)
    assert c.booted and ("turn_off", AC) not in sw.calls


async def test_failed_planned_ac_on_is_retried(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # 10 min before: AC on fails
    assert sw.calls.count(("turn_on", AC)) == 3
    assert problem(c, "battery_unreachable") is not None
    await advance(hass, freezer, 2 * 60)
    assert sw.calls.count(("turn_on", AC)) == 6  # tried again
    assert [e["text"] for e in c.data["log"]].count("Couldn’t turn AC on") == 1
    sw.failing.clear()
    await advance(hass, freezer, 2 * 60)
    assert hass.states.get(AC).state == "on" and c.data["state"] == "armed"
    assert c.data["log"][-1]["text"] == "Battery AC turned on"


async def test_failed_planned_ac_on_retried_at_once_when_the_battery_is_back(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    hass.states.async_set(AC, "unavailable")
    await advance(hass, freezer, 15)
    sw.failing.clear()
    hass.states.async_set(AC, "off")  # back
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(AC).state == "on"
    assert sw.calls.count(("turn_on", AC)) == 4


async def no_cut_retry(hass, hass_storage, freezer, notify):
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    sw = Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    await advance(hass, freezer, 11 * 60 + 30 * 60 + 30)
    assert c.data["state"] == "asking_off"
    qid = c.data["question"]["id"]
    sw.failing.add(AC)
    assert await c.answer(qid, "off", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    return sw, c, qid


async def test_keep_stops_a_failing_no_cut_off(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    sw, c, qid = await no_cut_retry(hass, hass_storage, freezer, notify)
    b = c.data["battery"]
    assert b["off_retrying"] is True and b["off_retry_reason"] == "no_cut"
    assert b["off_retry_question_id"] == qid
    assert await c.answer(qid, "keep", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["battery"]["off_retrying"] is False and c.data["battery"]["off_retry_reason"] is None
    tries = sw.calls.count(("turn_off", AC))
    sw.failing.clear()
    await advance(hass, freezer, 5 * 60)
    assert sw.calls.count(("turn_off", AC)) == tries and hass.states.get(AC).state == "on"


async def test_keep_stops_a_failing_after_restore_off(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, {**ADDRESS})
    sw = Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # AC on for the window
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert await c.answer(c.data["question"]["id"], "keep", "Alex’s iPhone")
    c.keeper.apply(fetched([]), dt_util.utcnow(), True)  # no more cuts today
    sw.failing.add(AC)
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 6 * 60)
    assert c.data["battery"]["off_retry_reason"] == "after_restore"
    assert c.data["battery"]["off_retry_question_id"] is None
    assert await c.answer(None, "keep", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["battery"]["off_retrying"] is False
    row = c.data["log"][-1]
    assert row["text"] == "You kept AC on" and row["why"] == "Answered on Alex’s iPhone"
    tries = sw.calls.count(("turn_off", AC))
    sw.failing.clear()
    await advance(hass, freezer, 5 * 60)
    assert sw.calls.count(("turn_off", AC)) == tries


async def test_an_exception_while_switching_still_retries(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    sw = Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    with patch("custom_components.backup_power.coordinator.battery.command",
               AsyncMock(side_effect=RuntimeError("boom"))):
        assert await c.answer(c.data["question"]["id"], "off", "Alex’s iPhone")
        await hass.async_block_till_done(wait_background_tasks=True)
    assert c.flow.retrying and c.data["battery"]["off_retrying"] is True
    await advance(hass, freezer, 2 * 60 + 15)
    assert ("turn_off", AC) in sw.calls


async def test_a_failing_unasked_off_is_told_to_the_phones(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"ask_keep": False})
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 60)
    assert c.flow.retrying
    assert notify[-1].data["message"].startswith("Couldn’t turn AC off")
    sent = len(notify)
    await advance(hass, freezer, 5 * 60)  # retries are not told again
    assert len(notify) == sent


async def test_counts_and_power_back_leave_out_planned_cuts_that_did_not_come(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer)
    start_ = T0 - timedelta(hours=2)
    await c.history.add_outage({"started": start_, "ended": T0 + timedelta(hours=1), "planned": True,
                                "no_cut": True, "minutes_out": 0, "ac_kept_on": False})
    await c.history.add_outage({"started": start_, "ended": start_ + timedelta(minutes=30), "planned": False,
                                "minutes_out": 30, "ac_kept_on": True})
    await advance(hass, freezer, 15)
    counts = c.data["counts"]
    assert counts["outages_today"] == 1 and counts["outages_this_month"] == 1
    assert counts["hours_off_this_month"] == 0.5
    from custom_components.backup_power.view import problems as _problems
    with patch("custom_components.backup_power.view.evaluate", return_value=[]) as ev:
        _problems(c, dt_util.utcnow(), 80.0, None)
    assert ev.call_args[0][0].power_back_at == dt_util.as_local(start_ + timedelta(minutes=30))


async def test_a_hanging_schedule_read_does_not_hold_up_startup(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Backup power", unique_id=DOMAIN, data={})
    entry.add_to_hass(hass)

    gate = asyncio.Event()

    async def hang(*_a):
        await gate.wait()
        return fetched([])

    with patch("custom_components.backup_power.coordinator.VolynSource.fetch", hang):
        assert await hass.config_entries.async_setup(entry.entry_id)
        # Home Assistant's startup waits for its own tasks, not for background ones
        assert not [t for t in hass._tasks if t.get_name().startswith("backup_power")]
        gate.set()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_failed_setup_stops_the_coordinator(hass, hass_storage, at_t0, notify):
    from custom_components.backup_power.coordinator import BackupPowerCoordinator

    storage(hass_storage)
    house(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Backup power", unique_id=DOMAIN, data={})
    entry.add_to_hass(hass)
    made = []
    real_init = BackupPowerCoordinator.__init__

    def init(self, *a, **kw):
        real_init(self, *a, **kw)
        made.append(self)

    with patch.object(BackupPowerCoordinator, "__init__", init), \
            patch.object(hass.config_entries, "async_forward_entry_setups", side_effect=RuntimeError("boom")):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    [c] = made
    assert c.stopped and not hass.data.get(DOMAIN)


async def test_an_idle_battery_reporting_zero_time_left_is_not_empty(hass, hass_storage, at_t0, notify):
    # EcoFlow reports "discharge remaining time" 0 min when nothing draws from it.
    freezer = at_t0
    storage(hass_storage, {"capacity_wh": 2048, "power_out_entity": "sensor.battery_out",
                           "time_left_entity": "sensor.battery_left"})
    house(hass, grid="on", ac="off", level=95)
    hass.states.async_set("sensor.battery_out", "0", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.battery_left", "0", {"unit_of_measurement": "min", "device_class": "duration"})
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    assert c.data["battery"]["runtime_min"] is None
    assert all(p["key"] != "wont_last" for p in c.data["problems"])
    hass.states.async_set("sensor.battery_out", "512", {"unit_of_measurement": "W"})
    await advance(hass, freezer, 60)
    assert c.data["battery"]["runtime_min"] == pytest.approx(95 / 100 * 2048 / 512 * 60)


def _panel_house(hass):
    from .test_asking import add_panels

    panel = async_mock_service(hass, "nspanel_companion", "notify")
    clear = async_mock_service(hass, "nspanel_companion", "clear_notification")
    (device,) = add_panels(hass, "kitchen")
    return panel, clear, device


def _press_panel(hass, tag, action):
    hass.bus.async_fire("nspanel_companion_notification_action",
                        {"tag": tag, "action": action, "panel_name": "Kitchen panel"})


async def test_a_failed_off_answered_on_a_panel_is_told_to_the_panels(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    panel, clear, device = _panel_house(hass)
    storage(hass_storage, {"ask_panels": True})
    sw = Switches(hass)
    sw.failing.add(AC)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    q = c.data["question"]
    _press_panel(hass, f"backup_power_{q['id']}", "OFF")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.data["battery"]["ac_on"] is True
    d = panel[-1].data
    assert d["message"] == "Couldn’t turn AC off" and d["importance"] == "normal"
    assert "tag" not in d and d["device_id"] == [device]


async def test_a_panel_off_is_one_command_and_a_later_phone_keep_is_ignored(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    panel, clear, device = _panel_house(hass)
    storage(hass_storage, {"ask_panels": True})
    sw = Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    q = c.data["question"]
    assert q["kind"] == "keep"
    _press_panel(hass, f"backup_power_{q['id']}", "OFF")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert sw.calls.count(("turn_off", AC)) == 1
    hass.bus.async_fire("mobile_app_notification_action",
                        {"action": f"BACKUP_POWER_KEEP_{q['id']}", "sourceDeviceName": "Alex’s iPhone"})
    await hass.async_block_till_done(wait_background_tasks=True)
    await advance(hass, freezer, 60)
    assert sw.calls.count(("turn_off", AC)) == 1 and ("turn_on", AC) not in sw.calls
    assert c.data["battery"]["ac_on"] is False


async def test_the_ac_timeout_warning_follows_what_the_output_draws(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"power_out_entity": "sensor.battery_out", "ac_timeout_entity": "select.battery_timeout"})
    Switches(hass)
    house(hass, grid="unavailable", ac="on", level=78)
    hass.states.async_set("select.battery_timeout", "1 hr")
    hass.states.async_set("sensor.battery_out", "180", {"unit_of_measurement": "W"})
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 600)
    keys = lambda: {p["key"] for p in c.data["problems"]}  # noqa: E731
    assert c.data["state"] == "on_battery" and c.ac_idle_since is None
    assert "ac_timeout_on" not in keys()       # the house draws 180 W: the timeout cannot fire
    hass.states.async_set("sensor.battery_out", "0", {"unit_of_measurement": "W"})
    await advance(hass, freezer, 240)
    assert c.ac_idle_since is not None and "ac_timeout_on" not in keys()   # quiet, but not for 5 min yet
    await advance(hass, freezer, 90)
    assert "ac_timeout_on" in keys()           # quiet in an outage: it could
    hass.states.async_set("sensor.battery_out", "150", {"unit_of_measurement": "W"})
    await advance(hass, freezer, 30)
    assert c.ac_idle_since is None and "ac_timeout_on" not in keys()


async def test_when_the_power_comes_back_settings_save(hass, hass_storage, at_t0):
    freezer = at_t0
    storage(hass_storage, {})
    entry, c = await start(hass, freezer, fetched([]))
    assert await c.save_settings({"back_ask": True, "back_answer_min": 12, "back_answer": "keep"}) == {}
    assert (c.flow.settings.back_ask, c.flow.settings.back_answer_min, c.flow.settings.back_default) == (True, 12, "keep")
    assert await c.save_settings({"back_ask": "yes"}) == {"back_ask": "invalid:back_ask"}
    assert await c.save_settings({"back_answer_min": 0}) == {"back_answer_min": "invalid:back_answer_min"}
    assert await c.save_settings({"back_answer": "maybe"}) == {"back_answer": "invalid:back_answer"}
    assert await c.save_settings({"ac_off_after_outage": False}) == {"ac_off_after_outage": "invalid:ac_off_after_outage"}


async def test_power_back_asks_and_turns_ac_off_on_the_answer(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, {**ADDRESS, "back_ask": True})
    sw = Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # AC on for the window
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert await c.answer(c.data["question"]["id"], "keep", "Alex’s iPhone")
    c.keeper.apply(fetched([]), dt_util.utcnow(), True)  # no more cuts today
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 6 * 60)
    q = c.data["question"]
    assert q["reason"] == "back" and q["title"] == "The power is back"
    assert q["message"].startswith("Turn the battery’s AC off? AC turns off in 5 min")
    row = c.data["log"][-1]
    assert (row["text"], row["why"]) == ("Asked whether to turn AC off", "The power is back and the grid is steady")
    assert hass.states.get(AC).state == "on"
    assert await c.answer(q["id"], "off", "Alex’s iPhone")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(AC).state == "off"
    assert c.data["question"] is None


async def test_flaresolverr_address_is_checked_and_passed_to_the_read(hass, hass_storage, at_t0):
    freezer = at_t0
    storage(hass_storage, {**ADDRESS})
    entry, c = await start(hass, freezer, fetched([]))
    assert c.settings["flaresolverr_url"] == ""
    for bad in ("ftp://x:8191", "db21ed7f-flaresolverr:8191", "http://", " http://x:8191", 8191):
        assert await c.save_settings({"flaresolverr_url": bad}) == {"flaresolverr_url": "invalid:flaresolverr_url"}, bad
    assert await c.save_settings({"flaresolverr_url": "http://db21ed7f-flaresolverr:8191"}) == {}
    assert c.settings["flaresolverr_url"] == "http://db21ed7f-flaresolverr:8191"
    got = []

    async def fake(address, now, solver=None):
        got.append(solver)
        return fetched([])

    c.source.fetch = fake
    await c.check_schedule()
    assert got == ["http://db21ed7f-flaresolverr:8191"]


async def test_reads_through_flaresolverr_are_logged_when_they_start_and_end(hass, hass_storage, at_t0):
    from dataclasses import replace

    freezer = at_t0
    storage(hass_storage, {**ADDRESS, "flaresolverr_url": "http://fs:8191"})
    entry, c = await start(hass, freezer, fetched([]))
    c.source.fetch = AsyncMock(return_value=replace(fetched([]), via="flaresolverr"))
    await c.check_schedule()
    await c.check_schedule()
    rows = [(r["text"], r["why"]) for r in c.data["log"] if "FlareSolverr" in r["text"] or "directly" in r["text"]]
    assert rows == [("Schedule read through FlareSolverr", "The site asks for a browser check (Cloudflare)")]
    c.source.fetch = AsyncMock(return_value=fetched([]))
    await c.check_schedule()
    row = c.data["log"][-1]
    assert (row["text"], row["why"]) == ("Schedule read directly again", "The site’s browser check is off")
    assert c.data["schedule"]["via"] is None


async def test_charging_waits_for_ac_off_when_the_owner_chose_so(hass, hass_storage, at_t0, notify):
    """8 Dec 2026: AC off and charging start together; AC kept on, charging waits if set to."""
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER, "charge_ac_kept": "wait"})
    sw = Switches(hass)
    house(hass, ac="on", level=80, charger="off")
    _, c = await start(hass, freezer)
    await advance(hass, freezer, 8 * 60)
    assert ("turn_on", CHARGER) not in sw.calls
    assert c.data["charging"]["waits_for_ac"] is True
    waits = [e for e in c.data["log"] if e["text"] == "Charging waits for the battery’s AC to go off"]
    assert len(waits) == 1 and waits[0]["why"] == "AC is kept on · battery 80 %"
    hass.states.async_set(AC, "off")
    await advance(hass, freezer, 30)
    assert ("turn_on", CHARGER) in sw.calls
    assert c.data["log"][-1]["why"] == "Battery 80 % · the battery’s AC is off"
    assert await c.save_settings({"charge_ac_kept": "later"}) == {"charge_ac_kept": "invalid:charge_ac_kept"}
    assert await c.save_settings({"charge_wait_ac": 1}) == {"charge_wait_ac": "invalid:charge_wait_ac"}


async def test_kept_on_charges_anyway_by_default(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER})
    sw = Switches(hass)
    house(hass, ac="on", level=80, charger="off")
    _, c = await start(hass, freezer)
    assert (c.settings["charge_wait_ac"], c.settings["charge_ac_kept"]) == (True, "anyway")
    await advance(hass, freezer, 8 * 60)
    assert ("turn_on", CHARGER) in sw.calls


async def test_no_cut_with_asking_off_turns_ac_off_unasked_and_keeps_a_row(hass, hass_storage, at_t0, notify):
    """0.5.3: When a planned outage doesn't come gets ask / not ask, as the other two moments."""
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, {**ADDRESS, "off_ask": False})
    sw = Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    await advance(hass, freezer, 30 * 60)
    assert sw.calls[-1] == ("turn_on", AC)  # 20 min past the planned start: nothing yet
    await advance(hass, freezer, 15 * 60)
    assert c.data["question"] is None and sw.calls[-1] == ("turn_off", AC)
    assert any(e["text"] == "The planned outage didn’t come" and e["why"] == "Not asked, as set — turning AC off"
               for e in c.data["log"])
    [rec] = c.history.outages(T0, T0 + timedelta(days=1))
    assert (rec["no_cut"], rec["decision"], rec["not_asked"]) == (True, "off", True)


async def test_the_three_moments_settings_are_checked(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {})
    house(hass)
    _, c = await start(hass, at_t0)
    assert (c.settings["keep_after_min"], c.settings["back_after_min"], c.settings["off_ask"]) == (0, 5, True)
    assert await c.save_settings({"keep_after_min": 3, "back_after_min": 10, "off_ask": False}) == {}
    assert (c.flow.settings.keep_after_min, c.flow.settings.back_after_min, c.flow.settings.off_ask) == (3, 10, False)
    for key, bad in (("keep_after_min", -1), ("keep_after_min", 61), ("back_after_min", 0), ("off_ask", "no")):
        assert await c.save_settings({key: bad}) == {key: f"invalid:{key}"}, (key, bad)


async def test_readings_that_stop_moving_while_the_battery_runs_the_house_are_old(hass, hass_storage, at_t0, notify):
    """9 Dec 2026: EcoFlow's cloud sent nothing for an hour; the page showed 82 % as if it were current."""
    freezer = at_t0
    storage(hass_storage, {"power_out_entity": "sensor.battery_out"})
    Switches(hass)
    house(hass, grid="unavailable", ac="on", level=82)
    hass.states.async_set("sensor.battery_out", "294", {"unit_of_measurement": "W"})
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    read = dt_util.utcnow()
    assert c.data["battery"]["old"] is False
    await advance(hass, freezer, 11 * 60)
    b = c.data["battery"]
    assert b["old"] is True and abs(dt_util.parse_datetime(b["read_at"]) - read).total_seconds() <= 150
    assert problem(c, "readings_old") is None  # a problem only from 15 min
    await advance(hass, freezer, 5 * 60)
    assert problem(c, "readings_old") is not None
    hass.states.async_set(LEVEL, "68", {"unit_of_measurement": "%"})
    await advance(hass, freezer, 30)
    assert c.data["battery"]["old"] is False and problem(c, "readings_old") is None


async def test_an_idle_battery_standing_still_is_not_old(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"power_out_entity": "sensor.battery_out"})
    Switches(hass)
    house(hass, grid="on", ac="off", level=95)
    hass.states.async_set("sensor.battery_out", "0", {"unit_of_measurement": "W"})
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 40 * 60)
    assert c.data["battery"]["old"] is False


async def test_power_back_is_logged_when_the_grid_came_back_not_when_the_wait_ended(hass, hass_storage, at_t0, notify):
    """9 Dec 2026: the grid came back at 19:57; the log said "Power back" at 20:02, beside AC off,
    so the 5 min of steady grid looked skipped."""
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, {**ADDRESS})
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # AC on for the window
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    assert await c.answer(c.data["question"]["id"], "keep", "Living room panel")
    c.keeper.apply(fetched([]), dt_util.utcnow(), True)  # no more cuts today
    await advance(hass, freezer, 30 * 60)
    hass.states.async_set(GRID, "on")
    back = dt_util.utcnow()
    await advance(hass, freezer, 5 * 60 + 30)
    assert c.data["state"] == "standby"
    log = c.data["log"]
    row = next(e for e in log if e["text"] == "Power back")
    assert abs((dt_util.parse_datetime(row["at"]) - back).total_seconds()) <= 15
    off = next(e for e in log if e["text"] == "Battery AC turned off")
    back_hm = dt_util.as_local(dt_util.parse_datetime(row["at"])).strftime("%H:%M")
    assert off["why"] == f"Grid steady for 5 min since {back_hm} · no outage due within an hour"
    # the log stays in time order with the row dated back
    ats = [dt_util.parse_datetime(e["at"]) for e in log]
    assert ats == sorted(ats)


async def test_just_after_midnight_today_is_the_new_day(hass, hass_storage, freezer, notify):
    """11 Dec 2026, 00:05 in Kyiv: today's 10:00–13:30 cut showed under no day; "today" was still
    10 Dec, because the day was taken from the UTC time (22:05)."""
    from zoneinfo import ZoneInfo

    await hass.config.async_set_time_zone("Europe/Kyiv")
    kyiv = ZoneInfo("Europe/Kyiv")
    freezer.move_to(datetime(2026, 12, 11, 0, 5, tzinfo=kyiv))
    w = Window(datetime(2026, 12, 11, 10, 0, tzinfo=kyiv), datetime(2026, 12, 11, 13, 30, tzinfo=kyiv), frozenset({"2.2"}))
    storage(hass_storage, {**ADDRESS})
    Switches(hass)
    house(hass)
    entry, c = await start(hass, freezer, fetched([w], now=dt_util.utcnow()))
    await advance(hass, freezer, 30)
    assert [x["start"][:16] for x in c.data["windows_today"]] == ["2026-12-11T10:00"]
    assert c.data["windows_tomorrow"] == []


async def test_the_schedule_is_read_again_when_the_power_comes_back_and_15_min_later(hass, hass_storage, at_t0, notify):
    """11 Dec 2026: the cut ended at 11:15, 2 h 15 min before the planned 13:30; the provider changed the
    schedule after the fact, and it was only seen at the next regular read."""
    freezer = at_t0
    storage(hass_storage, {**ADDRESS})
    Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 120)
    reads = c.source.fetch.await_count
    hass.states.async_set(GRID, "on")
    await advance(hass, freezer, 30)
    assert c.source.fetch.await_count == reads + 1  # at once
    await advance(hass, freezer, 14 * 60)
    assert c.source.fetch.await_count == reads + 1
    await advance(hass, freezer, 90)
    assert c.source.fetch.await_count == reads + 2  # and 15 min later
    await advance(hass, freezer, 7 * 60)  # 28 min since start: before the regular read at 30
    assert c.source.fetch.await_count == reads + 2  # nothing more until the regular read
