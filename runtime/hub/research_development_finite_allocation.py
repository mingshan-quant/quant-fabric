"""Consume a signed, exclusive finite reservation; never mint authority.

Builder-only registration uses the existing locks/CAS. Observer/admission use
verify_policy. No CLI, network, signer, model, dispatcher, or history scan.
"""
import copy
from datetime import datetime, timezone
import importlib
from pathlib import Path
import re

import research_development_operational_allocation as legacy
import research_supply_versions as versions
from research_development_supply_contract import (
    QUIESCENT, digest, encoded, sha, timestamp, validate_policy,
)
from research_development_material_reopen import read_reference

SCHEMA = "research_finite_allocation_v1"
DECISION_SCHEMA = "hermes_versioned_finite_decision_v1"
RESOURCE_SCHEMA = "hermes_exclusive_finite_resource_v1"
QUALIFICATION_SCHEMA = "versioned_finite_registration_qualification_v1"
PREFIX = "economic-loop-c01-finite-"
MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
BATCH = "g1g2-ascent-20260926"
ROLE = "OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR"
REGISTRY = Path("09_configs/research_programs_v1.json")
REQUIRED_SOURCES = frozenset(versions.CURRENT_SOURCES) | {
    "canonical_delivery_registry.py", "active_root_contract.py",
    "research_program_controller.py", "research_development_publication.py",
}
TERMINALS = {"PROPOSAL_REJECTED", "HONEST_ABSTAIN", "EXECUTION_FAILURE",
             "PROGRAM_PUBLISHED", "PROPOSAL_VALIDATED_NO_EXECUTION"}


def require(ok, reason):
    if not ok:
        raise ValueError("finite_allocation:" + reason)


def object_ref(root, ref):
    value = legacy.decode(read_reference(root, ref))
    require(isinstance(value, dict), "reference_object")
    return value


def physical(root, rel):
    root = Path(root)
    path = root / rel
    require(root.is_absolute() and root.resolve() == root and root.is_dir()
            and path.is_relative_to(root) and ".." not in path.parts
            and path.resolve() == path, "physical_path")
    return path


def directory(policy):
    name = policy.get("policy_id", "")
    require(isinstance(name, str) and re.fullmatch(PREFIX + r"[A-Za-z0-9][A-Za-z0-9_.-]{0,40}", name),
            "new_policy_identity")
    return Path("11_packages/research_supply") / name


def reference(rel, value):
    return {"path": str(rel), "sha256": sha(encoded(value))}


def old07(root):
    # Consume qualified custody only. Never rerun the original-root replay.
    policy, _ = versions.settled07_records(root)
    versions.verify_terminal_custody(root, policy)
    return {"path": versions.POLICY_PATH, "sha256": versions.POLICY_SHA}


def read_decision(root, bindings):
    require(set(bindings) == {"decision", "receiving", "qualification"}, "binding_fields")
    native = object_ref(root, bindings["decision"])
    require(set(native) == {"schema_version", "role", "mission", "batch", "decision_id",
            "at_utc", "verdict", "policy", "predecessor_policy", "resource_evidence",
            "registry_before_sha256", "material", "no_refund", "no_refill", "no_carryover"},
            "decision_fields")
    require(native["schema_version"] == DECISION_SCHEMA and native["role"] == ROLE
            and native["mission"] == MISSION and native["batch"] == BATCH
            and native["verdict"] == "ALLOCATE_EXCLUSIVE_FINITE_RESEARCH"
            and all(native[k] is True for k in ("no_refund", "no_refill", "no_carryover")),
            "decision_authority_scope")
    require(isinstance(native["decision_id"], str) and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,80}", native["decision_id"]),
            "decision_identity")
    receiving = object_ref(root, bindings["receiving"])
    require(receiving == {"schema_version": "hermes_versioned_finite_receiving_v1",
            "mission": MISSION, "batch": BATCH, "decision": bindings["decision"],
            "status": "RECEIVED_NOT_ACCEPTANCE"}, "receiving_identity")
    policy = native["policy"]
    directory(policy)
    require(policy.get("owner_contract") == MISSION and policy.get("batch_id") == BATCH
            and not ({"operational_allocation", "delegated_allocation", "same_contract_repair"} & set(policy)),
            "standalone_policy_scope")
    require(all(k in policy for k in ("proposal_interface", "material_contract", "consumer_version")),
            "version_bindings_required")
    predecessor = native["predecessor_policy"]
    require(isinstance(predecessor, dict) and set(predecessor) == {"path", "sha256"}
            and isinstance(predecessor["sha256"], str)
            and re.fullmatch("[0-9a-f]{64}", predecessor["sha256"]), "predecessor_reference")
    if predecessor != {"path": versions.POLICY_PATH, "sha256": versions.POLICY_SHA}:
        prior = object_ref(root, predecessor)
        require(predecessor["path"] == str(directory(prior) / "policy.json")
                and prior.get("finite_allocation", {}).get("schema_version") == SCHEMA
                and prior["policy_id"] != policy["policy_id"], "finite_predecessor_identity")
    require(type(policy.get("canonical_floor")) is int and policy["canonical_floor"] >= 0,
            "canonical_floor")
    require(timestamp(native["at_utc"]) <= timestamp(policy["not_before"])
            < timestamp(policy["expires_at"]), "decision_window")
    validate_policy(policy, timestamp(policy["not_before"]))
    return native


