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
    for season in seasons:
        url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{season}/en.1.json"
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"[FAIL] OpenFootball EPL {season}: HTTP {r.status_code}")
            return False
        assert_not_html(r, f"OpenFootball-{season}")
        payload = OpenFootballPayload.model_validate(r.json())
        print(f"[PASS] OpenFootball EPL {season}: {len(payload.matches)} matches")
    return True


def check_clubelo() -> bool:
    target_date = (date.today() - timedelta(days=1)).isoformat()
    url = f"http://api.clubelo.com/{target_date}"
    r = requests.get(url, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        print(f"[FAIL] ClubElo ({target_date}): HTTP {r.status_code}")
        return False
    assert_not_html(r, "ClubElo")
    reader = csv.DictReader(io.StringIO(r.text))
    rows = [ClubEloRow.model_validate(row) for row in list(reader)[:25]]
    print(f"[PASS] ClubElo ({target_date}): validated {len(rows)} sample rows (top club: {rows[0].Club})")
    return True


def check_fpl_api() -> bool:
    url = "https://fantasy.premierleague.com/api/bootstrap-static/"
    r = requests.get(url, headers=HEADERS, timeout=20)
    if r.status_code != 200:
        print(f"[WARN/DEGRADED] FPL API: HTTP {r.status_code}")
        return False
    assert_not_html(r, "FPL API")
    payload = FplBootstrapPayload.model_validate(r.json())
    print(f"[PASS] FPL API: {len(payload.elements)} players validated")
    return True


if __name__ == "__main__":
    results = {
        "openfootball_domestic": check_openfootball_domestic(),
        "clubelo": check_clubelo(),
        "fpl_api": check_fpl_api(),
    }
    print("\nSummary:", results)
    if not (results["openfootball_domestic"] and results["clubelo"]):
        print("Phase -1 critical blockers failed.")
        sys.exit(1)
    print("Phase -1 automated source checks passed.")
