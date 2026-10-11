"""Local safe184 terminal chain only. Private result bodies are not opened."""
import ast
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import types
import zipfile

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2]
TRANS = WORK / "windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1/collector-v4-candidate-r1/transport184-r1"
ACTUAL = TRANS / "actual-diagnostic-r1"
BASE = TRANS / "bound-r1/caller-static/actual-bound-r1"
PRIOR = HERE.parent / "caller-review-r1"
SHA = lambda b: hashlib.sha256(b).hexdigest()
READS, CHECKS = {}, []
sys.dont_write_bytecode = True


def audit(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in ("sqlite3.connect", "os.system", "os.exec", "os.fork", "os.posix_spawn", "ctypes.dlopen"):
        raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).absolute()
        mode, flags = args[1:3]
        if str(path).startswith("/opt/quant-fabric/") or path.name == "PRIVATE_RESULT.json":
            raise RuntimeError("NO_PRIVATE_OR_PRODUCTION_READ")
        writing = any(c in (mode or "") for c in "wax+") or flags & (os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR)
        if writing and not path.is_relative_to(HERE):
            raise RuntimeError("NO_FOREIGN_WRITE")


sys.addaudithook(audit)


def raw(path, pin=None):
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and not path.is_symlink()
    assert before.st_size <= 3*1024*1024
    data = path.read_bytes()
    after = path.stat()
    sig = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    assert sig(before) == sig(after)
    assert pin is None or SHA(data) == pin
    READS[str(path)] = dict(bytes=len(data), sha256=SHA(data))
    return data


def jr(path, pin=None):
    return json.loads(raw(path, pin))


def passed(name, **values):
    CHECKS.append(dict(check=name, status="PASS", **values))


review = jr(PRIOR / "REVIEW.json", "9afeb4e9c5700b94def9081e57c94a9432a92ceabffcecbb66653bab3feafefb")
ticket_sha = READS[str(PRIOR / "REVIEW.json")]["sha256"]
safe_raw = raw(ACTUAL / "SAFE_RESULT.json", "33403a7447a63d67cffcb9c1d5489fa7b4514132d2f4d196288cc4703a6bc8a3")
assert len(safe_raw) == 13853
safe = json.loads(safe_raw)
task, ident = review["task_id"], review["exact_identity"]
generation = ident["generation"]
assert safe["task_id"] == task
assert safe_raw == raw(ACTUAL / "runlogs/capture-1/stdout")
phase = {}
for mode in ("dryrun", "ingest"):
    intent = jr(ACTUAL / ("preflight/" + mode + ".intent.json"))
    result = jr(ACTUAL / ("preflight/" + mode + ".result.json"))
    output = raw(ACTUAL / ("preflight/" + mode + ".stdout"), result["stdout_sha256"])
    for v in (intent, result):
        assert v["task_id"] == task and v["mode"] == mode and v["review_sha256"] == ticket_sha
    assert result["intent_sha256"] == READS[str(ACTUAL / ("preflight/" + mode + ".intent.json"))]["sha256"]
    assert intent["input_sha256"] == review["files"]["preflight/INPUT.json"]
    assert intent["worker"]["generation"] == generation
    for key, rk in (("version", "worker_version"), ("package_hash", "package_sha256"),
                    ("source_hash", "source_hash"), ("manifest_identity_hash", "manifest_identity_hash")):
        assert intent["worker"][key] == ident[rk]
    assert result["state"] == "RETURNED_CONFIRMED" and result["returncode"] == 0
    assert result["commit_seq"] == (None if mode == "dryrun" else 7520)
    assert result["stderr_sha256"] == SHA(b"")
    assert intent["Provider_calls_authorized"] == 0
    assert intent["heavy_write_or_2GB_window_qualification"] is False
    response = json.loads(output)["manifest"]
    assert response["dry_run"] is (mode == "dryrun")
    assert response["errors"] == [] and response["post_write_confirmation_errors"] == []
    assert response["ingested"] == [dict(priority=30, protected=False, target_node="local-01", task_id=task)]
    phase[mode] = (intent, result, response)
    launch = jr(ACTUAL / ("runlogs/" + mode + "-1/LAUNCH_INTENT.json"))
    returned = jr(ACTUAL / ("runlogs/" + mode + "-1/RETURN.json"))
    stdout = raw(ACTUAL / ("runlogs/" + mode + "-1/stdout"), returned["stored_stdout_sha256"])
    assert json.loads(stdout) == result
    assert returned["stored_stdout_bytes"] == len(stdout)
    assert returned["stdout"] == dict(observed_bytes=len(stdout), observed_sha256=SHA(stdout))
    assert returned["returncode"] == 0 and returned["owned_child_exit_proven"] is True
    assert returned["automatic_retry"] is False and returned["failure_code"] is None
    assert launch["argv"][-2:] == ["--review-sha256", ticket_sha]
    assert launch["state"] == "ONE_ATTEMPT_NO_RETRY"
