"""The gates that judge a forecast alone: the search correction for its skill, the check of its
calibration, the floor under each horizon's skill, and the test of its skill on the hold-out.

**`deflated_skill`** prices the search behind a forecaster's research skill as the other
deflation gates price theirs: its t — the skill over its error, both the objective's own
(`kanso.criteria.skill`) over the research window's answers and the reference they are scored
against — is held to the maximum t the search's trials reach with no skill in any of them,
resampled jointly from their stored linearised atoms (`kanso.criteria.reality`, statistic
`skill`), every draw no row stands for priced as one more, at the level its readings raise the
plan's threshold to (`gates.priced`). The probability is the share of resampled maxima below the
subject's t, times each unstored draw's chance, so a larger probability is a stronger result.

**At three blocks.** A forecaster's loss differentials persist where volatility does and its
horizons overlap, so the null is drawn at blocks of mean length `b`, `2b` and `4b` — `b` the
cube root of the origins (`reality.block_length`), each at most a quarter of them — each a
check seeded by its block (`gates._resampled`). Where all three are drawn, the reading takes the
smallest of their probabilities and the largest of their bars: the worst of three nulls, and
one reading for `priced`, since it is one gate's one look at the search. Where any one of them
cannot be drawn — too few independent periods, too few stored rows to price the unstored
draws, or a pooled tail too thin to reach the bar — the whole reading falls back to the
expected maximum of the search over the robust spread of its trials' skills, and the evidence
says what became of each block. No probability is taken from the blocks that were drawn
beside one that was not: a check at fewer blocks reads the null short on exactly the searches
whose dependence outlasts the shortest block.

It judges nothing — and passes, saying why — without its threshold, a skill objective, the
research window's answers, or two trials; and the planner must include it, threshold set, from
the search's second draw (`kanso.criteria.library.required_deflation`).

**`forecast_calibration`**, a card gate, reads the card's answers through the identification
function of the functional its block declares (`kanso.criteria.calibration.reading`): at each
horizon a Newey–West `z` of the function's mean, read at the worst long-run factor over the
ladder of lags the card's error is read at (`skill.ladder`), Holm's step-down across the
horizons at `min_p`, and a horizon failing only where it is rejected *and* its relative gap
exceeds `max_gap`. It is declared `required_for` the quantile and probability objectives —
`skill_pinball`, `skill_brier` and `skill_log` — whose skill rewards a forecaster that reads its
own law wrongly unless its calibration is checked, so classification and validation refuse one
of those without it and both its thresholds (`kanso.criteria.library.required_card_gates`).
What its `min_p` bounds, and how little power it has against a five per cent quantile's
miscalibration, is what `kanso.criteria.calibration` states as measured; a reading that skipped
every horizon fails, since a required gate that judged nothing must not pass.

**`horizon_floor`**, a card gate the classifier may name or the operator require, never required
by the toolbox, holds each horizon's own skill to a floor: `S_h − k_se · SE_h ≥ min_skill` at
every horizon, `SE_h` read off that horizon's influence `(d_th − S_h L(y_th, b_th)) / c_h`
(`skill.Scored.influences`) under the objective's fold weights and over the same ladder of lags.
The objective averages its horizons with equal weights, and this is the guard against the
average hiding a horizon worse than its naive.

**`holdout_skill`**, a cert gate, tests the skill on the window it is judged on — the
certification window, whose answers and reference certification hands it (`GateContext.forecast`)
— by the worst of a ladder of p's (`kanso.criteria.calibration.holdout`): a Newey–West p at each
lag of the skill's ladder over the hold-out's origins and a stationary bootstrap-t p at each
block of `blocks`, every entry widened for persistence, all read off the atom `z` — a
Diebold–Mariano test of the loss differentials — and never off the linearised atom a search's
deflation resamples, which passes more noise on a short window of heavy-tailed differentials.
It passes where that p is at most `max_p / m`, `m` the size of the forecast family the
hypothesis declares, one where it declares none: a family of forecasts is judged at a level the
family shares, the operator's statement of how many questions it asks of one hold-out. It is
declared `required_for` every skill objective, so every forecast plan carries it with `max_p`
set (`kanso.criteria.library.plan_complaints`). Its p is never under a thousandth
(`calibration.MIN_ATTAINABLE_P`, recorded as `min_attainable_p`), so a `max_p` whose share of the
family falls under it would pass nothing, and the toolbox refuses such a plan. It judges at that
level at every look the lineage takes at the window (`kanso.certify.looks`), and copies the look
into its evidence where its caller counted one; it strikes no bound across the looks. Its size
is what `kanso.criteria.calibration` states the suite measures, and nothing more.
"""

