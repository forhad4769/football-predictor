import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
import yaml
from src.contracts.sources import (
    FootballDataMatchesPayload,
    FplBootstrapPayload,
    OpenFootballPayload,
)
from src.models.elo_engine import EloEngine
from src.models.poisson import OnlinePoissonModel


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def parse_score(score_obj):
    if isinstance(score_obj, dict) and "ft" in score_obj and len(score_obj["ft"]) == 2:
        return int(score_obj["ft"][0]), int(score_obj["ft"][1])
    if isinstance(score_obj, list) and len(score_obj) == 2:
        return int(score_obj[0]), int(score_obj[1])
    return None


def verify_snapshots(data_dir: Path, config_path: str = "config.yaml") -> dict:
    manifest = read_jsonl(data_dir / "logs" / "snapshots.jsonl")
    errors: list[str] = []
    latest_by_source: dict[str, Path] = {}

    # 1. Verify SHA-256 and byte length for the latest entry of each snapshot file
    latest_by_file = {rec.get("file", ""): rec for rec in manifest if rec.get("file")}
    checked = 0
    for rec in latest_by_file.values():
        rel_file = rec.get("file", "")
        fpath = data_dir / rel_file
        if not fpath.exists():
            errors.append(f"missing_file: {rel_file}")
            continue
        raw = fpath.read_bytes()
        if len(raw) != int(rec.get("bytes", -1)):
            errors.append(f"size_mismatch: {rel_file} (expected {rec.get('bytes')}, got {len(raw)})")
            continue
        digest = sha256_bytes(raw)
        if digest != rec.get("sha256"):
            errors.append(f"sha256_mismatch: {rel_file}")
            continue
        checked += 1
        latest_by_source[rec["source"]] = fpath

    # 2. Dry-run schema validation on latest snapshot per source
    validators = {
        "epl_2026_27": OpenFootballPayload,
        "laliga_2026_27": OpenFootballPayload,
        "ucl_2026_27": FootballDataMatchesPayload,
        "fpl_bootstrap": FplBootstrapPayload,
    }
    schemas_ok = 0
    for src, model_cls in validators.items():
        fpath = latest_by_source.get(src)
        if not fpath:
            continue
        try:
            model_cls.model_validate(json.loads(fpath.read_text(encoding="utf-8")))
            schemas_ok += 1
        except Exception as e:
            errors.append(f"schema_fail:{src}:{e}")

    # 3. Dry-run Elo + Poisson replay from local EPL/La Liga snapshots
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    replayed_matches = 0
    for src, league_key in [("epl_2026_27", "epl"), ("laliga_2026_27", "laliga")]:
        fpath = latest_by_source.get(src)
        if not fpath:
            continue
        elo = EloEngine(**cfg["elo_params"][league_key])
        pois = OnlinePoissonModel()
        matches = json.loads(fpath.read_text(encoding="utf-8")).get("matches", [])
        for m in matches:
            sc = parse_score(m.get("score"))
            if sc:
                elo.update(m["team1"], m["team2"], sc[0], sc[1])
                pois.update(m["team1"], m["team2"], sc[0], sc[1])
                replayed_matches += 1

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "manifest_entries": len(manifest),
        "hashes_verified": checked,
        "schemas_verified": schemas_ok,
        "replayed_matches": replayed_matches,
        "unique_files": len(latest_by_file),
        "restore_ok": len(errors) == 0 and checked == len(latest_by_file),
        "errors": errors,
    }


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data-repo")
    result = verify_snapshots(data_dir)
    append_jsonl(data_dir / "logs" / "restore_tests.jsonl", result)
    print("Restore Verification Report:", json.dumps(result, indent=2))
    if not result["restore_ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
