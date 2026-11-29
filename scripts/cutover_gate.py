import argparse
import json
import sys
from pathlib import Path
import yaml
from src.common.promotion import evaluate_promotion_readiness


def set_publish_flag(config_path: Path, enabled: bool) -> None:
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg.setdefault("system", {})["publish_enabled"] = enabled
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audited cutover & emergency kill-switch CLI")
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--promote", metavar="DATA_DIR", help="Audit shadow data and promote if ready")
    group.add_argument("--kill-switch", action="store_true", help="Immediately lock publish_enabled: false")
    args = parser.parse_args()

    cfg_path = Path(args.config)

    if args.kill_switch:
        set_publish_flag(cfg_path, False)
        print("[KILL SWITCH] publish_enabled set to false in", cfg_path)
        return

    audit = evaluate_promotion_readiness(Path(args.promote))
    print("Promotion Audit:", json.dumps(audit.to_dict(), indent=2))
    if not audit.ready_for_live:
        print("[BLOCKED] Cannot promote to live until all blockers are cleared.")
        sys.exit(1)

    set_publish_flag(cfg_path, True)
    print("[PROMOTED] All shadow gates passed. publish_enabled set to true in", cfg_path)


if __name__ == "__main__":
    main()
