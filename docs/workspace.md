# The workspace

A **workspace** is a plain directory holding `kanso.toml`. Everything one experiment needs
lives in it — the configuration, the credentials, the market data, the hypotheses, the
research history, the certificates, the composed strategies and the book — and nothing
outside it is read or written except the process environment and the installed package.

`kanso init <dir>` scaffolds one. Every command afterwards finds it by walking up from the
current directory to the nearest `kanso.toml`, so commands run from anywhere inside. Outside
one the answer is `not inside a kanso workspace: no kanso.toml at or above <dir>` (exit 2),
naming the directory it started from. `--workspace PATH` (`-w`) names one explicitly.
Running a command from inside a lane directory (`runs/<lane>/<hyp>/`) resolves to the
workspace that owns the lane rather than to the lane, because the interactive research loop
works with its cwd set there and a lane is not a workspace.

**Two workspaces on one host share nothing.** Not the state, not the catalog, not the
credentials — an adapter resolves its key from the workspace it is acting on, at the moment
it acts. That is the unit of separation: a strategy on one account and a strategy on another
belong in two directories, not in two sections of one file.

This page is about the files. `docs/concepts.md` is the vocabulary they are written in,
`docs/cli.md` is every command and every exit code, and `docs/adapters.md` is what a vendor
or a broker adds to a workspace.

## kanso never runs git

No command in kanso invokes git — not `init`, not `commit`, not a branch, a tag, a worktree
or a read. A workspace may sit inside a repository, in a subdirectory of one, or nowhere near
one, and the three are identical to kanso. `kanso doctor` reports an enclosing repository
(`enclosed by a repository at …`) by looking for a `.git` entry on the filesystem and does
nothing with the answer.

The consequence is that **committing is yours**. kanso versions the files it owns by content
instead: `hypothesis.yaml` is pinned by the sha256 of its bytes, every card's `strategy.py` is
stored as a blob under that sha, certificates carry the certified bytes beside them and
`impl/<version>/` holds verbatim copies. That is enough to answer "which code produced this
number" without a repository, and it is not a substitute for one. A tool that committed on
your behalf would be deciding for you what a revision means and when a piece of work is
finished, which are the two decisions least worth automating.

`init` writes `.gitignore` if there is none and **appends** to one that exists, under a
`# kanso` header, never adding an entry already present. The entries are:

```
.env
state.db
state.db-journal
state.db-wal
state.db-shm
envelope.yaml
runs/
sessions/
strategies/*/impl/*/__pycache__/
hypotheses/*/results.tsv
catalog/.cache/
# Uncomment to keep market data out of git (recommended for anything beyond demos):
# catalog/
```

`catalog/` is deliberately left commented for you to decide: a demo's synthetic bars are
worth committing and a decade of vendor minute bars is not. `kanso skills sync` appends a
second `# kanso` block for the skill links. `kanso doctor` counts the entries it finds and
never edits the file.

## Who writes what

| path | written by | yours to edit |
|---|---|---|
| `kanso.toml` | `init` | **yes** — the whole file |
| `.env` | `init` (empty, mode 600) | **yes** — kanso reads it at each use and writes it never |
| `models.yaml` | `init` | **yes** |
| `hypotheses/<id>/hypothesis.yaml` | `hyp new`, `classify`, `hyp explore` and `screen draft` (a draft, in a directory each creates) | **yes**, between runs |
| `hypotheses/<id>/program.md` | `hyp new`, `hyp explore`, `screen draft` | **yes**, between runs |
| `screens/<id>/screen.yaml` | `screen new` | **yes** |
| `screens/<id>/specs/` | `screen run`, the loader specs its fetches were made with | no — a record of what was fetched |
| `screens/<id>/<sha7>-s<snap7>-v<ver7>.yaml` | `screen run` | no — a rendering of the result `state.db` records |
| `demo.yaml` and other loader specs | you (`init --demo` renders one) | **yes** |
| `mock/responses.yaml` | `init --demo` | **yes** — the mock register's scripted answers, one per task class; every `params` is a list of `{name, value}` pairs, the shape a provider constraining an answer accepts and kanso reads back into a map; every `propose` answer carries `tags` from `kanso.schemas.TAGS`, as a real model's must; every `classify` answer names its `objective`, one of the ids the hypothesis admits; the script wraps, so a second hypothesis classified against it gets the first one's answer; `{{call}}` in any string of an answer is replaced by the ordinal of the call, which is how a wrapped script still proposes bytes the loop has not carded |
| `kanso_ext/` | you | **yes** |
| `AGENTS.md`, `CLAUDE.md` | `init`, if absent | **yes** |
| `.gitignore` | `init`, `skills sync` (append only) | **yes** |
| `instruments.yaml` | `data instruments resolve` | **four fields only** — see below |
| `portfolio.yaml` | `init`, then certification, `deploy`, `promote`, `demote`, `strat retire` | **stages and limits only** |
| `hypotheses/<id>/strategy.py` | `hyp explore` or `screen draft` for a draft, then research, after every keep that moves the hypothesis's best | no — it is the best-so-far |
| `hypotheses/<id>/results.tsv` | research, rendered from state | no |
| `envelope.yaml` | `env detect` | no — `[env]` in `kanso.toml` is the override |
| `state.db` | kanso | no |
| `catalog/` | `data load`, `sync`, `backfill`, `snapshot`, `instruments resolve` — and the instrument store by `instruments resolve` alone: a validation and a registration resolve in memory, and a run reads the store | no |
| `runs/` | `research begin`, the daemon, `state prune` (its copy of `state.db`) | no |
| `sessions/` | replay, parity, stage nodes | no |
| `certificates/` | `cert plan`, `cert run` | no |
| `strategies/` | `strat compose` | no |
| `escalations/inbox.md` | `init`, then kanso, append-only | no |
| `<skills target>/kanso-*` | `skills sync` | no (symlinks) |

Nothing in that table is enforced by a file mode, and there is no lock. What makes the split
hold is that **every fact has exactly one authority, and for the facts that matter it is not
the file you would be tempted to edit.**

`state.db` is the authority for which hypotheses are registered and at what pin, every card
ever run, its bytes and what it was measured from, the `best` pointer, certification plans and
certificates, approvals, which escalations have been read, model spend and the queue. The
files are the authority for what the catalog holds (the manifests), what a composed version
is and what state it is in (`strategy.yaml`), how a stage is configured (`portfolio.yaml`),
the lane plan (`envelope.yaml`) and which sessions exist (the directories). Where the two
overlap — a certificate, a deployed version — the file is a rendering and state is the
record.

So editing a file kanso owns is not a way to change kanso's mind. Depending on which file it
is, the edit is ignored, silently reverted on the next write, refused by name, or believed at
your own risk. Each section below says which.

## What the workspace refuses

Every one of these is a refusal against workspace state, and each is explained where its file
is. Exit 2 is a precondition the workspace or the engine forbids; exit 3 is input you wrote
that is wrong; exit 4 is an operator act that is missing rather than a fault.

| you do this | you get |
|---|---|
| run a command outside any workspace | 2 · `not inside a kanso workspace` |
| `kanso init` over an existing `kanso.toml` | 2 · a workspace is scaffolded once |
| leave a typo in `kanso.toml` | 3 · `unknown key '<section>.<key>'`, from every command |
| write a ticker that is a YAML boolean — `ON`, `OFF`, `YES`, `NO`, `TRUE`, `FALSE` — bare in a loader spec | 3 · naming the field and the ticker's place in it; quote it, `"ON"` (`catalog/`) |
| write a key YAML reads as anything but text — `null:` or `~:`, `on:`, `yes:` or `true:`, a bare number or date — in any workspace file, a loader spec and the mock register's script included | 3 · naming the key's place and what YAML read it as, before any field is checked; quote it, `"on":`, or name the field as the schema does |
| run anything against a `state.db` behind the schema | 2 · *N* migration(s) behind; `kanso migrate` |
| write windows with no embargo between research and certification | 3 · at `hyp validate`, changing nothing |
| leave `costs` at its defaults on a hypothesis that does not require `quote` data | 3 · at `hyp validate`: no quotes to take a spread from, so `fixed_bps` must be set |
| state `costs.spread: dated` without rows, rows without it, an instrument's rows out of order by `from`, a negative or non-finite width, a count of sessions or marks below one, a row of an instrument outside the universe, a row from after the research window's last day, or, for a name asked for `bar`, `quote` or `trade`, no row in force on the New York date the research window's first instant falls on — the day before its first day, 00:00 UTC being the New York evening before — or, under a warmup of N sessions, on the day before the date N days before the window | 3 · at `hyp validate` and wherever the file is read, naming `costs.dated` and the remedy; under a warmup the catalog resolves, a traded name with no row in force on the day before the first warmup session is refused (3) at `hyp validate` too, and where a run is built, naming that day |
| state `spread: dated` or `dated` under `venues.<MIC>.costs`, or in a broker's declaration | 3 · at `hyp validate`, `hyp add`, `research begin` and `screen validate`, naming the venue and the layer, with the remedy of dropping it from `portfolio.yaml` or, for a broker's declaration, from its adapter's: a dated spread is a hypothesis's own |
| require `bar` at resolution `tick`, `quote` or `trade` without `bar_resolution` | 3 · at `hyp validate` and wherever the file is read, naming `bar_resolution`: nothing says what size the bars are read at, and the remedy is to state it |
| attach an overlay with a bar clock of its own to a host that reads bars beside ticks | 3 · at `hyp validate`, naming `resolution`: a file at a bar-size resolution states no size for the host's bars, and the remedy is the host's resolution and `bar_resolution`, and over a host at `quote` or `trade` that kind required in `data_requirements` and in every `data_by_instrument` entry that asks for more than `bar` |
| attach a construct whose `bar_resolution` is not its host's | 3 · at `hyp validate`, naming `bar_resolution` and what the host reads: the remedy is the host's size where it states one; over a tick host that reads no bars, `bar` dropped with the key, and a name asked for bars alone dropped from `data_by_instrument` and the universe; and over a host at a bar size, which only an overlay reaches, the host's resolution, since the overlay's card would hand the host its own clock as a bar grain. A filter or an exit rule that states one off its host's grain is refused on `resolution` first, with one remedy that takes the host's resolution and does the same, requiring the host's kind too over a host at `quote` or `trade` |
| research at tick resolution under a venue model whose `latency_ms` is zero at every layer | 3 · at `hyp validate`, `hyp add` and `research begin`, naming `costs.latency_ms`: an order would land on the point it was sent from |
| send an exit kanso did not size — one the strategy built itself, at market or at a limit, in any time in force, a stop, an order of a list or a list that closes, the engine's `close_position`, or an overlay's leg or clip — when the venue model's `costs.orders_per_minute` leaves the bucket too few tokens for it | the card is a `discard` carrying a `sizing` gate of rule `order_rate`, as every refusal the harness makes is, saying, for an exit the strategy built itself, to close with `submit_exit`, and, for an overlay's leg or clip, to send fewer commands or state the account's own figure. An entry, an entry's list and a modify past the rate are not refused: each is dropped unsent and counted on the card's `commands`, and the card runs on; an exit `submit_exit` sized is owed and a cancel deferred (`costs.orders_per_minute`) |
| state a `costs.orders_per_minute` below `costs.requests_per_cancel`, at any layer, the broker's declaration among them | 3 · at `hyp validate`, `hyp add`, `research begin` and `screen validate`, naming the venue, both keys and both figures, with the remedy of the figure that admits a cancel, stated in the hypothesis's `costs` — a free screen's `costs.<MIC>` for a screen — or under `venues.<MIC>.costs`: the bucket never holds what one cancel spends, so the sleeve's first cancel would wait for ever and every entry and modify behind it be dropped |
| state `maker_bps` or `maker_per_share`, at any layer, for a tick-resolution hypothesis on the top-of-book venue under `limit_fill: touch` or `through` | 3 · at `hyp validate`, `hyp add` and `research begin`, naming the key — and, where no layer states a rule and the names alone kept the venue on `touch`, each such name and what it is asked for: those rules credit a resting limit with no queue ahead of it, so the schedule would price fills the tape did not give |
| put instruments whose venues carry different account currencies in one universe | 3 · at `hyp validate`; a hypothesis trades one account currency |
| put an instrument in a universe that settles in a currency other than its venue's account currency, or is booked in one — a data leg as well as a traded one | 3 · at `hyp validate`, naming the instrument, its currencies and the account's |
| hold a perpetual in a universe whose `data_requirements` does not list `funding` | 3 · at `hyp validate`, naming the instrument; a perpetual is known by its resolved definition, not its id |
| give a definition a non-zero `maker_fee` or `taker_fee`, or a perpetual `is_inverse: true` — in `override` or from the reference adapter | 3 · wherever it is built: the runner charges commission once, from the venue model, and kanso trades linear perpetuals |
| resolve a venue to an account currency the engine does not register, from `[research] currency` or `venues.<MIC>.currency` | 3 · at `hyp validate`, and again wherever a venue is funded; the engine would otherwise mint the misspelt code at a precision nobody chose |
| declare `benchmark` on a horizon under a day, or on a construct measured against its host | 3 · at `hyp validate`, on a draft too: no objective measures a hold there |
| add or remove `benchmark` on a classified file without changing `objective.id` | 3 · at `hyp validate`; the remedy names the objective to write |
| declare `book.maintenance_pct` above `100 / max_leverage`, a `reset: monthly` or a non-zero `financing_rate_bps` on a venue whose account is `cash`, or a `book` on an attached construct that is not its host's | 3 · at `hyp validate`: the floor is breached at entry, a cash account funds no restore and holds no borrowed notional, and a construct's version is deployed under the host's policy |
| declare `period_target` without one of its keys, in a zone other than `America/New_York`, with an `opens` that is not a weekday and `HH:MM` or that a change of clocks skips or repeats on a date of the windows, with a `target_bp` at or below zero, or beside `book.reset: monthly`, a `benchmark` or `book` in `data_requirements` | 3 · at `hyp validate` and wherever the file is read, naming the key and its remedy: every key is yours, the weeks are New York's, and the rest would move the balance the target reads, flatten a hold for good, or change a book the target is never read at |
| declare `period_target` under a `[research] return_period` of whole weeks with a window that opens on another weekday, or on an attached construct that does not state its host's | 3 · at `hyp validate`, naming the window or the host: the objective's weeks would be cut across the target's, or a construct's cards would run its host under another rule than its version |
| run a version that declares `period_target` as a member of a shared book | 2 · naming the member; leave it out of the book |
| declare a `forecast` whose target names a quantity the catalogue does not hold, a parameter its quantity does not declare, of another type, outside its choices or range, or missing with no default, a grid that is no whole number of `panel.grid`, or a signal the panel does not declare | 3 · at `hyp validate`, `hyp add` and `classify`, and wherever the block is checked again, naming the parameter and the remedy — the quantities to name, the type, the choices, the range in `kanso/forecast/library/quantities/<id>.yaml`, or a grid that is a whole multiple of `forecast.panel.grid` |
| declare a functional no loss scores on its target's support — a mean or a quantile of a binary target | 3 · as above, naming the functional and the support; the remedy is to state `functional: probability`, a binary target's one functional |
| declare a `forecast` naming, in `panel.instruments` or `panel.daily`, an instrument outside the universe, or one under a universe key the instrument store holds by another id | 3 · as above, naming the field and the instrument: add it to `universe` or drop it from the block, or name the id the store holds in both, since the panel reads the store by an instrument's own id |
| declare a `forecast` whose `panel.grid` is no whole number of the hypothesis's `resolution` | 3 · as above; remedy: a grid that is a whole multiple of the resolution, or a resolution that divides the grid |
| name a market type (`bar`, `quote`, `trade`, `book`) or a type the workspace does not register in `forecast.panel.signals`, or leave `bar` or a signal's type out of `data_requirements` | 3 · as above, naming the type: a signal is a custom series an extension registers, and `data_requirements` names `bar` and every signal's type |
| forecast an instrument whose market kanso holds no session hours for | 3 · as above; the remedy names, by asset class and venue, each market whose calendar holds hours: `EQUITY on any venue` in this version |
| declare a forecast's research or certification window, or its warmup sessions before the research window, past the span the calendar holds closures and early closes for (2003-09-10 to 2027-09-06 for US equities) | 3 · as above, naming the span: declare windows inside it, or start the research window later; the forward window is never read and may run past it |
| declare a `panel.grid` that does not divide every session from the first warmup session to the certification window's end, or a `decision.before_close` as long as the shortest | 3 · as above, naming the first such session and its length; the remedy names, from the calendar, the longest grid that divides every session the span holds and the shortest session's length, with every length it holds — `30m`, and a lead under `210m`, for US equities' 390 and 210 minutes |
| declare a forecast's `horizon` shorter than the most calendar days from a session to the session its deepest horizon later, in either window | 3 · as above, naming the two sessions; remedy: the days to write, `horizon: 11d` for five sessions across a Christmas |
| register a forecast of a target a registered hypothesis already forecasts — the same digest: instrument, quantity, parameters, functional and horizons, and the decision lead where the target reads it — with neither deriving from the other | 3 · at `hyp validate`, `hyp add` and `classify`, naming the registered id; remedy: add it to `derived_from`, so one question is one search, priced once |
| declare a `forecast.family` whose `size` differs from a registered member's, or is below the members registered with this file | 3 · as above, naming the member and its size: state that size, or name another family id; a size is fixed once two members are registered |
| declare `forecast` beside `sizing`, `costs`, `capital`, `book`, `members`, `period_target`, `depth`, `benchmark`, `session_scope`, `risk_limits`, `bar_resolution` or `data_by_instrument`, or with a `data_requirements` entry other than `bar` and its panel's signals | 3 · at `hyp validate` and wherever the file is read, naming every such field and the remedy of dropping it: a forecaster places no order, and nothing but its answers reaches its score |
| declare `forecast` with a `warmup` under 505 sessions plus its deepest horizon, or none | 3 · at `hyp validate` and wherever the file is read, naming the sessions to write: below them a naive is undefined at a scored origin |
| leave out `risk_limits` on a hypothesis without `forecast` | 3 · at `hyp validate` and wherever the file is read, naming the three limits to state |
| declare `depth` on a hypothesis whose `data_requirements` does not list `book`, or lists `quote` | 3 · at `hyp validate`: depth is a view of a book the hypothesis holds, and level one reaches `on_quote_tick` from it alone |
| bind a name the strategy's base class owns in `strategy.py` — `self._close = 3`, `def _fund(...)`, `size = 10` in the class body | 3 · at `hyp validate`, naming the name and the line; a warning in `doctor`'s `base names`; the baseline refused at `research begin` (2), and any card that carries it a `discard` by `strategy_integrity` |
| name a `leg_edge` leg the universe does not hold | 3 · at `hyp validate`, from `constraints` or `required_constraints`; an `instrument` parameter names one of the universe's own ids |
| give `trading_hours` a `session` that is not `HH:MM-HH:MM` closing after it opens on one day, or a `tz` the host's zone database does not hold | 3 · at `hyp validate`, from `constraints` or `required_constraints`, naming the parameter |
| `hyp add` while the hypothesis has an active run | 2 · a run is pinned to the bytes it began with |
| `research begin` on a hypothesis already running | 2 · one active run per hypothesis |
| `research start` twice in one workspace | 2 · the pid file is the lock |
| `research start` or `state prune` while a lane or the monitor of a daemon that is gone still runs | 2 · naming each; `kanso research stop` ends it |
| `state prune` while a card, certification or demotion a lane or the monitor of a daemon that is gone started still runs | 2 · naming the lane or monitor that started it; `kanso research stop` waits for it to end |
| `data load` over a dataset a snapshot names | 2 · **with or without `--replace`** |
| `data load` over unpinned data | 2 · until you pass `--replace` |
| `data load --replace` or `--supersedes` over a dataset no run of whose files both hashes to the checksum its manifest recorded and holds its `row_count` — files altered or removed by hand, damaged by a replace on kanso 0.13 or earlier, come between by another write of its series, or recorded with a file another write of its series landed meanwhile, or a dataset kanso 0.13 or earlier recorded while another write ran in the workspace, whose checksum covers that write's files too — and whose span cannot say which files are its own: it is not `realtime`, a file of its series runs across an edge of its span, or a dataset of its series before it is not `realtime` | 2 · nothing is removed: a removal by span can reach the dataset beside it. Remove its manifest and its files by hand, then load again — without `--supersedes`, which names only a held dataset |
| `data snapshot` over instrument data while the store holds no definition | 2 · a run reads its definitions from the store; resolve first |
| `data instruments resolve` that would change a definition the store holds for the same date | 2 · a correction is explicit: `--refresh` |
| `research begin` after the store's definitions moved from what the newest covering snapshot pins | 2 · by name; `kanso data snapshot` pins what is held now |
| run a warmed hypothesis — `research begin`, `cert run`, `replay run`, `strat compose`, `portfolio deploy` — over a catalog holding fewer sessions before its window than `warmup` asks for | 2 · naming what it found and how far back to `kanso data load`; a snapshot has to cover the sessions too |
| `cert run` on bytes already certified under the same plan and engine | 2 · a certificate is immutable |
| `models check` or `cert plan` with no `models.yaml` | 2 · there is no default plan |
| edit a file under `strategies/<id>/impl/<version>/` | 3 · at `deploy` and at `replay`, before either runs it |
| `deploy` a stage whose `kill_switch` is on | 2 · the switch is yours |
| `deploy` a `clock: wall` client, or feed one `data: replay` | 2 · no stage node in this version runs one |
| `deploy` a real-capital client on the paper stage | **4** · it may be configured only on live |
| `promote --live` without `--as NAME` | **4** · the approval is the name |

## `kanso.toml`

The one file whose presence makes a directory a workspace, and the operator's throughout.
`init` renders it once and refuses to render it twice:

```
$ kanso init w1 --demo
error: …/w1/kanso.toml already exists; a workspace is scaffolded once
remedy: run `kanso skills sync` and `kanso env detect` to refresh this workspace
```

(exit 2). Refreshing an existing workspace is `skills sync` and `env detect`; there is no
`init --force`, because the file it would overwrite is the one you have been editing.

The rendered file is the reference for the keys and their defaults: each is commented where
it is defined. The sections are `[extensions]`, `[skills]`, `[research]`, `[screen]`,
`[certify]`, `[data]`, `[env]`, `[monitor]`, `[webhook]`, and `[adapters.<id>]`; `[data]` is rendered
commented out, header included, because its two keys — `reference`, naming the adapter that
resolves instruments (default `none`), and `adjusted` (default `false`) — are the defaults
until a vendor is configured, and the table you then append is not declared twice.

`[research] baseline_budget_s` is the wall a baseline card may take. A lane whose baseline was
killed for it passes the hypothesis over until it, or another of what that baseline ran on,
moves (`docs/cli.md`, The daemon and the queue), and a lane reads `kanso.toml` when it starts,
so a budget raised under a running daemon reaches its lanes after `kanso research stop` and
`kanso research start`. A stall's certification is the exception: its plan, its precheck and
the child that certifies read the file again at the stall (`docs/cli.md`, Certification). A
baseline killed for this budget is refused as `the baseline card of ID did not run: budget:`
and whatever the child wrote before it was killed — most often `no output`, since a card's
engine logs nothing — with the remedy to fix `strategy.py` and begin again, which names
neither the budget nor this key. Neither the refusal nor its `baseline_failed` event records
the wall the child took, its peak memory or how far through the window it got, so a hung
child and a slow one read the same.

`[research] align_every` is the drift clock, and it is a backstop: under `kanso research run`
and the daemon every keep is checked as it is made, one `align_check` call per keep and
never more than one per card, and the clock's checks then find the lane on bytes a check
answered for and ask no model unless the lane was written by hand. A run ended by hand can
carry a keep no check has judged into the next run as its base (`docs/concepts.md`,
Alignment): `kanso align check ID` before `kanso research end ID` judges it for a run in lane
`op`, and for a run in a daemon lane, which `align check` refuses, the lane's own next turn
does.
`[research] explore_mechanisms` lists the mechanisms a draft `kanso hyp explore` writes may
state besides its parent's own: any of `mean_reversion`, `momentum`, `microstructure`,
`stat_arb`, `event`, `carry`, `vol` and `other`, the values a hypothesis's `mechanism` takes.
The template writes `[]`, and a file without the key reads the same: a draft states the
mechanism of its parent's newest pin and no other. The key widens and never narrows — the
parent's own is always admissible, so `["momentum"]` under a `mean_reversion` parent admits
both — and it is your statement of what a draft may move to, not a search rule an agent sets.
A name outside the eight is a validation failure naming `research.explore_mechanisms` (exit
3, from every command that opens the workspace). The rule binds the field a draft declares,
not what its `strategy.py` does (`docs/concepts.md`, exploring).

`[screen] draws` is how many session sign flips, or for a `condition` judged by `circular` how
many shifts, a screen's null is drawn from (`docs/concepts.md`, Screen): a precision rule like `[research] folds`, which bounds the measurement and chooses
nothing; it is recorded on every result, and a smaller p than `1 / (draws + 1)` cannot be read.
A measure over S sessions whose 2^S vectors of signs are no more than `draws` takes each of them
once instead, and its p is exact — seven sessions under the default are 128 vectors. A circular
null over the N sessions every cell of its measure holds has N − 1 shifts; when they are no
more than `draws` each is taken once and no p is below 1/N, and when they are more, `draws` of
them are drawn without replacement.

The two top-level keys are written by `init` and read by nothing: `kanso_version` records
the kanso that scaffolded the workspace, and `schema_version` is not the schema guard —
the version a `state.db` is at is its own `PRAGMA user_version`, which `kanso migrate`
advances and `kanso doctor` compares against the package. Any value of either key that
parses changes nothing, and deleting `schema_version` is a validation failure like any
other missing key.

**An unknown key is a validation failure, not a shrug.**

```
$ kanso data show
error: …/kanso.toml: unknown key 'research.fold'
```

(exit 3, and the same from `status`, `doctor`, `hyp show` and everything else that opens the
workspace, because the file is parsed on the way in). A typo that is tolerated is a setting
that silently does nothing, which is worse than a stopped command: you would spend the next
week reading results produced under the default you thought you had changed, and nothing in
the output would say so. `[adapters.<id>]` is the exception at the top level only — each
adapter validates its own table with its own model, just as strictly, which keeps every
vendor key out of a kanso-owned schema.

```toml
[adapters.okx]
region = "us"             # global | eea | us: the regional host that accepts the account's key; no default
rate_per_second = 5       # the quota kanso's own requests to the public API share; the engine's own clients meter themselves
```

A broker's table is read by `kanso doctor` through that broker's model whether or not it is
there, and one the model refuses fails the `execution` check — an `api_key` pasted in
included, since no table holds a credential. `docs/adapters.md` lists every adapter's keys.

`[research] broker` is the single place the core lets a broker's name in: it says whose venue
model — account type, currency, costs — research inherits. A workspace naming a broker it has
no adapter for falls back to the two `[research]` keys below and then to the shipped venue
defaults rather than refusing.