def resource(root, native):
    policy = native["policy"]
    value = object_ref(root, native["resource_evidence"])
    require(set(value) == {"schema_version", "role", "mission", "batch", "resource_id",
            "decision_id", "policy_id", "owner_source", "not_before", "expires_at",
            "limits", "source_references", "exclusive", "no_refund", "no_refill",
            "no_carryover", "basis"}, "resource_fields")
    require(value["schema_version"] == RESOURCE_SCHEMA and value["role"] == ROLE
            and value["mission"] == MISSION and value["batch"] == BATCH
            and value["decision_id"] == native["decision_id"]
            and value["policy_id"] == policy["policy_id"]
            and value["owner_source"] == policy["mission_source"]
            and value["basis"] == "NEW_EXCLUSIVE_RESERVATION_NOT_PREDECESSOR_BALANCE"
            and all(value[k] is True for k in ("exclusive", "no_refund", "no_refill", "no_carryover")),
            "resource_authority")
    require(isinstance(value["resource_id"], str) and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,80}", value["resource_id"]),
            "resource_identity")
    require(policy.get("finite_allocation") == {"schema_version": SCHEMA,
            "decision_id": native["decision_id"], "resource_id": value["resource_id"]},
            "policy_allocation_binding")
    require(timestamp(value["not_before"]) <= timestamp(policy["not_before"])
            < timestamp(policy["expires_at"]) <= timestamp(value["expires_at"]),
            "resource_window")
    refs = value["source_references"]
    require(isinstance(refs, list) and 0 < len(refs) <= 32
            and len({r["path"] for r in refs}) == len(refs), "resource_evidence_bound")
    for ref in [value["owner_source"], *refs]:
        read_reference(root, ref)
    limits = value["limits"]
    require(set(limits) == {"max_proposals", "max_model_calls", "max_economic_executions",
            "max_model_seconds", "max_task_seconds", "max_concurrent_executions",
            "max_output_tokens_per_call", "maximum_reserved_worker_seconds"}
            and all(type(v) is int and v >= 0 for v in limits.values()), "numeric_resource_limits")
    budget = policy["budget"]
    require(all(budget[k] == limits[k] for k in budget)
            and set(budget) == {"max_proposals", "max_economic_executions", "max_model_seconds",
                               "max_task_seconds", "max_concurrent_executions"}
            and limits["max_model_calls"] == limits["max_proposals"], "resource_policy_caps")
    total = limits["max_model_calls"] * limits["max_model_seconds"]
    total += limits["max_economic_executions"] * limits["max_task_seconds"]
    require(total == limits["maximum_reserved_worker_seconds"]
            == policy["resource_bound"]["maximum_reserved_worker_seconds"], "reservation_arithmetic")
    profile = policy["research_profile"]["policy"]
    require(type(profile["max_requests"]) is int and profile["max_requests"] == 1
            and type(profile["retries"]) is int and profile["retries"] == 0
            and type(profile["max_tokens"]) is int
            and 0 < profile["max_tokens"] <= limits["max_output_tokens_per_call"]
            and type(profile["timeout_seconds"]) is int
            and 0 < profile["timeout_seconds"] <= limits["max_model_seconds"]
            and profile["tools"] == [], "bounded_transport")
    return value


