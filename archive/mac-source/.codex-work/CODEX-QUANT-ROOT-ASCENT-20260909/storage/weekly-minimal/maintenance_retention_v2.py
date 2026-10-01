#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Bounded retention for the Quant Fabric Hub.

This tool deliberately manages only a small, reviewed set of regenerable or
superseded objects. It never recursively prunes the canonical ledger,
evidence tree, active root, or an unknown backup directory.

Reports are append-only JSON files under 04_reports. A non-zero preflight
check turns an action into SKIP; this is intentionally fail-closed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


TASK_ID = "CODEX-CONSOLIDATED-MAINTENANCE-CLEANUP-AND-RUNTIME-PROMPT-V2-20260827"
ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups" / TASK_ID
ACTIVE_HERMES_LINK = ROOT / "06_services" / "hermes" / "hermes-agent"
ACTIVE_ROOT_DIR = ROOT / "00_root_seed"
LOG_ROOT = ROOT / "05_logs"

if str(ROOT / "10_scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "10_scripts"))

from pre_mutation_consumer_proof import (  # noqa: E402
    mutation_lock,
    prove_before_mutate,
    revalidate_before_mutate,
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def run(argv: list[str], timeout: int = 30) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            argv,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)
    return proc.returncode, proc.stdout, proc.stderr


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def path_bytes(path: Path) -> int:
    if path.is_symlink():
        return path.lstat().st_size
    if path.is_file():
        return path.stat().st_size
    total = 0
    for child in path.rglob("*"):
        try:
            if child.is_file() and not child.is_symlink():
                total += child.stat().st_size
        except FileNotFoundError:
            continue
    return total


def directory_file_count(path: Path) -> int:
    if path.is_file():
        return 1
    count = 0
    for child in path.rglob("*"):
        try:
            count += int(child.is_file())
        except FileNotFoundError:
            continue
    return count


def active_control_files() -> list[Path]:
    """Return live systemd and enabled Hermes no-agent control files only."""
    files = [path for path in Path("/etc/systemd/system").glob("*") if path.is_file()]
    jobs_path = ROOT / "09_configs" / "hermes" / "cron" / "jobs.json"
    if not jobs_path.exists():
        return files
    files.append(jobs_path)
    try:
        jobs = json.loads(jobs_path.read_text(encoding="utf-8")).get("jobs", [])
    except (OSError, ValueError):
        return files
    pending = [
        ROOT / "09_configs" / "hermes" / "scripts" / job["script"]
        for job in jobs
        if job.get("enabled") and job.get("script")
    ]
    seen: set[Path] = set()
    while pending:
        candidate = pending.pop()
        if candidate in seen or not candidate.is_file() or candidate.is_symlink():
            continue
        seen.add(candidate)
        files.append(candidate)
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in re.findall(r"/opt/quant-fabric/(?:10_scripts|09_configs/hermes/scripts)/[A-Za-z0-9_.-]+", text):
            nested = Path(match)
            if nested not in seen:
                pending.append(nested)
    return files


def text_references(path: Path) -> list[str]:
    """Find live control-plane files mentioning an absolute path."""
    needle = str(path)
    matches: list[str] = []
    this_tool = Path(__file__).resolve()
    for candidate in active_control_files():
        if not candidate.is_file() or candidate.is_symlink():
            continue
        if candidate.resolve() == this_tool:
            continue
        try:
            if candidate.stat().st_size > 8 * 1024 * 1024:
                continue
            data = candidate.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeError):
            continue
        if needle in data:
            matches.append(str(candidate))
    return sorted(set(matches))


