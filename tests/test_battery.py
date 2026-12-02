"""Battery commands: call the switch, wait for the state, retry."""

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from custom_components.backup_power.battery import CommandResult, command

SW = "switch.battery_ac"


def _service(hass, service, *, follow=True, fail=False):
    calls = []

    async def handler(call: ServiceCall):
        calls.append(call)
        if fail:
            raise HomeAssistantError("cloud unreachable")
        if follow:
            hass.states.async_set(SW, "on" if service == "turn_on" else "off")

    hass.services.async_register("switch", service, handler)
    return calls


async def test_command_verifies_state(hass: HomeAssistant):
    hass.states.async_set(SW, "off")
    calls = _service(hass, "turn_on")
    res = await command(hass, SW, True, verify_s=1)
    assert res == CommandResult(ok=True, tries=1, error=None)
    assert calls[0].data == {"entity_id": SW}


async def test_command_retries_then_fails(hass: HomeAssistant):
    hass.states.async_set(SW, "on")
    calls = _service(hass, "turn_off", follow=False)
    res = await command(hass, SW, False, verify_s=0.05, tries=3)
    assert not res.ok
    assert res.tries == 3
    assert len(calls) == 3
    assert res.error


async def test_already_in_target_state_makes_no_call(hass: HomeAssistant):
    hass.states.async_set(SW, "on")
    calls = _service(hass, "turn_on")
    res = await command(hass, SW, True, verify_s=1)
    assert res == CommandResult(ok=True, tries=0, error=None)
    assert calls == []


async def test_missing_service_does_not_raise(hass: HomeAssistant):
    hass.states.async_set(SW, "on")
    res = await command(hass, SW, False, verify_s=0.05, tries=2)
    assert res.ok is False
    assert res.error


async def test_service_error_is_reported_not_raised(hass: HomeAssistant):
    hass.states.async_set(SW, "on")
    calls = _service(hass, "turn_off", fail=True)
    res = await command(hass, SW, False, verify_s=0.05, tries=2)
    assert not res.ok and len(calls) == 2
    assert "cloud unreachable" in res.error


async def test_hung_service_call_times_out_and_retries(hass: HomeAssistant):
    import asyncio
    import time

    hass.states.async_set(SW, "on")
    calls = []

    async def hang(call: ServiceCall):
        calls.append(call)
        await asyncio.sleep(30)

    hass.services.async_register("switch", "turn_off", hang)
    start = time.monotonic()
    res = await command(hass, SW, False, verify_s=0.05, tries=3)
    assert time.monotonic() - start < 3
    assert res.ok is False and res.tries == 3 and len(calls) == 3
    assert "timed out" in res.error
