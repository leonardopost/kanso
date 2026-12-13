# Constructs

A **construct** is what a hypothesis *is* in portfolio-construction terms: a whole strategy,
a rule that gates another strategy's entries, an exposure layered over one, an exit rule, a
return forecast, an execution tactic, an allocation rule. `kanso classify` assigns exactly
one, and that assignment decides what the hypothesis attaches to, what its objective
measures, and what class the lane's `strategy.py` has to define. `docs/concepts.md` covers
the surrounding vocabulary; this page is the catalogue.

**The catalogue is the domain, not a menu of what this version implements.** Four of the
constructs below cannot be run in this version, and they are in the catalogue anyway. A
taxonomy that names only what is built teaches an operator to misclassify their own idea —
a forecast that does not trade by itself gets written up as a sleeve, and the thing that
gets measured is the wrapper somebody improvised around it rather than the forecast. So
classification accepts a construct this build cannot run, records it honestly, and the
refusal waits until a run is begun. It is late on purpose.

Each construct is a YAML file in `src/kanso/classify/constructs/` naming an `impl` module,
and the loader refuses an implementation whose declarations disagree with the file — so the
description the classifier reads and the object the runner uses cannot drift apart. A
workspace extension adds constructs through the same item shape; `docs/extensions.md`.

*Every transcript below is real output from a workspace made by `kanso init --demo`, with
hypotheses written for these examples against its shipped `demo_mr` sleeve. Where a refusal
arrives inside a longer report — a card's own summary, or a traceback — the parts that are
not the refusal are elided as `…`.*

## The catalogue

| id | what it is | attaches to | objective | 0.1.0 |
|---|---|---|---|---|
| `sleeve` | A self-contained strategy — signal, entries, exits, sizing — with its own book and P&L attribution. Becomes a new strategy in the portfolio. | nothing | absolute | **runnable** |
| `filter` | A conditioning rule that gates a host's entries: regime, trend, volatility, calendar or liquidity conditions (`scope: time`), or which instruments the host may trade (`scope: instrument`). | a sleeve | relative | **runnable** |
| `overlay` | An exposure modification layered on a host without changing its signal: scaling (volatility targeting, drawdown control) and/or hedge legs (beta, tail, currency, delta). | a sleeve (`host: portfolio` is refused at registration; the seam is under `allocation`) | relative | **runnable** on a sleeve; the portfolio host is a seam |
| `exit` | Exit logic added to or replacing a host's: stops, targets, time exits, trailing rules. | a sleeve | relative | **runnable** |
| `alpha` | A return forecast that does not trade by itself; combined with other alphas inside an alpha-combining sleeve. | a sleeve | absolute | classification only |
| `execution` | How a host's orders are worked: order types, passive or aggressive tactics, slicing — implementation shortfall. | a sleeve | relative | classification only |
| `allocation` | Capital or risk allocation across sleeves: risk parity, regime switching, a strategy of strategies. | the portfolio | relative | classification only |
| `sleeve_book` | A fixed-weight book of other hypotheses' research bests, measured and certified as one subject. | nothing (its `members`) | absolute | **carded and certified**; no stage runs one yet |
| `forecast` | A forecast of a declared target at declared horizons, scored by its skill against the strongest naive of a library; it places no order. | nothing (its `forecast` block) | absolute | a seam, the forecast runner, which this version does not ship: classified, refused at `research begin`; never composed |

Four declarations carry all of that, and each one refuses something.

- **`needs_host`** — `none`, `sleeve` or `portfolio`. A hypothesis whose construct needs a
  host and names none is refused at validation, and so is one that names a host the
  workspace has not certified and composed. A sleeve that names a host is refused too: it
  attaches to nothing.
- **`objective_mode`** — `absolute` or `relative`. This chooses the objective, together with
  the horizon; an objective that does not apply is refused by name, with the applicable ones
  listed.
- **`evaluates`** — `backtest` or `forecast`: whether a card of it is a backtest of the
  orders it places or a forecast's answers scored against a naive. A file that states no
  `forecast` block is classified onto a construct that does not evaluate a forecast, and
  `kanso classify` sends the crossing back to the model with the complaint. A file that states
  one (`docs/workspace.md`) and that validation admits is classified onto `forecast`, the one
  construct that evaluates a forecast, which the forecast runner runs.
- **`runnable`** — whether this build can execute it. `false` means classifiable and
  nothing more.

A construct may also declare **`params`**, a fixed set of names with a fixed set of values
each. Two declare any: `filter`, `scope`, one of `time` or `instrument`; and `sleeve_book`,
`weighting`, one of `inverse_vol` or `equal`. A parameter the
construct does not declare, or a value outside its set, is refused by `hyp validate` and
`hyp add` (exit 3). The check is the construct's own — the same call the runner makes when it
builds the harness — so a classification validation admits is one a run accepts:

```
$ kanso hyp validate hypotheses/demo_f2/hypothesis.yaml
error: construct.params.scope: 'sideways' is not one of time, instrument
```

## The five runnable constructs

### `sleeve`

A strategy of its own. It attaches to nothing, its objective is measured on its own run, and
the lane's `strategy.py` defines a class `Strategy` subclassing
`kanso.nautilus.strategy.KansoStrategy` with a `config_cls` beside it. That config's own
numeric fields — its ints and floats, not its booleans and not the capital and risk limits
the framework injects — are exactly what the `param_plateau` certification gate perturbs, so
what you make a config field is what you are claiming a plateau for.

Composition makes a certified sleeve **a version of its own strategy**: version 1 when the
strategy does not exist yet, and version n+1 — a bare sleeve, `attached: []` — when the
sleeve is certified again with different bytes or under another engine. It is the only
construct that creates a strategy; every other runnable one adds a version to a strategy a
sleeve already made. The paper stage then replaces the version it holds with the new one and
retires it, and a construct that was attached to the old version stays there until its own
certification against the new one. A universe of more than one instrument is one book at each
instant (`docs/concepts.md`, Delivery): `on_bar` of the first name sees every name's last
close for that instant, and a fill against another instrument of the instant is at that
close.

### `filter`, `overlay` and `exit`

