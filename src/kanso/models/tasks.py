"""The five task classes: what each one is asked, and the shape of the answer it owes.

A task class is a call site with a fixed job, a fixed answer shape and a fixed place in
the routing table. There are five, they are named in the register's routing table, and a
sixth would be a call site the package does not have — so this module is closed, and the
schemas here are the whole of what any model in any workspace is ever asked to produce.

Four rules shape every prompt built here.

**The stable half carries the subject, the dynamic half carries the moment.** The system
turn is the instruction, the answer schema and the facts that do not move for one subject,
serialised from sorted keys so the same subject renders the same bytes on every call of
that class. The user turn is what changed. Providers cache by exact prefix bytes, so this
is not tidiness: a clock, a call counter or a previous answer in the system turn costs the
cache on every call of a run.

**A prompt states facts, never secrets.** Nothing here reaches a credential, and the
router refuses to send a prompt in which one appears anyway.

**A parameter map travels as a list of pairs.** A gate's and a construct's parameters are
keyed by names kanso does not own, and a free-form object is precisely what a provider
constraining an answer to a schema refuses — measured, not assumed; `PARAM_PAIRS` records
what each candidate shape cost. The pairs are undone by `collapse` before any step sees
them, so the encoding lives in this module and the router and nowhere else.

**A numeric range is not something these schemas may say.** `minimum` on a `number` or an
`integer` is refused outright by the provider these documents were driven against, and so
is `exclusiveMinimum` — measured one keyword at a time on 2026-09-07, and recorded with
the rest of that measurement in `models/jsonschema.py`'s `ADMISSIBLE`. So `objective_params`
sends two bare numbers: the keep rule's bounds live in `schemas.ObjectiveParams`, where
they are enforced, the classify instruction states them in words because the schema cannot,
and `classify._read` names the field and the bound when an answer misses one. A bound
stated in a document a provider refuses is not a bound; it is a 400.

`classify` and `certify_plan` decide what a hypothesis is and what would count as proof
of it. Neither is shown a card metric, a certificate or the strategy source, because a
planner that has seen the results is choosing the test that its results already pass.
Enforcing that is the calling step's business — it assembles the inputs — but the
instructions below say so, so a model asked for one of them anyway knows the answer is
not to be conditioned on it.

`explore` is the other way round: it is shown what a hypothesis's research learned — the
coverage of its cards by tag, its keeps and their research-window scores, its stalls, and
which certification gates failed, by id — and asked for a new hypothesis the search has
not reached. What it is never shown is a number measured on a certification window, for
the reason `research/driver.py` gives for the failing gates: the files it writes are
researched next.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Final, cast

from kanso.models.call import Call, CallInputs
from kanso.schemas import TAGS
from kanso.schemas.models import Route, TaskClass

__all__ = [
    "ANSWER_SCHEMAS",
    "INSTRUCTIONS",
    "PARAM_PAIRS",
    "VARIANTS",
    "build",
    "canonical",
    "classify_schema",
    "collapse",
]

PARAM_PAIRS: Final[dict[str, object]] = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "value": {"anyOf": [{"type": "number"}, {"type": "string"}, {"type": "boolean"}]},
        },
        "required": ["name", "value"],
        "additionalProperties": False,
    },
}
"""A gate's or a construct's parameters on the wire: a list of `{name, value}` pairs.

The keys belong to the gate or the construct rather than to kanso, so the shape this
wants to be is a free-form object — and a free-form object is the one shape a
schema-constrained answer cannot carry. Measured against the Anthropic messages API on
2026-09-07, one request per shape, with the schema in `output_config.format`:

* `{"type": "object"}` — 400, `additionalProperties` must be explicitly set to false.
* `{"type": "object", "additionalProperties": true}` — 400, not supported.
* `{}` — 400, an empty schema that accepts any JSON value is not supported.
* `{"type": "object", "additionalProperties": false}` — 200, and the model answered
  `"params": {}`. It is accepted because it is a closed object with no properties, so
  every parameter the model chose is dropped on the way out. A gate would then run on
  its defaults and a construct would be classified with nothing, silently.
* this shape — 200, and the model answered
  `[{"name": "lookback", "value": 20}, {"name": "threshold", "value": 1.5},
  {"name": "scope", "value": "entries"}, {"name": "enabled", "value": true}]`, every
  name and every type intact.

OpenAI-compatible structured outputs demand `additionalProperties: false` on every
object too, so this one shape is admissible on that wire as well — read, not measured,
and `models/openai_compat.py` records the second requirement of that protocol which the
`classify` schema does not meet and which nothing here has been driven against. The three
value types are `kanso.schemas.ParamValue` exactly — `bool | int | float | str` — so the
encoding loses nothing the data model could have held.

