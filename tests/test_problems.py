from datetime import datetime, timedelta, timezone

from custom_components.backup_power.grid import GridReading
from custom_components.backup_power.problems import (
    PROBLEM_KEYS,
    ProblemContext,
    evaluate,
)
from custom_components.backup_power.volyn import Window

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def grid(state="present", undetectable=False):
    return GridReading(state, NOW - timedelta(hours=1), False, undetectable)


def ctx(**kw):
    base = dict(now=NOW, grid=grid())
    base.update(kw)
    return ProblemContext(**base)


def by_key(c):
    return {p.key: p for p in evaluate(c)}


WINDOW = Window(NOW + timedelta(hours=4), NOW + timedelta(hours=7, minutes=30), frozenset({"1"}))

OPEN = {
    "wont_last": dict(next_window=WINDOW, runtime_min=130),
    "battery_unreachable": dict(battery_unreachable_since=NOW - timedelta(minutes=8)),
    "ac_timeout_on": dict(ac_timeout="30"),
    "schedule_stale": dict(schedule_stale_since=NOW - timedelta(minutes=135)),
    "battery_hot": dict(battery_temp=47),
    "battery_cold": dict(battery_temp=-2),
    "charger_not_charging": dict(
        outlet_on=True, outlet_on_since=NOW - timedelta(minutes=10), power_in=0
    ),
    "outlet_turns_on": dict(outlet_power_on_behavior="Previous"),
    "grid_undetectable": dict(grid=grid("unknown", True)),
    "health_low": dict(health=78),
    "nobody_answered": dict(last_nobody_answered=NOW - timedelta(hours=3)),
    "readings_old": dict(grid=grid("lost"), readings_at=NOW - timedelta(minutes=16), readings_active=True),
}
CLOSED = {
    "wont_last": dict(next_window=WINDOW, runtime_min=210),
    "battery_unreachable": dict(battery_unreachable_since=None),
    "ac_timeout_on": dict(ac_timeout="never"),
    "schedule_stale": dict(schedule_stale_since=None),
    "battery_hot": dict(battery_temp=45),
    "battery_cold": dict(battery_temp=0),
    "charger_not_charging": dict(
        outlet_on=True, outlet_on_since=NOW - timedelta(minutes=4), power_in=0
    ),
    "outlet_turns_on": dict(outlet_power_on_behavior="off"),
    "grid_undetectable": dict(grid=grid("unknown", False)),
    "health_low": dict(health=80),
    "nobody_answered": dict(last_nobody_answered=NOW - timedelta(hours=24)),
    "readings_old": dict(grid=grid("lost"), readings_at=NOW - timedelta(minutes=14), readings_active=True),
}


def test_catalogue_complete():
    assert set(OPEN) == set(PROBLEM_KEYS) == set(CLOSED)


def _mk(key):
    def opens():
        assert key in by_key(ctx(**OPEN[key]))

    def closed():
        assert key not in by_key(ctx(**CLOSED[key]))

    return opens, closed


for _k in PROBLEM_KEYS:
    _o, _c = _mk(_k)
    globals()[f"test_{_k}_opens"] = _o
    globals()[f"test_{_k}_closed"] = _c


def test_unreachable_critical_during_outage():
    since = NOW - timedelta(minutes=8)
    p = by_key(ctx(battery_unreachable_since=since, grid=grid("lost")))
    assert p["battery_unreachable"].severity == "critical"
    p = by_key(ctx(battery_unreachable_since=since))
    assert p["battery_unreachable"].severity == "warning"
    assert p["battery_unreachable"].since == since


def test_missing_entities_never_open_their_problem():
    assert evaluate(ctx()) == []


