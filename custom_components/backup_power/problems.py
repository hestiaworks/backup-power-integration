"""The problem catalogue. Pure: no Home Assistant imports."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from .const import (
    DEFAULT_BATTERY_COLD_C,
    DEFAULT_BATTERY_HEALTH_PCT,
    DEFAULT_BATTERY_HOT_C,
    DEFAULT_REFRESH_MIN,
)
from .grid import GridReading
from .volyn import Window

PROBLEM_KEYS = (
    "wont_last",
    "battery_unreachable",
    "ac_timeout_on",
    "schedule_stale",
    "battery_hot",
    "battery_cold",
    "charger_not_charging",
    "outlet_turns_on",
    "grid_undetectable",
    "health_low",
    "nobody_answered",
    "readings_old",
)

NOT_CHARGING_AFTER = timedelta(minutes=5)
NOT_CHARGING_BELOW_W = 10
NOBODY_ANSWERED_FOR = timedelta(hours=24)
_AC_TIMEOUT_OFF = {"never", "0", "off"}
#: Below this the battery may count its AC output as unused ("no loads connected").
AC_IDLE_BELOW_W = 20
#: How long the output must sit below it before the warning shows: a blip is not a quiet line.
AC_IDLE_WARN_AFTER = timedelta(minutes=5)
#: With the battery giving or taking power its level and watts move every few minutes: neither moving
#: for this long means its cloud has gone quiet (9 Dec 2026: nothing from 16:55 to 17:54).
READINGS_OLD_AFTER = timedelta(minutes=10)
#: ...and for this long during an outage, it is a problem.
READINGS_OLD_PROBLEM = timedelta(minutes=15)


#: A problem that shows only once it has held this long. "Won't last" follows the battery's own time
#: left, which drops for as long as a kettle runs (8 Dec 2026: 46 min at 70 % for a moment).
HOLD = {"wont_last": timedelta(minutes=5)}


def held(found: list[Problem], pending: dict[str, datetime], now: datetime) -> list[Problem]:
    """`found` without the held problems that haven't lasted their hold yet; `pending` keeps since when."""
    keys = {p.key for p in found}
    for k in list(pending):
        if k not in keys:
            del pending[k]
    out = []
    for p in found:
        if p.key in HOLD:
            first = pending.setdefault(p.key, now)
            if now - first < HOLD[p.key]:
                continue
        out.append(p)
    return out


def readings_old(at: datetime | None, active: bool, now: datetime, after: timedelta = READINGS_OLD_AFTER) -> bool:
    """Whether the battery's readings are old: it gives or takes power, and nothing has moved for `after`."""
    return active and at is not None and now - at >= after


