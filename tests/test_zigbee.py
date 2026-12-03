"""The direct ask through Zigbee2MQTT, against Home Assistant's own MQTT discovery."""

from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_mqtt_message, async_fire_time_changed

from custom_components.backup_power.zigbee import target_of

from .test_coordinator import AC, LEVEL, at_t0, notify, start, storage  # noqa: F401 - fixtures

OUTLET = "switch.charger_outlet"
REF = "switch.utility_switch_right"
OUT_W = "sensor.battery_ac_out_power"
OUTLET_TOPIC = "zigbee2mqtt/Charger Outlet"
REF_TOPIC = "zigbee2mqtt/Utility Switch"


def discovery(ieee, name, endpoint=None):
    key = f"state_{endpoint}" if endpoint else "state"
    obj = f"switch_{endpoint}" if endpoint else "switch"
    return f"homeassistant/switch/{ieee}/{obj}/config", json.dumps({
        "availability": [{"topic": "zigbee2mqtt/bridge/state", "value_template": "{{ value_json.state }}"}],
        "command_topic": f"zigbee2mqtt/{name}/set",
        "device": {"identifiers": [f"zigbee2mqtt_{ieee}"], "name": name},
        "name": endpoint.title() if endpoint else None,
        "payload_off": json.dumps({key: "OFF"}), "payload_on": json.dumps({key: "ON"}),
        "state_off": "OFF", "state_on": "ON",
        "state_topic": f"zigbee2mqtt/{name}",
        "unique_id": f"{ieee}_{obj}_zigbee2mqtt",
        "value_template": "{{ value_json.%s }}" % key,
    })


@pytest.fixture
async def z2m(hass, mqtt_mock_entry):
    with patch("homeassistant.config.async_hass_config_yaml", AsyncMock(return_value={})):
        mqtt = await mqtt_mock_entry()
    async_fire_mqtt_message(hass, *discovery("0x54ef44100121f4f6", "Charger Outlet"))
    async_fire_mqtt_message(hass, *discovery("0x54ef44100131174f", "Utility Switch", "right"))
    await hass.async_block_till_done()
    async_fire_mqtt_message(hass, "zigbee2mqtt/bridge/state", json.dumps({"state": "online"}))
    async_fire_mqtt_message(hass, OUTLET_TOPIC, json.dumps({"state": "ON", "voltage": 218}))
    async_fire_mqtt_message(hass, REF_TOPIC, json.dumps({"state_right": "OFF"}))
    await hass.async_block_till_done()
    return mqtt


def gets(mqtt):
    return [c.args[:2] for c in mqtt.async_publish.call_args_list if c.args[0].endswith("/get")]


async def test_targets_come_from_the_discovery(hass, z2m):
    assert hass.states.get(OUTLET).state == "on"
    t = target_of(hass, OUTLET)
    assert (t.topic, t.key) == (OUTLET_TOPIC, "state")
    t = target_of(hass, REF)
    assert (t.topic, t.key) == (REF_TOPIC, "state_right")
    hass.states.async_set("switch.plain", "on")
    assert target_of(hass, "switch.plain") is None


