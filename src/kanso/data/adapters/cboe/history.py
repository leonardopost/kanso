"""`cboe_index`: the daily closing values of the exchange's volatility indices.

Read from the exchange's public history files, one per index, with no credential:
`GET https://cdn-api.cboe.com/api/global/us_indices/daily_prices/<SYMBOL>_History.csv`.
Its history page links the VIX, VIX9D and VVIX files, and the VXN's own page its file; no page
was found to link the other four, which answer at the same address, so nothing promises they
stay. Measured on 2026-12-28; the suite
replays files of the shape recorded then, with invented values
(`tests/data/adapters/cboe/fixtures/`).

**One request is one index's whole history.** The endpoint takes no range, so a window is cut
from the file here, and `chunk_days` keeps a backfill from asking for the same file once a
month of history. A symbol the source does not serve answers HTTP 403 with an XML
`AccessDenied`, as a file it withdrew would, so anything but a 200 stops the command.

**The close and nothing else.** A file's columns are `DATE,OPEN,HIGH,LOW,CLOSE`, or `DATE` and
the symbol where the source keeps one value a day (VVIX, SKEW). The open, high and low are not
read: on nine sessions from 2017 to 2020 the VXN file repeats the close in all four, so a range
struck from them would be zero on days that had one. The close is served as the file states it,
and in places it is not the day's. On 2010-04-27 the VXN file repeats the day before's close, on
a day the VIX rose by about a third, and the VVIX file repeats the last one on thirteen sessions
from 2013-05-14 to 2014-05-13. A session may also have no row: 2013-05-13 in the VVIX file, and
2018-05-01, 2018-12-03, 2019-02-20, 2019-07-05 and 2020-10-16 in the RVX file. Nothing here
reports those, and a reader of the last value reads the session before's.

**Stamped when the value was public, which is not when the file was.** The exchange calculates
these indices until 16:15 New York and sends each value to its data vendors as it is struck, so
`ts_event` is fifteen minutes after the session's scheduled close and `ts_init` the publication
rule's fifteen minutes after that, which clears the last value the exchange has sent since
September 2021, at 16:15:15. On an early close its notices end calculation three hours sooner,
which is the same fifteen minutes past a 13:00 close. VXSMH stops at 16:00 and is stamped with
the rest, late rather than early.
The file is posted later, once a day: on 2026-12-24, which closed at 13:00, the VXN file was
last modified at 17:31 New York and the VIX file at 21:11. So a backtest sees the evening's
value from 16:30 where a live run sees it once the file is posted and synced.

**A row can be corrected after it is loaded.** The exchange reviews an error found within two
business days and reissues the file. No row of four files differed between copies taken six days
apart, and a `sync` asks only for the days after the last one held, so a correction to a row
already loaded is not seen.

**A row on a day the US equity market was closed is not read.** The VIX file holds 35 since
2003, 34 of them from 2022-05-30 on, when the index was calculated in overnight hours alone and
the file does not say when it stopped; the VXN file holds two, 2021-04-02 and 2021-12-24, each
repeating the session before. Nothing states the instant such a value is of, so none is given.
A row past the calendar kanso holds is refused rather than dropped, because then nobody knows
whether the market opened.
"""

from __future__ import annotations

import asyncio
import csv
import math
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, ClassVar, Final, Protocol

from nautilus_trader.model.identifiers import InstrumentId
from pydantic import Field, field_validator, model_validator

from kanso import __version__
from kanso.data.adapters.cboe.indices import BY_TYPE, INDICES, Index
from kanso.data.closures import US_EQUITY
from kanso.data.loader import (
    DatasetRef,
    NotYetServedError,
    arrow_batches,
    checked,
    manifest_for,
    to_ns,
)
from kanso.data.loaders.points import instrument_id
from kanso.data.manifest import Manifest, dataset_id
from kanso.data.publication import resolve
from kanso.errors import Exit, KansoError, ValidationError
from kanso.schemas.base import KansoModel, NonEmpty

__all__ = ["IndexLoader", "IndexSpec", "Response", "Transport", "closes", "pyo3_transport"]

HISTORY: Final = "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/{symbol}_History.csv"

