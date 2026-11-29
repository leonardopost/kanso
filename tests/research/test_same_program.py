"""A card whose file is a program already run is judged on its stored run, and only then.

The claim is that such a card is the card a replay would have made, so the tests set the two
side by side: the same bytes carded with a replay in one workspace and from the store in
another give the same row, the same measurement blob, the same signature and the same trial,
and differ in the wall and the memory the card cost and in the event that says why. Every
way the claim could fail is a way the card is replayed instead: bytes that trade differently,
a file that can read its own text, another runner, another reading, a measurement that does
not come back to the byte.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from kanso.data import manifest, snapshot
from kanso.nautilus import backtest
from kanso.research import loop, records
from kanso.schemas import Card, RunRecord
from kanso.state import StateStore
from kanso.workspace import Workspace, find

from .conftest import DOCUMENT, FLAT, REVERTING, WEAK, classify
from .mocked import tuned
from .test_rerun import RESPELT


def edit(ws: Workspace, run: RunRecord, source: bytes) -> None:
    (ws.root / run.dir / "strategy.py").write_bytes(source)


def card(ws: Workspace, store: StateStore, hyp_id: str, run: RunRecord, source: bytes) -> Card:
    """One card of `source`, whatever its status: a redundant one is recorded and refused."""
    edit(ws, run, source)
    try:
        return loop.card(ws, store, hyp_id, "a card")
    except loop.RedundantError:
        return records.cards_of(store, hyp_id)[-1]


def replays(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """Count the cards a child is started for, by the strategy each was asked to run."""
    started: list[bytes] = []
    real = backtest.run_subprocess

    def counted(request: backtest.RunRequest, *args: object) -> backtest.RunResult:
        started.append(request.strategy_source)
        return real(request, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(loop.backtest, "run_subprocess", counted)
    return started


def flat(ws: Workspace, hyp_id: str) -> None:
    """Put the flat file back as the workspace's, which a keep rewrote with its champion, so
    a run begun from the workspace begins from a baseline that trades nothing."""
    ws.path("hypotheses", hyp_id, "strategy.py").write_bytes(FLAT)


def vouched(store: StateStore, sha: str) -> list[str]:
    """The runners recorded for the cards of these bytes that were replayed."""
    rows = store.connection.execute(
        "SELECT measured_by.runner FROM measured_by JOIN cards USING (card_id)"
        " WHERE cards.strategy_sha = ? ORDER BY card_id",
        (sha,),
    ).fetchall()
    return [str(row["runner"]) for row in rows]


def same_program_events(store: StateStore, hyp_id: str) -> list[dict[str, object]]:
    return [event.detail for event in store.events(kind=loop.SAME_PROGRAM, subject=hyp_id)]


def signatures(store: StateStore, sha: str) -> list[tuple[str, float, str]]:
    return [
        (str(row["signature"]), float(row["metric"]), str(row["measured_under"]))
        for row in store.connection.execute(
            "SELECT signature, metric, measured_under FROM signatures WHERE strategy_sha = ?",
            (sha,),
        )
    ]


def test_a_respelt_program_is_judged_on_the_stored_run_and_is_redundant(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)

    edit(ws, run, RESPELT)
    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, registered, "the trough rule, commented")

    made = records.cards_of(store, registered)[-1]
    assert started == [], "no child was started for it"
    assert made.status == "redundant"
    assert made.strategy_sha == sha256(RESPELT).hexdigest() != kept.strategy_sha
    assert (made.metric, made.metric_se, made.n_trades) == (
        kept.metric,
        kept.metric_se,
        kept.n_trades,
    )
    assert made.measured_sha == kept.measured_sha, "one run, one blob"
    assert made.digest == kept.digest
    assert made.n_trials == kept.n_trials + 1, "it is a trial, as a replay would have been"
    assert made.peak_mem_gb == 0.0 and made.wall_s < kept.wall_s
    assert same_program_events(store, registered) == [
        {
            "run_id": run.run_id,
            "lane": run.lane,
            "sha": made.sha7,
            "like": kept.sha7,
            "card_id": 2,
            "saved_s": kept.wall_s,
        }
    ]
    (repeat,) = store.events(kind=loop.REDUNDANT, subject=registered)
    assert repeat.detail["like"] == kept.sha7 and repeat.detail["pct"] == 100.0
    assert (ws.root / run.dir / "strategy.py").read_bytes() == REVERTING, "the lane is restored"
    assert signatures(store, made.strategy_sha) == signatures(store, kept.strategy_sha)


def test_the_card_judged_on_the_stored_run_is_the_card_a_replay_makes(
    ws: Workspace,
    store: StateStore,
    registered: str,
    prepared: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same three cards in two workspaces: one judges the third from the store, the other
    is made to replay it. Every field of the two rows agrees but the cost, and so do the
    measurement blob, the signature and the trial count."""
    other_root = tmp_path / "replayed"
    shutil.copytree(prepared, other_root)
    other = find(other_root)
    sequence = (REVERTING, WEAK, RESPELT)

    run = loop.begin(ws, store, registered)
    judged = [card(ws, store, registered, run, source) for source in sequence]

    with StateStore(other.path("state.db")) as theirs, monkeypatch.context() as patched:
        patched.setattr(loop.rerun, "fingerprint", lambda source: None)
        hyp_id = classify(other, theirs, DOCUMENT)
        their_run = loop.begin(other, theirs, hyp_id)
        replayed = [card(other, theirs, hyp_id, their_run, source) for source in sequence]
        their_blob = theirs.get_blob(str(replayed[-1].measured_sha))
        their_signature = signatures(theirs, replayed[-1].strategy_sha)
        assert theirs.events(kind=loop.SAME_PROGRAM, subject=hyp_id) == []

    def fields(made: Card) -> dict[str, object]:
        return made.model_dump(exclude={"run_id", "wall_s", "peak_mem_gb", "created_at"})

    assert [fields(made) for made in judged] == [fields(made) for made in replayed]
    assert judged[-1].status == "redundant"
    assert store.get_blob(str(judged[-1].measured_sha)) == their_blob
    assert signatures(store, judged[-1].strategy_sha) == their_signature
    assert len(same_program_events(store, registered)) == 1


