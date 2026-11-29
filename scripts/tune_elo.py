import itertools
import math
import requests
from src.models.elo_engine import EloEngine

HEADERS = {"User-Agent": "football-predictor-v9.1-phase1-tune/1.0"}


def parse_score(score_obj):
    if isinstance(score_obj, dict) and "ft" in score_obj and len(score_obj["ft"]) == 2:
        return int(score_obj["ft"][0]), int(score_obj["ft"][1])
    if isinstance(score_obj, list) and len(score_obj) == 2:
        return int(score_obj[0]), int(score_obj[1])
    return None


def fetch_seasons(filename: str) -> dict[str, list[tuple[str, str, int, int]]]:
    data = {}
    for season in ["2024-25", "2025-26", "2026-27"]:
        url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{filename}"
        matches = requests.get(url, headers=HEADERS, timeout=20).json().get("matches", [])
        matches.sort(key=lambda m: m.get("date", ""))
        parsed = []
        for m in matches:
            sc = parse_score(m.get("score"))
            if sc:
                parsed.append((m["team1"], m["team2"], sc[0], sc[1]))
        data[season] = parsed
    return data


def evaluate_params(
    seasons_data: dict, k: float, hfa: float, draw_p: float, shrink: float
) -> dict[str, tuple[float, float, int]]:
    engine = EloEngine(k_factor=k, home_advantage=hfa, draw_param=draw_p, summer_shrink=shrink)
    metrics = {}

    for idx, season in enumerate(["2024-25", "2025-26", "2026-27"]):
        if idx > 0:
            engine.apply_summer_shrink()
        brier_sum, logloss_sum, count = 0.0, 0.0, 0
        for h_team, a_team, hg, ag in seasons_data[season]:
            if season != "2024-25":
                p_h, p_d, p_a = engine.predict_1x2(h_team, a_team)
                y_h, y_d, y_a = (1, 0, 0) if hg > ag else ((0, 1, 0) if hg == ag else (0, 0, 1))
                brier_sum += (p_h - y_h) ** 2 + (p_d - y_d) ** 2 + (p_a - y_a) ** 2
                p_true = max(p_h * y_h + p_d * y_d + p_a * y_a, 1e-12)
                logloss_sum += -math.log(p_true)
                count += 1
            engine.update(h_team, a_team, hg, ag)
        if count > 0:
            metrics[season] = (brier_sum / count, logloss_sum / count, count)
    return metrics


def tune_league(league_name: str, filename: str) -> None:
    seasons_data = fetch_seasons(filename)
    base = evaluate_params(seasons_data, k=20.0, hfa=65.0, draw_p=0.65, shrink=0.25)

    k_grid = [12.0, 16.0, 20.0, 24.0, 28.0]
    hfa_grid = [35.0, 50.0, 65.0, 80.0]
    draw_grid = [0.55, 0.65, 0.75, 0.85]
    shrink_grid = [0.15, 0.25, 0.35]

    best_params = None
    best_val_ll = float("inf")
    best_metrics = None

    for k, hfa, draw_p, shrink in itertools.product(k_grid, hfa_grid, draw_grid, shrink_grid):
        m = evaluate_params(seasons_data, k, hfa, draw_p, shrink)
        val_ll = m["2025-26"][1]
        if val_ll < best_val_ll:
            best_val_ll = val_ll
            best_params = (k, hfa, draw_p, shrink)
            best_metrics = m

    k, hfa, draw_p, shrink = best_params
    print(f"\n=== {league_name} Hyperparameter Tuning ===")
    print(f"Best Params (2025-26) : k={k}, home_adv={hfa}, draw_param={draw_p}, summer_shrink={shrink}")
    print(
        f"2025-26 Val  (n={best_metrics['2025-26'][2]}): "
        f"Baseline LL={base['2025-26'][1]:.4f} (Brier {base['2025-26'][0]:.4f}) -> "
        f"Tuned LL={best_metrics['2025-26'][1]:.4f} (Brier {best_metrics['2025-26'][0]:.4f})"
    )
    print(
        f"2026-27 Hold (n={best_metrics['2026-27'][2]}): "
        f"Baseline LL={base['2026-27'][1]:.4f} (Brier {base['2026-27'][0]:.4f}) -> "
        f"Tuned LL={best_metrics['2026-27'][1]:.4f} (Brier {best_metrics['2026-27'][0]:.4f})"
    )


if __name__ == "__main__":
    tune_league("Premier League", "en.1.json")
    tune_league("La Liga", "es.1.json")