def test_copy_and_severities():
    p = by_key(
        ctx(
            **{
                **OPEN["wont_last"],
                "ac_timeout": "30",
                "battery_temp": 47,
                "health": 78,
                "schedule_stale_since": NOW - timedelta(minutes=135),
            }
        )
    )
    assert p["wont_last"].severity == "warning"
    assert "2 h 10 min" in p["wont_last"].detail
    assert "16:00–19:30" in p["wont_last"].detail
    assert "3 h 30 min" in p["wont_last"].detail
    assert p["ac_timeout_on"].title == "Battery’s own AC timeout is on (30 min)"
    assert p["battery_hot"].title == "Battery hot · 47 °C"
    assert p["health_low"].severity == "info"
    assert p["schedule_stale"].title == "Schedule not updated for 2 h 15 min"
    assert p["schedule_stale"].since == NOW - timedelta(minutes=135)


def test_grid_undetectable_copy():
    p = by_key(ctx(grid=grid("unknown", True)))["grid_undetectable"]
    assert p.severity == "critical"
    assert p.title == "Grid can’t be detected"
    assert "reference device" in p.detail and "Planned outages still turn AC on" in p.detail


def test_since_comes_from_context_else_now():
    first = NOW - timedelta(hours=2)
    p = by_key(ctx(battery_temp=47, since={"battery_hot": first}))
    assert p["battery_hot"].since == first
    assert by_key(ctx(battery_temp=47))["battery_hot"].since == NOW


def test_ac_timeout_values_case_insensitive():
    for v in ("never", "Never", "0", "off", "OFF"):
        assert "ac_timeout_on" not in by_key(ctx(ac_timeout=v))
    assert "ac_timeout_on" in by_key(ctx(ac_timeout="15"))


def test_thresholds_from_context():
    assert "battery_hot" in by_key(ctx(battery_temp=41, thresholds={"hot_c": 40}))
    assert "health_low" not in by_key(ctx(health=78, thresholds={"health_pct": 70}))
    assert "battery_cold" in by_key(ctx(battery_temp=3, thresholds={"cold_c": 5}))


def test_wont_last_canvas_sentence_with_values():
    p = by_key(ctx(**OPEN["wont_last"], load_w=290, charging_until=NOW + timedelta(hours=3, minutes=50)))["wont_last"]
    assert p.detail == (
        "At the current 290 W it has about 2 h 10 min; the 16:00\u201319:30 outage is "
        "3 h 30 min. It is charging until 15:50 \u2014 or turn something big off before 16:00."
    )


def test_wont_last_clauses_omitted_when_unknown():
    p = by_key(ctx(**OPEN["wont_last"]))["wont_last"]
    assert p.detail == "It has about 2 h 10 min; the 16:00\u201319:30 outage is 3 h 30 min."


def test_ac_timeout_detail_and_text_value():
    p = by_key(ctx(ac_timeout="30"))["ac_timeout_on"]
    assert "for 30 min \u2014" in p.detail
    p = by_key(ctx(ac_timeout="Standby"))["ac_timeout_on"]
    assert p.title.endswith("(Standby)")


def test_unreachable_last_seen():
    seen = NOW - timedelta(minutes=20)
    p = by_key(ctx(battery_unreachable_since=NOW - timedelta(minutes=8), battery_last_seen=seen))["battery_unreachable"]
    assert p.title == "Battery not reachable \u00b7 last seen 11:40"
    assert p.since == NOW - timedelta(minutes=8)


def test_unreachable_last_seen_falls_back_to_since():
    p = by_key(ctx(**OPEN["battery_unreachable"]))["battery_unreachable"]
    assert p.title == "Battery not reachable \u00b7 last seen 11:52"


def test_stale_canvas_sentences():
    p = by_key(ctx(**OPEN["schedule_stale"], schedule_read_at=NOW - timedelta(minutes=145),
                   next_window=WINDOW, refresh_min=15))["schedule_stale"]
    assert p.detail == (
        "energy.volyn.ua hasn\u2019t answered since 09:45. The schedule read at 09:35 "
        "is still used, so AC still turns on before 16:00. Trying every 15 min."
    )


