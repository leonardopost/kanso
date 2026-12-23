"""What makes a `hypothesis.yaml` admissible, checked in one pass over one file.

The file's own arithmetic — the duration grammar, the embargo between the research and
certification windows, their ordering and disjointness, the resolution and cost model
being answerable from the data the hypothesis asks for, and `strategy_integrity` among a
classified hypothesis's constraints — belongs to the model and is enforced when the
document is parsed. Everything else needs the workspace, and that is this module:

* the file lives at `hypotheses/<id>/`, so the id in the document and the directory that
  holds it are the same word. Directory names are unique, so this is what makes ids
  unique too, and it is what lets every later command find a hypothesis by its id alone;
* the id is not `portfolio`. The id grammar admits it, but a certified sleeve composes a
  strategy named after its hypothesis and `construct.host` spells the book itself as
  `portfolio`, so a sleeve of that name would make a strategy the host field could no
  longer tell from the book. The word is reserved here, where a hypothesis enters the
  workspace, rather than at the seam where the two meanings collide;
* every data requirement names a type the workspace knows — the three market-data types,
  or one an extension registered;
* a `forecast` block is checked against everything the workspace answers for it
  (`check_forecast`): the catalogues its target and functional are read in, the universe its
  panel reads, the custom types its signals name, and the calendar its windows and horizon
  are timed by. The file's own rules for the block are the schema's (`kanso.schemas.Hypothesis`).
  A forecast places no order, so no venue model, cost, tick cost or funding is asked of it,
  and it states no risk limits to size against;
* every universe id resolves to an instrument as of the research window's first day. A
  manual entry answers on its own, a cached resolution answers when it was made as of
  that date, and anything else needs the configured reference adapter. An id that is
  unknown, ambiguous across venues, delisted before that date or listed after it fails,
  and every failing id is reported together. The question is asked and nothing is
  written — not the catalog's instrument store, not the cache: a validation that left
  something behind would not be one, and the store is written by `kanso data instruments
  resolve` alone;
* the venues those instruments trade on resolve to a complete cost model, and to one
  account currency. A spread taken from quotes needs quotes, and is admitted with a warning
  where it states no width (`fixed_bps`) over an instrument of its venue asked for neither
  quote nor book, since a fill there has no quote to read one from (`cost_warnings`); a fixed
  spread needs its width; a dated spread is the hypothesis's own, and one a broker's
  declaration or a `venues.<MIC>` entry states is refused, naming the venue (the table's own
  rules are the file's, `kanso.schemas.Hypothesis`), and under a warmup the catalog resolves,
  a traded name with no row in force on the New York date of the first instant its sessions
  deliver is refused too (`_check_dated_warmup`), and so is an `overnight` width of a name
  whose market opened its first night session after the research window's last day
  (`_check_dated_nights`), while a name fed below a day through a night session its rows state
  no width for is admitted with a warning (`_unmeasured_nights`); a universe spanning two account
  currencies would have a leg priced at a rate nothing in the workspace records, so it is
  refused — and so, for the same reason, is an instrument that settles in a currency other
  than its venue's account currency;
* a venue model whose `limit_fill` is `print_through` or `print_through_whole` fills a
  resting limit on prints and a taker on quotes, on the top-of-book venue, so the hypothesis
  must require `quote` and `trade`, may not require `book`, and may not ask an instrument for
  `bar` beside `quote`, since a bar walks the engine's bid and ask past the quote in force. A
  hypothesis at tick resolution that asks every name for quotes and prints, and none for bars
  or a book, resolves to `print_through` when no layer states a rule (`default_limit_fill`),
  and every other to `touch`, with a warning naming the names that kept a tape of quotes and
  prints there when no layer states one, and each way off it (`cost_warnings`);
* at tick resolution, a venue model may not leave `latency_ms` at zero, which lands an order
  on the very point it was sent from, and on the top-of-book venue may not state a maker
  schedule under `touch` or `through`, which credit a resting limit with no queue ahead of
  it — the refusal naming the names where they alone kept a venue on `touch`; a print-rule
  model that states no maker schedule is admitted with a warning (`check_tick_costs`,
  `cost_warnings`);
* a universe holding a perpetual requires `funding`. A held perpetual pays or is paid its
  funding at every settlement, so a card not handed the realised rates measures a P&L the
  contract never had. What makes an instrument a perpetual is its resolved definition — the
  same one the settlement check reads — never its id;
* under a `[research] return_period` of whole weeks, a `period_target` week opens on the
  weekday every window does, so the objective's weeks are cut on the target's weekday — the
  same weeks only where no point falls between a window's first UTC midnight and the
  target's opening, which on US equities is an opening on a Sunday no later than 21:00, when
  the night session opens, or, on a feed with no overnight point, on a Monday no later than
  04:00;
* when classification has been written, its construct is in the catalogue, its host is
  present exactly when the construct needs one and names a certified strategy, its
  parameters are ones that construct declares with values inside the sets it declares
  them over, its objective applies to this hypothesis and its parameters are inside the
  toolbox's ranges, every constraint is a card-stage gate whose parameters are inside
  theirs, and every card gate the toolbox declares `required_for` its objective is among
  the card gates — the operator's `required_constraints` or the classifier's `constraints`
  — with every parameter it declares set (a cert gate declared `required_for` it is a
  certification plan's to carry, never a constraint). The construct's own parameters are checked by
  asking the construct, which is the same call the runner makes when it builds the
  harness: a classification this command calls admissible is one the first card of a run
  does not reject. A draft may state its objective alone, which `kanso classify` keeps when
  the construct it chooses admits it, and it is then held to applying in some objective
  mode, inside the toolbox's ranges;
* a gate whose parameters mean nothing apart (`together`, as `edge_per_trade`'s
  `min_bps` and `k_se`) is named with every one of them, in either list, on a draft too.

A validation failure names the field and the reason, and where several are independent
they are reported together rather than one per attempt.

`check_strategy` is the one question asked of the `strategy.py` beside the file, and only
`kanso hyp validate` asks it: whether the strategy binds a name its base class owns, which
`strategy_integrity` refuses at a run's baseline card and at every card that carries it.
It is not part of `validate`, because `add` and `classify` validate the file they pin and
the strategy is the research loop's to change.

NautilusTrader facts this module relies on (nautilus_trader 1.231.0): an `Instrument`
carries its venue on `id.venue`, whose `value` is the venue code a venue model is
resolved for; `Instrument.get_settlement_currency()` answers the currency a trade in it
settles in — a `CryptoPerpetual`'s stated `settlement_currency`, and the quote currency of
every other class kanso builds, none of which is inverse; and `get_cost_currency()` answers
the currency the engine books positions, PnL and margin in — the quote currency of every
linear class, a perpetual's included — which its account manager converts to the account's
base currency, deferring the balance update when it holds no rate between the two. A
perpetual swap is built as `nautilus_trader.model.instruments.CryptoPerpetual`, the one
class kanso builds for `instrument_class: swap`, whether a manual entry or a reference
adapter supplied it.
"""

from __future__ import annotations

import math
import posixpath
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG
from typing import TYPE_CHECKING, Any, Final

from kanso import ext
from kanso.classify.construct import PORTFOLIO
from kanso.classify.construct import catalogue as construct_catalogue
from kanso.criteria import applicable_objectives, check_params, required_card_gates
from kanso.criteria import catalogue as criteria_catalogue
from kanso.criteria.integrity import clashes
from kanso.criteria.library import forecast_objectives, forecast_refusal
from kanso.criteria.objectives import measures_a_hold_over, measures_benchmark
from kanso.data import registry
from kanso.data.closures import CALENDARS, Calendar, calendar_of
from kanso.data.conventions import ANY
from kanso.data.instruments import resolve_universe
from kanso.data.types import BUILTIN_TYPES, data_types
from kanso.errors import ValidationError
from kanso.forecast import targets
from kanso.forecast.targets import Target
from kanso.hyp.scaffold import HYPOTHESES, HYPOTHESIS_FILE, hypothesis_dir, hypothesis_file
from kanso.hyp.scaffold import STRATEGY_FILE as STRATEGY_SOURCE
from kanso.nautilus import adapters
from kanso.nautilus.venue import known_currency
from kanso.schemas import (
    Benchmark,
    Book,
    ConstraintRef,
    ConstructRef,
    Hypothesis,
    ObjectiveRef,
    PeriodTarget,
    PriorTrials,
    StrategyFile,
    VenueDeclaration,
    VenueModel,
    load_yaml,
    parse_yaml,
    resolve_venue_model,
    single_currency,
)
from kanso.schemas.duration import TICK_RESOLUTIONS, is_duration, parse_duration, render_duration
from kanso.schemas.forecast import ForecastSpec
from kanso.schemas.hypothesis import WEEKDAYS
from kanso.schemas.screen import hours_minutes
from kanso.schemas.venue import (
    DEFAULT_ACCOUNT,
    DEFAULT_CURRENCY,
    DEFAULT_LIMIT_FILL,
    TICK_LIMIT_FILL,
    LimitFill,
)
from kanso.venues import venue_overrides

PERCENT: Final = 100.0

SIZELESS: Final = frozenset({"filter", "exit"})
"""Constructs that place no order of their own, so a sizing rule on them sizes nothing."""

OVERLAY: Final = "overlay"
"""The attached construct that places orders of its own, and so carries a budget."""

ASKING_MORE: Final = "that asks for more than bar"
"""The `data_by_instrument` entries a remedy over a host reading bars asks for its kind: a name
asked for bars alone is a bar signal, which carries no quotes or prints to ask it for."""

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

CARD_STAGE: Final = "card"
"""The stage a hypothesis's own constraints run at; the rest are planned at certification."""

QUOTE_TYPE: Final = "quote"

STATE_DB: Final = "state.db"

BOOK: Final = "sleeve_book"
"""The construct a file that runs nothing is classified as: no venue model is resolved for it."""
"""Where the workspace's state store lives, which records what every screen read."""
"""The data requirement a spread read from quotes needs."""

FUNDING: Final = "funding"
"""The data requirement a perpetual in the universe needs: its realised funding rates."""

STRATEGIES: Final = "strategies"
STRATEGY_FILE: Final = "strategy.yaml"

CLASSIFICATION: Final = ("construct", "objective", "constraints")
"""The three fields classification writes; they are written and validated together, but for
an objective a draft states alone."""

MODES: Final = ("absolute", "relative")
"""The objective modes a construct is measured in; a draft has no construct to say which."""


def read_source(path: Path) -> bytes:
    """The file's bytes, which are what a registration is pinned by."""
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ValidationError(f"{path}: cannot be read: {exc}") from None


@dataclass(frozen=True)
class Admitted:
    """An admissible hypothesis, and what it is admitted with that an operator should read."""

    hyp: Hypothesis
    warnings: tuple[str, ...] = ()


def validate(ws: Workspace, path: Path, source: bytes | None = None) -> Hypothesis:
    """The hypothesis at `path`, refused unless everything above holds.

    `source` is the file's bytes when the caller has already read them, so a caller that
    pins those bytes validates exactly what it pins.
    """
    return admit(ws, path, source).hyp


