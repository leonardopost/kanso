"""Looks at a certification window, counted over a lineage, recorded and judging nothing.

Every certificate reads its certification window, so every certificate is a look at it, and a
lineage that certifies again draws again from the one sample research never saw. What is
under test is who counts — the connected component of `derived_from`, siblings and
descendants included — which certificates count — any verdict, plan or engine, on a window
that intersects, that read a window at all, read off any spelling of a day the schema admits —
that the count a certificate records is the one standing when it was written, and that the
count moves no verdict: the certificate's correction, the certification child's precheck and
the lane's judge by the plan's own threshold at every look, and a correction that skips is a
look it judged by none. And, for a forecast, that the sum of the levels its looks' hold-out
tests were judged at is what a certificate and the planner are shown, and that a read recorded
before a window was read is a look until a certificate stands for it.

The workspace is the research suite's synthetic saw-tooth. A certificate a test needs only
as a prior look is written by `certificate.write` from a document built here, since what is
counted is the row it leaves; the certificates whose numbers are asserted are certified.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from kanso.certify import certificate, run
from kanso.certify import looks as looks_module
from kanso.certify import plan as plan_module
from kanso.certify.looks import (
    READ,
    Key,
    Look,
    certification_window,
    looks,
    read_no_window,
    record_read,
)
from kanso.certify.run import certify, certify_at_stall, precheck
from kanso.cli import status
from kanso.data import snapshot as snapshots
from kanso.research import records
from kanso.schemas import Certificate, DateWindow, Holdout
from kanso.state import StateStore
from kanso.workspace import Workspace, find
from tests.certify.test_forecast_cert import FORECAST_ID, _known, _walked, known
from tests.certify.test_precheck import STRONG, TIGHT, best_with, plan_of, searched
from tests.certify.test_run import (
    CERT_GATES,
    SEARCHED,
    a_card,
    a_manifest,
    venue_model,
    write_plan,
)
from tests.research.conftest import CERTIFICATION, DOCUMENT, FLAT, HYP_ID, REVERTING, classify

__all__ = ["_known", "_walked", "known"]

WINDOW = CERTIFICATION
"""The demo's certification window: 2024-02-06 to 2024-02-29."""

THEN = datetime(2024, 3, 1, tzinfo=UTC)

SPREAD = (14.0, -12.0)
"""Two trials thirteen either side of a best that scored 1.0: measured on the demo's
reverting best, a search whose deflated ratio comes to 0.924 — clear of the plan's 0.9."""

CHILD, SIBLING, GRANDCHILD, STRANGER = "demo_child", "demo_sibling", "demo_grandchild", "demo_x"


def derived(ws: Workspace, store: StateStore, hyp_id: str, *parents: str) -> str:
    """A hypothesis registered beside the demo, naming `parents` as what it derives from."""
    return classify(ws, store, {**DOCUMENT, "id": hyp_id, "derived_from": list(parents)})


def pinned(store: StateStore, window: tuple[date, date]) -> str:
    """A hypothesis file whose certification window is `window`, as a run would pin it."""
    document = {
        **DOCUMENT,
        "windows": {
            **DOCUMENT["windows"],
            "certification": {"start": window[0], "end": window[1]},
        },
    }
    return store.put_blob(yaml.safe_dump(document, sort_keys=False).encode("utf-8"))


def looked(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    seq: int,
    *,
    pin: str | None = "",
    verdict: str = "pass",
    plan_version: int = 1,
    engine: str = "1.231.0",
    inadmissible: bool = False,
    tested: dict[str, Any] | None = None,
) -> Certificate:
    """A certificate of `hyp_id`, written as certification writes one: under `pin` — the
    demo's own window where it is left empty, none at all where it is `None` — and, where
    `inadmissible`, struck on a snapshot nothing could be measured on. `tested` is the hold-out
    test's gate beside the first, as a forecast's certificate records it."""
    source = f"# certified {hyp_id} {seq}\n".encode()
    evidence: dict[str, Any] = (
        {"snapshot_id": "s1", "inadmissible": ["nobody declared when its points became public"]}
        if inadmissible
        else {"certification": 1.0}
    )
    made = Certificate.model_validate(
        {
            "schema": 1,
            "hyp_id": hyp_id,
            "strategy_sha": sha256(source).hexdigest(),
            "hypothesis_sha": pinned(store, WINDOW) if pin == "" else pin,
            "nautilus_version": engine,
            "venue_model": venue_model(),
            "snapshot_id": "s1",
            "criteria_version": "0.1.0",
            "plan_version": plan_version,
            "construct": {"id": "sleeve"},
            "objective": {"id": "wf_sharpe_net", "value": 1.0, "se": 0.5},
            "gates": [
                {
                    "id": "embargoed_window",
                    "stage": "cert",
                    "evidence": evidence,
                    "pass": verdict == "pass" and not inadmissible,
                },
                *([] if tested is None else [{"id": "holdout_skill", "stage": "cert", **tested}]),
            ],
            "n_trials": 1,
            "verdict": "fail" if inadmissible else verdict,
            "created_at": THEN + timedelta(minutes=seq),
        }
    )
    certificate.write(ws, store, made, source)
    return made


