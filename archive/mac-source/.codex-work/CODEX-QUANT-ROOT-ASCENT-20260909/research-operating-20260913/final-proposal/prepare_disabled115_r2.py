"""Append an inert115 adoption proposal; validate actual73 quality, never PnL."""
import argparse
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.parse import urlsplit
import zipfile

HERE = Path(__file__).resolve().parent
N = HERE.parent
HUB = N / "hub-paired"
RELEASE = N / "publication115/worker-v115"
PREPARED = N / "paired/prepared"
CONTROLLER = HUB / "program-compat/research_program_controller.py"
PRIVATE = N / "private-artifact/successor-r1/candidate/10_scripts"
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
CONTROLLER_SHA = "172a64d50a4af06f15fb1bc6bedf554537da843826c66f0e4f7252aa90b352a3"
CORE_SHA = "0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05"
SEMANTIC_SHA = "620b42b9e73a15f4e20c6219da2e7c3e59b9a58c3e3e87b55a58b8adc1c7cbab"
EXPECTED_CAS = {
    "source_sha256": "1233f9c6f0bc6a965b06e9007c835850a1efe601bc0c5f6a98f303c2e619412a",
    "package_sha256": "6986f2fd4e9661599f4a7638a40542cce0fd1f5aac037dd0cec929345ccaa50c",
    "manifest_sha256": "aa0d144c010d6eff9dfd37df9c5735f5f300d0c550ff38fecca4ec225f0acd77",
    "manifest_identity_sha256": "1330a4c0999dfc26f82a541de6accc6a70e1e93d34e41e0ddc4b3c8a90ea2d0e"}


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def reference(path, role):
    data = path.read_bytes()
    return {"path": str(path), "sha256": sha(data), "bytes": len(data), "role": role}


def save(path, value):
    data = raw(value) + b"\n"
    with path.open("xb") as stream:
        stream.write(data)
    return reference(path, path.name)


