"""The battery's own time left is shown as it is (0.5.6).

0.5.0–0.5.5 second-guessed it against Wh-per-percent learned from earlier readings. On 10 Dec 2026 it
learned from readings taken with the grid on (AC on before a planned cut, ~3900 min left at ~400 W),
then threw away the battery's correct 227 min at 87 % and 448 W and showed 71 h 43 min instead.
The case it was built for (8 Dec, 46 min at 70 %) was a short high draw frozen by the cloud's
silence, which the old-readings rule and the hold on "won't last" now cover.
"""

from datetime import timedelta

import pytest

from .test_coordinator import advance, house, start, storage, Switches, GRID, LEVEL, at_t0, notify  # noqa: F401


async def test_time_left_is_the_batterys_own_even_after_readings_with_the_grid_on(hass, hass_storage, at_t0, notify):
    freezer = at_t0
    storage(hass_storage, {"power_out_entity": "sensor.battery_out", "time_left_entity": "sensor.battery_left"})
    Switches(hass)
    house(hass, grid="on", ac="on", level=95)
    entry, c = await start(hass, freezer)
    await advance(hass, freezer, 150)
    for left, out in ((3959, 400), (3748, 420), (3866, 390), (4067, 410)):  # 14:50–14:55, grid on
        hass.states.async_set("sensor.battery_out", str(out), {"unit_of_measurement": "W"})
        hass.states.async_set("sensor.battery_left", str(left), {"unit_of_measurement": "min", "device_class": "duration"})
        await advance(hass, freezer, 60)
    hass.states.async_set(GRID, "unavailable")
    hass.states.async_set(LEVEL, "87", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.battery_out", "448", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.battery_left", "227", {"unit_of_measurement": "min", "device_class": "duration"})
    await advance(hass, freezer, 60)
    assert c.data["battery"]["runtime_min"] == pytest.approx(227)
