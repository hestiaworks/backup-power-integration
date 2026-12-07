"""Fetch the Volynoblenergo outage schedule and keep the last good copy."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import quote, urlencode
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import (
    BASE_URL,
    FIELD_CITY,
    FIELD_DATE,
    FIELD_SEARCH,
    FIELD_STREET,
    SEARCH_FORM_VALUE,
    SEARCH_URL,
)
from .volyn import (
    Row,
    Window,
    match_rows,
    parse_offered_dates,
    parse_rows,
    parse_updated_at,
    windows_for,
)

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=30)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": BASE_URL,
    "Accept": "text/html,application/xhtml+xml",
}


@dataclass(frozen=True)
class Address:
    city: str
    street: str
    house: str


@dataclass(frozen=True)
class FetchResult:
    ok: bool
    fetched_at: datetime
    updated_at: datetime | None
    days: tuple[date, ...]
    rows_found: int
    matched: tuple[Row, ...]
    windows: tuple[Window, ...]
    error: str | None
    via: str | None = None  # "flaresolverr": read through FlareSolverr, past a Cloudflare check


class _Failed(Exception):
    pass


class _Blocked(_Failed):
    """The site answered with Cloudflare's browser check instead of the page."""


BLOCKED = "The site asks for a browser check (Cloudflare, HTTP 403)"
SOLVER = "flaresolverr"
SOLVER_TIMEOUT = aiohttp.ClientTimeout(total=100)
SOLVER_MAX_MS = 60000  # FlareSolverr's own limit for one page


