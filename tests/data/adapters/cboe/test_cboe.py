"""The volatility indices, from the exchange's files to points a hypothesis reads.

What is held here is mostly time: which rows were public on their day, and when. A value
calculated backwards before its index existed, one dated on a day the market was closed, and
one stamped at the session's end rather than when it was public would each load cleanly and
read as a forecast's best input.
"""

from __future__ import annotations

import pickle
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from nautilus_trader.core import nautilus_pyo3

from kanso import __version__
from kanso.data import commands, registry
from kanso.data.adapters.cboe import ADAPTER, history
from kanso.data.adapters.cboe.history import IndexLoader, closes, pyo3_transport
from kanso.data.adapters.cboe.indices import BY_TYPE, INDICES
from kanso.data.closures import US_EQUITY
from kanso.data.loader import Loader, NotYetServedError
from kanso.data.types import custom_types
from kanso.errors import Exit, KansoError, PreconditionError, ValidationError
from kanso.state import StateStore
from kanso.workspace import Workspace, find, init

from .recorded import FIXTURES, Replay

INSTRUMENT = "SOXL.ARCX"
LATE = int(datetime(2026, 12, 28, 10, 6, 50, tzinfo=UTC).timestamp()) * 1_000_000_000
"""When the files were measured: every row they hold was public by then."""


def spec(*indices: str, **fields: object) -> dict[str, object]:
    """A spec for `indices` beside SOXL, to the last day recorded."""
    return {
        "loader": "cboe_index",
        "indices": list(indices or ("VXN",)),
        "instrument": "SOXL",
        "venue": "ARCX",
        "end": date(2026, 12, 24),
        **fields,
    }


def loader(replay: Replay | None = None, now: int = LATE) -> IndexLoader:
    return IndexLoader(replay or Replay(), clock=lambda: now)


def read(index: str, start: date, end: date, *, now: int = LATE) -> list[Any]:
    """The points of `index` over a window, as a backfill's chunk asks for them."""
    held = loader(now=now)
    (ref,) = held.discover(spec(index))
    return list(held.load(ref, (start, end)))


def instant(text: str) -> int:
    """An ISO instant, zone and all, in nanoseconds."""
    return int(datetime.fromisoformat(text).timestamp()) * 1_000_000_000


# --- when a value was public ---------------------------------------------------


@pytest.mark.parametrize(
    ("day", "struck", "public"),
    [
        (date(2021, 4, 5), "2021-04-05T16:15-04:00", "2021-04-05T16:30-04:00"),
        (date(2026, 12, 23), "2026-12-23T16:15-05:00", "2026-12-23T16:30-05:00"),
        (date(2026, 12, 24), "2026-12-24T13:15-05:00", "2026-12-24T13:30-05:00"),
    ],
    ids=["summer", "winter", "early close"],
)
def test_a_close_is_stamped_after_the_session_it_closes(
    day: date, struck: str, public: str
) -> None:
    (point,) = read("VXN", day, day)

    assert (point.ts_event, point.ts_init) == (instant(struck), instant(public))
    assert str(point.instrument_id) == INSTRUMENT


def test_a_value_calculated_before_its_index_was_published_is_never_served() -> None:
    """The file begins in 1990 and the index as calculated today was first published in 2003."""
    held = read("VIX", date(1990, 1, 1), date(2003, 9, 23))

    assert [point.close for point in held] == [10.03, 10.04]


@pytest.mark.parametrize(
    ("index", "start", "end", "kept"),
    [
        ("VXN", date(2021, 4, 1), date(2021, 4, 5), [20.06, 20.08]),
        ("VXN", date(2021, 12, 23), date(2021, 12, 27), [20.09, 20.11]),
        ("VIX", date(2022, 5, 27), date(2022, 5, 31), [10.05, 10.07]),
        ("VIX", date(2026, 11, 25), date(2026, 11, 27), [10.08, 10.10]),
    ],
)
def test_a_row_dated_on_a_closed_day_is_not_read(
    index: str, start: date, end: date, kept: list[float]
) -> None:
    """The file has three rows for each of these windows, the middle one on a holiday."""
    assert [point.close for point in read(index, start, end)] == kept


