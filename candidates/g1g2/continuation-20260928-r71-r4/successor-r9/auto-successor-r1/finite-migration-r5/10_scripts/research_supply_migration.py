"""Consume an independently accepted, same-policy consumer migration.

No signing, budget mutation, network, task writing or history rewriting.
The original reservation remains authoritative; only named code descriptors
may change after the original Registry has consumed a scoped acceptance.
"""
import importlib
import json
from pathlib import Path

from research_development_supply_contract import sha

SCHEMA = "research_supply_consumer_migration_v1"
KEY = "consumer_migration"
DESCRIPTORS = ("consumer_version", "proposal_interface", "material_contract")
EFFECTS = {
    "historical_negative_interpretation": "verified_null_execution_abstention_v1",
    "original_policy_unchanged": True,
    "original_requests_and_decisions_unchanged": True,
    "refund": False,
    "refill": False,
    "new_allocation": False,
    "automatic_economic_retry": False,
    "economic_promotion": False,
}
CHANGED = frozenset({
    "research_development_supply.py", "research_development_material_reopen.py",
    "research_development_finite_allocation.py", "research_proposal_abstention.py",
    "research_supply_versions.py", "research_proposal_interface.py",
    "research_material_contract.py", "research_supply_migration.py",
    "research_proposal_rejection.py",
    "research_consumer_bootstrap.py",
    "research_material_projection.py",
})


def require(ok, message):
    if not ok:
        raise ValueError("consumer_migration:" + message)


def reference(root, ref):
    from research_supply_versions import reference as checked
    return checked(root, ref)


def signed_receipt(root, accepted_ref, expected_scope):
    root = Path(root)
    accepted = reference(root, accepted_ref)
    require(set(accepted) == {"schema_version", "signature", "registry_readback"}
            and accepted["schema_version"] == "research_supply_migration_acceptance_v1",
            "acceptance_receipt")
    sig_ref = accepted["signature"]
    require(Path(sig_ref["path"]).parent == Path("15_hub_acceptance"), "signature_authority")
    signature = reference(root, sig_ref)
    import canonical_delivery_registry as registry
    require(Path(registry.ROOT) == root, "signature_root")
    require(not registry.acceptance_contract_errors(signature), "signature_invalid")
    require(signature["reviewed_by"] == "cloud-hub-01 / Hermes", "independent_actor")
    require(signature["active_root_sha256"] == registry.root_sha256(), "active_root_changed")
    rel = str(Path(signature["manifest_path"]).relative_to(root))
    manifest = reference(root, {"path": rel, "sha256": signature["manifest_sha256"]})
    require(manifest.get("consumer_migration_scope") == expected_scope, "signed_scope")
    row = reference(root, accepted["registry_readback"])
    require(row.get("canonical_accepted") is True
            and row.get("canonical_revalidation_required") is False
            and row.get("canonical_decision") == signature["decision"]
            and row.get("event_type") == row.get("status") == "CANONICAL_ACCEPTED"
            and row.get("source") == "signed_hub_acceptance_v3"
            and row.get("acceptance_evidence_path") == str(root / sig_ref["path"])
            and row.get("acceptance_evidence_sha256") == sig_ref["sha256"], "registry_receipt")
    identity = registry.manifest_identity(root / rel, root_binding=signature["active_root_sha256"])
    require(all(row.get(k) == signature.get(k) == v for k, v in identity.items()), "registry_identity")
    require(all(row.get(k) == signature[k] for k in
                ("reviewed_by", "reviewed_at", "p0_snapshot_sha256",
                 "p1_snapshot_sha256", "p2_snapshot_sha256")), "registry_actor")
    ledger = root / "14_ledgers/canonical_delivery_registry.jsonl"
    require(ledger.is_file() and ledger.resolve() == ledger
            and isinstance(row.get("event_id"), str), "registry_authority")
    with ledger.open("rb") as stream:
        while True:
            raw = stream.readline(262145)
            if not raw:
                raise ValueError("consumer_migration:registry_event_absent")
            require(len(raw) <= 262144 and stream.tell() <= 268435456, "registry_lookup_bound")
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event.get("event_id") == row["event_id"]:
                require(event == row, "registry_event_conflict")
                break
    return signature


