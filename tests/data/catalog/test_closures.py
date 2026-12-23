"""The closure calendar, held to the record it claims to state.

`fixtures/us_equity_sessions.txt` is a vendor's measurement and the exchanges' published
schedule, both recorded verbatim with the requests that produced them. The calendar is a
claim about a market, so it is checked against that record day by day and in both
directions — every weekday the record shows closed is closed, and every other weekday of
the span is open — because a day called closed that was open would let a snapshot pin a
hole, and a day called open that was closed only costs a refusal.

`fixtures/us_equity_early_closes.txt` is the same kind of record for the session's close: the
sessions 1m bars measured closing early, how far apart they fell from a full day, the series
and requests that measured each span, and the exchanges' published list. The early closes are
held to it day by day, and to the exchanges' published rule, in both directions.

`fixtures/us_equity_night_sessions.txt` is the record of the night session: the trade dates 1m
bars measured it on, either side of the first, and the exchange's holiday examples.
"""

from __future__ import annotations

import copy
import csv
import io
import pickle
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from nautilus_trader.test_kit.providers import TestInstrumentProvider

from kanso.data import closures
from tests.data.catalog.conftest import equity

RECORD = Path(__file__).parent / "fixtures" / "us_equity_sessions.txt"
EARLY = Path(__file__).parent / "fixtures" / "us_equity_early_closes.txt"
NIGHTS = Path(__file__).parent / "fixtures" / "us_equity_night_sessions.txt"
DAY = timedelta(days=1)
NEW_YORK = ZoneInfo("America/New_York")
LATE_SHARE_CUT = 0.10
"""Under this share of a session's volume after 13:15, a liquid series calls it early."""

EXCEPTIONS = {date(2003, 12, 26)}
"""The early closes no standing rule names: the Friday after Christmas 2003."""


def sections() -> tuple[dict[str, str], list[dict[str, str]]]:
    """The record's two answers: the session breaks, and the published schedule's rows."""
    text = RECORD.read_text(encoding="utf-8")
    sessions = text.split("[sessions]\n")[1].split("\n\n[upcoming]\n")[0]
    upcoming = text.split("[upcoming]\n")[1]
    [measured] = list(csv.DictReader(io.StringIO(sessions)))
    return measured, list(csv.DictReader(io.StringIO(upcoming)))


def days(first: date, last: date) -> list[date]:
    return [first + DAY * n for n in range((last - first).days + 1)]


def measured_closures(measured: dict[str, str]) -> set[date]:
    """The weekdays strictly inside each break between two consecutive sessions."""
    closed: set[date] = set()
    for pair in measured["breaks"].split():
        before, after = (date.fromisoformat(end) for end in pair.split(">"))
        closed |= {day for day in days(before + DAY, after - DAY) if day.weekday() < 5}
    return closed


def test_the_record_is_the_one_its_header_describes() -> None:
    """213 breaks holding 215 closures, and exactly as many weekday sessions as bars."""
    measured, _ = sections()
    closed = measured_closures(measured)
    first, last = date.fromisoformat(measured["first"]), date.fromisoformat(measured["last"])
    weekdays = [day for day in days(first, last) if day.weekday() < 5]

    assert len(measured["breaks"].split()) == 213
    assert len(closed) == 215
    assert len(weekdays) - len(closed) == int(measured["sessions"]) == 5798


def test_every_measured_day_is_closed_exactly_when_the_market_did_not_open() -> None:
    measured, _ = sections()
    closed = measured_closures(measured)
    first, last = date.fromisoformat(measured["first"]), date.fromisoformat(measured["last"])

    wrong = [
        day
        for day in days(first, last)
        if closures.US_EQUITY.closed(day) != (day.weekday() >= 5 or day in closed)
    ]

    assert first == closures.US_EQUITY.first
    assert wrong == []


