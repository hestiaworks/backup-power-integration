"""Parsing the Volynoblenergo schedule pages (fixtures are real captures)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from custom_components.backup_power.volyn import (
    Row,
    house_items,
    match_rows,
    normalise_house,
    parse_offered_dates,
    parse_rows,
    parse_updated_at,
    windows_for,
)

FIX = Path(__file__).parent / "fixtures"
FORM = (FIX / "volyn_form.html").read_text(encoding="utf-8")
RESULTS = (FIX / "volyn_results.html").read_text(encoding="utf-8")
NO_ROWS = (FIX / "volyn_no_rows.html").read_text(encoding="utf-8")
UTC = timezone.utc
DAY = date(2026, 12, 2)


def _row(queue, windows, houses="1", day=DAY):
    return Row(street="Тестова", houses=houses, queue=queue, day=day, windows=windows)


def test_offered_dates_from_form():
    assert parse_offered_dates(FORM) == [date(2026, 12, 2), date(2026, 12, 3)]


def test_updated_at():
    assert parse_updated_at(RESULTS) == datetime(2026, 12, 2, 16, 0)
    assert parse_updated_at("<p>nothing</p>") is None


def test_rows_columns():
    rows = parse_rows(RESULTS)
    assert rows and len(rows) > 10
    first = rows[0]
    assert first.street == "Ковельська"
    assert first.queue == "2.2"
    assert first.day == DAY
    assert first.windows == ((time(8, 0), time(9, 0)), (time(19, 30), time(21, 0)))
    assert {r.queue for r in rows} >= {"2.2", "3.1"}


def test_no_rows_page_is_empty_list():
    assert parse_rows(NO_ROWS) == []


def test_page_without_filter_banner_is_none():
    assert parse_rows(FORM) is None


def test_house_normalisation():
    assert normalise_house("14 A") == normalise_house("14а") == normalise_house("14А")


def test_range_item():
    items = house_items("12, 14-16")
    assert {"12", "14", "16", "14-16"} <= items
    assert "15" not in items


def test_odd_items_never_match_plain_number():
    rows = [_row("1.1", ((time(8), time(9)),), houses="8 пр.12, Глінки")]
    assert match_rows(rows, "8") == []
    assert match_rows(rows, "12") == []
    assert match_rows([_row("1.1", ((time(8), time(9)),), houses="6, 8")], "6")


def test_match_rows_real_fixture():
    rows = parse_rows(RESULTS)
    hit = match_rows(rows, "101 А")
    assert hit and all(r.queue == "3.1" for r in hit)


def test_house_in_two_rows_two_queues_union():
    rows = [
        _row("2.1", ((time(8), time(11)),)),
        _row("1.1", ((time(10), time(12)),)),
    ]
    got = windows_for(rows, UTC)
    assert len(got) == 1
    assert got[0].start == datetime(2026, 12, 2, 8, tzinfo=UTC)
    assert got[0].end == datetime(2026, 12, 2, 12, tzinfo=UTC)
    assert got[0].queues == {"2.1", "1.1"}


def test_window_ending_2400_is_next_midnight():
    got = windows_for([_row("1.1", ((time(20, 0), None),))], UTC)
    assert got[0].end == datetime(2026, 12, 3, 0, 0, tzinfo=UTC)


def test_parse_2400_cell():
    html = (
        "<span>Фільтр: x</span><table><tr><td>Р</td></tr>"
        "<tr><td>Л</td><td>Луцьк</td><td>В</td><td>1</td><td>1.1</td>"
        "<td>2026-12-02</td><td>20:00-24:00<br></td></tr></table>"
    )
    rows = parse_rows(html)
    assert rows[0].windows == ((time(20, 0), None),)


def test_touching_windows_merge():
    rows = [
        _row("1.1", ((time(16, 0), time(19, 30)),)),
        _row("2.1", ((time(19, 30), time(22, 0)),)),
    ]
    got = windows_for(rows, UTC)
    assert len(got) == 1
    assert (got[0].start.time(), got[0].end.time()) == (time(16), time(22))
    assert got[0].queues == {"1.1", "2.1"}


def test_separate_windows_sorted_and_not_merged():
    rows = [_row("1.1", ((time(19, 30), time(21)), (time(8), time(9))))]
    got = windows_for(rows, UTC)
    assert [w.start.hour for w in got] == [8, 19]
    assert got[1].end - got[1].start == timedelta(minutes=90)


def _page(*data_rows, header=True, extra=""):
    head = (
        "<tr class='fw-bold'><td>Район</td><td>Нас. пункт</td><td>Вулиця</td>"
        "<td>Будинок</td><td>Черга</td><td>Дата<br>відключення</td>"
        "<td>Години<br>відключення</td></tr>"
        if header
        else ""
    )
    return f"<span>Фільтр: x</span><table>{head}{''.join(data_rows)}</table>{extra}"


def _data(hours="09:00-11:30<br>", extra_cell="", day="2026-12-02"):
    return (
        f"<tr><td>Луцький</td><td>Луцьк</td><td>В</td><td>1, 2</td>"
        f"<td>1.1</td>{extra_cell}<td>{day}</td><td>{hours}</td></tr>"
    )


def test_unparseable_hours_row_makes_page_invalid():
    assert parse_rows(_page(_data(), _data(hours="завтра"))) is None


def test_bad_date_row_makes_page_invalid():
    assert parse_rows(_page(_data(day="2026-13-45"))) is None


def test_extra_column_makes_page_invalid():
    assert parse_rows(_page(_data(extra_cell="<td>x</td>"))) is None


def test_en_dash_range_parses():
    for dash in ("–", "—", "-"):
        rows = parse_rows(_page(_data(hours=f"09:00{dash}11:30<br>")))
        assert rows[0].windows == ((time(9), time(11, 30)),)


def test_not_found_message_is_empty_list():
    html = "<span>Фільтр: x</span><p>Вибраної адреси у графіках не знайдено.</p>"
    assert parse_rows(html) == []


def test_banner_without_table_or_message_is_none():
    assert parse_rows("<span>Фільтр: x</span><p>oops</p>") is None


def test_header_only_table_is_empty_list():
    assert parse_rows(_page()) == []


def test_cross_street_numbers_never_match():
    rows = parse_rows(RESULTS)
    first = rows[0]
    assert first.houses.startswith("-Богдана")
    assert first not in match_rows(rows, "4")
    assert first not in match_rows(rows, "12")


def test_items_before_cross_street_still_match():
    rows = [_row("1.1", ((time(8), time(9)),), houses="5, - Глінки, 7")]
    assert match_rows(rows, "5") == rows
    assert match_rows(rows, "7") == []
    assert house_items("5, -Глінки, 7") == {"5"}


def test_rows_of_another_street_are_left_out_when_the_site_returns_several():
    ours = Row(street="вул. Ковельська", houses="12", queue="1.1", day=DAY, windows=((time(8), time(9)),))
    other = Row(street="Ковельський пров.", houses="12", queue="4.2", day=DAY, windows=((time(10), time(11)),))
    assert match_rows([ours, other], "12", "Ковельська") == [ours]
    assert match_rows([ours, other], "12", "ковельська ") == [ours]
    assert match_rows([ours, other], "12") == [ours, other]  # no street given: as before


def test_one_street_in_the_rows_is_kept_whatever_it_is_called():
    row = Row(street="Ковельська", houses="12", queue="1.1", day=DAY, windows=((time(8), time(9)),))
    assert match_rows([row], "12", "вулиця Ковельська") == [row]
