import math
import requests
import yaml
from src.models.elo_engine import EloEngine

HEADERS = {"User-Agent": "football-predictor-v9.1-phase1/1.0"}


def parse_score(score_obj):
    if isinstance(score_obj, dict) and "ft" in score_obj and len(score_obj["ft"]) == 2:
        return int(score_obj["ft"][0]), int(score_obj["ft"][1])
    if isinstance(score_obj, list) and len(score_obj) == 2:
        return int(score_obj[0]), int(score_obj[1])
    return None


def backtest_league(league_name: str, filename: str, params: dict) -> None:
    engine = EloEngine(**params)
    seasons = ["2024-25", "2025-26", "2026-27"]
    brier_sum, logloss_sum, evaluated = 0.0, 0.0, 0

    for idx, season in enumerate(seasons):
        if idx > 0:
            engine.apply_summer_shrink()
        url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{filename}"
        matches = requests.get(url, headers=HEADERS, timeout=20).json().get("matches", [])
        matches.sort(key=lambda m: m.get("date", ""))

        for m in matches:
            parsed = parse_score(m.get("score"))
            if not parsed:
                continue
            hg, ag = parsed
            h_team, a_team = m["team1"], m["team2"]

            if season != "2024-25":
                p_h, p_d, p_a = engine.predict_1x2(h_team, a_team)
                y_h, y_d, y_a = (1, 0, 0) if hg > ag else ((0, 1, 0) if hg == ag else (0, 0, 1))
                brier_sum += (p_h - y_h) ** 2 + (p_d - y_d) ** 2 + (p_a - y_a) ** 2
                p_true = max(p_h * y_h + p_d * y_d + p_a * y_a, 1e-12)
                logloss_sum += -math.log(p_true)
                evaluated += 1

            engine.update(h_team, a_team, hg, ag)

    print(f"\n=== {league_name} Tuned Walk-Forward Backtest (2025-26 to 2026-27) ===")
    print(f"Matches evaluated : {evaluated}")
    print(f"Brier Score       : {brier_sum / evaluated:.4f}")
    print(f"Log-Loss          : {logloss_sum / evaluated:.4f}")
    top5 = sorted(engine.ratings.items(), key=lambda x: x[1], reverse=True)[:5]
    print("Current Top 5 Elo :", ", ".join(f"{t} ({r:.0f})" for t, r in top5))


if __name__ == "__main__":
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    backtest_league("Premier League", "en.1.json", cfg["elo_params"]["epl"])
    backtest_league("La Liga", "es.1.json", cfg["elo_params"]["laliga"])
