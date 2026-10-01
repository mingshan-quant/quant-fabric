#!/usr/bin/env python3
"""Main-operated registry-only v7 enable/restore. No enqueue or source rebind."""
import argparse
import base64
import copy
from contextlib import contextmanager
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch

sys.dont_write_bytecode = True
OLD = "carry-cashflow-development-20260909-v6"
NEW = "carry-cashflow-development-20260909-v7"
OLD_SHA = "7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79"
REGISTRY = "09_configs/research_programs_v1.json"
OLD_PATH = "11_packages/research_programs/"+OLD+"/program.json"
NEW_PATH = "11_packages/research_programs/"+NEW+"/program.json"
ORIGINALS = {"root-ascent-20260909-carry-001", "root-ascent-20260909-carry-001-r1",
             "root-ascent-20260909-carry-001-r1-compat1"}
TERMINAL = {"completed","success","failed","partial","rejected","cancelled","expired","superseded","archived","skipped"}
CAP = "freqtrade_native_execution_conformance_v1123_108"
BASELINE_SOURCE = "00d546d8d92c4f6b72fcf1bff214edd53ee3cf3b610b8a86b0ff1c4a972e5b33"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def read(path, expected=None):
    require(path.is_file() and not path.is_symlink() and path.absolute()==path.resolve(),"regular_file_required")
    require(path.stat().st_size <= 4*1024*1024,"bounded_file_required")
    raw = path.read_bytes()
    require(expected is None or sha(raw)==expected,"CAS:"+path.name)
    return raw


def atomic(path, raw, mode):
    temporary = path.with_name(path.name+".v7-activation-"+str(os.getpid()))
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(mode)
    os.replace(temporary,path)
    fd = os.open(str(path.parent),os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def observer_lock(path):
    with path.open("a") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def candidate_registry(raw, new_sha):
    registry = json.loads(raw)
    require(registry.get("schema_version")=="governed_research_program_registry_v1","registry_schema")
    active = [e for e in registry["programs"] if e.get("enabled")]
    require(len(active)==1 and active[0].get("path")==OLD_PATH and active[0].get("sha256")==OLD_SHA,"exact_old_v6_active_required")
    require(not any(e.get("path")==NEW_PATH for e in registry["programs"]),"v7_already_registered")
    result = copy.deepcopy(registry)
    for entry in result["programs"]:
        if entry.get("enabled"):
            entry.update(enabled=False,superseded_by={"path":NEW_PATH,"sha256":new_sha})
    result["programs"].append({"enabled":True,"path":NEW_PATH,"sha256":new_sha})
    return result


def canonical_rows(root):
    """Metadata projection only: no params bodies, evidence, results, or outcome tables."""
    db = root/"14_ledgers/v8_canonical_core.sqlite3"
    connection = sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=3)
    end = time.monotonic()+8
    connection.set_progress_handler(lambda:int(time.monotonic()>end),10000)
    try:
        columns = ("task_id","task_type","status","claim_id","params.research_program_id","params.research_semantic_sha256",
                   "params.strategy_file_sha256","params.parameter_set.mode")
        query = "SELECT commit_seq,"+",".join("json_extract(payload_json,'$."+key+"')" for key in columns)+" FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal LIMIT 20001"
        rows = connection.execute(query,(str(root/"14_ledgers/tasks.jsonl"),)).fetchall()
        require(len(rows)<=20000,"canonical_task_history_bound")
        return [dict(zip(("seq","id","type","status","claim","program","semantic","strategy_sha","mode"),row)) for row in rows]
    finally:
        connection.close()