def admit(ws: Workspace, path: Path, source: bytes | None = None) -> Admitted:
    """`validate`, with the warnings an admitted file carries (`cost_warnings`)."""
    raw = read_source(path) if source is None else source
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"{path}: is not UTF-8 text: {exc}") from None
    hyp = parse_yaml(Hypothesis, text, str(path))
    _check_id(hyp)
    _check_location(ws, path, hyp)
    _check_data_requirements(ws, hyp)
    instruments = resolve_universe(ws, hyp.universe, hyp.windows.research.start, record=False)
    # A sleeve book runs nothing, so no venue model is resolved for it: its members' were,
    # when each was registered, and each runs under its own. A forecast places no order, so
    # none is resolved for it either, and nothing it would hold is funded.
    book = hyp.members is not None or (hyp.construct is not None and hyp.construct.id == BOOK)
    check_forecast(ws, hyp, instruments)
    models: dict[str, VenueModel] = {}
    if hyp.forecast is None:
        models = {} if book else venue_models(ws, hyp, instruments)
        _check_funding(hyp, instruments)
    _check_required(ws, hyp)
    _check_sizing(ws, hyp)
    _check_benchmark(hyp)
    _check_period_target(ws, hyp)
    _check_dated_warmup(ws, hyp)
    _check_dated_nights(hyp, instruments)
    _check_book(hyp, models)
    _check_print_through(hyp, models)
    check_tick_costs(ws, hyp, models)
    _check_classification(ws, hyp)
    _check_derived_from(ws, hyp)
    _check_members(ws, hyp)
    _check_prior_trials(ws, hyp)
    _check_screened(ws, hyp)
    return Admitted(hyp, cost_warnings(ws, hyp, instruments, models))


def _check_members(ws: Workspace, hyp: Hypothesis) -> None:
    """A sleeve book holds what it may (`kanso.research.book.check`): registered sleeves, one
    per lineage, every lineage named in `derived_from`, read under the book's own facts."""
    from kanso.research.book import check

    check(ws, hyp)


def _check_dated_warmup(ws: Workspace, hyp: Hypothesis) -> None:
    """A dated table holds a row in force, for every name the hypothesis trades, on the New
    York date of the first instant its warmup delivers, where the catalog resolves the
    sessions (`kanso.nautilus.backtest.warmup_prefix`, at the hypothesis's own grain).

    The file alone holds the rows as far back as a warmup of N sessions reaches at the latest,
    N days before the window (`kanso.schemas.Hypothesis`); the sessions themselves are
    resolved from the days the catalog holds prints on (`kanso.nautilus.backtest.warmup_prefix`),
    so they are read here when it holds them. A catalog that does not hold them yet resolves
    nothing to refuse, and the run is held to them where it is built
    (`kanso.nautilus.backtest.RunRequest`)."""
    rows = None if hyp.costs is None else hyp.costs.dated
    if not rows or hyp.warmup is None:
        return
    from kanso.data.manifest import catalog_path
    from kanso.errors import PreconditionError
    from kanso.nautilus import backtest
    from kanso.schemas.venue import first_new_york_day

    window = (hyp.windows.research.start, hyp.windows.research.end)
    try:
        prefix = backtest.warmup_prefix(hyp, window, catalog_path(ws))
    except PreconditionError:
        return
    day = first_new_york_day(prefix[0]) if prefix is not None else None
    uncovered = [] if day is None else hyp.unpriced(rows, day)
    if uncovered:
        raise ValidationError(
            f"costs.dated: {', '.join(uncovered)} has no row in force on {day}, the New York "
            f"date of the first instant the {hyp.warmup.sessions} warmup session(s) the "
            f"catalog holds before {window[0]} deliver, so a fill priced there would be "
            "charged no spread",
            remedy=f"state a row from {day} or earlier for {', '.join(uncovered)}",
        )


def _nights(definition: Any) -> tuple[date, time] | None:
    """The first day a night session opened before on an instrument's market, and the time of the
    evening it opens at; none where the market keeps none on file."""
    found = calendar_of(definition)
    return None if found is None else found.nights


def _check_dated_nights(hyp: Hypothesis, instruments: Mapping[str, Any]) -> None:
    """No row states a width for a night session its market had yet to open when research ends.

    A row's sample is not in the file, and a row in force within research that was measured past
    it is admitted for that reason (`kanso.schemas.Hypothesis`). An `overnight` width is the one
    the file can tell: with no night inside research, the nights it was measured on are the
    embargo's or the certification window's, and the reserve a sleeve sizes with would hand
    research a width measured where it may not look."""
    ends = hyp.windows.research.end
    for row in (None if hyp.costs is None else hyp.costs.dated) or ():
        nights = _nights(instruments[row.instrument])
        if row.overnight is not None and nights is not None and ends < nights[0]:
            raise ValidationError(
                f"costs.dated: {row.instrument}'s row from {row.from_} states an overnight width, "
                f"and its market opened its first night session for {nights[0]}, after the "
                f"research window's last day, {ends}: it was measured on nights research may not "
                "look at",
                remedy=f"drop overnight and n_overnight from {row.instrument}'s rows: a fill "
                "there pays the larger of pre and post until research reaches a night session",
            )


def _check_derived_from(ws: Workspace, hyp: Hypothesis) -> None:
    """Every hypothesis this one derives from is registered in this workspace.

    The trials a search is priced by are the family's (`kanso.research.records.family`),
    and a parent the store does not know has no cards to count: naming one would read as a
    search priced by more than it was, while counting nothing for it. A workspace whose
    store does not exist yet has registered nothing, so a draft that names a parent there
    is refused until the parent is registered.
    """
    if not hyp.derived_from:
        return
    from kanso.state import StateStore

    path = ws.path(STATE_DB)
    registered: set[str] = set()
    if path.is_file():
        with StateStore(path) as store:
            registered = {
                str(row[0]) for row in store.connection.execute("SELECT hyp_id FROM hypotheses")
            }
    missing = [parent for parent in hyp.derived_from if parent not in registered]
    if missing:
        raise ValidationError(
            f"derived_from: {', '.join(missing)} is not a registered hypothesis of this "
            "workspace, so its cards cannot count toward this one's trials",
            remedy="register the parent with `kanso hyp add` first, or drop it from derived_from",
        )


def _check_prior_trials(ws: Workspace, hyp: Hypothesis) -> None:
    """A declared offline grid names evidence inside the workspace whose bytes are the ones
    the count was stated from, and is not a grid an ancestor already states.

    The count is the operator's, and kanso never derives it; what is checked is that the
    statement can be read back, when it is made. A block the hypothesis's newest
    registration does not already state — count, source and digest — has its evidence read
    here (`_check_evidence`); one it does state was read when it was pinned, so the evidence
    is never read again, by a re-pin of the same block or by `kanso classify`'s, and may move
    or change after `kanso hyp add` without refusing either. A block an ancestor's newest
    registration states — the same grid, `PriorTrials.grid`: the same evidence by its digest,
    whatever name `source` gives it — is one `derived_from` already
    counts (`kanso.research.records.prior_trials` counts it once whoever states it), so a
    file that repeats it is refused rather than read as a second grid. Must run after
    `_check_derived_from`, which guarantees every parent is registered and so that the store
    exists wherever the file names one.
    """
    declared = hyp.prior_trials
    if declared is None:
        return
    from kanso.research import records
    from kanso.state import StateStore

    path = ws.path(STATE_DB)
    if not path.is_file():
        _check_evidence(ws, declared)
        return
    with StateStore(path) as store:
        if records.declared_prior(store, hyp.id) != declared:
            _check_evidence(ws, declared)
        for parent in hyp.derived_from or ():
            for ancestor in records.family(store, parent):
                stated = None if ancestor == hyp.id else records.declared_prior(store, ancestor)
                if stated is not None and stated.grid == declared.grid:
                    raise ValidationError(
                        f"prior_trials: repeats {ancestor}'s block, whose grid derived_from "
                        "already counts",
                        remedy="drop prior_trials from this file: the search behind it counts "
                        f"{ancestor}'s grid through derived_from",
                    )


def _check_evidence(ws: Workspace, declared: PriorTrials) -> None:
    """The evidence a grid is stated from is a file inside the workspace, named relative to
    its root, whose bytes hash to the digest stated.

    A path that is absolute, resolves outside the root, climbs above the root to name a file
    inside it, cannot be named or read on this host — a NUL in it, a name longer than the
    filesystem holds, a symlink loop, a mode that forbids reading — is not there or is not a
    file is refused, and so is a digest its bytes do not hash to. The climb is refused as the
    absolute path is: a name that leaves the root by its own directory's name and comes back
    names the file only while the workspace sits under that name. Python 3.12's
    `Path.resolve` raises `RuntimeError` on a symlink loop where 3.13's returns the path, and
    `is_file` answers some errors as no file on one and raises them on the other, so the path
    is resolved and then `stat`ed, and every interpreter refuses the same source the same way.
    The name is the operator's and is never what makes a grid one (`PriorTrials.grid`).
    """
    root = ws.root.resolve()
    named = Path(declared.source)
    place = f"copy the evidence under {root}, e.g. into `evidence/`, and name it from there"
    if named.is_absolute():
        raise ValidationError(
            f"prior_trials.source: {declared.source} is not named relative to the workspace "
            "root, so the pin would name a file only this host holds",
            remedy=place,
        )

    def unopenable(exc: Exception) -> ValidationError:
        reason = getattr(exc, "strerror", None) or str(exc)
        return ValidationError(
            f"prior_trials.source: {declared.source!r} is not a path this host can open: {reason}",
            remedy=place,
        )

    try:
        target = (root / named).resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        raise unopenable(exc) from None
    if not target.is_relative_to(root):
        raise ValidationError(
            f"prior_trials.source: {declared.source} is outside the workspace", remedy=place
        )
    if posixpath.normpath(declared.source).split("/")[0] == "..":
        raise ValidationError(
            f"prior_trials.source: {declared.source} leaves the workspace root to name a file "
            "inside it, so it is not named relative to the root",
            remedy=f"name it `{target.relative_to(root).as_posix()}`, as the workspace root "
            "names it",
        )
    try:
        mode = target.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        raise ValidationError(
            f"prior_trials.source: {declared.source} does not exist in the workspace",
            remedy=place,
        ) from None
    except (OSError, ValueError) as exc:
        raise unopenable(exc) from None
    if not S_ISREG(mode):
        raise ValidationError(f"prior_trials.source: {declared.source} is not a file", remedy=place)
    try:
        held = target.read_bytes()
    except OSError as exc:
        raise unopenable(exc) from None
    digest = sha256(held).hexdigest()
    if digest != declared.sha256:
        raise ValidationError(
            f"prior_trials.sha256: the bytes of {declared.source} hash to {digest}, not the "
            f"{declared.sha256} the count was stated with",
            remedy=f"run `shasum -a 256 {target}` (`sha256sum` where shasum is not installed) "
            "and state that digest, or restore the file the count was stated from",
        )


def _check_screened(ws: Workspace, hyp: Hypothesis) -> None:
    """A certification window may not meet data a recorded screen read on a shared instrument.

    A workspace whose store does not exist yet, or predates screens, has recorded none.
    """
    from kanso.screen.embargo import refuse_screened  # `kanso.screen` imports this package
    from kanso.state import StateStore

    path = ws.path(STATE_DB)
    if not path.is_file():
        return
    with StateStore(path) as store:
        if "screen_results" in store.tables():
            refuse_screened(store, hyp)


def check_strategy(ws: Workspace, hyp_id: str) -> None:
    """The workspace `strategy.py` of a hypothesis, refused when it binds a name its base owns.

    Each binding is named with its line, as the research loop would name it to a proposer.
    A file that is not there, or does not parse, binds nothing this can find.
    """
    directory = hypothesis_dir(ws, hyp_id)
    strategy = directory / STRATEGY_SOURCE
    source = strategy.read_bytes().decode("utf-8", "replace") if strategy.is_file() else ""
    found = clashes(source)
    if not found:
        return
    where = strategy.relative_to(ws.root)
    names = ", ".join(sorted({f"'{clash.name}'" for clash in found}))
    raise ValidationError(
        f"{where}: binds what its base class owns, which `strategy_integrity` refuses before "
        "any card runs: " + "; ".join(clash.problem for clash in found),
        remedy=f"rename {names} in {where} to a name {found[0].base} does not own, then "
        f"`kanso hyp validate {directory.relative_to(ws.root) / HYPOTHESIS_FILE}`",
    )