assert datetime.fromisoformat(phase["dryrun"][1]["finished_utc"]) < datetime.fromisoformat(phase["ingest"][0]["started_utc"])
assert phase["ingest"][0]["pre_call_canonical_ceiling"] == 7519
assert safe["intent_source"]["sha256"] == phase["ingest"][1]["intent_sha256"]
assert safe["ingest_result_source"]["sha256"] == READS[str(ACTUAL / "preflight/ingest.result.json")]["sha256"]
passed("01_actual_once_input_binding", task_id=task, generation=generation, dryrun_commit=None, ingest_commit=7520,
       private_stderr_body_not_fetched=True, empty_stderr_hash_reported=True,
       scope="Only supplied attempts; not a global retry inventory.")

capture = jr(ACTUAL / "runlogs/capture-1/RETURN.json")
launch = jr(ACTUAL / "runlogs/capture-1/LAUNCH_INTENT.json")
assert capture["stored_stdout_bytes"] == len(safe_raw)
assert capture["stored_stdout_sha256"] == SHA(safe_raw)
assert capture["stdout"] == dict(observed_bytes=len(safe_raw), observed_sha256=SHA(safe_raw))
assert capture["returncode"] == 0 and capture["owned_child_exit_proven"] is True
assert capture["automatic_retry"] is False
assert launch["argv"][-6:] == ["--review-sha256", ticket_sha, "--intent-sha256", safe["intent_source"]["sha256"], "--floor-exclusive", "7519"]
assert launch["deadline_seconds"] == 30 and launch["stdout_limit"] == 2097152
can = safe["canonical"]
assert (can["floor_exclusive"], can["ceiling_inclusive"]) == (7519, 7523)
assert can["mode"] == "ro" and can["query_only"] is True
assert can["WAL"] == "NORMAL_READ_TRANSACTION_NO_IMMUTABLE_NO_COPY"
assert can["complete_bounded_window"] is True and can["pages"] == 1
assert safe["read_status"] == "COMPLETE_BOUNDED_WINDOW"
assert safe["ingest_returned_confirmed"] is True and safe["confirmed_ingest_commit_found"] is True
assert safe["registration"] == [{k:phase["ingest"][2]["canonical_transaction"][k] for k in ("commit_seq","command_id","commit_sha256")}]
records = safe["records"]
assert [(r["commit_seq"], r["ordinal"], r["projection"]["status"]) for r in records] == [
    (7520,0,"pending"), (7522,0,"claimed"), (7522,1,"running"), (7523,0,"failed"), (7523,1,"failed")]
assert all(r["projection"]["task_id"] == task for r in records)
assert sum(r["payload_utf8_bytes"] for r in records) == can["payload_bytes_read"] == 14349
passed("02_bounded_capture_integrity", safe_bytes=len(safe_raw), safe_sha256=SHA(safe_raw),
       capture_stdout_exact_alias=True, canonical_floor=7519, canonical_ceiling=7523,
       declared_payload_hash_not_conflated_with_UTF8_hash=True)

claimed, running, result, terminal = [r["projection"] for r in records[1:]]
claim_id = claimed["claim_id"]
for row in (claimed, running, terminal):
    assert row["claim_id"] == claim_id and row["worker_generation"] == generation
    assert row["lease_token_sha256"] == claimed["lease_token_sha256"]
    assert row["lease_fencing_required"] is True
assert terminal["result_fence_status"] == "lease_fence_match"
assert result["producer_attestation_status"] == terminal["producer_attestation_status"] == "VERIFIED"
att = result["producer_attestation"]
assert att["attestation_status"] == "VERIFIED" and att["runtime_identity_match"] is True
assert att["attestation_hash"] == terminal["producer_attestation_hash"]
assert att["node_id"] == "local-01" and att["authenticated_scope"] == "node_bound"
assert att["lineage"] == dict(task_id=task, claim_id=claim_id, result_id=result["result_id"])
assert result["result_id"] == terminal["result_id"]
assert result["details_hash"] == terminal["result_details_hash"]
expected = safe["expected_release_identity"]
assert expected == dict(worker_version=ident["worker_version"], package_hash=ident["package_sha256"],
    runtime_source_hash=ident["source_hash"], manifest_identity_hash=ident["manifest_identity_hash"], runtime_instance_id=generation)
for key, value in expected.items():
    assert att["runtime_identity"][key] == value
    assert att["expected_release_identity_comparison"][key] == "MATCH"
assert att["runtime_identity"]["worker_generation"] == generation
assert att["runtime_identity"]["startup_owner"] == "task_scheduler_worker_host"
assert datetime.fromisoformat(terminal["completed_at"]) < datetime.fromisoformat(claimed["lease_expires_at"])
delta = datetime.fromisoformat(result["timestamp"]) - datetime.fromisoformat(claimed["claimed_at"])
elapsed_us = delta.days*86400000000 + delta.seconds*1000000 + delta.microseconds
assert elapsed_us == 8290982
passed("03_terminal_identity_and_fence", register=7520, claim=7522, result=7523, terminal_status="FAILED",
       claim_id=claim_id, claim_to_result_microseconds=elapsed_us, fence="lease_fence_match",
       attestation="VERIFIED_AS_REPORTED_IN_SAFE_PROJECTION", cryptographic_reattestation_performed=False)