def qualification(root, bindings, native, *, live):
    import research_proposal_interface as interface
    q = object_ref(root, bindings["qualification"])
    pins = q.get("source_pins", {})
    original_descriptor = versions.reference(root, native["policy"]["consumer_version"])
    historical_sources = {Path(row["path"]).name for row in original_descriptor["sources"]} | {
        "canonical_delivery_registry.py", "active_root_contract.py",
        "research_program_controller.py", "research_development_publication.py"}
    require(set(pins) == historical_sources and all(isinstance(v, str) and
            re.fullmatch("[0-9a-f]{64}", v) for v in pins.values()), "qualification_sources")
    require(all(pins.get(Path(row["path"]).name) == row["sha256"]
                for row in original_descriptor["sources"]), "historical_consumer_sources")
    expected = dict(schema_version=QUALIFICATION_SCHEMA, policy_id=native["policy"]["policy_id"],
        decision=bindings["decision"], receiving=bindings["receiving"],
        predecessor_policy=native["predecessor_policy"], material=native["material"],
        proposal_interface=native["policy"]["proposal_interface"], source_pins=pins,
        a1_qualification=q.get("a1_qualification"), adapter_qualification=q.get("adapter_qualification"))
    require(q == expected and q["a1_qualification"] != q["adapter_qualification"],
            "qualification_exact_binding")
    # This native verifier authenticates Hermes HMAC, manifest scope and the
    # original canonical Registry event. Hash custody alone never substitutes.
    require(interface.verify_registration_qualification(root, bindings["qualification"],
            expected=expected) == expected, "signed_qualification_required")
    import canonical_delivery_registry as registry
    require(Path(registry.ROOT) == Path(root), "signature_root_identity")
    if live:
        from research_supply_migration import resolve
        migration = resolve(root, native["policy"])
        if migration is not None:
            require(migration["original_source_pins"] == pins, "migration_original_qualification")
            pins = migration["replacement_source_pins"]
        require(set(pins) == REQUIRED_SOURCES, "live_qualification_sources")
        accepted = object_ref(root, q["adapter_qualification"])
        signature = object_ref(root, accepted["signature"])
        require(signature["active_root_sha256"] == registry.root_sha256(), "active_root_changed")
        for name, pin in pins.items():
            path = physical(root, "10_scripts/" + name)
            module = importlib.import_module(name[:-3])
            require(Path(module.__file__) == path and _LOADED_SOURCE_SHA[name] == pin
                    and sha(versions.raw_file(path)) == pin, "live_source_identity:" + name)
        versions.verify_current(root, native["policy"])
        from research_material_contract import verify_binding
        verify_binding(root, native["policy"])
    return pins


def material(root, native):
    # Reuse the real bounded projection validator, not a synthetic descriptor.
    class Consumer:
        POLICY_PATH = directory(native["policy"]) / "policy.json"

        @staticmethod
        def material_pins(root, bindings, policy):
            import research_proposal_interface as interface
            return {Path(r["path"]).name: r["sha256"]
                    for r in interface.interface_descriptor(root)["sources"]}
    return legacy.material_ready(root, {"material": native["material"]},
                                 native["policy"], consumer=Consumer)


def read_registry(root):
    return versions.raw_file(physical(root, REGISTRY), limit=16777216)


def quiescent(root, before):
    from research_program_controller import program_runtime
    active = [r for r in before["programs"] if r.get("enabled") is True]
    require(len(active) == 1, "program_owner")
    program = object_ref(root, {k: active[0][k] for k in ("path", "sha256")})
    state, _ = program_runtime(program, root)
    require(state["status"] in QUIESCENT, "program_not_quiescent")