def recount(rows, semantic, classify):
    latest, claims, history = {}, {}, {}
    for row in rows:
        require(isinstance(row["id"],str) and row["id"],"canonical_task_identity_missing")
        tid = row["id"]
        latest[tid] = row
        history.setdefault(tid,[]).append(row)
        if row.get("claim"):
            claims.setdefault(tid,set()).add(row["claim"])
    economic = {tid for tid,rs in history.items() if any(classify(r.get("type"),{})=="RESEARCH_EXECUTION" for r in rs)}
    lineage = {tid for tid in economic if tid.startswith("root-ascent-") or any(str(r.get("program") or "").startswith("carry-cashflow-development-") for r in history[tid])}
    require(ORIGINALS.issubset(lineage),"original_three_missing_from_canonical_history")
    require(not any(r.get("semantic")==semantic for r in rows),"baseline_semantic_already_admitted_or_observed")
    require(not any(tid in economic and any(r.get("strategy_sha")==BASELINE_SOURCE or
                (tid.startswith("root-ascent-") and (r.get("mode")=="baseline" or "baseline" in tid.lower()))
                for r in history[tid]) for tid in history),"historical_baseline_without_semantic_rejected")
    active = sorted(tid for tid in economic if str(latest[tid].get("status") or "").lower() not in TERMINAL)
    require(not active,"competing_economic_attempt:"+",".join(active[:8]))
    # Multiple claims under one task ID cannot conceal an additional attempt.
    consumed = sum(max(1,len(claims.get(tid,set()))) for tid in lineage)
    require(consumed+1<=6,"lineage_six_attempt_ceiling")
    return {"consumed_attempts":consumed,"original_three_charged":True,"new_allocation":1,"ceiling":6,
        "task_ids":sorted(lineage),"active_economic":active,"task_metadata_sha256":sha(encoded(rows))}


def exact_worker(gate, task):
    p = task["params"]
    require(p.get("require_native_execution_contract_v1") is True and CAP in task.get("required_capabilities",[]),"native_flag_and_capability_required")
    expected = p["require_cashflow_worker_identity"]
    require(expected["version"]=="1.1.23.108" and task["require_worker_version"]=="V1.1.23.108","exact_108_required")
    require(gate.get("dispatch_eligible") is True and gate.get("decision")=="ALLOW" and not gate.get("blockers"),"worker_dispatch_gate_not_allow")
    age = gate.get("canonical_runtime_age_seconds")
    require(type(age) in (int,float) and 0<=age<=180,"worker_p0_stale_or_future")
    identity = gate.get("canonical_identity") or {}
    require(str(identity.get("worker_version","")).lstrip("Vv")==expected["version"] and identity.get("runtime_instance_id"),"worker_version_or_generation")
    for wanted,actual in (("package_hash","package_hash"),("source_hash","runtime_source_hash"),("manifest_identity_hash","manifest_identity_hash")):
        require(identity.get(actual)==expected[wanted],"worker_exact_identity:"+wanted)
    return identity


def worker_check(api, task, root):
    gate = api.dispatch.evaluate_worker_dispatch("local-01", required_capabilities=task["required_capabilities"],
        required_version=task["require_worker_version"], require_idle=True, root=root,
        task_risk_class="RESEARCH_EXECUTION",task_type=task["task_type"])
    return exact_worker(gate,task)


@contextmanager
def prospective_view(controller, registry_path, candidate):
    original = controller.load
    def view(path):
        return copy.deepcopy(candidate) if Path(path)==registry_path else original(path)
    with patch.object(controller,"load",side_effect=view):
        yield


def rollback_behavior(controller, task, root, original):
    require(json.loads(read(root/REGISTRY))==json.loads(original),"rollback_registry_semantics")
    active=[r for r in json.loads(original)["programs"] if r.get("enabled")]
    require(len(active)==1 and active[0].get("path")==OLD_PATH and active[0].get("sha256")==OLD_SHA,
            "rollback_old_v6_not_active")
    # This fails before program_runtime, so no old/protected result is opened.
    try:
        controller.validate_registered_task(task,root)
    except ValueError as exc:
        require(str(exc)=="program_admission_identity","rollback_unexpected_admission_behavior:"+str(exc))
    else:
        raise ValueError("rollback_still_admits_v7")
    return {"old_v6_active":True,"v7_admission_refused":"program_admission_identity"}


