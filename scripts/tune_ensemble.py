import math
import requests
import yaml
from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel

HEADERS = {"User-Agent": "football-predictor-v9.1-tune-ensemble/1.0"}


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


def collect_predictions(filename: str, elo_params: dict, lam_thresh: float) -> dict:
    elo = EloEngine(**elo_params)
    pois = OnlinePoissonModel(lambda_threshold=lam_thresh)
    records = {"2025-26": [], "2026-27": []}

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
                records[season].append(((eh, ed, ea), (pp.p_home, pp.p_draw, pp.p_away), hg, ag))
            elo.update(h_team, a_team, hg, ag)
            pois.update(h_team, a_team, hg, ag)
    return records


def eval_weight(rows: list, w_elo: float) -> tuple[float, float]:
    b_sum = ll_sum = 0.0
    for (eh, ed, ea), (ph, pd, pa), hg, ag in rows:
        bh = w_elo * eh + (1.0 - w_elo) * ph
        bd = w_elo * ed + (1.0 - w_elo) * pd
        ba = w_elo * ea + (1.0 - w_elo) * pa
        b, ll = score_prob(bh, bd, ba, hg, ag)
        b_sum += b
        ll_sum += ll
    n = len(rows)
    return b_sum / n, ll_sum / n


def tune_league(name: str, filename: str, elo_params: dict, lam_thresh: float) -> None:
    records = collect_predictions(filename, elo_params, lam_thresh)
    weights = [round(0.50 + 0.05 * i, 2) for i in range(11)]

    best_w, best_val_ll = 1.0, float("inf")
    for w in weights:
        _, val_ll = eval_weight(records["2025-26"], w)
        if val_ll < best_val_ll:
            best_val_ll = val_ll
            best_w = w

    val_b, val_ll = eval_weight(records["2025-26"], best_w)
    hold_b, hold_ll = eval_weight(records["2026-27"], best_w)
    elo_hold_b, elo_hold_ll = eval_weight(records["2026-27"], 1.0)

    print(f"\n=== {name} Ensemble Weight Sweep ===")
    print(f"Best w_elo (2025-26) : {best_w:.2f} (Poisson: {1.0 - best_w:.2f})")
    print(f"2025-26 Val  (n={len(records['2025-26'])}): LL={val_ll:.4f} | Brier={val_b:.4f}")
    print(f"2026-27 Hold (n={len(records['2026-27'])}): Elo-only LL={elo_hold_ll:.4f} (Brier {elo_hold_b:.4f}) -> Blend LL={hold_ll:.4f} (Brier {hold_b:.4f})")


if __name__ == "__main__":
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    lam_thresh = float(cfg.get("provisional_defaults", {}).get("lambda_manual_review_threshold", 4.5))
    tune_league("Premier League", "en.1.json", cfg["elo_params"]["epl"], lam_thresh)
    tune_league("La Liga", "es.1.json", cfg["elo_params"]["laliga"], lam_thresh)
