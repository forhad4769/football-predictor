from dataclasses import dataclass, asdict
from typing import Dict
import yaml


@dataclass
class SafetyReport:
    kill_switch_ok: bool
    openfootball_ok: bool
    ucl_source_ok: bool
    fpl_ok: bool
    storage_ok: bool
    publish_allowed: bool
    reasons: list[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def evaluate_safety_gates(
    config_path: str,
    source_results: Dict[str, bool],
    repo_size_gb: float = 0.01,
) -> SafetyReport:
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    reasons: list[str] = []

    publish_enabled = cfg.get("system", {}).get("publish_enabled", False)
    kill_switch_ok = bool(publish_enabled)
    if not kill_switch_ok:
        reasons.append("kill_switch: publish_enabled is false")

    openfootball_ok = bool(source_results.get("openfootball_domestic", False))
    if not openfootball_ok:
        reasons.append("source_health: openfootball_domestic failed")

    ucl_source_ok = bool(source_results.get("football_data_ucl", False))
    if not ucl_source_ok:
        reasons.append("source_health: football_data_ucl failed")

    # FPL is non-critical (degraded mode allowed)
    fpl_ok = bool(source_results.get("fpl_api", False))
    if not fpl_ok:
        reasons.append("degraded_non_critical: fpl_api unavailable")

    max_gb = float(cfg.get("storage_policy", {}).get("maximum_size_gb", 1.0))
    storage_ok = repo_size_gb < max_gb
    if not storage_ok:
        reasons.append(f"storage_budget: {repo_size_gb:.3f}GB >= {max_gb:.3f}GB")

    publish_allowed = all([kill_switch_ok, openfootball_ok, ucl_source_ok, storage_ok])

    return SafetyReport(
        kill_switch_ok=kill_switch_ok,
        openfootball_ok=openfootball_ok,
        ucl_source_ok=ucl_source_ok,
        fpl_ok=fpl_ok,
        storage_ok=storage_ok,
        publish_allowed=publish_allowed,
        reasons=reasons,
    )
