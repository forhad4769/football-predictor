import json
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import requests
import yaml
from src.models.elo_engine import EloEngine
from src.features.fpl_availability import load_epl_availability, lookup_team_availability
from src.models.poisson import OnlinePoissonModel

HEADERS = {"User-Agent": "football-predictor-v9.1-phase2-shadow/1.0"}


def parse_score(score_obj):
    if isinstance(score_obj, dict) and "ft" in score_obj and len(score_obj["ft"]) == 2:
        return int(score_obj["ft"][0]), int(score_obj["ft"][1])
    if isinstance(score_obj, list) and len(score_obj) == 2:
        return int(score_obj[0]), int(score_obj[1])
    return None


def parse_ucl_90min_score(score_obj: dict):
    # Strictly prefer 90-minute regularTime if ET/penalties occurred
    reg = score_obj.get("regularTime") or {}
    if reg.get("home") is not None and reg.get("away") is not None:
        return int(reg["home"]), int(reg["away"])
    ft = score_obj.get("fullTime") or {}
    if ft.get("home") is not None and ft.get("away") is not None:
        return int(ft["home"]), int(ft["away"])
    return None


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def make_match_id(league_key: str, season: str, home: str, away: str) -> str:
    slug = lambda s: "".join(c.lower() if c.isalnum() else "_" for c in s).strip("_")
    return f"{league_key}_{season}_{slug(home)}_vs_{slug(away)}"


def run_shadow_league(
    league_key: str,
    filename: str,
    cfg: dict,
    existing_keys: set[tuple],
    forecasts_path: Path,
    completed_lookup: dict[str, tuple[int, int]],
    fpl_avail: dict | None = None,
) -> int:
    elo = EloEngine(**cfg["elo_params"][league_key])
    lam_thresh = float(cfg["provisional_defaults"]["lambda_manual_review_threshold"])
    pois = OnlinePoissonModel(lambda_threshold=lam_thresh)
    w_elo = float(cfg["ensemble_weights"][league_key]["w_elo"])
    w_pois = float(cfg["ensemble_weights"][league_key]["w_poisson"])

    today = date.today()
    horizon = today + timedelta(days=7)
    new_forecasts = 0

    for idx, season in enumerate(["2024-25", "2025-26", "2026-27"]):
        if idx > 0:
            elo.apply_summer_shrink()
            pois.apply_summer_shrink()
        url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{filename}"
        matches = requests.get(url, headers=HEADERS, timeout=20).json().get("matches", [])
        matches.sort(key=lambda m: m.get("date", ""))

        for m in matches:
            h_team, a_team = m["team1"], m["team2"]
            m_date_str = m.get("date", "")
            sc = parse_score(m.get("score"))
            match_id = make_match_id(league_key, season, h_team, a_team)

            if sc:
                elo.update(h_team, a_team, sc[0], sc[1])
                pois.update(h_team, a_team, sc[0], sc[1])
                if season == "2026-27":
                    completed_lookup[match_id] = sc
                continue

            if season != "2026-27" or not m_date_str:
                continue

            try:
                m_date = date.fromisoformat(m_date_str[:10])
            except ValueError:
                continue

            if today <= m_date <= horizon:
                fixture_version_id = f"v1_{m_date.isoformat()}"
                stage = "daily_0615_utc"
                key = (match_id, fixture_version_id, stage)
                if key in existing_keys:
                    continue

                eh, ed, ea = elo.predict_1x2(h_team, a_team)
                pp = pois.predict(h_team, a_team)
                p_home = w_elo * eh + w_pois * pp.p_home
                p_draw = w_elo * ed + w_pois * pp.p_draw
                p_away = w_elo * ea + w_pois * pp.p_away

                rec = {
                    "match_id": match_id,
                    "fixture_version_id": fixture_version_id,
                    "forecast_stage": stage,
                    "hours_to_kickoff": None,
                    "kickoff_confidence": "DATE_ONLY",
                    "competition": league_key,
                    "match_date": m_date.isoformat(),
                    "home_team": h_team,
                    "away_team": a_team,
                    "model_version": cfg["system"]["version"],
                    "blend_weights": {"elo": w_elo, "dc": w_pois},
                    "p_home": round(p_home, 4),
                    "p_draw": round(p_draw, 4),
                    "p_away": round(p_away, 4),
                    "p_elo": {"home": round(eh, 4), "draw": round(ed, 4), "away": round(ea, 4)},
                    "p_dc": {"home": round(pp.p_home, 4), "draw": round(pp.p_draw, 4), "away": round(pp.p_away, 4)},
                    "schema_version": 2,
                    "lambda_home": round(pp.lambda_home, 3),
                    "lambda_away": round(pp.lambda_away, 3),
                    "p_over_2_5": round(pp.p_over_2_5, 4),
                    "p_under_2_5": round(1.0 - pp.p_over_2_5, 4),
                    "p_btts": round(pp.p_btts, 4),
                    "manual_review_required": pp.manual_review_required,
                    "fpl_home_missing": (lookup_team_availability(fpl_avail or {}, h_team).missing_key_count if league_key == "epl" and lookup_team_availability(fpl_avail or {}, h_team) else None),
                    "fpl_away_missing": (lookup_team_availability(fpl_avail or {}, a_team).missing_key_count if league_key == "epl" and lookup_team_availability(fpl_avail or {}, a_team) else None),
                    "fpl_availability_warning": bool(league_key == "epl" and any((lookup_team_availability(fpl_avail or {}, t) and lookup_team_availability(fpl_avail or {}, t).risk_level == "HIGH") for t in (h_team, a_team))),
                    "publish_enabled": bool(cfg["system"].get("publish_enabled", False)),
                    "created_utc": datetime.now(timezone.utc).isoformat(),
                }
                append_jsonl(forecasts_path, rec)
                existing_keys.add(key)
                new_forecasts += 1
                print(
                    f"[SHADOW] {league_key.upper()} {m_date} | {h_team} vs {a_team} -> "
                    f"H:{p_home:.2%} D:{p_draw:.2%} A:{p_away:.2%}"
                )

    return new_forecasts


