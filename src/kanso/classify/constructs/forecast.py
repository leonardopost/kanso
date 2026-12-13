"""`forecast`: a forecast of a declared target, scored on its answers. Classification only.

A file that states a `forecast` block is a forecast and can be nothing else, and a file that
states none cannot be one (`kanso.classify.features`, `kanso.classify.classify`). It attaches
to nothing and is measured absolutely, since the naive it is scored against is already inside
its skill (`kanso.criteria.skill`). It places no order, so no strategy version is composed of it
and no host run is read beside it: a forecast is certified, never composed, and both refuse
whatever the version — `compose` sending the reader to the certificate, where a forecast ends,
and a host run to the host the file should not name. Its seam is the forecast runner
(`kanso.forecast.runner`), which answers a card; the construct runs nothing itself until the
loop runs a forecast's cards through it.
"""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from datetime import datetime
from typing import Final, TypeVar

from kanso.classify.construct import Construct, HostRef, Seam
from kanso.errors import PreconditionError
from kanso.schemas import Expectation, Params, Pins, StrategyFile, StrategyVersion

T = TypeVar("T")

NEVER_COMPOSED: Final = (
    "a forecast is certified, never composed: it places no order, so no strategy version is "
    "made of it and no host run is read beside it"
)


class Forecast(Seam):
    id = "forecast"
    needs_host = "none"
    objective_mode = "absolute"
    evaluates = "forecast"
    seam = (
        "the forecast runner: a forecaster answering at each origin of its panel in lock step, "
        "its answers scored by their skill against the strongest naive"
    )

    def compose(
        self,
        strategy: StrategyFile | None,
        hyp_id: str,
        strategy_sha: str,
        params: Params | None = None,
        *,
        pins: Pins,
        expectation: Expectation,
        created_at: datetime | None = None,
    ) -> StrategyVersion:
        raise PreconditionError(f"{hyp_id}: {NEVER_COMPOSED}", remedy=f"kanso cert show {hyp_id}")

    def host_run(
        self,
        host: HostRef,
        snapshot_id: str,
        compute: Callable[[HostRef], T],
        cache: MutableMapping[str, T] | None = None,
    ) -> T:
        raise PreconditionError(
            f"{host.strategy_id}: {NEVER_COMPOSED}",
            remedy="drop construct.host from the hypothesis file: a forecast attaches to nothing",
        )


CONSTRUCT: Final[Construct] = Forecast()