`account` and `currency` are the account type and the **account** currency of every venue
nothing else declares. A venue's model is resolved in a fixed order of precedence — the
shipped defaults, then these two `[research]` keys, then the broker's declaration, then
`venues.<MIC>` in `portfolio.yaml`, then the hypothesis's own `costs` — and every card,
certificate and version records where each block came from, as one of `default`, `config`,
`broker`, `venue_override` or `hypothesis`: `account`, `currency` and `costs` carry one origin
each, and `costs` carries the last layer that stated any cost in it. A broker that declares
only its commission and order rate therefore reports the slippage and spread beside them as
`broker`, though they are the shipped defaults. So a broker's declared currency still wins over
`[research] currency`: to trade a venue the broker serves in another currency, override it
under `venues.<MIC>`. A value that restates the shipped default (`margin`, `USD`) is not a
layer and leaves the origin at `default`, which is why a workspace that never touched these
keys resolves the same model it always did. The code must be one the engine registers, as
fiat or as crypto (`USD`, `EUR`, `USDT`, ...): the grammar admits any code of two to eight
capitals and digits, and `kanso hyp validate` refuses one the engine does not register
(exit 3), naming the code and the two places to set it. Whichever layer it came from, it
is the account currency that `kanso hyp validate` checks: a universe whose instruments sit
on venues with more than one account currency is refused (exit 3), because a hypothesis
trades one. Every instrument of the universe — a data leg as well as a traded one — is
compared with its venue's account currency twice: the currency it settles in (a perpetual's
`settlement_currency`, a currency pair's quote currency, every other instrument's
`currency`) and the currency the engine books its positions, PnL and margin in (its quote
currency, a perpetual's included). Both must be the account's, and a mismatch is refused
(exit 3), naming the instrument, what it settles in, what it is booked in where the two
differ, and the account currency, with the two places to set it: a leg booked in a currency
the account holds none of is converted at a rate nothing in the workspace records, and the
engine defers the balance update when it has none. A perpetual quoted in USDT and settled in
USDC settles in one and is booked in the other, so no account currency admits it and the
remedy is to take it out of the universe. So a workspace trading USDT-quoted, USDT-settled
perpetuals sets `currency = "USDT"` here.

## `.env`

`KEY=VALUE` lines, one credential each, created empty at mode 600 and **never written by
kanso**. An `.env` that already exists when you `init` over a directory is left exactly as it
is, contents and mode.

Each name is resolved at the moment of use: this file first, then the process environment,
first non-empty value wins, and nothing is injected into the process environment for anything
else to read. `kanso doctor` prints, per credential, the variable name and where it resolved
from — `.env`, `environment`, or `unset` — and never a value:

```
ok   credentials   0/0 required credentials resolve
                   KANSO_WEBHOOK_URL: .env · escalation webhook (optional)
```

Which names a workspace needs depends on what it is configured with: `kanso doctor` lists
them, and `docs/adapters.md` says what each vendor and broker asks for. A workspace with none
set is the ordinary state of a fresh one and everything in the demo still runs.

A credential that resolves in neither place fails its step with exit 2, naming the variable
and both places searched. Card subprocesses start with an allow-listed environment rather
than the parent's — no catalog path, no credential, no workspace variable survives — so a
strategy under evaluation cannot reach a key even though the command that launched it could.

## `state.db`

SQLite in WAL mode, and the only database kanso keeps. It holds hypothesis registration,
status and pins; runs and every card ever run; the blob store the cards' `strategy.py` bytes
live in, and what each card that ran was measured from; certification plans and the
certificates of record; **approvals**; escalations and which of them have been acknowledged;
the model spend ledger; the session and strategy-version indexes; every read of a
hypothesis's forward window, a paper or live stage's and a replay's, which the forward looks
are counted from; and the queue.

It is kanso's alone. There is no supported way to edit it and no need to: everything in it
is reachable through a command, and every command that writes it does so through one code
path. A card's measurement stops being reachable that way once a newer card of the same bytes
has kept one too — a later run's baseline, measured under another `[research] capital`, say:
`kanso research show ID --sha S --measured` prints the newer, and the older is read with
`kanso.research.records.measurement_of` on its card.

**A database behind the shipped schema is refused rather than migrated behind your back.**

```
$ kanso hyp show
error: …/state.db is 1 migration(s) behind this kanso
remedy: run `kanso migrate`
```

(exit 2, from every command that needs state; `kanso doctor` grades it `warn`). Upgrading
kanso and running a command is not consent to rewrite the record of your research, so
`kanso migrate` is a separate act you take when you are ready to take it.

**Two `kanso migrate` at once is one migration.** The write lock serialises them, and each
migration re-reads the stamped version while it holds that lock, so the one that arrives
second applies nothing and reports `nothing pending`. That second reading is what keeps
the schema and the number moving together: a migration applied to a database that has
already moved past it would stamp its own older version over the newer one and leave a
`state.db` whose schema no `kanso migrate` could reach again.

**What grows, and the one thing kanso gives back.** Every judged card stores its book — what
it held, session by session and, under a horizon shorter than a day, hour by hour within
each, and the number it earned — so the redundancy rule can refuse
the next spelling of the same bets (`docs/concepts.md`). A book is read only under the pins
of the run asking, and nothing deletes one as research moves on, so the books stored under a
file since re-pinned, an earlier kanso, a snapshot a newer run moved past or a retired
hypothesis stay, read by nothing, and can come to be nearly the whole file: measured on
2026-10-02 in a live workspace, 3,025 MB of books in a 3,399 MB `state.db`, of which 250 sat
under pins a run could still be given. `VACUUM` alone gives back only free pages, and there
are none until rows are deleted. `kanso state prune` deletes the books no run can select —
with the daemon stopped, after copying the whole file to `runs/state-<instant>.db`, which
the `.gitignore` `init` writes keeps out of git — and rewrites the file; `kanso state prune --dry-run` says what it
would delete while the daemon works. The copy is yours to delete — or, if a book it held is
wanted after all, to put back: stop everything, delete `state.db-wal` and `state.db-shm`, and
put it in `state.db`'s place, which also loses whatever was recorded since the prune. No
card, no best, no trial count and no certificate is touched by a prune: a book deleted whose
pins come back is re-earned by the next run, one card at a time.

Every card that ran also stores what it was measured from — its run, period by period and fill
by fill, and under a relative or benchmark objective the host-alone run or the hold it was
scored against, compressed (`docs/concepts.md`, Card) — and a card names it, so nothing
deletes one and a prune leaves them all. One costs what its runs hold, and two cards share one
only when the whole measurement is the same bytes, so the host-alone run or the hold is
stored again in the blob of every card scored against it. Measured: 77,803 bytes for the demo's keep, an absolute objective's, with 2,006
fills; 704,643 for a synthetic run of 12,000 fills alone, which is about 0.7 GB a thousand
cards of that size; 1,409,471 for the same run beside a host-alone run of its size, about
1.4 GB a thousand; and 707,664 beside a hold of one fill over the same 98 periods.

A forecast card stores its answers — one float32 per origin and horizon — and the sha of its
run's reference, which `research begin` stores once for the run: the outcomes, every offered
naive member's forecasts, the scored origins and their fold weights, and the strongest member
and its loss per horizon. Its row's `n_forecasts` is the scored origins it answered, and
`venue_model` holds `{}`, since it fills nothing; on every other card `n_forecasts` is 0
(migration `0020_card_forecasts`).

**Deleting `state.db` is not a reset — it is a loss.** The next command creates an empty
database, reports it behind by every migration this kanso ships, and after `kanso migrate`
the workspace has no
registered hypotheses, no cards, no best pointer, no certificate of record and no approvals —
nor any record of the forward window's reads, so every look it counted is forgotten, nor any
record of what a source answered empty, so a backfill asks a source again for a gap it already
answered. Coverage is untouched: it is read off the manifests and the market's
calendar, never off an answer.
What survives is what is file-backed: `catalog/` still serves its data, `certificates/<hyp>/`
still holds the certificate YAML and the certified `<sha7>.py`, `strategies/<id>/` still holds
`strategy.yaml` and its `impl/` directories, and `kanso strat show` and `kanso replay
--strategy` both answer from those files — a committed version replays from its `impl/` and
its committed `hypothesis.yaml` without the record. Re-running `kanso hyp add` re-registers
the hypothesis as `classified` with no best and no certificate. Two things the record kept
are enforced by the files instead: re-certifying the same bytes under the same plan and
engine is refused by the certificate already on disk, not only by the row that is gone (so
the trial count in the filename cannot be quietly reset), and a version the record no longer
knows is not deployed — `deploy` and `portfolio show` agree it is down. Back it up with the
workspace or accept that the research history is the part that does not travel.

## `hypotheses/<id>/`

Four files, and the boundary between you and kanso runs right through the directory.

`hypothesis.yaml` is **yours**. It states the idea: the thesis, the mechanism, the universe,
the horizon and resolution, the data requirements, the risk limits, the three windows, and —
once classified — the construct, the objective and the card-stage constraints. `kanso classify`
writes those last three and nothing else; you can equally write them yourself and run
`kanso hyp add`, which needs no model at all. The file's own comments are its field reference.

**An objective you write stays yours.** State `objective` alone — a return target as
`wf_contribution_bps`, say — and `kanso hyp add` registers the file as a draft, holding the
objective to applying in some objective mode; `kanso classify` then decides the construct
and the constraints around it: it keeps your objective, keep rule and all, whenever the construct it chooses is
measured in the objective's mode and the parameters are inside the toolbox's ranges, and
says `stated in the file, kept`. Otherwise it writes the one the model named and prints a
`replaced` line naming yours and why (`docs/constructs.md`, Objectives). An objective an
earlier classification wrote is kept the same way; clear the key to have a model choose
again. A file scored on a contribution carries `edge_per_trade` with `min_bps` and `k_se`
both set, in either list, or `kanso hyp validate` refuses it (exit 3).

**`required_constraints` is the one classification cannot touch.** It holds card-stage gates
you require, in the same shape as `constraints`, and classification neither reads it as
something to rewrite nor writes it: it owns three keys of the file and this is a fourth, so it
survives a re-classification with your comments and ordering intact. Both lists are evaluated
on every card, yours first, and where both name a gate yours stands and the classifier's entry
is dropped — a model may add to what you require and may not remove or reprice it. Naming a
gate twice in your own list is refused (exit 3), because the two entries would disagree and
nothing says which wins. A draft may carry it: these are yours, so they do not wait on a
classification.

```yaml
required_constraints:
- id: position_size          # every position worth 95% to 105% of the capital, always
  params: {min_pct: 95.0, max_pct: 105.0}
- id: leg_edge               # the hedge leg's own spells clear a Sharpe of zero, every fold
  params: {leg: DEMO.SIM, min_sharpe: 0.0}
- id: trading_hours          # every fill in regular hours, flat by each close; daylight saving moves it
  params: {session: "09:30-16:00", tz: America/New_York}
- id: edge_per_trade         # no keep unless the mean trade nets an error above zero, more as the search widens;
  params: {min_bps: 0.0, k_se: 1.0}   # required on a contribution, and always with both thresholds
```

Before this existed, an instruction like that could only be prose in `program.md`, which
nothing enforces: `risk_limits` are three ceilings, and a strategy holding a tenth of what you
asked for satisfies every one of them.

**`derived_from` names the hypotheses whose research chose this one.** A draft `kanso hyp
explore` writes names its parent, and a variation you write yourself after a hypothesis's
lanes have run hundreds of cards names that hypothesis. The cards that chose a draft are
cards the selection could have kept, so the search a certificate prices — the `n_trials` it
is stamped with, the trials `deflated_*` deflate by and the ones `edge_per_trade` widens its
margin for — counts every card of the hypothesis and of every hypothesis it derives from,
transitively (`docs/concepts.md`, Card). A file that names none counts its own, as every file
did before the key existed; one that names a hypothesis the workspace has not registered is
refused (exit 3), since a parent with no cards in the store would price the search by more
than it was while counting nothing. Classification never writes it, though the classifying
model reads it with the rest of the file.

```yaml
derived_from: [sox_main]     # this idea was chosen by sox_main's research, so its 412 cards are trials here too
```

**`members` makes the file a sleeve book.** A hypothesis classified `sleeve_book`
(`docs/constructs.md`) names the registered sleeves whose research bests it holds — two or
more, each once — and is carded by `kanso book card` and certified by `kanso cert run`; no
lane researches it. `kanso hyp validate` and `kanso hyp add` refuse (exit 3) a member that is
not a registered `sleeve`, two members of one lineage (a hypothesis derived from a book joins
its members), a `derived_from` that leaves out a member or any hypothesis of a member's lineage
(the remedy names them), windows, a capital, a horizon or a resolution other than the members'
registered files state, a `universe` or `data_requirements` other than the union of theirs,
members no one of whose universes holds every member's names, an objective other than theirs or
other than `wf_contribution_bps` or `wf_sharpe_net`, a card gate whose library file does not
declare `books: true`, a `construct.params.weighting` left unset, a book without `prior_trials`,
and any of `costs`, `sizing`, `book`, `period_target`, `warmup`, `benchmark`, `depth`,
`session_scope` or `bar_resolution`, since a book runs nothing and each member runs under its
own file. A book's `prior_trials` is required and declares its own choice: how many
compositions — member sets with their weighting — it was chosen among, its own included, and
the evidence of how its members were chosen; `count: 1` with evidence that they were fixed
before any member's research was read. It is scope: changing the members clears `best`.

```yaml
members: [smr_tape_confirm, smr_daily_ext]
derived_from: [smr_tape_confirm, smr_bar_shape, smr_daily_ext]   # every lineage the members were chosen from
construct: {id: sleeve_book, params: {weighting: inverse_vol}}
prior_trials: {count: 1, source: evidence/book-choice.md, sha256: <digest>}   # how the members were chosen
```

**`prior_trials` states the offline grid that chose the seed.** A seed you picked as the best
of a grid run outside kanso — a pre-registered sweep, a spreadsheet of settings — was chosen
from that many draws before its first card ran. State the count, the evidence and its digest,
and kanso adds the count to every number by which it prices the search: the trials
`edge_per_trade` widens its margin for, the draws `deflated_*` price the selection over —
each declared setting a draw no card kept, priced as one more of the null the stored trials'
series give where they price the search, or among the draws of the expected maximum where they
do not — the count of two from which a plan must carry its search correction, and
certification's refusal of a search it cannot read a spread for (`docs/concepts.md`, Card).
It is summed over the family `derived_from` names, so a draft inherits its parent's grid as
it inherits its cards; a block two members state from one evidence file — the same
`sha256`, whatever name `source` gives the file, a copy of it included — is one grid, counted
once, so give each grid its own evidence file. It is a count with no units: the deflation
still reads what a draw with no edge does from kanso's own cards scored under the objective,
and a certification behind one such card is still refused until a second is scored. The `n_trials` a card and a
certificate are stamped with stays kanso's own cards. It prices the grid this hypothesis's
seed was chosen from and nothing more: choosing which of several pre-registered grids seed
hypotheses at all — the few ideas of a library that looked best — is priced by no count,
because each hypothesis declares only its own grid and kanso holds no count shared across
the hypotheses one library seeded where no `derived_from` joins them.

`source` is a file inside the workspace, named relative to its root — copy the evidence in,
under `evidence/` say, and commit it with the rest. `kanso hyp validate` and `kanso hyp add`
read it to check `sha256` against its bytes when the block is new, differing in any key from
the one the hypothesis's pinned file states, and refuse (exit 3) a source that is absolute,
resolves outside the workspace, climbs out of the root to name a file inside it, is not a path
the host can open or read, is not there or is not a file, a digest the bytes do not hash to,
and a block an ancestor already states, which `derived_from` already counts; so does `kanso
classify`, which pins the file as it is on disk, for a block written in since the pin. Once a
pin states the block only the pinned file is read: a re-pin of the same block, `kanso
classify`'s included, reads nothing of the evidence, and moving or editing it refuses nothing.
The count is yours, a whole number from 1 to a billion: kanso neither derives it nor checks it
against what the evidence says. It is not scope, so a re-pin that only adds it keeps `best`,
and the next run's baseline judges the best under the wider margin; a re-pin is refused while
a run is active, so `kanso research end ID` first. kanso never writes the key; the classifying
model is shown it with the rest of the file, and a `kanso hyp explore` draft that states one
is refused on the ladder.

```yaml
prior_trials:
  count: 27                                # settings of the grid the seed was the best of
  source: evidence/measure-daily-PREREG.md # inside the workspace, relative to its root
  sha256: 3f5c…                            # `shasum -a 256 evidence/measure-daily-PREREG.md`
```

**`sizing` is yours too, and it is not a gate.** A gate judges after a backtest has been
paid for; this moves the size of every order to the harness, so a proposal that sizes wrong
cannot be run at all:

```yaml
capital: 30000
sizing:                            # scope: adding or changing it clears `best`
  mode: full_book                  # every entry is the whole budget in one instrument, whole lots, at market;
  budget: 30000                    # one instrument held at a time; every exit the whole position; no size argument
```

Under it `submit_entry(id, side)` and `submit_exit(id)` take no `notional`, `qty` or
`price`; `self.held(id)` is the position reader; a flip is `submit_exit(old)` then
`submit_entry(new, side)` in one handler. The budget is filled in whole lots of the
instrument, and on a multiplied instrument — a future, an option — the price and the tick it
is divided by are one contract's, `price x multiplier`, as is every notional the harness
sizes, reserves or reads back on either path. `submit_entry` also takes `edge_bp`, the move
the entry predicts less its round trip's cost in basis points, which only a book reads — it
orders an instant's entries by it (`docs/concepts.md`, *Stages*) — and a sleeve run alone
ignores.
**Under the key the budget is the same at every entry, however much the account has lost.**
`kanso hyp validate` refuses (exit 3) a budget above `max_position_pct` of the capital or
above `max_leverage` x the capital, and that is the only place either ceiling is read: at run
time an entry reads neither, nor the balance, and nothing asks whether the book can fund it.
So once a sized sleeve has lost money its gross at entry is still the budget, its leverage the
budget over its balance — above `max_leverage` once the balance is below `budget /
max_leverage` — and at a balance of zero or below it still buys the whole budget. On a margin
venue nothing stops it, since kanso's instruments carry no margin rates and the venue locks
none and liquidates nothing; under a `book` it pays the `carry` on what it borrows, and
`maintenance_margin` reads the floor it breaches (`book`, below). Only in a shared book is a
sized entry cut, to what the book has left (`docs/concepts.md`, *Stages*). A size that should
follow the book is an unsized one: leave the key out, and `submit_entry(id, side)` takes the
whole room described next.
Without the key, `submit_entry(id, side,
notional=…)` or `qty=…` sizes to the smaller of what was asked and what the risk limits leave,
floored onto the instrument's lot — a `qty` the limits leave whole is submitted whole, never
its notional divided back by the price — read on the smaller
of the capital and the balance the sleeve has left, so an account that has lost money cannot
borrow to keep its size, and one that has made money does not grow past its capital — and on
both paths the limits and `self.held(id)` are read with the sleeve's own unfilled market
orders applied, so the same flip fits at leverage one either way: the exit in flight frees
the room the entry takes, and the venue settles both at one price, the exit first.
`modify_order` is neither cut nor refused for a sleeve run alone: kanso hands the modify to
the engine's own unchanged, and an entry grown or re-priced by it is held to no ceiling.
**In a book a member sends orders only through `submit_entry` and `submit_exit`.** It may
cancel its orders. At run time the book refuses each of these as `book_entry`, naming the
member, before the engine routes it, whichever handler sends it, `on_order_submitted` included: `submit_order`,
`submit_order_list` and `modify_order` called by the sleeve, a leg an overridden `hedges()`
returns, the engine's `close_position`, and the engine's own `submit_order`,
`submit_order_list` and `modify_order` called past kanso's — on the engine's class, or through
`super(KansoStrategy, self)` — which the book hears as the engine hands the order to the bus
(`docs/concepts.md`, *Stages*). What goes past both — a command or a fill sent on the message
bus, an event applied to an order by hand, an order handed to kanso's private `_submitted` —
the book does not refuse; `strategy_integrity` refuses it before
anything runs, in a researched strategy, sized or not, with kanso's own sends and a method
kanso overrides reached past it, by the names each is spelt with, so a spelling it does not
follow — what an allowed module holds from elsewhere among them — passes (`docs/concepts.md`,
*The embargo*, lists each). A sleeve run alone is held to none of it at run time.
**A sleeve's position is its own, never its account's.** `self.held(id)`, `submit_exit`, an
owed exit and the classification of an order as an entry or an exit read the position the
engine keeps for the sleeve's own strategy in the name, not the account's net position, which
adds up every version's on the stage; so two versions that trade one name each size and close
only what they hold, and a sleeve alone on its account reads what the account holds;
`kanso doctor` checks, among its engine facts, that the engine keeps one position per
instrument and strategy.
**An exit never goes past flat, counting the exits still working.** `submit_exit` closes the
smaller of what was asked and what is left to close: the position less the unfilled quantity
of every order of the sleeve's own on the closing side that the venue has not closed —
resting, in flight to it, or, under a stated latency, waiting on a cancel that has not
landed — and returns `None` when those already close it. Every such order counts in full,
an exit or not, so a stop that would reverse the position, or both legs of a bracket only one
of which can fill, leave that much less to close. The stop-loss and take-profit of a bracket
whose entry has filled nothing do not count: they can fill only after the entry and close
what it opens, and neither the venue nor the order emulator has them open to cancel; once the
entry has filled any of it they count in full. The child of an exit sent one-triggers-other
in its own name — against a long, a sell that releases another sell once it fills — counts in
full from the start, since the parent's fill releases it to close more; it stops counting once
its parent, having filled nothing, can no longer fill, since the engine then cancels the child
with it. A child whose parent is in another name counts once that parent has filled any of it:
before then the venue holds it pending and an exit at market cannot cancel it, so counting it
would hold the exit back for as long as the parent rests. So two hand-built lists can still
take a sleeve run alone past flat. A bracket whose stop-loss or take-profit is larger than its
entry does, since the venue releases a child at its own quantity: measured on 2026-10-17 at 0
and at 20 ms, on a long of 100, a buy of 10 one-triggers-other with a sale of 200 under it,
both marketable, and an exit at market in the same handler sold 300, a short of 190. So does a
child whose parent is in another name, which that parent's fill releases after the exit was
sized: measured on 2026-10-18, a sale of 100 one-triggers-other under a sale in another name,
and an exit at market on a later quote, sold 200 of a long of 100 once the other name's sale
filled. A `sizing` rule denies a researched strategy `submit_order_list`, and in a book a
member's list is refused as `book_entry`.
An exit asked for from a handler the backtest engine runs inside another order's submission,
such as `on_order_submitted`, counts that order as working, as a node, which hands the event
over only once the submission has returned, always did.
With no latency stated, an exit at market is never held back by a resting one: when the
sleeve's own limit or stop orders resting at the venue on the closing side would leave it
less than asked, it cancels them first, so a stop is not blocked by a take-profit, and a
take-profit left above the market cannot fill after the stop has closed. Under a latency the
cancelled orders can still fill until their cancels land, so the exit is cut to what they
leave and the rest is owed (`costs.latency_ms`, below); an order of the sleeve's still in
flight to the venue, modified or not, is not cancelled and counts, and what it cuts from an
exit at market is owed at any latency, and paid once the venue holds that order open and the
owed exit has cancelled it. An order the venue holds whose modify has not been answered yet,
one sent in the same handler among them, counts too, and an exit at market does not cancel it
at once: on a node a cancel sent in the handler that sent the modify would overtake it, where
the backtest lands the modify first. Such an order counts at the quantity it held before its
modify, so on a sleeve with no sizing rule, outside a stopped week, an exit asked for behind a
modify that grows a resting exit, before the venue answers that modify, is sized against the
smaller order, and the two can sell past flat: measured on 2026-11-15 at no latency and at
10 ms, on a long of 1,000, a resting sale of 500 modified to 1,000 and an exit asked for in the
same handler sold 1,500. A stopped week reads such an order at the most any modify kanso
sent of it asked, less what it has filled, wherever that is more than the order still holds.
With no latency stated the exit cancels it as the venue answers the modify; under a latency it
cancels it on the next point, before the sleeve's handler for it, whether or not the venue
has answered the modify by then, and the cancel still lands behind the modify, which was
stamped first and waits the same latency. So on both paths the modify lands first, filling
the order at once if it made it marketable, and then the cancel; what the order cut from the
exit is owed and paid as for any cancelled order, a sleeve that modifies that order on every
point included. With no latency stated the venue answers both before the
next point, on both paths, so the order is cancelled as the venue takes it or answers its
modify, and the owed exit goes out as soon as the order is closed — cancelled, filled or
refused — in the instant it was asked for: an exit at market asked for on a session's last
point, or on the window's, is not carried past it. Under a latency the owed exit is paid
on a later point, which for one asked on a session's last point is in the next session, and
on the window's last never. A resting order whose cancel the venue refused is cancelled again. **An order the engine's order
emulator holds** (one sent with an `emulation_trigger`) has not reached the venue: it counts
until it is cancelled, an exit at market cancels it with the resting ones, and its cancel
takes it out at once, at any latency; `cancel_orders` cancels it on its own, through the
emulator, and batches the rest. Two limit orders the emulator holds linked one-updates-other
end the run when both are released and one is filled in part: the emulator releases a limit
to the venue as a market order, and nautilus_trader 1.231.0's matching engine then updates the
other to what the filled one leaves, which it refuses for a market order with a `ValueError`,
so the card is a `crash` whose traceback names the engine — measured on 2026-10-17 on the raw
engine; held by the venue, the same pair runs. And the emulator resizes a one-triggers-other
child it holds to what its parent filled before it releases it, whatever the child's own
quantity: measured on 2026-10-18 at 0 and at 20 ms, on a long of 1,000, a sale of 700
one-triggers-other with a sale of 300, both emulated, sold 1,400 — a short of 400 — where the
same pair held by the venue sold 1,000. Neither list can be sent under a `sizing` rule, which
denies a researched strategy `submit_order_list`, or by a member of a book, whose list is
refused as `book_entry`. An attached exit rule closes through the same market exit.
`self.held(id)` applies the sleeve's market orders in flight and no limit or stop order, so
a sleeve whose exit rests at the ask reads the whole position there until the exit fills; an
exit sized from it is cut to what the working ones leave.
`self.balance` is what the sleeve's account is worth at that moment — the capital, less what
its fills paid and were charged, plus its positions marked at the last print — the number the
equity curve strikes at each period end, and one a strategy may size from. Where a held name
printed twice at one instant the card marks it at the greater price and `self.balance` at the
one delivered last, so at a period end whose last instant holds two prints of a held name the
two can differ. Reading it on every
bar costs what the sleeve's orders gained since the last read, however long they have lived,
so a resting order moved on every bar need not be re-posted to keep a card fast; re-posting
does not save memory either, since the engine keeps every order's events for the run
(`docs/concepts.md`).
`self.balance_at_quote` is that balance with each open position marked at the mid of its
name's last quote instead of its last print: the number to hold a strategy's own daily stop or
target to, since a print outside a valid quote moves `balance` and not it. Under `depth` a
name's last quote is level one of the harness's copy of its book, which `balance` never marks
at; otherwise, where every name held last had a valid quote it is `balance` exactly. A name
whose last quote is not `ask > bid > 0` — locked, crossed or one-sided, as level one is under
`depth` while a side of the book is empty — or that has none, a bar sleeve's among them, is
marked at its last trade or bar close and never at an invalid quote's mid, with neither at its
cost, so a name the sleeve is handed no quotes of is marked
as `balance` marks it. It is the mid, not the bid of a long or the ask of a short, so a flatten
at market still pays half the spread past it; nothing kanso sizes or measures reads it. A
read books the fills the venue has made since the last read, as a read of `balance` does, and
nothing else: read where a sleeve reads `balance` it changes nothing the sleeve books, and read
on a point where it reads nothing else it books them there rather than at the next read, as
`balance` read there would, which can add the same sums in another order and leave the cash a
unit in its last place apart.
`self.session` is New York time for the point being handled — its `segment` (`pre`, `rth`,
`post` or `overnight`), New York `day` and `minute` of that day — of the last minute the
point covers, so of one-minute bars the one stamped 09:31 is the first regular bar
(`docs/concepts.md`, *Delivery*); `session` is a name the base owns, as `held` and `balance`
are.
`strategy_integrity` discards a `strategy.py`
that names a size knob, builds an order by hand or reads `self.portfolio`, and — sized or
not — one that overrides a harness method or binds any other name its base class owns, calls
the harness's own sends (`_submitted`, `_close` and the rest), reaches a method the harness
overrides past it, as `Strategy.submit_order(self, order)`, reaches the message bus
(`msgbus`, `_msgbus`) or applies an event to an order by hand (`.apply`), each as it is spelt
(`docs/concepts.md`, *The embargo*), with the line and what to
write instead; what the scan cannot see — a second
instrument while one is held, the other side of a held name — is refused inside the handler,
the run stops, and the card is a `discard` whose `sizing` gate carries the rule, the
instrument, the instant and the book held. `position_size` under the rule judges entry fills
over the budget, gathered per order, and is the backstop that should never fire. Classification
never writes the key, though the classifying model reads it with the rest of the file. `kanso
hyp validate` refuses (exit 3) a budget above what
`max_position_pct` or `max_leverage` admits, a rule on a `filter` or an `exit`, a budgeted
overlay on an unbudgeted host or the reverse, an overlay whose host budget and own budget
together exceed what its own `capital × max_leverage` funds or whose host budget exceeds its
own position ceiling, and a filter or exit rule whose `resolution` is not its host's. An
overlay's `capital` is the whole book its cards run on — host budget and its own — and its
clips are sized to its own budget (`docs/constructs.md`). The pairing is checked when the
overlay is validated and added, not when its host is re-pinned. An overlay's cards,
certificates and replays read the host's budget from its registered file, so a host
re-registered without `sizing` under an overlay admitted with a budget runs unsized and reads
a clip held in one of its own names as a negative position of its own once the venue is flat;
under a `period_target`, a week stopped after the flatten closed that clip never lifts.

**`fixed_params` names the numbers that are not knobs.** Every numeric field an author adds
to the strategy's `Config` is a parameter the `param_plateau` gate moves a little each way
and re-scores; a selector among rules, a clock constant or a size the hypothesis sets is a
number the strategy reads, not one it was tuned on, and moving it tests a different strategy
rather than the same one nearby. Name those in `fixed_params` and the gate leaves them where
they are:

```python
class Config(KansoConfig):
    gate: float = 5.0  # which of ten state rules admits a post
    g1: float = 1.75  # that rule's threshold: a knob
    start_minute: float = 575.0  # a clock constant
    fixed_params: tuple[str, ...] = ("gate", "start_minute")
```

A name that is not a numeric field of the class is refused when the strategy is built
(`strategy.py: Config: fixed_params: … is not a numeric field`), so a typo cannot quietly
fix nothing. `bar_resolution` is kanso's: it is set from the hypothesis — on a card always,
`None` where the file states none, and on a stage from the version's manifest, which carries
it only where the file states one — so a `Config` that gave it a default of its own would give
a stage one bar size and its card another. The runner refuses such a class wherever it builds
it, whatever made it — a class body annotating the field with a value, a class defined under an
`if`, one deriving from `KansoConfig` held under another name or read off
`KansoStrategy.config_cls`, one `type()` builds with the field in its `__annotations__`: in a
card's child, where the card fails with `strategy.py: Config gives bar_resolution a default of
'5m', …` and the remedy to delete the field from `hypotheses/ID/strategy.py` and begin from
that file with `kanso research begin ID --from-workspace`; where `strat compose` writes a
version's manifest; where `portfolio deploy` loads a manifest an earlier kanso wrote; where
such a version is replayed, on either path, or its expectation struck again at another capital;
and where a construct attached to such a version is carded, certified or replayed, since the
sleeve under it is that version's — those four naming the generated module, with the remedy to
research from the file of the hypothesis the version was certified from, the host's under a
construct, the same way and certify the best it finds. `research begin` of such a construct
reports its host as not running, with the module, the refusal and that remedy.
`kanso portfolio deploy` builds a version's sleeve configuration from its manifest by
resolving the `Config` class's annotations, so a `Config` that annotates a field with a name
that resolves nowhere at run time — a type imported only under `if TYPE_CHECKING:`, which
`strategy_integrity` admits, or a misspelt quoted name — runs its cards and composes, and
`portfolio deploy` raises `NameError` loading the version.
Before any card runs, `strategy_integrity` reads the body of a top-level class of the file that
names `KansoConfig` among its bases — as itself, through an import alias or as a module's
attribute — or names a top-level class of the file that does, and discards the file where that
body binds `bar_resolution`, however it does it — annotated or assigned, as a tuple's target or
in a nested block, as a property or an import — though a method's locals are its own, with the
line and the remedy to rename the field; it reads no other class. A binding that hides the
field without declaring it — one the gate reads, or one it does not: set on the class after its
body, by a decorator, or in a class `type()` builds with no annotation — is no default, and
hands the strategy's own reads of the field a size the file does not state, but not its bars:
the sleeve subscribes them at the size kanso set, on a card, in a book and on a stage alike,
through the config a book or a stage node rebuilds with other fields replaced. A binding that
hides another field kanso sets — `resolution` as a tuple's target, say — is read in kanso's
place. `depth`, `data_by_instrument` and `session_scope` are set from the hypothesis too, but
neither the runner nor `strategy_integrity` refuses a `Config` default of them: a card sets all
three from the file whatever it states, and a stage's manifest carries `depth` only where the
file states one and the other two never, so a `Config` default of either of the two, or of
`depth` under a file that states none, stands on a stage and not on its card.

**`warmup` is yours, and it is scope.** A strategy's indicators start empty, so without it
the first sessions of every window are spent filling them and the run is measured cold;
with it the runner feeds the strategy the sessions before the window and drops every order
until the window opens:

```yaml
warmup:                            # scope: adding or changing it clears `best`
  sessions: 20                     # sessions before the window fed to the strategy before it may trade
```

A session is a trading day of an instrument of the universe at the sleeve's grain — the
host's, for an attached construct consulted on a coarser or finer one — and the runner
takes the last `sessions` of them before the window from the catalog, so for a market
whose calendar kanso holds the prefix is its trading days rather than calendar days, and a
weekend or a holiday it was closed on adds nothing. Below a day — quotes, prints and bars
shorter than one — a point belongs to the day of its market that the instant before its
stamp falls in, read on the clock of the zone the market's calendar is kept in (the
calendar coverage reads, `kanso.data.closures`: New York for US equities), and a session
is a day of the instrument's market on which it printed while that calendar holds it open.
So the evening's end of a trading day is that day's, wherever UTC stamps it: a US equity's
post-market runs to 20:00 New York and a bar is stamped at its close, so the bar of 20:00
EDT, or the last hour of bars in winter, is stamped on the next UTC date — a Saturday
after a Friday, the holiday after the day before one — and adds no session to it, nor to a
weekday whose own session has not begun, as when a stage restart's clock stands on that
bar. A point dated to a day the calendar marks closed adds nothing, whatever a source
holds there. A bar of a day or longer is the only point of what it covers, so every UTC
day that holds one is a session and neither zone nor calendar is read: a US equity's daily
bar is stamped at the next New York midnight, 04:00 or 05:00 UTC, so a Friday's lands on
Saturday and the day before a holiday's on the holiday, and each counts there, one bar a
session. The instruments are taken together, so a day counts when any of them is counted
on it: a coin's weekend is a session of a universe that holds an equity beside it. A
market with no calendar on file — a coin's, a perpetual's — keeps UTC's days, so every UTC
day it printed on is a session, weekends included, and below a bar of a day a point stamped
at 00:00 UTC is the day's before. Outside the span a calendar is on file for (US equities: 2003-09-10 to
2027-09-06) every day reads as open, as it does for coverage, and the zone still dates
each point. Below a bar of a day, each session is counted on the UTC day its market's day
opens on, its own date in New York as in UTC, and the prefix is the UTC days from the first of those sessions to
the last: the strategy is fed everything the catalog holds from the first's 00:00 UTC to
the window — what a closed day holds, and whatever of the session before the first is
stamped past that midnight, included. Over the prefix every handler runs and every
attached overlay's `on_data` is asked, so their state warms too, but `submit_entry` and
`submit_exit` return `None` — the same answer a refused filter gives — and nothing fills:
the measured run begins at the window's first point with no position and no cold start. A
card, a certificate, a replay and a stage node all warm on the same rule; a stage restart
warms on the sessions at or before its clock — its own session among them once a point of
it is, so a clock on an evening's last bar re-feeds `sessions` whole ones on every night
of the week — and a stage-mate's prefix warms nobody else: a version on a stage is handed
only the sessions its own file asks for, whatever the versions beside it declare. Because the
sessions are counted across the universe, a name on a sparser calendar — an equity beside a
coin — is warmed on fewer of its own sessions than `sessions` states. On a stage restart the
measured window holds the points after the clock and not the re-fed prefix, so a name that
last printed in the prefix is marked at nothing until it prints again, where a card, a
certificate, a replay and a first deploy mark it at that print.
`research begin` refuses (exit 2) when the catalog holds fewer sessions before the window
than the file asks for, naming what it found, and the snapshot it pins must cover the
prefix as well as the two windows. The catalog is read back at most thirty-two times
`sessions` in calendar days, so a series with a hole wider than that is refused rather than
reached past, the refusal naming the span it read and how far back to load. Adding the key
re-pins the hypothesis under a new sha
and clears `best`, exactly as `sizing` does, and a certificate earned cold refuses to
compose under it. The window's own bounds are unchanged: the upper bound of every window
is what it was, and only the data fed before it widens. An attached construct declares the
same `warmup` as its host, or `kanso hyp validate` refuses it (exit 3), because its cards
run the host underneath it.

**`data_by_instrument` narrows what one instrument must carry, and it is scope.** A
universe that mixes sources can hold a type for some instruments and not others: a crypto
exchange's prints beside the quotes of the US equities that follow it, where the exchange
serves no historical quotes.
`data_requirements` lists every type the hypothesis reads, and `data_by_instrument` gives a
listed instrument its own subset:

```yaml
data_requirements: [quote, trade]
data_by_instrument:                # optional, and scope: adding or changing it clears `best`
  ETH-USD.COINBASE: [trade]        # the signal: the exchange's prints alone
```

A run's snapshot must cover each instrument for its own list only. Of the market data — bars,
quotes, prints and a book — the runner reads a listed instrument nothing else and the strategy
is subscribed to nothing else, so backtest, replay and a stage node see the same data. A custom
type is narrowed by coverage alone: the runner reads its points for every name of the universe
the catalog holds them under, and a strategy subscribes to the type rather than to an
instrument, so leaving a custom type off one instrument's list relaxes what the snapshot must
hold for it, not what the strategy is handed. Each list is a non-empty subset of `data_requirements`; an instrument outside
the universe, a type outside the list, or a type in `data_requirements` no instrument is then
asked for is refused at `hyp validate` (exit 3). `funding` is still asked of a perpetual alone.
`kanso screen draft` writes it whenever the cell's two legs read different types. An
instrument not listed is asked for every type in `data_requirements`, and so is one listed
with all of them. What each instrument is asked for is scope: a rule handed one leg's prints
and one that never saw them measured different runs over the same days, so adding, changing
or removing an entry that narrows an instrument clears `best` with a `best_cleared` event
naming `data_by_instrument`, and a certificate earned under another refuses to compose.
Listing an instrument with every required type, or reordering a list, changes nothing an
instrument is shown and clears nothing.

**`bar_resolution` is the size a tick sleeve reads its bars at, and it is scope.** A future,
an index or a currency pair carries bars where the equity it leads carries quotes and prints.
At `resolution` `tick`, `quote` or `trade` a sleeve has no bar size of its own, so a file that
requires `bar` there names the size its bar instruments are read at:

```yaml
resolution: tick
bar_resolution: 1m                 # scope: changing it clears `best`
data_requirements: [quote, trade, bar]
data_by_instrument:
  SPY.ARCX: [quote, trade]         # the traded name: its tape
  ESZ5.XCME: [bar]                 # the signals: a minute at a time
  NDX.IDX: [bar]
```

The runner reads every `bar` instrument at that size, the sleeve subscribes them at it and its
`on_bar` is handed them, and a snapshot must cover them at it; a card, a certificate and a
replay read them so, and `kanso replay parity` holds. A version's manifest records
`bar_resolution` where the file states one, so a stage node's sleeve reads bars at the size its
card did — though not only the series its card did: the manifest carries neither
`data_by_instrument` nor `session_scope`, so a stage sleeve subscribes every required type of
every name — the signal's quotes and prints, the traded name's bars — as it does for any file
that narrows what an instrument is asked for. A replay builds the sleeve from the hypothesis its
target pins, as a card's runner does, not from the manifest, so `kanso replay parity` does not
see what a stage sleeve subscribes past its card; and a stage,
fed the distinct series of every version it runs, hands a stage-mate's bars of a name in this
sleeve's universe, at the size it reads bars at, to this sleeve's `on_bar`. A bar is stamped at
its close and the window is merged by `ts_init` with a stable sort, so a minute's bar reaches
the sleeve among the ticks at the instant the minute ended, ahead of a quote or a print of that
same instant. The sleeve's sessions — what `warmup` counts — are still the days its quotes or
prints were printed on while their market was open, not the days a signal's bars were. A
signal that trades round the clock — a future's twenty-three hours, a coin's twenty-four —
moves the sleeve outside the traded name's session too: an order sent then is filled at that
name's last quote or print, since the simulated venue keeps no market hours, and every UTC day
that holds a point, a weekend's included, is a session of the run's digest and its period ends.
`kanso hyp validate` refuses (exit 3) a tick file that requires `bar` and states no
`bar_resolution` — before the key existed such a file passed `hyp validate` and `hyp add`, and
`research begin` refused it for want of a snapshot at `tick` (exit 2), so no card ran — a
`bar_resolution` beside a resolution that is itself a bar size, and one with no `bar` to read.
An attached construct states its host's `bar_resolution`, as it states its host's `warmup`,
because its cards run the host underneath it; so an overlay with a bar clock of its own is
refused (exit 3) over a host that reads bars beside ticks — a file at a bar-size resolution
states no size for the host's bars — with the host's resolution and `bar_resolution` as the
remedy, and over a host at `quote` or `trade` that kind required in
`data_requirements` and in every `data_by_instrument` entry that asks for more than `bar`, since
a file at either resolution requires it and a name asked for bars alone carries no feed to ask
it for; a filter or an exit rule off such a host's grain is given that remedy alone. Over a
host at `tick` the remedy names no feed, since the host may read trades, quotes or a book, so a
file that required `bar` alone and follows it is left at `tick` requiring none of the three,
which is refused (exit 3) with `data_requirements: resolution 'tick' needs 'trade', 'quote' or
'book' to be required` and no remedy. Attached as an overlay instead, a filter or an exit rule
off such a host's grain is refused with a bar clock; with any other clock, requiring `bar` at
the host's `bar_resolution`, `kanso hyp validate` admits it and its card raises while
subscribing, asking the host for bars at the overlay's clock, which is no bar size. An overlay
with a bar clock over a host at `tick`, `quote` or `trade` that reads no bars is admitted too,
and its card raises the same way, asking the host for bars at the host's own resolution. A
construct that states a `bar_resolution`
its host does not is refused (exit 3) naming what the host reads: over a tick host that reads
no bars the remedy drops the bars with the key — and a name it asked for bars alone, from
`data_by_instrument` and the universe, since a name left asking for nothing is refused too — and
over a host at a bar size, which only an overlay reaches, it takes the host's resolution, since
dropping the key alone leaves `bar` required at no size, and whatever size the overlay states
its card would hand the host the overlay's own clock as a bar grain, at which no bar can be
subscribed. A filter or an exit rule that states one off its host's grain is refused on that
grain first, naming `resolution`, with the one remedy that takes the host's resolution and does
the same — and, over a host at `quote` or `trade`, requires that kind in `data_requirements` and
in every `data_by_instrument` entry that asks for more than `bar` — every entry left where the
bars are dropped — since a file at either resolution requires it and asks some instrument for
it. One that states none, off the grain of a host at `quote` or `trade` that reads no bars, is
refused naming `resolution` with the remedy `set resolution to quote, or attach as an overlay`
(or `trade`), which names no kind to require: followed as worded by a file that does not
already require the host's kind, it is refused in turn (exit 3) with `data_requirements:
resolution 'quote' must also be required` and no remedy, since a file at `quote` or `trade`
requires that kind. Adopting,
changing or dropping the key re-pins the hypothesis and clears `best` with a `best_cleared`
naming `bar_resolution`; a row pinned before it existed reads as stating none. A tick file
that requires `bar` and was registered before the key existed fails `kanso doctor`'s
`instruments` check (exit 2), naming `bar_resolution` and the remedy, until it states one and
`kanso hyp add` re-pins it.

**`session_scope` is yours, and it is scope.** A universe of a thousand names cannot be
fed to a strategy whole at an intraday grain: the runner reads every name's bars a session
at a time, the card holds a session of them beside what it has folded, and a session over
that many names is refused by the lane's memory cap long before it trades. A scope delivers each name's market data only on the sessions a series
you built says it is in play:

```yaml
data_requirements: [bar, open_context]
session_scope:                     # scope: adding or changing it clears `best`
  series: open_context             # a custom type the hypothesis requires, one point per name per session
  flag: candidate                  # its integer field; above zero, the name's bars of that session are delivered
  always: [SPY.ARCX]               # names delivered every session, whatever their point says
```

The series is a custom type of your own (`kanso_ext/`, `docs/extensions.md`), filed under
every name of the universe with one point per session and stamped before the session's
first market point — at 09:29 New York for a regular session, say — so the rule that
admits a name is written down before the session it admits opens, from what was public
then: the previous close, the pre-market tape, a filing, a calendar. The runner reads the
series first and then loads a name's bars, quotes and trades of a session only when its
point of that session carries the flag above zero; a name in `always` is loaded every
session. What is not loaded is not in memory, so a card's memory is the names in play
rather than the pool. The series itself is delivered in full, as any requirement is, so a
strategy reads the same points the runner scoped on. A replay and a stage node subscribe
to every name and would be handed everything: the strategy base drops any bar, quote or
trade of a name on a session its flag did not admit, so the two code paths see the same
market and `kanso replay parity` holds. `series` must be one of the custom types in
`data_requirements` and `always` a subset of the universe, or `kanso hyp validate`
refuses the file (exit 3). A position held into a session its name is not admitted on is
not marked that session, exactly as an instrument that stopped printing is not. Adopting,
changing or dropping the key re-pins the hypothesis and clears `best` with a
`best_cleared` event naming `session_scope`, and a certificate earned under another scope
refuses to compose; the order of `always` is not scope.

A file could state `session_scope` from 0.12.0, and `data_by_instrument` from the build that
added it, before either was scope, so a row pinned before they joined holds neither in its
pins. Its re-pin compares against what the file it pinned states, read back from the state
store, exactly as `costs` is; only when the store no longer holds those bytes, or this kanso
cannot read them as a hypothesis, does a missing key read as unchanged. A hypothesis whose
file still scopes the same way keeps its best across the upgrade — and so does one whose
`session_scope` moved under 0.12.0 to 0.13.x, when no re-pin cleared on it, though its best
was measured under the scope before. End its run if one is active, and `kanso research begin
ID --from-workspace` starts it over under the file as it is.

**`benchmark` is yours, and it is scope.** A strategy trading one instrument can show a
healthy Sharpe by holding that instrument through a rising market. Declaring a benchmark
makes the objective the strategy's Sharpe *over* a hold of the universe's first leg:

```yaml
benchmark:                         # scope: adding or changing it clears `best`
  hold: first_leg                  # buy universe[0] on the first point it may trade on, never exit
```

The hold is not arithmetic on prices. It is a sleeve kanso ships
(`src/kanso/templates/strategy_hold.py`) run by the same runner as the strategy — the same
window, snapshot, venue model, costs, splits, capital, sizing budget, warmup and `book`
policy, with every order in the warmup dropped like the strategy's — and never gated by `max_hold`, because it
is a benchmark rather than a card. Classification is then offered `wf_sharpe_vs_hold` instead
of `wf_sharpe_net` (`docs/constructs.md`): the strategy's fold-wise Sharpe minus the hold's,
fold by fold, with the paired error of a difference of Sharpes on the same periods — the
strategy's of its returns on the room an entry is sized off, the lesser of the capital and its
equity, and the hold's of its returns on its own equity, since it keeps what it bought and its
book compounds where the strategy's positions stop growing at the capital. The hold is run on every
path that measures the objective — each card of a run (once per run, in a child of the lane
as a card is, then reused), both
certification windows (a `param_plateau` perturbation moves the strategy and never the
hold), the expectation composition measures, and every window a stage node closes, where it
is stored beside the version's realised run for the paper and live gates. `kanso hyp
validate` and `kanso hyp add` refuse (exit 3), naming `benchmark`, a benchmark on a horizon
under a day, which is measured per trade — on a draft as on a classified file, so
`kanso classify` is never asked to classify one — and, on a classified file, on a construct
measured relative to its host (every attached construct but `alpha`). The leg held is scope
with the key: reordering the universe of a hypothesis that declares one clears `best`.

On a file already classified, the key is adopted in the same edit as `objective.id:
wf_sharpe_vs_hold`, its parameters unchanged — or by clearing `construct`, `objective` and
`constraints` and running `kanso classify` again. Adding the key alone is refused (exit 3):
`wf_sharpe_net` no longer applies, and the remedy names the id to write; removing the key
alone is refused the same way. The re-pin that adopts it clears `best` with a `best_cleared`
event naming both fields that moved, `objective` and `benchmark`, and `strat compose`
refuses (exit 2) a certificate earned before it, naming the same two.

**`book` is yours, and it is scope as a whole.** Without it the book is what the fills
leave: a strategy that made money compounds on its gains, an unsized one that lost keeps
trading on what is left — a sized one the whole budget (`sizing`, above) — borrowing costs
nothing and nothing floors the margin. With it the runner
applies a policy at every period end, once, in the extraction, and the harness mirrors it
so `self.balance` reads the same book:

```yaml
book:                              # scope: adding or changing any key clears `best`
  reset: monthly                   # the book returns to `capital` at the first period end of each month
  financing_rate_bps: 250          # per year, on what the book holds above its equity, shorts included
  maintenance_pct: 25              # floor for the `maintenance_margin` gate, in percent of gross
```

`reset: monthly` moves a surplus over `capital` into a cushion outside the book and restores
a deficit from that cushion while it lasts — never by borrowing — so a strategy is measured
on the same book every month. A drawdown is bounded by the month it fell in: the peak starts
again at each month's first end, so a surplus swept out is no loss, and a loss the cushion
could not restore carries on as a drawdown from `capital`. The
transfer is not a return: returns are struck before it, and the run carries the cushion
beside the equity curve. `financing_rate_bps` is charged per year on the notional held
above the book's equity — gross exposure with shorts counted, less what the account is
worth — once per return period, by the runner, in the extraction, as its own `carry`
series; `cost_stress` multiplies fill costs and leaves it alone. `maintenance_pct` is the
floor the `maintenance_margin` gate holds: each period's end-of-period holdings valued at
the period's adverse extreme — longs at the lowest low, shorts at the highest high since the
previous end, read in the shares held at the end, so a price printed before a split inside the
period is divided by the split's ratio — over their gross. A card is refused below it when its constraints include
`maintenance_margin` (list it in `required_constraints` to hold every card to it), a paper
window when the sleeve's do, and a composed version whenever the floor is declared: `strat
compose` refuses (exit 2) a version whose own run over the certification window falls
through it. `kanso hyp validate` refuses (exit 3) a floor above
`100 / max_leverage`, which a book levered to the ceiling breaches at entry — under
`sizing: full_book` a check of the first entry alone (below); a reset or a
carry on a venue whose account is `cash`, which can neither fund a restore nor hold a
borrowed notional; and an attached construct whose `book` is not its host's, because its
cards run the host under its own file's policy and its version is deployed under the
host's. Classification never writes the key, though the classifying model reads it with the
rest of the file.

**Under `sizing: full_book` the floor moves with the balance.** Every entry is the whole
budget whatever the account has lost (`sizing`, above), so the ratio at the instant of entry
is about the balance over the budget, not `100 / max_leverage`, and a book breaches the floor
at entry, before any price moves, once its balance is below `maintenance_pct` of the budget.
Above that the fall it allows shrinks with each dollar lost. With a budget of 34,500 on 30,000
of capital and a floor of 75, a long bought on the capital breaches once the period's lowest
low is 47.8% below its entry; each 1,000 lost before an entry takes about 11.6 points off
that, and at a balance of 25,875 it sits on the floor at entry, and below it breaches. `kanso
hyp validate` sees the first entry alone, so it refuses none of this; a size that follows the
book is an unsized one.

On a paper or live stage the node restarts flat at the version's capital every window, as
it always has. What carries across a restart is the policy's own state, read from the
version's newest recorded window on that stage that measured a period: the cushion it closed
with, and its last period end, against which the next window's first month turn is judged.
The first carry is charged from the instant the restart resumes trading, not from that end:
every window ends flat, so the time the version spent off the stage — a stop, or a tenure
on live before a demotion back to paper — held nothing to borrow against. A new version, or
a version on a stage it has not run on, starts with nothing set aside. A `period_target`'s
week carries across a restart too (below).

**`period_target` is yours, and it is scope.** It stops a sleeve for the rest of a week once
the week has made a return you state, and flattens what it holds:

```yaml
period_target:                     # scope: adding or changing it clears `best`; every key is required
  period: week                     # the one period built
  opens: "Mon 04:00"               # a weekday and New York wall time; daylight saving moves it with the market
  tz: America/New_York             # the one zone built
  target_bp: 1000                  # the week's P&L at which the sleeve flattens and stops, in bp of `of`
  of: capital                      # or period_open: the equity the week opened at
```

No key has a default, `of` included: whether "+10% a week" is a percent of the capital or of
what the sleeve held when the week opened is yours to say. The weeks are New York's and
absolute — each from its opening to the next, never cut from a window's start — so a window
that opens mid-week, a replay and a stage see the same weeks, and a closed Monday opens its
week at its own 04:00. Each week is read against its **anchor**, the equity the runner
struck at the previous week's last point, after that period's carry, or the capital in a run's
first week; the threshold is `target_bp` of the capital, or of the anchor under `of:
period_open`. At every bar, quote, print and custom point the harness hands the strategy, and
before its handler, it reads the week's P&L as `balance` less the anchor — the equity marked at
each name's last print, which on one-minute bars is each bar's close — and at every finer bar an
attached overlay reads, before the overlay is consulted on it, so a clip it asks once the week
has reached its target is held to the stopped week.

At the first point the P&L reaches the threshold the week is **stopped**: every working order
of the sleeve is cancelled, and every name it holds — at the hit, or filled afterwards by an
entry already on its way — is flattened with `submit_exit`, the whole position at market, at
the first point handed after that name has printed or been quoted again since the hit or its
last fill, so never at the price that made it due. With no latency it fills at that bar's
close, or at the quote's touch on a feed of quotes; under one, on bars, at that close or at the
close of the name's next bar, whichever the order lands after, so the two legs of a pair can
fill at the closes of two instants. Until the next week has opened and every name is flat or
wholly on its way out at market, `submit_entry` returns `None`, and an order `submit_exit` did
not size — built by hand, or an overlay's leg or clip — is held to the rule `submit_exit` sizes
by: it is sent only when it is sized in shares and closes no more of its name than is left to
close once every order of the sleeve still working on the closing side has filled, a limit or a
stop resting read as if it filled, and an exit the order rate owes at market as if it went.
Anything else is dropped, never sent: an order that opens, one that would carry the position
past flat — into a short smaller than the long or larger — one beside a working exit that
already closes what it would, one sized in the quote's currency (`quote_quantity`), whose
shares are known only at the price it fills at, and one contingent on another — a parent or a
child of one-triggers-other, one-cancels-other or one-updates-other — since a child whose parent
is in another name is not counted as working until that parent fills. A list is read order by
order, each with the orders before it applied, and is dropped whole when any of them is, so an
exit with an entry behind it sends neither; a modify that asks more than the least the order holds or has been
asked to hold — a growth, or a regrowth behind a shrink the venue has yet to apply — is dropped
whatever it asks above it, and the order stays as it was; a clip so dropped holds nothing, and
the overlay's next clip is placed as if it had never been asked. An order still working is
read, by `submit_exit` and the flatten too, at the most it could close: one kanso sent a modify
of, at no less than the most any of those modifies asked until the venue closes it — under a
latency longer than the wait for the name's next print the venue may not have applied them, and
the order reads only its last answer — so one refused, or grown and then shrunk, is read larger
than it is and an exit beside it smaller; and one sized in the quote's currency that the venue
has not yet turned into shares, as closing the whole position, so a flatten beside either is
owed until the venue has answered it. So nothing the sleeve sends in a stopped week takes it
past flat. Exits within what is left go, and the handlers run, so
indicators keep warming. A flatten still due when the next week opens goes at the name's first
print or quote there, and fills in the new week, whose anchor is struck before it. The strategy
reads whether its week is stopped from `self.period_stopped`, and its position from
`self.held`, never from a flag of its own, since the harness may have flattened it; what the
harness keeps of the rule is denied to it (`strategy_integrity`). The rule adds no charge: a
flatten is a fill like any other, charged once by the runner. It is the same code on a card, a
certificate, a replay and a stage node, and each records what it did as `period_stops` — every
week traded in (handed a point in, whether or not the sleeve placed an order, or on a stage
restart resumed in), each stop with
its flatten's fills, and the week open at the last point (`docs/concepts.md`, Card) — which `research show --measured`, `cert show`, `monitor run` and
`kanso replay` print, and `kanso replay parity` compares.

On a paper or live stage the node restarts flat at the version's capital every window, and the
week carries across the restart. The next window reads the week open at the last point of the
strategy's newest window on that stage that had one open, whichever of its versions ran it —
read after the node's own flatten, so what it made there carries that close's cost, or, on a
window a halt ended, where the halt left the sleeve (below) — and resumes it when it resumes
trading inside that week: when the instant after the stage's clock falls in it. The week is
then the window's first, open from its first instant and listed among the weeks it traded in
though its first point falls in a later one, or never comes, so whatever the sleeve sends
before that point, from `on_start` with no warmup to drop it, is held to the week as anything
sent in it is. A window whose names print nothing after the clock while a stage-mate's do
records the week it resumed and nothing else, so the next restart reads the same week from it;
a stage with nothing at all to replay builds no node, records no week and leaves its clock where
it stood, so the next restart resumes the week from the window before. A week that had stopped stays stopped: every entry is dropped until the
next week opens — an entry sent from `on_start` among them, rather than resting at the venue to
fill inside the week — and the window lists that stop again, as the window before struck it,
with what it dropped under it; it restarts holding nothing with nothing working, so there is
nothing to flatten, and the stop lifts as any does, at the first point of a later week. A week
that had made part of its target is read against the capital less what it made, and held to
the threshold it was struck with, so it stops at what is left: one that had made 600 of a
1,000 bp target stops at 400 more, and under `of: period_open` a week that opened at 1.2 times
the capital stays held to 1,200 bp of it. What was made and the threshold are stated at the
share the window runs at, so the basis points carry across a share the limits moved. The week
keeps its bounds as it keeps its threshold, from its own opening to the same New York reading a
week on: a hypothesis re-pinned between windows with another `opens` leaves a week struck under
the old reading in force, stopped or not, until that reading closes it, and the new reading's
weeks begin at the first point after. That point falls in a week of the new reading that
opened before the old one closed, unless a reading of the new `opens` comes between that close
and the point, and `openings` then lists both weeks, so the `stops` line counts two weeks over
the span they share. Where no reading of the new `opens` comes between the old week's stop and
that point, the new reading's week holds the stop, whichever way the reading moved — from
`Mon 04:00` to `Mon 09:30` with a pre-market point before Monday's 09:30, or from `Fri 16:00` to
`Mon 04:00` with a point after Friday's 16:00 — and the window trades in it, as a window that
opens mid-week trades first in a week opened before it. A week the
restart resumes past is let go, and the window's first week opens at the capital as any run's
does; so does the week after a resumed one that the window was handed no point of. The week is
the strategy's, not the version's: a new version that replaces one on the stage — which a
passing certificate composes with no one asked, and `deploy` puts on paper — resumes the week the
version before it left, read at its own share, while a strategy on a stage it has not run on
begins no week, and a week stopped on one stage does not carry to the other at a promotion or a
demotion. `monitor run` joins a version's windows' records, a stop
two windows list as one.

What the rule does not do, said here so a card is read as it ran:

- An entry sent in the handler that sent the exit reaching the target fills, and is flattened
  at its next print or quote: one more round trip than a rule that tested the target before
  the entry.
- Under `costs.orders_per_minute`, a flatten no token is available to is owed rather than
  refused, and is asked for again before the handler of the next point of any name — which
  can come before the held name prints again, so under a latency it can fill at that name's
  last close, the price that made it due. So can a flatten owed behind a cancel of a resting
  order on the closing side still in flight, with or without a rate.
- `balance` marks a name at its last print or quote, whichever came last, so on a feed that
  asks for `trade` one print well outside the quote can reach the threshold or keep it from
  being reached. Measured on 2026-10-30 over the first second of nine opens of SPY, QQQ and
  IWM, 1,744 of 4,791 prints lay outside the quote in force; one NVDA print of a single share
  took a card's balance from −0.9 to −54 bp of its book. On bars it reads each bar's close.
- A clip an overlay holds is its own, and is not flattened: a stopped week sends no clip that
  would open, and leaves one already open to the overlay, whose profit and loss still moves
  the `balance` the target reads.
- `cost_stress` and `cost_scenario` re-price the recorded fills and keep the path, so the
  weeks a card stopped stand as recorded, though a cheaper scenario would have stopped more of
  them and a dearer one fewer.
- A stage window a halt ends — a version on the stage raised and the node stopped itself — is
  not flattened, and the week it leaves open is read where the halt left the sleeve: what it
  holds never closed and marked at the last price it was handed. The window's own marks run on
  past that point, the one the halt came at among them, so a week they take past its target is
  resumed short of it, and the next window, which restarts flat after that point, enters in it.

`kanso hyp validate` refuses (exit 3) a missing key, a zone other than `America/New_York` — a
run's return periods are cut from a UTC midnight, which meets a week's opening only where no
point falls between them, as on US equities fed from 04:00 to 20:00 New York, with no overnight
point, for a week opening on a Sunday, or on a Monday no later than 04:00 — an `opens` that is
not a weekday's three letters and `HH:MM`, or that a change of clocks skips or repeats on a date
of the windows, the open forward window's first year standing for the rest of it, and a
`target_bp` at or below zero; the key beside `book.reset: monthly`, whose transfer can fall
inside a week and move the balance with no P&L, beside `benchmark`, whose hold would be
flattened at its first stopped week and never bought again, or with `book` in
`data_requirements`, whose changes reach no point the target is read at; and, under a
`[research] return_period` of whole weeks, a window that opens on another weekday, since the
objective's weeks would then be cut across the target's. On the target's weekday they are the
target's only where no point falls between the window's first UTC midnight and the opening,
which the check cannot read: on US equities fed from 04:00 to 20:00 New York, with no overnight
point, an opening on a Sunday, or on a Monday no later than 04:00, meets it, and one later that
Monday, or on Tuesday to Saturday — whose evening before trades past the UTC midnight — scores a
week's points across two of the objective's. An attached construct states its host's
`period_target` exactly, as it does its `book`. A shared book refuses a member that declares one
(exit 2). kanso never writes the key into your file, and the classifying model reads it with
the rest of the file; a candidate `kanso hyp explore` drafts is a
file the model writes whole, which can drop the parent's key or change it, and nothing compares
the two before `hyp add`. `period_stopped` is a name the sleeve base owns: a
`strategy.py` that binds it is refused, as one that binds `session` is.

**`depth` is yours too, and scope.** A hypothesis that holds a level-two `book` hands every
change of it to the simulated venue, which keeps its queues and matches against it, and,
without the key, to the strategy's `on_order_book_deltas` as well. An account rarely sees a
book that way. Measured on 2026-10-02 against OKX's public feeds: the depth channel an
ordinary account subscribes to is a snapshot every 100 ms, the change-by-change book is
served only from the fourth fee tier, and the top of the book is free every 10 ms. A rule
that earns on every change of depth earns on data its account cannot have. `depth` hands the
strategy what the account sees, and leaves the venue every change:

```yaml
depth:                             # scope: adding or changing it clears `best`
  every_ms: 100                    # the book the strategy sees, as of each multiple of this
  levels: 3                        # of each side, from the best: 1 to 400, at most the levels loaded
```

Under the key the strategy's `on_order_book_deltas` is handed the top `levels` of each side
as they stood at each multiple of `every_ms` after the epoch — UTC-aligned — as one batch of
the changes since the view before it, stamped with that instant (`data_time` reads it), at
the first point of data published after it, and only when something it shows moved. Its
`on_quote_tick` is handed level one — the best bid and offer with their sizes — once for every
instant whose changes, all applied, left the top where it was not, never partway through
an instant and never later than it: at the change itself, stamped with it, before any later
point of the feed. Neither is delayed again: an order sent from either reaches the venue
`costs.latency_ms` after the point that carried the call, as every order does, because the
latency is the whole round trip, feed and order together. The quote is a signal and moves
nothing but `balance_at_quote`: `last_quote` and `last_price` do not read it, `balance` and
the card mark no position at it, and `spread: quotes` has no quote series to read. What else
the strategy may not touch under the
key — the engine's own book subscriptions, beside the message bus, which no strategy may
touch — is in `docs/concepts.md`, The embargo. An attached construct researched or composed under the key is handed no book
at all, neither the view nor a subscription of its own — asking for one is refused, and
the card crashes naming the call; it reads its host's prices from the context it is asked
with. A strategy that reads level one alone sends and fills the same on any grid,
since the venue is handed every change whatever the strategy is shown. The same harness code
runs on both code paths, and a deployed stage is configured with the key as its card was.
An exit the harness still owes the strategy — an exit at market a cancel in flight cut — is
asked for again on every change of the book, whether or not the strategy is shown anything
there, and one paid on a change is stamped with that change, after level one is handed,
never with the earlier grid instant of a view handed on it.

`levels` is 1 to 400, the depth of the sampled channel the key models (measured on
2026-10-02 against OKX's: 400 levels a side every 100 ms; its archives hold 5,000 a side at
one second, which no account sees live), and `kanso hyp validate` refuses (exit 3) any other
value, naming `depth.levels`. It may not usefully exceed the levels the book was loaded at
either: a loader that keeps the top K of an archive leaves a level pushed past K at its last
size rather than deleting it, so past K the book holds stale levels. `kanso hyp validate` refuses (exit 3) `depth` on a
hypothesis whose `data_requirements` does not list `book`, and one that also lists `quote`,
because a quote series would be a second source of `on_quote_tick` that neither the strategy
nor a replay could tell apart. Classification never writes the key, though the classifying
model reads it with the rest of the file.

**`forecast` is yours, and it makes the file a forecast.** A hypothesis that states it is
scored on what a forecaster answers at each session's decision instant, against the strongest
same-information naive chosen after the fact on the window being read, and never on a
backtest: it places no order and has no book. It states *what* is forecast, never how:

```yaml
forecast:                          # scope: adding or changing it clears `best`
  target:
    instrument: SOXL.ARCX          # in the universe; its bars are what every target is computed from
    quantity: realised_variance    # an id of the quantity catalogue, kanso/forecast/library/quantities/
    params: {grid: 5m, gap: true, span: day}
  functional: mean                 # mean, {quantile: τ} or probability
  horizons: [1, 2, 3, 4, 5]        # strictly increasing whole sessions, 1 to 10
  decision: {before_close: 10m}    # each origin's decision instant: the calendar's close less this
  panel:
    grid: 1m                       # the slot the forecaster reads its instruments on
    instruments: [SOXL.ARCX]
    daily: []                      # instruments read as daily bars, as of each decision instant
    signals: []                    # declared custom types, read as of each decision instant
  family: {id: soxl_week, size: 5} # optional
warmup: {sessions: 510}            # at least 505 + the deepest horizon
```

A forecaster cannot use anything that trades, and nothing but its answers may reach its
score, so beside the block `kanso hyp validate` and every command that reads the
file refuse (exit 3) `sizing`, `costs`, `capital`, `book`, `members`, `period_target`, `depth`,
`benchmark`, `session_scope`, `risk_limits`, `bar_resolution` and `data_by_instrument`, naming
every one stated and the remedy of dropping them, and any `data_requirements` entry but `bar`
and the custom types of the panel's signals, since the panel reads nothing else. `risk_limits`
is required of every file without the block and refused beside it. The warmup holds at least
505 sessions — the naive library's longest window, 500 known values and the five sessions its
scale reads — before the deepest horizon, so every naive is defined at every scored origin:
510 at horizons to five, refused below that with the number to write. A `{quantile: τ}` or a
`probability` is scored only by `skill_pinball`, `skill_brier` or `skill_log`, and a file scored
on one carries `forecast_calibration` with `min_p` and `max_gap` both set, in `constraints` or
`required_constraints`: `kanso classify` sends an answer back without it, and validation
refuses it missing (`docs/constructs.md`). The `family`, where stated, is the forecast family
the hypothesis is one of and how many it holds, and `holdout_skill` judges its hold-out at the
plan's `max_p` divided by that size (`docs/concepts.md`).

Those rules are the file's own, and the schema asks them of every command that reads it.
The rest is the workspace's to answer, and `kanso hyp validate` asks it of a file that states
the block once its own rules pass, as `kanso hyp add` and `kanso classify` do, each refusal
exiting 3 with its remedy (the table above):

- the target's quantity is one the catalogue holds, each parameter declared by it, typed, in
  its choices or range, a duration a whole number of `panel.grid`, a signal one the panel
  declares; and a loss scores the functional on the target's support, and a `skill_*`
  objective of the toolbox scores it;
- every `panel.instruments` and `panel.daily` name is in the universe and is the id the
  instrument store holds it under, since the panel reads the store by that id; `panel.grid` is
  a whole number of the `resolution` the panel's bars are read at; every signal is a custom
  type the workspace registers, never `bar`, `quote`, `trade` or `book`; and
  `data_requirements` names `bar` and every signal's type;
- the target's market has session hours on a calendar kanso holds — US equities, closures and
  early closes from 2003-09-10 to 2027-09-06 — that holds both windows and every warmup
  session before the research window; `panel.grid` divides every session from the first of
  those to the certification window's end, early closes included, and
  `decision.before_close` is shorter than the shortest of them;
- `horizon`, the span the embargo is struck from, is at least the most calendar days any
  origin's deepest horizon reaches in either window: five sessions from the Friday before a
  Christmas reach eleven days, so `horizon: 11d`;
- no registered hypothesis forecasts the same target — its instrument, quantity, parameters,
  functional and horizons, and the decision lead where the quantity reads it — unless one of
  the two derives from the other, so one question is searched once and priced once; and a
  `family` states the size its registered members state, and no fewer than them.

```
$ kanso hyp validate hypotheses/fc_rv/hypothesis.yaml
error: horizon: 1w is shorter than the 11 calendar days from the session of 2022-12-23 to the session 5 later, 2023-01-03, which an origin's deepest outcome reads, so the embargo it sets would not cover it
remedy: set horizon to 11d or more
```

A forecast is asked no venue model, cost, tick cost, funding or risk limit, since it trades
nothing. What validation does not ask is the data: whether the catalog holds the panel's bars,
its daily bars and its signals is read where a panel is built — by `kanso forecast baseline`
(`docs/cli.md`, Forecasts), which strikes the strongest naive on the research window — and a
file admitted with nothing loaded is registered all the same. An admitted file is registered
as a draft and classified onto the `forecast` construct and a `skill_*` objective whose loss
scores its functional on its target's support (`docs/constructs.md`), and `kanso research
begin` runs it. A file without the block is classified onto any construct but `forecast`, and
never scored on a `skill_*` objective.

**A forecast's `strategy.py` is a forecaster, and its `program.md` the forecast protocol.** The
file defines `forecast(history, state, config)` and returns one value per declared horizon, in
order, each finite and inside the domain of the objective's loss — above nought under QLIKE and
the Poisson deviance, strictly inside (0, 1) under the log score and inside [0, 1] under Brier's,
any real number under the squared and pinball losses — at every origin; an answer that is not,
at a scored origin, is a crash naming the origin, the horizon and the value. `history`
(`kanso.forecast.history.History`) is the one name of kanso it may import: what had become
public by the origin's decision instant — the panel's bars in today's share basis, its daily bars
and signals as of that instant, the outcomes known, every naive member's forecasts and the
file's own earlier answers — and nothing later. Its allowed imports are `numpy`, `math`,
`statistics`, `collections`, `dataclasses`, `itertools` and that one name, and
`strategy_integrity` discards a card that reaches for anything else. `state` is the card's own
dictionary, kept across its origins; `config` is the file's `Config`, where it declares one, built
from its defaults. `kanso hyp new ID --forecast` writes the forecaster stub — per horizon the
mean of the naive members the target admits, a combination that may score above the strongest
of them or below it, since an average of forecasts can beat its best member — and renders
`program.md` from the forecast protocol (`program_forecast.md`), which says what is scored, what
`history` holds and what a card may not do. A file scaffolded without the flag and given a
`forecast` block is put right by `kanso hyp classify`: it writes the forecaster stub over a
`strategy.py` that is still a stub kanso rendered, and the forecast protocol over a
`program.md` that is still the trading protocol word for word as `hyp new` rendered it, on the
day it rendered it — and the other way round for a file scaffolded with the flag whose block was
dropped. Either file written or edited since is yours, and classification leaves it alone.

`costs` is optional, with one case the scaffold's comment names: a hypothesis whose
`data_requirements` do not include `quote` has no quotes to take a spread from, so it must
set `spread: fixed_bps` and a `fixed_bps` width itself, or inherit one from
`venues.<MIC>.costs` in `portfolio.yaml`, or state a dated table of its own (below). The shipped broker declaration supplies a
commission and no spread, so under the defaults a bar-only hypothesis is refused at
`hyp validate` and `hyp add` (exit 3), naming `costs.fixed_bps`; the demo hypothesis carries
the block for exactly that reason. The spread is charged where the price does not already
carry it, and whether it does is read off each fill, never off its name: a fill struck at the
touch — a buy at or above the ask of its name's last quote at or before it, a sale at or below
that quote's bid, or any fill on a venue that matches a level-two book — carries the spread
and whatever its order walked past the touch, so the runner charges it neither the
half-spread, under either `spread` value, nor `slippage_bps`; a fill struck at a print or a
bar's close inside the quote, or in a name with no quote before it, pays both
(`docs/concepts.md`, Delivery). So one name fed bars beside its quotes pays the half-spread
on a fill its bars made at a close inside the quote, and not on those its quotes made; a
bar's close at or beyond the touch is a fill at the touch, and pays neither. `spread`, `fixed_bps` and
`slippage_bps` price the fills the venue struck at a close or a print, and what a taker pays
past the touch on a quoted name is stated as `slippage_ticks`. Under `spread: quotes`,
`fixed_bps` is the width a fill with no quote before it pays, and a model that takes its
spread from quotes and states no width, over an instrument of its venue asked for neither
`quote` nor `book`, is admitted with a warning at `hyp validate` and `hyp add` naming
`costs.spread` and the instrument: a fill there is charged no spread at all. It is not
refused, because the file cannot say whether the strategy trades a name it reads: a signal
read and never traded — the trigger `kanso screen draft` writes as one name's prints beside
a follower read as another's quotes — is charged nothing either way, and a screen's hurdle
refuses a leg it trades read so. The block is scope: every metric is net of it, so a best selected under one schedule
is gross of what another charges, and `hyp add` clears `best` when any key of it moves,
`latency_ms`, `orders_per_minute` and `requests_per_cancel` included, as it does for `sizing`. A row pinned before 0.13 recorded no costs
in its pins, so its re-pin compares against the costs the file it pinned states, read back
from the state store; only when the store no longer holds those bytes, or this kanso cannot
read them as a hypothesis, does the missing key read as unchanged.

`costs.spread: dated` charges a width that moves with the year and the hour, where `fixed_bps`
states one for every fill: a table of rows under `costs.dated`, each the full widths, in basis
points of the mid, one instrument pays from its `from` day on, by part of the New York session,
with the sample it was measured on:

```yaml
costs:
  commission_bps: 0.0
  slippage_bps: 1.0
  spread: dated
  dated:                           # one row per instrument and year; the last stays in force
  - {instrument: DEMO.SIM, from: 2023-01-01, pre: 40, open: 12, rth: 3, post: 60, n_sessions: 5, n_open: 25}
  - {instrument: DEMO.SIM, from: 2024-01-01, pre: 20, open: 8, rth: 2, post: 30, n_sessions: 5, n_open: 25}
```

A fill pays half of one width of one row, as it pays half of `fixed_bps`, plus `slippage_bps`
where its price does not carry the spread (above): the latest row of its instrument whose
`from` is on or before the New York date of the instant its price was struck at, and of that
row the part of the session that instant is in — the minute the point covers, a bar being
stamped at its close, so `pre` is 04:00 to 09:30 (the bar stamped 09:30 among them), `open`
the bars stamped 09:31 to 09:35, `rth` the rest of regular hours to the bar stamped 16:00,
`post` to 20:00, and before 04:00 or after 20:00 the larger of `pre` and `post`. The instant is
the price's, never the fill's, and the venue says which it was: the stamp of the fill's name's
last point the venue had applied when it filled — a bar's close, never the instant a bar
published late was published at, or a print's own stamp, read as a bar's is, a nanosecond
before it. Under a `latency_ms` an order lands after the first point of any name after it
arrives, and fills at its own name's bar of that instant only where a bar of the name was that
point, and at its last bar before it otherwise — so an exit sent on the bar stamped 16:00 that
lands on the 16:01 instant pays `rth` in a name another name's bar opened that instant ahead
of, and `post` in the name whose bar opened it (`docs/concepts.md`, Delivery). With none, an
order a fill handler sends while the venue applies an instant's points fills at the market it
has applied so far. Each recorded fill keeps that instant as `price_ts_ns`. The last row stays
in force, so a certification window or a stage past the table pays the table's last year,
which no measurement past it moved. No calendar of early closes is read: a fill between an
early close and 16:00 pays `rth`. A daily bar is stamped at the
next New York midnight, so a fill at its close reads as overnight on its session's date and
pays the larger of `pre` and `post`, which is less than `rth` where a row states its `rth`
wider than both; no rule holds a row's parts to an order and `kanso hyp validate` compares
none, so a name whose row states its `rth` wider than both is under-charged at a daily close,
fill and reserve alike.

The rows are each a year's median, in force from that year's first day, so a strategy that read
one would know a width the market had not shown yet. They are stated in the hypothesis's own
`costs` and nowhere else: a `venues.<MIC>.costs` entry or a broker's declaration that states
`spread: dated` or `dated` is refused (exit 3) wherever the model is resolved, naming the venue.
No row is in force from after the research window's last day: no research fill pays one, and
every research card's reserve would read it — the certification year's row, in force from its
1 January inside the embargo, most of all — so it is refused (exit 3), and the last row on or
before research's last day stays in force through certification. The file does not say what
sessions a row was measured on, so a row in force within research must be measured on sessions
that end before the certification window opens; one measured past that is admitted, and hands
research a held-out width. Each traded name needs a row in force on
the New York date of the first instant a run delivers: a window is delivered from 00:00 UTC of
its first day, which is the evening of the New York day before, so a table whose first row is
the window's first day is refused, and a warmup reaches further back still. They reach no
`strategy.py`: the venue model a sleeve is handed (`self.venue_model`, its configuration)
carries `spread: dated` without the rows, the runner hands the harness the table apart, and
`strategy_integrity` discards a strategy that reads it; the research loop's proposer and the
explorer (`hyp explore`, which writes a `strategy.py` of a new hypothesis) are shown
`hypothesis.yaml` with the rows withheld, the rest of the file re-rendered without its
comments, and a candidate the explorer writes keeping the line that stands for them keeps the
parent's rows of the names its own universe lists, in force from on or before its own research
window's last day: one that trades fewer names than its parent, or researches less, could not
drop a row it was never shown. The withholding is the prompt's alone: `kanso research begin`
writes the pinned `hypothesis.yaml` into the lane directory whole, rows included, and
`program.md` has an agent working there read it first, so an agent that writes `strategy.py`
itself reads every row. What a sleeve
reserves when it sizes is the largest width any row of the name states for the part of the
session the point it is handling is in — every year's, so it reads the same on any day — and
`cost_rate`, which names no instrument, the largest of every row and part; under a latency a
fill priced in a later part than it was sized in can pay more than that. A
`full_book` entry places its budget over one plus twice the rate it reserves, so one sized in a
part an earlier year was wide in places well short of its budget, however narrow its own year's
row. What a fill was charged still reaches the strategy once it fills, through
`balance`, as every charge does. A `cost_scenario` on such a hypothesis states a
`fixed_bps` above zero, which re-prices every fill at that flat width: a scenario's parameters
are numbers and cannot carry a table, and one without the width, or at zero, would re-price
every fill at no spread, so `cert plan` and `cert run` refuse it. A screen whose model is
dated, from its own `costs` or a bound hypothesis's, is refused (exit 3), and a shared
book refuses a member charged one (exit 2).

`costs.maker_bps` charges a fill that rested on the book apart from the rest:

```yaml
costs:                             # scope: changing any key clears `best`
  commission_bps: 0.35             # every fill that took liquidity pays these three
  slippage_bps: 0.5
  spread: fixed_bps
  fixed_bps: 1.0
  maker_bps: -0.2                  # a fill that rested pays this alone; negative is a rebate
```

A fill the venue reports as a maker's — a limit that waited on the book until the market
reached it (`docs/concepts.md`, Delivery) — pays exactly the model's maker schedule —
`maker_bps` of its notional, and `maker_per_share` on each share where a layer states it
(below) — and nothing else: no slippage, because it filled at its own price, and no half-spread, because
the spread is what a resting order earns rather than pays. Negative is a net rebate, the way
a per-share-priced account that pays for displayed liquidity can come out ahead on a fill
that rested. Every other fill — a market order, a limit that was marketable when it arrived
— is charged commission, and slippage and half the spread where its price does not carry the
spread (above), and so is a maker's fill under a model that states neither `maker_bps` nor
`maker_per_share` (below): one filled at its own price inside the quote — on a print through
it, say — pays the half-spread and `slippage_bps` it never paid in the market. Leave the keys
out and no number moves. It is
applied where every cost is, once, in the runner's extraction, and `self.balance` books the
same rate. `cost_stress` multiplies a charge and divides a rebate, so a stress of one or more
never lets a fill earn more. What a sleeve reserves when it sizes is the larger of the maker
rate and the others, since an order cannot know whether it will rest. A fill a broker reports
with no liquidity side is charged as a taker's. The key is inherited like the rest of the
block, and a layer can restate it but not remove it.

`costs.commission_per_share` states a commission per share beside the one in basis points:

```yaml
costs:
  commission_bps: 0.0
  commission_per_share: 0.0055     # $0.0055 a share on every share that pays commission
  slippage_bps: 0.5
  spread: fixed_bps
  fixed_bps: 2.0
  maker_bps: 0.0                   # a fill that rested pays this alone, per share included
```

A per-share-priced account charges a cheap share more of its price than a dear one — $0.0055
is 5.5 bp of a $10 share and 0.2 bp of a $300 one — and a flat rate in basis points cannot say
so over a universe that spans both. The per-share commission is charged on every share of a
fill that pays commission at all: a taker's, and a maker's under a model that states neither
`maker_bps` nor `maker_per_share`. Per share means per contract on a multiplied instrument, whose notional is the
price times the contract multiplier, and so does `sell_fee_per_share` below. A maker's fill
under a stated maker schedule — `maker_bps`, `maker_per_share` or both — pays that schedule
alone, because it is by contract the whole charge on that fill; a per-share-priced account
states its maker charge as `maker_per_share`, commission less any rebate. It is applied
where every cost is, once, in the runner's extraction; `self.balance` books the same; what a
sleeve reserves when it sizes includes it at the price it sizes at; and `cost_stress` multiplies it with the rest, since it
is part of the recorded cost of the fill. Zero unless stated, so no number moves for a model
that does not name it.

`costs.maker_per_share` charges a fill that rested on the book per share, the way an account
priced per share charges it:

```yaml
costs:
  commission_bps: 0.0
  commission_per_share: 0.0040     # a taker's fill: $0.0040 a share, and …
  slippage_bps: 0.5                # … this on a fill at a print or a close; one at the touch carries the spread
  spread: quotes
  maker_per_share: 0.0040          # a fill that rested: $0.0040 a share and nothing else
```

A fill the venue reports as a maker's pays exactly `maker_per_share` on each share — on each
contract of a multiplied instrument — and nothing else: no commission in basis points or per
share, no slippage, no half-spread. `maker_bps` and `maker_per_share` are one maker's
schedule: a model that states either charges every maker's fill `maker_bps` of its notional
and `maker_per_share` on each share, the one it leaves unstated counting as nothing, so a
model stating both charges both, and one stating neither charges a maker's fill what any
fill pays. Like every key of the block the two are inherited key by key — a broker's
declaration, then `venues.<MIC>.costs`, then the hypothesis — so `maker_per_share` stated over
a layer that states `maker_bps` charges the two together; state `maker_bps: 0.0` beside it to
charge the share alone. Negative is a rebate. A sale pays the sell-side fees below on top,
as every sale does. It is applied where every cost is, once, in the runner's extraction;
`self.balance` books the same; what a sleeve reserves when it sizes takes the larger of it and
`commission_per_share` at the price it sizes at, since an order cannot know whether it will
rest, and a rebate reserves nothing of its own; `cost_stress` multiplies it with the rest and
divides it where it is a rebate; `cost_scenario` states it key for key. A screen's hurdle is
two taker fills, so neither maker key moves it. A fill a broker reports with no liquidity
side is charged as a taker's, and the `alpaca` adapter reports every fill so, since the order
updates it reads carry no side: a maker's schedule never applies to a fill it reports. No such
fill reaches a stage in this version, since `deploy` refuses a `clock: wall` execution client
(`docs/adapters.md`, *What is not wired yet*). Unset unless a layer states it, so
no number moves for a model that does not name it.

`costs.slippage_ticks` charges a fill that took liquidity in the instrument's own ticks, the way
an account that takes at the touch states what it pays to take:

```yaml
costs:
  commission_bps: 0.0
  commission_per_share: 0.004      # a taker's fill: $0.0040 a share …
  slippage_ticks: 1                # … and one tick over its fill on each share, within its limit
  maker_per_share: 0.004           # a fill that rested: $0.0040 a share and nothing else
  slippage_bps: 0.0
  spread: fixed_bps
  fixed_bps: 0.0                   # prices a bar-fed name; a quoted name's fill carries its spread
```

A fill the venue reports as a taker's — a market order, or a limit that was marketable when it
landed — pays `slippage_ticks` times the instrument's price increment on each share, read from
its definition, so one tick is a cent on a name quoted in cents, $0.0001 on a sub-dollar one
and the contract's own step on a crypto instrument; on a multiplied instrument it is per
contract, at the increment times the multiplier. A fill the venue reports as a maker's never
pays it: it filled at its own price. An order that carries a limit is never charged past it:
on each share the charge is capped at what the limit leaves above the fill's price for a buy,
or below it for a sale, so a buy limited at 10.02 that fills at 10.01 pays one cent of a
stated two ticks, and one that fills at its own limit — a limit priced at the touch, taken
there — pays none of it; a market order carries no limit and pays it whole. It is applied
where every cost is, once, in the runner's extraction, which records each fill's increment
and the limit its order carried when it filled; `self.balance` books the same; what a sleeve
reserves when it sizes includes it whole at the price it sizes at, beside the per-share
commission, and takes the larger of the two and `maker_per_share`; `cost_stress` multiplies
it with the rest; `cost_scenario` states it key for key and charges it on each recorded
fill's increment and limit — a fill recorded before v0.15.0 kept neither, so a scenario
charges it no tick, and a card is re-run before one is re-applied to it; and a screen's
hurdle charges it whole on both of its taker fills. Zero unless stated, so no number moves for
a model that does not name it. It states as a cost what the simulated venue does not do to
the price: the venue fills a taker at the touch it matched, and this key is the tick past it
the account pays, applied in the extraction like every other charge rather than by moving
the fill. So it does not know what the venue already did to the price: a market order's rest
that the venue walks one increment past the top level it filled pays that increment in its
price and the stated ticks on top, and a fill at an official open or close, which has no
touch, pays them as any taker's fill does — one tick of a cent being, by arithmetic, 0.32 to
0.81 bp of notional at closes of $123 to $316.

`costs.sell_fee_bps` and `costs.sell_fee_per_share` charge every sale on top of the rest,
whoever the venue reports the fill as:

```yaml
costs:
  commission_bps: 0.0
  commission_per_share: 0.0025
  slippage_bps: 0.5
  spread: quotes
  maker_bps: -0.2                  # a fill that rested earns this alone …
  sell_fee_bps: 0.206              # … but a sale still pays $20.60 per million of notional
  sell_fee_per_share: 0.000166     # and $0.000166 a share, as the account passes them through
```

A regulatory transaction fee is charged on sells alone, per notional, and a trading activity
fee per share sold, and an account passes both through whatever the fill's liquidity side:
a maker's sale under a stated maker schedule pays that schedule and these on top, where the
per-share commission does not. Before the keys existed the only way to state them was a
larger `maker_bps` on both sides, which charges a purchase for a fee it never pays. They
are applied where every cost is, once, in the runner's extraction; `self.balance` books the
same; what a sleeve reserves when it sizes includes half of each, since a round trip pays
them once and the reserve is struck per side; `cost_stress` multiplies them with the rest,
and `cost_scenario` states them key for key like any other. Zero unless stated.

`costs.limit_fill` is the one key of the block that is not a charge: it is how the simulated
venue fills a limit order resting on the book.

```yaml
costs:
  limit_fill: through              # touch | through | print_through | print_through_whole
```

When no layer states it, a hypothesis that holds quotes and prints at tick resolution —
`resolution` `tick`, `quote` or `trade`, requiring no `book`, and asking every name of its
universe for both `quote` and `trade` and none for `bar` — resolves to `print_through`, and
every other to `touch`: on bars there is no tape to fill a resting order from, and a
level-two book keeps a queue of its own. A name asked for one feed and not the other keeps
the whole hypothesis on `touch`, because the print rule fills a taker only on a quote in force
and a resting limit only on a print (below): a market order in a name asked for `trade` alone,
or a resting limit in one asked for `quote` alone, would never fill, where under `touch` it
does. A name asked for `bar` beside its quotes and prints keeps it there too, since a bar
walks the engine's bid and ask past the quote in force and a print rule over it is refused.
Every name of the universe counts, traded or not, since the file cannot say which names the
strategy trades: a signal asked for prints alone keeps the tape on `touch` beside a traded name
asked for both. Where no layer states a rule, `hyp validate` and `hyp add` warn, naming each
such name, what it is asked for and why, and each way off the warning: ask every name for
`quote` and `trade` and none for `bar` under `data_by_instrument`, each keeping every other
type it is asked for, since a type no name is asked for is refused — the `funding` a perpetual
requires, the series a `session_scope` reads — and drop `bar` from `data_requirements` where it
is there, and `bar_resolution` with it, which resolves to `print_through`; state `print_through`, offered only where no name
is asked for `bar` beside `quote` and fit only when each name short of a feed is a signal the
strategy never trades; or state `touch`, which keeps the rule. A `screen draft` of a cell
whose trigger and follower are read as different feeds of different names writes that shape.
A rule a layer states is not held to the names, and draws no such warning: a stated print rule
over a name asked for one feed is
admitted, and a market order in a name asked for `trade` alone, or a resting limit in one
asked for `quote` alone, never fills there. On a tape `touch` credits a
resting limit with no queue ahead of it, all that is left of it from any point beyond its
price and the size a quote shows again at every quote that shows it, and the card's fill
ratio, maker share and per-trade edge read those credits; the print rule credits it only from
the lit prints that reach it — one through it by that print's size, one at its price past the
size the quote showed ahead of it. A rule a layer states is the operator's and stands,
`touch` included. At tick resolution on the top-of-book venue, a maker schedule —
`maker_bps` or `maker_per_share`, from any layer — under `touch` or `through` is refused at
`hyp validate`, `hyp add` and `research begin` (exit 3), naming the key: it would price as a
maker's the fills those rules credit with no queue ahead of them. Where no layer states a rule
and the names alone kept the venue on `touch`, the refusal also names each such name and what it
is asked for, and its remedy leads with asking every name for `quote` and `trade` and none for
`bar`, each keeping every other type it is asked for, and dropping `bar` from
`data_requirements` where it is there, which moves the venue to `print_through` and admits the
schedule. Stating a print rule is offered on its own where no name is asked for `bar` beside
`quote`. Where one is, that rule is refused over it, so under a stated `touch` or `through` the
remedy offers it beside asking every name for both feeds that way, where both are required,
and where no layer states a rule it offers the asking alone. The maker keys' removal is
offered in every case. A `screen draft` carries a maker key the screen's `costs` state, which
its hurdle ignores, so a draft of a cell read off two feeds of two names meets this refusal. A
venue under a print rule that states no maker schedule is admitted with a warning, since its
resting fills are charged as any fill at their price —
`slippage_bps` and half the spread — which the account does not charge a maker.

Under `touch`, the engine's own rule, a resting buy fills the moment the market reaches its
price — a bar whose low is the limit, or a print at it. Under `through` the market has to go
beyond it: a low one tick under the buy, a high one tick over the sell, or a print past
either, and the order then fills at its own price — for all that is left of it, whatever the
size of the print or quote that went past, though a point beyond two resting orders fills only
the better-priced (`docs/concepts.md`, Delivery). A print counts only from the side that can
trade with the order — a seller's print or one with no aggressor for a buy, never a buyer's
(`docs/concepts.md`, Delivery). It is deterministic either way — the venue's fill model is
asked with a probability of exactly one or exactly zero and draws nothing — and it reaches
every run of the hypothesis alike: a card, a certificate, a replay on either code path and a
stage, whose simulated exchange is built from the same venue configuration a card's is. On
quotes it withholds less than its name suggests: the engine asks it only when the order's own
side of the book is at the price, so an ask that falls exactly to a resting buy fills it under
either rule, by the size it shows and again at every quote that shows it, an ask below the buy
fills all of it (only the best-priced buy, when several rest above it), and only a market
locked at the limit is left to it (`kanso doctor` re-checks the side a print reaches from and
each of these quote behaviours as engine facts). A broker fills as it fills: the key moves
kanso's simulated venues and nothing a broker does. Like every cost it is inherited — a
broker's declaration, then `venues.<MIC>.costs`, then the hypothesis — and two versions
certified under different rules cannot share a stage venue, which is one exchange: `deploy`
refuses the pair before it writes the stage (exit 2), naming `venues.<MIC>.costs.limit_fill`,
with `kanso strat retire` for either version or one rule stated for both as the remedy. A
tick version that states no rule and holds quotes and prints resolves to `print_through`, and
one researched on bars to `touch`, so the two meet that refusal on one venue unless both state
`touch` or `through`; a tick version that states a maker schedule cannot, since on the top of
the book at tick resolution only a print rule admits one, and a version on bars alone cannot state a print
rule, so those two never share a venue and one of them is retired.
A tick version's `latency_ms` is above zero, so beside a bar version at zero it meets the
latency refusal below as well.

**`print_through` fills a resting limit on the prints that reach it once the size ahead of it
has traded, and a taker only on a quote.** It is a rule for the top-of-book venue fed both quotes
and prints, and it moves both kinds of fill. A resting limit fills only on a print the venue
applied after the order reached its book at the price it rests at, from the side that can trade
with it, and that its terms do not mark unlit (below). A print strictly through its price — a
print under a resting buy, over a resting sell — fills it by that print's own size, shared across
the orders it reaches in price priority and then time at the price: a buy of 320 resting at 9.50
met by a print of 100 at 9.49 fills 100, and the next print under it another 100; one print of
300 under buys of 200 at 9.51 and of 200 at 9.50 fills the better-priced 200 and the other the
100 left. A print at its price fills it only once the size ahead of it there has traded, and by
what of the print is left past that size: a buy of 150 joining a bid of 9.48 showing 200 is
filled 100 by the third print of 100 there and 50 by the fourth. The size ahead is
estimated from the quotes, since a top-of-book tape shows no queue. When the order takes its
place it is what the quote in force shows at the order's price, less what the venue's takers
have taken there since that quote; nothing when the order's price is better than the
quote's side, inside the spread; and unknown when it rests behind the touch or no quote is in
force, and then, until a quote shows its price, only a print through it fills it. Each later
quote cuts the estimate to what it shows at the order's price — a size cancelled there is taken from behind the order first, and the
estimate never exceeds what the price shows — a quote whose side has moved away from the price,
a bid under a resting buy, leaves nothing ahead, one whose side is better than the price leaves
the estimate as it was, and one at a price whose estimate was unknown starts it at the size shown. A print at
the price cuts it by what of the print is left once the orders it is through have taken their
share, a taker filled at that price cuts it by what it took, and a print through the price
leaves nothing ahead. The orders resting at one price queue by the time each took its place: a
later one fills only past all that is left of an earlier one. The venue's takers and its resting
orders are every strategy's on it, not one sleeve's: a stage's versions share one venue, as a
book's members do, so one version's taker takes only what the others' left of the quote in
force, and its order at a price queues behind another's that took its place there first. An order
takes its place when the venue accepts it, unless a later modify sent it to the back of its
price, as a modify of either price or size does; a partial fill keeps its place, and a stop-limit
or a limit-if-touched takes its place at its limit when it triggers, not when the venue accepted
it. Orders that take their places at one instant — sent from one handler, or landing together
under a latency — keep the order the engine holds them in, which a modify does not re-sort,
rather than the order they landed in: at that instant an order modified to a price can stay
ahead of one that landed there before the modify did. Nothing else fills it: not a quote however
far through its price, not a bar, not a print the venue applied before the order landed, and not
one it applied before a modify moved the order to its price. That is one reading of how much a
print through a displayed limit fills — the size the tape shows traded there;
`print_through_whole` is the same rule with the other reading, a print through filling all that
is left of the order, as a market that traded through a displayed limit would have taken it
first, and a print at its price filling what of it is left past the size ahead under either. A
taker — a market order, or a limit marketable when it lands — fills against the quote in force,
at its touch and up to the size it shows less what the venue's takers have taken from it since,
never against a print standing as the book: three market buys of 80 sent while one quote
shows 100 at the ask fill 80, then 20 and 60 one increment past the ask, then 80 there. A limit
fills there and no further than its own price, so a buy limit never pays above its limit, and its
rest stays on the book at its price under the rule above; a market order's rest walks one
increment past the touch, as the engine walks any market order larger than the top level, so a
rule that sizes a taker down to the displayed size is the sleeve's to apply, from the quote it is
handed. Neither print rule has an auction rule: a print never prices a taker, so a
market-on-open or market-on-close order is not filled at the official print, and an exit sent
to take a session's open or close print does not fill there. Data that carries the official
price as a quote locked at it was measured to fill such an exit there under `touch` and
`through`. A limit sent immediate-or-cancel (`TimeInForce.IOC`) takes what that quote shows within
its limit and is cancelled for the rest — cancelled whole when the quote shows nothing it can
take — and one sent fill-or-kill fills whole from it or is cancelled, so neither ever rests for a
print. The quote in force is the last one the venue applied, until a print trades strictly
outside it — under a bid or over an ask it shows at a size — which ends it: a market that traded
there has left the quote. With no quote in force, or one showing nothing on the side a market
order takes, a market order is refused for want of a market and a limit rests at its price; so a
sleeve that buys at market on a print over the ask is refused rather than filled at that ask —
on a synthetic tape whose next session opens 98 cents over the last session's closing ask the
quote before would have filled it there, and on one whose prints jump nine cents over the ask
within a session nine cents under the market — and kanso's benchmark hold, refused so, sends its
entry again on the next point; under `touch` and `through` it does not, so a hold the venue
refused there holds nothing for the window, as it always has. A split restates the quote in
force, not the print the book holds. Under a stated latency a command due by a print's instant
lands before that print, so an order that reached the book in time is there when the print
arrives and a cancel that reached it in time has taken the order off; a command due at a quote
still lands after the quote, so a taker fills on the first quote at or after its delay — unless
a print comes first, when it fills on the quote before, if neither that print nor one since
traded outside it: a print outside the quote ends it before what is due by that print lands, so
a taker still in flight across a gap or a jump is refused or rests, as one sent on the print is.
A print carrying an aggressor reaches only the orders on the side it hit, as under the engine's
own rules. A hypothesis whose resolved `limit_fill` is either
value, from whichever layer, must require `quote` and `trade`, may not require `book`, and may
not ask an instrument for `bar` beside `quote` — a bar walks the engine's own bid and ask
through its prices, past the quote a taker fills on, so a market order sent on a bar that
traded over the ask would fill at that ask — though an instrument asked for bars alone, a
signal, is admitted beside the traded ones (`data_by_instrument`); `kanso hyp validate` refuses
it otherwise (exit 3), naming `costs.limit_fill`. Its remedy asks each instrument that carries
quotes for `quote` and `trade` alone, so followed as worded by a file that also requires a
type besides the market feeds — the `funding` a perpetual requires, the series a
`session_scope` reads, `corporate_action` — it can leave that type asked of no instrument,
which is refused in turn (exit 3), as `data_requirements: no instrument is asked for funding
once data_by_instrument is read` is over a perpetual: keep each such type in the lists of the instruments it belongs
to. A resolution that is a bar size, `1m` say,
requires `bar` of some instrument, so a hypothesis whose names all carry quotes researches under
either rule at `resolution: tick`, asking them for `quote` and `trade`: asking each for `quote`
and `trade` alone at `1m` leaves `bar` asked of nothing, which is refused too. One stage venue
applies every version's feed, so `deploy` likewise refuses (exit 2) a stage venue under either
rule whose versions between them ask one instrument for `bar` and for `quote` — one reading its
bars as a signal, another trading it on its quotes — naming the instrument, both versions and
`venues.<MIC>.costs.limit_fill`. The tick a taker pays
over the touch is a charge, not a price: state it as `slippage_ticks`, which is never charged
past an order's limit, so a limit priced at the touch and taken there pays its commission and no
tick, and state a resting fill's charge as `maker_per_share`. An account that charges $0.0040 a
share on every fill and a tick over the touch to take, with the regulatory fees passed through
on sales, states:

```yaml
costs:
  commission_bps: 0.0
  commission_per_share: 0.004      # a taker's fill: $0.0040 a share …
  slippage_ticks: 1                # … and one tick over the touch, never past its limit
  maker_per_share: 0.004           # a fill that rested: $0.0040 a share and nothing else
  slippage_bps: 0.0
  spread: fixed_bps
  fixed_bps: 0.0                   # prices a bar-fed name; a quoted name's fill carries its spread
  sell_fee_bps: 0.206              # the transaction fee and the activity fee, on every sale
  sell_fee_per_share: 0.000195
  limit_fill: print_through        # a resting limit fills on lit prints, past the size ahead of it
  latency_ms: 30                   # the time to decide and the route to the venue, one number
```

**Which prints fill is the data's to say.** A `TradeTick` has no field for where a print traded or
under what sale conditions, so a print's terms are a dataset of their own: one `print_terms` point
per print, at the print's instants and under its trade id, carrying the source's exchange and
condition codes as it gives them and `lit`, the source's reading of them — whether the print was
an execution on an exchange's displayed book in the regular way. Load them beside the prints
(`massive_print_terms`, or a `print_terms` file under `csv_parquet`, `docs/adapters.md`), then
take a snapshot. Under either print rule a print its terms mark not lit — off-exchange, odd-lot,
late, out of sequence, a correction, an auction print — fills no resting order and moves no queue;
it still reaches the sleeve as a print, and still ends the quote in force when it trades strictly
outside it, so a taker is decided as before and a card that rests no order and takes no more than
a quote shows reads a tape with terms exactly as it reads one without. So a print reported late,
or off any exchange, away from the live level makes the venue refuse a market order for want of a
market, or rest a marketable limit, until the next quote: the late prints measured on 2026-10-09
sat a median 4.7 to 17 bp from the live level (`docs/adapters.md`). Which prints may fill is the
venue's own rule and not a choice a hypothesis states: measured on 2026-10-29 over the regular
sessions of twenty names on 139 days of the vendor's flat files, 18.4 % of the 992.5 million
prints were lit — 34.4 % of the shares — and 41.4 % traded off any exchange, prints no displayed
order there could have been part of. A run reads a name's prints with their terms only when its
snapshot pins them — a `print_terms` dataset serving every day each print dataset of the name it
pins serves over the days it is fed — so terms loaded after the snapshot move no card pinned to
it. Every print of any other name is read as lit, and `research begin` names each such name
(`docs/cli.md`). A card is fed the research window and its warmup, and the certificate that
judges the run's best the certification window and its warmup, each read by that rule over its
own days, so `research begin` refuses (exit 2) a name whose terms its snapshot pins over one of
the two and not the other, naming the window short of them, before anything is pinned: its cards
and its certificate would fill resting orders on different prints. Load the terms over both
windows, each with its warmup. A print's terms reach the venue only from the catalog. A live feed
hands a stage plain prints, which it reads as lit, since a broker's live trades carry no terms;
and a stage that replays the catalog reads a name's prints with their terms only where the
version's snapshot pins them over the stage's days, by the rule above, which a snapshot taken
before those days were loaded does not. A stage's versions share one venue, as a book's members
do, and it is fed one series of a name's prints: read with their terms only where every version
reading the name's prints reads them so, and every print of the name read as lit, for all of
them, where one does not. So on paper a resting order fills on off-exchange, odd-lot and late
prints that a card whose snapshot pinned their terms never filled it on, and a version certified
on a tape with terms fills more often on its stage than in its certificate. One certified on a
snapshot that pins no terms read every print as lit in its cards too, and fills alike on both.

Four parts of a taker rule that waits for the first quote at or after its delay and sizes a
clip down to the displayed size are approximated: a
taker whose first point after its delay is a print fills on the quote before it (measured on
2026-10-10 on five sessions at 20 ms, 133 of 4,456 market orders, 26 of them priced otherwise, −6 to +5
ticks); a market order's rest past the displayed size — what the quote shows less what the
venue's earlier takers took from it, any version's or member's that shares it — walks one
increment, all of it when they took everything,
and pays `slippage_ticks` on top; a marketable limit's rest past the displayed size is not sized
down but rests at its own limit, through the quotes that show the market under it, and a later print
through it fills it there as a maker, at a price above the market for a buy, paying
`maker_per_share`; and a taker landing on or after a print outside the quote, before the next, is
refused if a market order and rests at its price if a limit, where such a rule would fill it on
the next quote (one of the 4,456). A quote carried across a gap — a session's last into the next's first prints —
stays in force until a print trades outside it, so a market order sent on a print inside it
fills at its touch, at most its spread from that print. A stage node's flatten after its
window's last point is a market order no later point can bring a quote for. What the sleeves
sent on that point and still had in flight under a latency lands first, under the rule — a
market order with no quote in force refused — so an entry it fills is closed with the rest,
under every rule; an order a fill handler sends in answer to that landing, or to the flatten's
own fill, is not, and the stage can stop holding what it fills. Then, under either print rule, a close the quote in force cannot fill — none
in force after a print outside it — is filled from the engine's own book, at the last print, as
`touch` closes it; a last quote showing nothing on the side the close takes refuses it under
every rule, and the stage stops still holding the position. Simulated execution keeps no
position across a restart, so in either case the next window starts flat and nothing realises
what the stage stopped holding.
`kanso doctor` checks every engine behaviour the rule rests on but two as an engine fact, and
the rule itself as kanso loads it; the two — the instants the venue stamps an acceptance, a
stop's trigger and a modify with, which rank a print's shares, and a stage flatten's fallback to
the engine's own book — are pinned by the suite (`tests/replay/test_print_through.py`).

`costs.latency_ms` is the other key that is not a charge: how long the simulated venue
takes to see an order.

```yaml
costs:
  latency_ms: 20                   # zero unless stated: no delay, no model; refused at tick resolution
```

At tick resolution a venue model may not leave it at zero: `hyp validate`, `hyp add` and
`research begin` refuse it (exit 3), naming `costs.latency_ms`, because at zero the venue
lands every order on the very point the strategy was handed when it sent it, before anything
later on the tape, which no route to a venue does — the one artefact the record measured at
zero, a re-post rule's +10.7 bp a session, vanished at any real delay. No latency is chosen
for you: any above zero is admitted, and the right one is the round trip you measure on your
route. On bars it stays optional, and `latency_stress` skips a model that states none.

Every order command — an insert, an update, a cancel — reaches the venue's book that many
milliseconds after the sleeve sent it, on both code paths alike, and the book carries on in
between: a print that would have filled the order in that interval finds it not there yet,
and a cancel that arrives after a fill finds the order filled. The venue acts on a command at
the first point of data after its delay has passed, and only after matching that point —
except that under `limit_fill: print_through` a command due by a print's instant lands before
that print (above) — so
the delay a run models is never shorter than the one stated and at tick resolution
exceeds it by one point. On a feed of prints, quotes or a book, and on any grain of several
names, a print, a quote or a bar reaches the sleeve through a flush marker at its instant,
and the command lands before the sleeve's handler for it on both code paths
(`docs/concepts.md`, Delivery). A change to the book is never held: the sleeve's
`on_order_book_deltas` for it runs before a command due at that change lands, and sees the
order sent and not yet on the book; the next point's handler sees it there. It models the
round trip from the strategy to the exchange's book through the account and route it will trade on, and it
is measured there, on real orders, rather than assumed. State the whole round trip: a feed
that reaches the strategy late and an order that reaches the book late add up, and a rule
that reacts to a point and posts lands the same instant either way, so one number carries
both. Availability (`ts_init`, `docs/concepts.md`) is a property of the data, when it became
public, never of the route that carries it to you. **Under a stated latency a cancel is not
instant**: it is a command like the rest, and the order it cancels can still fill until it
lands. So `submit_exit` counts an order waiting on its cancel as an exit still working, and
an exit that replaces one whose cancel is in flight is sized to what the old one cannot also
take — often nothing, in which case it returns `None`. What the cancel in flight held back is
owed, not dropped: kanso asks for that exit again, at the price given and sized to what is
left then, on every later point after the strategy's own handler has run, until it goes out
whole — so a sleeve that cancels and exits once is closed once the cancel lands, and one that
re-posts on every point replaces the owed exit with its own. An order sent on a session's
last point under a latency reaches the book on the next session's first, and one sent on the
window's last point reaches it after the window has ended and never fills, owed or not. One
sent before the window's last point that lands on it fills there on the research path where it
is marketable, and never on the replay node, which ends the window with it unfilled — an
exit's position still open, an entry's never opened. `kanso replay parity` compares intents,
and that order's was recorded when it was sent, alike on both paths, so it calls such a window
identical although the two paths' fills, positions and equity differ. It parts only where the
sleeve, seeing the fill on one path and not the other, sends something else on that last
point, and under a `period_target` where the order is a stopped week's flatten, at that
flatten's fill in the two paths' `period_stops` records. Measured on 2026-11-15 at 10 ms: an exit sent on the bar stamped 16:02
that landed on the window's last bar, stamped 16:05, filled at that bar's close in a card and
not at all on the node. An owed exit is forgotten when
the position is flat or has changed sides and when the sleeve asks for another exit in the
name. A cancel on that side takes back only an owed exit that has a price, as it would have
taken back the limit order itself; an owed exit at market stands for an order the venue
would have taken before any cancel that followed it, so the sleeve's later cancels leave it
owed. One an attached exit rule asked for is forgotten only when the position is flat,
whatever its host sends or cancels, so a rule that says exit once still closes. An owed exit
with a price still owed when a session ends is asked for at that price on the next session's
points if the position is still open; it never goes past flat, but the price may be the last
session's. Measured on 0.13.0, before exits
counted the ones still working: a rule that followed the ask with its exit on every change of
the book bought 50 shares in one session at 20 ms, sold 92, and was left short 42 to the
session's end, and every card of its lane at 20 ms held a position for close to a day. With
no latency stated a cancel lands before anything further is matched, so an order the venue
held open when its cancel was sent is not counted. **A cancel for an order still on its way
to the venue lands behind the order**, on every path, whatever the latency — `cancel_order`,
`cancel_orders` and `cancel_all_orders` alike; an order the engine's order emulator holds
has not been sent to the venue at all, and its cancel takes it out at once (above). The venue takes the order, filling it if it is
marketable, and then the cancel: with no latency stated before it matches anything further,
so an order sent and cancelled in one handler that does not fill when it is taken never
rests through a point; under a latency both land at the same instant, the order first. The
order counts as working until the cancel lands. A node may not yet have handed the order to
the venue when the strategy's handler cancels it, and would send the cancel ahead of it,
where it is lost and the order rests; kanso holds such a cancel back and sends it the moment
the node reports the order submitted, before the venue has matched it, so a node and a
backtest fill alike (`kanso replay parity`). A cancel of a market order itself is not sent
at all, by `cancel_order` or `cancel_orders`: on the top-of-book venue — every hypothesis that
does not require `book` — the venue answers a market order where it lands, so a cancel behind
it cancels nothing, and in nautilus_trader 1.231.0 it left one the venue refused for want of a
market neither rejected nor filled but pending the cancel for good, still counted as working,
so every exit sized after it came short. `cancel_all_orders` sends the engine's cancel of the
name, which cancels nothing of a market order there either. On a level-two book a market order
deeper than the book keeps its rest open, partly filled, and nothing fills it later:
`cancel_order` and `cancel_orders` leave it there — the venue would have rejected that cancel,
since it looks for the order among those resting on its book — and `cancel_all_orders` cancels
it, as the engine's cancel of the name cancels every order open in it. A cancel the sleeve
itself sends right behind a
modify of an order the venue already holds is not held back, as an exit at market's is: on a node it overtakes the
modify, where the backtest lands the modify first and fills it if it is marketable, so the
two paths can differ there. Zero, the
default, configures no latency model at all, so a venue model that states none is built
exactly as it was before the key existed. Like every cost it is inherited — a broker's
declaration, then `venues.<MIC>.costs`, then the hypothesis — and it is part of the
hypothesis's scope, so a re-pin that changes it starts the search again. A stage venue
carries the latency its versions were certified under, so two versions certified under
different values cannot share one, which is one round trip: `deploy` refuses the pair
before it writes the stage (exit 2), naming `venues.<MIC>.costs.latency_ms` and both
versions.

`costs.orders_per_minute` is the third key that is not a charge: how many of the account's
requests a minute the sleeve's orders may spend. `costs.requests_per_cancel` is the fourth: how
many of them a cancel of one order spends, the requests the broker's client sends for one.

```yaml
costs:
  orders_per_minute: 166           # unset unless stated: no rate holds the sleeve
  requests_per_cancel: 2           # one unless stated; a broker states its client's
```

A command is what the sleeve asks of the venue: a submit of each order — every order of a
list — a modify, and a cancel of each order, whether by `cancel_order`, `cancel_orders` or
`cancel_all_orders`. An order the engine's emulator holds is counted when the strategy submits
it, and its cancel when the strategy sends it, though the emulator sends the venue nothing
while it holds the order and sends the order itself, uncounted, when it releases it: a
strategy that cancels emulated orders spends its rate on requests no account received. A
cancel that would send nothing — of an order closed, or whose cancel is already on its way —
is no command, and neither is the cancel of a market order, which kanso never sends, nor a
modify the engine sends nothing for: one that changes nothing, or of an order closed or being
cancelled, or of one the engine was never handed, which its risk engine denies. Under a stated
rate a cancel of an order the engine was never handed is no command either — an entry the
rate dropped, which the strategy may still hold, one a filter refused or one sent in the
warmup: the venue holds nothing of it, so nothing is sent or held and no token spent, and a
strategy that cancels its last order on every point, whether or not it went, sends what one
that cancels only what went does. With neither key stated such a cancel is held back and
counted, as before the keys existed (below). Under a stated rate each command takes its tokens
from a bucket of that many — a submit and a modify one, a cancel `requests_per_cancel` — full
when the run starts and refilled at that many a minute **on the data clock** — `data_time`,
held so a point published late refills nothing — and never past full: the shape of the quota
kanso's broker clients hold themselves to, a burst of the rate and the rate after it, so a
rolling minute can hold up to twice the figure. It is the same code on every path, so a card,
`kanso replay` on either path and a stage node hold one strategy to one rate, and `kanso replay
parity` compares the orders that came of it and the commands counted. A rate below what one
cancel spends — an `orders_per_minute` under `requests_per_cancel` — is refused wherever the
venue model is resolved, at `hyp validate`, `hyp add`, `research begin` and `screen validate`
(exit 3), naming the venue, both keys and both figures: the bucket never holds more than the
rate, so the sleeve's first cancel would wait for ever and every entry and modify behind it be
dropped. A command finds **no token available** to it when the bucket holds fewer than it costs
— a list one for each of its orders, all or none — or, for an entry or a modify, while a cancel
waits for its tokens or an exit owed for want of a token waits for one (below). Then:

- **an entry is dropped and counted** — `submit_entry` in every form, sized or not, its
  quantity given or sized by the room, whatever it does to the position; and an order built by
  hand, or an overlay's hedge leg or clip, that opens or grows the position — inside the
  handler that sent it: it is not sent, `submit_entry` answers `None` for it as for an entry a
  filter refused, its hedges are not placed, and a clip dropped so holds nothing. So is **an
  entry's list** — one whose first order is an entry — short of a token for each of its orders,
  dropped whole, and **a modify**, whichever order it moves: the order stays as it was, at its
  own price and quantity, working as before. Each is counted on the card's `commands` as
  `refused_submits` — one per order — or `refused_modifies`, and the card **runs on** past it,
  measured on the entries the rate let through; a stage node, running the same code, drops the
  same commands and does not halt. Whether an order built by hand opens is read against the
  position the sleeve holds once its market orders in flight have filled and the exits the rate
  owes it at market have gone — owed for want of a token, or behind a cancel of its own order
  on the closing side that the rate deferred — as `held` reads it: an exit owed at a price is a
  limit, and is no more read as filling than a limit resting, an exit owed for part of the
  position takes that part, and an exit owed at market behind a cancel in flight or an order on
  its way, with or without a rate, is read as `held` reads it, not as gone. So **the second leg
  of a flip** — `submit_exit` and then `submit_entry` on the other side, in one handler, behind
  an exit at market or at a price, whether the exit took the last token or was owed — is an
  entry, dropped and counted rather than owed as an exit and forgotten once the exit has left
  the sleeve flat, and so is an order or a list built by hand on the other side behind an exit
  at market that went or that the rate owes; behind an exit at a price, one built by hand
  closes the position that limit may never close, and is an exit the strategy built itself
  (below). The bucket is asked first for an entry `submit_entry` sizes and for an order or a
  list built by hand, before it is sized by the room or funded: one it would not send is
  dropped and counted unsized and unfunded, never refused as `unfunded_order` or
  `one_position`, and the room, what the book can fund and a sized entry's check of what is
  held are read only for one it lets through, as with no rate stated;
- **an exit `submit_exit` sized is owed** — the strategy's, an exit rule's, an owed exit's —
  as it was asked: the whole position when no quantity was given, at the price given, asked
  for again as `submit_exit` sends one (above, for what an owed exit is). It is the only exit
  kanso owes, and one is owed a side of a name, so a second `submit_exit` asked past the rate
  while the first is still owed replaces it rather than adding to it, unless the first was an
  exit rule's, which its host's ask neither replaces nor adds to: asked twice for half the
  position, the rate owes one half, and the other stays held;
- **any other exit is refused** — one the strategy built itself, at market or at a limit,
  good till cancelled, for the day, immediate-or-cancel, fill-or-kill or good till a date, a
  stop, a post-only or part-displayed limit, an order sized in the quote's currency, an
  emulated order or one with an execution algorithm, an order of a list or a list whose first
  order closes, the engine's own `close_position`; and an overlay's leg or clip that closes —
  inside the handler that sent it, as `order_rate`, when the bucket holds fewer tokens than it
  needs. Owed, it would go as an order kanso built in its place, which the strategy holds no
  handle to and so could neither cancel nor move, cut at flat and sent at market or at a
  good-till-cancelled limit whatever was asked; dropped, it would leave open what the strategy
  asked to close. The card is a `discard` whose `sizing` gate carries the refusal: what was
  asked, when, what was held, and in `why` the bucket's level and any cancel waiting for its
  tokens. A strategy that closes with `submit_exit` is owed instead, and is never refused for
  the rate;
- **a cancel is deferred**: the order is working until the cancel is sent and lands, so an
  exit is sized to what it can still fill and an exit at a price behind it is owed, as behind
  a cancel in flight. One whose order filled or was cancelled meanwhile, or whose cancel went
  another way, is dropped and pays nothing, and holds nothing back from the moment its order
  closed: an entry or a modify sent from the handler of that order's fill finds the bucket as
  it is, and an exit refused there names no cancel waiting.

While a cancel waits for its tokens no entry and no modify takes one — an entry finds none and
is dropped, a modify too — so the handler's entries do not starve a cancel that spends two
requests, as they would by taking each single token that comes back before the cancel had two.
Nor does one while an exit owed for want of a token waits for one: the owed exit is asked for
again before the handler of each point, and under `depth` from each change once its views have
been handled, so a view's handler, which runs first and on an instant of its own, would
otherwise take every token that came back and the exit would never go. An exit takes a token
the bucket holds all the same, owed or not, so the rate refuses no exit it has a token for, and
exits asked for on every point can keep a cancel waiting, while the order it would cancel works
on and can fill. A deferred cancel goes before the handler of the point the bucket holds its
tokens on, and the exit owed behind it is asked for again as soon as it has gone, before that
handler too: with no latency stated the venue holds the order no longer once its cancel is
sent, so the exit takes a token the bucket still holds, or is owed for want of one, and an
entry the handler sends behind it is dropped and counted, or, with a token left for it, funded
on what that exit leaves. Under a stated latency the order works until the cancel lands, so the
exit stays owed behind the cancel in flight, as it is with no rate stated, and an entry the
handler sends meanwhile is funded on the position still held: where the book cannot fund it
beside that position, it is refused as `unfunded_order`, as it is behind any cancel in
flight. A sleeve acts only on points, and the venue
matches a point before any handler of it runs, on both paths, so **what waits for a token goes
on a later point, after the venue has matched it**: a cancel deferred on a session's last point
waits at least for the next session's first, where the order it was meant to cancel can fill,
and so does an exit owed there for want of a token. A strategy that must not carry an order
into the next session cancels it with a token to spare.

A command is counted, and pays its tokens, where the sleeve decides to send it — a cancel
kanso holds back until the venue has the order, or behind a modify, when it is asked for —
which both paths reach at the same instants. A stage node's flatten after its window is the
stage's, not the sleeve's: it lifts the rate and sends every deferred cancel first, so the
flatten goes out whole; a researched strategy may not lift it, spend it or read the bucket
(`kanso.criteria.integrity`, rule `RATE_MARKS`). Every card counts its commands whether or
not a rate is stated, and its digest carries the counts, the busiest 60 s and what the rate
dropped (`docs/concepts.md`, Card), which is how a rate is chosen: from the `peak_60s` of the
cards that ran without one, and, under one, from how many entries and modifies it dropped.

The figure is the sleeve's own. A broker states the figure its client holds the account's
requests to, and what its client sends for a cancel, for the venues it serves —
`docs/adapters.md` names each — and a workspace states its plan's figure as
`venues.<MIC>.costs.orders_per_minute` in `portfolio.yaml`; a hypothesis states the share it
may use. Several sleeves on one account share the account's rate, so each states a share:
`kanso doctor`'s `order rate` check sets a broker's own throttle, `[adapters.<id>]
requests_per_minute`, against the sum of the rates every version on a stage was certified
under, and warns where the throttle is below it — the client would hold back what the cards
sent at once — saying what it checks where a version states none or the broker's quota is not
one kanso reads. The figure bounds what the sleeve's orders spend and nothing else: a broker's
client also spends its quota on the engine's polling of orders and positions and on a feed's
sweeps, which leave the orders less of it and which neither the bucket nor the check counts.
Like every cost it is part of the hypothesis's scope, and a re-pin that states or changes
either key clears `best`; a broker's or `venues.<MIC>` figure moves the venue model every stored
number is measured under, so no card struck under another rate is matched against one struck
under this. Where no layer states either key — the broker's declaration included, and
`alpaca`'s states both — each is left out of the venue model a card, certificate or version
records, nothing is held back or dropped, and each path, the research engine and the node,
sends, fills and refuses exactly what it did before the keys existed: a card runs, records
and digests as it did, its digest's `commands` aside, which every card carries, and a
replay records as before. That
holds where the two paths already part: a cancel of an order the engine was never handed is
held back, as the cancel of any order not yet handed to the venue is, and sent once the
strategy submits that same order, which the research engine answers as not found, the order
resting and filling, and a node obeys, cancelling it — so a card fills what a replay's or a
stage's node does not. The handling above, where such a cancel is
neither sent nor held, is a stated rate's.

**A print at a resting limit's price fills it by its own size**, and no more: a buy of 320
met by four sellers' prints of 100 at its price fills 100, 100, 100 and 20, one part per
print, and met by one print of 1,000 fills whole (`kanso doctor` re-checks this as an engine
fact). Under `touch` and `through` a quote beyond the price, or a print beyond it from the side
that can trade with the order, fills all that is left of it whatever its own size — the same
buy met by one seller's
print of 100 a tick under it fills 100 and then 220 — and of two orders resting beyond one
point it fills only the better-priced. Under `touch` a print at a price is credited whole to
every order resting there: two buys at 9.50 met by one seller's print of 100 there fill 100
each. So the fills a run reports are as honest as the print sizes it is fed only for an order
alone at its price and no larger than the prints that reach it (`docs/concepts.md`, Delivery).
Under `print_through` a print at the price fills only past the size estimated ahead of the
order and one beyond it fills by its own size, shared across the orders it reaches, so a resting
fill is as honest as the prints that made it and the estimate; under `print_through_whole` one
beyond fills all that is left (above). A resting order sits on one exchange's book and is filled
only by the executions that reach that book, so the trade stream that stands in for that
exchange has to be its own executions, one print per execution: a consolidated tape fills the
order with prints from venues it never rested on, and a file that merges a run of same-price
prints into one hands it their sum in one fill. Measured on a posting strategy over one month of
two Nasdaq names, the consolidated tape's fills were an order of magnitude larger than the
exchange's own executions at the same prices and instants allowed. Under the print rules a
print's terms keep off-exchange and irregular prints out of the fills, and the quote's size at
the price stands for the queue, so the lit prints of every exchange and the size the quote shows
are read as one book. On a level-two book (`OrderBookDelta` data) the venue can also track queue
position — `queue_position` in the engine's venue configuration — so a limit that joins a level
showing 500 ahead fills only after those 500 have traded through; an order posted inside the
spread creates its own level and has nothing ahead of it either way.

A hypothesis that requires `book` needs the book on every UTC day its window holds a name's
bars, quotes or prints. A day that holds them and no change of that name's book — its book
archive missing, say — is refused, on a card, a replay and a certification alike, naming the
name and the days and the load that fixes it:

```
data: demo_book holds the book, and the catalog holds market data and no book change for DEMO.XNAS on 2024-01-03
remedy: load the book for DEMO.XNAS over 2024-01-03..2024-01-03 with `kanso data load`, then take a snapshot
```

The venue would otherwise match that day's prints against the book the day before left. A
card reports the refusal as a crash carrying that remedy, and `kanso research begin`
refuses a baseline that met it (exit 2). Hours of prints after a day's last change of the
book, in a day that has one, are not refused, and neither is a name whose changes all
follow another name's in what the engine is handed at once: the engine's own check counts
the first point of each batch it is handed, and refused such a name with its book on every
day — measured on 2026-10-03 on five OKX books, a chunk of six seconds held 49 changes and
18 prints of `BCH-USDT-SWAP.OKX` and none of the changes began a batch — so kanso makes the
check itself, of every point, and the engine's is off.

`kanso hyp validate PATH` says whether it is admissible and changes nothing either way:

```
$ kanso hyp validate hypotheses/demo_mr/hypothesis.yaml
error: hypotheses/demo_mr/hypothesis.yaml: windows: certification.start: 2024-12-31 overlaps
       the research window ending 2024-12-31
```

(exit 3). The embargo between the research and certification windows is enforced here rather
than trusted, because a certification window that touches the research window is not
out-of-sample and a strategy measured on it has no evidence behind it.

An id is 3 to 40 characters of `a-z`, `0-9` and `_`, and **`portfolio` is not one of them.**
A certified sleeve composes a strategy named after its hypothesis, and `portfolio` is how a
construct attached to the book names its host, so a hypothesis of that name would leave
`construct.host` meaning two things. `hyp validate` and `hyp add` refuse the id and say so;
`docs/constructs.md` has the reasoning under `allocation`.

`kanso hyp add` pins the file under the sha256 of its bytes. Edit it afterwards and kanso
says so rather than silently working from either version:

```
$ kanso hyp show demo_mr
sha        eb6db7b2cda1bb5626029df3e63c9b948ccaf49721e74580b673baff6c53703f
pinned     no (the workspace file has moved)
```

Re-pinning is `hyp add` again — **unless a run is active**:

```
error: demo_mr has an active run (7e4b3a48…), so it cannot re-pin
remedy: end the run with `kanso research end demo_mr` first
```

(exit 2). A run is pinned to the bytes it began with, which is what makes its cards
comparable to each other; re-pinning underneath it would silently change the question the
cards were answering.

A re-pin keeps `best` while the file still asks the same question. A change to the
`universe`, the `resolution`, `bar_resolution`, the `data_requirements`, `data_by_instrument` (an entry that
narrows an instrument), `session_scope`, `construct.id`, `sizing`, `objective.id`,
`warmup`, `benchmark`, `book`, `period_target`, `costs`, `depth`, a sleeve book's `members` or a
`forecast` block, any key of it, clears it — stripping the classification
counts, since a draft has no construct and the best was earned as one — and the event log
records `best_cleared` naming the field that moved. So does a re-pin whose card gates —
`constraints` and `required_constraints` together — name one the held pin did not, or one at
other parameters: the best was never judged by it, and the event's `gates_added` names it; a
re-pin that only drops a gate keeps the best. Either move is recorded on the re-pin's own
`repinned` event too, as `rescoped: true`, whether or not there was a best to clear, and no
stall of a run begun before it counts toward a park (`[research] park_after_stalls`, `docs/cli.md`).
`kanso classify` re-pins on the same terms, so
classifying onto another construct, or with another gate, clears it too. The windows are not scope:
moving the research window keeps `best`, and later cards are compared with a best measured
over other days. The cards and their blobs stay in state, and
`strategy.py` still holds the best-so-far bytes, so the next `research begin` starts from
them.

`program.md` is yours on the same terms: it is copied into the lane and pinned at
`research begin`.

`strategy.py` is **kanso's once a keep exists.** It is the best-so-far, written atomically
from the best blob after every keep that moves the hypothesis's `best` and every re-point
of it, so the file on disk is always the current champion. A keep that moves only its run's
best — a re-seeded run's baseline, a lesser keep under new pins — leaves the file alone.
Its bytes hash to the `strategy_sha` kanso shows:

```
$ shasum -a 256 hypotheses/demo_mr/strategy.py
f729a538831e3ea8f80c46b68c5993ed4662c168bd9c56541cdf570619b6f6e9
```

which is the `f729a53` in `kanso hyp show`, `research show`, the certificate's filename and
the certified source beside it. Editing it by hand does not change what a card evaluates —
a card evaluates the **lane** copy, `runs/<lane>/<hyp>/strategy.py` — and the next keep
overwrites your edit without comment. `kanso doctor`'s `best` check warns that it diverged,
naming both shas; it never fails, because editing that file is how you prepare the next line. If you
want to start from your own code, that is what `kanso research begin --from-workspace` is
for, and it clears `best` so the history says what happened.

`results.tsv` is rendered from state after every card, so restoring a lane from the best
never loses a row. Deleting it loses nothing. Its columns are `sha7 metric metric_se n_trials
n_trades wall_s peak_mem_gb status desc`, then the card's digest — `trades_per_session
hit_rate median_hold_s maker_share fill_ratio gross_bps_per_trade cost_bps_per_trade
net_bps_per_trade net_bps_per_trade_se gross_bps_per_session cost_bps_per_session
net_bps_per_session`, what its trades did, then `first_fill_s last_fill_s active_s`, when in
its return periods it filled (`docs/concepts.md`, Card) — appended after `desc` so that the
first nine columns sit where they always sat, and the timing after the twelve that came before
it. A digest number with nothing to be read off, and every digest cell of a crash, of a card
refused before or during its backtest and of a card recorded before 0.17, is empty; so are the
three timing cells of a card recorded before the digest timed its fills. A forecast card
fills two more columns after those, `skill_h` and `calibration_p_h`: each horizon's skill and
its calibration p, comma-joined in the order of its horizons. Its `n_trades` is 0 and its
trading digest cells empty, and on a trading card the two forecast cells are empty.

## `screens/<id>/`

`screen.yaml` is **yours**: what a screen measures, written by you or by an agent following the
`kanso-screen` skill, from the template `kanso screen new` renders. It holds the question and
nothing about the answer, so its bytes can be content-addressed, as a hypothesis's are. The
template's comments are its field reference; `kanso screen validate` is its admissibility check.

A screen is **bound** or **free**. `hyp: <id>` binds it to a registered hypothesis: its window
is that hypothesis's research window, read from the pinned bytes, its costs are the
hypothesis's, and every leg must be an instrument of its universe read at a type and grain it
researches. A free screen states `window` instead, and may state `costs` per venue.

| key | what it holds |
|---|---|
| `legs` | name → `{instrument, type, resolution?}`: a catalog instrument id, read as `bar` (with its `resolution`), `trade`, `quote` or `book` |
| `derived` | name → exactly one of `basket` (weights over legs), `spread` (`long`, `short`, `hedge: fixed` with `beta`, or `hedge: ols` with `fit: window` or `fit: first_fold`) or `gap` (`a`, `b`: one asset on two venues) |
| `groups` | name → a list of legs and derived legs, for a measure to name at once |
| `signals` | name → `{type, field, instrument}`: one numeric field of a registered custom type, read as a series filed under `instrument` — a file loaded by `csv_parquet` is filed under its entry's instrument and venue. The type must be registered once the workspace's extensions are imported (an unknown one is refused with the remedy `kanso ext show`), and the field one of its own annotated fields, `float`, `int` or `bool` — never `ts_event`, `ts_init` or `instrument_id`; a market type is a leg, not a signal. A signal is read as of an instant, by `ts_init` and never ahead, from the window's first midnight: only points filed under its instrument, never a market-wide one. It shares the namespace of legs, derived legs and groups, joins the data plan, the pin and the embargo as a leg's series does, and in a bound screen is filed under an instrument of the hypothesis's universe at a type the hypothesis requires (exit 3 otherwise) |
| `clock` | `grid`, the step a `grid` estimator samples on, and `hours`: `overlap`, or `{tz, span}` in a named time zone so daylight saving moves it |
| `measures` | each one of the measure library's: `lead_lag` (`from`, `to`, `estimator: grid` or `hy`, `lags`), `response` (`trigger`, `followers`, `side: with` or `against`, `horizons`, `latency_ms`) or `catch_up` (`leader`, a leg or derived leg; `followers`, never the leader alone; `within`, the trailing span the gap is measured over; `fit: window` or `first_fold` and `beta_over`, where and at what return span the follower's response to its leader is fitted; `enter_bp`, the gap and implied move that open a position; `close`, the share of the entry gap at which it has caught up, each at least 0 and under 1; `stop`, the multiple of it at which it has failed, each over 1; `max_hold`, the safety cap; `latency_ms`) or `condition` (`tests`, name → `{signal, when, against, entry, exit, hold, side}`: a declared signal; `when`, exactly one of `gt`, `ge`, `lt`, `le`, `eq`, `ne` and a number, the favoured state; `against`, under a contrast only, a comparison no number meets together with `when`, or `rest`; `entry` and `exit`, `open` or `close`, the session's first or last point, a period running from the previous session's when they are not `open → close`; `hold`, `while` or `{sessions: k}`; `side`, `long` or `short`, the position the favoured state takes. Then `followers`, a leg or a group of catalog legs, never a derived one; `payoff: contrast` or `long_flat`; `null_by: sign_flip` with `block`, at least every fixed hold, or `circular`, which takes every shift and refuses a `block`; `demean`, a list of `weekday`, `month`, `third_friday_week`, `pre_holiday` and `{turn_of_month: [last, first]}`, `[]` for the window's mean alone; `controls`, declared 0/1 signals, `[]` for none, each read as of the period's exit — the session's open or close, as the test exits — so a point every session, its `ts_init` at or before that exit and its `ts_event` on the session's date in the clock's zone, which a table stamped at midnight UTC on its date is not west of Greenwich; `latency_ms`, how long before the entry the decision is made; and, optional, `mde_power`, and `benchmark: hold`, under `circular` only (exit 3 under `sign_flip`), which sets every cell's positions against buying its follower and keeping it as well and has a verdict judge the cell by that (`condition.hold` below). The null's key is `null_by` and never `null`, which YAML reads as a key that is no value, and a file spelling it so is refused by that key's place (exit 3). Each cell is `condition/<test>/<follower>/<null_by>`, and two measures making one key are refused, so one set of tests can be measured once under each null) |
| `verdict` | optional, never defaulted: `alpha` (family-wise, over a measure's cells), `min_sessions`, and for a cell that trades — `response` or `catch_up` — `min_margin_bp` (gross per event less the hurdle) and `min_events_per_day`, both stated whatever the measures; an `alpha` below 2^(1 − `min_sessions`), the smallest p that many sessions can give, is refused (exit 3). A `condition` cell trades too, and is judged on its positions' margin and events a day, and on its `mean`, which must be above zero: its p ranks |t| and so is two-sided, and its `mean` is positive when the effect is on the side the test declares, so a cell whose p clears `alpha` with its `mean` at or under zero fails, `mean … bp is against the declared side` — over a hold of several sessions a round trip's gross is mostly the follower's drift, so the margin alone does not catch it; a cell of a measure that declares `benchmark: hold` is judged by the hold in place of its contrast's p and mean, and needs its `condition.hold.p` and `p_above_hold` both at or under `alpha`, failing as `p … against random timing above alpha …` or `p … that its Sharpe … beats the hold's … above alpha …`; its null's own floor refuses an `alpha` below 2^(1 − J) over the J blocks of `block` sessions in `min_sessions`, or under `circular` below 1/`min_sessions`, the floor of a family of `min_sessions` sessions — the fewest a cell is judged on, so the worst case: a family holding more has a lower one |
| `costs` | a free screen's, per venue, in the `costs` shape `hypothesis.yaml` takes: what its hurdles are struck under, as the last layer over the workspace's venue model; a bound screen is charged its hypothesis's. A `latency_ms` here is ignored: a response's latency is its measure's `latency_ms`, which `kanso screen draft` carries into the hypothesis. An `orders_per_minute` prices nothing a screen measures, and `kanso screen draft` carries it into the hypothesis as stated. A `spread: dated` here, or on a bound screen's hypothesis, is refused (exit 3): a hurdle strikes no fill, so there is no instant to read a row at, and the remedy is a flat `fixed_bps`. A bound screen refused because a traded leg read as `bar` or `trade` has no width under `spread: quotes` is told to state `fixed_bps` under `costs.<MIC>`, a block a bound screen may not carry; its width belongs in its hypothesis's `costs` or under `venues.<MIC>.costs` in `portfolio.yaml` |

Each parameter of a measure has the range the measure library declares, and `kanso screen
validate` refuses one outside it (exit 3):

| measure | parameter | from | to |
|---|---|---|---|
| `lead_lag` | `lag` | `1ms` | `1d` |
| `lead_lag` | `lags` (how many) | `1` | `64` |
| `response` | `move_bp` | `0.1` | `10000` |
| `response` | `within` | `1ms` | `1d` |
| `response` | `z` | `0.5` | `20` |
| `response` | `lookback` | `1s` | `30d` |
| `response` | `horizon` | `1ms` | `1d` |
| `response` | `horizons` (how many) | `1` | `32` |
| `response` | `latency_ms` | `0` | `60000` |
| `catch_up` | `within` | `1ms` | `1d` |
| `catch_up` | `beta_over` | `1ms` | `1d` |
| `catch_up` | `max_hold` | `1ms` | `1d` |
| `catch_up` | `enter_bp` | `0.1` | `10000` |
| `catch_up` | `close` | `0` | `1` |
| `catch_up` | `stop` | `1` | `100` |
| `catch_up` | `latency_ms` | `0` | `60000` |
| `condition` | `tests` (how many) | `1` | `64` |
| `condition` | `hold_sessions` (each fixed hold) | `1` | `252` |
| `condition` | `block` | `1` | `252` |
| `condition` | `controls` (how many) | `0` | `16` |
| `condition` | `turn_of_month` (each end) | `0` | `10` |
| `condition` | `latency_ms` | `1` | `86400000` |
| `condition` | `mde_power` | `0.5` | `0.99` |

A result is rendered beside the screen as `<sha7>-s<snap7>-v<ver7>.yaml` — the screen's bytes,
the snapshot and the measure library's version, the three pins its record in `state.db` is
keyed by. It is a rendering: editing it changes nothing, and `kanso screen show` reads the
record. The loader specs a run's fetches were made with are kept under `specs/`. A leg is
fetched for every day of the window its own market trades, whatever sessions the screen's
`clock` reads: a round-the-clock perpetual screened beside a weekday equity session is
fetched for its weekends too.

A result lists every series it read in `series` — a signal's under its custom type's id, with the
signals that read it — states in `assumptions`, one sentence a measure in the order declared,
what each measure's inference rests on, and in `assumption` the session measures' one, absent
when the screen has none, since a `condition` states its null's own — and holds one entry per
cell:

| field | what it is |
|---|---|
| `key`, `params` | the cell: its measure, legs and lattice point — a condition's `when` and `against` as an operator and a number, written shortest where that reads back exactly and in full where it does not, so `gt 2.0000001` is never rounded to `gt 2`, and its `benchmark` where the measure declares one |
| `mean`, `se`, `t`, `sessions` | across the sessions the cell held a value in. For `lead_lag`, the correlation at the lag. For `response`, a session's value is the sum of its events' drift-adjusted signal — the follower's signed move at its mid, less its session drift over the hold, in bp at one notional an event — so `mean` is bp a day of a follow, before any cost. For `condition`, across the held sessions the cell's values were defined in — under `circular`, only the sessions every cell of the measure holds, so a cell holding more gives them up — on the returns demeaned: long or flat, the excess a session in bp; under a contrast, the mean long less the mean short, signed by the side, and `sessions` the held sessions in either state. A session's value is its weight — long or flat its position less the cell's mean position, under a contrast `n / n⁺` long and `−n / n⁻` short over the `n` sessions holding one — times its residual. Under `circular` the weight is residualised on the demeaning design as the returns were, so `se` is the estimate's own however much the design shares with the state, and under a contrast with any calendar column or control kept a session in neither state holds one too, so `n` is every held session; with the intercept alone it holds none. Under `sign_flip` the weight is not, because residualised block sums run the null above its level where a design group spans several blocks (`docs/concepts.md`): where the design shares the state, `se` then overstates the estimate's own, and `t` understates it, by about `1 / √(1 − control_r2)` against `rest` and long or flat, and by less against a comparison, whose `control_r2` is taken over the sessions in either state — measured at a `control_r2` of 0.541 on a weekday design, one session in five in neither state, 1.32 where `1 / √(1 − control_r2)` was 1.48. With month dummies over a year or two, a state that changes sign inside the month at about a block's length — its first half, the expiry week, a cycle of about twenty sessions — has `se` understate the estimate's spread instead, and p run above its level, on the weights alone or residualised and at a `control_r2` near zero: contrasting the first half of each month with the rest over 2025 in blocks of 10, `se` 0.82 times the spread and 10.7% of p at or under 0.05. Judge such a state by `circular`. `t` is the block sums' and `se` is scaled to `mean` |
| `p` | family-wise over the measure's cells, by session sign-flip max-T; with 2^S sign vectors no more than `[screen] draws`, exact. A `condition`'s by its declared null: sign flips of its block sums, or circular shifts of its positions — `(1 + reaching) / (shifts + 1)` with every shift taken, which over the N sessions every cell holds is `(1 + reaching) / N`, and `(1 + reaching) / (draws + 1)` with the shifts drawn |
| `folds`, `folds_same_sign` | the means inside each calendar fold of the window, and how many share the sign of the whole. For `lead_lag`, the same quantity as `mean`. For `response`, **net** bp a day — gross less the hurdle — sharing the sign of `ceiling_bp_day`: so a cell can show a significant follow in `p` and every fold negative, a real move a taker cannot earn |
| `staleness` | a `grid` lead only: per leg, the share of grid intervals it did not print in; Hayashi–Yoshida and response cells have none |
| `clock_bound` | a lead under a second between legs whose timestamp kinds differ, or are undeclared: it may be the gap between two clocks |
| `in_sample_fit` | the cell reads a spread fitted on the window it is judged on |
| `response.events`, `events_per_day`, `unfilled` | events scored, a day over the sessions the cell was live, and events with no follower point to enter or leave at, counted and scored nowhere |
| `response.gross_bp`, `hurdle_bp`, `margin_bp` | per event: what a taker made (a quote or book follower buys the ask and sells the bid), the round trip charged, and the difference |
| `response.ceiling_bp_day` | the margin summed a day over the live sessions: one notional on every event and no capacity limit, so a bound a search can approach and never exceed |
| `response.hit_rate`, `drift_adjusted_bp` | the share of events whose gross was positive, and the drift-adjusted signal an event, the quantity `mean`, `t` and `p` test |
| `catch_up.beta` | a `catch_up` cell only: the follower's fitted response to its leader, of either sign; absent when the leader never moved over the fit span, and then the pair's cells hold no value. Its `response` fields are its positions', read as a response's are |
| `catch_up.closed`, `stopped`, `capped` | how many scored positions ended because the gap closed, because it grew to the stop, and because `max_hold` came first |
| `catch_up.hold_median_s`, `hold_p90_s` | the holds those exits produced, in seconds: an output of the conditions, never an input |
| `condition.*`, its `response` | a `condition` cell only. Its `response` fields are its positions': `events` the round trips, each a maximal run of held sessions with one direction, joined across sessions only when its periods are contiguous; `gross_bp`, `hurdle_bp` and `margin_bp` a round trip; `ceiling_bp_day` the net a held session; `unfilled` the periods that could not be scored; `drift_adjusted_bp` the demeaned signed move a round trip |
| `condition.sessions_when`, `sessions_against`, `exposure` | held sessions the position took the favoured side in, and the other (contrast only); the share of held sessions with any position |
| `condition.episodes`, `episodes_against`, `longest_run`, `skipped` | runs of each state among the decisions, the longest run of `when`, and onsets a fixed hold let pass |
| `condition.blocks`, `shifts`, `exact` | the blocks a sign-flip null judged the cell on; the shifts a circular one has, N − 1 over the N sessions every cell of the measure holds, the only ones a circular family judges any of its cells on; and whether every assignment the null has was taken once rather than drawn — a statement about the arithmetic, not about how well the null's assumption holds |
| `condition.raw_bp`, `drift_bp_day` | the estimator on the returns less their mean alone — what `mean` would be with `demean: []`: long or flat each session's position less the cell's mean position times its return, so the follower's drift times the exposure is no part of it, and `raw_bp` less `mean` is what the calendar and the controls took — and the follower's mean return over the held sessions |
| `condition.long_flat_bp`, `long_flat_ceiling_bp_day` | under a contrast only: the long-or-flat realisation of the same test, its excess a session and its net a session after its own round trips — reported, never judged |
| `condition.control_r2`, `dropped` | the R² of the state on the demeaning design — under a contrast, of its long side over the sessions in either state — absent when the state never varies: against `rest`, `mean` is exactly the state's least-squares coefficient on the returns beside the design times one less it, long or flat that times f(1 − f) at exposure f, and against a comparison only approximately so, its residuals fitted on sessions in neither state too, so dividing `mean` by one less it overstates the move, with month dummies and many sessions in neither state a median 1.60 times, from 1.03 to 7.28 — measured on twenty year-long states under month dummies with about half their sessions in neither; the design's columns that held nothing, by name |
| `condition.folds_adjusted`, `folds_adjusted_same_sign` | the estimator inside each fold, and how many share the sign of `mean`: under a contrast long less short weighed afresh there, and long or flat each session's position less the fold's own mean position times its residual — the residuals were fitted over the window and sum to zero there, not in a fold, so a position times its residual alone would carry the fold's drift times its exposure |
| `condition.critical_t`, `mde_bp` | with a verdict and `mde_power` only: the least absolute t the cell's null passes at `alpha`, and `(critical_t + Φ⁻¹(mde_power)) × se`, in `mean`'s units — a detection threshold, never a forecast. Under `circular` the null's maxima are made by the observed data, which a shift of a session or two nearly re-aligns, so a real effect raises the threshold: it is conditional on the data seen, larger the larger the effect |
| `condition.signal_age_median_s`, `signal_age_max_s` | how old the point a decision read was, over the held sessions |
| `condition.hold` | under `benchmark: hold` only: the cell's positions against buying its follower and keeping it over the same held sessions. `sharpe` is the annualised Sharpe, at a zero rate and one degree of freedom, of what the positions made each held session — the position times its period's simple return, in bp of one unit of notional, less each fill on the session it was made in, a position's entry on its first session and its exit on its last, the fills the cell's own round trips are, crossing the touch on a quoted follower — and `sharpe_hold` of the hold's: its close-to-close simple return each held session, from the previous session's last point the follower has or the session's own first on its first, whatever the test's entry and exit, booked as a position of one held through every held session and joined across contiguous ones as any position is: a buy at each run's first session's start and a sale at its last one's close, one round trip over held sessions with no gap, and at a gap — a state undefined, a session another cell of the family lacks — the round trip the positions pay there too, so a cell held long close to close throughout is the hold fill for fill. `annualisation` is the held sessions per year of the window, both Sharpes'. `difference` is the first less the second, `difference_se` its paired error by Memmel's correction of Jobson–Korkie, as `wf_sharpe_vs_hold`'s is, and `excess_bp` the mean a session of the positions' net less the hold's. `null_mean` and `null_sd` are the cell's difference's mean and spread over every alignment its circular null takes, the observed among them — what the same positions make at random: close to close, `null_mean` is below zero where the follower rose and they were not long; another entry or exit earns another series than the hold's, which can carry a higher Sharpe, so it can sit above zero however the follower moved. `p` is one-sided and family-wise against random timing, the hold unmoved: each cell's difference studentised by its own `null_mean` and `null_sd`, `(1 + shifts whose largest studentised difference across the family reaches this one's) / (shifts + 1)` — the largest raw difference would let one cell's chance level set every other's bar — and one for a cell whose difference does not vary. `p_above_hold` is the one-sided p of `difference / difference_se`, times the cells of the family holding any session, capped at one, and one where `difference_se` is zero: p says the positions beat random timing, `p_above_hold` that they beat the hold. `critical`, with a verdict, is the difference a cell must exceed for its p to be at or under `alpha`. `folds` is the difference inside each calendar fold, at the window's annualisation, `null` for one holding fewer than two sessions, and `folds_same_sign` how many share its sign |
| `judged`, `reason` | `pass`, `fail` or `thin` under the verdict, and every clause the cell missed — for a `condition` cell, a `mean` at or under zero among them, as `mean … bp is against the declared side`, whatever its p; for one under `benchmark: hold`, its hold's p or `p_above_hold` above `alpha` in their place, as `p … against random timing above alpha …` and `p … that its Sharpe … beats the hold's … above alpha …` |

The summary says whether the result is `worth_a_lane` — a cell that trades, `response`,
`catch_up` or `condition`, passed; a lead alone names no trade — counts the cells each way, and ranks the
passing ones in `best`: cells that trade by `ceiling_bp_day`, then leads by |t| whichever way they point, so a negative lag, the reverse
direction, can rank beside its mirror.

Spans are `<n>(ms|s|m|h|d)` — finer than a hypothesis's grain, because a lead between two venues
is measured in milliseconds — and a lag carries a sign, positive when `from` leads `to`. The
followers of a response are `followers` and never `on`: YAML reads a bare `on` as the boolean
true, and a key that is not text is refused by its place. Every list of a measure is a declared, finite lattice; its cells are the cross product —
a catch-up's are follower by entry by close by stop, a condition's test by follower — and `kanso
screen validate` prints how many there are.

A session is read over `clock.hours`, from its opening instant to the instant before its close,
so a series stamped at its close needs a span that says so: one-minute bars stamped at their
close read a US regular session as `span: "09:31-16:01"`, the 09:31 bar its first and the 16:00
bar its last, where `"09:30-16:00"` would read the pre-market 09:30 bar and drop the closing
one. A condition's open and close are those two bars.

## `models.yaml`

The LLM register and the routing table, and yours entirely. It holds **model ids, providers,
tiers, context sizes, prices and the variable name each key is read from — never a key.** By
default that name is `KANSO_<PROVIDER>_API_KEY`; `api_key_env` overrides it with another
name, and an override replaces the standard name rather than adding to it.

`routing` maps each task class — `classify`, `certify_plan`, `propose`, `align_check`,
`explore` — to a tier, a thinking effort and an output cap. `kanso models check` prints the
register as the router reads it and then makes one minimal call to every configured model.

The cap is what one answer may spend, thinking included. A `propose` call for a turn of
`[research] cards_per_turn` proposals asks for that many answers in one, and is sent with
that many times the route's `max_output`: the shipped 4096 tokens is sized for one diff,
and eight diffs of a strategy several hundred lines long, with the thinking beside them,
can need several times it. An answer cut off by its cap is not JSON, so it takes the ladder as a wrong
answer and, three times cut off, fails the step. A model whose own output limit is under
the multiplied cap refuses the call; a smaller `cards_per_turn` or `max_output` is the
remedy.

One call connects within fifteen seconds and then waits **seven minutes** for the answer,
and neither client retries — the router's ladder is the only retry kanso has. A model you
serve yourself, a `local` entry whose `base_url` is a process you wrote around a vendor's
CLI, should give up sooner than that: a `propose` through such a shim regularly runs for
more than four minutes, and whichever side gives up first decides what you read. The shim's
own status arrives as `<model>: the provider answered 504`; kanso giving up first arrives as
`<model>: the request did not complete (ReadTimeout)`, which names nothing the shim was
doing.

The `openai_compat` protocol has never been driven against a server that speaks it: what it
sends follows that protocol's published rules, not a measured response. It sends each task's
schema under `strict: true`, which requires every property of an object to be listed as
required, and `classify` leaves a construct's `host` and `params`, and a constraint's
`params`, optional, so a strict server may refuse `classify` where the `anthropic` protocol
answers it.

A workspace with no register is refused where a model is actually needed:

```
$ kanso models check
error: no models.yaml at …/models.yaml
remedy: write models.yaml, or run `kanso init` in a fresh directory
```

(exit 2; `kanso cert plan` gives the same answer). What does **not** need a register is worth
knowing: `research begin`, `research card` and `cert run` against a pinned plan all run to
completion with `models.yaml` moved out of the way. The model is in the proposer's seat, not
in the measurement.

`kanso research run` reads the register at its first model call, not before. On a hypothesis
with no active run it begins one first: the baseline card runs and the hypothesis moves to
`researching`. A missing register, or one with a tier no model serves, is therefore refused
after the baseline is spent, and the run it began stays active until `kanso research end`.

## `instruments.yaml`

The resolved-instrument cache, its provenance and your corrections, in one file with a
field-level split down the middle.

**Yours:** `override` (fields applied after resolution and before the instrument is
constructed — a correction, not a note), `attributes` (free-form facts strategies and gates
may read), `corporate_actions`, and `manual`. **kanso's:** `nautilus_id`, `asset_class`,
`resolved` and `sources`, rewritten by `kanso data instruments resolve` and only when a
resolution actually changed them. `sources` is the vendor's own key, by reference adapter,
and it is what that adapter is asked for: an entry may be filed under any key and a
hypothesis may name it by its qualified id, and the vendor is still asked for its own
spelling. An entry with no key for the configured adapter is asked for as it was named.

A universe names an instrument by its `nautilus_id`. `kanso hyp validate` and `kanso hyp add`
also accept an entry's key, since both resolve the universe through the file's keys, but the
data is loaded, resolved and snapshotted under the `nautilus_id`, so a universe naming a key
that differs from it — `BTCUSDT-PERP` in the perpetual example below — is refused at `kanso
research begin` (exit 2) with `no snapshot covers` the key and the remedy to load the data and
take a snapshot, which is already done. An instrument id is one series, and nothing continues
one instrument under another id across a ticker change: a series renamed mid-window is two
instruments, so the new id over the old span is a hole coverage refuses, which a screen's data
step asks the vendor to fill. Re-file the old id's bars under the new one with a `csv_parquet`
load, or start the window after the change.

An entry is resolved again through the adapter that resolved it, which `resolved.adapter`
records. An id nothing has resolved is asked of the one adapter that declares its venue in
`venues` (`docs/adapters.md`) — `ETH-USDT-SWAP.OKX` of the exchange's — and of `[data]
reference` otherwise, an equity under its symbol. So a workspace
may hold instruments from more than one source — a perpetual beside the equities a screen
reads it against — and change `[data] reference` between them: each entry keeps the source
that defined it, and a hypothesis on either validates. Asked of the other source instead, a
vendor refuses an instrument it does not list, and the hypothesis could not be registered.

An edit to `override` reaches the store at the next `kanso data instruments resolve` and
never before: `hyp validate` and `hyp add` build the definition in memory to check it, and a
run is priced under what the store holds. Resolved as of a date the store already holds a
definition for, an edited override is a correction of that definition, and a correction is
explicit — the plain command refuses by name (exit 2) and `--refresh` replaces it. Resolved
as of another date it is added beside what is held, since what an instrument was on each
date is its own fact.

A run asks the reference adapter nothing about an instrument the store holds. `research
begin` and every card build the venue model from the definitions a card is priced under —
the newest-dated the store holds of each instrument, which are what the run's snapshot pins
— whatever date the cache was resolved as of, so lanes starting together send the vendor no
request at all, and a vendor that is down or throttling stops no run. An edited `override`
therefore changes no run until it is resolved and snapshotted. Only an id the store holds no
definition of is resolved, in memory, and a run over one is refused by name when its
snapshot is chosen.

Validation does ask. `kanso hyp validate` and `kanso hyp add` resolve the universe as of the
research window's first day, because whether each id was listed then is a fact a stored
definition does not record, and the cache answers only a resolution made as of exactly that
day. An id resolved as of another day — which is what `kanso data instruments resolve` does
without `--as-of`, resolving as of today — is asked of the reference adapter once per id at
every validation.

`manual: true` suppresses resolution entirely and requires you to supply the constructor
fields yourself. That is the path the file loaders, the synthetic loader and the demo take,
and it is why a workspace can run end to end with no reference adapter and no credential.

Tick and lot come from kanso's dated convention table where one is on file — US equities —
or from the reference provider's measured definition, and otherwise from your `override`;
they are never guessed. Two things a definition may not carry, from `override` or from what
the reference adapter resolved, and each is refused by name (exit 3): a non-zero
`maker_fee` or `taker_fee` — the runner charges commission once, from the venue model, so
state it under `venues.<MIC>.costs` or the hypothesis's `costs`, because the simulated venue
would charge the instrument's rate on every fill on top — and an inverse perpetual. A rate
your `override` states, remove from it; a rate the reference provider resolved, state as
`"0"` in the entry's `override` (`maker_fee: "0"`), which wins over the resolved field — a
`--refresh` alone would fetch the provider's rate again. `margin_init` and `margin_maint`
stay yours to correct. `kanso doctor` fails its `instruments` check on a stored definition
that carries a maker or taker rate, naming it and the
`kanso data instruments resolve ID --as-of DATE --refresh` that replaces it once the rate is
gone.

### A perpetual

A crypto perpetual swap is an entry of asset class `CRYPTOCURRENCY` with
`instrument_class: swap` in `override`, and it builds the engine's `CryptoPerpetual`. No
convention table covers one, so a manual entry states its contract as the venue publishes
it:

```yaml
BTCUSDT-PERP:
  nautilus_id: BTCUSDT-PERP.SIM
  asset_class: CRYPTOCURRENCY
  manual: true
  corporate_actions: none
  override:
    instrument_class: swap
    base_currency: BTC
    quote_currency: USDT
    settlement_currency: USDT
    multiplier: "0.01"          # one contract is 0.01 BTC
    price_increment: "0.1"
    price_precision: 1
    size_increment: "1"
    size_precision: 0
    lot_size: "1"
```

`multiplier` and `lot_size` are required, though the engine would default both to one: a
contract value of one is a claim about the contract, and most perpetuals' is a fraction of
a coin. The precisions follow from the increments when you leave them out. kanso builds the
contract linear, and a definition stating `is_inverse: true` is refused by name (exit 3) —
the runner's notional is `qty x px x multiplier` in the quote currency, and an inverse
contract's is not. `min_notional` and `max_notional`, where a venue states them, are
amounts in the settlement currency: `min_notional: 5` is five USDT. A perpetual settles in
its `settlement_currency` and is booked in its `quote_currency`, so both must be its venue's
account currency — `[research] currency = "USDT"` in `kanso.toml`, or
`venues.<MIC>.currency` in `portfolio.yaml` — or `kanso hyp validate` refuses it (exit 3);
one whose two differ fits no account. What a perpetual is to a
card, and what it is not yet, is in `docs/concepts.md`.

A perpetual the exchange lists need not be written by hand. Name the OKX package's public
reference and the regional host, and resolve it by the exchange's own id with the venue
appended:

```toml
[research]
currency = "USDT"         # or broker = "okx", whose venue OKX declares a USDT account

[adapters.okx]
region = "us"

[data]
reference = "okx"
```

```
$ kanso data instruments resolve BTC-USDT-SWAP.OKX --as-of 2026-09-30
```

The entry is written for you — `asset_class: CRYPTOCURRENCY`, `instrument_class: swap` in
`override`, and `sources: {okx: BTC-USDT-SWAP}` — and the contract's size, tick, lot and
minimum come from the exchange's listing, with no credential sent. An `override` you add to
that entry is applied over what the exchange lists. An inverse contract (`BTC-USD-SWAP`) and a
contract that is not live are refused by name (exit 3); `docs/adapters.md` lists the fields
it reads and why the definition's fees are zero.

Its history loads the same way, with no credential, once the swap is resolved — its prices
and sizes are read at the definition's precision, sizes in contracts. One spec per loader:

```yaml
loader: okx_bars                 # candles, stamped at their close
instruments: [BTC-USDT-SWAP]
start: 2026-09-28
end: 2026-09-28
resolution: 1m
```

```yaml
loader: okx_trades               # every print, from the exchange's daily archives
instruments: [BTC-USDT-SWAP]
start: 2026-09-28
end: 2026-09-28
```

```yaml
loader: okx_book                 # the book, kept exact to `levels` deep, from the daily archives
instruments: [BTC-USDT-SWAP]
start: 2026-09-28
end: 2026-09-28
levels: 3                        # required, 1 to 400; okx_book only
```

```yaml
loader: okx_funding              # the realised rate at each settlement
instruments: [BTC-USDT-SWAP]
start: 2026-09-01
end: 2026-09-28
```

```
$ kanso data load --loader okx_funding --spec funding.yaml
```

A range reaching before what the exchange serves — about three months of funding, about
six of `1s` bars — or into a UTC day that has not ended is refused naming the day to use
(exit 3); `docs/adapters.md` gives each loader's source, horizon, units and rate limits.
`okx_trades` and `okx_book` write each UTC day as a dataset of its own, with its own
manifest, so a range of them is as many datasets as days, and `data show` joins them into
one span.

**A perpetual's funding is data it requires.** A held perpetual pays or is paid funding at
every settlement, so a hypothesis whose universe holds one lists `funding` in
`data_requirements`, or `kanso hyp validate` refuses it (exit 3) naming the instrument:

```
error: data_requirements: BTCUSDT-PERP.SIM is a perpetual and funding is not required; a perpetual's P&L is not honest without the funding it paid and was paid
remedy: add funding to data_requirements and load its realised funding history
```

What makes an instrument a perpetual is its resolved definition — the engine's
`CryptoPerpetual`, the same definition the settlement check reads — never its id.

`funding` is a built-in custom type, `kanso.data.types.Funding`, whose points carry
`instrument_id` and `rate`. The rate is the **realised** rate of the period that just
settled, as a fraction of notional — `0.0001` is one basis point, paid by longs to shorts
when positive and by shorts to longs when negative. It is never the rate a venue publishes
for the period in progress: that is a prediction, which moves until the instant it settles,
and a series of predictions read as payments charges a book what it was never charged. Load
the settled history, and leave a feed's "current" or "next" rate out of the catalog. A rate
that is not a finite number — `nan`, `inf` — is refused at load, as any custom type's
decimal field is: a placeholder would be booked as a payment.
`ts_event` and `ts_init` are both the settlement instant, since that is when the rate stopped
moving and when it was paid, so a funding dataset is `realtime` and names no publication
rule. A file maps `ts_event` and `rate`, and `instrument_id` where it holds one — the entry
names the instrument otherwise — and leaves `ts_init` unmapped; a `ts_init` mapped earlier
than the settlement is refused at load (exit 3). Three settlements of a day:

```
instrument_id,rate,ts
BTCUSDT-PERP.SIM,0.0001,2024-01-01T00:00:00
BTCUSDT-PERP.SIM,-0.00005,2024-01-01T08:00:00
BTCUSDT-PERP.SIM,0.000125,2024-01-01T16:00:00
```

```yaml
loader: csv_parquet
timezone: UTC
files:
  - path: data/btcusdt_funding.csv
    instrument: BTCUSDT-PERP
    venue: SIM
    type: funding
    columns: {instrument_id: instrument_id, rate: rate, ts_event: ts}
```

`funding` is required of a hypothesis and asked of its perpetuals alone. A spot leg settles
no funding, so a basis universe — `[BTCUSDT.SIM, BTCUSDT-PERP.SIM]` with `data_requirements:
[bar, funding]` — is covered by bars for both and a funding history for the perpetual only;
which instruments are asked is read from the stored definitions, as `hyp validate` reads
them. `research begin` refuses a snapshot whose funding dataset for a perpetual does not
span the research and certification windows, whole UTC days as for every series, and a card
is handed each point of its window in `on_data`, at the settlement instant, as a `Funding`.
**The runner books each settlement once**, in its extraction, where every other cost is
applied: the rate on the quantity held before the instant — a fill stamped at it is not held
there — times the last print at or before it and the multiplier, out of cash — a long pays a
positive rate, a short receives it — and the sleeve's `balance` has booked the same amount
by the time `on_data` is handed the point. What that puts in a card's run, its trades and
its equity is in `docs/concepts.md`. A dataset without a settlement that happened is a card
that did not pay it: load the whole settled history of each window.

A workspace whose entries are all `manual` may still name a reference adapter in `[data]
reference` without setting that adapter's key: the adapter is built only once resolution
finds an id the cache and the manual entries cannot answer, and building it is what
resolves the credential. Name the vendor you will eventually resolve through; you need it
configured on the day you first ask it something. A research run is never that day for an
instrument the store already holds.

The registry of record is the catalog's instrument store, not this file — `kanso data
instruments show <ID>` reads the store and renders the definition a run would use, the
newest-dated one it holds. The file is the cache and the place your overrides live, so
deleting it costs you the overrides and a round of resolution, not the definitions.

### The split schedule

An equity's `override.info.splits` is where you declare the splits it has been through. It
and `info.timezone` beside it are the only structured overrides, and they are the one thing
that makes a window containing a corporate action researchable: kanso applies a split at
its ex-date — cancelling resting orders, rescaling every open position, resyncing the
portfolio behind it — instead of reading the restated price as a return.

```yaml
SOXS:
  nautilus_id: SOXS.ARCX
  asset_class: EQUITY
  corporate_actions: adjust_all
  override:
    info:
      timezone: America/New_York                # where the listing's sessions are dated
      splits:
        - {ex_date: 2026-07-15, ratio: 0.1}     # a one-for-ten reverse split
        - {ex_date: 2021-03-02, ratio: 4.0}     # a four-for-one split
```

`ratio` is shares held **after** per share held **before**, the same convention the
`corporate_action` data type uses: `0.1` for one-for-ten reverse, `4.0` for four-for-one.
An entry holds `ex_date` and `ratio` and nothing else — a ratio of `1.0`, a repeated
ex-date and any other key are refused by name (exit 3). In particular a schedule carries no
**cash**: money moves in exactly one place in kanso, the runner's extraction, and a cash
event has an announcement date, so it belongs in the data as a `corporate_action` point.

`ex_date` is the first session that trades at the new price, and `info.timezone` says where
that session is dated: the IANA zone the instrument trades in, `America/New_York` for a US
listing. The split holds from the first instant after the midnight that opens the ex-date
there. That one instant falls between the old share count's last point and the new count's
first for every grain at once: after the 20:00 close of a session's minute bars, and after
the daily bar kanso stamps at the following midnight, because a bar is stamped at its close
and that bar is the session before's. Without `info.timezone` the ex-date is a UTC day, as
it was before the key existed, and that is wrong for any listing whose session runs past
UTC midnight — in winter 19:00 New York is already the next UTC day, so the split lands
inside a post-market and rescales a position that session bought at a price the split
never touched. A zone the host's zone database does not know is refused by name (exit 3).
Adding the key changes the definition, so it is a correction like any schedule change: say
which date each split first traded at its new price, then `--refresh` and re-snapshot.

Two consequences worth knowing. A schedule is part of the definition, so it is part of
`definition_checksum` and therefore of the snapshot a run is pinned to: adding one to an
instrument already resolved as of that date is a *correction*, which the plain command
refuses (exit 2) and `--refresh` performs, and re-snapshotting afterwards is what a later
run reproduces. And the shares a reverse split leaves short of a whole lot are paid out in
cash at the close before the ex-date, as an issuer pays them — 1,005 shares through a
one-for-ten split keep 100 and are paid five old shares' worth — so a position under one new
lot is paid out whole and closes at the split rather than stopping the run. The close is the
midpoint the venue's book still quotes; a book whose last quote showed one side at size zero
pays at the side it shows, and one that quotes neither at the position's own last fill.

The schedule goes here rather than in the data because a split is the one corporate action
with no honest publication instant. A dividend carries the day it was declared; a split
carries only the day it takes effect, so kanso cannot say when it became knowable, a
corporate-actions dataset that has only effective dates declares `publication: unknown` and
no snapshot will rely on it. A definition is a *dated assertion you make*, which is a different kind of
claim, and the store already keeps one per date.

The runner reads a period in the shares held at its end. The catalog keeps each price as it
was published, in the share count of the instant it was printed at, so a period holding an
ex-date holds prices in two counts: the extraction divides every price of the split name
printed before the split by its ratio — the period's low and high, which `maintenance_margin`
values a position at, and its last price, in that period or carried into a later one the name
has not printed in. The count in force at the end is the venue's: it applies a split when a point of its own
venue printed past the split's instant reaches it, whichever name printed it — on a stage or
in a book, a stage-mate's or another member's — at the instant that point was published, which
is when the runner books the new count, and an eve's daily bar published after the midnight
it is stamped at is still the old count's; a point a halt left unreleased was never handed to
the venue and applies none, though the halted stage still marks the version over it. Measured on
SOXS's one-for-five of 2011-02-24: a week whose low was a pre-split print of 10.19, holding
638 shares bought after the split at 53.51, valued them at 10.19 and read a ratio of -55.39%;
in one count the low is 50.95 and the ratio 68.92%. `corporate_actions` plays no part in it,
and in nothing else at run time.

The schedule is applied by the simulated venue rather than by a strategy, and no researched
`strategy.py` can read it: it names every split of the instrument's life, including ones
after the window a card is judged on, so `.cache` — the one route to an instrument — is
denied by `strategy_integrity`, along with everything the engine computes against a
position's opening basis (see `docs/concepts.md`). The strategy base holds none of it either:
the venue announces each split on the bus as it applies it, which is how the harness restates
a price printed before the split and books a payment in lieu, so all a sleeve ever holds is
a split that has already happened.

## `catalog/`

The market data, and the only directory in the workspace measured in gigabytes.

```
catalog/data/          the engine's own ParquetDataCatalog tree, including instrument definitions
catalog/manifests/<dataset_id>.yaml
catalog/snapshots/<snapshot_id>.yaml
catalog/.cache/        an adapter's scratch space
```

A **dataset** is one instrument, one data type, one resolution and one adjustment basis served
over one span of dates, and its id is derived from exactly those dimensions rather than
invented — `DEMO.SIM-bar-1m-raw-20250901`. The id carries the span's end but not its start, so
re-loading the same series to the same end reuses the id and is a replacement, while a `sync`
that extends the end and a `backfill` that reaches further back both mint fresh ids and record
the dataset they follow in `supersedes`. The manifest records the span that was **served**,
never the span that was asked for, because a source may answer a five-year request with two
years, HTTP 200 and no warning.

**A ticker that is a YAML boolean is quoted.** A spec is YAML, and PyYAML reads a bare `ON`,
`OFF`, `YES`, `NO`, `TRUE` or `FALSE` — in lower, title or upper case — as a boolean, so
`instruments: [DEMO, ON]` names `true` where ON Semiconductor was meant. Write
`instruments: [DEMO, "ON"]`. Left bare, the spec is refused (exit 3), naming the field and the
ticker's place in it:

```
$ kanso data backfill --loader synthetic --spec on.yaml
error: instruments.1: true is a YAML boolean, not a string; YAML reads a bare ON, OFF, YES, NO, TRUE or FALSE as one
remedy: quote the value in the YAML, e.g. "ON" rather than ON
```

`Y` and `N` are read as strings and need no quotes. Every YAML file kanso reads refuses a
boolean the same way wherever a string belongs — a symbol under `sources` in
`instruments.yaml`, a Massive spec's `tickers` override. A free-form map — a strategy's
`config`, a gate's `params` — takes a boolean as a value like any other, so quote a word there
that you mean as text.

The synthetic loader, as `demo.yaml` drives it, generates the weekday sessions of a US equity
venue, 09:30 to 16:00 in `America/New_York`; a spec that sets `calendar: continuous`
generates every calendar day from `start` to `end` instead, in UTC, 00:00 to 24:00 — what a
round-the-clock venue looks like to the runner. Bars are stamped at their close on every
calendar, so at a resolution that divides the day the last bar of a continuous day closes
at 00:00Z of the next, and a daily bar
lands in the day after the one it summarises (`docs/concepts.md`, the card's return
periods). A continuous calendar fixes its zone and its session, so a spec that also states
`timezone`, `session_start` or `session_end` is refused (exit 3) naming the field:

```
$ kanso data load --loader synthetic --spec round_the_clock.yaml
error: timezone: 'America/New_York' conflicts with calendar 'continuous', whose every session is a UTC calendar day, 00:00 to 24:00; drop the field
```

A spec that sets `calendar: us_equity` generates the US equity market's own sessions instead:
the weekdays `kanso.data.closures` holds open, 09:30 to 16:00 in `America/New_York` and to
13:00 on its early closes, so a holiday holds no point and an early close's last bar closes
at 13:00 (`docs/concepts.md`, Snapshot). It fixes its zone and session as a continuous
calendar does, refusing (exit 3) a spec that states them otherwise, naming the field, and it
refuses a `start` or an `end` outside 2003-09-10 to 2027-09-06, the span the calendar holds
its closures and early closes for, and a resolution that does not divide both its sessions,
6h30 and an early close's 3h30 — one that divides 30 minutes does — under which a session's
last bar would close short of its close.

`calendar: weekdays` is the default and is recorded in no manifest, so a dataset generated
before the field existed carries the request parameters it always did and its snapshot id
is unchanged; a continuous or US equity dataset records its calendar with the zone and
session it fixed. The loader emits bars, quotes and trades on every calendar, and on a
continuous one a
perpetual's `funding` too: a settlement at 00:00, 08:00 and 16:00 UTC — each session's last
at 00:00Z of the next day, as its last daily bar — with a rate drawn from the instrument's
own seed, a whole number of hundredths of a basis point from -1 up to +2, so a card holding
a perpetual pays and is paid funding with no vendor in the loop. Adding `funding` to `types`
changes no other series of the spec, and a spec on any other calendar that asks for it is
refused (exit 3), naming the calendar:

```
$ kanso data load --loader synthetic --spec weekday_funding.yaml
error: types: funding is settled round the clock and needs calendar 'continuous'; calendar 'weekdays' has no settlements to generate
```

A spec may plant a lead. `leader_seed` and `leader_index` name the shocks another spec draws
for one of its instruments, and every instrument of this spec takes `coupling` of the leader's
shock `lag_steps` bars late and the rest of its own, so its returns repeat the leader's that
many bars later — `demo_lag.yaml` is the demo's (`LAGD` follows `DEMO` by a minute at 0.6). A
shock is drawn a batch of the whole span at a time, so a follower redraws its leader's own
shocks only over its leader spec's span, step for step: state the follower with the leader's
`start`, `end`, `resolution` and model. A leader and a coupling above zero are stated together
or not at all (exit 3), and a spec stating neither records neither, so every dataset generated
before a leader could be stated keeps its request parameters and its snapshot id.

Nothing else is generated.

**Coverage counts only the days a market opened.** A backfill is chunked, and a chunk edge
that falls on a weekend leaves the spans the chunks served a weekend apart. The store's
definition of the instrument names its market, and on that market's calendar
(`docs/concepts.md`, Snapshot) the weekend is closed, so the series is one. In a fresh
`kanso init --demo` workspace, after `kanso data instruments resolve`:

```
$ kanso data backfill --loader synthetic --spec demo.yaml --to 2024-04-30
loader     synthetic · demo.yaml
2024-01-02..2024-01-31 DEMO.SIM bar → written · 8580 rows
2024-02-01..2024-03-01 DEMO.SIM bar → written · 8580 rows
2024-03-02..2024-03-31 DEMO.SIM bar → written · 7800 rows
2024-04-01..2024-04-30 DEMO.SIM bar → written · 8580 rows
total      4 chunk(s) · 33540 rows written
$ kanso data show
DEMO.SIM bar 1m · 2024-01-02..2024-04-30 · 33540 rows
           DEMO.SIM-bar-1m-raw-20240131 · synthetic · 8580 rows
           DEMO.SIM-bar-1m-raw-20240301 · synthetic · 8580 rows
           DEMO.SIM-bar-1m-raw-20240329 · synthetic · 7800 rows
           DEMO.SIM-bar-1m-raw-20240430 · synthetic · 8580 rows
total      4 dataset(s) · 33540 rows
$ kanso data backfill --loader synthetic --spec demo.yaml --to 2024-04-30
loader     synthetic · demo.yaml
           DEMO.SIM bar: nothing missing before 2024-04-30
total      0 chunk(s) · 0 rows written
```

Each dataset still records what it served — its id ends on the day it served to, so the
second stops at Friday the 1st of March and the third, asked from Saturday the 2nd to Sunday
the 31st, served the 4th to Friday the 29th — and the weekends between them are no gap, so
`research begin` pins a snapshot across them and a second backfill plans nothing. A day the
market opened that nothing serves is a gap however it arose. A chunk the source answers
empty on such days is recorded in `state.db` and shown inside its gap as `answered empty`:
the source holds nothing there, which is why the gap persists, and `data backfill` does not
ask for it twice. It is never coverage, because a source that lost a trading day and a
market that shut read the same in its answer. An instrument the store does not define, and
a market with no calendar on file, are read with every day open, so their weekends are gaps
like any other.

A **snapshot** freezes what is held: the dataset checksums plus the checksum of the resolved
instruments. Every run is pinned to one, and to the instruments as much as to the data:
`research begin` hands out only a snapshot whose instrument checksum is the store's own, and
refuses by name when the definitions have moved since the newest covering one was taken.
The store is resolved before it is frozen — a snapshot over instrument data is refused while
the store holds no definition, because a run reads its definitions from the store and a
snapshot pinning none is a promise no run can keep.

**A dataset a snapshot names is never rewritten unasked.** Only a load naming it in
`--supersedes` takes its place, and over the same span that load keeps its id, so it rewrites
the pinned dataset under that id.

```
$ kanso data load --loader synthetic --spec demo.yaml
error: DEMO.SIM-bar-1m-raw-20250901 is named by a snapshot and cannot be rewritten
remedy: load it again with --supersedes DEMO.SIM-bar-1m-raw-20250901 to put this dataset in its place; every snapshot naming the old one then stops supporting a certification, only when the successor's id differs: over the old one's span it keeps that id
```

(exit 2 — and `--replace` gives the identical refusal, which is the point: the flag lifts the
overlap check, not the pin). A run, a card, a certificate and a deployed version all reference
a snapshot; rewriting the bytes underneath one would make every result that cites it
unreproducible while leaving the citation looking fine. The successor path — a new dataset
recording `supersedes` — is what `kanso data sync` walks, so extending a series never mutates
one. A pinned mistake is corrected the same way, in the open: `--supersedes D` lets the load
take the place of the one pinned dataset `D` it names — its files and its manifest go, as a
replace's do, and the new dataset records `supersedes: D` — and every snapshot naming `D`
stops supporting a certification, because the workspace no longer describes what it pinned
(`cert run` says so by name), only when the successor's id differs: neither the choice of a
covering snapshot nor `cert run`'s check of what it supports compares the snapshot's checksums
with the manifests it names — only research's reuse of a stored run does (`docs/cli.md`,
`kanso research card`).
Reloading `demo.yaml` over the same span, as above, writes the same id, so a snapshot taken
before it still covers the series and still supports a certification, and a run is pinned to it
until `kanso data snapshot` takes a newer one. Any other pinned dataset the load would overlap is still
refused: the flag names one dataset, never a span.

An overlapping write into data **no snapshot pins** is a different question and gets a
different answer:

```
error: 2024-01-02..2025-09-01 overlaps the held dataset(s) DEMO.SIM-bar-1m-raw-20250901
remedy: pass --replace to delete and rewrite the overlapped span
```

(exit 2). Here the data is yours to replace; you just have to say so.

**The manifests are the record of what the catalog holds**, and `kanso data show` reads them
— with the empty answers `state.db` recorded — rather than the parquet files. Delete a
parquet by hand and `data show` keeps reporting the dataset, its span and its row count;
`kanso doctor` has no catalog check at all. The loss surfaces only when a run needs the
rows, as a baseline or card that did not run (exit 2):

```
error: the baseline card of demo_mr did not run: exception: …
kanso.errors.PreconditionError: data: the catalog holds nothing for demo_mr over 2024-01-02..2024-12-31
remedy: run `kanso data load` for the window, then take a snapshot
```

The card runs in a process of its own, and the remedy is the one the failure inside it
raised rather than one remedy for every way a baseline can fail — a baseline that fails
because the strategy raised still says to fix `strategy.py`, and to begin again with
`--from-workspace` when the strategy that raised was the best card's, since `research begin`
would otherwise take that blob again. A `.parquet` file placed by hand in a series'
directory, under a name with an underscore that is not the engine's `<first ts_init>_<last
ts_init>.parquet`, stops that series being read, written or replaced: nautilus_trader 1.231.0
raises a `ValueError` parsing the name, and kanso does not check the names before it asks the
engine. Keep files of your own outside `catalog/`. The catalog is a directory you back up, not
one you prune.

## `runs/`

The lane directories, and the only place research edits anything.

```
runs/<lane>/<hyp>/         hypothesis.yaml, program.md, strategy.py — and nothing else
runs/<lane>/<hyp>/.card/   a card's report and output, only while the card runs
runs/daemon.pid            the supervisor's pid, and its lock
runs/daemon.drains         the same pid, written by a supervisor that answers `research stop --drain`
runs/<child>.<pid>.lock    held by a lane or the monitor, named for it and its pid, while it lives
runs/<child>.<pid>.work    held by it and by every card it starts, until the last of them exits
runs/daemon.log            whatever the daemon and its children write to a stream
runs/state-<instant>.db    a copy of state.db `kanso state prune` made before it deleted anything
```

`.card/` is where a card's child writes back what it measured and whatever it printed; the
lane removes the directory once it has read them. The window never goes there: the lane
streams it to the child on its standard input, a chunk at a time, while the card runs
(`docs/concepts.md`, Card). A lane killed in the middle of a card leaves those two small
files behind, and the run's next card empties the directory before it starts. Under a
running daemon that next card comes at once: the supervisor starts a dead lane again under
its name, and the lane in its place resumes the run. A lane killed in its baseline has no
run yet; the supervisor puts the hypothesis back in the queue and removes the directory. The
scope check a card passes ignores `.card/`, as it ignores every dot-file.

A lane writes no log of its own, and no file under `runs/` records what a run did. The
record of a run is in `state.db` — the run row, every card with its metric and verdict, and
the `events` table every state change appends to — and it is read back with
`kanso research show` (a card's source, or the diff between two), `kanso research status`,
`hypotheses/<id>/results.tsv` and `kanso status`. `daemon.log` is one plain stream that the
supervisor and every lane it spawns share, for whatever they print; it is not structured and
not per lane.

`kanso research begin` prints the lane directory, copies the three scoped files into it and
pins them. Exactly those three files are there, and `.card/` beside them while a card runs;
a card runs in a subprocess with its cwd set to that directory, and lanes never share files.
**One active run per hypothesis:**

```
error: demo_mr already has an active run (d7220ee4…)
remedy: end it with `kanso research end demo_mr`
```

(exit 2).

`kanso research end` removes the lane directory and nothing else — the cards, the blobs and
the best all stay in state, and `results.tsv` still renders. A lane working the run when it
ends lets it go: the card in flight is killed within a second and recorded nowhere, and the
lane takes the next hypothesis without recording a failure. `kanso research stop` removes
neither: it signals the daemon, waits for it to go and leaves every active run and every lane
directory exactly where they are, so the next `start` resumes them. Stopping is meant to be
cheap. `kanso research stop --drain` removes neither as well, and kills nothing: each lane's
card in flight runs to its end and is recorded before the lane stops.

The pid file is also the lock:

```
error: a daemon is already running in this workspace (pid 72797)
remedy: run `kanso research stop` first
```

(exit 2). A pid file naming a process that is gone reads as "not running" and the next
`start` overwrites it. `daemon.log` survives a stop; `daemon.pid` does not.

Each lane and the monitor holds `runs/<child>.<pid>.lock` (`l1.58102.lock`,
`monitor.58105.lock`) under the same kind of lock for as long as it lives, and removes it when
it exits. That is how a child still running after its supervisor is gone is seen: `research
status` and `status` name it beside the stopped daemon, `research stop` ends it, and
`research start` refuses until it has:

```
error: still running from a daemon that is gone: lane l1 (pid 58102)
remedy: run `kanso research stop`, which ends it, then start again
```

(exit 2). `kanso state prune` refuses the same way, since such a lane still writes the store,
and so does `python -m kanso.research serve`, which a service unit runs, exiting 1 with the
same message.

Each also holds `runs/<child>.<pid>.work`, and every card, certification or demotion it starts
inherits that lock and holds it until it exits. A card leads a session of its own, so a lane
killed outright leaves its card to see the lane gone and end itself, which takes it up to half
a second once it is running and longer while it is still starting; the `.work` lock is how
that is seen rather than guessed. `research status` names a lane that is gone by what it
started for as long as that still runs, and `research stop` waits on it — returning the
moment it is let go, or, ten seconds after the last lane went, naming what still holds it. A
lane `research stop` kills itself, or with its supervisor's group, it waits for until the
kernel has let go of that lane's `.lock`, since a lane read as alive has its card's `.work`
read as its own, and a stop that read it then would return with the card still running.
Here a lane was killed outright while a child it had started through the card path — one
that never looks for its lane, so it outlasts the wait — slept on:

```
$ kanso research status
daemon     stopped · still running: what lane l1 (pid 90209) started
lanes      l1, l2, l3
restarts   none
runs       0 active
queue      0 waiting
$ kanso research stop
daemon     stopped
ending     what lane l1 (pid 90209) started · still running; it ends itself, and `kanso research status` names it until it has
runs       left open, with their lane directories
```

(exit 0 both, the stop after 11.45 s). With a child that exited eight seconds after it
started, the same `stop` returned once it had, after 5.29 s, with no `ending` line.

A certification or a demotion writes the store itself until it sees its parent gone, so
`kanso state prune` refuses while one holds the `.work` of a lane or monitor that is gone.
Here the monitor was killed outright inside a demotion that slept on:

```
$ kanso state prune
error: still running from a daemon that is gone: what monitor (pid 74578) started
remedy: run `kanso research stop`, which waits for it to end, then run this again
```

(exit 2). `research stop` then named it under `ending` after 11.39 s, and once it had exited
the same prune ran.

A child killed outright leaves its files with nobody holding them, which name nothing; the
supervisor that buries the child removes them — its `.work` once nothing the child started
holds it — and the next supervisor removes any left.

The whole directory is gitignored, and deleting it while nothing is running costs you only
the log.

## `certificates/`

```
certificates/<hyp>/plan.yaml
certificates/<hyp>/<sha7>-h<pin7>-<n_trials>-p<plan>-e<engine>.yaml
certificates/<hyp>/<sha7>.py
```

The plan is what would count as proof for this hypothesis — the cert, paper and live gates
with their parameters and a rationale each — pinned once, re-minted only by `cert plan
--replan`. A certificate is the verdict, its evidence and its pins, the `power` it states and
the `net_per_trade` of its window: `net_per_trade_bp`, `net_se_session`, `net_t`,
`sessions_with_trades` and `trades`, struck from the certification run, or `null` for a
window that closed no trade (`docs/concepts.md`, *Certification*); under a
`period_target`, the `period_stops` that same run recorded (`docs/concepts.md`, Card); and
`holdout` — `window_start`, `window_end`, `look` and `lineage` — which look of the
hypothesis's lineage at its certification window it was — the window the file the run that
carded its subject pinned declares — counted when it was written and judging nothing
(`docs/concepts.md`, *Hold-out looks*), or `null` on a certificate written before kanso
counted looks and on one struck on a snapshot that cannot support a claim, which read no
window. The count is struck from `state.db` each time, so a certificate
file moved or deleted does not move it. A certificate whose
`net_per_trade` holds a NaN or an infinity, or a value over its error past the largest
float, is refused. The `.py` beside it is the certified source, byte for byte, so a
certified subject travels with the files even where `state.db` does not:

```
$ shasum -a 256 certificates/demo_mr/f729a53.py
f729a538831e3ea8f80c46b68c5993ed4662c168bd9c56541cdf570619b6f6e9
```

**A certificate is immutable**, and the filename says what it is a certificate *of*: these
bytes, under the hypothesis file as the card's run pinned it (`h<pin7>`, the first seven of
that file's sha), under that plan version, on that engine — with the trial count that stood
when it was minted.

```
$ kanso cert run demo_mr
error: demo_mr already certified f729a53 under plan version 1 and nautilus_trader 1.231.0 on
       2026-09-06T00:48:13…; a certificate is immutable
remedy: research a better strategy, replan, or upgrade the engine
```

(exit 2). Change the bytes, the pinned file, the plan version or the engine and it is a
different certificate under a different name, so re-certifying an unchanged commit after an
engine upgrade is a plain `cert run` and produces a second file rather than overwriting the
first, and so is certifying the same seed again after `hyp add` re-pinned its file. A
certificate written before pins were recorded carries no `h<pin7>` in its name and no
`hypothesis_sha` in its document, and refuses a repeat under any pin. kanso's own version is
not one of the four: after an upgrade that changes what the simulated venue fills, the same
bytes under the same pinned file, plan version and engine are refused as a repeat, although
another venue measured the certificate that stands.

Editing a certificate file changes nothing kanso will ever act on: the certificate of record
is in `state.db` and the YAML is a rendering of it. Change `verdict: pass` to
`verdict: fail` in the file and `kanso cert show` still prints `pass`. This is not a
tamper-check — it is that the file was never the authority.

## `strategies/`

```
strategies/<id>/strategy.yaml          the versions, their pins, their expectation, their state
strategies/<id>/impl/<version>/        the manifest and a verbatim copy of every certified source
```

`strategy.yaml` gains a version each time a construct attaches and each time the sleeve
itself is certified with different bytes; earlier versions are never rewritten, only their
`state` moves — and their `expectation`, which `deploy` measures again when a stage funds the
version with a share other than the `capital` it was struck at, and appends an `expected`
event saying so.

`kanso strat compose` writes both, and a passing certificate composes on its own, so these
are usually not commands you type. `impl/<version>/` is the **one directory a backtest, a
replay and a live node all load from**, so the exchange a version was judged against and the
one it is deployed onto cannot drift apart. Each source file is named after the module it
defines, and that module name carries a digest of the file's own bytes — which is why the
sha of that file, the `strategy_sha` in `manifest.yaml`, the sha of the certificate's
`<sha7>.py` and the `<sha7>` in the certificate's own name are all one number.

That number is checked every time the directory is used, so **what a stage runs is what was
certified or nothing at all.** Both ways out of `impl/` — loading a version into a node and
reading its sources for a replay — hash every file first and refuse the version by name when
a digest is not the one its manifest records. Edit a file under `impl/` and the next
`kanso portfolio deploy` or `kanso replay run --strategy` exits 3 having run nothing:

```
$ kanso portfolio deploy --stage paper
error: …/strategies/demo_mr/impl/1/kanso_impl_sleeve_demo_mr_f729a538831e.py hashes to
       8d18d26 and demo_mr@1 was certified with f729a53, so this file is not the sleeve
       that was certified
remedy: restore the file from …/certificates/demo_mr/f729a53.py, which holds the certified
        bytes; to run code of your own, research and certify it
```

(exit 3, and the same from `kanso replay run --strategy demo_mr`). The remedy is exact: the
certificate keeps the same bytes beside it under the sha they hash to, so copying that file
back over this one restores the version and the next deployment runs. A deleted or truncated
source is refused the same way, which matters because a module imported once in a process
would otherwise keep running out of the interpreter's cache. Treat the directory as
generated: change `strategy.py`, research it, certify it, and let composition write the next
version.

`__pycache__` appears inside it the first time a version is imported. It is the interpreter's,
not the version's, and the template gitignores it.

## `portfolio.yaml`

The one file you and kanso both write, so it is worth being precise about which half is
which.

**Yours:** the two stages' `exec`, `data`, `speed`, `capital` and `kill_switch`, the `limits`
block, and the optional `venues` overrides. **kanso's:** `stages.<name>.strategies`, appended
on certification and rewritten by `deploy`, `promote`, `demote` and `strat retire`. kanso
rewrites the whole file when it writes it, so **your comments do not survive** the first
deployment. Keep your notes elsewhere.

`speed` is validated against the execution client's clock — a `clock: wall` client needs
`1` — recorded on the stage's session and printed by `portfolio show`, and in this version
it paces nothing: a stage node is a bounded catch-up over the catalog and replays it
unpaced whatever the value says, so the demo's three months of minute bars pass in seconds
at `speed: 1`. Only `kanso replay run --speed` paces a replay. A stage node in this version
never outlives the command that starts it, so the value has nothing to pace.

Everything the file can say about a stage's execution reduces to one id, and everything that
matters about that id is the pair of declarations behind it: `capital` is `simulated`,
`broker_paper` or `real`, and `clock` is `replay` or `wall`. `kanso portfolio clients` prints
them with what `deploy` would refuse each stage for, and reaches nothing to say so.

**Editing this file by hand can never move real money.** Four independent refusals stand
between it and a broker, and every one of them can be provoked in a demo workspace with no
credential set:

*A real-capital client is refused off the live stage.*

```
$ kanso portfolio deploy --stage paper
error: stages.paper.exec: 'alpaca' trades real capital and may be configured only on the live stage
remedy: move it to stages.live
```

(exit 4 — a missing act, not a broken precondition, which is why it has its own code;
`portfolio clients` reports the same sentence without deploying.)

*`promote` is the only command that can put a version on real capital, and it requires a
person.*

```
$ kanso promote demo_mr@1 --live
error: promote: moving demo_mr onto the live stage is a named operator act
remedy: kanso promote demo_mr --live --as NAME
```

(exit 4, having changed nothing). `--as NAME` is the whole of the approval: no environment
fallback, no default. The approval is recorded in `state.db` against that exact version
before anything moves, and `deploy --stage live` checks, per version, that one is on record
before it funds a real-capital client.

*What deploys is read from `state.db`, not from this file.* Add a strategy to
`stages.live.strategies` by hand and deploy the stage: it admits nothing.

```
$ kanso portfolio deploy --stage live
deployed   live · 0 version(s) · 0
```

The live stage admits only what `promote` moved there. `kanso portfolio show` reads the same
record, so it marks the entry rather than printing it as a deployed version: it is counted in
neither the stage's `allocated` nor its P&L, the stage is not `up` for it, and `--json` gives
it `"recorded": false`.

`deploy` reads that record too, so the two never disagree. A version the record does not know
— one `strategies/<id>/strategy.yaml` marks deployed while `state.db` never travelled, which
is the state of a fresh clone — is admitted by neither: `deploy` runs no node for it (so the
monitor finds no window to judge) and `portfolio show` reports the stage down, rather than one
command trusting the file while the other trusts the record.

```
$ kanso portfolio show                    # the paper stage and the limits line are elided
live       down · exec sandbox (simulated) · data replay · speed 1 · capital 100,000
           clock never run · catalog to nothing · allocated 0 · pnl +0.00
           demo_mr@1               40,000  not deployed · in portfolio.yaml only
```

*And a stage whose kill switch is on stays halted.*

```
error: stages.live.kill_switch is on, so the stage is halted and nothing deploys to it
remedy: clear stages.live.kill_switch in portfolio.yaml, then deploy again
```

(exit 2). The switch is yours; a deployment that cleared it by starting a node would make it
advisory. `kanso demote` still works with the switch on and leaves the halted stage alone.

In this version a `clock: wall` execution client is refused outright (exit 2) — a stage node
here is a bounded replay of the catalog into kanso's own simulated venue, and running a
broker's client through it would record a simulated fill as the broker's. Every packaged
broker's client declares `clock: wall`, so of the clients that ship the demo's `sandbox` is the
only one a stage can run, and `deploy` checks the stage's kill switch and, for a real-capital
client, its stage and each version's recorded approval before it reaches this one.

## `sessions/`

One directory per run of a node: `session.yaml` and the order intents that came back
(`intents.jsonl`). Replay writes one, a parity comparison writes two — one per code path —
and a deployment that actually runs a node writes one. They are the evidence behind a
parity comparison and behind a stage's realised window. The sessions a warmed target was
fed before its range are not among the points released, and `clock_ns` is never inside
them: a session claims what it was asked for, and a stage resumes into its window rather
than into its prefix.

**The points a session released are recorded, not kept.** `released` counts them and
`stream_sha256` is the sha256 of their stream: one JSON object per point — `instrument`,
`ts_event`, `ts_init`, `type`, keys sorted — and a newline. That stream is the window's
catalog points in feed order, cut where the feed stopped: an input both code paths were
handed, every point of which the catalog already holds. Written out it was most of every
session and nothing read it — measured on 2026-10-02 at 0.5 to 0.8 GB a parity pair for a
month of five-second bars on a dozen names and 1.5 GB a pair on a level-two book, the node's
copy and the engine's byte for byte the same. The digest keeps what those copies proved:
`kanso replay parity` compares the two paths' counts and digests before their orders, and two paths released different points fail whatever they submitted.
To see the points themselves, replay the session over its range again; on the same catalog
it releases the same stream, and the digest says whether it did. A book's changes of one
instrument at one instant are released as one point, so they are one line of that stream.

A replay takes the digest as it runs. It streams its range in a card's chunks
(`kanso replay run`), and each path folds what a chunk released into the digest as the
chunk is released, so a replay holds neither its stream nor its window whole, and the
digest of a range streamed a chunk at a time is the digest of the same range run whole.
Nothing is written until the replay has finished: one refused, failed or killed part-way
leaves nothing in `sessions/`.

**The intents are kept whole.** They are what parity compares — field by field, with an
instant tolerance a digest cannot honour — and what a reader opens to find where two paths
parted. They are what a session costs: 15 KB to 13 MB a session on the same two workspaces,
by how often the strategy trades.

**Under a stated rate a replay session counts its commands too.** When the venue model it
runs under states `costs.orders_per_minute`, `commands` in `session.yaml` is what the strategy
sent on that path — `submits`, `modifies`, `cancels`, and `peak_60s` and `p99_60s`, the
busiest 60 s of the data clock — and the `refused_submits` and `refused_modifies` the rate
dropped unsent, counted as a card counts them. `kanso replay parity` carries each path's as
`node_commands` and `engine_commands` and judges them after the intents: both paths count a
command where the strategy decides to send it, at the instants both reach alike — which is
what lets one bucket hold one strategy to one rate on both — and under a rate what one path
spent decides what it may send next, so two that counted or dropped differently diverge at
`commands`, the counts, the dropped among them, at any tolerance and the busiest 60 s at
zero. Where no layer states the rate, the broker's declaration included, a session records
none, as one an earlier kanso wrote has none, and parity judges the two paths on their
streams and their intents alone, as it did before kanso counted: a sleeve whose two paths
already fill apart, and so cancel apart, keeps the verdict it had. Where neither session
recorded any, `--json` carries neither field; and a session that
recorded none is printed by `kanso replay run --json` and `kanso replay show --json` with no
`commands` field, as it was before.

**Under a `period_target` a replay session records what the target did.** `period_stops` in
`session.yaml` is that path's record (`docs/concepts.md`, Card): `openings`, the New York weeks
it traded in, each it was handed a point in; `stops`, each week it stopped, with the hit and every fill of an order sent while
stopped; and `last`, the week open at its last point. `kanso replay parity` compares the two
paths' records after their commands, element by element and exactly at any tolerance, since a
stop is the harness's decision at a point both paths are handed, and names the first element
they part at; its payload carries how many weeks each
path traded in and stopped. A session of a hypothesis with no target, and one an earlier kanso
wrote, holds no such field and is compared on the rest alone.

A `session.yaml` with no `stream_sha256` was written by an earlier kanso, which kept the
stream beside it as `stream.jsonl`. Nothing reads that file, and its sha256 is the digest a
session of the same points records now — on the demo, the 40,950-line stream kanso 0.13.0
wrote for the certification window's engine replay hashes under `shasum -a 256` to the
`stream_sha256` both paths record for it — so deleting it loses nothing kanso uses. From the
workspace root:

```bash
rm sessions/*/stream.jsonl
```

A `.spool-<random>.jsonl` directly under `sessions/` was left by a development build after
0.13.0 that wrote the stream there while a replay ran and moved it into the session at the
end; one killed part-way left it behind. Nothing reads one either:

```bash
rm sessions/.spool-*.jsonl
```

**What an earlier certificate's citation rests on.** A certificate struck under a plan that
named `parity_replay`, before that gate left the toolbox, carries its evidence, which names the
two sessions (`node`, `engine`) and carries what was compared: each path's count and digest
(`node_released`, `node_stream`, …), each path's intent count, the widest instant apart and
the first divergence. `kanso cert show` prints it. So the citation stays meaningful without
the directories — the verdict and what it was taken over are in the certificate — and what a
cited session adds is its intents, which are what lets the comparison be read again.

Sessions accumulate and nothing prunes them; the directory is gitignored. `kanso replay show`
lists what is on disk, so deleting a session directory removes it from the listing cleanly.
One no certificate names — a replay run by hand, a certification interrupted before it wrote
— is evidence for nothing kanso keeps; one a certificate names takes that certificate's
intents with it. Delete a directory only when nothing is running: a certification writes
the node's session before the engine's, and compares the two once both are on disk.

## `escalations/inbox.md`

Append-only, and kanso means it. One line per escalation — `misaligned`, `cert_failed`,
`promotable`, `demoted`, `deploy_blocked`, `compose_blocked`, `explored` — carrying an id, a timestamp, the kind, its
subject, a summary and the commands that kind offers.

`kanso inbox ack <id>` marks one read, and **the line in the file does not change**: it stays
an unchecked `- [ ]` forever, because the file is never rewritten and read-state lives in
`state.db`. Acking twice is acking once (exit 0 both times). Acknowledging is never an
approval — it writes one timestamp and stands for no decision, so every action the entry
offers is still yours to take.

## `envelope.yaml`

Generated by `kanso env detect`: what the host is (cores, memory, disk, power, engine wheel
compatibility) and the lane plan derived from it. Its first line says `do not edit`, and the
reason is that `env detect` rewrites the file wholesale with no merge — so an edit survives
exactly until the next detection.

It is honest about what it is: a hand-edited `lanes: 9` **is** believed, and
`kanso research status` will show nine lanes. The file is a measurement, not a claim to be
validated, which is why the durable override lives somewhere else: `[env] reserved_cores`,
`reserved_mem_gb`, `cores_per_lane` and `mem_per_lane_gb` in `kanso.toml` are read on every
detection.

`cores_per_lane` is what a lane running one card at a time costs. A lane whose turns run
`[research] cards_per_turn` cards at once runs that many children together, so it is charged
`cores_per_lane + cards_per_turn − 1` cores, which is the `cores/lane` figure `kanso env
detect` prints, and the lanes are counted at that: on a host of 16 cores with one reserved,
seven lanes at one card a turn and three at four (`(16 − 1) // (2 + 4 − 1)`). The plan read
`cards_per_turn` before this only to divide a lane's memory, so it planned as many lanes at
eight cards a turn as at one. Re-run `kanso env detect` after changing either key.

`kanso env detect` plans the whole host for the one workspace it runs in and reads no other
workspace's lanes, so two workspaces on one host each plan the whole host less only its own
reserve — one core and 4 GB, two and 8 GB when a live stage is colocated — and their daemons
together run the sum of both plans. Set aside what the other workspace's lanes use with
`[env] reserved_cores` and `reserved_mem_gb` in each `kanso.toml`; each replaces the default
reserve rather than adding to it, so include that reserve too, and re-detect.

`mem_per_lane_gb` **replaces** the derived memory per lane rather than raising its floor.
The derivation charges every lane 1.5× the largest baseline peak any run in the workspace
ever recorded, which is the right figure only while every hypothesis is as heavy as the
heaviest: a one-second overlay that once peaked at 4.3 GB charges every lane 6.45 GB, and a
16 GB machine then plans a single lane while the daily hypothesis actually researching peaks
at 0.25 GB. Declare what a lane costs now and the plan uses it. A figure at or below zero is
refused with the rest of `kanso.toml` (exit 3, as `cores_per_lane = 0` is), and a positive
figure under 0.5 GB — half a gigabyte is twice the smallest baseline peak measured, so
anything under it is a typo rather than a measurement — is read as 0.5 GB. An
under-declaration therefore buys more lanes than the host can feed, not fewer.

The figure is also what a card of that lane may hold: the loop kills a card child whose
resident memory passes the lane's share, and the declaration is the first way that threshold
can fall under 4 GB. `[research] cards_per_turn` divides that share by the number of cards
one turn runs at once — `mem_per_card_gb` in this file, printed by `kanso env detect` —
and the default of one leaves the share where it was. Eight is the most. No card's share,
one at a time or several, is lower than three times the run's *own* measured baseline
peak, so the heavy hypothesis whose recorded peak you are declaring your way out of keeps
the room its own cards need, and a `cards_per_turn` whose part of the share would fall
under that is refused before the turn is proposed, with the widest turn the share funds
and the `mem_per_lane_gb` the asked width needs as the remedy: on a 2.5 GB share and a
0.4 GB baseline peak, two cards a turn are funded and seven are refused, naming 8.40 GB. On a 16-core, 16 GB host with a 0.25 GB baseline peak recorded,
the derived 4 GB plans three lanes and kills a card above 4 GB; `mem_per_lane_gb = 2` plans
six and kills above 2 GB; `0.5` plans seven and kills above 0.75 GB, which is the floor
rather than the declaration.

A stall's certification is held to the same figure. The lane certifies in a child, and a
child whose resident memory passes what a card of the judged run may hold is killed and the
certification refused, with a remedy naming this key and `kanso cert run`, which certifies
in your own process instead. What each certification cost is on its `stalled` event
(`cert_peak_mem_gb`), so declare at least that if you want the daemon to certify on its own:
a share sized for cards alone is a share no certification of a heavier window fits in.

Because it measures *this* host, the rendered `.gitignore` excludes it: `init` writes it and
`env detect` rewrites it, but it is not committed, so a clone of the repository on another
machine detects its own rather than inheriting one that describes a machine it never ran on.

A missing envelope is a `warn` in `kanso doctor` and leaves `research status` reporting
`lanes none (run kanso env detect)`. A clone therefore detects its own once, with
`kanso env detect` (or `kanso init`), rather than reading a foreign measurement.

## `kanso_ext/`

Optional, and yours. Every package or single-module file **directly under** each
`[extensions] paths` entry (default `kanso_ext`) is imported at startup, and what its
module-level `PROVIDES` table declares — constructs, loaders, adapters, execution clients,
custom data types — is collected. A file at `kanso_ext/house.py` is an extension; a
`kanso_ext/__init__.py` is not, because the directory is a search path and not a package.
A gate or an objective is not on that list and declaring one is refused: the toolbox a plan
is drawn from and judged by is the package's own. `docs/extensions.md` is how to write one.

`kanso ext show` says what is there and whether it is actually in play:

```
$ kanso ext show
paths      kanso_ext
house           loaded · kanso_ext/house.py
                loaders      house_bars          absent · the module's LOADERS table yields no loader under that id
1/1 loaded · 0 registered · 0 shadowed · 1 absent
```

An extension is operator code, so importing one is expected to fail sometimes. A failure is
recorded and never raised: a broken extension degrades the workspace to the ones that load,
and `kanso doctor` says which and why.

```
warn extensions    1/2 loaded
                   broken: ModuleNotFoundError: No module named 'nope_not_a_module'
                   house: ok
                   → fix or remove the extension; a shadowed id resolves to the packaged one
```

## `AGENTS.md`, `CLAUDE.md`, and the skill links

`init` writes both instruction files and **never touches an existing one.** Where `AGENTS.md`
already exists, the kanso instructions go to `AGENTS.kanso.md` and you are told the line to
add:

```
AGENTS.md exists and was left untouched; the kanso instructions are in AGENTS.kanso.md —
add this line to AGENTS.md: @AGENTS.kanso.md
```

Where `CLAUDE.md` exists, the notice names the line `@AGENTS.md`. Your house rules are yours;
kanso asks to be imported, not to be obeyed instead.

`kanso skills sync` links the eleven packaged skills into every `[skills] targets` entry as
symlinks into the installed package, so upgrading kanso upgrades the skills without
re-linking — and moving or reinstalling the package breaks the links until you sync again.
`kanso doctor` counts them.

## What `--demo` adds

`kanso init <dir> --demo` fills in what a plain `init` leaves as a placeholder and adds five
files, and between them they are the reason the demo runs end to end with no credential of any
kind:

| file | plain `init` | `--demo` |
|---|---|---|
| `models.yaml` | a commented skeleton with `<provider>` placeholders | the shipped `mock` protocol listed for every tier, so classification, proposal, alignment and planning cost nothing and reach nothing |
| `instruments.yaml` | `{}` plus the field reference in comments | two `manual: true` entries, `DEMO.SIM` and `LAGD.SIM`, so no reference adapter is needed |
| `mock/responses.yaml` | — | the scripted answers that register reads, one per task class, with every `params` written as the list of `{name, value}` pairs a real model answers with and every `propose` answer carrying `tags` |
| `demo.yaml` | — | a synthetic loader spec: a seeded mean-reverting series spanning the research, certification and forward windows |
| `hypotheses/demo_mr/` | — | a hypothesis that ships already classified, with its `program.md` and the sleeve stub |
| `demo_lag.yaml` | — | a second synthetic spec: `LAGD`, on its own seed and `demo.yaml`'s span, taking 0.6 of `DEMO`'s shock one bar late (`leader_seed`, `leader_index`, `lag_steps`, `coupling`) |
| `screens/demo_lag/screen.yaml` | — | a free screen of `LAGD` against `DEMO` over the first quarter of 2024: a lead-lag and a response, with a declared verdict |

Everything else `init` writes is the same either way. Delete the five added files and replace
the two rendered ones and you have an ordinary empty workspace.

## Moving, copying and backing up a workspace

A workspace is relocatable. Copy or rename the directory and everything keeps working:
`kanso doctor` is green, and a run in the copy resolves the same pinned snapshot and
reproduces the same baseline metric. (`state.db` does record the absolute path each snapshot
was written at, but that column is written and never read — a snapshot is found by its id
under `catalog/snapshots/`.) Two things are worth knowing before you copy one.

**The skill links point at the installed package**, not into the workspace, so a copy taken to
another machine has dangling links until `kanso skills sync` runs there. `envelope.yaml`
measures the host, and the rendered `.gitignore` keeps it out of the repository, so a clone
on another machine has none until `kanso env detect` runs there — a filesystem copy carries
it, but it then describes the machine it came from, which is why re-detecting is the honest
step on a new host.

**`state.db` is the half that does not travel, and a clone is a fresh workspace that
inherits your certified work.** Copy the directory and you have everything. Clone the
repository and you have the data, every certificate, the composed implementations and the
source of every hypothesis — reproduced to the digit — but not the record: no research
history, no `best` pointer, no trial count, no approvals, no version or session index, and no
record of what a source answered empty, so a backfill asks again for a gap its source
already answered; coverage is read off the manifests and the market's calendar, which do
travel. That is
the design rather than an accident: the record is what one machine did, and approvals in
particular must never travel, because real capital always needs a person to say so again on
the machine that will trade. `kanso doctor` names the situation when it meets it — the
`record` check — and what a clone does next is small: `kanso hyp add
hypotheses/<id>/hypothesis.yaml` re-registers a hypothesis from its committed best-so-far, a
certificate on disk stays the certificate of record and a repeat is refused, and
`kanso promote … --as NAME` is asked again by whoever is present.

**Downgrading kanso is unsupported.** Every workspace file's schema refuses a field it does
not know, so a file a later kanso wrote with a field it added fails wherever an earlier kanso
reads it — a strategy file whose expectation records `se`, `periods` and `capital`, as one
composed or deployed from 0.17 on does, fails under 0.16.