def run_shadow_ucl(
    cfg: dict,
    existing_keys: set[tuple],
    forecasts_path: Path,
    completed_lookup: dict[str, tuple[int, int]],
    fpl_avail: dict | None = None,
) -> int:
    api_key = os.getenv("FOOTBALL_DATA_API_KEY")
    if not api_key:
        print("[WARN] FOOTBALL_DATA_API_KEY not set; skipping UCL shadow run.")
        return 0

    elo = EloEngine(**cfg["elo_params"]["ucl"])
    lam_thresh = float(cfg["provisional_defaults"]["lambda_manual_review_threshold"])
    pois = OnlinePoissonModel(lambda_threshold=lam_thresh)
    w_elo = float(cfg["ensemble_weights"]["ucl"]["w_elo"])
    w_pois = float(cfg["ensemble_weights"]["ucl"]["w_poisson"])

    today = date.today()
    horizon = today + timedelta(days=7)
    new_forecasts = 0
    headers = {**HEADERS, "X-Auth-Token": api_key}

    for idx, season_year in enumerate([2025, 2026]):
        if idx > 0:
            elo.apply_summer_shrink()
            pois.apply_summer_shrink()
        url = f"https://api.football-data.org/v4/competitions/CL/matches?season={season_year}"
        r = requests.get(url, headers=headers, timeout=20)
        if r.status_code != 200:
            print(f"[WARN] UCL {season_year} fetch returned HTTP {r.status_code}; skipping season.")
            continue

        matches = r.json().get("matches", [])
        matches.sort(key=lambda m: m.get("utcDate", ""))

        for m in matches:
            h_team = (m.get("homeTeam") or {}).get("name")
            a_team = (m.get("awayTeam") or {}).get("name")
            if not h_team or not a_team:
                continue

            match_id = f"ucl_{season_year}_{m['id']}"
            status = m.get("status", "")
            sc = parse_ucl_90min_score(m.get("score") or {})

            if status == "FINISHED" and sc:
                elo.update(h_team, a_team, sc[0], sc[1])
                pois.update(h_team, a_team, sc[0], sc[1])
                if season_year == 2026:
                    completed_lookup[match_id] = sc
                continue

            if season_year != 2026 or status not in ("SCHEDULED", "TIMED"):
                continue

            utc_str = m.get("utcDate", "")
            try:
                m_date = date.fromisoformat(utc_str[:10])
            except ValueError:
                continue

            if today <= m_date <= horizon:
                fixture_version_id = f"v1_{utc_str[:16]}Z"
                stage = "daily_0615_utc"
                key = (match_id, fixture_version_id, stage)
                if key in existing_keys:
                    continue

                now_utc = datetime.now(timezone.utc)
                try:
                    ko_dt = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
                    hours_to_ko = round((ko_dt - now_utc).total_seconds() / 3600.0, 2)
                except ValueError:
                    hours_to_ko = None

                eh, ed, ea = elo.predict_1x2(h_team, a_team)
                pp = pois.predict(h_team, a_team)
                p_home = w_elo * eh + w_pois * pp.p_home
                p_draw = w_elo * ed + w_pois * pp.p_draw
                p_away = w_elo * ea + w_pois * pp.p_away

                rec = {
                    "match_id": match_id,
                    "fixture_version_id": fixture_version_id,
                    "forecast_stage": stage,
                    "hours_to_kickoff": hours_to_ko,
                    "kickoff_confidence": "MEDIUM",
                    "competition": "ucl",
                    "match_date": m_date.isoformat(),
                    "home_team": h_team,
                    "away_team": a_team,
                    "model_version": cfg["system"]["version"],
                    "blend_weights": {"elo": w_elo, "dc": w_pois},
                    "p_home": round(p_home, 4),
                    "p_draw": round(p_draw, 4),
                    "p_away": round(p_away, 4),
                    "p_elo": {"home": round(eh, 4), "draw": round(ed, 4), "away": round(ea, 4)},
                    "p_dc": {"home": round(pp.p_home, 4), "draw": round(pp.p_draw, 4), "away": round(pp.p_away, 4)},
                    "schema_version": 2,
                    "lambda_home": round(pp.lambda_home, 3),
                    "lambda_away": round(pp.lambda_away, 3),
                    "p_over_2_5": round(pp.p_over_2_5, 4),
                    "p_under_2_5": round(1.0 - pp.p_over_2_5, 4),
                    "p_btts": round(pp.p_btts, 4),
                    "manual_review_required": pp.manual_review_required,
                    "fpl_home_missing": None,
                    "fpl_away_missing": None,
                    "fpl_availability_warning": False,
                    "publish_enabled": bool(cfg["system"].get("publish_enabled", False)),
                    "created_utc": datetime.now(timezone.utc).isoformat(),
                }
                append_jsonl(forecasts_path, rec)
                existing_keys.add(key)
                new_forecasts += 1
                print(
                    f"[SHADOW] UCL {m_date} | {h_team} vs {a_team} -> "
                    f"H:{p_home:.2%} D:{p_draw:.2%} A:{p_away:.2%}"
                )

    return new_forecasts


