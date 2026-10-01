"""Consume pinned finite decisions without issuing another decision.

Builder entry only; no CLI, scheduler, model, task, service or ledger writer.
The existing supply registry, locks, frozen publication and CAS remain owners.
Native decisions are never rewritten to impersonate an older decision schema.
Legacy 06 defaults are unchanged; the explicit 07 consumer has separate pins.
"""
import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

from research_development_supply_contract import (
    QUIESCENT, digest, encoded, sha, timestamp, validate_policy,
)
from research_development_material_reopen import json_reference, read_reference

DECISION_SHA = "3c17eb98e2ab8bdab32221a29096816092b7f9a0fa70ebc89dbbe29df68f7132"
RECEIVING_SHA = "46f1a514a238e7671e4f743c926008d4471cb2a01fb18362200d4f6be312a1ea"
BASELINE_GOVERNANCE_SHA = "6a8b3fdaf63cf6a2ff5523ae0593756b4a07739264453b0fe35af34ab43b26e6"
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
POLICY_ID = "economic-loop-c01-governed-successor-06"
DIRECTORY = Path("11_packages/research_supply") / POLICY_ID
POLICY_PATH = DIRECTORY / "policy.json"
INTENT_PATH = DIRECTORY / "registration-intent.json"
RECEIPT_PATH = DIRECTORY / "publication.json"
REGISTRY = Path("09_configs/research_programs_v1.json")
SCHEMA = "operational_successor_registration_v1"
MATERIAL_PINS = {
    "research_material_projection.py": "b310feb198db21aa0e190acae63f5590f6c12e7d5a884ef8604beb9d2ba6cdb1",
    "research_development_supply_contract.py": "1f2a2102b4278cf9caf7bde0364af9d9938872e6f8f745e410db0bc996d9e425",
    "research_development_supply.py": "2f3d49381175608017265cdea7eb302de0b1faf73abc097ba61bc9fc1b946043",
    "research_development_governance.py": "064539c525ac9a6202b993e09844dac439d86190641ba84a0590e1247370ea7c",
}


def require(ok, reason):
    if not ok:
        raise ValueError("operational_allocation:" + reason)


def decode(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "duplicate_json_key")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "nonfinite_json"))


def reference(root, path):
    path = Path(path)
    require(path.is_relative_to(root) and path.resolve() == path
            and path.is_file() and path.stat().st_size <= 16777216, "reference_file")
    return {"path": str(path.relative_to(root)), "sha256": sha(path.read_bytes())}


def at_reference(root, path):
    ref = reference(root, root / path)
    read_reference(root, ref)
    return ref


def original_decision(root, decision_ref, receiving_ref):
    require(decision_ref.get("sha256") == DECISION_SHA, "original_decision_pin")
    require(receiving_ref.get("sha256") == RECEIVING_SHA, "original_receiving_pin")
    native = decode(read_reference(root, decision_ref))
    receiving = decode(read_reference(root, receiving_ref))
    require(native["schema_version"] == "qf_operational_governance_decision_v1"
            and receiving["schema_version"] == "qf_operational_governance_receiving_v1"
            and native["role"] == receiving["role"] == "OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR"
            and native["mission"] == receiving["mission"] == MISSION
            and native["continues"]["session_id"] == receiving["continuation_of"]["session_id"],
            "native_provenance")
    # These are source custody checks, not a signature or independent acceptance.
    for row in receiving["received_inputs"]:
        if "sha256" in row:
            raw = read_reference(root, {k: row[k] for k in ("path", "sha256")})
            require(len(raw) == row["bytes"], "intake_source_size")
    return native


