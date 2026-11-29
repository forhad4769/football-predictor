import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class TeamAvailability:
    fpl_team_name: str
    missing_key_count: int
    missing_key_players: List[str]
    risk_level: str  # LOW, MEDIUM, HIGH

    def to_dict(self) -> Dict:
        return asdict(self)


def _norm(name: str) -> str:
    s = name.lower().replace("&", "and")
    for token in [" fc", " afc", " cf", "utd", "united", "hotspur", "albion", "wanderers", "city", "town"]:
        s = s.replace(token, " ")
    return " ".join(s.split())


def find_latest_fpl_snapshot(data_dir: Path) -> Optional[Path]:
    snaps = sorted((data_dir / "snapshots").glob("*/fpl_bootstrap.json"))
    return snaps[-1] if snaps else None


def load_epl_availability(data_dir: Path, min_minutes: int = 270) -> Dict[str, TeamAvailability]:
    snap_path = find_latest_fpl_snapshot(data_dir)
    if not snap_path or not snap_path.exists():
        return {}

    try:
        payload = json.loads(snap_path.read_text(encoding="utf-8"))
    except Exception:
        return {}

    teams_by_id = {int(t["id"]): t["name"] for t in payload.get("teams", []) if "id" in t and "name" in t}
    missing_by_team: Dict[int, List[str]] = {tid: [] for tid in teams_by_id}

    for p in payload.get("elements", []):
        tid = p.get("team")
        if tid not in missing_by_team:
            continue
        minutes = int(p.get("minutes") or 0)
        selected = float(p.get("selected_by_percent") or 0.0)
        is_key = (minutes >= min_minutes) or (selected >= 5.0)
        if not is_key:
            continue

        status = str(p.get("status", "a")).lower()
        chance = p.get("chance_of_playing_next_round")
        is_unavailable = status in {"i", "s", "u", "n"} or (chance is not None and int(chance) < 50)
        if is_unavailable:
            missing_by_team[tid].append(p.get("web_name", "Unknown"))

    result: Dict[str, TeamAvailability] = {}
    for tid, t_name in teams_by_id.items():
        missing = sorted(missing_by_team[tid])
        cnt = len(missing)
        risk = "HIGH" if cnt >= 3 else ("MEDIUM" if cnt >= 1 else "LOW")
        result[_norm(t_name)] = TeamAvailability(
            fpl_team_name=t_name,
            missing_key_count=cnt,
            missing_key_players=missing,
            risk_level=risk,
        )
    return result


def lookup_team_availability(avail_map: Dict[str, TeamAvailability], openfootball_name: str) -> Optional[TeamAvailability]:
    if not avail_map:
        return None
    target = _norm(openfootball_name)
    if target in avail_map:
        return avail_map[target]
    for key, val in avail_map.items():
        if key in target or target in key:
            return val
    return None
