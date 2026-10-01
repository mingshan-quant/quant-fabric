"""Finite successor-07 consumer. No CLI, deployment, research or acceptance.

Only the pinned native Hermes decision below is supported. The transaction
engine and supply/admission owners remain research_development_operational_allocation.
"""
import copy
import importlib
from pathlib import Path
import sys

import research_development_operational_allocation as A
from research_development_supply_contract import digest, encoded, sha, timestamp, validate_policy
from research_development_material_reopen import read_reference

require = A.require
MISSION = A.MISSION
POLICY_ID = "economic-loop-c01-governed-successor-07"
ENVELOPE_ID = "economic-loop-c01-governed-r10-successor-07"
DIRECTORY = Path("11_packages/research_supply") / POLICY_ID
POLICY_PATH = DIRECTORY / "policy.json"
INTENT_PATH = DIRECTORY / "registration-intent.json"
RECEIPT_PATH = DIRECTORY / "publication.json"
SCHEMA = "operational_successor_registration_v2"
DECISION_SHA = "cf07bcb5ad2315d3ef179bc683a043c1d35511f9bf12f6c2366682c834db99f2"
RECEIVING_SHA = "ae44b207c3b4e80e34d5c5333f38d5d7a9e2224fef9c9f4496d3a6cb2ce1125e"
PREDECESSOR_SHA = "3820ed7c7fe6d87a740ba627f8f67f03707736f931d877474cca7401360e8362"
ALLOCATION_KEY = "successor07_allocation_content_fixed_now"
QUALIFICATION_SCHEMA = "successor07_registration_qualification_v1"
REQUIRED_SOURCES = frozenset({
    "research_development_operational_allocation.py",
    "research_development_successor07.py",
    "research_proposal_interface.py",
    "research_development_supply.py",
    "research_development_supply_contract.py",
    "research_development_governance.py",
    "research_development_material_reopen.py",
    "research_development_materializer.py",
    "research_material_projection.py",
    "deterministic_hypothesis_dsl.py",
})


def object_reference(root, ref):
    value = A.decode(read_reference(root, ref))
    require(isinstance(value, dict), "reference_object")
    return value


def original_decision(root, decision_ref, receiving_ref):
    require(decision_ref.get("sha256") == DECISION_SHA, "successor07_decision_pin")
    require(receiving_ref.get("sha256") == RECEIVING_SHA, "successor07_receiving_pin")
    native = object_reference(root, decision_ref)
    receiving = object_reference(root, receiving_ref)
    require(native["schema_version"] == "qf_operational_governance_decision_v1"
            and receiving["schema_version"] == "qf_operational_governance_receiving_v1"
            and native["role"] == receiving["receiver"]["role"] == "OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR"
            and native["mission"] == receiving["mission"] == MISSION
            and native["batch"] == receiving["batch"]
            and native["continuation"] == receiving["continuation"], "successor07_provenance")
    allocation = native[ALLOCATION_KEY]
    require(type(allocation["count"]) is int and allocation["count"] == 1
            and allocation["preferred_and_only_option"] is True
            and allocation["policy_id_proposed"] == POLICY_ID
            and allocation["envelope_id_proposed"] == ENVELOPE_ID, "successor07_identity")
    return native


def operational_limits(native, registered_at):
    return A.operational_limits(native, registered_at, allocation_key=ALLOCATION_KEY)


def inventory_basis(root, native):
    refs = native["continues"]
    return A.original_decision(root,
        {k: refs["prior_decision"][k] for k in ("path", "sha256")},
        {k: refs["prior_receiving"][k] for k in ("path", "sha256")})


