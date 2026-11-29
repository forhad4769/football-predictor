import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
import requests
from src.common.monitoring import run_monitoring
from src.common.safety import evaluate_safety_gates
from src.contracts.sources import (
    FootballDataMatchesPayload,
    FplBootstrapPayload,
    OpenFootballPayload,
)

HEADERS = {"User-Agent": "football-predictor-v9.1-phase0/1.0"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_snapshot(data_dir: Path, run_date: str, source_name: str, raw_bytes: bytes) -> dict:
    snap_dir = data_dir / "snapshots" / run_date
    snap_dir.mkdir(parents=True, exist_ok=True)
    file_path = snap_dir / f"{source_name}.json"
    file_path.write_bytes(raw_bytes)
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "run_date": run_date,
        "source": source_name,
        "file": str(file_path.relative_to(data_dir)),
        "bytes": len(raw_bytes),
        "sha256": sha256_bytes(raw_bytes),
    }


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    run_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    manifest_path = data_dir / "logs" / "snapshots.jsonl"

    source_results = {
        "openfootball_domestic": True,
        "football_data_ucl": False,
        "fpl_api": False,
    }

    # 1. OpenFootball EPL & La Liga 2026-27
    for name, filename in [("epl_2026_27", "en.1.json"), ("laliga_2026_27", "es.1.json")]:
        url = f"https://raw.githubusercontent.com/openfootball/football.json/master/2026-27/{filename}"
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code == 200:
            OpenFootballPayload.model_validate(r.json())
            rec = save_snapshot(data_dir, run_date, name, r.content)
            append_jsonl(manifest_path, rec)
            print(f"[SNAP] {name}: {rec['bytes']} bytes | sha256={rec['sha256'][:12]}...")
        else:
            source_results["openfootball_domestic"] = False
            print(f"[FAIL] {name}: HTTP {r.status_code}")

    # 2. football-data.org UCL 2026-27
    api_key = os.getenv("FOOTBALL_DATA_API_KEY")
    if api_key:
        url = "https://api.football-data.org/v4/competitions/CL/matches?season=2026"
        r = requests.get(url, headers={**HEADERS, "X-Auth-Token": api_key}, timeout=20)
        if r.status_code == 200:
            FootballDataMatchesPayload.model_validate(r.json())
            rec = save_snapshot(data_dir, run_date, "ucl_2026_27", r.content)
            append_jsonl(manifest_path, rec)
            source_results["football_data_ucl"] = True
            print(f"[SNAP] ucl_2026_27: {rec['bytes']} bytes | sha256={rec['sha256'][:12]}...")
        else:
            print(f"[FAIL] ucl_2026_27: HTTP {r.status_code}")
    else:
        print("[FAIL] FOOTBALL_DATA_API_KEY not set")

    # 3. FPL API (non-critical)
    try:
        r = requests.get("https://fantasy.premierleague.com/api/bootstrap-static/", headers=HEADERS, timeout=20)
        if r.status_code == 200:
            FplBootstrapPayload.model_validate(r.json())
            rec = save_snapshot(data_dir, run_date, "fpl_bootstrap", r.content)
            append_jsonl(manifest_path, rec)
            source_results["fpl_api"] = True
            print(f"[SNAP] fpl_bootstrap: {rec['bytes']} bytes | sha256={rec['sha256'][:12]}...")
    except Exception as e:
        print(f"[WARN] fpl_bootstrap skipped: {e}")

    # 4. Run real-time storage, lambda & drift monitoring
    mon = run_monitoring(data_dir, "config.yaml")
    report = evaluate_safety_gates("config.yaml", source_results, repo_size_gb=mon.repo_size_gb)

    combined_record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        **report.to_dict(),
        **mon.to_dict(),
    }
    append_jsonl(data_dir / "logs" / "safety_runs.jsonl", combined_record)
    print("\nSafety & Monitoring Report:", json.dumps(combined_record, indent=2))

    if not (source_results["openfootball_domestic"] and source_results["football_data_ucl"] and report.storage_ok):
        sys.exit(1)


if __name__ == "__main__":
    main()
