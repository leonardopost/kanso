"""The criteria toolbox: what kanso can measure, and what counts as proof.

Two kinds of thing live here. An **objective** is the one scalar a run optimises, chosen
for a hypothesis by a deterministic predicate rather than by an agent, and computed
fold-wise so that every metric arrives with its standard error, and a card's difference
from the run's best with the error the keep rule must clear. A **gate** is a test with a
verdict and its evidence, carrying no default and no threshold: which gates run, and with
which values inside the declared ranges, is decided at runtime — by the classifier for the
card stage, by the planner for certification.

Both are declared as YAML in `library/`, and that catalogue is what the agents read. The
framework's own opinions are only the structural invariants: the objective set is total,
so classification always has one to write; a plan names real gates at their real stages
with values inside their ranges, includes every required gate and reaches all three
stages; and a gate that cannot reach its context passes while saying what it did not have,
so a certificate's verdict is the conjunction of the tests that actually ran.

Everything is evaluated on a `CardRun`: one window's return series, equity curve, closed
trades and fills, extracted once by the runner with costs already applied, and cut into
contiguous equal calendar folds on demand.
"""

from __future__ import annotations

from kanso.criteria.context import (
    DatasetFacts,
    DeployedBook,
    Gate,
    GateContext,
)
from kanso.criteria.integrity import (
    ALLOWED_IMPORTS,
    DENIED_ATTRIBUTES,
    DENIED_BUILTINS,
    DENIED_IDENTIFIERS,
    SCOPED_FILES,
)
from kanso.criteria.library import (
    applicable_objectives,
    catalogue,
    check_folds,
    check_params,
    criteria_version,
    forecast_objectives,
    gates,
    objectives,
    pending_required,
    plan_complaints,
    plannable,
    plannable_for,
    required_card_gates,
    resolve_bound,
    resolved_ranges,
    validate_plan,
)
from kanso.criteria.objectives import SHARPE_FAMILY, ForecastObjective, Objective
from kanso.criteria.quantities import (
    drawdown_pct,
    edge_bps,
    periods_per_year,
    sharpe,
    standard_error,
)
from kanso.criteria.run import (
    Adjustment,
    CardRun,
    Fill,
    ForecastRun,
    FundingPayment,
    Held,
    Sized,
    Trade,
)

__all__ = [
    "plan_complaints",
    "pending_required",
    "plannable",
    "plannable_for",
    "ALLOWED_IMPORTS",
    "DENIED_ATTRIBUTES",
    "DENIED_BUILTINS",
    "DENIED_IDENTIFIERS",
    "SCOPED_FILES",
    "SHARPE_FAMILY",
    "Adjustment",
    "CardRun",
    "DatasetFacts",
    "DeployedBook",
    "Fill",
    "ForecastObjective",
    "ForecastRun",
    "FundingPayment",
    "Held",
    "Sized",
    "Gate",
    "GateContext",
    "Objective",
    "Trade",
    "applicable_objectives",
    "catalogue",
    "check_folds",
    "check_params",
    "criteria_version",
    "drawdown_pct",
    "edge_bps",
    "forecast_objectives",
    "gates",
    "objectives",
    "periods_per_year",
    "required_card_gates",
    "resolve_bound",
    "resolved_ranges",
    "sharpe",
    "standard_error",
    "validate_plan",
]
