"""The forecast path: what scores a forecast and against what, and how a forecaster is run.

A forecaster reports, at each decision instant, one value per declared horizon of a target's
functional — its mean, a τ-quantile, or the probability of an event — and is charged nothing,
because it places no order. What judges it is package arithmetic, never a forecaster's or an
extension's:

* `losses` — the six scoring rules, each in a fixed divergence form, what each is consistent for,
  the supports it admits, the forecasts it accepts and each functional's identification function;
* `targets` — the quantity catalogue (`library/quantities/`), the resolution of a `forecast:`
  block against it, and the arithmetic of every outcome, the instant it became known and the
  same-information partial proxy at each decision instant;
* `panel` — the decision panel a forecaster reads: the sessions and their decision instants off
  the target's calendar, every instrument placed on the target's slots by `ts_init` in the share
  basis of the panel's first session and each one's basis at every decision instant, the daily
  bars and signals as of each decision instant, the calendar's sessions ahead of each, and the
  target's stream checked against the calendar;
* `naive` — the naive library (`library/naive/`): the same-information forecasters every forecast
  is scored against, each member's arithmetic, which members a target admits and which a window
  makes eligible, and the strongest-naive rule that picks the bar per horizon after the fact under
  the objective's own weights;
* `reference` — a run's reference: the outcomes, every offered member's forecasts, the scored set
  and its fold weights, and the strongest member and its loss per horizon, read once from a panel
  and turned into canonical bytes and back.

What runs it is the package's too, apart from the engine:

* `wire` — the stream a card's parent writes to the forecaster's child and the answers it reads
  back: a header, the forecaster's file, and one row per origin holding what had become public by
  that origin's decision instant and was not sent before it, each cut from the panel;
* `history` — `History`, the one thing of kanso a forecaster's file may import, and the only
  thing it reads: read-only views of the rows the child has been sent, the outcomes known and the
  quantities of the catalogue computed over them;
* `child` — the engine-free process that loads a forecaster's file, re-checks every row against
  the span and the instants before it reads it, calls `forecast(history, state, config)` at each
  origin and writes its answer, exiting 2 on a refused stream and only then;
* `runner` — the parent side: a card over the research panel alone, refused over any other
  window or a panel that reads past it, and the lock-step stream it runs — which certification
  alone may run besides, and nothing does yet — that writes row `t` only once answer `t − 1` is
  read, to a child in an empty room outside the workspace with no catalog, under the engine
  runner's wall-time and memory watch, and hands the answers back as a `ForecastRun` or a crash
  naming its reason.

What reads them back is `records`: a hypothesis's forecasters, each the newest card of its bytes
that answered to a result, aligned at its research window's scored origins beside the outcomes
and the naive forecasts there, refused where two runs' references disagree on what was forecast.

Every point is placed, and every outcome stamped, by its `ts_init`: a bar's `ts_event` is read only
to state its price in the panel's share basis and to check the calendar against the stream, and
never decides when anything is handed over. An outcome is defined only where every point it reads
had been sent, so the arithmetic run over a panel cut at any instant agrees with the same
arithmetic over the whole panel wherever the cut holds what it reads.
"""

from __future__ import annotations