def test_a_value_not_public_yet_is_left_for_a_later_run() -> None:
    before, after = (instant(f"2026-12-24T13:{minute}-05:00") for minute in ("29", "30"))
    window = (date(2026, 12, 23), date(2026, 12, 24))

    assert [point.close for point in read("VXN", *window, now=before)] == [20.12]
    assert [point.close for point in read("VXN", *window, now=after)] == [20.12, 20.13]


def test_a_window_past_the_file_s_last_row_has_not_been_served_yet() -> None:
    with pytest.raises(NotYetServedError, match="no value of 2026-12-25 or later"):
        read("VXN", date(2026, 12, 25), date(2026, 12, 28))


def test_a_window_whose_rows_are_not_public_yet_has_not_been_served_yet() -> None:
    """The file holds the day's row and the clock is a minute short of it: an empty answer here
    would be recorded as the day's, and the day never asked for again."""
    early = instant("2026-12-24T13:29-05:00")

    with pytest.raises(NotYetServedError, match="no value of 2026-12-24 or later"):
        read("VXN", date(2026, 12, 24), date(2026, 12, 31), now=early)


def test_a_window_the_file_skips_is_empty_once_a_later_row_is_served() -> None:
    """A holiday the source has got past is an answer, and is not asked for for ever."""
    assert read("VXN", date(2021, 12, 24), date(2021, 12, 24)) == []


def test_a_row_past_the_calendar_kanso_holds_is_refused() -> None:
    """Whether the market opens that day is not known here, so neither is when it closes."""
    stated = Replay({"VVIX_History.csv": b"DATE,VVIX\n09/07/2027,90.000000\n"})
    held = loader(stated)
    (ref,) = held.discover(spec("VVIX", end=date(2027, 9, 7)))

    with pytest.raises(ValidationError, match="past 2027-09-06") as refused:
        list(held.load(ref, ref.span))
    assert refused.value.remedy == "set `end: 2027-09-06`, or upgrade kanso"


# --- the files -------------------------------------------------------------------


def test_the_close_is_read_from_either_shape_of_file() -> None:
    replay = Replay()

    assert closes(INDICES["VXN"], replay)[date(2026, 12, 23)] == 20.12
    assert closes(INDICES["VVIX"], replay)[date(2026, 12, 23)] == 80.05


def test_a_file_the_source_does_not_serve_stops_the_command() -> None:
    """Recorded: a symbol with no file answers HTTP 403, `AccessDenied`."""
    unknown = SimpleNamespace(symbol="NOPE")

    with pytest.raises(KansoError, match="the NOPE history file answered HTTP 403") as refused:
        closes(unknown, Replay())  # type: ignore[arg-type]
    assert refused.value.code == Exit.ERROR


def test_a_source_that_cannot_be_reached_stops_the_command() -> None:
    def refused(url: str) -> history.Response:
        raise ConnectionError(url)

    with pytest.raises(KansoError, match=r"could not be reached \(ConnectionError\)") as stopped:
        closes(INDICES["VIX"], refused)
    assert stopped.value.code == Exit.ERROR


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (b"", "its columns are none"),
        (b"DATE,CLOSE\n12/24/2026,79.1\n", "its columns are DATE,CLOSE"),
        (b"DATE,VVIX\n2026-12-24,79.1\n", "a row reads '2026-12-24,79.1'"),
        (b"DATE,VVIX\n12/24/2026,\n", "a row reads '12/24/2026,'"),
        (b"DATE,VVIX\n12/24/2026,nan\n", "a row reads '12/24/2026,nan'"),
        (b"DATE,VVIX\n12/24/2026,79.1,80.2\n", "a row reads '12/24/2026,79.1,80.2'"),
        (b"DATE,VVIX\n12/24/2026,79.1\n12/24/2026,79.2\n", "a row reads '12/24/2026,79.2'"),
        (b"DATE,VVIX\n\n12/24/2026,79.1\n", "a row reads ''"),
    ],
    ids=["empty", "columns", "date", "blank", "nan", "wide", "twice", "gap"],
)
def test_a_file_in_another_shape_is_refused_rather_than_guessed_at(body: bytes, said: str) -> None:
    with pytest.raises(ValidationError) as refused:
        closes(INDICES["VVIX"], Replay({"VVIX_History.csv": body}))
    assert said in refused.value.message


