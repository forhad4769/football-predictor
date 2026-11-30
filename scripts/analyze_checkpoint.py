import hashlib
import json
import math
import random
import sys
from pathlib import Path
from typing import Any


EPS = 1e-12
BOOTSTRAP_SEED = 42
BOOTSTRAP_RESAMPLES = 10_000


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def logloss_1x2(p_h: float, p_d: float, p_a: float, hg: int, ag: int) -> float:
    p_true = p_h if hg > ag else (p_d if hg == ag else p_a)
    return -math.log(max(p_true, EPS))


def brier_1x2(p_h: float, p_d: float, p_a: float, hg: int, ag: int) -> float:
    yh, yd, ya = (1, 0, 0) if hg > ag else ((0, 1, 0) if hg == ag else (0, 0, 1))
    return (p_h - yh) ** 2 + (p_d - yd) ** 2 + (p_a - ya) ** 2


def binary_logloss(p: float, y: int) -> float:
    p_c = min(max(p, EPS), 1.0 - EPS)
    return -(y * math.log(p_c) + (1 - y) * math.log(1.0 - p_c))


def binary_brier(p: float, y: int) -> float:
    return (p - y) ** 2


def paired_bootstrap(
    losses_a: list[float],
    losses_b: list[float],
    n_resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, float]:
    """Paired bootstrap of mean(losses_a - losses_b). Negative = Model A is better."""
    n = len(losses_a)
    if n == 0 or n != len(losses_b):
        return {"n": 0, "mean_diff": 0.0, "se": 0.0, "ci_low": 0.0, "ci_high": 0.0}

    diffs = [a - b for a, b in zip(losses_a, losses_b)]
    obs_mean = sum(diffs) / n
    rng = random.Random(seed)
    boot_means = []
    for _ in range(n_resamples):
        sample_sum = 0.0
        for _ in range(n):
            sample_sum += diffs[rng.randrange(n)]
        boot_means.append(sample_sum / n)

    boot_means.sort()
    mean_b = sum(boot_means) / n_resamples
    var_b = sum((x - mean_b) ** 2 for x in boot_means) / max(1, n_resamples - 1)
    ci_low = boot_means[int(0.025 * n_resamples)]
    ci_high = boot_means[min(n_resamples - 1, int(0.975 * n_resamples))]
    return {
        "n": n,
        "mean_diff": round(obs_mean, 5),
        "se": round(math.sqrt(var_b), 5),
        "ci_low": round(ci_low, 5),
        "ci_high": round(ci_high, 5),
    }


def reliability_bins(rows: list[dict[str, Any]], n_bins: int = 5) -> list[dict[str, Any]]:
    """Reliability bins across all 3 outcome probabilities (H/D/A)."""
    edges = [i / n_bins for i in range(n_bins + 1)]
    bins = [{"bin": f"[{edges[i]:.1f}, {edges[i+1]:.1f}]", "count": 0, "pred_sum": 0.0, "obs_sum": 0.0} for i in range(n_bins)]

    for r in rows:
        hg, ag = r["home_goals"], r["away_goals"]
        outcomes = [
            (r["p_home"], 1 if hg > ag else 0),
            (r["p_draw"], 1 if hg == ag else 0),
            (r["p_away"], 1 if hg < ag else 0),
        ]
        for p, y in outcomes:
            idx = min(n_bins - 1, int(p * n_bins))
            bins[idx]["count"] += 1
            bins[idx]["pred_sum"] += p
            bins[idx]["obs_sum"] += y

    out = []
    for b in bins:
        c = b["count"]
        out.append({
            "bin": b["bin"],
            "count": c,
            "mean_pred": round(b["pred_sum"] / c, 4) if c else None,
            "empirical_freq": round(b["obs_sum"] / c, 4) if c else None,
        })
    return out