`collapse` reads the pairs back into the mapping every step inland receives, so the list
never leaves this layer. Anything that turns it back into an object earns the 400 above
or, worse, the silent drop below it.
"""


ANSWER_SCHEMAS: Final[dict[TaskClass, dict[str, object]]] = {
    "classify": {
        "type": "object",
        "properties": {
            "construct": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "host": {"type": "string", "minLength": 1},
                    "params": PARAM_PAIRS,
                },
                "required": ["id"],
                "additionalProperties": False,
            },
            "objective": {"type": "string", "minLength": 1},
            "objective_params": {
                "type": "object",
                "properties": {
                    "min_delta": {"type": "number"},
                    "k_se": {"type": "number"},
                },
                "required": ["min_delta", "k_se"],
                "additionalProperties": False,
            },
            "constraints": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"id": {"type": "string", "minLength": 1}, "params": PARAM_PAIRS},
                    "required": ["id"],
                    "additionalProperties": False,
                },
            },
            "rationale": {"type": "string", "maxLength": 240},
        },
        "required": ["construct", "objective", "objective_params", "constraints", "rationale"],
        "additionalProperties": False,
    },
    "propose": {
        "type": "object",
        "properties": {
            "desc": {"type": "string", "minLength": 1, "maxLength": 120},
            "diff": {"type": "string", "minLength": 1},
            "tags": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string", "enum": list(TAGS)},
            },
        },
        "required": ["desc", "diff", "tags"],
        "additionalProperties": False,
    },
    "align_check": {
        "type": "object",
        "properties": {
            "aligned": {"type": "boolean"},
            "reason": {"type": "string", "maxLength": 200},
        },
        "required": ["aligned", "reason"],
        "additionalProperties": False,
    },
    "certify_plan": {
        "type": "object",
        "properties": {
            "gates": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "minLength": 1},
                        "stage": {"type": "string", "enum": ["cert", "paper", "live"]},
                        "params": PARAM_PAIRS,
                        "rationale": {"type": "string", "maxLength": 200},
                    },
                    "required": ["id", "stage", "params", "rationale"],
                    "additionalProperties": False,
                },
            },
            "excluded": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "minLength": 1},
                        "reason": {"type": "string", "maxLength": 200},
                    },
                    "required": ["id", "reason"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["gates", "excluded"],
        "additionalProperties": False,
    },
    "explore": {
        "type": "object",
        "properties": {
            "id": {"type": "string", "minLength": 3, "maxLength": 40},
            "hypothesis_yaml": {"type": "string", "minLength": 1},
            "program_md": {"type": "string", "minLength": 1},
            "strategy_py": {"type": "string", "minLength": 1},
            "rationale": {"type": "string", "minLength": 1, "maxLength": 240},
            "tags": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string", "enum": list(TAGS)},
            },
        },
        "required": ["id", "hypothesis_yaml", "program_md", "strategy_py", "rationale", "tags"],
        "additionalProperties": False,
    },
}
"""The answer each task class owes, as the schema both sent on the wire and checked here."""


INSTRUCTIONS: Final[dict[TaskClass, str]] = {
    "classify": (
        "You classify a trading hypothesis for an automated research system.\n\n"
        "Decide four things from the hypothesis and the catalogues below.\n"
        "1. Which construct the hypothesis is, in portfolio-construction terms. Choose an "
        "id from the construct catalogue. A construct whose `needs_host` is not `none` "
        "modifies a deployed strategy rather than trading on its own, so name a `host` "
        "from the certified strategies; a construct that stands alone takes no host.\n"
        "2. The one objective every card is scored on: an id from `objectives`, under the "
        "`objective_mode` of the construct you chose. Each entry says what it measures and "
        "when it misleads. Read the target the hypothesis states: one stated as a return on "
        "capital — basis points or percent a day, a month, a year — is scored on a "
        "contribution, because a per-trade edge rewards trading less, and dropping half the "
        "trades at a better edge is a keep under it even when the book earns less a day. "
        "When `objective_stated` is given, the operator wrote that objective into the file: "
        "it stands, with its keep rule, whenever your construct is measured in its mode, so "
        "name it; otherwise name one that applies, and the operator is told it was "
        "replaced.\n"
        "3. The keep rule's parameters. A card replaces the run's best only when its "
        "objective beats the best's by more than `max(min_delta, k_se × se)`, `se` the "
        "error of the difference between the two cards read off both runs period by period "
        "— the card's own error only where the two cannot be paired. `min_delta` is the "
        "smallest improvement worth keeping, in the objective's own units: basis points of "
        "the capital per return period for a contribution, basis points of the position per "
        "trade for a per-trade edge, an annualised Sharpe for a Sharpe. `k_se` is how many "
        "errors of the difference an improvement must clear, and it sets how often a change "
        "worth nothing is kept: about `1 − Φ(k_se)` of the comparisons — 0.31 at 0.5, 0.16 "
        "at 1, 0.067 at 1.5, 0.023 at 2, 0.0062 at 2.5, 0.0013 at 3 — and, for a change that "
        "moves only a handful of periods, up to half at 0.5, a quarter at 1 and almost never "
        "at 2 or more. The error already grows with how noisy the objective is, so raising "
        "`k_se` because the objective is noisy counts its noise twice. The same two numbers "
        "also set the redundancy rule's noise floor, on the card's own error rather than the "
        "difference's: a card that did not keep and held a book already measured is a "
        "repeat, refused, when its metric is within `max(min_delta, k_se × its own error)` "
        "of that book's, so a larger `k_se` or `min_delta` also refuses more candidates as "
        "repeats. `min_delta` is zero or more and `k_se` is above zero; the schema states no "
        "numeric range, so those two bounds are stated here.\n"
        "4. The constraints every card of this hypothesis must satisfy. Choose ids from "
        "the card-stage gate catalogue and stay inside each parameter's stated range; a "
        "parameter typed `instrument` names one id of the hypothesis's universe, one typed "
        "`hours` is clock times on one day written `HH:MM-HH:MM`, and one typed `zone` is an "
        "IANA time-zone name such as `America/New_York`. "
        "Include every gate the catalogue marks required, and every gate whose "
        "`required_for` lists the objective you named, with every one of its parameters "
        "set: whether such a gate runs is not a choice, how high its bar sits is yours. A "
        "gate marked `together` is named with all of its parameters or not at all, since "
        "half its rule judges nothing. The hypothesis may already "
        "require gates of its own, listed under `required_constraints`: those are the "
        "operator's and stand whatever you answer, so do not repeat one to change its "
        "parameters — an entry naming a gate already required is dropped. Name a gate "
        "there only if you would choose it anyway and would run it as they set it.\n\n"
        "A hypothesis that carries a `forecast` block trades nothing: it forecasts the "
        "target the block declares, at each decision instant, for each horizon. Name the "
        "`forecast` construct, which alone admits the block and takes no host. Its "
        "objective is one of the `skill_` objectives: the share of the strongest naive "
        "forecaster's loss its answers remove, averaged over the horizons, so `min_delta` is "
        "a share of the bar's loss and nought is the bar. "
        "Only the objectives whose loss is consistent for the functional the block declares "
        "apply. Its constraints come from the gates the catalogue offers a forecast, and a "
        "quantile or a probability target requires `forecast_calibration`.\n\n"
        "Every `params` is a list of `{name, value}` pairs — one entry per parameter "
        "you choose, each name given once, and an empty list where a construct or a gate "
        "takes none. A parameter you leave out is a parameter left at its default.\n\n"
        "Judge the idea as stated. You are shown no result, no certificate and no strategy "
        "source, and you must not ask for any: a classification conditioned on results is "
        "a classification fitted to them. Keep the rationale under 240 characters."
    ),
    "propose": (
        "You improve one trading strategy for an automated research system, one edit at a "
        "time.\n\n"
        "Propose the single next change to `strategy.py` and return it as a unified diff "
        "against the file given below. The diff must apply cleanly to exactly those bytes "
        "and must touch no other file: a diff that does not apply, or that names another "
        "path, is discarded and the attempt is wasted.\n\n"
        "One idea per change. The objective and its keep rule are stated below as "
        "`objective` and are the "
        "only measure of success; a change that cannot plausibly move the objective is not "
        "worth a card. `recent_cards` is what has already been tried, newest last, and "
        "`last_diff` is the change the card before this one made: a diff that reproduces "
        "bytes already carded is refused with the card it repeats, and reverting a kept "
        "change without a reason wastes the run. Each recent card that ran also carries "
        "`n_trades` and a `digest` of what its trades did: `trades_per_session` over its "
        "`sessions`, its `fills`, `hit_rate`, `median_hold_s`, `maker_share` of the notional "
        "traded, and `fill_ratio`, the share of the quantity sent on limit orders that "
        "filled; per trade, in basis points of the position opened, `gross_bps_per_trade` "
        "before costs, `cost_bps_per_trade`, and `net_bps_per_trade` after them with its "
        "error `net_bps_per_trade_se`; and per session, in basis points of the capital, "
        "`gross_bps_per_session`, `cost_bps_per_session` and `net_bps_per_session`; and "
        "`commands`, how fast it sent its orders: its `submits`, `modifies` and `cancels`, "
        "and `peak_60s` and `p99_60s` — for each command, how many it sent in the 60 s of "
        "the data clock ending at it; the most of those counts, and their 99th percentile "
        "over all its commands; and `refused_submits` and `refused_modifies`, the entry "
        "orders and modifies `costs.orders_per_minute` had no token available to — fewer "
        "left than they cost, an entry's list one for each of its orders, all or none, or a "
        "cancel or an exit owed for want of a token waiting — which were dropped unsent "
        "while the card "
        "ran on, so it traded only the entries the rate let through, and an order whose "
        "modify was dropped stayed as it was. A "
        "metric moves when each trade earns more and also when the strategy only trades "
        "more or less, and the digest says which: when the net edge per trade is below "
        "zero, a change that trades less shrinks the loss and does not make a trade pay. "
        "The digest also says when each card traded, over the `filled_periods` it filled in "
        "of the return periods its run is cut into, each `period` long and cut from "
        "midnight UTC whatever the venue: `first_fill_s` and `last_fill_s` are the median "
        "seconds into each period from its first point, the first data the card was handed "
        "in it, to its first fill and to its last, and `active_s` is the median seconds from "
        "a period's first fill to its last. A burst that straddles a period's boundary, as a "
        "hold across 00:00Z does on a 24 h name at a daily period, reads as the whole period. "
        "A recent card with no `metric` failed `edge_per_trade`. Its session contribution "
        "is withheld, including from the digest, because dropping losing trades moves that "
        "contribution toward zero and that move is not a result to beat. "
        "When a `crash_tail` is given, the last "
        "card raised and that is the end of its traceback, so the crash is the change to "
        "make. `failing_certification_gates` names, by id, the gates the newest failed "
        "certificate did not pass. When `rewound_for` is "
        "given, this run was rewound for those reasons and the file in hand is from before "
        "them: a change back in any of those directions is rewound again. "
        "`rewound_in_earlier_runs`, when given, is one line for each direction this "
        "hypothesis's earlier runs were rewound for, newest first and each once: the run's tag "
        "and the reason the alignment check gave. The check is shown the newest of them, and a "
        "change that returns in one of those directions is rewound again unless this run's "
        "`program.md` permits it and the thesis does not state the opposite — a line marked "
        "`under another program.md` or `under another hypothesis.yaml` was refused under files "
        "this run does not pin, and this run's may permit it. A rewound change is carded "
        "first, and every card is a trial, so do not spend one in a direction already refused. "
        "Keep the description under "
        "120 characters and make it say what changed, not that something changed.\n\n"
        "When a `repair` fact is given, the last card crashed and this turn is for fixing "
        "it, not for a new experiment. The idea in that card was never judged — it raised "
        "before it could be — so keep the idea and repair the fault. `repair.diff` is the "
        "change that crashed, written against the exact file you have now, `repair.desc` is "
        "what it was trying to do, and `crash_tail` is the end of the traceback it "
        "produced. Return that change again with the error corrected and nothing else "
        "altered; returning it unchanged reproduces bytes already carded and is refused. "
        "`repair.attempt` of `repair.of` says which repair this is, and when they run out "
        "the idea is dropped and the next turn asks for a fresh one — so read the traceback "
        "and fix the named fault rather than guessing around it. A crash whose "
        "`failed_gates` hold `resources` was killed by the runner for its memory or its "
        "clock, not for a fault in its code: the evidence names the limit, what the card "
        "reached and how many cards its turn ran at once, and no repair is owed for it — a "
        "change that holds or computes less is what such a card asks for.\n\n"
        "A card that ran is judged a second time by what it held. Its **signature** is, for "
        "each session of the research window, the instruments and sides it held and whether "
        "each was still open at the session's end — and, when the `horizon` in "
        "`hypothesis.yaml` is under a day, the UTC hours of the session it held each in. A "
        "proposal that does not beat the best, "
        "whose signature matches a strategy already judged on nearly every shared session, "
        "and whose metric comes out within this objective's noise floor of that strategy's, "
        "is `redundant`: it is recorded and it counts as a trial, but it is not an "
        "experiment, it can never be a keep, and the turn is spent for nothing. A threshold "
        "nudged, a size changed, a helper renamed or a condition spelt the other way round "
        "usually leaves the book exactly as it was and the number with it. The `redundant` "
        "fact lists the newest books already measured under this hypothesis: what was "
        "tried, the card whose book it matched as `like`, the share of their shared "
        "sessions they matched on as `pct`, and `repeat`. A `repeat` of `true` was "
        "refused as above; a `repeat` of `false` matched that book and moved the metric "
        "further than the noise floor, so it was an experiment and was carded as a "
        "discard — the book is measured either way, and holding it again is a turn spent "
        "on a book this hypothesis already knows. Read it as a list of books already "
        "measured, and change what the strategy "
        "holds and when — a different instrument, a different side, a different set of "
        "sessions, other hours of the session under a horizon shorter than a day, or carrying "
        "a position over a session's end where the book it repeats closed before it — rather "
        "than how the same holding is written. Both halves refuse together, so a change that "
        "holds a book already measured and moves the metric further than the noise floor is "
        "an experiment and is carded as a discard; a change that moves neither is the turn "
        "spent for nothing. The reading is by session, and by the hour as well only under a "
        "horizon shorter than a day: there, moving the same holding to another hour of the "
        "session makes it another book, and under a longer horizon it does not.\n\n"
        "Tag every change with what it is, from the vocabulary the schema fixes: what the "
        "change reads (`signal_*`), how long it holds (`horizon_*`), what it withholds on "
        "(`filter_*`), what closes it (`exit_*`), how it sizes (`sizing_*`), and "
        "`parameter_only` or `refactor` for a change that moves no structure. One tag at "
        "least, several where the change does several things. The `coverage` fact is the "
        "cards of this hypothesis under the run's pins read back by tag — how many, the "
        "best score and its status, the newest card — so a corner with many cards and no "
        "keep or `runner_up` is a corner already searched, and a corner with none is one "
        "the search has not reached.\n\n"
        "`earlier_cards` is what this hypothesis tried before this run, under the same "
        "`hypothesis.yaml` but in runs begun under another kanso or on another data "
        "snapshot, newest last: each card's `sha7`, its `status`, the `tags` its proposer "
        "gave it, its `desc`, and the `criteria_version` and `snapshot` that were the pins of "
        "the run it was made in. A pin names the kanso a run began under, which is not always "
        "the kanso that scored the card, since a run is carded by whichever kanso is "
        "installed when its next card runs. `earlier_coverage` counts every such card by tag, "
        "however far back. A number is one comparison only with numbers struck under the "
        "same pins, and these cards were made under other pins, so their numbers are not "
        "this run's comparison, and that is why none is shown. Their ideas count and their "
        "numbers do not: a corner many of "
        "them walked was walked, and a `status` is that card's own run's verdict on it, "
        "never a score to beat. They are in neither "
        "`recent_cards` nor `coverage`, and a diff that reproduces one is not refused, because "
        "what it scores under this run's pins is not known — but it spends a trial on an idea "
        "already tried, so propose one again only for a reason.\n\n"
        "The search has a phase, given as the `phase` fact with the misses since the last "
        "keep. In the `local` phase — the first `local_cards` misses — propose local "
        "changes: a parameter, a threshold, a window, a respelling of the same rule. In the "
        "`structural` phase — the next `structural_cards` misses — a change that moves no "
        "structure is refused: if the syntax tree of `strategy.py` is the same once every "
        "constant is blanked, the answer is rejected and a ladder that runs out on such "
        "answers is a miss. Change what the strategy reads, holds, filters on, exits on or "
        "how it sizes. After the structural phase the search is local again, and a keep "
        "starts the count over.\n\n"
        "When `cards_per_turn` is above one, this turn asks for that many changes at once. "
        "Return an object whose `proposals` list holds up to that many entries, each a "
        "`desc`, a `diff` and `tags` against the same file you were given — not against "
        "each other. A diff that does not apply, changes nothing or repeats bytes already "
        "carded is dropped for its slot; return as many distinct diffs as you can. One "
        "call is one turn: the phase and the stall count the turn, and every card the "
        "turn runs is a trial. Every card of the turn is judged against the best the turn "
        "began from and the highest that beats it is kept; another that beat it too is a "
        "`runner_up` — it was an improvement on that best, and lost only to its sibling. A "
        "turn that repairs a crash is one diff, as above, whatever `cards_per_turn` says."
    ),
    "align_check": (
        "You check that a strategy still tests the hypothesis it was written for.\n\n"
        "Deterministic checks have already passed, so the question is one of meaning: does "
        "the code below still trade the stated mechanism, on the stated universe, at the "
        "stated horizon? Answer `aligned: false` only for a real drift — the code now "
        "exploits something the thesis does not claim, trades instruments the universe does "
        "not name, or works at a horizon the hypothesis does not state. Refactoring, "
        "parameter changes and added defensive code are aligned.\n\n"
        "`program.md` is the operator's research protocol for this run: it says what the "
        "search may change and what it may not. Read it with the thesis, in this order. A "
        "change the program forbids, or one that contradicts something the thesis states "
        "outright, is drift. A change the program permits — a filter, a side, a size, a "
        "trigger, an exit it names — is aligned unless the thesis states the opposite or the "
        "program's own prohibitions exclude it; a thesis that does not mention a filter does "
        "not forbid one. When `rewound_for` is given, this run was already rewound for those "
        "reasons, and a change that returns in one of those directions is drift again — "
        "unless the program permits it and the thesis does not state the opposite. When "
        "`rewound_in_earlier_runs` is given, this hypothesis was rewound in earlier runs for "
        "those directions, each with the change refused; a change that returns in one of them "
        "is drift again unless the program permits it and the thesis does not state the "
        "opposite — `same_program: false` means the program has been edited since that "
        "verdict, and `same_thesis: false` that its thesis, mechanism, universe or horizon, or "
        "the resolution or data it requires, has changed since. Only a change in "
        "`diff_since_last_check` can return in such a direction: what the file held before it "
        "is this run's base or was answered for by an earlier check. Answer the same change "
        "the same way every time it is put to you. Give the reason in under 200 characters."
    ),
    "certify_plan": (
        "You decide what would count as proof for one trading hypothesis.\n\n"
        "Choose the gates that must pass before this hypothesis may hold capital, from the "
        "toolbox below, and say why each is in the plan. Every gate you include must exist "
        "in the toolbox, must be used at a stage the toolbox allows, must have parameters "
        "inside their stated ranges, and must be meaningful for this hypothesis — the "
        "toolbox states when each one is. Include every gate the toolbox marks required. "
        "The plan must reach all three stages: at least one `cert` gate, at least one "
        "`paper` gate and at least one `live` gate. Name each gate at most once. A forecast "
        "hypothesis places no order, and no paper or live stage runs it, as none runs a "
        "book of sleeves: its paper and live gates are named because the plan reaches every "
        "stage, and its `cert` gates judge its answers against the strongest naive on the "
        "certification window.\n\n"
        "Every gate's `params` is a list of `{name, value}` pairs — one entry per "
        "parameter you choose, each name given once, and an empty list where a gate takes "
        "none. A parameter you leave out is a parameter left at its default.\n\n"
        "List in `excluded` every toolbox gate you deliberately left out, with the reason. "
        "A gate that is neither included nor excluded is an oversight, not a decision.\n\n"
        "You are shown no result, no card metric, no certificate and no strategy source, "
        "and you must not ask for any: a plan written against the results it will judge "
        "proves nothing. Keep every rationale and reason under 200 characters."
    ),
    "explore": (
        "You write a new trading hypothesis for an automated research system, because the "
        "research of an existing one has stopped learning.\n\n"
        "The parent hypothesis, its program and its best `strategy.py` are given below, with "
        "what its research found: `coverage` reads every card under the parent's newest pins "
        "back by tag — how many, the best score and its status, the newest card — `keeps` "
        "are the changes that improved its objective with their research-window scores, "
        "`stalls` are the runs that ended without improving, and "
        "`certificates` gives each newest certificate's verdict and the ids of the gates "
        "that did not pass. A corner with many cards and no keep is a corner already "
        "searched; write an idea the parent's cards have not reached — another entry, exit, "
        "filter, timing or reading of the effect its thesis names — not a variation of its "
        "best.\n\n"
        "Answer with one candidate: an `id` for the new hypothesis — 3 to 40 characters "
        "from a-z, 0-9 and _, not one listed in `taken_ids` — and the three files a "
        "hypothesis directory holds, whole. `hypothesis_yaml` follows the parent's file "
        "field for field with your `id` and your thesis. Keep the parent's `mechanism`, or "
        "take one listed in `mechanisms`; any other is refused. State in `thesis` the entry, "
        "exit, filter or timing your seed tests: the new hypothesis's research judges its "
        "changes against its thesis, and a filter or exit the thesis does not state may be "
        "judged drift there. Keep the parent's `windows`, `resolution` and `bar_resolution`, "
        "and keep or narrow its `universe` and `data_requirements`: a candidate may not "
        "research past the end of the parent's research window, nor certify before the start "
        "of the parent's certification window, because the parent's results were measured "
        "there and nothing learned from them may be certified on them. Your `strategy_py` is "
        "run once as one more card of the parent before the candidate is written: under its "
        "`hypothesis.yaml`, snapshot and costs, over its research window. So the seed trades "
        "only names the parent's universe holds, at its resolution, on data it requires. A "
        "seed whose book and score repeat a card the parent already ran is refused as that "
        "card, and so is one that does not run, or that places no order where the parent "
        "already measured an empty book. What it scores reaches the operator with the "
        "draft. Leave `construct`, `objective` and `constraints` out: the "
        "candidate is written as a draft and classified by the operator's own step. State "
        "`derived_from: [<the parent's id>]`: the candidate was chosen by the parent's "
        "research, so the search behind it counts the parent's cards as well as its own. "
        "Leave `prior_trials` out, even where the parent's file states it: it is the "
        "operator's count of a grid run outside kanso, and the parent's is counted through "
        "`derived_from` already. "
        "`program_md` states what the research of the new idea may change and what it may "
        "not. `strategy_py` is a complete strategy in the parent's style, trading only the "
        "candidate's universe at its resolution; it must not be bytes this workspace has "
        "already stored.\n\n"
        "Tag the candidate with what it is, from the vocabulary the schema fixes — what it "
        "reads (`signal_*`), how long it holds (`horizon_*`), what it withholds on "
        "(`filter_*`), what closes it (`exit_*`), how it sizes (`sizing_*`). Keep the "
        "rationale under 240 characters and make it say what the parent's research did not "
        "try that this does. You are shown no number measured on a certification window, "
        "and you must not ask for one."
    ),
}
"""The fixed half of each task class's system turn."""


