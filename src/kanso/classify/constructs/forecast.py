"""`forecast`: a forecast of a declared target, scored on its answers.

A file that states a `forecast` block is a forecast and can be nothing else, and a file that
states none cannot be one (`kanso.classify.features`, `kanso.classify.classify`). It attaches
to nothing and is measured absolutely, since the naive it is scored against is already inside
its skill (`kanso.criteria.skill`). Its harness names the forecaster's file: a top-level
function `forecast(history, state, config)` and, optionally, a `Config` (`FORECAST_ENTRY`,
`kanso.criteria.integrity`), started from `strategy_forecast.py`; the forecast runner
(`kanso.forecast.runner`) answers a card with it, every origin of the research panel in lock
step, and the research loop runs a forecast's cards through it (`kanso.research.forecasting`).

It places no order, so no strategy version is composed of it and no host run is read beside
it: a forecast is certified, never composed, and both refuse whatever the version — `compose`
sending the reader to the certificate, where a forecast ends, and a host run to the host the
file should not name.
"""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from datetime import datetime
from typing import Final, TypeVar

from kanso.classify.construct import FORECAST_TEMPLATE, Base, Construct, Harness, HostRef
from kanso.criteria.integrity import FORECAST_ENTRY
from kanso.errors import PreconditionError, ValidationError
from kanso.schemas import Expectation, Hypothesis, Params, Pins, StrategyFile, StrategyVersion

T = TypeVar("T")

NEVER_COMPOSED: Final = (
    "a forecast is certified, never composed: it places no order, so no strategy version is "
    "made of it and no host run is read beside it"
)


class Forecast(Base):
    id = "forecast"
    needs_host = "none"
    objective_mode = "absolute"
    evaluates = "forecast"

    def harness(
        self, hyp: Hypothesis, host: StrategyFile | None = None, *, version: int | None = None
    ) -> Harness:
        self.classification(hyp)
        if host is not None:
            raise ValidationError(
                f"host: a {self.id} attaches to nothing, but {host.id} was given as its host"
            )
        return Harness(
            construct=self.id,
            hyp=hyp,
            objective_mode=self.objective_mode,
            entrypoint=FORECAST_ENTRY,
            base="",
            template=FORECAST_TEMPLATE,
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
