from datetime import datetime, timezone
from scripts.build_weekly_report import render_weekly_markdown


def test_weekly_report_renders_all_sections():
    forecasts = [
        {
            "match_id": "epl_1",
            "fixture_version_id": "v1_2026-12-02",
            "forecast_stage": "daily_0615_utc",
            "competition": "epl",
            "match_date": "2026-12-02",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
            "p_home": 0.70,
            "p_draw": 0.20,
            "p_away": 0.10,
            "p_elo": {"home": 0.65, "draw": 0.20, "away": 0.15},
            "p_over_2_5": 0.55,
            "p_btts": 0.52,
            "manual_review_required": False,
            "fpl_availability_warning": True,
        }
    ]
    grades = [
        {
            "match_id": "epl_1",
            "fixture_version_id": "v1_2026-12-02",
            "forecast_stage": "daily_0615_utc",
            "home_goals": 0,
            "away_goals": 2,
        }
    ]
    md = render_weekly_markdown(
        forecasts, grades, events=[], generated_utc=datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc)
    )
    assert "## 1. Cumulative Log Loss vs. Baselines" in md
    assert "## 2. Reliability Bins" in md
    assert "## 3. Biggest Misses" in md
    assert "Arsenal vs Chelsea" in md
    assert "FPL availability warnings" in md
