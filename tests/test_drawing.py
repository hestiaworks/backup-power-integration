"""What's drawing: who the battery carries, and how much each takes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.backup_power.drawing import Dev, Knowledge, gather

from .test_coordinator import at_t0, notify  # noqa: F401 - fixtures

T0 = datetime(2026, 12, 3, 14, 34, tzinfo=timezone.utc)


def at(s):
    return T0 + timedelta(seconds=s)


def dev(i, w=None, on=False, reachable=True, metered=None, name=None):
    return Dev(i, name or i, "Room", reachable, w is not None if metered is None else metered, w, on)


def test_early_in_an_outage_only_known_devices_show():
    k = Knowledge({"reserve": {"boiler": "x"}})
    devs = [dev("boiler", 46), dev("washer", 500)]  # the washer's last report, still shown as reachable
    t = k.table(at(60), T0, devs, 600, 20)
    assert [r["id"] for r in t["rows"]] == ["boiler"] and not t["settled"]


def test_three_minutes_in_reachable_is_reserve_and_gone_is_grid_only():
    k = Knowledge()
    devs = [dev("boiler", 46), dev("washer", None, metered=True, reachable=False)]
    k.observe(at(180), T0, devs, 100)
    assert "boiler" in k.reserve and "washer" in k.grid_only
    # the next outage: the washer is moved to the reserve line after all
    k.observe(at(10_000), at(9_000), [dev("washer", 300)], 400)
    assert "washer" in k.reserve and "washer" not in k.grid_only


def test_table_sorts_folds_and_leaves_the_rest_unaccounted():
    k = Knowledge({"reserve": {i: "x" for i in "abcdef"}, "learned": {"e": {"w": 85.4, "n": 2}}})
    devs = [dev("a", 46), dev("b", 41), dev("c", 4), dev("d", 0.2), dev("e", None, on=True, metered=False),
            dev("f", None, on=True, metered=False), dev("g", None, on=False, metered=False)]
    t = k.table(at(30), T0, devs, 472, 20)
    assert [(r["id"], r["w"], r["kind"]) for r in t["rows"]] == [
        ("e", 85, "learned"), ("a", 46, "measured"), ("b", 41, "measured"), ("f", None, "unknown")]
    assert [r["id"] for r in t["small"]] == ["c"] and t["small_w"] == 4
    assert t["known_w"] == 85 + 46 + 41 + 4
    assert t["other_w"] == 472 - 176 and t["total_w"] == 472


def test_known_above_the_battery_total_never_goes_negative():
    k = Knowledge({"reserve": {"a": "x"}})
    assert k.table(at(30), T0, [dev("a", 80)], 60, 20)["other_w"] == 0
    assert k.table(at(30), T0, [dev("a", 80)], None, 20)["other_w"] is None


def test_a_switch_with_the_rest_quiet_teaches_its_draw():
    k = Knowledge()
    tv_off = [dev("lamp", 30), dev("tv", None, on=False, metered=False)]
    tv_on = [dev("lamp", 30), dev("tv", None, on=True, metered=False)]
    k.observe(at(200), T0, tv_off, 300)
    k.observe(at(205), T0, tv_on, 300)  # seen switched; the battery hasn't reported yet
    k.observe(at(212), T0, tv_on, 380)
    assert "tv" not in k.learned
    k.observe(at(221), T0, tv_on, 386)
    assert k.learned["tv"] == {"w": 86.0, "n": 1}
    # off again later: the drop counts too and averages in
    k.observe(at(400), T0, tv_on, 386)
    k.observe(at(405), T0, tv_off, 386)
    k.observe(at(420), T0, tv_off, 304)
    assert k.learned["tv"] == {"w": 84.0, "n": 2}


def test_a_metered_device_moving_meanwhile_spoils_the_reading():
    k = Knowledge()
    k.observe(at(200), T0, [dev("kettle", 0), dev("tv", None, on=False, metered=False)], 300)
    k.observe(at(205), T0, [dev("kettle", 0), dev("tv", None, on=True, metered=False)], 300)
    k.observe(at(225), T0, [dev("kettle", 1800), dev("tv", None, on=True, metered=False)], 2186)
    assert "tv" not in k.learned


def test_two_switching_together_teach_nothing():
    k = Knowledge()
    off = [dev("tv", None, on=False, metered=False), dev("led", None, on=False, metered=False)]
    on = [dev("tv", None, on=True, metered=False), dev("led", None, on=True, metered=False)]
    k.observe(at(200), T0, off, 300)
    k.observe(at(205), T0, on, 300)
    k.observe(at(225), T0, on, 410)
    assert k.learned == {}


def test_snapshot_round_trips():
    k = Knowledge({"reserve": {"a": "x"}, "grid_only": {"b": "y"}, "learned": {"c": {"w": 4.0, "n": 1}}})
    assert Knowledge(k.snapshot()).snapshot() == k.snapshot()


async def test_gather_reads_devices_from_the_registries(hass):
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    devs, ents = dr.async_get(hass), er.async_get(hass)
    kitchen = ar.async_get(hass).async_create("Kitchen")

    def device(ident, name, **kw):
        return devs.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", ident)}, name=name, **kw)

    def entity(domain, uid, d, eid, state, **kw):
        attrs = kw.pop("attrs", {})
        ents.async_get_or_create(domain, "test", uid, device_id=d.id, suggested_object_id=eid.split(".")[1], **kw)
        hass.states.async_set(eid, state, attrs)

    sw = device("sw", "Kitchen lights")
    devs.async_update_device(sw.id, area_id=kitchen.id)
    entity("switch", "sw1", sw, "switch.kitchen_lights", "on")
    entity("sensor", "sw2", sw, "sensor.kitchen_lights_power", "0.032", original_device_class="power",
           attrs={"unit_of_measurement": "kW"})
    entity("sensor", "sw3", sw, "sensor.kitchen_lights_temp", "40", original_device_class="temperature")
    tv = device("tv", "Bedroom TV")
    entity("media_player", "tv1", tv, "media_player.bedroom_tv", "idle")
    gone = device("wm", "Washer outlet")
    entity("switch", "wm1", gone, "switch.washer_outlet", "unavailable")
    battery = device("bat", "DELTA 2 Max")
    entity("switch", "bat1", battery, "switch.battery_ac", "on")
    weather = device("svc", "Forecast", entry_type=dr.DeviceEntryType.SERVICE)
    entity("switch", "svc1", weather, "switch.forecast_alerts", "on")
    only_cfg = device("cfg", "Settings only")
    entity("switch", "cfg1", only_cfg, "switch.child_lock", "on", entity_category=er.EntityCategory.CONFIG)

    got = {d.name: d for d in gather(hass, {"switch.battery_ac"})}
    assert set(got) == {"Kitchen lights", "Bedroom TV", "Washer outlet"}
    k = got["Kitchen lights"]
    assert (k.area, k.metered, k.w, k.on, k.reachable) == ("Kitchen", True, 32.0, True, True)
    t = got["Bedroom TV"]
    assert (t.metered, t.w, t.on) == (False, None, True)
    assert got["Washer outlet"].reachable is False


async def test_the_tab_gets_the_table_on_battery_and_the_known_list_otherwise(hass, hass_storage, at_t0, notify):
    from .test_coordinator import AC, GRID, advance, house, start, storage

    freezer = at_t0
    storage(hass_storage, {"power_out_entity": "sensor.battery_out"})
    hass.states.async_set("sensor.battery_out", "0", {"unit_of_measurement": "W"})
    house(hass, ac="on")
    _, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    assert c.data["drawing"] == {"mode": "idle", "rows": [], "on_w": 0, "learned_at": None, "unmetered": []}
    hass.states.async_set(GRID, "unavailable")
    hass.states.async_set("sensor.battery_out", "469", {"unit_of_measurement": "W"})
    await advance(hass, freezer, 45)
    assert c.reading.state == "lost"
    t = c.data["drawing"]
    assert t["mode"] == "outage" and t["total_w"] == 469 and t["other_w"] == 469 and t["min_w"] == 20
    assert await c.save_settings({"drawing_min_w": 30}) == {}
    await advance(hass, freezer, 15)
    assert c.data["drawing"]["min_w"] == 30
    assert await c.save_settings({"drawing_min_w": 501}) != {}
    hass.states.async_set(AC, "off")
    await advance(hass, freezer, 15)
    assert c.data["drawing"]["mode"] == "idle"  # AC off: the battery carries nothing


def test_idle_lists_the_known_battery_line():
    from custom_components.backup_power.drawing import idle

    k = Knowledge({"reserve": {"a": "2026-12-03T14:40:00+00:00", "b": "x", "c": "x", "d": "x"},
                   "learned": {"b": {"w": 85.2, "n": 2}}})
    devs = [dev("a", 46), dev("b", None, on=False, metered=False), dev("c", None, on=True, metered=False),
            dev("d", None, metered=True, reachable=False), dev("e", 300)]
    got = idle(k, devs)
    rows = {r["id"]: r for r in got["rows"]}
    assert set(rows) == {"a", "b", "c", "d"}  # e isn't on the battery line
    assert (rows["a"]["state"], rows["a"]["w"], rows["a"]["kind"]) == ("on", 46, "measured")
    assert (rows["b"]["state"], rows["b"]["w"], rows["b"]["learned_w"], rows["b"]["outages"]) == ("off", None, 85, 2)
    assert (rows["c"]["state"], rows["c"]["w"], rows["c"]["kind"]) == ("on", None, "unknown")
    assert rows["d"]["w"] is None
    assert got["on_w"] == 46 and got["rows"][0]["id"] == "a"


async def test_only_electrical_meters_count_and_our_own_software_devices_are_left_out(hass):
    """7 Dec 2026: Underfloor heating's heat output (1.92 kW of heat into the floor) and ebusd's
    pump level (no unit) were added up as draw; the Boiler Outlet's own meter, which Zigbee2MQTT
    marks as diagnostic, was skipped."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    devs, ents = dr.async_get(hass), er.async_get(hass)

    def device(ident, name):
        return devs.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", ident)}, name=name)

    def entity(domain, platform, uid, d, eid, state, **kw):
        attrs = kw.pop("attrs", {})
        ents.async_get_or_create(domain, platform, uid, device_id=d.id, suggested_object_id=eid.split(".")[1], **kw)
        hass.states.async_set(eid, state, attrs)

    outlet = device("outlet", "Boiler Outlet")
    entity("switch", "mqtt", "o1", outlet, "switch.boiler_outlet", "on")
    entity("sensor", "mqtt", "o2", outlet, "sensor.boiler_outlet_power", "46.5", original_device_class="power",
           entity_category=er.EntityCategory.DIAGNOSTIC, attrs={"unit_of_measurement": "W"})
    ufh = device("ufh", "Underfloor heating")
    entity("sensor", "underfloor_heating", "u1", ufh, "sensor.ufh_heat_output", "1.92", original_device_class="power",
           attrs={"unit_of_measurement": "kW"})
    boiler = device("boiler", "Boiler")
    entity("switch", "ebus_boiler", "b1", boiler, "switch.boiler_control", "on")
    room = device("room", "Living Room")
    entity("climate", "room_thermostat", "r1", room, "climate.living_room", "heat")
    entity("switch", "room_thermostat", "r2", room, "switch.living_room_mixing", "on")
    ebusd = device("ebusd", "ebusd bai")
    entity("sensor", "mqtt", "e1", ebusd, "sensor.ebusd_bai_pumppower", "100", original_device_class="power")
    lamp = device("lamp", "Lamp")
    entity("light", "mqtt", "l1", lamp, "light.lamp", "on")
    entity("sensor", "mqtt", "l2", lamp, "sensor.lamp_level", "40", original_device_class="power",
           attrs={"unit_of_measurement": "%"})

    got = {d.name: d for d in gather(hass, set())}
    assert set(got) == {"Boiler Outlet", "Lamp"}
    assert (got["Boiler Outlet"].metered, got["Boiler Outlet"].w) == (True, 46.5)
    assert (got["Lamp"].metered, got["Lamp"].w, got["Lamp"].on) == (False, None, True)