def open_file_references(path: Path) -> list[str]:
    rc, out, _ = run(["lsof", "-Fn", "--", str(path)], timeout=15)
    if rc in (0, 1):
        return [line[1:] for line in out.splitlines() if line.startswith("n")]
    try:
        expected = path.resolve()
    except OSError:
        expected = path
    matches: list[str] = []
    for proc in Path("/proc").glob("[0-9]*"):
        fd_dir = proc / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except OSError:
            continue
        for fd in fds:
            try:
                actual = Path(fd.resolve())
            except OSError:
                continue
            if actual == expected or is_within(actual, expected):
                matches.append(f"pid:{proc.name}:{actual}")
    return sorted(set(matches))


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def active_reference_preflight(path: Path) -> dict[str, Any]:
    proof = prove_before_mutate(
        path,
        operation="retention_preflight",
        root=ROOT,
        classification="UNKNOWN",
        declared_role="legacy_preflight_compatibility",
    )
    consumers = proof["consumers"]
    is_active_hermes = "active_hermes_runtime" in proof["protected_reasons"]
    return {
        "text_references": sorted(set(consumers["text"] + consumers["imports"])),
        "open_file_references": consumers["open_files"],
        "is_active_hermes_target": is_active_hermes,
        "registered_aliases": consumers["symlinks"],
        "unknowns": proof["unknowns"],
        "consumer_proof": proof,
        "safe": proof["safe"],
    }


def freqtrade_metadata(path: Path) -> dict[str, Any]:
    metadata: dict[str, Any] = {"path": str(path)}
    if not path.exists():
        return metadata
    if (path / ".git").exists():
        rc, out, err = run(["git", "-C", str(path), "rev-parse", "HEAD"])
        metadata["git_head"] = out.strip() if rc == 0 else None
        metadata["git_head_error"] = err.strip() if rc else None
        rc, out, err = run(["git", "-C", str(path), "remote", "get-url", "origin"])
        metadata["git_origin"] = out.strip() if rc == 0 else None
        metadata["git_origin_error"] = err.strip() if rc else None
    return metadata


def venv_metadata(path: Path) -> dict[str, Any]:
    metadata: dict[str, Any] = {"path": str(path)}
    python = path / "bin" / "python"
    if not python.exists():
        return metadata
    rc, out, err = run([str(python), "-m", "pip", "freeze"], timeout=90)
    if rc == 0:
        metadata["pip_freeze_sha256"] = hashlib.sha256(out.encode()).hexdigest()
        metadata["pip_freeze_lines"] = len(out.splitlines())
        snapshot = BACKUP / f"{path.name}.pip-freeze.txt"
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(out, encoding="utf-8")
        metadata["pip_freeze_snapshot"] = str(snapshot)
        metadata["pip_freeze_snapshot_sha256"] = sha256_file(snapshot)
    else:
        metadata["pip_freeze_error"] = err.strip()
    rc, out, err = run([str(python), "-m", "freqtrade", "--version"], timeout=45)
    metadata["freqtrade_version"] = out.strip() if rc == 0 else None
    metadata["freqtrade_version_error"] = err.strip() if rc else None
    return metadata


