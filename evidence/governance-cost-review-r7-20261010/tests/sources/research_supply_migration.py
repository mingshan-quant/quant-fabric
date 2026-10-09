"""Consume an independently accepted, same-policy consumer migration.

No signing, budget mutation, network, task writing or history rewriting.
The original reservation remains authoritative; only named code descriptors
may change after the original Registry has consumed a scoped acceptance.
"""
import importlib
import json
from pathlib import Path

from research_development_supply_contract import sha, encoded, digest

SCHEMA = "research_supply_consumer_migration_v1"
EXPRESSION_SCHEMA = "research_supply_consumer_migration_v2_expression"
PROMPT_CAPABILITY_SCHEMA = "research_supply_consumer_migration_v3_prompt_capability"
INITIAL_TRANSPORT_SCHEMA = "research_supply_consumer_migration_v4_initial_transport"
FIRST_TRANSPORT_SCHEMA = "research_supply_consumer_migration_v5_first_initial_transport"
FIRST_TRANSPORT_MARKER = "research_first_initial_material_transport_v1"
PARENT_SOURCE_EPOCH = "research_source24_historical_parent_epoch_v1"
PARENT_EPOCH_EFFECTS = {"historical_readonly_parent_and_latest_cas_only": True,
    "new_allocation": False, "automatic_dispatch": False, "old_requests_unchanged": True}
INITIAL_TRANSPORT_MARKER = "research_initial_material_transport_v2_grid"
INITIAL_TRANSPORT_CHANGED = frozenset({"research_development_supply.py",
    "research_material_projection.py", "research_supply_migration.py"})
SOURCE60_MANIFEST = {
    "path": "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/"
            "r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/"
            "grammar-propagation-r4/pending-consumer-r8/deployment/runtime-review/manifest.json",
    "sha256": "a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6",
}
SOURCE60_EVENT_ID = "d3c08650be6301be935024ea8249da69aefbdf077f1f35b27d1fab27aa7937ed"
SOURCE60_SIGNATURE = {
    "path": "15_hub_acceptance/41604fe3c409638c9ae7567606687f0e19729fd7172a1988b1735568709dc889.44250cd685c640dabf8bd5d9d2193e8e.json",
    "sha256": "cc07994a1ecfb1fcf361c5fefdfbba1f5de00e0dd83f0871395f81493f67ed0d",
}
EXISTING_V3_RENDERER_SHA = "7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300"
PROMPT_CHANGED = frozenset({"research_supply_migration.py",
    "research_development_material_reopen.py", "research_proposal_interface.py",
    "research_material_contract.py", "research_development_supply.py"})
REQUEST_GRAMMAR = {
    "schema_version": "research_request_grammar_projection_v1",
    "capability_source": "authenticated_validator_inputs_renderer_behavior",
    "v3_operators": ["add", "subtract", "divide"],
    "historical_renderer": "retain_exact_v2_grammar",
    "prospective_context_field": "request_grammar_projection",
    "changes_old_requests": False,
}
EXPRESSION_CAPABILITY = {
    "schema_version": "research_expression_capability_v1",
    "execution_schema": "deterministic_hypothesis_dsl_v3",
    "operators": ["add", "subtract", "divide"],
    "missing_value_policy": "propagate_missing_no_fill",
    "prior_feature_operands_only": True,
    "economic_or_resource_effect": "NONE",
}
KEY = "consumer_migration"
REVIEWED_TERMINAL = {
    "schema_version": "reviewed_single_trial_terminal_v1",
    "max_trials": 1,
    "max_executions": 1,
    "required_result_count": 1,
    "gate": "original_reviewed_termination_after_authenticated_runtime_and_effective_cost_binding",
    "effect": "operational_settlement_only_no_economic_acceptance_or_budget_refill",
}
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


def scope_effects(scope):
    effects = dict(EFFECTS)
    if (scope.get('schema_version') == PROMPT_CAPABILITY_SCHEMA
            and 'negative_interpretation_reference' in scope.get('reopen_basis', {})):
        effects['historical_negative_interpretation'] = 'verified_format_rejected_semantic_abstention_v2'
    return effects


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


def accepted_source60(root, source):
    """Authenticate the current source epoch without inventing a policy12 migration."""
    require(source == {"manifest": SOURCE60_MANIFEST, "signature": SOURCE60_SIGNATURE,
                       "registry_event_id": SOURCE60_EVENT_ID}, "source60_exact_identity")
    manifest = reference(root, source["manifest"])
    signature = reference(root, source["signature"])
    import canonical_delivery_registry as registry
    require(Path(registry.ROOT) == Path(root)
            and not registry.acceptance_contract_errors(signature)
            and signature["reviewed_by"] == "cloud-hub-01 / Hermes"
            and signature["active_root_sha256"] == registry.root_sha256()
            and signature["manifest_path"] == str(Path(root) / source["manifest"]["path"])
            and signature["manifest_sha256"] == source["manifest"]["sha256"],
            "source60_signature")
    from research_supply_versions import raw_file
    state = json.loads(raw_file(Path(root) / "14_ledgers/canonical_delivery_registry_state.json"))
    rows = [row for row in state["deliveries"]
            if row.get("manifest_path") == signature["manifest_path"]]
    require(len(rows) == 1, "source60_current_delivery")
    row = rows[0]
    identity = registry.manifest_identity(Path(root) / source["manifest"]["path"],
                                           root_binding=signature["active_root_sha256"])
    require(row.get("event_id") == source["registry_event_id"]
            and row.get("event_type") == row.get("status") == "CANONICAL_ACCEPTED"
            and row.get("canonical_accepted") is True
            and row.get("canonical_revalidation_required") is False
            and row.get("source") == "signed_hub_acceptance_v3"
            and row.get("acceptance_evidence_path") == str(Path(root) / source["signature"]["path"])
            and row.get("acceptance_evidence_sha256") == source["signature"]["sha256"]
            and row.get("canonical_decision") == signature["decision"]
            and all(row.get(k) == signature.get(k) == v for k, v in identity.items())
            and all(row.get(k) == signature[k] for k in
                    ("reviewed_by", "reviewed_at", "p0_snapshot_sha256",
                     "p1_snapshot_sha256", "p2_snapshot_sha256")),
            "source60_registry_identity")
    ledger = Path(root) / "14_ledgers/canonical_delivery_registry.jsonl"
    require(ledger.resolve() == ledger and ledger.is_file(), "source60_ledger")
    matched, latest = 0, None
    with ledger.open("rb") as stream:
        while True:
            raw = stream.readline(262145)
            require(len(raw) <= 262144 and stream.tell() <= 268435456,
                    "source60_ledger_bound")
            if not raw:
                break
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event.get("manifest_path") == signature["manifest_path"]:
                latest = event
            if event.get("event_id") == source["registry_event_id"]:
                matched += 1
                require(event == row, "source60_event_identity")
    require(matched == 1 and latest == row, "source60_latest_event")
    pins = manifest.get("consumer_migration_scope", {}).get("replacement_source_pins")
    require(manifest.get("registry_role") == "CURRENT_FROZEN_DELIVERY"
            and type(pins) is dict and len(pins) == 24
            and manifest.get("source_scope_reference") is not None,
            "source60_manifest_closure")
    return pins