def grade_forecasts(
    forecasts_path: Path, grades_path: Path, completed_lookup: dict[str, tuple[int, int]]
) -> int:
    forecasts = read_jsonl(forecasts_path)
    graded_keys = {
        (g["match_id"], g["fixture_version_id"], g["forecast_stage"])
        for g in read_jsonl(grades_path)
    }
    newly_graded = 0

    for f in forecasts:
        key = (f["match_id"], f["fixture_version_id"], f["forecast_stage"])
        if key in graded_keys or f["match_id"] not in completed_lookup:
            continue
        hg, ag = completed_lookup[f["match_id"]]
        y_h, y_d, y_a = (1, 0, 0) if hg > ag else ((0, 1, 0) if hg == ag else (0, 0, 1))
        brier = (f["p_home"] - y_h) ** 2 + (f["p_draw"] - y_d) ** 2 + (f["p_away"] - y_a) ** 2
        p_true = max(f["p_home"] * y_h + f["p_draw"] * y_d + f["p_away"] * y_a, 1e-12)
        logloss = -math.log(p_true)

        grade_rec = {
            "match_id": f["match_id"],
            "fixture_version_id": f["fixture_version_id"],
            "forecast_stage": f["forecast_stage"],
            "competition": f["competition"],
            "home_goals": hg,
            "away_goals": ag,
            "brier": round(brier, 4),
            "logloss": round(logloss, 4),
            "graded_utc": datetime.now(timezone.utc).isoformat(),
        }
        append_jsonl(grades_path, grade_rec)
        graded_keys.add(key)
        newly_graded += 1
        print(f"[GRADED] {f['match_id']} ({hg}-{ag}) -> Brier:{brier:.4f} LL:{logloss:.4f}")

    return newly_graded


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    forecasts_path = data_dir / "shadow" / "forecasts.jsonl"
    grades_path = data_dir / "shadow" / "grades.jsonl"
    existing_keys = {
        (r["match_id"], r["fixture_version_id"], r["forecast_stage"])
        for r in read_jsonl(forecasts_path)
    }
    completed_lookup: dict[str, tuple[int, int]] = {}

    total_new = 0
    fpl_avail = load_epl_availability(data_dir)
    for league_key, filename in [("epl", "en.1.json"), ("laliga", "es.1.json")]:
        total_new += run_shadow_league(
            league_key, filename, cfg, existing_keys, forecasts_path, completed_lookup, fpl_avail=fpl_avail
        )

    total_new += run_shadow_ucl(cfg, existing_keys, forecasts_path, completed_lookup)
    total_graded = grade_forecasts(forecasts_path, grades_path, completed_lookup)
    print(f"\nPhase 2 Shadow Run Complete: {total_new} new forecasts, {total_graded} newly graded.")


if __name__ == "__main__":
    main()