def _check_benchmark(hyp: Hypothesis) -> None:
    """A benchmark only on a horizon some objective measures a hold over, classified or not.

    A draft carries no objective, and without this it would pass `hyp validate` and `hyp add`
    only to be refused by `kanso classify` after the model had been asked.
    """
    if hyp.benchmark is None or measures_a_hold_over(list(criteria_catalogue().values()), hyp):
        return
    raise ValidationError(
        f"benchmark: declared on a {hyp.horizon} horizon, and no objective measures a hold "
        "over one; a hypothesis held under a day is measured per trade, and a hold has none",
        remedy="remove benchmark from this file, or lengthen the horizon to a day or more",
    )


def _check_period_target(ws: Workspace, hyp: Hypothesis) -> None:
    """Under a return period of whole weeks, every window opens on the target's weekday.

    The runner cuts return periods one after another from the UTC midnight that opens the
    window, and the target cuts New York weeks at its own opening, so the two can meet only
    when the window opens on that weekday; a window opening on another day would score each
    week across two target weeks. On that weekday they are the same weeks only where no point
    falls between the two cuts, and the check reads no point. On US equities fed through the
    night session that holds of an opening on a Sunday no later than 21:00, when that session
    opens: a Sunday window's UTC midnight is the Saturday evening (`kanso.nautilus.clock`). It
    holds of an opening on a Monday no later than 04:00 only on a feed with no `overnight` point,
    as the Sunday evening's come between the cuts; of none later that Monday, whose morning's
    points do; nor of one on Tuesday to Saturday, whose evening before holds the post-market
    minutes from 19:00 under standard time, and the bar stamped 20:00 under daylight saving, after
    the UTC midnight. The remedy names the
    windows, not another opening. The rest of the key's rules are the file's own
    (`kanso.schemas.Hypothesis`).
    """
    target = hyp.period_target
    if target is None:
        return
    period = parse_duration(ws.config.research.return_period, "return_period")
    if period % timedelta(weeks=1):
        return
    weekday = WEEKDAYS[target.weekday]
    for name, opens in (
        ("research", hyp.windows.research.start),
        ("certification", hyp.windows.certification.start),
        ("forward", hyp.windows.forward.start),
    ):
        if opens.weekday() != target.weekday:
            raise ValidationError(
                f"windows.{name}.start: {opens} is a {WEEKDAYS[opens.weekday()]}, and under "
                f"[research] return_period {ws.config.research.return_period} the return "
                f"periods are cut from it while period_target opens each week on a {weekday}",
                remedy=f"start windows.{name} on a {weekday}",
            )


def venue_models(
    ws: Workspace, hyp: Hypothesis, instruments: Mapping[str, Any]
) -> dict[str, VenueModel]:
    """The resolved trading model of every venue this universe trades on.

    Each venue inherits the account type and currency `[research]` states in `kanso.toml`,
    then the configured broker's declaration, then the operator's `venues.<MIC>` override,
    then the hypothesis's own `costs`. A `[research]` value that restates the shipped
    default is not a layer: it leaves the field's origin at `default`, so a workspace that
    never touched the two keys resolves the model it always did, byte for byte, and no card
    anchor moves. A cost model that cannot be completed — a spread from quotes the
    hypothesis does not require, or a fixed spread with no width — a universe spanning more
    than one account currency, and an account currency the engine does not register are
    all refused here, because each would put a number on a card that nothing in the
    workspace can account for. So is an instrument that settles, or is booked, in a currency
    other than its venue's account currency: its fills would be struck in a currency the
    account holds none of, at a conversion rate nothing in the workspace records.

    The broker is named in `kanso.toml` and its declaration is asked of whichever adapter
    provides it, so this reads a broker's account type, currency and costs without naming
    one. A workspace configured for a broker no adapter here provides inherits nothing and
    falls back to the shipped defaults, which the resolved model records as its origin: a
    missing adapter must not silently change the numbers a card is measured with.
    """
    venues = sorted({_venue_of(held) for held in instruments.values()})
    models = _resolved(ws, hyp, venues, default_limit_fill(hyp))
    for model in models.values():
        known_currency(model.currency)
    single_currency(models)
    _check_settlement(instruments, models)
    return models


def _resolved(
    ws: Workspace, hyp: Hypothesis, venues: Iterable[str], rule: LimitFill
) -> dict[str, VenueModel]:
    """Each venue's model through the layers `venue_models` names, `rule` the one no layer
    stating one leaves it under: resolved under another, a venue whose rule moves with it is
    one no layer states a rule for (`_left_on_touch`)."""
    overrides = venue_overrides(ws)
    quotes = QUOTE_TYPE in hyp.data_requirements
    research = ws.config.research
    broker = research.broker
    config = VenueDeclaration(
        account=None if research.account == DEFAULT_ACCOUNT else research.account,
        currency=None if research.currency == DEFAULT_CURRENCY else research.currency,
    )
    return {
        venue: resolve_venue_model(
            venue,
            config=config,
            broker=broker,
            declaration=adapters.venue_declaration(broker, venue),
            override=overrides.get(venue),
            hypothesis_costs=hyp.costs,
            max_leverage=hyp.limits().max_leverage,
            quotes_available=quotes,
            default_limit_fill=rule,
        )
        for venue in venues
    }


def _check_settlement(instruments: Mapping[str, Any], models: Mapping[str, VenueModel]) -> None:
    """Every instrument settles in, and is booked in, the account currency of its venue.

    Two engine currencies are compared with the account's, and both must equal it: the
    settlement currency (a perpetual's stated one, every other class's quote currency) and
    the cost currency the engine books positions, PnL and margin in and converts to the
    account's base currency from (the quote currency of every linear class kanso builds).
    A perpetual quoted in USDT and settled in USDC settles in one and is booked in the
    other, so no account currency admits it. The check reads every resolved instrument of
    the universe, a data leg as well as a traded one. A mismatch is refused naming the
    instrument, both of its currencies where they differ, and what its venue's account
    holds.
    """
    wrong: dict[str, tuple[str, str, str, str]] = {}
    for held in instruments.values():
        venue = _venue_of(held)
        settles = str(held.get_settlement_currency().code)
        books = str(held.get_cost_currency().code)
        account = models[venue].currency
        if settles != account or books != account:
            wrong[str(held.id)] = (settles, books, venue, account)
    if not wrong:
        return
    named = "; ".join(
        f"{instrument} {_currencies(settles, books)}, and {venue}'s account currency is {account}"
        for instrument, (settles, books, venue, account) in sorted(wrong.items())
    )
    instrument, (settles, books, venue, _) = sorted(wrong.items())[0]
    if settles != books:
        remedy = (
            f"remove {instrument} from `universe` in hypothesis.yaml: no one account "
            f"currency is both its settlement currency {settles} and its booked currency {books}"
        )
    else:
        remedy = (
            f"set venues.{venue}.currency to {settles} in portfolio.yaml, or [research] "
            f"currency to {settles} in kanso.toml"
        )
    raise ValidationError(
        f"universe: {named}; a hypothesis's fills settle and are booked in the account's "
        "own currency",
        remedy=remedy,
    )


def _check_funding(hyp: Hypothesis, instruments: Mapping[str, Any]) -> None:
    """A universe holding a perpetual requires the `funding` data type.

    A perpetual is recognised by its resolved definition, a `CryptoPerpetual`, never by the
    spelling of its id. Every perpetual missing its funding is named together. The
    requirement is the hypothesis's, and coverage asks it of the perpetuals alone
    (`kanso.data.snapshot`), so a spot leg beside one needs no funding history.
    """
    from nautilus_trader.model.instruments import CryptoPerpetual

    if FUNDING in hyp.data_requirements:
        return
    perpetuals = sorted(
        str(held.id) for held in instruments.values() if isinstance(held, CryptoPerpetual)
    )
    if not perpetuals:
        return
    raise ValidationError(
        f"data_requirements: {', '.join(perpetuals)} "
        f"{'is a perpetual' if len(perpetuals) == 1 else 'are perpetuals'} and {FUNDING} is "
        "not required; a perpetual's P&L is not honest without the funding it paid and was paid",
        remedy=f"add {FUNDING} to data_requirements and load its realised funding history",
    )


def _currencies(settles: str, books: str) -> str:
    if settles == books:
        return f"settles in {settles}"
    return f"settles in {settles} and is booked in {books}"


def _venue_of(instrument: Any) -> str:
    return str(instrument.id.venue.value)


def _check_id(hyp: Hypothesis) -> None:
    """`portfolio` is the book, so it is not a hypothesis.

    The id grammar admits the word and both meanings would be legitimate: a certified
    sleeve composes a strategy named after its hypothesis, and `construct.host` names the
    book itself with that same word. A workspace holding both has a `host: portfolio` that
    means two things, and the construct reads it as the book — so an overlay properly
    attached to the sleeve is refused for the portfolio it was never on. Reserving the
    word costs an operator one id and keeps `construct.host` unambiguous.
    """
    if hyp.id == PORTFOLIO:
        raise ValidationError(
            f"id: {PORTFOLIO!r} is reserved: it is how a construct attached to the book names "
            f"its host, and a certified sleeve of that name would compose a strategy nothing "
            f"could tell from the book",
            remedy=f"choose another id, and rename {HYPOTHESES}/{PORTFOLIO}/ to match",
        )


def _check_location(ws: Workspace, path: Path, hyp: Hypothesis) -> None:
    """A file under `hypotheses/` sits in the directory its own id names."""
    root = ws.path(HYPOTHESES).resolve()
    directory = path.resolve().parent
    if directory.parent != root:
        return
    if directory.name != hyp.id:
        raise ValidationError(
            f"id: {hyp.id!r} is declared in {HYPOTHESES}/{directory.name}/, and a hypothesis "
            f"lives in the directory its id names",
            remedy=f"rename the directory to {hyp.id!r}, or set id to {directory.name!r}",
        )


def _check_data_requirements(ws: Workspace, hyp: Hypothesis) -> None:
    known = _known_types(ws)
    unknown = [required for required in hyp.data_requirements if required not in known]
    if unknown:
        raise ValidationError(
            f"data_requirements: {', '.join(unknown)} is not a data type this workspace knows; "
            f"it knows {', '.join(sorted(known))}",
            remedy="require one of those, or install the extension that registers the type",
        )


