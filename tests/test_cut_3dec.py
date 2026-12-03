"""What the 3 Dec afternoon showed: AC switched outside Backup power, stale charging readings,
a planned outage taken off the schedule after AC went on for it."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.backup_power.volyn import Window

from .test_coordinator import (  # noqa: F401 - fixtures
    AC, ADDRESS, CHARGER, LEVEL, T0, Switches, advance, at_t0, fetched, house, notify, problem, start, storage,
)


def texts(c):
    return [(e["text"], e.get("why")) for e in c.data["log"]]


async def test_ac_switched_outside_backup_power_is_logged(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage)
    Switches(hass)
    house(hass, ac="off")
    _, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    hass.states.async_set(AC, "on")
    await advance(hass, freezer, 15)
    hass.states.async_set(AC, "off")
    await advance(hass, freezer, 15)
    hass.states.async_set(AC, "unavailable")  # the cloud reloading: not a switch
    hass.states.async_set(AC, "off")
    await advance(hass, freezer, 15)
    ours = [t for t in texts(c) if "not by Backup power" in t[0]]
    assert [t[0] for t in ours] == ["Battery AC turned on — not by Backup power",
                                    "Battery AC turned off — not by Backup power"]
    assert "AC timeout" in ours[1][1]


async def test_backup_powers_own_switch_is_not_logged_twice(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=2), frozenset({"2.2"}))
    storage(hass_storage, ADDRESS)
    sw = Switches(hass)
    house(hass)
    _, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)
    assert sw.calls == [("turn_on", AC)]
    assert not [t for t in texts(c) if "not by Backup power" in t[0]]
    assert texts(c)[-1][0] == "Battery AC turned on"


async def test_taken_off_the_schedule_is_asked_and_recorded(hass, hass_storage, at_t0, notify, hass_ws_client):
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=2), frozenset({"2.2"}))
    storage(hass_storage, ADDRESS)
    Switches(hass)
    house(hass)
    _, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # armed, AC on
    assert c.data["state"] == "armed"
    c.source.fetch.return_value = fetched([], now=dt_util.utcnow())
    await c.check_schedule()
    await advance(hass, freezer, 15)
    q = c.data["question"]
    assert q["kind"] == "off" and q["reason"] == "removed"
    assert q["title"] == "The planned outage was taken off the schedule"
    assert notify[-1].data["title"] == "The planned outage was taken off the schedule"
    assert texts(c)[-1][0] == "Asked whether to turn AC off"
    assert texts(c)[-1][1].endswith("outage was taken off the schedule")
    rec = c.history.outages(T0, T0 + timedelta(days=1))[-1]
    assert rec["no_cut"] and rec["removed"]


async def test_stale_input_power_does_not_say_not_charging(hass, hass_storage, at_t0, notify):
    """3 Dec 17:00–17:12: the battery's cloud kept input power at 0 W while it charged 90 → 95 %."""
    freezer = at_t0
    storage(hass_storage, {"charger_entity": CHARGER, "power_in_entity": "sensor.battery_in"})
    Switches(hass)
    house(hass, level=90, charger="on")
    hass.states.async_set("sensor.battery_in", "0", {"unit_of_measurement": "W"})
    _, c = await start(hass, freezer)
    await advance(hass, freezer, 7 * 60)
    assert problem(c, "charger_not_charging") is None  # 0 W, but not reported for minutes
    hass.states.async_set("sensor.battery_in", "0", {"unit_of_measurement": "W"}, force_update=True)
    await advance(hass, freezer, 15)
    assert problem(c, "charger_not_charging") is not None  # a fresh 0 W is a real warning


async def test_a_wrong_off_from_the_cloud_does_not_drop_the_outage(hass, hass_storage, at_t0, notify):
    """17:50 AC on; 17:52 the cloud says off (wrong for 35 min); 18:27 it says on again."""
    freezer = at_t0
    w = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=2), frozenset({"2.2"}))
    storage(hass_storage, ADDRESS)
    sw = Switches(hass)
    house(hass)
    _, c = await start(hass, freezer, fetched([w]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # 10 min before: AC on
    assert sw.calls == [("turn_on", AC)]
    await advance(hass, freezer, 150)
    hass.states.async_set(AC, "off")  # the cloud, wrongly
    await advance(hass, freezer, 30)
    assert c.data["state"] == "armed"
    text, why = texts(c)[-1]
    assert text == "Battery AC turned off — not by Backup power" and "still waiting for the" in why
    await advance(hass, freezer, 30 * 60)
    assert sw.calls == [("turn_on", AC)]  # never switched back on
    hass.states.async_set(AC, "on")  # the cloud catches up
    await advance(hass, freezer, 15 * 60)
    assert c.data["question"] is not None and c.data["question"]["kind"] == "off"  # start + 30 min, as usual
