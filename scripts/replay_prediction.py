import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def find_forecast(
    forecasts: list[dict[str, Any]],
    match_id: str,
    fixture_version_id: str | None = None,
    forecast_stage: str | None = None,
) -> dict[str, Any]:
    matches = [f for f in forecasts if f.get("match_id") == match_id]
    if fixture_version_id:
        matches = [f for f in matches if f.get("fixture_version_id") == fixture_version_id]
    if forecast_stage:
        matches = [f for f in matches if f.get("forecast_stage") == forecast_stage]
    if not matches:
        raise ValueError(f"No forecast found for match_id={match_id}")
    return matches[-1]


def load_snapshot_matches(snapshot_files: list[Path], cutoff_date: str) -> list[dict[str, Any]]:
    """Load completed OpenFootball-format matches strictly before cutoff_date."""
    completed: list[dict[str, Any]] = []
    for fp in sorted(snapshot_files):
        data = json.loads(fp.read_text(encoding="utf-8"))
        for m in data.get("matches", []):
            m_date = str(m.get("date", ""))[:10]
            score = (m.get("score") or {}).get("ft")
            if not (m_date and m_date < cutoff_date and isinstance(score, list) and len(score) == 2):
                continue
            completed.append({
                "date": m_date,
                "home_team": m["team1"],
                "away_team": m["team2"],
                "home_goals": int(score[0]),
                "away_goals": int(score[1]),
            })
    completed.sort(key=lambda x: x["date"])
    return completed


def replay_forecast(
    target: dict[str, Any],
    historical_matches: list[dict[str, Any]],
    tol: float = 1e-4,
    elo_kwargs: dict[str, Any] | None = None,
    pois_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Rebuild a forecast from historical matches and assert identical probabilities."""
    elo = EloEngine(**(elo_kwargs or {}))
    pois = OnlinePoissonModel(**(pois_kwargs or {}))

    for m in historical_matches:
        elo.update(m["home_team"], m["away_team"], m["home_goals"], m["away_goals"])
        pois.update(m["home_team"], m["away_team"], m["home_goals"], m["away_goals"])

    weights = target.get("blend_weights")
    if isinstance(weights, dict):
        w_elo = float(weights.get("elo", 0.8))
        w_dc = float(weights.get("dc", 1.0 - w_elo))
    else:
        w_elo = 0.8 if target.get("competition") == "epl" else 1.0
        w_dc = 1.0 - w_elo

    eh, ed, ea = elo.predict_1x2(target["home_team"], target["away_team"])
    pp = pois.predict(target["home_team"], target["away_team"])

    replayed = {
        "p_home": round(w_elo * eh + w_dc * pp.p_home, 4),
        "p_draw": round(w_elo * ed + w_dc * pp.p_draw, 4),
        "p_away": round(w_elo * ea + w_dc * pp.p_away, 4),
        "p_over_2_5": round(pp.p_over_2_5, 4),
        "p_btts": round(pp.p_btts, 4),
    }

    diffs: dict[str, float] = {}
    for field in ("p_home", "p_draw", "p_away"):
        diffs[field] = round(abs(replayed[field] - float(target[field])), 6)

    if target.get("schema_version", 1) >= 2:
        for field in ("p_over_2_5", "p_btts"):
            if target.get(field) is not None:
                diffs[field] = round(abs(replayed[field] - float(target[field])), 6)

    max_diff = max(diffs.values()) if diffs else 0.0
    passed = max_diff <= tol
    return {
        "match_id": target["match_id"],
        "fixture_version_id": target.get("fixture_version_id"),
        "forecast_stage": target.get("forecast_stage"),
        "passed": passed,
        "max_diff": max_diff,
        "tolerance": tol,
        "diffs": diffs,
        "logged": {k: target.get(k) for k in diffs},
        "replayed": {k: replayed[k] for k in diffs},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic forecast replay audit tool.")
    parser.add_argument("--match-id", required=True, help="Target match_id from shadow/forecasts.jsonl")
    parser.add_argument("--data-dir", default="data-repo", help="Path to football-predictor-data checkout")
    parser.add_argument("--snapshot-glob", required=True, help="Glob for archived snapshot JSON files")
    parser.add_argument("--tol", type=float, default=1e-4, help="Max allowed probability drift (default 1e-4)")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    forecasts = read_jsonl(data_dir / "shadow" / "forecasts.jsonl")
    target = find_forecast(forecasts, args.match_id)

    snapshot_files = sorted(Path(".").glob(args.snapshot_glob))
    if not snapshot_files:
        print(f"[FAIL] No snapshot files matched: {args.snapshot_glob}", file=sys.stderr)
        sys.exit(2)

    hist = load_snapshot_matches(snapshot_files, cutoff_date=target["match_date"])
    result = replay_forecast(target, hist, tol=args.tol)
    print(json.dumps(result, indent=2))
    if not result["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
