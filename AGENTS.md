# kanso — instructions for changing this package

This repository is the `kanso` framework: a released Python package, versioned by semver.
It is its own reference. `docs/` states what every part of it guarantees and refuses, the
tests state it again in a form that fails when it stops being true, and the two are changed
together or not at all. There is no design document, no decision log, no backlog and no build
plan; if something is true of kanso and is written down nowhere, that is a gap in `docs/` or in
the suite, and the fix is to close it rather than to write a note. A known limitation is one
such truth: it is stated on the `docs/` page beside the behaviour it limits, and pinned by a
test there.

`docs/maintainers.md` is the other side of this file: repositories, the development loop,
promoting an extension upstream, releases, and running the daemon as a service. Maintainer
skills live in `skills/` — link that directory into your tool's skills path.

## The standing invariants

These are the properties the rest of the package is built on. Each one would be easy to
lose in a change that looks local, so each is enforced somewhere you can read.

**kanso never invokes git.** No `git` subprocess, in a workspace or anywhere else — no
`init`, commit, branch, tag, worktree, reset or object write, by itself or on an operator's
behalf. Committing a workspace is the operator's business; versioning the file research
mutates is kanso's own, content-addressed in the state store. `tests/workspace/test_no_git.py`
and `tests/cli/test_no_git.py` spy on every process launch and fail the moment one is git.

**The core knows no vendor and no broker.** One package per outside party:
`data/adapters/<vendor>/` for a pure data vendor, `nautilus/adapters/<broker>/` for a broker.
A broker's package declares venues and nothing else that trades: the venue model research
inherits for each venue it serves, and the engine claims that rests on — never an execution
client, a live feed or an account's credential. It may also carry that party's public-history
loaders and reference provider, exposed as an `ADAPTER` the data registry discovers. Nothing
outside that package names a vendor, an endpoint, a vendor field or a vendor symbology.
Mapping to engine types and kanso schemas happens at the adapter boundary. Provider specifics stay inside `models/` the same way. The isolation
tests (`tests/data/adapters/`, `tests/nautilus/adapters/`, `tests/models/`) are a source
scan and an import-graph check, and they read the names from the adapter directories rather
than from a list, so a new adapter is scanned without anyone remembering to add it.

**An adapter is enabled by its credentials, never by installation.** There are no extras.
The full suite, `kanso doctor` and the demo are green with every vendor and broker
credential unset, and CI has no credential at all, which is what proves it. The suite is
offline in its entirety: there is no `live` marker and no credentialed test, because a test
CI never runs is a promise nobody keeps. Credentialed acceptance is a maintainer-driven CLI
run against the live vendor or the broker's public API, recorded in the pull request body
(`docs/maintainers.md` §2).

**Availability, not observation.** Every catalog point's `ts_init` is the instant its
information became public and `ts_event` is its economic reference time; `ts_init >=
ts_event` always, and the engine orders by `ts_init`. Never derive `ts_init` from
`ts_event` or from ingest time. A delayed dataset whose `ts_init` does not come from a
declared publication rule is refused at write (`data/publication.py`). A forecast's decision
instants are the calendar's scheduled closes — early closes among them, as measured dated
facts — less the declared lead, never read off the data; a panel slot holds only the points
whose `ts_init` falls in it; and a split rescales only the points stamped at or after it, so
what a forecaster was handed at an origin never changes with the window's end.

