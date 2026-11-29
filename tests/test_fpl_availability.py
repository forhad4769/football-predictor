import json
from src.features.fpl_availability import load_epl_availability, lookup_team_availability


def test_fpl_availability_degraded_mode_when_missing(tmp_path):
    assert load_epl_availability(tmp_path) == {}


def test_fpl_availability_flags_high_risk_team(tmp_path):
    snap_dir = tmp_path / "snapshots" / "2026-11-29"
    snap_dir.mkdir(parents=True)
    payload = {
        "teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Man City"}],
        "elements": [
            {"team": 1, "web_name": "Saka", "minutes": 900, "selected_by_percent": "35.0", "status": "i", "chance_of_playing_next_round": 0},
            {"team": 1, "web_name": "Odegaard", "minutes": 800, "selected_by_percent": "18.0", "status": "d", "chance_of_playing_next_round": 25},
            {"team": 1, "web_name": "Saliba", "minutes": 900, "selected_by_percent": "25.0", "status": "s", "chance_of_playing_next_round": 0},
            {"team": 2, "web_name": "Haaland", "minutes": 900, "selected_by_percent": "60.0", "status": "a", "chance_of_playing_next_round": 100},
        ],
    }
    (snap_dir / "fpl_bootstrap.json").write_text(json.dumps(payload), encoding="utf-8")

    avail = load_epl_availability(tmp_path)
    arsenal = lookup_team_availability(avail, "Arsenal FC")
    city = lookup_team_availability(avail, "Manchester City FC")

    assert arsenal is not None and arsenal.risk_level == "HIGH" and arsenal.missing_key_count == 3
    assert city is not None and city.risk_level == "LOW" and city.missing_key_count == 0
