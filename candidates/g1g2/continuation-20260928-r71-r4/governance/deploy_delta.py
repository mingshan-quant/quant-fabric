#!/usr/bin/env python3
"""Pinned governance code delta only; main owns the short external fence.

No service control, registration, dispatch, business-state restore or acceptance.
Run --requirements for the bounded main-attested drain receipt and exact pins.
"""
import argparse
import ctypes
import hashlib
import os
from pathlib import Path
import sys
import time
import traceback
import types

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PRIMITIVES_SHA = "a44355da1b4e573d9d09beadff3b195288e1bd2b9692b7c1438215b7ca26cb96"
DEFAULT_PRIMITIVES = HERE.parent / "material-deployment/deploy_material.py"
PRIMITIVE_FUNCTIONS = (
    "require", "sha", "encoded", "decode", "physical", "no_extended_metadata", "read", "matches",
    "fsync_dir", "write_new", "freeze_json", "held_lock", "switch",
)
GOV = "research_development_governance.py"
SUPPLY = "research_development_supply.py"
NEW = "research_development_operational_allocation.py"
BEFORE = {
    GOV: "6a8b3fdaf63cf6a2ff5523ae0593756b4a07739264453b0fe35af34ab43b26e6",
    SUPPLY: "522b9a085185a9254457e2ddd7a63c32eb5734967217e44fc3198fc955bfb5d2",
}
AFTER = {
    GOV: "064539c525ac9a6202b993e09844dac439d86190641ba84a0590e1247370ea7c",
    SUPPLY: "fa8a5124f4a3b1d4e24fc50fd385a378f4d96b0c4d2baa085fe7039b6744b273",
    NEW: "6d18e4acf3298298da9f2e740a7a94bdf4b6f48b5dfb8b9f31d68fe5a0f66ce5",
}
PROTECTED = {
    "research_material_projection.py": "b310feb198db21aa0e190acae63f5590f6c12e7d5a884ef8604beb9d2ba6cdb1",
    "research_development_supply_contract.py": "1f2a2102b4278cf9caf7bde0364af9d9938872e6f8f745e410db0bc996d9e425",
}
SCHEMA = "g1g2_governance_code_delta_v1"
RECEIPT = "g1g2_governance_delta_drain_receipt_v1"
RAW_LIMIT = 4 * 1024 * 1024


