"""Reaching a Zigbee2MQTT device through Home Assistant's MQTT, for quickcheck.py.

A device counts only when Home Assistant made its entity from Zigbee2MQTT's discovery (an MQTT
entity whose unique id ends in `_zigbee2mqtt`). Its topic and the state key come from that
discovery: `<base>/<friendly name>` and `{{ value_json.<key> }}`. Asking is publishing
`{"<key>": ""}` to `<topic>/get`, which Zigbee2MQTT turns into a read sent to the device over the
radio; the answer comes back on `<topic>`. Anything missing — no MQTT, another kind of device,
an entity not set up yet — and the device is simply not reachable this way.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)
_KEY = re.compile(r"value_json\s*(?:\.\s*(\w+)|\[\s*['\"](\w+)['\"]\s*\])")


@dataclass(frozen=True)
class Target:
    topic: str  # where the device's state arrives
    key: str  # the state's name in that message, "state" or "state_right"…


def target_of(hass: HomeAssistant, entity_id: str | None) -> Target | None:
    if not entity_id or "mqtt" not in hass.config.components:
        return None
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None or entry.platform != "mqtt" or not str(entry.unique_id).endswith("_zigbee2mqtt"):
        return None
    try:
        from homeassistant.components.mqtt.const import ATTR_DISCOVERY_PAYLOAD
        from homeassistant.components.mqtt.models import DATA_MQTT

        info = hass.data[DATA_MQTT].debug_info_entities.get(entity_id) or {}
        payload = (info.get("discovery_data") or {}).get(ATTR_DISCOVERY_PAYLOAD) or {}
    except Exception:  # noqa: BLE001 - MQTT's insides moved: not reachable, nothing breaks
        _LOGGER.debug("Backup power: no MQTT discovery data for %s", entity_id, exc_info=True)
        return None
    topic = payload.get("state_topic")
    m = _KEY.search(str(payload.get("value_template") or ""))
    if not isinstance(topic, str) or not topic or "+" in topic or "#" in topic or m is None:
        return None
    return Target(topic, m.group(1) or m.group(2))


class ZigbeeLink:
    """The grid device and the reference, asked together; `heard("grid"|"reference")` on each answer."""

    def __init__(self, hass: HomeAssistant, heard: Callable[[str], None]) -> None:
        self.hass = hass
        self._heard = heard
        self._targets: dict[str, Target] = {}
        self._unsubs: list[Callable[[], None]] = []

    @property
    def ready(self) -> bool:
        return len(self._targets) == 2

    async def resolve(self, grid_entity: str | None, reference_entity: str | None) -> bool:
        """Finds both devices (again, when the picks changed); True when both can be asked."""
        found = {"grid": target_of(self.hass, grid_entity), "reference": target_of(self.hass, reference_entity)}
        if any(t is None for t in found.values()) or found["grid"] == found["reference"]:
            if self._targets:
                self.stop()
            return False
        if found == self._targets:
            return True
        self.stop()
        from homeassistant.components import mqtt

        try:
            for who, t in found.items():
                self._unsubs.append(await mqtt.async_subscribe(self.hass, t.topic, self._message(who)))
        except Exception:  # noqa: BLE001 - MQTT not connected yet: try on a later pass
            _LOGGER.debug("Backup power: subscribing to Zigbee2MQTT failed", exc_info=True)
            self.stop()
            return False
        self._targets = found
        return True

    def _message(self, who: str) -> Callable:
        @callback
        def got(msg) -> None:
            if msg.retain:
                return  # an old message the broker kept, not an answer
            self._heard(who)

        return got

    async def ask(self) -> bool:
        from homeassistant.components import mqtt

        try:
            for t in self._targets.values():
                await mqtt.async_publish(self.hass, f"{t.topic}/get", json.dumps({t.key: ""}))
        except Exception:  # noqa: BLE001 - nothing went out: the round counts as unanswered by everyone
            _LOGGER.debug("Backup power: asking through Zigbee2MQTT failed", exc_info=True)
            return False
        return True

    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs, self._targets = [], {}
