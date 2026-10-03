"""One-file CAS deployment after original Hermes/Registry qualification."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def physical(path, root, limit=1048576):
    if not path.is_absolute() or path.resolve() != path or root not in path.parents:
        raise ValueError("physical_scope")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise ValueError("physical_file_limit")
    raw = path.read_bytes()
    if len(raw) > limit:
        raise ValueError("size_limit")
    return raw


def atomic(path, raw, mode):
    fd, name = tempfile.mkstemp(prefix=".lease-scope-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--acceptance", required=True, type=Path)
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    root = args.root
    if root != Path("/opt/quant-fabric") or root.resolve() != root:
        raise ValueError("production_root_only")
    manifest_raw = physical(args.manifest, root)
    signed_raw = physical(args.acceptance, root)
    manifest, signed = json.loads(manifest_raw), json.loads(signed_raw)
    if (signed["manifest_path"] != str(args.manifest) or signed["manifest_sha256"] != sha(manifest_raw)
        or signed["reviewed_by"] != "cloud-hub-01 / Hermes"
        or signed["decision"] not in ("ACCEPTED", "ACCEPTED_WITH_NOTES")
        or manifest["manifest_id"] != "durable-lease-proof-scope-20261003-r1"
        or manifest["production_source"] != "10_scripts/durable_worker_autonomy_monitor.py"):
        raise ValueError("signed_scope")
    sys.path.insert(0, str(root / "10_scripts"))
    spec = importlib.util.spec_from_file_location("original_registry", root / "10_scripts/canonical_delivery_registry.py")
    registry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(registry)
    if registry.ROOT != root:
        raise ValueError("registry_root_scope")
    errors = registry.acceptance_contract_errors(signed)
    if errors or signed["active_root_sha256"] != registry.root_sha256():
        raise ValueError("original_acceptance_validation:" + str(errors))
    # This is the original authorized operator projection, not a signer or a
    # broadened native sandbox. Its own lock and append-only dedup are retained.
    registry.refresh()
    matches = []
    for line in (root / "14_ledgers/canonical_delivery_registry.jsonl").open():
        row = json.loads(line)
        if row.get("delivery_identity") == signed["delivery_identity"]:
            matches.append(row)
    event = matches[-1] if matches else {}
    if (event.get("canonical_accepted") is not True
        or event.get("acceptance_evidence_sha256") != sha(signed_raw)):
        raise ValueError("registry_consumption")
    rows = [r for r in manifest["files"] if r["sha256"] == manifest["candidate_after_sha256"]]
    if len(rows) != 1:
        raise ValueError("candidate_identity")
    candidate = physical(root / rows[0]["path"], root)
    if sha(candidate) != rows[0]["sha256"]:
        raise ValueError("candidate_hash")
    target = root / manifest["production_source"]
    folder = args.manifest.parent / "deployment"
    folder.mkdir(exist_ok=True)
    backup = folder / "preimage.py"
    lock = root / "14_ledgers/.durable_worker_autonomy_monitor.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("monitor_lock_not_regular")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        old = physical(target, root)
        before, after = manifest["production_before_sha256"], manifest["candidate_after_sha256"]
        expected, replacement = (after, before) if args.rollback else (before, after)
        mode = stat.S_IMODE(target.stat().st_mode)
        if backup.exists():
            if sha(physical(backup, root)) != before:
                raise ValueError("preimage_conflict")
        elif not args.rollback and sha(old) == before:
            atomic(backup, old, 0o600)
        else:
            raise ValueError("no_original_preimage")
        desired = physical(backup, root) if args.rollback else candidate
        if sha(old) == expected:
            atomic(target, desired, mode)
        elif sha(old) != replacement:
            raise ValueError("source_cas_conflict")
        if sha(physical(target, root)) != replacement:
            raise ValueError("post_deployment_hash")
        receipt = dict(schema="durable-proof-selector-deployment/1",
            observed_utc=datetime.now(timezone.utc).isoformat(), rollback=args.rollback,
            manifest_sha256=sha(manifest_raw), acceptance_sha256=sha(signed_raw),
            registry_event_id=event["event_id"], deployed_sha256=replacement,
            preimage_sha256=before, production_target=str(target), builder_signing=False,
            database_restore=False, task_dispatch=False, economic_result=False)
        atomic(folder / ("rollback-receipt.json" if args.rollback else "receipt.json"),
               (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode(), 0o640)
        print(json.dumps(receipt))
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