**Costs are applied once, by the runner, in the extraction.** Commission — in basis points
and, where the model states it, per share — slippage — in basis points, and, on a fill that
took liquidity where the model states it, in ticks of the instrument's increment no further
than its order's limit — and half the spread each side, the half-spread and the slippage in
basis points where the price does not already carry the spread, which is read off each fill
and never off its name: a fill struck at the touch — a buy at or above the ask of its name's
last quote at or before it, a sale at or below that quote's bid, or any fill on a venue that
matches a level-two book — carries the spread and is charged neither, and a fill struck at a
print or a bar's close inside the quote, or with no quote before it, pays both — or, on a
fill that rested on the book under a venue model that states a maker's schedule, `maker_bps`
of its notional and `maker_per_share` on each share alone —
plus, on a sale, the sell-side fees the model states, maker or taker —
are deducted per fill in `nautilus/backtest.py` and nowhere else. One application means one
number: a card and a certification gate read the same arithmetic, and a cost model can be
re-applied to recorded fills without re-running anything. The per-fill arithmetic
lives in `nautilus/costs.py`, and the harness calls it to keep its balance equal to the
equity the runner strikes; the reserve it sizes with is a separate and deliberately larger
estimate, and it charges nothing itself. The simulated venue charges nothing to keep it that
way — and it charges nothing because kanso's resolved instruments leave their maker and
taker rates at zero, not because the venue is configured fee-free, so an instrument that
arrives with a non-zero rate double-counts silently. A screen's hurdle is the same arithmetic
applied to no fill (`kanso.screen.hurdle`): it strikes a round trip with `fill_cost` on the
resolved venue model, sets it beside a gross move, and books nothing. So is a certificate's
timing null (`kanso.criteria.timing`): it charges every fill of the subject's trades, moved to
other sessions, with `fill_cost` on the subject's venue model as the runner charges a fill
struck at that close — never a maker's, touched where the quote says so and on a venue that
matches a level-two book always, as the runner counts it — and books nothing either. A
forecaster places no order and is charged nothing: its objective is a loss against a naive
forecast, the forecast path books no fill, cost or equity return, and `nautilus/costs.py` is
never called from it.

**The embargo is code.** A backtest request may name only a window the hypothesis declares,
and the card path accepts only the research window. A card runs in a child process with no
path to any catalog — the parent reads the window and serialises the points across, and the
child re-checks them against the window it was asked for. Never add a route by which
research could reach the certification window, and never replace the refusal with an
instruction to a model. A forecaster's card is held the same way without the engine: the parent
builds its decision panel from the window a card may name and streams it to a catalog-less child
one decision instant at a time, writing what became public by an origin only after the child has
answered the origin before it, so no later point is in the child or its pipe when it answers; no
reference struck on a certification window is stored, and what research is shown of a
certificate stays the ids of its failing gates. Until a forecaster passes, its certification
window is read by `kanso cert run` alone, once none of its research gates has refused it, and the
read is recorded before it is made, so a run that dies in the window is still a look
(`certify/looks.py`). `kanso forecast next` and `kanso forecast issued` are the only other
commands that read past a forecaster's research window, and they serve no part of research:
`next` runs the forecaster to the last session to close, and `issued` computes the outcomes its
forecasts met. Until a passing certificate of the same bytes stands under the registered
objective, forecast block and windows, and the newest card of those bytes still answers as the
card it judged, both build their panels from `kanso.forecast.seal`'s catalog. It asks for no
instant of the certification window and drops what is published later about its days, so those
sessions stand as sessions without data. Only `corporate_action` points are read across it, to
check splits, and none reaches a forecaster. Only `cli/forecast.py` names `forecast/live.py`,
and no other module reads what it records. A number is printed under `certified` only with that
certificate, no dataset of unknown publication or vendor-adjusted among those it reads, and every
input no older than research was scored on (`tests/forecast/test_isolation.py`,
`tests/forecast/test_live.py`).

**Only `strategy.py` is mutable by the research loop.** Everything fixed lives in the
package. A proposal that names another file, does not apply, changes nothing, or produces bytes
already carded under the same pins is a wrong answer that takes the retry ladder; it never
becomes a card.

**kanso deploys nothing.** A composed version is where kanso stops: no command puts a
version on a stage, promotes it onto real capital or demotes it, and no extension kind adds
an execution client. Never add a path that moves capital. The approvals and sessions tables an
earlier kanso wrote stay in the store and keep their rows, and no module reads or writes them
(`tests/state/test_state_inert.py`); the modules that deployed, monitored, replayed and traded
are gone, and `tests/test_decommissioned.py` fails the moment a kept file names one.

**kanso places no order.** The engine runs only as a backtest over a window the catalog
holds: no trading node, no live feed, no data or execution client and no paper or live
session. A card and a certificate strike every fill on kanso's own simulated venue.
`tests/nautilus/test_no_order.py` reads every module of the package and fails the moment one
imports `nautilus_trader.live` or `nautilus_trader.system`, names a trading node or a live
client, or derives a class from a data or an execution client.

