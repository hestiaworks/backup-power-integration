"""Charging rules."""

from datetime import datetime, timedelta, timezone

from custom_components.backup_power.charging import ChargeSettings, Charging
from custom_components.backup_power.grid import GridReading
from custom_components.backup_power.volyn import Window

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
NOW = T0 + timedelta(minutes=10)
STEADY = T0  # present for 10 min at NOW


def grid(state="present"):
    return GridReading(state, T0, False, False)


def step(c, level, outlet_on=False, now=NOW, state="present", since=STEADY, win=None):
    return c.step(now, grid(state), since, level, outlet_on, win)


def test_starts_below_88_on_steady_grid():
    assert step(Charging(ChargeSettings()), 87) == "on"


def test_not_at_exactly_88():
    assert step(Charging(ChargeSettings()), 88) is None


def test_stops_at_95():
    assert step(Charging(ChargeSettings()), 95, outlet_on=True) == "off"


def test_holds_between_levels():
    c = Charging(ChargeSettings())
    assert step(c, 90, outlet_on=True) is None
    assert step(c, 90, outlet_on=False) is None


def test_no_command_when_already_wanted():
    c = Charging(ChargeSettings())
    assert step(c, 50, outlet_on=True) is None
    assert step(c, 99, outlet_on=False) is None


def test_waits_for_steady_grid():
    c = Charging(ChargeSettings())
    assert step(c, 50, since=NOW - timedelta(minutes=4, seconds=59)) is None
    assert step(c, 50, since=NOW - timedelta(minutes=5)) == "on"


def test_reboot_restarts_wait():
    c = Charging(ChargeSettings())
    assert step(c, 50) == "on"
    assert step(c, 50, since=NOW - timedelta(seconds=30)) is None


def test_no_present_since_no_on():
    assert step(Charging(ChargeSettings()), 50, since=None) is None


def test_never_on_while_grid_lost():
    c = Charging(ChargeSettings())
    assert step(c, 10, state="lost", since=None) is None
    assert step(c, 10, state="unknown", since=None) is None
    assert step(c, 10, state="lost") is None


def test_unknown_level_leaves_alone():
    assert step(Charging(ChargeSettings()), None, outlet_on=True) is None


def test_outlet_unavailable_leaves_alone():
    assert step(Charging(ChargeSettings()), 10, outlet_on=None) is None


def test_topup_within_2h_before_window():
    c = Charging(ChargeSettings())
    start = NOW + timedelta(hours=1, minutes=59)
    win = Window(start, start + timedelta(hours=3), frozenset({"1"}))
    assert step(c, 92, win=win) == "on"
    far = NOW + timedelta(hours=2, minutes=1)
    win = Window(far, far + timedelta(hours=3), frozenset({"1"}))
    assert step(c, 92, win=win) is None
    assert step(c, 95, outlet_on=False, win=win) is None


def test_topup_needs_steady_grid_and_ends_at_window():
    c = Charging(ChargeSettings())
    start = NOW + timedelta(hours=1)
    win = Window(start, start + timedelta(hours=3), frozenset({"1"}))
    assert step(c, 92, since=NOW - timedelta(minutes=1), win=win) is None
    past = Window(NOW - timedelta(minutes=1), NOW + timedelta(hours=2), frozenset())
    assert step(c, 92, win=past) is None


def test_manual_on_respected_until_stop_crossing():
    c = Charging(ChargeSettings())
    c.commanded("off")
    assert step(c, 80, outlet_on=True) is None  # owner switched it on
    assert step(c, 90, outlet_on=True) is None
    assert step(c, 94, outlet_on=True) is None
    assert step(c, 95, outlet_on=True) == "off"  # crossed stop: rules resume


def test_manual_off_respected_until_start_crossing():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 90, outlet_on=False) is None  # owner switched it off
    assert step(c, 89, outlet_on=False) is None
    assert step(c, 88, outlet_on=False) is None
    assert step(c, 87, outlet_on=False) == "on"


def test_no_manual_inference_before_commanded():
    c = Charging(ChargeSettings())
    assert step(c, 50, outlet_on=False) == "on"
    assert step(c, 50, outlet_on=False) == "on"


def test_manual_override_clears_on_outage():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 50, outlet_on=False) is None
    assert step(c, 50, outlet_on=False, state="lost", since=None) is None
    assert step(c, 50, outlet_on=False) == "on"


def test_override_ignores_crossings_before_it_began():
    c = Charging(ChargeSettings())
    c.commanded("off")
    assert step(c, 80, outlet_on=False) == "on"
    c.commanded("on")
    assert step(c, 90, outlet_on=False) is None  # manual off
    assert step(c, 91, outlet_on=False) is None


def test_snapshot_round_trip():
    c = Charging(ChargeSettings())
    c.commanded("on")
    step(c, 70, outlet_on=False)
    snap = c.snapshot()
    d = Charging(ChargeSettings(), snap)
    assert d.snapshot() == snap
    assert step(d, 70, outlet_on=False) is None  # still overridden
    assert step(d, 70, outlet_on=False, state="lost", since=None) is None


def test_charging_resumes_after_outage_when_outlet_returns_off():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 80, outlet_on=True) is None
    # outage: grid lost and the outlet is unavailable
    assert step(c, 80, outlet_on=None, state="lost", since=None) is None
    # grid back, outlet back (off), not yet steady
    back = NOW + timedelta(hours=1)
    assert step(c, 80, outlet_on=False, now=back, since=back) is None
    assert step(c, 80, outlet_on=False, now=back + timedelta(minutes=5), since=back) == "on"