def operational_limits(native, registered_at, *, allocation_key="successor_allocation_proposal"):
    """A consumer view, not a fabricated parent/Hermes decision artifact."""
    q = native[allocation_key]["quantities"]
    child, total = q["per_child"], q["totals"]
    expected = {"max_proposals": 2, "max_evaluations": 1, "max_model_calls": 2,
                "max_model_seconds_per_call": 300, "max_economic_runs": 1,
                "max_task_seconds_per_run": 1800, "combined_reserved_worker_seconds": 2400}
    require(q["max_children"] == 1 and type(q["max_children"]) is int
            and child == expected and all(type(v) is int for v in child.values()), "fixed_child_caps")
    require(all(type(total.get(k)) is int and total[k] == n for k, n in {
        "max_proposals": 2, "max_model_calls": 2, "max_economic_runs": 1,
        "max_total_worker_seconds": 2400, "concurrency": 1}.items()), "fixed_total_caps")
    start = timestamp(registered_at)
    require(start >= timestamp(native["at_utc"]), "registration_before_decision")
    return dict(max_children=q["max_children"], max_proposals=total["max_proposals"],
                max_model_calls=total["max_model_calls"], max_economic_runs=total["max_economic_runs"],
                max_model_seconds=child["max_model_seconds_per_call"],
                max_task_seconds=child["max_task_seconds_per_run"],
                max_total_worker_seconds=total["max_total_worker_seconds"], concurrency=total["concurrency"],
                max_output_tokens_per_call=8192, not_before=start.isoformat(),
                expires_at=(start + timedelta(hours=144)).isoformat())


def canonical_floor(root):
    """Read the canonical outbox, never copy successor-05's historical floor."""
    path = root / "14_ledgers/v8_canonical_core.sqlite3"
    require(path.is_file() and path.resolve() == path, "canonical_database")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        row = db.execute("SELECT MAX(commit_seq) FROM outbox").fetchone()
        require(row and type(row[0]) is int and row[0] >= 0, "canonical_floor_unavailable")
        return row[0]
    finally:
        db.close()


def sources(root, bindings, native):
    p = native["successor_allocation_proposal"]
    cited = native["evidence_used"]["cited_values_not_recomputed"]
    require(bindings["owner_source"]["sha256"] == cited["owner_received_sha256"], "owner_source_pin")
    read_reference(root, bindings["owner_source"])
    prior = json_reference(root, bindings["predecessor_policy"])
    require(bindings["predecessor_policy"]["sha256"] == cited["successor05_policy_sha256"]
            and prior["policy_id"] == native["facts"]["F4_successor05_line"]["policy_id"], "predecessor_pin")
    require(prior["owner_contract"] == MISSION and prior["batch_id"] == native["batch"]
            and prior["continuation"] == native["continuation"], "same_mission")
    for key in ("mission_source", "sop_source", "template"):
        read_reference(root, prior[key])
    require(bindings["predecessor_envelope"]["sha256"] == cited["r10_parent_envelope_sha256"],
            "predecessor_envelope_pin")
    old = json_reference(root, bindings["predecessor_envelope"])
    require(old["delegation_id"] == native["facts"]["F1_r10_envelope"]["delegation_id"], "old_envelope_identity")
    require(bindings["blocker_record"]["path"] == native["facts"]["F4_successor05_line"]["blocker_record"]["path"],
            "blocker_path")
    blocker = json_reference(root, bindings["blocker_record"])
    require(blocker["updated_at"] == "2026-09-24T08:52:32.858078+00:00", "blocker_content_identity")
    require(p["policy_id_proposed"] == POLICY_ID, "successor_identity")
    settlements = bindings["settlement_references"]
    require(isinstance(settlements, list) and settlements, "settlement_sources_required")
    for ref in settlements:
        read_reference(root, ref)
    return prior, old


def same_line(policy, native):
    return (policy.get("owner_contract") == MISSION
            and policy.get("batch_id") == native["batch"]
            and policy.get("continuation") == native["continuation"])