**One data model, and one evaluation path for each kind of construct.** A strategy is carded
and certified by the engine runner (`nautilus/backtest.py`), a forecaster by the forecast runner
(`forecast/runner.py`), and neither is ever run through the other's. Both read the catalog
through backtest's readers (`market_points`, `_custom_points`) at `ts_init`, and a version pins
the engine version it was certified under. A forecaster's certification answers its research
window again before the hold-out is read, and once more in the stream that reaches it, and is
refused unless every answer equals the card's stored one bit for bit — a tolerance of zero.
`kanso forecast next` holds its forecaster to the same before it gives a number. A certificate's
report records the numpy, Python and platform it was answered on, beside the engine version the
certificate pins.

**A run optimises exactly one scalar.** Constraints are gates, never terms in an objective.
A forecast hypothesis declares one target, and its horizons are averaged with equal weights in
units of the strongest naive's loss — the objective's definition, not a choice.

**Agents decide, the framework evaluates.** Which gates, which thresholds, which constraints
and which construct are chosen at runtime by a model from catalogues that declare
capabilities and ranges. There are no default plans, no default thresholds and no non-LLM
fallback for a decision an agent is supposed to make: with no model configured the step
exits 2. The framework's own opinions are structural invariants and the construct taxonomy,
and nothing else. One of those invariants is that a search is priced: every objective is
claimed by exactly one deflation gate, the one whose library file `deflates` it, and once a
hypothesis's `n_trials` — every card it has — and the `prior_trials` its family declares —
the offline grid that chose its seed, which every count pricing the search adds
(`records.prior_trials`) and `n_trials` never does — reach two, a plan that leaves that gate out,
or names it without its threshold, is refused — by the planner's own check, and again by
`cert plan` and `cert run` on a plan already pinned — with `kanso cert plan ID --replan` as
the way out. Whether a search is corrected for is not a decision; how high the bar sits is,
and stays the model's. `criteria/library.py` holds the rule and
`tests/criteria/test_library.py` fails when an objective has no gate or a plan escapes it.
That includes how high it sits at a lineage's later look at its hold-out: every certificate
of a hypothesis's lineage — every registered hypothesis joined to it by `derived_from` — at a
certification window sharing a day with the one its subject is read on, which the file the
run that carded the subject pinned declares, is a look, but one that read no window: one
struck on a snapshot that cannot support a claim, or a forecast's that a research gate refused.
A forecast's recorded read that left no certificate is a look too. The looks are counted by
`certify/looks.py`, recorded on the certificate and shown to the planner beside `n_trials` with
what a threshold bounds across them — a false pass up to the sum of each look's complement of
the threshold its correction judged it by, one for a look whose correction judged nothing, under
a plan that carried none or because the gate skipped, which passes; `L × (1 − threshold)` only
where all `L` judged by one, and never the threshold — and wherever the gate judges, at every
look, it judges by the threshold the plan pins, raised for the correction's own earlier readings of
the search to `threshold ** (1 / S)` (`criteria/gates`, `priced`), so that its readings so far,
each struck there, pass noise with the threshold's complement together; struck as each was,
over `S` they pass it under `1 − threshold ** (1 + ln S)` where every reading was struck so — a
reading recorded before readings were priced was held to the threshold and adds its whole
share, `1 − threshold ** (S₀ + ln (S / S₀))` over a first `S₀` struck that way — and the planner
is shown the chance realised from the level each reading was held to (`readings_bound`) beside
the looks. A look's complement is its size only where the
correction resampled the trials' stored series (`criteria/reality.py`, a studentized reality
check whose size `tests/criteria/test_reality.py` holds at or under it on the searches of noise
it builds — independent, correlated, cloned, unequal-scale, sparse and skewed trials, a few
stored among many unstored, and returns that persist as an AR(1) up to 0.8, alone and beside a
shared factor — and on nothing it does not build); the expected maximum it falls back to — no series kept, too few
stored rows to price the rest, or fewer than fifteen independent periods to resample — holds
no size, and the planner is told so. `tests/certify/test_looks.py` fails when the count moves a verdict.
The objective itself is the classifying model's to name, from the set the toolbox's
`applies` admits; the predicate bounds the set and picks nothing in it. Another invariant is
that a contribution, which rewards trading less once every trade loses, is scored only
beside `edge_per_trade` with both its thresholds set: the gate's library file declares it
`required_for` both contributions, and classification and `hyp validate` refuse it missing.
A third is that an absolute objective's timing is told from its exposure: `entry_timing`, a
cert gate, is declared `required_for` `wf_contribution_bps` and `wf_sharpe_net`, so every plan
for a hypothesis scored on one carries it with `max_p` set and never excludes it — refused by
the planner's own check, again by `cert plan` and `cert run` on a plan already pinned, and by
`cert run --sha` of a card scored on one under a plan made for another objective — and `max_p`
stays the planner's. A cert gate that guards an objective is a plan's to carry and
never one of a hypothesis's card gates (`required_card_gates` reads the card stage alone).
A fourth is that a plan holds what certification judges: its gates are cert gates, a planner
naming or excluding a gate the toolbox no longer holds — a paper or live gate, `parity_replay`
— is refused, and a plan pinned before that holds them is read as not naming them
(`pinned_complaints`), never refused or replanned for them. Another is that a forecast is
scored by a loss consistent for the functional its target declares — strictly so where the
target's law is continuous — the `applies.functional` and `applies.support` clauses bound the
set and `tests/forecast/test_losses.py` fails when a pair the catalogue admits is not
consistent — against the strongest forecaster of the package's same-information naive library
on the window being read, chosen per horizon after the fact under the objective's own weights,
which can only favour the naive (`forecast/naive.py`), and never a naive a model or an operator
names. `holdout_skill` is declared `required_for` every forecast objective and judges at the
plan's `max_p` divided by the size of the forecast family the operator declares, and
`forecast_calibration` is `required_for` the quantile and probability objectives; their
thresholds stay the planner's and the classifier's. A forecaster is never certified at a stall:
a stall judges its research gates on research data and reads no certification window. `kanso
cert run` alone certifies it, and its certificate composes nothing.

