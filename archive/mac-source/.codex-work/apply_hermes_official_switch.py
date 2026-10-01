#!/usr/bin/env python3
"""Atomically switch the Hub Hermes symlink and emit a guarded rollback package."""

import hashlib
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LINK = ROOT / "06_services/hermes/hermes-agent"
OLD_TARGET = Path("/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.2-20260817T042800Z")
NEW_TARGET = Path("/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.4-20260818T143500Z")
BACKUP = ROOT / "08_backups/CODEX-OFFICIAL-CLEANUP-20260818T143217Z"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if not LINK.is_symlink():
        raise SystemExit("active Hermes path is not a symlink")
    if LINK.resolve() != OLD_TARGET:
        raise SystemExit("active Hermes target drifted: %s" % LINK.resolve())
    if not (NEW_TARGET / "venv/bin/hermes").is_file():
        raise SystemExit("staged Hermes entrypoint missing")

    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    next_link = LINK.with_name(".hermes-agent.codex-%s.next" % stamp)
    if next_link.exists() or next_link.is_symlink():
        next_link.unlink()
    os.symlink(str(NEW_TARGET), str(next_link))
    os.replace(str(next_link), str(LINK))

    rollback = BACKUP / "rollback_hermes_v0204.sh"
    rollback.write_text(
        "#!/bin/sh\nset -eu\n"
        "LINK=/opt/quant-fabric/06_services/hermes/hermes-agent\n"
        "OLD=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.2-20260817T042800Z\n"
        "NEW=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.4-20260818T143500Z\n"
        "test -L \"$LINK\"\n"
        "test \"$(readlink -f \"$LINK\")\" = \"$NEW\"\n"
        "ln -s \"$OLD\" \"$LINK.rollback.next\"\n"
        "mv -Tf \"$LINK.rollback.next\" \"$LINK\"\n"
        "systemctl restart hermes-gateway-cloud-hub.service\n"
        "systemctl restart hermes-dashboard-cloud-hub.service\n"
        "echo rollback_ok\n",
        encoding="utf-8",
    )
    rollback.chmod(rollback.stat().st_mode | stat.S_IXUSR)

    manifest = {
        "event": "official_hermes_atomic_switch",
        "generated_at": now.isoformat(),
        "active_link": str(LINK),
        "before_target": str(OLD_TARGET),
        "after_target": str(NEW_TARGET),
        "after_entrypoint_sha256": sha256(NEW_TARGET / "venv/bin/hermes"),
        "official_tag": "v2026.8.18",
        "official_commit": "e624e9fde561e1add9388384012b295fde669ade",
        "source_archive_sha256": "d2ce4f76a3744071e70acaa3c851ec27c25d291a56a40245a64daa6e93b8b905",
        "services_restarted_by_script": False,
        "trade_boundary_changed": False,
        "rollback": str(rollback),
        "preimage": str(BACKUP / "preimage/DRY_RUN.json"),
    }
    (BACKUP / "hermes_switch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
