"""Produce an inert, identity-bound adoption proposal; no grant or publication."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
N = HUB.parent
PREPARED = N / "paired/prepared"
RELEASE = N / "publication114/worker-v114"
SOURCE = N.parent / "continuation-20260913/research/preparation-successor"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def reference(path, role):
    raw = path.read_bytes()
    return {"path": str(path), "sha256": digest(raw), "bytes": len(raw), "role": role}


def save(name, obj):
    path = HERE / name
    raw = canonical(obj) + b"\n"
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("proposal_is_immutable:" + name)
    else:
        with path.open("xb") as stream:
            stream.write(raw)
    return reference(path, name)


def main():
    cas_path = RELEASE / "CAS_RECEIPT.json"
    manifest_path = RELEASE / "local-worker-client_windows_v1_v114_manifest.json"
    cas, manifest = read(cas_path), read(manifest_path)
    assert digest(manifest_path.read_bytes()) == cas["manifest_sha256"]
    assert digest(canonical(manifest)) == cas["manifest_identity_sha256"]
    assert digest((RELEASE / "local-worker-client_windows_v1_v114.zip").read_bytes()) == cas["package_sha256"]
    assert digest((RELEASE / "local_worker_client.py").read_bytes()) == cas["source_sha256"]
    assert str(manifest["worker_version"]).lstrip("Vv") == "1.1.23.114"
    identity = {"version": "1.1.23.114", "source_hash": cas["source_sha256"],
                "package_hash": cas["package_sha256"], "manifest_identity_hash": cas["manifest_identity_sha256"]}
    core_sha = digest((RELEASE / "qf_paired_calibration.py").read_bytes())
    assert core_sha == digest((N / "paired/qf_paired_calibration.py").read_bytes())
    pins_path = PREPARED / "task-bound-pins.json"
    pins = read(pins_path)
    bundle_path = PREPARED / ("qf_research_artifact_" + pins["bundle_sha256"] + ".json")
    raw_bundle = bundle_path.read_bytes()
    assert digest(raw_bundle) == pins["bundle_sha256"]
    bundle = json.loads(raw_bundle)
    spec = json.loads(bundle["spec"]["content"])
    schedule = json.loads(bundle["schedule"]["content"])
    adapter = read(PREPARED / "execution-semantics-adapter-v1.json")
    budget_path = SOURCE / "frozen/necessary-allocation.json"
    old_budget = read(budget_path)
    quality = read(PREPARED / "quality-successor-v3.json")
    assert quality["core_sha256"] == core_sha and quality["events"] == 73
    assert quality["input_bundle_sha256"] == pins["bundle_sha256"] and quality["real_pnl_calculated"] is False
    for field in ("spec", "schedule", "cost_spec"):
        assert digest(bundle[field]["content"].encode()) == pins[field + "_sha256"]
    assert digest(canonical(spec["semantic_identity"])) == pins["semantic_sha256"]
    assert bundle["execution"] == adapter["proposed_execution"]
    assert bundle["execution"]["funding_boundary"] == "(entry_ms,exit_ms]"
    assert old_budget["actual_owner_receipt"] is None
    upper = old_budget["necessary_upper_bound"]
    assert upper["paired_worker_jobs"] == upper["concurrency"] == 1 and upper["seconds_total"] == 1800
    references = [reference(path, role) for path, role in (
        (cas_path, "final114_release_CAS_not_activation_proof"),
        (manifest_path, "release_manifest_raw_bytes"),
        (pins_path, "eight_frozen_task_input_pins"),
        (bundle_path, "private_prepared_input_not_published"),
        (budget_path, "prior_ungranted_budget_proposal_not_authority"),
        (SOURCE / "frozen/research-spec.json", "frozen_73_event_spec"),
        (SOURCE / "frozen/schedule.json", "unchanged_event_schedule"),
        (PREPARED / "execution-semantics-adapter-v1.json", "explicit_new_execution_semantics_candidate"),
        (PREPARED / "market-identity-projection-v1.json", "declared_metadata_scope_limits"),
        (PREPARED / "provenance.json", "raw_to_derived_custody"),
        (PREPARED / "quality-successor-v3.json", "quality_only_no_economic_calculation"))]
    c = {"schema": "qf_paired_execution_v1", "engine_sha256": core_sha,
         "allocation_id": None, "allocation_sha256": None, "reopen_sha256": None,
         "max_executions": 1, "max_seconds": 1800, "concurrency": 1,
         "model_calls": 0, "external_paid": 0, "automatic_retry": False}
    inp = {"url": None, "sha256": pins["bundle_sha256"], "bytes": len(raw_bundle), "pins": pins}
    pairs = [contract["pair"] for contract in bundle["market"]["contracts"]]
    task = {"task_id": None, "task_type": "research_paired_calibration", "target_node": "local-01",
            "require_worker_version": "V1.1.23.114", "required_capabilities": ["research_paired_calibration_v1"],
            "params": {"paired_input": inp, "paired_execution_contract": c,
                "require_cashflow_worker_identity": identity, "research_semantic_sha256": pins["semantic_sha256"],
                "research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
                "deploy_forbidden": True, "external_fetch_forbidden": True,
                "candidate_stage": "discovery", "evidence_authority_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
                "independent_mechanism_increment": False, "timeout_seconds": 1800,
                "pair": pairs[0], "pairs": pairs,
                "fee": float(bundle["execution"]["fee_rate"]),
                "slippage_assumption": float(bundle["execution"]["base_slippage"])}}
    proposal = {"schema": "qf_paired_consumer_adoption_proposal_v1", "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
        "status": "NOT_REGISTERED", "enabled": False, "allocation": None, "reopen": None,
        "owner_allocation": None, "paired_governance": {"allocation": None, "reopen": None},
        "worker_identity": identity, "runtime_activation": "Reported by Main at 03:27 UTC; this off-production branch verifies final CAS, not a fresh target heartbeat",
        "research_identity": spec["semantic_identity"], "research_id": pins["research_id"],
        "research_semantic_sha256": pins["semantic_sha256"], "parent_lineage": pins["lineage_sha256"],
        "experiment_kind": "EVALUATOR_CALIBRATION", "event_count": 73,
        "fresh_reason_candidate": "Frozen same-event legacy versus corrected operator-sign comparison; not a new independent mechanism",
        "execution_semantics": bundle["execution"], "execution_delta": adapter["differences"],
        "cost_model_for_existing_program": {"fee_per_side": task["params"]["fee"],
                                           "slippage_per_side": task["params"]["slippage_assumption"]},
        "budget_requested_not_granted": {"jobs": 1, "seconds": 1800, "concurrency": 1,
            "model_calls": 0, "external_paid": 0, "automatic_retry": False, "real_funds": False,
            "max_result_bytes": 16777216, "prior_proposed_max_result_bytes": upper["maximum_result_bytes"],
            "output_bound_reason": "Narrowed to existing Worker/Hub structured evidence limit; no economic rule changed"},
        "task_template_not_admissible": task,
        "required_conditions": [
            {"id": "OWNER_ALLOCATION", "satisfied": False, "needs": "Actual scoped Owner source and existing controlled registration; concrete allocation/task ID, one job, <=1800s, no models/paid calls/retry; no reuse or refund of settled v10"},
            {"id": "LEGAL_REOPEN", "satisfied": False, "needs": "Existing lawful governance source binds observed parent, same frozen semantic identity and 73 events, fresh calibration reason, explicit (entry,exit] funding and theoretical non-native representation; no independent-mechanism increment"},
            {"id": "METADATA_SCOPE", "satisfied": False, "needs": "Legitimate research review of retained BNB as-of snapshot and BTC/ETH precision UNKNOWN; no exchange-executable fill or historical account-fee claim"},
            {"id": "PUBLICATION_DECISION", "satisfied": False, "needs": "Keep bundle private and URL null. Existing /api/research-artifact route is unauthenticated: explicit suitable data/spec distribution decision needed before placing bundle there. No new proxy or source fetch"},
            {"id": "FROZEN_IDENTITY_GRAMMAR", "satisfied": False, "needs": "Frozen semantic identity lacks cost_model but generic validate_program requires it. Do not add a key or rehash. Minimal candidate: paired branch validates existing program.cost_model plus cost_spec pin, legacy FT unchanged; then normal program validation must pass"},
            {"id": "FINAL_INTAKE", "satisfied": False, "needs": "Fresh canonical one-shot dedup and existing worker gate at activation; use normal controller.build_task and atomic safe_task_ingestion only after above receipts, no standalone writer"}],
        "historical_semantics": "Original native inclusive boundary bytes remain; (entry,exit] is an explicit pending governance delta, not a silently revised old experiment",
        "references": references, "new_economic_result": False, "new_publication": False,
        "next_receiver": "Main Builder -> existing lawful allocation/REOPEN registration and single program observer"}
    sys.path.insert(0, str(HUB))
    import paired_research_contract as gate
    try:
        gate.contract(task)
    except (ValueError, KeyError, TypeError) as exc:
        blocked = {"admission_refused": True, "reason": str(exc)}
    else:
        raise AssertionError("Inert proposal must not be admissible")
    assert "cost_model" not in proposal["research_identity"]
    saved = save("proposal.json", proposal)
    saved_test = save("checks.json", {"status": "PASS_INERT_IDENTITY_BINDINGS", "final_114_CAS_verified": True,
        "eight_pins_verified": True, "actual_spec_events": 73, "semantic_identity_unchanged": True,
        "cashflows_calculated": False, "network_or_distribution": False, "authority": "NOT_GRANTED",
        "refusal": blocked, "known_grammar_gap": "FROZEN_IDENTITY_GRAMMAR"})
    output = save("manifest.json", {"schema": "qf_paired_inert_proposal_manifest_v1",
        "status": "NOT_REGISTERED", "files": [saved, saved_test, reference(Path(__file__), "proposal_builder"),
        reference(HERE / "ADOPTION.md", "bounded_existing_control_path_procedure")],
        "parent_delivery": reference(HUB / "STAGED-DELIVERY-R2.json", "unchanged_hub_staged_delivery"),
        "allocation": None, "reopen": None, "economic_execution": False, "publication": False})
    print(json.dumps(output))


if __name__ == "__main__":
    main()