def exhausted_reference(root, native):
    """This single exact policy, not every terminal program, may precede expiry."""
    from research_development_supply import rounds_at
    settled = native["settlement_consumed"]
    ref = {"path": str(A.POLICY_PATH), "sha256": PREDECESSOR_SHA}
    require(settled["policy_id"] == A.POLICY_ID
            and settled["policy_sha256"] == PREDECESSOR_SHA, "settled_predecessor_pin")
    policy = object_reference(root, ref)
    require(policy["operational_allocation"]["envelope_id"] == settled["envelope_id"]
            and policy["not_before"] == settled["registered_at_utc"]
            and policy["expires_at"] == settled["expires_at_utc"], "settled_predecessor_identity")
    rows = rounds_at(root, policy)
    require(len(rows) == 2 and all(row["sequence"] == i + 1
            and row.get("decision", {}).get("status") == "PROPOSAL_REJECTED"
            for i, row in enumerate(rows)), "successor06_two_terminal_proposals_required")
    # Check immutable issue/terminal bytes, not economic successes or balance.
    receiving_ref = {"path": native["receiving_artifact"]["path"], "sha256": RECEIVING_SHA}
    receiving = object_reference(root, receiving_ref)
    pins = {r["path"]: r for r in receiving["sources_read_this_session"]}
    for row in rows:
        for name in ("request.json", "decision.json"):
            rel = str((row["directory"] / name).relative_to(root))
            raw = read_reference(root, {k: pins[rel][k] for k in ("path", "sha256")})
            require(len(raw) == pins[rel]["bytes"], "settled_request_size")
    require(policy["budget"] == {"max_proposals": 2, "max_economic_executions": 1,
            "max_model_seconds": 300, "max_task_seconds": 1800, "max_concurrent_executions": 1}
            and policy["resource_bound"]["maximum_reserved_worker_seconds"] == 2400,
            "settled_reservation_caps")
    return ref


def sources(root, bindings, native):
    require(bindings["predecessor_policy"] == exhausted_reference(root, native), "predecessor_pin")
    prior = object_reference(root, bindings["predecessor_policy"])
    # Full legacy archive validation, never the legacy live material pins.
    A.verify_operational_policy(root, prior, {}, for_admission=False)
    authority = prior["operational_allocation"]
    require(bindings["predecessor_envelope"] == authority["predecessor_envelope"]
            and bindings["owner_source"] == authority["owner_source"], "predecessor_authority")
    old = object_reference(root, bindings["predecessor_envelope"])
    require(A.same_line(prior, native), "same_mission")
    for key in ("mission_source", "sop_source", "template"):
        read_reference(root, prior[key])
    read_reference(root, bindings["owner_source"])
    receiving = object_reference(root, bindings["receiving"])
    # Mutable source paths may be held at immutable custody paths. The original
    # path remains the map key; neither bytes nor native decision are rewritten.
    custody = bindings.get("custody_references", {})
    rows = receiving["sources_read_this_session"]
    require(set(custody) <= {row["path"] for row in rows}, "unknown_custody_source")
    for row in rows:
        ref = custody.get(row["path"], {k: row[k] for k in ("path", "sha256")})
        require(ref["sha256"] == row["sha256"], "custody_source_pin")
        raw = read_reference(root, ref)
        require(row["bytes"] is None or len(raw) == row["bytes"], "intake_source_size")
    return prior, old


def inventory(root, native, now, target=None):
    result = A.inventory(root, native, now, target, consumer=sys.modules[__name__])
    settled = native["settlement_consumed"]
    result["settled_predecessor"] = dict(
        policy=exhausted_reference(root, native), envelope_id=settled["envelope_id"],
        reserved_counters_consumed_on_issue=copy.deepcopy(settled["reserved_counters_consumed_on_issue"]),
        actual_wire_consumption=copy.deepcopy(settled["actual_wire_consumption"]),
        accounting_source="PINNED_GOVERNANCE_SETTLEMENT_NOT_REDERIVED_OR_REFUNDED")
    return result


def qualification(root, bindings, policy, *, live=False):
    """Hash custody plus Main's independent qualification gate; never self-sign."""
    ref = bindings.get("qualification_reference")
    require(isinstance(ref, dict), "successor07_qualification_required")
    q = object_reference(root, ref)
    require(q.get("schema_version") == QUALIFICATION_SCHEMA, "qualification_schema")
    pins = q.get("source_pins", {})
    require(set(pins) == REQUIRED_SOURCES
            and all(isinstance(v, str) and len(v) == 64
                    and all(c in "0123456789abcdef" for c in v) for v in pins.values()),
            "qualification_source_set")
    expected = dict(schema_version=QUALIFICATION_SCHEMA, policy_id=POLICY_ID,
        decision=bindings["decision"], receiving=bindings["receiving"],
        predecessor_policy=bindings["predecessor_policy"],
        proposal_interface=policy["proposal_interface"], material=bindings["material"],
        source_pins=pins, a1_qualification=q.get("a1_qualification"),
        adapter_qualification=q.get("adapter_qualification"))
    require(q == expected, "qualification_binding")
    require(q["a1_qualification"] != q["adapter_qualification"], "independent_adapter_binding_required")
    for key in ("a1_qualification", "adapter_qualification", "proposal_interface"):
        read_reference(root, q[key])
    # This is the one new Main integration hook. Absent hook = no registration.
    interface = importlib.import_module("research_proposal_interface")
    verifier = getattr(interface, "verify_registration_qualification", None)
    require(callable(verifier), "main_qualification_hook_required")
    require(verifier(root, ref, expected=copy.deepcopy(expected)) == expected,
            "main_qualification_binding")
    if live:
        for name, pin in pins.items():
            read_reference(root, {"path": "10_scripts/" + name, "sha256": pin})
            mod = importlib.import_module(name[:-3])
            require(sha(Path(mod.__file__).read_bytes()) == pin, "loaded_qualified_source_identity")
        interface.verify_interface(root, policy)
    return pins