def check_forecast(ws: Workspace, hyp: Hypothesis, instruments: Mapping[str, Any]) -> None:
    """A forecast's block, against everything the workspace answers for it.

    The file answers its horizons, its warmup, the fields it may not state beside the block
    and the custom types its data requirements may name (`kanso.schemas.Hypothesis`). What
    needs a catalogue, the universe, the registered types or the calendar is checked here, in
    this order, each a refusal naming the field and its remedy:

    * the target's quantity is one the catalogue computes, its parameters typed and in range,
      a grid among them a whole number of the panel's slots and a signal among them one the
      panel declares, and some loss scores the functional of a target of its support — a
      probability needs a binary target, and nothing else admits one
      (`kanso.forecast.targets.resolve`);
    * some objective of the toolbox scores that functional of that support;
    * every instrument the block names is in the universe, and resolves to the id it is named
      by, since the panel reads the store under an instrument's own id; each is asked for
      bars, because the block's `data_requirements` must name `bar`, and the schema refuses
      `data_by_instrument` beside it;
    * the panel's grid is a whole number of the bars the hypothesis reads, its `resolution`;
    * every signal names a custom type the workspace registers, never a market type;
    * `data_requirements` names `bar` and every signal's type, and the schema refuses
      anything else;
    * the target instrument's market has a calendar holding session hours and its early
      closes, as exact facts, over the warmup sessions before the research window through
      the certification window's last day — the forward window is open, and no research or
      certification reads it — and the panel's grid divides every session in that span, a full
      day's and every early close's, with the decision lead shorter than the shortest;
    * `horizon` is at least the largest span, in calendar days, from a session to the session
      the deepest horizon later, within either window, so the embargo it sets covers every
      outcome a research origin reads;
    * every registered hypothesis forecasting the same target — the same digest, which holds
      its functional (`kanso.forecast.targets.digest`) — is joined to this one by
      `derived_from`, one an ancestor of the other, so one question is one priced search;
    * a declared family's `size` is the size every registered member declares, and at least
      the members registered with this one.

    Whether the catalog holds the bars, the daily bars and the signals over the windows is
    the data's question, asked where a panel is read (`kanso.forecast.panel`). A file that
    states no block is not a forecast, and nothing here is asked of it.
    """
    spec = hyp.forecast
    if spec is None:
        return
    target = targets.resolve(spec)
    _check_forecast_objectives(spec, target)
    _check_forecast_instruments(hyp, spec, instruments)
    _check_forecast_grid(hyp, spec)
    _check_forecast_signals(ws, spec)
    _check_forecast_data(hyp, spec)
    calendar = _forecast_calendar(spec, instruments)
    _check_forecast_span(hyp, spec, calendar)
    _check_forecast_horizon(hyp, spec, calendar)
    _check_forecast_registered(ws, hyp, spec, target)


def _check_forecast_objectives(spec: ForecastSpec, target: Target) -> None:
    """Some objective of the toolbox scores the functional of a target of this support."""
    items = criteria_catalogue()
    scoring = [
        objective
        for objective in forecast_objectives()
        if (applies := items[objective].applies) is not None
        and spec.kind in (applies.functional or ())
        and (applies.support is None or target.support in applies.support)
    ]
    if not scoring:
        raise ValidationError(
            f"forecast.functional: no objective of the toolbox scores a {spec.kind} of a "
            f"{target.support} target",
            remedy="forecast another target, or state another functional",
        )


def _check_forecast_instruments(
    hyp: Hypothesis, spec: ForecastSpec, instruments: Mapping[str, Any]
) -> None:
    """Every instrument the block names is in the universe, under the id the store holds it
    by. The target is one of the panel's instruments (`kanso.schemas.forecast.ForecastSpec`)."""
    named = [
        *((f"forecast.panel.instruments.{name}", name) for name in spec.panel.instruments),
        *((f"forecast.panel.daily.{name}", name) for name in spec.panel.daily),
    ]
    outside = [(where, name) for where, name in named if name not in hyp.universe]
    if outside:
        names = ", ".join(dict.fromkeys(name for _, name in outside))
        raise ValidationError(
            f"{'; '.join(where for where, _ in outside)}: not in the universe, and a forecast "
            "reads only the universe's instruments",
            remedy=f"add {names} to universe, or drop it from the forecast block",
        )
    for where, name in named:
        held = str(instruments[name].id)
        if held != name:
            raise ValidationError(
                f"{where}: resolves to {held}, and the panel reads the store under an "
                "instrument's own id",
                remedy=f"name {held} in universe and in the forecast block, as the store does",
            )


def _check_forecast_grid(hyp: Hypothesis, spec: ForecastSpec) -> None:
    """The panel's slot is a whole number of the bars the hypothesis reads."""
    slot = parse_duration(spec.panel.grid, "forecast.panel.grid")
    if slot % parse_duration(hyp.resolution, "resolution"):
        raise ValidationError(
            f"forecast.panel.grid: {spec.panel.grid} is not a whole number of the "
            f"{hyp.resolution} bars the panel reads",
            remedy=f"state a grid that is a whole multiple of resolution {hyp.resolution}, or a "
            "resolution that divides the grid",
        )


def _check_forecast_signals(ws: Workspace, spec: ForecastSpec) -> None:
    """Every signal names a custom type the workspace registers."""
    known = _known_types(ws)
    for name in spec.panel.signals:
        if name in BUILTIN_TYPES:
            raise ValidationError(
                f"forecast.panel.signals: {name} is a market type, and a signal is a custom "
                "series read as of each decision",
                remedy=f"drop {name} from forecast.panel.signals: the panel reads the market "
                "as bars of its instruments",
            )
        if name not in known:
            raise ValidationError(
                f"forecast.panel.signals: {name} is not a data type this workspace registers",
                remedy="name a custom type the workspace registers, or install the extension "
                "that registers it",
            )


def _check_forecast_data(hyp: Hypothesis, spec: ForecastSpec) -> None:
    """`data_requirements` names the bars the panel reads and every signal's type."""
    missing = [
        kind for kind in (BAR_TYPE, *spec.panel.signals) if kind not in hyp.data_requirements
    ]
    if missing:
        names = ", ".join(missing)
        raise ValidationError(
            f"data_requirements: {names} is not required, and a forecast's panel reads its "
            "instruments' bars and the custom types of its signals",
            remedy=f"add {names} to data_requirements",
        )


def _forecast_calendar(spec: ForecastSpec, instruments: Mapping[str, Any]) -> Calendar:
    """The calendar of the target instrument's market, which must hold session hours."""
    name = spec.target.instrument
    found = calendar_of(instruments[name])
    if found is None or found.hours is None:
        raise ValidationError(
            f"forecast.target.instrument: kanso holds no calendar with session hours for "
            f"{name}'s market, so no session of it has a close to decide before",
            remedy="forecast an instrument of a market kanso holds session hours for: "
            + _with_hours(),
        )
    return found


def _with_hours() -> str:
    """The markets whose calendars hold session hours, by asset class and venue."""
    return ", ".join(
        f"{asset_class} on {'any venue' if venue == ANY else venue}"
        for (asset_class, venue), held in CALENDARS.items()
        if held.hours is not None
    )


def _check_forecast_span(hyp: Hypothesis, spec: ForecastSpec, calendar: Calendar) -> None:
    """The calendar holds every session from the warmup's first through the certification
    window's last, and the panel's grid and decision lead fit every one of them."""
    windows = hyp.windows
    first, last = windows.research.start, windows.certification.end
    if first < calendar.first or last > calendar.last:
        raise ValidationError(
            f"windows: {first}..{last} reaches past {calendar.first}..{calendar.last}, the span "
            f"the calendar of {spec.target.instrument} holds its closures and early closes for, "
            "and a close is never guessed",
            remedy=f"declare research and certification windows inside {calendar.first}.."
            f"{calendar.last}",
        )
    warmup = hyp.warmup.sessions if hyp.warmup is not None else 0
    day, held = warmup_start(calendar, first, warmup)
    if held < warmup:
        raise ValidationError(
            f"warmup: {warmup} session(s) before {first} reach past {calendar.first}, the "
            f"first day the calendar holds closures and early closes for; it holds {held} "
            "before the research window",
            remedy=f"start windows.research later, so {warmup} sessions of the calendar lie "
            "before it",
        )
    assert calendar.hours is not None  # `_forecast_calendar` refused a calendar without
    opens, closes = calendar.hours
    lengths: dict[timedelta, date] = {}
    for offset in range((last - day).days + 1):
        session = day + timedelta(days=offset)
        if calendar.closed(session):
            continue
        closing = calendar.early_closes.get(session, closes)
        length = datetime.combine(session, closing) - datetime.combine(session, opens)
        lengths.setdefault(length, session)
    slot = parse_duration(spec.panel.grid, "forecast.panel.grid")
    lead = parse_duration(spec.decision.before_close, "forecast.decision.before_close")
    seconds = [int(length.total_seconds()) for length in lengths]
    spelled = ", ".join(f"{each // 60} minutes" for each in sorted(seconds, reverse=True))
    for length, session in sorted(lengths.items(), key=lambda item: item[1]):
        minutes = int(length.total_seconds()) // 60
        if length % slot:
            divisor = render_duration(timedelta(seconds=math.gcd(*seconds)))
            raise ValidationError(
                f"forecast.panel.grid: {spec.panel.grid} does not divide the session of "
                f"{session}, {minutes} minutes long, so its close would fall inside a slot",
                remedy=f"state a grid that divides {divisor}, which divides every session the "
                f"windows hold: {spelled}",
            )
        if length <= lead:
            shortest = render_duration(min(lengths))
            raise ValidationError(
                f"forecast.decision.before_close: {spec.decision.before_close} decides at or "
                f"before the open of the session of {session}, {minutes} minutes long",
                remedy=f"state a before_close shorter than {shortest}, the shortest session "
                f"the windows hold: {spelled}",
            )


def warmup_start(calendar: Calendar, start: date, sessions: int) -> tuple[date, int]:
    """The first of the `sessions` days `calendar` holds open before `start`, and how many it
    holds: fewer than asked where they reach past its first day, which is then the day."""
    day, held = start, 0
    while held < sessions and day > calendar.first:
        day -= timedelta(days=1)
        if not calendar.closed(day):
            held += 1
    return day, held


def _check_forecast_horizon(hyp: Hypothesis, spec: ForecastSpec, calendar: Calendar) -> None:
    """The horizon spans the longest stretch of calendar days the deepest horizon reads."""
    deepest = max(spec.horizons)
    longest: tuple[int, date, date] | None = None
    for window in (hyp.windows.research, hyp.windows.certification):
        days = [
            window.start + timedelta(days=offset)
            for offset in range((window.end - window.start).days + 1)
            if not calendar.closed(window.start + timedelta(days=offset))
        ]
        for earlier, later in zip(days, days[deepest:], strict=False):
            span = (later - earlier).days
            if longest is None or span > longest[0]:
                longest = (span, earlier, later)
    if longest is None:
        return
    span, earlier, later = longest
    if parse_duration(hyp.horizon, "horizon") < timedelta(days=span):
        raise ValidationError(
            f"horizon: {hyp.horizon} is shorter than the {span} calendar days from the session "
            f"of {earlier} to the session {deepest} later, {later}, which an origin's deepest "
            "outcome reads, so the embargo it sets would not cover it",
            remedy=f"set horizon to {span}d or more",
        )


def _check_forecast_registered(
    ws: Workspace, hyp: Hypothesis, spec: ForecastSpec, target: Target
) -> None:
    """One question is one priced search, and a family's size is one number."""
    from kanso.research import records
    from kanso.state import StateStore

    path = ws.path(STATE_DB)
    if not path.is_file():
        return
    digest = targets.digest(target)
    with StateStore(path) as store:
        found = registered_forecasts(store, hyp.id)
        ancestors = {
            ancestor
            for parent in hyp.derived_from or ()
            for ancestor in records.family(store, parent)
        }
        unjoined = [
            other
            for other, (_, held) in found.items()
            if held == digest
            and other not in ancestors
            and hyp.id not in records.family(store, other)
        ]
    if unjoined:
        names = ", ".join(unjoined)
        raise ValidationError(
            f"forecast: {names} is registered forecasting the same target, and derived_from "
            "does not join it to this one, so one question would be searched twice and each "
            "search priced alone",
            remedy=f"add {names} to derived_from",
        )
    family = spec.family
    if family is None:
        return
    members = [
        (other, held.family.size)
        for other, (held, _) in found.items()
        if held.family is not None and held.family.id == family.id
    ]
    for other, size in members:
        if size != family.size:
            raise ValidationError(
                f"forecast.family.size: {family.size}, and {other} declares family "
                f"{family.id} with size {size}; a family's size is one number, the divisor "
                "every member's hold-out test reads",
                remedy=f"state size {size}, as {other} does",
            )
    if len(members) + 1 > family.size:
        names = ", ".join(other for other, _ in members)
        raise ValidationError(
            f"forecast.family: {family.id} declares {family.size} members, and {names} and "
            f"this file would make {len(members) + 1} registered",
            remedy="name another family id: a family's size is fixed by its members' files",
        )


