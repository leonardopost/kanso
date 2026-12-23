"""Closures: the days a market does not open, dated facts held beside its tick conventions.

Coverage is counted in whole UTC days, and a dataset's span runs from the first day that
carried data to the last. A market serves nothing on a day it does not open, so between
two datasets of one series a weekend or a holiday can leave days that no source could
ever fill — and a chunked backfill leaves some wherever a chunk's edge meets a closure.
**A day the market was closed is not a hole.** This module says which days those are, and
`kanso.data.manifest` counts coverage by it. **Nor is it a session** below a bar of a day:
a warmup dates each of a name's quotes, prints or shorter bars by the market's own day, on
the clock of the zone its calendar is kept in, and counts a day only when the calendar holds
it open (`kanso.nautilus.backtest.warmup_prefix`), so a closed day adds nothing to what a
strategy is warmed on, whatever is dated to it. A bar of a day or longer is counted on the
UTC day it is stamped, without this module: it is the only point of what it covers, and a US
equity's Friday daily bar is stamped on Saturday's UTC date, at the New York midnight that ends
the Friday or, since the night session (below), at 21:00 on it.

**Held here because nothing kanso depends on holds them.** A market's closures are its
exchanges' published holidays and, when something extraordinary happens, days closed by
order at a day's notice. The engine ships no trading calendar and kanso takes no calendar
dependency, so the closures are dated facts in the package, keyed exactly as
`kanso.data.conventions` keys a tick schedule: by asset class and venue, with the wildcard
`ANY` for a rule that binds every venue of a class, and a venue's own entry winning over
it. The one calendar on file is keyed `("EQUITY", ANY)` for the reason the tick schedule is:
the equity conventions kanso ships are the US market's, whose exchanges all close on the
same days, and the venue in an instrument id is the operator's to spell — `ARCX` or
`ARCA` for the same exchange — so a calendar found by one spelling would read every other
as a market that never closes.

**What is on file is what was measured.** US equities are closed on Saturdays and Sundays
and on the weekdays below, from 2003-09-10 to 2027-09-06. To 2026-09-25 the weekdays are
measured, not recalled: they are every weekday on which SPY, which trades on every US
equity venue, printed no daily bar, and no weekend day carried one. From there to
2027-09-06 they are the closures the exchanges have published. Every entry follows one
rule: New Year's Day, Martin Luther King Jr. Day, Washington's Birthday, Good Friday,
Memorial Day, Juneteenth from 2022, Independence Day, Labor Day, Thanksgiving and
Christmas, each moved to the Friday before when it falls on a Saturday and to the Monday
after on a Sunday — except New Year's Day on a Saturday, which closes nothing — and the
days closed by order: 2004-06-11, 2007-01-02, 2012-10-29 and -30, 2018-12-05 and
2025-01-09. `tests/data/catalog/fixtures/us_equity_sessions.txt` is the record every date is
checked against.

**A session's close is a dated fact too.** A calendar may hold its market's regular hours
and the days its exchanges closed early, and `close_at` reads them: the instant a day's
regular session closed, in the calendar's zone. US equities trade 09:30 to 16:00 New York,
and close at 13:00 on the early closes below, from 2003-09-10 to 2027-09-06. To 2026-12-11
they are measured, not recalled, from 1m bars: SPY's wherever they were held, and a liquid
name's or IGW's where they were not. A session is an early close where its bars opening
13:15 to 15:59 carry under a tenth of the volume of those and the bars opening 09:30 to
12:59 together — on IGW, which trades too thinly for a share, where none of its bars opened
13:15 to 15:59 — and every series measured put a wide gap between the two kinds of session.
From there to 2027-09-06 they are the early closes the exchanges have published. Every one
follows the exchanges' rule: the day after Thanksgiving, Christmas Eve and July 3, each where
it is a session, and 2003-12-26, the Friday after Christmas that year.
`tests/data/catalog/fixtures/us_equity_early_closes.txt` records each with the series and
requests that measured it, the sessions no 1m series was held for, and the published list.
`close_at` has no answer outside the span on file, on a day the market did not open, or for
a calendar that holds no hours, so a decision timed off a close is refused there rather than
guessed.

**A night session is one too.** From Sunday 2026-12-06 US exchanges trade from 21:00 New York to
04:00, and a night belongs to the day it runs into: the tape dates what trades from 21:00 to
midnight by the next calendar day. `night_before` gives the instant a day's night opened, on the
evening before it, for every day the market trades from the first, 2026-12-07. A day the market
does not open has none, so none opens on a Friday evening or on the eve of a holiday, and one
does on a holiday's own evening where the next day trades. The eleven nights to 2026-12-21 are
measured, from SOXL's 1m bars; the holiday rule is NYSE Arca's published one, and no holiday had
fallen under it when it was written here.
`tests/data/catalog/fixtures/us_equity_night_sessions.txt` is the record of both.

**What was known ahead of a day.** The closures by order and 2003-12-26's early close are the
exchanges' own decisions outside the standing rule both lists follow (`Calendar.ordered`), so
no calendar published ahead named them: the exchanges announced 2018-12-05's closure on
2018-12-01, after a former president died the night before. `closed_in_advance` and
`close_in_advance` read the calendar as that rule has it — each such day a full session —
which is the calendar a decision made before the order could have read; `closed` and
`close_at` read what happened.

**Exact or nothing.** Outside the span on file, and for an asset class and venue with no
calendar on file, no day is closed, so coverage there is what it always was. That is the
direction in which a wrong answer costs a refusal, where the other direction would let a
snapshot pin a hole: a day called open that was closed breaks coverage, a day called
closed that was open hides a gap. So a closure ordered after this table was written reads
as a trading day, and is refused, until it is appended; extending the table is appending
dates and moving `last`, a data change rather than a code change. A warmup reads the same
answer: outside the span a day a point is dated to counts, though the market did not open on
it. The zone is no dated fact, so a Friday's post-market stamped on Saturday is the Friday's
there as it is inside the span, and a weekend or a holiday holds nothing a US venue dates to
it.

**A calendar is kept in the market's own dates; coverage counts UTC days.** `zone` names
where a calendar's days run from midnight to midnight: New York for US equities. A US
session, 04:00 to 20:00 there, and the night before it from 21:00, fall inside the session's own
UTC date except for the evening's end —
the last hour in winter, the last minute's close in summer — which is why a Friday's
post-market is stamped on Saturday. So a UTC day is closed when the market's day of the
same date was: what the evening tail of a trading day carries into the next UTC date
belongs to a day that was open, and is served, or missing, with it. A warmup dates it by
the zone, so it counts with that day and adds no session to the date it is stamped in,
closed or open.

NautilusTrader facts (nautilus_trader 1.231.0): an instrument definition's `asset_class` is
an `AssetClass` member whose `name` spells the class as `instruments.yaml` does (`EQUITY`),
and `id.venue.value` is the venue as the instrument id spells it. The engine carries no
holiday or trading calendar of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from kanso.data.conventions import ANY

Closed = Callable[[date], bool]
"""Whether a market was closed on a day: what coverage asks of each day no span holds."""


def never(day: date) -> bool:
    """False for every day: the closures of a market with no calendar on file."""
    return False


@dataclass(frozen=True, slots=True)
class Calendar:
    """The days one market does not open, over the span its closures are known for.

    `weekend` holds the weekdays the market never opens on, Monday being 0, and `closures`
    every other day it did not open. Both are facts only from `first` to `last`, so outside
    them `closed` answers false. `zone` is the IANA zone the days are kept in, each from one
    midnight there to the next, which holds at every date. `authority` is who set the dates,
    in words, so whatever reports a closure can say where it came from. `hours` is the
    regular session's open and close on a full day, in the zone, and `early_closes` the
    days it closed sooner, each with its close; a calendar without hours times no close.
    `ordered` holds the days among `closures` and `early_closes` the market's exchanges
    closed, or closed early, by a decision of their own outside the standing rule the rest
    follow, which no calendar published ahead of them named. `nights` is the first day a night
    session opened before and the reading one opens at, in the zone, on the evening before each
    day the market trades from then on; a market that keeps none states none. `extended` is when
    a day's trading starts, its night aside, and ends, in the zone, regular hours inside it; a
    market kanso holds no such hours for states none. A calendar pickles and copies whole, so it
    crosses to a child process as it stands.
    """

    authority: str
    zone: str
    first: date
    last: date
    weekend: frozenset[int]
    closures: frozenset[date]
    hours: tuple[time, time] | None = None
    early_closes: Mapping[date, time] = field(default_factory=dict, hash=False)
    ordered: frozenset[date] = frozenset()
    nights: tuple[date, time] | None = None
    extended: tuple[time, time] | None = None

    def closed(self, day: date) -> bool:
        """Whether the market was closed on `day`; never outside the span on file."""
        return self.first <= day <= self.last and (
            day.weekday() in self.weekend or day in self.closures
        )

    def closed_in_advance(self, day: date) -> bool:
        """Whether `day` was closed on the calendar as published ahead of it: a weekend day or
        a closure of the standing rule, never one the exchanges ordered. False outside the span
        on file, as `closed` is."""
        return self.closed(day) and day not in self.ordered

    def close_at(self, day: date) -> datetime | None:
        """The instant `day`'s regular session closed, in the calendar's zone: its early
        close where it has one, else the full day's. `None` outside the span on file, on a
        day the market did not open, and on a calendar that holds no hours."""
        if self.hours is None or not self.first <= day <= self.last or self.closed(day):
            return None
        closing = self.early_closes.get(day, self.hours[1])
        return datetime.combine(day, closing, tzinfo=ZoneInfo(self.zone))

    def close_in_advance(self, day: date) -> datetime | None:
        """The instant `day`'s regular session was to close on the calendar as published ahead
        of it, in the calendar's zone: its early close where the standing rule named one, else
        the full day's, a day the exchanges closed or closed early by order being a full day
        there. `None` outside the span on file, on a day closed in advance, and on a calendar
        that holds no hours."""
        if self.hours is None or not self.first <= day <= self.last or self.closed_in_advance(day):
            return None
        closing = (
            self.hours[1] if day in self.ordered else self.early_closes.get(day, self.hours[1])
        )
        return datetime.combine(day, closing, tzinfo=ZoneInfo(self.zone))

    def night_before(self, day: date) -> datetime | None:
        """The instant `day`'s night session opened, on the evening before it, in the calendar's
        zone. `None` on a day the market did not open, before its first night, outside the span
        on file, and on a calendar that keeps none."""
        if self.nights is None or not self.nights[0] <= day <= self.last or self.closed(day):
            return None
        return datetime.combine(day - timedelta(days=1), self.nights[1], tzinfo=ZoneInfo(self.zone))


US_EQUITY_CLOSURES: Final[dict[int, str]] = {
    2003: "11-27 12-25",
    2004: "01-01 01-19 02-16 04-09 05-31 06-11 07-05 09-06 11-25 12-24",
    2005: "01-17 02-21 03-25 05-30 07-04 09-05 11-24 12-26",
    2006: "01-02 01-16 02-20 04-14 05-29 07-04 09-04 11-23 12-25",
    2007: "01-01 01-02 01-15 02-19 04-06 05-28 07-04 09-03 11-22 12-25",
    2008: "01-01 01-21 02-18 03-21 05-26 07-04 09-01 11-27 12-25",
    2009: "01-01 01-19 02-16 04-10 05-25 07-03 09-07 11-26 12-25",
    2010: "01-01 01-18 02-15 04-02 05-31 07-05 09-06 11-25 12-24",
    2011: "01-17 02-21 04-22 05-30 07-04 09-05 11-24 12-26",
    2012: "01-02 01-16 02-20 04-06 05-28 07-04 09-03 10-29 10-30 11-22 12-25",
    2013: "01-01 01-21 02-18 03-29 05-27 07-04 09-02 11-28 12-25",
    2014: "01-01 01-20 02-17 04-18 05-26 07-04 09-01 11-27 12-25",
    2015: "01-01 01-19 02-16 04-03 05-25 07-03 09-07 11-26 12-25",
    2016: "01-01 01-18 02-15 03-25 05-30 07-04 09-05 11-24 12-26",
    2017: "01-02 01-16 02-20 04-14 05-29 07-04 09-04 11-23 12-25",
    2018: "01-01 01-15 02-19 03-30 05-28 07-04 09-03 11-22 12-05 12-25",
    2019: "01-01 01-21 02-18 04-19 05-27 07-04 09-02 11-28 12-25",
    2020: "01-01 01-20 02-17 04-10 05-25 07-03 09-07 11-26 12-25",
    2021: "01-01 01-18 02-15 04-02 05-31 07-05 09-06 11-25 12-24",
    2022: "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26",
    2023: "01-02 01-16 02-20 04-07 05-29 06-19 07-04 09-04 11-23 12-25",
    2024: "01-01 01-15 02-19 03-29 05-27 06-19 07-04 09-02 11-28 12-25",
    2025: "01-01 01-09 01-20 02-17 04-18 05-26 06-19 07-04 09-01 11-27 12-25",
    2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06",
}
"""The weekdays no US equity venue opened on, by year, as `MM-DD`.

