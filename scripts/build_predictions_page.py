import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
import yaml
from src.common.cutoff import is_eligible_for_publish
from src.common.promotion import evaluate_promotion_readiness


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def badge(ok: bool, true_text: str = "PASS", false_text: str = "PENDING") -> str:
    color = "#22c55e" if ok else "#f59e0b"
    label = true_text if ok else false_text
    return f'<span style="background:{color};color:#fff;padding:2px 8px;border-radius:12px;font-size:12px;font-weight:600;">{label}</span>'


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("site")
    out_dir.mkdir(parents=True, exist_ok=True)

    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    publish_enabled = bool(cfg.get("system", {}).get("publish_enabled", False))
    safety_runs = read_jsonl(data_dir / "logs" / "safety_runs.jsonl")
    latest_safety = safety_runs[-1] if safety_runs else {}
    publish_allowed = bool(publish_enabled and latest_safety.get("publish_allowed", False))

    audit = evaluate_promotion_readiness(data_dir)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if not publish_allowed:
        blockers_html = "".join(f"<li>{b}</li>" for b in audit.blockers) or "<li>All shadow criteria met — awaiting manual flip of <code>publish_enabled: true</code>.</li>"
        body_html = f"""
        <div class="banner">
          <strong>PUBLIC PREDICTIONS LOCKED</strong> — Global kill switch (<code>publish_enabled: {str(publish_enabled).lower()}</code>) is active. No individual picks are published during shadow soak.
        </div>
        <h2>Shadow-to-Live Promotion Checklist</h2>
        <table>
          <thead><tr><th>Gate</th><th>Current</th><th>Target</th><th>Status</th></tr></thead>
          <tbody>
            <tr><td>Graded Shadow Sample</td><td>{audit.graded_count}</td><td>&ge; {audit.min_required} matches</td><td>{badge(audit.sample_size_ok, 'READY', 'SOAKING')}</td></tr>
            <tr><td>Shadow Calibration (Brier / LL)</td><td>{audit.avg_brier or 'N/A'} / {audit.avg_logloss or 'N/A'}</td><td>&lt; 0.65 / &lt; 1.08</td><td>{badge(audit.performance_ok, 'READY', 'PENDING')}</td></tr>
            <tr><td>Safety &amp; Monitoring Gates</td><td>Latest run</td><td>All critical OK, 0 &lambda; flags</td><td>{badge(audit.safety_ok, 'PASS', 'CHECK')}</td></tr>
          </tbody>
        </table>
        <h3>Remaining Blockers</h3>
        <ul>{blockers_html}</ul>
        """
    else:
        now_utc = datetime.now(timezone.utc)
        cutoff_mins = int(cfg.get("system", {}).get("late_prediction_cutoff_mins", 5))
        forecasts = [
            f for f in read_jsonl(data_dir / "shadow" / "forecasts.jsonl")
            if is_eligible_for_publish(f, now_utc=now_utc, cutoff_mins=cutoff_mins)
        ]
        forecasts.sort(key=lambda x: (x.get("match_date", ""), x.get("competition", "")))
        rows = ""
        for f in forecasts:
            rows += f"""
            <tr>
              <td>{f['match_date']}</td>
              <td><strong>{f['competition'].upper()}</strong></td>
              <td>{f['home_team']} vs {f['away_team']}</td>
              <td>{f['p_home']*100:.1f}%</td>
              <td>{f['p_draw']*100:.1f}%</td>
              <td>{f['p_away']*100:.1f}%</td>
            </tr>"""
        body_html = f"""
        <h2>Upcoming Published Forecasts</h2>
        <table>
          <thead><tr><th>Date</th><th>Comp</th><th>Fixture</th><th>Home</th><th>Draw</th><th>Away</th></tr></thead>
          <tbody>{rows or '<tr><td colspan="6">No upcoming fixtures in the next 7 days.</td></tr>'}</tbody>
        </table>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Football Predictor v9.1 — Predictions</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }}
    .wrap {{ max-width: 900px; margin: 0 auto; }}
    a {{ color: #38bdf8; text-decoration: none; }}
    .banner {{ background: #1e293b; border-left: 4px solid #f59e0b; padding: 14px 16px; border-radius: 6px; margin: 16px 0; }}
    table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 10px; overflow: hidden; margin: 16px 0; }}
    th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #334155; font-size: 14px; }}
    th {{ color: #94a3b8; }}
    .meta {{ color: #94a3b8; font-size: 13px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <p class="meta"><a href="./index.html">&larr; Pipeline Health Dashboard</a></p>
    <h1>Football Predictor v9.1 — Gated Predictions</h1>
    <p class="meta">Generated: {now_str}</p>
    {body_html}
  </div>
</body>
</html>"""

    (out_dir / "predictions.html").write_text(html, encoding="utf-8")
    print(f"[PASS] Built gated predictions page (publish_allowed={publish_allowed}) at {out_dir / 'predictions.html'}")


if __name__ == "__main__":
    main()