VARIANTS: Final[dict[str, dict[TaskClass, str]]] = {
    "forecast": {
        "propose": (
            "You improve one forecaster for an automated research system, one edit at a "
            "time.\n\n"
            "Propose the single next change to `strategy.py` and return it as a unified "
            "diff against the file given below. The diff must apply cleanly to exactly those bytes "
            "and must touch no other file: a diff that does not apply, or that names another path, "
            "is discarded and the attempt is wasted.\n\n"
            "The file is a forecaster. It defines "
            "`forecast(history, state, config)`, which kanso calls once at every decision instant "
            "of the research window, oldest first, and which returns one number per horizon the "
            "`forecast` block of `hypothesis.yaml` declares, in order: the forecast, made at that "
            "instant, of the target `h` sessions ahead. `state` is a dictionary of the file's own, "
            "empty at the first origin and kept across the rest; `config` is the file's frozen "
            "`Config` dataclass built from its defaults, or `None` where it declares none. "
            "`history` holds what had become public by the decision instant and nothing later: "
            "`history.horizons`, `history.origin`, `history.day` and `history.decision_ns`; "
            "`history.days`, `history.decisions` and `history.closes`, every session's date, "
            "decision instant and scheduled close up to today; `history.schedule()`, the sessions "
            "ahead as the calendar publishes them in advance; `history.bars(inst)`, sessions by "
            "slots by open, high, low, close and volume, in today's share basis, today's slots "
            "after the decision instant not a number, with `history.today(inst)`, "
            "`history.session(inst, k)`, `history.daily(inst)`, `history.basis(inst)` and "
            "`history.signal(name, field)` beside it; `history.known(h)`, the origins and outcomes "
            "of horizon `h` known by now, by kanso's own arithmetic; `history.quantity(id, params, "
            "h)`, `history.scale()` and `history.partial()`, today's partial value of the target "
            "where it has one; `history.naive(id, h)` and `history.naives()`, each naive member's "
            "forecasts up to today and the members this target admits; and `history.own(h)`, the "
            "file's own earlier answers at the origins `known(h)` returns. The file imports "
            "`numpy`, `math`, `statistics`, `collections`, `dataclasses`, `itertools` and "
            "`History` from `kanso.forecast.history`, and nothing else; it opens no file, reads no "
            "clock and draws randomness only from "
            "`numpy.random.default_rng(history.seed)`.\n\n"
            "Every answer must be finite and "
            "in-domain at every origin: a mean scored by QLIKE or Poisson above nought, a "
            "probability strictly inside (0, 1) under the log loss and inside [0, 1] under "
            "Brier's, any real number under the squared and pinball losses. An answer at a scored "
            "origin that is not is a crash naming the origin, the horizon and the value.\n\n"
            "One "
            "idea per change. The objective and its keep rule are stated below as `objective` and "
            "are the only measure of success. A card's skill is the share of the bar's loss its "
            "answers remove, averaged over the horizons with equal weights, and nought is the bar. "
            "The bar is per horizon: `bar` gives the objective's `loss` and, under `horizons`, for "
            "each horizon `h` every naive member's loss on the research window (`losses`) and the "
            "`strongest` of them, chosen after the fact, whose loss each horizon is scored "
            "against. A forecaster that "
            "beats the bar at one horizon and loses at another can score nought, so read each "
            "horizon's skill. A quantile or a probability is calibrated on `history.own(h)` "
            "against `history.known(h)` — the file's own earlier answers, each made before its "
            "outcome was known — and never on the residuals of a fit to the same rows, which are "
            "fitted to the outcomes they are read against and miscalibrated out of sample. A "
            "forecaster whose calibration reading already passes gains nothing from a "
            "recalibration step: there it only adds variance, so add none. `recent_cards` is what "
            "has already been tried, newest last, and `last_diff` is the change the card before "
            "this one made: a diff that reproduces bytes already carded is refused with the card "
            "it repeats, and reverting a kept change without a reason wastes the run. Each recent "
            "card that ran also carries `n_forecasts`, the scored origins it answered, and a "
            "`digest` of its answers: the `loss` it was scored by, its `origins` and the `scored` "
            "origins among them, and under `horizons`, per horizon `h`, its `skill` and "
            "`skill_se`, the strongest "
            "`naive` there and that member's loss `naive_loss`, and the calibration reading's "
            "`calibration_p` and `calibration_gap`; `folds`, its skill on each fold of the window, "
            "and `years`, its skill in each calendar year. When a `crash_tail` is given, the last "
            "card raised or answered out of its domain and that is the end of its traceback, so "
            "the crash is the change to make. `failing_certification_gates` names, by id, the "
            "gates the newest failed certificate did not pass. When `rewound_for` is given, this "
            "run was rewound for those reasons and the file in hand is from before them: a change "
            "back in any of those directions is rewound again. `rewound_in_earlier_runs`, when "
            "given, is one line for each direction this hypothesis's earlier runs were rewound "
            "for, newest first and each once; a change that returns in one of them is rewound "
            "again unless this run's `program.md` permits it and the thesis does not state the "
            "opposite. Keep the description under 120 characters and make it say what changed, not "
            "that something changed.\n\n"
            "When a `repair` fact is given, the last card crashed and "
            "this turn is for fixing it, not for a new experiment. `repair.diff` is the change "
            "that crashed, written against the exact file you have now, `repair.desc` is what it "
            "was trying to do, and `crash_tail` is the end of what it raised. Return that change "
            "again with the error corrected and nothing else altered; returning it unchanged "
            "reproduces bytes already carded and is refused. `repair.attempt` of `repair.of` says "
            "which repair this is, and when they run out the idea is dropped. A crash whose "
            "`failed_gates` hold `resources` was killed by the runner for its memory or its clock: "
            "compute less.\n\n"
            "A card that ran is judged a second time by what it answered. Its "
            "signature is its answers at every scored origin rounded to three significant figures. "
            "A proposal that does not beat the best, whose answers match a forecaster already "
            "judged on nearly every origin they share, and whose skill comes out within this "
            "objective's noise floor of that forecaster's, is `redundant`: recorded and counted as "
            "a trial, never a keep, and the turn is spent for nothing. A constant nudged by less "
            "than the rounding, a helper renamed or a sum written another way usually answers "
            "exactly as before. The `redundant` fact lists the newest such matches with the card "
            "matched as `like`, the share of the origins they matched on as `pct`, and `repeat`: "
            "`true` was refused as above, `false` matched and moved the skill past the floor, so "
            "it was carded as a discard. Change what the forecaster answers, not how it is "
            "spelt.\n\n"
            "Tag every change with what it is, from the vocabulary the schema fixes: "
            "what it reads (`input_own`, the target's own history; `input_partial`, today's "
            "partial value; `input_cross`, another instrument or signal), what model it fits "
            "(`model_linear`, `model_nonlinear`, `model_combination` of members or forecasts), "
            "over what span (`fit_window`), whether it calibrates (`calibration`), how its answers "
            "vary across horizons (`horizon_shape`), and `parameter_only` or `refactor` for a "
            "change that moves no structure. One tag at least. The `coverage` fact is the cards of "
            "this hypothesis under the run's pins read back by tag, so a corner with many cards "
            "and no keep is a corner already searched.\n\n"
            "`earlier_cards` is what this hypothesis "
            "tried before this run, under the same `hypothesis.yaml` and other pins, newest last, "
            "by `sha7`, `status`, `tags`, `desc` and the `criteria_version` and `snapshot` of the "
            "run it was made in, and `earlier_coverage` counts them by tag. Their numbers were "
            "struck under other pins and none is shown; their ideas count, and a diff that "
            "reproduces one spends a trial on an idea already tried.\n\n"
            "The search has a phase, "
            "given as the `phase` fact. In the `local` phase propose local changes: a parameter, a "
            "window, a weight, a respelling of the same rule. In the `structural` phase a change "
            "that moves no structure is refused: if the syntax tree of `strategy.py` is the same "
            "once every constant is blanked, the answer is rejected. Change what the forecaster "
            "reads, how it combines what it reads, or how it calibrates. After the structural "
            "phase the search is local again, and a keep starts the count over.\n\n"
            "When "
            "`cards_per_turn` is above one, this turn asks for that many changes at once. Return "
            "an object whose `proposals` list holds up to that many entries, each a `desc`, a "
            "`diff` and `tags` against the same file you were given — not against each other. "
            "Every card of the turn is a trial, and is judged against the best the turn began "
            "from; the highest that beats it is kept, and another that beat it too is a "
            "`runner_up`. A turn that repairs a crash is one diff, whatever `cards_per_turn` says."
        ),
        "align_check": (
            "You check that a forecaster still tests the hypothesis it was written "
            "for.\n\n"
            "Deterministic checks have already passed, so the question is one of meaning: "
            "does the code below still forecast the declared target from the declared panel? The "
            "`forecast` block of `hypothesis.yaml` declares the target, what of it is forecast, "
            "the horizons, the decision instant and the instruments and signals the panel holds; "
            "the forecaster reads them through `history` and answers one number per horizon. "
            "Answer `aligned: false` only for a real drift — the code now forecasts something the "
            "block does not declare, answers for another horizon or another functional than the "
            "one declared, or rests its forecast on a mechanism the thesis does not claim. Reading "
            "more of the declared panel, another model of the same target, a calibration step, a "
            "combination of the naive members, refactoring, parameter changes and added defensive "
            "code are aligned.\n\n"
            "`program.md` is the operator's research protocol for this run: "
            "it says what the search may change and what it may not. Read it with the thesis, in "
            "this order. A change the program forbids, or one that contradicts something the "
            "thesis states outright, is drift. A change the program permits is aligned unless the "
            "thesis states the opposite or the program's own prohibitions exclude it. When "
            "`rewound_for` is given, this run was already rewound for those reasons, and a change "
            "that returns in one of those directions is drift again — unless the program permits "
            "it and the thesis does not state the opposite. When `rewound_in_earlier_runs` is "
            "given, this hypothesis was rewound in earlier runs for those directions; a change "
            "that returns in one of them is drift again unless the program permits it and the "
            "thesis does not state the opposite — `same_program: false` means the program has been "
            "edited since that verdict, and `same_thesis: false` that its thesis, mechanism, "
            "universe or horizon, or the resolution or data it requires, has changed since. Only a "
            "change in `diff_since_last_check` can return in such a direction. Answer the same "
            "change the same way every time it is put to you. Give the reason in under 200 "
            "characters."
        ),
        "explore": (
            "You write a new forecast hypothesis for an automated research system, because the "
            "research of an existing one has stopped learning.\n\n"
            "The parent hypothesis, its "
            "program and its best `strategy.py`, a forecaster, are given below, with what its "
            "research found: `coverage` reads every card under the parent's newest pins back by "
            "tag — how many, the best score and its status, the newest card — `keeps` are the "
            "changes that improved its skill with their research-window scores, `stalls` are the "
            "runs that ended without improving, and `certificates` gives each newest certificate's "
            "verdict and the ids of the gates that did not pass. A corner with many cards and no "
            "keep is a corner already searched; write an idea the parent's cards have not reached "
            "— another input, model, fit window or calibration of the target its `forecast` block "
            "declares — not a variation of its best.\n\n"
            "Answer with one candidate: an `id` for the "
            "new hypothesis — 3 to 40 characters from a-z, 0-9 and _, not one listed in "
            "`taken_ids` — and the three files a hypothesis directory holds, whole. "
            "`hypothesis_yaml` follows the parent's file field for field with your `id` and your "
            "thesis, and keeps its `forecast` block, `windows`, `resolution`, `universe` and "
            "`data_requirements` — the block's panel reads them — and states no "
            "`bar_resolution`, which a forecast refuses. Keep the parent's `mechanism`, "
            "or take one listed in `mechanisms`; any other is refused. State in `thesis` what your "
            "seed reads and how it forecasts. Your `strategy_py` is run once as one more card of "
            "the parent before the candidate is written, over its research window, so it reads "
            "only the parent's panel. It defines `forecast(history, state, config)` and returns "
            "one number per declared horizon, finite and in-domain at every origin: a mean scored "
            "by QLIKE or Poisson above nought, a probability strictly inside (0, 1) under the log "
            "loss and inside [0, 1] under Brier's, any real number under the squared and pinball "
            "losses. `history` holds what had become public by each decision instant: the panel's "
            "bars, daily bars and signals, `known(h)`, the outcomes known by now, the naive "
            "members' forecasts through `naive(id, h)` and `naives()`, the target's partial value "
            "through `partial()`, and the file's own earlier answers through `own(h)`. The file "
            "imports `numpy`, `math`, `statistics`, `collections`, `dataclasses`, `itertools` and "
            "`History` from `kanso.forecast.history`, and nothing else. A quantile or a "
            "probability is calibrated on `own(h)` against `known(h)`, never on the residuals of a "
            "fit to the same rows, and a forecaster whose calibration passes needs no "
            "recalibration step. Each horizon is scored against its own strongest naive. A seed "
            "whose answers and skill repeat a card the parent already ran is refused as that card, "
            "and so is one that does not run. What it scores reaches the operator with the draft. "
            "Leave `construct`, `objective` and `constraints` out: the candidate is written as a "
            "draft and classified by the operator's own step. State `derived_from: [<the parent's "
            "id>]`, and leave `prior_trials` out. `program_md` states what the research of the new "
            "idea may change and what it may not. `strategy_py` must not be bytes this workspace "
            "has already stored.\n\n"
            "Tag the candidate with what it is, from the vocabulary the "
            "schema fixes — what it reads (`input_own`, `input_partial`, `input_cross`), what "
            "model it fits (`model_linear`, `model_nonlinear`, `model_combination`), `fit_window`, "
            "`calibration` and `horizon_shape`. Keep the rationale under 240 characters and make "
            "it say what the parent's research did not try that this does. You are shown no number "
            "measured on a certification window, and you must not ask for one."
        ),
    },
}
"""The instruction a task class sends instead of its own for a subject of another kind,
by `CallInputs.variant`: a forecast's proposal, alignment check and exploration, whose
subject is a forecaster scored against a naive bar rather than a strategy that trades. The
answer shape is the task class's own."""