def test_the_published_schedule_is_on_file_to_its_last_closure() -> None:
    """An early close is a session, and every weekday the schedule does not close is open."""
    measured, published = sections()
    after = date.fromisoformat(measured["last"])
    closed = {date.fromisoformat(row["date"]) for row in published if row["status"] == "closed"}
    early = {date.fromisoformat(row["date"]) for row in published if row["status"] == "early-close"}

    wrong = [
        day
        for day in days(after + DAY, closures.US_EQUITY.last)
        if closures.US_EQUITY.closed(day) != (day.weekday() >= 5 or day in closed)
    ]

    assert closures.US_EQUITY.last == max(closed)
    assert early and not any(closures.US_EQUITY.closed(day) for day in early)
    assert wrong == []


def test_nothing_is_closed_outside_the_span_on_file() -> None:
    """Past either end the calendar knows nothing, so it excuses nothing, weekends included."""
    before = closures.US_EQUITY.first - DAY * 4
    beyond = closures.US_EQUITY.last + DAY * 5

    assert before.weekday() >= 5 and beyond.weekday() >= 5
    assert not closures.US_EQUITY.closed(before)
    assert not closures.US_EQUITY.closed(beyond)


def test_every_row_of_the_table_is_a_weekday_inside_its_span() -> None:
    table = closures.US_EQUITY.closures

    assert len(table) == 225
    assert all(day.weekday() < 5 for day in table)
    assert min(table) >= closures.US_EQUITY.first
    assert max(table) == closures.US_EQUITY.last


def easter(year: int) -> date:
    """Easter Sunday of the Gregorian calendar (the anonymous Gregorian computus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    weekday = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * weekday) // 451
    month, day = divmod(h + weekday - 7 * m + 114, 31)
    return date(year, month, day + 1)


def nth_monday(year: int, month: int, n: int) -> date:
    """The `n`-th Monday of a month, the last where `n` is -1."""
    if n < 0:
        after = date(year + month // 12, month % 12 + 1, 1)
        return after - DAY * (after.weekday() or 7)
    first = date(year, month, 1)
    return first + DAY * ((7 - first.weekday()) % 7 + 7 * (n - 1))


def observed(day: date) -> date:
    """A holiday moved to the Friday before when it falls on a Saturday, the Monday after on a
    Sunday."""
    return day + DAY * {5: -1, 6: 1}.get(day.weekday(), 0)


def holidays(first: date, last: date) -> set[date]:
    """The closures the exchanges' standing rule names from `first` to `last`."""
    named: set[date] = set()
    for year in range(first.year, last.year + 1):
        november = date(year, 11, 1)
        new_year = date(year, 1, 1)
        named |= {
            nth_monday(year, 1, 3),
            nth_monday(year, 2, 3),
            easter(year) - DAY * 2,
            nth_monday(year, 5, -1),
            observed(date(year, 7, 4)),
            nth_monday(year, 9, 1),
            november + DAY * ((3 - november.weekday()) % 7 + 21),
            observed(date(year, 12, 25)),
        }
        if new_year.weekday() != 5:  # New Year's Day on a Saturday closes nothing
            named.add(observed(new_year))
        if year >= 2022:
            named.add(observed(date(year, 6, 19)))
    return {day for day in named if first <= day <= last}


def test_every_closure_is_one_the_exchanges_rule_names_or_one_they_ordered() -> None:
    """The rule names every closure but the six days closed by order, and every rule day of the
    span is a closure; `ordered` holds those six and the one early close no rule names, and a
    decision outside the rule only ever closed a session or shortened one."""
    calendar = closures.US_EQUITY
    named = holidays(calendar.first, calendar.last)
    by_order = {
        date(2004, 6, 11),
        date(2007, 1, 2),
        date(2012, 10, 29),
        date(2012, 10, 30),
        date(2018, 12, 5),
        date(2025, 1, 9),
    }

    assert calendar.closures - named == by_order
    assert named <= calendar.closures
    assert calendar.ordered == by_order | EXCEPTIONS
    assert calendar.ordered <= calendar.closures | set(calendar.early_closes)
    assert easter(2018) == date(2018, 4, 1) and easter(2025) == date(2025, 4, 20)