def inventory(root, native, now, target=None, *, consumer=None):
    """Inspect retained files, including disabled pointers and consumed aliases."""
    c = consumer or sys.modules[__name__]
    exhausted = c.exhausted_reference(root, native) if consumer else None
    from research_development_supply import rounds_at
    policies = sorted((root / "11_packages/research_supply").glob("*/policy.json"))
    envelopes = sorted((root / "04_reports" / MISSION).glob("**/envelope.json"))
    require(len(policies) <= 128 and len(envelopes) <= 128, "inventory_bound")
    refs, accounting = [], []
    for path in policies:
        ref = at_reference(root, path.relative_to(root))
        policy = json_reference(root, ref)
        if path == root / c.POLICY_PATH and target is not None:
            require(ref == target, "target_policy_conflict")
            continue
        require(policy.get("policy_id") != c.POLICY_ID, "decision_alias_replay")
        authority = policy.get("operational_allocation") or {}
        require(authority.get("decision", {}).get("sha256") != c.DECISION_SHA, "decision_already_consumed")
        if not same_line(policy, native):
            continue
        require(ref == exhausted or timestamp(policy["expires_at"]) <= now, "other_nonexpired_allocation")
        rows = rounds_at(root, policy)
        require(all(row["sequence"] == i + 1 and row.get("decision", {}).get("status") in
                    {"PROGRAM_PUBLISHED", "PROPOSAL_REJECTED", "HONEST_ABSTAIN", "EXECUTION_FAILURE"}
                    for i, row in enumerate(rows)), "unsettled_old_request")
        saved = [ref]
        for row in rows:
            for path in sorted(row["directory"].rglob("*")):
                if path.is_file():
                    saved.append(at_reference(root, path.relative_to(root)))
        require(len(saved) <= 512, "history_artifact_bound")
        refs.extend(saved)
        accounting.append({"policy": ref, "proposals_reserved": len(rows),
                           "programs_published": sum(r["decision"]["status"] == "PROGRAM_PUBLISHED" for r in rows),
                           "reservation_ceiling": copy.deepcopy(policy["resource_bound"]),
                           "actual_wire_usage": "RETAINED_IN_SOURCE_NOT_REDERIVED",
                           "source_references": saved[1:]})
    for path in envelopes:
        ref = at_reference(root, path.relative_to(root))
        value = json_reference(root, ref)
        require(value.get("governance_decision", {}).get("sha256") != c.DECISION_SHA,
                "decision_already_consumed_by_parent")
        if not str(value.get("delegation_id", "")).startswith("economic-loop-c01-"):
            continue
        require(timestamp(value["expires_at"]) <= now, "other_nonexpired_envelope")
        refs.append(ref)
    if consumer:
        require(exhausted in refs, "omitted_exhausted_predecessor")
        native = c.inventory_basis(root, native)
    old_ref = {"path": native["facts"]["F1_r10_envelope"]["path"],
               "sha256": native["evidence_used"]["cited_values_not_recomputed"]["r10_parent_envelope_sha256"]}
    old = json_reference(root, old_ref)
    from research_development_governance import make_bound_child
    base = json_reference(root, old["base_policy"])
    history = list(old["history_policies"])
    require(all(ref in refs for ref in history), "omitted_pre_parent_history")
    for index in range(1, old["max_children"] + 1):
        path = Path("11_packages/research_supply") / (old["delegation_id"] + "-child-" + str(index).zfill(2)) / "policy.json"
        ref = at_reference(root, path)
        child = json_reference(root, ref)
        migration = child.get("delegated_allocation", {}).get("worker_binding_migration")
        require(child == make_bound_child(root, old, base, old_ref, index, history, migration)
                and ref in refs, "old_child_reservation_changed")
        history.append(ref)
    # Standalone successors are outside the parent's child-prefix chain. Require
    # all intervening allocations, not just the last selected pointer.
    predecessor_id = native["facts"]["F4_successor05_line"]["policy_id"]
    prefix, number = predecessor_id.rsplit("-", 1)
    for index in range(1, int(number) + 1):
        path = Path("11_packages/research_supply") / (prefix + "-" + str(index).zfill(2)) / "policy.json"
        require(at_reference(root, path) in refs, "omitted_standalone_history")
    require(len(refs) <= 4096, "inventory_artifact_bound")
    return {"source_references": refs, "policy_accounting": accounting,
            "no_refund": True, "no_refill": True, "no_old_ticket_revival": True}