def test_a_request_carries_a_user_agent_and_a_quota_and_no_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paced = SimpleNamespace(rate_per_second=lambda count: ("a second", count))
    monkeypatch.setattr(nautilus_pyo3, "Quota", paced)
    built: dict[str, Any] = {}
    sent: list[tuple[str, list[str]]] = []

    class Client:
        def __init__(self, **options: Any) -> None:
            built.update(options)

        async def request(self, method: object, url: str, *, keys: list[str]) -> object:
            sent.append((url, keys))
            return SimpleNamespace(status=200, body=b"DATE,VIX\n")

    answer = pyo3_transport(factory=Client)("https://example.test/file.csv")

    assert (answer.status, answer.body) == (200, b"DATE,VIX\n")
    assert built["default_headers"] == {"User-Agent": f"kanso/{__version__}"}
    assert built["default_quota"] == ("a second", 1)
    assert sent == [("https://example.test/file.csv", ["cboe"])]


# --- the spec --------------------------------------------------------------------


def test_each_index_is_its_own_type_and_begins_at_its_own_first_day() -> None:
    replay = Replay()

    refs = loader(replay).discover(spec("VXN", "VIX"))

    assert [(ref.type, ref.instrument, ref.span[0]) for ref in refs] == [
        ("vxn_index", INSTRUMENT, date(2009, 9, 14)),
        ("vix_index", INSTRUMENT, date(2003, 9, 22)),
    ]
    assert {(ref.publication, ref.publication_rule) for ref in refs} == {
        ("delayed", "official_close")
    }
    assert replay.asked == []


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"indices": ["VXX"]}, "VXX is not one of VIX"),
        ({"indices": ["VIX", "VIX"]}, "repeats an index"),
        (
            {"indices": ["VIX"], "start": date(2003, 9, 19)},
            "VIX is served from 2003-09-22",
        ),
        ({"start": date(2026, 12, 25)}, "end: 2026-12-24 is before VXN's start"),
        ({"end": date(2009, 9, 11)}, "end: 2009-09-11 is before VXN's start"),
        ({"instrument": ""}, "instrument"),
    ],
)
def test_a_spec_the_files_cannot_answer_is_refused(fields: dict[str, object], said: str) -> None:
    with pytest.raises(ValidationError) as refused:
        loader().discover(spec(**fields))
    assert said in refused.value.message


def test_every_index_begins_inside_the_calendar_and_its_type_is_found_by_name() -> None:
    """A row before the calendar's first day would be dropped as if the market were closed, and
    a class pickled under a name its module does not hold cannot reach a card's child."""
    for index in INDICES.values():
        assert US_EQUITY.first <= index.first
        assert not US_EQUITY.closed(index.first)
        assert custom_types()[index.type_id] is index.data_cls
        assert pickle.loads(pickle.dumps(index.data_cls)) is index.data_cls
    assert len(BY_TYPE) == len(INDICES)


def test_no_index_is_served_from_an_earlier_day_than_the_page_states() -> None:
    """Each day is an outside fact, the first whose value was public, and one moved back to its
    file's first row would serve values nobody had. So it is held to what the page tells an
    operator, and the page to these."""
    stated = {
        "VIX": "2003-09-22",
        "VIX9D": "2013-10-01",
        "VIX3M": "2009-09-18",
        "VIX6M": "2013-11-27",
        "VVIX": "2012-03-14",
        "VXN": "2009-09-14",
        "RVX": "2009-09-16",
        "VXSMH": "2025-11-03",
    }
    page = (Path(__file__).parents[4] / "docs" / "adapters.md").read_text("utf-8")
    table = page.split("| index | what it measures | served from |\n|---|---|---|\n")[1]
    told: dict[str, str] = {}
    for row in table.split("\n\n")[0].splitlines():
        names, _, days = (cell.strip() for cell in row.strip("|").split("|"))
        told |= dict(zip(names.replace("`", "").split(", "), days.split(", "), strict=True))

    assert {name: str(index.first) for name, index in INDICES.items()} == stated
    assert told == stated


# --- in a workspace ----------------------------------------------------------------


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    """A workspace that names the source."""
    root = init(tmp_path / "ws").root
    config = root / "kanso.toml"
    config.write_text(config.read_text("utf-8") + "\n[adapters.cboe]\n", encoding="utf-8")
    return find(root)


def test_a_workspace_that_does_not_name_the_source_asks_it_nothing(tmp_path: Path) -> None:
    fresh = init(tmp_path / "ws")

    assert not ADAPTER.configured(fresh)
    with pytest.raises(PreconditionError) as refused:
        ADAPTER.loaders(fresh)["cboe_index"]()
    assert refused.value.remedy == "add an empty `[adapters.cboe]` table to kanso.toml"