def transport_source_binding(policy, scope, source_pins):
    """Source60 closure is shared authority; policy12 keeps its own descriptors."""
    old, new = scope["original_source_pins"], scope["replacement_source_pins"]
    changed = {name for name in new if old.get(name) != new[name]}
    require(old == source_pins and len(old) == len(new) == 24
            and set(old) == set(new)
            and changed == INITIAL_TRANSPORT_CHANGED
            and old["active_root_contract.py"] ==
                "d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68"
            and old["canonical_delivery_registry.py"] ==
                "e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff"
            and old["research_consumer_bootstrap.py"] ==
                "38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b"
            and scope["original_descriptors"] == {key: policy[key] for key in DESCRIPTORS},
            "transport_source_epoch_policy12_descriptor_binding")
    return True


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
    if value.get("schema_version") == FIRST_TRANSPORT_SCHEMA:
        return resolve_first_transport(root,policy,pointer,ref,value)
    require(set(value) == {"schema_version", "scope", "acceptance"}
            and value["schema_version"] in {SCHEMA, EXPRESSION_SCHEMA, PROMPT_CAPABILITY_SCHEMA,
                                            INITIAL_TRANSPORT_SCHEMA}, "migration_shape")
    expression = value["schema_version"] == EXPRESSION_SCHEMA
    prompt_projection = value["schema_version"] == PROMPT_CAPABILITY_SCHEMA
    transport = value["schema_version"] == INITIAL_TRANSPORT_SCHEMA
    scope = value["scope"]
    fields = {"schema_version", "policy", "policy_id", "original_descriptors",
              "replacement_descriptors", "original_source_pins", "replacement_source_pins", "effects"}
    if expression:
        fields |= {"expression_capability", "renderer_revision"}
    if prompt_projection:
        fields |= {"expression_capability", "renderer_projection", "reopen_basis"}
    if transport:
        fields |= {"source_authority", "prior_rejection"}
    layout = 'proposal_layout_resume' in scope
    reviewed_terminal = 'reviewed_terminal_transition' in scope
    if reviewed_terminal:
        require(layout and expression, 'reviewed_terminal_requires_existing_layout')
        fields |= {'reviewed_terminal_transition'}
    if layout:
        require(expression,'layout_requires_explicit_arithmetic')
        fields |= {'proposal_layout_resume','historical_expression_migration'}
    require(set(scope) == fields
            and scope["schema_version"] == value["schema_version"] and scope["policy"] == policy_ref
            and scope["policy_id"] == policy["policy_id"]
            and (transport or scope["effects"] == scope_effects(scope)),
            "policy_and_effects")
    if transport:
        source_pins = accepted_source60(root, scope["source_authority"])
        transport_source_binding(policy, scope, source_pins)
        require(scope["original_source_pins"] == source_pins
                and scope["effects"] == {
                    **EFFECTS,
                    "historical_negative_interpretation":
                        "verified_format_rejected_semantic_abstention_v2"},
                "transport_source_epoch_not_policy_epoch")
        prior = scope["prior_rejection"]
        require(type(prior) is dict and set(prior) == {"request", "decision"},
                "transport_prior_references")
        request, decision_row = reference(root, prior["request"]), reference(root, prior["decision"])
        require(type(request.get("sequence")) is int
                and request["sequence"] >= 1
                and request["sequence"] < policy["budget"]["max_proposals"]
                and request.get("policy_sha256") == digest(policy)
                and request.get("context_sha256") == digest(request.get("context"))
                and "initial_transport" not in request.get("context", {})
                and request.get("task", {}).get("task_id") ==
                    policy["policy_id"] + "-idea-" + str(request["sequence"]).zfill(2)
                and decision_row.get("status") in {"PROPOSAL_REJECTED", "PROPOSAL_VALIDATED_NO_EXECUTION"}
                and prior["request"]["path"] ==
                    "11_packages/research_supply/" + policy["policy_id"] + "/requests/" +
                    str(request["sequence"]).zfill(3) + "/request.json"
                and prior["decision"]["path"] ==
                    "11_packages/research_supply/" + policy["policy_id"] + "/requests/" +
                    str(request["sequence"]).zfill(3) + "/decision.json",
                "transport_original_rejection")
    require(scope["original_descriptors"] == {k: policy[k] for k in DESCRIPTORS}
            and set(scope["replacement_descriptors"]) == set(DESCRIPTORS), "descriptor_binding")
    original, replacement = scope["original_source_pins"], scope["replacement_source_pins"]
    require(isinstance(original, dict) and isinstance(replacement, dict)
            and set(original) <= set(replacement)
            and (set(replacement)-set(original) == {'research_proposal_layout_resume.py',
                'research_proposal_layout_derivation.py','fresh_behavior_identity.py'} if layout else
                 set(replacement) == set(original) if expression or prompt_projection or transport else
                 set(replacement) - set(original) == {"research_supply_migration.py",
                "research_proposal_abstention.py", "research_proposal_rejection.py",
                "research_consumer_bootstrap.py"}), "source_set")
    changed = {k for k, v in replacement.items() if original.get(k) != v}
    allowed = CHANGED | ({"deterministic_hypothesis_dsl.py", "research_development_materializer.py",
                           "research_development_publication.py"} if expression else set())
    if prompt_projection:
        allowed = PROMPT_CHANGED
        if "negative_interpretation_reference" in scope["reopen_basis"]:
            allowed |= {"research_development_supply.py", "research_proposal_abstention.py"}
        require({"research_supply_migration.py", "research_development_material_reopen.py"} <= changed,
                "prompt_projection_sources")
        verify_prompt_projection(root, policy, scope)
    if transport:
        allowed = INITIAL_TRANSPORT_CHANGED
        require(changed == INITIAL_TRANSPORT_CHANGED and len(original) == len(replacement) == 24,
                "transport_exact_three_source_delta")
    if layout:
        allowed |= {'research_proposal_layout_resume.py','research_proposal_layout_derivation.py',
                    'fresh_behavior_identity.py'}
        plan = reference(root,scope['proposal_layout_resume'])
        require(plan.get('schema_version')=='proposal_layout_resume_v1' and plan.get('policy')==scope['policy'],
                'layout_plan_policy')
        previous = reference(root,scope['historical_expression_migration'])
        require(previous.get('schema_version')==EXPRESSION_SCHEMA and previous['scope']['policy']==scope['policy']
            and previous['scope']['expression_capability']==scope['expression_capability']
            and previous['scope']['renderer_revision']==scope['renderer_revision']
            and 'proposal_layout_resume' not in previous['scope'], 'historical_expression_boundary')
        signed_receipt(root,previous['acceptance'],previous['scope'])
    if reviewed_terminal:
        capability = scope['reviewed_terminal_transition']
        require(isinstance(capability, dict)
                and all(type(capability.get(k)) is int for k in
                        ('max_trials', 'max_executions', 'required_result_count'))
                and capability == REVIEWED_TERMINAL
                and original.get('research_program_controller.py') ==
                '5e9b36b249921a035a105cd59f5691b041876cb1e26fd4eb65a98c490d5d663b',
                'reviewed_terminal_capability')
        allowed |= {'research_program_controller.py'}
    require(changed <= allowed and "research_supply_migration.py" in changed, "change_scope")
    if expression:
        require(scope["expression_capability"] == EXPRESSION_CAPABILITY, "expression_capability")
        renderer = scope["renderer_revision"]
        require(set(renderer) == {"original_template", "historical_renderer", "current_renderer"}
                and renderer["original_template"] == policy["template"], "renderer_revision")
        template = reference(root, policy["template"])
        old_pin = template["materializer"]["dsl_source"]["sha256"]
        old = renderer["historical_renderer"]
        new = renderer["current_renderer"]
        require(old["sha256"] == original["deterministic_hypothesis_dsl.py"] == old_pin
                and str(old["path"]).startswith("10_versions/research_supply/")
                and new == {"path": "10_scripts/deterministic_hypothesis_dsl.py",
                            "sha256": replacement["deterministic_hypothesis_dsl.py"]}, "renderer_identity")
        from research_supply_versions import raw_file
        require(set(old) == {"path", "sha256"} and sha(raw_file(Path(root) / old["path"])) == old_pin,
                "historical_renderer_custody")
    for key in DESCRIPTORS:
        old = reference(root, scope["original_descriptors"][key])
        new = reference(root, scope["replacement_descriptors"][key])
        excluded = {"sources", "version"} if key == "consumer_version" else {"sources"}
        old_semantics = {k: v for k, v in old.items() if k not in excluded}
        if expression and key == "material_contract":
            require(old_semantics == {"schema_version": "research_material_contract_v1"}, "original_material_schema")
            old_semantics["schema_version"] = "research_material_contract_v2"
        elif expression and key == "proposal_interface":
            require(old_semantics["schema_version"] == "research_proposal_interface_v1", "original_interface_schema")
            old_semantics["schema_version"] = "research_proposal_interface_v2"
            old_semantics["rules"]["lookback"]["v3_arithmetic_feature"] = "add/subtract/divide: age = max(age, prior feature age); no fill"
        elif prompt_projection and key in {"proposal_interface", "material_contract"}:
            require(old_semantics["schema_version"] == ("research_proposal_interface_v2"
                    if key == "proposal_interface" else "research_material_contract_v2"),
                    "prompt_baseline_v2:" + key)
            require("request_grammar" not in old_semantics, "prompt_original_projection_absent")
            old_semantics["request_grammar"] = REQUEST_GRAMMAR
        require(old_semantics == {k: v for k, v in new.items() if k not in excluded},
                "descriptor_semantics:" + key)
        for desc, pins in ((old, original), (new, replacement)):
            require(isinstance(desc.get("sources"), list), "descriptor_sources")
            if prompt_projection or transport:
                paths = [source.get("path") for source in desc["sources"]]
                require(len(paths) == len(set(paths)) and set(paths) ==
                        {source["path"] for source in old["sources"]}, "prompt_descriptor_source_set")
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