def settled_predecessor(root, ref, registry):
    """Exact current registered predecessor; no recursive lineage/history scan."""
    pointer = registry.get("development_supply") or {}
    require(pointer.get("enabled") is True
            and {k: pointer.get(k) for k in ("path", "sha256")} == ref, "current_predecessor")
    if ref == old07(root):
        return
    policy = object_ref(root, ref)
    base = directory(policy)
    require(ref["path"] == str(base / "policy.json"), "finite_predecessor_identity")
    # Historical authentication intentionally survives expiry and code upgrades.
    # It validates this registration and spent claims, not a new admission.
    verify_policy(root, policy, registry, for_admission=False)
    plan = legacy.decode(versions.raw_file(physical(root, base / "registration-intent.json"), limit=16777216))
    require(pointer.get("initial_material") == plan["initial_material_reference"], "predecessor_material_pointer")
    from research_development_supply import rounds_at, validate_request, canonical_request, received_proposal, visible_publication_for_recovery
    rows = rounds_at(root, policy)
    require(len(rows) <= policy["budget"]["max_proposals"], "predecessor_proposal_cap")
    published = 0
    for i, row in enumerate(rows, 1):
        folder, request, decision = row["directory"], row["request"], row.get("decision") or {}
        original_folder = physical(root, base / "requests" / str(i).zfill(3))
        require(row["sequence"] == i and decision.get("status") in TERMINALS,
                "predecessor_unsettled_request")
        validate_request(request["task"], root, for_admission=False, allow_resolved=True)
        received = received_proposal(root, request,
            canonical_request(root, request["task"]["task_id"], policy["canonical_floor"]))
        if folder != original_folder:
            from research_proposal_layout_resume import qualification as layout_qualification, model_for_round
            qualified = layout_qualification(root, policy)
            require(qualified is not None, "predecessor_correction_qualification")
            layout_ref, layout = qualified
            require(folder == original_folder / "corrections/layout-v1" / layout_ref["sha256"]
                    and row.get("correction_origin") == layout["original_decision"],
                    "predecessor_correction_identity")
            # The original reader verifies the signed scope, same request and
            # authenticated result, then binds the exact persisted derivation.
            received = model_for_round(root, policy, request, received, folder)
        else:
            require("correction_origin" not in row, "predecessor_unexpected_correction_origin")
        observed_reference = dict(received.get("reference") or {})
        if (decision.get("status") == "EXECUTION_FAILURE"
                and observed_reference.get("abstention_proof", {}).get("contract") == "verified_null_execution_abstention_v1"):
            observed_reference.pop("abstention_proof")
        require(received["status"] in {"RECEIVED", "HONEST_ABSTAIN", "PROPOSAL_REJECTED", "EXECUTION_FAILURE"}
                and decision.get("source_reference") == observed_reference
                and received.get("reference"), "predecessor_unsettled_custody")
        if decision["status"] == "PROGRAM_PUBLISHED":
            require((folder / "publication.json").is_file()
                    and visible_publication_for_recovery(root, folder, request), "predecessor_unsettled_publication")
            publication = legacy.decode(versions.raw_file(folder / "publication.json"))
            require(decision.get("program") == publication, "predecessor_publication_identity")
            from research_program_controller import program_runtime
            state, _ = program_runtime(object_ref(root, publication["program"]), root)
            require(state["status"] in QUIESCENT, "predecessor_program_not_quiescent")
            published += 1
        else:
            require(not any((folder / name).exists() for name in
                    ("publication.json", "publication-intent.json", "allocation.json")),
                    "predecessor_unsettled_publication")
    cap = policy["budget"]["max_economic_executions"]
    require(published <= cap, "predecessor_economic_cap")
    require(datetime.now(timezone.utc) >= timestamp(policy["expires_at"])
            or len(rows) == policy["budget"]["max_proposals"] or (cap > 0 and published == cap),
            "predecessor_not_exhausted_or_expired")


