"""What the Backup power page asks for over the websocket."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.backup_power import energy, websocket as ws
from custom_components.backup_power.schedule import FetchResult
from custom_components.backup_power.volyn import Row, Window

from .test_coordinator import (
    ADDRESS, AC, GRID, LEVEL, T0, Switches, advance, at_t0, fetched, house, notify, start, storage,  # noqa: F401
)

UTC = timezone.utc


async def ask(client, n, type_, **data):
    await client.send_json({"id": n, "type": f"backup_power/{type_}", **data})
    message = await client.receive_json()
    assert message["success"], message
    return message["result"]


async def setup(hass, hass_storage, at_t0, settings=None, fetch=None):
    storage(hass_storage, settings)
    Switches(hass)
    house(hass)
    entry, c = await start(hass, at_t0, fetch)
    return entry, c


def local(y, m, d, hh=0, mm=0) -> datetime:
    return dt_util.as_utc(datetime(y, m, d, hh, mm, tzinfo=dt_util.get_default_time_zone()))


def rec(started, minutes, planned=True, kept=False, by=None, decision=None, planned_start=None, no_cut=False,
        start_level=None, end_level=None):
    return {
        "started": started, "ended": started + timedelta(minutes=minutes), "planned": planned, "ac_kept_on": kept,
        "answered_by": by, "approximate": False, "level_at_start": start_level, "level_at_end": end_level,
        "minutes_out": minutes, "decision": decision, "planned_start": planned_start, "no_cut": no_cut,
    }


# --- one test per command ------------------------------------------------------------------------


async def test_subscribe_sends_now_updates_and_unsubscribes(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    before = len(c._listeners)
    await client.send_json({"id": 1, "type": "backup_power/subscribe"})
    assert (await client.receive_json())["success"]
    first = (await client.receive_json())["event"]
    assert first == c.data and first["state"] == "standby"
    assert len(c._listeners) == before + 1
    hass.states.async_set(LEVEL, "55", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    update = (await client.receive_json())["event"]
    assert update["battery"]["level"] == 55
    await client.send_json({"id": 2, "type": "unsubscribe_events", "subscription": 1})
    assert (await client.receive_json())["success"]
    assert len(c._listeners) == before


async def test_history_outages_with_kind_and_no_cut(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    t = T0 - timedelta(days=1)
    await c.history.add_outage(rec(t, 120, kept=True, by="Boss", decision="keep", start_level=90, end_level=60))
    await c.history.add_outage(rec(t - timedelta(days=1), 30, planned=False))
    await c.history.add_outage(rec(t - timedelta(days=2), 0, no_cut=True, decision="off"))
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "history", start="2026-11-25", end="2026-12-02")
    assert [o["kind"] for o in res["outages"]] == ["planned", "unplanned", "no_cut"]  # newest first
    first = res["outages"][0]
    assert first["minutes_out"] == 120 and first["answered_by"] == "Boss" and first["battery_used"] == 30
    assert first["started"] == dt_util.as_local(t).isoformat()
    assert first["ac_kept_on"] is True


async def test_history_kpis_without_power_entities(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    a = T0 - timedelta(days=1)
    await c.history.add_outage(rec(a, 120, kept=True, by="Boss", decision="keep",
                                   planned_start=a - timedelta(minutes=5)))
    await c.history.add_outage(rec(a - timedelta(days=1), 60, planned=False))
    await c.history.add_outage(rec(a - timedelta(days=2), 30, decision="off",
                                   planned_start=a - timedelta(days=2, minutes=-10) - timedelta(minutes=20)))
    await c.history.add_outage(rec(a - timedelta(days=3), 0, no_cut=True, decision="off", by="Boss"))
    client = await hass_ws_client(hass)
    k = (await ask(client, 1, "history", start="2026-11-26", end="2026-12-02"))["kpis"]
    assert k["outages"] == {"count": 3, "planned": 2, "unplanned": 1}
    assert k["total_minutes"] == 210 and k["per_day_min"] == 30
    assert k["no_cut"]["count"] == 1 and len(k["no_cut"]["dates"]) == 1
    assert k["longest"] == {"minutes": 120, "started": dt_util.as_local(a).isoformat(),
                            "ended": dt_util.as_local(a + timedelta(minutes=120)).isoformat()}
    assert k["ac_kept_on"] == {"kept": 1, "total": 4, "off_no_answer": 1, "off_by_you": 1, "not_asked": 0, "already_off": 1}
    assert k["planned_vs_real_start_min"] == 7.5  # +5 and +10
    assert k["from_battery_kwh"] is None and k["charged"] is None


async def test_history_kpis_empty_are_null(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    k = (await ask(client, 1, "history", start="2026-11-26", end="2026-12-02"))["kpis"]
    assert k["outages"]["count"] == 0 and k["longest"] is None and k["ac_kept_on"] is None
    assert k["planned_vs_real_start_min"] is None and k["per_day_min"] is None


async def test_history_kpis_with_power_entities(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0, {
        "power_out_entity": "sensor.power_out", "power_in_entity": "sensor.power_in", "charger_entity": "switch.charger",
        "level_entity": LEVEL})
    hass.states.async_set("sensor.power_out", "0")
    hass.states.async_set("sensor.power_in", "0")
    hass.states.async_set("switch.charger", "off")
    a = T0 - timedelta(days=1)
    await c.history.add_outage(rec(a, 120))
    await c.history.add_outage(rec(a - timedelta(days=1), 60, planned=False))
    await c.history.add_charge({"started": a, "ended": a + timedelta(hours=1), "reason": "after_outage", "kwh": 0.5})
    await c.history.add_charge({"started": a + timedelta(hours=5), "ended": a + timedelta(hours=6),
                                "reason": "top_up", "kwh": 0.5})
    await c.history.add_charge({"started": a + timedelta(hours=8), "ended": a + timedelta(hours=9),
                                "reason": "level", "kwh": None})
    t0, t1 = (T0 - timedelta(days=9)).timestamp(), T0.timestamp()

    async def series(hass_, entity_id, s, e):
        # 1 kW out; 0.5 kW in as kW converted to W by the reader
        return [(t0, 1000.0), (t1, 1000.0)]

    client = await hass_ws_client(hass)
    from custom_components.backup_power import energy

    with patch.object(ws, "_series", series), patch.object(energy, "series", series):
        k = (await ask(client, 1, "history", start="2026-11-26", end="2026-12-02"))["kpis"]
    assert k["from_battery_kwh"] == 3.0  # 180 min at 1 kW
    assert k["charged"] == {"kwh": 2.0, "count": 3,  # the third, without stored energy, is read: 1 kW for 1 h
                             "top_up": 1, "after_outage": 1, "level": 1}


async def test_history_bars_group_across_month_boundary_in_local_time(
        hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    await c.history.add_outage(rec(local(2026, 11, 29, 23), 120))  # Sunday night into Monday
    await c.history.add_outage(rec(local(2026, 11, 30, 23), 120, planned=False))  # into 1 December
    await c.history.add_outage(rec(local(2026, 11, 30, 10), 0, no_cut=True))
    client = await hass_ws_client(hass)
    q = {"start": "2026-11-23", "end": "2026-12-02"}

    def flat(res):
        return [(b["start"][:10], b["planned_min"], b["unplanned_min"], b["no_cut"]) for b in res["bars"]]

    day = flat(await ask(client, 1, "history", group="day", **q))
    assert day[:3] == [("2026-11-23", 0, 0, 0), ("2026-11-24", 0, 0, 0), ("2026-11-25", 0, 0, 0)]
    assert dict((d, v) for d, *v in day)["2026-11-29"] == [60, 0, 0]
    assert dict((d, v) for d, *v in day)["2026-11-30"] == [60, 60, 1]
    assert dict((d, v) for d, *v in day)["2026-12-01"] == [0, 60, 0]
    week = flat(await ask(client, 2, "history", group="week", **q))
    assert week == [("2026-11-23", 60, 0, 0), ("2026-11-30", 60, 120, 1)]
    month = flat(await ask(client, 3, "history", group="month", **q))
    assert month == [("2026-11-01", 120, 60, 1), ("2026-12-01", 0, 60, 0)]
    assert (await ask(client, 4, "history", group="month", **q))["bars"][0]["start"] == \
        dt_util.start_of_local_day(datetime(2026, 11, 1)).isoformat()


async def test_history_battery_downsamples_to_the_cap_and_shades_grid_off(
        hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    await c.history.add_outage(rec(T0 - timedelta(days=1), 60, kept=True))
    base = (T0 - timedelta(days=5)).timestamp()
    many = [(base + i * 60, float(i % 100)) for i in range(5000)]

    async def series(hass_, entity_id, s, e):
        return many

    client = await hass_ws_client(hass)
    with patch.object(ws, "_series", series):
        res = await ask(client, 1, "history", start="2026-11-26", end="2026-12-02")
    pts = res["battery"]["level"]
    assert 1000 < len(pts) <= ws.MAX_POINTS
    assert pts[-1] == [many[-1][0], many[-1][1]]  # the last value is kept
    assert [p[0] for p in pts] == sorted(p[0] for p in pts)
    [span] = res["battery"]["grid_off"]
    assert span["start"] == dt_util.as_local(T0 - timedelta(days=1)).isoformat() and span["ac_kept_on"] is True


def test_downsample_and_integrate():
    pts = [(float(i), float(i)) for i in range(10)]
    assert ws.downsample(pts, 20) == pts
    small = ws.downsample([(float(i), float(i)) for i in range(5000)], 100)
    assert len(small) <= 100 and small[-1] == (4999.0, 4999.0)
    # recorder rows are changes: each value holds until the next, and until the span's end
    steps = [(0.0, 1000.0), (1800.0, 3000.0)]
    assert energy.integrate_kwh(steps, [(0.0, 3600.0)]) == pytest.approx(2.0)  # 0.5 kWh + 1.5 kWh
    assert energy.integrate_kwh(steps, [(900.0, 2700.0)]) == pytest.approx(1.0)  # 0.25 + 0.75 (clipped)
    assert energy.integrate_kwh(steps, [(7200.0, 10800.0)]) == pytest.approx(3.0)  # held past the last row
    assert energy.integrate_kwh([], [(0.0, 10.0)]) == 0


@pytest.mark.recorder
async def test_history_reads_the_recorder(hass, hass_storage, at_t0, notify, hass_ws_client):
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

    entry, c = await setup(hass, hass_storage, at_t0, {"level_entity": LEVEL, "power_out_entity": "sensor.power_out"})
    a = T0 - timedelta(hours=3)
    await c.history.add_outage(rec(a, 60))
    for minutes, level, power in ((-200, 90, 0), (-180, 80, 1), (-150, 70, 1.5), (-100, 60, 0)):
        at_t0.move_to(T0 + timedelta(minutes=minutes))
        hass.states.async_set(LEVEL, str(level), {"unit_of_measurement": "%"})
        hass.states.async_set("sensor.power_out", str(power), {"unit_of_measurement": "kW"})
        await async_wait_recording_done(hass)
    at_t0.move_to(T0)
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "history", start="2026-12-02", end="2026-12-03")
    assert [p[1] for p in res["battery"]["level"]] == [90.0, 80.0, 70.0, 60.0]
    assert res["kpis"]["from_battery_kwh"] == 1.25  # 1 kW for 30 min, then 1.5 kW for 30 min: each value holds until the next


async def test_settings_get_returns_settings_and_candidates(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    hass.states.async_set("sensor.pack", "50", {"device_class": "battery", "friendly_name": "Pack level"})
    hass.states.async_set("sensor.other", "1", {"device_class": "humidity"})
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "settings/get")
    assert res["settings"]["grid_entity"] == GRID and res["settings"]["lead_min"] == 10
    level = res["candidates"]["level_entity"]
    assert {"entity_id": "sensor.pack", "name": "Pack level"} in level
    assert all(r["entity_id"] != "sensor.other" for r in level)
    assert any(r["entity_id"] == AC for r in res["candidates"]["ac_entity"])
    assert all(r["entity_id"].startswith("switch.") for r in res["candidates"]["ac_entity"])


async def test_ac_timeout_can_be_a_dropdown(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    hass.states.async_set("select.pack_ac_timeout", "30 min", {"options": ["Never", "30 min", "1 hr"]})
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "settings/get")
    assert any(r["entity_id"] == "select.pack_ac_timeout" for r in res["candidates"]["ac_timeout_entity"])


async def test_settings_save_and_invalid_field(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    assert await ask(client, 1, "settings/save", settings={"lead_min": 15}) == {"ok": True}
    assert c.settings["lead_min"] == 15
    await client.send_json({"id": 2, "type": "backup_power/settings/save", "settings": {"lead_min": 0}})
    message = await client.receive_json()
    assert not message["success"] and message["error"]["code"] == "invalid:lead_min"
    assert c.settings["lead_min"] == 15


async def test_find_queue(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    day = dt_util.start_of_local_day(T0)
    w = Window(day + timedelta(hours=16), day + timedelta(hours=19, minutes=30), frozenset({"2.1"}))
    row = Row("Ковельська", "10-14", "2.1", day.date(), ((w.start.time(), w.end.time()),))
    result = FetchResult(True, T0, T0, (day.date(),), 1, (row,), (w,), None)
    c.source.fetch = AsyncMock(return_value=result)
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "find_queue", **ADDRESS)
    assert res["ok"] and res["queues"] == ["2.1"]
    assert res["rows"][0]["houses"] == "10-14" and res["rows"][0]["queue"] == "2.1"
    assert [x["queues"] for x in res["today"]] == [["2.1"]] and res["tomorrow"] == []
    address = c.source.fetch.await_args.args[0]
    assert (address.city, address.house) == ("Луцьк", "12")


async def test_answer_by_the_connection_user(hass, hass_storage, at_t0, notify, hass_ws_client, hass_admin_user):
    from .test_entities import _asking

    entry, c = await _asking(hass, hass_storage, at_t0)
    qid = c.data["question"]["id"]
    client = await hass_ws_client(hass)
    assert await ask(client, 1, "answer", question_id=qid, answer="keep") == {"ok": True}
    assert c.store.note["answered_by"] == hass_admin_user.name
    await client.send_json({"id": 2, "type": "backup_power/answer", "question_id": qid, "answer": "keep"})
    message = await client.receive_json()
    assert not message["success"] and message["error"]["code"] == "no_question"


async def test_check_schedule(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0, ADDRESS)
    client = await hass_ws_client(hass)
    before = c.source.fetch.await_count
    res = await ask(client, 1, "check_schedule")
    assert res["ok"] is True and c.source.fetch.await_count == before + 1


async def test_check_schedule_without_address(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    res = await ask(await hass_ws_client(hass), 1, "check_schedule")
    assert res["ok"] is False and res["error"]


async def test_links_shape(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    MockConfigEntry(domain="room_thermostat").add_to_hass(hass)
    c.store.extra["links"] = {"ebus_boiler": {"entry_id": "01J", "version": "0.17.0"}}
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "links")
    assert res["self"] == "backup_power" and res["version"] == "0.4.12"
    rows = {m["domain"]: m for m in res["modules"]}
    assert list(rows) == ["ebus_boiler", "room_thermostat"]  # only what is installed
    assert rows["ebus_boiler"]["state"] == "linked"
    assert rows["room_thermostat"]["state"] == "none"
    assert set(rows["ebus_boiler"]) >= {"domain", "state", "version", "needs", "newer", "facts"}


async def _fake_module(hass, domain, *, unlink_fails=False):
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import HomeAssistantError

    calls = []

    async def link(call):
        calls.append(("link", dict(call.data)))
        return {"entry_id": "OTHER", "version": "0.17.0"}

    async def unlink(call):
        calls.append(("unlink", dict(call.data)))
        if unlink_fails:
            raise HomeAssistantError("no")
        return {"entry_id": "OTHER", "version": "0.17.0"}

    hass.services.async_register(domain, "link", link, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(domain, "unlink", unlink, supports_response=SupportsResponse.ONLY)
    return calls


async def test_link_and_unlink(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    calls = await _fake_module(hass, "ebus_boiler")
    client = await hass_ws_client(hass)
    assert await ask(client, 1, "link", domain="ebus_boiler") == {"linked": "ebus_boiler"}
    assert calls == [("link", {"domain": "backup_power", "entry_id": entry.entry_id, "version": "0.4.12"})]
    assert c.store.extra["links"]["ebus_boiler"] == {"entry_id": "OTHER", "version": "0.17.0"}
    assert await ask(client, 2, "unlink", domain="ebus_boiler") == {"unlinked": "ebus_boiler"}
    assert calls[-1] == ("unlink", {"domain": "backup_power"}) and "ebus_boiler" not in c.store.extra["links"]


async def test_link_without_a_service_is_a_readable_error(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "backup_power/link", "domain": "nspanel_companion"})
    message = await client.receive_json()
    assert not message["success"] and message["error"]["message"] == "This module can’t be linked yet"
    await client.send_json({"id": 2, "type": "backup_power/link", "domain": "other"})
    assert (await client.receive_json())["error"]["code"] == "unknown_module"


async def test_unlink_kept_when_the_other_module_refuses(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    await _fake_module(hass, "ebus_boiler", unlink_fails=True)
    c.store.extra["links"] = {"ebus_boiler": {"entry_id": "OTHER", "version": "0.17.0"}}
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "backup_power/unlink", "domain": "ebus_boiler"})
    message = await client.receive_json()
    assert not message["success"] and message["error"]["code"] == "refused"
    assert "ebus_boiler" in c.store.extra["links"]


@pytest.mark.parametrize("command, data", [
    ("subscribe", {}), ("history", {"start": "2026-12-01", "end": "2026-12-02"}), ("settings/get", {}),
    ("settings/save", {"settings": {}}), ("find_queue", {"city": "a", "street": "b", "house": "1"}),
    ("answer", {"question_id": "x", "answer": "keep"}), ("check_schedule", {}), ("links", {}),
    ("link", {"domain": "ebus_boiler"}), ("unlink", {"domain": "ebus_boiler"}),
    ("test_question", {}), ("test_question/cancel", {}),
])
async def test_non_admin_refused(hass, hass_storage, at_t0, notify, hass_ws_client, hass_read_only_access_token,
                                 command, data):
    await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json({"id": 1, "type": f"backup_power/{command}", **data})
    message = await client.receive_json()
    assert not message["success"] and message["error"]["code"] == "unauthorized"


async def test_history_charge_without_stored_energy_is_read_from_power_in(
        hass, hass_storage, at_t0, notify, hass_ws_client):
    from custom_components.backup_power import energy

    entry, c = await setup(hass, hass_storage, at_t0, {"charger_entity": "switch.charger",
                                                       "power_in_entity": "sensor.power_in"})
    a = T0 - timedelta(days=1)
    await c.history.add_charge({"started": a, "ended": a + timedelta(hours=2), "reason": "level", "kwh": None})
    asked = []

    async def series(hass_, entity_id, s, e):
        asked.append((entity_id, s, e))
        return [(a.timestamp(), 500.0)]

    with patch.object(energy, "series", series):
        k = (await ask(await hass_ws_client(hass), 1, "history", start="2026-11-26", end="2026-12-02"))["kpis"]
    assert k["charged"]["kwh"] == 1.0 and asked == [("sensor.power_in", a, a + timedelta(hours=2))]


async def test_from_battery_is_null_when_the_recorder_has_nothing(hass, hass_storage, at_t0, notify, hass_ws_client):
    from custom_components.backup_power import energy

    entry, c = await setup(hass, hass_storage, at_t0, {"power_out_entity": "sensor.power_out"})
    await c.history.add_outage(rec(T0 - timedelta(days=1), 60))

    async def series(hass_, entity_id, s, e):
        return []

    with patch.object(energy, "series", series):
        k = (await ask(await hass_ws_client(hass), 1, "history", start="2026-11-26", end="2026-12-02"))["kpis"]
    assert k["from_battery_kwh"] is None


def test_integration_of_a_large_series_is_one_pass():
    import time

    n = 400_000
    pts = [(float(i), 1000.0 + (i % 7)) for i in range(n)]  # a row a second for ~4.6 days
    spans = [(float(i * 3600), float(i * 3600 + 1800)) for i in range(100)]
    t = time.monotonic()
    got = energy.integrate_kwh(pts, spans)
    assert time.monotonic() - t < 1.0
    expect = sum(sum(1000.0 + (j % 7) for j in range(int(a), int(b))) for a, b in spans[:3]) / 3600 / 1000
    assert got == pytest.approx(sum(
        sum(1000.0 + (j % 7) for j in range(int(a), int(b))) for a, b in spans) / 3600 / 1000)
    assert expect > 0


async def test_link_with_a_strange_answer_is_refused(hass, hass_storage, at_t0, notify, hass_ws_client):
    from homeassistant.core import SupportsResponse

    entry, c = await setup(hass, hass_storage, at_t0)

    async def link(call):
        return None

    hass.services.async_register("ebus_boiler", "link", link, supports_response=SupportsResponse.ONLY)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "backup_power/link", "domain": "ebus_boiler"})
    message = await client.receive_json()
    assert message["error"]["code"] == "refused" and "ebus_boiler" not in (c.store.extra.get("links") or {})


async def test_unload_closes_subscriptions(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "backup_power/subscribe"})
    await client.receive_json()
    await client.receive_json()
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    message = await client.receive_json()
    assert message["id"] == 1 and message["success"] is False and message["error"]["code"] == "closed"


async def test_links_count_the_panels_nspanel_companion_found(hass, hass_storage, at_t0, notify, hass_ws_client):
    """The page's NSPanel Companion row: "used for questions · <version> · <n> panels"."""
    from homeassistant.helpers import device_registry as dr

    entry, c = await setup(hass, hass_storage, at_t0)
    panels = MockConfigEntry(domain="nspanel_companion")
    panels.add_to_hass(hass)
    reg = dr.async_get(hass)
    for pid in ("panel-a", "panel-b"):
        reg.async_get_or_create(config_entry_id=panels.entry_id, identifiers={("nspanel_companion", pid)})
    res = await ask(await hass_ws_client(hass), 1, "links")
    rows = {m["domain"]: m for m in res["modules"]}
    assert rows["nspanel_companion"]["panels"] == 2
    assert "panels" not in rows.get("ebus_boiler", {})


