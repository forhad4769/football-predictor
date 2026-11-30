from datetime import datetime, timedelta, timezone
from scripts.unattended_drill import (
    evaluate_heartbeat_auto_pause,
    run_season_rollover_and_promoted_drill,
)


def test_season_rollover_and_promoted_team_drill_passes():
    res = run_season_rollover_and_promoted_drill()
    assert res["passed"] is True
    assert res["shrink_ok"] is True


def test_heartbeat_auto_pause_triggers_after_n_red_days():
    now = datetime(2027, 1, 15, 6, 15, tzinfo=timezone.utc)

    healthy = evaluate_heartbeat_auto_pause(now - timedelta(days=1), now_utc=now, max_red_days=3)
    assert healthy["auto_pause"] is False

    stale = evaluate_heartbeat_auto_pause(now - timedelta(days=3, minutes=1), now_utc=now, max_red_days=3)
    assert stale["auto_pause"] is True

    missing = evaluate_heartbeat_auto_pause(None, now_utc=now, max_red_days=3)
    assert missing["auto_pause"] is True