# --- a lineage ----------------------------------------------------------------


def test_a_lineage_is_every_registered_hypothesis_derived_from_joins_either_way(
    ws: Workspace, store: StateStore
) -> None:
    """Parent, children, a grandchild and a sibling are one lineage whichever of them asks,
    nearest first and by id among equals; a hypothesis joined to none is a lineage of one."""
    classify(ws, store, DOCUMENT)
    derived(ws, store, CHILD, HYP_ID)
    derived(ws, store, SIBLING, HYP_ID)
    derived(ws, store, GRANDCHILD, CHILD)
    derived(ws, store, STRANGER)

    assert records.lineage(store, HYP_ID) == (HYP_ID, CHILD, SIBLING, GRANDCHILD)
    assert records.lineage(store, SIBLING) == (SIBLING, HYP_ID, CHILD, GRANDCHILD)
    assert records.lineage(store, GRANDCHILD) == (GRANDCHILD, CHILD, HYP_ID, SIBLING)
    assert records.lineage(store, STRANGER) == (STRANGER,)
    assert records.lineage(store, "nobody_here") == ("nobody_here",)
    assert records.family(store, SIBLING) == (SIBLING, HYP_ID), "ancestors alone price a search"


def test_a_lineage_that_names_itself_round_is_walked_once(ws: Workspace, store: StateStore) -> None:
    """The demo re-registered to derive from its own grandchild: a cycle, each member once."""
    classify(ws, store, DOCUMENT)
    derived(ws, store, CHILD, HYP_ID)
    derived(ws, store, GRANDCHILD, CHILD)
    classify(ws, store, {**DOCUMENT, "derived_from": [GRANDCHILD]})

    assert records.lineage(store, HYP_ID) == (HYP_ID, CHILD, GRANDCHILD)
    assert records.lineage(store, CHILD) == (CHILD, GRANDCHILD, HYP_ID)


# --- what a look is -----------------------------------------------------------


def test_every_certificate_of_the_lineage_at_the_window_is_a_look(
    ws: Workspace, store: StateStore
) -> None:
    """Pass or fail, under any plan or engine, of the hypothesis or of a sibling: each read
    the window. A hypothesis outside the lineage looked at its own data."""
    classify(ws, store, DOCUMENT)
    derived(ws, store, SIBLING, HYP_ID)
    derived(ws, store, STRANGER)
    looked(ws, store, HYP_ID, 1)
    looked(ws, store, HYP_ID, 2, verdict="fail", plan_version=2)
    looked(ws, store, SIBLING, 3, engine="9.9.9")
    looked(ws, store, STRANGER, 4)

    found = looks(store, HYP_ID, WINDOW)

    assert found.lineage == (HYP_ID, SIBLING)
    assert [(look.hyp_id, look.plan_version) for look in found.prior] == [
        (HYP_ID, 1),
        (HYP_ID, 2),
        (SIBLING, 1),
    ], "the second, failed, counts as the first did"
    assert found.look == 4
    assert found.prior[0] == Look(
        hyp_id=HYP_ID,
        sha7=sha256(f"# certified {HYP_ID} 1\n".encode()).hexdigest()[:7],
        plan_version=1,
        created_at=(THEN + timedelta(minutes=1)).isoformat(),
    )
    assert looks(store, SIBLING, WINDOW).look == 4, "a sibling's count is the lineage's"
    assert looks(store, STRANGER, WINDOW).look == 2


def test_a_window_that_shares_a_day_is_the_same_hold_out_and_one_wholly_after_is_not(
    ws: Workspace, store: StateStore
) -> None:
    """A re-pin that moves the window by a day keeps the count; one onto a window that
    starts after this one ends starts a new one."""
    classify(ws, store, DOCUMENT)
    shifted = (WINDOW[0] + timedelta(days=1), WINDOW[1] + timedelta(days=1))
    later = (WINDOW[1] + timedelta(days=1), WINDOW[1] + timedelta(days=30))
    looked(ws, store, HYP_ID, 1)
    looked(ws, store, HYP_ID, 2, pin=pinned(store, shifted))
    looked(ws, store, HYP_ID, 3, pin=pinned(store, later))

    assert looks(store, HYP_ID, WINDOW).look == 3
    assert looks(store, HYP_ID, shifted).look == 4, "shifted shares days with all three"
    assert looks(store, HYP_ID, later).look == 3, "later shares a day with shifted alone"
    assert (
        looks(store, HYP_ID, (later[1] + timedelta(days=1), later[1] + timedelta(days=9))).look == 1
    )
    assert (
        looks(store, HYP_ID, (WINDOW[0] - timedelta(days=9), WINDOW[0] - timedelta(days=1))).look
        == 1
    ), "nor one wholly before"


