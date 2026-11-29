from datetime import datetime, timedelta, timezone
from typing import Optional


def parse_kickoff_utc(forecast: dict) -> Optional[datetime]:
    # Check explicit kickoff_utc or UCL fixture_version_id (e.g. v1_2026-12-01T20:00Z)
    raw = forecast.get("kickoff_utc")
    if not raw:
        fvid = str(forecast.get("fixture_version_id", ""))
        if "T" in fvid and fvid.startswith("v1_"):
            raw = fvid[3:]
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def is_eligible_for_publish(
    forecast: dict,
    now_utc: datetime,
    cutoff_mins: int = 5,
) -> bool:
    if forecast.get("manual_review_required", False):
        return False

    kickoff = parse_kickoff_utc(forecast)
    if kickoff is not None:
        return (kickoff - now_utc) > timedelta(minutes=cutoff_mins)

    # Fallback for date-only fixtures (OpenFootball): allow on or after today's UTC date
    match_date = str(forecast.get("match_date", ""))
    return match_date >= now_utc.date().isoformat()