@pytest.mark.parametrize(
    ("day", "closing"),
    [
        (date(2018, 12, 5), time(16)),
        (date(2012, 10, 30), time(16)),
        (date(2003, 12, 26), time(16)),
        (date(2024, 11, 29), time(13)),
        (date(2024, 3, 4), time(16)),
    ],
)
def test_ahead_of_an_order_the_day_it_closed_or_shortened_is_a_full_session(
    day: date, closing: time
) -> None:
    """Read in advance, a day closed by order and the early close no rule names are full
    sessions, and every other session is as it happened."""
    calendar = closures.US_EQUITY

    assert not calendar.closed_in_advance(day)
    assert calendar.close_in_advance(day) == datetime.combine(day, closing, NEW_YORK)


@pytest.mark.parametrize(
    "day", [date(2024, 11, 28), date(2018, 12, 8), date(2003, 9, 9), date(2027, 9, 7)]
)
def test_ahead_of_it_a_holiday_or_a_weekend_is_closed_and_past_the_span_nothing_is(
    day: date,
) -> None:
    calendar = closures.US_EQUITY
    inside = calendar.first <= day <= calendar.last

    assert calendar.closed_in_advance(day) is inside
    assert calendar.close_in_advance(day) is None


def test_every_session_closes_in_advance_as_it_closed_but_the_ordered_one() -> None:
    first, last = closures.US_EQUITY.first, closures.US_EQUITY.last
    moved = [
        day
        for day in open_days(first, last)
        if closures.US_EQUITY.close_in_advance(day) != closures.US_EQUITY.close_at(day)
    ]

    assert moved == [date(2003, 12, 26)]


def test_an_equity_reads_the_us_calendar_whatever_its_venue_is_spelled() -> None:
    """The venue is the operator's to spell, so the calendar is found by the asset class."""
    sunday = date(2021, 4, 18)
    found = closures.by_instrument([equity("SOXL.ARCA"), equity("SOXL.ARCX")])

    assert set(found) == {"SOXL.ARCA", "SOXL.ARCX"}
    assert all(closed(sunday) for closed in found.values())
    assert closures.calendar("EQUITY", "ARCA") is closures.US_EQUITY
    assert closures.calendar_of(equity("SOXL.ARCX")) is closures.US_EQUITY


def test_a_market_with_no_calendar_on_file_is_never_closed() -> None:
    pair = TestInstrumentProvider.default_fx_ccy("EUR/USD")
    [closed] = closures.by_instrument([pair]).values()

    assert closures.calendar("FX", "SIM") is None
    assert closures.calendar_of(pair) is None
    assert closures.closed_days("FX", "SIM") is closures.never
    assert not closed(date(2021, 4, 18))
    assert not closures.never(date(2021, 4, 18))


# -- the session's close ----------------------------------------------------------------


def blocks_of(record: Path) -> dict[str, list[dict[str, str]]]:
    """A record's blocks by name, each its CSV rows; a block opens on a line that is its name
    in brackets, which no comment line is."""
    text = record.read_text(encoding="utf-8")
    blocks: dict[str, list[dict[str, str]]] = {}
    for chunk in text.split("\n[")[1:]:
        name, body = chunk.split("]\n", 1)
        blocks[name] = list(csv.DictReader(io.StringIO(body.strip() + "\n")))
    return blocks


def open_days(first: date, last: date) -> list[date]:
    return [day for day in days(first, last) if not closures.US_EQUITY.closed(day)]


def rule_days(first: date, last: date) -> set[date]:
    """The early closes the exchanges' standing rule names from `first` to `last`: the day
    after Thanksgiving, Christmas Eve and July 3, each where it is a session."""
    named: set[date] = set()
    for year in range(first.year, last.year + 1):
        november = date(year, 11, 1)
        thanksgiving = november + DAY * ((3 - november.weekday()) % 7 + 21)
        named |= {thanksgiving + DAY, date(year, 12, 24), date(year, 7, 3)}
    return {day for day in named if first <= day <= last and not closures.US_EQUITY.closed(day)}


