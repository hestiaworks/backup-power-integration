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
    t = k.table(at(60), T0, devs, 600)
    assert [r["id"] for r in t["rows"]] == ["boiler"] and not t["settled"]


def test_three_minutes_in_reachable_is_reserve_and_gone_is_grid_only():
    k = Knowledge()
    devs = [dev("boiler", 46), dev("washer", None, metered=True, reachable=False)]
    k.observe(at(180), T0, devs, 100)
    assert "boiler" in k.reserve and "washer" in k.grid_only
    # the next outage: the washer is moved to the reserve line after all
    k.observe(at(10_000), at(9_000), [dev("washer", 300)], 400)
    assert "washer" in k.reserve and "washer" not in k.grid_only


def test_every_draw_shows_however_small_and_ones_with_no_number_are_named():
    """0.5.0: no "draw at least 20 W" any more, and no "?" rows: a device on with no figure is named
    under Not accounted for instead."""
    k = Knowledge({"reserve": {i: "x" for i in "abcdefg"}, "learned": {"e": {"w": 85.4, "n": 2}}})
    devs = [dev("a", 46), dev("b", 41), dev("c", 4), dev("d", 0.2), dev("e", None, on=True, metered=False),
            dev("f", None, on=True, metered=False, name="Homepod"), dev("g", None, on=False, metered=False)]
    t = k.table(at(30), T0, devs, 472)
    assert [(r["id"], r["w"], r["kind"]) for r in t["rows"]] == [
        ("e", 85.4, "learned"), ("a", 46, "measured"), ("b", 41, "measured"), ("c", 4, "measured")]
    assert t["no_draw"] == ["Homepod"] and "small" not in t and "min_w" not in t
    assert t["known_w"] == 176 and t["other_w"] == 472 - 176 and t["total_w"] == 472
    assert t["rows"][0]["how"] == "learned in 2 outages"


def test_known_above_the_battery_total_never_goes_negative():
    k = Knowledge({"reserve": {"a": "x"}})
    assert k.table(at(30), T0, [dev("a", 80)], 60)["other_w"] == 0
    assert k.table(at(30), T0, [dev("a", 80)], None)["other_w"] is None


def test_the_owner_s_figure_wins_then_what_an_outage_taught_then_the_model_s():
    k = Knowledge({"reserve": {"tv": "x", "pod": "x", "valve": "x"},
                   "learned": {"tv": {"w": 85.2, "n": 2}, "pod": {"w": 4.0, "n": 1}}})
    valve = Dev("valve", "Valve", "Bedroom", True, False, None, True, model="SONOFF|ZBMINIR2", model_name="SONOFF ZBMINIR2")
    devs = [dev("tv", None, on=True, metered=False), dev("pod", None, on=True, metered=False), valve]
    draws = {"tv": {"on": 60, "off": None}, "pod": {"on": None, "off": 1}}
    models = {"SONOFF|ZBMINIR2": {"on": 3, "off": 0.3}}
    rows = {r["id"]: r for r in k.table(at(300), T0, devs, 200, draws, models)["rows"]}
    assert (rows["tv"]["w"], rows["tv"]["how"]) == (60, "your figure when on")
    assert (rows["pod"]["w"], rows["pod"]["how"]) == (5.0, "learned in 1 outage")  # the jump, on top of its 1 W off
    assert (rows["valve"]["w"], rows["valve"]["how"]) == (3, "the model’s figure when on")


def test_a_dimmable_light_counts_at_the_brightness_it_has_plus_its_controller():
    led = Dev("led", "Living Room Led", "Living Room", True, False, None, True, model="Gledopto|W",
              model_name="Gledopto W", dimmable=True, level=0.6)
    k = Knowledge({"reserve": {"led": "x"}})
    t = k.table(at(300), T0, [led], 100, {"led": {"on": 24}}, {"Gledopto|W": {"off": 0.5}})
    r = t["rows"][0]
    assert (r["w"], r["how"], r["sub"], r["state"]) == (14.9, "24 W at full × 60 % + 0.5 W off", "dimmable · at 60 %", "On · 60 %")