@pytest.mark.parametrize(
    ("old", "new", "redundant"),
    [
        (b"first > second > third", b"first < second < third", False),
        (b"5_000.0", b"2_500.0", True),
    ],
)
def test_bytes_a_character_apart_are_replayed_and_measure_their_own_run(
    ws: Workspace,
    store: StateStore,
    registered: str,
    monkeypatch: pytest.MonkeyPatch,
    old: bytes,
    new: bytes,
    redundant: bool,
) -> None:
    """The failure the rule must never make: judging a new book on another's run. Buying the
    peak instead of the trough is another book and another number. Half the clip is the same
    book, and under a Sharpe the same number, so it is still redundant, as it was before this
    rule: by its own replay, over a run that is not the stored one."""
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)
    changed = REVERTING.replace(old, new, 1)

    made = card(ws, store, registered, run, changed)

    assert started == [changed]
    assert made.measured_sha != kept.measured_sha, "its own run, measured"
    assert (made.status == "redundant") is redundant
    assert (made.metric == kept.metric) is redundant
    assert same_program_events(store, registered) == []


def test_a_file_that_can_read_its_own_text_is_replayed(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    naming = REVERTING.replace(
        b"        self.long = False\n\n    def on_bar",
        b"        self.long = False\n        self.named = __name__\n\n    def on_bar",
        1,
    )
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, naming)
    started = replays(monkeypatch)
    respelt = naming.replace(b"self.long = True", b"self.long = True  # held", 1)

    made = card(ws, store, registered, run, respelt)

    assert started == [respelt], "two names for its module, so two files to run"
    assert made.status == "redundant" and made.metric == kept.metric
    assert same_program_events(store, registered) == []


