"""The New York clock, held to a daylight-saving rule written out by hand.

Since 2007 New York keeps Eastern Daylight Time, UTC-4, from 02:00 on the second Sunday of
March, which is 07:00 UTC, to 02:00 on the first Sunday of November, which is 06:00 UTC, and
Eastern Standard Time, UTC-5, for the rest of the year. `wall` below applies that rule with
integer arithmetic and no zone database, and every function of `kanso.nautilus.clock` is
held to it at instants from 2007 to 2027.
"""

from __future__ import annotations

import zoneinfo
from datetime import date, timedelta, tzinfo
from typing import Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from kanso.criteria.run import midnight_ns
from kanso.data.closures import US_EQUITY, US_EQUITY_CLOSURES, closed_days
from kanso.errors import ValidationError
from kanso.nautilus import clock, strategy
from kanso.nautilus.backtest import RunRequest
from kanso.nautilus.clock import (
    Session,
    minute_of,
    segment_of,
    session_of,
    week_closing,
    week_opening,
)
from tests.nautilus.backtest.conftest import hypothesis as a_hypothesis

NS = 1_000_000_000
HOUR = 3_600
DAY = 86_400
EPOCH = date(1970, 1, 1)
MONDAY = 0
SUNDAY = 6
FOUR_AM = 4 * 60
"""The opening the weekly target is stated at: Monday, 04:00 New York."""


def second_sunday_of_march(year: int) -> date:
    first = date(year, 3, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7)


def first_sunday_of_november(year: int) -> date:
    first = date(year, 11, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7)


def utc(day: date, hour: int, minute: int = 0) -> int:
    """An instant written on the UTC clock, in nanoseconds; an hour past 23 runs on."""
    return ((day - EPOCH).days * DAY + hour * HOUR + minute * 60) * NS


