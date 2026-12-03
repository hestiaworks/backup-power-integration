"""The state, the schedule, the counts and the battery's runtime."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .entity import BackupPowerEntity
from .flow import State
from .problems import NOT_CHARGING_BELOW_W


async def async_setup_entry(hass, entry, add) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    add([
        StateSensor(runtime), WindowEdge(runtime, "next_outage_start", "Next outage start", "start"),
        WindowEdge(runtime, "next_outage_end", "Next outage end", "end"), QueueSensor(runtime),
        Count(runtime, "outages_today", "Outages today"), Count(runtime, "outages_this_month", "Outages this month"),
        HoursOff(runtime), BatteryRuntime(runtime),
    ])


class StateSensor(BackupPowerEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in State]
    _attr_icon = "mdi:home-battery"
    # what the panels read moves often and is of no use as history: keep it out of the recorder
    _unrecorded_attributes = frozenset({
        "power_out_w", "actual_today", "planned_window", "off_since", "battery_level", "runtime_min", "ac_on",
        "charging", "problems",
    })

    def __init__(self, runtime) -> None:
        super().__init__(runtime, "state", "State")

    @property
    def native_value(self):
        return self.data.get("state")

    @property
    def extra_state_attributes(self):
        grid, battery = self.data.get("grid") or {}, self.data.get("battery") or {}
        power_in, power_out = battery.get("power_in"), battery.get("power_out")
        runtime = battery.get("runtime_min")
        attrs: dict = {
            "grid": grid.get("state") or "unknown", "off_since": grid.get("outage_since"),
            "planned_window": self.data.get("planned_window"), "battery_level": battery.get("level"),
            "charging": None if power_in is None else power_in > NOT_CHARGING_BELOW_W,
            "runtime_min": None if runtime is None else 5 * round(runtime / 5), "problems": len(self.data.get("problems") or []),
            "ac_on": battery.get("ac_on"), "power_out_w": None if power_out is None else 50 * round(power_out / 50),
            "actual_today": self.data.get("actual_today") or [],
        }
        q = self.data.get("question")
        if q:
            attrs.update(question_id=q["id"], kind=q["kind"], title=q["title"], message=q["message"],
                         deadline=q["deadline"], answers=["keep", "off"])
        retry = battery.get("off_retry_question_id")
        if retry:
            attrs["off_retry_question_id"] = retry
        return attrs


class WindowEdge(BackupPowerEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, runtime, key: str, name: str, edge: str) -> None:
        super().__init__(runtime, key, name)
        self.edge = edge

    @property
    def native_value(self):
        window = self.data.get("next_window")
        return dt_util.parse_datetime(window[self.edge]) if window else None


class QueueSensor(BackupPowerEntity, SensorEntity):
    _attr_icon = "mdi:format-list-numbered"

    def __init__(self, runtime) -> None:
        super().__init__(runtime, "queue", "Queue")

    @property
    def native_value(self):
        queues = (self.data.get("schedule") or {}).get("queues") or []
        return ", ".join(queues) if queues else None

    @property
    def extra_state_attributes(self):
        schedule = self.data.get("schedule") or {}
        return {
            "today": self.data.get("windows_today", []), "tomorrow": self.data.get("windows_tomorrow", []),
            "updated_at": schedule.get("updated_at"), "fetched_at": schedule.get("fetched_at"),
        }


class Count(BackupPowerEntity, SensorEntity):
    _attr_state_class = SensorStateClass.TOTAL_INCREASING  # starts again each day / month

    def __init__(self, runtime, key: str, name: str) -> None:
        super().__init__(runtime, key, name)
        self.key = key

    @property
    def native_value(self):
        return (self.data.get("counts") or {}).get(self.key)


class HoursOff(BackupPowerEntity, SensorEntity):
    _attr_native_unit_of_measurement = "h"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING  # starts again each month
    _attr_suggested_display_precision = 1

    def __init__(self, runtime) -> None:
        super().__init__(runtime, "hours_off_this_month", "Hours off this month")

    @property
    def native_value(self):
        value = (self.data.get("counts") or {}).get("hours_off_this_month")
        return None if value is None else round(value, 1)


class BatteryRuntime(BackupPowerEntity, SensorEntity):
    _attr_native_unit_of_measurement = "min"
    _attr_icon = "mdi:battery-clock"

    def __init__(self, runtime) -> None:
        super().__init__(runtime, "battery_runtime", "Battery runtime")

    @property
    def native_value(self):
        value = (self.data.get("battery") or {}).get("runtime_min")
        return None if value is None else round(value)
