import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def render_table(title: str, rows: list[dict]) -> str:
    if not rows:
        return f"<h2>{title}</h2><p class='meta'>No matches scheduled.</p>"
    tr = ""
    for f in rows:
        fpl_h = f.get("fpl_home_missing")
        fpl_a = f.get("fpl_away_missing")
        fpl_str = f"{fpl_h} / {fpl_a}" if fpl_h is not None else "—"
        flag = "⚠️ REVIEW" if f.get("manual_review_required") else ("⚠️ FPL" if f.get("fpl_availability_warning") else "OK")
        tr += f"""
        <tr>
          <td>{f['match_date']}</td>
          <td><strong>{f['competition'].upper()}</strong></td>
          <td>{f['home_team']} vs {f['away_team']}</td>
          <td>{f['p_home']*100:.1f}%</td>
          <td>{f['p_draw']*100:.1f}%</td>
          <td>{f['p_away']*100:.1f}%</td>
          <td>{fpl_str}</td>
          <td>{flag}</td>
        </tr>"""
    return f"""
    <h2>{title} ({len(rows)})</h2>
    <table>
      <thead><tr><th>Date</th><th>Comp</th><th>Fixture</th><th>Home</th><th>Draw</th><th>Away</th><th>FPL Out (H/A)</th><th>Flag</th></tr></thead>
      <tbody>{tr}</tbody>
    </table>"""


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    forecasts = read_jsonl(data_dir / "shadow" / "forecasts.jsonl")
    today_iso = date.today().isoformat()

    # Keep latest version per match_id
    latest = {f["match_id"]: f for f in forecasts if "match_id" in f}
    upcoming = sorted(
        [f for f in latest.values() if f.get("match_date", "") >= today_iso],
        key=lambda x: (x.get("match_date", ""), x.get("competition", "")),
    )
    today_matches = [f for f in upcoming if f.get("match_date") == today_iso]
    later_matches = [f for f in upcoming if f.get("match_date") > today_iso]

    print(f"\n=== TODAY'S PREDICTIONS ({today_iso}) — PRIVATE SHADOW PANEL ===")
    if not today_matches:
        print("No EPL / La Liga / UCL matches scheduled for today in shadow logs.")
    for f in today_matches:
        print(
            f"[{f['competition'].upper():6}] {f['home_team']} vs {f['away_team']} | "
            f"H {f['p_home']*100:4.1f}%  D {f['p_draw']*100:4.1f}%  A {f['p_away']*100:4.1f}%"
        )

    print(f"\n=== UPCOMING ({len(later_matches)} matches) ===")
    for f in later_matches[:15]:
        print(
            f"{f['match_date']} [{f['competition'].upper():6}] {f['home_team']} vs {f['away_team']} | "
            f"H {f['p_home']*100:4.1f}%  D {f['p_draw']*100:4.1f}%  A {f['p_away']*100:4.1f}%"
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Private Shadow Panel — Football Predictor v9.1</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }}
    .wrap {{ max-width: 1000px; margin: 0 auto; }}
    .banner {{ background: #1e293b; border-left: 4px solid #38bdf8; padding: 12px 16px; border-radius: 6px; margin-bottom: 20px; }}
    table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 10px; overflow: hidden; margin-bottom: 24px; }}
    th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #334155; font-size: 14px; }}
    th {{ color: #94a3b8; }}
    .meta {{ color: #94a3b8; font-size: 13px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Private Shadow Panel (Local Only)</h1>
    <div class="banner"><strong>UNVERIFIED SHADOW SOAK</strong> — Public kill-switch remains locked. Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}.</div>
    {render_table(f"Today's Matches ({today_iso})", today_matches)}
    {render_table("Upcoming Matches", later_matches)}
  </div>
</body>
</html>"""

    out = Path("private_panel.html")
    out.write_text(html, encoding="utf-8")
    print(f"\n[OK] Private HTML panel written to {out.resolve()}")


if __name__ == "__main__":
    main()