2003 begins at 2003-09-10 and 2027 ends at 2027-09-06, the span `US_EQUITY` holds them for.
One row per year so a year reads against the exchanges' own published list at a glance."""

US_EQUITY_HOURS: Final = (time(9, 30), time(16))
"""A US equity venue's regular session on a full day, on the New York clock."""

US_EQUITY_EARLY_CLOSES: Final[dict[int, str]] = {
    2003: "11-28 12-24 12-26",
    2004: "11-26",
    2005: "11-25",
    2006: "07-03 11-24",
    2007: "07-03 11-23 12-24",
    2008: "07-03 11-28 12-24",
    2009: "11-27 12-24",
    2010: "11-26",
    2011: "11-25",
    2012: "07-03 11-23 12-24",
    2013: "07-03 11-29 12-24",
    2014: "07-03 11-28 12-24",
    2015: "11-27 12-24",
    2016: "11-25",
    2017: "07-03 11-24",
    2018: "07-03 11-23 12-24",
    2019: "07-03 11-29 12-24",
    2020: "11-27 12-24",
    2021: "11-26",
    2022: "11-25",
    2023: "07-03 11-24",
    2024: "07-03 11-29 12-24",
    2025: "07-03 11-28 12-24",
    2026: "11-27 12-24",
}
"""The sessions every US equity venue closed at 13:00 New York, by year, as `MM-DD`.

Measured to 2026-12-11 and published after it; no early close falls in 2027 before 2027-09-06,
the end of the span `US_EQUITY` holds them for."""