def material_pins(root, bindings, policy):
    return qualification(root, bindings, policy, live=True)


def material_ready(root, bindings, policy):
    return A.material_ready(root, bindings, policy, consumer=sys.modules[__name__])


def policy_view(root, bindings, registered_at, floor, history_sha256):
    native = original_decision(root, bindings["decision"], bindings["receiving"])
    limits = operational_limits(native, registered_at)
    prior, old = sources(root, bindings, native)
    require(timestamp(old["expires_at"]) <= timestamp(registered_at), "old_parent_not_terminal")
    policy = copy.deepcopy(prior)
    require("delegated_allocation" not in policy and "same_contract_repair" not in policy,
            "standalone_predecessor_only")
    finite = native[ALLOCATION_KEY]["quantities"]["inherited_finite_limits"]
    require(all(policy[k] == finite[k] for k in ("asset", "research_only", "sample_class", "risk_limits")),
            "inherited_scope_changed")
    policy.update(policy_id=POLICY_ID, enabled=True, not_before=limits["not_before"],
        expires_at=limits["expires_at"], canonical_floor=floor,
        allocation_basis="ORIGINAL_FINITE_SUCCESSOR07_DECISION; predecessor reservations unchanged",
        proposal_interface=copy.deepcopy(bindings["proposal_interface"]))
    read_reference(root, policy["proposal_interface"])
    policy["operational_allocation"] = dict(schema_version=SCHEMA, decision=bindings["decision"],
        receiving=bindings["receiving"], owner_source=bindings["owner_source"],
        predecessor_policy=bindings["predecessor_policy"], predecessor_envelope=bindings["predecessor_envelope"],
        registered_at=limits["not_before"], registration_inputs_sha256=digest(bindings),
        history_sha256=history_sha256, envelope_id=ENVELOPE_ID, max_children=1, max_model_calls=2,
        qualification_reference=bindings["qualification_reference"],
        stop_rules=copy.deepcopy(native["stop_rules"]),
        no_refund=True, no_refill=True, no_carryover=True)
    qualification(root, bindings, policy)
    validate_policy(policy, timestamp(registered_at))
    return native, policy, old


def prepare_registration(root, bindings, now):
    return A.prepare_registration(root, bindings, now, consumer=sys.modules[__name__])


def validate_plan(root, plan, *, now=None, live=False):
    return A.validate_plan(root, plan, now=now, live=live, consumer=sys.modules[__name__])


def receipt_for(plan):
    receipt = A.receipt_for(plan)
    receipt["schema_version"] = SCHEMA
    receipt["qualification_reference"] = plan["bindings"]["qualification_reference"]
    receipt["proposal_interface"] = plan["policy"]["proposal_interface"]
    return receipt


def finish_readback(root, plan):
    # The registry may already have committed. Complete its historical receipt
    # even after expiry, without a new CAS, activation, term or live-source check.
    return A.finish_readback(root, plan, consumer=sys.modules[__name__])


def register_successor07(root, bindings, *, now=None):
    """Builder-only finite entry; Main owns deployment and the maintenance fence."""
    return A.register_consumed_decision(root, bindings, now=now, consumer=sys.modules[__name__])


def verify_operational_policy(root, policy, registry, *, for_admission=True):
    return A.verify_operational_policy(root, policy, registry,
        for_admission=for_admission, consumer=sys.modules[__name__])
