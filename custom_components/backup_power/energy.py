"""Energy from the recorder: a power sensor's history, integrated over spans."""

from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant


def integrate_kwh(points: list[tuple[float, float]], spans: list[tuple[float, float]]) -> float:
    """kWh over each span of a power series [(epoch s, watts)], in one pass over the series.

    The recorder keeps a row only when the state changes, so each value holds until the
    next row, and the last one until the span's end. Before the first row the first value holds."""
    if not points:
        return 0.0
    times = [p[0] for p in points]
    ws = 0.0
    for a, b in sorted(spans):
        if b <= a:
            continue
        i = max(0, bisect_right(times, a) - 1)  # the row in force at a
        t = a
        while t < b:
            nxt = times[i + 1] if i + 1 < len(times) else b
            hi = min(b, nxt)
            if hi > t:
                ws += points[i][1] * (hi - t)
                t = hi
            i += 1
            if i >= len(points):
                break
        # a value holds to the end of the span past the last row
        if t < b:
            ws += points[-1][1] * (b - t)
    return ws / 3600 / 1000


def _read(hass: HomeAssistant, entity_id: str, start: datetime, end: datetime) -> list[tuple[float, float]]:
    """Runs in the recorder's executor: [(epoch s, value)], kW read as W."""
    from homeassistant.components.recorder.history import state_changes_during_period

    states = state_changes_during_period(hass, start - timedelta(seconds=1), end, entity_id, False, False, None, True)
    out: list[tuple[float, float]] = []
    for st in states.get(entity_id, []):
        try:
            value = float(st.state)
        except (TypeError, ValueError):
            continue
        if st.attributes.get("unit_of_measurement") == "kW":
            value *= 1000
        at = st.last_updated if st.last_updated >= start else start
        out.append((at.timestamp(), value))
    return out


async def series(hass: HomeAssistant, entity_id: str, start: datetime, end: datetime) -> list[tuple[float, float]]:
    from homeassistant.components.recorder import get_instance

    try:
        instance = get_instance(hass)
    except KeyError:  # no recorder: nothing was kept
        return []
    return await instance.async_add_executor_job(_read, hass, entity_id, start, end)


async def kwh(hass: HomeAssistant, entity_id: str, spans: list[tuple[datetime, datetime]]) -> float | None:
    """kWh over spans, each read from the recorder on its own; None when it holds nothing for them.

    Reading and summing both run off the event loop."""
    total, seen = 0.0, False
    for a, b in spans:
        points = await series(hass, entity_id, a, b)
        if not points:
            continue
        seen = True
        total += await hass.async_add_executor_job(integrate_kwh, points, [(a.timestamp(), b.timestamp())])
    return total if seen else None