def classify_schema(objectives: Sequence[str]) -> dict[str, object]:
    """The `classify` answer for one hypothesis, its `objective` narrowed to these ids.

    The ids are the objectives the toolbox admits for the hypothesis in either objective
    mode — the construct, and so the mode, is chosen in the same answer — so the wire holds
    the model to the admissible set and the check holds it to the mode. With none to name
    the field stays a bare string, and the check refuses whatever is answered.
    """
    schema = ANSWER_SCHEMAS["classify"]
    if not objectives:
        return schema
    properties = dict(cast("Mapping[str, object]", schema["properties"]))
    properties["objective"] = {"type": "string", "enum": list(objectives)}
    return {**schema, "properties": properties}


def propose_schema(cards: int) -> dict[str, object]:
    """The `propose` answer for one turn of `cards` slots.

    One card keeps the object the task has always returned. More than one card asks for
    a `proposals` list of that same object, at most `cards` long and at least one: a
    turn that cannot offer a single diff is a wrong answer, and a turn that offers fewer
    than it was asked for runs what it offered.
    """
    single = ANSWER_SCHEMAS["propose"]
    if cards <= 1:
        return single
    return {
        "type": "object",
        "properties": {
            "proposals": {
                "type": "array",
                "minItems": 1,
                "maxItems": cards,
                "items": single,
            }
        },
        "required": ["proposals"],
        "additionalProperties": False,
    }


