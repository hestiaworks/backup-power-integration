"""What every Backup power entity shares: the device, and updating with the coordinator."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN


class BackupPowerEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime, key: str, name: str) -> None:
        self.runtime = runtime
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.entry.entry_id)}, name="Backup power", model="Outage planner"
        )

    @property
    def coordinator(self):
        return self.runtime.coordinator

    @property
    def data(self) -> dict:
        return self.coordinator.data or {}

    @property
    def available(self) -> bool:
        return not self.coordinator.stopped

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))
