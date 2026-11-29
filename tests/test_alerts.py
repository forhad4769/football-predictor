import json
from scripts.check_alerts import evaluate_alerts


def test_evaluate_alerts_clean_when_all_gates_pass(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "safety_runs.jsonl").write_text(
        json.dumps({
            "openfootball_ok": True,
            "ucl_source_ok": True,
            "storage_ok": True,
            "storage_status": "OK",
            "repo_size_gb": 0.01,
            "lambda_review_flags": 0,
            "drift_alerts": [],
        }) + "\n",
        encoding="utf-8",
    )
    assert evaluate_alerts(tmp_path) == []


def test_evaluate_alerts_flags_critical_and_drift(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "safety_runs.jsonl").write_text(
        json.dumps({
            "openfootball_ok": True,
            "ucl_source_ok": False,
            "storage_ok": True,
            "storage_status": "WARNING",
            "repo_size_gb": 0.55,
            "lambda_review_flags": 2,
            "drift_alerts": ["epl_2026_test: p_home swung 28.0pp (>= 25.0pp)"],
        }) + "\n",
        encoding="utf-8",
    )
    alerts = evaluate_alerts(tmp_path)
    assert len(alerts) == 4
    assert any("UCL" in a for a in alerts)
    assert any("WARNING" in a for a in alerts)
    assert any("lambda > 4.5" in a for a in alerts)
    assert any("DRIFT" in a for a in alerts)