def material_ready(root, bindings, policy, *, consumer=None):
    import research_material_projection as projection
    import research_development_supply_contract as contract
    from research_development_governance import desired_worker_identity
    c = consumer or sys.modules[__name__]
    pins = c.material_pins(root, bindings, policy) if consumer else MATERIAL_PINS
    for name, pin in pins.items():
        read_reference(root, {"path": "10_scripts/" + name, "sha256": pin})
    for mod in (projection, contract):
        require(sha(Path(mod.__file__).read_bytes()) == pins[Path(mod.__file__).name],
                "loaded_material_source_identity")
    require(policy["worker_identity"] == desired_worker_identity(root), "worker_identity_changed")
    material = bindings["material"]
    # Main supplies real engineering qualification artifacts. Hash custody alone
    # is not acceptance; the native verifier below must also recompute the data.
    require(isinstance(material["qualification_references"], list)
            and material["qualification_references"], "material_qualification_required")
    for ref in material["qualification_references"]:
        read_reference(root, ref)
    spec = json_reference(root, material["specification_reference"])
    supplied = json_reference(root, material["projection_reference"])
    require(spec["authority_reference"] == policy["mission_source"], "material_authority")
    require(spec["contract"] == projection.FEATURE_CONTRACT and spec["feature_bindings"], "feature_unlock_required")
    refs = material["source_inputs"]
    require(set(refs) == {"bundle", "manifest", "task"}, "material_source_set")
    template = json_reference(root, policy["template"])
    require(refs["bundle"] == template["market_input"], "material_template_scope")
    value = projection.verify_material_projection(supplied, *(read_reference(root, refs[k])
        for k in ("bundle", "manifest", "task")), spec)
    require(value["market"]["pair"] == policy["asset"] and value["sample_class"] == policy["sample_class"],
            "material_scope")
    scope = value["feature_scope"]
    names = scope.get("informative", []) + scope.get("sidecars", [])
    require(names and value["feature_materials"], "empty_feature_unlock")
    guidance = contract.typed_dsl_guidance_v2(scope)
    require(all(name in guidance for name in names), "guidance_missing_features")
    return dict(schema_version="research_supply_initial_material_v1",
                policy_reference={"path": str(c.POLICY_PATH), "sha256": sha(encoded(policy))},
                policy_sha256=digest(policy), authority_reference=policy["mission_source"],
                expires_at=policy["expires_at"], material_role="REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION",
                source_inputs=refs, specification_reference=material["specification_reference"],
                projection_reference=material["projection_reference"],
                material_fingerprint=projection.material_fingerprint(value))


def policy_view(root, bindings, registered_at, floor, history_sha256):
    native = original_decision(root, bindings["decision"], bindings["receiving"])
    limits = operational_limits(native, registered_at)
    prior, old = sources(root, bindings, native)
    require(timestamp(prior["expires_at"]) <= timestamp(registered_at)
            and timestamp(old["expires_at"]) <= timestamp(registered_at), "old_authority_not_terminal")
    policy = copy.deepcopy(prior)
    require("delegated_allocation" not in policy and "same_contract_repair" not in policy, "standalone_predecessor_only")
    finite = native["successor_allocation_proposal"]["quantities"]["inherited_finite_limits"]
    require(all(policy[k] == finite[k] for k in ("asset", "research_only", "sample_class", "risk_limits")),
            "inherited_scope_changed")
    profile = policy["research_profile"]
    require(profile["contract"] == "qf_research_only_profile_v122"
            and profile["completion_policy"]["contract"] == "qf_structured_completion_v130"
            and all(profile["policy"][k] == v for k, v in {
                "max_requests": 1, "max_tokens": 8192, "retries": 0, "timeout_seconds": 240, "tools": []}.items()),
            "inherited_transport_bounds")
    policy.update(policy_id=POLICY_ID, enabled=True, not_before=limits["not_before"], expires_at=limits["expires_at"],
                  canonical_floor=floor, allocation_basis="ORIGINAL_OPERATIONAL_SUCCESSOR06_DECISION; no new decision; no old charges changed")
    policy["budget"] = dict(max_proposals=2, max_economic_executions=1, max_model_seconds=300,
                            max_task_seconds=1800, max_concurrent_executions=1)
    policy["resource_bound"]["maximum_reserved_worker_seconds"] = limits["max_total_worker_seconds"]
    policy["operational_allocation"] = dict(schema_version=SCHEMA, decision=bindings["decision"],
        receiving=bindings["receiving"], owner_source=bindings["owner_source"],
        predecessor_policy=bindings["predecessor_policy"], predecessor_envelope=bindings["predecessor_envelope"],
        blocker_record=bindings["blocker_record"], registered_at=limits["not_before"],
        registration_inputs_sha256=digest(bindings), history_sha256=history_sha256,
        envelope_id=native["successor_allocation_proposal"]["envelope_id_proposed"],
        max_children=limits["max_children"], max_model_calls=limits["max_model_calls"],
        no_refund=True, no_refill=True, no_carryover=True)
    validate_policy(policy, timestamp(registered_at))
    return native, policy, old


