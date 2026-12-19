"""A certificate's row: the document its file holds, column by column."""

from __future__ import annotations

from kanso.certify import certificate
from kanso.research.records import NO_VENUE_MODEL
from kanso.schemas import Certificate, load_yaml
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.research.conftest import DOCUMENT, classify
from tests.schemas.test_certification import CERT, FORECAST_CERT

SOURCE = b"# certified\n"


def test_a_forecast_s_certificate_reads_back_from_its_row_as_its_file_holds_it(
    ws: Workspace, store: StateStore
) -> None:
    """Its report whole and no venue model, which the row holds as `{}`; a trading certificate
    beside it holds no report, and the venue model its fills were charged under."""
    classify(ws, store, DOCUMENT)
    forecast = Certificate.model_validate(FORECAST_CERT)
    traded = Certificate.model_validate({**CERT, "plan_version": 1})
    for made in (traded, forecast):
        path = certificate.write(ws, store, made, SOURCE)
        assert load_yaml(Certificate, path) == made

    assert certificate.latest(store, forecast.hyp_id) == forecast
    assert certificate.of(store, forecast.hyp_id) == [forecast, traded]
    rows = store.connection.execute(
        "SELECT venue_model, forecast IS NULL FROM certificates ORDER BY plan_version"
    ).fetchall()
    assert [row[1] for row in rows] == [1, 0]
    assert rows[1][0] == NO_VENUE_MODEL
    assert forecast.venue_model is None and traded.venue_model is not None
