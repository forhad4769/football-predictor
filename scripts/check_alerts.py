import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
import requests


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def evaluate_alerts(data_dir: Path) -> list[str]:
    runs = _read_jsonl(data_dir / "logs" / "safety_runs.jsonl")
    if not runs:
        return ["No safety_runs.jsonl records found."]

    latest = runs[-1]
    alerts: list[str] = []

    if not latest.get("openfootball_ok", False):
        alerts.append("CRITICAL: OpenFootball domestic feed failed validation.")
    if not latest.get("ucl_source_ok", False):
        alerts.append("CRITICAL: football-data.org UCL feed failed validation.")
    if not latest.get("storage_ok", False):
        alerts.append(f"CRITICAL: Storage cap exceeded ({latest.get('repo_size_gb', 0):.4f} GB).")
    elif latest.get("storage_status") == "WARNING":
        alerts.append(f"WARNING: Repo size crossed warning threshold ({latest.get('repo_size_gb', 0):.4f} GB).")

    lam_flags = int(latest.get("lambda_review_flags", 0))
    if lam_flags > 0:
        alerts.append(f"REVIEW: {lam_flags} shadow forecast(s) triggered lambda > 4.5 manual review.")

    for d in latest.get("drift_alerts", []):
        alerts.append(f"DRIFT: {d}")

    return alerts


def open_github_issue(repo: str, token: str, title: str, body: str) -> None:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    base_url = f"https://api.github.com/repos/{repo}/issues"

    # Deduplicate: skip if an open issue with the same title already exists
    existing = requests.get(base_url, headers=headers, params={"state": "open", "per_page": 50}, timeout=15)
    if existing.status_code == 200:
        if any(i.get("title") == title for i in existing.json()):
            print(f"[ALERT] Open issue already exists for: {title}")
            return

    resp = requests.post(
        base_url,
        headers=headers,
        json={"title": title, "body": body, "labels": ["pipeline-alert"]},
        timeout=15,
    )
    if resp.status_code in (200, 201):
        print(f"[ALERT] Opened GitHub Issue: {resp.json().get('html_url')}")
    else:
        print(f"[WARN] Failed to open GitHub Issue: HTTP {resp.status_code} {resp.text[:200]}")


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    alerts = evaluate_alerts(data_dir)

    if not alerts:
        print("[OK] No safety, storage, lambda, or drift alerts.")
        return

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    title = f"[Pipeline Alert] Football Predictor v9.1 — {today}"
    body = (
        f"Automated alert triggered at `{datetime.now(timezone.utc).isoformat()}`.\n\n"
        "### Active Alerts\n"
        + "\n".join(f"- {a}" for a in alerts)
        + "\n\n*Check `logs/safety_runs.jsonl` in `football-predictor-data` for full details.*"
    )

    token = os.getenv("GITHUB_TOKEN")
    repo = os.getenv("GITHUB_REPOSITORY")
    if token and repo:
        open_github_issue(repo, token, title, body)
    else:
        print("[ALERT - DRY RUN]", title)
        for a in alerts:
            print(" -", a)


if __name__ == "__main__":
    main()