def primitives(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("nonphysical_primitives_path")
    with path.open("rb") as stream:
        raw = stream.read(128 * 1024)
    if hashlib.sha256(raw).hexdigest() != PRIMITIVES_SHA:
        raise ValueError("D74_primitives_hash_mismatch")
    module = types.ModuleType("pinned_D74_primitives")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    module.read(path, PRIMITIVES_SHA)
    return module


def present(path):
    return os.path.lexists(path)


def directory_id(D, path):
    info = D.physical(path).stat()
    D.require(path.is_dir(), "not_directory:" + str(path))
    return {"dev": info.st_dev, "ino": info.st_ino}


def rename_exclusive(source, target):
    """Atomic no-overwrite rename; no check/replace fallback for absent files."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        call = libc.renamex_np
        call.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        arguments = (os.fsencode(source), os.fsencode(target), 4)  # RENAME_EXCL
    elif sys.platform.startswith("linux"):
        call = libc.renameat2
        call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        arguments = (-100, os.fsencode(source), -100, os.fsencode(target), 1)
    else:
        raise ValueError("atomic_noreplace_unavailable")
    call.restype = ctypes.c_int
    if call(*arguments):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(target))


def move_new(D, source, target, owned):
    D.physical(target.parent)
    D.no_extended_metadata(source)
    D.matches(source, owned)
    D.require(not present(target), "destination_must_be_absent:" + str(target))
    rename_exclusive(source, target)
    D.fsync_dir(target.parent)
    D.fsync_dir(source.parent)
    D.matches(target, owned)


def locations(D, args):
    args.root = D.physical(Path(args.root))
    scripts = D.physical(args.root / "10_scripts")
    txn = Path(args.transaction_dir)
    D.require(txn.is_absolute() and txn.name not in ("", ".", "..")
              and D.physical(txn.parent) == HERE, "transaction_must_be_beside_deploy_delta")
    D.require(HERE.stat().st_dev == scripts.stat().st_dev, "cross_filesystem_switch_forbidden")
    D.require(HERE != args.root and not any(args.root / name == HERE or args.root / name in HERE.parents
              for name in ("10_scripts", "09_configs", "14_ledgers", "03_evidence", "11_packages")),
              "transaction_in_protected_tree")
    return txn


def qualification_refs(D, args):
    D.require(args.qualification_logs, "actual_qualification_raw_logs_required")
    refs = {"qualification": {"path": args.qualification, "sha256": args.qualification_sha256}}
    for index, (path, digest) in enumerate(args.qualification_logs):
        refs["qualification_log_" + str(index)] = {"path": path, "sha256": digest}
    for ref in refs.values():
        D.require(isinstance(ref["sha256"], str) and len(ref["sha256"]) == 64
                  and all(c in "0123456789abcdef" for c in ref["sha256"]), "full_sha256_required")
        D.read(Path(ref["path"]), ref["sha256"], limit=RAW_LIMIT)
    return refs


class Gate:
    def __init__(self, D, args, lock, check):
        self.D, self.args, self.lock, self.check = D, args, lock, check
        self.refs = qualification_refs(D, args)
        D.require(len(args.maintenance_id) >= 8, "maintenance_id_required")
        self.paths = {n: str(args.root / "10_scripts" / n) for n in AFTER | PROTECTED}
        self.initial = {n: D.read(Path(p))[1]["sha256"] if present(p) else None
                        for n, p in self.paths.items()}
        self("initial")

    def __call__(self, phase):
        D, a = self.D, self.args
        self.check()
        raw = D.read(Path(a.quiescence_proof), a.proof_sha256)[0]
        proof = D.decode(raw)
        binding = dict(schema_version=RECEIPT, root=str(a.root), transaction_dir=a.transaction_dir,
                       operation=a.operation, maintenance_id=a.maintenance_id, lock=self.lock,
                       source_paths=self.paths, source_hashes=self.initial, qualification_refs=self.refs)
        D.require(all(proof.get(k) == v for k, v in binding.items()), "drain_readback_binding")
        observed, until = proof.get("observed_at_ns"), proof.get("valid_until_ns")
        D.require(type(observed) is int and type(until) is int
                  and observed <= time.time_ns() < until <= observed + 120_000_000_000, "stale_drain_proof")
        scope = proof.get("consumer_scope")
        D.require(isinstance(scope, list) and scope and all(isinstance(x, str) and x.strip() for x in scope),
                  "bounded_consumer_scope_required")
        D.require(proof.get("entrypoints_paused") is True and proof.get("cached_consumers_drained") is True
                  and proof.get("pause_release") == "EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE"
                  and proof.get("inflight") == [], "consumers_not_proven_drained")
        pids = proof.get("exited_pids")
        D.require(isinstance(pids, list) and pids and all(type(p) is int and p > 1 for p in pids),
                  "actual_exited_consumer_pids_required")
        for pid in pids:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            raise ValueError("old_consumer_pid_still_present:" + str(pid))
        evidence = proof.get("evidence", {})
        D.require(set(evidence) == set(D.EVIDENCE), "missing_bounded_read_evidence")
        for ref in evidence.values():
            D.require(set(ref) == {"path", "sha256"} and isinstance(ref["sha256"], str)
                      and len(ref["sha256"]) == 64, "invalid_read_evidence_ref")
            D.read(Path(ref["path"]), ref["sha256"], limit=RAW_LIMIT)
        qualification_refs(D, a)
        self.check()
        return {"phase": phase, "receipt_sha256": a.proof_sha256,
                "proof_basis": "MAIN_ATTESTED_BOUNDED_EXTERNAL_FENCE", "consumer_scope": scope}

    def archive(self, txn):
        D, a = self.D, self.args
        self("archive-evidence")
        proof = D.decode(D.read(Path(a.quiescence_proof), a.proof_sha256)[0])
        refs = dict(self.refs, drain_receipt={"path": a.quiescence_proof, "sha256": a.proof_sha256},
                    **proof["evidence"])
        directory = txn / "evidence"
        for ref in refs.values():
            raw = D.read(Path(ref["path"]), ref["sha256"], limit=RAW_LIMIT)[0]
            saved = directory / (ref["sha256"] + ".raw")
            if present(saved):
                D.read(saved, ref["sha256"], limit=RAW_LIMIT)
            else:
                D.write_new(saved, raw)
        record = {"operation": a.operation, "maintenance_id": a.maintenance_id, "refs": refs}
        D.freeze_json(txn / ("readback-" + a.proof_sha256 + ".json"), record)


def prepare(D, args, txn, gate):
    candidate = D.physical(Path(args.candidate_dir))
    sources = {n: D.read(candidate / n, h)[0] for n, h in AFTER.items()}
    for name, raw in sources.items():
        compile(raw, name, "exec")
    scripts = args.root / "10_scripts"
    D.require(not present(scripts / NEW), "new_module_must_be_initially_absent")
    old = {n: D.read(scripts / n, h) for n, h in BEFORE.items()}
    protected = {n: D.read(scripts / n, h)[1] for n, h in PROTECTED.items()}
    for n in BEFORE:
        D.no_extended_metadata(scripts / n)
    proof = gate("prepare")
    txn.mkdir(mode=0o700)
    for name in ("preimage", "stage", "evidence", "quarantine"):
        (txn / name).mkdir(mode=0o700)
    gate.archive(txn)
    plan = dict(schema_version=SCHEMA, root=str(args.root), transaction_dir=str(txn),
                primitives_sha256=PRIMITIVES_SHA, source_hashes=AFTER, protected=protected,
                scripts_identity=directory_id(D, scripts), lock=gate.lock, initial_drain=proof,
                qualification_hashes={k: v["sha256"] for k, v in gate.refs.items()}, files={})
    for name, raw in sources.items():
        before = old[name][1] if name in old else None
        if before is not None:
            D.write_new(txn / "preimage" / name, old[name][0])
        template = before or old[GOV][1]
        meta = dict(template, mtime_ns=max(time.time_ns(), (template["mtime_ns"] // 10**9 + 2) * 10**9))
        plan["files"][name] = {"before": before, "after": D.write_new(txn / "stage" / name, raw, meta)}
    plan["absence_preimage"] = {"path": str(scripts / NEW), "absent": True,
                               "parent_identity": plan["scripts_identity"]}
    classify(D, args.root, txn, plan)
    D.freeze_json(txn / "deploy-intent.json", plan)
    D.fsync_dir(txn)
    D.fsync_dir(txn.parent)
    return plan


def read_plan(D, root, txn, gate):
    plan = D.decode(D.read(txn / "deploy-intent.json")[0])
    D.require(plan["schema_version"] == SCHEMA and plan["root"] == str(root)
              and plan["transaction_dir"] == str(txn) and plan["source_hashes"] == AFTER
              and plan["primitives_sha256"] == PRIMITIVES_SHA
              and set(plan["files"]) == set(AFTER) and set(plan["protected"]) == set(PROTECTED)
              and plan["lock"] == gate.lock, "transaction_binding")
    D.require(plan["qualification_hashes"] == {k: v["sha256"] for k, v in gate.refs.items()},
              "qualification_changed_for_transaction")
    for digest in plan["qualification_hashes"].values():
        D.read(txn / "evidence" / (digest + ".raw"), digest, limit=RAW_LIMIT)
    for n, row in plan["files"].items():
        D.require(row["after"]["sha256"] == AFTER[n], "postimage_pin")
        if n in BEFORE:
            D.require(row["before"]["sha256"] == BEFORE[n], "preimage_pin")
            D.read(txn / "preimage" / n, BEFORE[n])
        else:
            D.require(row["before"] is None and plan["absence_preimage"] == {
                "path": str(root / "10_scripts" / NEW), "absent": True,
                "parent_identity": plan["scripts_identity"]}, "absence_preimage_binding")
    for n, meta in plan["protected"].items():
        D.require(meta["sha256"] == PROTECTED[n], "protected_material_pin")
    return plan


def classify(D, root, txn, plan, recovery=None):
    scripts = root / "10_scripts"
    D.require(directory_id(D, scripts) == plan["scripts_identity"], "scripts_directory_replaced")
    for n, meta in plan["protected"].items():
        D.matches(scripts / n, meta)
    states = {}
    for name, row in plan["files"].items():
        target = scripts / name
        if name == NEW:
            quarantine = txn / "quarantine" / NEW
            if not present(target):
                if recovery and recovery["new_module_installed"]:
                    D.matches(quarantine, row["after"])
                    states[name] = "quarantined"
                else:
                    D.require(not present(quarantine), "unexpected_quarantine")
                    D.matches(txn / "stage" / NEW, row["after"])
                    states[name] = "before"
                continue
            D.require(not present(quarantine), "unexpected_quarantine")
        D.no_extended_metadata(target)
        current = D.read(target)[1]
        if current == row["before"]:
            states[name] = "before"
        elif current == row["after"]:
            states[name] = "after"
        elif recovery and name in recovery["files"] and current == recovery["files"][name]["after"]:
            states[name] = "restored"
        else:
            raise ValueError("foreign_or_changed_state:" + name)
    return states


def prepare_rollback(D, root, txn, plan, gate):
    states = classify(D, root, txn, plan)
    proof = gate("prepare-rollback")
    stage = txn / ("restore-" + D.secrets.token_hex(8))
    stage.mkdir(mode=0o700)
    recovery = dict(schema_version=SCHEMA, deploy_intent_sha256=D.sha(D.read(txn / "deploy-intent.json")[0]),
                    stage_dir=stage.name, initial_drain=proof, new_module_installed=states[NEW] == "after", files={})
    for name in BEFORE:
        if states[name] == "after":
            row = plan["files"][name]
            raw = D.read(txn / "preimage" / name, BEFORE[name])[0]
            recovery["files"][name] = {"before": row["after"],
                                       "after": D.write_new(stage / name, raw, row["before"])}
    classify(D, root, txn, plan)
    D.freeze_json(txn / "rollback-intent.json", recovery)
    D.fsync_dir(txn)
    return recovery


def read_rollback(D, txn, plan):
    recovery = D.decode(D.read(txn / "rollback-intent.json")[0])
    stage = recovery["stage_dir"]
    D.require(recovery["schema_version"] == SCHEMA and recovery["deploy_intent_sha256"]
              == D.sha(D.read(txn / "deploy-intent.json")[0]) and set(recovery["files"]) <= set(BEFORE)
              and type(recovery["new_module_installed"]) is bool
              and isinstance(stage, str) and stage.startswith("restore-") and len(stage) == 24
              and all(c in "0123456789abcdef" for c in stage[8:]), "rollback_binding")
    D.physical(txn / stage)
    for name, row in recovery["files"].items():
        D.require(row["before"] == plan["files"][name]["after"]
                  and row["after"]["sha256"] == BEFORE[name]
                  and all(row["after"][k] == plan["files"][name]["before"][k]
                          for k in ("mode", "uid", "gid", "mtime_ns", "size")), "rollback_image_binding")
    return recovery


def change(D, args, txn, plan, gate):
    root = args.root
    if args.operation == "deploy":
        D.require(not present(txn / "rollback-intent.json"), "rollback_started_use_new_transaction")
        order, recovery = (NEW, GOV, SUPPLY), None
        states = classify(D, root, txn, plan)
        for name in order:
            if states[name] == "before":
                D.matches(txn / "stage" / name, plan["files"][name]["after"])
        for name in order:
            gate("before-install:" + name)
            if classify(D, root, txn, plan)[name] == "after":
                continue
            row = plan["files"][name]
            if name == NEW:
                move_new(D, txn / "stage" / name, root / "10_scripts" / name, row["after"])
            else:
                D.switch(root, txn, name, row["before"], row["after"], txn / "stage" / name)
        expected, status = {"after"}, "CODE_INSTALLED_NOT_QUALIFIED_NOT_REGISTERED"
    else:
        if not present(txn / "rollback-intent.json"):
            prepare_rollback(D, root, txn, plan, gate)
        recovery = read_rollback(D, txn, plan)
        states = classify(D, root, txn, plan, recovery)
        D.require({n for n in BEFORE if states[n] in ("after", "restored")}
                  == set(recovery["files"]), "rollback_owned_file_set")
        for name, row in recovery["files"].items():
            if states[name] != "restored":
                D.matches(txn / recovery["stage_dir"] / name, row["after"])
        for name, row in recovery["files"].items():
            gate("before-restore:" + name)
            if classify(D, root, txn, plan, recovery)[name] == "restored":
                continue
            D.switch(root, txn, name, row["before"], row["after"], txn / recovery["stage_dir"] / name)
        gate("before-quarantine")
        if classify(D, root, txn, plan, recovery)[NEW] == "after":
            move_new(D, root / "10_scripts" / NEW, txn / "quarantine" / NEW, plan["files"][NEW]["after"])
        expected, status = {"before", "restored", "quarantined"}, "CODE_ROLLED_BACK_ONLY"
    proof = gate("finished-fence-retained")
    states = classify(D, root, txn, plan, recovery)
    D.require(set(states.values()) <= expected, "incomplete_transaction")
    # A retry may observe a completed rename whose previous directory fsync failed.
    for directory in (root / "10_scripts", txn / "stage", txn / "quarantine"):
        D.fsync_dir(directory)
    if recovery:
        D.fsync_dir(txn / recovery["stage_dir"])
    result = dict(status=status, transaction_dir=str(txn), states=states, final_drain=proof,
                  source_hashes=AFTER if args.operation == "deploy" else BEFORE | {NEW: None},
                  keep_entrypoint_fence=True, qualification_retained=True, acceptance=False,
                  business_state_rewound=False, registration_performed=False, dispatch_performed=False)
    D.freeze_json(txn / (args.operation + "-complete.json"), {
        "status": status, "intent_sha256": D.sha(D.read(txn / "deploy-intent.json")[0])})
    return result


def run(args, D=None):
    D = D or primitives(args.primitives)
    txn = locations(D, args)
    with D.held_lock(args.root) as (lock, check):
        gate = Gate(D, args, lock, check)
        if present(txn):
            D.physical(txn)
            D.require(present(txn / "deploy-intent.json"), "incomplete_prepare_no_switch_use_new_transaction")
            plan = read_plan(D, args.root, txn, gate)
        else:
            D.require(args.operation == "deploy", "rollback_requires_owned_transaction")
            plan = prepare(D, args, txn, gate)
        # A published intent may precede a failed directory barrier on the prior run.
        D.fsync_dir(txn)
        D.fsync_dir(txn.parent)
        gate.archive(txn)
        attempt = "attempt-" + str(time.time_ns()) + "-" + D.secrets.token_hex(4)
        D.freeze_json(txn / (attempt + ".json"), {"operation": args.operation,
            "receipt_sha256": args.proof_sha256, "intent_sha256": D.sha(D.read(txn / "deploy-intent.json")[0])})
        try:
            result = change(D, args, txn, plan, gate)
        except (Exception, KeyboardInterrupt):
            D.write_new(txn / (attempt + ".log"), traceback.format_exc().encode())
            raise
        D.write_new(txn / (attempt + ".log"), D.encoded(result))
        return result


def requirements():
    return {
        "profile": SCHEMA, "before": BEFORE | {NEW: None}, "after": AFTER,
        "protected_material_files": PROTECTED, "primitives_sha256": PRIMITIVES_SHA,
        "primitives_default": str(DEFAULT_PRIMITIVES), "primitive_functions": PRIMITIVE_FUNCTIONS,
        "primitive_indirect_helpers": ["identity (via read)"],
        "primitive_data_exports": ["EVIDENCE", "secrets.token_hex (stdlib)"],
        "material_orchestration_invoked": False,
        "transaction_directory": "absolute direct child of the physical directory containing deploy_delta.py; not inside another child; same filesystem as canonical 10_scripts; initially absent",
        "original_lock": "14_ledgers/.research_development_supply.lock (existing inode, read-only EX|NB)",
        "qualification": "Supply the FULL actual material qualification SHA and at least one raw log via CLI; prefix 2a7554c8 is insufficient.",
        "receipt": {
            "schema_version": RECEIPT, "root": "absolute canonical root", "transaction_dir": "absolute new or owned txn beside this script",
            "operation": "deploy or rollback", "maintenance_id": "main's current short window ID, >=8 characters",
            "observed_at_ns": "Unix integer nanoseconds", "valid_until_ns": "<=observed+120s; re-read on retry",
            "lock": {"path": "absolute existing supply lock", "dev": "live integer", "ino": "live integer"},
            "source_paths": "exact five absolute paths keyed by AFTER | PROTECTED filenames",
            "source_hashes": "those five current invocation hashes, null ONLY for an absent allocation module",
            "qualification_refs": {"qualification": {"path": "CLI --qualification", "sha256": "full SHA"},
                                   "qualification_log_0": {"path": "first --qualification-log", "sha256": "full SHA"}},
            "consumer_scope": ["existing source-traced observer/API/governance consumers only"],
            "entrypoints_paused": True, "cached_consumers_drained": True,
            "pause_release": "EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE", "inflight": [],
            "exited_pids": ["nonempty list of actual exited cached-consumer PIDs; signal 0 checks absence"],
            "evidence": {key: {"path": "absolute actual raw readback", "sha256": "full SHA"}
                         for key in ("consumer_source_trace", "paused_consumer_readback", "inflight_readback")},
        },
        "scope": "Only three code paths plus this delivery's txn; no business-state paths written, no new scheduler/lock/controller.",
        "atomicity": "per-file rename+fsync, NEW/quarantine use no-replace syscall; external main fence provides set-level isolation",
        "recovery": "fresh bounded proof, same txn; do not force foreign inode/content/metadata. Rollback only owned code, retain evidence and fence.",
        "qualification_boundary": "Supplied material evidence retained, not independently accepted; governance native qualification and real Hermes registration are later main steps.",
    }


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", nargs="?", choices=("deploy", "rollback"))
    p.add_argument("--requirements", action="store_true")
    p.add_argument("--primitives", default=str(DEFAULT_PRIMITIVES))
    p.add_argument("--candidate-dir", default=str(HERE / "candidate/10_scripts"))
    p.add_argument("--transaction-dir", help="absolute direct child of this script's physical parent directory; initially absent, same filesystem as 10_scripts")
    for flag in ("root", "maintenance-id", "quiescence-proof", "proof-sha256",
                 "qualification", "qualification-sha256"):
        p.add_argument("--" + flag)
    p.add_argument("--qualification-log", dest="qualification_logs", nargs=2, action="append", metavar=("PATH", "SHA256"))
    args = p.parse_args()
    import json
    if args.requirements:
        print(json.dumps(requirements(), indent=2, sort_keys=True))
        return 0
    for name in ("operation", "root", "transaction_dir", "maintenance_id", "quiescence_proof", "proof_sha256",
                 "qualification", "qualification_sha256", "qualification_logs"):
        if not getattr(args, name):
            p.error(name.replace("_", "-") + " is required; see --requirements")
    try:
        result = run(args)
    except (Exception, KeyboardInterrupt) as exc:
        print(json.dumps({"status": "BLOCKED_OR_RECOVERY_REQUIRED", "error": str(exc),
                          "keep_entrypoint_fence": True, "auto_restore_performed": False,
                          "acceptance": False}, sort_keys=True))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