def timeout_minutes(value: str) -> float | None:
    """"30", "30 min", "1 hr", "2hour" as minutes; None when it says no length."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(m|min|mins|minutes?|h|hr|hrs|hours?)?\s*", str(value).casefold())
    if not m:
        return None
    n = float(m.group(1))
    return n * 60 if (m.group(2) or "min").startswith("h") else n


@dataclass(frozen=True)
class Problem:
    key: str
    severity: Literal["critical", "warning", "info"]
    title: str
    detail: str
    since: datetime


@dataclass
class ProblemContext:
    now: datetime
    grid: GridReading
    next_window: Window | None = None
    runtime_min: float | None = None
    battery_unreachable_since: datetime | None = None
    ac_timeout: str | None = None
    schedule_stale_since: datetime | None = None
    battery_temp: float | None = None
    health: float | None = None
    outlet_on: bool | None = None
    power_in: float | None = None
    outlet_power_on_behavior: str | None = None
    last_nobody_answered: datetime | None = None
    thresholds: dict = field(default_factory=dict)
    # first-seen time per problem key, tracked by the coordinator
    since: dict[str, datetime] = field(default_factory=dict)
    outlet_on_since: datetime | None = None
    load_w: float | None = None
    charging_until: datetime | None = None
    battery_last_seen: datetime | None = None
    schedule_read_at: datetime | None = None
    refresh_min: int = DEFAULT_REFRESH_MIN
    answer_timeout_min: int | None = None
    power_back_at: datetime | None = None
    # Whether the AC output's power is known at all, and since when AC has been on drawing under AC_IDLE_BELOW_W.
    load_known: bool = False
    ac_idle_since: datetime | None = None
    # When Backup power itself turns AC off with the grid still there; None when nothing will (no limit).
    planned_off_at: datetime | None = None
    # The battery's level, and where charging ends: Backup power's stop level or the battery's own limit,
    # whichever is lower. Near it, a battery that takes nothing has simply finished.
    level: float | None = None
    charge_limit: float | None = None
    # When the battery's level or watts last changed, and whether it was giving or taking power then.
    readings_at: datetime | None = None
    readings_active: bool = False


def _hm(t: datetime) -> str:
    return t.strftime("%H:%M")


def _duration(minutes: float) -> str:
    total = max(0, int(round(minutes)))
    h, m = divmod(total, 60)
    if h and m:
        return f"{h} h {m} min"
    if h:
        return f"{h} h"
    return f"{m} min"


def _num(value: float) -> str:
    return f"{value:g}".replace("-", "−")


def evaluate(ctx: ProblemContext) -> list[Problem]:
    th = ctx.thresholds
    hot_c = th.get("hot_c", DEFAULT_BATTERY_HOT_C)
    cold_c = th.get("cold_c", DEFAULT_BATTERY_COLD_C)
    health_pct = th.get("health_pct", DEFAULT_BATTERY_HEALTH_PCT)
    now = ctx.now
    out: list[Problem] = []

    def add(key: str, severity: str, title: str, detail: str, since=None) -> None:
        out.append(
            Problem(key, severity, title, detail, since or ctx.since.get(key, now))
        )

    w = ctx.next_window
    old = readings_old(ctx.readings_at, ctx.readings_active, now)
    if ctx.grid.state == "lost" and readings_old(ctx.readings_at, ctx.readings_active, now, READINGS_OLD_PROBLEM):
        age = (now - ctx.readings_at).total_seconds() / 60
        add(
            "readings_old",
            "warning",
            f"The battery\u2019s readings are {_duration(age)} old",
            f"EcoFlow\u2019s cloud has sent nothing new since {_hm(ctx.readings_at)}, so the level, the draw and "
            "the time left are from then. Opening the EcoFlow app usually gets it sending again. "
            "Clears by itself with the next reading.",
        )
    # A time left worked out from an old reading is no better than a glitched one: no warning on it.
    if w is not None and ctx.runtime_min is not None and not old:
        # An outage already under way needs only what is left of it (8 Dec 2026: 194 min with 20 min
        # to go was weighed against the whole 3 h 30 min).
        during = w.start <= now
        length = (w.end - max(w.start, now)).total_seconds() / 60
        if ctx.runtime_min < length:
            if ctx.load_w is not None:
                lead = f"At the current {ctx.load_w:g} W it has about "
            else:
                lead = "It has about "
            if during:
                detail = (f"{lead}{_duration(ctx.runtime_min)}; the outage is planned to end at "
                          f"{_hm(w.end)}, in {_duration(length)}.")
            else:
                detail = (
                    f"{lead}{_duration(ctx.runtime_min)}; the "
                    f"{_hm(w.start)}\u2013{_hm(w.end)} outage is {_duration(length)}."
                )
            if ctx.charging_until is not None and not during:
                detail += (
                    f" It is charging until {_hm(ctx.charging_until)} \u2014 or "
                    f"turn something big off before {_hm(w.start)}."
                )
            add(
                "wont_last",
                "warning",
                "Battery won\u2019t last this outage" if during else "Battery won\u2019t last the next planned outage",
                detail,
            )

    if ctx.battery_unreachable_since is not None:
        since = ctx.battery_unreachable_since
        seen = _hm(ctx.battery_last_seen or since)
        if ctx.grid.state == "lost":
            add(
                "battery_unreachable",
                "critical",
                f"Battery not reachable · last seen {seen}",
                "The house is on the battery and Home Assistant can’t switch its "
                "AC. Answers can’t be carried out — use the battery’s own "
                "app or buttons.",
                since,
            )
        else:
            add(
                "battery_unreachable",
                "warning",
                f"Battery not reachable · last seen {seen}",
                "Home Assistant can’t switch its AC until it is back. Check the "
                "battery’s Wi-Fi and its app. Becomes Critical during an outage.",
                since,
            )

    t = ctx.ac_timeout
    if t is not None and str(t).strip().casefold() not in _AC_TIMEOUT_OFF:
        shown = str(t).strip()
        try:
            shown = f"{float(shown):g} min"
        except ValueError:
            pass
        if not ctx.load_known:
            # Without the output's power there is no telling whether it can fire.
            add(
                "ac_timeout_on",
                "warning",
                f"Battery’s own AC timeout is on ({shown})",
                f"The battery turns AC off by itself when little is drawn for {shown} "
                "— it could do that during an outage, whatever you answered. "
                "Set AC timeout to Never on the battery, or pick Output power in Settings › Devices "
                "so this shows only when the line really goes quiet.",
            )
        else:
            # It fires only on a quiet output: warn when the line is quiet now, for long enough,
            # and the timeout could beat Backup power to it (an outage, or shorter than AC is on with grid).
            minutes = timeout_minutes(t)
            quiet = ctx.ac_idle_since is not None and ctx.now - ctx.ac_idle_since >= AC_IDLE_WARN_AFTER
            outage = ctx.grid.state == "lost"
            # With the grid there, the battery is beaten to it only when Backup power turns AC off first.
            beaten = (not outage and minutes is not None and ctx.planned_off_at is not None
                      and ctx.ac_idle_since + timedelta(minutes=minutes) > ctx.planned_off_at)
            if quiet and not beaten:
                add(
                    "ac_timeout_on",
                    "warning",
                    "Battery may turn AC off by itself",
                    f"AC has drawn under {AC_IDLE_BELOW_W} W since {_hm(ctx.ac_idle_since)}. The battery turns AC "
                    f"off after {shown} with nothing drawn{' — during this outage' if outage else ''}, whatever you "
                    "answered. Set AC timeout to Never on the battery, or keep something running on the reserve line.",
                    ctx.ac_idle_since,
                )

    if ctx.schedule_stale_since is not None:
        since = ctx.schedule_stale_since
        detail = f"energy.volyn.ua hasn\u2019t answered since {_hm(since)}."
        if ctx.schedule_read_at is not None:
            detail += f" The schedule read at {_hm(ctx.schedule_read_at)} is still used"
            if w is not None:
                detail += f", so AC still turns on before {_hm(w.start)}"
            detail += "."
        detail += f" Trying every {ctx.refresh_min} min."
        add(
            "schedule_stale",
            "warning",
            f"Schedule not updated for {_duration((now - since).total_seconds() / 60)}",
            detail,
            since,
        )

    if ctx.battery_temp is not None and ctx.battery_temp > hot_c:
        add(
            "battery_hot",
            "warning",
            f"Battery hot · {_num(ctx.battery_temp)} °C",
            f"Above {_num(hot_c)} °C it stops charging and may limit what it "
            "gives. Give it air and keep it away from heaters.",
        )

    if ctx.battery_temp is not None and ctx.battery_temp < cold_c:
        add(
            "battery_cold",
            "warning",
            f"Battery too cold to charge · {_num(ctx.battery_temp)} °C",
            f"Below {_num(cold_c)} °C it won’t take a charge. Charging "
            "starts again by itself when it warms up.",
        )

    if (
        ctx.outlet_on
        and ctx.outlet_on_since is not None
        and now - ctx.outlet_on_since >= NOT_CHARGING_AFTER
        and ctx.power_in is not None
        and ctx.power_in < NOT_CHARGING_BELOW_W
        and not (ctx.level is not None and ctx.charge_limit is not None and ctx.level >= ctx.charge_limit - 1)
    ):
        mins = (now - ctx.outlet_on_since).total_seconds() / 60
        add(
            "charger_not_charging",
            "warning",
            "Charger outlet on, but the battery isn’t charging",
            f"The outlet has been on for {_duration(mins)} and the battery takes "
            f"{_num(ctx.power_in)} W. Check the cable and the battery’s AC "
            "charging setting.",
            ctx.outlet_on_since,
        )

    b = ctx.outlet_power_on_behavior
    if b is not None and str(b).strip().casefold() != "off":
        add(
            "outlet_turns_on",
            "info",
            "Charger outlet turns itself on after a power cut",
            f"Its power-on behaviour is {b}, not Off, so after an outage it may "
            "start charging before the grid is steady. Set it to Off.",
        )

    if ctx.grid.undetectable:
        add(
            "grid_undetectable",
            "critical",
            "Grid can’t be detected",
            "Neither the grid device nor the reference device on the reserve line "
            "can be reached — the radio network is down — so outages "
            "can’t be noticed and nobody is asked when the power goes. "
            "Planned outages still turn AC on.",
        )

    if ctx.health is not None and ctx.health < health_pct:
        add(
            "health_low",
            "info",
            f"Battery health {_num(ctx.health)} %",
            f"Below {_num(health_pct)} % it holds noticeably less. Times on this "
            "page already allow for it.",
        )

    la = ctx.last_nobody_answered
    if la is not None and timedelta(0) <= now - la < NOBODY_ANSWERED_FOR:
        detail = f"At {_hm(la)} the question went unanswered"
        if ctx.answer_timeout_min is not None:
            detail += f" for {ctx.answer_timeout_min} min"
        detail += ", so AC turned off and Home Assistant went off with it."
        if ctx.power_back_at is not None:
            detail += f" The power came back at {_hm(ctx.power_back_at)}."
        detail += " Clears itself after a day."
        add(
            "nobody_answered",
            "info",
            "Last outage: nobody answered, AC was turned off",
            detail,
            la,
        )

    return out