def registered_forecasts(
    store: StateStore, hyp_id: str
) -> dict[str, tuple[ForecastSpec, str | None]]:
    """Every other registered hypothesis's forecast block, under its newest registration, with
    its target's digest — `None` where this version cannot resolve the target. A pinned file
    whose block this version cannot read states no forecast here."""
    from kanso.research import records

    found: dict[str, tuple[ForecastSpec, str | None]] = {}
    rows = store.connection.execute(
        "SELECT hyp_id, hypothesis_sha FROM hypotheses ORDER BY hyp_id"
    ).fetchall()
    for row in rows:
        other = str(row["hyp_id"])
        block = records._document(store, row["hypothesis_sha"]).get("forecast")
        if other == hyp_id or not isinstance(block, dict):
            continue
        try:
            spec = ForecastSpec.model_validate(block)
        except ValidationError:
            continue
        try:
            digest: str | None = targets.digest(targets.resolve(spec))
        except ValidationError:
            digest = None
        found[other] = (spec, digest)
    return found


def _known_types(ws: Workspace) -> dict[str, type]:
    """Every type a `data_requirements` entry may name here.

    Discovery imports the workspace's extensions, and asking each registered adapter for
    its loaders imports those, which is when either registers a custom type of its own. So
    a type a vendor adapter or an extension introduces is known to validation and not only
    once something has loaded with it. Neither costs a credential: an adapter hands out
    loader factories and none is built here.
    """
    extensions = ext.discover(ws.root, ws.config.extensions_paths)
    registry.adapter_loaders(ws, extensions)
    return data_types()


def _check_required(ws: Workspace, hyp: Hypothesis) -> None:
    """The card-stage gates the operator requires, checked whenever the file is read.

    Unlike the classification's three fields these stand alone: a draft may carry them and
    a classified hypothesis may not have been re-read since they were written, so they are
    checked here rather than inside `_check_classification`. Naming one twice is refused,
    because the two entries would disagree about the parameters and nothing says which
    wins.
    """
    required = hyp.required_constraints
    if not required:
        return
    counted = Counter(ref.id for ref in required)
    twice = sorted(name for name, n in counted.items() if n > 1)
    if twice:
        raise ValidationError(
            f"required_constraints: {', '.join(twice)} named more than once",
            remedy="give each gate one entry, with the parameters it is to run under",
        )
    _check_constraints(ws, hyp, required, where="required_constraints")


def _check_sizing(ws: Workspace, hyp: Hypothesis) -> None:
    """A budget the ceilings can fund, on a construct that places orders.

    `full_book` sizes every entry to the whole budget in one instrument, so the position
    ceiling and the leverage ceiling must each reach it on the capital — a budget above
    either would be an entry the limits never admitted. Under a rule without `cap`, `kanso
    hyp validate` is the only place either ceiling is read — here, and for a sized overlay
    beside its host (`_check_host_pairing`): at run time an entry is the whole budget
    whatever the balance (`KansoStrategy._sized_entry`), so once the balance is below
    `budget / max_leverage` an entry holds more than `max_leverage` x what is left, and below
    a balance of zero it still enters the budget. Under `cap: room` the run reads both again
    at every entry, on the smaller of the capital and the balance (`_sized_base`).
    A filter places no order and an exit rule places only the host's, so neither has
    anything to size.
    """
    sizing = hyp.sizing
    if sizing is None:
        return
    if hyp.construct is not None and hyp.construct.id in SIZELESS:
        raise ValidationError(
            f"sizing: a {hyp.construct.id} places no order of its own, so it has nothing to size",
            remedy="remove `sizing`, or attach the rule to the host sleeve",
        )
    capital, source = _capital(ws, hyp)
    limits = hyp.limits()
    ceiling = capital * limits.max_position_pct / PERCENT
    if ceiling < sizing.budget:
        raise ValidationError(
            f"sizing.budget: {sizing.budget:g} is more than max_position_pct admits: "
            f"{limits.max_position_pct:g}% of the {capital:g} capital{source} is {ceiling:g}, "
            "and a full-book entry is the whole budget",
            remedy="raise risk_limits.max_position_pct, raise capital, or lower sizing.budget",
        )
    funded = capital * limits.max_leverage
    if funded < sizing.budget:
        raise ValidationError(
            f"sizing.budget: {sizing.budget:g} is more than max_leverage funds: "
            f"{limits.max_leverage:g} x {capital:g} capital{source} is {funded:g}",
            remedy="raise capital, raise risk_limits.max_leverage, or lower sizing.budget",
        )


def _check_book(hyp: Hypothesis, models: Mapping[str, VenueModel]) -> None:
    """A policy that moves money needs an account that can hold what it moves.

    A monthly reset restores a deficit from the cushion at the period end, and the
    strategy then sizes against the restored book while the venue's balance stands where
    the losses left it; a carry is a charge on notional held above the equity, which a
    cash account cannot hold at all. Both are margin-account bookkeeping, so on a cash
    venue they are refused rather than applied to a balance the venue would not fund.
    """
    if hyp.book is None or not hyp.book.funded:
        return
    cash = sorted(venue for venue, model in models.items() if model.account == "cash")
    if not cash:
        return
    moved = "a monthly reset" if hyp.book.reset != "none" else "a financing carry"
    if hyp.book.reset != "none" and hyp.book.financing_rate_bps > 0:
        moved = "a monthly reset and a financing carry"
    raise ValidationError(
        f"book: {moved} needs a margin account, and {', '.join(cash)} resolves to a cash "
        "account, which cannot fund a restore or hold a borrowed notional",
        remedy=f"set venues.{cash[0]}.account to margin in portfolio.yaml, or set "
        "book.reset to none and book.financing_rate_bps to 0",
    )


PRINT_RULES: Final = frozenset({"print_through", "print_through_whole"})
"""The `limit_fill` values under which a resting limit fills on prints and a taker on quotes."""

TRADE_TYPE: Final = "trade"
BOOK_TYPE: Final = "book"
BAR_TYPE: Final = "bar"


def _check_print_through(hyp: Hypothesis, models: Mapping[str, VenueModel]) -> None:
    """The print rules fill a resting limit only on the prints that reach it and a taker only
    on a quote, on the top-of-book venue: a hypothesis under one, from whichever layer it was
    stated at, requires both feeds and no book, and asks no instrument for bars beside its
    quotes — a bar walks the engine's own bid and ask past the quote in force, so the venue
    would judge a taker marketable on prices the quote never showed."""
    ruled = sorted(v for v, model in models.items() if model.costs.limit_fill in PRINT_RULES)
    if not ruled:
        return
    rule = models[ruled[0]].costs.limit_fill
    missing = [kind for kind in (QUOTE_TYPE, TRADE_TYPE) if kind not in hyp.data_requirements]
    if missing:
        raise ValidationError(
            f"costs.limit_fill: {rule} on {', '.join(ruled)} fills a resting limit only on the "
            f"prints that reach it and a taker only on the last quote, and data_requirements has "
            f"no {' or '.join(missing)}",
            remedy="add quote and trade to data_requirements, or state limit_fill: touch or "
            "through",
        )
    if BOOK_TYPE in hyp.data_requirements:
        raise ValidationError(
            f"costs.limit_fill: {rule} on {', '.join(ruled)} is a rule for the top-of-book "
            "venue, and requiring book builds a level-two one",
            remedy="drop book from data_requirements, or state limit_fill: touch or through",
        )
    barred = _barred(hyp)
    if barred:
        raise ValidationError(
            f"costs.limit_fill: {rule} on {', '.join(ruled)} fills a taker on the quote in "
            f"force, and {', '.join(barred)} is asked for bar beside quote: a bar moves the "
            "book the venue judges a taker marketable from past that quote",
            remedy="ask each instrument that carries quotes for quote and trade alone under "
            "data_by_instrument, keeping bar for an instrument asked for bar alone; with none "
            + (
                "left, drop bar from data_requirements, and bar_resolution with it; "
                if hyp.bar_resolution
                else "left, drop bar from data_requirements and research at resolution: tick, "
                "since a bar size requires bar; "
            )
            + "or state limit_fill: touch or through",
        )


def _barred(hyp: Hypothesis) -> list[str]:
    """The names asked for bar beside quote, over which a print rule is refused."""
    return [name for name in hyp.universe if {BAR_TYPE, QUOTE_TYPE} <= set(hyp.required_of(name))]


def _both_feeds(hyp: Hypothesis) -> str:
    """The way off `touch` the names leave open: every name asked for both feeds and none for
    `bar`, each keeping every other type it is asked for, and `bar` dropped from
    `data_requirements` where it is there, and `bar_resolution` with it. A type no name is
    asked for is refused, so the `funding` a perpetual requires, the series a session scope
    reads and any other type stay asked of the names that were asked for them, and `bar`,
    which no name is left asking for, goes — with the bar size a tick resolution reads it at,
    which no bar is left to be read at. Keyed on `bar` being required, not on a name asked for
    it beside quote: a signal asked for bars alone leaves it required as well."""
    if BAR_TYPE in hyp.data_requirements:
        return (
            "ask every name, traded or not, for quote and trade and not for bar under "
            "data_by_instrument, keeping every other type it is asked for, and drop bar from "
            "data_requirements, and bar_resolution with it"
        )
    return (
        "ask every name, traded or not, for quote and trade under data_by_instrument, keeping "
        "every other type it is asked for"
    )


def default_limit_fill(hyp: Hypothesis) -> LimitFill:
    """The rule a hypothesis's venues resolve to when no layer states one.

    `print_through` for a hypothesis at tick resolution that asks every name of its universe for
    both quotes and prints, no name for bars and nothing for a book, and `touch` for every
    other: bars, a book whose venue keeps a queue of its own, a tape with no prints for a
    resting order to be filled from, and a tape with a name asked for one feed and not the other
    (`_off_the_tape`, which `cost_warnings` names). The print rule fills a taker only on a quote
    in force and a resting limit only on a print, so a taker in a name with no quotes never
    fills and a resting limit in one with no prints never does: a file that fills under `touch`
    would fill nothing there, and nothing would say so. On a tape `touch` credits a resting
    limit with no queue ahead of it, all that is left of it from any point beyond its price, and
    the size a quote shows again at every quote that shows it; the print rule credits it only
    from the lit prints that reach it — one through it by that print's size, one at its price
    past the size the quote showed ahead of it — which is the tape's own evidence that the order
    would have traded. A rule a layer states is the operator's and stands, `touch`
    included.
    """
    if hyp.resolution not in TICK_RESOLUTIONS or BOOK_TYPE in hyp.data_requirements:
        return DEFAULT_LIMIT_FILL
    if not {QUOTE_TYPE, TRADE_TYPE} <= set(hyp.data_requirements) or _off_the_tape(hyp):
        return DEFAULT_LIMIT_FILL
    return TICK_LIMIT_FILL