PUBLICATION_RULE: Final = "official_close"
"""An index's last value of the session is a closing value, public within minutes of it."""

AFTER_CLOSE: Final = timedelta(minutes=15)
"""How long after the equity close the indices' last value of a session is struck."""

REQUESTS_PER_SECOND: Final = 1
"""The rate thirteen files were asked for and answered at; nothing faster was measured."""

TIMEOUT_S: Final = 30
QUOTA_KEY: Final = "cboe"
"""The engine's client holds a request to its default quota only under a key it names."""


@dataclass(frozen=True, slots=True)
class Response:
    """One HTTP response, reduced to what this adapter reads."""

    status: int
    body: bytes = b""


class Transport(Protocol):
    """How a GET is sent: injectable, so the suite serves recorded bodies and no socket."""

    def __call__(self, url: str) -> Response: ...


def pyo3_transport(*, factory: Any = None) -> Transport:
    """A transport over one rate-limited engine HTTP client, sending a User-Agent and no more."""
    from nautilus_trader.core import nautilus_pyo3

    client = (factory or nautilus_pyo3.HttpClient)(
        default_headers={"User-Agent": f"kanso/{__version__}"},
        header_keys=[],
        keyed_quotas=[],
        default_quota=nautilus_pyo3.Quota.rate_per_second(REQUESTS_PER_SECOND),
        timeout_secs=TIMEOUT_S,
    )

    def send(url: str) -> Response:
        async def once() -> Any:
            return await client.request(nautilus_pyo3.HttpMethod.GET, url, keys=[QUOTA_KEY])

        answer = asyncio.run(once())
        return Response(status=int(answer.status), body=bytes(answer.body or b""))

    return send


def closes(index: Index, transport: Transport) -> dict[date, float]:
    """Every day `index`'s file holds and its closing value that day, as served."""
    url = HISTORY.format(symbol=index.symbol)
    try:
        answer = transport(url)
    except Exception as exc:  # every fault below the answer is one outcome
        raise _unserved(index, f"could not be reached ({type(exc).__name__})") from exc
    if answer.status != 200:
        raise _unserved(index, f"answered HTTP {answer.status}")
    rows = list(csv.reader(answer.body.decode("utf-8", "replace").splitlines()))
    if not rows or rows[0] not in (
        ["DATE", "OPEN", "HIGH", "LOW", "CLOSE"],
        ["DATE", index.symbol],
    ):
        raise _reshaped(index, f"its columns are {','.join(rows[0]) if rows else 'none'}")
    found: dict[date, float] = {}
    for row in rows[1:]:
        try:
            day, value = datetime.strptime(row[0], "%m/%d/%Y").date(), float(row[-1])
        except (IndexError, ValueError):
            raise _reshaped(index, f"a row reads {','.join(row)!r}") from None
        if len(row) != len(rows[0]) or not math.isfinite(value) or day in found:
            raise _reshaped(index, f"a row reads {','.join(row)!r}")
        found[day] = value
    return found


def _unserved(index: Index, what: str) -> KansoError:
    return KansoError(
        f"cboe: the {index.symbol} history file {what}",
        Exit.ERROR,
        remedy="check the network, then re-run; a file the exchange withdrew answers HTTP 403",
    )


def _reshaped(index: Index, what: str) -> ValidationError:
    return ValidationError(
        f"cboe: the {index.symbol} history file is not in the shape this adapter reads: {what}",
        remedy="the exchange changed the file; the adapter must be updated to it",
    )


class IndexSpec(KansoModel):
    """Which indices, filed under which instrument, over which sessions.

    `instrument` on `venue` is the one a hypothesis trades and reads the indices beside: a
    signal is read under an instrument of its universe. `start` left out is each index's first
    served session, and one before that is refused rather than moved.
    """

    loader: str = "cboe_index"
    indices: list[NonEmpty] = Field(min_length=1)
    instrument: NonEmpty
    venue: NonEmpty
    start: date | None = None
    end: date

    @field_validator("indices")
    @classmethod
    def _known(cls, value: list[str]) -> list[str]:
        unknown = [name for name in value if name not in INDICES]
        if unknown:
            raise ValueError(f"{', '.join(unknown)} is not one of {', '.join(INDICES)}")
        if len(set(value)) != len(value):
            raise ValueError("repeats an index")
        return value

    @model_validator(mode="after")
    def _public(self) -> IndexSpec:
        for name in self.indices:
            first = INDICES[name].first
            if self.start is not None and self.start < first:
                raise ValueError(
                    f"start: {name} is served from {first}, the first session its file holds a "
                    f"value that was public that day; set {first} or later, or leave start out "
                    "to begin each index at its own"
                )
            if self.end < (self.start or first):
                raise ValueError(f"end: {self.end} is before {name}'s start")
        return self


