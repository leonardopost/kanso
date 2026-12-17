# Concepts

kanso turns a sentence about a market into a strategy running on a stage. The words below
are the joints of that path. Each names a **guarantee** rather than a class: what the thing
promises, what it refuses, and what would have gone wrong had it promised less.

Two ideas run through all of them and are worth stating first.

**Everything that decides anything is content-addressed.** A hypothesis is pinned by the
sha256 of its bytes, a card is identified by the sha256 of the `strategy.py` that produced
it, a snapshot by the checksums of the data it froze. Nothing in kanso says "the current
version of"; it says "these bytes". A result that cannot be reproduced from recorded inputs
is a defect and not a limitation.

**The framework evaluates and refuses; agents decide.** Which construct, which thresholds,
which gates, which parameters — all chosen at runtime by a model from catalogues that
declare ranges, never by a default this package ships. kanso holds no numeric opinion about
research at all. What it holds instead is a list of things it will not do, and most of this
page is that list.

**Discovering kanso's facilities.** An agent learns what this build offers from the build,
never from a page that can fall behind it. `kanso commands --json` lists every command, read
off the command-line application as it parses, so a command is listed the moment it exists:
its arguments and options with their types and help, the exit codes it can end with, and
whether it can call a model, write the workspace or read the state store. `kanso criteria
list --json`, `kanso screen measures --json` and `kanso construct list --json` list the three
catalogues an agent decides from — the objectives and gates a classification and a plan are
drawn from, the measures a screen may take, the constructs a hypothesis may be — each with the
capabilities and ranges its files declare. They list what the catalogues declare, never what a
run found: none of them reads a certificate, a run or a catalog, so none can show
certification-window evidence (`docs/cli.md`, *Discovering what this build can do*).

`docs/constructs.md` is the catalogue of what a hypothesis may be, `docs/workspace.md` the
files, `docs/cli.md` every command and exit code, `docs/extensions.md` how to add to any of
it.

*Every transcript below is real output from a workspace made by `kanso init --demo`. Its
`demo_mr` is the hypothesis that workspace ships with; `demo_filter` is a filter attached to
`demo_mr`, written for these examples. The only edit is that a long absolute path is elided
as `/…/`.*

## Hypothesis

The unit of research: one falsifiable thesis, plus everything needed to test it — the
universe, the holding period, the bar resolution, the data types it requires, its risk
limits, and its three windows. It is a file the operator writes,
`hypotheses/<id>/hypothesis.yaml`, and `kanso hyp add` registers it.

```
$ kanso hyp add hypotheses/demo_mr/hypothesis.yaml
registered demo_mr · hypotheses/demo_mr/hypothesis.yaml
universe   DEMO.SIM
grain      1m · bar
           research      2024-01-02..2024-12-31
           certification 2025-01-06..2025-05-30
           forward       2025-06-02..
status     classified
sha        e880fcafc8a60240f7b0bf24a807f22d72464e139974e1a1d222244a76942dec
```

That `sha` is the whole of the registration. **The file holds the idea and nothing about how
it is going.** Status, the pinned snapshot, the run history and the best card so far live in
`state.db`, never in the file, because a file that recorded its own progress would change
after every card and could not be content-addressed at all. What follows from that is the
useful part: a run is pinned to the bytes it began with, so the idea being tested cannot
drift out from under the test.

Re-registering while a run is active is refused (exit 2):

```
$ kanso hyp add hypotheses/demo_filter/hypothesis.yaml
error: demo_filter has an active run (f922aba53c5d48f3a3f40b45f850fb72), so it cannot re-pin
remedy: end the run with `kanso research end demo_filter` first
```

The check and the re-pin's writes are not one transaction, so a run a lane begins in the
instant between them is left pinned to bytes the registry no longer holds.

A lane whose baseline is running holds a claim and no run yet, so a re-pin then is accepted, and
it is the lane's begin that is refused: the begin pinned `hypothesis.yaml` before its baseline,
and it reads the registered sha again in the write that records the run and its `run_begun`, so
no run begins on the bytes a re-pin replaced. The daemon puts the hypothesis back in the queue,
and its next run is pinned to the new bytes.

A hypothesis moves through `draft → classified → researching → candidate → certified`, and
`retired` is the one end. **Only an operator ends a line of research**, with `kanso hyp
retire`, and `kanso hyp resume` takes it back. A certificate, pass or fail, is a milestone
in a hypothesis's life and not its end, so a certified hypothesis returns to the queue at
lowered priority and keeps being researched, and so does one whose certificate failed. Every
`n_fail`-th consecutive failure escalates instead, because how many times an idea has failed
to certify is worth saying out loud and is not kanso's to act on.

`failed` survives as a status on hypotheses ended by a version of kanso that ended them:
`n_fail` consecutive failing certificates wrote it, the queue treated it as over, and no
command could bring one back — the remedy printed was to register the idea again under a new
id, which resets the trial count the deflation gates price the search by. Nothing writes it
now, `kanso research queue add` takes such a hypothesis back, and `kanso hyp resume` clears
the failure count with it.

## Construct

What a hypothesis **is** in portfolio-construction terms — a whole strategy, a filter on
one, an overlay over one, an exit rule, a return forecast, an execution tactic, an
allocation rule. `kanso classify` assigns one, and the assignment decides three things
nothing later can renegotiate: what the hypothesis attaches to, whether its objective is
measured on its own or against its host, and which class the lane's `strategy.py` must
define.

The catalogue is **the domain, not a menu of what this version implements.** Three of the
constructs cannot be run in this version, and they are in the catalogue anyway, because a
taxonomy that names only what is built teaches an operator to misclassify their own idea.
Classification accepts one of those honestly and `research begin` refuses it, naming the
seam that would make it runnable — late on purpose. `docs/constructs.md` is the catalogue.

One construct is not researched in a lane at all. A **sleeve book** (`sleeve_book`) holds a
fixed share of other hypotheses' research bests, struck by a weighting rule from research
before any hold-out is read, and is carded from the measurements its members' cards kept
(`kanso book card`) and certified as one subject, each member run again as its own
certification would run it. Its `derived_from` names every lineage it was chosen from, so every
count of trials and every look holds its members' searches, and its search correction judges
it on a joint selection null struck from those searches' stored trials rather than on their
maximum, of which a book is no draw.

## Objective, and why a constraint is never one

A run optimises **exactly one scalar**, and which one is named from a set the hypothesis
and its construct admit. The construct's objective mode and the hypothesis's horizon bound
it: a sub-daily sleeve may be scored on net edge per trade or on its return per period on the
capital; a daily-or-longer sleeve on a walk-forward net Sharpe — or, when the operator
declares a `benchmark`, on that Sharpe less the Sharpe of holding the universe's first leg
over the same folds — or on the same return on capital; an attached construct on the
marginal version of either that applies. Within that set the classifying model names one,
and an objective the operator wrote into the file stands when the construct admits it
(`docs/constructs.md`, Objectives). The set used to choose for them — the per-trade edge for
everything held under a day — and the per-trade edge rewards trading less: under it a
strategy making two trades a day at ten basis points replaces one making forty at 1.2, five
basis points a day of a quarter of the capital kept over twelve. A return target is scored on
the contribution, which carries `edge_per_trade` wherever it is the objective (What a card
must satisfy, below).

`absolute` objectives score the construct alone. `relative` objectives score its **marginal
effect on its host**: the host is run by itself once per run, and every card's number is the
difference. A neutral modifier therefore scores exactly zero, which is what the baseline of
an attached construct should be. A benchmark objective is the same difference against a
hold run by the same runner rather than against a host, so a strategy that only rode its
market scores zero too. A forecast's objectives are a third family: a `skill_*` objective scores
a forecast's answers against the strongest of a naive library on the window being read, applies
to a hypothesis that states a `forecast` block and to no other, and is never a trading
objective's alternative (Forecast, below). Here is a relative one, on a filter attached to the
demo sleeve:

```
$ kanso research begin demo_filter
lane dir   /…/runs/op/demo_filter
run        f922aba53c5d48f3a3f40b45f850fb72 · 20260906-1 · lane op
snapshot   4592f8c0dbed3f78ec2f9278f239c5ca080abf029a69553e9c2a8212c394a062
baseline   keep · metric 0.000000 · 4.2s · budget 60s
next       edit /…/runs/op/demo_filter/strategy.py, then `kanso research card demo_filter`
```

Everything else a hypothesis cares about — a minimum trade count, a drawdown ceiling, the
integrity rules — is a **gate**, evaluated pass or fail, never folded into the number being
maximised. A constraint blended into an objective can be bought: a strategy trades its way
out of a drawdown limit by earning enough elsewhere, and the limit stops meaning anything.
As a gate it cannot be bought at any price.

## Run, lane and the envelope

A **run** is one research session on one hypothesis: its own directory, its own pinned
inputs, its own budget. One active run per hypothesis, ever.

A **lane** is one concurrent research worker with a directory of its own,
`runs/<lane>/<hyp>/`. The daemon's lanes are `l1..lN`; the interactive lane is `op`, and it
never blocks the daemon's. Lanes share no files, which is the whole of the concurrency
design.

The daemon keeps every lane of its plan running. A lane that ends while nobody stopped the
daemon — taken by the kernel's OOM killer on a large card, or crashed — is recorded as a
`lane_died` event and started again under its own name, and the lane in its place resumes
the run the dead one left, because a lane finishes its own run before it takes anything
new; what the dead lane held with no run yet goes back in the queue. The monitor is kept
the same way (`monitor_died`). A child that dies again soon after it came back waits longer
each time, up to five minutes, so one that cannot stay up costs a start every five minutes
rather than a start a second, and `kanso research status` lists every child the running
daemon had to start again.

`N` is not configured by hand. `kanso env detect` measures the host and derives the lane
plan into `envelope.yaml`: two cores and 4 GB per lane, less a reservation of one core and
4 GB — two and 8 GB when a live stage is colocated — and at least one lane whatever the
formula says, so a host too small to satisfy it still researches, one card at a time. The
memory figure per lane starts at that 4 GB floor and is recalibrated to 1.5× the largest
baseline card actually recorded, so the plan tightens once the machine has seen real work.
`[env]` in `kanso.toml` overrides the reservations, the cores per lane and that memory
figure; an override is clamped to what the formula can use, so an implausible number yields
a small plan rather than a crash. `mem_per_lane_gb` replaces the derived figure outright,
because the calibration reads the heaviest run the workspace ever recorded and that may be a
heavier hypothesis than the one now researching — an overlay on one-second bars leaves a
peak a daily sleeve will never approach, and every lane is charged for it until you say
otherwise.

**A lane's share bounds what the lane runs in its children.** The lane process itself holds
the engine, its store and, while a card runs, one read of the window and the chunk of it
being written to the child (Card, below), and it makes no run in its own process: every card, the baseline, a host-alone run and the hold
a benchmark objective differences against — once per run, over the research window — are
staged into a child it watches, and what a child cost goes when the child exits. A card's
child is killed once its resident memory passes the lane's share, floored at three times
what the run's baseline needed (`docs/workspace.md`, `envelope.yaml`). A stall's
certification is a child held to the same figure for a card of the run it judges: both
windows and every perturbation a gate runs are made there,
and the lane only reads back the certificate — or that a research gate spared it on the
research window (Certification, below) — or the refusal it raised, and records what the
certification cost on the `stalled` event (`cert_peak_mem_gb`, `cert_wall_s`). Each of those
runs reads its window a chunk at a time, as a card's child is fed it, and the child holds
nothing of a run once it has ended, so what a certification holds — one read and one chunk
of the window it is running, beside the engine running it — grows neither with its windows'
length nor with how many runs its plan makes. Reading its windows whole, an operator's tick
sleeve took 17 GB certified by hand, and its lane's child was killed at 2.78 GB beside cards
of 0.4 GB. Measured on a
16 GB host with six lanes at `mem_per_lane_gb` 2.5 while lanes still certified in their own
process: two idle lanes held 2.9 GB and 4.1 GB after certifying, swap reached 13.3 GB, and
nothing but killing them gave it back. A certification that needs more than the share is
killed and refused — the lane records a `lane_failed` naming what it reached and puts the
hypothesis back — and the answer is yours: a larger `mem_per_lane_gb`, which plans fewer
lanes around what certification actually costs, or `kanso cert run` by hand, which certifies
in your own process with nothing but the host to bound it. No wall time bounds a
certification, since how many engine runs it makes is its plan's choice. The hold moved out
of the lane for the same reason: run in the lane's own process it read the whole window at
once and left the lane holding what the engine allocated for it — 7.6 MB of peak on the
research suite's month of daily bars, measured in a fresh lane, against 0.2 MB now that a
child runs it. The baseline, a host-alone run and the hold have no memory cap, because they
are what the rest are measured against, and the hold has no wall time either; it is the same
run, element by element, as the lane made of it.

**A lane stops at its next safe point, whatever it ran.** Between cards, while it waits for a
claim and while a child certifies, a `SIGTERM` is the lane's own: a trading node takes the
stop signals for the loop it is handed and closing that loop does not give them back, so
every node kanso builds — a replay's, a stage's — hands them back to the process that built
it. Measured before that on an operator's workspace on 2026-10-01: lanes that had replayed a
certification's parity on a node did not exit within a minute of a `SIGTERM`, and only
`SIGKILL` moved them.

**A drain stops a lane after its card, not inside it.** `kanso research stop --drain` has the
supervisor send its lanes `SIGUSR1` rather than `SIGTERM`: a lane told to drain begins nothing
more — no proposal, card, alignment check, certification or exploration — and kills nothing it
is running, so the card in flight runs to its own end, its budget included, and is recorded
before the lane exits. The monitor is stopped as a stop stops it, and the supervisor and the
command wait for every child however long its card takes. A stop meanwhile is a stop.

**A hypothesis whose baseline was killed for its clock waits in the queue.** The lane puts the
hypothesis back in the queue and passes over it while a baseline begun now would run on the
same strategy, `hypothesis.yaml`, `program.md`, snapshots, `[research] baseline_budget_s` and
kanso version as the one killed, which its `baseline_failed` event records (`docs/cli.md`,
The daemon and the queue). A run begun since ends the wait.

A lane directory holds **exactly three files** — `hypothesis.yaml`, `program.md`,
`strategy.py` — and only `strategy.py` may change. That is not a convention: it is checked
before every card, and the first two are compared against the blobs the run pinned. The one
thing kanso writes beside them is `.card/`, where a card's child writes its report and its
output — the window itself travels on the child's standard input and is never on disk —
which exists while the card runs and is emptied by the next card when a killed lane left it
behind.

A lane writes no log of its own. What a run did — every card, its metric, its verdict and
each change of status — is recorded in `state.db`, as the card rows and the `events` table
every state change appends to, and read back with `kanso research show` (a card's source,
or the diff between two), `kanso research status` and `results.tsv`. The daemon's
`runs/daemon.log` is one shared stream for whatever the supervisor and its lanes print, not
a per-run record; `research end` removes the lane directory and loses nothing, because
nothing in it was the record.

## Snapshot

An immutable, content-addressed set of catalog datasets, plus the checksum of the resolved
instrument definitions. `research begin` pins the newest snapshot that covers the
hypothesis's universe and data requirements over its research **and** certification windows
— and, when the hypothesis declares a `warmup`, the sessions before each — and whose
instrument checksum is the store's own. It refuses to start when none covers, and
refuses by name — the snapshot, what it pins, what the store holds — when the definitions
have moved since the newest covering snapshot was taken.

```
$ kanso data instruments resolve DEMO.SIM --as-of 2024-01-02
as of      2024-01-02
           DEMO.SIM → DEMO.SIM
resolved   1 instrument(s)
$ kanso data snapshot
snapshot   4592f8c0dbed3f78ec2f9278f239c5ca080abf029a69553e9c2a8212c394a062
datasets   1 · reproducible
instrument a2b290ce0b0542b34d8cd512bd338c72615c35201b4e0f5e13d7d8e9fac9b9b1
```

A dataset a snapshot pins is never rewritten unasked: an overlapping write is refused,
`--replace` included, and `data backfill` and `data sync` write successor datasets rather than
editing one. Only a load naming it in `--supersedes` takes its place, and over the same span
that successor keeps its id — so it rewrites the pinned dataset under that id, and a snapshot
taken before it still covers the series until `kanso data snapshot` takes a newer one. The
instrument checksum
is in the snapshot for the same reason as the data — a tick size reassigned next year must
not silently rewrite a card that was measured under the old one — and it is read back where
a run is pinned. The store is resolved before it is frozen: a snapshot over instrument data
is refused while the store holds no definition, since the checksum of nothing pins nothing a
run could use. A run reads its definitions back from the store and nowhere else: `research
begin` and every card build the venue model from what the store holds, so a run asks no
reference adapter about an instrument its snapshot pins, however many lanes begin at once.

**Covers** is counted in whole UTC days, from the spans the datasets **served** — never from
what was asked of the source — on the days the instrument's market opened. A chunked
backfill whose chunk edge falls on a weekend or a holiday is served up to the session before
the edge and from the session after it, so the chunks' spans break although no session is
missing. A day the market was closed is not a hole: the spans either side of it join, and a
window may begin or end on one. The closures are dated facts in `kanso.data.closures`, filed
by asset class and venue as the tick conventions are and read off the definition the store
holds, so the venue's spelling in an instrument id does not matter. One calendar is on file,
US equities: weekends, and every weekday from 2003-09-10 to 2027-09-06 on which no US equity
venue opened — measured to 2026-09-25, and the exchanges' published closures after it. A day
the market opened that no dataset holds is a hole wherever it falls, and nothing a source
says closes one: an empty answer reads the same whether the market shut or the source lost
the day, and only the calendar tells which. A chunk answered empty on days the market opened
stays a gap, which `kanso data show` also lists under `empty` so that why it persists can be
read, and which `data backfill` does not ask for twice. An instrument the store does not
define, a market with no calendar on file and a day outside the span on file are read with
every day open, so what the calendar cannot state costs a refusal and never pins a hole.

The calendar also holds the market's session. US equities trade 09:30 to 16:00 New York
and closed at 13:00 on 51 early closes from 2003-09-10 to 2027-09-06 — the day after
Thanksgiving, Christmas Eve and July 3 where each is a session, and 2003-12-26 — measured
from 1m bars to 2026-12-11 and the exchanges' published early closes after it: SPY's bars
wherever they were held, a liquid name's or IGW's where they were not, a session being an
early close where its bars opening 13:15 to 15:59 carry under a tenth of its regular volume,
the minutes from 13:00 to 13:14 left out (on IGW, which trades too thinly for a share, where
it printed nothing from 13:15 to 15:59). Eleven sessions, from
2010-10-15 to 2010-10-29, were measured by no 1m series held, and are read as full days; no
published rule names one. `close_at` in `kanso.data.closures` answers a day's close, 16:00
or 13:00 New York, and has no answer outside the span on file or on a day the market did not
open, so whatever is timed off the close is refused there rather than guessed. In this
version nothing in a card, a screen or a cost reads it: the runner's own session clock keeps
16:00 on every day, and only the synthetic loader's `calendar: us_equity` generates the
sessions it states.

The US calendar is filed for the equity class on every venue, so an equity listed outside the
US, and an equity option, is read on US closures: a day its own market opened while US venues
were shut reads as closed, and a day its market shut while they opened reads as a hole. A day
an illiquid instrument printed nothing on is a hole as well where a chunk's edge falls on it,
since a served span begins and ends on days that carried data and cannot tell a quiet day from
a lost one. Coverage is asked of every instrument of the universe over both windows
and the warmup, whatever its listing says: `attributes.delisted` decides only whether an id
resolves as of a date. A name whose listing ended — delisted, acquired or bankrupt — before
the certification window closes is never covered, so `research begin` refuses a universe that
holds it, and a universe chosen as of a past date researches only the names that survived its
windows.

## Screen

A measurement of declared relationships between declared series, made before any lane is spent
on the idea that rests on them: no strategy, no venue, no fill and no model call. It answers the
question a lane cannot answer cheaply — is this worth tokens — with a base rate: the loop tunes a
mechanism around an edge and cannot create one, and a screen costs CPU and no tokens.

```
$ kanso screen run screens/demo_lag/screen.yaml   # its trailing written line is elided
screen     demo_lag · d0cf979 · snapshot 48a3092
window     2024-01-02..2024-03-28
cells      8
verdict    worth a lane: yes · 3 pass · 5 fail · 0 thin
           pass · response/demo/20bp/1m/lagd/1m  ceiling +144.9 bp/day · margin +9.2 bp (gross +14.2, hurdle 5) · 15.7 a day · t +31.41 · p 0.0001
           pass · response/demo/20bp/1m/lagd/5m  ceiling +111.8 bp/day · margin +8.397 bp (gross +13.4, hurdle 5) · 13.3 a day · t +18.72 · p 0.0001
           pass · lead_lag/demo>lagd/1m  mean +0.596 ± 0.0041 · t +145.89 · p 0.0001 · 63 session(s)
cost       0.4s · 0.26 GB
```

*The demo's `LAGD` takes 0.6 of `DEMO`'s one-minute shock a minute late (`demo_lag.yaml`). The
screen reads the lead back as 0.596 at one minute and nothing at −1, 2 or 5 minutes, and following
a 20 bp move of `DEMO` in `LAGD` clears the 5 bp round trip by 9.2 bp an event, about sixteen
times a day. The 30 bp cells fire too rarely to meet the verdict's one event a day.*

**It reads what a card reads.** Every leg is read through the runner's own reader
(`kanso.nautilus.backtest.market_points`), at its grain, the points of one instant in the order a
card gets them, one session at a time, clamped to the window. Every instant is a `ts_init`: a
lead a screen finds is a lead in what was public.

**Two estimators.** On a grid, the realised correlation of returns sampled at the clock's step —
returns are not demeaned, because a session's mean return is noise and taking it out of a few
biases the correlation towards −1/(n−1). Without one (`hy`), the Hayashi–Yoshida covariance of
the two series' own returns, every pair of intervals that overlap once one series is moved back
by the lag, scaled by both series' realised variances on one clock — the sparser one's instants,
because prints that come in runs carry less variance tick by tick than a second does, and
scaled each on its own clock an exchange's BTC prints read 1.49 against their own one-second
bars: a grid at a fine step mostly samples prices that have not moved and shrinks a
correlation towards zero as the step shrinks, and this has no step to shrink, so it is the one
for prints against prints. A lead shorter than a second between two sources whose timestamps
mean different things — an exchange's own instant and a consolidated tape's, or one nobody
declared — is marked `clock_bound`: it may be the difference between the clocks. Two sources
that declare the same kind are never marked, whatever their lead. How far the clocks of two
exchanges that each stamp their own instant disagree is not measured, so an unmarked
sub-second lead between them can still be the gap between their clocks.

**A response is set against the hurdle a card would pay.** A `response` cell fires on a
trigger — a move of at least `move_bp` within `within`, or a z-score over a trailing `lookback`,
cut at the session's open because the session is the unit, and taken on the levels less the
session's first, since a log price's square summed over millions of quotes swamps a window's
spread of a few basis points — and enters the follower at its first point after the declared latency, exits at its first
point after the horizon, one position at a time. Its gross is what a taker would have made — a
quoted follower buys the ask and sells the bid it shows — and its hurdle is the round trip the
venue model charges, struck by the runner's own `fill_cost`: commission, slippage, the sale's
fees, the per-share commission, and the model's spread on a follower that crossed none. No
spread is charged twice. The null is tested on the signal less the follower's session drift — at
the follower's mid, so `p` says whether it follows at all, and the margin whether a taker earns
the follow; a pass needs both — so a trending month whose triggers lean one way cannot pass for
a reaction; the result reports the
margin per event, the events a day, and `ceiling_bp_day` — what one notional on every event
earned a day, with no capacity limit and no sizing: a bound on what a search of the mechanism
could find, held against a campaign's target in the same units its lanes are scored in.

**A catch-up exits on conditions, never on a clock.** A `catch_up` cell trades a follower toward
the move its leader already made, and holds it until the follower has caught up or the bet has
failed. The follower's response to its leader, `beta`, is fitted per pair — either sign, so a
name that moves against its leader is traded that way — as the slope of the follower's returns
on the leader's over `beta_over`, on the window's first fold (`fit: first_fold`, which then
scores none of the pair's cells) or on the window (`fit: window`, flagged `in_sample_fit`). At
every instant either series moves, the gap is the leader's move over the trailing `within`
times beta, less the follower's own move. A position opens when the implied move and the gap are
each at least `enter_bp` the same way — the leader moved and the follower has not — and is
followed from that anchor, so a leader that keeps moving moves the target. It closes when the
gap has shrunk to `close` of its size at entry and stops when it has grown to `stop` times it;
`max_hold` is a safety, counted when it fires. Entry and exit are the follower's first points
after the declared latency, scored as a response is, against the same hurdle and the same null.
The result adds the fitted beta, how many positions closed, stopped and were capped, and the
median and 90th percentile of the holds — how long the rule holds is something the screen
measures rather than something it is told.

**A condition is a state read off a declared signal.** A `condition` cell asks whether a
follower's session returns differ while a signal — one numeric field of a registered custom type
the workspace holds, declared under `signals` — meets a declared comparison. Each of its tests
names the signal, the favoured state (`when`), under a contrast the state it is set against (a
disjoint comparison, or `rest`), an `entry` and an `exit` at a session's first or last point, a
hold and a side. Its periods are named for their exit session, and `close → close`, `open →
open` and `close → open` run from the follower's previous session into this one — the one
measure that takes a return across a session boundary — while no day between them is one the
market opened by the follower's calendar on file; with no calendar on file, or between days
outside the span it holds, nothing is checked, and every such period is scored. The position is
decided from the signal as of `latency_ms` before the entry: the newest point published by then, never one after, and none before the window opened, so a
session before the signal's first point holds no value rather than a zero. One position at a
time: re-decided every entry under `while`, or held a fixed number of sessions from an onset,
an onset inside a hold skipped and counted. The returns are demeaned once a cell by least
squares on declared calendar facts — weekday and month dummies, a declared turn of the month,
the week of the third Friday, the session before a closure, read off the calendar on file —
and the workspace's own 0/1 controls, each a point every session read as of the period's exit:
its `ts_init` at or before that exit and its `ts_event` on the session's date in the clock's
zone, which west of Greenwich a table stamped at midnight UTC on its date is not. The state is
not in the regression, so the null never refits it; the R² of the state on that design is
reported — under a contrast, over the sessions in either state.
Against `rest` the estimate is exactly the state's least-squares coefficient in a regression on
it and the design, β, times one less that R², and long or flat exactly s·β·f(1 − f)·(1 − R²) at
exposure f and side s; against a comparison, whose residuals were fitted on the sessions in
neither state too, the identity is approximate, and dividing `mean` by one less `control_r2`
overstates the move — with month dummies and many sessions in neither state by half or more as
often as not: measured on twenty states a year long under month dummies, about half the sessions
in neither, a noise-free move came out a median 1.60 times itself times one less `control_r2`,
and 1.03 to 7.28 times. Long or flat, `mean` is the excess a session; under a contrast it is the
mean long less the mean short, signed by the side, so a correctly signed effect is positive
under either.
The null ranks |t|, so p is two-sided, and a verdict passes a cell only with its `mean` above
zero — unless its measure declares a benchmark, below: one whose p clears `alpha` at or under zero fails as against the declared side, which
over a hold of several sessions its margin would not show, a round trip's gross being mostly the
follower's drift. Either way the session values the null and `se` read weigh each return so the
weights sum to zero — long or flat, the position less the cell's mean position. A position times its residual alone would overstate `se` by 1/√(1 − f) at exposure f,
as though the residuals' mean had not been fitted: measured on a thousand drifting followers held
half the time, sign flips of it put 1.3% of p at or under 0.05. Under `circular` the weights are
residualised on the design as the returns were, so `se` is the estimate's own, and every shifted
position is residualised afresh, so each shift is judged by the statistic the observed alignment
is; weights not residualised would overstate `se` by about 1/√(1 − R²), as though the design
shared nothing with the state — measured on a state with an R² of 0.52 on a weekday design, 1.47
times the estimate's spread over 2,000 redraws, against 1.01 residualised. Under `sign_flip` they
are not: residualised, a month's block sums share its fitted mean across the blocks it spans and
spread less than their total does, so the null would run above its level — measured with weekday
and month dummies over 250 sessions in blocks of five, contrast positions in runs averaging ten,
6.95% of p at or under 0.05, against 3.05% on the weights alone. So under `sign_flip`, `se` and
`mde_bp` read the weights alone, and where the design shares the state that overstates the
estimate's own and understates `t` — against `rest` and long or flat by about
1/√(1 − `control_r2`), against a comparison by less, `control_r2` being taken over the sessions
in either state while the residuals are fitted on every held session (measured on a state with
a `control_r2` of 0.541 on a weekday design over 500 sessions, one in five in neither state, `se`
was 1.32 times the estimate's spread over 2,000 redraws, where 1/√(1 − 0.541) is 1.48; long or
flat, at an R² of 0.522, 1.47 where it is 1.45). That does not make `se` or p conservative: the
block sums decide both, and under month dummies, for a state that changes sign inside the month,
they understate the estimate's spread on either weighting — below. Under a
contrast judged by circular shifts a session in neither state holds a value too — its
residualised weight, what the design shares with the contrast, times its residual — and none
with the intercept alone; `sessions` counts the sessions in either state either way.
Each position — a run of sessions, joined across a boundary only when its periods are contiguous — is charged one round trip struck at its entry and its
exit, so a state held for days close to close pays once and open to close pays daily.

**A condition can be set against holding its follower.** A contrast says whether the follower's
returns differ between two states; it does not say whether trading them beats owning the
follower, which a strategy that is short or flat where the follower rose has to beat by more than
the drift it gave up. A `condition` measure that declares `benchmark: hold` asks that of every
cell beside its contrast — of a test held a day or more, the question a lane scored on
`wf_sharpe_vs_hold` is asked, whose hold never sells — and a verdict then judges the cell by it
in place of the contrast's p and sign. The positions make, each held session, their period's simple
return times their side — the change in equity of one unit of notional re-sized each session,
the footing a card's `wf_sharpe_vs_hold` reads its strategy on, per unit of the room it is sized
off, and its hold on, per unit of its equity — less the
fills they made there: a position's entry on its first session
and its exit on its last, the fills its round trip is, crossing the touch on a quoted follower.
The hold makes the follower's close-to-close simple return each of the same sessions, whatever the
test's entry and exit — a hold is long overnight too, so an open-to-close test is set against the
hold it would replace — booked as a position of one held throughout and joined across contiguous
sessions as any position is: one round trip over held sessions with no gap, and at a gap — a
state undefined, a session another cell of a circular family lacks — the round trip the
positions pay there too, so a cell held long close to close throughout is the hold, fill for
fill. A simple return and not the log return times the side, because minus a log return is not what
a short makes: −log(1 + r) exceeds −r by about r²/2 where a long's log(1 + r) falls short of r by as
much, so a hold long throughout would be set against shorts credited about r² a session and flat
sessions about r²/2 — 2 bp a short session where a session's return has a spread of 1.4%. Charged once while the positions paid at every gap, such a cell read below its own hold:
by 0.17 of Sharpe in a family where the other follower lacked one session in ten. Each is
scored by its annualised Sharpe, at a zero rate and one degree of freedom, its periods a year
the held sessions a year of the window, and the cell by the difference, reported with its
paired error by Memmel's correction of Jobson–Korkie, widened for serial correlation, the
hold's Sharpe, the mean excess a session and the difference fold by fold.

The hold does not move under a shift, so the measure's own circular shifts redraw the positions'
Sharpe alone, their fills recomputed where the rotated runs begin and end. Rotation keeps how
long the positions are short and flat, so a cell's differences over every alignment the null
takes — their mean `null_mean` and spread `null_sd`, the observed alignment among them — are
what that exposure makes at random: close to close, `null_mean` is below zero wherever the
follower rose and the positions were not long; open to close the positions earn the session
alone and the hold the night too, and a session's own Sharpe above the hold's puts it above
zero — measured on `judge` long or flat at 0.8 exposure, a session drifting 10 bp on 80 and a
close-to-close 5 on 100, above zero in 34 of 40 seeds. The null is not symmetric about zero, so
sign flips cannot judge it and `benchmark` is refused under `sign_flip`; and its centre and
spread differ from cell to cell, so a family is judged on each cell's difference studentised by
its own, `(difference − null_mean) / null_sd`, a single-step studentised max in the manner of
Romano and Wolf, the spread read off the null itself: a cell's p is
one-sided and family-wise, `(1 + R) / (shifts + 1)`, R the shifts in which the family's largest
studentised difference reaches the cell's — with every shift taken, the share of the N
rotations. Ranked by the largest raw difference instead, one cell's chance level set every
other's bar: beside a cell long or flat a tenth of the time on a follower falling 20 bp a
session, a contrast with a planted edge of 15 bp over 250 sessions passed at 0.05 in 8.0% of
seeds, where alone it passed in 73.5% (200 seeds from 0). Studentised, on the same seeds, it
passes in 64.5% in the family against 64.0% alone at 0.025, what two cells cost by Bonferroni,
and beside a long-or-flat test of no edge on its own follower in 65.0% against 64.0%.

That p says the positions beat random timing, not that they beat the hold: a strategy whose
Sharpe equals the hold's can beat random timing that gives up the drift. So the difference is
also judged against zero by its own paired error: `p_above_hold` is the one-sided normal p of
`difference / difference_se`, times the family's cells holding any session — Bonferroni, valid
however the cells move together — capped at one, and a pass needs both p and `p_above_hold` at
or under `alpha`, beside `min_sessions`, the margin and the events a day. Measured on `judge`
over 300 seeds from 0, a cell long or flat at half exposure in runs averaging twenty over 1,000
sessions, its edge sized to give the hold's Sharpe to first order — its difference averaged
−0.14, sd 0.35: its timing p was at or under 0.05 in 84.3% of seeds, and a verdict that took the difference's sign for the second clause passed 35% of them
as beating the hold; with `p_above_hold`, 1.0%. The timing p's level holds as the contrast's
does — measured on `judge` over 250 sessions, contrast positions independent of returns that
drift 5 bp a session on a noise of 100, 2.5 bp a fill, every shift taken, 2,000 seeds from 70000:
one cell in runs averaging 20 put 5.15% of p at or under 0.05 and 9.65% at or under 0.10; a
family of two, 5.15% and 9.90%; runs averaging 5 on a drift of 10, 5.20% and 10.10%; and a
family of two over a mean that wanders as an AR(1) of coefficient 0.99 and stationary standard
deviation 0.3 of the noise's, 5.05% and 10.45% — all inside binomial 99.9% bounds of the 4.8% and
10.0% its 250 sessions allow, 3.2–6.4% and 7.8–12.2%.

**Derived legs are functions of legs, and a fitted one says on what it was fitted.** A
`basket` is a weighted sum of its legs' log prices, a `spread` is `log long − beta log short`,
and a `gap` is one asset's price on two venues as a fraction of the second. Each is live only
where all its legs are, moves at the union of their points, and trades leg by leg in its
shares when it is a response's or a catch-up's follower. A spread's beta is stated, or fitted by least squares
of one leg's log price on the other's over the window (`fit: window`), in which case every cell
reading it carries `in_sample_fit: true`, or over the window's first fold (`fit: first_fold`),
which then scores no cell that reads it, so the later folds judge a hedge they did not choose.
A spread's increments against their own past is mean reversion measured without a model: a
`lead_lag` of the spread against itself.

**Missing data is fetched, never skipped.** A series the catalog lacks is fetched through the
adapter that declares it serves it, and a snapshot taken; data held but frozen by no snapshot is
frozen; an instrument no definition resolves is refused, and the remedy is to resolve it — under
the key the reference adapter files it by, which for a vendor whose keys carry no venue is the
id's symbol, or by a manual entry; a series that resolves and that no adapter serves is refused,
and the remedy is to build one (`docs/adapters.md`, the three declarations a screen asks). A
signal — a registered custom type's numeric field, filed under an instrument — is a series of its
own and takes the same steps; a workspace usually holds one as a file, so its remedy names the
`csv_parquet` load first.

**The session is the unit of replication, and the family is the lattice.** A cell's evidence is
one value per session — for `lead_lag`, the correlation of one series' returns with another's at
a lag, on a grid — reported as the mean across sessions and the standard error of their spread.
Each measure's cells are judged together by max-T over session sign flips: one shared vector of
signs per draw, `[screen] draws` draws, seeded from the screen's bytes, the snapshot and the
measure's index. So forty lags of one pair are one family, not forty chances, and the same pins
give the same numbers. Every result states, measure by measure, the assumption that rests on:
for the session measures, that sessions are roughly independent of each other. A condition's
position persists for runs of sessions, so its null is declared with it: its values summed into
blocks of `block` sessions and sign-flipped (`sign_flip`), which assumes the blocks roughly
independent, or its positions shifted round the calendar against its residuals, one shift
shared by every cell (`circular`), which keeps the positions' own runs and assumes only that,
with no relationship, every shift is as likely as the observed alignment. Blocks are only
roughly so: with few of them and a state persisting about a block's length the null runs
slightly above its level — over 250 sessions in 25 blocks of 10, long or flat on runs averaging
10, 5.3% of p fell at or under 0.05 and 10.6% at or under 0.10, against 4.7% and 9.6% with
positions independent session to session. Month dummies over a window of a year or two move it
either way, by how the state falls inside the month: each month's residuals sum to zero, so two
block sums inside one month covary with the sign opposite to their weights'. Where the
weights keep one sign across a month's blocks the sums are anti-correlated and the null runs
below its level — the 3.05% above. Where the state changes sign inside the month at about a
block's length — its first half, the expiry week, a cycle of about twenty sessions — they are
positively correlated, and the null runs above its level on the weights alone or residualised,
with `se` understating the estimate's spread and a `control_r2` near zero that gives no warning:
contrasting the first half of each month with the rest over 2025 in blocks of 10, `control_r2`
0.003, 10.7% of p fell at or under 0.05 and 16.9% at or under 0.10 over 1,500 seeds, against
5.5% and 11.0% with `demean: []`, and `se` was 0.82 times the estimate's spread (0.90 in blocks
of five). Exactly, the block sums' expected sum of squares is 0.70 of the estimate's variance
there under either weighting, and the shortfall fades as the window grows: 0.88 over 2024–2025,
0.98 over 2016–2025. Judge such a state by `circular`, which held its level on it: 5.07% of p at
or under 0.05 and 10.76% at or under 0.10 over 10,000 seeds from 90000, inside binomial 99.9%
bounds of the 4.8% and 10.0% its 250 sessions allow. A shift rotates one
index, so a circular family holds only the N sessions every one of its cells holding any holds:
a cell holding only some would have its positions shifted off its returns, keep fewer values
than it observed on most shifts, and pull the family's maxima down — measured on two contrast
cells over 200 sessions, one holding the last 60, 12.8% of the smallest p fell at or under 0.10,
against 9.6% when both held all 200. A cell that held more gives the rest up, from its
residuals to its round trips, so a follower with sessions the others lack keeps them only in a
measure of its own. The null takes every shift from 1 to N − 1, the whole group of rotations,
so the observed alignment's rank among the N is uniform and its p is exact as a level, as far
as the residuals are exchangeable under rotation; a set that left out the shifts near the
observed alignment would read p too small — measured on one contrast cell with runs averaging 40
sessions over 250, leaving out every shift under 60 put 2.9% of p at or under 0.01. A shift of a
session or two nearly re-aligns a persistent position and so nearly reaches its |t|:
persistence costs the null power, never level. Lag zero is refused: the same instant's
co-movement is not a lead.

**Thresholds are declared, never defaulted.** A screen with no `verdict` measures everything and
judges nothing. Sign flips over S sessions can give no p below 2^(1−S) — the observed signs and their
negation both reach the observed t. When the 2^S vectors are no more than the draws, each is taken
once and p is exact; when they are more, the draws estimate it, and an estimate that fell below
2^(1−S) reads the floor. So a verdict whose `alpha` is below what its `min_sessions`
allow is refused at validation (exit 3): five sessions cannot clear an alpha of 0.05. A
condition's null has its own floor, refused the same way: 2^(1−J) over the J blocks
`min_sessions` fill under `sign_flip`, and 1/`min_sessions` under `circular`, the floor of a
family of `min_sessions` sessions — the fewest a cell is judged on, so the worst case, since a
family holding more has a lower one. Beside a verdict, a condition declaring `mde_power` reports
the least |t| its null passes at `alpha` and the effect that would reach it at that power, in
`mean`'s units: a detection threshold, never a forecast. Long or flat, `mean` is s·β·f(1 − f) ·
(1 − R²), so at an exposure of a half and no calendar shared the move a session while the state
holds would need to be about four times `mde_bp`. Under `circular` it is read off maxima the observed data
make, and a shift of a session or two nearly re-aligns a persistent position, so a real effect
raises them: the threshold is conditional on the data seen, larger the larger the effect —
measured over 1,000 sessions with runs averaging 40, the median critical |t| at an `alpha` of
0.05 was 1.85 with nothing planted, 2.17 with 0.2 standard deviations long less short and 2.78
with 0.4. One with a verdict judges each cell `pass`, `fail` or `thin` — too few sessions to
judge — and the verdict is part of the file's bytes, so loosening it after reading a number is a
new screen with a new result, beside the old one.

**A result is immutable.** It is keyed by the screen's bytes, the snapshot and the measure
library's version; the same three again return it as it was. The version is the package's and
a digest of the library's files and of the screen package's own modules, so a build whose
screen modules measure differently — a fix shipped before the version moves, a development
build — measures again rather than being handed what the old arithmetic recorded. The digest
covers those modules alone: arithmetic a screen borrows from outside its package, such as a
hurdle's `fill_cost` or the quantities of `kanso.criteria.quantities`, is not in it, so a
build that changes only that is handed the stored result until the package version moves.

**The embargo holds.** A free screen's window is refused when it meets, for any registered
hypothesis holding one of its instruments — a leg's, or one a signal is filed under — the span from that hypothesis's certification start
less its embargo to its certification end: a screen chooses ideas, and the data that judges an
idea may not have chosen it. A bound screen reads its own hypothesis's research window and
nothing else. The embargo binds the other way as well: `kanso hyp validate`, and so `hyp add`,
refuses a hypothesis whose certification window, with its embargo, meets a window a recorded
screen read for one of its instruments, a signal's included. Whichever arrives first, the data
that chose an idea never judges it.

**From a cell to a lane.** `kanso screen draft` writes one `response` or `catch_up` cell as a
draft hypothesis, registering nothing (a `condition` cell is refused, because its seed would
read a custom type no template carries, and its hypothesis is written with `kanso hyp new`).
The draft's research window is the window the screen read, its
certification window is the operator's and starts no sooner than the embargo after it, its
`program.md` carries the cell's numbers, and its `strategy.py` is the cell's own rule as a
sleeve — a catch-up's with its fitted beta, its entry, its close, its stop and its cap. So the lane's first act, the baseline card, re-measures the screened cell through the
runner with real fills — measured on the demo's lead, a margin of 9.20 bp an event in the screen
and a net edge of 9.14 bp a trade on the drafted baseline — and a large gap between the two is
itself a finding before any proposal is paid for.

**A screen never gates a lane.** `research begin` and `queue add` read no screen result.

## Forecast

A forecast hypothesis asks what a target will be, not what to hold: at each session's
**decision instant** its forecaster reports one number per declared horizon — the target's
mean, a τ-quantile of it, or the probability of an event — and the number it is scored on is the
share of a naive forecast's loss those answers remove. It places no order, so nothing about it
is a fill, a cost or an equity return, and `nautilus/costs.py` is never called from it. The
`forecast` block that states it, and every refusal of one, is `docs/workspace.md`'s; the
construct is `docs/constructs.md`'s; this section is how a card of one is made and read.

**The panel and its decision instants.** A run builds one decision panel for the research
window, from the snapshot `kanso forecast baseline` reads, and every card of the run reads
it. Its sessions are the target market's calendar days; each session's decision instant is its
scheduled close — the calendar's hours, the early closes among them, which are measured dated
facts (`kanso.data.closures`) — less the declared lead, and is never read off the data, so a
half day's decision is at 12:50 under a ten-minute lead whatever bars arrived. A panel slot holds
the points whose `ts_init` falls in it and no other: every point is placed by when it became
public, its `ts_event` read only to state its price and to check the calendar against the stream.
The panel reads the catalog through backtest's own readers (`market_points`, `_custom_points`),
as a card of a strategy does. Prices are stated in the share basis of the panel's first session,
and a split rescales only the points stamped at or after it; the factor that restates a stored
price into a session's shares is handed over at that session's decision instant, and reads only
the splits taking effect by then. So what a forecaster was handed at an origin never changes
with the window's end, or with a split the window's last day has not reached.

**Lock-step.** A card's forecaster runs in a child with no catalog and no workspace, in an
empty directory outside it, importing no engine. The parent writes the child the forecaster's
file and then one row per origin — what became public by that origin's decision instant and was
not sent before — and writes row `t` only once it has read answer `t − 1`, so no later point is
in the child or its pipe when it answers. The child re-checks every row against the span and the
instants before it reads it. The answers come back as one float32 per origin and horizon; an
answer at a scored origin that is not finite and inside the loss's domain is a crash naming the
origin, the horizon and the value. The research panel is the only one a card may name: the
runner refuses any other window, or a panel that reads past it.

**Targets and functionals.** The target is one quantity of the catalogue (`kanso.forecast.
targets`) on one universe instrument — a session's realised variance, a log return over a
span, a path event — and its outcome at horizon `h` is computed by kanso's own arithmetic from
the target's bars, stamped at the instant the last point it reads became public. The functional
is what of the outcome's law the answer reports, and the loss is the objective's: a skill
objective's `applies` names the functionals its loss is consistent for and the target supports
it is defined on, so naming the objective names a loss that rewards reporting the functional
honestly — strictly so where the target's law is continuous — and `tests/forecast/test_losses.py`
fails when a pair the catalogue admits is not consistent.

**The naive library and the after-the-fact rule.** Every forecast is scored against the
package's library of naive forecasters (`kanso.forecast.naive`): trailing, expanding and
exponentially weighted means, quantiles and rates, the last value, and means that read today's
partial value of the target, each computed at every decision instant from what the forecaster
itself holds — `NAIVE_HISTORY + h` sessions before an origin, 505 plus the horizon, define every
member there, which is why a forecast's warmup is at least that. Per horizon, the bar is the member whose weighted loss over the window being read is least —
chosen *after* the fact, on that window, under the objective's own weights — which can only
favour the naive. No model and no operator names it. `research begin` strikes it once for the
run, as the **reference** — the outcomes, every offered member's forecasts, the scored origins
and their fold weights, and per horizon the strongest member and its loss — stores it, and
records its sha on `run_begun`; `kanso forecast baseline` prints the same bar without a run.

**The skill and its error.** Per horizon the skill is one minus the forecaster's weighted loss
over the bar's, and the objective is the mean over the horizons, each weighing alike, in units
of the bar's loss — the objective's definition, not a choice. Nought is the bar; a copy of any
member scores at most nought, and the strongest itself exactly nought. Its error is the delta
method's, read off each origin's influence at the worst of three lags the window's length and the
deepest horizon set (`kanso.criteria.skill`), since overlapping horizons and persistent errors
make a loss differential persist well past one lag. That error is first-order and the card's t
is not an exact test: of 600 readings of a forecaster no better than its naive over 1,500
origins, its errors persisting at 0.5, 0.8 and 0.9, a card's one-sided test at 0.05 passed 37,
38 and 41, where the customary lag alone passed 51, 52 and 51 (`tests/criteria/test_skill.py`,
measured on 2026-12-13; `docs/constructs.md`, Objectives).

**The keep rule pairs two cards origin by origin.** Two cards of one run share its reference,
so the bar's loss cancels: their difference is the skill of one less the other's, its error read
off the difference of their influences at the same lags, and a card keeps where that difference
clears `max(min_delta, k_se × se)` (The keep rule, below). Two cards scored against different
references are never compared. A card whose answers, rounded to three significant figures,
match a card already judged on `[research] redundant_pct` percent of the run's origins, and
whose skill is within the noise floor of that card's, is redundant.

**A run is its panel and its reference.** A lane that did not begin the run builds the panel
again from the catalog and cards on it only where its sha is the one the run's reference was
struck on, refusing (exit 2, remedy `kanso research end ID`) a catalog that has moved under the
run, a run whose `[research] folds` moved since it began, and a kanso whose target arithmetic or
naive library moved since the reference was struck. A process keeps the panel only while the
run is open. A forecast card's digest says
what it answered (Card, above), and its measurement is its answers beside the reference's sha,
so `kanso forecast show ID --series` prints every scored origin's answer, outcome and bar.

**The search is priced and its gates are required.** Every forecast card acts by answering, so
it is a trial: from the second, a plan carries `deflated_skill`, a reality check of the trials'
stored skill at three block lengths whose size `tests/criteria/test_reality.py` holds on the
searches of noise it builds. A forecast's plan carries `holdout_skill`, which judges at the
plan's `max_p` over the size of the forecast family the operator declares, and a quantile's or a
probability's carries `forecast_calibration` among its card gates (`docs/constructs.md`).

**No forecast is certified at a stall, nor in this version.** A forecast's stall judges its
research gates on research data — `deflated_skill` first — and starts no certification child
however they fall: spared where one refuses the best; recorded `ready` only where the lane read
the best card's measurement, a gate judged it and none refused it; and otherwise recorded
neither, its `unjudged` saying why — the card measured under other `[research]` settings or
another criteria version, which a trading stall's child would have run again, no measurement
kept, or every reading skipped. `research_plateau` re-runs the forecaster, so a stall leaves it
to the forecaster's certification and records why. Its certification window is read by
nothing in this version: `kanso cert run` refuses a forecast card, and no reference struck on a
certification window is stored.

**What it does not do.** The panel holds bars and declared signals, and no quote, print or
book. Its slots are the regular session's: no pre- or post-market point is a forecaster's. And
a target is computed off the last regular-session bar's close, not the official closing print;
a forecaster may read the daily bars, stamped by the decision instant, as an input, and the
outcome it is scored on stays the bars' own.

## Card

One experiment: store the lane's `strategy.py` as a blob under its sha256, run the backtest,
evaluate, record. Four outcomes, and each does something different to the lane.

| status | what it means | what happens to the lane |
|---|---|---|
| `keep` | every constraint passed and the keep rule cleared | this becomes the run's `best`, and the hypothesis's when it beats that or the run already holds it; only then is the blob written to `hypotheses/<id>/strategy.py` |
| `discard` | a constraint failed, or the improvement did not clear its noise floor | `strategy.py` is restored from `best`, else from the run's base. One that held a book already judged under the pins and moved the number past that floor also appends a `same_book` event, naming the book and both numbers |
| `crash` | the backtest raised, or exceeded its time or memory budget | the same restore, with the traceback tail recorded |
| `redundant` | it did not keep, it held the same book as a strategy already judged under the run's pins, and it earned that strategy's number to within the hypothesis's noise floor | the same restore; the card carries the metric it measured, the `redundant` event names the card it repeats and both numbers, and the command that asked for it is refused |

`results.tsv` is rendered from state rather than appended to, so the history survives every
restore. Three proposals into the demo:

```
sha7	metric	metric_se	n_trials	n_trades	wall_s	peak_mem_gb	status	desc	trades_per_session	hit_rate	median_hold_s	maker_share	fill_ratio	gross_bps_per_trade	cost_bps_per_trade	net_bps_per_trade	net_bps_per_trade_se	gross_bps_per_session	cost_bps_per_session	net_bps_per_session	first_fill_s	last_fill_s	active_s	skill_h	calibration_p_h
93510e2	0.000000	0.000000	1	0	6.168	0.185	discard	baseline	0.0000									0.0000	0.0000	0.0000					
f729a53	9.986730	1.065174	2	1003	14.868	0.216	keep	fade a 2-sigma deviation from a 60-bar rolling mean	3.8429	0.7498	960.0000	0.0000		15.0843	5.0038	10.0805	1.0545	5.7693	1.9137	3.8556	2340.0000	21060.0000	17460.0000		
340620b	5.285159	0.838720	3	1164	13.608	0.214	discard	exit at 1 sigma rather than half a sigma	4.4598	0.7474	540.0000	0.0000		10.3818	5.0026	5.3792	0.8191	4.6091	2.2204	2.3887	2760.0000	20760.0000	17040.0000		
020aef2	0.000000	0.000000	4	0	1.588	0.196	crash	scale by a rolling sigma helper that does not exist (intentional crash)																	
```

**A card that ran carries a digest of what its trades did.** A metric is one number, and one
number cannot say how it moved: a per-trade edge rises when every trade earns more and when
the trades that lost are dropped, and a contribution falls when the trades get worse and when
the book merely trades less. Shown only the number, a search scored on a contribution that
loses on every trade is rewarded for trading less and cannot see that it was; and a number
struck over a whole window cannot say when in each day a card traded, so a card whose every
fill lands in the first seconds of each session, its day ended there by a stop, reads like one
that trades all day. So the lane reads, off the run the card was scored on, the orders its
strategy submitted and the first point it was handed in each return period, the numbers
below, and records them with the card:

| field | what it is |
|---|---|
| `sessions`, `fills` | the UTC days the run struck a period end in — the days a signature reads — and its executions |
| `trades_per_session` | closed trades over sessions |
| `hit_rate` | the share of closed trades whose `pnl_net` was above zero |
| `median_hold_s` | the median seconds from a trade's entry fill to its exit fill |
| `maker_share` | the share of traded notional the venue reported as a maker's fill |
| `fill_ratio` | the quantity filled on orders that carried a limit over the quantity submitted on such orders; `null` when the strategy sent none. An order the emulator released at market fills with no limit, and a modify that raised a quantity is not in the order as submitted, so it is a reading rather than an identity |
| `period`, `filled_periods` | the run's `[research] return_period`, and how many of its return periods it filled in. The window is cut into them on the UTC clock, as the paragraph on return periods below says: each opens at the window's first midnight plus a whole number of periods, and a fill is in the one its instant falls in. `first_fill_s`, `last_fill_s` and `active_s` are read over the periods filled in; all five are `null` on a card recorded before the digest timed its fills |
| `first_fill_s`, `last_fill_s` | the median, over those periods, of the seconds from a period's first point — the first point the card was handed in it — to its first fill and to its last. No calendar is consulted: an offset is from a point, so a card whose every period opens on its own session's first point — a session that starts at the same local time every day and leaves nothing past the next midnight UTC — and that trades at the same local times reads the same either side of a change of clocks. A session that runs past midnight UTC hands the next period its last points, and that period is read from the first of them: where it does so in one season and not the other — New York's evening session, which closes at 20:00 there, does in winter, when that is 01:00Z, and not in summer, when it is 00:00Z — the same local trading reads hours apart either side of the change. Over an even count of periods it is the lower of the two middle offsets, so it is one some period filled at |
| `active_s` | the median, over the same periods, of the seconds from a period's first fill to its last. A burst that straddles a period's boundary, as a hold across 00:00Z does on a 24 h name at a daily period, reads as the whole period |
| `net_bps_per_trade`, `net_bps_per_trade_se` | the mean of `pnl_net / notional` over the closed trades, in basis points of the position opened, and its error: the per-trade objective over the whole window as one fold, the error read period by period. What `edge_per_trade` judges. Read that way an error has as many degrees of freedom as periods that closed a trade, less one, and on `p` such periods reads low by `√((p − 1)/p)` — 0.71 of the error on two, 0.94 on eight — which the gate's margin allows for and this number does not; it is zero by construction when one period closed them all, however far apart they landed, so with fewer than two the error is `null` |
| `cost_bps_per_trade`, `gross_bps_per_trade` | the mean of `cost / notional` on the same trades, and the net plus it |
| `net_bps_per_session`, `cost_bps_per_session`, `gross_bps_per_session` | in basis points of the capital, per session: the sum of the returns — what the book made, an open position's mark included — every fill's cost, and the net plus it |
| `commands` | how fast the strategy sent its orders, counted as it sent them on the data clock: `submits` (one per order), `modifies` (one per modify the engine sends), `cancels` (one per order a cancel would reach), and `peak_60s` and `p99_60s` — of the counts of commands in the 60 s ending at each command, that one and every other sent at the same instant included, the largest and the 99th percentile by nearest rank, so a cancel and the order replacing it in one handler each count two; and `refused_submits` and `refused_modifies`, the submits of an entry — every order of an entry's list — and the modifies a stated `costs.orders_per_minute` had no token available to, the bucket holding fewer tokens than they cost — a list one for each of its orders, all or none — or a cancel waiting for its tokens or an exit owed for want of a token waiting for one, dropped unsent while the card ran on, so in none of the other counts. A command is what the sleeve asks of the venue, so an order the engine's emulator holds is counted when the strategy submits it and its cancel when the strategy sends it. What a stated `costs.orders_per_minute` is set against; `null` on a card recorded before cards kept it, and the refused counts zero on one recorded before they were kept |

Gross is before fill costs and net after, so gross less cost is net, per trade and per
session; funding, which is a payment on what was held and not a fill cost, stays in both. A
number with nothing to be read off — an edge with no closed trade, a share with no fill — is
`null`, never a zero. The proposer is shown every recent card's `n_trades` and digest beside
its metric, rounded to four places; `research card` prints it as a `trades` line and an `edge`
line, a `commands` line where it counted them, and a `timing` line, and carries it under
`--json` as `digest`; `research show --json` carries the newest card of the bytes it prints;
and `results.tsv` carries fifteen of its numbers after `desc` — none of `commands` — appended
so that a reader taking the first nine columns by position reads what it always read — the
three timing columns after the twelve that came before them — an absent
number an empty cell. A card of a turn that ran several carries the digest one card of the
same bytes carries; 0.18.0 and 0.19.0 recorded such cards with none. A crash, a card
refused before or during its backtest, and a card recorded before 0.17 carry none. In the
sample above the keep closed 3.84 trades a session,
three in four of them winners, held for a median of 16 minutes and netting 10.08 ± 1.05 bp of
the position — 15.08 gross less 5.00 of cost — and the discard after it traded more, 4.46 a
session, for 5.38 net: its number fell because each trade earned less, not because it traded
less. The demo sends market orders only, so `fill_ratio` is empty. The keep filled in all 261
of its daily periods, its first fill a median 2,340 s and its last 21,060 s after its period's
first point — the session's first bar, which closes at 09:31 in New York in winter and summer
alike — with 17,460 s, nearly five hours, between them: a book that trades through the
session, where one whose stop ended its day a second after the open would read a span of
about a second.

**A forecast's card digests its answers instead.** It placed no order, so it has no trade and
no venue model: its `n_trades` is 0, its `n_forecasts` the scored origins it answered, and its
digest, stored with `"kind": "forecast"` where a trading card's carries `"kind": "trades"` (a
digest stored with no `kind` is a trading card's), holds the `loss` it was scored by, its
`origins` and the `scored` origins among them; per horizon its `skill` and `skill_se`, the
strongest `naive` there and its loss `naive_loss`, and the calibration reading's
`calibration_p` and `calibration_gap`; and its skill per fold (`folds`) and per calendar year
(`years`). `results.tsv` carries each horizon's skill and calibration p, comma-joined, in two
columns after the trading digest's, `skill_h` and `calibration_p_h`, empty on a trading card;
`research card` prints it a horizon a line, and `kanso forecast show` prints it again, with
every scored origin's answers under `--series` (`docs/cli.md`). Wherever kanso counts the cards
that **ran and acted** — the trials a search correction prices, the card a run's time budget is
struck from, the searches behind a book — a card acted when it traded or when it answered a
scored origin, so a forecast search of two is priced as two draws (## Forecast, below).

**A card that ran keeps what its number was computed from.** The metric is one reading of
the run the card child measured — its return and equity at each period end, every closed
trade with the fills that made it, every fill with its cost — and that run used to be scored
and dropped, so a question about how a number came to be, whether the first weeks of the
window already said what the whole window did or whether one week carried it, could be
asked of no card ever run. A card that ran to a result — a redundant card and a baseline
included — keeps its **measurement**: the objective and its folds, the run, the host-alone
run or the benchmark run the objective read beside it, and the criteria version of the kanso
that scored it, stored as one blob of canonical JSON compressed with zlib, its runs in the
form a stage's realised windows are kept in, and named by the card's `measured_sha`. It is
the arguments the card was scored with, so under that criteria version the objective on it
returns the card's metric and error exactly (`kanso.research.records.Measurement`, whose
`compute` is that call and whose `between` cuts the run, its host and its benchmark to any
span of the window for a reading the loop never took).
A fill charged a dated spread (`docs/workspace.md`, `costs.spread: dated`) keeps the instant
its price was struck at as `price_ts_ns` — the reference time of the point the venue priced it
at, under a latency another part of the session or another day than its own — so the row and
the part it paid are read again from the record; a fill no dated spread charged keeps none,
and its record is what it was before the field.
A run whose venue applied a split to a position it held keeps each as `adjustments` — the
instant the venue applied it, which is the instant the point that carried the market past
the split was published at, the instrument, the quantity it changed, the cash it paid in lieu
and the ratio of the split the venue's event names, so two splits applied at one point each
keep their own, and, where the venue matched some of that instant's fills of its name before
it, how many (`fills_before`), which come first among them in `fills` — which the runner
booked into its equity at that instant and which the fill path `intraday_drawdown` reads
replays there, after those fills. A run that held nothing through a split keeps none and
is stored as it was before the field, and a run stored before runs kept them reads as one
that carries none, which the fill path cannot replay (`intraday_drawdown`, What a card must
satisfy, below). A holding whose mark was under zero at an end — a future's can be — says so
(`below_zero`), since its notional is an absolute; every other holding is stored as it was,
and one stored before holdings said so reads as at or above zero.

Under another kanso, `compute` is that kanso's objective on the same run, and a release can
compute an objective differently: 0.17.0 made an objective's error the error of its mean,
read off its own series — a per-trade edge's period by period — where 0.16.0 took the spread
of the fold means, so on the same trades the demo keep's error is 1.065174 where 0.16.0 gave
1.064759: close, and a different statistic. So the measurement names the version that scored
it, and a reading set beside the card's own number is one arithmetic only where the two
agree. The version is the one installed when the card ran, which after an upgrade is not its
run's pin — a run is carded by whichever kanso is installed when its next card runs — and it
is the package version and a digest of the criteria library's files, so a release moves it
and an edit to an objective's code between two development builds of one version does not.

The same bytes measured twice under the same pins and measured the same way — the same
`[research] capital`, `folds` and `return_period`, venue model, host version, sleeve budget,
grains and warmup (below) — by the same kanso measure the same run, so the second card names
the first one's blob; move any of them and the second is a blob of its own. A crash, a card
refused before or during its backtest and a card recorded before cards kept one have none.
`research show --measured` prints the newest measurement a strategy's cards kept, passing
over a newer card of the bytes that kept none and saying so, here on the demo's keep (the 257
period lines between the first two and the last two are elided); an older card's, one a newer
card of the same bytes replaced, is `kanso.research.records.measurement_of` on that card:

```
$ kanso research show demo_mr --measured
card       f729a53 · keep · fade a 2-sigma deviation from a 60-bar rolling mean
measured   net_edge_bps over 4 fold(s) · criteria 0.18.0+d0c850ba1d88
metric     9.986730 ± 1.065174 · 1003 trade(s) · 2006 fill(s)
periods    261 of 1d · capital 100000.00 USD · UTC
           2024-01-02        +55.81       100055.81
           2024-01-03        -31.91       100023.90
           2024-12-30         -0.05       109976.70
           2024-12-31        +86.48       110063.18
```

and `--json` carries the whole of it. That measurement is 981,070 bytes of JSON stored as
77,803; a synthetic run the size of a tick lane's largest baseline — 98 daily periods, 6,000
trades of two fills each and the 12,000 fills — is 5,704,680 bytes stored as 704,643, encoded
and compressed in 0.18 to 0.25 s. A card scored against a host-alone run or a hold carries
that run in its own blob, so each blob reads back whole from its one row and the host or the
hold is stored again on every card of the run: the same synthetic run beside a host-alone run
of its size is 11,410,530 bytes stored as 1,409,471, in 0.29 to 0.52 s, and beside a hold of
one fill 707,664. Nothing deletes a measurement (`docs/workspace.md`, `state.db`).

**A card runs in a child process with no path to any catalog.** The parent reads the
research window — and the warmup sessions before it, when the hypothesis declares them —
out of the catalog and hands the points to the child, which starts in a new
session under an environment allow-list. A card therefore has no route to data outside its
window even if its code went looking for one. The parent supervises wall time and resident
memory and kills the process group on breach. The wall-time budget is three times the wall
of the run's first card that acted — traded, or answered a forecast's scored origins — and
never under 60 s, and a card killed for it is a `crash`. The baseline is the strategy the run
starts from, and the first card of the run. A hypothesis's first run starts from the
workspace's `strategy.py`, and when that is the stub
kanso renders, as in the demo, the baseline trades nothing: the budget is three times its
wall (the `budget` `research begin` prints) until a card trades, and that card strikes it
from its own. Struck once from a baseline that traded nothing, a card that traded spent the
headroom on its fills and could be killed before it was scored. Struck from one card's wall,
the budget can still kill a card that makes several times that card's fills. The run records
which card struck its budget (`budget_sha`), and `research card` prints the budget after every
card.

**The window streams to the child.** The parent starts the child first and hands it the
window on its standard input while it runs: it reads the catalog in steps of an hour when the
hypothesis requires prints, quotes or a book and of a day otherwise, cuts each read
into chunks of at most 250,000 points — always between instants, so every point of an
instant is in one chunk — and reads the next chunk only once the last is wholly written. A
read is one step, or that step and as many after it as hold at most 250,000 points together,
counted before any point is read: the engine writes a file in row groups of 5,000 points,
each stating its first and last instant, and a group reaching past one step has its instants
read, and nothing else of it, and is counted step by step. So a step holding more is read
alone and a window is read in as few reads as its points need, each of them one chunk.
Reads are lengthened so only for a feed marked however its instants fall — every window of
prints, quotes or a book, and any of several names (Delivery, below). One name's bars and
custom points are marked chunk by chunk, so a read of several days would mark days a day's
read left unmarked; that window is read a day at a time wherever it holds a point, as it
always was, and only the days holding none are read together. On a workspace holding
fifteen names' quotes and prints at whole minutes of the regular session, filed a month a
file, January 2022 took 696 hourly reads and 207.5 s and takes two reads and 0.8 s, handing
on the same points and markers byte for byte; three years take 76 reads and 23.5 s, where
they took 26,256 reads and 70 to 110 minutes. Eighty-two names' daily bars filed a file a
name, whose groups each reach across years, were read a day at a time when a group was
counted whole on every day it met — 6,554 reads of 82 catalog queries over a 17-year window
and its warmup, about 9 s a read — and are two reads and 10.3 s, the same bars and markers
byte for byte; each window lists the catalog's files once, rather than once a query. A file
it listed that a `kanso data load --replace` or `--supersedes` removes while the window
streams is found gone by the read that wants it, which lists that type's files again and
reads what took the file's place, as a read listing the catalog itself does; a read that
finds one gone again once it has listed afresh is refused (exit 2), naming the series, with
the remedy to let the load finish and run again. A file a load writes where the window
listed none of its series is read by a later read only once one of that type has listed
afresh, and otherwise by the next window. Three hours of one name's prints at 360,000 an
hour are still read an hour at a time. The child
runs a chunk before it reads the next, so the child holds the chunk it is running and the
parent the read that chunk was cut from — an hour of a dense feed, a day of bars, or no more
than a chunk of a sparse window — until every chunk of it is written; nothing of the window
is ever on disk.
Where a window is cut changes nothing. Prints, quotes and book changes are read in the order
the catalog's files hold them, because the catalog's own sorted query leaves the points of one
instant in an order that depends on the span asked for: on a day of OKX BTC-USDT-SWAP prints,
79 of 524,932 instants came back in a different order read by the hour than read whole, and a
card trading on twenty minutes of them sent 9,064 orders read by the hour and 9,060 read
whole. Read from the files, the day's prints and its 10.8 million book changes come back in
the same order either way. The suite reads a catalog of prints that share instants unevenly
by the hour, as its files allow and whole, and runs one tick window read by the day, by the
hour, by the hour cut to seven points a chunk and as its files allow — of one name, and of
two whose quieter one's book changes always follow the other's and some of whose chunks hold
its prints and none of its changes — one whose first hour holds book changes and no print,
and one daily window cut to a bar a chunk; each is the card the whole window gives when it
is run in one process. It also streams a sparse window of quotes and prints, a dense one of
prints, two names' month of daily bars, and one name's daily bars with two settlements at one
instant both ways, a step a read and as their files allow, and the ordered points and
markers handed on are the same; read in one, the last would be marked on days a day's read
leaves unmarked. Measured on a day of BTC's book and prints on 2026-10-02: a fresh child holds about 0.2 GB of its own and 0.66–0.81 KB per point of the
chunk it runs, about 0.4 GB at the cap, and caps of 10,000, 50,000 and 200,000 points and
none gave the identical card at about 10 ms of CPU an extra chunk. Read and staged a day at
a time as before, the same day of a three-level book was estimated at 4.5 GB in the child and
4.8 GB in the parent, and a 45-day window at 22.8 GB on disk before the card began. A card's
clock starts with its child, before the window is read, so its `wall_s` and its time budget
count whatever part of the read the run did not overlap. A refusal the parent makes while it
streams — a `wanted` check, a stop, an overlay grain the catalog does not hold, a window that
holds nothing but its warmup — kills the child first and is raised as the refusal it is; a
child whose stream stops before its end refuses it, and never reports the part it was
handed as a card.

**What a point costs a card.** A card's child does its work a point at a time — it folds
the point into the marks the extraction strikes the equity curve at, orders it and marks its
instant, hands it to the engine, and runs the venue's modules and the sleeve's handlers on it —
and a window of prints and quotes carries a flush marker behind almost every point, which the
engine delivers as an event of its own. So kanso keeps what it adds to a point to reading it
once: the engine's own validation, which reads the first point of an `add_data` call and sorts
every instrument id the cache holds to check it, is asked once for each kind of point in a
chunk and not once for every run of one type, which in a marked stream is nearly every point;
the marks are folded from the prices a quote, a print and a bar carry, read once each; the
venue loads kanso's corporate actions, `Availability` and `Tape` as one module, so each event
asks one module of each venue and not three; and the child's collector, which a point's marker
and the tuples of its dispatch would otherwise run every 700 allocations, is held to longer
intervals with everything the child holds before the window frozen out of its way. None of it
moves a number: the same cards, run before and after on 2026-10-12 over three sessions of
`crypto_proxies_0928`'s eight names — 11.9 million quotes and prints — gave byte-identical
runs, one of 23 fills and one of 8,003. Run side by side, two pairs of the first took 633.2 s
and 671.2 s of wall time (468.5 s and 485.3 s of the child's CPU) before and 412.9 s and
434.8 s (292.0 s and 298.0 s) after, and the second 858.7 s before and 616.2 s after, its
orders being the engine's to handle. Of what is left, about half is the engine's own dispatch,
matching and identifiers, and half the Python the venue's modules, the harness and the sleeve
run on every point and marker.

**What a trade costs a card.** The engine's portfolio records each position it closes in its
analyzer, which copies every record before it to append one, so a card's wall grew with the
square of its trades; kanso reads nothing the analyzer keeps, and the engine a card runs in
has it record nothing (`kanso.nautilus.facts`). Measured on 2026-10-31 on one name's 1 s quotes
and prints over 27 sessions, the same cards before and after, byte for byte: 1,002 trades took
20.1 s and take 19.1 s, 10,028 took 64.6 s and take 27.8 s, and 35,425 took 634.0 s and take
118.5 s. A node — a replay's or a stage's — still has its
analyzer record every position it closes, so its wall grows with the square of its closes
where a card's does not. Across names a close still costs more the more closes came before it:
on a NETTING venue the portfolio re-reads the closing name's snapshots whenever a close in
another name came between (`kanso.nautilus.facts`, a design constraint). Over the same tape of
two names, 10,028 trades in one of them took 46.2 s and the same count across both 512.4 s;
over seven sessions of twenty names, 10,237 trades in one took 112.0 s and 9,805 across all
twenty 141.5 s.

**A replay streams its window as a card does.** `kanso replay run` and `parity` read the
range through the reads and chunks a card's
child is streamed, in the replaying process: the research path runs each chunk in the engine
before the next is read, and the live path releases each into the node once the one before
has been released and the node has gone quiet. Between two chunks both do the same things in
the same order — the fills so far are priced at the chunk's quotes, the sleeve is held for the
next chunk's markers, the venue is bound to what it carries — so a range is replayed the same
however it is cut, and the two paths agree at a tolerance of zero over a window of one
name's or two names' book changes and prints cut to seven points a chunk, as over one handed
whole. What a session records of its stream is a count and a digest (`docs/workspace.md`,
`sessions/`), folded in as each chunk is released, so the digest of a range cut into chunks is
the digest of the range run whole and nothing is written until the replay has finished. So a
replay holds one read and one chunk of its range, never the whole, and keeps none of it on
disk. Measured on 2026-10-02 on one day of OKX BTC-USDT-SWAP's
three-level book and prints (5,668,044 points released): `kanso replay parity` gave
`identical` on 2,556 intents in 874 s at 0.88 GB resident, where the acceptance build that
read the day whole, earlier that day, reached a 6.0 GB footprint and was stopped; on two days
of GRAM-USDT-SWAP (863,292 points) it gave `identical` on 1,723 intents in 148 s at 0.47 GB,
against 813 s and 0.98 GB on that build, and
the streamed engine session's intents equal those of the same range run whole in one
process, element by element. A stage node still reads each version's window whole before it
builds the node (`kanso.nautilus.node`), where certification's runs read theirs a chunk at a
time (*Run, lane and the envelope*).

**Return periods are cut on the UTC clock.** The window opens at 00:00Z of its first day,
and from there the runner cuts one `[research] return_period` after another — a day by
default — for as long as the window lasts; a period exists only when a point landed in it,
and a point lands in the period its `ts_init` falls in. A bar is stamped at its close, so a
daily bar lands in the period after the day it summarises: on a 24-hour venue the day's bar
closes at 00:00Z and lands in the following UTC period, the same rule under which an equity
daily bar a vendor stamps at 05:00Z is counted in the UTC day of that stamp. On such a
venue trading days are calendar days, so a series that printed every day is annualised at
what `periods_per_year` observes — about 365 periods a year, the count the window held
over its own length in years, with no constant assumed; the warmup sessions the runner
resolves are the calendar days that printed, seven a week; and a `session_scope` point
admitting a name for a session must be stamped in `[00:00Z, first market point)` of that
session, because the session opens at midnight there — where the first market point is
the bar that closes at exactly 00:00Z, which summarises the previous day's last period,
that bar is ordered ahead of a scope point stamped at the same instant and is judged
under the previous session's scope while its return folds into the new period. No calendar
decides a return period or a scope's session: each is cut on the UTC days of the points the
catalog holds, whichever venue printed them. The closures `kanso.data.closures` holds decide
which missing days coverage excuses (Snapshot, above), and the days a warmup counts below a bar
of a day: there a point is dated by its market's own clock, New York's for a US equity, so an
evening stamped past 00:00Z is its own day's, and a day a name's market was closed on is no warmup
session for it; on a venue with no calendar on file every day it printed on is one
(`docs/workspace.md`, *`warmup`*).

**A period target stops a card's week, and the card is read as it ran.** A hypothesis that
declares `period_target` (`docs/workspace.md`) is held to it by the harness, on the card as on
a certificate, a replay and a stage: once a New York week's P&L — `balance` less the equity the
runner struck at the week before's last point, carry included — reaches `target_bp` of the
capital or of that opening equity, the sleeve's working orders are cancelled, every name it
holds is flattened at that name's next print or quote, and no entry goes until the next week
has opened and the sleeve is flat or wholly on its way out at market. The flatten is an
ordinary fill, charged once by the runner, and the card is the run that held to the rule. The
run records what the rule did, as the harness did it (`period_stops`): every New York week it
traded in (each it was handed a point in after its warmup, whether or not it placed an order,
and on a stage restart the week it resumed trading in),
each week it stopped — the week's opening, its anchor and threshold, the instant the point the
target was reached at became available, the part of the session the minute that point covers
falls in, read off its reference time as `self.session` reads it, and `balance` there, how many
orders and modifies the stopped week dropped unsent, and every fill of an order the sleeve sent
while stopped, whenever it landed, with the instant the venue struck its price at, that
minute's part of the session and the volume of the name's bar there, then the `balance` after
the last of them and whether it landed in the next week — and the week open at the run's last
point, with its P&L there and whether it stopped, which a stage restart inside that week resumes
(Stages). The instant a fill's price was struck at is
read off the venue's record (`kanso.nautilus.struck`), which every run of a target loads,
dated spread or none, and never off what the sleeve has been handed: the venue fills a resting
order while it applies a bar, before the sleeve is handed that bar. That record is in no
return: the stops are already in the fills and the equity. A stage window's own flatten after its last point is
the stage's and no stop's fill, and the week open there is read after it, so its P&L carries
that close's cost; a window a halt ends is not flattened, and its open week is read where the
halt left the sleeve, what it holds never closed and marked at the last price it was handed.
`research show --measured`, `cert run`, `cert show`, `monitor run` and
`kanso replay` print it on a `stops` line — the weeks stopped of the target's weeks traded in,
never the return periods — and carry it under `--json`, and `kanso replay parity` compares the
two paths' records element by element (`docs/cli.md`). A week belongs to the fold its opening
falls in, with its stop, and one that opened before the window — the week a window opening
midweek opens inside — to the first fold. `balance` marks each name at its last print or quote, so on a feed
that asks for `trade` one print well outside the quote can reach the target or keep it from
being reached: measured on 2026-10-30 over the first second of nine opens of SPY, QQQ and IWM,
1,744 of 4,791 prints lay outside the quote in force, and one NVDA print of a single share took
a card's balance from −0.9 to −54 bp of its book. On bars it reads each bar's close. The
target's weeks are New York's, not the return periods. Under a `return_period` of whole weeks
`hyp validate` holds each window to the target's weekday, and the objective's weeks are then
the target's where no point falls between a window's first UTC midnight and the target's
opening: on US equities fed from 04:00 to 20:00 New York, with no overnight point, an opening
on a Sunday, or on a Monday no later than 04:00, whose UTC midnight is a weekend evening. A
later Monday opening leaves that morning's points between the two cuts, and an opening on
Tuesday to Saturday the evening before's post-market, so each such week is scored across two of
the objective's. `cost_stress` and `cost_scenario` re-price the recorded fills and keep the
path, so a scenario's number keeps the weeks the card stopped, though a cheaper model would
have stopped more of them and a dearer one fewer.

A card proposed by a model carries the proposer's own account of what it was: `tags`, one
or more of the twenty-one strings `kanso.schemas.TAGS` fixes — `signal_*` for what the
change reads, `horizon_*` for how long it holds, `filter_*`, `exit_*`, `sizing_*`, and
`parameter_only` or `refactor` for a change that moves no structure. The vocabulary is the
package's rather than the model's because the tags are read back as a **coverage** table,
keyed by them, that every proposal is shown: for each tag, how many cards under the run's
pins carry it, the best metric among them and its status, and the newest. A card
that failed `edge_per_trade` does not compete for that best: its session contribution
moves toward zero as losing trades are dropped, and the recent-card summary withholds
the contribution and shows the per-trade edge and its error instead. The recent
cards say what was tried last; the coverage says what has been tried at all, in a size
bounded by the vocabulary rather than by the hypothesis. A card made by hand carries no
tags, and reaches the table under none.

Both stop at the run's pins, because the pins are what make two numbers one comparison:
across a criteria version the arithmetic may have moved, and across a snapshot the data has.
But the criteria version is the package version and a digest of the criteria library, so
every release moves it — a performance patch as much as a new objective — and the next run
of a hypothesis would be shown nothing of what its runs under the release before had tried.
Measured in a live workspace on 2026-10-26: six lanes moved to 0.20.0 from runs begun under
0.18.0, with 23 cards behind the six hypotheses, three or four each and all discards, and
each new run's proposer was shown none of them and was free to propose every one again. So a
proposal is also shown the **earlier cards**: `earlier_cards`, the newest `context_cards`
times `cards_per_turn` cards of the hypothesis made under the same `hypothesis.yaml` and
another snapshot, another criteria version or both, oldest first, each as its sha7, its
status, the tags its proposer gave it, its description, and the criteria version and
snapshot that were the pins of the run it was made in; and `earlier_coverage`, how many of
all of them carry each tag. A pin names the kanso a run began under, which is not always the
one that scored the card: a run is carded by whichever kanso is installed when its next card
runs, so a run upgraded between cards has its later cards scored by the newer kanso under
the older pin, and the card's measurement, not the label, records which (Card, above). No
number is shown for any of them — not the metric, its error, the trade count, the digest or
a gate's evidence — because each was struck under its own run's pins, and a number is one
comparison only with numbers struck under the same pins; the instruction says that is why:
their ideas count, their numbers do not. A status is shown, as the verdict of that card's
own run on it, and the instruction says it is no score to beat. A card under another
`hypothesis.yaml` asked another question and is not shown, and a hypothesis with no earlier
card is sent neither key. Nothing that judges reads them: not the keep rule or the best, not
the coverage table, not the redundancy rule's books, not `n_trials`, which counted them
already, not the alignment judge, the scheduler, `explore` or certification. Bytes that
reproduce one are not refused as already carded, since what they score under this run's pins
is not known. They are read from the research window's `cards`, as the coverage is, so
nothing measured on the certification window reaches the proposer through them. And they are
fixed for the life of a run — a hypothesis has one active run, and every card it records is
under that run's pins, written once when it began — so they travel in the stable half of the
prompt, the system turn a provider caches by its exact bytes, and not beside the recent
cards in the user turn, where they would be the same bytes resent on every call. An edit to
`context_cards` or `cards_per_turn` during a run moves that half once. The stable half also
carries `rewound_in_earlier_runs`, the directions the hypothesis's earlier runs were rewound
for, one line each (Alignment, below).

A card that ran and did not keep is then compared by what it **held**: its signature, which
is, for each session of the research window, the instruments and sides it held and whether
each was still open at the session's end — and, for a hypothesis held under a day, in which
hours of the session it held them. Both of a run's own records of a position are read — what
it held at each period end, and the spans of the positions it opened and closed — because a
period end is a sample, and a hypothesis whose positions close before the session does is
flat at every sample by construction. Signed from the ends alone, such a hypothesis matched
every candidate against every other at 100 percent and never made an experiment again:
measured in a live workspace, 192 of one's 201 stored signatures held nothing on any of
their 834 sampled days. The two are marked apart rather than merged into "something was
held", so the reading is strictly finer than sampling the ends alone and never coarser: two
strategies that differed under the old reading differ under this one, and carrying a
position over the close is not the same book as closing it before. A hypothesis whose
`horizon` is under a day is read by the hour as well, because a lane that holds one name on
one side every session gives every candidate the same sessions: read by the day, two
strategies holding it from 10:00 to 11:00 and from 13:00 to 14:00, or trading one clip a day
and twenty spread through it, held the same book on every session, so a candidate that
changed only when it traded was a repeat whenever its number stayed inside the floor. Read
by the hour, a position held during a session marks it with each UTC hour it was open in,
and those are three books. The sessions stay what `redundant_pct` is a share of: counted in
hours, the hours a scalper was flat in would outvote the one it traded in. A book an earlier
kanso stored by the day carries no hours, so under the pins of a run begun before the
upgrade it matches a candidate read by the hour only on the sessions neither held a position
inside. Two strategies with the same signature on nearly every shared session made the same
bets, however differently they were written — a threshold moved, a helper renamed, a
condition spelt the other way. Whether they also earned the same number is the rest of that
sentence, and it is read rather than assumed: a signature is stored with the metric its card
earned, and a candidate is **redundant** when it matches a strategy judged under the run's
pins on at least `[research] redundant_pct` percent of their shared sessions *and* its own
metric is within that hypothesis's noise floor — `max(min_delta, k_se x se)` on the
candidate's own error — of what that strategy earned. Then it is a card of that status
carrying the metric it measured, the lane restored as any non-keep restores it, a
`redundant` event carrying the card it repeats and both numbers, the command that asked for
it refused, and the proposer shown that card by name on its next turn. The check reads every
book stored under the run's pins and parses each it compares, so what it costs a card grows with
the hypothesis's own history and has no bound: measured on a live workspace on 2026-09-18, 0.5 s
to 1.0 s a card over 23 MB to 46 MB of stored books, against a median card wall of 1.6 s, two
thirds of it spent parsing the books.

Both clauses, because "its result is already known" is a claim about the result, and the
result is in hand when the refusal is decided. Measured across the 3,092 candidates the
live workspace of 2026-09-18 had turned away, 106 had earned a number further from the
book they repeated than that hypothesis's own floor, so the refusal asserted what their
two numbers denied. Where the daily book does determine the number, nothing changes and
loop memory is untouched: a vol-target sizing hypothesis refused 1,151 candidates, 1,090
of them against one book scoring 0.4674, and their own scores sat a median 0.0039 and at
most 0.0931 from it against a floor of 0.2713 — not one of the 1,151 is admitted, and a
size that moves no result is still not an experiment. What the floor admits is the case
the other way round: an intraday hypothesis measured on a per-trade edge, whose 289
matches of one book scored -18.780 to 9.179 around that book's -4.5452, a median 9.096
against a floor of 10.116, with 74 of its 325 refusals beyond it. The same book read by
session, and not the same result.

A redundant card is a card because the backtest ran and a real number came back — the trial
it counts as, the corner it fills in on the coverage table and the record the next run reads
are all things the search actually did, and dropping them was measured deflating a
certificate by a search more than a hundred times narrower than the one that ran. The same
argument is owed to the 106, and it is paid in the only currency they lack: a card that
matched a measured book and moved the number is an ordinary discard, with nothing in `cards`
to say which book it matched, so it appends a `same_book` event carrying what the
`redundant` event carries. The next proposals are shown both kinds in one list, each saying
which it is — a proposer told to hold a measured book and move its number cannot apply that
rule from the refusals alone, and each admitted candidate stores its own book, so a
hypothesis whose spread is wide against its floor re-treads a book about
`ceil(spread / 2 x floor)` times before matching resumes. What it may never be is a keep:
the keep rule is asked first, so a candidate that beats the best is a keep whatever it resembles. The
baseline is exempt, since it is the last run's best and its signature is already stored; and
signatures are stored for every judged run, redundant ones included, so the third spelling
of an idea is refused against the second as well as the first.

The rule is in the proposer's instruction, with what a signature is and what to do with
the refusals it is shown, for the same reason the phase is: a refusal the proposer was
never told about is a wasted ladder. Measured in a live workspace before it was, 2,822
proposals were refused in a day by a rule whose words — signature, redundant, session,
`pct` — appeared nowhere in the 2,393 characters the proposer was given. Every fact the
proposer is sent is named in that instruction, and a test reads the fact keys out of the
driver's own source to keep it that way. Signatures live under the pins — the hypothesis
file, the snapshot, the criteria — and a run under new pins starts with none; the books
under pins no run can be given again stay in `state.db` until `kanso state prune` deletes
them. The number
beside the book lives under one thing more, because those pins fix the question and the
data and nothing about the arithmetic: `[research] capital`, `folds` and `return_period`,
the venue model `[research] broker` and `portfolio.yaml` resolve, and the host version an
attached construct is differenced against all move a number while every pin stands still.
So do three the workspace declares nowhere: what the sleeve sizes to, which for an attached
construct is its host's budget as the host's `hypothesis.yaml` is registered *now*; the bar
grains the run loads, which is that same file's resolution beside the sleeve's own; and the
warmup sessions a card is fed, which are resolved from the catalog for every card, so a
`kanso data load` that adds a session inside the lookback (`docs/workspace.md`, *`warmup`*)
moves them between two cards of one run.
So a stored number carries a digest of what it was measured under, and an anchor is a row
measured the way the asking card was. Edit one of those keys and the stored numbers stop
being anchors until the books are measured again — which is the same statement as the one
above, that a result already known is a claim about a result. Set the key back and the
anchors are there again: a book judged under a second reading is stored beside the first
and not over it, so nothing an operator can edit and undo costs the loop what it has
already measured.

**A program already run is not run again.** A card is a deterministic function of the bytes it
runs, the run's pins, the reading it is measured under and the code that runs it — the child
is hash-seeded and its random state is seeded from the snapshot — and that is why bytes
already carded under the pins are refused on the ladder. Bytes that differ from a strategy
already run only in what the compiler drops are that strategy's program, and they are not run
again either: before the backtest the card's file is read as its syntax tree with every bare
string statement dropped, docstrings among them, and no comment or layout reaching it
(`kanso.rerun.fingerprint`), and looked up among the cards replayed under the run's pins and
this card's reading by the **runner** that would replay it now — a digest of every file of the
installed kanso, every distribution installed beside it by name and version, the interpreter,
the machine, and the files of the workspace extensions a card imports. A criteria version is
not enough for that: it is the package version and a digest of the criteria library, which two
development builds of one version share, and measured on a live store 24 of 331 pairs of
cards of one program, scored under one criteria version and one reading, held runs that
differed. A lane runs half of every card itself — it reads the window, builds the request and
scores what comes back — with the code it loaded when it started, and it lives for a whole
run, so the digest is of what the process loaded and is given only while the disk still holds
it: after an upgrade, an editable install updated in place or an extension edited while it
runs, a process judges no card on a stored run and vouches for none it replays, until it is
started again. Nor does it while a dataset the snapshot pins carries another checksum than the
snapshot recorded, which a load superseding a pinned dataset over its own span leaves under
the same snapshot id. Every card replayed to a result records in
`measured_by` its program, the runner that replayed it, its reading and how many cards its
turn ran at once, unless the runner moved while it ran; the baseline is always replayed and
is recorded the same way. When a match is found the card is judged on that card's stored run,
scored again with this card's host-alone and benchmark runs — and a measurement that does not
come back to the stored blob byte for byte is no match, nor is a run whose backtest, as a card
alone, took longer than a card's budget or held more memory than this card may, since its
replay could have been killed — through every step a replayed card takes: its gates under its
own trial count and its own sha, the keep rule against the run's best and on its own lines,
its signature, and the redundancy check. So it is the card a replay would have made, field
for field but its cost: a trial, with the number a replay would have given it, so `n_trials`,
the spread a deflation gate reads and the coverage move exactly as they would have; most often
`redundant`, because the book it repeats is stored with its number, and a `keep` where it
beats the run's best. It records the wall of the lookup and no memory, appends a
`same_program` event naming the card whose run it was and the seconds that card's backtest
took, and, as the run's first card that acted, strikes the card budget from that backtest's
wall, as its replay would have.

The rule is built to fail one way. Two files with one fingerprint compile to the same
instructions on the same names and constants, and differ only in their docstrings, their
line numbers, their text and the name the runner gives their module, which is the digest of
their bytes. A strategy reads those through a dunder — `__doc__`, `__name__`, `__module__`,
`__file__`, `__code__`, a class's `__firstlineno__` — through a frame or a code object, which a
generator's, a coroutine's or a traceback's attributes reach, or through a module that reads
source text, such as `inspect` or `traceback`. So a file that names any of those, or any dunder
but the protocol methods a class defines — as a name, an attribute, a class pattern's keyword,
an import, a keyword argument or a word in a string it keeps — has no fingerprint and is
always replayed (`kanso.rerun.SELF_READING`, `kanso.rerun.PROTOCOL`); of the strategy files
stored in two live workspaces, the only dunder named in more than four was `__init__`. The
rule reads spellings, so a library function that reads a docstring or a module's name is a
route only once it is named, and those found are: the builtin `help`, numpy's `info`,
`source` and `lookfor`, and the engine's `fully_qualified_name` and `to_importable_config`.
What stays open is the `repr` of a class or a function, which carries the module's name, and
any such function under a name not yet found; nothing in the engine's fill path reads either. Every other kind of sameness is a miss and costs a
replay, as before: a renamed variable, two assignments swapped, a threshold no point crosses —
every program that is another program and holds the same book. Measured read-only on the two
live stores of 2026-11-29, the rule reaches 338 of soxmr's 15,856 cards (12.2 of 668.4 card
wall-hours, 1.8%) and 236 of scalp's 9,025 (6.7 of 265.4, 2.5%), and every one of those that ran
to a result had earned its earlier card's metric to the bit. Renaming function-local
variables as well would have added about a tenth of a percent of wall for a scope analysis
whose every slip is a false match. The other redundant cards are other programs, and nothing
short of their replay says so: matched on the first quarter of the window alone, books flag 34
of 84 soxmr keeps and 10 of 66 scalp keeps as repeats. A forecaster's program is its bytes,
not its fingerprint: its card's seed is struck from the snapshot and the digest of its bytes
(`kanso.forecast.runner.seed_of`) and handed to it as `history.seed`, so two forecasters that
differ in a comment draw different numbers, and only the same bytes are judged on a stored run.

The search driven by a model has a **phase**, and the phase is a rule rather than a mood.
Misses since the last keep set it: for the first `[research] local_cards` the proposer is
asked for local changes — a parameter, a threshold, a window — and for the next
`structural_cards` a change that moves no structure is refused on the ladder like a
repeat, where structure is the syntax tree of `strategy.py` with every constant blanked.
Then local again, round until a keep or a stall. The rule is in the proposer's instruction
and the phase is a fact of every call, because a refusal the proposer was never told about
is a wasted ladder. Both lengths, like `stall_k` and `redundant_pct`, are framework search
rules: they bound the search and choose nothing within it. A miss is one turn. With
`[research] cards_per_turn` above one — the default is one, and eight is the most — a turn
asks for that many diffs in one call and runs the ones that apply, together, from one read
of the window. Each card is a trial, so `n_trials` and the margin `edge_per_trade` holds
the turn to both grow by every card of it, and `align_every` still counts cards; a turn that
kept is judged once, on its kept slot. The stall
and the phase count the turn: no keep in it is one miss. Every card is judged against the
best the turn started from, and the keep is the highest metric that clears that floor; a
tie keeps the earlier slot. Every other card that cleared it is a `runner_up`: it beat the
best it was judged by and lost only to a sibling it was never compared with, so it is shown
to the proposer — in its recent cards and as its tag's best status — as that, never as a
discard, which says the change did not beat the best; on 0.18.0 and 0.19.0 it was written
`discard`. It is a trial like any card, never the best, and a turn with a keep in it is no
miss. Two slots that produce the same bytes are one card. A crash is
repaired on the next turn alone, as one diff, and the turn after that is a batch again
unless the repair crashed too. One model call is one spend entry, sent with
`cards_per_turn` times the `propose` route's output cap, since the cap is what one diff may
spend (`docs/workspace.md`, `models.yaml`). The window is read once
and written to the children in lockstep — the next chunk is read once every child still
running has been written the last — and the lane drops a chunk once every child has taken
it, so it holds the newest chunk and none before, as it does for one card; on 0.18.0 and
0.19.0 it kept every chunk for the turn, about 44 GB of a twenty-name, sixty-session tick
window. The
lane's memory is divided by `cards_per_turn`, never below three times what the run's
baseline needed: a width whose part of the share falls under that is refused before the
turn is proposed, naming the widest turn the share funds and the `[env] mem_per_lane_gb`
the width needs. Each child runs on `cards_per_turn` times the run's card budget, because
the children share the lane's cores. On 0.18.0 and 0.19.0 every child had one card's budget,
so on a host whose lanes already fill its cores each child of a turn of eight had about an
eighth of the core its baseline had and would run about eight times its baseline's wall
against a budget of three: every one of them killed. A child killed for its share or its clock is a crash of
that slot alone. The width multiplies the budget whatever the host's load: on a host with idle
cores a child of a turn of eight runs about as fast as one card alone and is still allowed eight
times the budget, so a child that never finishes is killed only after up to twenty-four times
the wall the budget was struck from, where a card alone is killed after three. A budget struck
from a card that ran in a turn already carries that turn's sharing of the cores, and the width
multiplies it again.

A crash is the one card whose idea was never judged, so the turn after it is a **repair**.
The proposer is given the traceback and the change that produced it, as a diff over the
file it now holds — the lane was restored the moment the card crashed — and asked for the
same idea with the fault fixed rather than for a new experiment. Two repairs, then the
idea is dropped and the next turn asks for something else. Measured in a live workspace
before this existed: five consecutive crashes on one hypothesis were five state-handling
slips on ideas out of that hypothesis's own declared families, each costing a whole
proposal and returning nothing, and not one of the five was ever judged. A card the
runner killed for its memory or its clock measured nothing either, and is a crash, but no
fault in its code killed it: it carries a failed `resources` verdict naming the limit, what
the card reached and how many cards its turn ran at once, the proposer is shown that and
no traceback, and no repair is owed for it — a repair is the same idea with the fault
fixed, and a kill names none. It ends a streak of crashes as any other card does.

A stall is where the memory is read one more time. `[research] reseed_after_stalls`
consecutive stalls on the same best — counted since the last reseed — say the best is a
ridge the climb cannot leave, so the scheduler **re-seeds**: the next run starts from the
highest-scoring other keep under the stalled run's pins that is still aligned — a keep a
drift check marked is not ground to start from — else from that run's own base,
and from the best as before when there is neither. The pins are all four the stalled run
carries: `hypothesis.yaml`, `program.md`, the snapshot and the criteria. The books, and the
recent cards and coverage a proposer is shown, are selected by three — its earlier cards by
the file, with the snapshot or the criteria moved — because a number does not depend on
`program.md`; where a run starts does, since a keep is a file written to one program's
rules. Measured in a live workspace on 2026-10-12: a hypothesis kept under a temporary
program and then under its own restored one, and a reseed selecting by three started the
next run from a keep the restored program forbids. The decision is a `reseed` event and
rides on the `queued` passage, which `put_back` and `recover` keep; a decision written only
at the stall did not survive a live workspace. The best is not cleared. A run's best and
the hypothesis's are two records: a keep always moves the run's, and moves the
hypothesis's only when it beats it or when the hypothesis's best is that run's own — so a
re-seeded run climbs its own ancestry and replaces the best only by bettering it, and a
drift rewind in one run leaves what another run earned standing.

A re-seed moves the climb to another foot of the same hill; **exploring** asks for another
hill. `kanso hyp explore ID` — or a daemon lane, once `[research] explore_after_stalls`
stalls on one best have passed since the last exploration (5 in the template; 0 is never) —
calls the `explore` task class with what the hypothesis's research learned: its pinned
`hypothesis.yaml` and `program.md`, its best `strategy.py`, the coverage of its cards by
tag, its keeps and their scores, its stalls, each certificate's verdict with the ids of
the gates that failed and nothing they measured, and the mechanisms the candidate may state.
The answer is one new hypothesis, whole,
judged on the ladder: an id nothing holds, a file that parses with that id and no
classification, naming the parent in `derived_from` so the parent's cards are the
candidate's trials too — and its declared grid, so the candidate states no `prior_trials` of
its own — a strategy the static alignment checks accept against it and whose
bytes the workspace has never stored, and windows that neither research past the end of the
parent's research window nor certify before the start of its certification window. Nor may
the candidate certify inside its own embargo counted from the last day the *parent*
researched — the latest research end of any pin the parent's runs held — rather than from
the end of the research window the candidate declares: the idea was chosen by scores
measured on the parent's research, so that is the last day it saw, and one certified sooner
would be certified on data within the embargo of the data that chose it. A candidate also
*states* its parent's `mechanism` — the one the parent's newest pin declares — or one
`[research] explore_mechanisms` lists (`[]` in the template, so the parent's own only): the
key adds mechanisms a draft may move to and never removes the parent's, and any other is a
complaint on the ladder like the rest. An explored draft tests another idea inside the
mechanism its parent's research measured, not another mechanism. The rule reads the field the
draft declares, and nothing reads its code for a mechanism, so a draft that declares the
parent's and implements another passes it: its thesis is still yours to read, and once it is
researched its own alignment check judges it against that thesis.

An answer that passes every one of those checks is **measured once, as its parent's card**,
before anything is written: its `strategy.py` runs as one more card of the parent's newest
run, under that run's pinned `hypothesis.yaml` — its universe, resolution, construct,
objective and costs — its snapshot and host version, over the parent's research window and no
other, which the runner refuses in code as it does for every card, in a child with no path to
the catalog, under the run's card budget and memory cap. It is scored by the installed kanso,
as a card of a run resumed across an upgrade is, and compared with the books the parent
stored under those pins and the probe's reading: where there are none — a `kanso.toml` edit
that moved what a number is measured under, or an upgrade since that run whose superseded
books `kanso state prune` has deleted — the seed says `0` books rather than read an empty
comparison as a pass. Because it runs under
the parent's file, the seed is held to what that file loads, statically and before it runs:
it passes the integrity scan every card of the parent passes, and the candidate's file keeps
or narrows the parent's `universe` and `data_requirements` and keeps its `resolution` and
`bar_resolution` — each departure one complaint naming the field, so a draft that needs
another name, bar size or data type is yours to write with `kanso hyp new`. With those held,
the candidate's own alignment check implies the parent's, so a seed line is refused once; only
where the candidate's file does not parse are the seed's lines read against the parent's. A
seed that holds a book the parent already stored on `redundant_pct` of their shared sessions
*and* scores within the parent's noise floor of it is that card again, and is a wrong answer
naming it ("it repeats the parent's card …"), the redundancy rule's two clauses; a seed that
places no order holds the empty book every flat card holds, at a flat run's zero, so it is
refused wherever the parent stored one, with a complaint of its own, and written with `0`
trades where it did not. A book matched whose number moved further than the floor is a
measurement and is admitted, the match on record. A seed that raised, was killed for its clock
or its memory, or whose order the parent's sizing refused is a wrong answer too — a draft
whose seed cannot run as its parent's card would be a baseline that refuses its own run —
while a fault the workspace owns fails the attempt with its remedy and asks no model again: a
crash carrying kanso's remedy, a window the catalog can no longer give, pins that can no
longer be set up (checked before any model is asked), a host or hold that does not run. A
`research stop` or a drain during an exploration is neither: it is your word, so it leaves no
event, the spell is not spent, and no model is asked again once the lane has been told. The
probe is not a card: it writes no card, no signature and no trial, and moves no best, no stall
and no `n_trials`; it runs in `runs/<lane>/.explore-<parent>/`, which it removes, never in the
parent's lane directory. Since no probe is a trial, choosing among sibling drafts on their
seeds' scores is a selection no count prices, and a seed is compared with its parent's stored
books alone, never with a sibling's seed. Each answer that passes the static checks costs one
probe, held to the parent run's card budget — at most two an exploration on the top tier's
ladder, where `explore` is routed, three where a workspace routes it lower — and an objective
that reads a host-alone or hold run computes it once for all of them.

It is written as a draft to `hypotheses/<id>/`, a directory that did not exist, with what its
seed scored, and registered by nothing: an `explored` escalation, whose summary leads with that
score, offers `hyp validate` and `hyp add`, and whether it gets a lane is yours. Until
`kanso hyp add` registers it, a draft is not among the hypotheses `kanso status` lists: it shows
only as its `explored` inbox entry, which `kanso status` reports among the unread escalations
until it is read. Nothing on the ladder compares the draft's `sizing`, `warmup`,
`benchmark`, `book`, `costs`, `depth` or `period_target` with the parent's (a dated spread's
rows aside, which are put back): a draft that drops or changes one is written like any other,
though its seed was measured under the parent's file and the score the escalation leads with
is under the parent's rules, so the difference is yours to find before `kanso hyp add`. A lane
that explores claims no other hypothesis while it does: `explore` is routed to the top tier,
whose ladder is two attempts, each waiting up to 420 s for the model's answer, beside the
probe each passing answer costs. A summary is
capped at a line, so the rationale after the score is cut there, and `kanso inbox` prints the
whole rationale beneath the entry, off the `explored` event that names it. The `explored`
event and `kanso hyp explore --json` carry the score whole as `seed` — the metric, its error,
the trades, the objective, the window, the snapshot and run, the measurement's sha, how many
books it was compared with, a book it matched without repeating, `parent_best`, the parent's
best measured under the same pins and reading or `null` where it was not, and
`inherited_trials`, the draws every number the draft's search is priced by starts from: the
cards of the families its `derived_from` names that ran and acted, plus the settings their
`prior_trials` grids declared — not `n_trials`, which counts crashes and cards that placed no
order and no grid — so a draft's first card that trades is priced at one more. Every
attempt, by hand or by a lane, leaves an event under the parent — `explored`
when it wrote a candidate, `explored_failed` with the error and its remedy when it did not —
and the stalls a lane counts are the ones since the newest of them, so a provider that is
down costs one call per spell. A hypothesis not registered or never researched is refused
before any attempt and leaves neither. A lane's exploration that fails is never a failure
of the lane. Nor does a status show either event: `kanso research status` and `kanso status`
show neither how many stalls on its best a hypothesis has had since its last exploration nor
its newest `explored_failed`, and a failure writes no inbox entry. So a lane whose top tier
answers an error fails one exploration every `explore_after_stalls` stalls on one best without
any command saying so. The number a lane
reads is the workspace's own `kanso.toml`, which `init` never rewrites: a workspace initialised
on 0.8.0 to 0.13.x states `explore_after_stalls = 0` and keeps never until you set it, and one
initialised before 0.8.0, whose file has no key, explores at the default.

Neither a re-seed nor an exploration frees a lane: the parent stays in the queue, and a
hypothesis whose every run stalls on the same best takes its turn as often as one still
climbing. `[research] park_after_stalls` (0 in the template; 0 is never) **parks** it: the
stall that makes that many in a row on one best — no best among them — returns it to the queue
at −3, behind 0, −1 and −2, every band kanso itself returns a hypothesis to. The spell is
counted newest first over its `stalled` events since its best was last cleared or a re-pin last
moved its scope or added a card gate, this stall included, and only a stall on another best, a
`best_cleared`, a re-pin that moved the scope or added a card gate — with a best or none, which
its `repinned` event records as `rescoped: true` — or a stall whose run began before either
breaks it —
a reseed or an exploration between two stalls does not, since neither moved the best, and a
stall spared on research data or certified counts like any other. The stall records `parked`
and `stalls_on_best` on its `stalled` event. A park ends nothing — the status, the best, the
run and the row are as they were, and only the operator retires a hypothesis — and it only
reorders: a lane serves a parked row as soon as nothing ranked above it waits, so with every
hypothesis in the queue saturated, lanes keep serving them at −3. It is lifted at the next
return to the queue by a keep that moves the best it parked on; by a re-pin that moved the scope
or added a card gate, with a best or none — clearing a best with `best_cleared`, and recording
`rescoped` on its `repinned` event either way, since with no best there is no `best_cleared` to
say the scope moved; by `research begin --from-workspace` on a best, which clears it with
`best_cleared` (with no best it writes nothing, and the spell runs on) — even when the next
baseline keeps the same bytes again, since the stalls behind either were measured under the
scope it replaced; and by the next stall once the key is 0 or above its spell, which records
`parked: false`. A re-pin is not refused while a stall is decided — the lane's run has ended
before the stall certifies, and before it reads anything, while the lane removes the run's
directory and records its end — so a stall is anchored to its run: one whose run began before a
`best_cleared` or a re-pin that moved its scope or added a card gate — best or no best — or whose
best moved while it was decided records `stalls_on_best: 0` and `parked: false`: it was measured
under what the re-pin replaced, so it stands in no spell, and the next stall's starts after it.
A run's beginning is its `run_begun`, written once its baseline has run, and a re-pin that lands
while the baseline runs, before the run exists, leaves that run unbegun (Hypothesis, above),
so no run begins after a re-pin on the bytes it replaced.
It reads its best again, counts its spell, records itself and returns the hypothesis to the
queue in one write transaction, so no clearing lands between the check and the record, nor
between the record and the return: where it goes back at all, it goes back at −3 exactly when
its `stalled` event records `parked: true`, and a re-pin that waited on the lock lands after the
row is placed. `kanso research queue add ID --priority P`
raises a parked row until its next return, and `kanso status --json` → `hypotheses[].parked`
says whether the park holds at the next return. A lifted park moves no row: one already waiting
at −3 when a re-pin lifts it keeps that place until a lane serves it or `queue add --priority`
raises it. The band is not written once, at the stall, because a band written there would not
survive a live workspace: a lane that fails mid-run puts its hypothesis back at −1, a baseline that
would not run at −2, and a live workspace recorded 373 `lane_failed` events against 8 `stalled`,
so a band written at the stall would be lifted by the next provider
hiccup. It is derived
instead inside `requeue`, which every return goes through — a stall, a lane's failure, a
baseline's, a claim recovered from a dead lane — from the newest `stalled` event: parked, on
the best the hypothesis still holds, with neither a `best_cleared` nor a `repinned` recording
`rescoped` since; it reads the park and places the row in one write transaction, so a re-pin
lands before the read or after the row, never between. A park lowers a return and never raises
one: a claim recovered from a row an operator queued below −3 goes back where it stood. A stall
whose certification is refused before its event is written (a pinned plan this version cannot
run) writes none, so it neither advances the spell nor lifts a park. The re-seed's and the
exploration's counts of stalls on one best stop only at a stall on another best and at the last
re-seed or exploration — never at a `best_cleared`, a re-pin that moved the scope or added a
card gate, or a stall that recorded `stalls_on_best: 0` — so where the baseline after a
clearing keeps the same bytes again, either can come due a stall or more early, on stalls
measured under the scope the clearing replaced.

`n_trials` counts every card of every run of the hypothesis, baselines and crashes included
— and of every hypothesis it derives from (`derived_from` in `hypothesis.yaml`), since the
cards that chose a draft are part of the search that found its result: an `explore` draft
names its parent, and a sibling an operator writes after a searched hypothesis names it.
It is recorded on each card and on every certificate, because it is the size of the search
that found the result, and no card may be dropped from a number that is part of a filename.

The deflation gates price the result by that search, from a narrower set: a **candidate**
is a card that ran to a result and acted — traded, or answered a forecast's scored origins — of
the hypothesis or of any it derives from, and a **trial** is a candidate scored under the
objective being deflated — the one the hypothesis file each card's run pinned names. A crash
produced no metric to compare and a card that placed no order and answered no forecast did not
act on the hypothesis, so neither is a candidate the selection could have kept. A deflation prices the result as the best of as many draws as there are
candidates, under every objective, and reads what a draw with no edge does from the trials
alone — resampled from the series the store kept of them where it kept any, and otherwise from
their spread (*The certificate*, below): a series or a spread taken across a per-trade edge
and a contribution is of neither, but how many draws the selection was taken over has no
units, and a strategy carried across a re-pin to another objective was chosen by the cards
before it. Nothing else about the pins narrows
either set — a re-pin under the same objective, a newer snapshot or a kanso upgrade is the
same search going on. A redundant card is a trial — it ran, it traded, and the keep rule
was asked before the signature, so it would have been kept had it beaten the best. That
another candidate held the same book makes it a correlated trial rather than no trial, and
how much less than one a correlated trial is worth is open on the same terms as the
hill-climbing path it sits on: every proposal starts from the current best, so a run's cards
are a path and not a sample (*Certification, the plan and the certificate*, below, where the
expected maximum judges). The gate reports the candidates as
`trials`, at or below the certificate's `n_trials` until a grid is declared, and the trials
its spread was read from as `scored_trials`.

A seed chosen as the best of a grid run outside kanso was chosen from draws no card made, and
`prior_trials` in `hypothesis.yaml` states how many, with the evidence (`docs/workspace.md`,
`hypotheses/<id>/`). Every count by which kanso prices a search adds the settings the
hypothesis's family declares — summed over the hypotheses `n_trials` counts, a grid two of
them state counted once — to the cards it counts: the trials `edge_per_trade` holds a card's
margin to, the draws a deflation prices the selection over, the count of two
from which a plan must carry its search correction, and the refusal of a search with no
spread to read. It is a count with no units, so it widens the draws and never what a draw
with no edge does: a deflation reads that from the trials alone — a declared setting is a
draw no card kept, priced like the rest the store holds no series of — and is still refused
until two of them exist. `n_trials` stays kanso's cards, since a card and a certificate are stamped with it
and the certificate's filename carries it; each gate's evidence carries `trials`, the whole
count, and `prior_trials`, the declared part of it, and a plan records `inputs.n_trials` and
`inputs.prior_trials` apart.

## What a card must satisfy

Card-stage gates, and they are the only judgement that reaches a strategy while it is being
researched: everything else in the toolbox runs at certification or later, when the search is
already over. There are fourteen.

| gate | what it refuses |
|---|---|
| `strategy_integrity` | a file that reads what the embargo hides, imports outside the allow-list, calls the harness's own sends, reaches a method the base overrides past it, reaches the message bus, applies an event to an order by hand, or names what runs a string as code; or one whose top-level class reaching a harness base binds in its body a name that base owns, or `bar_resolution` in a `Config`'s — a `Config` that gives `bar_resolution` a default of its own any other way is refused where the runner builds the class |
| `min_trades` | a metric earned on too few trades, or with a fold that closed no trade: where the metric was earned is `positive_folds`'s question |
| `max_drawdown` | a run that fell further than the hypothesis permits, read at the period ends |
| `intraday_drawdown` | a run that fell further than the hypothesis permits between the period ends: the same limit read on the path through every fill — cash after each fill, every open position at the price it last traded at, or at the runner's mark at the last period end when it has not traded since — re-anchored at each period end to the equity the runner struck there, so a book flat at its ends is judged on the fall it took inside them. The path holds what the runner holds: each split the venue applied to a held position is replayed where the runner booked it, the instant the venue applied it, after the fills of its name the venue matched before it there — an order landing behind the instant's first point, or a resting order an earlier point of it filled, is struck in the old shares — the quantity it changed, the last price divided by the ratio of the split it names, the cash it paid in lieu — and at each end every position is replaced by what the runner held there, at the runner's mark, under zero where that was, so a split's lost shares are never marked and a move to an end's mark is not counted again at the next fill. A run stored before runs kept their splits (`adjustments`) has none to replay, and its path holds a split's lost shares until the next end; one stored before holdings said their mark was under zero reads a position held there at the same price above zero, and the next fill of its name moves the path by twice that price on every unit held. Carries no parameter; its evidence carries the period-end reading beside it and the instant of the trough |
| `maintenance_margin` | a book whose equity over its gross, with each period-end holding valued at that period's adverse extreme — a long at its lowest low, a short at its highest high, read in the shares held at the end, so a low printed before a split inside the period is divided by its ratio — fell below the `book.maintenance_pct` the hypothesis declares. Carries no parameter; skipped without a floor, and on a run that held nothing at any period end |
| `position_size` | a position worth more, **or less**, than the hypothesis says it should be |
| `max_hold` | a position held longer than the hypothesis allows: `days` in calendar days, `trading_days` in the sessions it was held across — the period ends of a daily return period, one per UTC day that holds a point, so a weekend or a holiday inside a hold adds nothing where nothing is stamped on it; no calendar is read, so a US equity's Friday post-market below a bar of a day, stamped past 00:00 UTC, makes Saturday one, and the evening before a weekday holiday the holiday. A closed position is timed from its entry fill to its exit fill, one still open when the window closes to that close; an attached construct on what it added to its host at period ends, a stretch of ends holding one sign read in calendar days as one period more than the whole periods between its first end and its last, and in trading days as the ends it spans — no exact hold, since only the ends are seen: an unbroken hold across a stretch ran longer than the span of its ends and shorter than the span to the ends either side, and a leg closed and reopened between two ends is read as one hold across both |
| `trading_hours` | a fill outside a stated daily session, or a position not opened and closed inside one session — held overnight, or still open when the window closes: `session` is clock times on one day, `tz` the zone the clock is kept in, so daylight saving moves the session with the market. The evidence names the earliest and the latest fill outside it and the earliest and the latest position held outside it, each on the zone's clock |
| `leg_edge` | a card whose named leg did not earn its place: in a fold that closed one of that leg's spells, the annualised Sharpe of their returns — `pnl_net / notional`, net of the leg's own fill costs — below `min_sharpe`. A spell belongs to the fold that closed it; one still open at the window's close counts nowhere; a fold whose spells cannot vary — one spell, or spells that returned the same, or the same but for the last bits of the arithmetic — scores zero; a leg that never closed one is skipped, not failed, and every skip says so in its evidence |
| `positive_folds` | a card whose objective was positive in fewer of its `[research] folds` than `min_positive_folds`: the arithmetic and the evidence of `walk_forward_consistency`, which certification judges on the research window, taken of the card's own run — against its host's run for an attached construct and its hold's where it is measured against one — so an edge one fold earned and the others did not is a discard and never a keep, at no engine run beyond the card's. Never carried unasked: the classifier may name it among the constraints, or you state it in `required_constraints`, with its count set from one to the fold count — every fold positive is the count equal to `[research] folds`, a value you state and never a default. `[research] folds` lowered beneath a registered count is refused wherever a run or a card is set up under it (exit 3), naming the count, since no card could meet it: set the folds back, or change the count and re-pin |
| `edge_per_trade` | a card whose trades do not pay on average: its mean net edge per closed trade, in basis points of the position opened, less a margin of that mean's errors, at or below `min_bps`. The margin starts as a number of normal errors, `normal_margin`: the larger of `k_se` and the expected maximum of `trials` standard normals — 0 at 1 trial, 0.52 at 2, 2.28 at 50, 3.05 at 500 — where `trials` is the card, every card of the hypothesis before it that ran to a result and traded, under any objective, and the `prior_trials` its family declares tried outside kanso (*Card* above), so a hypothesis's first card is held to 0 only where no grid is declared. It is then struck on the error's own degrees of freedom: over `p` periods that closed a trade the edge over its error is a Student's t of `p − 1` degrees of freedom and the error reads low by `√((p − 1)/p)`, so `margin` is that t's quantile at the normal's chance of clearing `normal_margin`, times `√(p/(p − 1))` — at `k_se` 1, 2.60 errors over two periods, 1.15 over eight, 1.02 over sixty; as the fiftieth card, 39 over two, 3.1 over eight, 2.36 over sixty. The evidence carries `trials`, `prior_trials` — the declared part of it — `expected_maximum`, `normal_margin` and `margin`. The edge and its error are the per-trade objective's arithmetic over the whole window as one fold — the error read period by period, so a session's clips that move together count as one session's worth — and they are the `net_bps_per_trade` and `net_bps_per_trade_se` the card's digest records. The periods are the run's `[research] return_period`, not its sessions: under a period shorter than a day, one session's clips spread over its hours are read as that many periods, clearing the two-period floor with the margin's degrees of freedom counting hours, so a session's clips count as one session's worth at `return_period = "1d"` alone. A card that closed no trade has no edge and fails, and so does one whose trades all closed in one period — one trade, or one session's clips — at any `k_se`: its error would read zero whatever its trades did, so it has none, and its evidence says how many periods held a trade (`periods_with_trades`) |
| `forecast_calibration` | a forecast whose answers do not report the functional its block declares: at each horizon the mean of its identification function — `y − f` for a mean on real support, `y/f − 1` on positive, `1{y < f} − τ` for a τ-quantile, `y − p` for a probability — over a Newey–West error read at the worst long-run factor over the ladder of lags the card's skill is read at, Holm's step-down across the horizons at `min_p`, and a horizon failing only where it is rejected *and* its relative gap exceeds `max_gap`; a horizon whose rarer outcome, hit or miss, is under fifteen is skipped, and a card whose every horizon skipped fails. A forecast only; required, both thresholds set, of every hypothesis scored on `skill_pinball`, `skill_brier` or `skill_log`, and for a mean never carried unasked: the classifier may name it among the constraints, or you state it in `required_constraints`. At the ladder it failed calibrated forecasters at most 5.75% of windows at a `min_p` of 0.05 where their errors persist at 0.9, where lag ten alone failed up to 11.25%, and at most 2.5% at a `min_p` of 0.01, more often than that level says; no other `min_p` is measured. It passed a five per cent quantile miscalibrated by a relative 0.2 half the time at a `max_gap` of 0.1, so it has little power against a quantile's miscalibration (`kanso.criteria.calibration`). The evidence carries each horizon's reading, its reliability bins and its Mincer–Zarnowitz line, which are reported and never judged |
| `horizon_floor` | a forecast that trails its naive at some horizon though its average over the horizons leads: each horizon's skill `S_h`, less `k_se` of its own errors — read off that horizon's influence at the same ladder of lags — under `min_skill`. A forecast only, and never required: the classifier may name it among the constraints, or you state it in `required_constraints` |
| `sizing` | an order the harness refused at the boundary — one a `sizing` rule forbids, or an entry built by hand that the book cannot fund: the rule, the instrument, the instant and the book held. Recorded by the runner, chosen by no one |

**A session is a clock in a zone, read date by date.** `trading_hours {session: "09:30-16:00",
tz: America/New_York}` is 14:30 to 21:00 UTC on a January date and 13:30 to 20:00 on a July
one, because each local date's session runs from the first instant that zone's clock reads the
opening time or later to the first it reads the closing time or later. It is half-open, so a
fill at 16:00:00 is outside it, and a reading a clock change repeats is taken at its first
occurrence and one a change skips at the change itself. A position is every stretch an
instrument's net quantity is away from zero, a reversal in one fill included, and one still
open when the window closes is held to that close; it must open and close inside one session.
So a strategy flat by its last fill of the day passes, and one that buys at 15:59 and sells at
09:31 the next morning fails with both of its fills inside. The run is judged whole, an
attached construct's with its host's fills, because a venue that takes no order outside the
session refuses either. The session is the same on every date: the gate reads none of the
early closes `kanso.data.closures` holds, so on a day the market closed at 13:00 a fill at
14:00 is judged against the stated close. It is the gate to require when the strategy's own
clock is two constants in `strategy.py` that the loop may edit, and when the data runs past
the session — quotes from 04:00 to 20:00 in New York, a venue printing round the clock — so a
card could close against an extended-hours quote that no market order would have been filled at.

`edge_per_trade` is the one that judges a trade rather than the book. An objective struck on
the book rewards trading less once every trade loses: a contribution moves towards zero as
losing trades are dropped, so a card that cuts its clips by three quarters at a slightly worse
loss per clip scores better and is kept — measured on an operator's scalping lane, from −133
to −37 bp a day. A failing card gate means no keep, so with `edge_per_trade` on a lane only a
card whose trades make money on average, by `min_bps` and a margin of errors beyond zero, over
at least two return periods, can become its best: on a daily period, trading less only goes as
far as trading on two sessions, never as far as one trade that happened to pay — and two
sessions' error has one degree of freedom, so the margin there is wide: at `k_se` 1 the mean
must clear 2.6 of its stated errors, and as the fiftieth card 39. The margin is a chance, struck
on the periods the card traded in. A card whose trades earn nothing clears `k_se` 1 by chance
one time in six, on two sessions as on two hundred — measured on such cards trading once a
session on 2 to 30 sessions of 252, 0.15 to 0.16 of them passed, where a margin read as normal
errors passed 0.31 on two sessions and 0.18 on ten; where sessions hold unequal numbers of
heavy-tailed clips it was up to 0.18. So a lane that draws
hundreds of cards would pass such a card every sixth one at a fixed margin; holding each card
to the expected maximum of the cards drawn so far, when that is the larger, makes the count
that pass grow with the logarithm of the search instead of its length — over 500 cards at
`k_se` 1, about 3.3 rather than 79, most of them among the first fifty, while the search is
narrow and `k_se` is the bar. That count is a sum of each card's chance, so it holds however
alike the cards are. It bounds how many pass, not whether one does: were the 500 independent,
the chance that at least one passed would be 0.97 at `k_se` 1, 0.90 at 2 and 0.49 at 3,
computed from the normal tail, and alike cards lower it. A pass is not a keep: the card must
still beat the best on the objective. A real edge pays for
that bar: simulated on forty clips a session that share a session's luck, as the thousandth
card, an edge of +1.5 bp a clip passed 0.44 of the time over 60 sessions and 0.88 over 122,
and +1.0 bp 0.10 and 0.38. On a hypothesis scored on a contribution it is not a choice: the
toolbox declares it `required_for` both contributions, so `kanso classify` sends back an
answer that leaves it out and `kanso hyp validate` refuses a file that does (exit 3), and it
is carried with `min_bps` and `k_se` both set — by the classifier, inside its ranges, or by
you under `required_constraints`. Anywhere else it is chosen like any other card gate. Its
two parameters mean nothing apart, so naming it with one of them is refused wherever it is
named, on a draft too; one used to skip, which passes, and a pin registered with half the
rule before that refusal now fails every card it judges, saying which threshold it was not
given. The values stay the agents', and the search moves only the floor under `k_se`.

`position_size` is the only one that carries a floor on size: `min_trades` floors the trade
count, `maintenance_margin` the book's margin and `leg_edge` a leg's Sharpe, none of them a
position's size. `risk_limits` are three ceilings — a position may not exceed
`max_position_pct`, the book may not exceed `max_leverage` — so a strategy holding a tenth of
what its operator asked for satisfies all of them, and nothing in the package could say
otherwise. `position_size` is measured on `run.held`: what each instrument was worth at each
period end, marked at that period's price. Neither notional a run already carried says that.
A fill's is traded value struck at one price, so a strategy that tops up in three orders looks
like three small positions; a trade's is `peak_qty x avg_open`, an opening cost basis, which
is biased upward by the strategy that rebalances toward a target as the price falls and blind
to the drift of one entered once and left alone. A gate built on either would refuse the
compliant strategy and pass the drifting one. Every notional a run records or sizes — a
fill's, a trade's, a holding's, the room a sleeve sizes an entry to, the budget a `full_book`
rule fills and the book a stage reports — is `qty x price x multiplier`, the instrument's
contract multiplier being one for a share and the contract size for a future or an option.
Each recorded fill and trade carries the multiplier it was struck with, so a cost model
re-applied to the record charges the notional the runner charged. A record written before the
multiplier was kept reads as one, a share's; a run struck on a multiplied instrument before then
is re-run before a cost model is re-applied to it. The volume a certification holds a day's
fills to is the same product. A bar's volume counts the instrument's own unit — shares for a
share, contracts for a perpetual or a future — so `capacity_vs_adv` reads each day's volume as
`volume x close x multiplier` of the resolved definition the window was run with, and the
busiest day's fill notional is held to a share of an average struck in the same unit: contracts
against contracts, never contracts against the coins inside them. Under the print rules,
where the window carries no bars and the trade series is the tape the venue fills from, a
name's day's volume is summed from its prints instead, each at its own price, so a tick
hypothesis is judged rather than skipped; under `touch` and `through` a trade series may be
a few prints a session loaded as a signal, and read as volume those would refuse every fill
against a thousandth of the market, so there the gate reads bars alone and skips a name
without them. Where a name carries bars beside its prints, the bars are read and the prints
are not, since a day's bars already hold its prints' volume.

**A perpetual is a linear contract settled in the account's currency.** A crypto perpetual
swap (`instrument_class: swap`, `docs/workspace.md`) is to kanso a contract whose notional is
`qty x px x multiplier` in its quote currency — the same product every other notional above
is — so it is built linear and an inverse one is refused. It settles and is booked in the
account currency of its venue — its `settlement_currency` and its quote currency must both be
that code, which `hyp validate` checks — and it is charged exactly what any other fill is:
the venue model's costs, once, by the runner, with its own maker and taker rates held at
zero.

**A perpetual's funding is booked once, by the runner, beside every other cost.** A
hypothesis holding a perpetual must require the `funding` type, and at each settlement the
extraction takes `qty x mark x multiplier x rate` out of cash: the realised rate of the
period that settled, on the signed quantity held at the settlement instant, marked at the
instrument's last print at or before that instant — of several prints at the instant, the
greatest, exactly as a period's mark is chosen. A long pays a positive rate and a short
receives it; a negative rate reverses both. What is held is every fill stamped before the
instant and no fill stamped at it. That is deliberately not the `<=` rule that books a
period's fills up to and including its end: the rate is public at the settlement — the
sleeve is handed it there — and the engine stamps the fill of an order sent in answer at
that same instant, so under `<=` a position opened because the rate was known would collect
it and one closed because of it would escape it. Which point of an instant an order answered
is recorded nowhere both code paths can read — a stage node stamps its orders by its live
clock, not by the data — so the line is drawn at the instant: a position opened by a fill at
08:00 pays nothing at 08:00, whether its order was sent in answer to the settlement or
rested from 07:00, and one closed by a fill at 08:00 still pays it. What a settlement sees
was decided before its rate was public. The payment is inside the return and the equity of
the period that holds the instant, and the run records each one in `funding` — the instant,
the instrument, the quantity held, the rate and what was paid, negative when it was
received; a settlement at which nothing was held pays and records nothing, and one in the
warmup prefix is never booked. A closed trade carries what it paid over its life in
`funding`: every settlement of its instrument after its opening fill, up to and including
its close. Its `pnl_net` is net of that and its `cost` is not, so a Sharpe, an edge and a
net edge all read one post-funding number, while `cost_stress` and `cost_scenario`, which
re-price the recorded fills, leave funding exactly as it was booked. The sleeve's `balance`
books the same amount when the settlement point is delivered, before `on_data` is handed it,
so a balance read there is the equity the runner strikes at that instant, on the same
holdings: an order placed in answer to the settlement changes nothing it settled, in the
balance as in the card. One thing the runner uses at the instant arrives only after the
point — a print of the instant that follows it, which moves the mark — and the first point
of a later instant settles the difference into the balance before anything else is done with
it. A stage node books funding into its sleeves the same way, because its venue is simulated
and settles none; an account a broker keeps settles its own, and a sleeve on one would not
book it — though no stage runs on one: `kanso portfolio deploy` refuses a `clock: wall` client
(`docs/cli.md`). A stage replays the catalog, so a deployed sleeve is
handed and pays the settlements the catalog holds for its window — loaded from a file, or
fetched by the OKX package's `okx_funding` loader, which serves the exchange's settled rates
for its last three months (`docs/adapters.md`) — and a held perpetual pays nothing past the
last settlement loaded. And
neither margin nor liquidation is simulated: what bounds an unsized perpetual book is the
sleeve's room, `max_leverage` and the `maintenance_margin` gate; what bounds a `sizing:
full_book` one is its budget, which only a shared book's cut makes smaller, and that gate
(below).

Every held period is judged rather than an average of them, because a size instruction is
broken by one period that breaks it. For a construct attached to a host, the host's quantity is
subtracted first and the remainder re-marked, so what is judged is what the modifier added.

**The ceilings are read on what the book can fund.** `max_position_pct` and `max_leverage`
are shares of the smaller of the hypothesis's `capital` and the balance the sleeve has left:
the capital, less what its fills paid and were charged, plus its positions marked at the last
print — the equity curve's own number, computed as the run goes. An unsized strategy that has
lost money therefore cannot keep entering at its original size on borrowed money, and one that
has made money does not grow past its capital; a strategy under a `sizing` rule reads none of
this (below). The room counts orders in flight as filled and holds back
what a resting limit or stop entry would add. `submit_entry` is cut to it, and so is each hedge
leg an overlay asks for, with the legs before it counted. An entry a strategy builds by hand is
not rebuilt at another size, and only the funding question is asked of it: one that would take
gross exposure past `max_leverage` of the book is refused inside the handler that placed it as
`unfunded_order`, and the card is a `discard` carrying a `sizing` gate. An entry built by hand
and sent from a handler the engine runs inside kanso's own submission — `on_order_submitted` —
is taken as kanso's own order and is not asked the funding question: measured on 2026-10-17 on
a capital of 100,000, a sleeve whose entry was 1,000 shares bought a million more that way. A
`sizing` rule denies `submit_order` to a researched strategy, and in a book such an order is
refused as `book_entry`, so the gap is an unsized sleeve's run alone. An order list is judged
whole, what each order closes freeing room for the next, and a bracket's exits are not asked.
A modify is asked nothing: `modify_order` is the engine's own, so an entry placed small and
grown by a modify, or a resting one moved to a price at which it opens more, is held neither
to the room nor to the funding question, and the room reads it at its new size and price from
then on. A `sizing` rule denies `modify_order` to a researched
strategy, so the gap is an unsized sleeve's. On a pair's
ex-date the venue restates the held leg at the day's first point, which may be the other leg's;
until the held leg prints again its last price is restated by the split's ratio, for the balance
and for the room, and the runner marks it the same way at a period end. `position_size` still
judges an unsized position against the capital while the room is read on the smaller of the
capital and the balance, so after a loss a position that takes the whole room reads below a
`min_pct` near 100 and fails it; under `book.reset: monthly` the balance returns to the
capital at each month's first period end while the cushion lasts, which bounds that gap to the
rest of a month. Under a `sizing` rule the room is not read: a full-book entry is the whole
budget however much the book has lost, so a sized sleeve that has lost part of its book
borrows the rest to enter, one that has lost all of it still enters on borrowed money alone
(below), and under a `book` policy it pays the carry on what it borrows and can breach
`maintenance_pct`.
`self.balance` reads the number, and a read costs what the sleeve's orders gained since the
last one rather than what they hold: each event of each order — a fill, and the two a modify
adds — is folded in once, as the engine hands it to the sleeve, so a sleeve may read it on
every bar while it moves a resting order on every bar. Read whole each time, such an order
cost its whole history on every read and the square of it over a card — measured on a crypto
workspace, a card that re-priced its resting orders on every five-second bar ran 2.4 minutes
per simulated day and was killed. The engine keeps every event of every order for the whole
run, closed or not, so a card's memory still grows with every modify, and re-posting the
order saves none of it: one resting order moved on each of 30,000 one-second bars left the
engine holding 60,001 events, and the same sleeve cancelling it for a fresh one every 2,000
moves left it holding 60,043 across fifteen orders, at the same peak.

**A strategy's own limits can be read at the quote.** `self.balance_at_quote` is that balance
with each open position marked at the mid of its name's quote in force instead of its last
print, for a strategy that stops or takes its day at a level of its own; under `depth` the
quote in force is level one of the harness's copy of the book, which `balance` never marks at. A
trade can print well outside the quote: measured on 2026-10-30 over the first second of nine
opens — SPY, QQQ and IWM on 2025-01-02, 2025-01-03 and 2025-02-03 — 1,744 of 4,791 prints lay
outside the quote in force at them, a median of 0.68 bp and at most 13.7 bp of the price from
its mid, and one NVDA print of a single share took a scalping card's balance from -0.9 bp of
its book to -54 bp and ended its day at its -40 bp stop. The mark is the mid because `balance`
and the card mark a quote at its mid, so without `depth`, where the last point of each name
held is a valid quote, the two readers are one number; the side a close would take — the bid
for a long, the ask for a short — would also move every limit by half the spread of every
position open, at those opens a median of 0.23 bp and at most 1.13 bp of the price, which a
flatten at market pays past the limit. A name with no valid quote in force — none yet, or a
last quote that is not `ask > bid > 0`, as a locked or crossed one is, which 48 of those 4,791
prints met, and as level one is under `depth` while a side of the book is empty — is marked at
its last trade or bar close, never at that quote's mid, and with neither at its cost. Nothing
kanso sizes, reserves or measures reads it: the room reads `balance`, and a card is measured on
the runner's equity, which `balance` mirrors. `balance`, and the runner's equity a card is
measured on, mark a name at the mid of its last quote whatever that quote shows, so a quote with
one side at zero marks a long at half the side it shows: 100 held, bought at 10.02, read at
5.01 on a quote of 0.00/10.02. The Massive quote loader drops a row with a side at or below
zero; a `csv_parquet` load writes it as given.

**A `book` policy changes the equity a card is measured on** (`docs/workspace.md` has the
keys). The runner applies it once, at each period end of the extraction, in one order: the
carry — the yearly `financing_rate_bps` on gross exposure, shorts counted, above the book's
equity, over the period's span — out of cash and so in the return; the maintenance ratio;
then, at the first period end of a calendar month under `reset: monthly`, a surplus over the
capital moved to a cushion or a deficit restored from it while it lasts. Returns are struck
before the transfer, so the sum of a run's returns is what book and cushion made together,
and the run carries `cushion`, `carry` and `worst_ratio` beside its equity curve. The harness
settles each period from the same functions when the next period's first point arrives, so
`self.balance` reads the book the policy left. Two consequences are deliberate. The equity
curve is the book after each transfer, and on a reset book a drawdown is bounded by the month
it fell in: `max_drawdown` judges each end on the equity struck before its transfer against the
peak so far, then starts the peak again at each month's first end from the higher of the
capital and the book after it — so a surplus swept into the cushion is no loss, a loss the
cushion restored ends with its month, and one it could not restore carries into the next as a
drawdown from the capital. And `cost_stress` multiplies fill costs — dividing a maker's
rebate instead, so no multiple makes a fill pay better — and leaves the carry alone,
because a rate on borrowed notional is not an execution cost; the transfers stand as struck,
so a stressed reset book carries its extra cost across months rather than having a turn
absorb it, and its drawdown is the more conservative for that. The engine enforces no margin
and charges no financing here — kanso's instruments carry no margin rates — so none of this
is delegated to the venue. A sized sleeve gets no special case: a full-book entry that
borrows pays the carry and can breach the floor — at entry, once its balance is below
`maintenance_pct` of the budget, since the ratio a long holds the instant it is bought is about
its balance over the budget (`docs/workspace.md`, `book`).

The policy has edges. A balance read at a period's last point is read before that end's carry
and transfer, which the harness books when the next period's first point arrives.
On a paper or live stage the node restarts at the version's capital every window, and only the
cushion and the last settled period end carry across a restart (`docs/workspace.md`, `book`),
so under `reset: monthly` a surplus over the capital that a window holds at its close, after
its last month turn, never reaches the cushion, and a deficit it holds there is made good
without drawing on the cushion.
`maintenance_margin` reads
end-of-period holdings, so a position opened and closed inside one period is never judged,
and so does `max_drawdown`; `intraday_drawdown` is the gate that reads the fall between
the ends, on the path through every fill.
The harness settles a period on a point delivered to the sleeve itself, so a grouped series
the sleeve never subscribes to that holds a period's only point moves the runner's period end
and not the harness's, and `balance` lags one period until the sleeve is handed a point.
`bootstrap` resamples closed trades' net P&L, which holds neither the carry nor a transfer, so
its `mdd_p95` understates the drawdown a levered book recorded — except under a contribution
objective, whose resample is of return periods, which hold the carry and still no transfer. The harness's period close is
out of reach both ways: its attribute reads are denied, and a `strategy.py` that defines a
method of the same name binds a name the base owns, which the same gate refuses, sized or not.

**Under a `sizing` rule the floor is not a gate at all.** `sizing: {mode: full_book, budget: N}`
in `hypothesis.yaml` moves the size of every order from the strategy to the harness: an entry
is the whole budget in one instrument at market — `budget / ((1 + 2 × cost) × (price + one
increment))`, floored to whole lots — at most one instrument is held at a time, every exit is
the whole position, and `submit_entry(id, side)` and `submit_exit(id)` take no size. The
budget is the same at every entry, however much the account has lost. `kanso hyp validate`
holds it to `max_position_pct` of the capital and to `max_leverage` × the capital, and nothing
reads either ceiling, or the balance, at run time: a sized entry's leverage is the budget over
the balance, past `max_leverage` once the balance is below `budget / max_leverage`, and at a
balance of zero or below it still buys the whole budget — on a margin venue nothing stops it,
and only a shared book's cut makes it smaller: its room, its cap on the name and the size at
the touch. Measured on 2026-11-22
over six SOXL and SOXS regime-holding hypotheses on 0.20.0, each with a budget of 34,500 on
30,000 of capital at `max_leverage: 1.15`: entries at up to 39 times the equity they were
bought on, and in one hypothesis 1,606 of its 1,967 entries bought at an equity of zero or
below. A
proposal that names a size is discarded by `strategy_integrity` before any backtest, with the
line and the reason; a shape the scan cannot see — an entry into a second instrument while
one is held with no exit in flight, the other side of a held name, a hand-built order — is
refused inside the handler that asked for it, the run stops there, and the card is a
`discard` carrying a `sizing` gate with the rule, the instrument, the instant and what was
held, which the proposer sees with its next cards. Nothing is spent grinding on a size that
could never validate. `position_size` stays as the backstop, and under the rule it judges
**entry fills** as a share of the budget — gathered per order, because the venue fills a
market order past a quarter of the bar's volume as two events — rather than period-end
marks, which a leveraged leg drifts through between two closes. `position_size` under a
`sizing` rule and `trading_hours` count a position from its fills alone and apply no split the
venue applied to it: across a split that adds shares, a sale of the restated shares runs the
count past zero and reads as opening the other side, an order of it counting as an entry
wherever it leaves the count further from zero than it found it, and across one that takes
shares away the sale reads as closing part of the position; either way a position reads as
held to the window's close. A
flip is `submit_exit(old)` then `submit_entry(new, side)` in the same handler: the exit in
flight nets the old leg to nothing before the new one sizes, so one leg at a time needs no
leverage. A sized overlay (`docs/constructs.md`) names `Clip(instrument, side)` and the harness
sizes it to the overlay's own budget; the host's own share and the overlay's clips are told
apart by a ledger over the clip orders, so `self.held(id)` and `ctx.book` are the host's and
`ctx.clips` the overlay's, even in one name. A refused card places no order and is not a
trial. The rule is scope: a `best` earned under one sizing is not compared with a card run
under another, so adding or changing it clears the best — as does changing the objective,
whose units the best is a number in, the `warmup`, since a run whose indicators were
fed before the open and one that spent the window's first sessions filling them measured
different things over the same days, the `benchmark`, since a Sharpe over a hold of the
first leg is not a Sharpe, and the `book` policy as a whole, since a reset, a carry and a
maintenance floor each change the equity path a metric is read from.

**One leg on its own.** A pair's number is struck on the book, so a hedge that pays its
spread at every switch and returns nothing of its own is invisible in it. `leg_edge` reads
one named leg's closed spells — the runner's `Trade`s in that instrument — and holds the
Sharpe of their returns to `min_sharpe` in every research fold that closed one, annualised
by the spells the fold held per year, the way `bootstrap` annualises the trades it
resamples. The leg is an `instrument` parameter: a value naming anything outside the
hypothesis's universe is refused at `hyp validate` (exit 3), from `constraints` and from
`required_constraints` alike. For an attached construct the spells the host's own run also
closed — the same instrument, instants, quantity and prices — are subtracted first, by
identity: a spell the candidate altered in any of those is judged whole, and one identical to
the host's is not judged at all. A fold whose spells cannot vary scores zero — one spell,
spells that all returned the same, or spells whose returns differ only in the last bits of
the divisions that struck them, which is not variation and would otherwise divide a mean by
a figure near zero. A skipped `leg_edge` records its reason in its evidence as well as in
its skip, because a card stores the evidence and a pass with an empty one reads as a leg
that was judged and cleared. It is the one gate that records it there: the others' skips
leave the evidence empty, and none of them is read as a named instrument having earned
its place.

**Who chooses them.** `constraints` is the classifier's list, rewritten on every
classification. `required_constraints` is yours: classification never writes it, though the
classifying model is shown it with the rest of the file.
Both are evaluated, yours first, and a gate you require is not reprised by a model that names
it too. A card gate the toolbox declares `required_for` the objective — `edge_per_trade` on a
contribution, `forecast_calibration` on a quantile's or a probability's skill — must be in one
of them with every parameter set, and either list satisfies it. A cert gate declared
`required_for` it — `entry_timing` on a contribution or a Sharpe, `holdout_skill` on every skill
— is in neither: every certification plan for the hypothesis carries it (*Certification*). See
`docs/workspace.md`.

**A gate added clears the best.** A best is only as good as the gates it was kept under, so a
re-pin whose card gates name one the held pin did not — or name one at other parameters —
clears it, with a `best_cleared` event whose `gates_added` names them. Measured on the demo
workspace before it did, a best kept across a re-pin adding `edge_per_trade` was what the
next run started from and what `kanso research show` printed, a strategy whose trades lose on
average included, until a keep that passed the gate beat its number. Cleared, the next run
starts from the workspace `strategy.py`, which holds the best's bytes, and its baseline is
judged under every gate the file now names. A re-pin that only drops a gate keeps the best,
which passed every gate it is still held to.

## The keep rule

When a card's number is an improvement rather than an accident. Three clauses, and together
they are the loop's whole defence against fitting noise.

**An improvement is judged on the error of the difference.** The objective is computed on
each of the research window's contiguous folds; the metric is their mean, and `metric_se` is
the error of that mean read off the series it is a mean of — the per-period returns for a
contribution or a Sharpe, the per-trade edges taken period by period for a per-trade
objective. A candidate is compared with the run's best by their difference, and an
improvement counts only when that difference clears `max(min_delta, k_se × se)`, where `se`
is the error of the difference (below). `min_delta` is the operator's smallest interesting
difference, in the objective's own units — basis points of the capital per return period for
a contribution, basis points of the position per trade for a per-trade edge, an annualised
Sharpe for a Sharpe, over a hold or not, a share of the bar's loss for a forecast's skill — and
`k_se` how many errors of the difference it must clear. Both parameters are fixed at
classification, before any result is seen. A forecast's two cards are paired origin by origin:
their difference is struck from each origin's atom `z`, its error read off the difference of
their influences at the skill's lags, and the reference they share cancels (Forecast, above).

The error was once the spread of the fold means over the root of their count: four numbers,
three degrees of freedom, scattering from half to one and a half times the true error card
to card, and blind to how many trades or periods produced them, so four folds that happened
to agree read as a number known exactly. Read off the series, each fold's mean contributes
the window's dispersion over its own count of periods. A Sharpe's error is Mertens' — fat
tails widen it, and skew widens or narrows it with the sign of the edge — fold by fold. A
per-trade edge is a ratio, what the trades earned over how many there were, and its error is
read off how far each period's trades moved it: forty clips a session that one regime moves
together are one session's worth of evidence, not forty draws. Read trade by trade, sixty
simulated sessions of twenty and forty clips whose trades shared a fiftieth to a tenth of
their variance reported 0.62 to 0.84 of the error the edge really had; read period by
period, 0.97 to 1.15. Each is widened for the serial correlation the series shows across
periods, at Newey–West's customary lag (four at a hundred periods), and never narrowed: the
spread of fold means it replaced was robust to correlation inside a fold without saying so,
and this is what keeps that robustness. It holds as far as the series is independent from one
period to the next, and falls short at strong persistence: simulated in October 2026 on 400
windows each, in four folds, the mean error over the spread of the metric read 1.04 for a
contribution of 122 independent periods, 1.04 for a Sharpe of 250, and 0.87 for a contribution
of 122 periods of an AR(1) at 0.5, whose long-run variance is three times its variance —
Bartlett's known shortfall at that lag, 0.86 in theory. A relative or benchmark objective's
error is the paired one wherever the two runs share their periods: a contribution's
per-period differences, a difference of Sharpes by Memmel's correction of Jobson–Korkie, a
per-trade edge's difference linearised period by period. That one number is the card's, the
redundancy floor's, a certificate's `±` and every deflation gate's. A per-trade objective's
error has as many degrees of freedom as there are periods that closed a trade, less one, not
trades, and is used as a normal error: on `p` such periods it reads low by `√((p − 1)/p)`, and
on a card whose trades all closed in one period — one trade, or one session's clips — it is
zero, which the keep floor and a certificate's `±` take as an edge known exactly, and on which
the deflation of a per-trade hypothesis skips, which passes. The digest's
`net_bps_per_trade_se` is `null` below two such periods and `edge_per_trade` fails such a card;
the objective's own error does neither.

The keep rule reads the same pairing between two cards. Each card keeps what it was measured
from (Card, above), and the best stands where a relative objective's host stands: the
difference is the candidate's statistic less the best's, fold by fold, and its error is the
paired one that objective would read — the per-period differences of two contributions,
Memmel's for two Sharpes, over a hold too, where the hold is in both and cancels, two
per-trade edges' linearisations differenced period by period. Each is widened for the serial
correlation of what is left once the shared part cancels: a contribution's and an edge's by
the factor of their differences, and two cards' Sharpes by the larger of each run's factor and
the factor of the difference's own period-by-period influence, since an edit's effect can
persist from one session to the next when neither run's returns do. That last widening is the
keep rule's alone: an objective's own error — a Sharpe over a hold, a marginal Sharpe — keeps
each run's factor, so it moves nothing a card's `metric_se`, a certificate's `±` or a
deflation gate reads. Measured on 250 synthetic
sessions whose two runs shared their noise and each carried an edit's own following an AR(1)
at 0.5, a Sharpe pair widened by its runs' factors alone read 0.59 of the spread its
differences had; widened by the difference's too, 0.84, where a contribution reads 0.83 —
Newey–West's lag of four at 250 periods catches most of that persistence and not all, so on
such a lane a change worth nothing is kept about 0.21 of the time at `k_se` 1 rather than
0.16.

Two cards over the same sessions share most of their day-to-day noise, so a refinement has a
difference far better known than either number and is held to that, and two unrelated
strategies have one less well known than either and are held to that. The candidate's own
error is not a floor under the bar: it is the error of the number, not of the difference.
Struck on the larger of the two, as the rule was until this one, a local edit was held to
several errors of its difference — five on the lane below — and at any one rate of keeping
edits worth nothing, that keeps fewer real ones than a bar on the difference. Computed from
the errors of the 2,333 paired comparisons a workspace of 15,753 cards had recorded by
2026-11-27, where the card's own error set the bar in 97.7% of them: a true step of half the
card's own error is kept 8.5% of the time under that bar, and 39.6% under a bar on the
difference alone at the same 1.63% rate of keeping a change worth nothing.

So `k_se` states that rate. A candidate no better than the best clears `k_se` errors of its
difference about `1 − Φ(k_se)` of the time — 0.31 at 0.5, 0.16 at 1, 0.067 at 1.5, 0.023 at
2, 0.0062 at 2.5, 0.0013 at 3 — per comparison, however noisy the objective, because the
error already grows with the noise: a `k_se` raised for a noisy objective counts its noise
twice. Measured on kanso's own arithmetic over 4,000 synthetic draws of a lane earning
15 bp a day at 120 bp of spread over 250 sessions, the best and a local edit sharing the
lane and the difference between them known to 1.5 bp a day, a fifth of either card's
error: scored on its contribution, the edit with nothing in it is kept 0.310, 0.160 and
0.018 of the time at `k_se` 0.5, 1 and 2, an unrelated strategy no better than the best
0.314, 0.153 and 0.020, and a refinement truly worth +3 bp a day — two errors of its
difference, 0.39 of its own — 0.936, 0.842 and 0.490, `Φ(2 − k_se)`, where the bar on the
larger error kept it 0.278, 0.0005 and never, and the empty edit 0.004 and never. Scored on
its Sharpe over a hold of 4 bp a day at 100 bp of spread, the empty edit is kept 0.307, 0.153
and 0.016, the refinement 0.929, 0.828 and 0.454, and Memmel's error reads 1.05 of the
spread the differences had across draws. The rate holds for a difference spread over many
periods. One held in a handful is never far from one of its own errors, whatever its size:
on the same lane over 400 draws, an empty edit that moved one session was kept 0.48 of the
time at 0.5 and 0.24 at 1, one that moved two to five sessions 0.36 to 0.38 and 0.22 to
0.25, and at 2 none of the first and at most 0.005 of the second.

**The rate is per comparison, and a run makes many.** Every proposal edits the current best,
so where none of them is worth anything each card is kept with the same chance `p`, and the
run reaches `[research] stall_k` misses in a row after `(1 − (1−p)^k) / (p (1−p)^k)` cards on
average — at the template's 30, about 2×10⁵ at `k_se` 0.5, 1,100 at 1, 104 at 1.5, 44 at 2,
33 at 2.5 and 31 at 3, against 39 at the 1.6% the rule before this one kept a change worth
nothing at `k_se` 1 on the workspace above. So `k_se` also sets how often a lane stalls, and
with it how often a stall's research gates and certification, `explore_after_stalls` and
`park_after_stalls` are reached. And each keep of nothing moves the best on noise the next
comparison starts from: the research number a run ends on is inflated by its path, which
certification's deflation prices by counting every card as a trial and not by the path. In the
edge audit's simulation of that path on the pairings the
workspace above recorded — not kanso's arithmetic — 300 cards of edits worth nothing lift the
best 1.8 of its own errors under the rule before this one, and 5.4, 3.6, 2.0 and 0.2 under
this one at `k_se` 1, 1.5, 2 and 3. A `k_se` is the classifier's to choose with both in view.

**A pin keeps the rule its `k_se` was chosen for.** A hypothesis pinned before this rule chose
its `k_se` for the larger of the two errors, and the same number means a lower bar here. So a
pin records the keep rule its cards are judged under, `keep_rule` in its pins: every pin from
this release on is `paired`, and a row pinned before holds no key and reads `own_floor`, under
which a card is judged on the larger of its own error and the difference's as before, its
`keep` comparison saying `floored`. A re-pin — `kanso hyp add`, or a classification — moves
it to `paired`, records `keep_rule` on its `repinned` event, and `hyp add` prints the keep rule
with the rate its `k_se` now keeps a change worth nothing at; `hyp show` names the rule. The
rule is not scope: a best kept under one is a best under the other, so the move clears
nothing.

**More of the same trade is more contribution.** A contribution is bp of the capital a period,
so a card that holds the best's book at a larger size improves it by that much, its
difference paired period by period with the best's: a pure size-up is kept whenever the
best's own number clears `k_se` of its own errors, where the floored rule held it to `k_se`
errors of the card — ten times as many for a tenth more. A contribution lane can therefore
climb in size to what the hypothesis lets a card hold — under a `sizing` rule its
`max_position_pct` and `max_leverage` of the book, otherwise what its card gates admit — and
the keep rule does not stop it, because the objective the hypothesis is scored on counts the
larger book as the better one; a ceiling on size is the hypothesis's to state. A Sharpe and a
per-trade edge do not move with size, and nor does a Sharpe over a hold with a size that is a
share of the room, as an entry that asks for no quantity takes its whole room. A fixed quantity
or notional rescaled is read on its own equity wherever that falls below the capital, the
larger book's further down, and reads a Sharpe over a hold of its own there — the known
limitation of reading a strategy on its room (`docs/constructs.md`), which
`tests/research/test_keep.py` holds beside the tie.

**Equal is not better, to the last bit.** A difference within a billionth of the larger of the
two metrics and the card's own error is one number computed twice, and no keep at any bar,
with `tied` on its comparison: under an objective a scale does not move, a best rescaled
scores what it scored to about 10⁻¹⁶, and its error of the difference rounds to zero or near
it. Measured on 2,000 rescales of a Sharpe and a Sharpe over a hold and 500 of a per-trade
edge, a bar on the difference alone kept 585, 594 and 61 of them at `k_se` 1; none is kept.
`edge_per_trade`'s margin, which grows with the search, is not part of the comparison: it
holds the card's own trades to their own error before the keep rule is asked, as it always
has. Where the best card kept no measurement — one recorded before cards kept theirs — the
two do not pair, because what they were measured under moved between them, or the error of
their difference is not a positive number, the bar is struck on the candidate's own error
alone, the one error there is; a candidate no better than a best known as well is kept there
`1 − Φ(k_se / √2)` of the time, 0.36 at 0.5 and 0.24 at 1, since the difference of two
numbers that share nothing has √2 times either's error. An error that is not a number keeps
nothing. The `card` event of every card the rule compared with a best carries the comparison
as `keep`: the best's sha7, the `difference`, the `se` the bar was struck on, whether it was
`paired`, and when it was not, `unpaired`, saying why, `floored` under a pin's older rule and
`tied` for a difference that is rounding; the card's own error is its `metric_se`.

The folds are `[research] folds` equal spans of the calendar, not of the sessions, and a
return period belongs to the fold its end falls in. So the metric is a mean of folds and not
of periods: every fold weighs the same however many sessions it holds, and a fold that holds
none scores zero and is averaged in like the rest. Over a research window of months the
folds hold nearly as many sessions each and the two means nearly agree; over a window of a
few sessions they need not, and that is the window a certificate measures (below). Nothing
checks that a research window holds a return period in every fold. A one-day window at a
`return_period` of `1d` holds one: three of four folds score zero, the metric is a quarter of
what the day earned, and its error is zero, so the keep rule's bar and the redundancy floor are
`min_delta` alone.

Here is the rule on the filter. The hypothesis carries `min_delta: 0.0` and `k_se: 1.0`;
the neutral baseline above scored `0.000000`, and withholding entries in the first half of
each hour beat it:

```
$ kanso research card demo_filter --desc "withhold entries in the first half of each hour"
card       9ea5a0b · keep · withhold entries in the first half of each hour
metric     1.436577 ± 0.882818 · 549 trade(s)
cost       8.4s · 0.23 GB · trial 3
best       9ea5a0b
           strategy_integrity: pass — n_problems=0, problems=[]
           max_drawdown: pass — limit_pct=15.0, max_drawdown_pct=0.20953873499999465
```

`1.436577 − 0.0` clears `max(0.0, 1.0 × 0.882818)`, and the card is the run's best. The best
it was compared with is the baseline, a filter that withholds nothing, whose run is the
host's own, so the error of their difference is the card's own: a difference of per-trade
edges paired session by session with the host's.

**The comparison is strict.** Equal is not better. A loop that kept ties drifts across a
plateau of indistinguishable strategies and calls the drift progress.

**Complexity pays double.** A keep that grows `strategy.py` past `[research]
max_lines_per_keep` lines must clear twice `k_se`. Added lines are added parameters however
they are spelled, and the cheapest way to move a metric is to add enough of them. Growth is
measured against the file the run is climbing from — its `best` — not against the previous
card, which may have been thrown away.

The first keep has nothing to beat: with no `best`, passing every constraint is the whole
rule.

## Alignment

A run optimises a number, and the cheapest way to move a number is often to stop testing
the hypothesis: trade an instrument outside the universe, read a finer bar than the idea is
about, exploit something the thesis never claimed. None of that breaks `strategy_integrity`
— the code is well-behaved, it answers a different question — so it is checked separately:
on every keep the research driver makes, as it is made; every `[research] align_every`
cards; and whenever `kanso align check ID` asks.

The syntax tree is read first. An instrument literal outside `universe`, a bar whose step or
aggregation is not `resolution`, and a subscription or handler for a type outside
`data_requirements` are facts about the file, stated rather than judged, and they cost
nothing. Only a file that passes them is shown to a model — the `align_check` task class —
with the thesis, the run's pinned `program.md`, the file, the diff since the last check, the
reasons this run was already rewound for, and the reasons the hypothesis was rewound for in
its earlier runs (the newest ten of the two, this run's first, each once).

**The program bounds the judgement.** `program.md` is where you say what the search may
change and what it may not, and the model reads it with the thesis in that order: a change
the program forbids, or one that contradicts something the thesis states outright, is drift;
a change the program permits — a filter, a side, a size, a trigger, an exit it names — is
aligned unless the thesis states the opposite or the program's own prohibitions exclude it;
and a change that returns in a direction this run or an earlier one was already rewound for is
drift again, unless the program permits it and the thesis does not say otherwise. The run's copy is the
one read, because it is the one its proposer was told; an edit to the workspace file reaches
the next run. Observed in a live workspace on 2026-10-11, before the model was shown either:
a hypothesis whose program said "one side only if the evidence says one side pays" was
rewound for trading one side, the run's best at the time, and for an entry filter its
program listed; and another run's identical Friday skip was judged drift twice and then
aligned, a verdict that stood, since no later check asks again about a file a check passed.
So to widen or narrow what a hypothesis's search may do, edit `program.md` between runs. A
`program.md` written from the template since this release says that fair game is what the
thesis leaves open, and that a filter, gate, entry condition or exit the thesis does not
state and the program does not name is another idea, which the judge rewinds; the judge reads
the program before the thesis, and the proposer reads the same program, so such a program
forbids the change to both, and naming a direction in it permits it. That is the program's
rule, not the judge's: one written from an earlier template, which called filters and entry
and exit rules fair game, permits what it permits. Counted in a live workspace on
2026-11-17, under programs written from that earlier template: 22 of 37 `misaligned`
rewinds were filters, gates or exits.

**A direction refused in one run is not met fresh in the next.** Observed in a live workspace
on 2026-11-15: a run was rewound for a trend filter and then for a volatility filter, and the
next run kept a file carrying such a filter and its check passed it. So an earlier run's
reason comes with the change the check refused — a unified diff from the bytes that run was
rewound to, cut to forty lines with the rest counted on the last — the run's tag, and
`same_program` and `same_thesis`: false where that run pinned another `program.md`, or a
`hypothesis.yaml` whose thesis, mechanism, universe or horizon differ from this one's, or the
resolution, `bar_resolution` or `data_requirements` the syntax tree reads. A direction you
have permitted since is judged under the program or the pin that permits it, and a re-pin
that changes none of what a check reads — a title, a limit, a window — is not taken for a
new thesis. The `drifted` event records the bytes it refused for this (`drifted`, beside
`from`, the bytes the run's last check left the lane on); for one an earlier kanso wrote, the
change is read from the newest keep that check marked not aligned among the cards it judged,
those since the check before it. The change is `null` where there is none to show: an old
event that judged no keep, or a drift that refused the very bytes it rewound to, as a base
that fails the syntax tree is. This makes the judge consistent across runs, not stricter:
what the program permits stays aligned. And it bears only on what a run proposes: a run's
base is never judged (below), so a best an earlier run kept stands as the next run's base even
where it takes a direction another run was rewound for, and the judge is told that only the
change since the last check can return in a refused direction.

A drift is rewound rather than stopped: research is indefinite, and stopping it on a
judgement call would hand the model a veto. The lane and `best` go back to the newest keep of
the run that no check has marked drifted, else to the run's base; the cards since the last
check are marked not aligned, so no rewind or re-seed starts from them; the reason reaches
the run's next proposals, and the proposals of the hypothesis's later runs; and a
`misaligned` escalation tells you. The run carries on from ground that was checked. A keep a
check rewinds still counts as a keep toward `stall_k` and the phase, which go by a card's status
and never its `aligned` mark, so a run whose every keep is rewound for drift never stalls and its
search never leaves the local phase.

**The proposer is told the directions earlier runs were refused.** A run's proposals are
shown the reasons this run was rewound for — the newest three, in the user turn — and, as
`rewound_in_earlier_runs`, the directions the hypothesis's earlier runs were rewound for,
one line per direction, the newest ten, each once, in the cached system turn. A line is the
run's tag and the reason the check gave, marked `(under another program.md)`, `(under
another hypothesis.yaml)` or both where that run pinned a `program.md` other than this
run's, or a `hypothesis.yaml` stating other than what a check reads of this one's: those are
the files by which you permit a direction, and this run's may permit what that run's did
not. No diff: the judge must match a change, the proposer has only to avoid a direction.
Counted in a live workspace on 2026-11-17: one hypothesis had changed its exit in eight
keeps across runs, and once the judge alone was shown the earlier runs' rewinds, eight more
rewinds came within seven hours, three of them named as repeats — each a card, and a trial
`n_trials` counts, spent before a check could rewind it. The lines are fixed for the life of
a run — a hypothesis has one active run, and a drift is recorded only for it — so they
travel in the half a provider caches, and they keep a reason this run was rewound for too,
which the judge's list drops, because dropping it would move that half at every rewind. So
every earlier direction the judge is shown is one the proposer was told, and the judge is
never shown more of them than the proposer: this run's own reasons take part of the judge's
ten, so once this run has been rewound the proposer may be told earlier directions the judge
is not. Nothing measured travels with them, on any window. A hypothesis with no earlier
rewind is sent no key.

**The run's base is never judged.** A check judges what the loop proposed, and the bytes a
run was handed — the workspace `strategy.py`, or a keep an earlier run made — are not this
run's proposal. No rewind can go behind them either, so a verdict against them moves
nothing. Asked anyway, once every proposal since the last check had failed to keep and the
lane had been restored to its base, a model judged a deliberately simple reference seed
against a thesis describing what the search was for, and the run was "rewound" onto the
bytes it was already on: the cards since the check marked, the proposer told the run had
been rewound, an escalation raised, and not one byte moved. Observed in a live workspace on
2026-09-24: ten `misaligned` escalations in an hour and three quarters across four lanes,
every one rewound to its own run's base, for reasons such as "Fixed-clock baseline, not
signal-driven". A check that finds the lane on its base asks no model and raises nothing. It
is recorded as an `aligned` event marked `judged: false` — `kanso align check` reports the
same — so the next check differences from there and a reader can tell it from a verdict, and
every card keeps the mark it had: the baseline card among them, which no check has ever
marked.

Nor is the file the last check left the lane on judged again, whether the check passed it or
rewound to it. A keep moves the lane to new bytes, and every card after it that does not
keep restores the lane to that keep, so the loop is back on that file only when nothing has
kept since; its answer is on record, and a drift verdict could only rewind the lane to where
it already stands. An operator can break that by hand — card a file, then write older bytes
back into the lane — so a check that judges nothing never counts a keep whose bytes no check
has answered for: its checkpoint stops short of the keep, and the next check that asks the
model marks it. Nor does a drift ever rewind onto the bytes it found drifted: every card of
the run that carried them is marked, not only the cards since the last check.

**A keep is judged before it is built on.** Under `kanso research run` and the daemon every
keep the driver makes — a card that kept, or a turn of several on its kept slot — is put to
the check as it is made: before the next proposal, and so before a stall can certify it or
hand it to the next run as its base. Counted in a live workspace on 2026-11-17, when the
check ran on the clock alone: 37 `misaligned` rewinds against 61 keeps past the baseline, each
drift keep built on for up to `align_every` cards — every one a trial `n_trials` counts —
before a check rewound it; and a keep followed by a spell of misses, which count toward
`stall_k` and not toward `align_every`, could stall unjudged, be certified and become the
next run's base, which no check judges. A keep whose check did not happen — the driver was
told to stop first, which ends the invocation there, or the judge could not answer — is
owed, and the run's next driver invocation, a daemon lane's next turn included, makes that
check before it proposes anything; `kanso research run ID --cards 0` makes it and proposes
nothing. So is a keep you carded by hand in a run the driver then resumes, and it is judged
on the run's best: a lane you wrote the base, or the file the last check left it on, back
over holds nothing a check would judge, so the driver puts the best back in the lane first,
where its next card that does not keep would have put it. It costs one `align_check` call
per keep the judge answers, and never more than one per card; a judge that cannot answer is
asked again at every invocation, with no card between. After a keep's check the lane holds
bytes a check answered for, and every card that does not keep restores it to them, so the
clock's checks find nothing new and ask no model — `judged: false` — unless the lane was
written by hand: the clock is the backstop.

A run ended by hand ends where you end it, and that is what is left uncovered: a keep you
carded by hand, one a stop or a judge that could not answer left owed, or one whose check is
in flight, whose verdict is then dropped, becomes the next run's base unjudged, and a base
is never judged. For a run in lane `op`, `kanso align check ID` before `kanso research end
ID` judges it. For a run in a daemon lane it does not: `kanso align check` checks the run of
lane `op` and refuses one another lane owns, so let the lane work the run once — `kanso
research start`; its first check comes before its first proposal — before you end it. A
`research stop --drain` that lands during a keep's card leaves that keep owed in the same
way. And `kanso cert run ID` by hand while a keep is owed certifies the best unjudged, as it
could between two checks of the clock.

The syntax tree still reads the base and the file the last check left the lane on. What it
finds is a fact about the bytes rather than an opinion of them, and a check that answered
`aligned` for a file that names an instrument outside the universe would assert what the
tree disproves, whoever wrote the file — so a base that fails it is reported as drift
whenever a check finds the lane on it.

## The embargo

The certification window is the data that judges a strategy, so the loop that writes the
strategy may not read it. That is `max(5 × horizon, 1d)` of separation between the end of
research and the start of certification, rounded up to whole days because the windows are
dated, and it is arithmetic checked at validation rather than advice in a prompt.

Enforcement has two layers, and neither is a convention anyone has to remember.

**The runner will not load it.** A card request may name only a window the hypothesis
declares, and the card path accepts only the research window; a certification-window request
is a refusal in code. The child process re-checks the points it was handed against the
window it was asked for, so the refusal survives the trip across the process boundary.

A forecaster's card is held the same way without the engine. The parent builds its decision
panel from the window a card may name and streams it to a catalog-less child one decision
instant at a time, writing what became public by an origin only after the child has answered
the origin before it, so no later point is in the child or its pipe when it answers (Forecast,
above). No reference struck on a certification window is stored, and what research is shown of
a certificate stays the ids of its failing gates.

A `warmup` widens only the lower bound of that check. The runner resolves the sessions
before the window in the parent, puts them on the request as a span, and the child admits
points from the first of them — never a point at or after the window's close, prefix or
not — while every order the strategy places before the window's first point is dropped
before it is checked or recorded. The prefix is data the strategy may see and may not act
on; the certification window stays data it may not see, and a warmed card refuses it
exactly as a cold one does.

**Code that could reach around it never executes.** The `strategy_integrity` gate is a
syntax-tree check run *before* the backtest, not after. Imports are matched by full dotted
path against an allow-list of exact leaves; every import path that reaches the data catalog is
denied by name, as are the builtins and modules that would let a strategy open a file or
read a wall clock. The `time` module is denied and the engine's clock and timers are refused as
attributes, but `datetime` is allowed and none of its reads of the machine's clock is refused:
`datetime.datetime.now()`, `datetime.datetime.utcnow()` and `datetime.date.today()` pass the
gate, and a strategy that decides on one behaves one way on a card and another on a replay or a
stage. A path names a module, not what the module holds, and the path is all
the gate reads: what an allowed module holds from elsewhere — `typing` holds the `operator`
module — and what a dotted read off an imported module reaches are not resolved, and are among
the spellings the gate does not follow, listed at the end of this section. The gate imports no
module because a strategy names it, so what a module does as it is imported happens in the
card's own child process, never in the process that runs the gate: `numpy.f2py.__main__`,
which numpy's place on the allow-list lets a strategy import, runs f2py's command line and
exits, and the card is recorded as a `crash`.

```
$ kanso research card demo_filter --desc "read the catalog directly"
card       f128b63 · discard · read the catalog directly
metric     0.000000 ± 0.000000 · 0 trade(s)
cost       0.0s · 0.00 GB · trial 3
best       f72bc11
           strategy_integrity: fail — n_problems=1, problems=["line 10: import of 'nautilus_trader.persistence.catalog.ParquetDataCatalog' is denied — the persistence layer is the data catalog"]
```

`cost 0.0s` is the point of the design: nothing ran. This is a guardrail against the loop's
own proposer reward-hacking its way to a better number, layered with the data isolation of
the card subprocess. It is not a sandbox against a hostile actor and does not claim to be
one.

The engine's history requests — `request_bars` and every other `request_*` an engine actor
holds, a book's snapshot, deltas and depth among them — are denied with the rest: history
reaches a strategy only as the `warmup` prefix its hypothesis declares, which the runner
resolves and feeds before the window, and a request would be a second route to the catalog
that no window bounds. `request_instrument` and `request_instruments` are denied with the
cache, as the other route to an instrument and its splits. The component clock is denied under
both the names the engine gives it, `clock` and `_clock`: it reads the instant the engine is
at, which under `depth` is every change of the book, where a strategy reads `data_time`. The state the harness keeps
for a `book` policy — the instant it cuts return periods from, the period it is in, the
cushion and the last end it settled — is denied the same way: it is a clock of where the
window opens and a record of what the book made before this month, and a strategy reads
the book the policy left from `balance` alone. The harness's own copy of a book a `depth`
hypothesis holds, and the methods that show the author its view of it, are denied to every
strategy for the same kind of reason: they are the book at every change, which the account
does not see. Under `depth` the three subscriptions that would hand the author a book of its
own are denied — `subscribe_order_book_deltas`, `subscribe_order_book_at_interval` and
`subscribe_order_book_depth`; the view reaches `on_order_book_deltas` and level one
`on_quote_tick`, and the refusal says so. The message bus, which carries the data engine's own
topics and every change of the book among them, is denied to every strategy, `depth` or not
(below). The same denials bind an attached construct, which
is handed no view of the book at all: it reads the host's prices from the context it is
asked with, and a construct the gate did not scan under `depth` that subscribes a book anyway
is refused when it asks, which crashes the card with the call named.

A denied name is refused however the scan can see it spelled. The builtins and the
introspection that would reach one by another route are denied with it: `__getattribute__`,
which `object` and every instance carry and which reads an attribute by a name held in a
string; `__getstate__`, `__reduce__` and `__reduce_ex__`, which hand back an instance's
attributes all at once; `__builtins__`, and a builtin function's `__self__`, which is the
builtins module and so `open`; `__traceback__` with the frame attributes, which walk up
into the harness's own frames; and a module's `__loader__` and `__spec__`, whose loader's
`get_data` reads any file by its path — off a module a strategy imports, or as the globals a
stage imports the file with. A denied module is refused under every other name a module in a
strategy's reach holds it by, public or private — `statistics.random._os` is `os`,
`collections._sys` is `sys`, `dataclasses.inspect.enum.bltns` is `builtins`, and `_socket`,
`_importlib`, `_bootstrap` and `_bootstrap_external` are held the same way — as an attribute and
as a name a `from` import binds, and never as a name of your own spelt the same; a test walks
every module a strategy reaches by attribute, through the standard library and kanso's runtime
dependencies, and fails on a spelling the gate does not refuse. numpy's
functions that read or write a file by its path are denied as names and attributes:
`load`, `save`, `savez`, `savez_compressed`, `fromfile`, `fromregex`, `loadtxt`, `genfromtxt`,
`savetxt` and `memmap`, and an array's `tofile` and `dump`. Measured on Python 3.12 and 3.13,
each of `statistics.random._os`, `collections._sys`, `statistics.__loader__.get_data`,
`numpy.savez_compressed`, `numpy.fromregex` and an array's `dump` reached `os`, `sys` or a file,
and the gate returned no problem for it. A denied attribute named in a format field —
`"{0.cache}".format(self)` — is refused as the attribute is, and so is one named as the
keyword of a class pattern, `case object(__class__=c)`, which reads it as `.__class__`
does.

**What runs a string as code is denied.** The gate reads a string only for the format fields
in it, so a string annotation — `def f(x: "…")`, or a string a generic is subscripted with,
`List["…"]`, which `typing` keeps as a forward reference — is data to it, and so is any string
handed to what would run it; what the gate denies is what runs it. What evaluates a string
annotation: `typing`'s `get_type_hints` and `_eval_type`; `ForwardRef`, with a forward
reference's `_evaluate` and its `__forward_code__`, the string compiled, which a function built
on it runs; `evaluate_forward_ref`, which `typing` has from Python 3.14; `get_annotations`,
which `inspect` and `annotationlib` evaluate a string with; and `functools.singledispatch`,
whose `register` evaluates the annotation of the function it is handed, under every name a
module in reach holds it by — `singledispatchmethod`, which builds one, and `pkgutil`'s
`simplegeneric` — so that `typing.functools`, and on Python 3.12 `from dataclasses import
functools`, reach none. Each evaluates in globals whose builtins reach `__import__`, and so
`os`: measured on Python 3.12, 3.13 and 3.14, a strategy whose string annotation
`get_type_hints` read reached `os.listdir`, and on 3.12 and 3.13 one a `singledispatch` read off
`typing.functools` registered did, and the gate returned no problem for either. A string
annotation alone, which nothing the gate admits evaluates, passes.

What a module a strategy may import holds that runs a string is denied as an attribute and as a
name a `from` import binds — the only ways it reaches a strategy, since none is a builtin — and
never as a name of your own: `measure = np.mean(closes)`, a parameter called `ForwardRef` or a
method `def _evaluate(self)` defined in your class passes, but `self._evaluate(ctx)` is read as
the attribute and refused, with the reason and the remedy to give your name another spelling.

Every annotation of a file a card loads is such a string — the loader compiles `strategy.py`
under the postponed annotations of the module that loads it — and an engine config's own
decoders evaluate them: `Config().validate()`, `Config.parse("{}")` and `Config.json_schema()`
each reached `os.listdir` through a `Config` field's string annotation, and so did the engine's
factories, which decode a config by its `parse` after importing a module by a dotted path.
`parse`, `validate` and `json_schema` are denied as attributes; `StrategyFactory`,
`ActorFactory`, `create_strategy_from_config` and `create_actor_from_config` as attributes and
names imported, with the `msgspec` module `nautilus_trader.trading.config` holds, whose
`convert`, `json.decode` and `structs.fields` reached `os.listdir` the same way. kanso builds
the config from the hypothesis; a strategy reads it as `self.config`.

pydantic evaluates the string annotations of a class that subclasses one of its models as it
creates the class, and `kanso.nautilus.strategy` holds four, the records of what a period
target stopped: `FlattenFill`, `OpenPeriod`, `PeriodStop` and `PeriodStops` are denied. Of the
751 classes the allowed imports hold, measured the same way, they were the only four. numpy's
test helpers that run a string as code, `numpy.testing.runstring` and `numpy.testing.measure`,
each of which ran `import os` in a strategy the gate passed, are denied too.

`dataclasses` writes Python source and runs it. Its own code generators write into it the
strings and the fields they are handed — on Python 3.12 `_create_fn`, `_cmp_fn`, `_init_fn`,
`_repr_fn`, `_frozen_get_del_attr`, `_hash_fn`, `_hash_add` and the `_hash_action` table that
holds it, each of which reached `os.listdir` in a strategy the gate passed, and from 3.13 a
`_FuncBuilder`, whose `add_fn` did — and each is denied; `@dataclass` itself is yours, since it
writes only the names of a class's fields. A field's name a class statement declares is an
identifier; one handed over by `__annotations__` is not, and `dataclass` writes it into the
`__eq__` it generates: `__annotations__ = {"a,…": int}` in the body of a dataclass ran what
followed the comma at its first `==`, on Python 3.12, 3.13 and 3.14, and on 3.14 so did a body's
`def __annotate__(format)` returning that mapping. Both names are denied however they are
written — read, assigned, imported, defined by a `def` or a `class`, or captured by a pattern.

A code object read off a generator, a coroutine, an async generator or a frame — `gi_code`,
`cr_code`, `ag_code`, `f_code` — is denied as an attribute: its `replace` rewrites the names it
calls, so a generator calling a function of your own became a call of `eval`, which the
function type, `type(lambda: 0)`, ran on a string to reach `os.listdir`.

kanso does not evaluate one either. A stage restores the sequence fields of a version's
configuration that its class declares as tuples, since the manifest holds lists, and it reads
which those are off every annotation of the class as written — kanso's own, the engine's and
the author's — and off a string as the expression it spells, never evaluated: `tuple[…]`
subscripted, alone, in a `|` union or as an argument of a subscript such as `Optional[…]`. It
resolved them with `get_type_hints` until this release, which evaluated a `Config` field's
string annotation to `os.listdir` on every stage that loaded the version; and resolving only
kanso's own `KansoConfig` would not have been enough, since its annotations are strings too and
read names in modules a strategy the stage has imported can rebind — a forward reference put
in the engine's `nautilus_trader.trading.config.PositiveInt` was evaluated that way. A field
annotated as a tuple is restored as before, by an expression or by a string that spells one; a
name bound to a tuple type elsewhere and written as a string is not followed, and the field
stays the list the manifest stored.

Two further denials are about corporate actions rather than about capability, both are
listed in the same gate's output, and both name their reason there so a proposer can act on
it. **`.cache`** is denied because it is the one route by which a `strategy.py` can hold an
instrument, and an instrument carries `info.splits` — every split of its life, including
ones after the window this card is judged on. (The word `info` is not itself denied:
`self.log.info(...)` is the engine's own logging call.) **Anything the engine derives from a
position's opening basis** — the account, `avg_px_open`, `peak_qty`, `realized_pnl`,
`equity` and the portfolio's P&L views — is denied because the engine leaves that basis in
the share count the position opened in, so after a split it is a price per share that no
longer exists. kanso's own extraction reads none of them, and `program.md` lists them for
the author.

**A name the base class owns is the harness's.** `KansoStrategy` keeps its machinery on
names a strategy could as well have chosen — `_close` places the sleeve's exits, `_fund`
and `_refund` book funding, `_last_price` holds the last prices, `size` scales an entry by
the attached overlays — and
Python lets a subclass bind any of them without a word. `self._close = 3` in `on_start`
replaces the exit method with an int, and the card runs until its first exit, where it
crashes inside `submit_exit` with a traceback that names the harness and not the line that
did it. So the gate refuses a class whose instances are a `KansoStrategy` or a
`KansoModifier` — one that names either among its bases, through an alias, a module or a
class of the file that does, and any class of the file such a class names, a mixin
included — when it binds a name that base owns: by `def`, by assignment in the class body,
or by assignment on the instance a method receives. The refusal names the name, the base
and the line. What the base owns is read from the installed classes whenever the gate runs,
never kept as a list: every name `dir()` shows of it, the engine's beneath it included, and
every attribute kanso's own classes set on `self`. What it leaves to the author is
`config_cls`, a modifier's `construct`, `evaluate` and `on_data`, the engine's `on_*`
handlers and the dunders. The rule is the same sized or not; under a sizing rule an
override is also a size knob no attribute scan could see. A binding made through another
object — a module-level function handed the strategy — is not one the scan follows. What the
base owns grows with kanso, private names included, and `CHANGELOG.md` does not announce every
name it adds. Stored bytes that bind a name a later kanso adds to the base — a card's or a
version's, which certification, composition, a replay and a stage run as stored — are not
scanned again there: a method of that name can raise where the harness reaches it, an attribute
of it is replaced, and nothing names the clash.

```
$ kanso research card demo_mr --desc "keep the close column index on self._close"
card       38fe6bc · discard · keep the close column index on self._close
metric     0.000000 ± 0.000000 · 0 trade(s)
cost       0.0s · 0.00 GB · trial 2
best       none yet
           strategy_integrity: fail — n_problems=1, problems=["line 16: '_close' belongs to KansoStrategy, and binding 'self._close' replaces it, so the harness would reach yours where it expects its own; rename yours — KansoStrategy owns every name it defines or sets, underscored or not"]
```

The same refusal reaches an operator before any run: `kanso hyp validate` refuses a
`hypotheses/<id>/strategy.py` that binds one (exit 3), `research begin` refuses a baseline
that does with the line named, and `kanso doctor`'s `base names` check lists every
hypothesis whose file does.

**The harness's sends are its own, and so are the methods it overrides.** A sleeve hands the
engine an order through the base's `submit_order`, `submit_order_list` and `modify_order`,
which record the intent, size, refuse an entry the book cannot fund and, in a book, refuse
what kanso did not send. Two kinds of name reach past them, and the gate refuses both, sized
or not. The base's private helpers that send an order as kanso's own — `_submitted`,
`_booked`, `_close` and every private method of the base that calls one of the three on
itself or on `super()`, or calls one that does — are refused when read off a strategy, with
the mark a book recognises kanso's order by (`_sending`) and the book's ledger
(`_book_ledger`); and so is what holds a strategy to its account's order rate — the bucket,
the tally, what spends them, and the lift only a stage's flatten calls (`RATE_MARKS`) — which a
strategy that reached it could send past the rate with or rewrite what its card counted. On a
class of the file that is not the harness's, the names are the author's own. And a method the engine defines and the base overrides — `submit_order`,
`modify_order`, `cancel_order`, the `handle_*` handlers and the rest — is refused when read
off anything but `self`, the instance a method receives, or `super()` with no arguments: off
the engine's class, as `Strategy.submit_order(self, order)`, or a two-argument
`super(KansoStrategy, self)`, it is the engine's own method, which records no intent and is
asked nothing. Both sets are read from the installed classes whenever the gate runs, never
kept as a list. The instance handed to a module-level function and called there is refused
as well, which is the price of seeing the rest.

**The bus and an order's events are the engine's.** On the message bus, under both the names
the engine gives it (`msgbus`, `_msgbus`), a strategy can send the execution engine a command
— a `SubmitOrder`, a `ModifyOrder` — or a fill, past every method of its own and a book's
check, and can take the book's handler off it; `apply` hands an order an event as if the
engine had applied it. The gate refuses both to every strategy, sized or not, `depth` or
not, and `apply` on any receiver, since which one is an order it cannot tell. Measured on
2026-10-18 in a book of one and alone, on a capital of 100,000: a buy of a million sent on the
bus bought it, a modify sent there and an `OrderUpdated` applied to a resting exit of 1,000 at
100 each sold 5,000 at 5.00, and an `OrderFilled` sent to `ExecEngine.process` was recorded as
a fill at a price no venue printed.

The gate refuses by spelling, and what it does not follow is a spelling. The engine's class
held under the name `self` — the first parameter of a
module-level function handed `Strategy` — reaches the engine's own `submit_order`. A module an
allowed leaf holds passes on its path: `from typing import operator` is the `operator` module,
`from dataclasses import inspect` the `inspect` module and `from nautilus_trader.model.data
import pickle` the `pickle` module.
Through those a string annotation is evaluated by what names nothing the gate denies:
`inspect.signature(f, eval_str=True)` on a stage, which imports the file with its annotations
as written.
On Python 3.14 a forward reference's `evaluate` evaluates its
string as `_evaluate` does, and is not denied, because a modifier's author writes a hook of
that name; a forward reference a generic holds, `typing.List["…"].__args__[0]`, reaches it
without naming `ForwardRef`. Nor does the gate see a model's class read off an instance:
`type(record)` of a period target's record, which a helper `kanso.nautilus.strategy` holds
builds, is `PeriodStop` under no name the gate denies. Nor a field's name that is no
identifier when it reaches `dataclass` another way than `__annotations__` written out: as a
key of the `__annotations__` mapping a `type()` call is handed in a string, or as the `name` of
a field `dataclasses.fields` hands back, set by hand, which a dataclass deriving from its class
reads; either ran what followed a comma in it at the first `==`.
A dotted read off an imported module is not followed:
`import nautilus_trader.model` binds the package `nautilus_trader`, through which
`nautilus_trader.execution` reads a package the allow-list refuses, and
`nautilus_trader.persistence.catalog` the engine's data catalog, which the engine has imported
by the time a strategy runs, `from nautilus_trader
import model` reaches `pickle` as `model.data.pickle`, and a module kept under another name
is read there unfollowed. A class or a function an allowed leaf takes from a module that is
not allowed passes with it: the engine's `resolve_path`, which `nautilus_trader.trading.config`
holds and which imports whatever path it is handed as a string, and the builtin `open`, which
numpy holds as `numpy.lib._datasource._open`. And numpy, allowed whole, opens a path or a URL
with `numpy.lib.npyio.DataSource`, maps a file with `numpy.lib.format.open_memmap` and loads a
shared library with `numpy.ctypeslib.load_library`, past the file functions the gate names,
and `numpy.f2py.crackfortran` evaluates a string it is handed.
numpy also opens a path with `numpy.lib._datasource.open` and
`numpy.ma.mrecords.fromtextfile`, starts a process with `numpy.f2py.run_main` and
`numpy.test()`, and runs f2py's command line when `numpy.f2py.__main__` is imported, which in a
card's child process ends the card as a `crash`. Each reaches what the gate refuses when it is
spelt directly. A strategy that gets past the gate that way meets only the run-time checks,
which a sleeve run alone does not have and a book has for the engine's own methods alone
(*Stages*).

The rule on the base's names reads only a top-level `class` statement it ties to the base: one
whose base it resolves — as itself, through an import alias, as a module's attribute, or
through a top-level class of the file that does — or one such a class names among its bases. So a class under an `if` or a `try`, one made in a function or by
`type()`, and one deriving from a base held under an assigned name (`Base = KansoStrategy`) or
read off another attribute may bind a name the base owns and pass. Nor does the gate refuse a
store on what a strategy imports: an assignment to an attribute of a module or a class it
imports from kanso — `harness.session_of = …` on `kanso.nautilus.strategy`, or
`Session.segment = property(…)` — passes, and changes what every sleeve in its process is
handed, a shared book's members and a stage's versions included. The harness's own rules read
New York time through `segment_of` and `minute_of`, which such a store does not move; the part
of the session a `period_stops` record names is read as `self.session` reads it, and moves with
it.

## Delivery

The engine delivers by `ts_init` — availability — and, at a tie, keeps the order the
series were loaded in. A sleeve that trades several instruments therefore used to handle
the first name against a book the later names had not yet moved, and a market submitted
into the second filled at its previous close.

**The venue holds every point the sleeve is handed.** A market point carries two instants,
and a tape can stamp them apart: `massive_quotes` and `massive_trades` take `ts_init` from the
consolidated tape and `ts_event` from the participant, a few hundred microseconds earlier, so
a point delivered after another can carry the earlier `ts_event`. The engine's top-of-book
venue ignores a quote or a print stamped before the last one it applied — it advances its
clock and matches the book it already held — while the sleeve is handed the point. Measured
on 85 sessions each of two Nasdaq names' quotes and lit prints, the venue ignored about 12 %
of the quotes and 53 % of the prints the sleeve saw: a resting buy that a later quote went
through never filled, and a market order sent on a quote the venue had ignored filled
against the book before it. Both of kanso's simulated venues — a card's, a certificate's, a
replay's on either path and a stage's — now empty that book first
(`kanso.nautilus.availability`), so the venue applies every quote and print at its
`ts_init`, as the sleeve is handed it. No point is copied or re-stamped, so the sleeve is
handed every point at the same `data_time` and the stream's digest is the same; what moves is
what the venue fills, and with it every order a sleeve sends because of a fill or of the
position one leaves. Every quote and print the venue applies is also there to be matched again
when a command lands, which is where the two code paths part (below). A tape that carries
prints reported long after they were struck moves the venue with them, as it already moved the
sleeve and the marks. A level-two book was never filtered this way and is
left alone. `kanso doctor` checks the engine's filter and the remedy as engine facts.

kanso batches a coincident grain — every bar at one `ts_init`, then every quote, then
every trade — into the venue before any author handler of that grain runs, and then runs
those handlers one at a time so each fill is visible to the next. `on_bar` of the first
instrument sees every instrument's last close for that instant; a fill against another
instrument of the instant is at that close. A limit placed in that handler sees only the
close, not the rest of the bar's range. An instant a name does not print is incomplete:
the silent leg still trades at the last price that was public, which is not lookahead.

**A book's changes of one instant are one batch.** The changes one instrument's book made at
one `ts_init` reach the venue and the sleeve as one `OrderBookDeltas`: the venue applies all
of them before it matches, and `on_order_book_deltas` is called once per instrument and
instant, with every change of it and the cache's book already past all of them. A change at
a time, as a book used to be delivered, called the author with the book half-moved — after
the old best offer's delete and before the new one's add — and the venue matched against
every state in between, so a resting buy could fill against an offer that existed only
between two changes of one instant (`kanso.nautilus.facts` measures both). A book handler is
never held, so no marker follows a batch, and under a `latency_ms` a command that comes due at
a change lands after the sleeve's handler for that change: the engine hands the batch to the
venue and the sleeve before it settles the commands due then, so the handler sees the order
sent, and the next point's handler sees it on the book — a print at the same instant, held
behind its marker, already sees it there. Both paths alike. Book changes of several instruments at one instant
are still handed over one instrument at a time: a book cohort is not a cross-section. A
strategy that counted its book calls counts instants now, and a
`best` struck on a book hypothesis before this is not comparable with a card after it.

**Whether a feed is marked is the hypothesis's.** It used to be read off the points: a stream
was marked when some instant held two points of one kind. A card read its window a day at a
time and a replay read it whole, so the two could decide differently, and a card cut finer
would have depended on where it was cut. A feed is now marked whenever its universe holds
more than one name or it requires prints, quotes or a book, and any other feed when some
instant of the chunk holds two points of a kind — which is why a card reads such a feed a day
at a time wherever it holds a point, never several days at once (Card). At zero latency a lone point is dispatched the same
marked or not. Under a `latency_ms`, a command that came due by a lone print or quote now
lands before the author's handler for it, as it always did for a point that shared its
instant: a modify sent on one quote with 20 ms to travel is answered before the handler of a
quote a second later runs. On real tick data this changes nothing — measured on two OKX
swaps over 82 days, no hour went by without a millisecond two prints shared, and 88–89 % of
prints shared theirs.

A live data client that polls several series independently must emit the same
per-`(ts_init, kind)` markers. A single marker at the end of a poll that covered more
than one instant would flush the first instant after later books had already moved.

**The simulated venue is settled where the research path settles it.** The research
engine settles every venue after every point, the markers included, so under a stated
latency (`costs.latency_ms`) a command that came due by a held point lands before the
marker hands that point to the author. The node's venue sees no marker through its own
market subscription and used to land it on the next point it saw, after the flush — so a
sleeve that sold on the first print it handled while long sold a print later on the node
than on the engine, and an operator's `parity_replay` of a level-two book hypothesis under
20 ms failed the same way, on the instant of one intent, with every earlier intent agreed and
the node's instant the later. Both of kanso's simulated venues — a replay's and a stage's — now settle at each
marker, above the sleeve. A change to the book also stamps `data_time`, and so what a
sleeve sends from `on_order_book_deltas`, with its own `ts_event`, where it used to carry
the last print's, which for a sleeve that holds only the book was no instant at all; a
book intent is compared on the change it was decided on, and `kanso replay parity` holds
at a tolerance of zero for book data too.

**A limit that rests is filled by the venue's rule.** A limit order that was not marketable
when it was placed waits on the book, and a later point that reaches its price fills it at
that price, as a maker. Whether *reaching* is enough is the venue model's `limit_fill`
(`docs/workspace.md`): under `touch`, the engine's own rule and the default for a hypothesis
that does not hold quotes and prints at tick resolution — one that asks every name for both,
none for bars and nothing for a book, resolves to `print_through` — a bar whose low is a buy's
price fills it; under `through` the low has to go under it, a sell's high over it,
a print past it. Under `print_through` a print past it fills it, by that print's own size, and a
print at it once the size ahead of it there has traded; a print its terms mark not lit fills it
neither way, and a taker fills on the quote rather than on a print (below). On a bar the venue
walks the open, the high, the low and the close as prints in turn, so a bar that only touched the level
at its low fills a resting buy at the limit under `touch` and leaves it resting under
`through`; on a quote the engine asks the rule only when the order's own side of the book is
at the price, so an ask falling to a resting buy fills it under either. Both code paths build their venue from the same configuration, so a
card and a stage apply the same rule, and the rule draws no random number, so they apply it
the same way every time. Under `touch` and `through` they part where a command lands — for any
instrument, on any venue, sent from any handler, at any latency, zero included: the research engine then matches every
resting order again against its book as it stands, and the node's venue matches an instrument's
orders again only at that instrument's next point. So a quote whose far side sits at or through
a resting order's price, or a print there — a print stands as both sides of the book until the
next quote — can fill that order on the research path alone, a first time for an order just
sent and again for one it has filled already. `kanso replay parity` compares intents, so it
calls such runs identical while no intent moves. A sleeve that acts on its fills can then send
different orders on the two paths, and `kanso replay parity` fails. Since v0.15.0 applies the
quotes and prints the venue used to skip, that happens more often, so a subject that passed
parity on 0.14.0 can fail it: on 60 seeded tapes
of a sleeve sending entries, exits and cancels with no latency, 29 failed at a tolerance of
zero where 14 had.

**How much a point fills depends on where it lands.** A print *at* a resting order's price fills
it by the print's own size and no more, so the honesty of that fill is the honesty of the print:
an exchange's own executions, one per print, fill a resting order as that exchange would; a
consolidated or merged tape fills it with size the book never showed it (`docs/workspace.md`,
`limit_fill`). A quote whose far side sits at the price fills it by the size shown, and again at
every quote that shows it. **A print or a quote *beyond* the price fills all that is left of the
order** — a print, in the match it triggers, only from the side that can trade with it, as the
next paragraph says — at its price, whatever its own size: the engine's top-of-book venue
assumes that a market which moved through a limit had the size to fill it. A buy of 445 resting
at 9.62 and met by one print of 89 at 9.59 fills 89 and then 356; under `through` every fill a
print makes is such a fill. Measured on 2026-10-09 over lit prints of two Nasdaq names and no
quotes, a buy and a sell of 445 re-posted a tick from the last print every five seconds: 19–36 %
of what the venue filled was beyond what the prints' own sizes allowed (7 % two ticks away,
re-posted every minute). Each of these is a statement about one order. With several resting, a
point is credited to each order it fills, not shared among them: a quote at a price fills every
order resting there by the size it shows, and a print at it does the same under `touch`, so a
run resting several orders at one price is credited that point several times; and a point beyond
several fills all that is left of the best-priced and nothing of an order resting at a worse
price, even one it also went through. So only an order alone at its price and no larger than the
points that reach it is filled as honestly as its prints; a larger one, or one resting beside
another at its price, is credited size the tape never showed. No setting of the engine's own
fill model fills such a point by its own size without withholding a repeated print; under
`touch` and `through` kanso leaves the engine's fill as it is, and under `print_through` a fill
model of kanso's own replaces it — a zero-quantity fill among the fills a fill model answers
ends the engine's fill before it fills what is left whole, which `kanso doctor` checks (below).
A print also stands as the top of the book on both sides, at its price and size, until the next
quote: a market order sent on it fills that size at the print's price and the rest one
increment worse. `kanso doctor` checks the fill by size at the price, the quote credited again,
the whole fill beyond it, two orders at one price each credited a point whole, a point beyond
two orders filling only the better-priced, the print standing as the book and why
`liquidity_consumption` stays off as engine facts.

**Under `print_through` a resting order fills on the lit prints that reach it once the size
ahead of it has traded, and a taker fills on the quote in force.** The venue's fill model is
kanso's own there (`kanso.nautilus.tape`): the matching engine asks it for the fills of every
order it has matched, and a venue module tells it before each point which point is in hand,
which orders rested before a print and at what price, and the last quote. So a quote never fills
a resting order; a print through it fills it once, by the print's own size shared with the other
orders it reaches, in price priority and then time at the price — the size the tape shows
traded there — or, under `print_through_whole`, for all that is left; a print at its price fills
it by what of the print is left past the size estimated ahead of it there, which starts as what
the quote showed at the price when the order took its place — nothing for an order inside the
spread, unknown for one behind the touch — and falls with every print at the price, with every
quote that shows less there, taking a size cancelled there from behind the order first, and to
nothing once the price trades through; and a print the venue applied before the order landed,
before a modify moved it to its price, or whose terms mark it not lit — off-exchange, an odd
lot, late, out of sequence (`print_terms`, `docs/workspace.md`) — fills nothing and moves no
queue. A taker takes what the quote in force shows less what the venue's takers took from it —
the sleeve's own, and on a stage or in a book, which share one venue, every version's or
member's — so clips sent into one quote share its size. A
taker fills at the touch of the last quote, up to the size it shows and never past its own limit, not at a print standing as the
book — and a print that trades strictly outside that quote ends it: until the next quote a
market order is refused for want of a market and a limit rests at its price, so a sleeve buying
on a print over the ask is not filled at an ask the market has left. A split restates the quote
a taker fills on, not the print the book may hold. Under a stated latency a command due by a
print's instant lands before the print. Measured on 2026-10-10 with the module, on five
sessions of MSTR, COIN, ETHA and BMNR quotes and lit prints at 20 ms, with a probe resting at
the touch and sending market orders: the venue matched an independent replay of the rule at
every one of 2,973,825 quotes and 348,086 prints, made no maker fill on a quote where `through`
had made 280 to 1,389 a session, and filled 4,455 of 4,456 market orders at the quote in force
when it landed — 133 of them, whose first point after their delay was a print, on the quote
before the first one at or after their delay, and 26 of those at another price, −6 to +5 ticks;
the other, on COIN, landed on a print outside the quote and was refused, where the first quote
at or after its delay would have filled it at the price of the quote before. Where a sleeve
sends no
cancel the venue's rule is built not to part the two code paths: the engine judges whether an order
is marketable from a bid and an ask of its own, which the research path's second match after a
command lands and a print with an aggressor leave apart on the two, but while a quote is in
force neither is outside it — the bid never under its bid, the ask never over its ask — so the
fill model, deciding from the quote, decides alike; and a resting order is credited only in a
print's own match. Measured on 2026-10-10 over seeded runs of two names sending entries,
market orders, modifies and orders from their fill handlers at 0, 20 and 30 ms: with no cancel
none of 5,400 parted reproducibly, where under `touch` 1,309 of 1,800 such runs parted. With
cancels the paths can still part: 56 of 7,200 such runs parted reproducibly, 54 of them on
tapes `touch` or `through` part too and two only under the print rules — one a cancel sent
behind a modify, one not traced — and a second generator, with a split, points stamped before
they reached the venue and cancels of one order, found five tapes only the print rules part,
and a third, adding IOC and FOK limits and empty sides, five more, one of them a tape whose
script sends no cancel, and 22 on which the two paths record one instant's fills in another
order, none traced. Nor is a node's fill always reproducible on a loaded machine: measured on
2026-10-10, of 12,600 seeded runs under the print rules as v0.15.0 shipped them, made 21
processes at a time, 37 whose fills parted between the two paths agreed when run again alone,
and two batches of the same 1,080 runs under `touch`, made nine at a time on the tree before
it, gave different node fills on six. What the node's fills depend on is not established;
`kanso replay parity` compares intents, so such a run moves its answer only where a sleeve
acts on its fills.

The simulated venue knows no short-sale restriction and no trading halt. A short taken on a
name down a tenth from its prior close fills at the bid, where the rule would let it rest only,
and a market order sent during a halt fills against the quote in force under `touch` and
`through`; the print rules refuse it once a print trades outside the quote. `massive_trades`
keeps neither a print's exchange nor its conditions; `massive_print_terms` keeps both beside each
print as `print_terms` (`docs/adapters.md`), which the venue reads for which prints may fill a
resting order and for nothing else, so no halt or reopening is told from the tape: a reopening
print, unlit where its terms are held, fills no resting order and ends nothing a halt would. A
sleeve that must not short into the restriction withholds shorts under a rule of its own from
the prior close.

In the match it triggers, a trade print reaches a resting order only from the side that can
trade with it: for that match the engine moves only the ask down for a seller's print and only
the bid up for a buyer's, so a buyer's print below a resting buy does not fill it there, while
a seller's print or one with no aggressor does. The print still stands as both sides of the
book, so once a command lands the research path, matching every resting order again (above),
fills a resting buy that a buyer's print went through, and fills all of it; the node's venue
does not. Under `print_through` neither does: the rule keeps the side a
print hit on every match. What side a print carries is therefore a fact about the data,
and a trade file that records none is loaded with no aggressor rather than a guessed one
(`csv_parquet`); a buyer's label on those prints used to leave every buy resting under them
unfilled.

**An order that joins a level waits behind what the level showed.** A hypothesis that
requires `book` loads the exchange's level-two changes beside its prints — one `book` point
per change to one level, as a market-by-order or market-by-price file spells it, or as the
OKX package's `okx_book` derives it from the exchange's daily archives — and both
venues keep a book from them with the engine's queue position on: a resting order that
joins a displayed level is filled only after the size shown ahead of it has traded through,
print by print, so joining the touch is as honest as improving it. Measured through the
runner and on both code paths: 500 shown on the bid, an order of 300 joining it, and eight
sellers' prints of 100 a second apart fill the order at the seventh, eighth and ninth prints;
the top-of-book venue a hypothesis without `book` gets fills the same order at the second,
third and fourth under `touch`, credited with what stood ahead of it, and under the print rules
at the seventh, eighth and ninth, as on the book, past the 500 the quote showed ahead of it —
though under `touch` a print or a quote beyond the order fills all of it, when it is the
best-priced order the point reaches. `kanso doctor` checks both engine facts.

**Under `depth` the strategy sees the book its account would, and the venue every change.**
Without the key a sleeve is handed each change to the book as the venue is. With it
(`docs/workspace.md`, `depth`) the harness keeps its own copy of each book — the cache's is
already past the change being handled when a handler runs — and hands the author two views of
it, from the same code on both paths. The depth view: at the first point published after
each multiple of `every_ms`, the top `levels` of each side as they stood at that instant,
as one `OrderBookDeltas` of the differences from the last view, stamped with the instant and
closed by `F_LAST`, handed only when it moved. Every change the harness holds when it does
so was published at or before the instant, because a change after it is itself a point
published after it and shows the view first. Level one: a `QuoteTick` of the best bid and
offer to `on_quote_tick` for every instant whose changes, all applied, moved the top —
handed at the change on a feed whose every instant is one change, and otherwise at the flush
marker after the instant's changes, so a top the instant passed through on its way is never
shown. Each call runs in the envelope every handler does: held cancels go out before it and
owed exits are asked for after it, and both still run once for every change the author is
not shown. An order sent from either is stamped with the instant shown and reaches the venue
`costs.latency_ms` after the point that carried the call; the data is not delayed again,
since the latency is the whole round trip. The harness keeps the book by the engine's own
level-two rules — an add or an update sets the level, a delete of a price not held does
nothing, a clear empties both sides — which `kanso doctor` checks, and a property test holds
its top levels and its best equal to the engine's `OrderBook` after any sequence of changes.

**The spread is charged where the price does not already carry it, read off each fill.** A
fill struck at the touch — a buy at or above the ask of the last quote its name had at or
before the fill, a sale at or below that quote's bid — carries the spread in its price, and
whatever its order walked past the touch, so the extraction charges it neither the
half-spread, under `spread: quotes` and `fixed_bps` alike, nor `slippage_bps`, and records it
as `touched`, so a cost model re-applied to it charges neither either. Every fill on a venue
that matches a level-two book — a hypothesis that requires `book` — is struck at that book, a
taker at its levels and a maker at its own, and is touched too. A fill struck at a print or a
bar's close inside the quote, or in a name with no quote before it, pays both. The rule is
the fill's and not the name's. A name fed bars beside its quotes fills an order in flight at
a bar's instant at the bar's close, since the engine walks every bar through the book as
prints and settles the venue after each point (measured: 10.00 against a quote of
9.99/10.01 at the same instant), and pays the half-spread on that fill when the close is
inside the quote, as there, and not on the ones its quotes made; a close at or beyond the
touch is a fill at the touch like any other, and pays neither. Under `touch` and `through` a taker that lands on the book a print left
fills at the print's price, and pays the half-spread when that is inside the quote and
nothing when the print hit the far side. A maker filled at its own price inside the quote — on
a print at or through it under the print rules, or on a print at it under `touch` — pays both unless
the model states a maker schedule (below). Of several quotes at one instant the one read is
the last the venue applied there. The quote a fill is read against is its name's last as
published, in the share count it was printed in. A split restates the venue's book but not that
quote, so on an ex-date a fill struck at the restated book before the split name quotes again
is compared with a quote in the old count: a sale after a reverse split, or a buy after a
forward one, then reads as inside the quote and pays the half-spread and `slippage_bps`. The
harness reads the same quote: the engine hands a sleeve
a fill before the point the venue made it on, so a fill a quote made arrives against the
quote before, and the harness strikes it again when its own quote is delivered and books the
difference, which keeps `self.balance` equal to the equity the runner strikes. Under `spread:
quotes`, `fixed_bps` is the width a fill with no quote before it pays, and `hyp validate`
warns where a model that takes its spread from quotes states none over an instrument asked
for neither `quote` nor `book`, whose fills are then charged no spread (`docs/workspace.md`). Measured before the first rule on a
quote of 9.99/10.01 with every other charge zero, under `touch` and `print_through`, sent on a
quote and on a print: a market buy filled at 10.01 and a market sell at 9.99, each charged
10 bp on top, so a flat round trip whose cost was one spread was booked at two, and a quoted
lane's taker edge read one spread a round trip below what its fills earned. Read per name, as
it was from 0.17 to 0.19, the rule charged a name fed bars beside its quotes the half-spread
on the fills its quotes made, a taker that landed on a print inside the quote nothing, and a
maker the touch rule credited at the bid nothing: on a $20 name quoted 5 bp wide, under the
shipped one basis point of slippage, a round trip of two such maker fills read +3.0 bp, the
spread earned less two basis points of slippage, where it reads −2.0 now. A screen's hurdle
charges a quoted follower neither, as a card does a fill at the touch. What a taker pays past
the touch on a quoted name is stated as `slippage_ticks`; `cost_scenario`'s `fixed_bps` and
`slippage_bps` are charged where the runner charges them and nowhere else. `cost_stress`
multiplies what each fill recorded, and a touched fill recorded no spread: on a quoted lane
whose model states no commission, no sale fee and no `slippage_ticks`, a touched fill records
nothing and no multiple moves it.

**A dated spread is read at the instant a fill's price was struck at.** Under `spread: dated`
(`docs/workspace.md`) a fill not struck at the touch pays half the width of the row its
instrument had in force on the New York date of its price, for the part of the session that
price covers: `pre`, `open` (the bars stamped 09:31 to 09:35), `rth` and `post`, read off the
New York clock a nanosecond before the price's stamp (`kanso.nautilus.clock.session_of`), so
the open is a cost window inside regular hours and a strategy's `self.session` keeps its four
segments. Which price a fill took is the venue's to say, and it is read off the venue: kanso's
venue keeps each name's last point as it applies it, at the point's own reference time — a
bar's close, a print's stamp — and each fill's when the execution engine applies it, before
the sleeve is handed it, by the fill's instrument and trade id, which both halves of a fill that
flips a position keep (`kanso.nautilus.struck`). The venue settles the commands due at an
instant after each point, so under a latency an order lands after the first point of the
instant it arrives at, and fills at its name's bar of that instant only where a bar of the
name was that point, at its last price before it otherwise; with none, an order sent once the
author is handed an instant's points fills at its name's price of that instant, and one a fill
handler sends while the venue is still applying them fills at what it has applied so far. The
extraction (`Marks.priced`) and the harness read that one record, so `self.balance` stays the
equity on every path: a card, a replay, and a stage, whose venue is handed every version's
series in an order of its own and, on a restart, its warmup sessions again — neither of which
a version's own view of the window shows. The rows reach the harness apart from the
configuration a strategy reads, and the reserve it sizes with reads every year's row, not the
one in force: each row is its year's median, in force from the year's first day.

**A fill that rested can be charged as one, and a sale pays its fees whoever filled it.** Every fill pays commission, once, in the runner's
extraction, and slippage and half the spread where its price does not carry the spread
(above) — unless the venue model states a maker's schedule, `maker_bps` of the notional and `maker_per_share` on each share, and the venue
reported the fill as a maker's, in which case it pays exactly that schedule and nothing else,
since a resting limit fills at its own price and the spread is what it earns. A negative
rate or per-share charge is a rebate. Each recorded fill says whether it was a maker's, so the charge
can be struck again from the record, and the harness books the same rate into
`self.balance` as it goes, which keeps the balance a sleeve sizes against equal to the
equity the runner strikes. A fill that took liquidity can be charged a tick as well:
`slippage_ticks` charges it that many of the instrument's own price increments on each share,
never past the limit its order carried and never on a maker's fill (`docs/workspace.md`), and
each recorded fill keeps the increment and that limit, so this charge too is struck again from
the record.

**An account takes orders at a rate, and the sleeve holds itself to it.** A broker counts every
order, modify and cancel a strategy sends and answers past its rate by refusing or by making
it wait; the simulated venue counts nothing, so a rule that re-posts on every move of the touch
would trade on its card at a rate no account takes and behave otherwise once it trades through
one. So the sleeve counts what it asks of the venue, on the data clock, on every path — an
order the engine's emulator holds when the strategy submits it, and its cancel when the
strategy sends it — and under a venue model that states `costs.orders_per_minute` takes tokens
for each command from a bucket of that many, refilled at that many a minute of the data clock
— one for a submit or a modify, and for a cancel the `requests_per_cancel` the broker's client
sends for one, which no resolved model lets exceed the rate (`docs/workspace.md`). The
engine's own risk engine throttles on its own clock — a test clock on one path, the wall on the
other — and is left unbounded on both for that reason; the account's rate is the sleeve's,
where both paths read the same instants. With no token available — the bucket holding fewer
tokens than the command costs, a list one for each of its orders, all or none, or, for an
entry or a modify, a cancel waiting for its tokens or an exit owed for want of a token waiting
for one — a command the account need not take is
dropped, and one it must take waits or, when kanso did not size it, refuses the card: **an
entry and a modify are dropped unsent and counted**, and the card runs on — an entry built by
`submit_entry` in every form, or one built by hand or by an overlay that opens, every order of
an entry's list with it, which `submit_entry` answers with `None`; a modify whichever order it
moves, which stays as it was — so the card measures the entries the rate let through, and its
digest carries how many it dropped (`refused_submits`, `refused_modifies`), which reaches the
proposer beside its trades. An order built by hand opens when it opens or grows the position
the sleeve's market orders in flight and the exits the rate owes it at market — for want of a
token, or behind a cancel it deferred — leave, so the second leg of a flip — `submit_entry`'s,
or one built by hand behind an exit at market sent or so owed — is an entry, dropped, and not
owed as an exit. The bucket is asked for an entry `submit_entry` sizes, or one built by hand,
before it is sized or funded, so one past the rate is dropped and counted unsized and unfunded,
never refused for its size or its funding — a call kanso refuses whatever the rate, a quantity
given under a sizing rule or an order built by hand under one, is refused before the bucket is
asked — and the room and the funding are read only for one it lets through, as with no
rate stated. An order the engine was never handed, dropped so, is nothing to cancel or to move,
and its cancel or modify is no command. **An exit `submit_exit` sized is owed**, asked for again
as it was asked, and **a cancel is deferred**. **Any other exit is refused** — one the strategy
built itself, at market or at a limit in any time in force, a stop, an order of a list or a list
that closes, an overlay's leg or clip — as `order_rate`, the same refusal a sizing rule makes,
and the card is a `discard`
carrying a `sizing` gate with what was asked, when and what the bucket held: dropped, it would
leave open what the strategy asked to close, and owed, it would go as an order kanso built in
its place, which the strategy could neither cancel nor move. While a cancel waits for its
tokens, or an exit owed for want of a token waits for one, no entry or modify takes one, so
entries do not starve a cancel that spends two requests, nor a view's handler under `depth` an
owed exit, and an exit takes one the bucket holds all the same — so exits asked for on every
point can keep a cancel waiting, the order it would cancel free to fill meanwhile. A cancel
whose order has closed waits for nothing, and the exit owed behind a deferred cancel is asked
for again as soon as the cancel goes, before the handler of its point: with no latency stated
the order the cancel takes out is spent then, so the exit goes, or is owed for a token, ahead of
any entry that handler sends; under a latency it stays owed behind the cancel in flight, as with
no rate stated. An owed exit and a deferred cancel are what the
account would have let through later, but a sleeve acts only on points, and the venue matches a
point before any handler of it runs: they go on a later point, after it is matched, so one that
waits over a session's close goes on the next session's first point or later, where the order a
deferred cancel was meant for can still fill. It is not a charge, so it is not struck again
from a record: it decides which orders a run sends, as `latency_ms` decides when they land, and
every card records how many it sent, how many it dropped and how many in its busiest 60 s
whether or not a rate is stated (Card, above). A stage node runs the same code, so it drops the
same entries and runs on rather than halting. Both paths count a command where the strategy
decides to send it, so under a stated rate, where what one path spent decides what it may send
next, `kanso replay parity` judges the counts, the dropped among them, beside the orders; with
no rate stated it judges the orders alone, as it did before kanso counted.

**Two grains in one run.** An overlay researched at a finer grain than its host loads both —
for the combined run and the host-alone run alike, so the difference between them is the
overlay. Every grain loaded reaches the venue whether or not the sleeve subscribes it, and
the exchange matches against the finest bar type it has seen for an instrument. So inside
such a run the host's market orders fill at the last print of the finer grain, not at the
close its own bar just delivered — on the soxpair catalog, a daily bar stamped 04:00 UTC
fills at the previous session's last after-hours print, four hours earlier at the median —
and a coarser bar on a day the finer grain is silent does not move the book at all. The
host's own certificate and its combined baseline are therefore different numbers by
construction, and a composed version that carries such an overlay is measured and deployed
under both grains, so a stage sees what composition measured.

**A point's session is the New York minute it covers.** A `strategy.py` may not import
`zoneinfo`, so the harness hands a sleeve New York time as values (a strategy can still reach
the zone past them by spellings the gate does not follow — `splits.ZoneInfo("America/New_York")`
through the `splits` that `kanso.nautilus.strategy` binds, and
`unix_nanos_to_dt(self.data_time).tz_convert("America/New_York")` through the allowed
`nautilus_trader.core.datetime` — so reading the session from `self.session` rather than from a
daylight-saving rule of its own is asked of a strategy and not enforced): `self.session` is the
`segment` —
`pre` from 04:00, `rth` from 09:30 to 16:00, `post` to 20:00 and `overnight` otherwise — the
New York `day` and the `minute` of that day of the instant a nanosecond before `data_time`.
kanso stamps a bar at its close, so that is the last minute the bar covers, whatever its
size. Of one-minute bars, the bar stamped 09:30 is the pre-market's last, minute 569; the one
stamped 09:31 is the first regular bar, minute 570; the one stamped 16:00 is the last regular
bar, minute 959. A quote or a print stamped at 09:30:00 exactly reads as the instant before
the open, and a daily bar stamped at the next New York midnight as minute 1439 of its
session's date. `data_time` is the reference time of the point being handled, so a point
published after it reads the minute it describes and not the one its handler runs in: a close
stamped 16:00 and published at 16:15 reads `rth`, minute 959, and an order sent on it goes in
during the post-market. Daylight saving moves the segments with the market, and no calendar
stands behind them: a day the market was closed has segments like any other, and a day that
closed early is `rth` to 16:00. It is a function of `data_time` alone, read off one clock in
the package (`kanso.nautilus.clock`), so a card, a certificate, a replay and a stage read it
alike. The shared book's regular-hours rule reads the same clock at the instant it places an
entry, not the minute before it, so the two part at the edges of regular hours: an entry sent
on the bar stamped 09:30, which a sleeve reads as `pre`, is placed in regular hours, and one
sent on the bar stamped 16:00, which it reads as `rth`, is placed outside them and refused
there while the book's leverage outside regular hours is unset (`outside_rth_unset`). An
attached construct's `KansoModifier` has no `session`: in `evaluate` or `on_data` it reads
its host's as `session_of(ctx.ts_event)`, which `kanso.nautilus.strategy` hands it.
`session` is a name the sleeve's base class owns (*The embargo*, above): a sleeve's
`strategy.py` written before it existed that binds `session` — `self.session = …`, `def
session` or `session = …` in the class body — is refused by `strategy_integrity` once its
workspace runs a kanso that has it, and `kanso doctor`'s `base names` check names it; rename
yours. Of a card's or a version's stored bytes, kanso scans again only those a research run
begins from, at its baseline, and those a sleeve book holds, which `kanso book card` scans as
the book's `strategy_integrity` and runs none of, and `kanso doctor`'s `base names` check reads only
`hypotheses/<id>/strategy.py`. Every other step runs them as they were stored: certification
(`kanso cert run`), composition (`kanso strat compose`, and the one that follows a passing
certificate), the measurement a deploy, a promotion or a demotion makes again of a version at
another share, a replay, a stage, and the research of a construct attached to a version,
which runs the host's bytes beside its own. So of the cards and versions made before it, one
that binds `session` ahead of the base's — a `def session` or a `session = …` in the sleeve's
own class body, or in a class before `KansoStrategy` in its method resolution order, such as
a mixin listed before it — keeps its own, which shadows the base's; and one that assigns
`self.session` with no binding ahead of the base's, one in a mixin listed after
`KansoStrategy` included, raises at that assignment, which stops the step that ran it. A
sleeve's research meets that raise only where the scan does not read the binding: the
baseline a run begins from is scanned, so a best that binds the name as the scan reads it —
`self.session = …` in a method, or a `def session` or a `session = …` in a class body — is
refused before it runs, naming the name, and one that assigns it another way, through
another name for `self` say, raises at its baseline, which refuses the run naming the
error. A hypothesis whose best binds it, or whose certification raised at it, ends its run
if one is active (`kanso research end ID`), renames the name in
`hypotheses/<id>/strategy.py`, and begins again with
`kanso research begin ID --from-workspace`, which starts from that file and clears the
hypothesis's `best`. A version that raises at it is retired (`kanso strat retire
STRATEGY@V`), and a construct researched on it is attached to another.

## Corporate actions

A split is a bookkeeping change: a thousand shares at four dollars become a hundred at
forty, and nothing is bought, sold or earned. kanso **applies** the action rather than
trading through it, because the alternative is reading a one-for-ten reverse split as a
905% return — and on a leveraged ETF that teaches the loop to buy an inverse fund the week
before one.

You declare the splits an equity has been through in its own definition, as
`override.info.splits` in `instruments.yaml` (`docs/workspace.md`). The **venue** applies
them: on the first market point stamped after the midnight that opens an ex-date where the
instrument trades (`info.timezone`, or UTC when it names none), and one call before that
point is matched against anything, the simulated exchange cancels every resting
order in that instrument, rescales every open position, and resyncs the portfolio index
behind the change. The cancel is the matching engine's own, applied at once whatever the
venue's latency and landing nothing else with it; an order still in flight to the venue is
not resting, and lands in the old share count. A split restates the book with one quote, and
the matching engine keeps a bid and an ask of its own that a side shown at size zero does not
move: measured on 2026-10-09, after a quote showing no ask, a one-for-ten reverse split left the
engine's ask at the old count's 10.01, and a buy resting at 99.00 filled there on a seller's
print at 99.90. A book no quote has set gains a quote, after which each print puts the side its
aggressor did not trade against back to that quote, so until a later point or a landing
command sets that side from the book a resting order can fill at a price nothing traded at
after the split.

It is the venue and not the strategy because a strategy is too late. A sleeve handles a
point only after the exchange has already matched against it, so a take-profit resting
above the market is filled at the restated price on the ex-date bar before any strategy
code runs — measured, 1,005 shares sold at fifty into a one-for-ten reverse split, a 40%
return on a bookkeeping change. Cancelling standing orders across a corporate action is
what a broker does anyway, which is why a deployment against a real broker loads none of
this. Both of kanso's simulated venues load the same module, so a backtest, a replay and a
paper stage apply a split at the same instant, and `kanso replay parity` compares the two
code paths across one at a tolerance of zero. Under a stated latency the two paths land a
command due at an instant at different points when that instant's first point is another
venue's: the research engine lands it behind that point, and the node's venue at its own
venue's next point after applying it, or at the instant's flush marker. Where that point
applies a split, a card fills the order in the old shares and a replay or a stage in the new
ones, and `kanso replay parity`, which compares intents, calls the two identical while their
equity parts.

The account is not repaired, and cannot be. `Position.avg_px_open` is read-only in the
engine and no adjustment rescales it, so from the closing fill onwards the engine's own
realised P&L — and every balance credited from it — is wrong by the ratio. kanso reads none
of those numbers, `strategy_integrity` denies them to a researched strategy, and the card's
numbers come from the fills and the adjustments instead.

The card's own numbers come out of that: the equity curve folds the quantity change in at
the ex-date, and a trade is measured in the shares it opened with — its size and `avg_open`
are what was actually bought, `avg_close` is what came back per opening share, and a split
itself produces no profit or loss. The shares a split leaves short of a whole lot are paid
out in cash, as an issuer pays them, at the last price in the old count — the close before
the ex-date: the venue writes the amount on the split's own adjustment, the extraction
books it into cash at the split and into the trade the position closes as, and the harness
books the same amount into `balance` when the venue announces the split, so the three read one
number. A position under one new lot is paid out whole and closes at the split. A trade's
size, average prices and profit match each split adjustment to the latest split of its name
effective at or before the print of the point that applied it, and replay the split ahead of
every fill of that instant. So two splits the venue applies at one point both read the later
split's ratio, and a fill the venue matched between a delayed point's print and its
publication, or at the split's instant before the split, is replayed after it; the equity
curve, `adjustments` and the fill path book each split at the instant the venue applied it.

No other cash moves with a corporate action: an ordinary dividend or a return of capital is not
credited to a position held through its ex-date, so a run on a dividend payer measures its
price return alone. A dividend reaches a sleeve only as the `corporate_action` point it is
handed in `on_data` when it was declared, and a split schedule holds no key but `ex_date` and
`ratio`.

**A period is read in the shares held at its end.** The catalog keeps every price as it was
published, in the share count of the instant it was printed at, so a period holding an
ex-date holds prices in two. The extraction divides each price of the split name printed
before a split by the split's ratio wherever the period's end holds the new count — the
period's low and high, which `maintenance_margin` values a holding at, and its last price,
which the equity curve marks it at — and the count in force at an end is the venue's: it
applies a split when a point of the name's own venue printed past the split's instant reaches
it, at the instant that point was published, and the runner books the split into what it
holds at that same instant, so the prices and the count at an end are read off one clock. It
is the clock of the whole feed the venue was handed: a stage version's and a book member's
marks are struck from their own points, and a stage-mate's or another member's print can be
the one that applied a split to their position, so their era is read off the stage's or the
book's feed, not their own — and off nothing else: a stage a halt ended still marks a version
over its whole view, but a point the node never released was never handed to the venue and
applies no split. A price of the split name printed in shares the venue has not yet split
into is read back into the shares it still holds. The run keeps each split it
applied to a held position (`adjustments`), and the path `intraday_drawdown` reads replays
them where the runner booked them.

The stage's end-of-window book — the open positions `monitor run` sums a stage's gross and net
exposure from — is not restated: each position is marked at the last price its name printed in
the window, as published, so a window that ends after a split its name has not printed since
values the restated shares at the old count's price.

**A window holding a split you have not declared is refused.** When the run's data carries a
`corporate_action` point of kind `split` whose ex-date falls inside the window, and the
instrument's definition schedules none — or schedules a different ratio — the run stops in
the parent process, before a card's child is spawned:

```
$ kanso research begin demo_mr --tag 20240101-1
error: DEMO.SIM: the window holds a split effective 2024-02-01 at a ratio of 0.1, and its definition schedules none
remedy: add the split to `info.splits` in this instrument's `override` in instruments.yaml, then re-resolve and re-snapshot
$ echo $?
2
```

How far that reaches depends on where a workspace's corporate actions came from. A dataset
whose points carry the instant each action was **announced** is snapshot-covered like any
other, and its splits reach this check. A source that serves only effective dates cannot
say when a split became knowable, so such a dataset declares no publication instant at all
and no snapshot will rely on it — which is the same refusal one step earlier, and is why
the shipped `massive_corporate_actions` loader marks any spec including splits `unknown`.
And a workspace that loads no corporate actions has told kanso nothing about its
instruments' history: kanso invents none, and the schedule on the definition is what makes
a window spanning one researchable at all.

## Certification, the plan and the certificate

Research produces a candidate. Certification decides whether it survives data it has never
seen.

**The plan comes first, and no default exists.** `kanso cert plan` asks the best model on
the register what would count as proof for *this* hypothesis: which gates, at which stage —
`cert`, `paper` or `live` — with which parameters chosen inside the ranges the toolbox
declares, and why. The planner is shown the hypothesis, its construct, the toolbox, what
data the workspace holds, the trial count and how many certificates the hypothesis's lineage
has already made that read the certification window its subject is certified on — its
best's, or the named card's where `cert run --sha` made the plan (*Hold-out looks* below).
It is **never** shown a card metric, a certificate — its verdict, its evidence or what it
certified — or the strategy source, so a plan cannot be tuned to the result it is about to
judge. kanso validates the plan against structural invariants — every required gate present,
every parameter inside its range, at least one gate at each of the three stages — and sends
the complaints back to the same model, then to the next tier up; a plan still invalid after
that fails the step. With no model configured there is nothing to fall back on and the step
exits 2. The required cert gates are `embargoed_window`, `publication_lag`,
`walk_forward_consistency` and `research_plateau`, the last two with every parameter set:
they read the research window alone and are judged at a stall before the certification window
is (below), so whether they run is not the planner's decision and how high their bars sit is.
The other two are held to being present, not to their parameters: `embargoed_window` planned
with no `min_fraction` and `publication_lag` with no `tolerance_s` each skip, and a skip
passes. A plan pinned without them is refused where it is read, as one without its correction
is.

**A gate the toolbox has retired is read as not named.** `parity_replay`, which replayed the
subject on both code paths over the certification window, was required of every plan until
this version and is no longer in the toolbox. A plan pinned before names it, and is neither
refused for it nor replanned — a replan would move `plan_version` and count another look at
the window — the rest of it is held to the toolbox as any plan is, and `cert run` records the
gate skipped with the reason, and a skip passes. The planner is not offered it, and a plan it
answers naming one is refused as naming a gate the toolbox does not hold.

**A search is corrected for, from its second draw.** Every objective has exactly one
deflation gate, the one whose library file `deflates` it — `deflated_sharpe` for the
Sharpes, `deflated_contribution` for the contributions, `deflated_edge` for the per-trade
edges, `deflated_skill` for a forecast's six `skill_*` objectives — and once the hypothesis's `n_trials`, every card it has, and the `prior_trials` its
family declares tried outside kanso reach two together, a plan includes it with its
threshold set: the subject a certificate judges is then the best of a
search, and nothing else in a plan prices that. A deflation gate named without its threshold
would skip, and a skip passes, so a bare one is refused like a missing one. The planner is
told so in the invariants and sent back when it forgets; how high the gate's bar sits is
still its answer, from a range whose floor is 0.9 — at 0.5, where the three ranges used to
start, a best with no edge passed `deflated_edge` and `deflated_contribution` 45 to 56
percent of the time at 2, 50 and 500 trials, so a plan could satisfy the rule and price
almost nothing. A plan pinned before the second card or before a grid was declared, under a
threshold below the floor, or by a kanso that did not hold it to this, is refused where it is
read — by `cert plan` and by `cert run` — with the way out:

```
$ kanso cert run demo_mr
error: the plan pinned for demo_mr is not one this kanso can run: gates: deflated_edge is the search correction for net_edge_bps, and a plan includes it once n_trials, every card of the hypothesis, and the prior_trials its family declares reach 2 together (they are 4)
remedy: run `kanso cert plan demo_mr --replan` to plan again
```

The requirement counts cards and the gate counts candidates and trials. `n_trials` is what a
certificate is stamped with, a baseline and a crash among it; the gate prices the
candidates, under every objective, as draws, and reads what a draw with no edge does from the
trials defined above. While fewer than two cards are candidates at all it skips, which passes — nothing has
yet been chosen over anything. A subject behind two candidates or more with fewer than two
trials of its objective is refused before anything runs (exit 2): that search has a spread
nobody can read, and a deflation that cannot read it skips. A grid the family declares
(`prior_trials`, *Card* above) joins the cards in the requirement and the candidates in the
gate and in this refusal, and never the trials, so the first card behind one is refused here
until a second is scored. It is where a re-pin to another
objective used to lead — the strategy the earlier search selected, carried across in the
workspace `strategy.py`, became the next run's baseline and its best, and was certified with
its correction skipping while the certificate was stamped with hundreds of cards:

```
$ kanso cert run demo_mr
error: demo_mr has 3 cards that ran and acted behind it and 1 of them scored under wf_contribution_bps, so deflated_contribution cannot read the spread of the search that selected this card: it prices the search from two cards in its units
remedy: research it further with `kanso research begin demo_mr` until two cards are scored under wf_contribution_bps
```

From the second trial on, the carried strategy is deflated by every candidate behind it, the
cards of the earlier objective among them — draws no row of its own objective holds, each
priced as one more draw of the rows' null where the stored series price the search, and among
the draws of the expected maximum where they do not. A daemon stall on such a
best does not certify it either, and the run goes on. The other route is `cert run --sha` of
a card scored under the objective before the re-pin: the plan was made for the objective
the hypothesis has now, and carries that one's correction, which skips on a number in other
units. A subject scored under an objective whose correction the pinned plan does not carry
with its threshold is refused (exit 2), naming the gate, once the search has two draws —
cards, and the settings a declared grid adds.

**An absolute objective's timing is told from its exposure, from the first plan.** A book long a
rising index some of the time scores a contribution or a Sharpe above zero whenever it is long,
whether or not it timed anything. So a cert gate can be declared `required_for` an objective,
as a card gate can, and `entry_timing` is, for `wf_contribution_bps` and `wf_sharpe_net`: every
plan for a hypothesis scored on one includes it with `max_p` set and does not exclude it, from
the first plan on, whatever the trial count (*`entry_timing`* below). Whether it is carried is
not the planner's decision; `max_p`, in `[0.01, 0.25]`, is. It is never one of a hypothesis's
card gates: `kanso classify` and `kanso hyp validate` ask a contribution for `edge_per_trade`
alone. A per-trade edge (`net_edge_bps`), a Sharpe already measured against a hold, a marginal
objective and an attached construct carry it only where the planner chooses — a sub-daily
certification window is often tens of sessions, whose few whole-session shifts cannot resolve a
small `p`. A plan pinned without it is refused where it is read, by `cert plan` and by `cert
run`, as one without its correction is. Here the demo, researched as `README.md` runs it and
planned by `kanso cert plan demo_mr` — a plan that carries `deflated_edge` and leaves
`deflated_sharpe` out, as a per-trade edge's does — has ended its run and been re-pinned to
`wf_sharpe_net` at a `1d` horizon; its plan is refused for both, the correction first (exit 3):

```
$ kanso cert plan demo_mr
error: the plan pinned for demo_mr is not one this kanso can run: gates: deflated_sharpe is the search correction for wf_sharpe_net, and a plan includes it once n_trials, every card of the hypothesis, and the prior_trials its family declares reach 2 together (they are 4); gates: entry_timing is required for wf_sharpe_net, its objective, and every plan for it includes the gate with every parameter set; excluded.deflated_sharpe: is the search correction for wf_sharpe_net, and a plan includes it once n_trials, every card of the hypothesis, and the prior_trials its family declares reach 2 together (they are 4), so it cannot be left out
remedy: run `kanso cert plan demo_mr --replan` to plan again
```

The `cert run --sha` route is closed the same way. A card scored on `wf_contribution_bps` or
`wf_sharpe_net` before a re-pin to an objective the gate does not guard is judged on its own
objective, so a plan made for the new one, which rightly leaves the gate out, is refused for it
(exit 2), naming the gate, at any number of cards, with certifying the best as the remedy.

**A forecast's skill is tested on its hold-out, from the first plan.** A skill's search
correction reads the research window; nothing in it says the skill is there on the window the
certificate is judged on. So `holdout_skill` is declared `required_for` all six `skill_*`
objectives, and every plan for a forecast includes it with `max_p` set — refused by the planner's
own check, and again by `cert plan` and `cert run` on a plan already pinned, with `kanso cert
plan ID --replan` as the way out — while `max_p`, in `[0.001, 0.1]`, is the planner's. It reads
the certification window's answers and the reference they are scored against, takes the atom
`z` — at each scored origin the mean over the horizons of the loss differential against the
strongest naive over that naive's window loss, a Diebold–Mariano reading, never the linearised
atom a deflation resamples, which passes more noise on a short window — and judges it by the
worst of a ladder of p's: a Newey–West p at each lag of the skill's ladder and a stationary
bootstrap-t p at blocks of the cube root of the origins, twice and four times it, every entry
widened for persistence (`kanso.criteria.calibration`). It passes where that p is at most
`max_p / m`, `m` the `size` of the forecast `family` the hypothesis declares and one where it
declares none: a family's forecasts share one level on one hold-out, and how many questions it
asks is the operator's statement. Over 150 to 250 hold-out origins at horizons one to five,
through the gate, forecasters no better than their naive passed 3.1% of 1,000 windows at a
`max_p` of 0.05 and 0.8% over a family of five, judged at 0.01. Its p is never under a
thousandth, the smallest its bootstrap of 999 draws reads, recorded as `min_attainable_p`, so a
`max_p` under a thousandth of the family's size would fail every forecaster as if none had
skill, and spend a look doing it: the planner is told so, and a plan naming one is sent back,
or refused pinned (exit 3, `kanso cert plan ID --replan`), naming the smallest `max_p` the
family admits — `0.005` for a family of five, and none in the range past a family of a
hundred. It judges at its level at every look the lineage takes at the window
(`kanso.certify.looks`), and nothing strikes a bound across the looks from it. A card gate,
`horizon_floor`, holds each horizon's skill to a floor where the classifier names it or you
require it.

**A stall certifies only a best whose research gates pass on research data.** Seven cert gates
say `reads: research` in their library files: the four corrections — `deflated_skill`, which
judges a forecast's best alone, among them — `walk_forward_consistency`,
`overfit_probability` and `research_plateau`. Each reads the research window's runs, the trials
and the measurements their cards kept, and nothing of the certification window — `tests/criteria/test_library.py` judges every one of them on a context
whose certification slots hold an unrelated run and holds it to the same verdict — and a
certificate is the conjunction of the gates that judged, so a best one of them refuses on
research data fails its certificate whatever the certification window shows — the reason a best
at or below zero is not certified at a stall either. Reading the window then buys a verdict
already known, and every read of it is one more look at the one sample research never saw. So
the research gates are judged first, in a fixed order: the plan's correction, then the others in
the plan's order, then `research_plateau` last, since it alone costs backtests — two of the
research window for every parameter it moves.

At a stall the plan is made in the lane, and the correction and the folds judged at the
planner's values on the measurement the best's newest card kept — by each gate's own
`evaluate`, on the context certification builds for it, with that research run in every run's
place — and `overfit_probability`, where the plan carries it, on the trials' stored
measurements, running nothing, so the plateau is recorded as left to the child. A plan that
carries no correction yet says so and goes on to the folds. A card measured under another `[research]
folds`, `return_period` or capital, or another criteria version, or one that kept no
measurement, is no reading of the arithmetic certification would use: the lane judges no gate
that reads it. `overfit_probability` reads none of those settings — the trials' stored
measurements on the card's grid, which the child reads too — so the lane judges it on a card
measured under other settings all the same, and a selection it refuses there starts no child.
It holds each trial to the capital, currency and venue model that card was struck under, not to
the file's: a best carded before an edit to `[research] capital` is ranked among the trials
struck at its own capital, and the cards after the edit, which stalled it, are no rows beside
it.
The settings are read from `kanso.toml` as it stands at the stall, as the certification child
reads them, not as the lane read them when it started, so one edited under a running daemon is
the one both judge by. A card the lane cannot read judges nothing either, and goes to the child,
which judges on the research run it makes — `overfit_probability`, which reads the stored
measurements there too, judging nothing where the best's own cannot be read. Nor does the lane judge on a snapshot that cannot support a claim, where
certification judges no research gate and whose failing certificate is how that snapshot
reaches the operator, so a stall on one is never spared. Whatever the lane read, the
certification child it starts runs the research window first and judges every research gate on
it before it reads the certification window — the plateau's backtests made only once every
cheaper one has passed — and stops at the first that refuses; on a snapshot that cannot support
a claim it runs neither window, and the failing certificate it writes is recorded beside a
precheck that judged nothing and says why. A refusal in either place spares the stall — no
certification window read, no certificate, no look, no failure counted toward `n_fail`, the
hypothesis back in the queue at −1, or −3 while parked (`[research] park_after_stalls`) — and
the `stalled` event records the precheck, every
reading under `gates` (`docs/cli.md`). A gate that judged nothing spares nothing: a plan carries
no correction before the search's second draw, card or declared setting, and a gate that skips
on the research run would skip in the certificate too. A certificate the child goes on to write
records each research gate as the child read it, never judged again: a card another lane records
while the certification window runs moves nothing in it, and each of the plateau's backtests is
paid once in that certification. A stall the child spares on the plateau writes no certificate,
so its best stays certifiable, and every later stall of the same best starts a child that runs
the research window and its moves again, to the same refusal.
`cert run` by hand is never spared: every research gate is judged, the plateau's backtests are
not made once another has refused (the certificate says so), and the certification window is
read regardless. A stall that would certify under a pinned plan this kanso cannot run is not
recorded: the refusal is raised before the `stalled` event is written, so
`reseed_after_stalls`, `explore_after_stalls` and `park_after_stalls` do not count it, and the
lane records `lane_failed`, naming `kanso cert plan ID --replan`, at every such stall until the
plan is made again. A stall that would not certify is recorded whatever plan is pinned: one
with no best scored above zero, one whose best a certificate already judged under its pin, the
pinned plan and the installed engine, and one whose search cannot be priced yet.

The lane's reading is the certificate's exactly — measured on the research suite's
synthetic workspace, a card the loop itself measured, the probability, the resampled null's
rows, block and seed and the bar they strike, and the trial counts agree to the last bit —
where that null decides and where it clears, since its draws are seeded from the rows — and so do the folds — wherever nothing moved between
the card and the stall that those guards cannot see. Several things can, and these are the ones
known. A run upgraded mid-way to a build that changed how a return is struck is carded by both
builds under one criteria version, since an edit between two builds of one version moves no
criteria digest; and a criteria version names no engine, so a patch of the engine within
the supported range moves a return under the same one. Certification resolves inputs afresh
instead of reading them off the card — the warmup prefix, from the catalog as it stands,
which a `kanso data load` adding a session inside the lookback moves, and an attached
construct's budget and grains, from its host's registration as it stands. And the trials
are counted when each reading is made, so a card another lane records, of a hypothesis this
one derives from, between the lane's reading and the child's moves the search they price. In
those cases a stall the lane lets through is judged again by the child on the run it makes,
which is the certificate's own, and a stall the lane spares is spared on the card's reading.

The plan is pinned. It changes only through `cert plan --replan`, which re-runs the planner
on the same closed inputs and mints the next `plan_version`.

**`cert plan` states what the windows can resolve.** Beside the plan it prints a `power` line
for the hypothesis's best card: the research estimate and its error, the error the
certification window is expected to carry — the research error scaled by the root of the
ratio of the two windows' lengths, since periods and trades arrive at research's rate — the
true value a one-sided five-percent test on that window detects four times in five, 2.49 of
those errors, and the probability that `embargoed_window` passes if the truth is the
research estimate and if it is zero, against its bar of `max(0, min_fraction × research)`.
The first probability is optimistic by however much selection inflated the estimate; the
second is the gate's false-pass rate on no edge at all, before any deflation. None of it is
shown to the planner, which plans blind to every result; it is computed after the plan is
pinned, for you, from the metric and error the best card recorded, and a certificate
records the same statement from the research window it runs again. For a card this kanso
measured the two agree; a card kept before 0.17 recorded the spread of its fold means as its
error, and until research keeps a new best the plan's line is struck from that. An error of
zero — every trade in one period, or one period in the window — is no dispersion to work
from, and nothing is stated: the plan says so on its `power` line, and the certificate
carries no `power`.

**A paper window is chosen against the certification window, and `cert plan` says so when it
is not.** The paper gate compares the objective a stage realises against a band struck for the
paper window's own length from what composition measured over the *certification* window —
the value's error and the paper window's, together (*Promotion and demotion*). A version
behaving as certified lands inside it about nine times in ten at any length that strikes one,
but a short window widens the band until a version that has stopped working lands inside it too:
a fortnight against a year strikes a band about five times as wide as the certification
value's own. So under a tenth of the certification window the command warns — with the two
spans and how much wider the band is — while pinning the plan anyway. The plan is the
planner's and the windows are yours; the warning is all kanso has to say about the pair, and a
short paper window you meant is a short paper window you get.

```
$ kanso cert plan demo_mr                 # the gates, the exclusions and the last two lines are elided
power      resolves 4.202 at 80% · se 1.69 on the certification window from research's 9.987 ± 1.065 · embargoed_window passes 1.00 at the research estimate, 0.00 at zero
forward    forward_holdout first judges after about 4 days (5 periods of 1d) at resolve 1, from research's estimate · se 1.065 after a year
warning    paper window 5d against a 145d certification window · the paper band is about 5x as wide as the certification value's own, so a version that has lost its edge can land inside it · raise min_duration or horizon_mult
```

**A certificate is immutable, and that is what makes it evidence.** It records one
evaluation of one `strategy_sha`, on one data snapshot, under one plan version, on one
engine version — every gate with the numbers it decided on, or the reason it judged nothing.

```
$ kanso cert run demo_mr
verdict    demo_mr · f729a53 · pass
gates      7 judged · 7 pass · 0 fail · 0 skipped
           pass  embargoed_window          certification=10.14987087722001, min_fraction=0.5, objective=net_edge_bps, research=9.986729903397118
           pass  publication_lag           n_datasets=1, published_too_early=[], tolerance_s=0.0, unknown=[]
           pass  walk_forward_consistency  folds=[9.125628298744713, 11.861214496587886, 11.581928536689706, 7.3781482815661645], min_positive_folds=3, objective=net_edge_bps, positive_folds=4
           pass  research_plateau          dropped=[], floor=2.4966824758492794, keep_fraction=0.25, n_backtests=8, n_fields=4, objective=net_edge_bps, perturb_pct=10.0, perturbations=[{'field': 'entry_z', 'direction': 'up', 'value': 2.2, 'metric': 11.416982463589926}, {'field': 'entry_z', 'direction': 'down', 'value': 1.8, 'metric': 8.965624926453094}, {'field': 'exit_z', 'direction': 'up', 'value': 0.55, 'metric': 9.267995951345217}, {'field': 'exit_z', 'direction': 'down', 'value': 0.45, 'metric': 10.436990288278363}, {'field': 'lookback', 'direction': 'up', 'value': 66, 'metric': 11.539589326698463}, {'field': 'lookback', 'direction': 'down', 'value': 54, 'metric': 8.807022144637795}, {'field': 'notional', 'direction': 'up', 'value': 11000.0, 'metric': 9.986729903397102}, {'field': 'notional', 'direction': 'down', 'value': 9000.0, 'metric': 9.98672990339708}], unperturbed=9.986729903397118
           pass  cost_stress               metric_a=5.146082462397, metric_b=0.14229404757398897, mult_a=2.0, mult_b=3.0, objective=net_edge_bps
           pass  bootstrap                 drawn_from=105, limit_pct=15.0, mdd_p95=0.36279330750000277, n=1000, objective=net_edge_bps, objective_ci90=[7.7637008358315, 12.235547163365215], resampled=sessions, statistic=edge_bps
           pass  deflated_edge             bar_bps=2.0079178823818356, block=7, edge_bps=9.986729903397118, effective_periods=223.16813530832218, excluded={'unmeasured': 0, 'other_objective': 0, 'off_grid': 0, 'other_reading': 0, 'unreadable': 0}, family_wise=0.050000000000000044, level=0.95, method=reality_check, min_probability=0.95, prior_trials=0, probability=1.0, reading_share=1.0, readings=1, resamples=999, rows=2, scored_trials=2, seed=2ba8827bc689baa5, standard_error_bps=1.0651735278786558, stored_probability=1.0, subject_row=0, t=9.37568353138307, tail=65, trades=1003, trials=2, unstored=0, unstored_probability=1.0, widest=1.0115457240153072
objective  net_edge_bps 10.149871 ± 1.322442
power      resolves 4.202 at 80% · se 1.69 on the certification window from research's 9.987 ± 1.065 · embargoed_window passes 1.00 at the research estimate, 0.00 at zero
per trade  net 10.16 bp ± 1.319 by session (t 7.7) · 425 trade(s) on 105 session(s)
hold-out   look 1 of 2025-01-06..2025-05-30 by demo_mr
pins       engine 1.231.0 · plan 1 · snapshot 4592f8c0dbed3f78ec2f9278f239c5ca080abf029a69553e9c2a8212c394a062 · trial 4
written    /…/certificates/demo_mr/f729a53-h860b93a-4-p1-e1.231.0.yaml
source     /…/certificates/demo_mr/f729a53.py
next       kanso cert show demo_mr
```

**The certificate's `objective` is measured the way a card's metric is**, and so is the
`certification` number `embargoed_window` records: the hypothesis's objective over the
certification window cut into the workspace's `[research] folds` calendar folds, reported as
the mean of the folds `±` the error of that mean read off the window's per-period or
per-trade series. It is not the mean of the window's sessions, and on a short window the two differ.
Five sessions, Monday to Friday, in four folds are four spans of a day and a quarter; a
session's period ends at its last event, and sessions that end after 18:00 UTC, as a US
equity session does, put Thursday and Friday together in the last fold, each at half the
weight of Monday, Tuesday or Wednesday. Sessions earning 10, 20, 30, 40 and 50 bp of the
capital average 30 bp; the certificate records `(10 + 20 + 30 + 45) / 4 = 26.25`. The same
bytes run in process return those five sessions exactly; the arithmetic is what differs.
Which sessions share a fold follows from the hour the periods end — a daily bar published
at 16:00 UTC puts Wednesday with Thursday instead — and the error weighs each fold's mean by
the sessions it holds, the window's dispersion over each fold's count. A fold that holds no
period at all scores zero, and adds nothing to the error: Monday to Sunday in four folds
leaves the last, from Saturday morning on, empty, and the week above is certified at
`(10 + 25 + 45 + 0) / 4 = 20`. Only a window whose folds hold the same number of sessions
each is certified at its mean per session.

**A certificate also records its window's net per trade** (`net_per_trade`), struck from the
certification run its gates judged and never from a second run of the window: the mean net
profit per closed trade in basis points of the position each opened, costs applied once by
the runner — the per-trade edge `edge_per_trade` reads, over the window as one fold — with
its error clustered by session, so a session's clips that move together count once whatever
the hypothesis's return period, `net_t`, the value over that error, and how many sessions
and trades it was struck over. `cert run` and `cert show` print it on a `per trade` line
after `power`, and a window that closed no trade records none. It is what a book ranks its
members by (*Stages*); a certificate written before kanso recorded it carries none, which a
book ranks after every member that does.

Certifying the same bytes again under the same plan **and** the same engine is refused:

```
$ kanso cert run demo_mr --json
{
  "error": "demo_mr already certified f729a53 under plan version 1 and nautilus_trader 1.231.0 on 2026-09-06T01:02:36.258656+00:00; a certificate is immutable",
  "code": 2,
  "remedy": "research a better strategy, replan, or upgrade the engine"
}
```

A subject whose hypothesis declares a `benchmark` is certified against a hold of its first
leg over each window — two more runs of the one runner, from the subject's own request for
that window with the strategy replaced — and every gate that measures the objective reads the
certification hold beside the certification run and the research hold beside the research
run. `param_plateau` and `research_plateau` move the subject's parameters and re-run the
subject alone: the hold it is differenced against stays the one it was measured against, the
certification hold for the first and the research hold for the second.

`latency_stress` asks whether the result survives a slower route than it was measured on.
A venue model states one `latency_ms`, and every fill a run has was decided under it — an
order lands that long after the point that sent it, against the book as it then stands —
so the number is a property of that latency, and a cost re-applied to recorded fills cannot
ask the question: a slower route changes *which* fills a run has. The gate runs the subject
again over the certification window at `mult_a` and `mult_b` times the stated latency, the
strategy as it was and only the venue model's `latency_ms` replaced, and holds each run to
`keep_fraction` of the unstressed objective. Measured on the demo's daily saw-tooth, where
an order sent on a bar fills at that bar's close with no latency and a bar later under 20
ms: the two-close reverter that buys the trough exactly at zero latency earned 2,487 over
the certification window and lost 13 under 20 ms, and a one-close rule early by a bar did
the reverse — a route a bar long moves a daily rule by a whole step. A hypothesis that
states no latency has no route to slow and the gate skips, saying so; like the plateau, it
fails an unstressed objective at or below zero before any run is made, is judged after
every cheap verdict, and is spared when `embargoed_window` has refused the subject. A
hypothesis at tick resolution is refused a latency of zero where a run begins — at `hyp
validate`, `hyp add` and `research begin` (`docs/workspace.md`) — so a lane begun under that
rule states one. `cert plan` and `cert run` do not check it again: the gate reads the latency
recorded on the card it judges, and a card recorded at zero — from a run begun before the
rule, or one that went on past an upgrade — is skipped as any latency of zero is.

`book_correlation` judges nothing in this version. It would hold the subject's returns against
each deployed book's and refuse a correlation above `max_corr`, but nothing hands a gate the
deployed books, so it skips, and a skip passes, wherever a plan names it — while versions run on
a stage as much as before any does — its reason, where the plan sets `max_corr`, saying no
deployed book was supplied. Its library text tells the planner so: naming it guards nothing,
and excluding it loses nothing.

`research_plateau` is `param_plateau` on the research window: the same arithmetic and the same
evidence keys, each numeric parameter of the subject's own moved `perturb_pct` both ways and the
subject run over the research window again at each setting, every move held to `keep_fraction`
of the unperturbed research score. It is required of every plan with both its parameters set,
because a result that survives only the setting the search landed on was fitted to it, and it
is judged before the certification window is read, so a stall it refuses reads no certification
window. Its unperturbed score is the one the search selected, which selection inflated, so a
sound strategy keeps less of it under a move than it keeps of a certification score. A
parameter that sizes the position moves a contribution in proportion to the move, under either
plateau, so a `keep_fraction` above `1 − perturb_pct / 100` refuses every strategy that declares
one — measured on the research suite's saw-tooth, a notional moved from 5,000 to 4,500 took
`wf_contribution_bps` from 11.3242 to 10.1917, a ratio of 0.9000, and left `net_edge_bps` and
`wf_sharpe_net` where they were. The planner sets `keep_fraction` knowing both: the invariants
it is shown state each. A move at which the strategy refuses its setting kept nothing — its
configuration class rejecting the moved value, the harness refusing an order it placed there,
or its own code raising: the card ran where the search left it, so the move is recorded with no
`metric` and what raised under `raised`, and the gate refuses the subject — a stall spared on
that evidence, a certificate by hand failed on it — where a refusal of the certification would
refuse every certification of such a best, at every stall. A fault of a moved run that is not
the strategy's — one of kanso's own refusals, a catalog that could not be read, a process out of
memory — says nothing of the move and refuses the certification, as it does a run that is not
moved. A move of the certification window that raises still refuses the certification, as any
run of that window that raises does, after the window was read: no certificate is written, so
the look it took is not counted. `param_plateau` stays the
planner's to include: it holds each move to a fraction of the certification score, after the
certification window is read.

`param_plateau` is defined around an edge and nowhere else, and so is `research_plateau`. Its
floor is a fraction of the unperturbed objective, and a fraction of a loss lies above the loss:
at −10 and a
`keep_fraction` of a half the floor is −5, so a perturbation that changed nothing would read
as failing to keep half of the result, and one that merely lost less would pass. An
unperturbed objective at or below zero therefore fails the gate before any parameter is
moved, with the `reason` in its evidence and `n_backtests` at zero. It fails rather than
skips because its context is whole and it is the subject that lacks the property: a plateau
around a loss is a robust loss, not evidence of robustness, and a skip is a pass. The runner
spares the same backtests once `embargoed_window` has failed. The plateau, the latency
stress and `entry_timing` are judged after every other cert gate, and when the window gate
judged the subject and refused it, each is recorded as skipped with the reason and no
perturbation is run, nor the window read again — the gates are
evidence for a pass, and a certificate whose window failed cannot pass — while the
certificate lists its gates in the plan's order as before. A window gate that judged nothing
spares nothing. `research_plateau` is spared the same way by the research gates judged before
it: once the correction, the folds or `overfit_probability` have refused the subject, its
backtests are not made and it is recorded as skipped, saying so. `bootstrap` judges both of the numbers it records: the ninety-fifth
percentile of the resampled drawdown against `risk_limits.max_drawdown_pct`, and the
ninety-percent band of the objective's statistic on the resample, which must reach above
zero — a band that lies at or below zero says the population of trades carries no edge in
whatever order it arrives (of periods, for a contribution), and a drawdown inside the limit
does not make that a pass. What it
resamples is what the objective is a mean of, and its evidence names the statistic: a
contribution resamples the window's return periods, so its band (`contribution_bps`) is in
basis points of the capital per period, the unit of its value; every other objective
resamples the **sessions that closed the trades**, every trade of a drawn session together,
and reads off the drawn trades a mean edge per trade (`edge_bps`) or a Sharpe of their P&L
annualised by the trades the row holds per year (`trade_sharpe`, a statistic of the
Sharpe's family rather than the objective's own Sharpe of period returns). Sessions rather than
trades for the reason the objective's own error is read
period by period: forty clips of one session share that session's luck, and drawn one by
one they read as forty independent draws — a band too narrow and a drawdown too shallow for
a book that trades many times a day. Twenty clips of +5 bp on one session and twenty of −5
on the next band at [−5, +5] drawn by session, where drawn by trade they banded tightly
around zero; and the path inside a drawn session is the session's own, so a session that
fell 300 before it recovered to +50 still shows its 300 in the drawdown. The evidence
records what was drawn (`resampled`) and from how many units (`drawn_from`). Before 0.17 a contribution was banded by its per-trade edge in basis points of
notional, beside a value in basis points of capital a day — off by the trades a day times
their notional over the capital — so a version reproducing its certification could not
pass paper; a certificate written then still carries that band, and composition does not
reuse a band whose evidence does not name its statistic. A relative objective's band is the
construct and its host together, not their difference: the resample is moved by the hold's
level for a benchmark objective and by nothing for `marginal_wf_contribution_bps`,
`marginal_net_edge_bps` and `marginal_wf_sharpe`, so their `objective_ci90` and its `high > 0`
clause read the combined run. Composition never reuses an attached construct's band.

`walk_forward_consistency` reads the research window alone: in how many of its folds the
objective was positive, held to `min_positive_folds`. It is required of every plan, with its
count set, and judged at a stall before the certification window is read, so a best positive in
fewer folds than the count reads no certification window. The count is the planner's, from one
to the workspace's `[research] folds`; no rule asks every fold to be positive. It once also
required the certification estimate to beat the worst research fold, and that clause was
deleted rather than made optional, because it measured nothing. Four research folds and a
certification window a fold long are five draws of one quantity, so the certification draw is
the lowest of the five a fifth of the time whatever the edge is, and selection inflates the
research folds besides:
simulated in October 2026 on the layout of an operator's 153 certificates — the planner had
chosen the gate for every one of them — the clause passed a true edge about 0.42 of the time
after fifty trials and 0.24 after five hundred, whatever its size, and more certification
data lowered it. A clause whose pass rate does not move with the quantity it
tests only refuses sound candidates at random, and a parameter that switched it on would only
offer a planner those refusals. Whether the certification window holds the edge is
`embargoed_window`'s question, asked against the research estimate. The folds the gate counts
are the selected best's, which selection inflated, so after a search it refuses little:
simulated, at zero edge the best of fifty passes `min_positive_folds` 3 with probability 0.98
and 4 with 0.60, and an edge confined to one fold passes 3 at 0.97. `positive_folds` asks the
same count of every card's own folds, before anything is selected on them.

`overfit_probability` asks whether the search's selection holds out of sample: the probability
of backtest overfitting, estimated by combinatorially symmetric cross-validation after Bailey,
Borwein, López de Prado and Zhu (2014). The trials are the cards of the hypothesis's family that
ran and acted — the set the corrections read — one row per strategy: the newest card of its
bytes whose stored measurement shares the grid of the subject's newest card, the same window,
periods, host and benchmark, and its reading, the capital, account currency and venue model its
run was struck under, so two byte strings are two rows however alike their results, and identical
results only tie. The reading is asked because the rows are ranked against each other: one book
struck at another capital or charged under another cost model is another number, and rows a
shift of reading sets apart rank apart on both halves of every split, so the pick holds its rank
out of sample for the shift's sake and the estimate falls toward a pass. What a stored run does not hold is not
asked, and a card that differs only there is a row: the warmup sessions it was fed before the
window, and the budget a `sizing` rule sized it to — its pinned file's, or an attached
construct's host's — with the bar sizes an overlay loads beside its host's. The research window is cut into `S = 2 × half_blocks` equal calendar blocks
and every row, `N` of them, is scored on each by the objective's own fold arithmetic — a block that holds no
period scores zero, as a fold does. For each of the `C(S, S/2)` ways of choosing half the
blocks, the row with the best mean over that half — the first, where two tie — is the one the
search would have picked; its mean over the other half is ranked among every row's, ties at
their midrank, and the split is overfit when that rank `r` puts `r / (N + 1)` at or below a
half. The estimate is the share of splits that are overfit, held to `max_pbo`. It deviates from
the authors in one respect: a half's value is the mean of its blocks' values, kanso's own metric
arithmetic, rather than the statistic recomputed over the half's concatenated periods. Its
evidence states the estimate and the ceiling, the blocks and splits, the rows and which is the
subject's, `oos_loss` — the share of splits whose pick lost out of sample, which judges nothing —
and the search it could not read: `searched` and `prior_trials`, the draws the correction counts,
the settings a declared grid adds being no row since nothing measured them here, and `excluded`,
the strategies that made no row, by why their newest card did not — `unmeasured`,
`other_objective`, `off_grid`, a window a re-pin moved or a family member's own,
`other_reading`, a card from before `[research] capital`, `[research] broker` or
`portfolio.yaml` was edited or before a re-pin moved the costs, and `unreadable`. It prices the search's current stretch alone, where the correction counts every
draw. It reads stored measurements and runs nothing, so a stall judges it in the lane — on a
card measured under other `[research]` settings or another criteria version too, which it reads
none of — and the certification child reads the same matrix; it judges nothing without two
rows, or with a grid holding fewer period ends than blocks. Reading them decodes each trial's
measurement, one at a time, and keeps nothing of it but its block values, so the memory it
takes is the grid's measurement and one trial's at a time, however many cards the search has,
and the time grows with the cards and with what each holds — a scalper's thousands of trades a
card cost more to read than a daily strategy's dozens. A stall
whose plan carries the gate pays it in the lane and again in the child when it passes; one it
refuses in the lane starts no child, so the child's run of the research window is spared —
which is why the lane judges it rather than leaving it to the child as it leaves the plateau.
`half_blocks` sets its own block count: `[research] folds` is unchanged by it. It is the planner's to include, from 2 to 8 `half_blocks` and
`max_pbo` from 0 to 0.25, and it carries no `deflates`: it complements the correction and
never replaces it.

It prices the selection, not the edge. Measured on seeded synthetic matrices, forty to a cell
(`tests/criteria/test_overfit_probability.py`, which fails when a cell moves): a block's value
in units of the standard error of a trial's value over the whole window, so its noise is the
root of the block count; `noise` carries no edge, `one row at` puts one trial three or six of
those errors above noise, and `a climb to` puts one there and every other below it by a uniform
share of the edge, the shape of a hill climb whose edits are worse than its best. Each cell is
the share of matrices whose estimate was at or under 0.1, 0.25 and 0.5:

```
trials  drawn               half_blocks 2   half_blocks 4   half_blocks 8
     2  noise               0.20 0.20 0.42  0.17 0.20 0.42  0.15 0.35 0.55
     2  one row at 3        0.78 0.78 0.93  0.70 0.75 0.90  0.62 0.80 0.93
     2  one row at 6        1.00 1.00 1.00  1.00 1.00 1.00  1.00 1.00 1.00
     2  a climb to 3        0.55 0.55 0.72  0.25 0.38 0.62  0.25 0.42 0.68
     2  a climb to 6        0.78 0.78 0.85  0.47 0.62 0.75  0.55 0.60 0.80
    50  noise               0.03 0.15 0.68  0.03 0.10 0.55  0.00 0.12 0.60
    50  one row at 3        0.30 0.55 0.90  0.05 0.38 0.78  0.10 0.50 0.93
    50  one row at 6        0.95 1.00 1.00  0.93 1.00 1.00  0.97 1.00 1.00
    50  a climb to 3        0.12 0.57 0.88  0.10 0.40 0.88  0.10 0.57 0.97
    50  a climb to 6        0.60 0.82 1.00  0.70 0.93 1.00  0.85 0.97 1.00
   500  noise               0.00 0.10 0.60  0.00 0.05 0.45  0.00 0.03 0.40
   500  one row at 3        0.10 0.28 0.70  0.07 0.25 0.80  0.00 0.07 0.65
   500  one row at 6        0.65 0.88 1.00  0.95 1.00 1.00  0.68 0.93 0.97
   500  a climb to 3        0.20 0.50 0.85  0.07 0.60 1.00  0.03 0.55 0.97
   500  a climb to 6        0.70 0.95 1.00  0.88 1.00 1.00  0.95 1.00 1.00
```

A value every trial adds to every block moves no rank, so trials that all share one edge score
what noise scores, draw for draw, whatever the edge: a search of near-copies of one idea is
refused as often as noise is. Noise passed 0.5 in 16 to 27 of forty at every
size and block count, so a plan could carry the gate there and price almost nothing — the
reason `max_pbo` stops at 0.25, where noise passed in at most 14 of forty with two trials and 6
with fifty or five hundred, and one trial six errors above noise in 35 or more at every size. A
climb to 6 passed 0.25 in 33 or more of forty with fifty trials or more and a climb to 3 in 16
to 24; one trial at 3 among five hundred, about the largest of that many draws of noise, in 3 to
11. With two trials the ranks are one above the other or a tie, and `half_blocks` 2 makes six
splits, so the estimate moves in sixths. A daily lane that trades rarely holds no trade in many
of a fine grid's blocks, each scoring zero under a per-trade objective, so fewer blocks suit it.

`entry_timing` asks whether the certification window's trades earned more than the same trades
placed at other times. The null is the whole trade schedule **circularly shifted by whole
sessions**, read on the clock the engine runs on: every point at the instant it was published,
its `ts_init`, never the one it refers to, and every fill at the instant it filled. The sessions
are the New York dates on which a price point of any of the subject's instruments was published
in the window, `S` of them — a daily bar published at the New York midnight that ends its day is
the date that midnight opens, and the date before the window's first is among them where the
window holds a point published on its evening, which a window opening at UTC midnight delivers;
every offset `k` from `h` to `S − h` is one draw, `h` the longest closed trade's hold in sessions
plus one, so no draw overlaps its own original, and there are `D = S − 2h + 1` draws and no
random number. Each fill moves to session `(i + k) mod S` at the New York time of day it filled
at, and is struck at its instrument's last reading published at or before that time on that
session — a bar's close where the window holds the instrument's bars, else a print, else the
touch of a quote — and never at one carried from an earlier session, so a delayed bar is read
where its delay puts it, as the venue applied it, and no draw prices a fill at what the market
had yet to publish. One factor per trade, its opening notional over the same sum at the moved
prices, scales every fill of it, so a moved trade opens the same notional and closes flat; a
split between its fills is restated onto the shares it opened in, each fill by the clock its
price was struck on and never by the instant it lands at — a recorded fill is in the shares
the venue held its name in when it filled, every split the run booked before it
(`adjustments`), and a moved one in the shares of the instant its reading was printed at, its
`ts_event` — so the eve's daily bar, printed at the New York midnight that opens the ex-date
and published after it, is in the old shares wherever it is read, as the venue, which applies
a split only once a point printed past it reaches it, struck it, and a draw across a
one-for-five is no fivefold move. Every moved fill is charged by `fill_cost` under the
subject's venue model as the runner charges a fill struck at that close — never a maker's,
touched where its instrument's last quote says so and on a venue that matches a level-two book
always, as the runner counts every fill there, and the dated row of the instant the reading it
is struck at refers to, as the runner charges the row of the instant a fill's price was struck
at — and the
subject's own value is the same arithmetic at offset 0, its own instants repriced alike, with
the runner's own figure recorded beside it (`observed_runner_bps_per_trade`). A trade's profit
is its fills' flows less those costs and nothing else, at offset 0 as in every draw — no
funding of a perpetual, no cash in lieu of a split — so the runner's figure, which carries both,
can differ from the subject's own by them. The statistic is the mean net
profit per trade in basis points of the capital, and
`p = (1 + #{draws ≥ observed}) / (1 + D)`, a draw that kept no trade counted among those at or
above; the gate passes at `p ≤ max_p`. Being long a rising index earns the drift at any time,
so it earns it in every draw too and is not credited as timing; a series that repeats exactly
earns each draw shifted by whole cycles exactly what it earned, which counts against the
subject. A shift keeps the spacing and clustering of the trades and the exposure the book held
at once, which independently drawn entries would not — a `full_book` sleeve holds one position
at a time, and its draws would overlap — at the cost of resolution: the smallest attainable `p`
is `1/(1 + D)`, recorded as `min_attainable_p`, and a window too short for it fails. It stands
beside a weekly `period_target`, where `benchmark: hold` cannot: the null is the subject's own
closed trades, whose holds already end where the target flattened them, and a moved trade keeps
the cut its original took rather than the one its own moved week's target would have made —
that is the approximation. It reads a dated spread at each moved reading, so it is refused
nowhere a `cost_scenario` is. What it skips on is an absence of context — no `max_p`, an
attached construct, fewer than two closed trades — and a missing price is never one: a traded
instrument the window holds no bar, print or quote of fails it naming the instrument, as does a
subject any of whose trades could not be priced at its own instants — a fill struck before the
first reading of its instrument's session, a timer's at 09:30 where the first one-minute bar
closes at 09:31, one struck on a quote before the session's first bar of a name the window
holds bars of, which it is priced from, or one a venue latency carried past
New York midnight from a point published before it, where its instrument published nothing
between the midnight and the fill — since a book judged on the trades
that could be priced would leave the rest's timing untested; and a trade spanning more than
half the window's sessions, its first and its last both counted, fails it with `draws: 0`.
The certification runner hands it a reader of the window that reads the certification window
once more, a chunk at a time, folding a number per
instrument and time of day per session and the split schedules of the window's definitions,
and nothing else of it: one more read and no backtest, paid only by a plan that names the
gate, and spared like the plateau's runs when `embargoed_window` has refused the subject. Its
evidence is `observed_bps_per_trade`, `observed_runner_bps_per_trade`, `trades`, the null's
`null_mean`, `null_sd`, `null_p95` and `null_max`, `draws`, `empty_draws`, `dropped_mean` (the
trades a draw dropped for crossing the window's end or landing where no price was, on average —
an equity's leg on a weekend a round-the-clock name of the universe printed on, or a leg of a
series published on another clock than New York's moved across a change of
clocks: a coin's daily bar at 00:00 UTC is 19:00 New York in winter and 20:00 in summer, so a
winter fill at 19:00 finds no reading at or before it on a summer session),
`min_attainable_p`, `p`, `max_p`, `sessions` and `min_offset` and `max_offset`. A failure on a
missing price records its `reason`, with `unpriced`, the instruments the window holds no price
of, or `observed_dropped`, how many of the subject's trades could not be priced at their own
instants, beside `trades`, `observed_runner_bps_per_trade`, `sessions` and `max_p`. At a few
trades a week a certification window of three years holds a few dozen trades, and the null's spread of a
mean over so few is wide, so a real timing edge can fail for want of resolution; the planner's
`max_p` is the lever, and the failure is a look like any other.

The engine version is in that condition on purpose. A certificate is a claim about a
strategy *under an engine*, so an engine upgrade invalidates it — and re-certifying the
unchanged bytes is then a plain `cert run`, with no replan and no frontier planner call.

**Hold-out looks are counted and shown, and they move no bar.** A certification window is
the one sample research never saw, and every certificate reads it: pass or fail, a new best,
the same bytes after a replan or an engine upgrade, a sibling written after the first one
failed — each is one more look at the same sample, and enough looks find something there by
chance as surely as enough cards find it in research. So kanso counts them, over the
hypothesis's **lineage**: every registered hypothesis joined to it by `derived_from`, either
way — its parents, its children and their other children — because a sibling certified on
the same window looked at the same data, and a count over ancestors alone would start again
at every new sibling. The links are read off each member's file as it stands, as the
trials a search is priced over are, so a re-pin that drops a `derived_from` link can split
the lineage, taking the hypothesis's looks out of the others' count and theirs out of its
own. A look is a certificate of any member of the lineage, under any plan, engine or
verdict, whose certification window — the one the file its run pinned declares, read as the
schema read it when the file was added, however its days are spelled — shares a day with the
subject's. A replan keeps the count, and so does a re-pin that keeps `derived_from` and moves
the window by a day; one onto a window sharing no day with the last — opening after it
closes, or closing before it opens — starts a new one once the subject is read there. A card
is certified on the window of the file the research run that carded it pinned, and the window
is no part of a hypothesis's scope, so a re-pin that moves only the window keeps the best,
which is certified on the old window, and counted there, until a research run under the new
file cards those bytes again, as a run's baseline does when it begins from the best. So the
count `kanso status` shows and the planner is shown is the one at the window the next
certificate of the best reads, and that certificate is the look after it; a hypothesis with
no best counts at the window its own file declares. `cert run --sha` of a card another run
carded under another window reads that window: a plan the certification makes, none being
pinned, is shown the looks taken there, while a plan already pinned was shown those at the
window of the card it was made for — the best's, or the named card's where `cert run --sha`
made it — and the certificate's `hold-out` line says which look it was. A certificate
written before kanso recorded its pin is read under its hypothesis's file as it stands, and
one whose file declares no window that reads is counted wherever asked. A certificate struck
on a snapshot that cannot support a claim read no window and is no look, and a spared stall
writes none. The count is struck from the certificates each time, so certificates written
before kanso counted looks count at once; a certificate records the
count standing when it is written, taken under the lock its row is written under, so two
certifications of one lineage judged at once are two looks, in the order they were written —
save two of one subject under one pin, plan and engine judged at once: both pass the repeat
check, which runs before judging, and the second counts look 2, writes its file over the
first's and then fails on the certificate's key (`sqlite3.IntegrityError`), so the store holds
look 1 while the file beside it says look 2.

The count judges nothing. At every look each gate that judges, the search correction
included, judges by the threshold of the plan its hypothesis has pinned when the look is
made — the correction raised for its own earlier readings of the search, below — and so does
a stall's precheck, in the lane and in the child. A correction that judges by a threshold
passes a search with no edge with a chance of at most the threshold's complement at that
look, so the lineage's chance of a false pass over its looks at one window is up to the sum
of each look's own complement — not the threshold, and as good as the correction's own
probability: the reality check's, measured at or under the complement, where the trials kept
their series, and the expected maximum's where they did not, which holds no such size. Over `L` looks whose corrections all judged
by one threshold that sum is `L × (1 − threshold)`; it is more where an earlier plan, or a
sibling's, sat lower, and a look whose correction judged nothing adds up to one: one judged
under a plan that carried no correction, as one made before the search's second draw is,
and one whose correction skipped, which passes — as the correction does while fewer than two
cards are candidates (above), and on a research run too short to give an error or whose
error is zero, among the reasons a skip names. Each certificate keeps its plan's threshold
among its correction's `params`, and a correction that skipped records why under `skipped`
with its `params` unchanged, so the sum is read off the lineage's certificates: the
complement of the threshold in `params` for a correction that judged, and one for a
correction that skipped or a plan that carried none. How high the bar should sit at a later
look is therefore a decision, and it stays the planner's: it is shown the looks already taken
(`looks`, beside `n_trials`), told that each was judged by its own plan's threshold where its
correction judged and by none where it judged nothing — and shown neither those thresholds
nor which looks skipped — and that the threshold it sets adds its complement at every look
its plan judges where the correction judges, and up to one where it skips, and sets that
threshold inside the gate's range at a plan or a replan, as it always does.

**A search read again is priced for its readings.** The correction judges the search behind a
best at every stall's precheck and on every certificate, each time on the draws it had then,
and a search read again on more draws has another chance to pass. Each judgement is a reading
— one per count of draws, of the hypothesis or of any it derives from, read off the stalls'
prechecks and the certificates (`kanso.certify.looks.readings`) — and the correction strikes
each at `threshold ** (1 / S)`, `S` the sum over every reading so far, this one among them, of
the share of the draws it was the first to read, `(nⱼ − nⱼ₋₁) / nⱼ`: struck there as if each
were the last, every reading so far passes a search of independent noise with the threshold's
complement together. Struck as each was, at its own level, they pass it with
`1 − Π levelⱼ ** aⱼ`, which runs above the complement and, where every reading was struck so,
stays under `1 − threshold ** (1 + ln S)` — at 0.95, 0.085 over five readings evenly spaced,
0.096 over ten, 0.112 over thirty, where one is 0.05 (`tests/criteria/test_readings.py`). A
reading recorded before readings were priced was held to the threshold itself and adds its
whole share, so over a first `S₀` of share struck that way the chance stays under
`1 − threshold ** (S₀ + ln (S / S₀))` instead: on soxmr's recorded searches 0.149 over
`smr_daily_ext`'s readings, 0.118 over `smr_relval`'s. `family_wise` and `readings_bound` are
struck from the level each reading was held to, so they are the chance, not a bound on it. The expected
maximum this replaced was measured passing a search of noise 0.0054 of the time over ten
prechecks at 0.95: across readings this is looser, by design, and the planner is shown how
much — `readings` and `readings_bound`, the realised chance over the readings already taken,
beside `looks`. The evidence records `readings`, `reading_share` (`S`), `level` and
`family_wise`, that chance with this reading among them; `min_probability` (`min_dsr`) stays
the plan's threshold. A reading at the count already read — a certificate after its own
precheck — is that reading, and a reading recorded before readings were priced is taken at its
threshold. The readings are taken as reads of one growing set of draws, and the store as it
stands when each is made, and both are approximations. A reading is taken to hold every draw of
the one before, which an ancestor that keeps searching after a descendant was drafted from it
breaks, so the descendant is priced a little low; readings are told apart by their count of
draws alone, so a re-pin that reads the search again at a count already read is priced
nothing; and the store is read outside the lock a look is counted under, so two
certifications of one family judged at once do not price each other. At 999 resamples a level
above 0.999 — a threshold of 0.999 raised for any reading, or 0.99 once `S` passes about ten —
is not held exactly: the subject passes only past every resampled maximum, which noise does one
time in a thousand.

The certificate
records its look (`holdout`: the window, the look and the lineage), which `cert run` and
`cert show` print on a `hold-out` line, and `kanso status` gives each hypothesis the looks
its lineage has taken:

```
$ kanso cert plan demo_mr --replan        # after one certificate; the plan's lines are elided
$ kanso cert run demo_mr                  # every line but the hold-out line is elided
hold-out   look 2 of 2025-01-06..2025-05-30 by demo_mr
$ kanso status                            # the hypothesis's line
demo_mr             certified    9.986730      4 card(s) · 2 hold-out look(s)
```

Looks across lineages are not counted.

**Looks at the forward window are counted and shown too, and they move no bar.** The forward
window — the days from a hypothesis's `windows.forward.start` on — is the one no research or
certification run reads, and the one `forward_holdout` judges a paper version on, so every act
that shows someone a day of it is a look at it, and kanso counts them over the same lineage.
Two acts read it. A paper or live stage that realises a window for a composed version reads
its sleeve's forward window, judged against the forward start of the file the stage placed the
version under, which is the sleeve's registered pin. Every stage window reaches that start —
`deploy` refuses a stage whose catalog does not — so every window is a read, and it is recorded
before the window's realised P&L is, which `kanso portfolio show` prints whether or not a
monitoring pass has judged it. And a replay that reads any day on or after its target's
`windows.forward.start` is a look: `kanso replay run`, and `kanso replay parity`, whose two
paths are one look. A card's replay reads the forward window of the file its run pinned, a
version's its sleeve's, and an attached construct's card, which runs on its host version, reads
its host sleeve's forward days too and is a look of that lineage as well. A replay's read is
recorded just before its session's files are written, where `kanso replay show` reads them, so
no session on disk is uncounted and a parity whose engine path then fails has still read the
window; a write that fails after the read leaves a look nobody took, counted rather than missed,
and a replay refused, or one that failed before it reached its session, showed nothing and is
no look. A warmed target's prefix is not read: its orders are dropped and it shows nothing.

`kanso replay parity` of a version inside the days a stage already ran it over is no look. A
`--strategy S@V` parity whose forward days, from the later of `--from` and the forward start
through `--to`, lie wholly inside the days the paper and live stages showed that same version
its own decisions — merged across its windows, adjacent days joined — reads nothing the
stage's own look had not already read and shown, so its read is recorded, exempt, and counts
nothing. The days a stage showed a version are its windows' days, less three kinds. A window
that resumed past the stage's clock opens on the clock's day but releases only the points after
the clock, so it shows the version nothing on that day: a version that was on the stage before
has the day in its earlier window, and its spans still join, but one that joined a stage already
running was never shown that day's earlier part, and a parity of it over that day is a look.
A window closes on the latest day the catalog serves any version on the stage, so a version one
of whose series it served only to an earlier day — a universe whose sync lagged its
stage-mates', a pair's leg or a quote series behind its bars — was released nothing of that
series past it, and since a later window releases nothing at or before the stage's clock, the
stage never will: its days end on the last day the catalog served every series it reads when
the window ran, and a parity past it, once a sync has filled those days, is a look. And a
window that halted stops releasing at the halt while the version is marked to the window's end,
on a book frozen at the halt, so the version decided nothing there that the stage showed: the
window is still the version's look, since its marks are on record, but it exempts none of its
days until a later window that did not halt covers them. Nothing else is exempt —
not `kanso replay run` over the same days, not a `--hyp` card even with the same bytes as a
deployed version, since a stage runs versions and never cards, and not a range one day past
the stage's.

A version is one look however many windows its stages close and however many passes judge it
— paper, then live, then paper again after a demotion — placed at its first counted read, as a
certificate is one look however many gates read its window; each replay that is not exempt is
one look, however many of the lineage's members it read. A look counts at a forward window when
it shares a day with it — its last day is on or after the window's start — and one whose days
cannot be read counts at every window. Looks are ordered by when they were first taken, so a
version's place never moves as later looks arrive; a re-pin that joins or splits the lineage
can move it, as it moves a certificate's. Nothing about a look is stored but its reads, in
`state.db`, struck into looks each time they are asked for. Stage windows realised and replays
made before this release recorded no read and are not counted. Nor are screens, reads across
windows — a member's certificate, replay or stage window that reads days inside a sibling's
forward window but before its own forward start, or a card replayed or certified under the file
its run pinned where the registered file's forward start is earlier — replays of a
certification window, and the passes within one version; nor looks across lineages, a replay of
one hypothesis over days inside the forward window of another that trades the same names and
has no `derived_from` link to it among them; nor a version's attached constructs, for its stage
reads and its `--strategy` replays are charged to its sleeve's lineage alone. Nor are an
attached construct's cards and certification run where its research or certification window
reaches its host's forward start: they read the host sleeve's forward days as backtests. A free
screen whose window lies wholly after a hypothesis's certification end is clear, so it can read
that hypothesis's forward window and decide what is written next; and a replay of a
certification window is kept from choosing or tuning anything only by the `kanso-replay`
skill's instruction.

The count judges nothing. At every monitoring pass `forward_holdout` judges a paper version by
the `resolve` and `min_fraction` of the plan its sleeve has pinned at that pass, whatever look
it is, and its evidence says which look the version is and how many the lineage has taken
(`look`, `looks`, `lineage`; *Promotion and demotion*). What the count should do to `resolve`
or `min_fraction` stays the planner's answer, and the operator's, as for the certification
looks: the planner is shown it (`forward_looks`, beside `n_trials` and `looks`) when a
hypothesis is planned — a new lineage member's first plan — or replanned with `kanso cert plan
ID --replan`, and a pinned plan is not asked again as looks accrue. `kanso replay run` and
`kanso replay parity` say which look they were (`forward_look`, and the `forward` line), and
`kanso status` gives each hypothesis the looks its lineage has taken at its own forward window
(`forward_looks`):

```
$ kanso replay run --hyp demo_mr          # after the sequence in README.md; every line but forward is elided
forward    look 1 of 1 at demo_mr's forward window from 2025-06-02 · by demo_mr
$ kanso status                            # the hypothesis's line
demo_mr             researching  9.986730      4 card(s) · 1 forward look(s)
```

**A failing verdict is not an error, and it ends nothing.** `cert run` exits 0 and says
`fail`, because the certificate is what the command produces and a fail is evidence: it
counts toward the `[certify] n_fail` run, the **ids** of its failing gates are fed back into
the next proposal, and every `n_fail`-th consecutive failure writes an inbox entry. The
hypothesis returns to research either way; only `kanso hyp retire` ends one.

The ids alone, and never the evidence. A certification gate measures the certification
window and records what it measured — `embargoed_window` puts the objective's value over that
window in its evidence — while the proposer that reads this feedback writes the next
`strategy.py`. Handing it those numbers is a route from the
embargoed window into research, arriving as feedback rather than as a backtest request, and
the embargo has no exception for feedback.

The certified bytes are written beside the certificate as `<sha7>.py`, so a certified
subject travels with the files even where `state.db` does not.

The search correction is one gate per objective. `deflated_contribution` is the
multiple-testing control for a run scored on a contribution, `deflated_edge` for one scored on
a per-trade edge, `deflated_sharpe` for one scored on a Sharpe, and `deflated_skill` for a
forecast scored on a skill — which no certificate reaches in this version, since a forecast's
stall judges it on research data and `cert run` refuses a forecast card (`## Forecast`) — each
skipping on the others: the
research estimate — in basis points per period or per trade, the annualised Sharpe, or the
share of the strongest naive's loss a forecast removes — over the error its card carried, held against the best the search behind it throws up when none of
its trials has an edge, reported as a probability (`dsr` under `deflated_sharpe`) and held to
the threshold the plan pins — at a stall, on research data before the certification window is
read (above). Which of the four a plan carries is not the planner's to choose once the
hypothesis has two draws, cards and declared settings together (above).

**Where the store kept the trials' series, the null is resampled from them: a reality
check** (White 2000, studentized as Hansen 2005). Every trial whose newest card kept a
measurement on the subject's grid and its reading — the rows `overfit_probability` reads, with
the cards it excludes and why — is a row of per-period atoms: each period's return on the
capital, its return, or the summed edges and count of the trades closing in it, beside the
host's or the hold's run every row is differenced against. One resample draws period positions
by the stationary bootstrap — blocks of consecutive periods of mean length the cube root of
the window's periods, rounded up, wrapping at its end — the same positions for every row and
for the run against, so what the trials and the market share period by period is drawn with
them, and each position keeps its fold. On it every row's estimate and error are the
objective's own arithmetic (`objective.compute`'s, which a test holds them to on the identity
resample), the estimate recentred at the value the resampling's own population gives it — the
window's mean, its Sharpe, its trade-weighted edge, so no row has an edge there while a short
fold's skewed Sharpe keeps the bias a real one has — and divided by that resample's own error,
held to no less than a quarter of the error the row reads on the whole window. A row that reads
no error on a resample has no t there, as a card that reads none is never a subject; and one
that drew under a sixteenth of its variance — a trial that traded on four periods, drawn with
its small loss and without its large one — would read as a steady earner no window of it could
be: on soxmr's recorded searches such rows set the bar at 9.7 and 43 errors, and the floor and
the rule set it at 3.4. On searches of dense noise the floor changes no verdict. A row whose
own returns persist, which blocks of the cube root of the window do not carry whole, has its
resampled deviations widened by the root of its flat-top long-run variance over the stationary
bootstrap's own variance of its mean, both over the lags Politis and White's rule reads
dependence at, where the second falls short — never narrowed, and not at all where no
dependence is read (`widest` in the evidence). The row is first split into the rows' common
part, their mean, at its own loading, and its own part, each widened by its own ratio: a factor
every trial shares dilutes each trial's own dependence out of what the whole row shows. Each
part is also read as an AR(1) at its first autocorrelation less Kendall's bias — the rows' own
parts at their mean, since a window of 44 periods shows none of a dependence 200 rows show
together — and widened by the larger ratio.
The null is the maximum of those t over the rows, resample by resample, 999 of them; the
probability is the share of resamples whose maximum fell below the subject's own t, and the
gate passes when it reaches the threshold, which is the estimate reaching `bar_bps` (`bar`),
the t at which it would, times the error. The draws are seeded from the statistic, the block
and the rows, so the lane's precheck, the certification child and the certificate read one
null to the last bit; the evidence records `method` `reality_check`, `resamples`, `block`,
`seed`, `rows`, `subject_row` and `excluded`. Searches of noise — independent trials, trials
that are one another twice over, clones of one, a shared factor, trials of unequal scale, cash
beside them, skew from nought to −1, four folds to twelve, 44 periods to 250, sixty trials to
two hundred — pass at or under the complement of the threshold within the draws' error, which
`tests/criteria/test_reality.py` holds for each objective. The size is measured only on the
searches that test builds: it is not shown to hold where an unstored draw is far more volatile
or heavier-tailed than every stored row, and dependence of another shape than an AR(1) — long
memory, a season — is not measured. Measured on 2026-11-30, cloned trials over 680 skewed
periods passed noise 0.057 of 3,900 searches at 0.95, two of the draws' errors above the
complement, which neither the skew nor the block length explains. Every trial is recentred
however poor, as White's check does and Hansen's consistent one does not, which costs power
rather than size: measured the same day, noise passed none of 600 searches whose trials mostly
sat in cash or traded on a few periods of many.

**Every trial the rows do not hold is still priced.** A card that kept no measurement, one on
another grid or reading, one scored under another objective, and the settings a declared grid
adds are draws of the search the store never kept: their count — the search's draws less the
family's cards whose bytes a row holds — is `unstored`, and each is priced as one more draw of
the rows' own null, independent of them, which is the conservative assumption for draws that
move together at zero or above: the probability is multiplied, once per draw, by the
share of every row's resampled t below the subject's, never more than the normal's. The two
parts are in the evidence as `stored_probability` and `unstored_probability`.

**Where no grid of series can be read, the expected maximum judges.** A subject
whose newest card kept no measurement — every card of a store from before cards kept them, and
every one of a workspace that has none — a relative objective whose run against closes its
periods at other instants, a fold holding no period, or a trade closing outside every fold:
the gate takes the expected maximum of the search, as many draws as it had candidates and
declared settings, from the spread of its trials in the same units, over the estimate's own
error, as it did before this rule, held to the level the readings raise the threshold to
(below), as the reality check is; `method` says `expected_maximum` and `resampled` why. So does
a search whose stored rows cannot price the draws they do not hold: where unstored draws stand
beside fewer than twenty stored rows — on a short skewed window, the subject selected into a
handful of rows thins their pooled right tail (one stored row of five passed noise 0.084 over
44 periods of skew −1 at 0.95, five of twenty-five 0.075, where twenty of a hundred held 0.050)
— or fewer than ten of the rows' pooled resampled t lie at or beyond the bar those draws set
(`tail`), where the bar would sit in the normal's tail, which a t of a short skewed window
outruns — with one stored row among 200 trials noise passed 0.22, with five 0.096 — so the
expected maximum prices every draw instead. And so does a search whose trials'
returns persist past what the widening carries: where the windows hold fewer than fifteen
independent periods (`effective_periods`) — the periods over the ratio of long-run variance to
variance, of the rows' common part or of the median row's own — or a research window holds
fewer than fifteen periods at all. Resampled in blocks of the cube root of the window an AR(1)
at φ 0.8 over 44 periods passed noise up to 0.27, where the expected maximum held 0.044. There
the
trials' spread is read robustly, as 1.4826 times the median absolute deviation of their
metrics, so a few trials that blew up — a rule that traded itself to ruin, a seed that fired
once — do not widen the search past any candidate the selection weighed; the spread it used is
in the evidence as `trial_spread_bps`. The expected maximum holds no size: measured on
2026-11-30 at 0.95 on 200 trials of noise over 44 periods, it passed 0.003 of searches whose
trials shared one scale, 0.047 at a pairwise correlation of 0.9, 0.096 where half the trials
were three times as volatile and 0.20 where a tenth were five times — the robust spread reads
the many, and the best is one of the few — and over 44 periods whose returns persisted as an
AR(1) at φ 0.9, about two independent periods, it passed 0.099. `deflated_sharpe` deflates a
Sharpe the same way there, by the Sharpe's own error and the plain spread of its trials, all
out of annualised units. Here the trials are priced as independent draws, and the loop that
made them is not a sampler: every proposal starts from the current best, so a run's cards are
a path, fewer independent trials stand behind the count than it states, and the spread read
across a clustered path is narrower than the spread of the space searched. The two errors enter one product in opposite directions, so the sign of their net is
not known; and a trial whose book repeats another's counts as a whole draw.

Two gates read what the others cannot. `min_event_days` is a card gate counting the distinct
sessions any fill fell on, for a rule that fires on a regime or an event and could put its
whole sample into a handful of days that `min_trades` would count as many. `cost_scenario`
re-prices the recorded fills under another cost model stated key for key as `costs:` is — a per-share
commission, a flat rate, a maker's rate or per-share charge, a slippage in ticks, a fixed
width, the sell-side fees — through the runner's own per-fill
arithmetic on each fill's recorded notional, quantity, price and multiplier, recomputes the
objective on the re-priced run and holds it to `min_metric`: the same fills under the
schedule of another account, without a second backtest, and the card's own schedule
reproduces the card's own costs on any instrument. Neither gate touches a perpetual's
funding, which is a payment on what was held rather than a cost of trading it.

## The strategy version

What a passing certificate composes: a **sleeve** becomes version 1 of a new strategy, or
version n+1 of its own when it is certified again with different bytes or under another
engine; an attached construct becomes its host's version n+1 with itself appended. A version is not a
pointer to source that might change — it is a closed record of four things.

- **What it is made of**: the sleeve's `strategy_sha` and each attached construct's, by sha.
- **`impl/<version>/`**: a verbatim copy of every certified source plus a manifest naming
  the classes and the configuration they are constructed with. This is the one directory a
  backtest, a replay and a live node all load — one class everywhere, so the thing that was
  measured and the thing that trades cannot drift apart.
- **`pins`**: what it was certified under — the kanso version, the engine version, the
  criteria version, the plan version, the data snapshot and the resolved venue model, whose
  `account`, `currency` and `costs` each record the origin of the last layer that stated them,
  as `default`, `config` (`[research]` in `kanso.toml`), `broker`, `venue_override`
  (`venues.<MIC>` in `portfolio.yaml`) or `hypothesis`.
- **`expectation`**: what composition measured by running that implementation over the
  sleeve's certification window — the objective's value and its error (`se`), the return
  periods it was read over (`periods`), the bootstrap's ninety-percent interval and the
  ninety-fifth-percentile drawdown — and the capital all of it was struck at (`capital`).
  The paper and live gates strike the band they judge a deployment by from the value, the
  error and the periods, so it is measured rather than declared. It is struck at the share
  the paper stage would fund the strategy with, because the objective a stage realises is
  read on that share: a version whose dollar result does not scale with the money it is
  handed — a fixed notional, a sizing budget — does not read the same contribution on
  another capital, and the demo's sleeve under `wf_contribution_bps`, 10,000 of notional
  capped at a fifth of its 40% share of the template's 100,000, is expected at 8.17 bp a day
  on paper against the 4.09 its certificate measured over 100,000. A stage that funds
  the version with another share — the live stage, after a promotion — has it measured again
  there before it deploys. A sleeve measured against a `benchmark` has the hold run over the
  same window, and its value and its band are differences from it.

The identity really is the bytes. In a workspace that has just certified and composed:

```
$ shasum -a 256 hypotheses/demo_mr/strategy.py certificates/demo_mr/f729a53.py \
      strategies/demo_mr/impl/1/*.py
f729a538831e3ea8f80c46b68c5993ed4662c168bd9c56541cdf570619b6f6e9  hypotheses/demo_mr/strategy.py
f729a538831e3ea8f80c46b68c5993ed4662c168bd9c56541cdf570619b6f6e9  certificates/demo_mr/f729a53.py
f729a538831e3ea8f80c46b68c5993ed4662c168bd9c56541cdf570619b6f6e9  strategies/demo_mr/impl/1/kanso_impl_sleeve_demo_mr_f729a538831e.py
```

kanso checks that last line itself, every time it loads the directory: a source that no
longer hashes to what the manifest records is refused by name and nothing runs, so a version
is the bytes it was certified with or it is nothing.

A version's life is `composed → paper → promotable → live → retired`. At most one version of
a strategy per stage; a replaced version is retired. A sleeve certified again composes its
next version and the paper stage replaces the one it holds, so an overlay composed onto the
old version leaves the stage with it until it certifies against the new one. A version names
each attached hypothesis once. An attached construct certified again — with other bytes, or the
same under another engine — while its host's latest version already carries it is refused at
composition, on the automatic path as a `compose_blocked` escalation; it attaches again only to a
host version that does not carry it yet, such as the next one its host's sleeve composes. The
same bytes certified again under the same engine return the version they already have, whatever
its position or state; under a new engine they compose a new one, since a version is deployed
only on the engine it was measured on. Two certifications of one hypothesis that both pass and
finish at once — a lane's stall and a `kanso cert run` by hand, under another engine or plan —
both compose the same next version, and the second fails on the version's key
(`sqlite3.IntegrityError`) after its certificate is written: that certificate is never composed
or deployed, and a later `cert run` refuses it as a repeat.

## Stages

Two: `paper` and `live`. A stage is a capital allocation, a set of limits, an execution
client, a data client and a kill switch. `portfolio.yaml` names them and `kanso portfolio
deploy` renders the node.

```
$ kanso portfolio show
paper      up · exec sandbox (simulated) · data replay · speed 1 · capital 100,000
           clock 2025-09-01 · catalog to 2025-09-01 · allocated 40,000 · pnl +2,192.07
           demo_mr@1               40,000  pnl +2,192.07 over 1 window(s)
live       down · exec sandbox (simulated) · data replay · speed 1 · capital 0
           clock never run · catalog to nothing · allocated 0 · pnl +0.00
limits     gross 100% · net 100% · per strategy 40% · daily loss 3%
```

**The stage venue is the card's venue.** A simulated stage builds its exchange from the
same configuration a card built its own from, by the same function, from the venue model
each version was certified under: the same latency (`costs.latency_ms`), the same book type
and queue position (a level-two book for a hypothesis that requires `book`, the top of the
book for every other) and the same fill model (`limit_fill`), with the fee model left
unset as on a card, so the exchange charges the instruments' zero rates and the runner
charges once. A version certified under a 20 ms round trip on a level-two book therefore
trades the stage under 20 ms on a level-two book, and two versions on one venue that were
certified under different latencies, or one on a book and one without, are refused at
`deploy` (exit 2) before the stage is written, and at `promote` before an approval is
recorded when the live stage could not hold the version, rather than run on whichever
venue came first. One venue applies every version's feed, so under a stated latency a command
lands at the first point after its delay whichever version asked the venue for that point, and
under `touch` and `through` it fills on the book a mate's bars set: measured on 2026-10-10, a
market buy that alone filled at 9.52 on its next quote filled at 9.58, a mate's one-minute bar
close, under `touch`. So a version's stage fills differ from its certificate's wherever a mate
asks the venue for points of its instruments the version does not; under either print rule
`deploy` refuses mates that between them ask one instrument for `bar` and for `quote`.

**A stage node runs in the process that deploys it** — yours, under
`kanso portfolio deploy`, `promote`, `demote` and `strat retire` — **except a demotion the
monitor makes**, which runs in a child of the monitor (below), because the monitor runs all
day and a process that runs all day never gives back what a node allocated in it.

The stage file carries only the **id** of an execution client. What matters is the pair of
declarations behind that id: `capital` is `simulated`, `broker_paper` or `real`, and `clock`
is `replay` or `wall`. Those two declarations, and not any string in a configuration file,
are what forbid real money off the live stage and what forbid replayed history feeding a
broker. `kanso portfolio clients` prints them and `kanso doctor` grades them; `docs/cli.md`
lists every refusal `deploy` makes and its code.

**A passing certificate composes on its own, and deploys nothing.** The version follows from
the certificate with no decision left in it, and a loop that runs indefinitely cannot stop
at every certificate to ask for a command with only one possible form; what reaches a stage
is the operator's `kanso portfolio deploy`.

**The paper stage is where the forward window is read.** A stage resumes at its clock's day,
or, with no clock, at the earliest `windows.forward.start` of what it holds, and no research or
certification run may read a forward window. So what a version realises on paper is the only
evidence kanso holds from a window no search and no certification looked at, and
`forward_holdout` judges it before the version can be promotable (Promotion and demotion),
counting only what it did from that version's own forward start: a version that joins a stage
whose clock is earlier is not credited with the days before its window opened, nor with a
period that may have opened before it, nor, under a per-trade objective, with a trade that
did; under a returns objective a period's return is the book's, so what a position opened
before the window made inside it is counted.

A stage node restarts flat, and a version whose hypothesis declares a `warmup` re-warms on
every restart: the sessions before the window on the first, and on a restart the sessions
at or before the stage's clock — the data it already replayed, fed again with every order
dropped. What the session records released, and the clock the next restart resumes from,
are the points after that instant, so a restart with nothing but its prefix to replay is
idle and the clock stands. Two versions on one stage that subscribe one series are fed it
once, cut at the deeper warmup of the two, and each is handed only the span its own
request delivers: a version without a `warmup` beside a warmed one sees nothing of the
prefix, a shallower warmup sees nothing of a deeper one's, and every version's handlers,
indicators and orders are what a run of it alone would produce. A version under a `book`
policy is seeded on a restart with the cushion and the last settled end of its newest
measured window on that stage, and its first carry runs from the instant it resumes. A version
under a `period_target` is held to it on the stage by the same harness as on its card, and is
seeded on a restart with the week its strategy's newest window on that stage that had one open
left open, whichever version ran it, which the window resumes when it resumes trading inside it
— from its first instant, so an order sent from `on_start` is held to it too: a week the target had
stopped stays stopped, every entry dropped until the next week opens, and a week that had made
part of its target is read against the capital less what it made and held to the threshold it
was struck with, so it stops at what is left, carried in basis points across a share the
limits moved; it keeps the bounds it was struck with too, so a re-pin that moves `opens`
between windows takes effect once that week has closed. Since a passing certificate deploys
the paper stage by itself, every deploy
restarts it, and a certificate of new bytes composes a new version that replaces the one on
paper and resumes its week, this is what keeps a stopped week stopped with no one asked; a
week stopped on paper does not carry to live at a promotion, nor one stopped on live to paper
at a demotion. Each window records what the target did in it
(Card) — a window that resumed a stopped week lists its stop again, with what it dropped under
it, and fills nothing under it — and `monitor run` joins a version's windows'
records into one, each week and each stop once though two windows traded in it, so a paper or
live version says how many of its weeks it stopped. A window that ends inside a
stopped week still ends flat: the node's flatten after
the window's last point is the stage's, not the version's, and is held neither to its order
rate nor to its stopped week, so a sale still resting with its cancel in flight, or an exit the
rate still owes, does not keep the close from going.

**Two versions on one stage that trade one name each trade their own position.** They share
one account, and what a version reads, sizes and exits by — `self.held(id)`, `submit_exit`,
whether an order is an entry or an exit, an owed exit, the `ctx.book` its constructs are
handed — is the position the engine keeps for its own strategy in the name, never the
account's net position, which adds both up. So each realises the fills it realises alone.
The node's flatten at the end of the window closes each version's own position too, though
the simulated venue holds a close to the first open position in the name, whoever's: it
closes a name's positions in that order, each by the version that holds it, so each close
finds its own and both end the window flat. Under `touch` and `through` they do not compete
for the touch either: each taker is filled against the whole touch as if it traded alone
(`kanso doctor` checks it). Under the print rules they do: one fill model serves the venue
(`kanso.nautilus.tape`), so the quote in force is shared among every version's takers — a
version's market order past what the others left of it walks one increment past the touch —
and a price's queue among every version's resting orders. Either way two that hold opposite
sides of a name are each charged their own legs, where a broker would net them. A book (below)
is where versions share one capital, one room and, under every rule, one touch.

**A book runs several versions on one capital, and hands its room out in its own order.**
The runner can run a book (`kanso.nautilus.book.execute_book`, and `run_book` over a
catalog): every member's generated sleeve in one engine, at the book's capital, each trading
its own position and costed once in its own extraction, beside one ledger that decides how
much of the book each entry takes. The block it runs under (`SharedBook`) states the capital,
`leverage.rth` — four, the only value accepted — `max_name_c` if a name is capped, and the
ranking the book uses, `rank_key: net_per_trade_bp` and `k_min`, both required: kanso does
not pick the order of a book's members. Leverage before and after regular hours is not set
yet, so a block that declares it is refused and every entry outside 09:30–16:00 New York time
is refused; a block that names a daily target or a daily stop is refused too, since neither
exists in this version. The engine serves its strategies in the order they subscribed and
hands a point only to its own name's subscribers (`kanso doctor` checks the first), so neither
decides who is served first: a member's `submit_entry` is collected and returns `None`, and
once every member has handled the marker that closes the instant, the instant's entries are
placed — by the `edge_bp` the entry states, the predicted move less the round trip's cost at
the instant, highest first, an entry with none last; then by the member's rank, its
certificate's net per trade (above zero, on at least `k_min` sessions, or after every member
that is ranked), its `net_t`, the earlier `joined_at` and the strategy id; then by name. Each
is sized by its own member's rule first and then cut to the smallest of the book's room —
`min(capital, balance) × 4` less every member's open positions at the latest quote's mid or
their own cost, its resting entries at their limits and its market orders in flight at the
price they were sized at, over the entry's own round trip — the name's cap, and, for a taker,
what is left of the size the latest quote displays on its side, one budget per name, side and
instant: under `touch` and `through` the venue fills two takers of one touch from all of it
(`kanso doctor` checks it), and the book does not. Under the print rules the venue shares the
quote in force among every taker on it too, but by the quote and not the instant, and among
exits as well as entries, so an entry the budget places whole at a later instant on a quote
earlier takers drew from, or any member's exit, takes only what they left at the touch, and a
market order's rest walks one increment past it. The balance is the capital plus every
member's realised net profit.
An entry opposite to any member's position, working entry or entry in flight in the name is
refused, as is one its own rule sized below a lot or one the cut left below a lot, counted
by the cap that bound it; a smaller entry is placed and recorded with what was asked. Each
refusal is counted once, per member and per New York session — `book_closed`,
`outside_rth_unset`, `opposite_refused`, `below_c_min`, `name_cap`, `touch`, `room`,
`no_size`, and `unfilled` for a resting entry that filled nothing — and the run reports the
book's equity, its gross after each instant at which members asked for entries, and how many
of those left it at its room: the peak, the mean and the share are over the instants at which
members asked for entries, whether or not any was placed, not over every instant of the
window. **A member sends orders only through `submit_entry` and `submit_exit`.** Its entries
are the book's to place, as above; its exits are its own, sized by `submit_exit` never past
flat, counting its orders still working on that side (`docs/workspace.md`), and sent in the
handler. It may cancel its orders. Its other orders and modifies are refused, since the book
hands room only to entries it sizes, and an order kanso did not size can take a position past
flat or past the room — each by the layer that can see it. At run time, as `book_entry`,
naming the member, before the engine routes the order: kanso's own methods refuse
`submit_order`, `submit_order_list` and `modify_order` called by the member, a leg an
overridden `hedges()` returns, and the engine's `close_position`, `close_all_positions` and
`market_exit`, which send through `submit_order`; and what reaches the engine's own
`submit_order`, `submit_order_list` and `modify_order` past kanso's — called on its class, as
`Strategy.submit_order(self, order)`, or through `super(KansoStrategy, self)` — the book
refuses on the bus: the engine hands it an order's `OrderInitialized`, and a modify's
`OrderPendingUpdate`, before it routes either (`kanso doctor` checks it at no latency and at
20 ms), and the book lets through only kanso's own order, each once, and no modify at all. It
refuses an order in the name of a strategy that is no member as well, and names the member
that was running when an order was sent, where it can tell, not the one the order is in the
name of. So an order a
member builds itself and sends from a handler the engine runs inside the submission of
kanso's own (`on_order_submitted`) is refused like any other. Before anything runs,
`strategy_integrity` refuses in a researched strategy what goes past both (*The embargo*):
a command or a fill sent on the message bus, which the book does not hear, and taking the
book's handler off the bus; an event applied to an order by hand; and kanso's private sends,
which send whatever they are handed as the order kanso is sending, and which the book lets
through as that. A strategy the gate did not pass is held to the run-time layers alone — in
a book of one at no latency and at 20 ms each of those routes went out — and so is one that
reaches them by a spelling the gate does not follow (*The embargo*):
the book still refuses its orders through the engine's own methods, but a buy of a million
sent on the bus, reached by a name held in a string through `pickle` or the engine's
`resolve_path`, each handed out by an allowed module, passed the gate sized or not, and
bought a million more in a book of one and alone, at no latency and at 20 ms. An exit at market that cancels the member's exit resting on its side takes that
one out of the book's gross at once with no latency stated, since the cancel lands before
anything further is matched. The session clock is New York's for every member, whatever its
venue. A member is run at the book's capital and window; one with an attached
construct, a `book` policy or a level-two book is refused. No stage holds a book:
`portfolio.yaml` names no shared block and a stage node runs no ledger.

A version whose sleeve declares a `benchmark` has the hold of its first leg run beside the
stage rather than inside it: once the node stops, the backtest runner runs the hold over the
points that version's realised window is measured on, from the version's request with the
strategy replaced, and the hold is recorded on the same `stage_run` event as the window the
version realised. The two have the same periods, a halted window's included: the version is
marked over its whole view after a halt, and so is its hold. The paper and live gates difference the realised objective against the
holds of the same windows, joined as the windows are; a book recorded without its hold is
skipped with the reason rather than judged against nothing. A separate engine, because two
strategies in one account would share the book and the volume a fill walks.

## Promotion and demotion

**Promotion is the one thing kanso will not do by itself.** Everything else on this page
happens without a person: classification, research, certification, composition, paper
deployment, demotion, halting a stage. Moving a version onto real capital does not.

What moves a paper version to `promotable` is every paper gate of its plan passing, at least one
of them having judged, and every plan carries two, both required: `paper_forward` and
`forward_holdout`, each with both its parameters, since one given half its rule skips and a skip
passes. `paper_forward` is strict both ways: the version must have been on the stage for the
longer of the plan's minimum duration and its horizon multiple — a shorter window is a `fail`,
not a skip — and the objective it realised must fall **inside** the band struck for the paper
window it realised it over, above the band as much a fail as below it, because a stage that
out-performs its certification is not reproducing what was certified. Of the sleeve's card-stage
constraints it judges `max_drawdown` and `maintenance_margin` on the stage's own run, and a
breach of either is a fail. `forward_holdout`, below, holds the forward window to the certified
value as `embargoed_window` held the certification window to research's. `docs/cli.md` has the
pass. The realised objective is read on the capital of the version's first window for its
whole tenure: when the limits shrink a version's share while it keeps its `joined_at`, `deploy`
strikes the expectation again at the new share, while every window's returns are still divided
by the capital it joined at.

**The band is a prediction band for the paper window, not a confidence band of the
certification.** The realised value and the certified one are two estimates of one quantity,
the paper window's usually the shorter, and their difference varies as both do. Each fold of
a window of `m` periods varies as `s² × w(m)`, `s² = se² × N` the per-period dispersion the
certification window's `N` periods showed — its own error says so — so the band is

```
expected ± 1.645 × √(se² + se² × N × Σ w(m_k) / K²)
```

over the paper window's `K = [research] folds` folds of `m_k` periods. For a contribution or a
per-trade edge `w(m) = 1/m`, the variance of a mean, and in `K` equal folds of a window of `M`
periods the band is `expected ± 1.645 × se × √(1 + N/M)`. For a Sharpe `w(m) = (m − 1) / (m (m
− 3))`, the exact variance of a Sharpe of `m` normal periods — three times `1/m` at four, twice
at five — and a window any of whose scoring folds holds fewer than four periods strikes no
band at all, because a Sharpe of two or three periods has no variance: weighed by `1/m`, a
version that is what was certified landed inside 0.54 of the time over ten sessions and fell
below up to 0.18 of the time. `expected` is the certified value scaled to the folds the window
filled, since the objective scores a fold holding nothing as zero; a window that filled no
fold — a per-trade edge's that closed no trade — strikes no band either, since it realises
zero whatever the version is. The certified value is taken to have filled every fold of its own
window: one struck over a certification window that left a fold empty — the Monday-to-Sunday
week in four folds under *Certification, the plan and the certificate* — is that diluted value,
and a paper window that fills its folds is centred on it as if it were not.

Its coverage is nominal — ninety percent, a normal approximation — and the evidence states it
with the band, the periods it was struck for and what each fold held (`fold_periods`, against
`fold_minimum`). Simulated in October 2026, a version that is what was certified landed inside
0.87 to 0.94 of the time on normal, Student-t3 and sparse books of every family at every
length that strikes a band — 0.98 for a per-trade edge trading a few times a week over five
sessions — and 0.82 to 0.85 on a contribution whose periods are autocorrelated at 0.3; regime
shifts were not simulated. The interval
composition recorded — the bootstrap's band of the certification value — is not what paper is
judged against: a version behaving exactly as certified lands inside it 26% of the time over
five sessions against 122 and 76% even over 122, and above it as often as below. A short paper
window makes the band wide enough to hold a version that stopped working, which is what `cert
plan` warns about. A window too thin to strike a band fails, so the version is not promotable
until its paper window has grown enough — for a Sharpe, four periods a fold whatever the plan
chose. `live_drift` holds a live version to the lower end of the band struck for its rolling
window — opened back through its live tenure until it strikes one — which a version behaving
as certified falls below nominally one time in twenty, 0.014 to 0.075 of the time a look in
simulation. Each monitor pass is a fresh look over an overlapping rolling window, and nothing
spends that one in twenty across passes, so a live version behaving as certified is demoted
sooner or later by repetition alone. The bootstrap resamples periods or sessions independently
and ignores the serial correlation the objective's error allows for, so its `mdd_p95`
understates the drawdown of a book whose returns persist.

**The forward window is an extra check, never a replacement.** A version reaches paper only
from a certificate, and nothing about certification changes. `forward_holdout`, required in
every plan, asks of the paper window what `embargoed_window` asks of the certification window
— is the objective above zero and at least a stated fraction of what was certified — and asks
it only once the window can answer:

```
se_fwd   = se × √(N × Σ w(m_k) / K²)               the band's own term for the window
judged   once  periods ≥ required_periods
         and   expected ≥ resolve × se_fwd         resolve: 1 to 3, the planner's
passes   once judged, when  realised > max(0, min_fraction × expected)
```

`expected` and `se_fwd` are struck exactly as `paper_forward`'s band is, by one function, and
`se_fwd` is that band without the certification value's own error: the error of the paper
window's value if the version is what was certified. At `resolve` one, a true edge equal to
the certified value stands one forward error clear of zero when the gate first judges. Before
that the gate **fails** — it does not skip, because a skip passes and the version would be
promotable on `paper_forward` alone — and its evidence carries the window's `periods`, the
`required_periods` it judges on no fewer than, `N × (resolve × se / value)²` and never fewer
than one a fold, a Sharpe's four — a window holding fewer is cut into folds shorter than a
period, one of which can strike a band alone — and `se_fwd`. A window filled evenly judges at
`required_periods`; a Sharpe's fold weighs more than `1/m`, so a Sharpe's window judges about
two or three periods a fold after it; and a value certified with an error of zero, which states
no dispersion, is one no window judges. Every pass states the window's power beside it:
`resolves = 2.49 × se_fwd`, the true value a one-sided five-percent test detects four times in
five, `pass_at_expected = Φ((expected − bar) / se_fwd)` and `pass_at_zero = Φ(−bar / se_fwd)`;
at a `min_fraction` of zero a version with no edge at all passes half the time once judged, and
the evidence says so in numbers. `pass_at_zero` is the chance at one pass. Once the gate has
judged it judges again at every monitoring pass, and a version is marked `promotable` at the
first pass at which every paper gate passes, so the chance that `forward_holdout` passes a
version with no edge at some pass is higher than `pass_at_zero`, and nothing states that
chance. It reads only what the version did from midnight of the hypothesis's `windows.forward.start` on — under a per-trade objective no
trade opened before it, wherever it closed; under a returns objective every period from it on,
so what a position opened before it made after it counts; and, under a return period that does
not divide a day on a stage that opened before it, not the first period that may have opened
before it, nor, under a per-trade objective, a trade closed inside a period not counted,
wherever it opened, since a trade belongs to the period holding its close — over every window
the version has closed on the stage since it first joined: a redeploy adds a window and
restarts nothing. With no stage record, no expectation, or an expectation that records no error
or period count, it skips and says so, as `paper_forward` does.

**What it costs is time, and at a low trade rate a great deal of it.** A mean's error falls as
the root of the periods behind it, so the wait to judge grows as `resolve²` and as the square
of the certified value's error over the value. Take a weekly lane researched over 720 weeks
whose research mean, 40 bp a week ± 11.5, stands 3.5 errors clear of zero, trading once every
four to eleven weeks. At `resolve` one it first judges after 60 forward weeks; after 52 its
forward error is ±43 bp a week (`11.5 × √(5,038 / 364)` over a research window of 5,038 days),
it resolves 107, and the research mean is 0.93 of an error from zero, on five to fourteen
trades. At `resolve` two it waits about 240 weeks and at three about 540, and a certified value
half the research one multiplies each by four — and research's value is the optimistic one,
since selection inflated it. Since `promote --live` takes only a `promotable` version, no
version marked `promotable` from this release on reaches live capital before `forward_holdout`
has judged it; one marked before it stays `promotable` (below), and `promote --live` takes it.
The planner sets that wait when it chooses `resolve`, blind to every metric; `kanso cert plan`
states it for the operator on its `forward` line, from the best card — never fewer periods than
the gate judges on, one a fold or a Sharpe's four — and the planner never sees it.

**A plan pinned before `forward_holdout` was required promotes nothing.** The monitor reads
the pinned plan as written, and nothing re-checks it against the toolbox between a `cert run`
and a pass, so before it judges a paper version it holds the plan to the required paper gates
itself: one that lacks `forward_holdout`, or names either paper gate without both its
parameters, judges nothing and marks nothing, and the outcome says what it lacks and names
`kanso cert plan ID --replan`. Only the paper stage's part is held to — a cert-stage complaint,
such as a search correction the lineage has outgrown, does not stop a version already deployed —
and a version already `promotable` stays so, because a pass marks and never unmarks. `cert plan`
and `cert run` refuse such a plan too (exit 3), as they refuse any plan this toolbox can no
longer run.

Each version a stage runs over a forward day is a look of its sleeve's lineage, and so is each
replay that reads one (*Hold-out looks*). `forward_holdout`'s evidence says which look the
version is and how many the lineage has taken (`look`, `looks`, `lineage`), and it judges by
the plan's `resolve` and `min_fraction` at any of them.

`--as NAME` is the whole of the approval. There is no environment fallback, no default and
no way to configure one. The approval is recorded against that exact version before anything
moves, and without `--as` the command changes nothing and **exits 4**:

```
$ kanso promote demo_mr@1 --live
error: promote: moving demo_mr onto the live stage is a named operator act
remedy: kanso promote demo_mr --live --as NAME
```

Exit 4 is its own code because a missing approval is a missing *act*, not a broken
precondition. Everything else in the way is exit 2 — a version the monitor has not yet found
promotable, and then, once it has, a live stage with no capital left to fund it. The two
below are the same command before and after a `kanso monitor run`, which is what moves a
paper version to `promotable`:

```
$ kanso promote demo_mr@1 --live --as leo
error: demo_mr@1 is paper, not promotable
remedy: only a promotable version makes this move

$ kanso promote demo_mr@1 --live --as leo
error: stages.live has no capital left to fund demo_mr@1
remedy: raise stages.live.capital, or demote what holds it
```

With the version promotable and the stage funded, the approval is recorded and both stages
are redeployed:

```
$ kanso promote demo_mr@1 --live --as leo
promoted   demo_mr@1 · live
approved   leo at 2026-09-06T01:02:49.802043+00:00
live       1 version(s) · 20,000 · 20260906T010252Z-live-3e932eb
paper      0 version(s) · 0 · no node ran
```

Because the approval is recorded against the version rather than read from the file,
**editing `portfolio.yaml` by hand can never move real money**: the file says what is
deployed, and the record says what was allowed. An execution client declaring
`capital: real` holding a version with no approval on record is refused at deploy, under the
same exit 4.

**Demotion is automatic and needs no one.** A live version that fails any live-stage gate is
demoted by the monitor; `kanso demote` does the same by hand. It is symmetric with
promotion — back to paper, or retired when a newer version already holds the stage — and the
stages that are not halted are redeployed after:

```
$ kanso demote demo_mr@1
demoted    demo_mr@1 · now paper
paper      1 version(s) · 40,000 · 20260906T010253Z-paper-54f7c28
live       0 version(s) · 0 · no node ran
```

The asymmetry is deliberate. Taking risk off needs no permission; putting it on does.

**The monitor demotes in a child of its own process.** Each redeploy builds a trading node
and replays everything its stage has not replayed — a stage's clock moves only when it is
deployed, so that is everything loaded since its last deploy — beside the hold a benchmark
objective differences against, and the monitor is a process that runs all day: what a node
allocated in it would never be given back. So a pass makes the demotion in a child it
watches, the same `kanso demote` makes in yours, and keeps only the child's report: the
strategy file, the stages, the sessions, the stage records and every event are written by
the child, and are the ones the monitor would have written, window for window and intent for
intent. Measured in a fresh monitor process on the suite's synthetic saw-tooth, a pass that
demoted a live version and redeployed paper over a month of new daily bars raised the
monitor's own peak by 35.2 MB when it demoted itself — 40.4 MB over nine months — and by 1.0
to 1.1 MB in a child, as much as a pass that only judges moves it (0 to 1.1 MB). Nothing
bounds the child: a demotion takes a failing version off real capital, so no memory share
and no wall time may refuse one, and a `research stop` that lands while it runs leaves it to
finish, as nothing stopped a demotion the monitor made itself. A refusal in the child
reaches the pass as the same refusal, recorded against the version as any other.

There is one exception to demotion, and it is the stronger act rather than a weaker one: a
live version that breaches the stage's daily loss limit **halts the stage** instead of being
demoted, since demoting into a halted stage would change nothing about the money. A halted
stage stays halted until the operator clears the switch — a redeploy that cleared it by
starting a node would make the switch advisory.

## Escalation

kanso escalates seven things and nothing else: `misaligned`, `cert_failed`, `promotable`,
`demoted`, `deploy_blocked`, `compose_blocked`, `explored`. A `compose_blocked` entry's subject
is a hypothesis whose passing certificate could not be composed; it carries the refusal's own
remedy, or `cert show` and `strat compose` where the refusal has none. Each entry names its subject and the commands that
kind offers over it. An `explored` entry's subject is a hypothesis kanso wrote and did not
register — `hypotheses/<id>/` as a draft — and it offers `hyp validate` and `hyp add` and
nothing further: whether a model's idea deserves a lane is yours to say. Its summary leads
with what the draft's seed scored as one more card of its parent, beside the parent's best
measured the same way.

```
$ kanso inbox
unread     1 escalation(s)
6047d3cd promotable     demo_mr@1           demo_mr@1 passed every paper gate (paper_forward, forward_holdout) and is ready for real capital
         kanso strat show demo_mr@1 · kanso promote demo_mr@1 --live --as <your name>
file       /…/escalations/inbox.md
```

`escalations/inbox.md` is append-only and never rewritten; read state lives in `state.db`,
which is what says which entries are unread.

**Acknowledging is never approving.** `kanso inbox ack ID` writes one timestamp and stands
for no decision: the actions the entry offers are still there to take, and an agent that
acknowledged a `promotable` entry has been told about a possibility, not given permission to
act on it.
