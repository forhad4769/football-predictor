import json
import math
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel


def evaluate_heartbeat_auto_pause(
    last_green_utc: datetime | None,
    now_utc: datetime | None = None,
    max_red_days: int = 3,
) -> dict[str, Any]:
    """Auto-pause public publishing if the pipeline heartbeat stays red for >= max_red_days."""
    now = now_utc or datetime.now(timezone.utc)
    if last_green_utc is None:
        return {
            "auto_pause": True,
            "red_days": None,
            "max_red_days": max_red_days,
            "reason": "No green heartbeat recorded.",
        }

    red_days = max(0.0, (now - last_green_utc).total_seconds() / 86400.0)
    should_pause = red_days >= max_red_days
    return {
        "auto_pause": should_pause,
        "red_days": round(red_days, 2),
        "max_red_days": max_red_days,
        "reason": (
            f"Heartbeat red for {red_days:.2f} days (>= {max_red_days}d limit); publishing auto-paused."
            if should_pause
            else f"Heartbeat healthy ({red_days:.2f}d since last green)."
        ),
    }


def run_season_rollover_and_promoted_drill() -> dict[str, Any]:
    """Rehearse a synthetic July season rollover and a newly promoted team with zero history."""
    elo = EloEngine()
    pois = OnlinePoissonModel()

    # Synthetic prior season
    prior_season = [
        ("Arsenal", "Chelsea", 3, 0),
        ("Liverpool", "Chelsea", 2, 0),
        ("Arsenal", "Liverpool", 2, 1),
        ("Chelsea", "Arsenal", 0, 2),
    ]
    for h, a, hg, ag in prior_season:
        elo.update(h, a, hg, ag)
        pois.update(h, a, hg, ag)

    pre_shrink_ars = elo.get_rating("Arsenal")
    elo.apply_summer_shrink()
    pois.apply_summer_shrink()
    post_shrink_ars = elo.get_rating("Arsenal")

    # Verify summer shrinkage moved above-average rating back toward base_rating
    shrink_ok = abs(post_shrink_ars - elo.base_rating) < abs(pre_shrink_ars - elo.base_rating)

    # Predict Matchday 1 against a promoted club with zero historical matches
    promoted = "Promoted Town FC"
    eh, ed, ea = elo.predict_1x2(promoted, "Arsenal")
    pp = pois.predict(promoted, "Arsenal")

    probs = [eh, ed, ea, pp.p_home, pp.p_draw, pp.p_away, pp.p_over_2_5, pp.p_btts]
    valid_probs = (
        all(math.isfinite(p) and 0.0 < p < 1.0 for p in probs)
        and abs((eh + ed + ea) - 1.0) < 1e-6
        and abs((pp.p_home + pp.p_draw + pp.p_away) - 1.0) < 1e-6
    )

    return {
        "passed": bool(shrink_ok and valid_probs),
        "shrink_ok": shrink_ok,
        "pre_shrink_arsenal_elo": round(pre_shrink_ars, 2),
        "post_shrink_arsenal_elo": round(post_shrink_ars, 2),
        "promoted_team": promoted,
        "promoted_elo_1x2": [round(eh, 4), round(ed, 4), round(ea, 4)],
        "promoted_dc_ou25_btts": [round(pp.p_over_2_5, 4), round(pp.p_btts, 4)],
    }


def main() -> None:
    now = datetime.now(timezone.utc)
    rollover = run_season_rollover_and_promoted_drill()
    hb_ok = evaluate_heartbeat_auto_pause(now - timedelta(hours=12), now_utc=now, max_red_days=3)
    hb_stale = evaluate_heartbeat_auto_pause(now - timedelta(days=4), now_utc=now, max_red_days=3)

    passed = rollover["passed"] and (hb_ok["auto_pause"] is False) and (hb_stale["auto_pause"] is True)
    report = {
        "overall_passed": passed,
        "season_rollover_and_promoted": rollover,
        "heartbeat_healthy_check": hb_ok,
        "heartbeat_stale_auto_pause_check": hb_stale,
        "calendar_reminder": "Rotate GitHub PAT / FOOTBALL_DATA_API_KEY before expiry (set a recurring calendar alert).",
    }
    print(json.dumps(report, indent=2))
    if not passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