def make_plan(root, bindings, before_raw, registered_at, *, live):
    native = read_decision(root, bindings)
    limits = resource(root, native)
    qualification(root, bindings, native, live=live)
    old07(root)
    require(sha(before_raw) == native["registry_before_sha256"], "signed_registry_preimage")
    before = legacy.decode(before_raw)
    pointer = before.get("development_supply") or {}
    require(pointer.get("enabled") is True and
            {k: pointer.get(k) for k in ("path", "sha256")} == native["predecessor_policy"],
            "current_predecessor")
    policy = native["policy"]
    start = timestamp(registered_at)
    require(timestamp(policy["not_before"]) <= start < timestamp(policy["expires_at"]),
            "registration_time")
    if live:
        validate_policy(policy, datetime.now(timezone.utc))
        # A signed floor is an immutable lower watermark, not the global head.
        # canonical_request selects exact task identities on both sides of it.
        require(legacy.canonical_floor(root) >= policy["canonical_floor"], "canonical_floor_rollback")
        quiescent(root, before)
        settled_predecessor(root, native["predecessor_policy"], before)
    descriptor = material(root, native) if live else None
    return native, limits, before, descriptor


def plan_value(bindings, native, before_raw, descriptor, registered_at):
    policy = native["policy"]
    base = directory(policy)
    policy_ref = reference(base / "policy.json", policy)
    material_ref = reference(base / "initial-material.json", descriptor)
    after = legacy.decode(before_raw)
    after["development_supply"] = dict(enabled=True, **policy_ref, initial_material=material_ref)
    return dict(schema_version=SCHEMA, bindings=copy.deepcopy(bindings),
        registered_at=registered_at, policy=copy.deepcopy(policy), policy_reference=policy_ref,
        initial_material=descriptor, initial_material_reference=material_ref,
        registry_before=before_raw.decode(), registry_after=encoded(after).decode())


def validate_plan(root, plan, *, live=False):
    native, limits, _, descriptor = make_plan(root, plan["bindings"],
        plan["registry_before"].encode(), plan["registered_at"], live=live)
    if not live:
        descriptor = plan["initial_material"]
    require(plan == plan_value(plan["bindings"], native, plan["registry_before"].encode(),
                              descriptor, plan["registered_at"]), "intent_identity")
    require(descriptor["policy_reference"] == plan["policy_reference"]
            and descriptor["policy_sha256"] == digest(plan["policy"]), "material_policy_binding")
    return native, limits


def claims(native, limits):
    base = Path("11_packages/research_supply/.finite-consumed")
    return [base / (kind + "-" + sha(value.encode()) + ".json") for kind, value in (
        ("decision", native["decision_id"]), ("resource", limits["resource_id"]))]


def claim_value(plan):
    return dict(schema_version=SCHEMA, intent=reference(
        directory(plan["policy"]) / "registration-intent.json", plan),
        decision=plan["bindings"]["decision"], no_refund=True)


def receipt_for(plan):
    return dict(schema_version=SCHEMA, status="REGISTERED_READ_BACK_NOT_ACCEPTANCE",
        intent=reference(directory(plan["policy"]) / "registration-intent.json", plan),
        policy=plan["policy_reference"], initial_material=plan["initial_material_reference"],
        registered_at=plan["registered_at"], expires_at=plan["policy"]["expires_at"],
        budget=plan["policy"]["budget"], resource_bound=plan["policy"]["resource_bound"],
        acceptance=False, economic_evidence=False)


def durable_inputs(root, plan, native, limits):
    for rel in claims(native, limits):
        path = physical(root, rel)
        require(path.is_file() and path.read_bytes() == encoded(claim_value(plan)), "spent_claim_identity")
    for ref in (plan["policy_reference"], plan["initial_material_reference"]):
        read_reference(root, ref)
    from research_development_material_reopen import initial_material
    initial_material(root, plan["policy"], plan["initial_material_reference"])


