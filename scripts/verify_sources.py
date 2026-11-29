import csv
import io
import sys
from datetime import date, timedelta
import requests
from src.contracts.sources import (
    ClubEloRow,
    FplBootstrapPayload,
    OpenFootballPayload,
)

HEADERS = {"User-Agent": "football-predictor-v9.1-phase-minus-1/1.0"}


def assert_not_html(resp: requests.Response, name: str) -> None:
    ctype = resp.headers.get("Content-Type", "").lower()
    if "text/html" in ctype or resp.text.lstrip().startswith("<!DOCTYPE"):
        raise RuntimeError(f"[BLOCKED] {name} returned HTML instead of data (HTTP {resp.status_code})")


def check_openfootball_domestic() -> bool:
    seasons = ["2024-25", "2025-26", "2026-27"]
    leagues = [("EPL", "en.1.json"), ("La Liga", "es.1.json")]
    for league_name, filename in leagues:
        for season in seasons:
            url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{filename}"
            try:
                r = requests.get(url, headers=HEADERS, timeout=15)
                if r.status_code != 200:
                    print(f"[FAIL] OpenFootball {league_name} {season}: HTTP {r.status_code}")
                    return False
                assert_not_html(r, f"OpenFootball-{league_name}-{season}")
                payload = OpenFootballPayload.model_validate(r.json())
                print(f"[PASS] OpenFootball {league_name} {season}: {len(payload.matches)} matches")
            except Exception as e:
                print(f"[FAIL] OpenFootball {league_name} {season}: {e}")
                return False
    return True


def check_clubelo() -> bool:
    target_date = (date.today() - timedelta(days=1)).isoformat()
    for scheme in ("http", "https"):
        url = f"{scheme}://api.clubelo.com/{target_date}"
        try:
            r = requests.get(url, headers=HEADERS, timeout=10)
            if r.status_code != 200:
                print(f"[FAIL] ClubElo ({scheme}, {target_date}): HTTP {r.status_code}")
                continue
            assert_not_html(r, "ClubElo")
            reader = csv.DictReader(io.StringIO(r.text))
            rows = [ClubEloRow.model_validate(row) for row in list(reader)[:25]]
            print(f"[PASS] ClubElo ({scheme}, {target_date}): validated {len(rows)} rows (top club: {rows[0].Club})")
            return True
        except requests.RequestException as e:
            print(f"[FAIL] ClubElo ({scheme}, {target_date}): {type(e).__name__}")
    return False


def check_fpl_api() -> bool:
    url = "https://fantasy.premierleague.com/api/bootstrap-static/"
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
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
        "openfootball_domestic": check_openfootball_domestic(),
        "clubelo": check_clubelo(),
        "fpl_api": check_fpl_api(),
    }
    print("\nSummary:", results)
    if not results["openfootball_domestic"]:
        print("Phase -1 critical blocker (OpenFootball) failed.")
        sys.exit(1)
    if not results["clubelo"]:
        print("Phase -1 note: ClubElo unreachable from this IP — in-house Elo engine will be required.")
        sys.exit(1)
    print("Phase -1 automated source checks passed.")
