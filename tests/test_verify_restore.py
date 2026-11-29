import hashlib
import json
from scripts.verify_restore import verify_snapshots


def _write_snapshot(tmp_path, rel_path: str, payload: dict, source: str):
    fpath = tmp_path / rel_path
    fpath.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload).encode("utf-8")
    fpath.write_bytes(raw)
    manifest = tmp_path / "logs" / "snapshots.jsonl"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest, "a", encoding="utf-8") as f:
        f.write(json.dumps({
            "source": source,
            "file": rel_path,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }) + "\n")
    return fpath


def test_verify_snapshots_passes_and_replays(tmp_path):
    payload = {
        "name": "Premier League 2026/27",
        "matches": [
            {"round": "Matchday 1", "date": "2026-08-15", "team1": "Arsenal FC", "team2": "Liverpool FC", "score": {"ft": [2, 1]}}
        ],
    }
    _write_snapshot(tmp_path, "snapshots/2026-11-29/epl_2026_27.json", payload, "epl_2026_27")
    res = verify_snapshots(tmp_path)
    assert res["restore_ok"] is True
    assert res["hashes_verified"] == 1
    assert res["replayed_matches"] == 1


def test_verify_snapshots_catches_corruption(tmp_path):
    payload = {"name": "Premier League 2026/27", "matches": []}
    fpath = _write_snapshot(tmp_path, "snapshots/2026-11-29/epl_2026_27.json", payload, "epl_2026_27")
    fpath.write_bytes(b'{"name":"TAMPERED","matches":[]}')
    res = verify_snapshots(tmp_path)
    assert res["restore_ok"] is False
    assert any("mismatch" in e for e in res["errors"])