def summarize_group(rows: list[dict[str, Any]], formal_compare: bool = True) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}

    ll_primary = [logloss_1x2(r["p_home"], r["p_draw"], r["p_away"], r["home_goals"], r["away_goals"]) for r in rows]
    br_primary = [brier_1x2(r["p_home"], r["p_draw"], r["p_away"], r["home_goals"], r["away_goals"]) for r in rows]
    ll_uniform = [logloss_1x2(1 / 3, 1 / 3, 1 / 3, r["home_goals"], r["away_goals"]) for r in rows]

    summary: dict[str, Any] = {
        "n": n,
        "primary_logloss": round(sum(ll_primary) / n, 4),
        "primary_brier": round(sum(br_primary) / n, 4),
        "uniform_logloss": round(sum(ll_uniform) / n, 4),
        "reliability_bins": reliability_bins(rows),
    }

    # Goal-market metrics (Schema v2 rows only)
    v2_rows = [r for r in rows if r.get("p_over_2_5") is not None and r.get("p_btts") is not None]
    if v2_rows:
        ou_ll = [binary_logloss(r["p_over_2_5"], 1 if (r["home_goals"] + r["away_goals"]) >= 3 else 0) for r in v2_rows]
        ou_br = [binary_brier(r["p_over_2_5"], 1 if (r["home_goals"] + r["away_goals"]) >= 3 else 0) for r in v2_rows]
        bt_ll = [binary_logloss(r["p_btts"], 1 if (r["home_goals"] >= 1 and r["away_goals"] >= 1) else 0) for r in v2_rows]
        bt_br = [binary_brier(r["p_btts"], 1 if (r["home_goals"] >= 1 and r["away_goals"] >= 1) else 0) for r in v2_rows]
        summary["goal_markets_v2"] = {
            "n_v2": len(v2_rows),
            "ou25_logloss": round(sum(ou_ll) / len(v2_rows), 4),
            "ou25_brier": round(sum(ou_br) / len(v2_rows), 4),
            "btts_logloss": round(sum(bt_ll) / len(v2_rows), 4),
            "btts_brier": round(sum(bt_br) / len(v2_rows), 4),
        }

    if formal_compare:
        summary["bootstrap_vs_uniform_ll"] = paired_bootstrap(ll_primary, ll_uniform)
        elo_rows = [r for r in rows if isinstance(r.get("p_elo"), dict)]
        if elo_rows:
            ll_p_sub = [logloss_1x2(r["p_home"], r["p_draw"], r["p_away"], r["home_goals"], r["away_goals"]) for r in elo_rows]
            ll_e_sub = [logloss_1x2(r["p_elo"]["home"], r["p_elo"]["draw"], r["p_elo"]["away"], r["home_goals"], r["away_goals"]) for r in elo_rows]
            summary["bootstrap_vs_elo_only_ll"] = paired_bootstrap(ll_p_sub, ll_e_sub)

    return summary


def decide_checkpoint(domestic_summary: dict[str, Any]) -> str:
    n = domestic_summary.get("n", 0)
    if n < 100:
        return "PENDING_CHECKPOINT_1"
    if n < 300:
        return "CHECKPOINT_1_MONITOR"

    if domestic_summary["primary_logloss"] >= 1.08 or domestic_summary["primary_brier"] >= 0.65:
        return "FAIL_CALIBRATION_OR_EDGE"
    vs_unif = domestic_summary.get("bootstrap_vs_uniform_ll", {})
    if vs_unif.get("ci_high", 0.0) >= 0.0:
        return "FAIL_CALIBRATION_OR_EDGE"

    vs_elo = domestic_summary.get("bootstrap_vs_elo_only_ll")
    if vs_elo and vs_elo["ci_low"] <= 0.0 <= vs_elo["ci_high"]:
        return "INCONCLUSIVE_KEEP_IN_SHADOW"
    return "PASS_CHECKPOINT_2"


def join_graded(forecasts: list[dict[str, Any]], grades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    f_map = {(f["match_id"], f["fixture_version_id"], f["forecast_stage"]): f for f in forecasts}
    joined = []
    for g in grades:
        key = (g["match_id"], g["fixture_version_id"], g["forecast_stage"])
        if key in f_map:
            merged = {**f_map[key], "home_goals": g["home_goals"], "away_goals": g["away_goals"], "graded_utc": g.get("graded_utc")}
            joined.append(merged)
    return joined


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    forecasts = read_jsonl(data_dir / "shadow" / "forecasts.jsonl")
    grades = read_jsonl(data_dir / "shadow" / "grades.jsonl")
    joined = join_graded(forecasts, grades)

    domestic = [r for r in joined if r.get("competition") in {"epl", "laliga"}]
    epl = [r for r in domestic if r.get("competition") == "epl"]
    laliga = [r for r in domestic if r.get("competition") == "laliga"]
    ucl = [r for r in joined if r.get("competition") == "ucl"]

    dom_summary = summarize_group(domestic, formal_compare=True)
    report = {
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "decision": decide_checkpoint(dom_summary),
        "pooled_domestic_primary": dom_summary,
        "secondary_epl": summarize_group(epl, formal_compare=True),
        "secondary_laliga": summarize_group(laliga, formal_compare=True),
        "ucl_descriptive_only": summarize_group(ucl, formal_compare=False),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
