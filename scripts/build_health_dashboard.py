import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def badge(ok: bool, true_text: str = "PASS", false_text: str = "FAIL") -> str:
    color = "#22c55e" if ok else "#ef4444"
    label = true_text if ok else false_text
    return f'<span style="background:{color};color:#fff;padding:2px 8px;border-radius:12px;font-size:12px;font-weight:600;">{label}</span>'


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("site")
    out_dir.mkdir(parents=True, exist_ok=True)

    safety_runs = read_jsonl(data_dir / "logs" / "safety_runs.jsonl")
    snapshots = read_jsonl(data_dir / "logs" / "snapshots.jsonl")

    latest = safety_runs[-1] if safety_runs else {}
    total_bytes = sum(int(s.get("bytes", 0)) for s in snapshots)
    unique_dates = len({s.get("run_date") for s in snapshots if s.get("run_date")})

    rows_html = ""
    for run in reversed(safety_runs[-10:]):
        ts = run.get("timestamp_utc", "N/A")[:19].replace("T", " ") + " UTC"
        rows_html += f"""
        <tr>
          <td>{ts}</td>
          <td>{badge(run.get('openfootball_ok', False))}</td>
          <td>{badge(run.get('ucl_source_ok', False))}</td>
          <td>{badge(run.get('fpl_ok', False), 'OK', 'DEGRADED')}</td>
          <td>{badge(run.get('storage_ok', False))}</td>
          <td>{badge(run.get('publish_allowed', False), 'OPEN', 'LOCKED')}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Football Predictor v9.1 — Pipeline Health</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }}
    .wrap {{ max-width: 900px; margin: 0 auto; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 20px 0; }}
    .card {{ background: #1e293b; padding: 16px; border-radius: 10px; border: 1px solid #334155; }}
    .label {{ font-size: 12px; color: #94a3b8; text-transform: uppercase; }}
    .val {{ font-size: 22px; font-weight: 700; margin-top: 6px; }}
    table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 10px; overflow: hidden; }}
    th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #334155; font-size: 14px; }}
    th {{ color: #94a3b8; font-weight: 600; }}
    .meta {{ color: #94a3b8; font-size: 13px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Football Predictor v9.1 — Pipeline Health</h1>
    <p class="meta">Aggregate-only public status page. Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</p>
    <div class="grid">
      <div class="card"><div class="label">Publish Gate</div><div class="val">{badge(latest.get('publish_allowed', False), 'ENABLED', 'LOCKED (PHASE 0)')}</div></div>
      <div class="card"><div class="label">Total Snapshots</div><div class="val">{len(snapshots)}</div></div>
      <div class="card"><div class="label">Days Captured</div><div class="val">{unique_dates}</div></div>
      <div class="card"><div class="label">Snapshot Volume</div><div class="val">{total_bytes / (1024 * 1024):.2f} MB</div></div>
    </div>
    <h2>Recent Safety Runs (Last 10)</h2>
    <table>
      <thead>
        <tr><th>Timestamp</th><th>OpenFootball</th><th>UCL (v4)</th><th>FPL</th><th>Storage</th><th>Publish</th></tr>
      </thead>
      <tbody>{rows_html or '<tr><td colspan="6">No runs logged yet.</td></tr>'}</tbody>
    </table>
  </div>
</body>
</html>"""

    (out_dir / "index.html").write_text(html, encoding="utf-8")
    print(f"[PASS] Built aggregate health dashboard at {out_dir / 'index.html'}")


if __name__ == "__main__":
    main()