def test_controllers_of_one_model_that_are_off_are_one_row():
    def led(i, room, on=False):
        return Dev(i, f"{room} Led", room, True, False, None, on, model="Gledopto|W", model_name="Gledopto W",
                   dimmable=True, level=1.0 if on else None)

    devs = [led("a", "Kitchen"), led("b", "Bedroom"), led("c", "Office"), led("d", "Toilet")]
    k = Knowledge({"reserve": {i: "x" for i in "abcd"}})
    t = k.table(at(300), T0, devs, 100, {"d": {"off": 0.8}}, {"Gledopto|W": {"off": 0.5}})
    rows = {r["id"]: r for r in t["rows"]}
    g = rows["model:Gledopto|W"]
    assert (g["name"], g["w"], g["area"], g["members"]) == ("Gledopto W · 3", 1.5, "3 rooms", ["Bedroom Led", "Kitchen Led", "Office Led"])
    assert g["how"] == "0.5 W each, set once for the model" and g["sub"] == "off, on standby"
    assert (rows["d"]["w"], rows["d"]["how"]) == (0.8, "your figure when off")  # its own figure: a row of its own
    assert t["known_w"] == 2


def test_a_hidden_device_never_shows_and_its_draw_stays_unaccounted():
    k = Knowledge({"reserve": {"a": "x", "b": "x"}})
    tv = Dev("a", "Sony", "Bedroom", True, False, None, True, ids=("a", "z"))
    t = k.table(at(300), T0, [tv, dev("b", None, on=True, metered=False)], 100, {}, {}, None, ["z", "b"])
    assert t["rows"] == [] and t["no_draw"] == [] and t["other_w"] == 100


def test_the_same_tv_kept_by_several_integrations_is_one_device():
    """7 Dec 2026: the Living Room TV showed twice (Google Cast and Android TV Remote), Bedroom TV
    too, and the Bravia integration's entry under the TV's model name."""
    from custom_components.backup_power.drawing import join

    cast = Dev("c", "Living Room TV", None, True, False, None, True, kind="Player", sources=("Google Cast",))
    remote = Dev("r", "Living Room TV", "Living Room", True, False, None, False, kind="TV",
                 sources=("Android TV Remote",), macs=("02:00:5e:00:00:0d",))
    dlna = Dev("d", "Living Room TV", "Living Room", True, False, None, False, sources=("DLNA",), macs=("02:00:5e:00:00:0c",))
    bravia = Dev("b", "BRAVIA KD-75X75WL", "Living Room", True, False, None, False, kind="TV",
                 sources=("Sony Bravia",), macs=("02:00:5e:00:00:0c",))
    got = {d.id: d for d in join([cast, remote, dlna, bravia])}
    assert set(got) == {"b"}
    tv = got["b"]
    assert (tv.name, tv.area, tv.on, tv.kind, tv.all_ids) == ("Living Room TV", "Living Room", True, "TV", ("b", "c", "d", "r"))
    assert tv.sources == ("Android TV Remote", "DLNA", "Google Cast", "Sony Bravia (BRAVIA KD-75X75WL)")


def test_namesakes_in_two_rooms_stay_two_even_with_one_given_no_room():
    from custom_components.backup_power.drawing import join

    a = Dev("a", "TV", "Bedroom", True, False, None, False)
    b = Dev("b", "TV", "Office", True, False, None, False)
    c = Dev("c", "TV", None, True, False, None, False)
    assert len(join([a, b, c])) == 3
    assert len(join([a, Dev("d", "TV", "Bedroom", True, False, None, False)])) == 1


def test_a_joined_device_keeps_what_was_known_under_any_of_its_entries():
    k = Knowledge({"reserve": {"r": "x"}, "learned": {"c": {"w": 90.0, "n": 3}}})
    tv = Dev("b", "Living Room TV", "Living Room", True, False, None, True, ids=("b", "c", "r"))
    t = k.table(at(30), T0, [tv], 200)
    assert (t["rows"][0]["id"], t["rows"][0]["w"]) == ("b", 90.0)
    assert k.reserve == {"b": "x"} and k.learned == {"b": {"w": 90.0, "n": 3}}