from __future__ import annotations

from dataclasses import replace
from math import sqrt
from statistics import NormalDist
from typing import ClassVar, Final

import numpy as np

from kanso.criteria import calibration
from kanso.criteria.context import ForecastReading, Gate, GateContext, number, skipped, verdict
from kanso.criteria.gates import (
    EXPECTED_MAXIMUM,
    NO_FORECAST,
    NO_OBJECTIVE,
    NO_READER,
    NO_RESEARCH_RUN,
    NO_SERIES,
    REALITY_CHECK,
    _reading,
    _resampled,
    _searched,
    expected_maximum,
    priced,
    robust_variance,
)
from kanso.criteria.reality import RESAMPLES, Checked, block_length, seed_of
from kanso.criteria.skill import REGISTRY, STATISTIC, Scored, error, score
from kanso.errors import ValidationError
from kanso.forecast.targets import resolve
from kanso.schemas import GateResult

MULTIPLES: Final = (1, 2, 4)
"""The multiples of the cube root of the origins the null is drawn at blocks of."""


def blocks(periods: int) -> tuple[int, ...]:
    """The mean block lengths a skill's null is drawn at over `periods` origins: the cube root
    of them, twice and four times it, each at most a quarter of them, each once."""
    root = block_length(periods)
    return tuple(dict.fromkeys(max(1, min(periods // 4, k * root)) for k in MULTIPLES))


class _DeflatedSkill:
    """The research skill, deflated by how many trials went into selecting it, at three blocks
    (module docstring)."""

    id: ClassVar[str] = "deflated_skill"

    def evaluate(self, ctx: GateContext) -> GateResult:
        floor = number(ctx, "min_probability")
        if floor is None:
            return skipped(self.id, "no minimum was chosen, so no deflation was required")
        objective = None if ctx.hyp.objective is None else REGISTRY.get(ctx.hyp.objective.id)
        if objective is None:
            return skipped(self.id, NO_OBJECTIVE)
        research = ctx.research_forecast
        if research is None:
            return skipped(self.id, NO_RESEARCH_RUN)
        metrics = list(ctx.trial_metrics)
        if len(metrics) < 2:
            return skipped(self.id, "fewer than two trials, so the trial spread is unknown")
        estimate, error = objective.compute(research.run, research.reference)
        if error <= 0:
            return skipped(self.id, "the research skill's influence does not vary")
        searched = _searched(ctx, metrics)
        read = priced(searched, ctx.readings, floor)
        observed = estimate / error
        drawn = _drawn(ctx, metrics, observed, read.level)
        checks = [] if isinstance(drawn, str) else _checked(drawn)
        if isinstance(drawn, str) or len(checks) < len(drawn):
            resampled: object = drawn
            if not isinstance(drawn, str):
                resampled = [
                    {"block": block, "refused": one}
                    if isinstance(one, str)
                    else _block(block, one[0])
                    for block, one in drawn
                ]
            spread = robust_variance(metrics)
            expected = expected_maximum(spread, searched)
            probability = NormalDist().cdf((estimate - expected) / error)
            return verdict(
                self.id,
                probability >= read.level,
                {
                    "method": EXPECTED_MAXIMUM,
                    "resampled": resampled,
                    "probability": probability,
                    "min_probability": floor,
                    **_reading(read),
                    "skill": estimate,
                    "standard_error": error,
                    "expected_maximum": expected,
                    "trial_spread": sqrt(spread),
                    "trials": searched,
                    "prior_trials": ctx.prior_trials,
                    "scored_trials": len(metrics),
                },
            )
        probability = min(checked.probability for _, checked, _ in checks)
        bar = max(checked.bar for _, checked, _ in checks)
        _, _, evidence = checks[0]
        return verdict(
            self.id,
            probability >= read.level,
            {
                "method": REALITY_CHECK,
                "probability": probability,
                "min_probability": floor,
                **_reading(read),
                "skill": estimate,
                "standard_error": error,
                "t": observed,
                "bar": bar * error,
                **{key: value for key, value in evidence.items() if key not in _PER_BLOCK},
                "blocks": [_block(block, checked) for block, checked, _ in checks],
            },
        )


_Drawn = tuple[int, tuple[Checked, dict[str, object]] | str]
"""One block's check, with the evidence it records, or why it could not be drawn."""

_PER_BLOCK: Final = frozenset(
    {
        "stored_probability",
        "unstored_probability",
        "block",
        "seed",
        "tail",
        "effective_periods",
        "widest",
    }
)
"""What a check records of its own block, which the reading lists block by block."""


def _drawn(
    ctx: GateContext, metrics: list[float], observed: float, level: float
) -> list[_Drawn] | str:
    """The check at each of the ladder's blocks over one read of the trials' series, or why
    the series could not be read at all."""
    if ctx.trial_series is None:
        return NO_READER
    series = ctx.trial_series(ctx.research_folds)
    if series is None:
        return NO_SERIES
    held = replace(ctx, trial_series=lambda _folds: series)
    return [
        (block, _resampled(held, metrics, observed, level, block=block))
        for block in blocks(series.own.shape[-1])
    ]


def _checked(drawn: list[_Drawn]) -> list[tuple[int, Checked, dict[str, object]]]:
    """The blocks whose check was drawn, with what each recorded."""
    return [(block, *one) for block, one in drawn if not isinstance(one, str)]


def _block(block: int, checked: Checked) -> dict[str, object]:
    """What a reading records of one block's check."""
    return {
        "block": block,
        "probability": checked.probability,
        "stored_probability": checked.stored,
        "unstored_probability": checked.unstored,
        "bar_t": checked.bar,
        "seed": f"{checked.seed:016x}",
        "tail": checked.tail,
        "effective_periods": checked.effective,
        "widest": checked.widest,
    }


deflated_skill: Final[Gate] = _DeflatedSkill()
"""What the toolbox entry `deflated_skill` resolves to."""


# --- the card's calibration, each horizon's floor, and the hold-out ----------------------------


def _scored(ctx: GateContext) -> tuple[ForecastReading, Scored] | str:
    """The forecaster's answers over the gate's window scored against their reference, or why
    they cannot be: the hypothesis is scored on no skill objective, or no answers over the window
    were supplied. A reference struck for another loss than the objective's is refused, as the
    objective refuses one: its caller built the wrong reference."""
    spec = ctx.hyp.forecast
    objective = None if ctx.hyp.objective is None else REGISTRY.get(ctx.hyp.objective.id)
    if spec is None or objective is None:
        return NO_OBJECTIVE
    reading = ctx.forecast
    if reading is None:
        return NO_FORECAST
    if reading.reference.loss != objective.loss:
        raise ValidationError(
            f"{objective.id}: scores the {objective.loss} loss, and the reference scores "
            f"{reading.reference.loss}; a reference is built for the objective it scores"
        )
    return reading, score(reading.run, reading.reference)


def _horizon(found: calibration.Horizon) -> dict[str, object]:
    """What a calibration reading records of one horizon: what was judged, and the readings
    reported beside it and never judged."""
    return {
        "horizon": found.horizon,
        "origins": found.origins,
        "mean": found.mean,
        "z": found.z,
        "p": found.p,
        "gap": found.gap,
        "rarer": found.rarer,
        "outside": found.outside,
        "skipped": found.skipped,
        "rejected": found.rejected,
        "failed": found.failed,
        "mincer_zarnowitz": None
        if found.mincer_zarnowitz is None
        else list(found.mincer_zarnowitz),
        "recalibration": None if found.recalibration is None else list(found.recalibration),
        "reliability": [
            {"origins": each.origins, "forecast": each.forecast, "observed": each.observed}
            for each in found.reliability
        ],
    }


class _ForecastCalibration:
    """Each horizon's calibration, judged under Holm across the horizons (module docstring)."""

    id: ClassVar[str] = "forecast_calibration"

    def evaluate(self, ctx: GateContext) -> GateResult:
        min_p, max_gap = number(ctx, "min_p"), number(ctx, "max_gap")
        if min_p is None or max_gap is None:
            return skipped(self.id, "no min_p and max_gap were chosen, so no calibration was read")
        read = _scored(ctx)
        if isinstance(read, str):
            return skipped(self.id, read)
        reading, scored = read
        assert ctx.hyp.forecast is not None  # `_scored` reads no forecast without the block
        target = resolve(ctx.hyp.forecast)
        reference = reading.reference
        origins = np.flatnonzero(reference.scored)
        found = calibration.reading(
            reference.y[origins],
            reading.run.forecasts[origins].astype(np.float64),
            reference.horizons,
            target.functional,
            target.support,
            reference.tau,
            scored.grid.lags,
            min_p,
            max_gap,
        )
        return verdict(
            self.id,
            found.passed,
            {
                "functional": target.functional,
                "support": target.support,
                "tau": reference.tau,
                "lags": list(scored.grid.lags),
                "min_p": min_p,
                "max_gap": max_gap,
                "reason": found.reason,
                "horizons": [_horizon(each) for each in found.horizons],
            },
        )


class _HorizonFloor:
    """Each horizon's skill, less `k_se` of its own errors, at or above `min_skill` (module
    docstring)."""

    id: ClassVar[str] = "horizon_floor"

    def evaluate(self, ctx: GateContext) -> GateResult:
        floor, k_se = number(ctx, "min_skill"), number(ctx, "k_se")
        if floor is None or k_se is None:
            return skipped(
                self.id, "no min_skill and k_se were chosen, so no horizon was held to a floor"
            )
        read = _scored(ctx)
        if isinstance(read, str):
            return skipped(self.id, read)
        reading, scored = read
        horizons = []
        for at, (horizon, share) in enumerate(
            zip(reading.reference.horizons, scored.horizons, strict=True)
        ):
            spread = error(scored.influences[:, at], scored.grid)
            held = share - k_se * spread
            horizons.append(
                {
                    "horizon": horizon,
                    "skill": share,
                    "standard_error": spread,
                    "floor": held,
                    "passed": held >= floor,
                }
            )
        below = [each["horizon"] for each in horizons if not each["passed"]]
        return verdict(
            self.id,
            not below,
            {
                "min_skill": floor,
                "k_se": k_se,
                "lags": list(scored.grid.lags),
                "below": below,
                "horizons": horizons,
            },
        )


class _HoldoutSkill:
    """The skill on the window judged, by the worst widened p of a ladder, at `max_p` over the
    family's size (module docstring)."""

    id: ClassVar[str] = "holdout_skill"

    def evaluate(self, ctx: GateContext) -> GateResult:
        found = self._judge(ctx)
        if ctx.looks is None:
            return found
        counted = {
            "look": ctx.looks.look,
            "looks": ctx.looks.looks,
            "lineage": list(ctx.looks.lineage),
        }
        return found.model_copy(update={"evidence": {**found.evidence, **counted}})

    def _judge(self, ctx: GateContext) -> GateResult:
        """The verdict, or the skip, before the look is copied in."""
        max_p = number(ctx, "max_p")
        if max_p is None:
            return skipped(self.id, "no max_p was chosen, so no hold-out test was made")
        read = _scored(ctx)
        if isinstance(read, str):
            return skipped(self.id, read)
        reading, scored = read
        assert ctx.hyp.forecast is not None  # `_scored` reads no forecast without the block
        family = ctx.hyp.forecast.family
        size = 1 if family is None else family.size
        level = max_p / size
        lags = scored.grid.lags
        drawn = blocks(len(scored.z))
        seed = seed_of((ctx.strategy_sha, reading.run.reference_sha), STATISTIC, RESAMPLES, 0)
        held = calibration.holdout(scored.z, scored.grid, lags, drawn, seed)
        worst = max(held.entries, key=lambda entry: entry.p)
        return verdict(
            self.id,
            held.p <= level,
            {
                "skill": held.skill,
                "standard_error": held.error,
                "p": held.p,
                "max_p": max_p,
                "family": None if family is None else family.id,
                "family_size": size,
                "level": level,
                "min_attainable_p": calibration.MIN_ATTAINABLE_P,
                "origins": len(scored.z),
                "lags": list(lags),
                "blocks": list(drawn),
                "seed": f"{seed:016x}",
                "worst": {"kind": worst.kind, "length": worst.length},
                "entries": [
                    {
                        "kind": entry.kind,
                        "length": entry.length,
                        "factor": entry.factor,
                        "p": entry.p,
                    }
                    for entry in held.entries
                ],
            },
        )


forecast_calibration: Final[Gate] = _ForecastCalibration()
"""What the toolbox entry `forecast_calibration` resolves to."""

horizon_floor: Final[Gate] = _HorizonFloor()
"""What the toolbox entry `horizon_floor` resolves to."""

holdout_skill: Final[Gate] = _HoldoutSkill()
"""What the toolbox entry `holdout_skill` resolves to."""