def test_stale_clauses_omitted_when_unknown():
    p = by_key(ctx(**OPEN["schedule_stale"]))["schedule_stale"]
    assert p.detail == "energy.volyn.ua hasn\u2019t answered since 09:45. Trying every 30 min."


def test_nobody_answered_canvas_sentences():
    p = by_key(ctx(**OPEN["nobody_answered"], answer_timeout_min=5,
                   power_back_at=NOW - timedelta(hours=1)))["nobody_answered"]
    assert p.detail == (
        "At 09:00 the question went unanswered for 5 min, so AC turned off and Home "
        "Assistant went off with it. The power came back at 11:00. Clears itself after a day."
    )


def test_nobody_answered_clauses_omitted_when_unknown():
    p = by_key(ctx(**OPEN["nobody_answered"]))["nobody_answered"]
    assert p.detail == (
        "At 09:00 the question went unanswered, so AC turned off and Home Assistant "
        "went off with it. Clears itself after a day."
    )


# The battery's timeout fires only on a quiet output ("no loads connected").
QUIET = dict(ac_timeout="1 hr", load_known=True)


def test_timeout_lengths_as_the_battery_writes_them():
    from custom_components.backup_power.problems import timeout_minutes
    assert [timeout_minutes(v) for v in ("30", "30 min", "1 hr", "2hour", "24 hr", "Standby")] == [30, 30, 60, 120, 1440, None]


def test_a_house_that_draws_power_gets_no_warning():
    # AC on at 150–200 W: the idle stretch never starts.
    assert "ac_timeout_on" not in by_key(ctx(**QUIET, ac_idle_since=None))
    assert "ac_timeout_on" not in by_key(ctx(**QUIET, grid=grid("lost"), ac_idle_since=None))


def test_a_quiet_line_in_an_outage_warns_after_five_minutes():
    assert "ac_timeout_on" not in by_key(ctx(**QUIET, grid=grid("lost"), ac_idle_since=NOW - timedelta(minutes=4)))
    p = by_key(ctx(**QUIET, grid=grid("lost"), ac_idle_since=NOW - timedelta(minutes=5)))["ac_timeout_on"]
    assert p.title == "Battery may turn AC off by itself"
    assert "since 11:55" in p.detail and "after 1 hr with nothing drawn — during this outage" in p.detail
    assert p.since == NOW - timedelta(minutes=5)


def test_with_the_grid_there_and_no_turn_off_ahead_a_quiet_line_warns():
    # After an outage with AC left on, after "Keep on", or AC on by hand: nothing will turn it off.
    assert "ac_timeout_on" in by_key(ctx(**QUIET, ac_idle_since=NOW - timedelta(minutes=10), planned_off_at=None))


def test_backup_power_turning_ac_off_first_beats_the_battery():
    quiet = NOW - timedelta(minutes=10)
    # Off in 15 min; the battery's hour would end in 50: Backup power is first.
    assert "ac_timeout_on" not in by_key(ctx(**QUIET, ac_idle_since=quiet, planned_off_at=NOW + timedelta(minutes=15)))
    # A 10 min timeout ends now, before the planned off.
    assert "ac_timeout_on" in by_key(ctx(**{**QUIET, "ac_timeout": "10 min"}, ac_idle_since=quiet,
                                         planned_off_at=NOW + timedelta(minutes=15)))
    # A length it can't read is assumed short.
    assert "ac_timeout_on" in by_key(ctx(**{**QUIET, "ac_timeout": "Standby"}, ac_idle_since=quiet,
                                         planned_off_at=NOW + timedelta(minutes=15)))


def test_never_is_never_a_warning_even_on_a_quiet_line():
    assert "ac_timeout_on" not in by_key(ctx(**{**QUIET, "ac_timeout": "Never"}, grid=grid("lost"),
                                             ac_idle_since=NOW - timedelta(hours=1)))


def test_without_the_output_power_it_warns_as_before_and_says_what_to_pick():
    p = by_key(ctx(ac_timeout="30"))["ac_timeout_on"]
    assert p.title == "Battery’s own AC timeout is on (30 min)"
    assert "pick Output power in Settings › Devices" in p.detail


