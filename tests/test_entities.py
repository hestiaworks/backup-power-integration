"""Entities of the Backup power device."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.backup_power import view
from custom_components.backup_power.problems import PROBLEM_KEYS

from .test_coordinator import AC, GRID, T0, Switches, advance, at_t0, house, notify, start, storage  # noqa: F401

SENSORS = ["state", "next_outage_start", "next_outage_end", "queue", "outages_today", "outages_this_month",
           "hours_off_this_month", "battery_runtime"]


async def _asking(hass, hass_storage, freezer, settings=None):
    storage(hass_storage, settings)
    Switches(hass)
    house(hass, ac="on")
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(GRID, "unavailable")
    await advance(hass, freezer, 45)
    return entry, c


async def test_entities_created_with_unique_ids(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    reg = er.async_get(hass)
    for key in SENSORS:
        assert reg.async_get_entity_id("sensor", "backup_power", f"backup_power_{key}") == f"sensor.backup_power_{key}"
    assert reg.async_get_entity_id("binary_sensor", "backup_power", "backup_power_outage") == "binary_sensor.backup_power_outage"
    for key in PROBLEM_KEYS:
        assert reg.async_get_entity_id("binary_sensor", "backup_power", f"backup_power_{key}") == f"binary_sensor.backup_power_{key}"
    assert hass.states.get("sensor.backup_power_state").state == "standby"
    assert hass.states.get("binary_sensor.backup_power_outage").state == "off"
    assert hass.states.get("sensor.backup_power_battery_runtime").state == "unknown"
    assert hass.states.get("binary_sensor.backup_power_outage").attributes.get("device_class") is None
    state = hass.states.get("sensor.backup_power_state")
    assert state.attributes["device_class"] == "enum" and len(state.attributes["options"]) == 7
    assert "question_id" not in state.attributes
    assert hass.states.get("sensor.backup_power_hours_off_this_month").attributes["unit_of_measurement"] == "h"
    for key in ("outages_today", "outages_this_month", "hours_off_this_month"):
        assert hass.states.get(f"sensor.backup_power_{key}").attributes["state_class"] == "total_increasing"
    assert hass.states.get("sensor.backup_power_battery_runtime").attributes["unit_of_measurement"] == "min"
    assert hass.states.get("sensor.backup_power_next_outage_start").attributes["device_class"] == "timestamp"
    device = reg and hass.data["device_registry"].async_get_device(identifiers={("backup_power", entry.entry_id)})
    assert device.name == "Backup power"


async def test_problem_sensor_attributes(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {"battery_temp_entity": "sensor.t"})
    Switches(hass)
    house(hass)
    hass.states.async_set("sensor.t", "50")
    entry, c = await start(hass, at_t0)
    on = hass.states.get("binary_sensor.backup_power_battery_hot")
    assert on.state == "on" and on.attributes["device_class"] == "problem"
    assert on.attributes["severity"] in ("critical", "warning", "info")
    assert on.attributes["title"] and on.attributes["detail"]
    off = hass.states.get("binary_sensor.backup_power_battery_cold")
    assert off.state == "off" and "severity" not in off.attributes


async def test_state_attributes_carry_question(hass, hass_storage, at_t0, notify):
    entry, c = await _asking(hass, hass_storage, at_t0)
    st = hass.states.get("sensor.backup_power_state")
    q = c.data["question"]
    assert st.state == "asking_keep"
    assert st.attributes["question_id"] == q["id"] and st.attributes["kind"] == "keep"
    assert st.attributes["deadline"] == q["deadline"]
    assert st.attributes["answers"] == ["keep", "off"]
    assert st.attributes["title"] == q["title"] == "Power is out"
    assert st.attributes["message"] == q["message"]
    assert hass.states.get("binary_sensor.backup_power_outage").state == "on"
    await c.answer(q["id"], "keep", "x")
    await hass.async_block_till_done()
    assert "question_id" not in hass.states.get("sensor.backup_power_state").attributes


async def test_queue_and_next_outage(hass, hass_storage, at_t0, notify):
    from custom_components.backup_power.volyn import Window
    from .test_coordinator import fetched

    storage(hass_storage, {"city": "Луцьк", "street": "Ковельська", "house": "12"})
    Switches(hass)
    house(hass)
    w = Window(T0 + timedelta(hours=5), T0 + timedelta(hours=8), frozenset({"2.1"}))
    entry, c = await start(hass, at_t0, fetched([w]))
    await c.check_schedule()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.backup_power_next_outage_start").state == (T0 + timedelta(hours=5)).isoformat()
    q = hass.states.get("sensor.backup_power_queue")
    assert q.attributes["fetched_at"] and "today" in q.attributes and "tomorrow" in q.attributes


async def test_entities_unavailable_when_unloading(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0)
    assert hass.states.get("sensor.backup_power_state").state == "standby"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.backup_power_state").state in ("unavailable", "unknown")


async def test_wont_last_name_and_entity_id(hass, hass_storage, at_t0, notify):
    storage(hass_storage)
    Switches(hass)
    house(hass)
    await start(hass, at_t0)
    st = hass.states.get("binary_sensor.backup_power_wont_last")
    assert st is not None and st.name == "Backup power Won’t last"


async def test_state_attributes_for_panels(hass, hass_storage, at_t0, notify):
    from custom_components.backup_power.volyn import Window
    from .test_coordinator import ADDRESS, fetched

    freezer = at_t0
    await hass.config.async_set_time_zone("Europe/Kyiv")  # the test default is US/Pacific
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=3), frozenset({"2.1"}))
    storage(hass_storage, {**ADDRESS, "power_in_entity": "sensor.power_in", "power_out_entity": "sensor.power_out"})
    Switches(hass)
    house(hass)
    hass.states.async_set("sensor.power_in", "0")
    hass.states.async_set("sensor.power_out", "310")
    entry, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    attrs = hass.states.get("sensor.backup_power_state").attributes
    assert attrs["grid"] == "present" and attrs["off_since"] is None and attrs["planned_window"] is None
    assert attrs["actual_today"] == [] and attrs["charging"] is False and attrs["power_out_w"] == 300
    assert attrs["battery_level"] == 80 and attrs["ac_on"] is False and attrs["problems"] == len(c.data["problems"])
    # a cut that began yesterday and ended today, and one that ended long ago: only the first overlaps today
    day = dt_util.start_of_local_day(T0)
    await c.history.add_outage({"started": day - timedelta(hours=2), "ended": day + timedelta(hours=1),
                                "planned": False, "minutes_out": 180, "ac_kept_on": True})
    await c.history.add_outage({"started": day - timedelta(days=1), "ended": day - timedelta(days=1, hours=-1),
                                "planned": False, "minutes_out": 60, "ac_kept_on": True})
    await advance(hass, freezer, 18 * 60)
    await advance(hass, freezer, 11 * 60)
    hass.states.async_set(GRID, "unavailable")
    hass.states.async_set("sensor.power_in", "120")
    await advance(hass, freezer, 45)
    attrs = hass.states.get("sensor.backup_power_state").attributes
    assert attrs["grid"] == "lost" and attrs["off_since"].endswith("+02:00")
    assert attrs["planned_window"] == {"start": view.iso(w.start), "end": view.iso(w.end)}
    assert attrs["charging"] is True
    assert attrs["problems"] == len(c.data["problems"]) and "ac_on" in attrs
    first, last = attrs["actual_today"][0], attrs["actual_today"][-1]
    assert len(attrs["actual_today"]) == 2
    assert first == {"start": view.iso(day - timedelta(hours=2)), "end": view.iso(day + timedelta(hours=1))}
    assert last == {"start": attrs["off_since"], "end": None}
    hass.states.async_set("sensor.power_in", "unknown")
    await advance(hass, freezer, 15)
    assert hass.states.get("sensor.backup_power_state").attributes["charging"] is None


async def test_panel_attributes_are_coarse_and_unrecorded(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {"power_out_entity": "sensor.power_out"})
    Switches(hass)
    house(hass)
    hass.states.async_set("sensor.power_out", "312.4")
    entry, c = await start(hass, at_t0)
    sensor = hass.data["entity_components"]["sensor"].get_entity("sensor.backup_power_state")
    assert sensor.extra_state_attributes["power_out_w"] == 300
    assert "grid" not in sensor._unrecorded_attributes and "question_id" not in sensor._unrecorded_attributes
    assert {"power_out_w", "actual_today", "planned_window", "off_since", "battery_level", "runtime_min",
            "ac_on", "charging", "problems"} == set(sensor._unrecorded_attributes)
    for raw, want in ((0, 0), (24, 0), (26, 50), (306, 300), (324, 300), (326, 350)):
        c.data["battery"]["power_out"] = raw
        assert sensor.extra_state_attributes["power_out_w"] == want
    c.data["battery"]["power_out"] = None
    assert sensor.extra_state_attributes["power_out_w"] is None
    for raw, want in ((None, None), (0, False), (10, False), (10.5, True), (120, True)):
        c.data["battery"]["power_in"] = raw
        assert sensor.extra_state_attributes["charging"] is want
    for raw, want in ((None, None), (122.0, 120), (123, 125), (2, 0), (47.6, 50)):
        c.data["battery"]["runtime_min"] = raw
        assert sensor.extra_state_attributes["runtime_min"] == want


async def test_queue_windows_are_iso_lists(hass, hass_storage, at_t0, notify):
    from custom_components.backup_power.volyn import Window
    from .test_coordinator import ADDRESS, fetched

    w = Window(T0 + timedelta(hours=5), T0 + timedelta(hours=8), frozenset({"2.1"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0, fetched([w]))
    await c.check_schedule()
    await hass.async_block_till_done()
    attrs = hass.states.get("sensor.backup_power_queue").attributes
    assert isinstance(attrs["today"], list) and isinstance(attrs["tomorrow"], list)
    for item in attrs["today"] + attrs["tomorrow"]:
        assert set(item) == {"start", "end", "queues"}
        assert dt_util.parse_datetime(item["start"]) and dt_util.parse_datetime(item["end"])
    assert attrs["today"] == [{"start": view.iso(w.start), "end": view.iso(w.end), "queues": ["2.1"]}]
