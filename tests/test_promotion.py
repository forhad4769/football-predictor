import json
import subprocess
import sys
from src.common.promotion import evaluate_promotion_readiness


def test_promotion_audit_blocks_when_sample_too_small(tmp_path):
    (tmp_path / "shadow").mkdir()
    (tmp_path / "logs").mkdir()
    (tmp_path / "shadow" / "grades.jsonl").write_text(
        json.dumps({"brier": 0.55, "logloss": 0.95}) + "\n", encoding="utf-8"
    )
    (tmp_path / "logs" / "safety_runs.jsonl").write_text(
        json.dumps({"openfootball_ok": True, "ucl_source_ok": True, "storage_ok": True, "lambda_review_flags": 0}) + "\n",
        encoding="utf-8",
    )
    audit = evaluate_promotion_readiness(tmp_path, min_graded=30)
    assert audit.sample_size_ok is False
    assert audit.ready_for_live is False


def test_gated_publisher_never_leaks_picks_when_locked(tmp_path):
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "site"
    (data_dir / "shadow").mkdir(parents=True)
    (data_dir / "shadow" / "forecasts.jsonl").write_text(
        json.dumps({
            "match_date": "2099-01-01",
            "competition": "epl",
            "home_team": "SECRET_TEAM_ALPHA",
            "away_team": "SECRET_TEAM_BETA",
            "p_home": 0.5, "p_draw": 0.25, "p_away": 0.25,
            "manual_review_required": False,
        }) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [sys.executable, "scripts/build_predictions_page.py", str(data_dir), str(out_dir)],
        check=True,
        env={"PYTHONPATH": "."},
    )
    html = (out_dir / "predictions.html").read_text(encoding="utf-8")
    assert "PUBLIC PREDICTIONS LOCKED" in html
    assert "SECRET_TEAM_ALPHA" not in html
