"""The forecast path's judging arithmetic: what a forecast is scored by, and against what.

A forecaster reports, at each decision instant, one value per declared horizon of a target's
functional — its mean, a τ-quantile, or the probability of an event — and is charged nothing,
because it places no order. What judges it is package arithmetic, never a forecaster's or an
extension's:

* `losses` — the six scoring rules, each in a fixed divergence form, what each is consistent for,
  the supports it admits, the forecasts it accepts and each functional's identification function;
* `targets` — the quantity catalogue (`library/quantities/`), the resolution of a `forecast:`
  block against it, and the arithmetic of every outcome, the instant it became known and the
  same-information partial proxy at each decision instant.

Every instant this package reads is a `ts_init`, and an outcome is defined only where every point
it reads had been sent, so the arithmetic run over a panel cut at any instant agrees with the same
arithmetic over the whole panel wherever the cut holds what it reads.
"""

from __future__ import annotations