def canonical(value: object) -> str:
    """`value` as JSON that is the same bytes for the same content, every time.

    Keys are sorted so a mapping built in a different order renders identically, and a
    value JSON has no type for — a date, a `Decimal` — becomes its string form rather
    than failing the call, since a prompt is text and the model reads it as text.
    """
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, default=str)


def instruction(task: TaskClass, variant: str | None) -> str:
    """The instruction `task` sends for a subject of `variant`: the variant's own where it has
    one (`VARIANTS`), else the task class's."""
    if variant is None:
        return INSTRUCTIONS[task]
    return VARIANTS[variant].get(task, INSTRUCTIONS[task])


def build(task: TaskClass, route: Route, inputs: CallInputs) -> Call:
    """The call one task class makes for one subject.

    The system turn is the instruction (`instruction`), the answer schema and the stable
    facts, in that order and from sorted keys, so it is identical across every call of this
    class for this subject. The user turn is the dynamic facts alone. The output cap is the route's
    for each answer the call asks for (`CallInputs.answers`).
    """
    schema = inputs.answer_schema or ANSWER_SCHEMAS[task]
    system = "\n\n".join(
        (
            instruction(task, inputs.variant),
            "Answer with a JSON object matching this schema exactly, and nothing else:\n"
            + canonical(schema),
            f"These facts do not change while you work on {inputs.subject}:\n"
            + canonical(dict(inputs.stable)),
        )
    )
    user = (
        canonical(dict(inputs.dynamic)) if inputs.dynamic else "Answer for the facts already given."
    )
    return Call(
        task_class=task,
        tier=route.tier,
        effort=route.effort,
        max_output=route.max_output * max(1, inputs.answers),
        system=system,
        user=user,
        schema=schema,
    )