The three that attach to a certified sleeve. All three share one shape: the lane's
`strategy.py` defines a class `Modifier` subclassing
`kanso.nautilus.strategy.KansoModifier`, tagged with its construct id, whose `evaluate(ctx)`
returns a `Decision`. A modifier is an engine actor, not a strategy, so its config subclasses
`KansoModifierConfig`.

Each construct owns exactly one part of a `Decision`, and the host reads that part through
one hook:

| construct | sets | the host hook that consults it | what it may do |
|---|---|---|---|
| `filter` | `allow: bool` | `before_entry` | withhold an entry the host's signal asked for. It never changes the signal |
| `overlay` | `scale: float ∈ [0, 1]`, `hedges: [Hedge]` — or, under `sizing`, `clips: [Clip]` | `size`, `hedges` (on a host entry); `on_data` (on the overlay's grain) | resize what the signal already asked for, and add or take off legs beside it — including while the host is already holding |
| `exit` | `exit: bool` | `before_exit` | close an open position, with the last word over the host's own exit logic — cancelling the host's resting orders on the closing side that would cut it, and asking again for what they or a cancel still in flight hold back until it is closed, whatever the host cancels |

`Decision.neutral(construct)` is the identity for that part — the answer that leaves the
host exactly as it was. It is what the shipped stub returns, which is why the baseline card
of an attached construct scores zero: the modifier changed nothing, and a relative objective
differences the combined run against the host's own. `min_trades` is not differenced: it counts
every trade of the combined run, the host's included, so the neutral answer clears any floor
at or below the host's own count. A floor that asks a modifier for trades of its own sits
above the host's count, and a host that composes a new version moves that count.

**An overlay has two clocks.** `evaluate` runs once inside every host **entry**, before
the host's order and any exit it placed in the same handler have filled, and answers
`scale` plus any legs placed beside that order. `on_data` runs once per cohort of the
overlay's own grain — the host's grain when they match, or a finer grain the overlay
hypothesis declares — after every handler of that cohort and never while a market order
of the sleeve is unfilled, and answers legs only (`scale` is ignored). A clipper that fires
while the host is sitting in a name therefore does not wait for the next host buy, and a
leg it asked for at one instant is filled before it is asked again. The shipped `on_data`
is silence, so an overlay that only scales at entry is unchanged. On the data clock
`ctx.qty` is 0, `ctx.side` is empty and `ctx.instrument_id` is the last name of the
cohort; `ctx.prices` is the last print of every name at the finest grain loaded, which is
what an order fills against. `ctx.book` is the host sleeve's own signed position per name
— under a `sizing` rule with its unfilled market orders applied and its overlays' clips
left out — and `ctx.clips` is what the overlays hold the same way. `ctx.balance` is the host
sleeve's account at that moment, as `self.balance` reads it. On an unsized host, a hedge leg that
opens or grows exposure is cut to the room the book can fund, like an entry, with the legs
submitted before it counted; what it closes is never cut. A leg in a name the host has seen
no price for is placed at the quantity asked, uncut, since there is no price to size it at;
once it fills the harness marks it at its own cost until the name prints.

**A sized overlay names clips.** When its hypothesis declares `sizing`, the overlay answers
`Decision(clips=(Clip(instrument, side),))` and the harness sizes the clip to the overlay's
own budget — the whole of it, in whole lots, at the last print — holds one clip at a time,
and takes it off whole on `Clip(instrument, "FLAT")`. `Hedge`, `hedges=` and `scale=` are
refused on a sized overlay and `Clip` on one without a budget, statically by
`strategy_integrity` and again at the boundary; the neutral answer is the identity on both.
A budgeted overlay attaches to a budgeted host (`kanso hyp validate` pairs them, and holds
the overlay's book to the ceilings its own file declares), its `capital` is the whole book
its cards run on, and the host's own share and the overlay's clips are told apart even in
one name, so the host's exit never takes a clip with it. The clips are told apart by each
clip order's filled quantity, which a split does not restate, so a clip held open across an
ex-date its venue applies is attributed at the share count it was filled in — the host's own
share and the clip's `FLAT` both read that old count — until it is taken off. At a host flip
the overlay is
asked through `evaluate` with the leg the host is entering and its clips in view, and legs
it answers there settle with the flip at one price; a flatten left to `on_data` lands one
cohort later, which on a daily host under a one-second overlay is the next morning's first
print.

When the overlay's resolution is finer than the host's, the runner loads both grains and
the host's `on_bar` still runs only on the host grain; the host's orders then fill on the
finer book (`docs/concepts.md`, Delivery). A composed version records the overlay's grain
and its budget in its manifest, so a stage node and a `--strategy` replay load what a card
did.

Several modifiers may be attached to one sleeve, and they compose without conferring: an
entry needs **every** filter to allow it, scales multiply, hedge legs are the union, and
**any** exit rule closes the position. An unset field is silence, not a "no".

**A modifier that answers a question it was not asked is refused.** A filter that also
returns a `scale` is a modifier wired to the wrong construct, and letting it through would
change the host in a way the construct's objective never measures:

```
$ kanso research card demo_filter --desc "a filter that also scales"
…
kanso.errors.ValidationError: decision: a filter construct answers allow and set scale as well
```

Two more refusals worth meeting before you meet them by accident.

**The entrypoint class is named, not discovered.** A sleeve card loads `Strategy`; a
modifier card loads `Modifier`. Rename it and the card crashes rather than running something
else that happens to be in the file:

```
$ kanso research card demo_filter --desc "rename the entrypoint class"
…
kanso.errors.ValidationError: strategy.py: defines no class Modifier subclassing KansoModifier; a modifier is run by loading Modifier from the file
```

Both of those are recorded as `crash` cards: `research card` exits 0, the lane's
`strategy.py` is restored from `best`, and the traceback tail is what the card carries. A
strategy that cannot be loaded is a failed experiment, not a failed command.

**A construct's `params` are handed to the modifier's config as keyword arguments.** A
`filter` classified with `scope: time` is constructed as `Config(scope="time", …)`, so a
config that does not declare `scope` is a config that cannot receive the classification. It
is refused when the harness is built, which for a fresh run is inside the baseline card:

```
$ kanso research begin demo_filter
error: the baseline card of demo_filter did not run: exception: Traceback (most recent call last):
…
kanso.nautilus.backtest.ConfigError: construct.params: Config does not take these parameters: Unexpected keyword argument 'scope'
remedy: fix hypotheses/demo_filter/strategy.py and begin again
```

The alternative — accepting the config and dropping the parameter — is a hypothesis
classified `scope: instrument` running a time filter, with nothing anywhere saying so.

**The host is pinned by version, never by "latest".** Every card of a run differences
against the same host version, so a host that gains a version mid-run does not silently
change what the run is measuring. Composition appends this construct to the host's latest
version as n+1, and refuses — the certificate stands, the refusal is a `deploy_blocked`
escalation naming both versions — when the latest version's sleeve is not the sleeve of the
version the run was pinned to, because the certificate then measured a host that no longer
exists; the construct's next run pins the new version, and `kanso research begin ID
--from-workspace` also clears the best that was measured against the old one. The next run
comes on its own: a sleeve that composes a new version puts every hypothesis attached to
it that is idle — neither running, nor queued, nor held by a lane — back in the queue, with
a `host_composed` event naming the version, so an overlay registered against a host that
was not yet composed under its rule begins the moment the host is. The host version is part
neither of a certificate's identity nor of the scope a best is kept under. The same construct
bytes under the same pinned file, plan and engine are refused as already certified when its
next run measures them against the host's new version, so certifying them there takes a
replan or another engine; and a best measured against the old version stands until a card
against the new one beats it, unless `--from-workspace` clears it.

### `forecast`

A forecast of a declared target — a session's realised variance, a log return, a quantile or
a probability of one — answered at each origin of its panel for the horizons the file declares,
and scored by its skill against the strongest member of a library of naive forecasts (the
`skill_*` objectives below). It is what a file stating a `forecast` block is, and nothing else
is: the construct declares `evaluates: forecast`, attaches to nothing and is measured
absolutely, since the naive it is set against is already inside its skill.

The lane's `strategy.py` is a **forecaster**: a module defining `forecast(history, state,
config)`, which returns one value per declared horizon, in order, each finite and inside the
domain of the objective's loss. `history` (`kanso.forecast.history.History`) is the one name of
kanso it may import and the only thing it reads — what had become public by the origin's
decision instant and nothing later — and the forecast rule set of `strategy_integrity` refuses
every other import of kanso, the engine, files, processes and the clock. A card runs it through
the forecast runner, never the engine: the parent builds the research window's decision panel
once for the run and streams it to a catalog-less child one origin at a time, writing an origin
only once the child has answered the one before it (`docs/concepts.md`, Forecast). `kanso hyp
new ID --forecast` scaffolds one — per horizon the mean of the naive members the target admits
— beside the forecast protocol as `program.md` (`docs/workspace.md`).

It places no order, so it is **certified, never composed**: no strategy version is made of it
and no host run is read beside it, and both entry points refuse whatever the version with `a
forecast is certified, never composed` — composing with the remedy `kanso cert show ID`, where
a forecast ends, and a host run with the remedy of dropping `construct.host`. A file stating a
`forecast` block that validation admits (`docs/workspace.md`) is classified onto it, and
`kanso research begin` runs it; `kanso forecast baseline` reads the bar it is scored against
before any run, and `kanso forecast show` what a card answered (`docs/cli.md`). This version
certifies none: a stall judges its research gates on research data and reads no certification
window, and `kanso cert run` refuses a forecast card. An extension may not provide a construct
that evaluates forecasts (`docs/extensions.md`). A forecast's plan is offered the card and cert
gates whose library file claims forecasts — `forecasts: also` or `forecasts: only` — beside every
paper and live gate, as a sleeve book's is offered the ones that claim books; a trading
hypothesis's plan is offered every card and cert gate but the `only` ones, and a plan naming a
gate across that line is sent back with the complaint.

## `sleeve_book`: a book of researched sleeves

Every attached construct waits for a certified host, and nothing certified is nothing to
attach to; a sleeve is one strategy. Sleeves researched apart — each in its own lane, each its
own search — have no route to be judged together, though a fixed-weight book of sparse,
weakly correlated sleeves can carry a t that none of them does alone. `sleeve_book` is that
route: a hypothesis whose subject is a fixed-weight book of other hypotheses' research bests,
carded on the research window and certified on the hold-out as one subject, under the same
plan rules as any other. It runs no code of its own: every number is the members' own runs,
made by the runner from each member's pinned bytes, combined by weights struck before any
window it is judged on was read.

**It is declared like any hypothesis, with one key more.** `members` names the registered
sleeves whose bests it holds, and the construct's one parameter, `weighting`, is the rule that
strikes their weights — `inverse_vol` or `equal`, chosen by the classifying model or stated in
the file, and never defaulted:

```yaml
members: [smr_tape_confirm, smr_open_gap_soxl, smr_daily_ext, smr_relval]
derived_from: [smr_tape_confirm, smr_bar_shape, smr_open_gap_soxl, smr_open_gap,
               smr_daily_ext, smr_relval]
construct: {id: sleeve_book, params: {weighting: inverse_vol}}
objective: {id: wf_contribution_bps, params: {min_delta: 0.0, k_se: 1.0}}
prior_trials: {count: 3, source: evidence/smr_book-choice.md, sha256: <digest>}
```

**Which sleeves it may hold is checked where the file is judged** (`kanso hyp validate`,
`kanso hyp add`, exit 3; and as complaints on the classifying model's answer):

* two or more members, each named once, none the book itself, each a registered hypothesis
  classified `sleeve` — a book holds sleeves, not other books or attached constructs;
* **one member per lineage.** Two members joined by `derived_from`, either way and through any
  other registered hypothesis that is not a book, are one search seen twice — a refinement
  and its parent correlate as one sleeve does with itself — so a book naming both is refused,
  naming the lineage. A book is no search of its own and joins nothing, but a hypothesis that
  derives from a book was chosen by its members' research, so it is in every member's lineage
  and joins them, as one that names two members does. Which member to keep is the operator's
  choice, and it is not made for them: a rule that kept the better-scoring one would be a
  selection no count prices — the operator's own choice is declared, below;
* **the choice is declared, with its basis.** A book states `prior_trials`: how many
  compositions — member sets with their weighting — its own was chosen among, its own
  included, and the evidence of how its members were chosen, read and hashed as any
  `prior_trials` evidence is. `count: 1` says the members were fixed before any member's
  research was read, and the evidence says how; a book whose members were picked from a table
  of research scores, or of several combinations tried, counts every row of it;
* **`derived_from` names every member and every hypothesis of each member's lineage**, so the
  family every count of trials is read over (`kanso.research.records.family`) holds every
  card and every declared `prior_trials` grid of every search the book was chosen from —
  the remedy names the ones missing;
* the members' registered files and the book's agree on the windows, the capital, the
  horizon and the resolution, and the book's `universe` and `data_requirements` are the
  union of theirs, so the planner, the power statement and every gate read the book's own
  file as the facts of what it holds; and one member's universe holds every member's names,
  since the certification window is read for the book's trades' prices through one member;
* the objective, once there is one, is the members' own and one of the two period-return
  objectives, `wf_contribution_bps` or `wf_sharpe_net`: the book's search is priced from its
  members' trials, which are numbers in their objective's units, and its selection null is
  struck on per-period returns;
* none of the keys that configure how a strategy runs — `costs`, `sizing`, `book`,
  `period_target`, `warmup`, `benchmark`, `depth`, `session_scope`, `bar_resolution` — since
  a book runs nothing; each member runs under its own registered file;
* every card-stage constraint is one whose library file declares `books: true`.

**The weights are struck once, from research, before any hold-out look.** `kanso book card ID`
reads each member's best — the newest keep of the bytes its hypothesis holds as best, and the
measurement that card kept — and strikes the weights from those research runs: `inverse_vol`
gives each member the inverse of the standard deviation of its per-period returns over the
research window, `equal` gives each `1/k`, and both are scaled to sum to one. They are pinned
with the members' bytes in the book's **composition** (`kanso.schemas.BookComposition`), whose
sha is the book card's `strategy_sha`; certification reads them from it and never strikes them
again, so nothing the certification window holds can move them.

**One capital, never rescaled to whichever members are active.** Every member's research run
is at the same capital, which is the book's, and the book holds `w_i` of each: its return
each period is `Σ w_i r_i`, its equity `Σ w_i e_i`, its trades and fills each member's scaled
by its weight. A member that is flat leaves its share idle rather than lending it to the
others: re-weighting the book to whichever sleeves are trading raises the return on capital
of the active ones and lowers the book's Sharpe, which is what certification reads, and a
fixed split of independent sleeves is what maximises it. The ledger that hands several
versions room from one balance (`kanso.nautilus.book`) is a different book — members sized to
the whole capital and cut to what is left — and is not this construct's arithmetic.

**Its members must agree on what they were measured under.** A book card refuses (exit 2),
naming the member, a member with no best or whose best kept no measurement, a best carded
under a file whose windows are not the book's, a measurement scored under another objective,
struck over another window, in another currency, at other folds or period ends, or under
another criteria version, members struck at a capital other than the one the book states, and
a best charged under another venue model: the combination is struck period by period at one
capital and its fills are re-priced by one model, so a member whose periods close at other
instants or whose costs were another schedule's is not combined in this version. The members
may sit on different snapshots; each is run on its own. The criteria version they share is
recorded in the composition; the book card's own measurement records the kanso that scored it.
A criteria version does not pin the build of kanso that struck a measurement, so members
carded under one criteria version by different builds are combined by the book card as one
arithmetic; certification runs every member again under the installed kanso, so a
certificate's numbers are one build's.
The card holds one member per lineage again, against the hypotheses registered since the book
was, and refuses a composition the book already carded under the same pins — its file and this
kanso's criteria — which would be one draw recorded twice.

**A card of the book runs no backtest.** Its combined research run is struck from the members'
stored measurements and judged by the book's constraints as any card's is; `strategy_integrity`
scans every member's bytes again, under this kanso's rules. The card is a run of one card,
closed as it is written, kept when every constraint passes, and moves the book's best by the
rule any keep does. Every book card is a trial of the book, so measuring a second composition
is a second draw of it, priced as below.

**How it certifies.** `kanso cert plan ID` and `kanso cert run ID` are the commands, with every
rule a plan is held to: the search correction for the objective from the second draw, with
its threshold; `entry_timing` on `wf_contribution_bps` and `wf_sharpe_net`; `embargoed_window`,
`walk_forward_consistency`, `research_plateau`, `publication_lag`, `parity_replay`; both paper
gates, `paper_forward` and `forward_holdout`, each with both parameters. Which gates, which
thresholds and which values are the planner's, as for any hypothesis. What differs is the
subject:

* the plan may name a card or certification gate only where its library file declares
  `books: true` — a gate whose arithmetic reads the book's combined run, or a part this
  version supplies member by member — and the planner is shown those alone; paper and live
  gates are offered as for every hypothesis, since stages run them, and no stage runs a book
  in this version. `maintenance_margin`, `intraday_drawdown`, `leg_edge`,
  `overfit_probability`, `book_correlation` and `deflated_edge` do not declare it, so neither
  a book's constraints nor its plan can name them: the combined run keeps no worst margin
  ratio and no period stops, fills merged from several members are no one member's replay, a
  leg is a member's, and the overfit matrix ranks a subject among trials it is not one of;
* each member is run again exactly as its own certification would run it — its pinned
  hypothesis bytes, snapshot and venue model — over the research window, then the
  certification window, and the book's run of each window is their combination at the pinned
  weights. The certification window's combination is struck after the window is read, so
  members whose runs there close their periods at other instants — though their research runs
  agreed, which `kanso book card` checks — stop `kanso cert run` with a refusal after the
  hold-out was read: no certificate is written and no look is counted;
* `research_plateau` and `param_plateau` move each member's own parameters, named
  `<member>.<field>`, re-running that member alone; `latency_stress` re-runs every member under
  the moved latency; `parity_replay` replays every member on both code paths and passes when
  every one that compared passes; `entry_timing` shifts the book's combined trades, read from
  the certification window through a member whose universe holds every name the book traded;
* a member whose snapshot cannot support a claim fails the book's certificate as it would
  fail its own; the certificate records the members' snapshots joined by `+` and writes the
  composition's bytes beside itself as `<sha7>.py`, where every certificate keeps its subject's;
* **a passing book is certified and composes nothing.** No version is written, nothing is
  offered to the paper stage, and `promote` has nothing to move: a `book_certified` event says
  so. Running a book on the paper and live paths — each member as its own sleeve at its weight
  of the book's capital, the same generated implementation every card and certificate ran,
  with the book's realised objective struck by this combination from their realised runs — is
  the next version's, and until then the plan's paper and live gates are pinned and judge
  nothing.

**Its search is priced in full.** A book inherits its members' selection: each member is the
maximum of its own search, and a sum of maxima over-reads as a sum of means does not. Three
things price it.

* **Every count is the family's.** Because `derived_from` names every member's lineage, a book's
  `n_trials`, the `prior_trials` it is priced over, the rule from which a plan carries its
  correction, and the looks its lineage has taken at the certification window
  (`kanso.certify.looks`) all hold every member's search — a member's certificate on that
  window is a look the book's lineage took. The same link runs the other way: registering a
  book joins its members in the `derived_from` graph the looks and `kanso status` read, so from
  then on each member's lineage holds the others, and a certificate or a forward look one
  member takes is counted as a look of every other member's lineage too — including ones taken
  before the book was registered. A book is joined to every member it has held — its file's and
  those of every file a run of it pinned — so a book re-pinned onto other members stays in the
  lineage of the ones it carded, and a certificate it took over them stays one of their looks.
  The count only grows, and judges nothing.
* **The correction judges a book on a joint selection null.** The objective's deflation gate,
  on a book, does not hold the book's number against the maximum of its trials —
  the book is not one of those draws, and a book at full capital would clear any of them while
  the same book split would clear none. It asks instead how large the same book's mean return
  per period would be if every trial of every member's search had zero mean. From the
  measurement every card keeps, each trial of each member's lineage that was scored under the
  book's objective over the book's window and period ends, at the book's capital and currency
  and under its venue model, is a column — a return per period is a number in currency, so a
  trial struck at another capital or charged under another schedule is another number on the
  same grid, and stands in instead; each column is centred on its own mean, and every column is
  resampled together by one stationary bootstrap — `1999` resamples, a mean block of `L + 1`
  periods at the Newey–West lag `L = floor(4 (T/100)^(2/9))` the objectives' errors already
  use, seeded from the book's subject — so the dependence between trials and between searches
  is kept. In each resample each member's search picks its trial **by the rule its own search
  kept its best by**: the largest mean return per period under `wf_contribution_bps`, whose
  keep rule ranks by it, and the largest mean over spread under `wf_sharpe_net` — a null that
  picked by another rule would not be the selection the bests came from, and measured on
  planted searches whose trials' volatilities spread tenfold, bests kept by mean passed 15–23%
  of no-edge books at 0.95 against a null that picked by t. Its draws that kept no measurement
  on the grid — a crash-free card under another objective, off the grid or at another reading,
  a declared `prior_trials` setting — stand in as independent normal draws as dispersed as its
  most dispersed column on the rule's own scale, the largest such a draw can be expected to
  reach among draws that do not move against each other (Sudakov–Fernique). The picks are
  weighted by the book's own rule into a book read by its mean, as the observed book is, not by
  a t: a resample of blocks reads every series' error wider than it is, so a t struck on each
  resample runs narrow, and a book sums several searches' picks, which compounds it. Each
  trial's resampled deviations are widened where the bootstrap's own variance of its mean falls
  short of the objective's error of it, so the null is never narrower than the error every
  mean is judged by. Measured on planted books with no edge, bests kept as kanso keeps them —
  three searches of twenty correlated trials over 150 periods, 150 books a configuration —
  3.3–5.3% pass at a threshold of 0.95, by either rule and either weighting, with the
  volatilities equal or spread tenfold, and 0–4.7% where half of each search kept no
  measurement and stood in; on four searches of thirty trials, a t on the book with no
  correction passed 90–93% of such books.
  `p = (1 + #{m* ≥ m}) / (1 + 1999)`, multiplied by the book-level draws below, and the gate
  passes when `1 − p` reaches the plan's threshold (unraised: a book prices its own draws here
  rather than through `readings`, so `PlanInputs.readings` and `readings_bound` stay 0). The
  evidence states every family's columns
  and stand-in draws, the observed book's mean and t, the null's mean, 95th percentile and
  maximum, and both p's.
* **The book's own choices are draws.** The member choice is declared (`prior_trials`, above),
  and every registered book that has held a member of a lineage the certified composition's
  members hold — named in its `derived_from` or not, and holding them now or before a re-pin
  moved its file onto others — is another draw of one choice: each adds the compositions it
  declares and every card of it beyond its first, which is the composition its file names. Two
  books are two choices even where they cite one evidence file. That sum multiplies the null's
  p, which holds under any dependence between the draws. The members it is struck over are the
  composition's being certified, so `cert run --sha` of a card made before the book's own re-pin
  is priced over the members that card holds.

**What it refuses, and where.** `kanso research begin` on a book is refused (exit 2), since no
lane researches a composition; `kanso book card ID` is the book's research. `kanso research
queue add` refuses it the same way. A plan that names a gate without `books: true` is sent back
with the complaint, as one naming a gate that does not exist is; a pinned one is refused (exit
3) with `--replan`.

## The three that classify but do not run

Each declares the seam that would make it runnable and refuses every entry point with it,
so an operator reads what is missing rather than a stack trace. There is one exception: a
construct hosted on the portfolio meets an earlier refusal about the missing host first — see
`allocation` below.

### `alpha`

A return forecast — the thing that says *what will happen*, with no statement about entries,
sizing or exits. It cannot be scored on its own P&L because it has none, so it needs two
pieces neither of which exists here: **a canonical wrapper** that turns a forecast into a
strategy measurable on an absolute objective, and **a combination rule** for holding several
forecasts inside one alpha-combining sleeve. Both are decisions about what a forecast is
worth, and shipping an arbitrary one would make every `alpha` result a statement about the
wrapper. The `forecast` construct does not close that seam: it scores a forecast's answers
against a naive and places no order, while an `alpha` is a forecast inside a trading wrapper,
judged by what the wrapper does with it, and that wrapper is the decision still missing.

Classification takes it; `research begin` does not:

```
$ kanso research begin demo_alpha
error: alpha is classifiable but not runnable in this version; the seam is the canonical wrapper that turns a forecast into a measurable strategy, and the rule that combines forecasts inside an alpha-combining sleeve
remedy: classify onto a runnable construct, or implement the alpha seam
```

That is exit 2 — a precondition of the workspace, not a malformed file.

### `execution`

How a host's orders are actually worked: passive versus aggressive, slicing, order types —
implementation shortfall. The seam is NautilusTrader's own execution algorithms driving the
host's orders, scored by the net P&L delta that fill quality produces. The construct
interface is not what is missing; the wiring is — nothing yet lets a modifier hand the
host's orders to an execution algorithm instead of letting them be submitted.

```
$ kanso research begin demo_exec
error: execution is classifiable but not runnable in this version; the seam is NautilusTrader execution algorithms driving the host's orders, scored by the net P&L delta that fill quality produces
remedy: classify onto a runnable construct, or implement the execution seam
```

Worth knowing before you plan on it: the same subject has an open measurement gap on the
deployed side. A fill recorded in a run carries the cost kanso's extraction charged, not the
price the order gave up against a reference, which is why the `fill_quality_drift` live gate
skips on every stage today: no client records an order's reference price at submission, so
nothing sets the realised slippage the gate reads.

### `allocation`

Capital or risk allocation across the deployed sleeves — risk parity, regime switching, a
strategy of strategies. It hosts on the **portfolio** rather than on one sleeve, and that is
what makes it a seam: a relative objective needs a host run to difference against, and there
is no portfolio-level host run in this build.

What an operator actually sees today is not the seam message. `research begin` resolves the
host before it builds the harness, and there is no composed strategy called `portfolio`:

```
$ kanso research begin demo_alloc
error: construct.host: 'portfolio' is not a composed strategy of this workspace
remedy: certify and compose the host sleeve before researching against it
```

**And there can never be one.** A certified sleeve composes a strategy named after its
hypothesis, so a hypothesis called `portfolio` would make `host: portfolio` mean two things —
that strategy, and the book — and a construct reads it as the book. The word is therefore not
an id a hypothesis may take, which is checked where the hypothesis enters the workspace
rather than at the seam where the two meanings would collide (exit 3):

```
$ kanso hyp add hypotheses/portfolio/hypothesis.yaml
error: id: 'portfolio' is reserved: it is how a construct attached to the book names its host, and a certified sleeve of that name would compose a strategy nothing could tell from the book
remedy: choose another id, and rename hypotheses/portfolio/ to match
```

It costs an operator one word out of `^[a-z0-9_]{3,40}$` and keeps `construct.host`
unambiguous. `kanso hyp new portfolio` still scaffolds the directory — the word is reserved
at validation, so it is `hyp add` that says no, once the scaffolded file has been filled in.

Also a seam: an **`overlay` whose host is the portfolio** rather than one sleeve — allocating
exposure across the book needs the same portfolio-level host run. An overlay is declared to
attach to a sleeve, so writing `host: portfolio` on one is refused earlier still, at
registration, with exit 3:

```
$ kanso hyp add hypotheses/demo_ov/hypothesis.yaml
error: construct.host: 'portfolio' is not a certified strategy of this workspace; a overlay attaches to one
remedy: certify and compose the host sleeve first, or name another host
```

## Objectives

Which objectives can score a construct follows from its `objective_mode`, the hypothesis's
horizon and whether it declares a `benchmark`: that predicate, each objective's `applies` in
the toolbox, is the set an objective may be named from, and it chooses nothing within it.
`kanso classify` asks the model to name one id from the set its construct's mode admits —
the answer's `objective` is narrowed on the wire to the ids either mode admits, and the
check holds it to the mode of the construct chosen — and an operator can name one in the
file instead. Each mode admits two on either side of a day, and the set is never empty.

| objective | mode | horizon | measures |
|---|---|---|---|
| `net_edge_bps` | absolute | under 1d | fold-wise mean net P&L per trade, in basis points |
| `wf_sharpe_net` | absolute, without a `benchmark` | 1d or more | fold-wise annualised Sharpe of net returns, zero risk-free rate |
| `marginal_net_edge_bps` | relative | under 1d | what the construct adds to its host's edge per trade, differenced fold by fold |
| `marginal_wf_sharpe` | relative | 1d or more | the same difference, on the walk-forward Sharpe |
| `wf_sharpe_vs_hold` | absolute, with a `benchmark` | 1d or more | the fold-wise Sharpe of returns on the room an entry is sized off, minus that of holding the universe's first leg on its equity, differenced fold by fold |
| `wf_contribution_bps` | absolute | any | fold-wise mean net return per return period, in basis points of the capital; carries `edge_per_trade` |
| `marginal_wf_contribution_bps` | relative | any | what the construct adds to its host's return per period on the capital, differenced fold by fold; carries `edge_per_trade` |
| `skill_qlike` | absolute, a forecast of a mean | any, on a positive target | the forecast's skill against the strongest naive under the QLIKE loss |
| `skill_squared` | absolute, a forecast of a mean | any | the same skill under the squared error |
| `skill_poisson` | absolute, a forecast of a mean | any, on a nonnegative target | the same skill under the Poisson deviance |
| `skill_pinball` | absolute, a forecast of a quantile | any | the same skill under the pinball loss at the declared level |
| `skill_brier` | absolute, a forecast of a probability | any, on a binary target | the same skill under the Brier score |
| `skill_log` | absolute, a forecast of a probability | any, on a binary target | the same skill under the log score |

**A forecast is scored apart.** The six `skill_*` objectives apply to a hypothesis that states a
`forecast` block and to no other, and the seven above to no hypothesis that states one: an
objective's `applies` names the functionals it scores — `mean`, `quantile` or `probability` —
and the target supports it is defined on, read off the block's `kind` and its target's quantity,
and a trading objective names none. Each scores one loss, so naming the objective names the
loss, and the strongest naive is the library member with the least weighted loss over the window
its reference is struck on. Per horizon the skill is one minus the forecast's weighted loss over
that naive's, and the objective is its mean over the horizons; a copy of any library member
scores at most zero, and the strongest itself exactly zero. Its error is the delta method's,
over the variances of the fold means read at the worst of three lags the window's length and the
deepest horizon set, so overlapping answers widen it rather than shrink it. Two forecasts are
differenced origin by origin, and only two scored against the same naive reference are
(`kanso.criteria.objectives.difference`), so the naive they share cancels. Every skill objective
is deflated by `deflated_skill`, which a forecast's plan carries from its second draw as a
trading plan carries its own correction.

**What the error does not do, measured on 2026-12-13.** It is a first-order error, and two
readings, each seeded and held by `tests/criteria/test_skill.py`, say where it falls short. A
forecaster no better than its naive passes a card's one-sided test of a skill above nought at
0.05 a little more often than 0.05: of 600 readings of 1,500 origins scored by QLIKE at
horizons one to five, its errors persisting at 0.5, 0.8 and 0.9, it passed 37, 38 and 41 read at
the three lags, and 51, 52 and 51 read at the customary lag alone, so the lags halve the excess
over the level without removing it, and a card's t is not read as an exact test. And on a
heavy-tailed target the error under squared loss runs short of the skill's spread across 300
draws of 1,000 origins — 0.84 and 0.89 of it, for a forecaster removing part of the naive's loss
and one adding to it, where under QLIKE it read 0.93 and 0.92 — since a first-order error does
not carry the tails of squared losses. Neither is claimed beyond those readings.

A forecast validation admits (`docs/workspace.md`) is classified onto a skill objective whose
loss scores its functional on its target's support, whichever the model names of those:
`skill_squared`, `skill_qlike` or `skill_poisson` for a mean, `skill_pinball` for a quantile, and
`skill_brier` or `skill_log` for a probability.

Scored without the check of its calibration, a quantile's or a probability's skill rewards a
forecaster that reads its own law wrongly, so `forecast_calibration`, a card gate, is declared
`required_for` `skill_pinball`, `skill_brier` and `skill_log`: a hypothesis scored on one
carries it, with `min_p` and `max_gap` both set, from the classifier's `constraints` or the
operator's `required_constraints`, and `kanso classify` sends an answer back without it. It
reads the card's answers through the functional's identification function, at the ladder of
lags the skill's error is read at — one lag read short failed a calibrated forecaster whose
errors persist past it up to 11.25% of windows at a `min_p` of 0.05, where the ladder failed at
most 5.75%, and at most 2.5% at a `min_p` of 0.01, still more often than that level says — and
it has little power against a five per cent quantile's miscalibration: off by a relative 0.2
under a `max_gap` of 0.1, such a quantile passed half the time (`kanso.criteria.calibration`).
`horizon_floor`, a card gate the classifier may name or the operator require in
`required_constraints`, holds each horizon's skill, less `k_se` of its own errors, to
`min_skill`. And every plan for a forecast carries `holdout_skill` with `max_p` set, which tests
the skill on the window it is judged on and passes at `max_p` over the size of the forecast
family the hypothesis declares, one where it declares none, and is refused at a `max_p` under a
thousandth of that size, which no forecaster could pass (`docs/concepts.md`).

A sub-daily holding period gives few return periods and many trades, so the edge per trade
is the estimate with a sample behind it; a day or longer gives enough return periods for a
Sharpe to mean something. The edge per trade rewards trading less, though: dropping half the
trades at a better edge is a keep under it even when the book earns less a day, so a
strategy making two trades a day at ten basis points replaces one making forty at 1.2 — five
basis points a day of a quarter of the capital kept over twelve. It used to be what every
hypothesis held under a day was scored on, because the toolbox took the lowest priority the
predicate admitted; `priority` now orders the list the model reads and nothing more.

The contribution is the return target itself: what the book earned per return period on the
capital it was given, in the unit a P&L target is stated in, and the one objective that
counts a period in cash as a zero — a Sharpe cannot say how much of the capital was put to
work. The classify instruction tells the model that a hypothesis whose target is stated as a
return on capital is scored on it. It has a flaw of its own: it moves toward zero as losing
trades are dropped, so once every trade loses a card that trades less at a worse loss per
trade scores better. `edge_per_trade` refuses that card, and its library file declares it
`required_for` both contributions: a hypothesis scored on one carries the gate, with
`min_bps` and `k_se` both set, from the classifier's `constraints` or the operator's
`required_constraints` — whether it runs is not a choice, how high its bar sits is. `kanso
classify` sends an answer back without it, and `kanso hyp validate` and `kanso hyp add`
refuse a file without it (exit 3):

```
$ kanso hyp validate hypotheses/demo_mr/hypothesis.yaml
error: constraints: edge_per_trade is required of a hypothesis scored on wf_contribution_bps, which rewards trading less once every trade loses
remedy: add `{id: edge_per_trade, params: {min_bps: <0.0..50.0>, k_se: <0.0..3.0>}}` to required_constraints or constraints, the values yours, then `kanso hyp validate` the file again
```

The `deflated_sharpe` gate skips a run scored on a contribution, as it does the per-trade
edge, since no card computed a Sharpe to deflate; `deflated_contribution` is its
multiple-testing control instead — the research contribution over the error of the
per-period returns it is the mean of, against the best the search's trials reach when none has
an edge, resampled from their stored series, passed at `min_probability` — as `deflated_edge` is the per-trade edge's, and from the search's second
draw — card, or setting of a declared `prior_trials` grid — a plan carries whichever of the
three its objective names (`docs/concepts.md`, Certification); the bootstrap, cost-stress,
cost-scenario, walk-forward and plateau gates read it as they read any objective.

An absolute objective has a second flaw, at certification: a book long a rising index some of
the time scores a contribution or a Sharpe above zero whenever it is long, whether or not it
timed anything. So `entry_timing`, a cert gate, is declared `required_for` `wf_contribution_bps`
and `wf_sharpe_net`: every certification plan for a hypothesis scored on one carries it with
`max_p` set, and `kanso cert plan` sends a plan without it back and refuses a pinned one (exit
3, the `--replan` remedy). It puts the certification window's trades beside the same trades
circularly shifted by whole sessions, priced and costed alike (`docs/concepts.md`,
Certification). It is no card gate, so `kanso classify` and `kanso hyp validate` ask a
contribution for `edge_per_trade` alone, and the per-trade edges, the Sharpe against a hold and
the marginal objectives carry it only where the planner chooses.

**An objective the file already names is the operator's.** `kanso classify` keeps it, keep
rule and all, whenever the construct chosen is measured in its mode and its parameters are
inside the toolbox's ranges, shows it to the model as `objective_stated`, and says so on the
`objective` line. Otherwise it writes the model's and reports the one it replaced on a
`replaced` line with the reason — and as `stated_objective` under `--json`, and an
`objective_replaced` event. That includes an objective a previous classification wrote: to
have a model choose again, clear the key. Naming an objective the predicate does not admit
is refused at registration, with the applicable ones listed:

```
$ kanso hyp add hypotheses/demo_alloc/hypothesis.yaml
error: objective.id: 'net_edge_bps' does not apply to this hypothesis; the applicable relative objectives are marginal_net_edge_bps, marginal_wf_contribution_bps
remedy: name one of the applicable objectives, or clear construct, objective and constraints and run `kanso classify`
```

The relative objectives are **differenced fold by fold**, not as a difference of two
summaries, and their error is the paired one wherever the combined run and the host's struck
their returns at the same instants: the per-period differences of a contribution, Memmel's
correction of Jobson–Korkie for a difference of Sharpes, and for a per-trade edge each run's
edge linearised period by period and differenced, since no trade of one run is a trade of the
other. That is what makes the keep rule's noise floor mean anything for an attached
construct: the host's own variation is subtracted out before the error is measured. Runs
whose periods differ are taken as independent, which can only overstate the error.

`wf_sharpe_vs_hold` is the same pairing against a benchmark rather than a host. It applies
only where the hypothesis declares `benchmark: {hold: first_leg}` (`docs/workspace.md`), and
`wf_sharpe_net` only where it does not, so the operator's declaration — never a model —
decides between them. A hypothesis held under a day and a construct measured relative to its
host (every attached construct but `alpha`) have no objective that measures a hold, and
`kanso hyp validate` refuses one that declares the key — the first on a draft too, before
`kanso classify` asks a model anything. The hold is a run, not a price
series: `templates/strategy_hold.py` through the same runner, so its costs, splits, book and
warmup are the strategy's own arithmetic. The bootstrap band a certificate and an expectation
record for it is the resampled Sharpe of the strategy's trades less the hold's fold-wise
Sharpe, a band of differences; the paper and live gates compare a realised difference with
the band they strike from the expectation's value — a difference — and its paired error.
The band's width is the strategy's alone: the hold's fold-wise Sharpe is a constant under the
resample, since a hold that never sells closes no trade to draw beside the strategy's. On a
stage the hold is sized to the sleeve's budget, so a version carrying a sized overlay is set
against a hold of the sleeve's share; and `first_leg` is the one hold, so a pair, a basket or
an index cannot be named.

**The hold is read sized as the strategy is sized.** An entry is sized off the room, the
lesser of the capital and the balance (`docs/concepts.md`, What a card must satisfy), so once a
strategy's balance passes its capital its positions stop growing; the hold keeps the quantity it
bought, and its book compounds. Their changes in the account currency are not comparable: the
hold's late periods, on a book several times the capital, carry most of its variance, and its
Sharpe falls for that alone. So the strategy's Sharpe is of its returns on its room and the
hold's of its returns on its equity: per unit of room, a book long all its room every period
earns what the hold earns on its equity, so the two differ by what the strategy did with its
room. On a card timing a leveraged ETF over fourteen years of weeks, measured in December 2026,
the strategy read 0.79 in the currency to the hold's 0.46, 0.33 over it and ahead in nine folds
of twelve; read so, it is 0.79 to the hold's 0.89, 0.10 under it and ahead in five. A period's
room is the lesser of the capital and the equity struck at the end before it — the book after a
monthly reset's transfer, on a book that resets — or the capital for the first, and the hold's
base is that equity alone; a fold, a rolling paper or live window and the forward span read
each period over what the whole run does, and a period opened at or below zero equity reads
zero. Every reader of the objective reads it so: a card's metric and error, the deflation and
its reality check of the trials' stored series, the keep rule's difference of two cards — which
the hold's part cancels from — and the hold's level the bootstrap band is moved by. The band's
own draws are of the strategy's trades, each sized off the room at its entry, and are unchanged:
on that card a Sharpe of the trades' P&L over the room each opened with is 0.78, as it is in the
currency. Every other objective reads the currency changes as the runner struck them. A card
scored under the reading before this one is another criteria version, and is never compared
with one scored under it.

A known limitation: a strategy that buys once and keeps what it bought — the hold, run as a
strategy — reads below the hold, because its position grows past the room it was sized off and
is read as that much more at work: 0.35 under the hold on that card. A strategy long all its
room every period and re-sized at each entry reads exactly nothing, and one that holds a
position past its room for long is read as carrying more risk per unit of room than one that
re-sizes, which it does. Reading both on their equity instead would score the buy-and-hold
nothing and the re-sized book above the hold — 0.10 on that card's own path, re-sized every
week — because once its balance passes the capital the re-sized book holds less of its equity
after every gain, and a fold that cut its size after its early gains and kept it through what
followed reads the higher Sharpe: a reading under which a strategy that only rides the market
beats holding it. `tests/criteria/test_objectives.py` holds both. The same reading makes a
strategy that asks for a fixed quantity or notional, rescaled, read a Sharpe of its own wherever
its equity falls below the capital, since there each book is read on its own equity: the keep
rule tells it from its best rather than tying it (`docs/concepts.md`, the keep rule;
`tests/research/test_keep.py`).

A screen asks the same question of a daily state before a lane exists, on the same footing: a
`condition` measure that declares `benchmark: hold` books its positions per unit of notional
re-sized each session and the hold's simple return each session, and sets each cell's
positions against holding its follower by the difference of the two Sharpes over the window,
with the paired error this objective's is, the difference fold by fold beside it, and judges it
against random timing by circular shifts of the positions and against the hold by the
difference over that error (`docs/concepts.md`, Screen).

## Adding one

`docs/extensions.md` has the mechanics and a worked example: a catalogue item plus a module
exposing `CONSTRUCT`, with `Attached` or `Sleeve` as the base and a `consults` mapping doing
the work.

One base it does not cover is `Seam`, which is what the three above use: give it a `seam`
string and every entry point refuses with that string. Shipping one is a legitimate thing to
do rather than an admission — a construct an operator can classify onto and cannot yet run
is more useful than a taxonomy that pretends the idea does not exist, provided the refusal
says what is missing.

An extension declaring an id this package already defines is reported and the built-in wins,
because an operator package must not silently redefine what a sleeve is.