def test_a_re_pin_that_drops_derived_from_splits_the_lineage_and_its_looks(
    ws: Workspace, store: StateStore
) -> None:
    """The links are read off each member's file as it stands, as `family` reads them for a
    search's trials, so a sibling re-pinned without `derived_from` takes its look out of the
    demo's count and the demo's out of its own, and one re-pinned with it back rejoins."""
    classify(ws, store, DOCUMENT)
    derived(ws, store, SIBLING, HYP_ID)
    looked(ws, store, HYP_ID, 1)
    looked(ws, store, SIBLING, 2)
    assert looks(store, HYP_ID, WINDOW).look == 3

    derived(ws, store, SIBLING)

    assert records.lineage(store, HYP_ID) == (HYP_ID,)
    assert looks(store, HYP_ID, WINDOW).look == 2
    assert looks(store, SIBLING, WINDOW).look == 2

    derived(ws, store, SIBLING, HYP_ID)

    assert looks(store, HYP_ID, WINDOW).look == 3


def test_a_certificate_that_read_no_window_is_no_look(ws: Workspace, store: StateStore) -> None:
    """On a snapshot that cannot support a claim every gate fails with the snapshot's
    reasons and no window is run."""
    classify(ws, store, DOCUMENT)
    looked(ws, store, HYP_ID, 1, inadmissible=True)

    assert looks(store, HYP_ID, WINDOW).look == 1
    assert read_no_window([{"inadmissible": ["why"], "snapshot_id": "s1"}])
    assert not read_no_window([{"inadmissible": ["why"]}, {"certification": 1.0}])


def test_a_certificate_that_named_no_pin_is_read_under_the_pin_its_hypothesis_has_now(
    ws: Workspace, store: StateStore
) -> None:
    """A row written before certificates recorded their pin is read under its hypothesis's
    file as it stands: here a file pinned to a later window, so it is not a look at this
    one, and a look at that."""
    classify(ws, store, DOCUMENT)
    later = (WINDOW[1] + timedelta(days=1), WINDOW[1] + timedelta(days=30))
    looked(ws, store, HYP_ID, 1, pin=None)
    store.connection.execute(
        "UPDATE hypotheses SET hypothesis_sha = ? WHERE hyp_id = ?", (pinned(store, later), HYP_ID)
    )

    assert looks(store, HYP_ID, WINDOW).look == 1
    assert looks(store, HYP_ID, later).look == 2


def test_a_certificate_whose_window_cannot_be_read_is_counted(
    ws: Workspace, store: StateStore
) -> None:
    """A pin the store does not hold, or a file that declares no certification window, cannot
    show that the certificate looked elsewhere."""
    classify(ws, store, DOCUMENT)
    looked(ws, store, HYP_ID, 1, pin="f" * 64)
    looked(ws, store, HYP_ID, 2, pin=store.put_blob(b"id: demo_mr\nwindows: {}\n"))

    assert looks(store, HYP_ID, WINDOW).look == 3
    assert certification_window(store, None) is None
    assert certification_window(store, "f" * 64) is None
    assert certification_window(store, store.put_blob(b"- a list\n")) is None
    assert certification_window(store, pinned(store, WINDOW)) == WINDOW


def test_the_looks_are_what_a_certificate_records_as_its_hold_out(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT)
    derived(ws, store, CHILD, HYP_ID)
    looked(ws, store, CHILD, 1)

    assert looks(store, HYP_ID, WINDOW).holdout() == Holdout(
        window_start=WINDOW[0], window_end=WINDOW[1], look=2, lineage=[HYP_ID, CHILD]
    )


# --- a forecast's looks: the level each was judged at, and the read recorded first ------------


def judged_at(level: float) -> dict[str, Any]:
    """The hold-out test's gate where it judged, at `level`, and passed."""
    return {"evidence": {"level": level, "p": level / 2}, "pass": True}


SKIPPED: dict[str, Any] = {"pass": True, "skipped": "no max_p was chosen"}


def test_the_looks_bound_is_the_sum_of_the_levels_their_hold_out_tests_judged_at(
    ws: Workspace, store: StateStore
) -> None:
    """Two looks judged at 0.01 show 0.02, whose they are in the lineage aside; a relative that
    trades makes no such test and adds nothing; a test that skipped passes whatever it is shown
    and adds one, and the sum stops there."""
    classify(ws, store, DOCUMENT)
    derived(ws, store, SIBLING, HYP_ID)
    assert looks(store, HYP_ID, WINDOW).bound == 0.0
    looked(ws, store, HYP_ID, 1, tested=judged_at(0.01))
    looked(ws, store, SIBLING, 2, tested=judged_at(0.01))

    taken = looks(store, HYP_ID, WINDOW)
    assert [look.level for look in taken.prior] == [0.01, 0.01]
    assert taken.bound == 0.02

    looked(ws, store, SIBLING, 3)
    trading = looks(store, HYP_ID, WINDOW)
    assert [look.level for look in trading.prior] == [0.01, 0.01, None]
    assert trading.bound == 0.02 and trading.look == 4

    looked(ws, store, HYP_ID, 4, tested=SKIPPED)
    skipped = looks(store, HYP_ID, WINDOW)
    assert skipped.prior[-1].level == 1.0 and skipped.bound == 1.0