async def test_history_counts_unasked_offs_apart_and_passes_closed_at(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    t = T0 - timedelta(days=1)
    await c.history.add_outage({**rec(t, 60, decision="off"), "not_asked": True})
    await c.history.add_outage(rec(t - timedelta(hours=5), 60, decision="off"))
    await c.history.add_outage({**rec(t - timedelta(hours=9), 0, no_cut=True, decision="off"), "closed_at": t - timedelta(hours=8)})
    res = await ask(await hass_ws_client(hass), 1, "history", start="2026-11-25", end="2026-12-02")
    a = res["kpis"]["ac_kept_on"]
    assert a["not_asked"] == 1 and a["off_no_answer"] == 2  # the answered no-cut and the real one
    rows = {o["kind"]: o for o in res["outages"] if o["kind"] == "no_cut"}
    assert rows["no_cut"]["closed_at"] == dt_util.as_local(t - timedelta(hours=8)).isoformat()
    assert [o["not_asked"] for o in res["outages"] if o["kind"] != "no_cut"] == [True, False]


async def test_answer_keep_without_a_question_id(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "backup_power/answer", "question_id": None, "answer": "keep"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "no_question"  # nothing to stop


# --- which panels are asked ----------------------------------------------------------------------


def add_panels(hass, **named):
    """nspanel_companion devices {id: name}; returns {id: device id}. A device of another domain comes too."""
    from homeassistant.helpers import device_registry as dr

    entry = MockConfigEntry(domain="nspanel_companion")
    entry.add_to_hass(hass)
    reg = dr.async_get(hass)
    reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("other", "x")}, name="Not a panel")
    return {pid: reg.async_get_or_create(config_entry_id=entry.entry_id,
                                         identifiers={("nspanel_companion", pid)}, name=name).id
            for pid, name in named.items()}


