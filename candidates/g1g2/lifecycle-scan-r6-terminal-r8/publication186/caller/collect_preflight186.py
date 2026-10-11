"""Pinned original bounded canonical reader, projected only for one reviewed R3 task."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import types

BASE = Path(__file__).resolve().parent
READER_SHA = "aad40044be7eb0796961e63805f37707d8bc7822f456533194f40a49c4472691"
sha = lambda raw: hashlib.sha256(raw).hexdigest()
DIAGNOSTIC_CONTRACT_SHA = "d8021b4140030561ef4cc5dcddb4816830552432d86441a0312b9dae5db03078"
# Explicit in both pinned native producer and Worker insertion, not caller supplied.
CHILD_UNCLASSIFIED = "D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION"
PARENT_DIAGNOSTIC_BYTES = 8192
CHILD_DIAGNOSTIC_BYTES = 4096

class DiagnosticRefusal(ValueError):
    pass

def wire_need(ok, code):
    if not ok:
        raise DiagnosticRefusal(code)

def fixed_diagnostic_contract():
    raw = read_small(BASE / "source/DIAGNOSTIC_CONTRACT_FINAL.json", 32*1024)
    if sha(raw) != DIAGNOSTIC_CONTRACT_SHA:
        raise ValueError("fixed_v7_diagnostic_contract_identity")
    return json.loads(raw)

def fixed_enum(value, choices, code):
    wire_need(type(value) is str and value in choices, code)

def diagnostic_size(value, maximum, code):
    try:
        raw = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (TypeError, ValueError, OverflowError):
        raise DiagnosticRefusal(code) from None
    wire_need(len(raw) <= maximum, code)

def validate_v4_failure(value, details, contract):
    wire_need(type(value) is dict and set(value) == set(contract["parent_fields"]), "PARENT_FIELDS")
    diagnostic_size(value, PARENT_DIAGNOSTIC_BYTES, "PARENT_SIZE")
    wire_need(value["schema"] == contract["parent_schema"], "PARENT_SCHEMA")
    fixed_enum(value["stage"], contract["parent"]["DIAGNOSTIC_STAGES"]+contract["fallback_stage"], "PARENT_STAGE")
    fixed_enum(value["predicate"], contract["parent"]["LOCAL_PREDICATES"]+
        contract["bootstrap"]["FAILURE_CODES"]+contract["fallback_predicate"], "PARENT_PREDICATE")
    fixed_enum(value["exception_class"], contract["worker_fallback_exception_classes"], "PARENT_EXCEPTION")
    wire_need(type(value["first_failure_preserved"]) is bool, "PARENT_FIRST_FAILURE_TYPE")
    for key in ("raw_error_exported", "admission_issued", "engine_started"):
        wire_need(value[key] is False, "PARENT_FALSE_FLAGS")
    wire_need(type(details.get("exception_class")) is str and
        details["exception_class"] == value["exception_class"], "DETAILS_EXCEPTION_BINDING")
    for key in ("error_text_exported", "admission_issued", "engine_started", "automatic_retry"):
        wire_need(details.get(key) is False, "DETAILS_FALSE_FLAGS")
    process = value["native_child"]
    if process is None:
        return
    wire_need(value["first_failure_preserved"] is True, "PROCESS_FIRST_FAILURE_BINDING")
    wire_need(type(process) is dict and set(process) == set(contract["process_fields"]), "PROCESS_FIELDS")
    wire_need(process["schema"] == contract["process_schema"], "PROCESS_SCHEMA")
    fixed_enum(process["operation"], contract["native"]["OPERATIONS"]+["UNAVAILABLE"], "PROCESS_OPERATION")
    ordinal = process["root_ordinal"]
    wire_need(ordinal is None or type(ordinal) is int and 0 <= ordinal <= 10, "PROCESS_ROOT_ORDINAL")
    wire_need(ordinal is None or process["operation"] == "directory", "PROCESS_ROOT_OPERATION")
    native_sha = next(row["sha256"] for row in contract["producer_source_pins"]
        if row["install_path"] == "qf_d_project_native_pages_diagnostic_v7.py")
    wire_need(type(process["source_sha256"]) is str and process["source_sha256"] == native_sha,
        "PROCESS_FIXED_SOURCE")
    rc = process["returncode"]
    wire_need(rc is None or type(rc) is int and -2**31 <= rc < 2**32, "PROCESS_RETURNCODE")
    for key in ("timeout", "tree_exit_confirmed"):
        wire_need(process[key] is None or type(process[key]) is bool, "PROCESS_BOOLEAN_OR_NULL")
    fixed_enum(process["process_outcome"], contract["process_outcome"], "PROCESS_OUTCOME")
    fixed_enum(process["source_recheck"], contract["source_recheck"], "PROCESS_SOURCE_RECHECK")
    wire_need(process["raw_error_exported"] is False, "PROCESS_RAW_FLAG")
    child = process["child"]
    if child is None:
        return
    wire_need(type(child) is dict and set(child) == set(contract["child_fields"]), "CHILD_FIELDS")
    diagnostic_size(child, CHILD_DIAGNOSTIC_BYTES, "CHILD_SIZE")
    wire_need(child["schema"] == contract["child_schema"], "CHILD_SCHEMA")
    wire_need(rc == 1 and process["timeout"] is False and process["tree_exit_confirmed"] is True
        and process["source_recheck"] == "MATCH" and process["process_outcome"] == "TERMINAL_UNPROVEN",
        "CHILD_TERMINAL_BINDING")
    fixed_enum(child["stage"], contract["native"]["CHILD_STAGES"], "CHILD_STAGE")
    wire_need(child["operation"] == process["operation"] and child["source_sha256"] == native_sha,
        "CHILD_OPERATION_SOURCE_BINDING")
    fixed_enum(child["predicate"], contract["native"]["NATIVE_FAILURE_CODES"]+[CHILD_UNCLASSIFIED], "CHILD_PREDICATE")
    fixed_enum(child["exception_class"], contract["child_exception_classes"], "CHILD_EXCEPTION")
    wire_need(child["raw_error_exported"] is False, "CHILD_RAW_FLAG")

def project_v4_failure(details, target):
    contract = fixed_diagnostic_contract()
    key = "D_preflight_failure"
    if key not in details:
        return
    value = details[key]
    note = {"origin": "COLLECTOR_NOT_NATIVE", "contract_sha256": DIAGNOSTIC_CONTRACT_SHA,
        "native_execution_proven": False, "identity": diagnostic(value)}
    if value is None:
        target[key] = None
        note.update(state="EXPLICIT_NULL_NOT_AN_ENVELOPE", wire_validated=False)
    elif type(value) is dict and not value:
        target[key] = {}
        note.update(state="EXPLICIT_EMPTY_INVALID_ENVELOPE", wire_validated=False, failure_code="PARENT_FIELDS")
    else:
        try:
            validate_v4_failure(value, details, contract)
        except DiagnosticRefusal as error:
            note.update(state="INVALID_ENVELOPE_WITHHELD", wire_validated=False, failure_code=str(error))
        else:
            target[key] = json.loads(json.dumps(value, allow_nan=False))
            target["exception_class"] = value["exception_class"]
            note.update(state="FIXED_V7_ENVELOPE_MATCHED", wire_validated=True)
    target.setdefault("collector_projection", {})[key] = note

class ResultArchive:
    """Exact task-result bytes only; private files, never raw stdout or claim ledgers."""
    def __init__(self, base, task):
        self.base, self.task = base, task
        self.references = []
        self.total = 0

    def __call__(self, raw, ledger, seq, ordinal, root):
        if ledger != str(root / "14_ledgers/results.jsonl"):
            return
        value = json.loads(raw)
        data = raw.encode("utf-8")
        if value.get("task_id") != self.task or type(seq) is not int or type(ordinal) is not int or min(seq, ordinal) < 0:
            raise ValueError("exact_result_archive_identity")
        if len(self.references) >= 4 or len(data) > 2*1024*1024 or self.total+len(data) > 8*1024*1024:
            raise ValueError("raw_result_archive_bound_no_truncation")
        directory = self.base / "preflight/result-raw"
        if self.base.resolve() != self.base or (self.base / "preflight").resolve() != self.base / "preflight":
            raise ValueError("raw_archive_parent_alias")
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or directory.resolve() != directory or stat.S_IMODE(directory.stat().st_mode) != 0o700:
            raise ValueError("private_raw_archive_directory_required")
        path = directory / (str(seq)+"-"+str(ordinal)+"-"+sha(data)+".json")
        try:
            fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            if stat.S_IMODE(path.lstat().st_mode) != 0o600 or read_small(path, 2*1024*1024) != data:
                raise ValueError("raw_archive_existing_object_mismatch")
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
        fd = os.open(directory, os.O_RDONLY|os.O_NOFOLLOW)
        try: os.fsync(fd)
        finally: os.close(fd)
        self.total += len(data)
        self.references.append({"commit_seq": seq, "ordinal": ordinal, "path": str(path),
            "bytes": len(data), "sha256": sha(data), "encoding": "original_payload_json_UTF8",
            "raw_exported_to_stdout": False, "acceptance_inferred": False})

def read_small(path, limit):
    before=path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size>limit:
        raise ValueError("plain_bounded_reader_material")
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),"rb") as f:
        raw=f.read(limit+1);after=os.fstat(f.fileno())
    sig=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    if len(raw)!=before.st_size or sig(before)!=sig(after) or sig(before)!=sig(path.lstat()):
        raise ValueError("reader_material_changed")
    return raw

def load(path, name, raw):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module

def scalar(value, keys):
    result = {}
    if not isinstance(value, dict):
        return result
    for key in keys:
        if key not in value:
            continue
        item = value[key]
        if item is None or type(item) in (bool, int, float):
            result[key] = item
        elif type(item) is str and len(item) <= 512:
            result[key] = item
    return result

def diagnostic(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    return {"json_utf8_bytes": len(raw), "json_sha256": sha(raw), "raw_exported": False}

def present_object(source, key, allowed, target):
    if key not in source:
        return
    value = source[key]
    if value is None:
        target[key] = None
        return
    if isinstance(value, dict):
        target[key] = scalar(value, allowed)
        if len(target[key]) == len(value):
            return
        state = {"input_kind": "object", "input_members": len(value),
                 "projected_members": len(target[key]), "complete": False}
    else:
        state = {"input_kind": "non_object", "projected": False, "complete": False}
    # Collector metadata, not native values; filtered/non-object input is not empty evidence.
    target.setdefault("collector_projection", {})[key] = {**state, "identity": diagnostic(value)}


def present_alias_stock(sample, target):
    key = "readonly_alias_stock_inventory"
    if key not in sample:
        return
    value = sample[key]
    if value is None:
        target[key] = None
        return
    counts = ("allocated_lower_bound_bytes", "allocated_namespace_upper_bound_bytes",
              "unique_object_count", "namespace_occurrence_count", "multiple_link_object_count")
    denials = ("physical_write_ownership_proven", "all_writer_fence_proven",
               "admission_issued", "execution_eligible")
    fields = {"schema", "external_alias_namespace_coverage", *counts, *denials}
    valid = (type(value) is dict and set(value) == fields
             and value["schema"] == "readonly_native_alias_stock_inventory_v1"
             and value["external_alias_namespace_coverage"] == "UNOBSERVED"
             and all(type(value[k]) is int and 0 <= value[k] <= 2**63 - 1 for k in counts)
             and all(value[k] is False for k in denials)
             and value["allocated_lower_bound_bytes"] <= value["allocated_namespace_upper_bound_bytes"]
             and value["multiple_link_object_count"] <= value["unique_object_count"]
             <= value["namespace_occurrence_count"] <= 131072)
    if valid:
        target[key] = dict(value)
    else:
        # Empty object remains distinguishable; arbitrary malformed content is hash-only.
        if type(value) is dict and not value:
            target[key] = {}
        target.setdefault("collector_projection", {})[key] = {
            "status": "FIXED_V7_STOCK_SCHEMA_REJECTED", "identity": diagnostic(value),
            "raw_exported": False, "native_execution_proven": False}

def facts(value):
    if not isinstance(value, dict):
        return None
    out = scalar(value, ("schema","task_id","claim_id","worker_generation","lease_expires_at",
        "generation","runtime_source_sha256","scope_sha256","page_rounds_this_invocation",
        "shared_page_budget_seconds","pages_per_original_round_max",
        "C_runtime_byte_diagnostic_required","new_CP_or_config_created","first_adoption_performed",
        "research_required_set","admission_issued","historical_usage","engine_started","execution_eligible",
        "automatic_retry","error_text_exported"))
    if "exception_class" in value:
        name = value["exception_class"]
        out["exception_class"] = name if name in (
            "ValueError","TypeError","KeyError","OSError","FileNotFoundError","PermissionError",
            "TimeoutError","RuntimeError","AssertionError") else "OTHER_CLASS_NOT_EXPORTED"
    sample = value.get("all11_page_observation")
    if isinstance(sample, dict):
        out["all11_page_observation"] = scalar(sample, ("schema","scope_sha256","status",
            "started_at","observed_at","first_page_started_at","root_count","directory_pages","pending_directory_pages",
            "allocated_lower_bound_bytes","allocated_upper_bound_bytes","scanned_this_call",
            "write_bytes","generated_bytes","cleanup_bytes","temp_peak_bytes",
            "volume_delta_is_project_growth","business_boundary_synthesized",
            "directory_DATA_stream_upper_bound_qualified","global_atomic_snapshot_qualified",
            "USN_covers_completed_page_interval","native_absent_root_count",
            "full_business_day_journal_coverage","measured_day_net_growth_bytes",
            "historical_usage","execution_eligible","checkpoint_written"))
        present_alias_stock(sample, out["all11_page_observation"])
        present_object(sample, "volume", (
            "volume_id","serial","capacity_bytes","allocation_unit_bytes","filesystem"),
            out["all11_page_observation"])
        # Exact proofs stay in canonical storage; no arbitrary file names/error text are exported.
        out["all11_page_observation"]["unprojected_proofs"] = diagnostic(sample)
    for field in ("physical_native_resources","current_relevant_compute"):
        holder = value.get(field)
        if not isinstance(holder, dict):
            continue
        part = scalar(holder, ("status","started_at","finished_at"))
        nested = holder.get("value")
        present_object(holder, "value", (
            "schema","status","ram_total_bytes","ram_available_bytes","d_capacity_bytes","d_free_bytes",
            "worker_generation","runtime_source_sha256","process_scope_source_sha256","source_sha256",
            "current_owned_prepared_slots","active_compute_processes","relevant_PID_interval_complete",
            "full_D_writer_coverage","current_owned_registry_complete","Windows_qualification",
            "execution_eligible","refund"), part)
        if isinstance(nested, dict) and "reason" in nested:
            part["value"]["reason"] = (nested["reason"] if nested["reason"] ==
                "ORIGINAL180_HAS_NO_LIVE_JOB_REGISTRY" else diagnostic(nested["reason"]))
            if "value" in part.get("collector_projection", {}):
                part["collector_projection"]["value"]["projected_members"] = len(part["value"])
        if holder.get("exception_class") is not None:
            part["exception_class"] = facts({"exception_class":holder["exception_class"]})["exception_class"]
        out[field] = part
    present_object(value, "source_predicates", (
        "all11_directory_page_interval_complete","native_current_RAM_and_same_D_volume_observed",
        "current_all11_allocated_upper_bytes","sufficient_stock_below_day_cap_before_pending_and_request",
        "current_original_checkpoint_known","external_pending_complete","external_input_replay_complete",
        "parent_physical_writer_window_complete"), out)
    checkpoint = value.get("original_checkpoint")
    if isinstance(checkpoint, dict):
        out["original_checkpoint"] = scalar(checkpoint, (
            "status","root_exists","head_exists","pending_exists","scope_sha256",
            "retained_positive_charge","original_page_index_status"))
        out["original_checkpoint"]["unprojected_identity"] = diagnostic(checkpoint)
    pins = value.get("source_pins")
    if isinstance(pins, dict):
        import re
        if len(pins) <= 256 and all(isinstance(k,str) and len(k)<=200 and
            isinstance(v,str) and re.fullmatch("[0-9a-f]{64}",v) for k,v in pins.items()):
            out["source_pins"] = pins
    if "actual_parent_lifecycle_paths" in value:
        out["actual_parent_lifecycle_paths_identity"] = diagnostic(value["actual_parent_lifecycle_paths"])
    project_v4_failure(value, out)
    out["full_details_identity"] = diagnostic(value)
    return out

def load_reader(base, caller, review_sha):
    pub = caller.pub
    cfg, ident, generation, _ = caller.materials(base)
    review = json.loads(pub.pinned(base/"preflight/REVIEW.json", review_sha))
    pub.need(review.get("verdict")==caller.VERDICT and review.get("task_id")==cfg["task_id"]
             and review.get("blocking_findings")==[], "actual_exact_caller_review")
    caller.forbid_authority(review, ident["author_thread_ids"])
    pub.need(review.get("publication_review_sha256")==cfg["publication_review_sha256"],
             "original_publication_review_reference")
    for name in caller.FILES:
        pub.need(review.get("files",{}).get(name)==sha(pub.read(base/name)), "reader_bound_file:"+name)
    pub.load_engine(base).review_binding(cfg["publication_review_sha256"])
    raw = pub.pinned(base/"reuse/collect_metadata180.py", READER_SHA)
    tree = ast.parse(raw)
    fn = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="collect")
    changes=0
    for node in ast.walk(fn):
        if isinstance(node,ast.Constant) and node.value=="INPUT.NOT_ISSUED.json":
            node.value="INPUT.json";changes+=1
    pub.need(changes==1,"original_reader_INPUT_literal")
    selected = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="selected_rows")
    hooks = 0
    for node in ast.walk(selected):
        if isinstance(node, ast.For):
            for index, statement in enumerate(node.body):
                if (isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Call)
                    and isinstance(statement.value.func,ast.Attribute)
                    and isinstance(statement.value.func.value,ast.Name)
                    and statement.value.func.value.id=="matched" and statement.value.func.attr=="append"):
                    node.body.insert(index, ast.parse("archive_result(raw, ledger, seq, ordinal, root)").body[0])
                    hooks += 1
                    break
    pub.need(hooks==1,"original_reader_exact_result_hook")
    ast.fix_missing_locations(tree)
    reader=types.ModuleType("original180_reader_bound186")
    reader.__file__=str(base/"reuse/collect_metadata180.py")
    exec(compile(tree,reader.__file__,"exec"),reader.__dict__)
    archive = ResultArchive(base, cfg["task_id"])
    reader.archive_result = archive
    reader.TASK,reader.SOURCE=cfg["task_id"],cfg["source"]
    reader.INPUT_SHA,reader.GENERATION=cfg["input_sha256"],generation
    reader.IDENTITY={"worker_version":ident["worker_version"],"package_hash":ident["package_sha256"],
        "runtime_source_hash":ident["source_hash"],"manifest_identity_hash":ident["manifest_identity_hash"],
        "runtime_instance_id":generation}
    old_project=reader.project
    def project(body):
        out=old_project({k:v for k,v in body.items() if k not in ("details","reason")})
        if "reason" in body:out["reason_identity"]=diagnostic(body["reason"])
        if "details" in body:out["details"]=facts(body["details"])
        attest=out.get("producer_attestation")
        if attest and "expected180_identity_comparison" in attest:
            attest["expected_release_identity_comparison"]=attest.pop("expected180_identity_comparison")
        return out
    reader.project=project
    reader.metadata_report=facts
    return reader,cfg

def main():
    # This collector is itself included in the exact caller review file map.
    raw=read_small(BASE/"preflight186_once.py",128*1024)
    review_path=BASE/"preflight/REVIEW.json"
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-sha256",required=True)
    parser.add_argument("--intent-sha256",required=True)
    parser.add_argument("--floor-exclusive",type=int,required=True)
    parser.add_argument("--reconcile-unknown",action="store_true")
    args=parser.parse_args()
    # Do not execute an unpinned caller while reading results.
    review_raw=read_small(review_path,1024*1024)
    if sha(review_raw)!=args.review_sha256:
        raise ValueError("exact_caller_review_identity")
    review=json.loads(review_raw)
    if review.get("files",{}).get("preflight186_once.py")!=sha(raw):
        raise ValueError("reviewed_caller_source_identity")
    caller=load(BASE/"preflight186_once.py","readonly186_caller",raw)
    caller.need(BASE==caller.pub.HUB_RELEASE,"fixed_Hub_readback_stage")
    reader,cfg=load_reader(BASE,caller,args.review_sha256)
    def timeout(signum,frame):raise TimeoutError("bounded_reader_deadline")
    signal.signal(signal.SIGALRM,timeout);signal.setitimer(signal.ITIMER_REAL,20)
    try:
        result=reader.collect(args.intent_sha256,args.floor_exclusive,args.reconcile_unknown,
            caller_dir=BASE/"preflight",reader_base=BASE)
        result["schema"]="claimed_diagnostic_v7_bounded_readback_v1"
        result["expected_release_identity"]=result.pop("expected180_identity")
        result["preflight_branch_may_have_no_evidence_file"]=result.pop("metadata_branch_may_have_no_evidence_file")
        result["fullD_or_engine_qualification"]=False
        result["raw_result_archives"] = reader.archive_result.references
        result["explicit_filesystem_writes"] = bool(reader.archive_result.references)
        result["write_scope"] = "Private exact-task result archives only; no DB/config/dispatch writes"
        raw=(json.dumps(result,ensure_ascii=True,allow_nan=False,indent=2)+"\n").encode()
        reader.need(len(raw)<=reader.OUTPUT_BYTES,"output_bound_no_truncation")
        print(raw.decode(),end="");return 0
    except Exception as error:
        print(json.dumps({"read_status":"INCOMPLETE_OR_FAILED_NOT_TASK_FAILURE",
            "error_type":type(error).__name__,"failure_code":"BOUNDED_READ_FAILED",
            "raw_result_archives":reader.archive_result.references,
            "no_redispatch_authorized":True,"absence_claimed":False}))
        return 2
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=="__main__":raise SystemExit(main())