def _off_the_tape(hyp: Hypothesis) -> list[str]:
    """The names the print rule could not fill as `touch` does: each asked for no quote or no
    trade, or for a bar beside them, which walks the engine's bid and ask past the quote."""
    return [
        name
        for name in hyp.universe
        if not {QUOTE_TYPE, TRADE_TYPE} <= set(hyp.required_of(name))
        or BAR_TYPE in hyp.required_of(name)
    ]


def check_tick_costs(ws: Workspace, hyp: Hypothesis, models: Mapping[str, VenueModel]) -> None:
    """Two venue models a hypothesis at tick resolution cannot be measured under.

    A `latency_ms` of zero, from every layer: the venue lands every order on the very point the
    strategy was handed when it sent it, before anything later on the tape — a fill no route to
    a venue gives, worth a lane's whole edge where it was measured (+10.7 bp a session, gone at
    any real delay). The refusal states no latency: which one, measured on the account and route
    the strategy trades through, is the operator's to say, and any above zero is admitted.

    A maker schedule — `maker_bps` or `maker_per_share`, from any layer — under `touch` or
    `through` on the top-of-book venue: those rules credit a resting limit with no queue ahead
    of it, all that is left of it from any point beyond its price and, under `touch`, the size
    a quote shows again at every quote that shows it, so the schedule would price as a maker's
    fills the tape did not give. The print rules credit a resting limit only from a print
    through it, and a level-two book keeps a queue of its own, so neither is refused. A venue
    no layer states a rule for that its names alone keep on `touch` (`_left_on_touch`) is
    refused naming each such name and what it is asked for, and the remedy leads with asking
    every name for both feeds and none for bar (`_both_feeds`), which moves it to the print
    rule: the warning that would say so (`cost_warnings`) is never reached. A print rule is
    refused over a name asked for bar beside quote (`_check_print_through`), so where one is,
    stating a print rule is offered only beside asking the names for both feeds — and so only
    where both are required, since a name is asked only for a type that is — and not where
    that asking alone moves a venue no layer states a rule for.

    Both are structural: each refuses a configuration that cannot describe a market, the way a
    spread from quotes with no quotes is refused, and neither names a number a hypothesis must
    clear. Bars are left alone — a bar's walk is the run's own approximation, and there is no
    rule that fills a resting limit from a tape there.
    """
    if hyp.resolution not in TICK_RESOLUTIONS:
        return
    instant = sorted(venue for venue, model in models.items() if model.costs.latency_ms <= 0)
    if instant:
        raise ValidationError(
            f"costs.latency_ms: 0 on {', '.join(instant)} at resolution {hyp.resolution} lands "
            "every order on the point it was sent from, before anything later on the tape, "
            "which no route to a venue does",
            remedy="state costs.latency_ms — the round trip measured on the account and route "
            f"you trade through — in the hypothesis costs or under venues.{instant[0]}.costs "
            "in portfolio.yaml",
        )
    if BOOK_TYPE in hyp.data_requirements:
        return
    queue_free = sorted(
        venue
        for venue, model in models.items()
        if model.costs.limit_fill not in PRINT_RULES
        and (model.costs.maker_bps is not None or model.costs.maker_per_share is not None)
    )
    if not queue_free:
        return
    costs = models[queue_free[0]].costs
    key = "maker_bps" if costs.maker_bps is not None else "maker_per_share"
    left = [venue for venue in _left_on_touch(ws, hyp, models) if venue in queue_free]
    named = (
        f"; no layer states a rule for {', '.join(left)}, which a hypothesis holding quotes and "
        "prints at tick resolution resolves to print_through only if every name is asked for "
        f"quote and trade and none for bar: {_asked(hyp)}"
        if left
        else ""
    )
    moved = (
        f"{_both_feeds(hyp)}, which moves a venue no layer states a rule for to print_through; or "
        if left
        else ""
    )
    ruled = (
        "state limit_fill: print_through or print_through_whole, which fills a resting limit "
        "only on the later prints that reach it past the size ahead of it and needs every name "
        "the strategy trades asked for quote and trade, and no book; or "
    )
    if _barred(hyp):
        taped = {QUOTE_TYPE, TRADE_TYPE} <= set(hyp.data_requirements)
        ruled = f"{_both_feeds(hyp)}, and {ruled}" if taped and not left else ""
    raise ValidationError(
        f"costs.{key}: a maker schedule on {', '.join(queue_free)} under limit_fill: "
        f"{costs.limit_fill} prices as a maker's the fills that rule credits a resting limit "
        "with no queue ahead of it — all that is left of it from any point beyond its price, "
        f"and under touch the size a quote shows again at every quote that shows it{named}",
        remedy=f"{moved}{ruled}remove maker_bps and maker_per_share from the hypothesis costs "
        f"and from venues.{queue_free[0]}.costs in portfolio.yaml",
    )


def cost_warnings(
    ws: Workspace,
    hyp: Hypothesis,
    instruments: Mapping[str, Any],
    models: Mapping[str, VenueModel],
) -> tuple[str, ...]:
    """What an admitted hypothesis's venue models charge that an operator should read.

    A print rule with no maker schedule charges a fill that rested on the book as any fill at
    its price — `slippage_bps` and half the spread on top of the commission, which a resting
    order filled at its own price inside the quote never paid in the market. A hypothesis that
    holds quotes and prints at tick resolution and that its names alone keep on `touch`
    (`_left_on_touch`) is told which names those are and why: `touch` credits its resting
    limits with no queue ahead of them. A rule a layer states, `touch` included, is the
    operator's and draws no word. And a spread read from quotes with no width over a name
    asked for neither quote nor book is named (`_unpriced`), as is a name whose windows reach a
    night session its dated rows state no width for (`_unmeasured_nights`).
    """
    warnings: list[str] = []
    unscheduled = sorted(
        venue
        for venue, model in models.items()
        if model.costs.limit_fill in PRINT_RULES
        and model.costs.maker_bps is None
        and model.costs.maker_per_share is None
    )
    if unscheduled:
        rule = models[unscheduled[0]].costs.limit_fill
        warnings.append(
            f"costs: no maker_bps or maker_per_share on {', '.join(unscheduled)} under "
            f"limit_fill: {rule}, so a fill that rested on the book is charged as any fill at "
            "its price — slippage_bps and half the spread on top of the commission; state the "
            "account's maker schedule, 0 for none and negative for a rebate"
        )
    left = _left_on_touch(ws, hyp, models)
    if left:
        warnings.append(_off_the_tape_warning(hyp, left))
    unpriced = _unpriced(hyp, models, instruments)
    if unpriced:
        warnings.append(unpriced)
    nights = _unmeasured_nights(hyp, instruments)
    if nights:
        warnings.append(nights)
    return tuple(warnings)


def _unmeasured_nights(hyp: Hypothesis, instruments: Mapping[str, Any]) -> str | None:
    """A dated table whose newest row of a name states no `overnight` width, over windows that
    reach a night session of that name's market at a resolution below a day: a fill there pays
    the larger of `pre` and `post`, which no night was measured for. It is a warning, not a
    refusal, because the file cannot say whether the strategy trades at night; a `trading_hours`
    constraint inside 04:00 to 20:00 says it does not, and draws no word. A bar of a day or
    longer is stamped in the evening and trades no night, so its sleeve is told nothing."""
    rows = {row.instrument: row for row in (hyp.costs.dated if hyp.costs else None) or ()}
    daily = is_duration(hyp.resolution) and parse_duration(
        hyp.resolution, "resolution"
    ) >= timedelta(days=1)
    if not rows or daily or _keeps_to_the_day(hyp):
        return None
    ends = hyp.windows.certification.end
    opened = {
        name: nights
        for name, row in rows.items()
        if row.overnight is None
        and (nights := _nights(instruments[name])) is not None
        and nights[0] <= ends
    }
    if not opened:
        return None
    first, evening = min(opened.values())
    measurable = hyp.windows.research.end >= first
    states = "states" if len(opened) == 1 else "state"
    return (
        f"costs.dated: {', '.join(opened)} {states} no overnight width, and the windows reach "
        f"the night session, from {evening:%H:%M} New York on the evening before {first}: a fill "
        "from 20:00 to 04:00 is charged the larger of pre and post, which no night was measured "
        "for; "
        + (
            "state overnight and n_overnight, measured on nights inside the research window, or "
            if measurable
            else f"no width can be stated while research ends {hyp.windows.research.end}, before "
            "the first of them; "
        )
        + "keep the strategy out of the night with required_constraints: [{id: trading_hours, "
        'params: {session: "04:00-20:00", tz: America/New_York}}]'
    )


def _keeps_to_the_day(hyp: Hypothesis) -> bool:
    """Whether a `trading_hours` constraint discards every fill outside 04:00 to 20:00 New York."""
    for gate in hyp.card_gates:
        session = gate.params.get("session")
        if gate.id != "trading_hours" or gate.params.get("tz") != "America/New_York":
            continue
        if isinstance(session, str):
            opens, closes = hours_minutes(session)
            return opens >= 4 * 60 and closes <= 20 * 60
    return False


def _left_on_touch(ws: Workspace, hyp: Hypothesis, models: Mapping[str, VenueModel]) -> list[str]:
    """The venues a tape of quotes and prints is on `touch` for only because of its names
    (`default_limit_fill`): resolved again with the print rule as the default, each moves to
    it, where a venue a layer states a rule for stays where that layer put it."""
    required = set(hyp.data_requirements)
    tape = hyp.resolution in TICK_RESOLUTIONS and BOOK_TYPE not in required
    if not (tape and {QUOTE_TYPE, TRADE_TYPE} <= required and _off_the_tape(hyp)):
        return []
    taped = _resolved(ws, hyp, models, TICK_LIMIT_FILL)
    return sorted(
        venue
        for venue, model in models.items()
        if model.costs.limit_fill != taped[venue].costs.limit_fill
    )


def _asked(hyp: Hypothesis) -> str:
    """What each name that keeps a tape off the print rule (`_off_the_tape`) is asked for."""
    return "; ".join(
        f"{name} is asked for {', '.join(hyp.required_of(name))}" for name in _off_the_tape(hyp)
    )


def _off_the_tape_warning(hyp: Hypothesis, venues: list[str]) -> str:
    """Why the names left these venues on `touch`, each reason only where a name gives it, and
    each way off the warning the names leave open.

    The default reads every name of the universe, traded or not, since the file cannot say
    which names the strategy trades: asking each for both feeds and none for `bar`, each
    keeping every other type it is asked for, with `bar` dropped from `data_requirements` where
    it is there (`_both_feeds`), moves the venues to the print rule.
    Stating the print rule moves them too where no name is asked for bar beside quote, over
    which it is refused, but a name it starves of a feed then never fills, so that way is
    offered for signals alone. Stating `touch` keeps the rule and ends the warning.
    """
    off = [set(hyp.required_of(name)) for name in _off_the_tape(hyp)]
    short = any(not {QUOTE_TYPE, TRADE_TYPE} <= kinds for kinds in off)
    barred = any({BAR_TYPE, QUOTE_TYPE} <= kinds for kinds in off)
    reasons = []
    if short:
        reasons.append(
            "the print rules fill a taker only on a quote in force and a resting limit only on "
            "a print, so a name asked for no quote or no trade could not fill as it does under "
            "touch"
        )
    if barred:
        reasons.append(
            "a bar walks the engine's bid and ask past the quote in force, on which the print "
            "rules fill a taker, so a print rule over a name asked for bar beside quote is "
            "refused"
        )
    because = ", and ".join(reasons)
    signals = (
        ", or, if each name short of a feed is a signal the strategy never trades, state "
        "limit_fill: print_through, under which a market order in a name asked for no quote, "
        "and a resting limit in one asked for no trade, never fills"
        if short and not barred
        else ""
    )
    return (
        f"costs.limit_fill: touch on {', '.join(venues)}, which credits a resting limit with "
        "no queue ahead of it, and not print_through, which a hypothesis holding quotes and "
        "prints at tick resolution resolves to when no layer states a rule only if every name "
        f"is asked for quote and trade and none for bar: {_asked(hyp)}. {because[0].upper()}"
        f"{because[1:]}; to move to print_through, {_both_feeds(hyp)}{signals}; to stay on touch "
        "without this warning, state limit_fill: touch"
    )


