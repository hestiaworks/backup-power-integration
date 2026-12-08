"""The battery's own time left, checked against its charge and load."""

from custom_components.backup_power.view import RuntimeCheck


def test_a_time_left_far_below_what_the_charge_gives_is_replaced():
    """8 Dec 2026: 285 min at 76 % and 337 W, then 46 min at 70 % and the same load (a 370 Wh battery,
    for a moment), then 232 min at 60 %. The 46 raised "won't last" for 40 minutes."""
    rc = RuntimeCheck()
    assert rc.minutes(285, 76, 337, None) == 285
    assert rc.minutes(270, 73, 337, None) == 270
    got = rc.minutes(46, 70, 337, None)
    assert 250 < got < 270  # 70 % of what the battery showed it holds, at 337 W
    assert rc.minutes(232, 60, 339, None) == 232


def test_with_one_reading_only_nothing_is_second_guessed():
    rc = RuntimeCheck()
    assert rc.minutes(46, 70, 337, None) == 46


def test_a_capacity_from_settings_is_the_reference_at_once():
    rc = RuntimeCheck()
    assert round(rc.minutes(46, 70, 337, 2048)) == round(0.7 * 2048 / 337 * 60)


def test_a_bigger_load_shortens_it_honestly():
    rc = RuntimeCheck()
    rc.minutes(285, 76, 337, None)
    rc.minutes(270, 73, 337, None)
    assert rc.minutes(60, 70, 1400, None) == 60  # 1.4 kW: 60 min is what 70 % gives


def test_little_or_no_load_or_no_level_is_taken_as_read():
    rc = RuntimeCheck()
    rc.minutes(285, 76, 337, None)
    rc.minutes(270, 73, 337, None)
    assert rc.minutes(46, 70, 20, None) == 46
    assert rc.minutes(46, None, 337, None) == 46
