"""Versioned, offline preflight for an explicitly allocated proposal interface.

No quota, task, ledger, network or economic authority. The materializer remains
the strict validator; this module brings its contract to the request boundary.
Legacy policies without this binding retain their original request bytes.
"""
import copy
import json
import sys
from pathlib import Path

from research_development_supply_contract import encoded, sha, FOLLOWUP_FIELDS
from research_development_material_reopen import read_reference, json_reference

SCHEMA = "research_proposal_interface_v2"
LEGACY_SCHEMA = "research_proposal_interface_v1"
REQUEST_GRAMMAR = {
    "schema_version": "research_request_grammar_projection_v1",
    "capability_source": "authenticated_validator_inputs_renderer_behavior",
    "v3_operators": ["add", "subtract", "divide"],
    "historical_renderer": "retain_exact_v2_grammar",
    "prospective_context_field": "request_grammar_projection",
    "changes_old_requests": False,
}
SOURCES = (
    "research_proposal_interface.py", "research_development_supply.py",
    "research_development_supply_contract.py", "research_development_materializer.py",
    "deterministic_hypothesis_dsl.py", "research_material_projection.py",
)
RULES = {
    "root_fields": "schema_version research_only live_forbidden deploy_forbidden dry_run_forbidden timeframe startup_candle_count features runtime_inputs signals risk can_short builder_translation_contract_sha256".split(),
    "feature_fields": ["name", "source", "transforms"],
    "candle_or_informative_source_fields": ["kind", "column", "lag_buckets"],
    "feature_source_fields": ["kind", "feature"],
    "followup_fields": sorted(FOLLOWUP_FIELDS),
    "startup_candle_count": [24, 240],
    "lookback": {
        "raw_source": "lag_buckets >= 1",
        "feature_source": "inherited parent age",
        "difference_or_pct_change": "age += periods",
        "rolling": "age += window - 1 + baseline_lag; full windows only",
        "multiply_feature": "age = max(age, referenced_feature_age)",
        "v3_arithmetic_feature": "add/subtract/divide: age = max(age, prior feature age); no fill",
        "limit": "every feature age <= frozen policy.max_lookback_bars",
    },
    "feature_use": "all declared features must reach at least one signal via dependency edges",
    "narrative": "hypothesis must match executed math; graph reachability is necessary, not proof of prose equivalence",
    "economic_effect": "none; proposal rejection is not economic rejection",
}


class InterfaceDrift(RuntimeError):
    """A source/custody fault must not consume a proposal as an economic verdict."""


def require(ok, reason):
    if not ok:
        raise ValueError("proposal_interface:" + reason)


def interface_descriptor(root):
    root = Path(root)
    refs = []
    for name in SOURCES:
        path = root / "10_scripts" / name
        require(path.is_file() and path.resolve() == path and path.stat().st_size < 524288,
                "source_path:" + name)
        refs.append({"path": str(path.relative_to(root)), "sha256": sha(path.read_bytes())})
    return {"schema_version": SCHEMA, "rules": copy.deepcopy(RULES), "sources": refs,
            "does_not_guarantee_valid_model_output": True, "changes_old_requests": False,
            "request_grammar": copy.deepcopy(REQUEST_GRAMMAR)}


def _verify_interface(root, policy):
    ref = policy.get("proposal_interface")
    require(isinstance(ref, dict), "binding_required")
    from research_supply_migration import descriptor
    spec = descriptor(root, policy, "proposal_interface")
    require(spec == interface_descriptor(root), "source_or_contract_drift")
    import research_development_materializer as materializer
    import research_development_supply_contract as contract
    import research_material_projection as projection
    import deterministic_hypothesis_dsl as dsl
    import research_development_supply as supply
    modules = (("research_proposal_interface.py", sys.modules[__name__]),
               ("research_development_supply.py", supply))
    modules += tuple((Path(m.__file__).name, m) for m in (materializer, contract, projection, dsl))
    for name, module in modules:
        file = Path(module.__file__)
        expected = next(r for r in spec["sources"] if Path(r["path"]).name == name)
        require(sha(file.read_bytes()) == expected["sha256"], "loaded_source_drift:" + name)
    return spec


def verify_interface(root, policy):
    try:
        return _verify_interface(root, policy)
    except (ValueError, KeyError, TypeError, OSError, StopIteration) as exc:
        raise InterfaceDrift(str(exc)) from exc