def test_a_forecast_s_certificate_records_the_bound_with_its_own_level_added(
    ws: Workspace, store: StateStore
) -> None:
    """The sum over the looks before it and its own, held to one; a certificate that made no
    hold-out test — a trading one — states none, whatever its relatives' judged at."""
    classify(ws, store, DOCUMENT)
    assert looks(store, HYP_ID, WINDOW).holdout(0.01).bound == 0.01
    looked(ws, store, HYP_ID, 1, tested=judged_at(0.01))
    taken = looks(store, HYP_ID, WINDOW)

    second = taken.holdout(0.04)
    assert (second.look, second.bound) == (2, 0.05)
    assert taken.holdout(1.0).bound == 1.0
    assert taken.holdout().bound is None


def test_a_forecast_s_verdict_and_its_gates_do_not_move_with_the_looks(known: Path) -> None:
    """The same bytes certified under three plans alike: three looks, whose bound adds up, and at
    each the hold-out test judged at the level the plan pins, every gate read as at the first."""
    ws = find(known)
    made = []
    with StateStore(ws.path("state.db")) as store:
        for number in range(3):
            plan_module.plan(ws, store, FORECAST_ID, replan=number > 0)
            made.append(certify(ws, store, FORECAST_ID))

    held = [each.holdout for each in made if each.holdout is not None]
    assert [(each.look, each.bound) for each in held] == [
        (1, pytest.approx(0.05)),
        (2, pytest.approx(0.1)),
        (3, pytest.approx(0.15)),
    ]
    assert made[0].gates == made[1].gates == made[2].gates
    assert {each.verdict for each in made} == {"pass"}


def test_a_recorded_read_is_one_look_until_a_certificate_that_read_stands_for_it(
    ws: Workspace, store: StateStore
) -> None:
    """A run that died in the window leaves its read and no certificate: a look, once, however
    many runs of that certification died, at the instant the first was recorded and at no level,
    and not one before the certification that is about to be recorded under its key. The
    certificate that at last reads the window is that look; one that read none is not."""
    classify(ws, store, DOCUMENT)
    derived(ws, store, SIBLING, HYP_ID)
    pin = pinned(store, WINDOW)
    source = f"# certified {HYP_ID} 5\n".encode()
    own = Key(HYP_ID, sha256(source).hexdigest(), pin, 1, "1.231.0")
    record_read(store, own)
    record_read(store, own)
    first = store.events(kind=READ, subject=HYP_ID)[0]
    assert set(first.detail) == {
        "strategy_sha",
        "hypothesis_sha",
        "plan_version",
        "nautilus_version",
    }

    died = looks(store, SIBLING, WINDOW)
    assert [(look.hyp_id, look.sha7, look.level) for look in died.prior] == [
        (HYP_ID, own.strategy_sha[:7], None)
    ]
    assert (died.look, died.bound) == (2, 0.0)
    assert looks(store, HYP_ID, WINDOW, own=own).look == 1, "its own read is the look it makes"

    looked(ws, store, HYP_ID, 5, inadmissible=True)
    assert looks(store, HYP_ID, WINDOW).look == 2, "a certificate that read no window hides none"

    other = Key(HYP_ID, own.strategy_sha, pin, 2, "1.231.0")
    record_read(store, other)
    looked(ws, store, HYP_ID, 5, plan_version=2, tested=judged_at(0.02))
    stood = looks(store, HYP_ID, WINDOW)
    assert [(look.plan_version, look.level) for look in stood.prior] == [(2, 0.02), (1, None)], (
        "each certification once, by the instant it was recorded at"
    )


def test_a_recorded_read_of_a_window_sharing_no_day_is_no_look_at_this_one(
    ws: Workspace, store: StateStore
) -> None:
    """The read's window is the one its own pin declares, as a certificate's is; a file the store
    does not hold cannot show it read elsewhere."""
    classify(ws, store, DOCUMENT)
    later = (WINDOW[1] + timedelta(days=1), WINDOW[1] + timedelta(days=30))
    record_read(store, Key(HYP_ID, "a" * 64, pinned(store, later), 1, "1.231.0"))
    assert looks(store, HYP_ID, WINDOW).look == 1
    assert looks(store, HYP_ID, later).look == 2

    record_read(store, Key(HYP_ID, "b" * 64, "f" * 64, 1, "1.231.0"))
    assert looks(store, HYP_ID, WINDOW).look == 2


def test_a_forecast_its_research_gates_refused_read_no_window(
    ws: Workspace, store: StateStore
) -> None:
    """Its window gates say which research gates left the window unread, beside research gates
    that judged: one gate that says so is enough, where every gate must say a snapshot could not
    support a claim."""
    classify(ws, store, DOCUMENT)
    looked(
        ws,
        store,
        HYP_ID,
        1,
        verdict="fail",
        tested={"evidence": {"unread": ["deflated_skill"]}, "pass": False},
    )

    assert looks(store, HYP_ID, WINDOW).look == 1
    assert read_no_window(each for each in ({"level": 0.9}, {"unread": ["deflated_skill"]}))
    assert not read_no_window(each for each in ({"level": 0.9}, {"inadmissible": ["why"]}))


# --- a window read as the schema reads it ----------------------------------