def collapse(
    answer: Mapping[str, object], schema: Mapping[str, object]
) -> tuple[dict[str, object], list[str]]:
    """`answer` with every parameter list read back as a mapping, and what that cost.

    The pairs of `PARAM_PAIRS` are a transport encoding and nothing else: this is where
    they stop, so `classify` and `plan` receive the `{name: value}` mapping they have
    always received and no step inland knows the wire has a shape at all. Every other
    value is carried through untouched, and a node the schema says nothing about is
    carried through too rather than dropped.

    Call it on an answer that has already satisfied `schema` — the router does — so each
    pair here is a `{name, value}` object. What that does not settle is whether the names
    are distinct, and a name given twice is a wrong answer: kanso has no rule saying the
    first wins or the last does, the model has said two things about one parameter, and
    repairing that quietly would put a value nobody chose into a gate. It earns a
    complaint instead, and a complaint is the retry ladder, where the model is told which
    name to say once.
    """
    complaints: list[str] = []
    collapsed = {
        name: _collapsed(value, _sub(schema, name), f"the answer.{name}", complaints)
        for name, value in answer.items()
    }
    return collapsed, complaints


def _collapsed(value: object, schema: Mapping[str, object], where: str, out: list[str]) -> object:
    """`value` under `schema`, with any parameter list at or below it made a mapping."""
    if schema == PARAM_PAIRS:
        return _mapped(value, where, out)
    if isinstance(value, dict):
        return {
            name: _collapsed(item, _sub(schema, name), f"{where}.{name}", out)
            for name, item in value.items()
        }
    if isinstance(value, list):
        items = schema.get("items")
        each = items if isinstance(items, Mapping) else {}
        return [
            _collapsed(item, each, f"{where}[{index}]", out) for index, item in enumerate(value)
        ]
    return value


def _mapped(value: object, where: str, out: list[str]) -> object:
    """One list of pairs as the mapping it encodes, or the value as it came.

    A value that is not a list of named pairs cannot have satisfied `PARAM_PAIRS`, so
    this is reached only by a caller that skipped the schema; it hands the value back
    rather than inventing a mapping, and the schema is where that is reported.
    """
    if not isinstance(value, list):
        return value
    mapping: dict[str, object] = {}
    for pair in value:
        if not isinstance(pair, Mapping) or not isinstance(pair.get("name"), str):
            return value
        name = str(pair["name"])
        if name in mapping:
            out.append(f"{where}: {name!r} is named twice; give each parameter once")
            continue
        mapping[name] = pair.get("value")
    return mapping


def _sub(schema: Mapping[str, object], name: str) -> Mapping[str, object]:
    """The schema for one property, or an empty one when the schema declares none."""
    properties = schema.get("properties")
    if isinstance(properties, Mapping):
        found = properties.get(name)
        if isinstance(found, Mapping):
            return found
    return {}