def test_a_typical_draw_stands_in_until_an_outage_teaches_one():
    k = Knowledge({"reserve": {"pod": "x", "tv": "x", "fan": "x"}, "learned": {"tv": {"w": 85.2, "n": 2}}})
    devs = [dev("pod", None, on=True, metered=False), dev("tv", None, on=True, metered=False),
            dev("fan", None, on=True, metered=False)]
    t = k.table(at(300), T0, devs, 200, 0, {"pod": 3, "tv": 60})
    rows = {r["id"]: r for r in t["rows"] + t["small"]}
    assert (rows["pod"]["w"], rows["pod"]["kind"]) == (3, "typical")
    assert (rows["tv"]["w"], rows["tv"]["kind"]) == (85, "learned")  # what an outage taught wins
    assert (rows["fan"]["w"], rows["fan"]["kind"]) == (None, "unknown")
    assert t["known_w"] == 88 and t["other_w"] == 112


def test_idle_uses_typical_draws_and_lists_the_devices_with_no_meter():
    from custom_components.backup_power.drawing import idle

    k = Knowledge({"reserve": {"pod": "x", "tv": "x", "plug": "x"}, "learned": {"tv": {"w": 85.2, "n": 2}}})
    devs = [dev("pod", None, on=True, metered=False), dev("tv", None, on=False, metered=False), dev("plug", 12)]
    got = idle(k, devs, {"pod": 3})
    rows = {r["id"]: r for r in got["rows"]}
    assert (rows["pod"]["w"], rows["pod"]["kind"]) == (3, "typical")
    assert got["unmetered"] == [{"id": "pod", "name": "pod", "area": "Room", "learned_w": None, "outages": None},
                                {"id": "tv", "name": "tv", "area": "Room", "learned_w": 85, "outages": 2}]


