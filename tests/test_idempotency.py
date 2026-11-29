import pytest
import requests
from pydantic import ValidationError
from scripts.verify_sources import assert_not_html
from src.common.db import get_connection, insert_forecast_idempotent
from src.contracts.sources import OpenFootballPayload


def test_forecast_idempotency_and_postponement():
    conn = get_connection()
    base = {
        "match_id": "UCL_2026_001",
        "fixture_version_id": "v1_2026-11-25T20:00Z",
        "forecast_stage": "T_MINUS_2H",
        "model_version": "v9.1",
        "p_home": 0.45,
        "p_draw": 0.27,
        "p_away": 0.28,
        "created_utc": "2026-11-25T18:00:00Z",
    }
    # First insert succeeds
    assert insert_forecast_idempotent(conn, base) is True
    # Duplicate re-run is ignored (idempotent)
    assert insert_forecast_idempotent(conn, base) is False

    # Postponed match gets a new fixture_version_id and inserts cleanly
    postponed = {**base, "fixture_version_id": "v2_2026-12-02T20:00Z"}
    assert insert_forecast_idempotent(conn, postponed) is True

    count = conn.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0]
    assert count == 2


def test_html_block_page_rejected():
    resp = requests.Response()
    resp.status_code = 200
    resp.headers["Content-Type"] = "text/html; charset=utf-8"
    resp._content = b"<!DOCTYPE html><html><body>Cloudflare Challenge</body></html>"
    with pytest.raises(RuntimeError, match="returned HTML"):
        assert_not_html(resp, "TestSource")


def test_openfootball_contract_rejects_empty_matches():
    with pytest.raises(ValidationError):
        OpenFootballPayload.model_validate({"name": "Premier League", "matches": []})