def prepare_registration(root, bindings, now, *, consumer=None):
    """Pure preflight; caller must hold the existing supply and admission locks."""
    c = consumer or sys.modules[__name__]
    from research_program_controller import program_runtime
    before = (root / REGISTRY).read_bytes()
    registry = decode(before)
    predecessor = {k: registry["development_supply"][k] for k in ("path", "sha256")}
    require(predecessor == bindings["predecessor_policy"], "current_predecessor_changed")
    gate = registry.get("development_governance") or {}
    require({k: gate.get(k) for k in ("path", "sha256")} == bindings["predecessor_envelope"],
            "current_parent_pointer_changed")
    require(not (root / c.INTENT_PATH).exists() and not (root / c.POLICY_PATH).exists(), "existing_registration_use_recovery")
    require(registry["development_supply"].get("enabled") is True, "predecessor_disabled")
    active = [r for r in registry["programs"] if r.get("enabled") is True]
    require(len(active) == 1, "program_owner_ambiguous")
    program = json_reference(root, {k: active[0][k] for k in ("path", "sha256")})
    selection, _ = program_runtime(program, root)
    require(selection["status"] in QUIESCENT, "program_not_terminal")
    floor = canonical_floor(root)
    native = c.original_decision(root, bindings["decision"], bindings["receiving"])
    accounting = c.inventory(root, native, now)
    native, policy, old = c.policy_view(root, bindings, now.isoformat(), floor, digest(accounting))
    require(bindings["predecessor_policy"] in accounting["source_references"]
            and bindings["predecessor_envelope"] in accounting["source_references"], "incomplete_inventory")
    material = c.material_ready(root, bindings, policy)
    policy_ref = material["policy_reference"]
    material_ref = {"path": str(c.DIRECTORY / "initial-material.json"), "sha256": sha(encoded(material))}
    after = copy.deepcopy(registry)
    after["development_supply"] = dict(enabled=True, **policy_ref, initial_material=material_ref)
    # Leave the old parent, old programs and every ledger untouched. Its existing
    # belongs guard correctly ignores this separately allocated standalone policy.
    return dict(schema_version=c.SCHEMA, registered_at=policy["not_before"], bindings=copy.deepcopy(bindings),
                policy=policy, initial_material=material, policy_reference=policy_ref,
                initial_material_reference=material_ref, registry_before=before.decode(),
                registry_after=encoded(after).decode(), history=accounting,
                predecessor_reserved=dict(caps=old["caps"], old_charges=old["old_charges"],
                                          old_reserved_worker_seconds=old["old_reserved_worker_seconds"]),
                program_selection=selection, canonical_floor=floor,
                status="REGISTRATION_INTENT_NOT_ACCEPTANCE", economic_evidence=False)