def transport_admission(root, policy, sequence):
    """Separate current runtime acceptance; migration alone cannot admit work.

    Held code remains resolvable with enabled=True. Only prospective admission
    uses this gate; archived request/result custody keeps its existing path.
    """
    from research_supply_versions import raw_file
    root = Path(root)
    pointer = json.loads(raw_file(root / '09_configs/research_programs_v1.json')).get('development_supply') or {}
    if 'initial_transport_admission_enabled' in pointer:
        require(pointer['initial_transport_admission_enabled'] is True, 'transport_admission_held')
    scope = resolve(root, policy)
    if scope is not None and scope["schema_version"] == FIRST_TRANSPORT_SCHEMA:
        return first_transport_admission(root,policy,sequence,pointer,scope)
    if scope is None or scope['schema_version'] != INITIAL_TRANSPORT_SCHEMA:
        return None
    require(pointer.get('initial_transport_admission_enabled') is True, 'transport_admission_held')
    require(type(sequence) is int and sequence == 2, 'transport_runtime_sequence')
    actor_ref = pointer.get('initial_transport_runtime')
    require(type(actor_ref) is dict and actor_ref != reference(root, pointer[KEY])['acceptance'],
            'separate_runtime_acceptance')
    signature = signed_receipt(root, actor_ref, scope)
    namespace = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r1')
    path = namespace / 'runtime-review/manifest.json'
    require(signature['manifest_path'] == str(root / path), 'distinct_runtime_manifest')
    runtime = reference(root, dict(path=str(path), sha256=signature['manifest_sha256']))
    require(runtime.get('scope') == 'SOURCE24_INITIAL_TRANSPORT_V2_RUNTIME'
            and runtime.get('registry_role') == 'CURRENT_FROZEN_DELIVERY'
            and runtime.get('runtime_qualified') is True
            and runtime.get('initial_transport_admission_enabled') is True
            and runtime.get('policy') == scope['policy']
            and runtime.get('migration_acceptance') == reference(root, pointer[KEY])['acceptance']
            and runtime.get('replacement_source_pins') == scope['replacement_source_pins']
            and runtime.get('new_allocation') is False
            and runtime.get('economic_allocation') is False, 'runtime_qualification_scope')
    deployment = reference(root, runtime['deployment'])
    proof = reference(root, runtime['runtime_proof'])
    require(runtime['deployment']['path'] == str(namespace / 'accepted/deployment.json')
            and deployment.get('status') == 'SOURCE24_TRANSPORT_DEPLOYED_HELD'
            and deployment.get('scope_sha256') == sha(encoded(scope))
            and deployment.get('replacement_source_pins') == scope['replacement_source_pins']
            and proof.get('status') == 'SOURCE24_V2_INTERFACE_PASS_NO_DISPATCH'
            and proof.get('scope_sha256') == sha(encoded(scope))
            and proof.get('replacement_source_pins') == scope['replacement_source_pins']
            and proof.get('dispatch') is False and proof.get('paid_calls') == 0
            and proof.get('Worker_runs') == 0, 'runtime_deployment_and_probe')
    targets = transport_launcher_targets(root)
    require(set(deployment.get('launcher_pins', {})) == {str(p) for p in targets},
            'runtime_exact_four_launchers')
    for target in targets:
        require(sha(raw_file(target)) == deployment['launcher_pins'][str(target)],
                'runtime_current_launcher')
    actor = reference(root, actor_ref)
    row = reference(root, actor['registry_readback'])
    import canonical_delivery_registry as registry
    state = json.loads(raw_file(root / '14_ledgers/canonical_delivery_registry_state.json'))
    rows = [r for r in state['deliveries'] if r.get('manifest_path') == signature['manifest_path']]
    require(rows == [row], 'runtime_current_projection')
    latest, matched = None, 0
    with (root / '14_ledgers/canonical_delivery_registry.jsonl').open('rb') as stream:
        while True:
            raw = stream.readline(262145)
            require(len(raw) <= 262144 and stream.tell() <= 268435456, 'runtime_ledger_bound')
            if not raw:
                break
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event.get('manifest_path') == signature['manifest_path']:
                latest = event
            if event.get('event_id') == row['event_id']:
                matched += 1
                require(event == row, 'runtime_event_conflict')
    require(matched == 1 and latest == row, 'runtime_exact_latest_event')
    return signature['manifest_sha256']


