"""Consume an independently accepted, same-policy consumer migration.

No signing, budget mutation, network, task writing or history rewriting.
The original reservation remains authoritative; only named code descriptors
may change after the original Registry has consumed a scoped acceptance.
"""
import importlib
import json
from pathlib import Path

from research_development_supply_contract import sha, encoded

SCHEMA = "research_supply_consumer_migration_v1"
EXPRESSION_SCHEMA = "research_supply_consumer_migration_v2_expression"
PROMPT_CAPABILITY_SCHEMA = "research_supply_consumer_migration_v3_prompt_capability"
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
            and value["schema_version"] in {SCHEMA, EXPRESSION_SCHEMA, PROMPT_CAPABILITY_SCHEMA}, "migration_shape")
    expression = value["schema_version"] == EXPRESSION_SCHEMA
    prompt_projection = value["schema_version"] == PROMPT_CAPABILITY_SCHEMA
    scope = value["scope"]
    fields = {"schema_version", "policy", "policy_id", "original_descriptors",
              "replacement_descriptors", "original_source_pins", "replacement_source_pins", "effects"}
    if expression:
        fields |= {"expression_capability", "renderer_revision"}
    if prompt_projection:
        fields |= {"expression_capability", "renderer_projection", "reopen_basis"}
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
            and scope["policy_id"] == policy["policy_id"] and scope["effects"] == scope_effects(scope),
            "policy_and_effects")
    require(scope["original_descriptors"] == {k: policy[k] for k in DESCRIPTORS}
            and set(scope["replacement_descriptors"]) == set(DESCRIPTORS), "descriptor_binding")
    original, replacement = scope["original_source_pins"], scope["replacement_source_pins"]
    require(isinstance(original, dict) and isinstance(replacement, dict)
            and set(original) <= set(replacement)
            and (set(replacement)-set(original) == {'research_proposal_layout_resume.py',
                'research_proposal_layout_derivation.py','fresh_behavior_identity.py'} if layout else
                 set(replacement) == set(original) if expression or prompt_projection else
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
            if prompt_projection:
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


def renderer_reference(root, policy, context=None):
    """Old requests use retained exact bytes; only explicit new context opts in."""
    scope = resolve(root, policy)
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