def validate_plan(root, plan, *, now=None, live=False, consumer=None):
    c = consumer or sys.modules[__name__]
    require(plan["schema_version"] == c.SCHEMA, "registration_schema")
    native, expected, old = c.policy_view(root, plan["bindings"], plan["registered_at"], plan["canonical_floor"], digest(plan["history"]))
    require(plan["policy"] == expected and type(plan["canonical_floor"]) is int, "registered_policy_changed")
    require(plan["predecessor_reserved"] == dict(caps=old["caps"], old_charges=old["old_charges"],
            old_reserved_worker_seconds=old["old_reserved_worker_seconds"]), "old_reservations_changed")
    expected_ref = {"path": str(c.POLICY_PATH), "sha256": sha(encoded(expected))}
    require(plan["policy_reference"] == expected_ref, "policy_reference_changed")
    descriptor = plan["initial_material"]
    require(descriptor["policy_reference"] == expected_ref and descriptor["policy_sha256"] == digest(expected),
            "descriptor_policy_changed")
    require(plan["initial_material_reference"] == {
        "path": str(c.DIRECTORY / "initial-material.json"), "sha256": sha(encoded(descriptor))}, "descriptor_reference_changed")
    before = decode(plan["registry_before"])
    after = copy.deepcopy(before)
    require({k: before["development_supply"][k] for k in ("path", "sha256")} == plan["bindings"]["predecessor_policy"],
            "intent_predecessor_changed")
    after["development_supply"] = dict(enabled=True, **expected_ref, initial_material=plan["initial_material_reference"])
    require(plan["registry_after"] == encoded(after).decode(), "unrelated_registry_mutation")
    for ref in plan["history"]["source_references"]:
        read_reference(root, ref)
    if live:
        from research_program_controller import program_runtime
        require(now is not None and timestamp(expected["not_before"]) <= now < timestamp(expected["expires_at"]), "expired")
        require(plan["canonical_floor"] == canonical_floor(root), "canonical_floor_changed")
        require(plan["history"] == c.inventory(root, native, timestamp(plan["registered_at"]), expected_ref), "history_changed")
        require(descriptor == c.material_ready(root, plan["bindings"], expected), "material_changed")
        registry = decode(plan["registry_before"])
        active = [r for r in registry["programs"] if r.get("enabled") is True]
        require(len(active) == 1, "program_owner_ambiguous")
        selection, _ = program_runtime(json_reference(root, {k: active[0][k] for k in ("path", "sha256")}), root)
        require(selection["status"] in QUIESCENT, "program_not_terminal")
    return expected


def receipt_for(plan):
    return dict(schema_version=SCHEMA, status="REGISTERED_READ_BACK_NOT_ACCEPTANCE",
                intent_sha256=sha(encoded(plan)), policy=plan["policy_reference"],
                initial_material=plan["initial_material_reference"],
                decision=plan["bindings"]["decision"], receiving=plan["bindings"]["receiving"],
                registry_before_sha256=sha(plan["registry_before"].encode()),
                registry_after_sha256=sha(plan["registry_after"].encode()),
                registered_at=plan["registered_at"], expires_at=plan["policy"]["expires_at"],
                reserved_worker_seconds=2400, proposals=2, model_calls=2, economic_runs=1,
                actual_wire_usage="NOT_ASSERTED_BY_REGISTRATION", acceptance=False,
                next_consumer="existing observer_candidate_bridge -> local-01 harness")


def finish_readback(root, plan, *, consumer=None):
    c = consumer or sys.modules[__name__]
    from research_development_supply import frozen
    from research_development_material_reopen import initial_material
    require((root / REGISTRY).read_bytes() == plan["registry_after"].encode(), "registration_readback_registry")
    for ref in (plan["policy_reference"], plan["initial_material_reference"]):
        read_reference(root, ref)
    initial_material(root, plan["policy"], plan["initial_material_reference"])
    receipt = c.receipt_for(plan)
    frozen(root / c.RECEIPT_PATH, encoded(receipt))
    require((root / c.RECEIPT_PATH).read_bytes() == encoded(receipt), "publication_readback")
    return receipt


def register_successor06(root, bindings, *, now=None):
    """Existing Builder integration entry; never invoke from the observer loop.

No process/service coordination is added here. Main must retain its maintenance
fence and load the patched consumers in fresh processes before registration.
"""
    return register_consumed_decision(root, bindings, now=now)