def _unpriced(
    hyp: Hypothesis, models: Mapping[str, VenueModel], instruments: Mapping[str, Any]
) -> str | None:
    """A model that reads a fill's half-spread from quotes and states no width, over an
    instrument asked for neither quote nor book, charges a fill there no spread at all: struck
    at a print or a bar's close, its price carries none, and there is no quote before it to
    read one from. A stated `fixed_bps` is the width such a fill pays. On a venue that matches
    a level-two book every fill is struck at the book and pays no half-spread, so it needs
    none. It is a warning, not a refusal, because the file cannot say whether the strategy
    trades the instrument: a signal read and never traded — the trigger `kanso screen draft`
    writes as prints beside a follower read as quotes — is charged nothing either way, and a
    screen's hurdle refuses a leg it trades read so (`kanso.screen.hurdle`)."""
    if BOOK_TYPE in hyp.data_requirements:
        return None
    unpriced = {
        venue
        for venue, model in models.items()
        if model.costs.spread == "quotes" and model.costs.fixed_bps is None
    }
    named = [
        name
        for name in hyp.universe
        if _venue_of(instruments[name]) in unpriced
        and not {QUOTE_TYPE, BOOK_TYPE} & set(hyp.required_of(name))
    ]
    if not named:
        return None
    venues = sorted({_venue_of(instruments[name]) for name in named})
    one = len(named) == 1
    return (
        f"costs.spread: quotes on {', '.join(venues)} reads a fill's half-spread from the "
        f"quote before it, and {', '.join(named)} {'is' if one else 'are'} asked for no quote "
        "or book, so a fill there is charged no spread; if the strategy trades "
        f"{'it' if one else 'them'}, state fixed_bps in the hypothesis costs or under "
        f"venues.{venues[0]}.costs in portfolio.yaml — a fill with no quote before it pays "
        f"half of it — or ask {'it' if one else 'them'} for quote under data_by_instrument"
    )


def _capital(ws: Workspace, hyp: Hypothesis) -> tuple[float, str]:
    """The capital a run of this hypothesis starts with, and where the number came from."""
    if hyp.capital is not None:
        return hyp.capital, ""
    return ws.config.research.capital, " (from kanso.toml research.capital)"


def _check_classification(ws: Workspace, hyp: Hypothesis) -> None:
    """The three fields classification writes, when they are written.

    A draft may state its objective alone: it is the operator's naming of what the
    hypothesis is scored on — a return target as a contribution — and `kanso classify`
    keeps it when the construct it chooses is measured in its mode. Until then nothing says
    which mode that is, so it is held to applying in one of them.
    """
    written = (hyp.construct, hyp.objective, hyp.constraints)
    absent = [name for name, value in zip(CLASSIFICATION, written, strict=True) if value is None]
    if len(absent) == len(CLASSIFICATION):
        return
    construct, objective, constraints = written
    if construct is None and constraints is None and objective is not None:
        _check_stated(ws, hyp, objective)
        return
    if construct is None or objective is None or constraints is None:
        raise ValidationError(
            "; ".join(
                f"{name}: missing; a classified hypothesis carries "
                f"{', '.join(CLASSIFICATION)} together"
                for name in absent
            ),
            remedy="write the missing field, or clear all three and classify again",
        )
    mode = _check_construct(ws, hyp, construct)
    _check_objective(ws, hyp, objective, mode)
    _check_constraints(ws, hyp, constraints)
    _check_guarded(hyp, objective)


def _check_stated(ws: Workspace, hyp: Hypothesis, ref: ObjectiveRef) -> None:
    """An objective a draft states applies to it in some objective mode, at a keep rule
    inside the toolbox's ranges."""
    item = criteria_catalogue().get(ref.id)
    if item is None or item.kind != "objective":
        raise ValidationError(
            f"objective.id: {ref.id!r} is not an objective in the toolbox",
            remedy="name one the toolbox holds, or clear it and let `kanso classify` name one",
        )
    applicable = sorted({found for mode in MODES for _, found in applicable_objectives(hyp, mode)})
    if ref.id not in applicable:
        raise ValidationError(
            f"objective.id: {ref.id!r} does not apply to this hypothesis in either objective "
            f"mode; the applicable objectives are {', '.join(applicable)}",
            remedy="name one of the applicable objectives, or clear it and let "
            "`kanso classify` name one",
        )
    problems = check_params(item, ref.params.model_dump(), hyp, ws.config.research.folds)
    if problems:
        raise ValidationError("; ".join(f"objective.params.{problem}" for problem in problems))


def _check_guarded(hyp: Hypothesis, objective: ObjectiveRef) -> None:
    """Every card gate the objective requires is carried.

    The toolbox says which, in each gate's `required_for`: `edge_per_trade` guards the
    contributions, because a contribution moves toward zero as losing trades are dropped and
    a card that trades less at a worse loss per trade is kept under one; `forecast_calibration`
    guards the skill of a quantile and of a probability, which rewards a forecaster that reads
    its own law wrongly unless its calibration is checked. Whether it runs is not a decision;
    the values it runs at are, and either list may carry it. A gate that is `required_for` an
    objective declares `together`, so wherever it is named it was already held to every
    parameter it declares.
    """
    named = {ref.id for ref in hyp.card_gates}
    missing = [gate for gate in required_card_gates(objective.id) if gate not in named]
    if not missing:
        return
    items = criteria_catalogue()
    gate = missing[0]
    ranges = items[gate].ranges
    params = ", ".join(
        f"{name}: <{ranges[name][0]}..{ranges[name][1]}>" if name in ranges else f"{name}: …"
        for name in items[gate].params
    )
    why = (
        "whose skill rewards a forecaster that reads its own law wrongly unless its calibration "
        "is checked"
        if hyp.forecast is not None
        else "which rewards trading less once every trade loses"
    )
    raise ValidationError(
        "; ".join(
            f"constraints: {one} is required of a hypothesis scored on {objective.id}, {why}"
            for one in missing
        ),
        remedy=f"add `{{id: {gate}, params: {{{params}}}}}` to required_constraints or "
        "constraints, the values yours, then `kanso hyp validate` the file again",
    )


def _check_construct(ws: Workspace, hyp: Hypothesis, ref: ConstructRef) -> str:
    """The construct's objective mode, once it exists, its params fit and its host is right.

    The parameters are checked by asking the construct rather than against a copy of its
    declarations kept here, so this command and the harness the runner builds refuse the
    same classification in the same words: a parameter the construct does not declare, or a
    value outside its set, is refused where the file is judged rather than inside the first
    card of a run.
    """
    construct = construct_catalogue(ws).get(ref.id)
    construct.check_params(ref.params)
    needs = construct.needs_host
    if needs == "none":
        if ref.host is not None:
            raise ValidationError(
                f"construct.host: {ref.id} is a strategy of its own and attaches to nothing, "
                f"but names {ref.host!r}"
            )
    elif ref.host is None:
        raise ValidationError(
            f"construct.host: {ref.id} attaches to a {needs}, so it names the host it attaches to",
            remedy=f"set construct.host to a certified strategy, or classify onto a {PORTFOLIO}",
        )
    elif needs == PORTFOLIO:
        if ref.host != PORTFOLIO:
            raise ValidationError(
                f"construct.host: {ref.id} attaches to the book, so its host is {PORTFOLIO!r}, "
                f"not {ref.host!r}"
            )
    else:
        _check_host_strategy(ws, hyp, ref.id, ref.host)
    return str(construct.objective_mode)


def _check_host_strategy(ws: Workspace, hyp: Hypothesis, construct_id: str, host: str) -> None:
    """The host names a composed strategy, which is what a certified hypothesis becomes."""
    path = ws.path(STRATEGIES, host, STRATEGY_FILE)
    if not path.is_file():
        raise ValidationError(
            f"construct.host: {host!r} is not a certified strategy of this workspace; "
            f"a {construct_id} attaches to one",
            remedy="certify and compose the host sleeve first, or name another host",
        )
    strategy = load_yaml(StrategyFile, path)
    if strategy.id != host:
        raise ValidationError(
            f"construct.host: {path} declares the strategy {strategy.id!r}, not {host!r}"
        )
    _check_host_pairing(ws, hyp, construct_id, host, strategy)