def test_the_table_takes_no_key(ws: Workspace) -> None:
    config = ws.root / "kanso.toml"
    config.write_text(config.read_text("utf-8") + 'api_key = "x"\n', encoding="utf-8")

    with pytest.raises(ValidationError, match="api_key"):
        ADAPTER.client(find(ws.root))


def test_the_adapter_offers_one_loader_and_no_credential(ws: Workspace) -> None:
    assert ADAPTER.configured(ws)
    assert (ADAPTER.credential_origins(ws), ADAPTER.quota(ws)) == ({}, "1/s")
    assert ADAPTER.provider(ws) is None
    assert ADAPTER.capabilities.names() == ("volatility_indices",)
    assert ADAPTER.capabilities.payload()["indices"] == {
        name: str(index.first) for name, index in INDICES.items()
    }
    built = registry.adapter_loaders(ws)["cboe_index"]()
    assert isinstance(built, Loader)


def test_a_survey_makes_one_request_and_says_how_far_the_file_runs(ws: Workspace) -> None:
    replay = Replay()

    found = ADAPTER.survey(ws, transport=replay)

    assert (found.reachable, found.requests, len(replay.asked)) == (True, 1, 1)
    assert found.reach[0].detail == "the file runs to 2026-12-24"
    assert found.reach[0].floor == INDICES["VIX"].first


def test_a_backfill_asks_once_and_a_sync_waits_for_the_next_row(
    ws: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file is a whole history, so seventeen years of it is one request and one dataset; the
    days after its last row are asked for again and never recorded as a hole."""
    replay = Replay()
    monkeypatch.setattr("kanso.data.adapters.cboe.pyo3_transport", lambda: replay)
    path = ws.root / "indices.yaml"
    path.write_text(
        "loader: cboe_index\nindices: [VXN]\ninstrument: SOXL\nvenue: ARCX\nend: 2026-12-24\n",
        encoding="utf-8",
    )

    with StateStore(ws.path("state.db")) as store:
        store.migrate()
        written = commands.backfill(ws, store, "cboe_index", path)
        passed = [commands.sync(ws, store, to=date(2026, 12, 28)) for _ in range(2)]
        (held,) = commands.series(ws, store)

    assert (len(written.fetches), written.rows) == (1, 11)
    assert [item.outcome for sync in passed for item in sync.fetches] == ["empty", "empty"]
    assert (held.spans, held.answers) == ([(date(2009, 9, 14), date(2026, 12, 24))], ())
    assert len(replay.asked) == 3


def test_sessions_after_a_holiday_row_are_asked_for_again(
    ws: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The VIX file goes on over a holiday, so on the morning after one its last row is the
    holiday's. A first backfill from that day has nothing to write and has not been answered:
    asked again once the next session is posted, it writes it."""
    whole = (FIXTURES / "VIX_History.csv").read_bytes()
    replay = Replay({"VIX_History.csv": whole[: whole.index(b"11/27/2026")]})
    monkeypatch.setattr("kanso.data.adapters.cboe.pyo3_transport", lambda: replay)
    path = ws.root / "indices.yaml"
    path.write_text(
        "loader: cboe_index\nindices: [VIX]\ninstrument: SOXL\nvenue: ARCX\n"
        "start: 2026-11-26\nend: 2026-12-24\n",
        encoding="utf-8",
    )

    with StateStore(ws.path("state.db")) as store:
        store.migrate()
        early = commands.backfill(ws, store, "cboe_index", path)
        recorded = store.events(kind="data_chunk_empty")
        replay.stated = {}
        later = commands.backfill(ws, store, "cboe_index", path)

    assert (early.rows, recorded) == (0, [])
    assert later.rows == 2


def test_a_dataset_s_manifest_and_its_arrow_tables_hold_the_same_rows() -> None:
    held = loader()
    (ref,) = held.discover(spec("VVIX"))

    manifest = held.manifest(ref)
    tables = held.load_arrow(ref, ref.span)

    assert manifest.span == (date(2012, 3, 14), date(2026, 12, 24))
    assert manifest.row_count == 4
    assert tables is not None and sum(table.num_rows for table in tables) == 4  # type: ignore[attr-defined]
