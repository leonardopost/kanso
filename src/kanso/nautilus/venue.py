"""One simulated venue per venue a hypothesis trades, and a cost model on none of them.

A hypothesis names its universe as fully qualified instrument ids, so the venues it
trades are read off the universe rather than declared twice. Each of them becomes one
engine venue configuration carrying the resolved venue model's account type and account
currency, netting, bar execution, the hypothesis's leverage ceiling, the fill model its
`limit_fill` names, and a starting balance of the run's capital. `venue_config` is the one
place such a configuration is built: a card's venues come from it through `venue_configs`,
and a stage's from it through `kanso.nautilus.node.venues_for`, so the two paths cannot
disagree about a field a version was certified under.

**The simulated venue is deliberately cost-neutral.** No fee model is configured, and the
fill model slips nothing, because kanso deducts commission, slippage and the spread exactly
once, in the runner's extraction — the spread where the price does not already carry it: a
fill the venue struck at the touch of a quote, or against a level-two book, is charged no
half-spread and no slippage in basis points (`kanso.nautilus.costs.at_touch`). A latency
model is configured only when the venue model states `latency_ms`, and it charges nothing:
it delays every order command — insert, update and cancel alike — by that long before the
simulated book acts on it, so a resting
order that a print would have filled in the meantime is not there yet, and a cancel sent
too late finds the order already filled. Zero, the default, configures no model at all, so
a venue model that states no latency is built exactly as it was before the key existed. One
application means one number:
the same cost arithmetic produces the figure on a card, the figure a certification gate
reads and the figure a replay or a broker-paper session is compared against, and a cost
model's charges can be re-applied to recorded fills without re-running anything. A venue
that also charged would double-count, and the two counts would disagree the moment either
changed.

**The one thing the venue is told is when a resting limit fills.** The fill model decides
nothing else here: its slippage probability is zero, and its limit probability is exactly
one or exactly zero, so it never draws a random number and the same request fills the same
way every time. `touch` is the engine's own default, probability one: a resting limit fills
the moment the market reaches its price. `through` is probability zero: a limit whose price
the market only reached stays on the book, and fills once a print or a quote goes beyond it.
Under either rule a point that goes beyond a resting limit — a quote, or a print from the
side that can trade with it — fills all that is left of it, whatever the size of that point,
which is the engine's assumption and not a measurement; of several orders it goes beyond, it
fills the best-priced so and nothing of one resting at a worse price. A point at a price that
fills the orders resting there credits each of them its whole size. `liquidity_consumption`
stays at the engine's default, off: on a top-of-book venue it remembers what it credited at a
price until the size shown there changes, so a second print of the same size at the order's
price fills nothing, and a market order against a level it has consumed is neither filled
nor rejected (`kanso.nautilus.facts`). Under `print_through` and `print_through_whole` the fill
model is kanso's own, `kanso.nautilus.tape.PrintThrough`, with the `Tape` module both venues
load: it fills a resting limit only from later lit prints — one strictly through its price by
that print's own size, or all that is left of it, and one at its price past the size the quote
showed ahead of it — and a taker from the last quote, less what earlier takers took from it,
and decides nothing else either: its limit probability is one and it draws nothing. The
engine's own `queue_position` stays off on the top-of-book venue under every rule. Both code paths
build their fill model from this one configuration, so a card and a stage apply the same rule
to which orders filled. Under `touch` and `through` they can still part where a command lands,
for any instrument on any venue and at any latency, zero included: the research engine then
matches every resting order again against its book as it stands — a quote, or a print, which
stands as both sides of the book until the next quote — while the node's venue matches an
instrument's orders again only at its next point, so a point at or through a resting order's
price can fill it on the research path alone. Under the print rules a resting order is
credited only in a print's own match and a taker is decided from the quote in force alone, so
neither that second match nor the bid and ask the two engines then hold apart moves a fill
(`kanso.nautilus.tape`); a sleeve's cancel can still part them, and a few tapes measured part
them otherwise, not traced.

Every venue account is funded with the whole run capital, because the engine keeps one
account per venue and has no cross-venue book. What bounds exposure across venues is what
the sleeve sizes to. An unsized sleeve sizes against `max_position_pct` per instrument and
`max_leverage` gross over every position it holds, both of the smaller of the capital and
its balance. A sized one does not unless its rule states `cap: room`: under `sizing:
full_book` without it every entry is the whole budget whatever the balance, and nothing at
run time holds it to either ceiling — `kanso hyp validate` holds the budget to both on the
capital, once, and in a shared book the book's room can cut it; under `cap: room` each entry
is the smaller of the budget and the unsized sleeve's room. The venue balance only has to be
large enough not to reject an
order the sleeve already allowed; on a margin account the venue rejects none for want of
it (`kanso.nautilus.facts`).

Engine facts this module relies on (nautilus_trader 1.231.0): `BacktestVenueConfig` is
the declarative form of `BacktestEngine.add_venue`, and `BacktestNode` translates one
into the other with `get_oms_type`, `get_account_type`, `get_base_currency`,
`get_starting_balances` and `get_fill_model`, the last building a `FillModel` from an
`ImportableFillModelConfig` through `FillModelFactory`; `starting_balances` entries are
strings parsed by `Money.from_str`, which requires the amount to carry the currency's own
precision; `Currency.from_str` never refuses a code — an unknown one is minted as a crypto
currency at precision 8 — so whether a code is registered is asked of `Currency.is_fiat`
and `Currency.is_crypto` instead, and a registered crypto currency such as USDT funds at
the precision the engine registered it with; `fee_model` left unset means the exchange
charges nothing beyond an instrument's own maker and taker rates, which kanso's resolved
instruments leave at zero;
`latency_model` is an `ImportableLatencyModelConfig` that `get_latency_model` builds into
a `LatencyModel`, whose `base_latency_nanos` is added to every command's timestamp before
the exchange processes it from its in-flight queue, and left unset it means no delay;
`FillModel.is_limit_filled` and `is_slipped` answer a probability of exactly zero
or one without drawing, and the matching engine asks the first of them only for a MAKER
order whose price the market reached exactly (`kanso.nautilus.facts` measures which
market state counts as reaching it); `default_leverage` is a `Decimal` and is meaningless
on a cash account, which cannot borrow.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from nautilus_trader.backtest.config import ImportableLatencyModelConfig
from nautilus_trader.config import BacktestVenueConfig, ImportableFillModelConfig
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.objects import Currency, Money

from kanso.errors import ValidationError
from kanso.nautilus.strategy import BOOK
from kanso.schemas import Hypothesis, LimitFill, VenueModel

__all__ = [
    "LIMIT_FILL",
    "NETTING",
    "PRINT_SIZE",
    "fill_model",
    "known_currency",
    "latency_model",
    "starting_balance",
    "venue_config",
    "venue_configs",
    "venues_of",
]

NETTING: Final = "NETTING"
"""The order management model: one net position per instrument, which is what a
hypothesis's risk limits and the sleeve's own exposure arithmetic are expressed in."""

CASH_LEVERAGE: Final = 1.0
"""A cash account cannot borrow, so its leverage is one whatever the hypothesis asks."""

LIMIT_FILL: Final[dict[str, float]] = {"touch": 1.0, "through": 0.0}
"""The engine's `prob_fill_on_limit` for each rule a venue model can state: whether a
resting limit the market reached, and went no further than, fills."""

FILL_MODEL: Final = "nautilus_trader.backtest.models:FillModel"
FILL_MODEL_CONFIG: Final = "nautilus_trader.backtest.config:FillModelConfig"
"""The engine's own fill model and its configuration, by the paths its factory resolves."""

