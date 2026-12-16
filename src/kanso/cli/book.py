"""`kanso book`: a sleeve book's research — one card struck from its members' bests.

A sleeve book (`docs/constructs.md`, `sleeve_book`) holds a fixed share of each member's
research best and runs no code of its own, so no lane researches it. `card` is its research:
it reads each member's best and the measurement that card kept, strikes the weights by the
book's rule, judges the combined research run by the book's constraints, scores it and writes
it as the only card of a closed run. `show` prints the composition of the book's best card:
which bytes of which member it holds, read from which run, at which weight.

A card that does not keep is not an error and does not exit like one: the card is written, a
trial of the book, and the command exits 0 saying `discard`. The refusals that exit 2 are of
the act — a book not classified, a member with no best or no measurement, members whose
measurements cannot be combined — and name the member and what to do about it.
"""

from __future__ import annotations

from typing import Annotated, Any, cast

import typer

from kanso.cli.commands import declares
from kanso.cli.context import JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent, verdict
from kanso.errors import PreconditionError
from kanso.hyp import Registration
from kanso.hyp import show as registration_of
from kanso.research.book import card as card_book
from kanso.research.book import composition_of, is_book
from kanso.schemas import BookComposition, Hypothesis, parse_yaml
from kanso.workspace import Workspace

app = typer.Typer(
    help="A sleeve book's research: a card struck from its members.", no_args_is_help=True
)

IdArgument = Annotated[str, typer.Argument(metavar="ID", help="The sleeve book's id.")]

MARK, GATE = 6, 26
"""The widths of the verdict column and the gate-id column, as `kanso cert` prints them."""


@app.command("card")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def card_command(ctx: typer.Context, book_id: IdArgument, as_json: JsonOption = False) -> None:
    """Strike, judge and record one card of a book from its members' research bests."""
    emit(as_json or global_json(ctx), lambda: _card(open_workspace(ctx), book_id))


@app.command("show")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=True)
def show_command(ctx: typer.Context, book_id: IdArgument, as_json: JsonOption = False) -> None:
    """Print the composition of the book's best card: its members' bytes and weights."""
    emit(as_json or global_json(ctx), lambda: _show(open_workspace(ctx), book_id))


def _card(ws: Workspace, book_id: str) -> Report:
    with store(ws) as opened:
        made = card_book(ws, opened, book_id)
    card = made.card
    data: dict[str, Any] = {
        "id": book_id,
        "card": card.model_dump(mode="json"),
        "composition": made.composition.model_dump(mode="json", by_alias=True),
        "composition_sha": made.composition_sha,
        "trials": made.trials,
        "prior_trials": made.prior_trials,
    }
    lines = [
        field("card", f"{book_id} · {card.sha7} · {card.status}"),
        field("metric", f"{card.metric:.4f} ± {card.metric_se:.4f}"),
        field("weighting", made.composition.weighting),
        *_members(made.composition),
        field("trades", str(card.n_trades)),
        field("trials", f"{made.trials} · prior {made.prior_trials}"),
        field("gates", str(len(card.gate_results))),
        *(indent(verdict(gate, MARK, GATE)) for gate in card.gate_results),
        field(
            "next",
            f"kanso cert run {book_id}" if card.status == "keep" else f"kanso book show {book_id}",
        ),
    ]
    return Report(data=data, lines=tuple(lines))


def _show(ws: Workspace, book_id: str) -> Report:
    with store(ws) as opened:
        registration = cast("Registration", registration_of(ws, opened, book_id))
        pin = registration.hypothesis_sha
        hyp = (
            None
            if pin is None
            else parse_yaml(Hypothesis, opened.get_blob(pin).decode("utf-8"), f"{book_id} pin")
        )
        if hyp is None or not is_book(hyp):
            raise PreconditionError(
                f"{book_id} is not a sleeve book, so it has no composition to show",
                remedy=f"`kanso research show {book_id}` shows a hypothesis's cards",
            )
        best = registration.best_sha
        composition = None if best is None else composition_of(opened, best)
    data: dict[str, Any] = {
        "id": book_id,
        "members": list(hyp.members or ()),
        "best_sha": best,
        "best_metric": registration.best_metric,
        "composition": None
        if composition is None
        else composition.model_dump(mode="json", by_alias=True),
    }
    lines = [field("book", f"{book_id} · {registration.status} · {len(hyp.members or ())} members")]
    if composition is None:
        lines += [field("best", "none yet"), field("next", f"kanso book card {book_id}")]
    else:
        lines += [
            field("best", f"{cast('str', best)[:7]} · {registration.best_metric:.4f}"),
            field("weighting", composition.weighting),
            *_members(composition),
            field("next", f"kanso cert run {book_id}"),
        ]
    return Report(data=data, lines=tuple(lines))


def _members(composition: BookComposition) -> list[str]:
    """One line per member: its weight, its bytes and the snapshot its run pinned."""
    return [
        indent(
            f"{member.hyp_id:<{GATE}}{member.weight:>7.4f}  {member.strategy_sha[:7]}  "
            f"snapshot {member.snapshot_id[:7]}"
        )
        for member in composition.members
    ]
