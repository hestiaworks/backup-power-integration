"""Grid detection."""

from datetime import datetime, timedelta, timezone

from custom_components.backup_power.grid import GridDetector, GridInputs

T0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
AFTER_GRACE = T0 + timedelta(minutes=3)


def at(base, seconds):
    return base + timedelta(seconds=seconds)


def dev(state, voltage=None, reference=None, binary=False):
    return GridInputs(state, binary, voltage, reference)


def make():
    d = GridDetector(T0)
    d.update(AFTER_GRACE, dev("on"))  # settle to present
    return d


def test_binary_sensor_on_off():
    d = GridDetector(T0)
    assert d.update(AFTER_GRACE, dev("on", binary=True)).state == "present"
    assert d.update(at(AFTER_GRACE, 1), dev("off", binary=True)).state == "present"
    assert d.update(at(AFTER_GRACE, 31), dev("off", binary=True)).state == "lost"
    assert d.update(at(AFTER_GRACE, 40), dev("unavailable", binary=True)).state == "lost"  # held a while
    assert d.update(at(AFTER_GRACE, 341), dev("unavailable", binary=True)).state == "unknown"
    assert d.update(at(AFTER_GRACE, 50), dev("on", binary=True)).state == "present"


def test_unavailable_device_is_lost_after_debounce():
    d = make()
    t = at(AFTER_GRACE, 10)
    assert d.update(t, dev("unavailable")).state == "present"
    assert d.update(at(t, 29), dev("unavailable")).state == "present"
    r = d.update(at(t, 30), dev("unavailable"))
    assert r.state == "lost"
    assert r.since == at(t, 30)
    assert d.present_since is None


def test_short_blip_is_reboot_not_loss():
    d = make()
    t = at(AFTER_GRACE, 10)
    assert d.update(t, dev("unavailable")).state == "present"
    r = d.update(at(t, 10), dev("on"))
    assert r.state == "present" and r.rebooted
    assert d.update(at(t, 20), dev("on")).rebooted is False


def test_low_voltage_is_lost():
    d = make()
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("on", voltage=3.0))
    assert d.update(at(t, 30), dev("on", voltage=3.0)).state == "lost"
    assert d.update(at(t, 40), dev("on", voltage=230.0)).state == "present"


def test_voltage_none_is_ignored():
    d = make()
    assert d.update(at(AFTER_GRACE, 100), dev("on", voltage=None)).state == "present"


def test_voltage_applies_to_binary():
    d = make()
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("on", voltage=0.0, binary=True))
    assert d.update(at(t, 30), dev("on", voltage=0.0, binary=True)).state == "lost"


def test_reference_also_unavailable_is_unknown():
    d = GridDetector(T0)
    t = at(AFTER_GRACE, 10)
    assert d.update(t, dev("unavailable", reference="unavailable")).state == "unknown"
    assert d.update(at(t, 60), dev("unavailable", reference="unavailable")).state == "unknown"
    # reference reachable: it really is the grid
    d.update(at(t, 70), dev("unavailable", reference="on"))
    assert d.update(at(t, 100), dev("unavailable", reference="on")).state == "lost"


def test_reference_not_applied_to_binary_off_or_voltage():
    d = make()
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("off", reference="unavailable", binary=True))
    assert d.update(at(t, 30), dev("off", reference="unavailable", binary=True)).state == "lost"
    d2 = make()
    d2.update(t, dev("on", voltage=1.0, reference="unavailable"))
    assert d2.update(at(t, 30), dev("on", voltage=1.0, reference="unavailable")).state == "lost"


def test_unavailable_without_reference_counts_as_lost():
    d = make()
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("unavailable", reference=None))
    assert d.update(at(t, 30), dev("unavailable", reference=None)).state == "lost"


def test_unknown_or_missing_entity_is_unknown():
    d = GridDetector(T0)
    assert d.update(AFTER_GRACE, dev("unknown")).state == "unknown"
    assert d.update(at(AFTER_GRACE, 1), dev(None)).state == "unknown"


def test_unknown_becomes_undetectable_after_5_min():
    d = make()
    assert d.update(AFTER_GRACE + timedelta(seconds=1), dev(None)).undetectable is False
    assert d.update(at(AFTER_GRACE, 300), dev(None)).undetectable is False
    assert d.update(at(AFTER_GRACE, 301), dev(None)).undetectable is True
    d = make()
    d.update(AFTER_GRACE, dev(None))
    assert d.update(at(AFTER_GRACE, 299), dev(None)).undetectable is False
    assert d.update(at(AFTER_GRACE, 301), dev(None)).undetectable is True
    r = d.update(at(AFTER_GRACE, 310), dev("on"))
    assert r.state == "present" and r.undetectable is False


def test_startup_grace_reports_unknown():
    d = GridDetector(T0)
    r = d.update(at(T0, 60), dev("on"))
    assert r.state == "unknown" and r.undetectable is False
    r = d.update(at(T0, 119), dev(None))
    assert r.state == "unknown" and r.undetectable is False
    assert d.update(at(T0, 120), dev("on")).state == "present"


def test_undetectable_false_in_grace_even_if_long_configured_short():
    d = GridDetector(T0, undetectable_s=10)
    assert d.update(at(T0, 60), dev(None)).undetectable is False