def test_a_dimmed_light_teaches_its_draw_at_full_brightness():
    def led(on, level=None):
        return Dev("led", "Led", "Room", True, False, None, on, dimmable=True, level=level)

    k = Knowledge()
    k.observe(at(200), T0, [led(False)], 300)
    k.observe(at(205), T0, [led(True, 0.5)], 300)
    k.observe(at(221), T0, [led(True, 0.5)], 310)
    assert k.learned["led"] == {"w": 20.0, "n": 1}
    # turned off from 25 %: scaled by the brightness it had
    k.observe(at(300), T0, [led(True, 0.25)], 305)
    k.observe(at(305), T0, [led(False)], 305)
    k.observe(at(321), T0, [led(False)], 300)
    assert k.learned["led"] == {"w": 20.0, "n": 2}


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

    led = device("led", "Kitchen Led", manufacturer="Gledopto", model="Zigbee LED Controller W (pro)")
    entity("light", "led1", led, "light.kitchen_led", "on", attrs={"supported_color_modes": ["brightness"], "brightness": 153})
    bridge = device("z2m", "Zigbee2MQTT Bridge", manufacturer="Zigbee2MQTT", model="Bridge")
    entity("switch", "z2m1", bridge, "switch.zigbee2mqtt_bridge_permit_join", "off")
    bravia = device("bravia", "Sony KD-55X81J", manufacturer="Sony", model="KD-55X81J",
                    connections={(dr.CONNECTION_NETWORK_MAC, "02:00:5e:00:00:8b")})
    entity("media_player", "br1", bravia, "media_player.sony_kd_55x81j", "off")
    dlna = device("dlna", "Bedroom TV")
    entity("media_player", "dl1", dlna, "media_player.bedroom_tv_dlna", "idle", original_device_class="tv")

    left: list = []
    got = {d.name: d for d in gather(hass, {"switch.battery_ac"}, left)}
    assert set(got) == {"Kitchen lights", "Bedroom TV", "Washer outlet", "Kitchen Led", "Sony KD-55X81J"}
    assert got["Sony KD-55X81J"].macs == ("02:00:5e:00:00:8b",)
    assert left == [{"name": "Zigbee2MQTT Bridge", "why": "Zigbee2MQTT’s own entry, not a device on a socket"}]
    led = got["Kitchen Led"]
    assert (led.dimmable, led.level, led.kind, led.model, led.model_name) == (
        True, 0.6, "Dimmable light", "Gledopto|Zigbee LED Controller W (pro)", "Gledopto Zigbee LED Controller W (pro)")
    assert len(got["Bedroom TV"].all_ids) == 2 and got["Bedroom TV"].kind == "TV"  # its own and the DLNA one, by name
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
    assert c.data["drawing"] == {"mode": "idle", "rows": [], "on_w": 0, "learned_at": None, "no_draw": [], "quiet": 0,
                                 "devices": [], "models": [], "left_out": []}
    hass.states.async_set(GRID, "unavailable")
    hass.states.async_set("sensor.battery_out", "469", {"unit_of_measurement": "W"})
    await advance(hass, freezer, 45)
    assert c.reading.state == "lost"
    t = c.data["drawing"]
    assert t["mode"] == "outage" and t["total_w"] == 469 and t["other_w"] == 469 and t["devices"] == []
    assert await c.save_settings({"manual_devices": [{"id": "m", "name": "Fridge", "area": None, "value": 30, "unit": "w"}]}) == {}
    await advance(hass, freezer, 15)
    assert c.data["drawing"]["known_w"] == 30
    hass.states.async_set(AC, "off")
    await advance(hass, freezer, 15)
    assert c.data["drawing"]["mode"] == "idle"  # AC off: the battery carries nothing


def test_idle_lists_what_the_battery_line_draws_now():
    from custom_components.backup_power.drawing import idle

    k = Knowledge({"reserve": {"a": "2026-12-03T14:40:00+00:00", "b": "x", "c": "x", "d": "x", "f": "x", "g": "x"},
                   "learned": {"b": {"w": 85.2, "n": 2}}})
    devs = [dev("a", 46), dev("b", None, on=False, metered=False), dev("c", None, on=True, metered=False, name="Pod"),
            dev("d", None, metered=True, reachable=False), dev("e", 300), dev("f", 0),
            dev("g", None, on=False, metered=False)]
    got = idle(k, devs, {"g": {"off": 0.5}})
    assert [(r["id"], r["w"], r["state"], r["how"]) for r in got["rows"]] == [
        ("a", 46, "On", "measured"), ("g", 0.5, "Off", "your figure when off")]  # e isn't on the battery line
    assert got["no_draw"] == ["Pod"] and got["quiet"] == 2  # b off with nothing set, f measuring 0 W
    assert got["on_w"] == 46 and got["learned_at"] == "x"