def verify_registration_qualification(root, qualification_ref, *, expected):
    """Consume the existing signed scoped disposition, never sign one here.

    Historical replay binds frozen source/receipt bytes, not today's pointer.
    The allocation adapter separately checks current code before live admission.
    """
    root = Path(root)
    value = json_reference(root, qualification_ref)
    require(value == expected, "qualification_exact_binding")
    proof = json_reference(root, value["a1_qualification"])
    require(proof.get("status") == "QUALIFIED" and proof.get("economic_execution") is False
            and proof.get("source_pins") == value["source_pins"], "a1_source_qualification")
    accepted = json_reference(root, value["adapter_qualification"])
    require(set(accepted) == {"schema_version", "signature", "registry_readback"}
            and accepted["schema_version"] == "proposal_interface_scoped_acceptance_v1",
            "acceptance_receipt_schema")
    sig_ref = accepted["signature"]
    require(Path(sig_ref["path"]).parent == Path("15_hub_acceptance"), "signature_authority_path")
    signature = json_reference(root, sig_ref)
    import canonical_delivery_registry as registry
    require(not registry.acceptance_contract_errors(signature), "independent_signature_invalid")
    require(signature["reviewed_by"] == "cloud-hub-01 / Hermes", "independent_actor")
    manifest_path = Path(signature["manifest_path"]).relative_to(root)
    manifest = json_reference(root, {"path": str(manifest_path), "sha256": signature["manifest_sha256"]})
    require(manifest.get("qualification_bindings") == {
        "decision": value["decision"], "receiving": value["receiving"],
        "predecessor_policy": value["predecessor_policy"], "material": value["material"],
        "proposal_interface": value["proposal_interface"], "source_pins": value["source_pins"],
        "a1_qualification": value["a1_qualification"]}, "signed_scope_mismatch")
    row = json_reference(root, accepted["registry_readback"])
    require(row.get("manifest_sha256") == signature["manifest_sha256"]
            and row.get("canonical_accepted") is True
            and row.get("canonical_revalidation_required") is False
            and row.get("canonical_decision") == signature["decision"]
            and row.get("acceptance_evidence_path") == str(root / sig_ref["path"])
            and row.get("acceptance_evidence_sha256") == sig_ref["sha256"], "registry_consumption_mismatch")
    identity = registry.manifest_identity(root / manifest_path,
        root_binding=signature["active_root_sha256"])
    require(all(row.get(k) == v == signature.get(k) for k, v in identity.items()),
            "registry_identity_mismatch")
    require(row.get("event_type") == "CANONICAL_ACCEPTED"
            and row.get("status") == "CANONICAL_ACCEPTED"
            and row.get("source") == "signed_hub_acceptance_v3"
            and all(row.get(k) == signature[k] for k in
                    ("reviewed_by", "reviewed_at", "p0_snapshot_sha256",
                     "p1_snapshot_sha256", "p2_snapshot_sha256")), "registry_event_contract")
    # A caller-owned snapshot is custody, not proof that consumption occurred.
    # Look up this exact immutable event in the original append-only Registry.
    ledger = root / "14_ledgers/canonical_delivery_registry.jsonl"
    require(ledger.is_file() and ledger.resolve() == ledger
            and isinstance(row.get("event_id"), str), "registry_authority_missing")
    found = False
    with ledger.open("rb") as stream:
        while True:
            raw = stream.readline(262145)
            if not raw:
                break
            require(len(raw) <= 262144 and stream.tell() <= 268435456,
                    "registry_bounded_lookup_exceeded")
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event.get("event_id") == row["event_id"]:
                require(event == row, "registry_custody_mismatch")
                found = True
                break
    require(found, "registry_consumption_not_found")
    return value


def strict_validate(contract, dsl, params, manifest, limits):
    from research_development_materializer import _validate_dsl
    value = _validate_dsl(contract, dsl, params, manifest, limits)
    require(type(value.get("startup_candle_count")) is int
            and 24 <= value["startup_candle_count"] <= 240, "startup_range")
    dependencies = {}
    for row in value["features"]:
        source = row["source"]
        parents = {source["feature"]} if source["kind"] == "feature" else set()
        parents.update(t["feature"] for t in row.get("transforms", [])
                       if t["op"] in {"multiply", "add", "subtract", "divide"} and "feature" in t)
        dependencies[row["name"]] = parents
    used = set()
    def visit(node):
        if node is None:
            return
        if "feature" in node:
            used.add(node["feature"])
        for child in node.get("args", []):
            visit(child)
        if "arg" in node:
            visit(node["arg"])
    for node in value["signals"].values():
        visit(node)
    pending = list(used)
    while pending:
        for parent in dependencies[pending.pop()]:
            if parent not in used:
                used.add(parent)
                pending.append(parent)
    unused = sorted(set(dependencies) - used)
    require(not unused, "declared_features_not_executed:" + ",".join(unused))
    return value


