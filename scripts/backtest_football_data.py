import argparse
import csv
import io
import json
import math
import urllib.request
from pathlib import Path
from typing import Any

from scripts.analyze_checkpoint import (
    binary_brier,
    binary_logloss,
    brier_1x2,
    logloss_1x2,
    paired_bootstrap,
)
from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel


DEFAULT_SEASONS = ["2021", "2122", "2223", "2324", "2425", "2526"]
BASE_URL = "https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"

# Priority order for closing / market odds columns in Football-Data.co.uk CSVs
ODDS_COLUMN_SETS = [
    ("PSCH", "PSCD", "PSCA"),      # Pinnacle closing
    ("B365CH", "B365CD", "B365CA"), # Bet365 closing
    ("PSH", "PSD", "PSA"),          # Pinnacle pre-match
    ("B365H", "B365D", "B365A"),    # Bet365 pre-match
]


def devig_1x2(oh: float, od: float, oa: float) -> tuple[float, float, float] | None:
    if oh <= 1.0 or od <= 1.0 or oa <= 1.0:
        return None
    inv_h, inv_d, inv_a = 1.0 / oh, 1.0 / od, 1.0 / oa
    total = inv_h + inv_d + inv_a
    if total <= 0:
        return None
    return (inv_h / total, inv_d / total, inv_a / total)


def extract_market_probs(row: dict[str, str]) -> tuple[float, float, float] | None:
    for ch, cd, ca in ODDS_COLUMN_SETS:
        try:
            oh = float(row.get(ch, "") or 0)
            od = float(row.get(cd, "") or 0)
            oa = float(row.get(ca, "") or 0)
        except ValueError:
            continue
        probs = devig_1x2(oh, od, oa)
        if probs is not None:
            return probs
    return None


