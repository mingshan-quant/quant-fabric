#!/usr/bin/env python3
"""Builder-only, three-file installation; never an allocation or acceptance.

Usage (main operates the Hub; this Builder does not):
  python3 -B deploy_material.py --requirements
  python3 -B deploy_material.py --root /opt/quant-fabric --bundle-root B \
    --transaction-dir THIS_DIRECTORY/txn-UNIQUE --maintenance-id SITE_ID \
    --quiescence-proof /absolute/main-drain-readback.json --proof-sha256 SHA

Main supplies fresh read evidence from the ACTUAL observer/API consumers, not a
new checker or system-wide inventory. --requirements gives the receipt schema.
Main owns their short maintenance pause, keeps it across script failures, and
explicitly releases it after probe/reconciliation. Receipt assertions are main's
attestation, NOT independently verified service/queue facts. This tool rechecks
the receipt hash/age, exact source paths, lock inode and listed exited PIDs. The original
supply flock alone does NOT protect validate_request or cached Python imports.

All five preimages are durable before any switch. Each of the three source
paths is replaced atomically with fsync; POSIX has no three-path atomic rename.
Set-level invisibility depends on the externally proven persistent drain/fence.
No symlink release scheme, service control, new lock, registry or ledger writes.
Failures never blindly auto-restore. Rerun this exact transaction to finish, or
use rollback_material.py under a NEW live drain proof. Foreign state is preserved.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import time

sys.dont_write_bytecode = True
NAMES = (
    "research_material_projection.py",
    "research_development_supply_contract.py",
    "research_development_supply.py",
)
BASE = dict(zip(NAMES, (
    "facfeaa9d246df19a2d7f7f64b37d270491e57a92451a85f007de78beba58032",
    "03b23544262c24562c22a1c4a89aed7c967b48f597f31bfa2ff93e68aa5e9949",
    "df1b1f6c2377e20f5d0859328427db5f79dc819333fa54d1c3da4287fc5e4363",
)))
SOURCE = dict(zip(NAMES, (
    "b310feb198db21aa0e190acae63f5590f6c12e7d5a884ef8604beb9d2ba6cdb1",
    "1f2a2102b4278cf9caf7bde0364af9d9938872e6f8f745e410db0bc996d9e425",
    "522b9a085185a9254457e2ddd7a63c32eb5734967217e44fc3198fc955bfb5d2",
)))
DEPS = {
    "research_development_materializer.py": "eff83ac85f8b48022edd8627e982febedbf83958a47d6bafd9fadcd37c6f82d7",
    "deterministic_hypothesis_dsl.py": "197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495",
}
LOCK = "14_ledgers/.research_development_supply.lock"
GOVERNANCE_SHA = "3c17eb98e2ab8bdab32221a29096816092b7f9a0fa70ebc89dbbe29df68f7132"
REVIEW_SHA = "339d95bccaf6614a00ec9a91a997451f498eb384226bde0b370a9c568c2e72f3"
SCHEMA = "g1g2_material_switch_v1"
EVIDENCE = ("consumer_source_trace", "paused_consumer_readback", "inflight_readback")
LIMIT = 4 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate_json_key")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError("nonfinite_json:" + value)
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def physical(path):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, "nonphysical_path:" + str(path))
    return path


def identity(info, raw):
    # ctime changes on rename; inode, content, mode, owner and mtime remain bound.
    return dict(dev=info.st_dev, ino=info.st_ino, size=info.st_size,
                mode=stat.S_IMODE(info.st_mode), uid=info.st_uid, gid=info.st_gid,
                mtime_ns=info.st_mtime_ns, sha256=sha(raw))


def no_extended_metadata(path):
    if hasattr(os, "listxattr"):
        names = os.listxattr(path)
    elif sys.platform == "darwin":
        result = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, timeout=5, check=True)
        names = result.stdout.splitlines()
    else:
        raise ValueError("extended_metadata_probe_unavailable")
    require(not names, "extended_metadata_requires_separate_review:" + str(path))


def read(path, expected=None, limit=LIMIT):
    path = physical(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                and before.st_size <= limit, "not_bounded_regular_single_link:" + str(path))
        with os.fdopen(os.dup(fd), "rb") as stream:
            raw = stream.read(limit + 1)
        after = os.fstat(fd)
        def stable(info):
            return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                    info.st_uid, info.st_gid, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        require(stable(before) == stable(after) and len(raw) == before.st_size
                and stable(path.stat()) == stable(after), "read_race:" + str(path))
        require(expected is None or sha(raw) == expected, "hash_mismatch:" + str(path))
        return raw, identity(after, raw)
    finally:
        os.close(fd)


def matches(path, expected):
    require(read(path)[1] == expected, "foreign_or_changed_state:" + str(path))


def fsync_dir(path):
    fd = os.open(physical(path), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path, raw, metadata=None):
    physical(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(os.dup(fd), "wb") as stream:
            stream.write(raw)
            stream.flush()
        if metadata:
            current = os.fstat(fd)
            if (current.st_uid, current.st_gid) != (metadata["uid"], metadata["gid"]):
                os.fchown(fd, metadata["uid"], metadata["gid"])
            os.fchmod(fd, metadata["mode"])
            os.utime(fd, ns=(metadata["mtime_ns"], metadata["mtime_ns"]))
        os.fsync(fd)
    finally:
        os.close(fd)
    fsync_dir(path.parent)
    return read(path)[1]


def freeze_json(path, value):
    raw = encoded(value)
    if os.path.lexists(path):
        read(path, sha(raw))
        fsync_dir(path.parent)
        return
    tmp = path.with_name("." + path.name + "." + secrets.token_hex(8))
    meta = write_new(tmp, raw)
    matches(tmp, meta)
    # No-overwrite is protected by the original lock and external writer fence,
    # as in switch(); this is NOT a kernel no-replace CAS. Include dangling links.
    require(not os.path.lexists(path), "frozen_path_appeared:" + str(path))
    # One name survives a process exit; failed/unpublished temporaries are kept.
    os.rename(tmp, path)
    fsync_dir(path.parent)


def requirements():
    return {
        "role": "BUILDER_NOT_ACCEPTOR", "live_consumer_facts": "MISSING_IN_THIS_DELIVERY",
        "runtime_paths": {n: "/opt/quant-fabric/10_scripts/" + n for n in BASE | DEPS},
        "expected_preimage": BASE | DEPS, "candidate": SOURCE,
        "original_lock": LOCK, "lock_operation": "open existing O_RDONLY, flock EX|NB; never create/truncate/unlink",
        "lock_source": "research_development_supply.observer_candidate; validate_request is outside this lock",
        "quiescence_receipt": {
            "schema_version": "g1g2_material_drain_receipt_v1", "root": "/opt/quant-fabric",
            "maintenance_id": "main's unique short maintenance window ID, at least 8 characters",
            "observed_at_ns": "integer Unix nanoseconds, at most 120 seconds old",
            "valid_until_ns": "integer Unix nanoseconds, <= observed_at_ns + 120 seconds",
            "lock": {"path": "/opt/quant-fabric/" + LOCK, "dev": "live st_dev", "ino": "live st_ino"},
            "source_paths": "exact absolute paths of all five source files (keys are filenames)",
            "source_hashes": "exact hashes of all five files at start of THIS invocation (mixed owned state for recovery)",
            "consumer_scope": ["actual observer/API entrypoints from the bounded source trace"],
            "entrypoints_paused": True, "cached_consumers_drained": True,
            "pause_release": "EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE", "inflight": [],
            "exited_pids": ["integer PIDs of exited old-module consumers; targeted absence checked with signal 0"],
            "evidence": {key: {"path": "absolute immutable read-evidence file", "sha256": "64 lowercase hex"}
                         for key in EVIDENCE},
        },
        "necessary_site_reads": [
            "Trace ONLY consumers of these three modules, starting with the existing observer/API call sites; bind actual import paths and pause owners.",
            "Read back the existing short pause and exit of those cached consumers (including their relevant children). Hold their normal restart/dispatch triggers until main explicitly releases; no new permanent service or lock.",
            "Read that consumer chain's pending/admitted/claimed/running work, response custody and unfinished publication intents; an old Worker-idle or ALLOW record alone is insufficient.",
            "Bind the current original lock inode and all five source hashes. Refresh the <=120-second receipt for retries/rollback; never backdate or merely extend an old readback.",
        ],
        "proof_boundary": "Main-attested source-traced maintenance. Not independent queue/service verification, not a whole-system scan, not an Acceptor receipt.",
        "recovery": "Same intent only; all paths must match an owned pre/post inode and hash. On any conflict, write nothing further and retain fence.",
        "atomicity": "Per-file os.replace + fsync, NOT a three-path OS transaction; fence/drain supplies set-level isolation.",
        "after_install": ["Read-only installed-source behavior probe", "Main-controlled fresh consumer restart/cache validation",
                          "Governance W1-W3 registration and independent readback", "Authorized live research evidence", "Independent Acceptor decision"],
        "governance": {"decision_sha256": GOVERNANCE_SHA, "registration_performed": False,
                       "funding_or_sidecar_features_unlocked": False, "scope": "declared closed-bar mark only"},
    }


@contextmanager
def held_lock(root):
    path = physical(root / LOCK)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "lock_not_regular")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock = {"path": str(path), "dev": info.st_dev, "ino": info.st_ino}
        def check():
            current = physical(path).stat()
            require((current.st_dev, current.st_ino) == (info.st_dev, info.st_ino)
                    and current.st_nlink == 1, "original_lock_replaced")
        check()
        yield lock, check
    finally:
        os.close(fd)


class SiteGate:
    def __init__(self, args, lock, check_lock):
        self.args, self.lock, self.check_lock = args, lock, check_lock
        require(len(args.maintenance_id) >= 8, "maintenance_id_required")
        require(getattr(args, "quiescence_proof", None) and getattr(args, "proof_sha256", None),
                "missing_main_drain_readback")
        self.path = physical(Path(args.quiescence_proof))
        self.paths = {n: str(args.root / "10_scripts" / n) for n in BASE | DEPS}
        self.initial_hashes = {n: read(Path(p))[1]["sha256"] for n, p in self.paths.items()}
        self("locked-initial-readback")

    def __call__(self, phase):
        self.check_lock()
        reply = decode(read(self.path, self.args.proof_sha256)[0])
        binding = dict(schema_version="g1g2_material_drain_receipt_v1", root=str(self.args.root),
                       maintenance_id=self.args.maintenance_id, lock=self.lock,
                       source_paths=self.paths, source_hashes=self.initial_hashes)
        require(all(reply.get(k) == v for k, v in binding.items()), "drain_readback_binding")
        observed, until, now = reply.get("observed_at_ns"), reply.get("valid_until_ns"), time.time_ns()
        require(type(observed) is int and type(until) is int
                and observed <= now < until <= observed + 120_000_000_000, "stale_drain_proof")
        scope = reply.get("consumer_scope")
        require(isinstance(scope, list) and scope and all(isinstance(x, str) and x.strip() for x in scope),
                "missing_bounded_consumer_source_trace")
        require(reply.get("entrypoints_paused") is True and reply.get("cached_consumers_drained") is True
                and reply.get("pause_release") == "EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE"
                and reply.get("inflight") == [], "consumers_not_proven_drained")
        pids = reply.get("exited_pids")
        require(isinstance(pids, list) and all(type(pid) is int and pid > 1 for pid in pids), "exited_pids_required")
        for pid in pids:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            raise ValueError("old_consumer_pid_still_present:" + str(pid))
        evidence = reply.get("evidence", {})
        require(set(evidence) == set(EVIDENCE), "missing_site_read_evidence")
        for ref in evidence.values():
            require(set(ref) == {"path", "sha256"} and len(ref["sha256"]) == 64, "invalid_read_evidence_ref")
            read(Path(ref["path"]), ref["sha256"])
        self.check_lock()
        return {"phase": phase, "receipt_sha256": self.args.proof_sha256,
                "consumer_scope": scope, "proof_basis": "MAIN_ATTESTED_SHORT_PAUSE_WITH_BOUND_READ_EVIDENCE"}


def locations(args):
    args.root = physical(Path(args.root))
    physical(args.root / "10_scripts")
    txn = Path(args.transaction_dir)
    require(txn.is_absolute() and txn.name not in ("", ".", ".."), "transaction_path")
    parent = physical(txn.parent)
    require(parent == Path(__file__).resolve().parent, "transaction_must_be_in_delivery_directory")
    require(parent.stat().st_dev == (args.root / "10_scripts").stat().st_dev, "cross_filesystem_switch_forbidden")
    require(parent != args.root and not any((args.root / name) == parent or (args.root / name) in parent.parents
            for name in ("10_scripts", "09_configs", "14_ledgers", "03_evidence", "11_packages")), "transaction_in_protected_tree")
    return txn


def read_plan(txn, root):
    plan = decode(read(txn / "deploy-intent.json")[0])
    require(plan["schema_version"] == SCHEMA and plan["root"] == str(root)
            and plan["transaction_dir"] == str(txn) and set(plan["files"]) == set(BASE | DEPS)
            and plan["source_hashes"] == SOURCE, "transaction_binding")
    for name, row in plan["files"].items():
        require(row["before"]["sha256"] == (BASE | DEPS)[name], "preimage_pin")
        read(txn / "preimage" / name, (BASE | DEPS)[name])
        if name in SOURCE:
            require(row["after"]["sha256"] == SOURCE[name], "postimage_pin")
    return plan


def classify(root, plan, rollback=None):
    result = {}
    for name, row in plan["files"].items():
        if name in SOURCE:
            no_extended_metadata(root / "10_scripts" / name)
        current = read(root / "10_scripts" / name)[1]
        if current == row["before"]:
            result[name] = "before"
        elif name in SOURCE and current == row["after"]:
            result[name] = "after"
        elif rollback and name in rollback["files"] and current == rollback["files"][name]["after"]:
            result[name] = "restored"
        else:
            raise ValueError("foreign_or_changed_state:" + name)
    return result


def switch(root, txn, name, before, after, stage):
    target = root / "10_scripts" / name
    no_extended_metadata(target)
    no_extended_metadata(stage)
    matches(stage, after)
    matches(target, before)
    # Compare/rename is protected by the proven external fence and original lock.
    # It is NOT a kernel CAS against an uncooperative concurrent writer.
    os.replace(stage, target)
    fsync_dir(target.parent)
    fsync_dir(stage.parent)
    matches(target, after)


def prepare(args, txn, gate):
    bundle = physical(Path(args.bundle_root))
    review = Path(getattr(args, "review_report", None) or bundle / "upgrade/research-review-successor-02.md")
    governance = Path(getattr(args, "governance_decision", None) or
                      bundle / "continuation-20260927-r71/hub-readback/governance/decision.json")
    candidate = physical(Path(getattr(args, "candidate_dir", None) or bundle / "research/candidate"))
    read(review, REVIEW_SHA)
    read(governance, GOVERNANCE_SHA)
    sources = {n: read(candidate / n, h)[0] for n, h in SOURCE.items()}
    for name, raw in sources.items():
        compile(raw, name, "exec")
    old = {n: read(args.root / "10_scripts" / n, h) for n, h in (BASE | DEPS).items()}
    for name in NAMES:
        path = args.root / "10_scripts" / name
        no_extended_metadata(path)
    proof = gate("prepare")
    txn.mkdir(mode=0o700)
    (txn / "preimage").mkdir(mode=0o700)
    (txn / "stage").mkdir(mode=0o700)
    plan = dict(schema_version=SCHEMA, root=str(args.root), transaction_dir=str(txn),
                source_hashes=SOURCE, governance_sha256=GOVERNANCE_SHA, review_sha256=REVIEW_SHA,
                maintenance_id=args.maintenance_id, drain_receipt_sha256=getattr(args, "proof_sha256", None),
                initial_drain=proof, files={})
    for name, (raw, meta) in old.items():
        write_new(txn / "preimage" / name, raw)
        plan["files"][name] = {"before": meta}
        if name in SOURCE:
            post_meta = dict(meta, mtime_ns=max(time.time_ns(), (meta["mtime_ns"] // 10**9 + 2) * 10**9))
            plan["files"][name]["after"] = write_new(txn / "stage" / name, sources[name], post_meta)
    for name, (_, meta) in old.items():
        matches(args.root / "10_scripts" / name, meta)
    freeze_json(txn / "deploy-intent.json", plan)
    fsync_dir(txn)
    fsync_dir(txn.parent)
    return plan


def deploy(args, gate_factory=SiteGate):
    txn = locations(args)
    with held_lock(args.root) as (lock, check):
        gate = gate_factory(args, lock, check)
        if txn.exists():
            physical(txn)
            require(not (txn / "rollback-intent.json").exists(), "rollback_started_use_new_deployment_transaction")
            require((txn / "deploy-intent.json").is_file(), "incomplete_prepare_no_switch_permitted_use_new_transaction")
            plan = read_plan(txn, args.root)
        else:
            plan = prepare(args, txn, gate)
        classify(args.root, plan)
        # Recovery may have stopped after publishing the intent but before fsync.
        fsync_dir(txn)
        fsync_dir(txn.parent)
        gate("before-switch")
        for name in NAMES:
            states = classify(args.root, plan)
            if states[name] == "after":
                continue
            gate("before-switch:" + name)
            classify(args.root, plan)
            row = plan["files"][name]
            switch(args.root, txn, name, row["before"], row["after"], txn / "stage" / name)
        states = classify(args.root, plan)
        require(all(states[n] == "after" for n in NAMES), "incomplete_deployment")
        proof = gate("installed-fence-retained")
        classify(args.root, plan)
        # Already-owned postimages can still have unfinished rename barriers.
        fsync_dir(args.root / "10_scripts")
        fsync_dir(txn / "stage")
        freeze_json(txn / "installed.json", {"intent_sha256": sha(read(txn / "deploy-intent.json")[0]),
                    "status": "INSTALLED_NOT_ACCEPTED", "governance_registration": False, "live_research_proven": False})
        return {"status": "INSTALLED_NOT_ACCEPTED", "transaction_dir": str(txn),
                "source_hashes": SOURCE, "final_drain": proof, "keep_entrypoint_fence": True,
                "next": requirements()["after_install"]}


def parser(rollback=False):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--requirements", action="store_true")
    p.add_argument("--root")
    p.add_argument("--transaction-dir")
    p.add_argument("--maintenance-id")
    p.add_argument("--quiescence-proof")
    p.add_argument("--proof-sha256")
    if not rollback:
        p.add_argument("--bundle-root")
        p.add_argument("--candidate-dir", help="existing uploaded three-file directory; hashes remain fixed")
        p.add_argument("--review-report", help="same pinned successor-02 report at its transported path")
        p.add_argument("--governance-decision", help="same pinned r71 decision at its actual path")
    return p


def cli(operation=deploy, rollback=False):
    p = parser(rollback)
    args = p.parse_args()
    if args.requirements:
        print(encoded(requirements()).decode(), end="")
        return
    fields = ["root", "transaction_dir", "maintenance_id", "quiescence_proof", "proof_sha256"]
    if not rollback:
        fields.append("bundle_root")
    for name in fields:
        if not getattr(args, name):
            p.error("--" + name.replace("_", "-") + " is required; see --requirements")
    try:
        result = operation(args)
    except (Exception, KeyboardInterrupt) as exc:
        print(encoded({"status": "BLOCKED_OR_RECOVERY_REQUIRED", "error": str(exc),
                       "keep_entrypoint_fence": True, "auto_restore_performed": False,
                       "acceptance": False}).decode(), end="")
        raise SystemExit(2)
    print(encoded(result).decode(), end="")


if __name__ == "__main__":
    cli()
