"""Fetching the schedule and keeping the last good one."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest

from custom_components.backup_power.const import (
    BASE_URL,
    FIELD_CITY,
    FIELD_DATE,
    FIELD_SEARCH,
    FIELD_STREET,
    SEARCH_FORM_VALUE,
    SEARCH_URL,
)
from custom_components.backup_power.schedule import (
    Address,
    FetchResult,
    ScheduleKeeper,
    VolynSource,
)
from custom_components.backup_power.volyn import Row, Window

FIX = Path(__file__).parent / "fixtures"
FORM = (FIX / "volyn_form.html").read_text(encoding="utf-8")
RESULTS = (FIX / "volyn_results.html").read_text(encoding="utf-8")
NO_ROWS = (FIX / "volyn_no_rows.html").read_text(encoding="utf-8")
UTC = timezone.utc
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
ADDRESS = Address(city="Луцьк", street="Ковельська", house="122")


def _win(day, h1, h2, queue="4.2", tz=UTC):
    return Window(
        datetime(2026, 12, day, h1, tzinfo=tz),
        datetime(2026, 12, day, h2, tzinfo=tz),
        frozenset({queue}),
    )


def _result(ok=True, windows=(), days=(date(2026, 12, 2),), at=NOW, error=None):
    return FetchResult(
        ok=ok,
        fetched_at=at,
        updated_at=None,
        days=tuple(days) if ok else (),
        rows_found=1 if ok else 0,
        matched=(),
        windows=tuple(windows),
        error=error,
    )


async def test_fetch_gets_then_posts_each_offered_date(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, text=RESULTS)

    res = await VolynSource(hass).fetch(ADDRESS, NOW)

    assert res.ok and res.error is None
    assert res.days == (date(2026, 12, 2), date(2026, 12, 3))
    assert res.rows_found == 94  # 47 rows from each of the two POSTs
    assert res.updated_at is not None
    assert len(res.matched) == 4 and {r.queue for r in res.matched} == {"4.2"}  # 2 rows x 2 pages
    assert len(res.windows) == 1  # identical windows from both dates merge
    w = res.windows[0]
    assert (w.start.hour, w.start.minute, w.end.hour, w.end.minute) == (15, 30, 16, 0)
    assert w.queues == frozenset({"4.2"})

    calls = [(c[0], str(c[1])) for c in aioclient_mock.mock_calls]
    assert [m for m, _ in calls] == ["GET", "GET", "POST", "GET", "POST"]
    posts = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    sent = [dict(c[2]) for c in posts]
    assert [s[FIELD_DATE] for s in sent] == ["2026-12-02", "2026-12-03"]
    for s in sent:
        assert s[FIELD_CITY] == "Луцьк" and s[FIELD_STREET] == "Ковельська"
        assert s[FIELD_SEARCH] == SEARCH_FORM_VALUE
    for c in aioclient_mock.mock_calls:
        assert c[3]["Referer"] == BASE_URL
        assert "Mozilla" in c[3]["User-Agent"]


async def test_page_without_filter_banner_is_failure(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, text="<html><body>Session expired</body></html>")

    res = await VolynSource(hass).fetch(ADDRESS, NOW)

    assert not res.ok
    assert "without results" in res.error
    assert res.windows == () and res.days == ()


async def test_http_error_is_failure(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, status=503)

    res = await VolynSource(hass).fetch(ADDRESS, NOW)

    assert not res.ok and res.error


async def test_post_http_error_is_failure(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, status=500)

    assert not (await VolynSource(hass).fetch(ADDRESS, NOW)).ok


async def test_timeout_is_failure(hass, aioclient_mock):
    import asyncio

    aioclient_mock.get(BASE_URL, exc=asyncio.TimeoutError())

    assert not (await VolynSource(hass).fetch(ADDRESS, NOW)).ok


async def test_one_failed_date_fails_the_whole_fetch(hass, aioclient_mock):
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMockResponse,
    )

    pages = iter([RESULTS, "<html>Session expired</html>"])

    async def second_fails(method, url, data):
        return AiohttpClientMockResponse(method, url, text=next(pages))

    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, side_effect=second_fails)

    res = await VolynSource(hass).fetch(ADDRESS, NOW)

    assert not res.ok and res.windows == () and res.rows_found == 0


async def test_valid_search_with_no_rows_is_ok_and_empty(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, text=NO_ROWS)

    res = await VolynSource(hass).fetch(ADDRESS, NOW)

    assert res.ok and res.rows_found == 0 and res.windows == ()


def test_failed_fetch_keeps_last_good():
    k = ScheduleKeeper(timedelta(hours=3))
    good = _result(windows=[_win(2, 16, 19)])
    k.apply(good, NOW, grid_lost=False)
    before = k.windows()
    k.apply(_result(ok=False, error="boom", at=NOW + timedelta(minutes=30)), NOW, False)
    assert k.windows() == before == [_win(2, 16, 19)]
    assert k.last_good() == good
    assert k.last_result().ok is False


def test_later_fetch_replaces_dates_it_covers_only():
    k = ScheduleKeeper(timedelta(hours=3))
    k.apply(
        _result(windows=[_win(2, 8, 9), _win(3, 8, 9)], days=(date(2026, 12, 2), date(2026, 12, 3))),
        NOW,
        False,
    )
    k.apply(_result(windows=[_win(2, 10, 11)], days=(date(2026, 12, 2),)), NOW, False)
    assert k.windows() == [_win(2, 10, 11), _win(3, 8, 9)]


def test_started_window_survives_while_grid_lost():
    k = ScheduleKeeper(timedelta(hours=3))
    k.apply(_result(windows=[_win(2, 11, 14), _win(2, 20, 22)]), NOW, False)
    k.apply(_result(windows=[_win(2, 20, 22)]), NOW, grid_lost=True)
    assert k.windows() == [_win(2, 11, 14), _win(2, 20, 22)]
    # Once the grid is back, a fetch may drop it.
    k.apply(_result(windows=[_win(2, 20, 22)]), NOW, grid_lost=False)
    assert k.windows() == [_win(2, 20, 22)]


def test_stale_after_3h():
    k = ScheduleKeeper(timedelta(hours=3))
    assert k.stale(NOW)
    k.apply(_result(), NOW, False)
    assert not k.stale(NOW + timedelta(hours=2, minutes=59))
    assert k.stale(NOW + timedelta(hours=3))
    k.apply(_result(ok=False, error="x", at=NOW + timedelta(hours=2)), NOW, False)
    assert k.stale(NOW + timedelta(hours=3))  # failures do not refresh it


def test_keeper_round_trips_dict():
    k = ScheduleKeeper(timedelta(hours=3))
    row = Row("Ковельська", "122", "4.2", date(2026, 12, 2), ((time(15, 30), None),))
    good = FetchResult(
        True, NOW, datetime(2026, 12, 2, 16, 0, tzinfo=UTC), (date(2026, 12, 2),),
        3, (row,), (_win(2, 15, 16),), None,
    )
    k.apply(good, NOW, False)
    k.apply(_result(ok=False, error="boom", at=NOW + timedelta(minutes=30)), NOW, False)
    import json

    k2 = ScheduleKeeper.from_dict(json.loads(json.dumps(k.as_dict())))
    assert k2.windows() == k.windows()
    assert k2.last_good() == good
    assert k2.last_result() == k.last_result()
    assert k2.stale(NOW + timedelta(hours=4)) and not k2.stale(NOW)


async def test_fetch_detaches_its_session_and_leaves_no_listener(hass, aioclient_mock):
    """No auto-cleanup (it would leave a CLOSE listener per fetch), and the session is detached,
    never closed: Home Assistant warns that close() closes its shared session (seen on 3 Dec).

    The aiohttp mock registers its own CLOSE listener whatever auto_cleanup says, so the
    listener count cannot be observed here; the argument and the close are.
    """
    from unittest import mock

    import custom_components.backup_power.schedule as mod

    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, text=RESULTS)
    made = []
    real = mod.async_create_clientsession

    def spy(*args, **kwargs):
        session = real(*args, **kwargs)
        session.close = mock.AsyncMock()  # Home Assistant may close it at shutdown; fetch must not
        made.append((kwargs, session))
        return session

    with mock.patch.object(mod, "async_create_clientsession", spy):
        src = VolynSource(hass)
        await src.fetch(ADDRESS, NOW)
        await src.fetch(ADDRESS, NOW)

    assert len(made) == 2
    for kwargs, session in made:
        assert kwargs["auto_cleanup"] is False
        assert session.closed  # detached
        session.close.assert_not_called()


async def test_post_timeout_fails_whole_fetch(hass, aioclient_mock):
    import asyncio

    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMockResponse,
    )

    answers = iter([RESULTS, None])

    async def second_times_out(method, url, data):
        page = next(answers)
        if page is None:
            return AiohttpClientMockResponse(method, url, exc=asyncio.TimeoutError())
        return AiohttpClientMockResponse(method, url, text=page)

    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, side_effect=second_times_out)

    res = await VolynSource(hass).fetch(ADDRESS, NOW)

    assert not res.ok and res.windows == () and res.rows_found == 0


def test_windows_ended_over_a_day_ago_are_pruned():
    k = ScheduleKeeper(timedelta(hours=3))
    old, recent = _win(2, 8, 9), _win(2, 20, 22)
    k.apply(_result(windows=[old, recent]), NOW, False)
    later = old.end + timedelta(days=1, minutes=1)
    k.apply(_result(ok=True, windows=[], days=(date(2026, 12, 4),), at=later), later, False)
    assert k.windows() == [recent]