**Runtime dependencies are exhaustive.** `nautilus_trader`, `pydantic`, `typer`, `pyyaml`,
`httpx`, `numpy`, and the standard library. `pyarrow`, `pandas` and `msgspec` are reachable
only as the engine's own transitive dependencies and only where its API hands them to you.
`httpx` serves `models/` only. Adding a runtime dependency is a deliberate change to
`pyproject.toml` argued in the commit body; an adapter that would need one is not
admissible.

**Pure Python.** kanso ships no compiled artefact of its own. The only Rust it executes is
NautilusTrader's, through `nautilus_trader.core.nautilus_pyo3` — adapter network I/O uses
its `HttpClient` with `Quota` rate limits.

**Secrets live only in environment variables**, resolved by standard name from the
workspace `.env` and then the ambient environment, sent in a request header and never in a
URL path or query string, because URLs reach logs, manifests and `doctor --report`. No
credential appears in anything kanso writes.

**No notes, learnings, summaries or progress reports** — not in this repository, not in a
workspace. The tests, the diff, the cards, the certificates and the state store are the
record.

## Toolchain

`uv` for everything.

```bash
uv sync
uv run pytest --cov-fail-under=85    # the gate CI runs; drop the flag for a partial run
uv run ruff format
uv run ruff check
uv run mypy src
```

Python ≥3.12; `nautilus_trader>=1.231.0,<1.232`, one requirement for every supported host
(macOS 26+ arm64, Linux x86_64). Tests use `pytest`, `pytest-cov` and `hypothesis`, make no
network call and are deterministic; the `synthetic` loader and the `mock` model protocol are
the fixtures.

## Conventions

- Every CLI command takes `--json` and prints exactly one object under it, exits with the
  codes `docs/cli.md` lists, and has at least one integration test. It states those codes
  beside its definition with `kanso.cli.commands.declares`, with whether it can call a model,
  write the workspace or read the state store; `kanso commands` lists them, and
  `tests/cli/test_commands.py` holds them to `docs/cli.md`'s table.
- Every schema is a pydantic v2 model in `schemas/` with one property test.
- Docstrings state the contract a module implements in words, and record the
  NautilusTrader facts it relies on with the engine version. They never point at a document
  outside this repository.