collector_path = BASE / "collect_preflight184.py"
collector = types.ModuleType("safe_projection_validator_only")
collector.__file__ = str(collector_path)
exec(compile(raw(collector_path, review["files"]["collect_preflight184.py"]), str(collector_path), "exec"), collector.__dict__)
contract = jr(BASE / "source/DIAGNOSTIC_CONTRACT_FINAL.json", review["files"]["source/DIAGNOSTIC_CONTRACT_FINAL.json"])
details = result["details"]
failure = details["D_preflight_failure"]
collector.validate_v4_failure(failure, details, contract)
assert collector.diagnostic(failure) == details["collector_projection"]["D_preflight_failure"]["identity"]
assert details["collector_projection"]["D_preflight_failure"]["wire_validated"] is True
assert details["collector_projection"]["D_preflight_failure"]["native_execution_proven"] is False
assert details["full_details_identity"]["json_sha256"] == result["details_hash"]
assert "source_predicates" not in details
process = failure["native_child"]
child = process["child"]
assert failure["stage"] == "NATIVE_PAGES" and failure["predicate"] == "UNMAPPED"
assert failure["exception_class"] == details["exception_class"] == "OTHER"
assert process["root_ordinal"] == 10 and process["operation"] == "directory"
assert process["returncode"] == 1 and process["timeout"] is False
assert process["source_recheck"] == "MATCH" and process["tree_exit_confirmed"] is True
assert process["process_outcome"] == "TERMINAL_UNPROVEN"
assert child["exception_class"] == "ValueError"
assert child["predicate"] == "native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN"
assert child["source_sha256"] == process["source_sha256"] == "ba984e19f1b96b51c2b1affaaff5d9293a1ae985cfe696bac1ce75384bdf9b98"
for key in ("admission_issued", "engine_started", "automatic_retry", "error_text_exported"):
    assert details[key] is False
archive = safe["raw_result_archives"]
assert len(archive) == 1
assert archive[0]["bytes"] == records[3]["payload_utf8_bytes"] == 4352
assert archive[0]["sha256"] == records[3]["payload_utf8_sha256"] == "65da565ea9393db09054b461770a3525df80e15da98b632f6006389a4b10534d"
assert archive[0]["raw_exported_to_stdout"] is False and archive[0]["acceptance_inferred"] is False
assert safe["full_checkpoint_charge_global_pending_proven"] is False
assert safe["fullD_or_engine_qualification"] is False and safe["no_redispatch_authorized"] is True
passed("04_actual_finite_diagnostic_and_privacy", parent_exception="OTHER", parent_predicate="UNMAPPED",
       child_exception="ValueError", child_predicate=child["predicate"], root_ordinal=10,
       process_timeout=False, tree_exit_confirmed=True, source_recheck="MATCH",
       private_body_read=False, private_4352B_hash_only=archive[0]["sha256"],
       full_private_to_safe_projection_recomputed=False, projected_envelope_identity_recomputed=True,
       source_predicates="ABSENT_IN_SAFE_PROJECTION_NOT_SYNTHESIZED")

package = BASE / "local-worker-client_windows_v1.1.23.184.zip"
raw(package, ident["package_sha256"])
with zipfile.ZipFile(package) as z:
    native = z.read("qf_d_project_native_pages_diagnostic_v6.py")
assert len(native) == 17163 and SHA(native) == child["source_sha256"]
tree = ast.parse(native)
guard = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "object_allocation_guard")
assert guard.lineno == 41
hit = next(n for n in ast.walk(guard) if isinstance(n, ast.Call) and len(n.args)>1
           and isinstance(n.args[1], ast.Constant) and n.args[1].value == child["predicate"])
assert hit.lineno == 65 and ast.unparse(hit.args[0]) == "info['links'] == 1"
passed("05_precise_source_clause_not_root_cause", member="qf_d_project_native_pages_diagnostic_v6.py",
       member_bytes=len(native), member_sha256=SHA(native), guard_line=65, callsite_line=99,
       scope="Directory-page operation can inspect a NON_DIRECTORY child. Predicate identifies a refused clause, not the object name, exact link count, alias provenance or accounting-safe fix.",
       guard_relaxation_authorized=False, native_code_executed=False)

for path, identity in READS.items():
    b = Path(path).read_bytes()
    assert len(b) == identity["bytes"] and SHA(b) == identity["sha256"]
report = dict(schema="independent184_actual_safe_terminal_checks_v1", passed=len(CHECKS), failed=0,
    checks=CHECKS, read_identities=READS, safe_sha256=SHA(safe_raw), task_id=task,
    private_body_opened=False, Hub_calls=0, Windows_calls=0, Provider_calls=0, database_connections=0,
    native_code_execution=False, redispatch=False, production_writes=False,
    scope="Actual local safe readback and fixed-source clause only; not raw-private-body equality or independent cryptographic verification of Hub attestation.")
with (HERE / "CHECKS.json").open("xb") as f:
    f.write((json.dumps(report,sort_keys=True,indent=2,ensure_ascii=True)+"\n").encode())
print(json.dumps(dict(passed=len(CHECKS),failed=0,claim_to_result_microseconds=elapsed_us,private_body_opened=False)))
