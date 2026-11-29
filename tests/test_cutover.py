import json
import subprocess
import sys
from datetime import datetime, timezone
import yaml
from src.common.cutoff import is_eligible_for_publish


def test_cutoff_blocks_within_five_minutes():
    now = datetime(2026, 11, 29, 19, 56, tzinfo=timezone.utc)
    f_too_close = {"fixture_version_id": "v1_2026-11-29T20:00Z", "manual_review_required": False}
    f_safe = {"fixture_version_id": "v1_2026-11-29T20:10Z", "manual_review_required": False}
    f_flagged = {"fixture_version_id": "v1_2026-11-29T20:30Z", "manual_review_required": True}

    assert is_eligible_for_publish(f_too_close, now_utc=now, cutoff_mins=5) is False
    assert is_eligible_for_publish(f_safe, now_utc=now, cutoff_mins=5) is True
    assert is_eligible_for_publish(f_flagged, now_utc=now, cutoff_mins=5) is False


def test_cutover_gate_blocks_premature_promotion_and_supports_kill_switch(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump({"system": {"publish_enabled": True}}), encoding="utf-8")

    # 1. Emergency kill switch locks it immediately
    subprocess.run(
        [sys.executable, "scripts/cutover_gate.py", "--config", str(cfg_path), "--kill-switch"],
        check=True,
        env={"PYTHONPATH": "."},
    )
    assert yaml.safe_load(cfg_path.read_text(encoding="utf-8"))["system"]["publish_enabled"] is False

    # 2. Premature promotion is rejected (exit code 1)
    data_dir = tmp_path / "data"
    (data_dir / "shadow").mkdir(parents=True)
    (data_dir / "logs").mkdir(parents=True)
    (data_dir / "shadow" / "grades.jsonl").write_text(json.dumps({"brier": 0.5, "logloss": 0.9}) + "\n", encoding="utf-8")
    res = subprocess.run(
        [sys.executable, "scripts/cutover_gate.py", "--config", str(cfg_path), "--promote", str(data_dir)],
        env={"PYTHONPATH": "."},
    )
    assert res.returncode == 1
    assert yaml.safe_load(cfg_path.read_text(encoding="utf-8"))["system"]["publish_enabled"] is False