SPELLINGS = (
    lambda day: day.isoformat(),
    lambda day: repr(day.isoformat()),
    lambda day: f"{day.isoformat()} 00:00:00",
    lambda day: f"{day.isoformat()}T00:00:00",
    lambda day: f"{day.isoformat()}T00:00:00Z",
    lambda day: f"'{day.isoformat()}T00:00:00Z'",
    lambda day: f"'{day.isoformat()}T00:00:00'",
    lambda day: f"{day.isoformat()}T00:00:00+10:00",
    lambda day: str(int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())),
)
"""Every way of writing a day in YAML that `DateWindow` admits as that day: a date, quoted or
not; a midnight timestamp, with a `T` or a space, a zone or none, quoted or not; and the unix
seconds of its midnight."""


@settings(
    max_examples=60,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    start=st.dates(min_value=date(1971, 1, 1), max_value=date(2090, 1, 1)),
    days=st.integers(min_value=0, max_value=4000),
    first=st.sampled_from(SPELLINGS),
    last=st.sampled_from(SPELLINGS),
)
def test_a_pinned_window_reads_as_the_schema_admitted_it_however_it_is_spelled(
    store: StateStore, start: date, days: int, first: Any, last: Any
) -> None:
    """The pin holds the operator's bytes, so the window is read from them as the schema that
    admitted the file read it, never more strictly: whatever `DateWindow` makes of a span is
    what the count reads, and a span it refuses is a window that cannot be read."""
    end = start + timedelta(days=days)
    text = f"id: demo_mr\nwindows:\n  certification:\n    start: {first(start)}\n"
    text += f"    end: {last(end)}\n"
    span = yaml.safe_load(text)["windows"]["certification"]

    admitted = DateWindow.model_validate(span)

    assert (admitted.start, admitted.end) == (start, end)
    assert certification_window(store, store.put_blob(text.encode())) == (start, end)


def test_a_window_the_schema_refuses_or_a_file_that_does_not_read_is_none(
    store: StateStore,
) -> None:
    """None of them shows where its certificate looked, so each counts wherever asked."""
    for text in (
        b"windows: {certification: {start: 2024-02-29, end: 2024-02-06}}\n",
        b"windows: {certification: {start: 2024-02-06T10:00:00+10:00, end: 2024-02-29}}\n",
        b"windows: {certification: {start: not a day, end: 2024-02-29}}\n",
        b"windows: {certification: {end: 2024-02-29}}\n",
        b"windows: {certification: [2024-02-06, 2024-02-29]}\n",
        b"windows: {certification: {start: [unclosed\n",
        b"\xff\xfe not text",
    ):
        assert certification_window(store, store.put_blob(text)) is None, text
    assert (
        certification_window(
            store,
            store.put_blob(
                b"windows: {certification: {start: 2024-02-06, end: 2024-02-29,"
                b" note: an older schema's}}\n"
            ),
        )
        == WINDOW
    ), "a key beside the two bounds is an older schema's, and the bounds still read"


MIDNIGHT = {
    **DOCUMENT,
    "windows": {
        **DOCUMENT["windows"],
        "certification": {
            "start": datetime(WINDOW[0].year, WINDOW[0].month, WINDOW[0].day),
            "end": datetime(WINDOW[1].year, WINDOW[1].month, WINDOW[1].day),
        },
    },
}
"""The demo with its certification window written as midnight timestamps, which
`yaml.safe_dump` writes as `2024-02-06 00:00:00` and the schema admits as the days."""


def test_a_lineage_pinned_to_a_midnight_window_counts_its_looks_and_shows_them(
    ws: Workspace, store: StateStore
) -> None:
    """The file is registered as the operator wrote it; its certificates are looks at the
    window it declares, and `kanso status` reads the count off it."""
    classify(ws, store, MIDNIGHT)
    derived(ws, store, SIBLING, HYP_ID)
    (pin,) = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    assert b"start: 2024-02-06 00:00:00" in store.get_blob(pin)
    looked(ws, store, HYP_ID, 1, pin=pin)
    looked(ws, store, SIBLING, 2)

    assert looks(store, HYP_ID, WINDOW).look == 3
    rows = {row["id"]: row["holdout_looks"] for row in status._hypotheses(store)}
    assert rows == {HYP_ID: 2, SIBLING: 2}


