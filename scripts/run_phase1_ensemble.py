import math
import requests
import yaml
from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel

HEADERS = {"User-Agent": "football-predictor-v9.1-phase1-ensemble/1.0"}


def parse_score(score_obj):
    if isinstance(score_obj, dict) and "ft" in score_obj and len(score_obj["ft"]) == 2:
        return int(score_obj["ft"][0]), int(score_obj["ft"][1])
    if isinstance(score_obj, list) and len(score_obj) == 2:
        return int(score_obj[0]), int(score_obj[1])
    return None


def score_prob(p_h: float, p_d: float, p_a: float, hg: int, ag: int) -> tuple[float, float]:
    y_h, y_d, y_a = (1, 0, 0) if hg > ag else ((0, 1, 0) if hg == ag else (0, 0, 1))
    brier = (p_h - y_h) ** 2 + (p_d - y_d) ** 2 + (p_a - y_a) ** 2
    ll = -math.log(max(p_h * y_h + p_d * y_d + p_a * y_a, 1e-12))
    return brier, ll


def run_league(league_name: str, filename: str, elo_params: dict, lam_thresh: float, w_elo: float = 0.60) -> None:
    elo = EloEngine(**elo_params)
    pois = OnlinePoissonModel(lambda_threshold=lam_thresh)
    stats = {
        s: {"elo": [0.0, 0.0], "pois": [0.0, 0.0], "blend": [0.0, 0.0], "n": 0, "flags": 0}
        for s in ["2025-26", "2026-27"]
    }

    for idx, season in enumerate(["2024-25", "2025-26", "2026-27"]):
        if idx > 0:
            elo.apply_summer_shrink()
            pois.apply_summer_shrink()
        url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{filename}"
        matches = requests.get(url, headers=HEADERS, timeout=20).json().get("matches", [])
        matches.sort(key=lambda m: m.get("date", ""))

        for m in matches:
            sc = parse_score(m.get("score"))
            if not sc:
                continue
            hg, ag = sc
            h_team, a_team = m["team1"], m["team2"]

            if season != "2024-25":
                eh, ed, ea = elo.predict_1x2(h_team, a_team)
                pp = pois.predict(h_team, a_team)
                bh = w_elo * eh + (1.0 - w_elo) * pp.p_home
                bd = w_elo * ed + (1.0 - w_elo) * pp.p_draw
                ba = w_elo * ea + (1.0 - w_elo) * pp.p_away

                for key, probs in [("elo", (eh, ed, ea)), ("pois", (pp.p_home, pp.p_draw, pp.p_away)), ("blend", (bh, bd, ba))]:
                    b, ll = score_prob(*probs, hg, ag)
                    stats[season][key][0] += b
                    stats[season][key][1] += ll
                stats[season]["n"] += 1
                if pp.manual_review_required:
                    stats[season]["flags"] += 1

            elo.update(h_team, a_team, hg, ag)
            pois.update(h_team, a_team, hg, ag)

    print(f"\n=== {league_name} Ensemble Backtest (w_elo={w_elo:.2f}) ===")
    for s in ["2025-26", "2026-27"]:
        n = stats[s]["n"]
        print(f"  {s} (n={n}, lambda>{lam_thresh} flags={stats[s]['flags']}):")
        for label, key in [("Elo    ", "elo"), ("Poisson", "pois"), ("Blend  ", "blend")]:
            b, ll = stats[s][key][0] / n, stats[s][key][1] / n
            print(f"    {label} -> Log-Loss: {ll:.4f} | Brier: {b:.4f}")


if __name__ == "__main__":
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    lam_thresh = float(cfg.get("provisional_defaults", {}).get("lambda_manual_review_threshold", 4.5))
    run_league("Premier League", "en.1.json", cfg["elo_params"]["epl"], lam_thresh)
    run_league("La Liga", "es.1.json", cfg["elo_params"]["laliga"], lam_thresh)
