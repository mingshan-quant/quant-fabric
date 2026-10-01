"""Small compare-and-swap deployment over existing report/attention locks.

Successor: receipt publication participates in the guarded rollback transaction.
No task/ledger writes, service restarts, report generation or acceptance actions.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
from uuid import uuid4


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def atomic(path, raw, mode):
    fd, temporary = tempfile.mkstemp(prefix=".scoped-deploy-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read(path):
    for parent in (path, *path.parents):
        assert not parent.is_symlink(), str(parent)
    assert stat.S_ISREG(path.stat().st_mode), str(path)
    return path.read_bytes()


def remove_owned(path, identity, expected=None):
    try:
        current = path.lstat()
    except FileNotFoundError:
        return
    if (current.st_dev, current.st_ino) != identity or (
            expected is not None and read(path) != expected):
        raise RuntimeError("receipt cleanup CAS conflict: " + str(path))
    path.unlink()


def publish_receipt(path, result):
    raw = json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")
    temporary = path.with_name(".scoped-receipt-" + uuid4().hex)
    handle = temporary.open("xb")
    identity = None
    published = False
    try:
        with handle:
            inode = os.fstat(handle.fileno())
            identity = (inode.st_dev, inode.st_ino)
            if handle.write(raw) != len(raw):
                raise OSError("short receipt write")
            handle.flush()
            os.fsync(handle.fileno())
        current = temporary.lstat()
        if (current.st_dev, current.st_ino) != identity or read(temporary) != raw:
            raise RuntimeError("receipt staging CAS conflict")
        # Same-filesystem hard link publishes complete bytes with exclusive creation.
        os.link(temporary, path)
        published = True
        remove_owned(temporary, identity, raw)
    except BaseException as error:
        cleanup_errors = []
        owned = ([(path, raw)] if published else []) + ([(temporary, None)] if identity else [])
        for candidate, expected in owned:
            try:
                remove_owned(candidate, identity, expected)
            except Exception as cleanup_error:
                cleanup_errors.append(str(cleanup_error))
        if cleanup_errors:
            raise RuntimeError("receipt cleanup incomplete: " + "; ".join(cleanup_errors)) from error
        raise


def apply(root, stage, plan, mode):
    assert mode in {"dry-run", "apply", "restore-before-first-new-seal"}
    root = root.resolve()
    stage = stage.resolve()
    pointer = root / "00_root_seed/current_root_package.json"
    assert sha(read(pointer)) == plan["root_pointer_sha256"]
    assert len(plan["files"]) <= 12 and len({r["target"] for r in plan["files"]}) == len(plan["files"])
    receipt_path = stage / (plan["batch"] + "-" + mode + "-receipt.json")
    assert not receipt_path.exists(), "existing receipt: reconcile instead of repeat"
    locks = [Path(p) for p in plan["existing_locks"]]
    with ExitStack() as stack:
        for path in sorted(locks):
            assert path.is_file() and not path.is_symlink(), "existing lock required"
            handle = stack.enter_context(path.open("r"))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == "restore-before-first-new-seal" and any(
                r["target"].endswith("operating_report.py") for r in plan["files"]):
            issued = list((root / "04_reports/operating_daily").glob("*/revisions/*.json"))
            assert len(issued) <= 1000, "restore report coverage requires bounded review"
            for path in issued:
                assert path.stat().st_size <= 16 * 1024 * 1024
                assert not json.loads(read(path)).get("seven_dimensions"), (
                    "new report issued: use collector-only compatibility rollback")
        materials = []
        for row in plan["files"]:
            target, source = root / row["target"], stage / row["source"]
            assert target.is_relative_to(root) and source.is_relative_to(stage)
            assert ".." not in Path(row["target"]).parts and ".." not in Path(row["source"]).parts
            new = read(source)
            assert sha(new) == row["after_sha256"], row["target"]
            if target.suffix == ".py":
                compile(new, str(target), "exec")
            old = read(target) if target.exists() else None
            expected = row["before_sha256"] if mode != "restore-before-first-new-seal" else row["after_sha256"]
            assert (sha(old) if old is not None else None) == expected, "live CAS: " + row["target"]
            preimage = stage / "preimage" / row["target"]
            if mode == "restore-before-first-new-seal":
                desired = read(preimage) if row["before_sha256"] else None
                assert (sha(desired) if desired is not None else None) == row["before_sha256"]
            else:
                desired = new
                if old is not None and mode == "apply":
                    preimage.parent.mkdir(parents=True, exist_ok=True)
                    if preimage.exists():
                        assert read(preimage) == old
                    else:
                        with preimage.open("xb") as handle:
                            handle.write(old)
                            handle.flush()
                            os.fsync(handle.fileno())
            materials.append((row, target, old, desired,
                              stat.S_IMODE(target.stat().st_mode) if old is not None else row.get("mode", 0o644)))
        changed = []
        try:
            if mode != "dry-run":
                for row, target, old, desired, permissions in materials:
                    assert sha(read(pointer)) == plan["root_pointer_sha256"]
                    assert (read(target) if target.exists() else None) == old, "concurrent target mutation"
                    if desired is None:
                        target.unlink()
                    else:
                        atomic(target, desired, permissions)
                    changed.append((target, old, desired, permissions))
                for _, target, _, desired, _ in materials:
                    assert (read(target) if target.exists() else None) == desired
            result = {"at": datetime.now(timezone.utc).isoformat(), "mode": mode,
                      "files": plan["files"], "root_pointer_sha256": plan["root_pointer_sha256"],
                      "plan_sha256": sha(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()),
                      "independent_acceptance": False, "task_dispatched": False,
                      "report_generated": False, "notification_sent": False}
            publish_receipt(receipt_path, result)
        except BaseException as error:
            rollback_errors = []
            # Preserve conflicting external writes; still restore other owned targets.
            for target, old, desired, permissions in reversed(changed):
                try:
                    assert (read(target) if target.exists() else None) == desired, "rollback CAS conflict: " + str(target)
                    if old is None:
                        target.unlink()
                    else:
                        atomic(target, old, permissions)
                    assert (read(target) if target.exists() else None) == old, "rollback readback: " + str(target)
                except Exception as rollback_error:
                    rollback_errors.append(str(rollback_error))
            if rollback_errors:
                raise RuntimeError("deployment failed; rollback incomplete: " + "; ".join(rollback_errors)) from error
            raise
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/opt/quant-fabric"))
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--mode", choices=("dry-run", "apply", "restore-before-first-new-seal"), default="dry-run")
    args = parser.parse_args()
    print(json.dumps(apply(args.root, args.stage, json.loads(args.plan.read_bytes()), args.mode)))