@dataclass(frozen=True)
class IndexLoader:
    """One dataset per index, each its own type, filed under the spec's instrument.

    `clock` says what is public yet: a row whose value is not is left for a later run.
    """

    id: ClassVar[str] = "cboe_index"
    chunk_days: ClassVar[int] = 36_500

    transport: Transport
    clock: Callable[[], int] = time.time_ns

    def discover(self, spec: Mapping[str, object]) -> list[DatasetRef]:
        """The indices the spec names, in its order, asking the source nothing."""
        parsed = IndexSpec.model_validate(dict(spec))
        filed = str(instrument_id(parsed.instrument, parsed.venue))
        return [
            DatasetRef(
                dataset_id=dataset_id(filed, index.type_id, None, False, parsed.end),
                instrument=filed,
                type=index.type_id,
                resolution=None,
                span=(parsed.start or index.first, parsed.end),
                adjusted=False,
                publication="delayed",
                publication_rule=PUBLICATION_RULE,
                vendor="cboe",
                vendor_dataset=f"{index.symbol}_History.csv",
            )
            for index in (INDICES[name] for name in parsed.indices)
        ]

    def load(self, ref: DatasetRef, window: tuple[date, date]) -> Iterable[object]:
        """The index's closing values of the sessions in `window`, oldest first."""
        return checked(self._points(ref, window), f"{self.id} dataset {ref.dataset_id}")

    def load_arrow(self, ref: DatasetRef, window: tuple[date, date]) -> Iterator[object] | None:
        """The same points as catalog-schema Arrow tables."""
        return arrow_batches(self.load(ref, window), BY_TYPE[ref.type].data_cls)

    def manifest(self, ref: DatasetRef) -> Manifest:
        """What the file actually served over the dataset's span."""
        return manifest_for(ref, self.id, self.load(ref, ref.span))

    def _points(self, ref: DatasetRef, window: tuple[date, date]) -> Iterator[object]:
        """The rows of `window` whose value was public by now, the rest left out.

        Whether the source has got as far as the window is asked of the rows that can be served
        and not of the file: one dated on a holiday, or whose value is not public yet, says
        nothing of the sessions after it, and an empty answer would be recorded as theirs.
        """
        index = BY_TYPE[ref.type]
        filed = InstrumentId.from_str(ref.instrument)
        rule, now = resolve(PUBLICATION_RULE), self.clock()
        served = closes(index, self.transport)
        stamped: dict[date, tuple[int, int]] = {}
        for day in sorted(served):
            if US_EQUITY.last < day <= window[1]:
                raise ValidationError(
                    f"cboe: {index.symbol} on {day} is past {US_EQUITY.last}, the last day of "
                    "kanso's US equity calendar, so when its session ended is not known",
                    remedy=f"set `end: {US_EQUITY.last}`, or upgrade kanso",
                )
            closing = US_EQUITY.close_at(day)
            if day < index.first or closing is None:
                continue
            ts_event = to_ns(closing + AFTER_CLOSE)
            ts_init = rule.available_at(ts_event)
            if ts_init <= now:
                stamped[day] = (ts_event, ts_init)
        if window[0] > max(stamped, default=date.min):
            raise NotYetServedError(
                f"cboe: the {index.symbol} history file holds no value of {window[0]} or later "
                "that is public yet",
                remedy="load again once the exchange has posted the session's value",
            )
        for day, (ts_event, ts_init) in stamped.items():
            if window[0] <= day <= window[1]:
                yield index.data_cls(
                    ts_event=ts_event, ts_init=ts_init, instrument_id=filed, close=served[day]
                )