def register_consumed_decision(root, bindings, *, now=None, consumer=None):
    """Internal transaction engine; no generic decision authorization."""
    if consumer is not None:
        import research_development_successor07 as successor
        require(consumer is successor, "unsupported_finite_consumer")
    c = consumer or sys.modules[__name__]
    from research_development_supply import lock, frozen, replace_checked
    root = Path(root)
    require(root.is_absolute() and root.resolve() == root, "physical_root")
    for rel in (REGISTRY, c.DIRECTORY, "14_ledgers/.research_development_supply.lock",
                "14_ledgers/.research_program_admission.lock"):
        path = root / rel
        require(path.resolve() == path, "registration_symlink")
    with lock(root / "14_ledgers/.research_development_supply.lock"):
        with lock(root / "14_ledgers/.research_program_admission.lock"):
            now = now or datetime.now(timezone.utc)
            if (root / c.INTENT_PATH).exists():
                plan = decode(read_reference(root, at_reference(root, c.INTENT_PATH)))
                require(plan["bindings"] == bindings, "registration_replay_changed_inputs")
                c.validate_plan(root, plan)
                if (root / c.RECEIPT_PATH).exists():
                    receipt = decode(read_reference(root, at_reference(root, c.RECEIPT_PATH)))
                    require(receipt == c.receipt_for(plan), "registration_receipt_changed")
                    for ref in (plan["policy_reference"], plan["initial_material_reference"]):
                        read_reference(root, ref)
                    # Never re-enable a revoked/replaced pointer or re-date expiry.
                    return dict(receipt, replay=True, registry_mutated=False)
            else:
                plan = c.prepare_registration(root, bindings, now)
                frozen(root / c.INTENT_PATH, encoded(plan))
            raw = (root / REGISTRY).read_bytes()
            if raw == plan["registry_after"].encode():
                return c.finish_readback(root, plan)
            require(raw == plan["registry_before"].encode(), "registration_cas_conflict")
            c.validate_plan(root, plan, now=now, live=True)
            frozen(root / c.POLICY_PATH, encoded(plan["policy"]))
            frozen(root / plan["initial_material_reference"]["path"], encoded(plan["initial_material"]))
            from research_development_material_reopen import initial_material
            initial_material(root, plan["policy"], plan["initial_material_reference"])
            c.validate_plan(root, plan, now=now, live=True)
            replace_checked(root / REGISTRY, raw, plan["registry_after"].encode())
            return c.finish_readback(root, plan)


def verify_operational_policy(root, policy, registry, *, for_admission=True, consumer=None):
    """Mandatory for successor-06 even if someone strips its optional-looking key."""
    if consumer is None and (
            str(policy.get("policy_id", "")).startswith("economic-loop-c01-finite-")
            or "finite_allocation" in policy or "consumer_version" in policy
            or "material_contract" in policy):
        from research_development_finite_allocation import verify_policy
        return verify_policy(root, policy, registry, for_admission=for_admission)
    c = consumer or sys.modules[__name__]
    if consumer is None and policy.get("policy_id") == "economic-loop-c01-governed-successor-07":
        import research_development_successor07 as successor
        return successor.verify_operational_policy(root, policy, registry, for_admission=for_admission)
    if policy.get("policy_id") != c.POLICY_ID and "operational_allocation" not in policy:
        return
    require(policy.get("policy_id") == c.POLICY_ID, "unsupported_operational_policy")
    plan = decode(read_reference(root, at_reference(root, c.INTENT_PATH)))
    require(policy == c.validate_plan(root, plan), "registered_policy_identity")
    receipt = decode(read_reference(root, at_reference(root, c.RECEIPT_PATH)))
    require(receipt == c.receipt_for(plan), "registration_readback_required")
    for ref in (plan["policy_reference"], plan["initial_material_reference"]):
        read_reference(root, ref)
    if for_admission:
        from research_development_material_reopen import initial_material, admission_authority
        current = registry.get("development_supply") or {}
        require(current.get("enabled") is True
                and {k: current.get(k) for k in ("path", "sha256")} == plan["policy_reference"]
                and current.get("initial_material") == plan["initial_material_reference"], "registration_revoked")
        validate_policy(policy, datetime.now(timezone.utc))
        c.material_ready(root, plan["bindings"], policy)
        proof = initial_material(root, policy, current["initial_material"])
        admission_authority(registry, proof["context"])
