"""Settings, snapshots and history survive a restart."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from homeassistant.helpers.storage import Store

from custom_components.backup_power import const
from custom_components.backup_power.store import BackupPowerStore, HistoryStore

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


async def test_settings_defaults_from_const(hass, hass_storage):
    store = BackupPowerStore(hass)
    await store.async_load()
    s = store.settings
    assert s["lead_min"] == const.DEFAULT_LEAD_MIN
    assert s["keep_answer"] == "off"
    assert s["off_wait_min"] == 30
    assert s["charge_start_below"] == 88
    assert s["battery_hot_c"] == 45
    assert s["command_tries"] == 3
    assert (s["city"], s["street"], s["house"]) == ("", "", "")
    assert s["use_schedule"] is True
    for key in ("grid_entity", "grid_voltage_entity", "reference_entity", "ac_entity",
                "level_entity", "charger_entity", "battery_temp_entity", "inverter_temp_entity",
                "health_entity", "cycles_entity", "power_in_entity", "power_out_entity",
                "time_to_full_entity", "time_left_entity", "max_charge_entity",
                "min_discharge_entity", "ac_timeout_entity", "connection_entity", "capacity_wh"):
        assert s[key] is None, key
    assert s["phones"] == []
    assert s["panels"] == "all"
    assert s["ask_ha"] and s["ask_panels"] and s["phone_alert"] == "time_sensitive"
    assert "critical_keep" not in s
    assert store.flow is None and store.note is None and store.last_seen is None
    assert store.clean_stop is False


async def test_round_trip_all_fields(hass, hass_storage):
    store = BackupPowerStore(hass)
    await store.async_load()
    store.settings["street"] = "Ковельська"
    store.settings["phones"] = ["notify.mobile_app_x"]
    store.flow = {"state": "armed", "since": "2026-12-02T10:00:00+00:00"}
    store.charging = {"on": True}
    store.schedule = {"rows": []}
    store.note = {"started": "2026-12-02T11:00:00+00:00"}
    store.last_seen = NOW
    store.clean_stop = True
    await store.async_save()

    again = BackupPowerStore(hass)
    await again.async_load()
    assert again.settings["street"] == "Ковельська"
    assert again.settings["phones"] == ["notify.mobile_app_x"]
    assert again.flow == store.flow
    assert again.charging == {"on": True}
    assert again.schedule == {"rows": []}
    assert again.note == store.note
    assert again.last_seen == NOW and again.last_seen.tzinfo is not None
    assert again.clean_stop is True


async def test_missing_keys_filled_unknown_kept(hass, hass_storage):
    hass_storage["backup_power"] = {
        "version": 1,
        "key": "backup_power",
        "data": {"settings": {"lead_min": 20, "future_option": 7}},
    }
    store = BackupPowerStore(hass)
    await store.async_load()
    assert store.settings["lead_min"] == 20
    assert store.settings["keep_answer_min"] == const.DEFAULT_KEEP_ANSWER_MIN
    assert store.settings["future_option"] == 7
    assert store.settings["panels"] == "all"  # a file from before the choice existed asks every panel
    await store.async_save()
    assert hass_storage["backup_power"]["data"]["settings"]["future_option"] == 7


async def test_critical_keep_becomes_a_time_sensitive_phone_alert(hass, hass_storage):
    # 0.1.x kept critical alerts on; 0.2.0 replaces the switch, and the owner chose time-sensitive for everyone.
    hass_storage["backup_power"] = {
        "version": 1, "key": "backup_power", "data": {"settings": {"critical_keep": True}},
    }
    store = BackupPowerStore(hass)
    await store.async_load()
    assert store.settings["phone_alert"] == "time_sensitive"
    assert "critical_keep" not in store.settings


async def test_note_saved_immediately(hass, hass_storage):
    store = BackupPowerStore(hass)
    await store.async_load()
    store.note = {"planned": False}
    with patch.object(Store, "async_delay_save") as delayed:
        await store.async_save()
    delayed.assert_not_called()
    assert hass_storage["backup_power"]["data"]["note"] == {"planned": False}
    assert hass_storage["backup_power"]["version"] == 1


async def test_log_trimmed_after_35_days(hass, hass_storage):
    h = HistoryStore(hass)
    await h.async_load()
    await h.add_log(NOW - timedelta(days=36), "ac", "old")
    await h.add_log(NOW - timedelta(days=35), "ac", "edge")
    await h.add_log(NOW, "ac", "new")
    texts = [e["text"] for e in h.log(NOW - timedelta(days=60), NOW + timedelta(days=1))]
    assert texts == ["edge", "new"]  # exactly 35 days old is kept


async def test_log_window_is_half_open(hass, hass_storage):
    h = HistoryStore(hass)
    await h.async_load()
    for i in range(3):
        await h.add_log(NOW + timedelta(hours=i), "ac", str(i))
    got = h.log(NOW, NOW + timedelta(hours=2))
    assert [e["text"] for e in got] == ["0", "1"]


async def test_outages_kept(hass, hass_storage):
    h = HistoryStore(hass)
    await h.async_load()
    old = NOW - timedelta(days=400)
    await h.add_outage({"started": old, "ended": old + timedelta(hours=2), "planned": True})
    await h.add_log(NOW, "ac", "x")  # trimming must not touch outages
    assert len(h.outages(old - timedelta(days=1), NOW)) == 1
    assert h.outages(old + timedelta(seconds=1), NOW) == []


async def test_history_datetime_round_trip(hass, hass_storage):
    h = HistoryStore(hass)
    await h.async_load()
    await h.add_outage({"started": NOW, "ended": NOW + timedelta(hours=1), "minutes_out": 60})
    await h.add_log(NOW, "ac", "on")
    await h.async_flush()
    raw = hass_storage["backup_power.history"]["data"]
    assert raw["outages"][0]["started"] == NOW.isoformat()
    assert raw["log"][0]["at"] == NOW.isoformat()

    again = HistoryStore(hass)
    await again.async_load()
    rec = again.outages(NOW - timedelta(days=1), NOW + timedelta(days=1))[0]
    assert rec["started"] == NOW and rec["started"].tzinfo is not None
    assert rec["ended"] == NOW + timedelta(hours=1)
    assert again.log(NOW, NOW + timedelta(seconds=1))[0]["at"] == NOW


async def test_history_saves_delayed(hass, hass_storage):
    h = HistoryStore(hass)
    await h.async_load()
    with patch.object(Store, "async_delay_save") as delayed:
        await h.add_log(NOW, "ac", "on")
    assert delayed.call_args.args[1] == 10


async def test_extra_round_trip(hass, hass_storage):
    store = BackupPowerStore(hass)
    await store.async_load()
    assert store.extra == {}
    store.extra["last_nobody_answered"] = NOW.isoformat()
    await store.async_save()
    again = BackupPowerStore(hass)
    await again.async_load()
    assert again.extra == {"last_nobody_answered": NOW.isoformat()}


async def test_log_keeps_why(hass, hass_storage):
    h = HistoryStore(hass)
    await h.async_load()
    await h.add_log(NOW, "schedule", "Battery AC turned on", "Planned outage in 10 min")
    await h.add_log(NOW, "ac", "plain")
    entries = h.log(NOW, NOW + timedelta(seconds=1))
    assert entries[0]["why"] == "Planned outage in 10 min"
    assert "why" not in entries[1]


async def test_the_old_show_on_now_switch_is_dropped(hass, hass_storage):
    # 0.3.0 had "Show what's drawing on Now"; 0.4.0 makes it a tab of its own.
    hass_storage["backup_power"] = {
        "version": 1, "key": "backup_power", "data": {"settings": {"drawing_show": False, "drawing_min_w": 40}},
    }
    store = BackupPowerStore(hass)
    await store.async_load()
    assert "drawing_show" not in store.settings and "drawing_min_w" not in store.settings
    assert store.settings["quick_check"] is True and store.settings["quick_every_s"] == 30
    assert store.settings["quick_on_draw"] is True and store.settings["quick_draw_w"] == 30


async def test_when_the_power_comes_back_defaults_and_the_old_switch_carried_over(hass, hass_storage):
    # 0.4.11: ask / wait / if nobody answers, as for when the power goes. Off by default, AC goes off.
    store = BackupPowerStore(hass)
    await store.async_load()
    s = store.settings
    assert (s["back_ask"], s["back_answer_min"], s["back_answer"]) == (False, 5, "off")
    assert "ac_off_after_outage" not in s and "ac_off_after_restore" not in s
    for old, answer in ((True, "off"), (False, "keep")):
        hass_storage["backup_power"] = {
            "version": 1, "key": "backup_power", "data": {"settings": {"ac_off_after_outage": old}},
        }
        store = BackupPowerStore(hass)
        await store.async_load()
        assert "ac_off_after_outage" not in store.settings
        assert store.settings["back_answer"] == answer and store.settings["back_ask"] is False
    # 0.4.9 and before: never on the page, so never chosen
    hass_storage["backup_power"]["data"]["settings"] = {"ac_off_after_restore": False}
    store = BackupPowerStore(hass)
    await store.async_load()
    assert "ac_off_after_restore" not in store.settings and store.settings["back_answer"] == "off"
    # a saved choice wins over the old switch
    hass_storage["backup_power"]["data"]["settings"] = {"ac_off_after_outage": False, "back_answer": "off"}
    store = BackupPowerStore(hass)
    await store.async_load()
    assert store.settings["back_answer"] == "off"


async def test_typical_draws_become_draws_when_on_and_the_20_w_limit_goes(hass, hass_storage):
    # 0.5.0: every draw shows; a typical draw is the device's figure when on.
    hass_storage["backup_power"] = {
        "version": 1, "key": "backup_power",
        "data": {"settings": {"drawing_min_w": 20, "typical_w": {"pod": 3, "tv": 60.5}}},
    }
    store = BackupPowerStore(hass)
    await store.async_load()
    s = store.settings
    assert "typical_w" not in s and "drawing_min_w" not in s
    assert s["draws"] == {"pod": {"on": 3, "off": None}, "tv": {"on": 60.5, "off": None}}
    assert (s["model_draws"], s["hidden"]) == ({}, [])


async def test_power_back_time_starts_from_the_steady_grid_already_set(hass, hass_storage):
    # 0.5.3: When the power comes back gets its own time; until set, it is what Charging's steady grid was.
    hass_storage["backup_power"] = {"version": 1, "key": "backup_power", "data": {"settings": {"steady_grid_min": 8}}}
    store = BackupPowerStore(hass)
    await store.async_load()
    assert (store.settings["back_after_min"], store.settings["steady_grid_min"]) == (8, 8)
    assert (store.settings["keep_after_min"], store.settings["off_ask"]) == (0, True)
