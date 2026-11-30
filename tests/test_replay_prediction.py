from scripts.replay_prediction import replay_forecast
from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel


def test_replay_matches_logged_forecast_identically():
    history = [
        {"date": "2026-08-15", "home_team": "Arsenal", "away_team": "Chelsea", "home_goals": 2, "away_goals": 1},
        {"date": "2026-08-22", "home_team": "Chelsea", "away_team": "Liverpool", "home_goals": 1, "away_goals": 1},
    ]
    elo = EloEngine()
    pois = OnlinePoissonModel()
    for m in history:
        elo.update(m["home_team"], m["away_team"], m["home_goals"], m["away_goals"])
        pois.update(m["home_team"], m["away_team"], m["home_goals"], m["away_goals"])

    eh, ed, ea = elo.predict_1x2("Arsenal", "Liverpool")
    pp = pois.predict("Arsenal", "Liverpool")
    target = {
        "match_id": "epl_2026_ars_liv",
        "competition": "epl",
        "match_date": "2026-08-29",
        "home_team": "Arsenal",
        "away_team": "Liverpool",
        "schema_version": 2,
        "blend_weights": {"elo": 0.8, "dc": 0.2},
        "p_home": round(0.8 * eh + 0.2 * pp.p_home, 4),
        "p_draw": round(0.8 * ed + 0.2 * pp.p_draw, 4),
        "p_away": round(0.8 * ea + 0.2 * pp.p_away, 4),
        "p_over_2_5": round(pp.p_over_2_5, 4),
        "p_btts": round(pp.p_btts, 4),
    }

    res = replay_forecast(target, history, tol=1e-4)
    assert res["passed"] is True
    assert res["max_diff"] == 0.0


def test_replay_detects_silent_drift():
    history = [
        {"date": "2026-08-15", "home_team": "Arsenal", "away_team": "Chelsea", "home_goals": 2, "away_goals": 1},
    ]
    tampered = {
        "match_id": "epl_2026_ars_liv",
        "competition": "epl",
        "match_date": "2026-08-29",
        "home_team": "Arsenal",
        "away_team": "Liverpool",
        "schema_version": 2,
        "blend_weights": {"elo": 0.8, "dc": 0.2},
        "p_home": 0.9900,
        "p_draw": 0.0050,
        "p_away": 0.0050,
        "p_over_2_5": 0.5000,
        "p_btts": 0.5000,
    }
    res = replay_forecast(tampered, history, tol=1e-4)
    assert res["passed"] is False
    assert res["max_diff"] > 0.1
