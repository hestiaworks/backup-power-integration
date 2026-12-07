"""What 4 Dec showed: a planned outage taken off two minutes before it while the battery's cloud
wrongly read AC off, then put back an hour later as a shorter one; the battery's own AC timer."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.backup_power.view import hm
from custom_components.backup_power.volyn import Window

from .test_coordinator import (  # noqa: F401 - fixtures
    AC, ADDRESS, T0, Switches, advance, at_t0, fetched, house, notify, start, storage,
)

W = Window(T0 + timedelta(minutes=30), T0 + timedelta(hours=2), frozenset({"2.2"}))
BUTTON = "button.battery_reconnect"


def texts(c):
    return [(e["text"], e.get("why")) for e in c.data["log"]]


def rows(c):
    return c.history.outages(T0 - timedelta(days=1), T0 + timedelta(days=1))


async def armed(hass, hass_storage, freezer, settings=None):
    storage(hass_storage, {**ADDRESS, "near_checks": False, **(settings or {})})
    sw = Switches(hass)
    house(hass)
    _, c = await start(hass, freezer, fetched([W]))
    await advance(hass, freezer, 150)
    await advance(hass, freezer, 18 * 60)  # 10 min before: AC on
    assert sw.calls == [("turn_on", AC)]
    return sw, c


async def taken_off(hass, c):
    c.source.fetch.return_value = fetched([], now=dt_util.utcnow())
    await c.check_schedule()
    await hass.async_block_till_done()


async def test_off_glitch_then_taken_off_still_asks_and_turns_ac_off(hass, hass_storage, at_t0, notify):
    """07:50 AC on; 07:54 the cloud says off; 07:58 the window is gone; 07:59 the cloud says on."""
    sw, c = await armed(hass, hass_storage, at_t0)
    await advance(hass, at_t0, 4 * 60 + 30)
    hass.states.async_set(AC, "off")  # wrongly
    await advance(hass, at_t0, 4 * 60)
    await taken_off(hass, c)
    await advance(hass, at_t0, 30)
    assert c.data["question"] is None and c.data["state"] == "armed"  # the off is doubted: nothing closed
    assert f"{hm(W.start)}–{hm(W.end)} taken off the schedule" in [t for t, _ in texts(c)]
    hass.states.async_set(AC, "on")  # the cloud again
    await advance(hass, at_t0, 30)
    assert c.data["question"]["reason"] == "removed"
    await advance(hass, at_t0, 11 * 60)  # nobody answers: off
    assert sw.calls[-1] == ("turn_off", AC)


async def test_taken_off_with_ac_really_off_gets_an_outages_row(hass, hass_storage, at_t0, notify):
    _, c = await armed(hass, hass_storage, at_t0)
    await advance(hass, at_t0, 60)
    hass.states.async_set(AC, "off")
    await advance(hass, at_t0, 60)
    await taken_off(hass, c)
    await advance(hass, at_t0, 11 * 60)  # the doubt held: closed quietly
    assert c.data["state"] == "standby"
    text, why = texts(c)[-1]
    assert text == "Nothing to ask — AC is already off" and "taken off the schedule" in why
    [row] = [r for r in rows(c) if r.get("planned_start") == W.start]
    assert row["removed"] and row["was_off"] and row["decision"] is None


async def test_a_doubted_off_presses_reconnect_once(hass, hass_storage, at_t0, notify):
    presses = async_mock_service(hass, "button", "press")
    hass.states.async_set(BUTTON, "unknown")
    _, c = await armed(hass, hass_storage, at_t0, {"reconnect_entity": BUTTON})
    await advance(hass, at_t0, 60)
    hass.states.async_set(AC, "off")
    await advance(hass, at_t0, 60)
    assert [p.data["entity_id"] for p in presses] == [BUTTON]
    assert ("Asked the battery’s cloud again",
            f"AC read off by itself while waiting for the {hm(W.start)}–{hm(W.end)} outage") in texts(c)
    await taken_off(hass, c)
    await advance(hass, at_t0, 60)  # 90 s after the press: trusted
    assert c.data["state"] == "standby" and len(presses) == 1


async def test_no_reconnect_when_switched_off(hass, hass_storage, at_t0, notify):
    presses = async_mock_service(hass, "button", "press")
    hass.states.async_set(BUTTON, "unknown")
    _, c = await armed(hass, hass_storage, at_t0, {"reconnect_entity": BUTTON, "cloud_recheck": False})
    hass.states.async_set(AC, "off")
    await advance(hass, at_t0, 5 * 60)
    assert presses == []


async def test_timer_reset_switches_ac_off_and_on_every_50_min(hass, hass_storage, at_t0, notify):
    sw, c = await armed(hass, hass_storage, at_t0, {"timer_reset": True, "off_wait_min": 120})
    await advance(hass, at_t0, 49 * 60)
    assert sw.calls == [("turn_on", AC)]
    await advance(hass, at_t0, 90)
    assert sw.calls == [("turn_on", AC), ("turn_off", AC), ("turn_on", AC)]
    assert texts(c)[-1][0] == "Battery AC switched off and on again"
    assert not [t for t, _ in texts(c) if "not by Backup power" in t]


async def test_timer_reset_is_off_by_default(hass, hass_storage, at_t0, notify):
    sw, _ = await armed(hass, hass_storage, at_t0, {"off_wait_min": 120})
    await advance(hass, at_t0, 80 * 60)
    assert sw.calls == [("turn_on", AC)]


async def test_extra_reads_around_a_planned_start(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {**ADDRESS})
    Switches(hass)
    house(hass)
    _, c = await start(hass, at_t0, fetched([W]))
    base = c.source.fetch.call_count
    await advance(hass, at_t0, 50 * 60)
    # 15, 10, 5 min before 12:30 and 5, 10, 15 after, plus the regular read at 12:30
    assert c.source.fetch.call_count - base == 7


async def test_the_log_says_what_changed(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {**ADDRESS})
    Switches(hass)
    house(hass)
    _, c = await start(hass, at_t0, fetched([W]))
    later = Window(W.start + timedelta(hours=1), W.end, W.queues)
    c.source.fetch.return_value = fetched([later])
    await c.check_schedule()
    got = [t for t, _ in texts(c)][-2:]
    assert sorted(got) == sorted([f"New planned outage {hm(later.start)}–{hm(later.end)}",
                                  f"{hm(W.start)}–{hm(W.end)} taken off the schedule"])


async def test_a_read_after_a_failed_one_says_so(hass, hass_storage, at_t0, notify):
    from custom_components.backup_power.schedule import FetchResult
    storage(hass_storage, {**ADDRESS})
    Switches(hass)
    house(hass)
    _, c = await start(hass, at_t0, fetched([W]))
    c.source.fetch.return_value = FetchResult(False, T0, None, (), 0, (), (), "The site answered HTTP 502")
    await c.check_schedule()
    c.source.fetch.return_value = fetched([W])
    await c.check_schedule()
    assert [t for t, _ in texts(c)][-2:] == ["Couldn’t read the schedule", "Schedule read again"]


async def test_the_page_s_next_check_counts_the_extra_reads_near_a_planned_outage(hass, hass_storage, at_t0, notify):
    """7 Dec 2026: Now said "next check 15:20" at 14:50 while reads were due at 14:55 and 15:05."""
    storage(hass_storage, {**ADDRESS, "near_checks": True})
    house(hass)
    _, c = await start(hass, at_t0, fetched([W]))
    await advance(hass, at_t0, 150)
    assert datetime.fromisoformat(c.data["schedule"]["next_at"]) == W.start - timedelta(minutes=15)
    await advance(hass, at_t0, (W.start - timedelta(minutes=15) - dt_util.utcnow()).total_seconds() + 30)
    assert datetime.fromisoformat(c.data["schedule"]["next_at"]) == W.start - timedelta(minutes=10)


async def test_without_extra_reads_the_next_check_is_the_regular_one(hass, hass_storage, at_t0, notify):
    storage(hass_storage, {**ADDRESS, "near_checks": False})
    house(hass)
    _, c = await start(hass, at_t0, fetched([W]))
    await advance(hass, at_t0, 150)
    nxt = datetime.fromisoformat(c.data["schedule"]["next_at"])
    assert timedelta(0) < nxt - dt_util.utcnow() <= timedelta(minutes=30)