def test_the_devices_view_lists_the_battery_line_and_shared_models():
    from custom_components.backup_power.drawing import devices

    def led(i, room):
        return Dev(i, f"{room} Led", room, True, False, None, False, model="Gledopto|W", model_name="Gledopto W", dimmable=True)

    k = Knowledge({"reserve": {"a": "x", "b": "x", "m": "x", "t": "x"}, "learned": {"a": {"w": 23.0, "n": 2}}})
    tv = Dev("t", "TV", "Living Room", True, False, None, True, kind="TV", ids=("t", "u"), sources=("Google Cast", "DLNA"))
    got = devices(k, [led("a", "Kitchen"), led("b", "Office"), dev("m", 40), tv, dev("x", 5)])
    assert [d["id"] for d in got["devices"]] == ["a", "t", "b", "m"]  # by room, then name; x isn't on the line
    a = got["devices"][0]
    assert (a["dimmable"], a["learned_w"], a["outages"], a["model"]) == (True, 23.0, 2, "Gledopto|W")
    t = got["devices"][1]
    assert (t["ids"], t["sources"], t["kind"]) == (["t", "u"], ["Google Cast", "DLNA"], "TV")
    assert got["models"] == [{"key": "Gledopto|W", "name": "Gledopto W", "n": 2, "dimmable": True,
                              "names": ["Kitchen Led", "Office Led"]}]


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


async def test_draws_models_and_hidden_are_settings_checked_before_saving(hass, hass_storage, at_t0, notify):
    from .test_coordinator import house, start, storage

    storage(hass_storage, {})
    house(hass, ac="on")
    _, c = await start(hass, at_t0)
    assert (c.settings["draws"], c.settings["model_draws"], c.settings["hidden"]) == ({}, {}, [])
    assert "typical_w" not in c.settings and "drawing_min_w" not in c.settings
    good = {"draws": {"pod": {"on": 3, "off": None}, "led": {"on": 24.5, "off": 0.5}},
            "model_draws": {"Gledopto|W": {"on": None, "off": 0.5}}, "hidden": ["tv2"]}
    assert await c.save_settings(good) == {}
    assert c.settings["draws"]["led"] == {"on": 24.5, "off": 0.5} and c.settings["hidden"] == ["tv2"]
    for key, bad in (("draws", {"pod": {"on": -1}}), ("draws", {"pod": {"on": 3001}}), ("draws", {"pod": {"on": "3"}}),
                     ("draws", {"pod": {"on": True}}), ("draws", {"pod": 3}), ("draws", {"": {"on": 1}}),
                     ("draws", {"pod": {"watts": 1}}), ("model_draws", {"x": {"off": -0.1}}), ("model_draws", []),
                     ("hidden", "tv2"), ("hidden", [""]), ("hidden", ["a", "a"]), ("hidden", [3])):
        assert await c.save_settings({key: bad}) == {key: f"invalid:{key}"}, (key, bad)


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
    t = k.table(at(300), T0, [dev("plug", 40)], 200, {}, {}, MANUAL)
    rows = {r["name"]: r for r in t["rows"]}
    assert (rows["Fridge"]["w"], rows["Fridge"]["kind"], rows["Fridge"]["area"]) == (28.5, "manual", "Kitchen")
    assert (rows["Routers"]["w"], rows["Routers"]["kind"]) == (15, "manual")
    assert t["known_w"] == 84 and t["other_w"] == 116


def test_manual_devices_never_push_not_accounted_for_below_zero():
    k = Knowledge({})
    t = k.table(at(300), T0, [], 30, {}, {}, MANUAL)
    assert t["other_w"] == 0 and t["known_w"] == 44 and t["over"] is True


def test_idle_lists_manual_devices_as_on():
    from custom_components.backup_power.drawing import idle

    got = idle(Knowledge({}), [], {}, {}, MANUAL)
    rows = {r["name"]: r for r in got["rows"]}
    assert (rows["Fridge"]["state"], rows["Fridge"]["w"], rows["Fridge"]["kind"]) == ("Always on", 28.5, "manual")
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
