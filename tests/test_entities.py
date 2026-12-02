"""Entities of the Backup power device."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.helpers import entity_registry as er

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