async def test_typical_draws_are_a_setting_checked_before_saving(hass, hass_storage, at_t0, notify):
    from .test_coordinator import house, start, storage

    storage(hass_storage, {})
    house(hass, ac="on")
    _, c = await start(hass, at_t0)
    assert c.settings["typical_w"] == {}
    assert await c.save_settings({"typical_w": {"pod": 3, "tv": 60.5}}) == {}
    assert c.settings["typical_w"] == {"pod": 3, "tv": 60.5}
    for bad in ({"pod": -1}, {"pod": 3001}, {"pod": "3"}, {"pod": True}, ["pod"], {"": 3}):
        assert await c.save_settings({"typical_w": bad}) == {"typical_w": "invalid:typical_w"}, bad


# 0.4.9: devices on plain sockets of the battery line, added by hand (a fridge, routers, a camera).

def test_a_manual_device_s_average_draw_from_watts_or_energy():
    from custom_components.backup_power.drawing import manual_watts

    assert manual_watts({"value": 15, "unit": "w"}) == 15
    assert manual_watts({"value": 7.3, "unit": "kwh_month"}) == 10.0  # 7.3 kWh over 730 h
    assert manual_watts({"value": 250, "unit": "kwh_year"}) == 28.5  # 250 kWh over 8760 h


MANUAL = [{"id": "m1", "name": "Fridge", "area": "Kitchen", "value": 250, "unit": "kwh_year"},
          {"id": "m2", "name": "Routers", "area": None, "value": 15, "unit": "w"}]