def _validator_inputs(root, policy, context):
    from research_development_material_reopen import verify_material_context
    from research_development_materializer import _dsl_module
    proof = verify_material_context(root, policy, context)
    refs = proof["descriptor"]["source_inputs"]
    task = json_reference(root, refs["task"])
    manifest = json_reference(root, refs["manifest"])
    from research_supply_migration import renderer_reference
    dref = renderer_reference(root, policy, context)
    read_reference(root, dref)
    dsl = _dsl_module({**dref, "path": str(Path(root) / dref["path"])})
    return dsl, task["params"], manifest, policy["risk_limits"]


def validator_inputs(root, policy, context):
    try:
        return _validator_inputs(root, policy, context)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise InterfaceDrift(str(exc)) from exc


def grammar(scope, expression_v3=False, *, prospective=False):
    from research_development_supply_contract import typed_dsl_guidance_v2
    base = typed_dsl_guidance_v2(scope)
    if expression_v3:
        # Read the typed skeleton as JSON; never reinterpret model prose.
        marker = 'Typed skeleton: '
        require(base.count(marker) == 1, 'guidance_skeleton_anchor')
        prefix, tail = base.split(marker)
        skeleton, offset = json.JSONDecoder().raw_decode(tail)
        require(skeleton['schema_version'] == 'deterministic_hypothesis_dsl_v2', 'guidance_skeleton_version')
        skeleton['schema_version'] = 'deterministic_hypothesis_dsl_v3'
        base = prefix + marker + json.dumps(skeleton, sort_keys=True, separators=(',', ':')) + tail[offset:]
        base += (' Explicit arithmetic v3: {op:add|subtract,feature:PRIOR F} OR '
                 '{op:add|subtract,value:finite V}; {op:divide,feature:PRIOR F,'
                 'zero_denominator_policy:propagate_missing_no_fill} OR '
                 '{op:divide,value:finite nonzero V,zero_denominator_policy:propagate_missing_no_fill}. '
                 'Exactly one operand. Cross-feature operations inherit max operand lookback; '
                 'zero denominator/nonfinite operand/nonfinite output -> missing, never fill/clamp. '
                 'A ratio is x/y, subtraction x-y; temporal pct_change/difference retain their temporal meaning. ')
    # The same final validator rejects these additions; no silent normalization.
    pin = ("Interface " + (SCHEMA if expression_v3 else LEGACY_SCHEMA) + ". STRICT execution_contract root keys ONLY: "
           + ",".join(RULES["root_fields"]) + ". Feature keys ONLY:name,source,transforms. "
           "Source keys ONLY candle/informative:{kind,column,lag_buckets}, feature:{kind,feature}. "
           "DO NOT place fees, funding, stake, leverage or prose inside the execution_contract. "
           "startup_candle_count=240. Path lookback: source lag; difference/pct_change add periods; "
           "each rolling adds window-1+baseline_lag; multiply by prior feature takes max of both ages. "
           "Every path <=240, not each window independently. Every declared feature must contribute "
           "directly or transitively to a signal; an unused mark feature does not implement a mark relation. "
           "Temporal difference is NOT close-minus-mark. Match the described mechanism to actual math; "
           "unsupported relation => abstain, never replace it with a different calculation. ")
    projection = ("Request grammar projection " + REQUEST_GRAMMAR["schema_version"] + ". "
        "Response envelope keys ONLY: mechanism_class,hypothesis,directional_bias,abstain,evidence_used,"
        "uncertainty,falsifiers,data_limitations,freqtrade_followup,challenge_nonce,input_request_sha256,"
        "non_fixture_guard. No extra keys; in particular do not emit a type field. ")
    return (projection if prospective else "") + pin + base