async def test_a_silent_outlet_is_a_cut_long_before_zigbee2mqtt_says_so(hass, hass_storage, at_t0, notify, z2m):
    freezer = at_t0
    storage(hass_storage, {"grid_entity": OUTLET, "reference_entity": REF, "power_out_entity": OUT_W})
    hass.states.async_set(AC, "on")
    hass.states.async_set(LEVEL, "80", {"unit_of_measurement": "%"})
    hass.states.async_set(OUT_W, "0", {"unit_of_measurement": "W"})
    _, c = await start(hass, freezer)

    async def run(seconds, outlet_answers):
        """5 s steps; each device answers an ask the way it would."""
        for _ in range(seconds // 5):
            before = len(gets(z2m))
            freezer.tick(timedelta(seconds=5))
            async_fire_time_changed(hass, dt_util.utcnow())
            await hass.async_block_till_done(wait_background_tasks=True)
            for topic, _payload in gets(z2m)[before:]:
                if topic == f"{REF_TOPIC}/get":
                    async_fire_mqtt_message(hass, REF_TOPIC, json.dumps({"state_right": "OFF"}))
                elif outlet_answers:
                    async_fire_mqtt_message(hass, OUTLET_TOPIC, json.dumps({"state": "ON", "voltage": 218}))
            await hass.async_block_till_done(wait_background_tasks=True)

    await run(180, outlet_answers=True)  # past the startup grace, asked every 30 s
    assert (f"{OUTLET_TOPIC}/get", json.dumps({"state": ""})) in gets(z2m)
    assert (f"{REF_TOPIC}/get", json.dumps({"state_right": ""})) in gets(z2m)
    asked = len(gets(z2m))
    await run(60, outlet_answers=True)
    assert len(gets(z2m)) - asked == 4  # two rounds of two in a minute
    assert c.reading.state == "present"

    cut = dt_util.utcnow()
    hass.states.async_set(OUT_W, "469", {"unit_of_measurement": "W"})  # the battery takes the house
    await run(40, outlet_answers=False)
    assert hass.states.get(OUTLET).state == "on"  # Zigbee2MQTT hasn't noticed yet
    assert c.reading.state == "lost"
    assert c.reading.since - cut <= timedelta(seconds=10)
    assert c.data["state"] in ("asking_keep", "on_battery")

    async_fire_mqtt_message(hass, OUTLET_TOPIC, json.dumps({"state": "ON", "voltage": 221}))  # power back
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.quick.silent_since is None


async def test_back_from_unavailable_clears_the_silence_without_a_state_message(
    hass, hass_storage, at_t0, notify, z2m
):
    freezer = at_t0
    storage(hass_storage, {"grid_entity": OUTLET, "reference_entity": REF})
    hass.states.async_set(AC, "on")
    hass.states.async_set(LEVEL, "80", {"unit_of_measurement": "%"})
    _, c = await start(hass, freezer)
    c.quick.silent_since = dt_util.utcnow()  # found silent earlier
    hass.states.async_set(OUTLET, "unavailable")  # then Zigbee2MQTT caught up
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(AC, "off")  # nothing is asked from here on
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set(OUTLET, "on")  # power back: available again, no state message
    await hass.async_block_till_done(wait_background_tasks=True)
    assert c.quick.silent_since is None


async def test_without_zigbee2mqtt_devices_nothing_is_asked(hass, hass_storage, at_t0, notify, z2m):
    freezer = at_t0
    storage(hass_storage, {"grid_entity": "switch.plain", "reference_entity": REF})
    hass.states.async_set("switch.plain", "on")
    hass.states.async_set(AC, "on")
    hass.states.async_set(LEVEL, "80", {"unit_of_measurement": "%"})
    _, c = await start(hass, freezer)
    for _ in range(40):
        freezer.tick(timedelta(seconds=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
    assert gets(z2m) == []
    assert c.reading.state == "present"


async def test_switched_off_in_settings_nothing_is_asked(hass, hass_storage, at_t0, notify, z2m):
    freezer = at_t0
    storage(hass_storage, {"grid_entity": OUTLET, "reference_entity": REF, "quick_check": False})
    hass.states.async_set(AC, "on")
    hass.states.async_set(LEVEL, "80", {"unit_of_measurement": "%"})
    _, c = await start(hass, freezer)
    for _ in range(40):
        freezer.tick(timedelta(seconds=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
    assert gets(z2m) == []
    assert c.data["quick_check"] == {"on": False, "grid": True, "reference": True}
    assert await c.save_settings({"quick_check": True, "quick_every_s": 60}) == {}
    asked = len(gets(z2m))
    for _ in range(36):  # 3 min
        freezer.tick(timedelta(seconds=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
        for topic, _p in gets(z2m)[asked:]:
            async_fire_mqtt_message(hass, (OUTLET_TOPIC if topic.startswith(OUTLET_TOPIC) else REF_TOPIC),
                                    json.dumps({"state": "ON", "state_right": "OFF"}))
        asked = len(gets(z2m))
    rounds = len([g for g in gets(z2m) if g[0] == f"{OUTLET_TOPIC}/get"])
    assert 3 <= rounds <= 4  # every 60 s, not 30