def measured_span(blocks: dict[str, list[dict[str, str]]]) -> tuple[date, date]:
    spans = blocks["spans"]
    return date.fromisoformat(spans[0]["first"]), date.fromisoformat(spans[-1]["last"])


def test_the_early_close_record_is_the_one_its_header_describes() -> None:
    """Five spans read every session the calendar opens but the eleven no 1m series was held
    for, each early close by its span's rule, with a gap between the two kinds of session:
    an early close's side summarises its rows, and a full day's names a full day it fell on."""
    blocks = blocks_of(EARLY)
    unmeasured = [date.fromisoformat(row["date"]) for row in blocks["unmeasured"]]
    first, last = measured_span(blocks)
    read: list[date] = []
    for span in blocks["spans"]:
        start, end = date.fromisoformat(span["first"]), date.fromisoformat(span["last"])
        rows = [
            row for row in blocks["measured"] if start <= date.fromisoformat(row["date"]) <= end
        ]
        full = set(open_days(start, end)) - set(closures.US_EQUITY.early_closes)
        assert int(span["sessions"]) == len(open_days(start, end))
        assert int(span["early"]) == len(rows)
        assert {row["series"] for row in rows} == {span["series"]}
        assert span["early_late_share_max"] == max(row["late_share"] for row in rows)
        assert span["early_last_bar_max"] == max(row["last_bar_0930_1600"] for row in rows)
        assert date.fromisoformat(span["full_late_share_min_on"]) in full
        assert date.fromisoformat(span["full_last_bar_min_on"]) in full
        for row in rows:
            am, late = float(row["volume_0930_1300"]), float(row["volume_1315_1600"])
            assert float(row["late_share"]) == round(late / (am + late), 4)
            if span["rule"] == "late_share":
                assert late / (am + late) < LATE_SHARE_CUT
            else:
                assert span["rule"] == "no_late_bar" and late == 0
                assert row["last_bar_0930_1600"] <= "13:15", "no bar opened from 13:15"
        if span["rule"] == "late_share":
            assert float(span["early_late_share_max"]) < LATE_SHARE_CUT
            assert float(span["full_late_share_min"]) > LATE_SHARE_CUT
        else:
            assert span["early_last_bar_max"] <= "13:15" < span["full_last_bar_min"]
        read += open_days(start, end)

    assert (first, last) == (closures.US_EQUITY.first, date(2026, 12, 11))
    assert len(unmeasured) == 11
    assert sorted(read + unmeasured) == open_days(first, last)
    assert len(blocks["measured"]) == 50


def test_every_early_close_on_file_was_measured_or_published() -> None:
    """To the end of the measurement the early closes are the sessions measured, after it the
    exchanges' published list to the end of the span, each at the close it was found at."""
    blocks = blocks_of(EARLY)
    _, last = measured_span(blocks)
    measured = {date.fromisoformat(row["date"]): time(13) for row in blocks["measured"]}
    published = {
        date.fromisoformat(row["date"]): datetime.fromisoformat(row["close"])
        .astimezone(NEW_YORK)
        .time()
        for row in blocks["upcoming"]
        if row["status"] == "early-close"
    }
    on_file = dict(closures.US_EQUITY.early_closes)

    assert {day: at for day, at in on_file.items() if day <= last} == measured
    assert {day: at for day, at in on_file.items() if day > last} == {
        day: at for day, at in published.items() if last < day <= closures.US_EQUITY.last
    }
    assert min(on_file) >= closures.US_EQUITY.first
    assert max(on_file) <= closures.US_EQUITY.last
    assert not any(closures.US_EQUITY.closed(day) for day in on_file)