def test_since_is_when_reported_state_changed():
    d = GridDetector(T0)
    assert d.update(at(T0, 5), dev("on")).since == T0
    r = d.update(AFTER_GRACE, dev("on"))
    assert r.since == AFTER_GRACE
    assert d.update(at(AFTER_GRACE, 50), dev("on")).since == AFTER_GRACE


def test_present_since_resets_on_reboot():
    d = make()
    assert d.present_since == AFTER_GRACE
    t = at(AFTER_GRACE, 100)
    d.update(t, dev("unavailable"))
    assert d.present_since == AFTER_GRACE
    d.update(at(t, 10), dev("on"))
    assert d.present_since == at(t, 10)
    d.update(at(t, 500), dev("on"))
    assert d.present_since == at(t, 10)


def test_present_since_none_while_not_present():
    d = GridDetector(T0)
    assert d.present_since is None
    d.update(AFTER_GRACE, dev("on"))
    assert d.present_since == AFTER_GRACE
    d.update(at(AFTER_GRACE, 10), dev(None))
    assert d.present_since == AFTER_GRACE  # a moment unreadable: still present
    d.update(at(AFTER_GRACE, 310), dev(None))
    assert d.present_since is None


def test_unknown_from_boot_undetectable_5_min_after_grace():
    d = GridDetector(T0)
    grace_end = at(T0, 120)
    assert d.update(at(T0, 60), dev(None)).undetectable is False
    assert d.update(at(grace_end, 299), dev(None)).undetectable is False
    assert d.update(at(grace_end, 300), dev(None)).undetectable is True


def test_unobserved_cut_is_reported_lost_then_present():
    d = make()
    t = at(AFTER_GRACE, 10)
    assert d.update(t, dev("unavailable")).state == "present"
    r = d.update(at(t, 60), dev("on"))  # back, but no update saw it lost
    assert r.state == "lost" and r.since == at(t, 30) and r.rebooted is False
    assert d.present_since is None
    r = d.update(at(t, 65), dev("on"))
    assert r.state == "present" and r.since == at(t, 65)
    assert d.present_since == at(t, 65)


def test_no_reboot_flag_from_unknown_or_grace():
    d = GridDetector(T0)
    d.update(at(T0, 10), dev("unavailable"))
    assert d.update(at(T0, 20), dev("on")).rebooted is False  # in grace
    d = GridDetector(T0)
    d.update(AFTER_GRACE, dev(None))  # unknown, not present
    d.update(at(AFTER_GRACE, 5), dev("unavailable"))
    assert d.update(at(AFTER_GRACE, 10), dev("on")).rebooted is False


def test_cut_during_startup_reported_lost_after_grace():
    d = GridDetector(T0)
    assert d.update(at(T0, 10), dev("unavailable")).state == "unknown"
    assert d.update(at(T0, 119), dev("unavailable")).state == "unknown"
    assert d.update(at(T0, 121), dev("unavailable")).state == "lost"


def test_lost_run_exactly_at_debounce_is_loss():
    d = make()
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("unavailable"))
    assert d.update(at(t, 30), dev("unavailable")).state == "lost"
    d = make()
    d.update(t, dev("unavailable"))
    r = d.update(at(t, 30), dev("on"))  # exactly debounce, never seen lost
    assert r.state == "lost" and r.rebooted is False


def test_present_since_after_lost_to_present():
    d = make()
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("unavailable"))
    d.update(at(t, 40), dev("unavailable"))
    assert d.present_since is None
    r = d.update(at(t, 100), dev("on"))
    assert r.state == "present" and r.since == at(t, 100) and r.rebooted is False
    assert d.present_since == at(t, 100)


def test_configure_changes_thresholds_and_keeps_state():
    d = make()
    d.configure(debounce_s=5, min_voltage=180, undetectable_s=60)
    assert d.update(at(AFTER_GRACE, 10), dev("on", voltage=200)).state == "present"
    d.update(at(AFTER_GRACE, 11), dev("on", voltage=170))
    assert d.update(at(AFTER_GRACE, 17), dev("on", voltage=170)).state == "lost"


def test_a_short_zigbee_hiccup_keeps_an_outage_on():
    """7 Dec 2026 16:25:54: the reference switch dropped off Zigbee for 15 s during an outage; with the
    grid plug already gone that read as "the radio is down", and the outage flipped to unknown."""
    d = GridDetector(T0)
    t = at(AFTER_GRACE, 10)
    d.update(t, dev("unavailable", reference="off"))
    assert d.update(at(t, 31), dev("unavailable", reference="off")).state == "lost"
    since = d.update(at(t, 32), dev("unavailable", reference="off")).since
    r = d.update(at(t, 100), dev("unavailable", reference="unavailable"))
    assert (r.state, r.since, r.undetectable) == ("lost", since, False)
    r = d.update(at(t, 115), dev("unavailable", reference="off"))
    assert (r.state, r.since) == ("lost", since)


def test_the_last_state_holds_until_the_device_is_undetectable():
    d = make()
    t = at(AFTER_GRACE, 10)
    assert d.update(t, dev(None)).state == "present"
    assert d.update(at(t, 299), dev(None)).state == "present"
    r = d.update(at(t, 300), dev(None))
    assert (r.state, r.undetectable) == ("unknown", True)