- `from __future__ import annotations` everywhere. No `print()` outside `cli/`. Raise
  `kanso.errors.{PreconditionError, ValidationError}` — each carries the
  message and, wherever there is one to give, a remedy that is a command the reader can run.
- A new state table ships as a new file in `src/kanso/state/migrations/`, never as an edit
  to an existing one. The package's schema version follows from the newest migration file;
  nothing is bumped by hand.
- Conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`) on a branch named for
  the change. Semver per `docs/maintainers.md`.

## Two rules paid for in defects

Both were learned the expensive way during the build and are cheap to keep.

**A fixture is a claim about the world, and is worth what its evidence is worth.** Eight
defects in the first data adapter reached a suite of 3,492 tests at 100% line coverage,
because every fixture recorded what its author expected the vendor to do rather than what
the vendor was measured doing: an option key asked of the wrong reference endpoint, a
listing requested under a version prefix that answers 404, a page four times wider than the
endpoint serves, a signed `Host` forwarded to a transport that sets its own, an empty page
read as an entitlement refusal — which tells an operator to buy what they already own. Every
one was invisible offline and obvious in one live call. So: record the measured response,
say where it came from, and drive an adapter against its real source before calling the work
done. Coverage tells you which lines ran, never whether the fixture resembles the source.

**A test that recomputes a timestamp the product already took is asserting that no clock
moved between them.** Five did, and one failed CI at 00:13 UTC when a definition was
resolved either side of midnight and the two checksums differed. Pin the input, freeze the
clock, or accept either instant the call spanned — never leave it to the hour the suite
happens to run at.

## Definition of done

1. `uv run ruff format --check`, `uv run ruff check` and `uv run mypy src` clean.
2. `uv run pytest` green. The enforced floor is 85% of lines in `src/kanso`; the tree is at
   100%, and a change that lowers it has shipped lines nothing runs.
3. `kanso doctor` green in a fresh workspace, and the demo sequence in `README.md` runs end
   to end with every `KANSO_*` and vendor variable unset.
4. `docs/` changed in the same commit as any operator-visible behaviour — a command, a
   workspace file, a refusal, a skill — and the tests with it. The PR body says why.
5. CI green on macOS arm64 and Linux x86_64, on both Python versions, before it merges.

## Working style

- Small commits, each green. Prefer deleting code to adding it. If a component can be a
  function, it is not a class.
- When the engine's API is unclear, read the installed source rather than guessing:
  `uv run python -c "import nautilus_trader, inspect; ..."`. Check
  `src/kanso/nautilus/facts.py` first — it asserts what this build relies on, and
  `kanso doctor` re-checks every claim against the installed engine and names the ones that
  no longer hold.
- **A fixture is a claim about an outside party, and it is worth what its evidence is
  worth.** Eight defects reached a green suite at 100% line coverage during the build
  because the fixtures encoded what an author expected instead of what the vendor did.
  Coverage says which lines ran, never whether the fixture resembles the source. Drive an
  adapter against the real thing before trusting it, and record the measured response.
- Prose fails the same way. Every command a document shows must have been run, and if the
  code and the explanation disagree, the code is what happened.

## Where things are

| directory | what it holds |
|---|---|
| `cli/` | every command, its `--json` object and its exit codes |
| `schemas/` | a pydantic model for every file kanso reads or writes |
| `state/` | the store and its migrations |
| `data/` | the catalog, manifests, snapshots, loaders, instruments, `adapters/<vendor>/` |
| `nautilus/` | the strategy base, the runner, the venue, `facts.py`, `adapters/<broker>/` |
| `classify/` | the construct catalogue and the classifier |
| `criteria/` | objectives and gates, with the declared toolbox in `library/` |
| `hyp/`, `research/` | registration, the loop, the driver, the daemon, alignment |
| `screen/` | screens: the measure library, the measurements, the data a screen needs |
| `forecast/` | the forecast path: targets, losses, the decision panel, the naive library, the lock-step runner and its child, the sealed catalog and the forecast of the sessions ahead |
| `certify/`, `strategy/` | the planner, certificates, composition and versions |
| `models/` | the register, the router, the two wire protocols and the mock |
| `inbox/` | the escalation kinds and the append-only file |
| `skills/`, `templates/` | what ships into an operator's workspace |
