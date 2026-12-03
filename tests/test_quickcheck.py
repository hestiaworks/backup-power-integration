"""Asking the grid device directly."""

from datetime import datetime, timedelta, timezone

from custom_components.backup_power.grid import GridDetector, GridInputs
from custom_components.backup_power.quickcheck import QuickCheck

T0 = datetime(2026, 12, 3, 14, 34, tzinfo=timezone.utc)


def at(s):
    return T0 + timedelta(seconds=s)


def round_(q, sent, grid=False, reference=True, out_w=0.0):
    """One round sent at `sent`, the answers given, ended 10 s later."""
    assert q.step(at(sent), True, out_w, False)
    if grid:
        q.heard("grid")
    if reference:
        q.heard("reference")


def test_asks_every_30_s_while_ac_is_on_and_only_then():
    q = QuickCheck()
    assert q.step(at(0), False, 0, False) is False
    assert q.step(at(0), None, 0, False) is False
    assert q.step(at(0), True, 0, False) is True
    q.heard("grid"), q.heard("reference")
    assert q.step(at(10), True, 0, False) is False  # round ended, next not due
    assert q.step(at(29), True, 0, False) is False
    assert q.step(at(30), True, 0, False) is True


def test_battery_giving_power_asks_at_once():
    q = QuickCheck()
    round_(q, 0, grid=True)
    assert q.step(at(10), True, 469, False) is True  # 10 s after the last, not 30


def test_two_unanswered_in_a_row_with_the_reference_answering_is_silent():
    q = QuickCheck()
    round_(q, 0, grid=True)
    round_(q, 10, out_w=469)
    assert q.silent_since is None
    round_(q, 20, out_w=469)  # the first round ends here: one miss, so the next goes at once
    assert q.step(at(30), True, 469, False) is False  # the second round ends; next not due yet
    assert q.silent_since == at(10)  # since the first ask that went unanswered


def test_nobody_answering_is_the_radio_not_the_grid():
    q = QuickCheck()
    round_(q, 0, reference=False)
    round_(q, 30, reference=False)
    q.step(at(60), True, 0, False)
    assert q.silent_since is None


def test_a_miss_then_an_answer_starts_over():
    q = QuickCheck()
    round_(q, 0)
    round_(q, 10, grid=True)
    round_(q, 40)
    q.step(at(50), True, 0, False)
    assert q.silent_since is None


def test_any_message_from_the_device_clears_it():
    q = QuickCheck()
    round_(q, 0)
    round_(q, 10)
    q.step(at(20), True, 0, False)
    assert q.silent_since == at(0)
    q.heard("grid")  # a power report, or power back
    assert q.silent_since is None


def test_not_asked_once_home_assistant_already_shows_it_down():
    q = QuickCheck()
    assert q.step(at(0), True, 469, True) is False


def test_found_silent_it_is_still_asked_every_30_s():
    q = QuickCheck()
    round_(q, 0)
    round_(q, 10)
    assert q.step(at(20), True, 469, False) is False
    assert q.silent_since is not None
    assert q.step(at(39), True, 469, False) is False
    assert q.step(at(40), True, 469, False) is True


def test_answer_after_the_wait_does_not_count_for_the_round():
    q = QuickCheck()
    round_(q, 0, grid=False)
    q.step(at(10), True, 0, False)  # ended: one miss
    q.heard("grid")  # late, but still the device talking
    assert q.silent_since is None


# --- with the detector -----------------------------------------------------------

def test_detector_takes_silence_as_lost_without_its_own_wait():
    d = GridDetector(T0 - timedelta(minutes=5))
    assert d.update(at(0), GridInputs("on", False, 218.0, "on")).state == "present"
    r = d.update(at(25), GridInputs("on", False, 218.0, "on", silent_since=at(5)))
    assert r.state == "lost" and r.since == at(5)
    # Zigbee2MQTT catches up later: still the same outage
    r = d.update(at(92), GridInputs("unavailable", False, None, "on", silent_since=at(5)))
    assert r.state == "lost" and r.since == at(5)


def test_device_says_ignores_the_silence():
    d = GridDetector(T0 - timedelta(minutes=5))
    assert d.device_says(GridInputs("on", False, 218.0, "on", silent_since=at(5))) == "present"
    assert d.device_says(GridInputs("unavailable", False, None, "on")) == "lost"


def test_device_answering_again_brings_the_grid_back():
    d = GridDetector(T0 - timedelta(minutes=5))
    d.update(at(0), GridInputs("on", False, 218.0, "on"))
    d.update(at(25), GridInputs("on", False, 218.0, "on", silent_since=at(5)))
    r = d.update(at(40), GridInputs("on", False, 218.0, "on"))
    assert r.state == "present" and not r.rebooted


def test_configured_interval_and_draw():
    q = QuickCheck(every_s=60, draw_w=100)
    round_(q, 0, grid=True)
    assert q.step(at(30), True, 50, False) is False  # 30 s isn't due at 60
    assert q.step(at(30), True, 150, False) is True  # over 100 W: at once


def test_battery_output_trigger_switched_off():
    q = QuickCheck(every_s=30, draw_w=None)
    round_(q, 0, grid=True)
    assert q.step(at(10), True, 2000, False) is False  # only the regular asks
    assert q.step(at(30), True, 2000, False) is True