def resolve(root, policy):
    """Registry pointer opt-in; absence retains the original exact pin rule."""
    from research_supply_versions import raw_file
    pointer = json.loads(raw_file(Path(root) / "09_configs/research_programs_v1.json")).get("development_supply") or {}
    ref = pointer.get(KEY)
    if ref is None:
        return None
    require(pointer.get("enabled") is True, "inactive_pointer")
    policy_ref = {k: pointer[k] for k in ("path", "sha256")}
    if reference(root, policy_ref).get("policy_id") != policy.get("policy_id"):
        return None
    require(reference(root, policy_ref) == policy, "current_policy_identity")
    value = reference(root, ref)
    require(set(value) == {"schema_version", "scope", "acceptance"}
            and value["schema_version"] == SCHEMA, "migration_shape")
    scope = value["scope"]
    require(set(scope) == {"schema_version", "policy", "policy_id", "original_descriptors",
            "replacement_descriptors", "original_source_pins", "replacement_source_pins", "effects"}
            and scope["schema_version"] == SCHEMA and scope["policy"] == policy_ref
            and scope["policy_id"] == policy["policy_id"] and scope["effects"] == EFFECTS,
            "policy_and_effects")
    require(scope["original_descriptors"] == {k: policy[k] for k in DESCRIPTORS}
            and set(scope["replacement_descriptors"]) == set(DESCRIPTORS), "descriptor_binding")
    original, replacement = scope["original_source_pins"], scope["replacement_source_pins"]
    require(isinstance(original, dict) and isinstance(replacement, dict)
            and set(original) <= set(replacement)
            and set(replacement) - set(original) == {"research_supply_migration.py",
                "research_proposal_abstention.py", "research_proposal_rejection.py",
                "research_consumer_bootstrap.py"}, "source_set")
    changed = {k for k, v in replacement.items() if original.get(k) != v}
    require(changed <= CHANGED and "research_supply_migration.py" in changed, "change_scope")
    for key in DESCRIPTORS:
        old = reference(root, scope["original_descriptors"][key])
        new = reference(root, scope["replacement_descriptors"][key])
        excluded = {"sources", "version"} if key == "consumer_version" else {"sources"}
        require({k: v for k, v in old.items() if k not in excluded}
                == {k: v for k, v in new.items() if k not in excluded}, "descriptor_semantics:" + key)
        for desc, pins in ((old, original), (new, replacement)):
            require(isinstance(desc.get("sources"), list), "descriptor_sources")
            for source in desc["sources"]:
                require(source["path"] == "10_scripts/" + Path(source["path"]).name
                        and pins.get(Path(source["path"]).name) == source["sha256"],
                        "descriptor_source_pin:" + key)
    # Verify the whole closure before importing any potentially shadowed module.
    from research_supply_versions import raw_file
    for name, pin in replacement.items():
        require(Path(name).name == name and name.endswith(".py"), "source_name")
        path = Path(root) / "10_scripts" / name
        require(sha(raw_file(path)) == pin, "source_before_import:" + name)
    signed_receipt(root, value["acceptance"], scope)
    for name, pin in replacement.items():
        module = importlib.import_module(name[:-3])
        path = Path(root) / "10_scripts" / name
        require(Path(module.__file__) == path
                and getattr(module, "_QF_VERIFIED_SOURCE_SHA", None) == pin
                and sha(raw_file(path)) == pin, "loaded_source:" + name)
    return scope


def descriptor(root, policy, key):
    require(key in DESCRIPTORS, "descriptor_key")
    scope = resolve(root, policy)
    if scope is None:
        return reference(root, policy[key])
    return reference(root, scope["replacement_descriptors"][key])