def offset(seconds: int) -> int:
    """New York's offset from UTC at a second since the epoch, by the rule since 2007."""
    year = (EPOCH + timedelta(days=seconds // DAY)).year
    starts = utc(second_sunday_of_march(year), 7) // NS
    ends = utc(first_sunday_of_november(year), 6) // NS
    return -4 * HOUR if starts <= seconds < ends else -5 * HOUR


def wall(ts_ns: int) -> tuple[date, int]:
    """The New York date, and the second of that day, the clock shows at an instant."""
    seconds = ts_ns // NS
    local = seconds + offset(seconds)
    return EPOCH + timedelta(days=local // DAY), local % DAY


def new_york(day: date, hour: int, minute: int = 0) -> int:
    """An instant written on the New York clock, at a reading the clock shows once."""
    local = (day - EPOCH).days * DAY + hour * HOUR + minute * 60
    for shift in (5 * HOUR, 4 * HOUR):
        if offset(local + shift) == -shift:
            return (local + shift) * NS
    raise AssertionError(f"{day} {hour:02}:{minute:02} is not one reading in New York")


def segment(second: int) -> str:
    """The segment a second of the New York day is in, written out."""
    if 4 * HOUR <= second < 9 * HOUR + 1800:
        return "pre"
    if 9 * HOUR + 1800 <= second < 16 * HOUR:
        return "rth"
    if 16 * HOUR <= second < 20 * HOUR:
        return "post"
    return "overnight"


FIRST = utc(date(2007, 1, 1), 0)
LAST = utc(date(2028, 1, 1), 0) - 1


@st.composite
def near_a_change(draw: Any) -> int:
    """An instant within two hours of one of New York's changes of clock, 2007 to 2027."""
    year = draw(st.integers(2007, 2027))
    change = draw(
        st.sampled_from(
            (utc(second_sunday_of_march(year), 7), utc(first_sunday_of_november(year), 6))
        )
    )
    return change + draw(st.integers(-2 * HOUR * NS, 2 * HOUR * NS))


@st.composite
def near_a_boundary(draw: Any) -> int:
    """An instant within a few nanoseconds of midnight, 04:00, 09:30, 16:00 or 20:00 in New
    York on a date from 2007 to 2027."""
    day = draw(st.dates(date(2007, 1, 1), date(2027, 12, 31)))
    hour, minute = draw(st.sampled_from(((0, 0), (4, 0), (9, 30), (16, 0), (20, 0))))
    return new_york(day, hour, minute) + draw(st.integers(-3, 3))


instants = st.one_of(st.integers(FIRST, LAST), near_a_change(), near_a_boundary())


# --- an instant, and the minute a point covers --------------------------------------


@given(instants)
def test_every_reading_is_the_one_the_rule_written_out_gives(ts_ns: int) -> None:
    """`segment_of` and `minute_of` read the instant; `session_of` the instant a nanosecond
    before it, on either side of every change of clock and at every edge of a segment."""
    day, second = wall(ts_ns)
    before_day, before = wall(ts_ns - 1)

    assert segment_of(ts_ns) == (segment(second), day)
    assert minute_of(ts_ns) == second // 60
    assert session_of(ts_ns) == Session(segment(before), before_day, before // 60)


WINTER = date(2024, 1, 2)
SUMMER = date(2024, 7, 2)


@pytest.mark.parametrize(("day", "behind"), [(WINTER, 5), (SUMMER, 4)])
@pytest.mark.parametrize(
    ("hour", "minute", "own", "covered"),
    [
        (4, 0, "pre", Session("overnight", WINTER, 239)),
        (9, 30, "rth", Session("pre", WINTER, 569)),
        (9, 31, "rth", Session("rth", WINTER, 570)),
        (16, 0, "post", Session("rth", WINTER, 959)),
        (16, 1, "post", Session("post", WINTER, 960)),
        (20, 0, "overnight", Session("post", WINTER, 1199)),
    ],
)
def test_a_bar_stamped_at_its_close_is_read_as_the_minute_it_covers(
    day: date, behind: int, hour: int, minute: int, own: str, covered: Session
) -> None:
    """The bar stamped 09:30 is the pre-market's last, 09:31 the first regular bar, 16:00 the
    last regular bar and 20:00 the post-market's last — in winter, when New York is five hours
    behind UTC, and in summer, when it is four. The instant itself is in the next segment."""
    stamp = utc(day, hour + behind, minute)

    assert session_of(stamp) == covered._replace(day=day)
    assert segment_of(stamp) == (own, day)
    assert minute_of(stamp) == hour * 60 + minute


def test_an_evening_point_keeps_its_session_s_date_and_a_daily_bar_its_last_minute() -> None:
    """20:30 in New York on a winter Tuesday is 01:30 UTC on Wednesday; a daily bar is stamped
    at the next New York midnight, and covers its session's last minute."""
    assert session_of(utc(WINTER, 25, 30)) == Session("overnight", WINTER, 1229)
    assert session_of(new_york(WINTER + timedelta(days=1), 0)) == Session("overnight", WINTER, 1439)


def test_a_night_s_evening_and_a_daily_bar_stamped_at_its_opening_are_their_own_date_s() -> None:
    """From 2026-12-07 a US equity's daily bar is stamped at 21:00 on its own date, where the next
    day's night session opens: it covers 20:59 of its session's date. An evening point is read on
    the calendar's date, the Sunday's for Monday's night, never on the session's it runs into."""
    monday = date(2026, 12, 7)
    assert session_of(new_york(monday, 21)) == Session("overnight", monday, 1259)
    sunday = monday - timedelta(days=1)
    assert session_of(new_york(sunday, 21, 30)) == Session("overnight", sunday, 1289)
    assert session_of(new_york(monday, 3, 30)) == Session("overnight", monday, 209)


# --- weeks ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("instant", "opens", "next_opens"),
    [
        # The week that holds the change to daylight time is an hour short: it opens at
        # 04:00 EST, 09:00 UTC, and the next at 04:00 EDT, 08:00 UTC.
        (utc(date(2024, 3, 10), 12), utc(date(2024, 3, 4), 9), utc(date(2024, 3, 11), 8)),
        (utc(date(2024, 3, 11), 8) - 1, utc(date(2024, 3, 4), 9), utc(date(2024, 3, 11), 8)),
        (utc(date(2024, 3, 11), 8), utc(date(2024, 3, 11), 8), utc(date(2024, 3, 18), 8)),
        # The week that holds the change back is an hour long, and a Monday at 03:30 EST,
        # 08:30 UTC, which in the week before would have been past 04:00 EDT, is still in it.
        (utc(date(2024, 11, 3), 12), utc(date(2024, 10, 28), 8), utc(date(2024, 11, 4), 9)),
        (utc(date(2024, 11, 4), 8, 30), utc(date(2024, 10, 28), 8), utc(date(2024, 11, 4), 9)),
        (utc(date(2024, 11, 4), 9), utc(date(2024, 11, 4), 9), utc(date(2024, 11, 11), 9)),
    ],
)
def test_a_week_opens_at_monday_04_00_new_york_on_either_side_of_a_change(
    instant: int, opens: int, next_opens: int
) -> None:
    assert week_opening(instant, MONDAY, minute=FOUR_AM) == (opens, next_opens)


def test_the_minute_a_week_opens_at_is_named_at_every_call() -> None:
    """`minute` counts minutes past midnight, so a wall time written as hours and minutes —
    `400` for 04:00 — is read as 06:40 and moves every opening by 2 h 40 min. The argument is
    keyword-only, so a call that passes a wall time where the minute goes is refused rather
    than read."""
    instant = new_york(date(2024, 1, 9), 12)

    with pytest.raises(TypeError):
        week_opening(instant, MONDAY, 400)  # type: ignore[misc]
    assert week_opening(instant, MONDAY, minute=FOUR_AM)[0] == new_york(date(2024, 1, 8), 4)
    assert week_opening(instant, MONDAY, minute=400)[0] == new_york(date(2024, 1, 8), 6, 40)


@pytest.mark.parametrize(
    "weekday, minute, refused",
    [
        (7, FOUR_AM, "weekday 7 is not a weekday"),
        (-1, FOUR_AM, "weekday -1 is not a weekday"),
        (-7, FOUR_AM, "weekday -7 is not a weekday"),
        (MONDAY, -1, "minute -1 is not a minute of a day"),
        (MONDAY, 1440, "minute 1440 is not a minute of a day"),
        (MONDAY, 2359, "minute 2359 is not a minute of a day"),
    ],
)
def test_a_weekday_or_a_minute_out_of_range_is_refused(
    weekday: int, minute: int, refused: str
) -> None:
    """A weekday past Sunday would wrap onto Monday and a minute past 23:59 run onto the next
    day — `2359`, 23:59 written as hours and minutes, onto the next day's 15:19 — so either is
    refused rather than read as another opening."""
    instant = new_york(date(2024, 1, 9), 12)

    with pytest.raises(ValidationError, match=refused) as caught:
        week_opening(instant, weekday, minute=minute)
    assert caught.value.remedy
    assert week_opening(instant, SUNDAY, minute=1439)[0] == new_york(date(2024, 1, 7), 23, 59)


def test_a_closed_monday_opens_its_week_at_its_own_04_00() -> None:
    """2024-02-19, Washington's Birthday, opened no US equity venue; its week opened at 04:00
    on it all the same, and its first mark is Tuesday's. So does every closed Monday on file
    from 2007, the first year New York has kept its present rule."""
    closed = closed_days("EQUITY", "ARCX")
    holiday = date(2024, 2, 19)
    assert closed(holiday)

    tuesday_open = new_york(holiday + timedelta(days=1), 9, 31)
    assert week_opening(tuesday_open, MONDAY, minute=FOUR_AM) == (
        new_york(holiday, 4),
        new_york(holiday + timedelta(days=7), 4),
    )

    mondays = [
        day
        for year, days in US_EQUITY_CLOSURES.items()
        if year >= 2007
        for day in (date.fromisoformat(f"{year}-{month_day}") for month_day in days.split())
        if day.weekday() == MONDAY
    ]
    assert len(mondays) > 50
    for day in mondays:
        assert closed(day)
        assert week_opening(new_york(day, 12), MONDAY, minute=FOUR_AM)[0] == new_york(day, 4), day


@given(instants, st.integers(0, 6), st.integers(0, 1439))
def test_a_week_is_the_span_from_the_last_opening_to_the_next(
    ts_ns: int, weekday: int, minute: int
) -> None:
    """Each opening is the first instant the clock reads the weekday and the minute, or later
    — a reading a change of clock skips opens at the change, and one it repeats at its first
    instant — and the instant lies between the last opening and the next, seven dates on,
    whatever the weekday and the minute. The two openings name the same week from anywhere
    inside it."""
    opens, next_opens = week_opening(ts_ns, weekday, minute=minute)

    assert opens <= ts_ns < next_opens
    first, _ = wall(opens)
    assert first.weekday() == weekday
    for found, day in ((opens, first), (next_opens, first + timedelta(days=7))):
        assert found % NS == 0
        assert wall(found) >= (day, minute * 60)
        assert wall(found - NS) < (day, minute * 60)
    assert week_opening(opens, weekday, minute=minute) == (opens, next_opens)
    assert week_opening(next_opens - 1, weekday, minute=minute) == (opens, next_opens)


@given(instants, st.integers(0, 6), st.integers(0, 1439))
@example(utc(date(2024, 3, 10), 7), SUNDAY, 150)
@example(utc(date(2024, 3, 10), 7), SUNDAY, 120)
@example(utc(date(2024, 3, 10), 7), SUNDAY, 180)
@example(utc(date(2024, 11, 3), 6), SUNDAY, 90)
def test_a_week_closes_where_the_rule_it_opened_under_closes_it(
    ts_ns: int, weekday: int, minute: int
) -> None:
    """A week's close is read off its opening alone, and is the next opening of the rule the
    week opened under, whatever rule is read now: for every opening that reads the rule's
    minute, a reading a November change repeats among them. One a March change skips — a Sunday
    reading at or past 02:00 and before 03:00, and no other — opens at the change, reads 03:00,
    and closes at the next 03:00, which `hyp validate` refuses as an `opens`
    (`PeriodTarget.moved_on`)."""
    opens, next_opens = week_opening(ts_ns, weekday, minute=minute)

    if minute_of(opens) == minute:
        assert week_closing(opens) == next_opens
    else:
        assert weekday == SUNDAY and 2 * 60 <= minute < 3 * 60
        assert wall(opens)[1] == 3 * HOUR and wall(week_closing(opens))[1] == 3 * HOUR


def test_week_closing_states_the_openings_its_close_departs_from_the_rule_at() -> None:
    """The docstring once left a Sunday 02:00 out of the readings a March change skips, which
    opens at the change and closes an hour past the rule's next opening, as 02:30 does."""
    stated = " ".join((week_closing.__doc__ or "").split())
    assert "a Sunday opening a March change skips, at or past 02:00 and before 03:00" in stated


@given(st.integers(2007, 2027), st.integers(0, 6), st.integers(0, 1439))
@example(2024, MONDAY, FOUR_AM)
@example(2024, SUNDAY, 90)
@example(2024, SUNDAY, 120)
@example(2024, SUNDAY, 121)
@example(2024, SUNDAY, 150)
@example(2024, SUNDAY, 179)
@example(2024, SUNDAY, 180)
@example(2024, SUNDAY, 181)
def test_the_weeks_either_side_of_a_change_share_its_hour(
    year: int, weekday: int, minute: int
) -> None:
    """The two weeks either side of a change of clock are together an hour short in March and
    an hour long in November, and the week that holds the change carries the whole hour — for
    every opening but a Sunday one past 02:00 and no later than 03:00, which the March change
    skips or meets. Such an opening is the change itself, and the week before it is a minute
    short for each minute the opening is past 02:00: at 02:30 the two weeks are half an hour
    short each, and at 03:00 the week from the change is a full seven days."""
    week = 7 * DAY * NS
    for change, hour in (
        (utc(second_sunday_of_march(year), 7), -HOUR * NS),
        (utc(first_sunday_of_november(year), 6), HOUR * NS),
    ):
        opens, next_opens = week_opening(change, weekday, minute=minute)
        before, _ = week_opening(opens - 1, weekday, minute=minute)
        met = hour < 0 and weekday == SUNDAY and 120 < minute <= 180

        assert (next_opens - opens - week) + (opens - before - week) == hour
        assert opens - before - week == (-(minute - 120) * 60 * NS if met else 0)
        assert opens == change or not met


def test_the_module_states_the_weeks_the_property_above_holds() -> None:
    """The module once said the week holding a change is an hour short in March for every
    opening, which a Sunday opening past 02:00 does not keep; it says what the property above
    holds, the exception included."""
    stated = " ".join((clock.__doc__ or "").split())
    assert "the week that holds a change of clocks is an hour short in March" not in stated
    assert (
        "the two weeks either side of a change of clocks are together an hour short in March "
        "and an hour long in November, and the hour falls on the week that holds the change "
        "for every opening"
    ) in stated
    assert "but a Sunday one past 02:00 and no later than 03:00" in stated
    assert "the week before it is a minute short for each minute the opening is past 02:00" in (
        stated
    )


def test_the_runner_cuts_its_weekly_periods_from_a_utc_midnight_not_from_this_clock() -> None:
    """The module once said the harness read a point's week here; the period target alone does,
    and a run's returns are not cut by it. They are cut one `return_period` after another from
    the UTC midnight that opens its window, so a `1w` period of a window that opens on a Monday
    starts on the Sunday evening in New York, inside the week before: eight hours before that
    Monday's 04:00 under daylight saving and nine without it. The module says so. The cut is
    read off a `RunRequest` over a window that opens on the Monday, as the runner reads it, so a
    cut moved to New York's midnight or to the week's opening fails here."""
    for monday, hours in ((date(2010, 3, 15), 8), (date(2024, 1, 8), 9)):
        assert monday.weekday() == MONDAY
        request = RunRequest(
            hyp=a_hypothesis(),
            strategy_source=b"",
            window=(monday, monday + timedelta(days=13)),
            snapshot_id="",
            venue_model={},
            capital=1.0,
            period="1w",
        )
        anchor, _ = request.bounds
        assert anchor == midnight_ns(monday)
        assert request.period_ns == 7 * DAY * NS
        opens, next_opens = week_opening(anchor, MONDAY, minute=FOUR_AM)
        assert next_opens == new_york(monday, 4) == anchor + hours * HOUR * NS
        assert opens < anchor
        # The first period runs past the Monday's 04:00 into the week that opens there.
        assert (next_opens - anchor) // request.period_ns == 0

    stated = " ".join((clock.__doc__ or "").split())
    assert "minute and week here and only here" not in stated
    assert "which week it falls in" not in stated
    assert "One rule of the harness reads a week here, a hypothesis's `period_target`" in stated
    assert "the periods a run's returns are cut into are not these weeks" in stated
    assert (
        "eight hours before that Monday's 04:00 under daylight saving and nine without it"
    ) in stated


def test_a_week_opening_with_the_night_session_meets_the_runner_s_cut_as_a_monday_does_not() -> (
    None
):
    """Over every week the calendar holds nights for, on either side of a change of clocks:
    Sunday's 21:30 is the new week's under a Sunday 21:00 opening and the old one's under Monday
    04:00. A window opening on the Sunday cuts its weekly periods at that UTC midnight, the
    Saturday evening, and the market is shut from there to 21:00, so the periods are the target's
    weeks. A window opening on the Monday cuts at the Sunday evening, before the night opens, so
    under a Monday 04:00 opening seven hours of trading fall between the two cuts."""

    def trades(ts_ns: int) -> bool:
        day, minute = segment_of(ts_ns)[1], minute_of(ts_ns)
        if minute < FOUR_AM:
            return US_EQUITY.night_before(day) is not None
        if minute >= 21 * 60:
            return US_EQUITY.night_before(day + timedelta(days=1)) is not None
        return minute < 20 * 60 and not US_EQUITY.closed(day)

    first = date(2026, 12, 6)
    sundays = [first + timedelta(weeks=n) for n in range((US_EQUITY.last - first).days // 7 + 1)]
    assert len(sundays) == 40
    half = 30 * 60 * NS
    for sunday in sundays:
        monday = sunday + timedelta(days=1)
        evening, dawn = new_york(sunday, 21), new_york(monday, 4)
        assert week_opening(evening + half, SUNDAY, minute=21 * 60)[0] == evening
        assert week_opening(evening + half, MONDAY, minute=FOUR_AM)[1] == dawn
        shut = range(midnight_ns(sunday), evening, half)
        assert not any(trades(ts) for ts in shut), sunday
        opened = [ts for ts in range(midnight_ns(monday), dawn, half) if trades(ts)]
        assert len(opened) == (0 if US_EQUITY.closed(monday) else 14), sunday

    stated = " ".join((clock.__doc__ or "").split())
    assert (
        "On US equities fed through the night session that is an opening on a Sunday no later "
        "than 21:00, under windows that open on a Sunday"
    ) in stated


# --- the zone stays in the package ---------------------------------------------------


def test_the_strategy_module_hands_a_strategy_no_zone() -> None:
    """A `strategy.py` may import any name `kanso.nautilus.strategy` binds, and may not import
    `zoneinfo`; the module itself binds the clock's functions of plain values and never the
    zone, its class, the zone database or the clock module. What a module it binds reaches in
    turn is not held here: it binds `splits`, which binds `ZoneInfo`, so `splits.ZoneInfo`
    hands a strategy the zone's class past the integrity scan, which does not follow a dotted
    read off a module an allowed leaf holds."""
    bound = list(vars(strategy).values())

    assert not [value for value in bound if isinstance(value, tzinfo)]
    assert not [value for value in bound if isinstance(value, type) and issubclass(value, tzinfo)]
    assert all(value is not clock and value is not zoneinfo for value in bound)
    assert strategy.session_of is clock.session_of
    assert strategy.Session is Session


def test_the_strategy_module_exports_the_session_it_hands_a_modifier() -> None:
    """A `KansoModifier` reads its host's session as `session_of(ctx.ts_event)`, imported from
    `kanso.nautilus.strategy`, as `program.md` says; the module lists both names among its
    exports, so a strict type check admits the import as well as the integrity scan does."""
    assert {"Session", "session_of"} <= set(strategy.__all__)
