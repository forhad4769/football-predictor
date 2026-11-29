import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List
import yaml


@dataclass
class MonitoringReport:
    repo_size_gb: float
    storage_status: str  # OK, WARNING, CRITICAL
    lambda_review_flags: int
    drift_alerts: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def get_dir_size_gb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total_bytes = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return total_bytes / (1024 ** 3)


def _read_jsonl(path: Path) -> List[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def detect_forecast_drift(forecasts: List[dict], threshold_pp: float = 25.0) -> List[str]:
    by_match: Dict[str, List[dict]] = {}
    for f in forecasts:
        by_match.setdefault(f.get("match_id", ""), []).append(f)

    alerts: List[str] = []
    for match_id, versions in by_match.items():
        if len(versions) < 2:
            continue
        p_homes = [float(v.get("p_home", 0.0)) for v in versions]
        swing_pp = (max(p_homes) - min(p_homes)) * 100.0
        if swing_pp >= threshold_pp:
            alerts.append(f"{match_id}: p_home swung {swing_pp:.1f}pp (>= {threshold_pp:.1f}pp)")
    return alerts


def run_monitoring(data_dir: Path, config_path: str = "config.yaml") -> MonitoringReport:
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    warn_gb = float(cfg.get("storage_policy", {}).get("warning_size_gb", 0.5))
    max_gb = float(cfg.get("storage_policy", {}).get("maximum_size_gb", 1.0))
    drift_pp = float(cfg.get("provisional_defaults", {}).get("elo_drift_warning_pp", 25.0))

    repo_size_gb = get_dir_size_gb(data_dir)
    if repo_size_gb >= max_gb:
        storage_status = "CRITICAL"
    elif repo_size_gb >= warn_gb:
        storage_status = "WARNING"
    else:
        storage_status = "OK"

    forecasts = _read_jsonl(data_dir / "shadow" / "forecasts.jsonl")
    lambda_flags = sum(1 for f in forecasts if f.get("manual_review_required") is True)
    drift_alerts = detect_forecast_drift(forecasts, threshold_pp=drift_pp)

    return MonitoringReport(
        repo_size_gb=round(repo_size_gb, 5),
        storage_status=storage_status,
        lambda_review_flags=lambda_flags,
        drift_alerts=drift_alerts,
    )
