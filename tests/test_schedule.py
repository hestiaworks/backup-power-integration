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


# --- changes and the extra reads near a planned outage ------------------------------------------

from custom_components.backup_power.schedule import Change, changes, next_check, removed_near  # noqa: E402


def _t(h, m, day=4):
    return datetime(2026, 12, day, h, m, tzinfo=timezone.utc)


def _w(h0, m0, h1, m1, day=4):
    return Window(_t(h0, m0, day), _t(h1, m1, day), frozenset({"2.2"}))


def test_4_dec_changes_taken_off_then_new():
    eight, nine = _w(8, 0, 10, 0), _w(9, 0, 10, 0)
    yesterday = _w(16, 30, 17, 0, day=3)
    gone = changes([yesterday, eight], [yesterday], _t(7, 58))
    assert gone == [Change("removed", eight)] and removed_near(gone[0], _t(7, 58))
    assert changes([yesterday], [nine], _t(9, 28)) == [Change("added", nine)]
    assert changes([nine], [_w(9, 0, 11, 0)], _t(9, 28)) == [Change("moved", _w(9, 0, 11, 0), nine)]
    assert changes([yesterday], [], _t(9, 28)) == []  # over already: not a change worth telling


def test_taken_off_far_ahead_is_not_watched():
    c = changes([_w(18, 0, 20, 0)], [], _t(9, 0))[0]
    assert not removed_near(c, _t(9, 0))


def test_extra_reads_around_a_planned_start():
    w = [_w(8, 0, 10, 0)]
    expect = [(7, 45), (7, 50), (7, 55), (8, 5), (8, 10), (8, 15)]
    now, got = _t(7, 0), []
    while (t := next_check(w, [], now, None, True, 10)) is not None:
        got.append((t.hour, t.minute))
        now = t
    assert got == expect
    assert next_check(w, [], _t(7, 0), None, False, 10) is None  # switched off


def test_a_window_taken_off_near_its_start_is_read_every_10_min_until_its_old_end():
    gone = [_w(8, 0, 10, 0)]
    assert next_check([], gone, _t(7, 58), _t(7, 58), True, 10) == _t(8, 8)
    assert next_check([], gone, _t(9, 55), _t(9, 55), True, 10) == _t(10, 0)
    assert next_check([], gone, _t(10, 0), _t(10, 0), True, 10) is None


# --- the site behind a Cloudflare check: read through FlareSolverr (0.4.12) ------------

FS = "http://flaresolverr.test:8191"
CF = {"cf-mitigated": "challenge", "server": "cloudflare"}


def _solver(aioclient_mock, answer=None):
    """A FlareSolverr stand-in: one browser session; GETs answer the form, POSTs the results."""
    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

    seen = []

    async def reply(method, url, data):
        seen.append(data)
        cmd = data["cmd"]
        if answer is not None:
            body = answer(data)
        elif cmd == "sessions.create":
            body = {"status": "ok", "session": "s1"}
        elif cmd == "sessions.destroy":
            body = {"status": "ok"}
        else:
            page = FORM if cmd == "request.get" else RESULTS
            body = {"status": "ok", "message": "Challenge solved!", "solution": {"status": 200, "response": page}}
        return AiohttpClientMockResponse(method, url, json=body)

    aioclient_mock.post(f"{FS}/v1", side_effect=reply)
    return seen


async def test_a_cloudflare_check_without_flaresolverr_says_so(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, status=403, headers=CF)
    res = await VolynSource(hass).fetch(ADDRESS, NOW)
    assert not res.ok and res.via is None
    assert res.error == "The site asks for a browser check (Cloudflare, HTTP 403) · set FlareSolverr in Settings to read it anyway"


async def test_a_cloudflare_check_is_read_through_flaresolverr(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, status=403, headers=CF)
    seen = _solver(aioclient_mock)
    address = Address(city="Рованці", street="Об’їздна Перша", house="25")
    res = await VolynSource(hass).fetch(address, NOW, FS + "/")
    assert res.ok and res.via == "flaresolverr" and res.error is None
    assert res.days == (date(2026, 12, 2), date(2026, 12, 3)) and res.rows_found == 94
    assert [d["cmd"] for d in seen] == ["sessions.create", "request.get", "request.get", "request.post",
                                        "request.get", "request.post", "sessions.destroy"]
    assert all(d.get("session") == "s1" for d in seen[1:])
    post = seen[3]
    assert post["url"] == SEARCH_URL
    # spaces as %20: FlareSolverr decodes %xx but not "+" (7 Dec: the street arrived as "Об’їздна+Перша")
    assert "formStreet=%D0%9E%D0%B1%E2%80%99%D1%97%D0%B7%D0%B4%D0%BD%D0%B0%20%D0%9F%D0%B5%D1%80%D1%88%D0%B0" in post["postData"]
    assert "+" not in post["postData"] and "formGpvDate=2026-12-02" in post["postData"]


async def test_flaresolverr_not_solving_is_a_failure_and_the_session_still_goes(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, status=403, headers=CF)

    def answer(data):
        if data["cmd"] == "sessions.create":
            return {"status": "ok", "session": "s1"}
        if data["cmd"] == "sessions.destroy":
            return {"status": "ok"}
        return {"status": "error", "message": "Error: Challenge not solved"}

    seen = _solver(aioclient_mock, answer)
    res = await VolynSource(hass).fetch(ADDRESS, NOW, FS)
    assert not res.ok
    assert res.error == "The site asks for a browser check (Cloudflare, HTTP 403) · FlareSolverr: Error: Challenge not solved"
    assert seen[-1]["cmd"] == "sessions.destroy"


async def test_flaresolverr_not_reachable_is_a_failure(hass, aioclient_mock):
    import aiohttp

    aioclient_mock.get(BASE_URL, status=403, headers=CF)
    aioclient_mock.post(f"{FS}/v1", exc=aiohttp.ClientConnectionError("refused"))
    res = await VolynSource(hass).fetch(ADDRESS, NOW, FS)
    assert not res.ok
    assert res.error == "The site asks for a browser check (Cloudflare, HTTP 403) · FlareSolverr didn’t answer at http://flaresolverr.test:8191"


async def test_the_site_answering_directly_never_asks_flaresolverr(hass, aioclient_mock):
    aioclient_mock.get(BASE_URL, text=FORM)
    aioclient_mock.post(SEARCH_URL, text=RESULTS)
    res = await VolynSource(hass).fetch(ADDRESS, NOW, FS)
    assert res.ok and res.via is None
    assert not [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(FS)]


def test_via_round_trips_with_the_keeper():
    from custom_components.backup_power.schedule import _result_from_dict, _result_to_dict

    r = FetchResult(True, NOW, None, (date(2026, 12, 2),), 1, (), (), None, "flaresolverr")
    assert _result_from_dict(_result_to_dict(r)).via == "flaresolverr"
    old = _result_to_dict(r)
    del old["via"]
    assert _result_from_dict(old).via is None