def test_status_reads_each_registered_file_once_however_many_hypotheses_it_lists(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One lineage of six, each certified once: the lineage graph and every pinned window are
    read once for the whole screen, not once for each row that asks, and so is every
    certificate's gates — the six members share a window, so the lineage is counted once."""
    classify(ws, store, DOCUMENT)
    members = [HYP_ID]
    for n in range(5):
        members.append(derived(ws, store, f"demo_{n}", members[-1]))
    for seq, member in enumerate(members, start=1):
        looked(ws, store, member, seq)
    parsed: list[str] = []
    load = yaml.safe_load

    def counted(text: Any) -> Any:
        parsed.append(text)
        return load(text)

    monkeypatch.setattr(yaml, "safe_load", counted)
    judged: list[object] = []
    unread = looks_module.read_no_window

    def judging(evidence: Any) -> bool:
        judged.append(evidence)
        return unread(evidence)

    monkeypatch.setattr(looks_module, "read_no_window", judging)

    rows = status._hypotheses(store)

    assert {row["holdout_looks"] for row in rows} == {len(members)}
    assert len(judged) == len(members), "each certificate's gates once for the whole screen"
    pins = {
        store.get_blob(str(row[0]))
        for row in store.connection.execute("SELECT hypothesis_sha FROM hypotheses").fetchall()
    }
    certified = {
        store.get_blob(str(row[0]))
        for row in store.connection.execute("SELECT hypothesis_sha FROM certificates").fetchall()
    }
    assert len(parsed) == len(pins) + len(certified - pins) + len(pins), (
        "each registered file once for its derived_from and once for its window, each other "
        "certificate pin once"
    )


# --- the count a certificate records, and the verdicts it leaves alone --------


def deflation(made: Certificate) -> dict[str, Any]:
    """The evidence the certificate's search correction recorded."""
    (gate,) = [gate for gate in made.gates if gate.id == SEARCHED["id"]]
    assert gate.skipped is None, gate.skipped
    return dict(gate.evidence)


def test_a_certificate_records_its_look_and_its_correction_is_held_to_the_plan_at_every_look(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The demo's best clears a deflated ratio of 0.9 at 0.924. The same bytes re-certified
    after an engine upgrade are the second look at the same window, recorded as that, and
    judged on the same numbers against the same threshold: the count moves no verdict."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    searched(ws, store, *SPREAD)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])

    first = certify(ws, store, HYP_ID)
    monkeypatch.setattr(run, "engine_version", lambda: "9.9.9")
    second = certify(ws, store, HYP_ID)

    assert first.holdout == Holdout(
        window_start=WINDOW[0], window_end=WINDOW[1], look=1, lineage=[HYP_ID]
    )
    assert second.holdout == first.holdout.model_copy(update={"look": 2})
    assert deflation(first) == deflation(second)
    assert 0.9 < deflation(second)["dsr"] < 0.95 and deflation(second)["min_dsr"] == 0.9
    assert (first.verdict, second.verdict) == ("pass", "pass")
    assert certificate.latest(store, HYP_ID) == second, "the row reads back what was written"


def test_a_certificate_whose_correction_skipped_is_a_look_its_correction_judged_by_none(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan that carries the correction with its threshold still skips it while fewer than
    two cards ran and acted, and a skip passes: the certificate passes and is a look, its
    gate keeping the plan's threshold in `params` beside the `skipped` that says it judged by
    none. The bound the pages state counts that look as up to one, not the threshold's
    complement, and this is the case it is stated for."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])

    first = certify(ws, store, HYP_ID)
    monkeypatch.setattr(run, "engine_version", lambda: "9.9.9")
    second = certify(ws, store, HYP_ID)

    for made, look in ((first, 1), (second, 2)):
        (gate,) = [gate for gate in made.gates if gate.id == SEARCHED["id"]]
        assert gate.skipped == "fewer than two trials, so the trial spread is unknown"
        assert gate.passed and gate.params == SEARCHED["params"] and not gate.evidence
        assert made.verdict == "pass"
        assert made.holdout is not None and made.holdout.look == look
    assert len(looks(store, HYP_ID, WINDOW).prior) == 2


def test_a_look_written_while_a_certificate_is_judged_is_counted_before_it(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sibling's lane, or a `cert run` by hand, can write a certificate of the lineage while
    this one runs its windows: it was written first, so this one is the look after it."""
    classify(ws, store, DOCUMENT, REVERTING)
    derived(ws, store, SIBLING, HYP_ID)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    judge = run._judge

    def meanwhile(*args: Any, **kwargs: Any) -> Any:
        judged = judge(*args, **kwargs)
        looked(ws, store, SIBLING, 1)
        return judged

    monkeypatch.setattr(run, "_judge", meanwhile)

    made = certify(ws, store, HYP_ID)

    assert made.holdout is not None and made.holdout.look == 2
    assert [look.hyp_id for look in looks(store, HYP_ID, WINDOW).prior] == [SIBLING, HYP_ID]


def test_the_look_is_counted_under_the_write_lock_its_row_is_written_under(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """So no other certificate of the lineage lands between the count and the row: two
    certifications judged at once are two looks, in the order they were written."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    held: list[bool] = []

    def counting(*args: Any, **kwargs: Any) -> Any:
        held.append(store.connection.in_transaction)
        return looks(*args, **kwargs)

    monkeypatch.setattr(run, "looks_at", counting)

    made = certify(ws, store, HYP_ID)

    assert held == [True] and made.holdout is not None
    assert not store.connection.in_transaction


def test_a_certificate_on_a_snapshot_that_cannot_support_a_claim_records_no_look(
    ws: Workspace, store: StateStore
) -> None:
    a_manifest(ws, publication="unknown")
    snapshots.freeze(ws)
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "fail" and made.holdout is None
    assert looks(store, HYP_ID, WINDOW).prior == ()


def test_the_lane_s_precheck_is_held_to_the_plan_s_threshold_at_any_look(
    ws: Workspace, store: StateStore
) -> None:
    """The lane reads the same verdict, on the same evidence, before the lineage's first look
    at its window and after it."""
    sha = best_with(ws, store, *TIGHT, run=STRONG)
    first = precheck(ws, store, HYP_ID, sha, plan_of(ws))
    looked(ws, store, HYP_ID, 1)

    second = precheck(ws, store, HYP_ID, sha, plan_of(ws))

    assert first.passed and first.evidence["min_dsr"] == 0.9
    assert (second.passed, second.spared, second.evidence) == (True, False, first.evidence)


def test_the_child_certifies_a_best_its_correction_passes_whatever_look_it_is(
    ws: Workspace, store: StateStore
) -> None:
    """A best the plan's 0.9 lets through at 0.924 is certified at the lineage's second look
    as at its first, and the certificate is that look."""
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    searched(ws, store, *SPREAD)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])
    looked(ws, store, HYP_ID, 1)

    made, child = certify_at_stall(ws, store, HYP_ID, sha=sha)

    assert made is not None and child.passed and not child.spared and child.measured
    assert child.evidence == deflation(made) and child.evidence["min_dsr"] == 0.9
    assert made.holdout is not None and made.holdout.look == 2


# --- the correction's own readings of the search ----------------------------


def test_the_stall_the_readings_are_read_off_is_the_scheduler_s() -> None:
    from kanso.research import scheduler

    assert looks_module.STALLED == scheduler.STALLED


def test_a_reading_is_each_count_the_correction_judged_at_by_the_lowest_level_struck_there(
    ws: Workspace, store: StateStore
) -> None:
    """Prechecks on stalls — listing every reading, or one before stalls listed them — and
    certificates are readings where the correction judged; a skip, another gate and a detail
    kanso did not write are none. A reading recorded before readings were priced was struck at
    its threshold."""
    classify(ws, store, DOCUMENT, REVERTING)
    gate = SEARCHED["id"]
    judged = {"gate": gate, "judged": True, "pass": False}
    store.event(
        looks_module.STALLED,
        HYP_ID,
        {"precheck": {"gates": [{**judged, "evidence": {"trials": 5, "level": 0.96}}]}},
    )
    store.event(
        looks_module.STALLED,
        HYP_ID,
        {"precheck": {**judged, "evidence": {"trials": 8, "min_dsr": 0.9}}},
    )
    store.event(
        looks_module.STALLED,
        HYP_ID,
        {"precheck": {"gate": gate, "judged": False, "evidence": {"trials": 9, "level": 0.9}}},
    )
    store.event(looks_module.STALLED, HYP_ID, {"precheck": {**judged, "evidence": {"trials": "x"}}})
    store.event(looks_module.STALLED, HYP_ID, {"precheck": "not an object"})
    store.connection.execute(
        "INSERT INTO events (ts, kind, subject, detail) VALUES ('2026-01-01T00:00:00Z', ?, ?, '{')",
        (looks_module.STALLED, HYP_ID),
    )
    made = looked(ws, store, HYP_ID, 1)
    certificate.write(
        ws,
        store,
        made.model_copy(
            update={
                "strategy_sha": sha256(b"# another\n").hexdigest(),
                "gates": [
                    *made.gates,
                    made.gates[0].model_copy(
                        update={"id": gate, "evidence": {"trials": 5, "min_dsr": 0.95}}
                    ),
                ],
            }
        ),
        b"# another\n",
    )

    assert looks_module.readings(store, HYP_ID, gate) == (
        looks_module.Reading(5, 0.95),
        looks_module.Reading(8, 0.9),
    )
    assert looks_module.readings(store, HYP_ID, "deflated_edge") == ()


def test_a_later_reading_of_the_search_is_struck_above_the_plan_s_threshold(
    ws: Workspace, store: StateStore
) -> None:
    """The lane's precheck after a certificate of the same best on fewer draws is a second
    reading of the search: it is struck at `threshold ** (1 / S)`, records both readings and
    the chance a search of noise passed either, and a reading at the count the certificate was
    struck at is the certificate's own."""
    sha = best_with(ws, store, *TIGHT, run=STRONG)
    plan = plan_of(ws)
    first = precheck(ws, store, HYP_ID, sha, plan)
    made = looked(ws, store, HYP_ID, 1)
    certificate.write(
        ws,
        store,
        made.model_copy(
            update={
                "strategy_sha": sha256(b"# read before\n").hexdigest(),
                "gates": [
                    made.gates[0].model_copy(
                        update={"id": SEARCHED["id"], "evidence": dict(first.evidence)}
                    )
                ],
            }
        ),
        b"# read before\n",
    )
    again = precheck(ws, store, HYP_ID, sha, plan)
    for index in range(5):
        a_card(
            ws,
            store,
            FLAT + f"# searched since {index}\n".encode(),
            seq=20 + index,
            metric=TIGHT[0] - (index + 1) * 0.001,
            best=False,
        )

    later = precheck(ws, store, HYP_ID, sha, plan)

    assert first.evidence["readings"] == 1 and first.evidence["level"] == 0.9
    assert again.evidence == first.evidence, "the certificate's count is this reading's own"
    n, m = first.evidence["trials"], later.evidence["trials"]
    share = 1 + (m - n) / m
    assert (later.evidence["readings"], later.evidence["reading_share"]) == (2, share)
    assert later.evidence["level"] == 0.9 ** (1 / share) and later.evidence["min_dsr"] == 0.9
    assert later.evidence["family_wise"] == pytest.approx(
        1 - 0.9 ** (n / n) * later.evidence["level"] ** ((m - n) / m)
    )
    assert later.passed is (later.evidence["dsr"] >= later.evidence["level"])


# --- the window the subject is read on ---------------------------------------


MOVED_WINDOW = (date(2024, 3, 4), date(2024, 3, 29))
"""A certification window sharing no day with the demo's."""

MOVED: dict[str, Any] = {
    **DOCUMENT,
    "windows": {
        **DOCUMENT["windows"],
        "certification": {"start": MOVED_WINDOW[0], "end": MOVED_WINDOW[1]},
        "forward": {"start": date(2024, 4, 1)},
    },
}
"""The demo re-pinned with its certification window moved wholly after the one it had: the
window is no part of the hypothesis's scope, so the re-pin keeps its best."""


class PlannedError(Exception):
    """Raised in the router's place with the inputs the planner was about to be shown."""


def planner_looks(
    ws: Workspace,
    store: StateStore,
    monkeypatch: pytest.MonkeyPatch,
    call: Any = None,
) -> int:
    """The `looks` the planner is shown when `call` plans — a replan, where none is given —
    read off the call's inputs as the router is handed them."""

    def route(_ws: Any, _store: Any, _task: Any, inputs: Any, lane: str = "") -> Any:
        raise PlannedError(inputs)

    routed = plan_module.route
    monkeypatch.setattr(plan_module, "route", route)
    with pytest.raises(PlannedError) as caught:
        if call is None:
            plan_module.plan(ws, store, HYP_ID, replan=True)
        else:
            call()
    monkeypatch.setattr(plan_module, "route", routed)
    return int(caught.value.args[0].dynamic["looks"])


def shown_looks(store: StateStore) -> int | None:
    """What `kanso status` gives the demo as `holdout_looks`."""
    (row,) = [row for row in status._hypotheses(store) if row["id"] == HYP_ID]
    counted: int | None = row["holdout_looks"]
    return counted


def test_a_best_carried_across_a_window_move_is_counted_where_its_next_certificate_reads(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Certification runs a card again under the file the run that carded it pinned, so a best
    carried across a re-pin that moved the window is certified on the old window until a run
    under the new file cards it. The planner and `kanso status` count there, so the next
    certificate is the look after the count both of them showed; once a run under the new
    file cards the best, both count at the new window, where nothing has looked yet."""
    classify(ws, store, DOCUMENT, REVERTING)
    best = a_card(ws, store, REVERTING)
    write_plan(ws)
    first = certify(ws, store, HYP_ID)
    assert first.holdout is not None
    assert (first.holdout.window_start, first.holdout.window_end, first.holdout.look) == (
        *WINDOW,
        1,
    )

    classify(ws, store, MOVED, REVERTING)
    registered = records.best_of(store, HYP_ID)[0]
    assert registered == best, "the re-pin keeps the best"
    (own,) = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    assert certification_window(store, own) == MOVED_WINDOW
    told, shown = planner_looks(ws, store, monkeypatch), shown_looks(store)

    monkeypatch.setattr(run, "engine_version", lambda: "9.9.9")
    second = certify(ws, store, HYP_ID)

    assert second.holdout is not None
    assert (second.holdout.window_start, second.holdout.window_end) == WINDOW
    assert second.holdout.look == told + 1 == cast("int", shown) + 1 == 2
    assert shown_looks(store) == 2
    read = looks_module.subject_pin(store, HYP_ID, best, own)
    assert read == run.pinned_sha(store, HYP_ID, best) != own

    a_card(ws, store, REVERTING, document=MOVED, seq=2)

    assert looks_module.subject_pin(store, HYP_ID, best, own) == own
    assert run.pinned_sha(store, HYP_ID, best) == own
    assert (planner_looks(ws, store, monkeypatch), shown_looks(store)) == (0, 0)


def test_a_certification_that_plans_counts_at_the_window_of_the_card_it_names(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`cert run --sha` of a card carded before the re-pin reads that card's run's window, so
    the plan the certification makes where none is pinned is shown the looks taken there, and
    a plan made for the best is shown those at the best's."""
    classify(ws, store, DOCUMENT, REVERTING)
    old = a_card(ws, store, REVERTING)
    write_plan(ws)
    certify(ws, store, HYP_ID)
    classify(ws, store, MOVED, REVERTING)
    a_card(ws, store, FLAT, document=MOVED, seq=2, metric=2.0)
    assert records.best_of(store, HYP_ID)[0] == sha256(FLAT).hexdigest()
    (certificate.certificates_dir(ws, HYP_ID) / "plan.yaml").unlink()

    named = planner_looks(ws, store, monkeypatch, lambda: certify(ws, store, HYP_ID, sha=old))

    assert named == 1, "the named card is read on the window its first look was taken at"
    assert planner_looks(ws, store, monkeypatch) == shown_looks(store) == 0
