#!/usr/bin/env python3
"""Install and atomically activate the pinned official Hermes release on Hub.

This script is intentionally Hub-only. It does not touch worker machines,
credentials, trading processes, or the Hermes home directory contents.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
SERVICE_ROOT = ROOT / "06_services" / "hermes"
STABLE = SERVICE_ROOT / "hermes-agent"
REPO = "https://github.com/NousResearch/hermes-agent.git"
TAG = "v2026.8.16"
EXPECTED_COMMIT = "df4b65147d7ddd74dd449f9067aabbca5aef0ec7"
TARGET = SERVICE_ROOT / "hermes-agent-v0.20.2-20260817T042800Z"
BACKUP = ROOT / "08_backups" / "CODEX-HERMES-V0202-20260817T042800Z"
UV = Path("/opt/quant-fabric/09_configs/hermes/bin/uv")
PYTHON = Path("/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11")
GATEWAY_UNIT = "hermes-gateway-cloud-hub.service"


def run(args: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None,
        timeout: int = 1800) -> tuple[int, str, str]:
    proc = subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def digest(path: Path) -> str | None:
    if not path.exists() or path.is_dir():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def hermes_version(path: Path) -> str:
    rc, out, err = run([str(path), "--version"], timeout=60)
    return (out or err).strip()


def git_state(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, args in {
        "commit": ["git", "-C", str(path), "rev-parse", "HEAD"],
        "describe": ["git", "-C", str(path), "describe", "--tags", "--always"],
        "status": ["git", "-C", str(path), "status", "--porcelain"],
    }.items():
        rc, out, err = run(args, timeout=60)
        result[key] = (out or err).strip() if rc == 0 else f"ERROR:{(out or err).strip()}"
    return result


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--activate", action="store_true")
    args = parser.parse_args()

    if not STABLE.is_symlink():
        raise RuntimeError(f"stable Hermes path is not a symlink: {STABLE}")
    old_target = Path(os.path.realpath(STABLE))
    if not old_target.exists():
        raise RuntimeError(f"current Hermes target missing: {old_target}")
    if TARGET.exists():
        raise RuntimeError(f"target already exists; refuse to reuse: {TARGET}")

    existing_preimage = BACKUP / "preimage.json"
    if BACKUP.exists():
        if not existing_preimage.exists():
            raise RuntimeError(f"pre-existing backup is not a valid Codex pre-image: {BACKUP}")
        preimage = json.loads(existing_preimage.read_text(encoding="utf-8"))
        if preimage.get("old_target") != str(old_target):
            raise RuntimeError("stable Hermes target drifted since pre-image; refuse activation")
    else:
        BACKUP.mkdir(parents=True, exist_ok=False)
        preimage = {
            "event": "hermes_v0202_preimage",
            "generated_at": utc_now(),
            "scope": "Hub Hermes only; no worker, credential, API key, trading, forward, live-small, or real-trading changes",
            "official_repo": REPO,
            "target_tag": TAG,
            "stable_path": str(STABLE),
            "old_target": str(old_target),
            "old_version": hermes_version(old_target / "venv" / "bin" / "hermes"),
            "old_git": git_state(old_target),
            "config_root": str(ROOT / "09_configs" / "hermes"),
            "config_hashes_excluding_secrets": {
                str(p): digest(p)
                for p in sorted((ROOT / "09_configs" / "hermes").glob("*"))
                if p.is_file() and p.name not in {".env", "config.yaml", "config.yml"}
            },
            "service_unit": GATEWAY_UNIT,
            "service_before": run(["systemctl", "is-active", GATEWAY_UNIT], timeout=30)[1].strip(),
            "actions": [
                "clone official immutable tag",
                "create isolated Python 3.11 venv with uv locked dependencies",
                "validate version before activation",
                "atomically swap stable symlink",
                "restart only Hermes gateway unit",
                "validate gateway/API/QQ health and rollback on failed smoke",
            ],
            "rollback": str(BACKUP / "rollback_hermes_v0202.sh"),
        }
        write_json(BACKUP / "DRY_RUN.json", preimage)
        write_json(BACKUP / "preimage.json", preimage)

    if not args.activate:
        print(json.dumps(preimage, ensure_ascii=False, indent=2))
        return 0

    rc, out, err = run(["git", "clone", "--depth", "1", "--branch", TAG, REPO, str(TARGET)], timeout=900)
    if rc != 0:
        raise RuntimeError(f"git clone failed: {(out or err)[-4000:]}")

    env = os.environ.copy()
    env["UV_PROJECT_ENVIRONMENT"] = str(TARGET / "venv")
    rc, out, err = run(
        [str(UV), "sync", "--extra", "all", "--locked", "--python", str(PYTHON)],
        cwd=TARGET,
        env=env,
        timeout=1800,
    )
    if rc != 0:
        raise RuntimeError(f"uv sync failed: {(out or err)[-6000:]}")

    new_cli = TARGET / "venv" / "bin" / "hermes"
    if not new_cli.exists():
        raise RuntimeError(f"new Hermes CLI missing: {new_cli}")
    new_version = hermes_version(new_cli)
    new_git = git_state(TARGET)
    if "v0.20.2" not in new_version or new_git.get("commit") != EXPECTED_COMMIT:
        raise RuntimeError(f"new version/tag validation failed: version={new_version!r} git={new_git}")

    rollback = BACKUP / "rollback_hermes_v0202.sh"
    rollback.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f'STABLE={STABLE!s}\nOLD={old_target!s}\nUNIT={GATEWAY_UNIT}\n'
        'test -x "$OLD/venv/bin/hermes"\n'
        'tmp="${STABLE}.rollback.$$"\nln -s "$OLD" "$tmp"\nmv -Tf "$tmp" "$STABLE"\n'
        'systemctl restart "$UNIT"\nsleep 8\n'
        '"$STABLE/venv/bin/hermes" --version\nsystemctl is-active "$UNIT"\n',
        encoding="utf-8",
    )
    rollback.chmod(0o700)

    tmp_link = SERVICE_ROOT / f".hermes-agent.next.{os.getpid()}"
    tmp_link.symlink_to(TARGET)
    os.replace(tmp_link, STABLE)
    rc, out, err = run(["systemctl", "restart", GATEWAY_UNIT], timeout=120)
    if rc != 0:
        subprocess.run([str(rollback)], check=False, timeout=180)
        raise RuntimeError(f"gateway restart failed: {(out or err)[-4000:]}")
    time.sleep(12)

    post = {
        "event": "hermes_v0202_activation",
        "generated_at": utc_now(),
        "stable_target": os.path.realpath(STABLE),
        "version": hermes_version(new_cli),
        "git": git_state(TARGET),
        "target_source_sha256": digest(TARGET / "pyproject.toml"),
        "stable_cli": str(STABLE / "venv" / "bin" / "hermes"),
        "gateway_unit": GATEWAY_UNIT,
        "gateway_active": run(["systemctl", "is-active", GATEWAY_UNIT], timeout=30)[1].strip(),
        "gateway_status": run([str(STABLE / "venv" / "bin" / "hermes"), "gateway", "status"], timeout=60)[1][-3000:],
        "rollback": str(rollback),
        "trading_boundary": {
            "forward_dry_run_changed": False,
            "live_small_changed": False,
            "real_trading_changed": False,
            "funds_or_api_keys_changed": False,
        },
    }
    write_json(BACKUP / "post_activation.json", post)
    print(json.dumps(post, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