PRINT_SIZE: Final[dict[str, str]] = {"print_through": "print", "print_through_whole": "whole"}
"""The two print rules, and how much of a resting limit a print through it fills."""

TAPE_MODEL: Final = "kanso.nautilus.tape:PrintThrough"
TAPE_MODEL_CONFIG: Final = "kanso.nautilus.tape:PrintThroughConfig"
"""kanso's own fill model under the print rules, and its configuration (`kanso.nautilus.tape`)."""

_ACCOUNT_TYPES: Final[dict[str, str]] = {"margin": "MARGIN", "cash": "CASH"}


def venues_of(universe: Sequence[str]) -> tuple[str, ...]:
    """The distinct venues a universe trades, sorted, read off its instrument ids."""
    venues: set[str] = set()
    for identifier in universe:
        try:
            venues.add(InstrumentId.from_str(identifier).venue.value)
        except ValueError as exc:
            raise ValidationError(
                f"universe: {identifier!r} is not a qualified instrument id, so the venue it "
                f"trades cannot be read from it: {exc}",
                remedy="write universe ids as SYMBOL.VENUE, for example AAPL.XNAS",
            ) from None
    return tuple(sorted(venues))


def fill_model(limit_fill: LimitFill) -> ImportableFillModelConfig:
    """The fill model a venue is configured with: when a resting limit fills, and nothing
    else — it slips no order, because slippage is the runner's to charge. Under a print rule
    it is kanso's own, which fills a resting limit only from the lit prints that reach it past
    the size ahead of it and a taker from the last quote; under `touch` and `through`, the
    engine's."""
    if limit_fill in PRINT_SIZE:
        return ImportableFillModelConfig(
            fill_model_path=TAPE_MODEL,
            config_path=TAPE_MODEL_CONFIG,
            config={
                "prob_fill_on_limit": 1.0,
                "prob_slippage": 0.0,
                "size": PRINT_SIZE[limit_fill],
            },
        )
    return ImportableFillModelConfig(
        fill_model_path=FILL_MODEL,
        config_path=FILL_MODEL_CONFIG,
        config={"prob_fill_on_limit": LIMIT_FILL[limit_fill], "prob_slippage": 0.0},
    )


LATENCY_MODEL: Final = "nautilus_trader.backtest.models:LatencyModel"
LATENCY_MODEL_CONFIG: Final = "nautilus_trader.backtest.config:LatencyModelConfig"
NS_PER_MS: Final = 1_000_000