class _Direct:
    """Home Assistant's own HTTP client, with a fresh cookie jar per read."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def _text(self, method: str, url: str, data=None) -> str:
        async with self._session.request(
            method, url, data=data, headers=HEADERS, timeout=TIMEOUT
        ) as resp:
            if resp.status == 403 or "cf-mitigated" in resp.headers:
                raise _Blocked(BLOCKED)
            if resp.status >= 400:
                raise _Failed(f"The site answered HTTP {resp.status}")
            return await resp.text()

    async def get(self, url: str) -> str:
        return await self._text("GET", url)

    async def post(self, url: str, data: dict) -> str:
        return await self._text("POST", url, data)


class _Solver:
    """A FlareSolverr add-on: its browser passes the check and reads the pages in one session."""

    def __init__(self, hass: HomeAssistant, base: str) -> None:
        self._http = async_get_clientsession(hass)
        self.base = base.strip().rstrip("/").removesuffix("/v1")
        self._session: str | None = None

    async def _call(self, body: dict) -> dict:
        try:
            async with self._http.post(f"{self.base}/v1", json=body, timeout=SOLVER_TIMEOUT) as resp:
                out = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise _Failed(f"FlareSolverr didn’t answer at {self.base}") from err
        if not isinstance(out, dict) or out.get("status") != "ok":
            msg = out.get("message") if isinstance(out, dict) else None
            raise _Failed(f"FlareSolverr: {msg or 'no answer it could give'}")
        return out

    async def open(self) -> None:
        self._session = (await self._call({"cmd": "sessions.create"})).get("session")

    async def close(self) -> None:
        if self._session is not None:
            try:
                await self._call({"cmd": "sessions.destroy", "session": self._session})
            except _Failed:
                pass  # its sessions end with the add-on anyway
            self._session = None

    async def _page(self, body: dict) -> str:
        sol = (await self._call({**body, "session": self._session, "maxTimeout": SOLVER_MAX_MS})).get("solution") or {}
        status = sol.get("status") or 0
        if status >= 400:
            raise _Failed(f"FlareSolverr: the site answered HTTP {status}")
        return sol.get("response") or ""

    async def get(self, url: str) -> str:
        return await self._page({"cmd": "request.get", "url": url})

    async def post(self, url: str, data: dict) -> str:
        # %20 for spaces: FlareSolverr decodes %xx but leaves "+" as it is (7 Dec: "Об’їздна+Перша")
        return await self._page({"cmd": "request.post", "url": url, "postData": urlencode(data, quote_via=quote)})


class VolynSource:
    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def fetch(self, address: Address, now: datetime, solver: str | None = None) -> FetchResult:
        """`solver`: a FlareSolverr address, used only when the site answers with a Cloudflare check."""

        def failed(error: str) -> FetchResult:
            return FetchResult(False, now, None, (), 0, (), (), error)

        # A fresh jar per fetch: the site hands out results only to a session it just issued.
        # auto_cleanup=False: we detach it ourselves; auto cleanup would leave a bus listener per fetch.
        # detach(), never close(): it runs on Home Assistant's shared connection pool.
        session = async_create_clientsession(
            self._hass, cookie_jar=aiohttp.CookieJar(), auto_cleanup=False
        )
        try:
            return await self._read(_Direct(session), address, now)
        except _Blocked as err:
            if not solver:
                return failed(f"{err} · set FlareSolverr in Settings to read it anyway")
            blocked = str(err)
        except _Failed as err:
            return failed(str(err))
        except (aiohttp.ClientError, asyncio.TimeoutError, UnicodeDecodeError) as err:
            return failed(f"Could not reach the site: {err or type(err).__name__}")
        finally:
            session.detach()
        reader = _Solver(self._hass, solver)
        try:
            await reader.open()
            return await self._read(reader, address, now, via=SOLVER)
        except _Failed as err:
            msg = str(err)
            return failed(f"{blocked} · {msg if msg.startswith('FlareSolverr') else 'FlareSolverr: ' + msg}")
        finally:
            await reader.close()

    async def _read(self, reader, address: Address, now: datetime, via: str | None = None) -> FetchResult:
        form = await reader.get(BASE_URL)
        offered = parse_offered_dates(form)
        if not offered:
            raise _Failed("The site's page offered no dates")
        tz = dt_util.get_default_time_zone()
        rows: list[Row] = []
        updated: datetime | None = None
        for day in offered:
            # Only the first POST after a GET gets results, so GET before each one.
            await reader.get(BASE_URL)
            page = await reader.post(
                SEARCH_URL,
                {
                    FIELD_DATE: day.isoformat(),
                    FIELD_CITY: address.city,
                    FIELD_STREET: address.street,
                    FIELD_SEARCH: SEARCH_FORM_VALUE,
                },
            )
            parsed = parse_rows(page)
            if parsed is None:
                raise _Failed(f"The site answered without results for {day.isoformat()}")
            rows.extend(parsed)
            stamp = parse_updated_at(page)
            if stamp is not None:
                updated = stamp.replace(tzinfo=tz)
        matched = match_rows(rows, address.house, address.street)
        return FetchResult(
            ok=True,
            fetched_at=now,
            updated_at=updated,
            days=tuple(offered),
            rows_found=len(rows),
            matched=tuple(matched),
            windows=tuple(windows_for(matched, tz)),
            error=None,
            via=via,
        )


def _row_to_dict(r: Row) -> dict:
    return {
        "street": r.street,
        "houses": r.houses,
        "queue": r.queue,
        "day": r.day.isoformat(),
        "windows": [
            [s.isoformat(), None if e is None else e.isoformat()] for s, e in r.windows
        ],
    }


def _row_from_dict(d: dict) -> Row:
    return Row(
        street=d["street"],
        houses=d["houses"],
        queue=d["queue"],
        day=date.fromisoformat(d["day"]),
        windows=tuple(
            (time.fromisoformat(s), None if e is None else time.fromisoformat(e))
            for s, e in d["windows"]
        ),
    )


def _window_to_dict(w: Window) -> dict:
    return {"start": w.start.isoformat(), "end": w.end.isoformat(), "queues": sorted(w.queues)}


def _window_from_dict(d: dict) -> Window:
    return Window(
        datetime.fromisoformat(d["start"]),
        datetime.fromisoformat(d["end"]),
        frozenset(d["queues"]),
    )


def _opt_dt(v: str | None) -> datetime | None:
    return None if v is None else datetime.fromisoformat(v)


def _result_to_dict(r: FetchResult) -> dict:
    return {
        "ok": r.ok,
        "fetched_at": r.fetched_at.isoformat(),
        "updated_at": None if r.updated_at is None else r.updated_at.isoformat(),
        "days": [d.isoformat() for d in r.days],
        "rows_found": r.rows_found,
        "matched": [_row_to_dict(x) for x in r.matched],
        "windows": [_window_to_dict(w) for w in r.windows],
        "error": r.error,
        "via": r.via,
    }


def _result_from_dict(d: dict) -> FetchResult:
    return FetchResult(
        ok=d["ok"],
        fetched_at=datetime.fromisoformat(d["fetched_at"]),
        updated_at=_opt_dt(d["updated_at"]),
        days=tuple(date.fromisoformat(x) for x in d["days"]),
        rows_found=d["rows_found"],
        matched=tuple(_row_from_dict(x) for x in d["matched"]),
        windows=tuple(_window_from_dict(x) for x in d["windows"]),
        error=d["error"],
        via=d.get("via"),
    )


class ScheduleKeeper:
    """Holds the last good windows per date; a failed fetch never erases them."""

    def __init__(self, stale_after: timedelta) -> None:
        self._stale_after = stale_after
        self._windows: list[Window] = []
        self._good: FetchResult | None = None
        self._last: FetchResult | None = None

    def apply(self, result: FetchResult, now: datetime, grid_lost: bool) -> None:
        self._last = result
        if not result.ok:
            return
        covered = set(result.days)
        kept: list[Window] = []
        for w in self._windows:
            if w.start.date() not in covered:
                kept.append(w)
            elif grid_lost and w.start <= now < w.end:
                kept.append(w)  # in progress: the site dropping it does not end it
        for w in result.windows:
            if w not in kept:
                kept.append(w)
        cutoff = now - timedelta(days=1)  # ended more than a day ago: of no further use
        self._windows = sorted((w for w in kept if w.end >= cutoff), key=lambda w: (w.start, w.end))
        self._good = result

    def windows(self) -> list[Window]:
        return list(self._windows)

    def last_good(self) -> FetchResult | None:
        return self._good

    def last_result(self) -> FetchResult | None:
        return self._last

    def stale(self, now: datetime) -> bool:
        return self._good is None or now - self._good.fetched_at >= self._stale_after

    def as_dict(self) -> dict:
        return {
            "stale_after_s": self._stale_after.total_seconds(),
            "windows": [_window_to_dict(w) for w in self._windows],
            "good": None if self._good is None else _result_to_dict(self._good),
            "last": None if self._last is None else _result_to_dict(self._last),
        }

    @classmethod
    def from_dict(cls, d: dict) -> ScheduleKeeper:
        k = cls(timedelta(seconds=d["stale_after_s"]))
        k._windows = [_window_from_dict(x) for x in d["windows"]]
        k._good = None if d["good"] is None else _result_from_dict(d["good"])
        k._last = None if d["last"] is None else _result_from_dict(d["last"])
        return k


# --- what a read changed, and when to read again near a planned outage -------------------------

NEAR_BEFORE = (15, 10, 5)  # minutes before a planned start
NEAR_AFTER = (5, 10, 15)  # minutes after it: the operator changes plans this late
REMOVED_NEAR = timedelta(minutes=30)  # taken off this close to its start (or later): watched until its old end


@dataclass(frozen=True)
class Change:
    kind: str  # "added" | "removed" | "moved"
    window: Window  # the window now (for "removed": the one that went)
    was: Window | None = None  # "moved": the window before


def changes(before: list[Window], after: list[Window], now: datetime) -> list[Change]:
    """Windows not yet over that a read added, took off, or gave a new end (the same start is the same window)."""
    old = {w.start: w for w in before if w.end > now}
    new = {w.start: w for w in after if w.end > now}
    out: list[Change] = []
    for start in sorted(old.keys() | new.keys()):
        a, b = old.get(start), new.get(start)
        if a is None:
            out.append(Change("added", b))
        elif b is None:
            out.append(Change("removed", a))
        elif a.end != b.end:
            out.append(Change("moved", b, a))
    return out


def removed_near(change: Change, now: datetime) -> bool:
    return change.kind == "removed" and now >= change.window.start - REMOVED_NEAR


def next_check(windows: list[Window], watched: list[Window], now: datetime, last_read: datetime | None,
               near: bool, every_min: int) -> datetime | None:
    """The next extra read: around each planned start (`near`), and every `every_min` while a window
    taken off near its start would still have been on (`watched`). None when nothing is due."""
    times: list[datetime] = []
    if near:
        for w in windows:
            times += [w.start - timedelta(minutes=k) for k in NEAR_BEFORE]
            times += [w.start + timedelta(minutes=k) for k in NEAR_AFTER]
    step = timedelta(minutes=every_min)
    for w in watched:
        if w.end > now:
            t = (last_read or now) + step
            times.append(max(t, now + timedelta(seconds=1)) if t < w.end else w.end)
    future = [t for t in times if t > now]
    return min(future) if future else None
