"""Candidate post-activation 118->117 rollback; never dispatches a Worker task."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
import types


PUBLISHERS = {
    118: ("publication118-final/publish_worker_v118.py",
          "7868dea9bdd13ebb48b7902fb3cdf8ade21aa40d1457d24134423d7657cf58d0"),
}
GATE_SHA256 = "e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87"
NODE = "local-01"


class Refused(RuntimeError):
    pass


def require(value, reason):
    if not value:
        raise Refused(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def regular(path):
    require(stat.S_ISREG(path.lstat().st_mode), "nonregular_input")
    return path.read_bytes()


def pinned_module(path, expected, name):
    raw = regular(path)
    require(sha(raw) == expected, "dependency_hash_mismatch")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module  # Required by the publisher's dataclass decorator.
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def publisher(version, path=None):
    require(version in PUBLISHERS, "unsupported_reverse_pair")
    relative, expected = PUBLISHERS[version]
    path = Path(path) if path else Path(__file__).resolve().parents[2] / relative
    return pinned_module(path, expected, "recovery_publisher_" + str(version))


def target_identity(pub, release):
    manifest = json.loads(release.manifest)
    return {"worker_version": manifest["worker_version"],
            "package_hash": pub.PINS[release.version]["archive"],
            "source_hash": pub.PINS[release.version]["source"],
            "manifest_sha256": sha(release.manifest),
            "manifest_identity_hash": sha(canonical(manifest))}


def post_activation_gate(pub, root, active, runtime_instance):
    gate = pinned_module(root / "10_scripts/worker_dispatch_gate.py", GATE_SHA256,
                         "recovery_worker_dispatch_gate")
    snapshots, paths, hashes, errors = gate._load_snapshots(root)
    require(not errors, "unreadable_governance_sources")
    # The existing loader parses and hashes separately. Bind its parsed objects
    # to a matching regular-file read; do not emit the underlying ledger data.
    for key, path in paths.items():
        raw = regular(path)
        require(sha(raw) == hashes[key] and json.loads(raw) == snapshots[key],
                "governance_snapshot_changed")
    require(hashes["manifest"] in {pub.PINS[v]["manifest"] for v in pub.PINS},
            "advertised_manifest_outside_reverse_pair")
    latest = snapshots["latest_node_state"]
    worker = latest.get("workers", latest).get(NODE) or {}
    require(bool(runtime_instance) and worker.get("runtime_instance_id") == runtime_instance,
            "runtime_instance_CAS")
    identity = target_identity(pub, active)
    require(worker.get("runtime_source_hash") == identity["source_hash"],
            "activated_runtime_source_CAS")
    require(worker.get("manifest_identity_hash") == identity["manifest_identity_hash"],
            "activated_manifest_identity_CAS")
    # Only desired identity is replaced in memory. Runtime/governance evidence
    # stays unmodified; actual version, package, source, idle and freshness gates run.
    result = gate.evaluate_worker_dispatch(
        NODE, root=root, snapshots={**snapshots, "manifest": json.loads(active.manifest)},
        required_capabilities=["worker_self_update"], require_idle=True,
        task_risk_class="PACKAGE_ATTESTATION", task_type="worker_package_attestation")
    age = result.get("canonical_runtime_age_seconds")
    require(age is not None and 0 <= age <= 180, "runtime_stale_or_future")
    require(result.get("dispatch_eligible") is True,
            "activated_runtime_not_eligible:" + ",".join(result.get("blockers") or []))
    return result


def recover(root, state, from_version, root_sha256, transaction_sha256,
            runtime_instance, *, apply=False, publisher_path=None):
    """Dry-run by default. Apply delegates all package writes to frozen operate()."""
    pub = publisher(from_version, publisher_path)
    root, state = Path(root), Path(state)
    pub.directory(root)
    pub.directory(state)
    root, state = root.resolve(), state.resolve()
    packages = root / "11_packages"
    require(not state.is_relative_to(packages), "state_overlaps_packages")
    require(re.fullmatch(r"[0-9a-f]{64}", transaction_sha256 or ""),
            "explicit_transaction_hash_required")
    gate_results = []

    def context():
        pub.check_root(root, root_sha256)
        require(sha(regular(state / "transaction.json")) == transaction_sha256,
                "transaction_hash_CAS")
        claim, old = pub.load_preimage(state, root, root_sha256)
        active = pub.decode_release(
            pub.regular(state / f"target{from_version}.zip"),
            pub.regular(state / f"target{from_version}_manifest.json"),
            from_version, pub.PINS[from_version])
        return claim, old, active

    def gate():
        _, _, active = context()
        result = post_activation_gate(pub, root, active, runtime_instance)
        gate_results.append(result)
        return result

    # Inspect with the original lock and validators, without invoking forward
    # dry-run (which intentionally has a different, pre-activation gate).
    with pub.publication_lock(packages):
        claim, old, active = context()
        pub.mixed_check(packages, old, active, claim)
        gate()
        pub.check_root(root, root_sha256)
    receipt = None
    if apply:
        # operate reacquires the same lock and revalidates preimage/mixed CAS;
        # gate rereads runtime and transaction after that reacquisition.
        receipt = pub.operate(root, state / "unused-stage", state, root_sha256,
                              "rollback", gate=gate)
    return {"schema_version": "post_activation_reverse_package_v1",
            "status": "HUB_REVERSED_WORKER_NOT_VERIFIED" if apply else "DRY_RUN_ELIGIBLE",
            "from_version": from_version, "to_version": from_version - 1,
            "node_id": NODE, "expected_runtime_instance_id": runtime_instance,
            "root": str(root), "root_sha256": root_sha256,
            "transaction_sha256": transaction_sha256,
            "source_identity": target_identity(pub, active),
            "target_identity": target_identity(pub, old),
            "gate_fingerprints": [item["blocker_fingerprint"] for item in gate_results],
            "publisher_receipt": receipt,
            "task_type": "worker_self_update", "task_id": None,
            "task_id_status": "BIND_EXACT_OFFICIAL_TASK_ID_AT_HANDOFF_NOT_RESERVED",
            "task_created": False, "windows_recovery": "NOT_RUN",
            "economic_ledger_rollback": False, "formal_acceptance": False}


def verify_task(task, handoff, expected_task_id):
    """Read-only identity check, not admission, authorization, or task creation."""
    require(handoff.get("schema_version") == "post_activation_reverse_package_v1"
            and handoff.get("status") == "HUB_REVERSED_WORKER_NOT_VERIFIED",
            "successful_reverse_handoff_required")
    require(bool(expected_task_id) and task.get("task_id") == expected_task_id,
            "official_task_id_CAS")
    require(task.get("task_type") == "worker_self_update"
            and task.get("target_node") == NODE, "official_task_route_CAS")
    target = handoff["target_identity"]
    params = task.get("params") or {}
    # Existing monitor and API emit different version keys. Accept only their
    # exact equivalent identities, never a conflicting second declaration.
    versions = [params[k] for k in ("target_version", "target_worker_version") if k in params]
    expected = target["worker_version"].removeprefix("V")
    require(bool(versions) and all(isinstance(v, str) and
            re.fullmatch(r"[Vv]?" + re.escape(expected), v) for v in versions), "task_version_CAS")
    for key in ("package_hash", "source_hash", "manifest_identity_hash"):
        require(params.get(key) == target[key], "task_" + key + "_CAS")
    require(params.get("package_sha256", target["package_hash"]) == target["package_hash"],
            "task_package_sha256_CAS")
    return {"status": "TASK_IDENTITY_MATCH_ONLY", "task_id": expected_task_id,
            "task_type": "worker_self_update", "target_node": NODE,
            "target_identity": target, "authorization_verified": False,
            "windows_recovery": "NOT_RUN", "formal_acceptance": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=["dry-run", "apply", "verify-task"], default="dry-run")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--from-version", type=int, choices=sorted(PUBLISHERS))
    parser.add_argument("--publisher", type=Path)
    parser.add_argument("--expected-root-sha256")
    parser.add_argument("--expected-transaction-sha256")
    parser.add_argument("--expected-runtime-instance-id")
    parser.add_argument("--handoff", type=Path)
    parser.add_argument("--expected-handoff-sha256")
    parser.add_argument("--task-record", type=Path)
    parser.add_argument("--expected-task-id")
    args = parser.parse_args(argv)
    try:
        if args.action == "verify-task":
            handoff_raw = regular(args.handoff)
            require(sha(handoff_raw) == args.expected_handoff_sha256, "handoff_hash_CAS")
            result = verify_task(json.loads(regular(args.task_record)),
                                 json.loads(handoff_raw), args.expected_task_id)
        else:
            require(all((args.root, args.state_dir, args.from_version,
                         args.expected_root_sha256, args.expected_transaction_sha256,
                         args.expected_runtime_instance_id)), "explicit_recovery_identity_required")
            result = recover(args.root, args.state_dir, args.from_version,
                             args.expected_root_sha256, args.expected_transaction_sha256,
                             args.expected_runtime_instance_id, apply=args.action == "apply",
                             publisher_path=args.publisher)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:
        # Do not include exception text that may contain unrelated input bytes.
        print(json.dumps({"status": "REFUSED_OR_FAILED", "error_type": type(exc).__name__,
                          "package_state": "REINSPECT_BEFORE_RETRY",
                          "task_created": False, "windows_recovery": "NOT_RUN"}))
        return 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