def run(root, old_registry_sha, new_sha, api, report_dir, lock_path, enable=False):
    controller = api.controller
    with observer_lock(lock_path):
        getattr(api,"check_modules",lambda:None)()
        original = read(root/REGISTRY,old_registry_sha)
        mode = (root/REGISTRY).stat().st_mode & 0o777
        read(root/OLD_PATH,OLD_SHA)
        program = controller.validate_program(json.loads(read(root/NEW_PATH,new_sha)),api.now())
        require(program["program_id"]==NEW and len(program["trials"])==1 and program["budget"]["max_executions"]==1 and not program.get("transport_retry_policy"),"v7_single_attempt_spec")
        trial = program["trials"][0]
        require(trial["trial_id"]=="baseline" and not trial.get("depends_on") and not trial.get("when"),"root_baseline_required")
        semantic = controller.digest(trial["research_identity"])
        task = controller.build_task(program,{"trial":trial,"research_semantic_sha256":semantic},root)
        candidate = candidate_registry(original,new_sha)
        before = recount(api.rows(root),semantic,api.dispatch.classify_task_risk)
        identity = worker_check(api,task,root)
        # Do not hold admission_guard here: ingest_tasks acquires it itself.
        with prospective_view(controller,root/REGISTRY,candidate):
            annotated = copy.deepcopy(task)
            require(api.annotate(annotated).get("status")=="PASS","pre_emit_not_pass")
            dry = api.ingest([annotated],source="observer_candidate_bridge_v2",protect_hot=True,dry_run=True,
                write_evidence=False,payload_label="v7_activation_preview",
                capacity_budget=api.capacity([annotated]))
        manifest = dry.get("manifest") or {}
        require(not manifest.get("errors") and not manifest.get("skipped") and not manifest.get("canonical_transaction") and
                [x["task_id"] for x in manifest.get("ingested",[])]==[task["task_id"]],"ingestion_dry_run_not_exact_pass")
        restored = rollback_behavior(controller,task,root,original)
        report = {"status":"PREVIEW_PASS_NOT_ENABLED","before_registry_sha256":sha(original),
            "after_registry_sha256":sha(encoded(candidate)),"old_registry_base64":base64.b64encode(original).decode(),
            "registry_mode":mode,"new_program_sha256":new_sha,"old_program_sha256":OLD_SHA,
            "task":task,"canonical_recount":before,"worker_identity":identity,"restore_proof":restored,
            "preemit_and_ingest_dry_run":"PASS","source_bindings_changed":False,"enqueue":False}
        report_dir.mkdir(parents=True,exist_ok=False)
        atomic(report_dir/"receipt.json",encoded(report),0o600)
        if enable:
            # Observer -> programme lock. Recount and CAS after dry-run released its own lock.
            with controller.admission_guard([task],root):
                getattr(api,"check_modules",lambda:None)()
                read(root/REGISTRY,old_registry_sha)
                require(recount(api.rows(root),semantic,api.dispatch.classify_task_risk)==before,"canonical_task_state_changed")
                require(worker_check(api,task,root)==identity,"worker_generation_changed")
                read(root/NEW_PATH,new_sha)
                read(root/OLD_PATH,OLD_SHA)
                try:
                    atomic(root/REGISTRY,encoded(candidate),mode)
                    require(json.loads(read(root/REGISTRY))==candidate,"registry_readback_failed")
                    controller.validate_registered_task(task,root)
                except Exception:
                    atomic(root/REGISTRY,original,mode)
                    report.update(status="ROLLED_BACK",restore_proof=rollback_behavior(controller,task,root,original))
                    atomic(report_dir/"receipt.json",encoded(report),0o600)
                    raise
                report["status"]="ENABLED_NO_ENQUEUE"
                atomic(report_dir/"receipt.json",encoded(report),0o600)
        return {k:v for k,v in report.items() if k not in ("old_registry_base64","task")}