def record_path(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {"path": str(path), "exists": path.exists() or path.is_symlink()}
    if not data["exists"]:
        return data
    data["bytes"] = path_bytes(path)
    data["files"] = directory_file_count(path)
    if path.is_file():
        data["sha256"] = sha256_file(path)
    return data


def target_paths() -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    service_root = ROOT / "06_services"
    freqtrade_root = service_root / "freqtrade"
    for path in sorted(service_root.glob("hermes/hermes-agent-v0.20.4-*")):
        targets.append({
            "key": "inactive_hermes_release",
            "kind": "remove_tree",
            "path": path,
            "classification": "REGENERABLE",
            "recovery": "Re-clone official tag v2026.8.18; active v0.20.5 is separate.",
        })
    for path in sorted(freqtrade_root.glob("freqtrade-2026.6-pre*")):
        targets.append({
            "key": "deprecated_freqtrade_source",
            "kind": "remove_tree",
            "path": path,
            "classification": "REGENERABLE",
            "recovery": "Re-clone the recorded origin and commit from pre-image metadata.",
        })
    for path in sorted(freqtrade_root.glob(".upgrade_2026.6")):
        targets.append({
            "key": "deprecated_freqtrade_upgrade_marker",
            "kind": "remove_tree",
            "path": path,
            "classification": "SUPERSEDED_AUDIT_COPY",
            "recovery": "The V9 lineage records the completed upgrade.",
        })
    for path in sorted(freqtrade_root.glob("freqtrade-2026.7-*")):
        targets.append({
            "key": "inactive_hub_freqtrade_source",
            "kind": "remove_tree",
            "path": path,
            "classification": "REGENERABLE",
            "recovery": "Re-clone recorded origin and commit; heavy research belongs to local-01.",
        })
    for path in sorted(freqtrade_root.glob("venv-2026.7-*")):
        targets.append({
            "key": "inactive_hub_freqtrade_venv",
            "kind": "remove_tree",
            "path": path,
            "classification": "REGENERABLE",
            "recovery": "Recreate from captured pip-freeze and recorded source commit.",
        })
    for path in (Path("/root/.cache/uv"), Path("/root/.cache/pip")):
        targets.append({
            "key": f"regenerable_{path.name}_cache",
            "kind": "remove_tree",
            "path": path,
            "classification": "CACHE",
            "recovery": "The package manager recreates this cache on demand.",
        })
    for path in sorted((ROOT / "08_backups").glob("CODEX-SYSTEM-BASELINE-*/preimage/state.db.before")):
        targets.append({
            "key": "superseded_hermes_state_preimage",
            "kind": "compress_file",
            "path": path,
            "classification": "SUPERSEDED_AUDIT_COPY",
            "recovery": "Use adjacent .gz with gzip -dc; source digest is recorded.",
        })
    for path in sorted((ROOT / "08_backups").glob(".release-stage-v9-r2-*")):
        targets.append({
            "key": "inactive_v9_release_stage",
            "kind": "remove_tree",
            "path": path,
            "classification": "STAGE",
            "recovery": "Immutable V9 root and current rollback set remain retained.",
        })
    return targets


def prepare_target(target: dict[str, Any]) -> dict[str, Any]:
    path = Path(target["path"])
    item = dict(target)
    item["path"] = str(path)
    item["object"] = record_path(path)
    if not item["object"]["exists"]:
        item["decision"] = "SKIP_ABSENT"
        return item
    proof = prove_before_mutate(
        path,
        operation=item["kind"],
        root=ROOT,
        classification=item.get("classification", "UNKNOWN"),
        declared_role=item.get("key", "retention_target"),
    )
    item["consumer_proof"] = proof
    item["preflight"] = {
        "text_references": sorted(set(proof["consumers"]["text"] + proof["consumers"]["imports"])),
        "open_file_references": proof["consumers"]["open_files"],
        "registered_aliases": proof["consumers"]["symlinks"],
        "is_active_hermes_target": "active_hermes_runtime" in proof["protected_reasons"],
        "unknowns": proof["unknowns"],
        "safe": proof["safe"],
    }
    if "freqtrade" in item["key"] and path.name.startswith("freqtrade-"):
        item["source_metadata"] = freqtrade_metadata(path)
    if "freqtrade_venv" in item["key"]:
        item["venv_metadata"] = venv_metadata(path)
    item["decision"] = "READY" if proof["safe"] else proof["status"]
    return item


def gzip_verified(source: Path) -> dict[str, Any]:
    source_digest = sha256_file(source)
    source_bytes = source.stat().st_size

    def inspect_archive(archive: Path) -> tuple[str, int]:
        digest = hashlib.sha256()
        restored_bytes = 0
        with gzip.open(archive, "rb") as reader:
            for block in iter(lambda: reader.read(1024 * 1024), b""):
                digest.update(block)
                restored_bytes += len(block)
        return digest.hexdigest(), restored_bytes

    destination = source.with_name(f"{source.name}.gz")
    if destination.is_symlink():
        raise RuntimeError("refusing to write through symlink archive destination")
    if destination.exists():
        restored_digest, restored_bytes = inspect_archive(destination)
        if restored_digest != source_digest or restored_bytes != source_bytes:
            destination = source.with_name(f"{source.name}.{source_digest[:16]}.gz")
    if not destination.exists():
        temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
        try:
            with source.open("rb") as reader, gzip.open(temporary, "wb", compresslevel=6) as writer:
                shutil.copyfileobj(reader, writer, length=1024 * 1024)
            restored_digest, restored_bytes = inspect_archive(temporary)
            if restored_digest != source_digest or restored_bytes != source_bytes:
                raise RuntimeError("gzip verification failed; source is preserved")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    restored_digest, restored_bytes = inspect_archive(destination)
    if restored_digest != source_digest or restored_bytes != source_bytes:
        raise RuntimeError("gzip verification failed; source is preserved")
    archive_digest = sha256_file(destination)
    source.unlink()
    return {
        "archive": str(destination),
        "source_sha256": source_digest,
        "archive_sha256": archive_digest,
        "restored_sha256": restored_digest,
        "source_bytes": source_bytes,
        "archive_bytes": destination.stat().st_size,
    }


def execute_prepared(item: dict[str, Any]) -> dict[str, Any]:
    if item["decision"] != "READY":
        return item
    path = Path(item["path"])
    before = int(item["object"]["bytes"])
    proof = item.get("consumer_proof")
    if not isinstance(proof, dict):
        item["action"] = "BLOCKED_NO_CONSUMER_PROOF"
        item["reclaimed_bytes"] = 0
        return item
    revalidation = revalidate_before_mutate(proof, root=ROOT)
    item["revalidation"] = revalidation
    if not revalidation["safe"]:
        item["action"] = "BLOCKED_REVALIDATION"
        item["decision"] = "BLOCK_MUTATION"
        item["reclaimed_bytes"] = 0
        return item
    try:
        if item["kind"] == "remove_tree":
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
            item["action"] = "REMOVED"
            item["reclaimed_bytes"] = before
        elif item["kind"] == "compress_file":
            archive = gzip_verified(path)
            item["action"] = "COMPRESSED_VERIFIED"
            item["archive"] = archive
            item["reclaimed_bytes"] = before - int(archive["archive_bytes"])
        else:
            item["action"] = "SKIP_UNKNOWN_KIND"
            item["reclaimed_bytes"] = 0
        item["postcondition"] = record_path(path)
    except Exception as exc:
        item["action"] = "FAILED_PRESERVED_OR_PARTIAL"
        item["error"] = str(exc)
        item["reclaimed_bytes"] = 0
    return item


def recurring_actions() -> list[dict[str, Any]]:
    """Only bounded, regenerable classes are touched on recurring runs."""
    now = time.time()
    results: list[dict[str, Any]] = []
    rules = [
        (Path("/root/.cache/uv/archive-v0"), 14 * 86400, "remove_file"),
        (Path("/root/.cache/pip/http-v2"), 14 * 86400, "remove_file"),
        (LOG_ROOT, 7 * 86400, "gzip_log"),
        (LOG_ROOT, 90 * 86400, "delete_gzip_log"),
    ]
    for base, age, action in rules:
        record: dict[str, Any] = {"base": str(base), "action": action, "age_seconds": age, "items": []}
        if not base.exists():
            results.append(record)
            continue
        for candidate in base.rglob("*"):
            try:
                if not candidate.is_file() or candidate.is_symlink() or now - candidate.stat().st_mtime < age:
                    continue
            except FileNotFoundError:
                continue
            if action == "gzip_log" and candidate.suffix != ".log":
                continue
            if action == "delete_gzip_log" and candidate.suffix != ".gz":
                continue
            proof = prove_before_mutate(
                candidate,
                operation=action,
                root=ROOT,
                classification="LOG" if "log" in action else "CACHE",
                declared_role="recurring_retention:%s" % action,
            )
            record["items"].append({
                "path": str(candidate),
                "decision": "READY" if proof["safe"] else proof["status"],
                "bytes": candidate.stat().st_size,
                "consumer_proof": proof,
            })
        results.append(record)
    return results


def execute_recurring(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for record in records:
        for item in record["items"]:
            if item["decision"] != "READY":
                continue
            path = Path(item["path"])
            proof = item.get("consumer_proof")
            if not isinstance(proof, dict):
                item["action"] = "BLOCKED_NO_CONSUMER_PROOF"
                continue
            revalidation = revalidate_before_mutate(proof, root=ROOT)
            item["revalidation"] = revalidation
            if not revalidation["safe"]:
                item["action"] = "BLOCKED_REVALIDATION"
                item["decision"] = "BLOCK_MUTATION"
                continue
            try:
                if record["action"] == "remove_file":
                    path.unlink()
                    item["action"] = "REMOVED"
                elif record["action"] == "gzip_log":
                    gzip_verified(path)
                    item["action"] = "COMPRESSED_VERIFIED"
                else:
                    path.unlink()
                    item["action"] = "REMOVED"
            except Exception as exc:
                item["action"] = "FAILED"
                item["error"] = str(exc)
    return records


def write_report(payload: dict[str, Any]) -> Path:
    REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%SZ")
    destination = REPORTS / f"maintenance_retention_v2_{stamp}.json"
    destination.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return destination


def disk_state() -> dict[str, Any]:
    state = os.statvfs(ROOT)
    total = state.f_blocks * state.f_frsize
    used = (state.f_blocks - state.f_bfree) * state.f_frsize
    available = state.f_bavail * state.f_frsize
    effective = used + available
    percent = 100 * used / effective if effective else None
    inode_percent = 100 * (state.f_files - state.f_favail) / state.f_files if state.f_files else None
    reserve_floor = 4 * 1024**3
    critical = (percent is None or inode_percent is None or percent >= 90 or inode_percent >= 90
                or available <= reserve_floor or state.f_favail < max(100000, state.f_files // 10))
    warning = percent is not None and percent >= 85 or inode_percent is not None and inode_percent >= 85
    return {
        "total": total, "used": used, "free": available, "sample_unix": time.time(),
        "basis": "statvfs_used_plus_unreserved_available",
        "available_bytes": available, "reserved_bytes": (state.f_bfree - state.f_bavail) * state.f_frsize,
        "total_inodes": state.f_files, "free_inodes": state.f_favail,
        "usage_percent": percent, "inode_usage_percent": inode_percent,
        "pressure": "CRITICAL" if critical else "WARNING" if warning else "NORMAL",
        "headroom_to_85_bytes": max(0, int(effective * 0.85 - used)),
        "headroom_to_90_bytes": max(0, int(effective * 0.90 - used)),
        "recovery_floor_bytes": reserve_floor,
        "growth_peak_and_pending_reservation_status": "UNKNOWN_NOT_ALLOCATION_ADMISSION",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("audit", "dry-run", "execute", "recurring"), default="audit")
    parser.add_argument("--run-id", default="")
    args = parser.parse_args()

    BACKUP.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "task_id": TASK_ID,
        "generated_at": utc_now(),
        "run_id": args.run_id or None,
        "mode": args.mode,
        "disk_before": disk_state(),
        "active_hermes_target": str(ACTIVE_HERMES_LINK.resolve()) if ACTIVE_HERMES_LINK.exists() else None,
    }
    with mutation_lock(ROOT) as lock_path:
        payload["mutation_lock"] = lock_path
        if args.mode == "audit":
            payload["audit_status"] = "CAPACITY_SAMPLED_NO_RETENTION_MUTATION"
        elif args.mode == "recurring":
            records = recurring_actions()
            payload["recurring_actions"] = execute_recurring(records)
        else:
            prepared = [prepare_target(target) for target in target_paths()]
            payload["targets"] = [execute_prepared(item) for item in prepared] if args.mode == "execute" else prepared
    payload["disk_after"] = disk_state()
    payload["report_sha256_scope"] = "FILE_SHA256_OF_THIS_REPORT_AFTER_WRITE"
    report = write_report(payload)
    print(json.dumps({"report": str(report), "sha256": sha256_file(report)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
