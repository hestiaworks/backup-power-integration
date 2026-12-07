"""The defaults and event names are named constants."""

from custom_components.backup_power import const


def test_defaults_and_events():
    assert const.DOMAIN == "backup_power"
    assert const.DEFAULT_LEAD_MIN == 10
    assert const.DEFAULT_KEEP_ANSWER_MIN == 5
    assert const.DEFAULT_OFF_WAIT_MIN == 30
    assert const.DEFAULT_OFF_ANSWER_MIN == 10
    assert (const.DEFAULT_BACK_ASK, const.DEFAULT_BACK_ANSWER_MIN, const.DEFAULT_BACK_ANSWER) == (False, 5, "off")
    assert const.EVENT_RESTORED == "backup_power_restored"
    assert const.EVENT_OUTAGE_STARTED == "backup_power_outage_started"


def test_const_version_matches_manifest():
    import json
    from pathlib import Path

    manifest = json.loads((Path(const.__file__).parent / "manifest.json").read_text())
    assert const.VERSION == manifest["version"] == "0.4.12"