US_EQUITY_ORDERED: Final = frozenset(
    date.fromisoformat(day)
    for day in (
        "2003-12-26",
        "2004-06-11",
        "2007-01-02",
        "2012-10-29",
        "2012-10-30",
        "2018-12-05",
        "2025-01-09",
    )
)
"""The closures and the early close the US equity exchanges decided outside their standing
rule: the day after Christmas 2003, closed early, and the days closed by order."""

US_EQUITY_NIGHTS: Final = (date(2026, 12, 7), time(21))
"""The first day a US equity night session opened before, and its opening on the New York clock."""

US_EQUITY_EXTENDED: Final = (time(4), time(20))
"""When a US equity's day of trading starts, its night aside, and ends, on the New York clock. An
early close ends sooner: on 2026-11-27, closed at 13:00, the last minute bar measured ended at
17:00, so 20:00 bounds that evening too and nothing prints in between."""

US_EQUITY: Final = Calendar(
    authority=(
        "the US equity exchanges' published holidays and early closes, which every one of "
        "them observes on the same days, and the days they closed by order"
    ),
    zone="America/New_York",
    first=date(2003, 9, 10),
    last=date(2027, 9, 6),
    weekend=frozenset({5, 6}),
    closures=frozenset(
        date.fromisoformat(f"{year}-{day}")
        for year, days in US_EQUITY_CLOSURES.items()
        for day in days.split()
    ),
    hours=US_EQUITY_HOURS,
    early_closes={
        date.fromisoformat(f"{year}-{day}"): time(13)
        for year, days in US_EQUITY_EARLY_CLOSES.items()
        for day in days.split()
    },
    ordered=US_EQUITY_ORDERED,
    nights=US_EQUITY_NIGHTS,
    extended=US_EQUITY_EXTENDED,
)

CALENDARS: Final[dict[tuple[str, str], Calendar]] = {("EQUITY", ANY): US_EQUITY}
"""Every calendar on file, keyed by asset class and venue as the tick schedules are."""


def calendar(asset_class: str, venue: str) -> Calendar | None:
    """The calendar `venue` keeps for `asset_class`: its own, else its class's, else none."""
    return CALENDARS.get((asset_class, venue)) or CALENDARS.get((asset_class, ANY))


def calendar_of(definition: Any) -> Calendar | None:
    """The calendar an engine instrument definition's asset class and venue keep."""
    return calendar(definition.asset_class.name, definition.id.venue.value)


def closed_days(asset_class: str, venue: str) -> Closed:
    """Whether a day is closed for `asset_class` on `venue`; `never` with no calendar on file."""
    found = calendar(asset_class, venue)
    return never if found is None else found.closed


def by_instrument(definitions: Iterable[Any]) -> dict[str, Closed]:
    """The closures of each engine instrument definition, keyed by its qualified id.

    A definition is what the store holds, so an instrument it does not define has no entry
    here, and whoever reads one for it reads `never`.
    """
    return {
        str(item.id): closed_days(item.asset_class.name, item.id.venue.value)
        for item in definitions
    }