def fixture(scope, expression_v3=False):
    value = {"schema_version": "deterministic_hypothesis_dsl_v2", "research_only": True,
            "live_forbidden": True, "deploy_forbidden": True, "dry_run_forbidden": True,
            "timeframe": "1h", "startup_candle_count": 240, "can_short": True,
            "runtime_inputs": {"informative_pairs": copy.deepcopy(scope["informative_pairs"]),
                "informative_columns": list(scope["informative"]), "sidecar_fields": [],
                "data_quality": {"schema_version": "feature_sidecar_data_quality_v2",
                    "missing_value_policy": "propagate_missing_no_fill",
                    "sidecar_payload_schema": "quant_fabric_feature_sidecar_v2"}},
            "features": [{"name": "shape_only", "source": {"kind": "candle", "column": "close",
                "lag_buckets": 1}, "transforms": [{"op": "pct_change", "periods": 1}]}],
            "signals": {"enter_long": {"op": "gt", "feature": "shape_only", "value": 0},
                "enter_short": None, "exit_long": {"op": "lt", "feature": "shape_only", "value": 0},
                "exit_short": None}, "risk": {"stoploss": -0.05, "minimal_roi": {"0": 0.05}}}

    if expression_v3:
        value["schema_version"] = "deterministic_hypothesis_dsl_v3"
        value["features"] = [
            {"name": "left", "source": {"kind": "candle", "column": "close", "lag_buckets": 1},
             "transforms": []},
            {"name": "right", "source": {"kind": "candle", "column": "open", "lag_buckets": 1},
             "transforms": []},
            {"name": "shape_only", "source": {"kind": "feature", "feature": "left"},
             "transforms": [{"op": "add", "feature": "right"},
                {"op": "subtract", "feature": "right"},
                {"op": "divide", "feature": "right", "zero_denominator_policy": "propagate_missing_no_fill"},
                {"op": "add", "value": 1}, {"op": "subtract", "value": 1},
                {"op": "divide", "value": 2, "zero_denominator_policy": "propagate_missing_no_fill"}]}]
    return value


def request_expression_v3(scope, inputs):
    """Probe only the renderer already authenticated by validator_inputs."""
    dsl = inputs[0]
    probe = fixture(scope)
    probe["schema_version"] = "deterministic_hypothesis_dsl_v3"
    try:
        dsl.validate_execution_contract(probe)
    except dsl.ContractError as exc:
        if str(exc) == "execution_contract_schema_invalid":
            return False
        raise InterfaceDrift("request_grammar_capability:" + str(exc)) from exc
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        raise InterfaceDrift("request_grammar_capability:" + str(exc)) from exc
    try:
        value = fixture(scope, expression_v3=True)
        checked = strict_validate(value, *inputs)
        require(checked == value, "request_grammar_probe_normalized")
        source = dsl.render_strategy_source("RequestGrammarCapabilityProbe", checked)
        require(isinstance(source, str) and bool(source.strip()), "request_grammar_renderer_empty")
        compile(source, "<request-grammar-capability-probe>", "exec")
    except (ValueError, KeyError, TypeError, OSError, SyntaxError, AttributeError) as exc:
        raise InterfaceDrift("request_grammar_capability:" + str(exc)) from exc
    return True


def build_request(root, policy, sequence, context, observations):
    if "proposal_interface" not in policy:
        from research_development_supply_contract import model_request
        return model_request(policy, sequence, context, observations)
    verify_interface(root, policy)
    scope = context["material_projection"]["feature_scope"]
    inputs = validator_inputs(root, policy, context)
    expression_v3 = projected_request_expression_v3(root, policy, context, scope, inputs)
    strict_validate(fixture(scope), *inputs)
    from research_material_projection import build_initial_material_request, build_material_request, request_transport_proof
    builder = build_material_request if "material_reopen" in context else build_initial_material_request
    task = builder(policy, sequence, context, observations,
                   grammar(scope, expression_v3=expression_v3,
                           prospective="request_grammar_projection" in context))
    request_transport_proof(task)
    return task


def projected_request_expression_v3(root, policy, context, scope, inputs, historical_v3=False):
    # Existing contexts retain their original route even with a v3 template.
    if "request_grammar_projection" not in context:
        return historical_v3
    try:
        from research_supply_migration import renderer_reference
        renderer = renderer_reference(root, policy, context)
        read_reference(root, renderer)
        expected = {"schema_version": REQUEST_GRAMMAR["schema_version"],
                    "execution_schema": "deterministic_hypothesis_dsl_v3",
                    "renderer": renderer}
        require(context["request_grammar_projection"] == expected, "request_grammar_projection_identity")
        require(request_expression_v3(scope, inputs), "request_grammar_v3_unavailable")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise InterfaceDrift("request_grammar_projection:" + str(exc)) from exc
    return True


def validate_received(root, policy, request, model):
    if "proposal_interface" not in policy:
        return
    verify_interface(root, policy)
    if isinstance(model, dict) and model.get("abstain") is True:
        return
    follow = model.get("freqtrade_followup") if isinstance(model, dict) else None
    require(isinstance(follow, dict) and set(follow) == FOLLOWUP_FIELDS, "exact_followup_fields")
    strict_validate(follow.get("execution_contract"), *validator_inputs(root, policy, request["context"]))
