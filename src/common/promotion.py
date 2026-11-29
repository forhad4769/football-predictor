import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List


@dataclass
class PromotionAudit:
    graded_count: int
    min_required: int
    avg_brier: float | None
    avg_logloss: float | None
    sample_size_ok: bool
    performance_ok: bool
    safety_ok: bool
    ready_for_live: bool
    blockers: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def _read_jsonl(path: Path) -> List[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def evaluate_promotion_readiness(
    data_dir: Path,
    min_graded: int = 30,
    max_brier: float = 0.65,
    max_logloss: float = 1.08,
) -> PromotionAudit:
    grades = _read_jsonl(data_dir / "shadow" / "grades.jsonl")
    safety_runs = _read_jsonl(data_dir / "logs" / "safety_runs.jsonl")
    latest = safety_runs[-1] if safety_runs else {}

    graded_count = len(grades)
    sample_size_ok = graded_count >= min_graded

    avg_brier = round(sum(float(g["brier"]) for g in grades) / graded_count, 4) if graded_count else None
    avg_logloss = round(sum(float(g["logloss"]) for g in grades) / graded_count, 4) if graded_count else None
    performance_ok = bool(
        graded_count > 0 and avg_brier is not None and avg_logloss is not None
        and avg_brier < max_brier and avg_logloss < max_logloss
    )

    safety_ok = bool(
        latest.get("openfootball_ok", False)
        and latest.get("ucl_source_ok", False)
        and latest.get("storage_ok", False)
        and int(latest.get("lambda_review_flags", 0)) == 0
    )

    blockers: List[str] = []
    if not sample_size_ok:
        blockers.append(f"Need {min_graded - graded_count} more graded shadow matches ({graded_count}/{min_graded})")
    if not performance_ok:
        blockers.append(f"Shadow metrics must beat Brier < {max_brier} & Log-Loss < {max_logloss}")
    if not safety_ok:
        blockers.append("Latest safety/monitoring run has unresolved gate or lambda flags")

    return PromotionAudit(
        graded_count=graded_count,
        min_required=min_graded,
        avg_brier=avg_brier,
        avg_logloss=avg_logloss,
        sample_size_ok=sample_size_ok,
        performance_ok=performance_ok,
        safety_ok=safety_ok,
        ready_for_live=all([sample_size_ok, performance_ok, safety_ok]),
        blockers=blockers,
    )
