#!/usr/bin/env python3
import json
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path


CONFIG = Path("/opt/quant-fabric/15_strategy_lab/config_dryrun_cloudhub.json")
BACKUP = Path(
    "/opt/quant-fabric/08_backups/"
    "hub_local_freqtrade_2026_6_upgrade_20260704/"
    "config_preimage/config_dryrun_cloudhub.json"
)


def main() -> int:
    with CONFIG.open("r", encoding="utf-8") as handle:
        config = json.load(handle)

    if config.get("dry_run") is not True:
        raise RuntimeError("refusing to edit a config that is not dry_run=true")

    api_server = config.setdefault("api_server", {})
    current = api_server.get("jwt_secret_key")
    if isinstance(current, str) and len(current) >= 32:
        print("dryrun_jwt_schema=already_valid")
        return 0

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if not BACKUP.exists():
        shutil.copy2(CONFIG, BACKUP)

    api_server["jwt_secret_key"] = secrets.token_urlsafe(48)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{CONFIG.name}.", suffix=".tmp", dir=CONFIG.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_name, CONFIG.stat().st_mode)
        os.replace(temporary_name, CONFIG)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)

    print("dryrun_jwt_schema=repaired")
    print("dry_run=true")
    print("secret_length_valid=true")
    return 0


if __name__ == "__main__":
    sys.exit(main())
