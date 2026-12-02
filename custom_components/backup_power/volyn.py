"""Parse Volynoblenergo outage-schedule pages. Pure: no Home Assistant imports."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from html.parser import HTMLParser

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UPDATED_RE = re.compile(r"Оновлено:\s*(\d{2})-(\d{2})-(\d{4})\s+(\d{1,2}):(\d{2})")
_RANGE_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*[-–—]\s*(\d{1,2}):(\d{2})$")
_HOUSE_RANGE_RE = re.compile(r"^(\d+)-(\d+)$")
_BANNER = "Фільтр:"
_NOT_FOUND = "Вибраної адреси у графіках не знайдено"

# Latin letters that look like Cyrillic ones, applied after casefold.
_LOOKALIKE = str.maketrans("abcehikmoptx", "авсенікмортх")


@dataclass(frozen=True)
class Row:
    street: str
    houses: str
    queue: str
    day: date
    # End None means 24:00 (midnight at the end of ``day``).
    windows: tuple[tuple[time, time | None], ...]


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    queues: frozenset[str]


class _DateSelect(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in = False
        self.dates: list[date] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "select":
            self._in = a.get("name") == "formGpvDate"
        elif tag == "option" and self._in:
            v = (a.get("value") or "").strip()
            if _DATE_RE.match(v):
                try:
                    self.dates.append(date.fromisoformat(v))
                except ValueError:
                    pass

    def handle_endtag(self, tag):
        if tag == "select":
            self._in = False


class _Tables(HTMLParser):
    """Collect every table row as a list of cells; <br> inside a cell becomes a newline."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.headers: list[bool] = []  # parallel to rows: first row of its table
        self._first = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._first = True
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append("\n")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def _close_cell(self):
        if self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell))
        self._cell = None

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self._close_cell()
        elif tag == "tr":
            self._close_cell()
            if self._row is not None:
                self.rows.append(self._row)
                self.headers.append(self._first)
                self._first = False
            self._row = None


def parse_offered_dates(html: str) -> list[date]:
    p = _DateSelect()
    p.feed(html)
    return p.dates


def parse_updated_at(html: str) -> datetime | None:
    m = _UPDATED_RE.search(html)
    if not m:
        return None
    d, mo, y, h, mi = (int(x) for x in m.groups())
    try:
        return datetime(y, mo, d, h, mi)
    except ValueError:
        return None


def _parse_ranges(cell: str) -> tuple[tuple[time, time | None], ...] | None:
    out: list[tuple[time, time | None]] = []
    for part in cell.split("\n"):
        part = part.strip()
        if not part:
            continue
        m = _RANGE_RE.match(part)
        if not m:
            return None
        h1, m1, h2, m2 = (int(x) for x in m.groups())
        if h1 > 23 or m1 > 59 or m2 > 59:
            return None
        if (h2, m2) == (24, 0):
            end: time | None = None
        elif h2 > 23:
            return None
        else:
            end = time(h2, m2)
        out.append((time(h1, m1), end))
    return tuple(out) if out else None


def parse_rows(html: str) -> list[Row] | None:
    """Rows of a result page; [] for a valid search with no match; None if not a result page.

    A result page carries the "Фільтр:" banner. Its absence means the site answered
    with something else (no session, changed layout), which is a failure, not "no outages".
    """
    if _BANNER not in html:
        return None
    p = _Tables()
    p.feed(html)
    rows: list[Row] = []
    saw_header = False
    for cells, is_header in zip(p.rows, p.headers):
        has_date = any(_DATE_RE.match(c.strip()) for c in cells)
        if is_header and not has_date:
            saw_header = True
            continue
        if not has_date and len(cells) < 6:
            continue  # layout row, not data
        # Anything data-looking must parse, or the page is not trustworthy.
        if len(cells) != 7 or not _DATE_RE.match(cells[5].strip()):
            return None
        try:
            day = date.fromisoformat(cells[5].strip())
        except ValueError:
            return None
        windows = _parse_ranges(cells[6])
        if windows is None:
            return None
        rows.append(
            Row(
                street=cells[2].strip(),
                houses=cells[3].strip(),
                queue=cells[4].strip(),
                day=day,
                windows=windows,
            )
        )
    if rows or saw_header or _NOT_FOUND in html:
        return rows
    return None


def normalise_house(s: str) -> str:
    return "".join(s.casefold().split()).translate(_LOOKALIKE)


def house_items(cell: str) -> set[str]:
    items: set[str] = set()
    for part in cell.split(","):
        n = normalise_house(part)
        if not n:
            continue
        if n.startswith("-"):
            # "-Street, 12, 4": this item and the rest belong to a cross street.
            break
        items.add(n)
        m = _HOUSE_RANGE_RE.match(n)
        if m:
            items.update(m.groups())
    return items


_STREET_WORDS = {"вул", "вулиця", "пров", "провулок", "просп", "проспект", "пр", "пл", "площа",
                 "бульв", "бульвар", "б-р", "туп", "тупик", "проїзд", "узвіз", "шосе"}


def normalise_street(s: str) -> str:
    """"вул. Ковельська" and "ковельська " are one street; "Ковельський пров." is another."""
    words = re.split(r"[\s.,]+", s.casefold().translate(_LOOKALIKE))
    return " ".join(w for w in words if w and w not in _STREET_WORDS)


def match_rows(rows: list[Row], house: str, street: str | None = None) -> list[Row]:
    """Rows listing `house`. Should they name more than one street (the site matches
    streets loosely), only those of `street` are kept, if any is."""
    want = normalise_house(house)
    if not want:
        return []
    hit = [r for r in rows if want in house_items(r.houses)]
    if street and len({normalise_street(r.street) for r in hit}) > 1:
        ours = [r for r in hit if normalise_street(r.street) == normalise_street(street)]
        if ours:
            hit = ours
    return hit


def windows_for(rows: list[Row], tz: tzinfo) -> list[Window]:
    spans: list[tuple[datetime, datetime, str]] = []
    for r in rows:
        for s, e in r.windows:
            start = datetime.combine(r.day, s, tzinfo=tz)
            if e is None:
                end = datetime.combine(r.day + timedelta(days=1), time(0), tzinfo=tz)
            else:
                end = datetime.combine(r.day, e, tzinfo=tz)
                if end <= start:
                    end += timedelta(days=1)
            spans.append((start, end, r.queue))
    spans.sort(key=lambda x: (x[0], x[1]))
    out: list[Window] = []
    cur_s = cur_e = None
    queues: set[str] = set()
    for start, end, q in spans:
        if cur_s is not None and start <= cur_e:
            cur_e = max(cur_e, end)
            queues.add(q)
            continue
        if cur_s is not None:
            out.append(Window(cur_s, cur_e, frozenset(queues)))
        cur_s, cur_e, queues = start, end, {q}
    if cur_s is not None:
        out.append(Window(cur_s, cur_e, frozenset(queues)))
    return out
