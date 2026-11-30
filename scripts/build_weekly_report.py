import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.analyze_checkpoint import (
    decide_checkpoint,
    join_graded,
    logloss_1x2,
    read_jsonl,
    summarize_group,
)


def find_biggest_misses(rows: list[dict[str, Any]], top_n: int = 5) -> list[dict[str, Any]]:
    scored = []
    for r in rows:
        ll = logloss_1x2(r["p_home"], r["p_draw"], r["p_away"], r["home_goals"], r["away_goals"])
        scored.append({**r, "logloss": round(ll, 4)})
    scored.sort(key=lambda x: x["logloss"], reverse=True)
    return scored[:top_n]


def collect_open_issues(
    forecasts: list[dict[str, Any]],
    events: list[dict[str, Any]],
    now_utc: datetime | None = None,
) -> list[str]:
    now = now_utc or datetime.now(timezone.utc)
    issues: list[str] = []

    manual_reviews = [f for f in forecasts if f.get("manual_review_required")]
    if manual_reviews:
        issues.append(f"**Manual review flags:** {len(manual_reviews)} forecast(s) exceeded lambda threshold.")

    fpl_warnings = [f for f in forecasts if f.get("fpl_availability_warning")]
    if fpl_warnings:
        issues.append(f"**FPL availability warnings:** {len(fpl_warnings)} EPL forecast(s) flagged HIGH risk.")

    active_news = []
    for ev in events:
        if not ev.get("news_flag"):
            continue
        exp = ev.get("expires_at_utc")
        if exp:
            try:
                if datetime.fromisoformat(str(exp).replace("Z", "+00:00")) <= now:
                    continue
            except ValueError:
                pass
        active_news.append(ev)
    if active_news:
        issues.append(f"**Active `news_flag` events:** {len(active_news)} event(s) queued for monthly review.")

    if not issues:
        issues.append("No open pipeline or flag issues.")
    return issues


def render_weekly_markdown(
    forecasts: list[dict[str, Any]],
    grades: list[dict[str, Any]],
    events: list[dict[str, Any]] | None = None,
    generated_utc: datetime | None = None,
) -> str:
    now = generated_utc or datetime.now(timezone.utc)
    joined = join_graded(forecasts, grades)
    domestic = [r for r in joined if r.get("competition") in {"epl", "laliga"}]
    ucl = [r for r in joined if r.get("competition") == "ucl"]

    dom_summary = summarize_group(domestic, formal_compare=True)
    ucl_summary = summarize_group(ucl, formal_compare=False)
    decision = decide_checkpoint(dom_summary)
    misses = find_biggest_misses(joined, top_n=5)
    issues = collect_open_issues(forecasts, events or [], now_utc=now)

    lines = [
        f"# Football Predictor v9.1 — Weekly Shadow Report ({now.strftime('%Y-%m-%d')})",
        "",
        f"- **Generated:** {now.strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Checkpoint Status:** `{decision}` ({dom_summary.get('n', 0)} pooled EPL+La Liga graded; {ucl_summary.get('n', 0)} UCL descriptive)",
        f"- **Total Logged Forecasts:** {len(forecasts)}",
        "",
        "## 1. Cumulative Log Loss vs. Baselines (Pooled Domestic)",
    ]

    if dom_summary.get("n", 0) == 0:
        lines.append("No graded EPL/La Liga matches yet.")
    else:
        vs_unif = dom_summary.get("bootstrap_vs_uniform_ll", {})
        lines.extend([
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| Graded Matches ($N$) | {dom_summary['n']} |",
            f"| Primary Log Loss | {dom_summary['primary_logloss']} |",
            f"| Primary Brier | {dom_summary['primary_brier']} |",
            f"| Uniform Baseline Log Loss | {dom_summary['uniform_logloss']} |",
            f"| Diff vs. Uniform (95% CI) | {vs_unif.get('mean_diff')} [{vs_unif.get('ci_low')}, {vs_unif.get('ci_high')}] |",
        ])
        if "bootstrap_vs_elo_only_ll" in dom_summary:
            vs_elo = dom_summary["bootstrap_vs_elo_only_ll"]
            lines.append(f"| Diff vs. Elo-Only (95% CI) | {vs_elo['mean_diff']} [{vs_elo['ci_low']}, {vs_elo['ci_high']}] |")
        if "goal_markets_v2" in dom_summary:
            gm = dom_summary["goal_markets_v2"]
            lines.append(f"| O/U 2.5 Log Loss (v2, $N={gm['n_v2']}$) | {gm['ou25_logloss']} |")
            lines.append(f"| BTTS Log Loss (v2, $N={gm['n_v2']}$) | {gm['btts_logloss']} |")

    lines.extend(["", "## 2. Reliability Bins (Pooled Domestic)"])
    if dom_summary.get("n", 0) == 0:
        lines.append("No graded matches yet.")
    else:
        lines.extend([
            "| Probability Bin | Count | Mean Predicted | Empirical Freq |",
            "| :--- | :---: | :---: | :---: |",
        ])
        for b in dom_summary["reliability_bins"]:
            mp = f"{b['mean_pred']:.4f}" if b["mean_pred"] is not None else "—"
            ef = f"{b['empirical_freq']:.4f}" if b["empirical_freq"] is not None else "—"
            lines.append(f"| {b['bin']} | {b['count']} | {mp} | {ef} |")

    lines.extend(["", "## 3. Biggest Misses (Top 5 by Log Loss)"])
    if not misses:
        lines.append("No graded matches yet.")
    else:
        lines.extend([
            "| Date | Comp | Fixture | Score | Pred (H/D/A) | Log Loss |",
            "| :--- | :--- | :--- | :---: | :---: | :---: |",
        ])
        for m in misses:
            pred_str = f"{m['p_home']*100:.0f}/{m['p_draw']*100:.0f}/{m['p_away']*100:.0f}%"
            lines.append(
                f"| {m.get('match_date', '—')} | {m['competition'].upper()} | "
                f"{m['home_team']} vs {m['away_team']} | {m['home_goals']}-{m['away_goals']} | "
                f"{pred_str} | {m['logloss']:.4f} |"
            )

    lines.extend(["", "## 4. Open Issues & Flags"])
    for item in issues:
        lines.append(f"- {item}")

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build weekly single-page shadow soak Markdown report.")
    parser.add_argument("--data-dir", default="data-repo", help="Path to football-predictor-data checkout")
    parser.add_argument("--out", default="weekly_report.md", help="Output Markdown path")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    forecasts = read_jsonl(data_dir / "shadow" / "forecasts.jsonl")
    grades = read_jsonl(data_dir / "shadow" / "grades.jsonl")
    events = read_jsonl(data_dir / "events" / "events.jsonl")

    md = render_weekly_markdown(forecasts, grades, events)
    out_path = Path(args.out)
    out_path.write_text(md, encoding="utf-8")
    print(f"[OK] Weekly report written to {out_path.resolve()}")


if __name__ == "__main__":
    main()
