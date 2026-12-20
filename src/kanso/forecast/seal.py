"""The catalog of a forecaster that is not certified: one with its certification window never
asked for.

The decision panel is the one reader of the points a forecaster is handed
(`kanso.forecast.panel`), and the live forecast hands it a `SealedCatalog`: the workspace's
catalog behind the four methods a panel asks, with one window of it sealed. `sealed` reads the
catalog beside it, for the corporate actions alone (below). No query reaches an
instant of that window, so its sessions stand in the panel as sessions without data, and
nothing the panel places has to be told to leave a point out. A reader added to the panel later
that asks by another method, or with an argument this class does not take, fails on it rather
than going round it. With no window given nothing is sealed and every query is passed through as
it came.

**The edges are the market's midnights.** The seal runs from just after the midnight, in the
market's zone, that opens the window's first day to the one that opens the day after its last,
that one included. A US equity's daily bar is stamped at the midnight that ends its session, so
the bar of the last session before the window is read and the bar of the window's last is not;
a seal cut at UTC midnights would have each of them wrong.

**A point published after the seal about a day inside it is dropped.** A delayed series
publishes a sealed day's points once the seal has ended, and they are that day's data however
late they came. The day a point is about is read off its `ts_event`: any instant from the UTC
midnight of the window's first day to the market's midnight that ends its last, but for the UTC
midnight of the first day after it, which is how a series dated by its day states that day. What
is dropped was public only after the seal: a point public before the window opened is kept
whatever it is dated.

**One series is read over the seal, and reaches no forecaster.** `sealed` asks for the
`corporate_action` points published since the window opened and holds every split among them
against the instruments' schedules (`kanso.nautilus.splits.unscheduled`), as the panel does with
the actions it reads itself. The panel never sees the ones behind the seal, and a split no
schedule holds would scale every price after it, in silence. An action states a kind, a ratio,
an amount of cash and dates, and only whether a split is scheduled is asked of it.

What the seal does not hold back: the prices after the window, which show the net move across
it; a series published after it that was computed partly from its days; and the splits the
instruments' definitions schedule inside it, which the panel states every session's share basis
by, sealed sessions included, so a forecaster reads there the day a split took effect and its
ratio (`kanso.forecast.history.History.basis`). The engine may also open a file that straddles an
edge and filter it by the instants it was asked for.

NautilusTrader facts relied on (nautilus_trader 1.231.0): a catalog query of bars or of a custom
type filters on `ts_init` inclusively at both ends, and a custom point read back arrives wrapped
in `CustomData`, which carries the point's own `ts_init` and `ts_event`
(`kanso.nautilus.facts`).
"""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from kanso.criteria.run import midnight_ns
from kanso.data.catalog import open_catalog
from kanso.data.types import CorporateAction
from kanso.forecast.panel import _instant
from kanso.nautilus import backtest, splits

if TYPE_CHECKING:
    from kanso.schemas.forecast import ForecastSpec
    from kanso.workspace import Workspace


class SealedCatalog:
    """What a decision panel asks of a catalog, with one window of it never asked for.

    `window` is the first and the last day sealed, both inclusive and both days of the market
    whose `zone` is given; `None` seals nothing.
    """

    def __init__(self, inner: Any, zone: str, window: tuple[date, date] | None) -> None:
        self._inner = inner
        self._shut: tuple[int, int] | None = None
        if window is not None:
            after, where = window[1] + timedelta(days=1), ZoneInfo(zone)
            self._shut = _instant(window[0], time.min, where), _instant(after, time.min, where)
            self._opens, self._reopens = midnight_ns(window[0]), midnight_ns(after)

    def instruments(self, instrument_ids: list[str] | None = None) -> list[Any]:
        """The definitions, their split schedules whole."""
        return list(self._inner.instruments(instrument_ids=instrument_ids))

    def get_file_list_from_data_cls(self, data_cls: type) -> list[str]:
        """The paths a class is filed under; no file is opened."""
        return list(self._inner.get_file_list_from_data_cls(data_cls))

    def filter_files(self, *asked: Any) -> list[str]:
        """Those of some paths that hold what is asked for; no file is opened."""
        return list(self._inner.filter_files(*asked))

    def query(
        self, data_cls: type, *, identifiers: list[str] | None, start: int, end: int
    ) -> list[Any]:
        """The points of `data_cls` with `start <= ts_init <= end`, those published inside the
        seal never asked for and those published after it about a day inside it left out."""
        if self._shut is None:
            return list(self._inner.query(data_cls, identifiers=identifiers, start=start, end=end))
        before, last = self._shut
        found: list[Any] = []
        if start <= before:
            found += self._inner.query(
                data_cls, identifiers=identifiers, start=start, end=min(end, before)
            )
        if end > last:
            late = self._inner.query(
                data_cls, identifiers=identifiers, start=max(start, last + 1), end=end
            )
            found += [point for point in late if not self._about(point.ts_event)]
        return found

    def _about(self, event: int) -> bool:
        """Whether a point dated `event` is about a day inside the seal."""
        assert self._shut is not None
        return self._opens <= event <= self._shut[1] and event != self._reopens


def sealed(
    ws: Workspace,
    spec: ForecastSpec,
    window: tuple[date, date] | None,
    span: tuple[date, date],
    *,
    zone: str,
) -> SealedCatalog:
    """The workspace's catalog for a panel of `spec` over `span`, with `window` sealed.

    A split published since the window opened and taking effect inside `span` that the
    instrument's definition does not schedule is refused, as the panel refuses the ones it reads.
    """
    inner = open_catalog(ws)
    if window is not None:
        names = list(dict.fromkeys([*spec.panel.instruments, *spec.panel.daily]))
        since = midnight_ns(window[0]), midnight_ns(span[1] + timedelta(days=1)) - 1
        actions = backtest._custom_points(inner, CorporateAction, names, *since)
        splits.unscheduled(inner.instruments(instrument_ids=names), actions, span)
    return SealedCatalog(inner, zone, window)


__all__ = ["SealedCatalog", "sealed"]