def restore(root, receipt_path, api, lock_path, expected_before_sha=None):
    report = json.loads(read(receipt_path))
    require(expected_before_sha is None or report["before_registry_sha256"]==expected_before_sha,"rollback_operator_preimage_pin")
    task = report["task"]
    with observer_lock(lock_path), api.controller.admission_guard([task],root):
        getattr(api,"check_modules",lambda:None)()
        read(root/REGISTRY,report["after_registry_sha256"])
        rows = api.rows(root)
        require(not any(r["id"]==task["task_id"] or r.get("program")==NEW or
                        r.get("semantic")==task["params"].get("research_semantic_sha256") for r in rows),
                "v7_task_exists_registry_restore_cannot_cancel_it")
        original = base64.b64decode(report["old_registry_base64"],validate=True)
        require(sha(original)==report["before_registry_sha256"],"rollback_preimage_hash")
        require(sha(encoded(candidate_registry(original,report["new_program_sha256"])))==report["after_registry_sha256"],
                "rollback_before_after_relation")
        read(root/OLD_PATH,OLD_SHA)
        read(root/NEW_PATH,report["new_program_sha256"])
        atomic(root/REGISTRY,original,report["registry_mode"])
        proof = rollback_behavior(api.controller,task,root,original)
        atomic(receipt_path.parent/"restore-proof.json",encoded(proof),0o600)
        return proof


def main():
    from datetime import datetime,timezone
    from types import SimpleNamespace
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("/opt/quant-fabric"))
    parser.add_argument("--old-registry-sha256",required=True)
    parser.add_argument("--new-program-sha256",required=True)
    parser.add_argument("--module-pins",type=Path,required=True)
    parser.add_argument("--module-pins-sha256",required=True)
    parser.add_argument("--report-dir",type=Path,required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--enable",action="store_true")
    modes.add_argument("--restore",type=Path)
    args = parser.parse_args()
    require(args.root==Path("/opt/quant-fabric"),"main_exact_hub_root_required")
    require(args.report_dir.absolute().is_relative_to(args.root/"04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"),"report_scope")
    pins = json.loads(read(args.module_pins,args.module_pins_sha256))
    mandatory = {"research_program_controller.py","native_execution_result_custody.py","qf_native_execution_contract.py",
                 "safe_task_ingestion.py","hypothesis_execution_gate.py","worker_dispatch_gate.py","observer_candidate_bridge.py"}
    require(set(pins)==mandatory,"complete_main_reviewed_module_pins_required")
    for name,expected in pins.items():
        read(args.root/"10_scripts"/name,expected)
    os.environ["QF_ROOT"]=str(args.root)
    sys.path.insert(0,str(args.root/"10_scripts"))
    modules = {name:importlib.import_module(name[:-3]) for name in mandatory}
    controller = modules["research_program_controller.py"]
    native = modules["native_execution_result_custody.py"]
    require(callable(getattr(native,"recompute_received",None)),"strict_native_custody_function_missing")
    source = read(args.root/"10_scripts/research_program_controller.py").decode()
    require("require_native_execution_contract_v1" in source and "recompute_received(" in source,"controller_native_hook_missing")
    api = SimpleNamespace(controller=controller,dispatch=modules["worker_dispatch_gate.py"],
        annotate=modules["hypothesis_execution_gate.py"].annotate_task,
        ingest=modules["safe_task_ingestion.py"].ingest_tasks,
        capacity=modules["observer_candidate_bridge.py"].trusted_program_capacity_budget,
        rows=canonical_rows,now=lambda:datetime.now(timezone.utc))
    api.check_modules=lambda:[read(args.root/"10_scripts"/name,expected) for name,expected in pins.items()]
    lock = Path("/run/lock/quant-fabric-research-observer.lock")
    result = restore(args.root,args.restore,api,lock,args.old_registry_sha256) if args.restore else run(args.root,args.old_registry_sha256,
        args.new_program_sha256,api,args.report_dir,lock,args.enable)
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    main()