def latency_model(latency_ms: float) -> ImportableLatencyModelConfig | None:
    """The latency model a venue is configured with: `latency_ms` on every order command,
    and none at all — not a model of zero — when the venue model states no latency."""
    if latency_ms <= 0:
        return None
    return ImportableLatencyModelConfig(
        latency_model_path=LATENCY_MODEL,
        config_path=LATENCY_MODEL_CONFIG,
        config={
            "base_latency_nanos": int(round(latency_ms * NS_PER_MS)),
            "insert_latency_nanos": 0,
            "update_latency_nanos": 0,
            "cancel_latency_nanos": 0,
        },
    )


def known_currency(code: str) -> None:
    """Refuse an account currency the engine does not register.

    Engine fact (nautilus_trader 1.231.0): `Currency.from_str("FOOBAR")` raises nothing and
    hands back a currency it has just minted, `Currency(code='FOOBAR', precision=8,
    currency_type=CRYPTO)`, so an account funded in a misspelt code would be funded at a
    precision nobody chose and every figure on its cards would read in a currency that does
    not exist. `Currency.is_fiat` and `Currency.is_crypto` answer for the codes registered
    at the moment they are asked — `USD` is fiat, `USDT` is crypto, `FOOBAR` and `usdt` are
    neither — so a code is admitted here only when one of them holds. A code `from_str` has
    already minted in this process answers as crypto from then on, which is why this check
    runs before any venue is funded, ahead of `from_str` on every path that reaches one.
    """
    if Currency.is_fiat(code) or Currency.is_crypto(code):
        return
    raise ValidationError(
        f"currency: {code!r} is not a code the engine registers, as fiat or as crypto",
        remedy=(
            "set [research] currency in kanso.toml or venues.<MIC>.currency in "
            "portfolio.yaml to a code the engine registers"
        ),
    )


def starting_balance(capital: float, currency: str) -> str:
    """The run's capital as the amount-and-currency string a venue is funded with.

    The currency is checked against the engine's register first, because `Currency.from_str`
    would mint an unknown code rather than raise; what the clause below catches is the
    engine refusing the amount itself, above `MONEY_MAX` or not a number.
    """
    known_currency(currency)
    try:
        return str(Money(capital, Currency.from_str(currency)))
    except (ValueError, OverflowError) as exc:
        raise ValidationError(
            f"capital: {capital} is not an amount of {currency} the engine can fund an "
            f"account with: {exc}"
        ) from None


def venue_configs(
    hyp: Hypothesis,
    venue_model: Mapping[str, object] | VenueModel,
    capital: float,
) -> list[BacktestVenueConfig]:
    """One cost-neutral engine venue per venue in the hypothesis's universe.

    The account type, the currency, the limit-fill rule and the latency come from the
    resolved venue model, the leverage ceiling from the hypothesis's risk limits, and the
    starting balance from the run's capital. The model's charges are deliberately not translated
    into a fee model: the runner applies them once, to the fills, after the backtest. A
    hypothesis that requires `book` gets a level-two book kept from the deltas it loads,
    with `queue_position` on, so a resting order that joins a level waits for the size the
    book showed ahead of it; every other hypothesis gets the top-of-book venue it always had.
    """
    model = (
        venue_model
        if isinstance(venue_model, VenueModel)
        else VenueModel.model_validate(dict(venue_model))
    )
    if capital <= 0:
        raise ValidationError(f"capital: {capital} is not an amount to fund a venue with")
    return [
        venue_config(
            venue,
            model,
            capital,
            hyp.risk_limits.max_leverage,
            book=BOOK in hyp.data_requirements,
        )
        for venue in venues_of(hyp.universe)
    ]


def venue_config(
    venue: str, model: VenueModel, capital: float, leverage: float, *, book: bool
) -> BacktestVenueConfig:
    """The one venue configuration both code paths are built from.

    A card's venue and a stage's are this function's answer and nothing else's, so the two
    cannot disagree about a field: the account type and currency, the starting balance,
    the leverage ceiling — `leverage` on a margin account, one on a cash account, which
    cannot borrow — bar and trade execution, the book type and queue position `book` asks
    for, the fill model the model's `limit_fill` names, the fee model left unset — so the
    exchange charges the instruments' zero rates — and the latency model its `latency_ms`
    states.
    """
    return BacktestVenueConfig(
        name=venue,
        oms_type=NETTING,
        account_type=_ACCOUNT_TYPES[model.account],
        starting_balances=[starting_balance(capital, model.currency)],
        base_currency=model.currency,
        default_leverage=CASH_LEVERAGE if model.account == "cash" else leverage,
        bar_execution=True,
        book_type="L2_MBP" if book else "L1_MBP",
        trade_execution=True,
        queue_position=book,
        fill_model=fill_model(model.costs.limit_fill),
        fee_model=None,
        latency_model=latency_model(model.costs.latency_ms),
    )