def test_not_charging_is_quiet_at_the_charge_limit():
    """3 Dec: the battery reached its own 96 % limit and stopped; the outlet was still on."""
    on = dict(outlet_on=True, outlet_on_since=NOW - timedelta(minutes=10), power_in=0)
    keys = lambda c: {p.key for p in evaluate(c)}
    assert "charger_not_charging" in keys(ctx(**on, level=80, charge_limit=95))
    assert "charger_not_charging" not in keys(ctx(**on, level=94, charge_limit=95))
    assert "charger_not_charging" not in keys(ctx(**on, level=96, charge_limit=95))


def test_wont_last_during_the_outage_counts_only_what_is_left_of_it():
    """8 Dec 2026, 11:40: 194 min left with 20 min of the 08:30–12:00 outage to go raised "won't last":
    it was weighed against the whole 3 h 30 min."""
    now_in = Window(NOW - timedelta(hours=3, minutes=10), NOW + timedelta(minutes=20), frozenset({"1"}))
    assert "wont_last" not in by_key(ctx(next_window=now_in, runtime_min=194))
    p = by_key(ctx(next_window=now_in, runtime_min=12, load_w=340))["wont_last"]
    assert p.title == "Battery won’t last this outage"
    assert p.detail == "At the current 340 W it has about 12 min; the outage is planned to end at 12:20, in 20 min."


def test_old_readings_name_their_age_and_what_brings_them_back():
    """9 Dec 2026: EcoFlow's cloud sent nothing from 16:55 to 17:54 while the battery ran the house."""
    p = by_key(ctx(grid=grid("lost"), readings_at=NOW - timedelta(minutes=55), readings_active=True))["readings_old"]
    assert p.severity == "warning"
    assert p.title == "The battery’s readings are 55 min old"
    assert "since 11:05" in p.detail and "EcoFlow app" in p.detail


def test_old_readings_only_count_while_the_battery_runs_the_house():
    old = NOW - timedelta(minutes=55)
    assert "readings_old" not in by_key(ctx(readings_at=old, readings_active=True))  # grid there
    assert "readings_old" not in by_key(ctx(grid=grid("lost"), readings_at=old, readings_active=False))  # idle: stands still
    assert "readings_old" not in by_key(ctx(grid=grid("lost"), readings_at=None, readings_active=True))


def test_wont_last_keeps_quiet_on_readings_ten_minutes_old():
    now_in = Window(NOW - timedelta(hours=1), NOW + timedelta(hours=2), frozenset({"1"}))
    assert "wont_last" in by_key(ctx(next_window=now_in, runtime_min=12, readings_at=NOW - timedelta(minutes=9), readings_active=True))
    assert "wont_last" not in by_key(ctx(next_window=now_in, runtime_min=12, readings_at=NOW - timedelta(minutes=10), readings_active=True))


def test_wont_last_shows_only_once_it_has_held_five_minutes():
    """8 Dec 2026: a kettle's few minutes (46 min left at that moment) is no reason to warn."""
    from custom_components.backup_power.problems import Problem, held

    def found():
        return [Problem("wont_last", "warning", "Battery won’t last this outage", "", NOW)]

    pending = {}
    assert held(found(), pending, NOW) == []
    assert held(found(), pending, NOW + timedelta(minutes=4)) == []
    assert [p.key for p in held(found(), pending, NOW + timedelta(minutes=5))] == ["wont_last"]
    # it passes: the wait starts over next time
    assert held([], pending, NOW + timedelta(minutes=6)) == [] and pending == {}
    assert held(found(), pending, NOW + timedelta(minutes=7)) == []


def test_other_problems_are_not_held():
    from custom_components.backup_power.problems import Problem, held

    p = Problem("battery_hot", "warning", "Battery hot · 47 °C", "", NOW)
    assert held([p], {}, NOW) == [p]
