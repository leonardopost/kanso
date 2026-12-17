"""What a forecast's certificate reports of its certification window, struck from the answers its
gates judged.

Arithmetic alone: nothing here reads a catalog, answers a forecaster or moves a verdict. The
certification (`kanso.certify.run`) streams the window, judges its gates, and hands over the two
readings — the certification window's answers with the reference struck on that window, and the
card's own over research — and the hold-out test as its gate recorded it.

**The card is reproduced, or nothing is certified.** `differs` sets a run of the forecaster made
now beside the card's stored answers, bit for bit, over the origins the card answered: the first
origins of any run over the same panel, whether it ends with research or goes on past it. What it
names where they part is a research origin, never one of the certification window.

**The report** (`report`, `kanso.schemas.ForecastReport`) states the skill and its error on both
windows, each fold's, and each horizon's with the naive it was scored against — chosen on the
certification window, as its reference chooses it, with every member's loss there; the hold-out
test copied off its gate's evidence and never struck again; how often the suite measured that test
passing noise, and whether the window is of a kind the suite builds (`kanso.criteria.calibration`);
what the window could resolve (`kanso.certify.power.holdout_power`); and what the answers were
computed and scored on. It holds no number per origin, so nothing a forecaster could be fitted to
leaves the window.

**The family** (`family`) lists the registered forecasts that declare the family the hypothesis
does, each with the hold-out p of its newest certificate at a window sharing a day with this one
and that p Holm-adjusted over the family's declared size. It describes: what judged is the gate's
p against `max_p` over that size.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from math import isfinite
from typing import TYPE_CHECKING

import numpy as np

from kanso.certify import certificate
from kanso.certify.looks import intersect
from kanso.certify.power import holdout_power
from kanso.criteria.calibration import SIZE_WINDOWS, holm_adjusted, size_at, sized
from kanso.criteria.context import ForecastReading
from kanso.criteria.run import ForecastRun
from kanso.criteria.skill import error
from kanso.hyp.validate import registered_forecasts
from kanso.research import forecasting as fc
from kanso.schemas import (
    EvaluatedGate,
    FamilyMember,
    ForecastFamily,
    ForecastReport,
    HoldoutHorizon,
    HoldoutSize,
    HoldoutTest,
    Hypothesis,
)

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.criteria.objectives import ForecastObjective
    from kanso.state import StateStore

__all__ = ["differs", "family", "report"]


def differs(
    now: ForecastRun, card: ForecastRun, days: Sequence[date]
) -> tuple[date, int, float, float] | None:
    """The first answer of `card`'s that `now` does not hold bit for bit — its origin's date in
    `days`, its horizon, what `now` answered there and what the card holds — or `None` where every
    one is the same. A NaN an unscored origin answered is compared by its bits, like any other."""
    count = len(card.forecasts)
    assert now.origins_ns[:count] == card.origins_ns  # both answer one panel from its first session
    mine = now.forecasts[:count]
    if mine.tobytes() == card.forecasts.tobytes():
        return None
    moved = np.argwhere(mine.view(np.uint32) != card.forecasts.view(np.uint32))
    origin, column = (int(index) for index in moved[0])
    return (
        days[origin],
        card.horizons[column],
        float(mine[origin, column]),
        float(card.forecasts[origin, column]),
    )


def report(
    hyp: Hypothesis,
    made: ForecastReading,
    research: ForecastReading,
    objective: ForecastObjective,
    test: EvaluatedGate,
) -> ForecastReport:
    """What `made`, the certification window's answers, showed beside `research`, the card's, with
    `test` the gate that judged the hold-out; its family is the caller's to add (`family`)."""
    reference = made.reference
    scored, read = fc.read_of(made.run, reference, hyp)
    skill, skill_se = objective.compute(made.run, reference)
    research_skill, research_se = objective.compute(research.run, research.reference)
    judged = HoldoutTest.model_validate(
        {name: test.evidence[name] for name in HoldoutTest.model_fields}
    )
    origins = len(scored.z)
    level, passed = size_at(judged.level)
    numpy, python, system, machine = fc.runtime()
    return ForecastReport(
        window_start=reference.window[0],
        window_end=reference.window[1],
        loss=reference.loss,
        tau=reference.tau,
        origins=origins,
        research_origins=fc.answered(research.run),
        skill=skill,
        skill_se=skill_se,
        research_skill=research_skill,
        research_se=research_se,
        folds=list(objective.fold_values(made.run, reference)),
        horizons=[
            HoldoutHorizon(
                h=h,
                skill=scored.horizons[at],
                skill_se=error(scored.influences[:, at], scored.grid),
                naive=reference.strongest[at],
                naive_loss=reference.normaliser[at],
                losses={name: values[at] for name, values in reference.losses.items()},
                events=found.rarer,
                calibration_p=None if found.skipped else found.p,
                calibration_gap=None if found.skipped or not isfinite(found.gap) else found.gap,
            )
            for at, (h, found) in enumerate(zip(reference.horizons, read.horizons, strict=True))
        ],
        test=judged,
        size=HoldoutSize(
            level=level,
            passed=passed,
            windows=SIZE_WINDOWS,
            inside=sized(reference.loss, origins, max(reference.horizons)),
        ),
        power=holdout_power(
            research_se, research.reference.weights, reference.weights, judged.level
        ),
        panel_sha=reference.panel_sha,
        reference_sha=made.run.reference_sha,
        builder=reference.builder,
        numpy=numpy,
        python=python,
        platform=f"{system} {machine}",
    )


def family(
    store: StateStore, hyp: Hypothesis, mine: ForecastReport, sha7: str
) -> ForecastFamily | None:
    """The forecast family `hyp` declares as the certificates stand, `mine` — the report of
    `sha7`'s certificate, about to be written — its own newest; `None` where it declares none."""
    assert hyp.forecast is not None  # a forecast's report is of a file that states one
    declared = hyp.forecast.family
    if declared is None:
        return None
    window = (mine.window_start, mine.window_end)
    others = [
        other
        for other, (spec, _) in registered_forecasts(store, hyp.id).items()
        if spec.family is not None and spec.family.id == declared.id
    ]
    read: dict[str, list[tuple[str, float]]] = {
        member: [
            (held.sha7, held.forecast.test.p)
            for held in certificate.of(store, member)
            if held.forecast is not None
            and intersect((held.forecast.window_start, held.forecast.window_end), window)
        ]
        for member in (hyp.id, *others)
    }
    read[hyp.id].insert(0, (sha7, mine.test.p))
    known = {member: found[0] for member, found in read.items() if found}
    adjusted = dict(
        zip(known, holm_adjusted([p for _, p in known.values()], declared.size), strict=True)
    )
    return ForecastFamily(
        id=declared.id,
        size=declared.size,
        members=[
            FamilyMember(
                hyp_id=member,
                sha7=known[member][0] if member in known else None,
                looks=len(found),
                p=known[member][1] if member in known else None,
                holm_p=adjusted.get(member),
            )
            for member, found in read.items()
        ],
    )