async def test_panels_validation(hass, hass_storage, at_t0, notify):
    entry, c = await setup(hass, hass_storage, at_t0)
    assert await c.save_settings({"panels": "all"}) == {}
    assert await c.save_settings({"panels": ["a", "b"]}) == {}
    assert await c.save_settings({"panels": []}) == {}  # only these, none ticked: nobody on a panel is asked
    assert await c.save_settings({"panels": "some"}) == {"panels": "invalid:panels"}
    assert await c.save_settings({"panels": [1]}) == {"panels": "invalid:panels"}
    assert await c.save_settings({"panels": ["a", ""]}) == {"panels": "invalid:panels"}
    assert c.settings["panels"] == []


async def test_a_removed_panel_drops_out(hass, hass_storage, at_t0, notify):
    from homeassistant.helpers import device_registry as dr

    entry, c = await setup(hass, hass_storage, at_t0)
    ids = add_panels(hass, kitchen="Kitchen", hall="Hall")
    assert c._targets().panel_devices is None  # "all": nothing is sent, so new panels are asked too
    await c.save_settings({"panels": list(ids.values())})
    assert c._targets().panel_devices == list(ids.values())
    dr.async_get(hass).async_remove_device(ids["hall"])
    assert c._targets().panel_devices == [ids["kitchen"]]
    assert c.settings["panels"] == list(ids.values())  # the saved choice is left as it was
    await c.save_settings({"panels": []})
    assert c._targets().panel_devices == []