def test_manual_devices_come_out_of_not_accounted_for():
    k = Knowledge({"reserve": {"plug": "x"}})
    t = k.table(at(300), T0, [dev("plug", 40)], 200, 20, {}, MANUAL)
    rows = {r["name"]: r for r in t["rows"] + t["small"]}
    assert (rows["Fridge"]["w"], rows["Fridge"]["kind"], rows["Fridge"]["area"]) == (29, "manual", "Kitchen")
    assert (rows["Routers"]["w"], rows["Routers"]["kind"]) == (15, "manual")
    assert t["known_w"] == 84 and t["other_w"] == 116


def test_manual_devices_never_push_not_accounted_for_below_zero():
    k = Knowledge({})
    t = k.table(at(300), T0, [], 30, 20, {}, MANUAL)
    assert t["other_w"] == 0 and t["known_w"] == 44 and t["over"] is True


def test_idle_lists_manual_devices_as_on():
    from custom_components.backup_power.drawing import idle

    got = idle(Knowledge({}), [], {}, MANUAL)
    rows = {r["name"]: r for r in got["rows"]}
    assert (rows["Fridge"]["state"], rows["Fridge"]["w"], rows["Fridge"]["kind"]) == ("on", 29, "manual")
    assert got["on_w"] == 44


async def test_manual_devices_are_a_setting_checked_before_saving(hass, hass_storage, at_t0, notify):
    from .test_coordinator import house, start, storage

    storage(hass_storage, {})
    house(hass, ac="on")
    _, c = await start(hass, at_t0)
    assert c.settings["manual_devices"] == []
    assert await c.save_settings({"manual_devices": MANUAL}) == {}
    assert c.settings["manual_devices"] == MANUAL
    good = MANUAL[0]
    for bad in ([{**good, "name": ""}], [{**good, "value": -1}], [{**good, "unit": "kw"}], [{**good, "value": True}],
                [good, {**MANUAL[1], "id": "m1"}], [{**good, "extra": 1}], [{**good, "area": 5}], "Fridge", [good] * 0 + [{}]):
        assert await c.save_settings({"manual_devices": bad}) == {"manual_devices": "invalid:manual_devices"}, bad