def test_every_early_close_is_one_the_exchanges_rule_names() -> None:
    """Each early close is a rule day or the one exception, every rule day is one, and no
    session the measurement could not see is a rule day it would have to have seen."""
    blocks = blocks_of(EARLY)
    unmeasured = {date.fromisoformat(row["date"]) for row in blocks["unmeasured"]}
    span = (closures.US_EQUITY.first, closures.US_EQUITY.last)

    assert set(closures.US_EQUITY.early_closes) == rule_days(*span) | EXCEPTIONS
    assert not unmeasured & rule_days(*span)
    assert date(2026, 7, 3) not in rule_days(*span), "a July 3 the market is closed is no rule day"
    assert date(2021, 11, 26) in rule_days(*span)


@pytest.mark.parametrize(
    ("day", "closing"),
    [
        (date(2024, 3, 4), datetime(2024, 3, 4, 21, tzinfo=ZoneInfo("UTC"))),
        (date(2024, 7, 1), datetime(2024, 7, 1, 20, tzinfo=ZoneInfo("UTC"))),
        (date(2025, 11, 28), datetime(2025, 11, 28, 18, tzinfo=ZoneInfo("UTC"))),
        (date(2024, 7, 3), datetime(2024, 7, 3, 17, tzinfo=ZoneInfo("UTC"))),
    ],
)
def test_a_session_closes_at_16_00_new_york_or_13_00_on_an_early_close(
    day: date, closing: datetime
) -> None:
    """The close is a New York instant, so its UTC hour moves with daylight saving."""
    found = closures.US_EQUITY.close_at(day)

    assert found == closing
    assert found is not None and found.tzinfo == NEW_YORK


def test_every_full_day_of_the_span_closes_at_16_00() -> None:
    first, last = closures.US_EQUITY.first, closures.US_EQUITY.last
    wrong = [
        day
        for day in open_days(first, last)
        if day not in closures.US_EQUITY.early_closes
        and closures.US_EQUITY.close_at(day) != datetime.combine(day, time(16), NEW_YORK)
    ]

    assert closures.US_EQUITY.hours == (time(9, 30), time(16))
    assert wrong == []


@pytest.mark.parametrize(
    "day",
    [
        date(2003, 9, 9),
        date(2027, 9, 7),
        date(2025, 12, 25),
        date(2025, 11, 29),
    ],
)
def test_close_at_has_no_answer_outside_the_span_or_on_a_closed_day(day: date) -> None:
    """Exact or nothing: a weekday either side of the span, a holiday and a Saturday."""
    assert closures.US_EQUITY.close_at(day) is None


def test_a_calendar_without_hours_times_no_close() -> None:
    saturdays = closures.Calendar(
        authority="a market closed on Saturdays",
        zone="UTC",
        first=date(2024, 1, 1),
        last=date(2024, 12, 31),
        weekend=frozenset({5}),
        closures=frozenset(),
    )

    assert saturdays.hours is None
    assert dict(saturdays.early_closes) == {}
    assert saturdays.close_at(date(2024, 3, 4)) is None
    assert saturdays.nights is None and saturdays.night_before(date(2024, 3, 4)) is None
    assert saturdays.extended is None
    assert saturdays.ordered == frozenset() and saturdays.close_in_advance(date(2024, 3, 4)) is None


# -- the night session -------------------------------------------------------------------


def test_every_measured_trade_date_opened_where_the_calendar_opens_it() -> None:
    """A date whose bars began the evening before has a night opening at that bar, to the
    minute, and one whose bars began at 04:00 has none; a night holds 420 one-minute bars."""
    rows = blocks_of(NIGHTS)["measured"]

    wrong = [
        row
        for row in rows
        if closures.US_EQUITY.night_before(date.fromisoformat(row["trade_date"]))
        != (
            datetime.fromisoformat(row["first_bar"]).replace(tzinfo=NEW_YORK)
            if int(row["night"])
            else None
        )
    ]

    assert wrong == []
    nights = [row for row in rows if int(row["night"])]
    assert (len(rows), len(nights)) == (25, 11)
    assert {int(row["night"]) for row in nights} == {420}
    assert closures.US_EQUITY.nights == (date.fromisoformat(nights[0]["trade_date"]), time(21))


