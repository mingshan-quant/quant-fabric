#!/usr/bin/env python3
"""Restore the temporary top-level Hermes symlink to the official tracked file."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
TREE = ROOT / "06_services/hermes/hermes-agent-v0.20.1-20260816T061700Z"
ENTRY = TREE / "hermes"
BACKUP = ROOT / "08_backups" / (
    "CODEX-HERMES-OFFICIAL-TREE-RESTORE-"
    + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
)


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def digest_file(path: Path) -> str:
    return digest_bytes(path.read_bytes())


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    if not ENTRY.is_symlink() or os.readlink(ENTRY) != "venv/bin/hermes":
        raise SystemExit("ABORT: expected Codex top-level symlink preimage")
    status = subprocess.run(
        ["git", "-C", str(TREE), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.rstrip("\n").splitlines()
    if status != [" T hermes"]:
        raise SystemExit(f"ABORT: unexpected git status: {status!r}")
    official = subprocess.run(
        ["git", "-C", str(TREE), "show", "HEAD:hermes"],
        capture_output=True,
        check=True,
    ).stdout
    old_target = os.readlink(ENTRY)
    old_resolved = ENTRY.resolve()
    old_resolved_sha = digest_file(old_resolved)
    BACKUP.mkdir(parents=True, exist_ok=False)
    dry_run = {
        "mode": "DRY_RUN",
        "operation": "RESTORE_OFFICIAL_TRACKED_HERMES_ENTRYPOINT",
        "target": str(ENTRY),
        "precondition": {
            "symlink_target": old_target,
            "resolved_sha256": old_resolved_sha,
            "git_status": status,
        },
        "official_head_sha256": digest_bytes(official),
        "impact": "tracked helper only; no systemd restart; active services use venv/bin/hermes",
        "rollback": "restore symlink venv/bin/hermes only if postcondition hash matches",
    }
    write_json(BACKUP / "DRY_RUN.json", dry_run)
    (BACKUP / "preimage.hermes.symlink").write_text(old_target + "\n", encoding="utf-8")
    (BACKUP / "preimage.hermes.resolved.sha256").write_text(
        old_resolved_sha + "  " + str(old_resolved) + "\n", encoding="utf-8"
    )
    (BACKUP / "official_head.hermes").write_bytes(official)
    temp = TREE / f".hermes.official.{os.getpid()}.tmp"
    temp.write_bytes(official)
    os.chmod(temp, 0o755)
    ENTRY.unlink()
    os.replace(temp, ENTRY)
    after_sha = digest_file(ENTRY)
    post_status = subprocess.run(
        ["git", "-C", str(TREE), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.rstrip("\n")
    if after_sha != digest_bytes(official) or post_status:
        raise SystemExit(f"POSTCONDITION_FAILED sha={after_sha} status={post_status!r}")
    rollback = "\n".join(
        [
            "#!/usr/bin/env python3",
            "from pathlib import Path",
            "import hashlib",
            "import os",
            "TREE = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.1-20260816T061700Z')",
            "ENTRY = TREE / 'hermes'",
            f"EXPECTED = '{after_sha}'",
            "actual = hashlib.sha256(ENTRY.read_bytes()).hexdigest()",
            "if actual != EXPECTED:",
            "    raise SystemExit(f'abort: current hash {actual} != expected {EXPECTED}')",
            "ENTRY.unlink()",
            "os.symlink('venv/bin/hermes', ENTRY)",
            "print('rollback restored temporary symlink; active services remain unchanged')",
            "",
        ]
    )
    (BACKUP / "rollback.py").write_text(rollback, encoding="utf-8")
    os.chmod(BACKUP / "rollback.py", 0o755)
    manifest = {
        "operation": dry_run,
        "backup": str(BACKUP),
        "preimage_resolved_sha256": old_resolved_sha,
        "official_head_sha256": digest_bytes(official),
        "postimage_sha256": after_sha,
        "post_git_status": post_status,
        "services_restarted": [],
    }
    write_json(BACKUP / "manifest.json", manifest)
    names = [
        "DRY_RUN.json",
        "preimage.hermes.symlink",
        "preimage.hermes.resolved.sha256",
        "official_head.hermes",
        "rollback.py",
        "manifest.json",
    ]
    with (BACKUP / "SHA256SUMS").open("w", encoding="utf-8") as out:
        for name in names:
            out.write(f"{digest_file(BACKUP / name)}  {name}\n")
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
