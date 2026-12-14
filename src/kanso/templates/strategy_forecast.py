"""strategy.py — {{hyp_id}} (construct: forecast). The only file the research loop may edit.

Contract: define `forecast(history, state, config)`. kanso calls it at every origin of the
panel, the warmup's included, with what had become public by that session's decision instant,
and it returns one value per declared horizon, in order, each finite and inside the domain of
the objective's loss. `History` is the only name of kanso this file may read; the allowed
imports are listed in program.md, and anything else fails the strategy_integrity gate.

`state` is this card's own dictionary, empty at its first origin and kept across the rest.
`config` is the file's `Config`, built from its defaults, whose numeric fields are the
parameters the plateau gates move, or `None` where the file declares none, as this one does.
"""

import math

from kanso.forecast.history import History

FALLBACK = 0.5
"""What a horizon is answered where no naive member answers today, early in the warmup: a value
inside the domain of every loss kanso scores, a probability's among them."""


def forecast(history: History, state: dict, config: None) -> list[float]:
    """Baseline seed: per horizon, the mean of today's answers of the naive members the library
    offers this target. It is scored against the strongest of them, chosen after the fact, and a
    mean of forecasts can score above its strongest member or below it; the first card that
    beats this one by the objective's margin is a keep."""
    answers = []
    for h in history.horizons:
        today = [float(history.naive(name, h)[-1]) for name in history.naives()]
        finite = [value for value in today if math.isfinite(value)]
        answers.append(sum(finite) / len(finite) if finite else FALLBACK)
    return answers
