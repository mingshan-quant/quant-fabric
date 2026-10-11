"""Consume Main's fixed readback offline and freeze one exact local caller candidate."""
import base64
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import types

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent
TRANSPORT = TEMPLATE.parent
BUNDLE = HERE / "bundle"
SAMPLE = TRANSPORT / "MAIN_ACTIVATION_IDLE_0017.json"
TASK = "qf-r10r2-claimed-preflight182-v4-20261012-001"
SOURCE = "codex-r10r2-worker182-claimed-preflight-diagnostic-v4-20261012"
GENERATION = "4de80c3fb0264eaf8ce6652b947ffca9"
TEMPLATE_SHA = "0f3057f9053ec669c0e67100888e98b031f2f9d732d87190c21a4ce91d5e1960"
PUBLICATION_SHA = "fdf57c11d62675e410f78675983cdabadf3db7f7f9fc74b4577dd90ebe5bbe6d"
REVIEW_SHA = "7a516283fb2497a8f2ca3042d6b1fcdfcc35df712fd8147f69ddb0457ede4c1e"
sha = lambda raw: hashlib.sha256(raw).hexdigest()
enc = lambda value: (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()
checks = []


def audit(event, args):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system", "os.posix_spawn"):
        raise RuntimeError("offline_no_network_or_child")


sys.addaudithook(audit)


def create(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append({"name": name, "passed": True})


def rejected(name, function, expected):
    try:
        function()
    except ValueError as error:
        check(name, str(error) == expected)
        checks[-1]["fixed_refusal"] = expected
    else:
        raise AssertionError(name + ":accepted")


def load(path):
    module = types.ModuleType("offline_" + path.stem)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def row(path, root):
    raw = path.read_bytes()
    return {"path": str(path.relative_to(root)), "bytes": len(raw), "sha256": sha(raw),
            "git_blob_sha1": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}


def main():
    template_raw = (TEMPLATE / "CALLER_TEMPLATE_MANIFEST.json").read_bytes()
    check("frozen_template_manifest_identity", sha(template_raw) == TEMPLATE_SHA)
    template = json.loads(template_raw)
    for item in template["files"]:
        raw = (TEMPLATE / item["path"]).read_bytes()
        assert len(raw) == item["bytes"] and sha(raw) == item["sha256"]
    check("all29_frozen_template_files_unchanged", len(template["files"]) == 29)
    binder = load(TEMPLATE / "bind_actual_input182.py")
    caller = binder.caller
    sample_raw = binder.pub.read(SAMPLE)
    sample = json.loads(sample_raw)
    check("latest_actual_sample_time", sample["observed_utc"] == "2026-10-11T16:17:06.822954+00:00")
    check("sample_no_production_effects", sample["production_writes"] is False
          and sample["project_imports"] is False and sample["task_calls"] == sample["SDK_calls"] == sample["Provider_calls"] == 0)
    check("actual_worker_idle_not_filename", sample["worker"]["current_task"] == ""
          and sample["worker"]["current_claim_id"] == "")
    check("actual_durable_idle_not_filename", sample["durable_worker"]["current_task"] == ""
          and sample["durable_worker"]["current_claim_id"] == ""
          and sample["durable_worker"]["blockers"] == []
          and sample["durable_worker"]["canonical_authoritative"] is True)
    check("all_new_slots_observed_absent", len(sample["slot_presence"]) == 13
          and all(value is False for value in sample["slot_presence"].values()))
    create(HERE / "originals/ACTIVATION_IDLE_0017.json", sample_raw)
    for name, digest in (("publication.json", PUBLICATION_SHA), ("review/results.json", REVIEW_SHA)):
        record = sample["raw_publication_files"][name]
        raw = base64.b64decode(record["base64"], validate=True)
        check("actual_raw_" + name, len(raw) == record["bytes"] and sha(raw) == record["sha256"] == digest)
        create(HERE / "originals" / name, raw)
    request = {"task_id": TASK, "source": SOURCE,
               "activation": {"path": str(HERE / "originals/ACTIVATION_IDLE_0017.json"), "sha256": sha(sample_raw)},
               "publication_review": {"path": str(HERE / "originals/review/results.json"), "sha256": REVIEW_SHA},
               "publication_receipt": {"path": str(HERE / "originals/publication.json"), "sha256": PUBLICATION_SHA}}
    create(HERE / "BIND_REQUEST.json", enc(request))
    result = binder.bind(request, BUNDLE)
    create(HERE / "BIND_RESULT.json", enc(result))
    cfg, ident, generation, binding_sha = caller.materials(BUNDLE)
    check("actual_generation_bound", generation == result["generation"] == GENERATION)
    original, _, _ = caller.load_caller(BUNDLE)
    observed = datetime.fromisoformat(sample["observed_utc"])
    check("original_fresh_accepts_actual_idle_at_observed_time",
          original.fresh(sample["worker"], now=observed)["generation"] == GENERATION)
    check("same_generation_durable_identity", all(sample["durable_worker"][key] == sample["worker"][key]
          for key in ("worker_version", "package_hash", "runtime_source_hash", "manifest_identity_hash", "runtime_instance_id", "startup_owner")))
    check("durable_fresh_at_sample_time", 0 <= (observed - datetime.fromisoformat(sample["durable_generated_at"])).total_seconds() < 300)
    pins = {item["path"]: item["sha256"] for item in sample["pin_sources"]}
    api = load(BUNDLE / "api28_binding.py")
    expected = {str(api.MAIN): api.API_MAIN_SHA, str(api.ROOT / "10_scripts/research_consumer_bootstrap.py"): api.OLD_PINS["bootstrap"],
                str(api.CLI): api.OLD_PINS["CLI"], str(api.API_BASE / "consumer_owner_scope.json"): api.API_OWNER_SHA,
                str(api.API_BASE / "consumer_migration_scope.json"): api.API_SCOPE_SHA,
                str(original.ROOT / "10_scripts/worker_dispatch_gate.py"): original.GATE_SHA,
                str(original.ROOT / "11_packages/local-worker-client_windows_v1.zip"): original.PACKAGE,
                str(original.ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"): original.MANIFEST_RAW,
                str(original.OLD / "maintenance010_common.py"): original.COMMON_SHA}
    check("all9_observed_runtime_pins_exact", pins == expected)
    payload = json.loads((BUNDLE / "preflight/INPUT.json").read_bytes())
    check("full_fixed_config_no_claim_exact", payload == caller.payload(BUNDLE, ident, TASK))
    check("new_task_not_old_failed_or_autonomy", payload["task_id"] == TASK and "181" not in TASK and "durable-autonomy" not in TASK)
    busy = json.loads(binder.pub.read(TRANSPORT / "MAIN_ACTIVATION_FULL_0015.json"))
    rejected("actual0015_busy_remains_refused", lambda: original.fresh(busy["worker"], now=datetime.fromisoformat(busy["observed_utc"])), "worker_busy_no_intent")
    rejected("snapshot_not_future_fresh_authority", lambda: original.fresh(sample["worker"], now=observed + timedelta(seconds=120)), "worker_not_fresh")
    wrong = copy.deepcopy(sample["worker"])
    wrong["runtime_instance_id"] = "a7a8bc970939433883f6b39a81654ad9"
    rejected("old181_generation_refused", lambda: original.fresh(wrong, now=observed), "fixed_generation_required")
    incomplete = json.loads(binder.pub.read(TRANSPORT / "MAIN_ACTIVATION_SAMPLE_0013.json"))
    rejected("incomplete0013_canonical_not_synthesized", lambda: caller.activation_generation(incomplete, ident), "actual182_canonical_required")
    forbidden = ("REVIEW.json", "dryrun.intent.json", "dryrun.result.json", "ingest.intent.json", "ingest.result.json", "invocation.lock")
    check("no_author_review_or_execution_artifact", all(not (BUNDLE / "preflight" / name).exists() for name in forbidden))
    check("bound_scripts_byte_identical_to_frozen_template",
          all((BUNDLE / name).read_bytes() == (TEMPLATE / name).read_bytes() for name in binder.EXTRA))
    bundle_rows = [row(path, BUNDLE) for path in sorted(BUNDLE.rglob("*")) if path.is_file()]
    published = set(item["path"] for item in json.loads((TRANSPORT / "PUBLICATION_SUBSET_MANIFEST.json").read_bytes())["files"])
    published.update(("publication.json", "review/results.json"))
    stage = {"schema": "exact182_caller_stage_plan_v1", "hub_base": str(caller.pub.HUB_RELEASE),
             "files": [dict(item, disposition="VERIFY_EXISTING_IDENTICAL_NO_REPLACE" if item["path"] in published
                            else "CREATE_ONLY_OR_VERIFY_IDENTICAL_NO_REPLACE") for item in bundle_rows],
             "review": "Separate actual Popper preflight/REVIEW.json, never generated by this author",
             "overwrite": False, "production_executed": False}
    check("stage31_total_17_reuse_14_new", len(bundle_rows) == 31 and len(published) == 17)
    create(HERE / "STAGE_PLAN.json", enc(stage))
    runtime = load(BUNDLE / "run_bounded182.py")
    review_arg = "<EXACT_POPPER_CALLER_REVIEW_SHA256>"
    hub = str(caller.pub.HUB_RELEASE)
    main_python = str(runtime.PYTHON)
    commands = {"schema": "exact182_Main_commands_REQUIRE_REAL_REVIEW_v1", "task_id": TASK,
        "generation": generation, "input_sha256": cfg["input_sha256"],
        "runner_sha256": sha((BUNDLE / "run_bounded182.py").read_bytes()),
        "dryrun": [main_python, "-B", hub + "/run_bounded182.py", "dryrun", "--attempt", "1", "--review-sha256", review_arg],
        "ingest": [main_python, "-B", hub + "/run_bounded182.py", "ingest", "--attempt", "1", "--review-sha256", review_arg],
        "capture": [main_python, "-B", hub + "/run_bounded182.py", "capture", "--attempt", "<1..20_READONLY_CAPTURE_INDEX>",
                    "--review-sha256", review_arg, "--intent-sha256", "<ACTUAL_INGEST_INTENT_SHA256>",
                    "--floor-exclusive", "<ACTUAL_INGEST_FLOOR>"],
        "capture_on_unknown": "Use original --reconcile-unknown with actual persisted intent/floor; never re-ingest.",
        "limits": {"caller_stdout_drain_seconds": 180, "capture_stdout_drain_seconds": 30,
                   "normal_child_exit_wait_seconds": 2, "owned_child_failure_reap_seconds": 5,
                   "stdout_bytes": runtime.LIMIT, "stderr_bytes": runtime.LIMIT,
                   "collector_alarm_seconds": 20, "capture_count_ceiling": 20},
        "order": ["Verify stage pins without replacement", "Stage actual nonauthor review and verify SHA",
                  "Main runs dryrun once", "Only same-review RETURNED_CONFIRMED permits ingest once",
                  "Capture exact task bounded canonical result; unknown means reconcile, not retry"],
        "fresh_policy": "Original runtime worker<120s, durable<300s, both idle/same generation, original gate and stable sampling at each invoke. No offline sample reserves idle.",
        "scope": "One system_observability fixed v4 readonly preflight. No D adopt, engine, grant, Provider or FT switch.",
        "caller_attempts": {"dryrun": 1, "ingest": 1}, "new_claim": "Only original API; no supplied claim or lease."}
    create(HERE / "MAIN_CALLER_COMMANDS.json", enc(commands))
    check("frozen_template_still_unchanged_after_bind",
          sha((TEMPLATE / "CALLER_TEMPLATE_MANIFEST.json").read_bytes()) == TEMPLATE_SHA
          and all(sha((TEMPLATE / item["path"]).read_bytes()) == item["sha256"] for item in template["files"]))
    results = {"schema": "author_actual182_residual_binding_checks_v1", "state": "AUTHOR_CHECKS_PASS_AWAIT_NONAUTHOR_REVIEW",
        "tests_run": len(checks), "passed": len(checks), "failures": 0, "checks": checks,
        "runtime": {"executable": sys.executable, "python": sys.version, "machine": list(os.uname())},
        "actual_activation_sha256": sha(sample_raw), "actual_observed_utc": sample["observed_utc"],
        "binding_result": result, "busy0015_original_retained": True,
        "source_tests_repeated": False, "native_success_claimed": False,
        "effects": {"Hub": 0, "Windows": 0, "Provider": 0, "SDK": 0, "dispatch": 0, "actual_children": 0},
        "sandbox": str(TRANSPORT / "local.sb"), "audit_network_and_children_denied": True}
    create(HERE / "AUTHOR_BINDING_RESULTS.json", enc(results))
    handoff = {"state": "FROZEN_EXACT_CALLER_CANDIDATE_AWAIT_POPPER_REVIEW",
        "task_id": TASK, "generation": generation, "input_sha256": cfg["input_sha256"],
        "activation_sha256": sha(sample_raw), "publication_review_sha256": REVIEW_SHA,
        "publication_receipt_sha256": PUBLICATION_SHA, "template_manifest_sha256": TEMPLATE_SHA,
        "review_contract": str(BUNDLE / "preflight/REVIEW_CONTRACT.json"),
        "Popper_scope": "Actual182 residual binding and remaining static caller/collector scope only; reuse publication and reviewed component coverage.",
        "Main_only": "No execution before exact nonauthor caller review. Runtime original gate/fresh/once remains decisive.",
        "actual_idle_is_historical_not_execution_permission": True,
        "future_Windows_PASS_not_review_prerequisite": True,
        "old181_failed7427_preserved_no_retry": True,
        "claim_created": False, "nonce_created": False, "review_created": False,
        "tests_passed": len(checks)}
    create(HERE / "HANDOFF_TO_MAIN_AND_POPPER.json", enc(handoff))
    files = [row(path, HERE) for path in sorted(HERE.rglob("*")) if path.is_file()]
    manifest = {"schema": "fixed182_actual_caller_bundle_r1", "state": "FROZEN_AUTHOR_CANDIDATE_NOT_NONAUTHOR_REVIEW",
                "files": files, "file_count": len(files), "total_bytes": sum(item["bytes"] for item in files),
                "bundle_files": len(bundle_rows), "task_id": TASK, "generation": generation}
    create(HERE / "MANIFEST.json", enc(manifest))
    print(json.dumps({"manifest": str(HERE / "MANIFEST.json"), "sha256": sha(enc(manifest)),
                      "file_count": len(files), "total_bytes": manifest["total_bytes"],
                      "passed": len(checks), "input_sha256": cfg["input_sha256"],
                      "activation_sha256": sha(sample_raw), "state": handoff["state"]}))


if __name__ == "__main__":
    main()