def test_the_hours_around_the_regular_ones_are_those_a_whole_trade_date_was_measured_at() -> None:
    """A date with no night before it began at the first of `extended` and held at most a bar a
    minute to the second; a night adds its own bars to as many."""
    rows = blocks_of(NIGHTS)["measured"]
    calendar = closures.US_EQUITY

    assert calendar.extended is not None and calendar.hours is not None
    starts, ends = calendar.extended
    begun = {datetime.fromisoformat(row["first_bar"]).time() for row in rows if row["night"] == "0"}
    held = max(int(row["bars"]) - int(row["night"]) for row in rows)
    assert begun == {starts}
    assert held == (ends.hour - starts.hour) * 60 and ends.minute == starts.minute == 0
    assert starts < calendar.hours[0] < calendar.hours[1] < ends
    (early,) = (
        row for row in rows if date.fromisoformat(row["trade_date"]) in calendar.early_closes
    )
    assert int(early["bars"]) == (17 - starts.hour) * 60


def test_an_evening_the_source_printed_nothing_on_opens_no_night() -> None:
    """The Friday evening and the Tuesday before the first night held no bar, and the Sunday and
    the Thursday held a whole night."""
    rows = blocks_of(NIGHTS)["probed"]
    opened = {
        date.fromisoformat(row["evening"]): closures.US_EQUITY.night_before(
            date.fromisoformat(row["evening"]) + DAY
        )
        for row in rows
    }

    assert {day.weekday() for day in opened} == {1, 3, 4, 6}
    assert {day: at is not None for day, at in opened.items()} == {
        date.fromisoformat(row["evening"]): row["night"] == "420" for row in rows
    }


def test_after_a_holiday_the_night_opens_on_the_evening_the_exchange_published() -> None:
    """From the holiday's eve to the day that trades next no other night opens, so the first
    after a Friday or a Monday holiday is the published one."""
    for row in blocks_of(NIGHTS)["published"]:
        holiday, trades = date.fromisoformat(row["holiday"]), date.fromisoformat(row["trades"])
        resumes = datetime.fromisoformat(row["resumes"]).replace(tzinfo=NEW_YORK)

        assert closures.US_EQUITY.closed(holiday)
        assert closures.US_EQUITY.night_before(trades) == resumes
        assert [
            day for day in days(holiday, trades - DAY) if closures.US_EQUITY.night_before(day)
        ] == []


def test_a_night_opens_before_every_day_the_market_trades_from_the_first_and_no_other() -> None:
    calendar = closures.US_EQUITY
    first = date(2026, 12, 7)
    wrong = [
        day
        for day in days(first - DAY * 30, calendar.last + DAY * 5)
        if (calendar.night_before(day) is not None)
        != (first <= day <= calendar.last and not calendar.closed(day))
    ]

    assert wrong == []


def test_a_calendar_survives_a_pickle_and_a_deep_copy() -> None:
    """What crosses to a child process crosses whole: the calendar, its early closes, and the
    bound `closed` a caller is handed for it."""
    closed = closures.closed_days("EQUITY", "XNAS")
    revived = pickle.loads(pickle.dumps(closures.US_EQUITY))

    assert revived == closures.US_EQUITY
    assert hash(revived) == hash(closures.US_EQUITY)
    assert revived.close_at(date(2024, 11, 29)) == closures.US_EQUITY.close_at(date(2024, 11, 29))
    assert copy.deepcopy(closures.US_EQUITY) == closures.US_EQUITY
    assert revived.ordered == closures.US_EQUITY.ordered and revived.ordered
    assert revived.night_before(date(2026, 12, 7)) == closures.US_EQUITY.night_before(
        date(2026, 12, 7)
    )
    assert pickle.loads(pickle.dumps(closed))(date(2024, 11, 28))
