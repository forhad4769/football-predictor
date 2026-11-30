from datetime import datetime, timedelta, timezone
import pytest
from pydantic import ValidationError
from src.contracts.events import (
    EventApplication,
    TeamNewsEvent,
    assign_source_level,
    can_reach_model,
)


def _sample_event(**overrides) -> TeamNewsEvent:
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    base = {
        "event_id": "evt_001",
        "competition": "epl",
        "team_as_written": "Arsenal",
        "person_as_written": "B. Saka",
        "event_type": "INJURY",
        "status": "confirmed",
        "source_domain": "premierleague.com",
        "source_level": 1,
        "quote": "Arsenal confirmed that winger B. Saka will miss two weeks.",
        "created_utc": now,
        "expires_at_utc": now + timedelta(days=7),
        "news_flag": True,
    }
    base.update(overrides)
    return TeamNewsEvent(**base)


def test_level_5_rumor_can_never_reach_model():
    rumor = _sample_event(
        status="rumor",
        source_domain="randomtransferblog.example",
        source_level=5,
    )
    assert can_reach_model(rumor, action="BASELINE_SHRINKAGE", observe_only=False) is False
    assert can_reach_model(rumor, action="BLOCK", observe_only=False) is False


def test_observe_only_blocks_even_level_1_official_events():
    official = _sample_event()
    assert can_reach_model(official, action="BASELINE_SHRINKAGE", observe_only=True) is False
    assert can_reach_model(official, action="BASELINE_SHRINKAGE", observe_only=False) is True


def test_integrity_block_requires_level_1_official_source():
    media_report = _sample_event(
        event_type="OFFICIAL_SANCTION",
        status="reported",
        source_domain="bbc.co.uk",
        source_level=2,
    )
    assert can_reach_model(media_report, action="BLOCK", observe_only=False) is False

    official_statement = _sample_event(
        event_type="OFFICIAL_SANCTION",
        status="confirmed",
        source_domain="uefa.com",
        source_level=1,
    )
    assert can_reach_model(official_statement, action="BLOCK", observe_only=False) is True


def test_paywalled_and_tolerated_domains_forced_to_level_5():
    assert assign_source_level("theathletic.com") == 5
    assert assign_source_level("physioroom.com") == 5
    with pytest.raises(ValidationError):
        _sample_event(source_domain="theathletic.com", source_level=2)


def test_quote_limit_and_expiry_enforced():
    too_long = " ".join(["word"] * 26)
    with pytest.raises(ValidationError):
        _sample_event(quote=too_long)

    ev = _sample_event()
    after_expiry = ev.expires_at_utc + timedelta(seconds=1)
    assert can_reach_model(ev, action="BASELINE_SHRINKAGE", now_utc=after_expiry, observe_only=False) is False


def test_event_application_defaults_to_unapplied():
    app = EventApplication(event_id="evt_001", match_id="epl_2026_ars_liv", event_uncertainty="MEDIUM")
    assert app.applied is False
    assert app.forecast_stage == "daily_0615_utc"
