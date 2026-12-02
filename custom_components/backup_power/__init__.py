"""Backup power: keep the house on its battery through planned outages."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import BackupPowerCoordinator
from .page import async_register_page, async_setup_page_assets, async_unregister_page
from .services import async_register_services, async_remove_services, prune_links, watch_links
from .store import BackupPowerStore, HistoryStore
from .websocket import async_register as async_register_websocket


PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


@dataclass
class Runtime:
    entry: ConfigEntry
    store: BackupPowerStore
    history: HistoryStore
    coordinator: BackupPowerCoordinator


def runtime_of(hass: HomeAssistant) -> Runtime | None:
    entries = hass.data.get(DOMAIN) or {}
    return next(iter(entries.values()), None)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = BackupPowerStore(hass)
    await store.async_load()
    history = HistoryStore(hass)
    await history.async_load()
    coordinator = BackupPowerCoordinator(hass, entry, store, history)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = Runtime(entry, store, history, coordinator)
    try:
        await coordinator.async_start()
        async_register_services(hass)
        async_register_websocket(hass)
        if not hass.data.get(f"{DOMAIN}_page"):
            await async_setup_page_assets(hass)  # a static path can be registered only once a run
            hass.data[f"{DOMAIN}_page"] = True
        async_register_page(hass)
        await prune_links(hass, store)
        entry.async_on_unload(watch_links(hass, store))
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        # a failed setup is not unloaded: nothing of this entry may keep running
        hass.data[DOMAIN].pop(entry.entry_id, None)
        async_remove_services(hass)
        async_unregister_page(hass)
        await coordinator.async_stop()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    runtime: Runtime | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    async_remove_services(hass)
    async_unregister_page(hass)
    if runtime is not None:
        await runtime.coordinator.async_stop()  # entities go unavailable, then leave
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
