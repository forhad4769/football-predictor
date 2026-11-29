import json
from src.common.monitoring import detect_forecast_drift, run_monitoring


def test_detect_forecast_drift_triggers_above_threshold():
    forecasts = [
        {"match_id": "epl_2026_test", "p_home": 0.40},
        {"match_id": "epl_2026_test", "p_home": 0.68},
    ]
    alerts = detect_forecast_drift(forecasts, threshold_pp=25.0)
    assert len(alerts) == 1
    assert "epl_2026_test" in alerts[0]


def test_run_monitoring_counts_lambda_flags_and_size(tmp_path):
    shadow_dir = tmp_path / "shadow"
    shadow_dir.mkdir()
    (shadow_dir / "forecasts.jsonl").write_text(
        json.dumps({"match_id": "m1", "p_home": 0.5, "manual_review_required": True}) + "\n"
        + json.dumps({"match_id": "m2", "p_home": 0.4, "manual_review_required": False}) + "\n",
        encoding="utf-8",
    )
    report = run_monitoring(tmp_path, "config.yaml")
    assert report.storage_status == "OK"
    assert report.lambda_review_flags == 1
    assert report.drift_alerts == []