async def test_links_lists_panel_devices(hass, hass_storage, at_t0, notify, hass_ws_client):
    from homeassistant.helpers import device_registry as dr

    entry, c = await setup(hass, hass_storage, at_t0)
    ids = add_panels(hass, kitchen="Kitchen panel", hall="Hall")
    dr.async_get(hass).async_update_device(ids["hall"], name_by_user="Hallway")
    res = await ask(await hass_ws_client(hass), 1, "links")
    rows = {m["domain"]: m for m in res["modules"]}
    assert sorted(rows["nspanel_companion"]["panel_devices"], key=lambda p: p["name"]) == [
        {"id": ids["hall"], "name": "Hallway"}, {"id": ids["kitchen"], "name": "Kitchen panel"}]
    assert rows["nspanel_companion"]["panels"] == 2


async def test_history_carries_the_log_for_the_period(hass, hass_storage, at_t0, notify, hass_ws_client):
    entry, c = await setup(hass, hass_storage, at_t0)
    await c.history.add_log(T0 - timedelta(days=1), "Grid", "Power went out", "Asked whether to keep AC on")
    await c.history.add_log(T0 - timedelta(days=9), "Grid", "Power back")
    client = await hass_ws_client(hass)
    res = await ask(client, 1, "history", start="2026-11-25", end="2026-12-02")
    mine = [e for e in res["log"] if e["text"] in ("Power went out", "Power back")]
    assert mine == [{"at": dt_util.as_local(T0 - timedelta(days=1)).isoformat(), "kind": "Grid",
                     "text": "Power went out", "why": "Asked whether to keep AC on"}]
