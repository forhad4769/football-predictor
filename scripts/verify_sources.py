import os
import sys
import yaml
import requests
from src.contracts.sources import (
    FootballDataMatchesPayload,
    FplBootstrapPayload,
    OpenFootballPayload,
)

HEADERS = {"User-Agent": "football-predictor-v9.1-phase-minus-1/1.0"}


def assert_not_html(resp: requests.Response, name: str) -> None:
    ctype = resp.headers.get("Content-Type", "").lower()
    if "text/html" in ctype or resp.text.lstrip().startswith("<!DOCTYPE"):
        raise RuntimeError(f"[BLOCKED] {name} returned HTML instead of data (HTTP {resp.status_code})")


def check_kill_switch() -> bool:
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if cfg.get("system", {}).get("publish_enabled", True) is False:
        print("[PASS] Global kill switch verified: publish_enabled=false")
        return True
    print("[FAIL] Global kill switch must be false during Phase -1")
    return False


def check_openfootball_domestic() -> bool:
    for league_name, filename in [("EPL", "en.1.json"), ("La Liga", "es.1.json")]:
        for season in ["2024-25", "2025-26", "2026-27"]:
            url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{filename}"
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                print(f"[FAIL] OpenFootball {league_name} {season}: HTTP {r.status_code}")
                return False
            assert_not_html(r, f"OpenFootball-{league_name}-{season}")
            payload = OpenFootballPayload.model_validate(r.json())
            print(f"[PASS] OpenFootball {league_name} {season}: {len(payload.matches)} matches")
    return True


def check_football_data_ucl() -> bool:
    api_key = os.getenv("FOOTBALL_DATA_API_KEY")
    if not api_key:
        print("[FAIL] FOOTBALL_DATA_API_KEY environment variable is not set")
        return False
    url = "https://api.football-data.org/v4/competitions/CL/matches?season=2026"
    headers = {**HEADERS, "X-Auth-Token": api_key}
    r = requests.get(url, headers=headers, timeout=15)
    if r.status_code != 200:
        print(f"[FAIL] football-data.org UCL 2026-27: HTTP {r.status_code} ({r.text[:120]})")
        return False
    assert_not_html(r, "football-data.org-UCL")
    payload = FootballDataMatchesPayload.model_validate(r.json())
    print(f"[PASS] football-data.org UCL 2026-27: {len(payload.matches)} matches validated")
    return True


def check_fpl_api() -> bool:
    try:
        r = requests.get("https://fantasy.premierleague.com/api/bootstrap-static/", headers=HEADERS, timeout=15)
        if r.status_code != 200:
            print(f"[WARN/DEGRADED] FPL API: HTTP {r.status_code}")
            return False
        assert_not_html(r, "FPL API")
        payload = FplBootstrapPayload.model_validate(r.json())
        print(f"[PASS] FPL API: {len(payload.elements)} players validated")
        return True
    except Exception as e:
        print(f"[WARN/DEGRADED] FPL API: {e}")
        return False


if __name__ == "__main__":
    results = {
        "kill_switch": check_kill_switch(),
        "openfootball_domestic": check_openfootball_domestic(),
        "football_data_ucl": check_football_data_ucl(),
        "fpl_api": check_fpl_api(),
    }
    print("\nSummary:", results)
    if not (results["kill_switch"] and results["openfootball_domestic"] and results["football_data_ucl"]):
        sys.exit(1)
    print("Phase -1 automated source checks passed.")