def fetch_season_csv(league: str, season: str, cache_dir: Path) -> str:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{league}_{season}.csv"
    if cached.exists():
        return cached.read_text(encoding="utf-8-sig", errors="replace")

    url = BASE_URL.format(season=season, league=league)
    req = urllib.request.Request(url, headers={"User-Agent": "football-predictor-backtest/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        text = resp.read().decode("utf-8-sig", errors="replace")
    cached.write_text(text, encoding="utf-8")
    return text


def parse_matches(csv_text: str) -> list[dict[str, Any]]:
    rows = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for r in reader:
        h = (r.get("HomeTeam") or "").strip()
        a = (r.get("AwayTeam") or "").strip()
        fthg = (r.get("FTHG") or "").strip()
        ftag = (r.get("FTAG") or "").strip()
        if not (h and a and fthg.isdigit() and ftag.isdigit()):
            continue
        rows.append({
            "date": (r.get("Date") or "").strip(),
            "home_team": h,
            "away_team": a,
            "home_goals": int(fthg),
            "away_goals": int(ftag),
            "market_probs": extract_market_probs(r),
        })
    return rows


def run_walk_forward(
    season_matches: dict[str, list[dict[str, Any]]],
    w_elo: float = 0.8,
    burn_in_seasons: int = 1,
    elo_kwargs: dict[str, Any] | None = None,
    pois_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    w_pois = 1.0 - w_elo
    elo = EloEngine(**(elo_kwargs or {}))
    pois = OnlinePoissonModel(**(pois_kwargs or {}))

    ll_blend, ll_elo, ll_dc, ll_mkt = [], [], [], []
    br_blend, br_mkt = [], []
    ou_ll, ou_br, btts_ll, btts_br = [], [], [], []
    ll_blend_with_mkt = []

    for idx, (season, matches) in enumerate(season_matches.items()):
        if idx > 0:
            elo.apply_summer_shrink()
            pois.apply_summer_shrink()

        evaluate = idx >= burn_in_seasons
        for m in matches:
            h, a, hg, ag = m["home_team"], m["away_team"], m["home_goals"], m["away_goals"]

            if evaluate:
                eh, ed, ea = elo.predict_1x2(h, a)
                pp = pois.predict(h, a)
                ph = w_elo * eh + w_pois * pp.p_home
                pd = w_elo * ed + w_pois * pp.p_draw
                pa = w_elo * ea + w_pois * pp.p_away

                l_b = logloss_1x2(ph, pd, pa, hg, ag)
                ll_blend.append(l_b)
                br_blend.append(brier_1x2(ph, pd, pa, hg, ag))
                ll_elo.append(logloss_1x2(eh, ed, ea, hg, ag))
                ll_dc.append(logloss_1x2(pp.p_home, pp.p_draw, pp.p_away, hg, ag))

                y_ou = 1 if (hg + ag) >= 3 else 0
                y_btts = 1 if (hg >= 1 and ag >= 1) else 0
                ou_ll.append(binary_logloss(pp.p_over_2_5, y_ou))
                ou_br.append(binary_brier(pp.p_over_2_5, y_ou))
                btts_ll.append(binary_logloss(pp.p_btts, y_btts))
                btts_br.append(binary_brier(pp.p_btts, y_btts))

                if m["market_probs"] is not None:
                    mh, md, ma = m["market_probs"]
                    ll_blend_with_mkt.append(l_b)
                    ll_mkt.append(logloss_1x2(mh, md, ma, hg, ag))
                    br_mkt.append(brier_1x2(mh, md, ma, hg, ag))

            # Strictly update AFTER predicting
            elo.update(h, a, hg, ag)
            pois.update(h, a, hg, ag)

    n = len(ll_blend)
    if n == 0:
        return {"n_evaluated": 0}

    report: dict[str, Any] = {
        "n_evaluated": n,
        "w_elo": w_elo,
        "w_dc": round(w_pois, 4),
        "primary_logloss": round(sum(ll_blend) / n, 4),
        "primary_brier": round(sum(br_blend) / n, 4),
        "elo_only_logloss": round(sum(ll_elo) / n, 4),
        "dc_only_logloss": round(sum(ll_dc) / n, 4),
        "goal_markets": {
            "ou25_logloss": round(sum(ou_ll) / n, 4),
            "ou25_brier": round(sum(ou_br) / n, 4),
            "btts_logloss": round(sum(btts_ll) / n, 4),
            "btts_brier": round(sum(btts_br) / n, 4),
        },
        "bootstrap_vs_elo_only_ll": paired_bootstrap(ll_blend, ll_elo, n_resamples=2000),
    }

    if ll_mkt:
        nm = len(ll_mkt)
        report["closing_odds_benchmark"] = {
            "n_with_odds": nm,
            "market_logloss": round(sum(ll_mkt) / nm, 4),
            "market_brier": round(sum(br_mkt) / nm, 4),
            "bootstrap_primary_vs_market_ll": paired_bootstrap(ll_blend_with_mkt, ll_mkt, n_resamples=2000),
        }

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Walk-forward historical backtest on Football-Data.co.uk CSVs.")
    parser.add_argument("--league", default="E0", help="League code: E0 (EPL), SP1 (La Liga)")
    parser.add_argument("--seasons", nargs="+", default=DEFAULT_SEASONS, help="Season codes, e.g. 2021 2122 2223 2324 2425")
    parser.add_argument("--w-elo", type=float, default=0.8, help="Elo blend weight (default 0.8 for EPL, 1.0 for La Liga)")
    parser.add_argument("--burn-in", type=int, default=1, help="Number of initial seasons used only for warm-up")
    parser.add_argument("--cache-dir", default=".cache/football_data", help="Local CSV cache directory")
    args = parser.parse_args()

    cache_dir = Path(args.cache_dir)
    season_matches: dict[str, list[dict[str, Any]]] = {}
    for s in args.seasons:
        try:
            csv_text = fetch_season_csv(args.league, s, cache_dir)
            matches = parse_matches(csv_text)
            if matches:
                season_matches[s] = matches
        except Exception as exc:
            print(f"[WARN] Skipping {args.league} {s}: {exc}")

    result = {
        "league": args.league,
        "seasons_loaded": list(season_matches.keys()),
        **run_walk_forward(season_matches, w_elo=args.w_elo, burn_in_seasons=args.burn_in),
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