def import_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def verify_release():
    cas = read(RELEASE / "CAS_RECEIPT.json")
    assert all(cas[key] == value for key, value in EXPECTED_CAS.items()), "final115_CAS_changed"
    manifest_path = RELEASE / "local-worker-client_windows_v1_v115_manifest.json"
    manifest = read(manifest_path)
    assert sha(manifest_path.read_bytes()) == cas["manifest_sha256"]
    assert sha(raw(manifest)) == cas["manifest_identity_sha256"]
    assert str(manifest["worker_version"]).lstrip("Vv") == "1.1.23.115"
    assert "research_paired_calibration_v1" in manifest["capabilities"]
    package_path = RELEASE / "local-worker-client_windows_v1_v115.zip"
    assert sha(package_path.read_bytes()) == cas["package_sha256"]
    assert sha((RELEASE / "local_worker_client.py").read_bytes()) == cas["source_sha256"]
    with zipfile.ZipFile(package_path) as package:
        assert len(package.namelist()) == len(set(package.namelist())) == cas["package_members"]
        for item in manifest["files"]:
            assert sha(package.read(item["path"])) == item["sha256"]
            assert sha((RELEASE / item["path"]).read_bytes()) == item["sha256"]
    assert sha((RELEASE / "qf_paired_calibration.py").read_bytes()) == CORE_SHA
    assert sha(CONTROLLER.read_bytes()) == CONTROLLER_SHA
    return manifest, {"version": "1.1.23.115", "source_hash": cas["source_sha256"],
                      "package_hash": cas["package_sha256"], "manifest_identity_hash": cas["manifest_identity_sha256"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-manifest", type=Path)
    parser.add_argument("--origin", help="Explicit pinned Hub HTTPS origin for a planned, not published URL")
    parser.add_argument("--origin-evidence", type=Path, help="Main TLS health receipt; not Windows config readback")
    parser.add_argument("--publication-plan", type=Path, help="Optional Galileo tool/plan evidence reference")
    parser.add_argument("--publication-receipt", type=Path)
    parser.add_argument("--anonymous-probe", type=Path)
    args = parser.parse_args()
    assert bool(args.private_manifest) == bool(args.origin), "manifest_and_origin_together"
    assert not args.origin or args.origin_evidence, "declared_origin_evidence_required"
    assert not args.origin_evidence or args.origin, "origin_evidence_requires_declared_origin"
    assert not args.publication_plan or args.private_manifest, "publication_plan_needs_private_manifest"
    assert bool(args.publication_receipt) == bool(args.anonymous_probe), "publication_and_probe_together"
    assert not args.publication_receipt or args.publication_plan, "publication_needs_exact_plan"
    now = datetime.now(timezone.utc)
    output = HERE / "revisions" / now.strftime("%Y%m%dT%H%M%S%fZ")
    output.mkdir(parents=True, exist_ok=False)
    parent_path = HUB / "proposal/proposal.json"
    parent_manifest = HUB / "proposal/manifest.json"
    compat_manifest = HUB / "program-compat/verification/20260913T035705947564Z/manifest.json"
    prior115 = HERE / "revisions/20260913T044247554178Z/manifest.json"
    preserved = [prior115, HERE / "prepare_disabled115.py", parent_path, parent_manifest, compat_manifest, CONTROLLER,
                 PREPARED / "task-bound-pins.json", PREPARED / "execution-semantics-adapter-v1.json",
                 PREPARED / "quality-successor-v3.json", RELEASE / "CAS_RECEIPT.json"]
    preserved += [HERE / "prepare_disabled115_r1.py"]
    preserved += [path for path in (args.publication_receipt, args.anonymous_probe) if path]
    before = {str(path): sha(path.read_bytes()) for path in preserved}
    manifest, identity = verify_release()
    parent = read(parent_path)
    pins = read(PREPARED / "task-bound-pins.json")
    bundle_path = PREPARED / ("qf_research_artifact_" + pins["bundle_sha256"] + ".json")
    bundle_raw = bundle_path.read_bytes()
    assert sha(bundle_raw) == pins["bundle_sha256"]
    bundle = json.loads(bundle_raw)
    spec, schedule = (json.loads(bundle[key]["content"]) for key in ("spec", "schedule"))
    assert len(schedule["events"]) == 73 and sha(raw(spec["semantic_identity"])) == SEMANTIC_SHA
    assert spec["semantic_identity"] == parent["research_identity"]
    assert pins["semantic_sha256"] == SEMANTIC_SHA and bundle["execution"] == parent["execution_semantics"]
    for key in ("spec", "schedule", "cost_spec"):
        assert sha(bundle[key]["content"].encode()) == pins[key + "_sha256"]
    assert bundle["execution"]["funding_boundary"] == "(entry_ms,exit_ms]"
    sys.path[:0] = [str(PRIVATE), str(HUB), str(HUB / "dependencies"), str(N / "source/10_scripts"), str(RELEASE)]
    core = import_path("qf_paired_calibration", RELEASE / "qf_paired_calibration.py")
    controller = import_path("research_program_controller", CONTROLLER)
    gate = import_path("paired_research_contract", PRIVATE / "paired_research_contract.py")
    import private_paired_artifact
    import time
    with patch.object(core, "calculate", side_effect=AssertionError("actual_PnL_forbidden")) as calc, \
         patch.object(core, "_leg", side_effect=AssertionError("actual_PnL_forbidden")) as leg, \
         patch.object(core, "verify_report", side_effect=AssertionError("actual_PnL_forbidden")) as report:
        quality = core.validate_bundle(bundle_raw, pins, deadline_monotonic=time.monotonic() + 30)
        assert quality["events"] == 73 and quality["no_economic_results_computed"] is True
        assert sha(raw(quality)) == read(PREPARED / "quality-successor-v3.json")["core_quality_canonical_sha256"]
        for forbidden in (calc, leg, report):
            forbidden.assert_not_called()
    quality_ref = save(output / "actual73-quality-only.json", quality)
    task = copy.deepcopy(parent["task_template_not_admissible"])
    task["require_worker_version"] = "V1.1.23.115"
    task["params"]["require_cashflow_worker_identity"] = identity
    assert task["params"]["paired_input"]["pins"] == pins
    private_binding = {"status": "WAIT_PRIVATE_PUBLICATION_PLAN", "manifest": None,
                       "revision": None, "planned_url": None, "published": False}
    if args.private_manifest:
        manifest_raw = args.private_manifest.read_bytes()
        declaration = json.loads(manifest_raw, object_pairs_hook=private_paired_artifact.unique_object)
        revision = sha(manifest_raw)
        assert set(declaration) == {"schema", "artifact_type", "filename", "sha256", "bytes", "pins"}
        assert declaration["schema"] == "qf_private_paired_artifact_v1"
        assert declaration["artifact_type"] == "research_paired_calibration_input"
        assert declaration["filename"] == bundle_path.name
        assert declaration["sha256"] == pins["bundle_sha256"] and declaration["bytes"] == len(bundle_raw)
        assert declaration["pins"] == pins
        origin = urlsplit(args.origin)
        assert origin.scheme == "https" and origin.hostname and origin.path in {"", "/"}
        assert not origin.username and not origin.password and not origin.query and not origin.fragment
        url = args.origin.rstrip("/") + "/api/research-artifact/private/" + revision + "/" + bundle_path.name
        assert private_paired_artifact.PRIVATE_PATH.fullmatch(urlsplit(url).path)
        task["params"]["paired_input"]["url"] = url
        private_binding.update(status="PLANNED_URL_NOT_PUBLISHED", manifest=reference(args.private_manifest, "Galileo_exact_private_manifest"),
                               revision=revision, planned_url=url)
    if args.origin_evidence:
        origin_receipt = read(args.origin_evidence)
        assert any(row.get("url") == args.origin.rstrip("/") + "/health" and row.get("status") == "ok"
                   for row in origin_receipt.get("health_after", [])), "declared_origin_health_not_bound"
        assert origin_receipt.get("unauthenticated_private_http_status") == 401
        release_origin = urlsplit(manifest["download_url"])
        assert (release_origin.scheme, release_origin.hostname, release_origin.port) == (
            origin.scheme, origin.hostname, origin.port), "declared_origin_release_route_mismatch"
        private_binding["origin_basis"] = {
            "classification": "DECLARED_BY_MAIN_WITH_HUB_TLS_HEALTH_RECEIPT",
            "origin": args.origin.rstrip("/"),
            "evidence": reference(args.origin_evidence, "Main_existing_Hub_TLS_health_and_unauthenticated401"),
            "direct_windows_client_config_readback": False,
            "authenticated_private_worker_positive": "NOT_RUN_PENDING_BUDGET",
            "runtime_guard": "Worker115 actual client.base_url is crosschecked by pinned transport; mismatch fails closed",
            "no_additional_owner_relay_required": True}
    if args.publication_plan:
        planned = read(args.publication_plan)
        assert sha(raw(planned["plan"]) + b"\n") == planned["plan_sha256"], "publisher_plan_hash"
        assert planned["plan"]["revision"] == private_binding["revision"], "publisher_revision_mismatch"
        assert planned["plan"]["api_path"] == urlsplit(private_binding["planned_url"]).path
        assert planned["plan"]["manifest"] == declaration
        private_binding["plan_reference"] = reference(args.publication_plan, "Galileo_publication_tool_or_plan_not_execution")
        private_binding["plan_sha256"] = planned["plan_sha256"]
        private_binding["plan_hash_scope"] = "publisher canonical JSON plus LF"
    if args.publication_receipt:
        publication = read(args.publication_receipt)
        probe = read(args.anonymous_probe)
        for received in (publication, probe):
            assert received["revision"] == private_binding["revision"], "receipt_revision_mismatch"
            assert received["plan_sha256"] == private_binding["plan_sha256"], "receipt_plan_mismatch"
            assert received["dispatch"] is False and received["registration"] is False and received["pnl"] is False
            assert received["authenticated_worker_positive"] == "NOT_RUN_PENDING_BUDGET"
        assert publication["action"] == "publish" and publication["status"] == "PUBLISHED_EXACT_REVISION"
        assert publication["read_private"] == "PASS"
        assert publication["sha256"] == pins["bundle_sha256"] and publication["bytes"] == len(bundle_raw)
        assert publication["quality_only"]["events"] == 73
        assert publication["quality_only"]["no_economic_results_computed"] is True
        assert probe["action"] == "probe-unauthenticated"
        observed = {row["case"]: row for row in probe["anonymous_endpoint_tests"]}
        assert set(observed) == {"private_missing_auth", "public_alias_absent"}
        for case, status in (("private_missing_auth", 401), ("public_alias_absent", 404)):
            assert observed[case]["status"] == observed[case]["expected"] == status
            assert observed[case]["pass"] is True
        private_binding.update(
            status="PUBLISHED_EXACT_REVISION_HUB_READBACK_ANONYMOUS_DENIED",
            published=True,
            publication_at=publication["at"],
            publication_receipt=reference(args.publication_receipt, "Main_Hub_private_publication_readback"),
            anonymous_probe=reference(args.anonymous_probe, "Main_TLS_anonymous_private401_public404"),
            authenticated_worker_consumption="NOT_RUN_PENDING_BUDGET",
            evidence_scope="Hub publication/read_private and anonymous HTTP checks only; not a Windows download or execution",
            publication_performed_by_this_subtask=False)
    task_ref = save(output / "task-template.json", task)
    trial = {"trial_id": "paired-calibration", "experiment_kind": "EVALUATOR_CALIBRATION",
             "research_identity": copy.deepcopy(spec["semantic_identity"]), "parent_lineage": pins["lineage_sha256"],
             "fresh_reason": parent["fresh_reason_candidate"], "independent_mechanism_increment": False,
             "depends_on": [], "task_payload_path": "task-template.json", "task_payload_sha256": task_ref["sha256"]}
    program = {"schema_version": controller.SCHEMA,
        "program_id": "root-ascent-paired-" + SEMANTIC_SHA[:16] + "-w115-proposal",
        "owner_contract": MISSION, "status": "NOT_REGISTERED", "enabled": False, "registered": False,
        "expires_at": (now + timedelta(hours=24)).isoformat(),
        "expiry_scope": "Inert proposal validity only; actual admission expiry must come from real allocation/REOPEN",
        "research_only": True, "no_real_funds": True, "no_automatic_promotion": True,
        "sample_class": gate.SAMPLE, "execution_task_type": gate.TASK_TYPE,
        "budget": {"max_executions": 1, "max_task_seconds": 1800}, "budget_grant_status": "NOT_GRANTED",
        "cost_model": copy.deepcopy(parent["cost_model_for_existing_program"]),
        "owner_allocation": None, "paired_governance": {"allocation": None, "reopen": None},
        "review_consumer": "cloud-hub-01 / Hermes through existing governed research program consumer",
        "trials": [trial]}
    program_before = raw(program)
    assert controller.validate_program(program, now) == program and raw(program) == program_before
    assert controller.digest(trial["research_identity"]) == pins["semantic_sha256"]
    program_ref = save(output / "program-template.json", program)
    try:
        controller.build_task(program, {"trial": trial, "research_semantic_sha256": SEMANTIC_SHA}, output)
    except (ValueError, KeyError, TypeError) as exc:
        refusal = {"refused": True, "reason": str(exc), "source": "exact normal build_task with null allocation/REOPEN"}
    else:
        raise AssertionError("disabled_ungranted_proposal_must_not_build")
    conditions = [
        {"id": "OWNER_ALLOCATION", "status": "NOT_GRANTED", "consumer": "Existing controlled program registration",
         "condition": "Actual one-attempt scoped Owner source and allocation bind final115 + exact private URL + execution intent; previous settled budget is not reused"},
        {"id": "LEGAL_REOPEN", "status": "MISSING", "consumer": "Existing Hermes research governance",
         "condition": "Real receipt binds parent/semantic identity, explicit (entry,exit] theoretical paired representation, preserved73 events/costs and metadata limits; no independent-mechanism increment"},
        {"id": "PRIVATE_DISTRIBUTION", "status": private_binding["status"], "consumer": "Galileo tool -> Main controlled private publication",
         "condition": "Exact revision bytes and Hub private readback bound below; actual authenticated Worker consumption remains budget-gated; never substitute old public URL"},
        {"id": "EXECUTION_READINESS", "status": "NOT_PROVEN_BY_LOCAL_CAS", "consumer": "Existing worker dispatch gate and single program intake",
         "condition": "Fresh authenticated Worker115 exact4hash identity/capability, final scoped receipts, terminal dedup and legal intake"}]
    proposal = copy.deepcopy(parent)
    proposal.update(proposal_revision="disabled-worker115-final-private-published-r2", generated_at=now.isoformat(),
        parent_proposal=reference(parent_manifest, "unchanged114_proposal"),
        prior_disabled115=reference(prior115, "unchanged_disabled115_proposal"),
        compatibility_successor=reference(compat_manifest, "unchanged_costcompat_builder_proof"),
        status="NOT_REGISTERED", enabled=False, registered=False, allocation=None, reopen=None,
        owner_allocation=None, budget_grant_status="NOT_GRANTED", worker_identity=identity,
        runtime_activation="Not observed in this bounded subtask; exact115 release CAS verified, not live/accepted proof",
        task_template_not_admissible=task, program_template=program_ref, private_distribution=private_binding,
        required_conditions=conditions, quality_proof=quality_ref,
        frozen_identity_grammar="RESOLVED_BY_HASH_PINNED_COSTCOMPAT_CONTROLLER",
        actual_economic_result=None, new_economic_result=False, new_publication=False,
        next_receiver="Main: existing lawful allocation/REOPEN/private publication and single program path only")
    assert raw(proposal["research_identity"]) == raw(parent["research_identity"])
    assert proposal["execution_semantics"] == parent["execution_semantics"]
    assert all(task["params"]["paired_execution_contract"][key] is None for key in
               ("allocation_id", "allocation_sha256", "reopen_sha256"))
    assert task["task_id"] is None
    proposal_ref = save(output / "proposal.json", proposal)
    proof_ref = save(output / "validation.json", {"status": "INERT_PROGRAM_SHAPE_AND_ACTUAL73_QUALITY_VERIFIED",
        "controller": reference(CONTROLLER, "costcompat_exact_source"), "program": program_ref,
        "exact_program_validated_without_mutation": True, "program_shape_does_not_grant_execution": True,
        "normal_build_refusal": refusal, "events": 73, "pins": pins, "semantic_sha256": SEMANTIC_SHA,
        "worker_release_identity": identity, "package_members_verified": len(manifest["files"]),
        "core": reference(RELEASE / "qf_paired_calibration.py", "actual115_core_quality_only"),
        "quality": quality_ref, "real_pnl_calculated": False, "economic_entrypoints_calls": 0,
        "allocation": None, "reopen": None, "registered": False, "dispatches": 0,
        "runtime_observed": False, "independent_acceptance": False})
    assert before == {str(path): sha(path.read_bytes()) for path in preserved}, "source_or_prior_freeze_changed"
    deliver = save(output / "manifest.json", {"schema": "qf_disabled115_proposal_delivery_v1", "mission": MISSION,
        "status": "NOT_REGISTERED_NOT_GRANTED", "generated_at": now.isoformat(),
        "files": [proposal_ref, program_ref, task_ref, proof_ref, quality_ref,
                  reference(Path(__file__), "offline_proposal_generator"), reference(HERE / "README.md", "adoption_boundary")],
        "prior_files_unchanged": True, "sources": [reference(path, "unchanged_input") for path in preserved] +
            [reference(bundle_path, "actual73_frozen_source_publication_bound_by_receipts_only"),
             reference(RELEASE / "local-worker-client_windows_v1_v115_manifest.json", "release_manifest")],
        "residuals": conditions, "production_writes": False, "task_dispatches": 0,
        "real_allocations_created": 0, "reopen_receipts_created": 0, "real_pnl_calculated": False,
        "rollback": "Remove only this unregistered local proposal revision; no runtime or registry transition occurred",
        "formal_acceptance": "HERMES_REQUIRED"})
    print(json.dumps({"delivery": deliver, "private_binding": private_binding,
                      "status": "NOT_REGISTERED_NOT_GRANTED", "program_validation": "PASS_SHAPE_ONLY",
                      "actual73_quality": "PASS_NO_PNL", "refusal": refusal}))


if __name__ == "__main__":
    main()