def register(root, bindings):
    """No injected authority/clock; Main must fence mutation and restart code."""
    from research_development_supply import lock, frozen, replace_checked
    root = Path(root)
    lock1 = physical(root, "14_ledgers/.research_development_supply.lock")
    lock2 = physical(root, "14_ledgers/.research_program_admission.lock")
    with lock(lock1), lock(lock2):
        native = read_decision(root, bindings)
        base = directory(native["policy"])
        intent = physical(root, base / "registration-intent.json")
        receipt = physical(root, base / "publication.json")
        if intent.exists():
            plan = legacy.decode(versions.raw_file(intent, limit=16777216))
            require(plan["bindings"] == bindings, "replay_changed_inputs")
            native, limits = validate_plan(root, plan)
            if receipt.exists():
                durable_inputs(root, plan, native, limits)
                require(legacy.decode(versions.raw_file(receipt)) == receipt_for(plan), "receipt_changed")
                return dict(receipt_for(plan), replay=True, registry_mutated=False)
        else:
            require(not receipt.exists() and not physical(root, base / "policy.json").exists()
                    and not physical(root, base / "requests").exists(), "new_policy_not_empty")
            before = read_registry(root)
            at = datetime.now(timezone.utc).isoformat()
            native, limits, _, descriptor = make_plan(root, bindings, before, at, live=True)
            require(all(not physical(root, rel).exists() for rel in claims(native, limits)),
                    "decision_or_resource_spent")
            plan = plan_value(bindings, native, before, descriptor, at)
            frozen(intent, encoded(plan))
        raw = read_registry(root)
        if raw != plan["registry_after"].encode():
            require(raw == plan["registry_before"].encode(), "registration_cas_conflict")
            validate_plan(root, plan, live=True)
            for rel in claims(native, limits):
                frozen(physical(root, rel), encoded(claim_value(plan)))
            frozen(physical(root, base / "policy.json"), encoded(plan["policy"]))
            frozen(physical(root, base / "initial-material.json"), encoded(plan["initial_material"]))
            durable_inputs(root, plan, native, limits)
            # Recheck actual clock, floor, code, signed resource and old tickets
            # immediately before CAS. Failed precommit keeps consumed claims.
            validate_plan(root, plan, live=True)
            validate_policy(plan["policy"], datetime.now(timezone.utc))
            replace_checked(physical(root, REGISTRY), raw, plan["registry_after"].encode())
        durable_inputs(root, plan, native, limits)
        require(read_registry(root) == plan["registry_after"].encode(), "registration_readback")
        frozen(receipt, encoded(receipt_for(plan)))
        require(versions.raw_file(receipt) == encoded(receipt_for(plan)), "receipt_readback")
        return receipt_for(plan)


def verify_policy(root, policy, registry, *, for_admission=True):
    base = directory(policy)
    intent = physical(root, base / "registration-intent.json")
    plan = legacy.decode(versions.raw_file(intent, limit=16777216))
    native, limits = validate_plan(root, plan)
    require(policy == plan["policy"], "registered_policy_identity")
    durable_inputs(root, plan, native, limits)
    receipt = physical(root, base / "publication.json")
    require(legacy.decode(versions.raw_file(receipt)) == receipt_for(plan), "registration_readback_required")
    if for_admission:
        validate_policy(policy, datetime.now(timezone.utc))
        require(legacy.canonical_floor(root) >= policy["canonical_floor"], "canonical_floor_rollback")
        qualification(root, plan["bindings"], native, live=True)
        current = registry.get("development_supply") or {}
        require(current.get("enabled") is True and
                {k: current.get(k) for k in ("path", "sha256")} == plan["policy_reference"]
                and current.get("initial_material") == plan["initial_material_reference"], "registration_revoked")
        require(material(root, native) == plan["initial_material"], "material_changed")
        from research_development_material_reopen import initial_material, admission_authority
        proof = initial_material(root, policy, plan["initial_material_reference"])
        admission_authority(registry, proof["context"])
        from research_development_supply import rounds_at
        rows = rounds_at(root, policy)
        if policy["budget"]["max_economic_executions"] == 0:
            require(not any((r["directory"] / name).exists() for r in rows for name in
                    ("publication.json", "publication-intent.json", "allocation.json")),
                    "zero_economic_publication_conflict")
        require(len(rows) <= policy["budget"]["max_proposals"] and
                all(r["sequence"] == i + 1 and (not r.get("decision") or
                    r["decision"]["status"] in TERMINALS) for i, r in enumerate(rows)),
                "spent_proposal_identity")
        require(sum(r.get("decision", {}).get("status") == "PROGRAM_PUBLISHED" for r in rows)
                <= policy["budget"]["max_economic_executions"], "spent_economic_cap")
    return policy


# Capture disk identities at fresh-process import, not after descriptor refresh.
# Main must fence code mutation while importing and registering.
_LOADED_SOURCE_SHA = {name: sha(versions.raw_file(
    Path(importlib.import_module(name[:-3]).__file__))) for name in REQUIRED_SOURCES}