def transport_launcher_targets(root):
    return (root / '06_services/cloud-hub-api/run.sh',
            root / '06_services/cloud-hub-api/run-tls.sh',
            Path('/etc/cron.d/quant-fabric-research-observer'),
            Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf'))



def initial_transport_marker(root, policy, sequence, context):
    """Authenticated prospective marker; never infer it from a schema alone."""
    require(type(sequence) is int and sequence >= 1, "transport_sequence")
    scope = resolve(root, policy)
    if scope is not None and scope["schema_version"] == FIRST_TRANSPORT_SCHEMA:
        require(sequence==1 and "initial_transport" not in context,
                "first_transport_new_context_only")
        first_worker_profile(policy)
        cap=scope["first_initial_transport"]
        require(context.get("previous_proposals")==[] and "material_reuse_basis" not in context
            and context["material_initial"]["projection_reference"]==cap["projection_reference"]
            and context["material_initial"]["descriptor_reference"]==cap["initial_descriptor_reference"],
            "first_transport_context")
        runtime=transport_admission(root,policy,sequence)
        return {"schema_version":FIRST_TRANSPORT_MARKER,"sequence":1,
            "policy_id":policy["policy_id"],"projection_reference":cap["projection_reference"],
            "worker_identity":policy["worker_identity"],
            "research_profile_sha256":digest(policy["research_profile"]),
            "migration_scope_sha256":sha(encoded(scope)),"runtime_manifest_sha256":runtime}
    if scope is None or scope["schema_version"] != INITIAL_TRANSPORT_SCHEMA:
        require("initial_transport" not in context, "unqualified_initial_transport")
        return None
    prior = reference(root, scope["prior_rejection"]["request"])
    decision_row = reference(root, scope["prior_rejection"]["decision"])
    if sequence == 1:
        require("initial_transport" not in context, "old_initial_transport")
        return None
    runtime_pin = transport_admission(root, policy, sequence)
    require(sequence == prior["sequence"] + 1
            and decision_row["status"] in {"PROPOSAL_REJECTED", "PROPOSAL_VALIDATED_NO_EXECUTION"}
            and context.get("material_reuse_basis") == {
                "previous_sequence": prior["sequence"],
                "previous_status": decision_row["status"],
                "material_role": "REUSED_FROZEN_INPUT_NOT_NEW_INFORMATION"}
            and "material_initial" in context and "material_projection" in context
            and len(context.get("previous_proposals", [])) >= 1,
            "transport_prospective_reuse")
    return {
        "schema_version": INITIAL_TRANSPORT_MARKER,
        "sequence": sequence,
        "prior_sequence": prior["sequence"],
        "prior_status": decision_row["status"],
        "policy_id": policy["policy_id"],
        "projection_reference": context["material_initial"]["projection_reference"],
        "migration_scope_sha256": sha(encoded(scope)),
        "runtime_manifest_sha256": runtime_pin,
    }


def verify_initial_transport(root, policy, sequence, context):
    original_context=dict(context)
    original_context.pop("initial_transport",None)
    expected = initial_transport_marker(root, policy, sequence, original_context)
    require(context.get("initial_transport") == expected,
            "transport_marker_binding")
    return expected


def renderer_reference(root, policy, context=None):
    """Old requests use retained exact bytes; only explicit new context opts in."""
    scope = resolve(root, policy)
    if scope is not None and scope["schema_version"] in {INITIAL_TRANSPORT_SCHEMA,FIRST_TRANSPORT_SCHEMA}:
        require(context is None or "expression_capability" not in context,
                "transport_no_expression_upgrade")
        renderer = reference(root, policy["template"])["materializer"]["dsl_source"]
        require(renderer == {"path": "10_scripts/deterministic_hypothesis_dsl.py",
                             "sha256": EXISTING_V3_RENDERER_SHA}
                and scope["original_source_pins"]["deterministic_hypothesis_dsl.py"] ==
                    EXISTING_V3_RENDERER_SHA,
                "transport_retained_renderer")
        return renderer
    if scope is not None and scope["schema_version"] == PROMPT_CAPABILITY_SCHEMA:
        if context is not None and "expression_capability" in context:
            require(context["expression_capability"] == expression_context(scope), "expression_context_identity")
        # The old request and the new capability packet use identical renderer bytes.
        return scope["renderer_projection"]["renderer"]
    if scope is None or scope["schema_version"] != EXPRESSION_SCHEMA:
        require(not (context or {}).get("expression_capability"), "unqualified_expression")
        return reference(root, policy["template"])["materializer"]["dsl_source"]
    if context is not None and "expression_capability" not in context:
        return scope["renderer_revision"]["historical_renderer"]
    if context is not None:
        expected = [expression_context(scope)]
        if 'historical_expression_migration' in scope:
            previous=reference(root,scope['historical_expression_migration'])
            expected.append(expression_context(previous['scope']))
        require(context["expression_capability"] in expected, "expression_context_identity")
    return scope["renderer_revision"]["current_renderer"]


def retained_expression_scope(root, policy, ref):
    """Historical context identity only, never execute an old source closure."""
    current=resolve(root,policy)
    require(current is not None and current.get('historical_expression_migration')==ref,
            'unqualified_historical_expression')
    previous=reference(root,ref)
    signed_receipt(root,previous['acceptance'],previous['scope'])
    return previous['scope']


def expression_context(scope):
    require(scope["schema_version"] in {EXPRESSION_SCHEMA, PROMPT_CAPABILITY_SCHEMA}, "expression_scope")
    if scope["schema_version"] == PROMPT_CAPABILITY_SCHEMA:
        value = {"schema_version": "research_expression_context_v1",
            "capability": scope["expression_capability"],
            "renderer": scope["renderer_projection"]["renderer"],
            "migration_scope_sha256": sha(encoded(scope))}
        value["prompt_capability_sha256"] = prompt_capability_fingerprint(value)
        return value
    return {"schema_version": "research_expression_context_v1",
            "capability": scope["expression_capability"],
            "renderer": scope["renderer_revision"]["current_renderer"],
            "migration_scope_sha256": sha(encoded(scope))}


def prompt_capability_fingerprint(context=None):
    """Semantic identity only; caller must first authenticate the context/scope."""
    renderer = {"path": "10_scripts/deterministic_hypothesis_dsl.py", "sha256": EXISTING_V3_RENDERER_SHA}
    if context is None:
        return sha(encoded({"schema_version": "research_prompt_capability_identity_v1",
            "renderer": renderer, "model_visible_execution_schema": "deterministic_hypothesis_dsl_v2",
            "capability": None}))
    require(isinstance(context, dict) and context.get("schema_version") == "research_expression_context_v1"
            and context.get("capability") == EXPRESSION_CAPABILITY and context.get("renderer") == renderer,
            "prompt_capability_identity")
    result = sha(encoded({"schema_version": "research_prompt_capability_identity_v1",
        "renderer": renderer, "model_visible_execution_schema": "deterministic_hypothesis_dsl_v3",
        "capability": EXPRESSION_CAPABILITY}))
    require("prompt_capability_sha256" not in context or context["prompt_capability_sha256"] == result,
            "prompt_capability_fingerprint")
    return result


def verify_prompt_projection(root, policy, scope):
    """Baseline-v2 projection of existing math, never a v1->v2 renderer upgrade."""
    from research_development_supply_contract import digest
    template = reference(root, policy["template"])
    renderer = {"path": "10_scripts/deterministic_hypothesis_dsl.py", "sha256": EXISTING_V3_RENDERER_SHA}
    require(scope["expression_capability"] == EXPRESSION_CAPABILITY
            and scope["renderer_projection"] == {"template": policy["template"], "renderer": renderer,
                "baseline_interface": "research_proposal_interface_v2",
                "baseline_material": "research_material_contract_v2", "renderer_math_changed": False}
            and template["materializer"]["dsl_source"] == renderer
            and scope["original_source_pins"].get("deterministic_hypothesis_dsl.py") == EXISTING_V3_RENDERER_SHA
            and scope["replacement_source_pins"].get("deterministic_hypothesis_dsl.py") == EXISTING_V3_RENDERER_SHA,
            "existing_renderer_projection")
    basis = scope["reopen_basis"]
    basis_fields = {"prior_request", "prior_decision", "prior_evidence", "addressed_limitation_sha256"}
    if isinstance(basis, dict) and "negative_interpretation_reference" in basis:
        basis_fields.add("negative_interpretation_reference")
    require(isinstance(basis, dict) and set(basis) == basis_fields, "prompt_reopen_basis")
    request = reference(root, basis["prior_request"])
    decision = reference(root, basis["prior_decision"])
    require(reference(root, scope['policy']) == policy, 'prompt_exact_policy_identity')
    from research_supply_versions import raw_file
    evidence = basis["prior_evidence"]
    require(set(evidence) == {"path", "sha256"}
            and evidence["path"] == str(Path(decision['source_reference']['path']).relative_to(root))
            and evidence['sha256'] == decision['source_reference']['sha256']
            and sha(raw_file(Path(root) / evidence['path'], 524288)) == evidence['sha256'],
            "prompt_exact_original_evidence")
    seq = request.get("sequence")
    require(type(seq) is int and 1 <= seq < policy["budget"]["max_proposals"], "prompt_reopen_sequence")
    directory = "11_packages/research_supply/" + policy["policy_id"] + "/requests/" + str(seq).zfill(3)
    task_id = policy["policy_id"] + "-idea-" + str(seq).zfill(2)
    require(basis["prior_request"]["path"] == directory + "/request.json"
            and basis["prior_decision"]["path"] == directory + "/decision.json"
            and request.get("policy_sha256") == digest(policy)
            and request.get("context_sha256") == digest(request.get("context"))
            and 'request_grammar_projection' not in request.get('context', {})
            and request.get("task", {}).get("task_id") == task_id
            and decision.get("status") in {"EXECUTION_FAILURE", "HONEST_ABSTAIN"}
            and decision.get("source_reference", {}).get("task_id") == task_id
            and decision.get("source_reference", {}).get("economic_evidence") is False,
            "prompt_original_consumption")
    if "negative_interpretation_reference" in basis:
        negative = reference(root, basis["negative_interpretation_reference"])
        require(decision["status"] == "EXECUTION_FAILURE"
                and negative.get("schema_version") == "research_original_format_negative_interpretation_v2"
                and negative.get("status") == "ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION"
                and negative.get("authority_scope") == "GOVERNANCE_ONLY"
                and negative.get("prior_request") == basis["prior_request"]
                and negative.get("prior_decision") == basis["prior_decision"], "prompt_negative_binding")
    limitation = basis["addressed_limitation_sha256"]
    require(isinstance(limitation, str) and len(limitation) == 64
            and all(c in "0123456789abcdef" for c in limitation), "prompt_limitation_hash")


def first_worker_profile(policy):
    import re
    identity=policy.get("worker_identity")
    require(type(identity) is dict and set(identity)=={"version","package_hash","source_hash",
        "manifest_identity_hash"} and identity["version"]==policy.get("worker_version"),
        "first_worker_identity")
    version=re.fullmatch(r"1[.]1[.]23[.]([0-9]+)",str(identity["version"]))
    require(version is not None and int(version[1])>=130,"first_worker_version")
    require(all(type(identity[k]) is str and len(identity[k])==64 and
        all(c in "0123456789abcdef" for c in identity[k])
        for k in ("package_hash","source_hash","manifest_identity_hash")),"first_worker_pins")
    profile=policy.get("research_profile") or {}
    guard={"contract":"qf_research_only_profile_v122","max_requests":1,"max_tokens":8192,
        "max_output_bytes":131072,"timeout_seconds":240,"tools":[],"retries":0}
    completion={"contract":"qf_structured_completion_v130","reasoning_effort":"none",
        "response_format":"json_object","thinking":"disabled"}
    require(profile.get("contract")==guard["contract"] and digest(profile.get("policy"))==digest(guard)
        and digest(profile.get("completion_policy"))==digest(completion) and
        profile.get("completion_policy_sha256")==sha(json.dumps(completion,separators=(",",":")).encode())
        and profile.get("route_selection_basis")=="CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN"
        and all(type(profile.get(k)) is str and len(profile[k])==64 and
            all(c in "0123456789abcdef" for c in profile[k])
            for k in ("guard_sha256","pins_sha256")),"first_worker_profile")
    return True


def resolve_first_transport(root,policy,pointer,ref,value):
    """v5 exact Source24: new first request, distinct acceptance, no fabricated prior."""
    from research_supply_versions import raw_file
    require(set(value)=={"schema_version","scope","acceptance"} and
            value["schema_version"]==FIRST_TRANSPORT_SCHEMA,"first_wrapper")
    scope=value["scope"]
    fields={"schema_version","policy","policy_id","original_descriptors","replacement_descriptors",
            "original_source_pins","replacement_source_pins","effects","base_migration",
            "first_initial_transport"}
    require(type(scope) is dict and set(scope)==fields and scope["schema_version"]==FIRST_TRANSPORT_SCHEMA
        and scope["policy_id"]==policy["policy_id"] and
        scope["policy"]=={k:pointer[k] for k in ("path","sha256")}
        and scope["effects"]==EFFECTS,"first_scope")
    captured={}
    def bound(r):
        v=reference(root,r)
        path=Path(root)/r["path"]
        raw=raw_file(path)
        require(sha(raw)==r["sha256"],"first_reference_drift_after_read")
        captured[str(path)]=raw
        return v
    base=bound(scope["base_migration"])
    base_pins, base_receipts = first_base_epoch(root,base,bound)
    original,replacement=scope["original_source_pins"],scope["replacement_source_pins"]
    require(type(original) is dict and type(replacement) is dict and
        original==base_pins and
        len(original)==len(replacement)==24 and set(original)==set(replacement)
        and {k for k in replacement if original[k]!=replacement[k]}==INITIAL_TRANSPORT_CHANGED,
        "first_exact_source24_three")
    first_worker_profile(policy)
    cap=scope["first_initial_transport"]
    require(type(cap) is dict and set(cap)=={"schema_version","sequence","policy_id",
        "projection_reference","initial_descriptor_reference","worker_qualification"}
        and cap["schema_version"]==FIRST_TRANSPORT_MARKER and type(cap["sequence"]) is int
        and cap["sequence"]==1 and cap["policy_id"]==policy["policy_id"],"first_capability")
    projection=bound(cap["projection_reference"])
    bound(cap["initial_descriptor_reference"])
    worker=bound(cap["worker_qualification"])
    require(type(worker) is dict and set(worker)=={"worker_identity","research_profile","manifest_reference"}
        and worker["worker_identity"]==policy["worker_identity"]
        and digest(worker["research_profile"])==digest(policy["research_profile"]),"first_worker_scope")
    # The genuine current signed scope binds the original manifest bytes AND
    # normalized Worker identity/profile. This carrier does not mint authority.
    # Main must derive these fields from its existing original Worker verifier.
    bound(worker["manifest_reference"])
    require(projection["authority_reference"]==policy["mission_source"]
        and projection["sample_class"]==policy["sample_class"],"first_material_scope")
    require(scope["original_descriptors"]=={k:policy[k] for k in DESCRIPTORS}
        and set(scope["replacement_descriptors"])==set(DESCRIPTORS),"first_descriptors")
    for key in DESCRIPTORS:
        old=bound(scope["original_descriptors"][key])
        new=bound(scope["replacement_descriptors"][key])
        excluded={"sources","version"} if key=="consumer_version" else {"sources"}
        require({k:v for k,v in old.items() if k not in excluded}==
                {k:v for k,v in new.items() if k not in excluded},"first_descriptor_semantics:"+key)
        require(type(old.get("sources")) is list and type(new.get("sources")) is list
            and len({x["path"] for x in old["sources"]})==len(old["sources"])
            and len({x["path"] for x in new["sources"]})==len(new["sources"])
            and {x["path"] for x in old["sources"]}=={x["path"] for x in new["sources"]},
            "first_descriptor_source_set")
        for descriptor,pins in ((old,original),(new,replacement)):
            for row in descriptor["sources"]:
                name=Path(row["path"]).name
                require(row["path"]=="10_scripts/"+name and pins.get(name)==row["sha256"],
                        "first_descriptor_pin:"+key)
    for name,pin in replacement.items():
        require(Path(name).name==name and name.endswith(".py") and
            type(pin) is str and len(pin)==64 and all(c in "0123456789abcdef" for c in pin),
            "first_source_name_or_pin")
        path=Path(root)/"10_scripts"/name
        raw=raw_file(path);require(sha(raw)==pin,"first_source_before_import:"+name)
        captured[str(path)]=raw
    # Both original accepted base and current new acceptance precede imports.
    for parent in base_receipts:
        require(value["acceptance"]!=parent["acceptance"],"first_distinct_acceptance")
        signed_receipt(root,parent["acceptance"],parent["scope"])
    signed_receipt(root,value["acceptance"],scope)
    def close():
        for path,raw in captured.items():
            require(raw_file(Path(path))==raw,"first_late_byte_drift:"+Path(path).name)
        require(reference(root,ref)==value,"first_wrapper_late_drift")
        current=json.loads(raw_file(Path(root)/"09_configs/research_programs_v1.json")).get("development_supply") or {}
        require(current==pointer and reference(root,scope["policy"])==policy,"first_pointer_or_policy_drift")
    close()
    for name,pin in replacement.items():
        module=importlib.import_module(name[:-3]);path=Path(root)/"10_scripts"/name
        require(Path(module.__file__)==path and
            getattr(module,"_QF_VERIFIED_SOURCE_SHA",None)==pin,"first_loaded_source:"+name)
    close()
    return scope


def first_transport_admission(root,policy,sequence,pointer,scope):
    """Separate current runtime qualification; source migration is not runtime."""
    require(type(sequence) is int and sequence==1,"first_runtime_sequence")
    require(pointer.get("initial_transport_admission_enabled") is True,"transport_admission_held")
    wrapper=reference(root,pointer[KEY])
    actor=pointer.get("first_initial_transport_runtime")
    require(type(actor) is dict and actor!=wrapper["acceptance"],"first_separate_runtime_acceptance")
    signature=signed_receipt(root,actor,scope)
    rel=str(Path(signature["manifest_path"]).relative_to(root))
    runtime=reference(root,{"path":rel,"sha256":signature["manifest_sha256"]})
    require(runtime.get("scope")=="SOURCE24_FIRST_INITIAL_TRANSPORT_RUNTIME_V1"
        and runtime.get("registry_role")=="CURRENT_FROZEN_DELIVERY"
        and runtime.get("runtime_qualified") is True
        and runtime.get("initial_transport_admission_enabled") is True
        and runtime.get("policy")==scope["policy"]
        and runtime.get("migration_acceptance")==wrapper["acceptance"]
        and runtime.get("replacement_source_pins")==scope["replacement_source_pins"]
        and runtime.get("new_allocation") is False and runtime.get("economic_allocation") is False,
        "first_runtime_qualification")
    deployment=reference(root,runtime["deployment"])
    require(deployment.get("status")=="SOURCE24_FIRST_TRANSPORT_DEPLOYED_HELD"
        and deployment.get("scope_sha256")==sha(encoded(scope))
        and deployment.get("replacement_source_pins")==scope["replacement_source_pins"],
        "first_runtime_deployment")
    targets=transport_launcher_targets(Path(root))
    require(set(deployment.get("launcher_pins",{}))=={str(p) for p in targets},
        "first_runtime_launchers")
    from research_supply_versions import raw_file
    for target in targets:
        require(sha(raw_file(target))==deployment["launcher_pins"][str(target)],
            "first_runtime_launcher_drift")
    proof=reference(root,runtime["runtime_proof"])
    require(proof.get("status")=="SOURCE24_FIRST_TRANSPORT_INTERFACE_PASS_NO_DISPATCH"
        and proof.get("scope_sha256")==sha(encoded(scope))
        and proof.get("replacement_source_pins")==scope["replacement_source_pins"]
        and proof.get("dispatch") is False and type(proof.get("paid_calls")) is int
        and proof.get("paid_calls")==0 and type(proof.get("Worker_runs")) is int
        and proof.get("Worker_runs")==0,"first_runtime_proof")
    from research_supply_versions import raw_file
    for name,pin in scope["replacement_source_pins"].items():
        require(sha(raw_file(Path(root)/"10_scripts"/name))==pin,"first_runtime_source_drift:"+name)
    current=json.loads(raw_file(Path(root)/"09_configs/research_programs_v1.json")).get("development_supply") or {}
    require(current==pointer and reference(root,pointer[KEY])==wrapper,
        "first_runtime_pointer_drift")
    # Re-hash each pinned runtime descriptor after callbacks; old proof cannot
    # authenticate new bytes even if its registry pointer remains unchanged.
    for r in (actor,{"path":rel,"sha256":signature["manifest_sha256"]},
              runtime["deployment"],runtime["runtime_proof"]):
        reference(root,r)

    return signature["manifest_sha256"]


def first_transport_scope_definition(policy_ref,policy,base_ref,base_wrapper,
                                     replacement_descriptors,candidate_pins,
                                     projection_ref,initial_ref,worker_qualification_ref):
    """Pure review-stage definition; never constructs its own future acceptance."""
    require(base_wrapper.get("schema_version") in {INITIAL_TRANSPORT_SCHEMA,PARENT_SOURCE_EPOCH},
            "first_definition_base")
    original=(base_wrapper["scope"]["replacement_source_pins"] if
        base_wrapper["schema_version"]==INITIAL_TRANSPORT_SCHEMA else base_wrapper["scope"]["source_pins"])
    require(type(original) is dict and len(original)==24 and
        type(candidate_pins) is dict and set(candidate_pins)==INITIAL_TRANSPORT_CHANGED,
        "first_definition_source24")
    replacement=dict(original);replacement.update(candidate_pins)
    require({k for k in original if replacement[k]!=original[k]}==INITIAL_TRANSPORT_CHANGED,
            "first_definition_exact_three_delta")
    first_worker_profile(policy)
    require(set(replacement_descriptors)==set(DESCRIPTORS),"first_definition_descriptors")
    # This immutable scope is reviewed before signatures exist. Main fills the
    # separate wrapper/real current runtime acceptance only in its lawful phase.
    value={"schema_version":FIRST_TRANSPORT_SCHEMA,"policy":policy_ref,"policy_id":policy["policy_id"],
        "original_descriptors":{k:policy[k] for k in DESCRIPTORS},
        "replacement_descriptors":replacement_descriptors,
        "original_source_pins":original,"replacement_source_pins":replacement,
        "effects":dict(EFFECTS),"base_migration":base_ref,"first_initial_transport":{
            "schema_version":FIRST_TRANSPORT_MARKER,"sequence":1,"policy_id":policy["policy_id"],
            "projection_reference":projection_ref,"initial_descriptor_reference":initial_ref,
            "worker_qualification":worker_qualification_ref}}
    return json.loads(encoded(value))


def first_base_epoch(root,base,bound):
    require(set(base)=={"schema_version","scope","acceptance"} and
            base["scope"]["schema_version"]==base["schema_version"],"first_base_shape")
    if base["schema_version"]==INITIAL_TRANSPORT_SCHEMA:
        return base["scope"]["replacement_source_pins"],[base]
    require(base["schema_version"]==PARENT_SOURCE_EPOCH and
        set(base["scope"])=={"schema_version","previous_transport","source_pins","effects"}
        and base["scope"]["effects"]==PARENT_EPOCH_EFFECTS,"first_parent_epoch_shape")
    previous=bound(base["scope"]["previous_transport"])
    require(set(previous)=={"schema_version","scope","acceptance"} and
        previous["schema_version"]==previous["scope"]["schema_version"]==INITIAL_TRANSPORT_SCHEMA
        and base["acceptance"]!=previous["acceptance"],"first_parent_distinct_acceptance")
    old=previous["scope"]["replacement_source_pins"];new=base["scope"]["source_pins"]
    require(type(old) is dict and type(new) is dict and len(old)==len(new)==24
        and set(old)==set(new) and {k for k in old if old[k]!=new[k]}==
            {"research_development_supply.py","research_development_publication.py"},
        "first_parent_epoch_exact_two")
    return new,[previous,base]


def historical_parent_source_epoch_definition(previous_ref,previous_wrapper,parent_source_pins):
    """Pure scope only. Preserve v4 and explicitly qualify the two parent sources."""
    require(previous_wrapper.get("schema_version")==INITIAL_TRANSPORT_SCHEMA,
            "parent_epoch_previous_v4")
    old=previous_wrapper["scope"]["replacement_source_pins"]
    require(type(old) is dict and len(old)==24 and type(parent_source_pins) is dict
        and set(parent_source_pins)=={"research_development_supply.py","research_development_publication.py"},
        "parent_epoch_source24")
    new=dict(old);new.update(parent_source_pins)
    require({k for k in old if new[k]!=old[k]}==set(parent_source_pins),"parent_epoch_exact_two")
    return json.loads(encoded({"schema_version":PARENT_SOURCE_EPOCH,
        "previous_transport":previous_ref,"source_pins":new,"effects":dict(PARENT_EPOCH_EFFECTS)}))