def _check_host_pairing(
    ws: Workspace, hyp: Hypothesis, construct_id: str, host: str, strategy: StrategyFile
) -> None:
    """What an attached construct must agree with its host on: the grain, the warmup, the
    book policy, the period target, the size the host's bars are read at and the sizing rule.

    A filter or an exit rule is consulted on the host's grain and has no clock of its own,
    so its resolution is the host's — and, over a host that reads bars beside ticks, its
    `bar_resolution` with it. A card of an attached construct runs the host sleeve
    underneath it, warmed as this file says, so the warmup has to be the host's own or the
    host is measured cold — or warm — under a construct that never asked for that; the
    book policy and the period target likewise, since a construct's cards run under this
    file's policy and target and its version is deployed under the sleeve's; and
    `bar_resolution` too, since the host's bars are read at the size this file states, and a
    host certified on one size would be handed another, bars of no size, or bars it never read
    (`_host_bars`). So an overlay
    with a bar clock of its own is refused over a host that reads bars beside ticks: a file
    at a bar-size resolution states no `bar_resolution`, so its cards would hand the host
    bars of no size, and the one way off is the host's own resolution and size. A
    budgeted overlay attaches to a budgeted host and an unbudgeted one to an unbudgeted
    host, because the overlay's book is the host's budget and its own together; and that
    book has to fit the ceilings the overlay's own file declares, since an overlay card
    funds the venue and configures the host with them. Read from the host sleeve's
    hypothesis file where the workspace holds one.
    """
    latest = strategy.latest()
    path = hypothesis_file(ws, latest.sleeve.hyp_id)
    if not path.is_file():
        return
    host_hyp = load_yaml(Hypothesis, path)
    label = f"{host}@{latest.version}"
    if hyp.warmup != host_hyp.warmup:
        theirs = host_hyp.warmup.sessions if host_hyp.warmup else 0
        raise ValidationError(
            f"warmup: {label} warms on {theirs} session(s) before its window and this file "
            f"declares {hyp.warmup.sessions if hyp.warmup else 0}; a construct runs its host "
            "underneath it, and the host warms as the construct's own file says",
            remedy=(
                f"drop warmup to match {path}"
                if host_hyp.warmup is None
                else f"set warmup to {{sessions: {theirs}}} to match {path}"
            ),
        )
    if hyp.book != host_hyp.book:
        host_book = "none" if host_hyp.book is None else _book_text(host_hyp.book)
        raise ValidationError(
            f"book: {label} runs under a book policy of {host_book} and this file declares "
            f"{'none' if hyp.book is None else _book_text(hyp.book)}; a construct's cards run "
            "its host under this file's policy, and its version is deployed under the host's",
            remedy=(
                f"drop book to match {path}"
                if host_hyp.book is None
                else f"set book to {host_book} to match {path}"
            ),
        )
    if hyp.period_target != host_hyp.period_target:
        host_target = (
            "none" if host_hyp.period_target is None else _target_text(host_hyp.period_target)
        )
        raise ValidationError(
            f"period_target: {label} runs under a period target of {host_target} and this "
            f"file declares "
            f"{'none' if hyp.period_target is None else _target_text(hyp.period_target)}; a "
            "construct's cards run its host under this file's target, and its version is "
            "deployed under the host's",
            remedy=(
                f"drop period_target to match {path}"
                if host_hyp.period_target is None
                else f"set period_target to the host's, {host_target}, to match {path}"
            ),
        )
    if construct_id in SIZELESS and hyp.resolution != host_hyp.resolution:
        raise ValidationError(
            f"resolution: {hyp.resolution} is not the host's {host_hyp.resolution}; a "
            f"{construct_id} is consulted on the host's grain, and only an overlay has a "
            "clock of its own",
            remedy=(
                f"set resolution to {host_hyp.resolution} and bar_resolution to "
                f"{host_hyp.bar_resolution}, requiring bar{_host_kind(host_hyp, ASKING_MORE)}"
                if host_hyp.bar_resolution is not None
                else f"set resolution to {host_hyp.resolution}, or attach as an overlay"
                if hyp.bar_resolution is None
                else _host_bars(host_hyp, hyp, path, regrain=True)[1]
            ),
        )
    if host_hyp.bar_resolution is not None and is_duration(hyp.resolution):
        raise ValidationError(
            f"resolution: {hyp.resolution} is a bar clock of this {construct_id}'s own, and "
            f"{label} reads its bars beside its {host_hyp.resolution} grain at "
            f"{host_hyp.bar_resolution}; a construct's cards run its host reading bars at the "
            "size this file states, and a file at a bar-size resolution states none",
            remedy=f"set resolution to {host_hyp.resolution} and bar_resolution to "
            f"{host_hyp.bar_resolution}, requiring bar{_host_kind(host_hyp, ASKING_MORE)}, "
            f"to match {path}",
        )
    if hyp.bar_resolution != host_hyp.bar_resolution:
        reason, remedy = _host_bars(host_hyp, hyp, path)
        raise ValidationError(f"bar_resolution: {label} {reason}", remedy=remedy)
    if construct_id != OVERLAY:
        return
    if hyp.sizing is not None and host_hyp.sizing is None:
        raise ValidationError(
            f"sizing: {label} was composed without a sizing rule, so its budget is unknown; "
            "a budgeted construct attaches to a budgeted host",
            remedy=f"add sizing to {path}, certify and compose it again, then re-pin this file",
        )
    if hyp.sizing is None and host_hyp.sizing is not None:
        raise ValidationError(
            f"sizing: {label} sizes to a budget of {host_hyp.sizing.budget:g}, and a construct "
            "attached to a budgeted host declares its own",
            remedy="add sizing to this file",
        )
    if hyp.sizing is None or host_hyp.sizing is None:
        return
    capital, source = _capital(ws, hyp)
    limits = hyp.limits()
    together = host_hyp.sizing.budget + hyp.sizing.budget
    funded = capital * limits.max_leverage
    if funded < together:
        raise ValidationError(
            f"sizing.budget: {hyp.sizing.budget:g} on an overlay is funded by its host's book, "
            f"and {capital:g} capital{source} x {limits.max_leverage:g} leverage is {funded:g}, "
            f"less than the host's {host_hyp.sizing.budget:g} budget and this one together",
            remedy=f"set capital to at least {together:g}, raise risk_limits.max_leverage, "
            "or lower sizing.budget",
        )
    ceiling = capital * limits.max_position_pct / PERCENT
    if ceiling < host_hyp.sizing.budget:
        raise ValidationError(
            f"risk_limits.max_position_pct: {limits.max_position_pct:g}% of the {capital:g} "
            f"book is {ceiling:g}, and the host's {host_hyp.sizing.budget:g} budget is one "
            "instrument",
            remedy=f"set max_position_pct to at least "
            f"{host_hyp.sizing.budget / capital * PERCENT:g}",
        )


def _host_bars(
    host_hyp: Hypothesis, hyp: Hypothesis, path: Path, *, regrain: bool = False
) -> tuple[str, str]:
    """Why this file's `bar_resolution` does not pair it with its host, and the remedy that does.

    A host that states `bar_resolution` reads its bars at that size, and a construct's cards run
    it reading them at the size the construct's own file states. One that states none reads them
    at its own resolution where that is a bar size, and, at `tick`, `quote` or `trade`, reads no
    bars at all, since the schema requires the key wherever `bar` is required there. A construct
    that states one is at such a resolution and requires `bar`, and dropping the key alone would
    leave that requirement at no size, which the schema refuses. So over a host reading none it
    drops the bars with the size — and a name it asked for bars alone, since a name left asking
    for nothing is refused too, and with no remedy — and over a bar-size host it takes the
    host's resolution and drops the key, reading bars at the host's size on the host's own
    clock. Only an overlay states a size over a bar-size host here, since a filter or an exit
    stating one is off the host's grain and refused on it first, and the overlay's card would
    hand the host the overlay's own tick, quote or trade clock as a bar grain beside the host's,
    at which no bar can be subscribed, whatever size it states. `regrain` is that grain
    refusal's: its one remedy takes the host's resolution as well — and, at `quote` or `trade`,
    requires that kind, since a file at either resolution requires it and asks some instrument
    for it, which a file off that grain need not have done.
    """
    stated = hyp.bar_resolution or "none"
    size = host_hyp.bar_resolution
    runs = (
        f"and this file declares {stated}; a construct runs its host underneath it, and the host "
        "reads its bars at the size the construct's own file states"
    )
    if size is not None:
        return f"reads its bars at {size} {runs}", (
            f"set bar_resolution to {size} to match {path}, requiring bar at resolution "
            f"{host_hyp.resolution}"
        )
    if is_duration(host_hyp.resolution):
        return (
            f"states none, reading its bars at its own resolution, {host_hyp.resolution}, and "
            f"this file declares {stated}; an overlay's card hands its host this file's "
            f"{hyp.resolution} clock as a bar grain beside its own, at which no bar can be "
            "subscribed"
        ), f"set resolution to {host_hyp.resolution} and drop bar_resolution, to match {path}"
    grain = f"set resolution to {host_hyp.resolution}, " if regrain else ""
    kind = _host_kind(host_hyp, "left") if regrain else ""
    return f"reads no bars beside its {host_hyp.resolution} grain {runs}", (
        f"{grain}drop bar_resolution, and bar from data_requirements and from every "
        "data_by_instrument entry, an entry that asked for bar alone dropped with its name from "
        f"the universe{kind}, to match {path}"
    )


def _host_kind(host_hyp: Hypothesis, entries: str) -> str:
    """The clause a remedy taking a host's `quote` or `trade` resolution adds: that kind required.

    A file at either resolution requires that kind and asks some instrument for it, which a
    file off that grain need not have done, so a remedy that hands it the host's resolution
    names the requirement too, in `data_requirements` and in every `data_by_instrument` entry
    `entries` qualifies; at `tick` there is no one kind to name, and none is added.
    """
    if host_hyp.resolution not in ("quote", "trade"):
        return ""
    return (
        f", and require {host_hyp.resolution} in data_requirements and in every "
        f"data_by_instrument entry {entries}"
    )


def _book_text(book: Book) -> str:
    """A book policy as the file would spell it, for a refusal naming the host's."""
    fields = book.model_dump(exclude_none=True)
    return "{" + ", ".join(f"{name}: {value}" for name, value in fields.items()) + "}"


def _target_text(target: PeriodTarget) -> str:
    """A period target as the file would spell it, for a refusal naming the host's."""
    return (
        f'{{period: {target.period}, opens: "{target.opens}", tz: {target.tz}, '
        f"target_bp: {target.target_bp:g}, of: {target.of}}}"
    )


def _check_objective(ws: Workspace, hyp: Hypothesis, ref: ObjectiveRef, mode: str) -> None:
    item = criteria_catalogue().get(ref.id)
    if item is None or item.kind != "objective":
        raise ValidationError(
            f"objective.id: {ref.id!r} is not an objective in the toolbox",
            remedy="run `kanso classify` to have one chosen, or name one the toolbox holds",
        )
    applicable = [found for _, found in applicable_objectives(hyp, mode)]
    if ref.id not in applicable:
        raise ValidationError(
            f"objective.id: {ref.id!r} does not apply to this hypothesis; the applicable "
            f"{mode} objectives are {', '.join(sorted(applicable))}",
            remedy=_objective_remedy(hyp, ref, mode, applicable),
        )
    problems = check_params(item, ref.params.model_dump(), hyp, ws.config.research.folds)
    if problems:
        raise ValidationError("; ".join(f"objective.params.{problem}" for problem in problems))
    if hyp.benchmark is not None and not measures_benchmark(hyp):
        raise ValidationError(
            f"benchmark: declared, and {ref.id} measures nothing against it; a {mode} "
            "objective is measured against the host's run, and only a sleeve or an alpha "
            "against a hold of its first leg",
            remedy="remove benchmark from this file; the construct is measured against its host",
        )


def _objective_remedy(hyp: Hypothesis, ref: ObjectiveRef, mode: str, applicable: list[str]) -> str:
    """What to write when an objective does not apply, naming `benchmark` when it moved the grid.

    Adding or removing the key on a classified file changes which absolute Sharpe applies,
    so the objective id has to move in the same edit; the parameters do not.
    """
    toggled = hyp.model_copy(
        update={"benchmark": None if hyp.benchmark else Benchmark(hold="first_leg")}
    )
    if ref.id in (found for _, found in applicable_objectives(toggled, mode)):
        if hyp.benchmark is not None:
            return f"set objective.id to {applicable[0]}, or remove benchmark"
        return f"declare `benchmark: {{hold: first_leg}}`, or set objective.id to {applicable[0]}"
    return (
        "name one of the applicable objectives, or clear construct, objective and "
        "constraints and run `kanso classify`"
    )


def _check_constraints(
    ws: Workspace, hyp: Hypothesis, constraints: Sequence[ConstraintRef], where: str = "constraints"
) -> None:
    """Every named gate is a card-stage gate of the toolbox that judges this hypothesis, and
    its parameters fit: a forecast's gate claims forecasts in its library file, and a gate
    that claims forecasts alone constrains no hypothesis that trades (`forecast_refusal`).

    `where` names the list being checked, because a hypothesis has two: `constraints`,
    which classification writes, and `required_constraints`, which only the operator does.
    The rules are the same for both and the complaint has to say which list it is about.
    """
    items = criteria_catalogue()
    folds = ws.config.research.folds
    problems: list[str] = []
    for constraint in constraints:
        item = items.get(constraint.id)
        if item is None or item.kind != "gate":
            problems.append(f"{where}.{constraint.id}: is not a gate in the toolbox")
        elif item.stage != CARD_STAGE:
            problems.append(
                f"{where}.{constraint.id}: runs at the {item.stage} stage, and a "
                f"hypothesis constrains only the {CARD_STAGE} stage"
            )
        elif (why := forecast_refusal(item, hyp)) is not None:
            problems.append(
                f"{where}.{constraint.id}: {why}, so no card of this hypothesis is held to it"
            )
        else:
            problems.extend(
                f"{where}.{constraint.id}.{problem}"
                for problem in check_params(item, constraint.params, hyp, folds)
            )
    if problems:
        raise ValidationError("; ".join(problems))
