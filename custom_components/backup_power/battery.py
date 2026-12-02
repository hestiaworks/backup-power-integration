"""Turning the battery's AC output on or off, and checking it happened."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event

from .const import DEFAULT_COMMAND_TRIES, DEFAULT_COMMAND_VERIFY_S

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    tries: int
    error: str | None


async def _wait_for_state(
    hass: HomeAssistant, entity_id: str, target: str, timeout: float
) -> bool:
    """True once the entity is in `target`, waiting for state changes up to `timeout`."""
    reached = asyncio.Event()

    def _check(state) -> None:
        if state is not None and state.state == target:
            reached.set()

    def _changed(event: Event) -> None:
        _check(event.data.get("new_state"))

    unsub = async_track_state_change_event(hass, [entity_id], _changed)
    try:
        _check(hass.states.get(entity_id))
        try:
            async with asyncio.timeout(timeout):
                await reached.wait()
        except TimeoutError:
            return False
        return True
    finally:
        unsub()


async def command(
    hass: HomeAssistant,
    entity_id: str,
    on: bool,
    *,
    verify_s: float = DEFAULT_COMMAND_VERIFY_S,
    tries: int = DEFAULT_COMMAND_TRIES,
) -> CommandResult:
    """Switch `entity_id`, wait for it to follow, retry. Never raises."""
    target = "on" if on else "off"
    current = hass.states.get(entity_id)
    if current is not None and current.state == target:
        return CommandResult(True, 0, None)

    error: str | None = None
    attempts = 0
    for _ in range(max(1, tries)):
        attempts += 1
        try:
            async with asyncio.timeout(verify_s):
                await hass.services.async_call(
                    "switch",
                    "turn_on" if on else "turn_off",
                    {"entity_id": entity_id},
                    blocking=True,
                )
        except TimeoutError:
            error = f"{entity_id} turn {target} call timed out after {verify_s} s"
            _LOGGER.warning(error)
            continue
        except Exception as err:  # noqa: BLE001 - HomeAssistantError, ServiceNotFound, ...
            error = f"{type(err).__name__}: {err}" if not str(err) else str(err)
            _LOGGER.warning("Could not turn %s %s: %s", entity_id, target, error)
            continue
        if await _wait_for_state(hass, entity_id, target, verify_s):
            return CommandResult(True, attempts, None)
        seen = hass.states.get(entity_id)
        error = f"{entity_id} did not turn {target} (still {seen.state if seen else 'missing'})"
        _LOGGER.warning(error)
    return CommandResult(False, attempts, error)