def test_a_run_another_runner_built_is_replayed(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A criteria version is shared by two development builds of one version; the runner is
    not, and a stored run is reused only under the one that built it."""
    run = loop.begin(ws, store, registered)
    card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)
    monkeypatch.setattr(loop.rerun, "runner", lambda extensions=(): "another build")

    made = card(ws, store, registered, run, RESPELT)

    assert started == [RESPELT]
    assert made.status == "redundant"
    assert same_program_events(store, registered) == []
    assert vouched(store, made.strategy_sha) == ["another build"]


def test_a_runner_that_moved_while_the_card_ran_vouches_for_nothing(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runner is read before the child starts and after it ends; a card between two
    installs records no runner, so nothing is ever judged on its run."""
    run = loop.begin(ws, store, registered)
    builds = iter(["before", "after"])
    monkeypatch.setattr(loop.rerun, "runner", lambda extensions=(): next(builds))

    made = card(ws, store, registered, run, REVERTING)

    assert made.measured_sha is not None
    assert vouched(store, made.strategy_sha) == []


def test_a_run_stored_under_another_reading_is_replayed(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`[research] folds` moves a number with every pin still; a run stored under four folds
    is no run of a card under three."""
    run = loop.begin(ws, store, registered)
    card(ws, store, registered, run, REVERTING)
    loop.end(ws, store, registered)
    other = tuned(ws, folds=3)
    flat(other, registered)
    second = loop.begin(other, store, registered, from_workspace=True)
    started = replays(monkeypatch)

    made = card(other, store, registered, second, RESPELT)

    assert started == [RESPELT]
    assert same_program_events(store, registered) == []
    assert made.status == "keep", "the first keep of a run begun from the flat file"


def test_a_measurement_that_does_not_come_back_to_the_byte_is_no_match(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stored run is scored again with this card's host-alone and benchmark runs, and a
    measurement that is not the stored blob is a reason to replay."""
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)
    real = loop._measure

    def other_folds(setup: loop.Setup, *rest: object) -> records.Measurement:
        measured = real(setup, *rest)  # type: ignore[arg-type]
        return replace(measured, folds=measured.folds + 1)

    monkeypatch.setattr(loop, "_measure", other_folds)

    card(ws, store, registered, run, RESPELT)

    assert started == [RESPELT]
    assert kept.measured_sha is not None
    assert same_program_events(store, registered) == []


def test_a_program_judged_on_its_stored_run_that_beats_the_best_is_a_keep(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keep rule is asked first, on the stored run as on a replay, so a card that would
    have kept keeps."""
    run = loop.begin(ws, store, registered)
    card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)
    monkeypatch.setattr(loop, "_keeps", lambda *_: True)

    made = card(ws, store, registered, run, RESPELT)

    assert started == []
    assert made.status == "keep"
    assert records.best_of(store, registered)[0] == made.strategy_sha
    assert ws.path("hypotheses", registered, "strategy.py").read_bytes() == RESPELT
    assert len(same_program_events(store, registered)) == 1


def test_a_card_judged_on_a_stored_run_strikes_the_budget_from_that_backtest(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The budget is three times the wall of the run's first card that traded, and a replay of
    this card would have struck it from its own backtest's; a lookup's wall would kill the
    run's next real card. A run begun from the flat file has no card that traded, so the stored
    program from the run before it strikes it, from the wall of the card that ran it."""
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    loop.end(ws, store, registered)
    flat(ws, registered)
    second = loop.begin(ws, store, registered, from_workspace=True)
    assert second.budget_sha is None, "the flat baseline traded nothing"
    started = replays(monkeypatch)

    made = card(ws, store, registered, second, RESPELT)

    assert started == []
    assert made.status == "keep" and made.n_trades == kept.n_trades > 0
    struck = records.require_active(store, registered)
    assert struck.budget_sha == made.strategy_sha
    assert struck.card_budget_s == loop._budget(kept.wall_s)
    assert same_program_events(store, registered)[0]["like"] == kept.sha7


def test_a_card_judged_on_a_stored_run_is_never_itself_one(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The review's reproduction on #200: a respelling that kept on the stored run was read back
    as the stored run the next respelling was judged on, with its lookup's wall and memory,
    which no budget or memory guard can read. Only a card's own replay writes the row a card is
    judged from, so the next respelling is judged on the card that ran."""
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)
    with monkeypatch.context() as patched:
        patched.setattr(loop, "_keeps", lambda *_: True)
        keep = card(ws, store, registered, run, RESPELT)
    again = card(ws, store, registered, run, RESPELT.replace(b"# a fixed clip", b"# the clip"))

    assert started == [] and keep.status == "keep" and again.status == "redundant"
    assert vouched(store, keep.strategy_sha) == []
    assert [
        (event["like"], event["saved_s"]) for event in same_program_events(store, registered)
    ] == [
        (kept.sha7, kept.wall_s),
        (kept.sha7, kept.wall_s),
    ]
    assert again.digest == kept.digest


@pytest.mark.parametrize("why", ["the process's code moved", "the pinned data was rewritten"])
def test_a_process_that_cannot_vouch_judges_nothing_on_a_stored_run_and_records_no_runner(
    ws: Workspace,
    store: StateStore,
    registered: str,
    monkeypatch: pytest.MonkeyPatch,
    why: str,
) -> None:
    """A lane runs the parent half of a card with the code it loaded, so once the disk holds
    other code it has no runner (`kanso.rerun.runner`); and a dataset rewritten under the
    snapshot's id carries another checksum than the snapshot recorded (`docs/backlog.md` row
    232). Either way the card is replayed and vouches for nothing."""
    run = loop.begin(ws, store, registered)
    card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)
    if why == "the process's code moved":
        monkeypatch.setattr(loop.rerun, "runner", lambda extensions=(): None)
    else:
        (dataset,) = snapshot.read(ws, run.snapshot_id).datasets
        held = manifest.read_manifest(ws, dataset)
        manifest.write_manifest(ws, held.model_copy(update={"checksum": "0" * 64}))

    made = card(ws, store, registered, run, RESPELT)

    assert started == [RESPELT]
    assert made.status == "redundant"
    assert same_program_events(store, registered) == []
    assert vouched(store, made.strategy_sha) == []


def batched(
    monkeypatch: pytest.MonkeyPatch,
) -> list[Sequence[bytes]]:
    """Count the children a turn starts, by the strategies each call was asked to run."""
    started: list[Sequence[bytes]] = []
    real: Callable[..., list[backtest.RunResult]] = backtest.run_subprocesses

    def counted(requests: Sequence[backtest.RunRequest], *args: object) -> list[backtest.RunResult]:
        started.append([request.strategy_source for request in requests])
        return real(requests, *args)

    monkeypatch.setattr(loop.backtest, "run_subprocesses", counted)
    return started


def test_a_turn_judges_a_slot_that_is_a_stored_program_on_its_run_and_replays_the_rest(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    started = batched(monkeypatch)

    made = loop.run_batch(
        ws,
        store,
        registered,
        [("commented", RESPELT, ["refactor"]), ("weak", WEAK, ["refactor"])],
        slots=2,
    )

    assert started == [[WEAK]], "one child, for the slot that is a new program"
    assert [item.status for item in made] == ["redundant", "discard"]
    assert made[0].measured_sha == kept.measured_sha and made[0].digest == kept.digest
    assert made[0].n_trials == kept.n_trials + 1
    assert [event["sha"] for event in same_program_events(store, registered)] == [made[0].sha7]
    assert len(vouched(store, made[1].strategy_sha)) == 1, "the slot that ran is vouched for"
    assert vouched(store, made[0].strategy_sha) == [], (
        "a run nothing ran is vouched for by the card that ran it, not by this one"
    )
    (width,) = store.connection.execute(
        "SELECT slots FROM measured_by JOIN cards USING (card_id) WHERE strategy_sha = ?",
        (made[1].strategy_sha,),
    ).fetchone()
    assert width == 1, (
        "it ran alone, beside a slot judged on a stored run: the children that ran at once, "
        "not the width the turn asked for, are what its wall is read against"
    )


def test_a_turn_with_every_slot_a_stored_program_starts_no_child(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = loop.begin(ws, store, registered)
    card(ws, store, registered, run, REVERTING)
    card(ws, store, registered, run, WEAK)
    started = batched(monkeypatch)
    weak_respelt = WEAK.replace(b"self.previous = price", b"self.previous = price  # kept", 1)

    made = loop.run_batch(
        ws,
        store,
        registered,
        [("commented", RESPELT, ["refactor"]), ("weak again", weak_respelt, ["refactor"])],
        slots=2,
    )

    assert started == []
    assert [item.status for item in made] == ["redundant", "redundant"]
    assert len(same_program_events(store, registered)) == 2


def test_a_flat_program_is_judged_on_the_flat_baseline_s_run(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The baseline itself is always replayed, and its run is a stored run like any other."""
    run = loop.begin(ws, store, registered)
    started = replays(monkeypatch)

    made = card(ws, store, registered, run, FLAT.replace(b"pass\n", b"pass  # nothing\n", 1))

    assert started == []
    assert made.status == "redundant" and made.n_trades == 0


@pytest.mark.parametrize("column", ["wall_s", "peak_mem_gb"])
def test_a_stored_run_a_replay_of_this_card_could_not_have_finished_is_replayed(
    ws: Workspace,
    store: StateStore,
    registered: str,
    monkeypatch: pytest.MonkeyPatch,
    column: str,
) -> None:
    """A replay runs under the run's card budget and memory cap, and a stored run that took
    more of either than this card is allowed is one its replay could have been killed for."""
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    store.connection.execute(
        f"UPDATE cards SET {column} = 1e9 WHERE strategy_sha = ?", (kept.strategy_sha,)
    )
    started = replays(monkeypatch)

    card(ws, store, registered, run, RESPELT)

    assert started == [RESPELT]
    assert same_program_events(store, registered) == []


def test_the_stored_card_named_is_the_card_that_ran_the_run(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same bytes carded again by hand are judged on the first card's run, and so is the
    respelling after them: each is told the card whose backtest it saved, and that wall."""
    run = loop.begin(ws, store, registered)
    kept = card(ws, store, registered, run, REVERTING)
    started = replays(monkeypatch)

    again = card(ws, store, registered, run, REVERTING)
    respelt = card(ws, store, registered, run, RESPELT)

    assert started == []
    assert again.wall_s < kept.wall_s and respelt.status == again.status == "redundant"
    events = same_program_events(store, registered)
    assert [(event["like"], event["saved_s"]) for event in events] == [
        (kept.sha7, kept.wall_s),
        (kept.sha7, kept.wall_s),
    ]


@pytest.mark.parametrize(("times", "replayed"), [(1.5, False), (2.5, True)])
def test_a_stored_turn_s_wall_is_read_as_a_card_alone_against_the_card_budget(
    ws: Workspace,
    store: StateStore,
    registered: str,
    monkeypatch: pytest.MonkeyPatch,
    times: float,
    replayed: bool,
) -> None:
    """A child of a turn two wide shares the lane's cores and runs about twice as long, so its
    wall is halved before it is set beside a card's budget: one and a half budgets in a turn of
    two fit a card alone, two and a half do not."""
    run = loop.begin(ws, store, registered)
    loop.run_batch(
        ws,
        store,
        registered,
        [("trough", REVERTING, ["refactor"]), ("weak", WEAK, ["refactor"])],
        slots=2,
    )
    budget = records.require_active(store, registered).card_budget_s
    store.connection.execute(
        "UPDATE cards SET wall_s = ? WHERE strategy_sha = ?",
        (times * budget, sha256(REVERTING).hexdigest()),
    )
    started = replays(monkeypatch)

    card(ws, store, registered, run, RESPELT)

    assert started == ([RESPELT] if replayed else [])
    assert len(same_program_events(store, registered)) == (0 if replayed else 1)


def test_a_turn_of_stored_programs_whose_run_ended_records_nothing(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No child runs to poll the run, so the turn asks once more before it records: a run the
    operator ended while the turn was judged takes none of its cards (`loop.ongoing`)."""
    run = loop.begin(ws, store, registered)
    card(ws, store, registered, run, REVERTING)
    before = len(records.cards_of(store, registered))
    real = loop._same_program

    def ending(*args: object, **kwargs: object) -> object:
        found = real(*args, **kwargs)  # type: ignore[arg-type]
        records.close(store, records.require_active(store, registered))
        return found

    monkeypatch.setattr(loop, "_same_program", ending)

    with pytest.raises(loop.TakenError):
        loop.run_batch(ws, store, registered, [("commented", RESPELT, ["refactor"])], slots=1)
    assert len(records.cards_of(store, registered)) == before


def test_data_that_cannot_be_read_as_pinned_is_not_pinned(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A snapshot or a manifest that cannot be read vouches for nothing: no card is judged on a
    stored run over it, and none replayed is recorded as one."""
    run = loop.begin(ws, store, registered)
    assert loop._as_pinned(ws, run.snapshot_id)
    assert not loop._as_pinned(ws, "0" * 64), "no such snapshot"
    assert not loop._as_pinned(ws, "not-a-snapshot-id")
    (dataset,) = snapshot.read(ws, run.snapshot_id).datasets
    manifest.manifest_file(ws, dataset).unlink()
    assert not loop._as_pinned(ws, run.snapshot_id)
