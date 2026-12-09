"""Grid lost now, and one problem sensor per catalogue item."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .const import DOMAIN
from .entity import BackupPowerEntity
from .problems import PROBLEM_KEYS

PROBLEM_NAMES = {
    "wont_last": "Won’t last", "battery_unreachable": "Battery unreachable", "ac_timeout_on": "AC timeout on",
    "schedule_stale": "Schedule stale", "battery_hot": "Battery hot", "battery_cold": "Battery cold",
    "charger_not_charging": "Charger not charging", "outlet_turns_on": "Outlet turns on",
    "grid_undetectable": "Grid undetectable", "health_low": "Health low", "nobody_answered": "Nobody answered",
    "readings_old": "Readings old",
}


async def async_setup_entry(hass, entry, add) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    add([Outage(runtime)] + [ProblemSensor(runtime, key) for key in PROBLEM_KEYS])


class Outage(BackupPowerEntity, BinarySensorEntity):
    """On = the grid is lost now, as the module sees it."""

    _attr_icon = "mdi:transmission-tower-off"

    def __init__(self, runtime) -> None:
        super().__init__(runtime, "outage", "Outage")

    @property
    def is_on(self) -> bool:
        return bool((self.data.get("grid") or {}).get("outage"))


class ProblemSensor(BackupPowerEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, runtime, key: str) -> None:
        super().__init__(runtime, key, PROBLEM_NAMES.get(key, key.replace("_", " ").capitalize()))
        self.key = key

    def _problem(self):
        return next((p for p in self.data.get("problems", []) if p["key"] == self.key), None)

    @property
    def is_on(self) -> bool:
        return self._problem() is not None

    @property
    def extra_state_attributes(self):
        p = self._problem()
        return {} if p is None else {"severity": p["severity"], "title": p["title"], "detail": p["detail"]}
