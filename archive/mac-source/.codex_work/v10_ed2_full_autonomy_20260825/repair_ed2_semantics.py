#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Apply the narrow ED_2 semantic correction on cloud-hub-01.

This removes the false internal-independence claim without changing the HMAC
material, V9 root, production services, or any trading/capital state.
"""

from __future__ import annotations

import datetime as dt
import grp
import hashlib
import json
import os
import pwd
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
STAGE = Path("/tmp/v10_ed2_semantic_correction_20260826")
CORRECTION = ROOT / "08_backups/CODEX-V10-ED2-NARROW-CORRECTION-20260826"
CONFIG = ROOT / "09_configs/v10_ed2"
SCRIPT_DIR = ROOT / "10_scripts"
AUTHORITY = ROOT / "15_v10_shadow_authority"
REPORTS = ROOT / "04_reports"
SUDOERS = Path("/etc/sudoers.d/qf-ed2-builder")
OLD_USER = "qf-ed2-acceptor"
NEW_USER = "qf-ed2-capability-issuer"
AUTHORITY_USER = "qf-ed2-authority"
BUILDER_USER = "qf-ed2-builder"
OLD_SIGNER = SCRIPT_DIR / "v10_ed2_acceptor_sign.py"
NEW_SIGNER = SCRIPT_DIR / "v10_ed2_capability_issuer.py"
HELPER = SCRIPT_DIR / "v10_ed2_authority_boundary.py"
POLICY = CONFIG / "boundary_policy.json"
SECRET = CONFIG / "capability_shared_secret"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def root_sha() -> str:
    pointer_path = ROOT / "00_root_seed/current_root_package.json"
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    actual = sha256(Path(pointer["path"]))
    if actual != pointer["sha256"]:
        raise RuntimeError("active_root_pointer_hash_mismatch")
    return actual


def snapshot(path: Path) -> dict[str, object]:
    return {"path": str(path), "exists": path.exists(), "sha256": sha256(path) if path.is_file() else None}


def atomic_copy(source: Path, destination: Path, owner: str, group: str, mode: int) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=str(destination.parent))
    temp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            shutil.copyfileobj(inp, out)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, mode)
        os.chown(temp, pwd.getpwnam(owner).pw_uid, grp.getgrnam(group).gr_gid)
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def atomic_write(destination: Path, raw: bytes, owner: str, group: str, mode: int) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=str(destination.parent))
    temp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp, mode)
        os.chown(temp, pwd.getpwnam(owner).pw_uid, grp.getgrnam(group).gr_gid)
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def main() -> int:
    if os.geteuid() != 0:
        raise SystemExit("root_required")
    if not STAGE.is_dir():
        raise SystemExit("stage_missing")
    required = [HELPER, OLD_SIGNER, POLICY, SECRET, SUDOERS]
    if any(not path.exists() for path in required):
        raise SystemExit("old_ed2_surface_incomplete")
    if NEW_SIGNER.exists():
        raise SystemExit("corrected_surface_already_present")
    root_before = root_sha()
    policy_before = json.loads(POLICY.read_text(encoding="utf-8"))
    if policy_before.get("schema_version") != "v10_ed2_boundary_policy_v1":
        raise SystemExit("unexpected_policy_schema")
    if policy_before.get("trusted_issuers", {}).get(OLD_USER, {}).get("trust_domain") != "independent_shadow_acceptor":
        raise SystemExit("unexpected_old_trust_domain")

    CORRECTION.mkdir(parents=True, exist_ok=False)
    preimage = {
        "schema_version": "v10_ed2_semantic_correction_preimage_v1",
        "task_id": "V10-ED2-NARROW-CORRECTION-20260826",
        "captured_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "active_root_sha256": root_before,
        "paths": [snapshot(path) for path in (HELPER, OLD_SIGNER, POLICY, SECRET, SUDOERS)],
        "old_principals": {
            "builder": "qf-ed2-builder",
            "authority": "qf-ed2-authority",
            "issuer": OLD_USER,
        },
        "v9_guard": {
            "canonical_acceptance_key_sha256": sha256(ROOT / "09_configs/canonical_delivery_acceptance.key"),
            "root_pointer_sha256": sha256(ROOT / "00_root_seed/current_root_package.json"),
            "trading_state_not_modified": True,
        },
        "historical_delivery": str(ROOT / "04_reports/v10_ed2_engineering_delivery_candidate_20260825.json"),
        "historical_acceptance_fail": "V10-ED2-INDEPENDENT-ACCEPTANCE-20260825",
    }
    (CORRECTION / "preimage.json").write_text(json.dumps(preimage, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    dry_run = {
        "schema_version": "v10_ed2_semantic_correction_dry_run_v1",
        "task_id": preimage["task_id"],
        "status": "DRY_RUN_RECORDED_BEFORE_MUTATION",
        "actions": [
            "archive old signer and policy with false independence claim",
            "rename qf-ed2-acceptor to qf-ed2-capability-issuer preserving uid/gid",
            "install corrected helper, issuer, policy, builder retest and reacceptance procedure",
            "retain HMAC material and change no V9 or trading state",
        ],
        "not_actions": [
            "no asymmetric crypto migration",
            "no active root change",
            "no V10 activation",
            "no canonical acceptance",
            "no trading/capital/credential-root change",
        ],
        "rollback": str(CORRECTION / "rollback_v10_ed2_semantic_correction_20260826.sh"),
    }
    (CORRECTION / "DRY_RUN.json").write_text(json.dumps(dry_run, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for source, name in ((OLD_SIGNER, "historical_v10_ed2_acceptor_sign.py"), (POLICY, "historical_boundary_policy_v1.json"), (HELPER, "historical_authority_boundary_v1.py")):
        shutil.copy2(source, CORRECTION / name)
        os.chmod(CORRECTION / name, 0o444)
        os.chown(CORRECTION / name, 0, 0)

    old_user_exists = True
    try:
        pwd.getpwnam(NEW_USER)
        raise SystemExit("new_account_exists")
    except KeyError:
        pass
    try:
        pwd.getpwnam(OLD_USER)
    except KeyError:
        old_user_exists = False
    if not old_user_exists:
        raise SystemExit("old_account_missing")
    try:
        grp.getgrnam(OLD_USER)
    except KeyError:
        raise SystemExit("old_group_missing")

    run("/usr/sbin/groupmod", "-n", NEW_USER, OLD_USER)
    run("/usr/sbin/usermod", "-l", NEW_USER, "-g", NEW_USER, OLD_USER)
    run("/usr/sbin/usermod", "-d", "/var/empty", "-s", "/usr/sbin/nologin", NEW_USER)

    atomic_copy(STAGE / "v10_ed2_authority_boundary.py", HELPER, "root", "root", 0o555)
    atomic_copy(STAGE / "v10_ed2_capability_issuer.py", NEW_SIGNER, "root", NEW_USER, 0o550)
    OLD_SIGNER.unlink()

    policy = json.loads((STAGE / "v10_ed2_boundary_policy.json").read_text(encoding="utf-8"))
    policy["active_root_sha256"] = root_before
    policy["installed_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    policy["trusted_issuers"][NEW_USER]["secret_fingerprint"] = sha256(SECRET)
    atomic_write(POLICY, (json.dumps(policy, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(), AUTHORITY_USER, "root", 0o444)
    os.chown(SECRET, pwd.getpwnam(AUTHORITY_USER).pw_uid, grp.getgrnam(NEW_USER).gr_gid)
    os.chmod(SECRET, 0o440)

    atomic_copy(STAGE / "v10_ed2_builder_test.py", CORRECTION / "v10_ed2_builder_retest_20260826.py", "root", "root", 0o555)
    atomic_copy(STAGE / "INDEPENDENT_ACCEPTANCE_PROCEDURE.md", CORRECTION / "INDEPENDENT_REACCEPTANCE_PROCEDURE_20260826.md", "root", "root", 0o444)
    atomic_copy(STAGE / "rollback_v10_ed2_semantic_correction_20260826.sh", CORRECTION / "rollback_v10_ed2_semantic_correction_20260826.sh", "root", "root", 0o700)
    run("/usr/sbin/visudo", "-cf", "/etc/sudoers")

    files = {
        str(path): sha256(path)
        for path in (HELPER, NEW_SIGNER, POLICY, SECRET, SUDOERS, CORRECTION / "v10_ed2_builder_retest_20260826.py", CORRECTION / "INDEPENDENT_REACCEPTANCE_PROCEDURE_20260826.md", CORRECTION / "rollback_v10_ed2_semantic_correction_20260826.sh")
    }
    manifest = {
        "schema_version": "v10_ed2_semantic_correction_manifest_v1",
        "task_id": "V10-ED2-NARROW-CORRECTION-20260826",
        "parent_task": "V10-SHADOW-IMPLEMENTATION-ED2-FULL-AUTONOMY-20260825",
        "status": "DELIVERY_CANDIDATE_PENDING_INDEPENDENT_REACCEPTANCE",
        "active_root_sha256": root_before,
        "principals": {
            "builder": {"name": BUILDER_USER, "uid": pwd.getpwnam(BUILDER_USER).pw_uid},
            "authority": {"name": AUTHORITY_USER, "uid": pwd.getpwnam(AUTHORITY_USER).pw_uid},
            "capability_issuer": {"name": NEW_USER, "uid": pwd.getpwnam(NEW_USER).pw_uid},
        },
        "cryptographic_trust_domain": "protected_authority_internal_crypto_domain",
        "cryptographic_independence": False,
        "external_independent_acceptor": "cloud-hub-01 / Hermes red-team acceptance lane",
        "files": files,
        "historical_archives": {
            name: sha256(CORRECTION / name)
            for name in ("historical_v10_ed2_acceptor_sign.py", "historical_boundary_policy_v1.json", "historical_authority_boundary_v1.py")
        },
        "hmac_material_unchanged": True,
        "canonical_effect": False,
        "production_effect": False,
        "v10_root_activation": False,
        "trading_effect": False,
    }
    (CORRECTION / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(CORRECTION / "manifest.json", 0o444)
    print(json.dumps({"status": "SEMANTIC_CORRECTION_APPLIED", "correction": str(CORRECTION), "manifest": str(CORRECTION / "manifest.json"), "active_root_sha256": root_before}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