def test_outlet_unavailable_resets_manual_inference():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 80, outlet_on=True) is None
    assert step(c, 80, outlet_on=None) is None
    assert c.snapshot()["override"] is False
    assert c.snapshot()["last_commanded"] is None
    assert step(c, 80, outlet_on=False) == "on"  # not read as a manual switch


def test_manual_off_survives_outlet_blip():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 60, outlet_on=False) is None  # owner switched it off
    assert step(c, 60, outlet_on=None) is None  # blip, grid present
    assert c.snapshot()["override"] is True
    assert step(c, 60, outlet_on=False) is None
    assert step(c, 60, outlet_on=False) is None


def test_crossing_across_level_none_gap():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 90, outlet_on=False) is None  # manual off
    assert step(c, None, outlet_on=False) is None
    assert step(c, 80, outlet_on=False) == "on"  # crossed start while level unknown


def test_topup_window_end_holds_between_levels():
    c = Charging(ChargeSettings())
    start = NOW + timedelta(minutes=30)
    win = Window(start, start + timedelta(hours=3), frozenset({"1"}))
    assert step(c, 92, win=win) == "on"
    c.commanded("on")
    assert step(c, 92, outlet_on=True, win=win) is None
    later = start + timedelta(minutes=1)
    assert step(c, 92, outlet_on=True, now=later, win=win) is None  # no off at 92
    end = start + timedelta(hours=3)
    assert step(c, 92, outlet_on=True, now=end, win=win) is None


def test_crossing_during_outlet_blip_clears_override():
    c = Charging(ChargeSettings())
    c.commanded("on")
    assert step(c, 90, outlet_on=False) is None  # manual off
    assert step(c, 87, outlet_on=None) is None  # crossed start during a blip
    assert c.snapshot()["override"] is False
    assert step(c, 87, outlet_on=False) == "on"


def test_topup_reached_once_does_not_restart_for_the_same_window():
    """3 Dec: 95 % reached, the battery read 94 % a minute later, and it switched every minute."""
    c = Charging(ChargeSettings())
    start = NOW + timedelta(minutes=30)
    win = Window(start, start + timedelta(hours=2), frozenset({"2.2"}))
    assert step(c, 94, win=win) == "on"
    c.commanded("on")
    assert step(c, 95, outlet_on=True, now=NOW + timedelta(minutes=1), win=win) == "off"
    c.commanded("off")
    assert step(c, 94, outlet_on=False, now=NOW + timedelta(minutes=2), win=win) is None
    assert step(c, 92, outlet_on=False, now=NOW + timedelta(minutes=5), win=win) is None
    # survives a restart
    c = Charging(ChargeSettings(), c.snapshot())
    assert step(c, 94, outlet_on=False, now=NOW + timedelta(minutes=6), win=win) is None
    # the normal rule still holds
    assert step(c, 87, outlet_on=False, now=NOW + timedelta(minutes=7), win=win) == "on"
    # a later window tops up again
    later = Window(start + timedelta(hours=4), start + timedelta(hours=6), frozenset({"2.2"}))
    c = Charging(ChargeSettings(), c.snapshot())
    assert step(c, 93, outlet_on=False, now=start + timedelta(hours=2, minutes=30), win=later) == "on"


def test_an_outlet_back_off_after_a_restart_is_not_the_owner_s_hand():
    """8 Dec 2026: charging started at 12:03, a 2-minute cut took Home Assistant down with it, and the
    plug came back off. Last commanded on, now off read as the owner turning it off: the module let the
    outlet be, and the battery waited at 44 % until it was turned on by hand."""
    c = Charging(ChargeSettings(), {"last_commanded": "on", "override": False})
    c.forget()  # Home Assistant started again: what happened meanwhile isn't known
    assert step(c, 44, outlet_on=False) == "on"


def test_a_hold_set_before_a_restart_stays():
    c = Charging(ChargeSettings(), {"last_commanded": "off", "override": True})
    c.forget()
    assert step(c, 44, outlet_on=False) is None


def test_the_grid_plug_rebooting_is_not_the_owner_s_hand():
    c = Charging(ChargeSettings())
    c.commanded("on")
    rebooted = GridReading("present", T0, True, False)
    assert c.step(NOW, rebooted, NOW, 44, False, None) is None  # the reboot restarts the steady wait
    assert step(c, 44, outlet_on=False, since=NOW - timedelta(minutes=30)) == "on"


# Charging waits for the battery's AC to go off (owner, 8 Dec 2026): AC off and charging start together.

def test_charging_waits_while_ac_is_held_on():
    c = Charging(ChargeSettings())
    assert c.step(NOW, grid(), STEADY, 44, False, None, ac_hold=True) is None
    assert c.waits_for_ac is True
    assert c.step(NOW, grid(), STEADY, 44, False, None, ac_hold=False) == "on"
    assert c.waits_for_ac is False


def test_a_hold_never_stops_a_charge_or_waits_when_nothing_is_wanted():
    c = Charging(ChargeSettings())
    assert c.step(NOW, grid(), STEADY, 96, True, None, ac_hold=True) == "off"  # full: off as always
    assert c.step(NOW, grid(), STEADY, 92, False, None, ac_hold=True) is None
    assert c.waits_for_ac is False  # nothing wanted, nothing waited for
