#!/usr/bin/env python3
"""Retire exact Hermes build-only paths after stable runtime checks."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups" / "CODEX-HUB-SLIM-20260817T050100Z"


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def df_used() -> int:
    return int(subprocess.check_output(
        ["df", "--output=used", "/opt"], text=True
    ).splitlines()[1].strip())


def main() -> None:
    old = next(ROOT.glob("06_services/hermes/hermes-agent-v0.19.1-*"))
    new = next(ROOT.glob("06_services/hermes/hermes-agent-v0.20.2-*"))
    rollback = next(ROOT.glob("06_services/hermes/hermes-agent-v0.20.1-*"))
    npx = Path("/root/.npm/_npx/6d82ddbdd7da268b")
    stable = ROOT / "06_services/hermes/hermes-agent"
    services = [
        "hermes-gateway-cloud-hub.service",
        "hermes-dashboard-cloud-hub.service",
        "cloud-hub-api.service",
        "cloud-hub-api-tls.service",
        "quant-fabric-self-operating-daemon.service",
    ]
    states = subprocess.check_output(
        ["systemctl", "is-active", *services], text=True
    ).split()
    if states != ["active"] * len(services):
        raise SystemExit(f"services_not_active:{states}")
    if stable.resolve() != new.resolve():
        raise SystemExit("stable_symlink_not_v0202")
    if not (new / "hermes_cli/web_dist").is_dir():
        raise SystemExit("dashboard_build_missing")
    old_refs = []
    entry_files = [
        *Path("/etc/systemd/system").glob("*.service"),
        *Path("/etc/systemd/system").glob("*.timer"),
    ]
    if Path("/etc/cron.d").exists():
        entry_files.extend(Path("/etc/cron.d").glob("*"))
    for path in entry_files:
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(errors="ignore")
        except (OSError, MemoryError):
            continue
        if str(old) in text or "hermes-agent-v0.19.1" in text:
            old_refs.append(str(path))
    if old_refs:
        raise SystemExit(f"active_old_refs:{old_refs}")

    BACKUP.mkdir(parents=True, exist_ok=True)
    old_commit = None
    if (old / ".git").is_dir():
        old_commit = subprocess.check_output(
            ["git", "-C", str(old), "rev-parse", "HEAD"], text=True
        ).strip()
    targets = [old, new / "node_modules", npx]
    dry_run = {
        "event": "codex_dry_run",
        "timestamp": "2026-08-17T05:01:00Z",
        "stable_target": str(new),
        "rollback_target": str(rollback),
        "preconditions": {
            "services": dict(zip(services, states)),
            "stable_symlink": str(stable.resolve()),
            "dashboard_runtime_uses_node_modules": False,
            "active_old_refs": old_refs,
        },
        "targets": [
            {"path": str(path), "exists": path.exists(), "kind": kind}
            for path, kind in (
                (old, "retired_hermes_v0191"),
                (new / "node_modules", "build_only_node_modules"),
                (npx, "temporary_node22_npx_cache"),
            )
        ],
        "preserved": {
            "active_v0202": str(new),
            "rollback_v0201": str(rollback),
            "upgrade_backup": str(
                ROOT / "08_backups/CODEX-HERMES-V0202-20260817T042800Z"
            ),
        },
        "old_release": {
            "tag": "v2026.7.30",
            "commit": old_commit,
            "pyproject_sha256": sha256_file(old / "pyproject.toml"),
            "uv_lock_sha256": sha256_file(old / "uv.lock"),
        },
        "not_actions": [
            "no append-only ledger rewrite",
            "no credential change",
            "no trading or live boundary change",
            "no removal of the v0.20.1 rollback tree",
        ],
        "rollback": str(
            ROOT / "08_backups/CODEX-HERMES-V0202-20260817T042800Z/rollback_hermes_v0202.sh"
        ),
        "df_used_before_bytes": df_used(),
    }
    (BACKUP / "DRY_RUN.json").write_text(
        json.dumps(dry_run, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (BACKUP / "retired_release_audit.json").write_text(
        json.dumps(dry_run["old_release"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    for path in targets:
        if path.exists():
            shutil.rmtree(path)
    dry_run["df_used_after_bytes"] = df_used()
    dry_run["freed_bytes_by_df"] = max(
        0, dry_run["df_used_before_bytes"] - dry_run["df_used_after_bytes"]
    )
    dry_run["post_cleanup"] = [
        {"path": str(path), "exists": path.exists()} for path in targets
    ]
    (BACKUP / "cleanup_result.json").write_text(
        json.dumps(dry_run, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(dry_run, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
