"""Offline, opt-in request contract. No scheduling or economic authority.

Keep research_proposal_interface v1 installed unchanged. A future caller must
explicitly route through these entrypoints AND bind material_contract in a new
policy. Unbound callers delegate byte-for-byte to the old interface.
"""
from datetime import datetime, timezone
import importlib
from pathlib import Path
import sys
import json
import copy

import research_proposal_interface as legacy
import research_development_material_reopen as reopen
import research_material_projection as projection
from research_development_supply_contract import encoded, sha

SCHEMA = "research_material_contract_v2"
LEGACY_SCHEMA = "research_material_contract_v1"
KEY = "material_contract"
HOUR = 3600000
SAMPLE = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
SOURCES = legacy.SOURCES + (
    "research_development_material_reopen.py", "research_material_contract.py",
)
TRANSFORMS = {
    "abs": "abs(x)",
    "clip": "clip x to lower/upper; at least one bound",
    "difference": "x[t] - x[t-periods]; temporal, NOT cross-feature subtraction",
    "log": "log(max(x, floor)); floor defaults to 1e-12 and must be positive",
    "multiply": "x * prior feature OR x * finite scalar; not a ratio",
    "pct_change": "x[t] / x[t-periods] - 1; temporal; fill_method=None in DSL v2",
    "rolling_mean": "rolling(window,min_periods=window).mean().shift(baseline_lag)",
    "rolling_std": "rolling(window,min_periods=window).std(ddof=1).shift(baseline_lag)",
    "rolling_z": "(x - prior rolling mean) / prior rolling std(ddof=1); zero std -> missing; baseline_lag>=1; mean/std are internal, not extra declared nodes",
}
EXPRESSION_TRANSFORMS = {
    "add": "x + prior feature OR finite scalar; nonfinite -> missing",
    "subtract": "x - prior feature OR finite scalar; nonfinite -> missing",
    "divide": "x / prior feature OR finite nonzero scalar; mandatory zero_denominator_policy=propagate_missing_no_fill; zero/nonfinite input or output -> missing",
}


def require(ok, reason):
    if not ok:
        raise ValueError("material_contract:" + reason)


def descriptor(root):
    """Candidate source pin only; not a qualification or authorization receipt."""
    root = Path(root)
    sources = []
    for name in SOURCES:
        path = root / "10_scripts" / name
        require(path.is_file() and path.resolve() == path
                and path.stat().st_size < 524288, "source_path:" + name)
        sources.append({"path": "10_scripts/" + name, "sha256": sha(path.read_bytes())})
    return {"schema_version": SCHEMA, "sources": sources,
            "request_grammar": copy.deepcopy(legacy.REQUEST_GRAMMAR)}


def verify_binding(root, policy):
    require("proposal_interface" in policy, "legacy_interface_pin_required")
    legacy.verify_interface(root, policy)
    from research_supply_migration import descriptor as migrated_descriptor
    spec = migrated_descriptor(root, policy, KEY)
    require(spec == descriptor(root), "source_or_version_drift")
    for ref in spec["sources"]:
        name = Path(ref["path"]).stem
        module = sys.modules[__name__] if name == "research_material_contract" else importlib.import_module(name)
        require(sha(Path(module.__file__).read_bytes()) == ref["sha256"],
                "loaded_source_drift:" + name)
    # The materializer selects its renderer through the frozen template. The
    # imported renderer pin alone does not establish that selection's identity.
    from research_supply_migration import renderer_reference
    renderer = renderer_reference(root, policy)
    expected = next(ref["sha256"] for ref in spec["sources"]
                    if Path(ref["path"]).name == "deterministic_hypothesis_dsl.py")
    require(renderer["sha256"] == expected, "template_renderer_mismatch")
    reopen.read_reference(root, renderer)


def _summary(proof, manifest, task, limits, expression_v3=False):
    """Private: called only AFTER full initial-context reconstruction succeeds."""
    material = proof["projection"]
    params = task["params"]
    require(material["sample_class"] == SAMPLE, "sample_class")
    require(material["time_semantics"]["no_fill"] is True, "fill_forbidden")
    for key in ("source_identity", "source_provenance", "producer_node"):
        require(bool(manifest.get(key)), "provenance_missing:" + key)
    require(bool(manifest.get("acquisition", {}).get("acquired_at_utc")),
            "provenance_missing:acquisition")
    window = manifest["requested_window"]
    start, end = window["start_inclusive_ms"], window["end_exclusive_ms"]
    research_start, research_end = (
        int(datetime.strptime(part, "%Y%m%d").replace(tzinfo=timezone.utc).timestamp() * 1000)
        for part in params["timerange"].split("-"))
    require(type(start) is int and type(end) is int and start <= research_start < end
            and end == research_end and start % HOUR == end % HOUR == 0,
            "execution_window_binding")
    # v1 intentionally matches the inherited 240-bar grammar, not arbitrary caps.
    require(type(limits.get("max_lookback_bars")) is int
            and limits["max_lookback_bars"] == 240, "unsupported_lookback_policy")
    require((research_start - start) // HOUR >= 240, "startup_history_insufficient")
    scope = material["feature_scope"]
    require(scope.get("sidecars") == [], "sidecars_not_supported")
    members = []
    selected = [material["ohlcv"]] + material.get("feature_materials", [])
    require(len(selected) == (2 if scope.get("informative") else 1), "feature_coverage_missing")
    for item in selected:
        component = next(c for c in manifest["components"]
                         if c["artifact_path"] == item["member_path"])
        require(component["component"] in {"ohlcv", "mark"}
                and component["sha256"] == item["member_sha256"]
                and component["expected_cadence_ms"] == HOUR
                and component["timestamp_alignment"] == "exact"
                and component["coverage"]["start_inclusive_ms"] == start
                and component["coverage"]["end_exclusive_ms"] == end,
                "feature_coverage_binding")
        require(isinstance(component.get("source"), dict) and bool(component["source"]),
                "provenance_missing:" + component["component"])
        members.append({"component": component["component"],
                        "member_path": item["member_path"], "sha256": item["member_sha256"]})
    rows = material["ohlcv"]["rows"]
    return {
        "schema_version": SCHEMA if expression_v3 else LEGACY_SCHEMA,
        "model_preview": {"projection_rows": len(rows), "start_inclusive_ms": rows[0][0],
                          "end_exclusive_ms": rows[-1][0] + HOUR,
                          "role": "EXPOSED_PREVIEW_NOT_EXECUTION_HISTORY"},
        "verified_archive_coverage": {
            "verification": "hash_bound_full_archive_reconstruction_and_every_timestamp_grid_check",
            "start_inclusive_ms": start, "end_exclusive_ms": end,
            "research_start_inclusive_ms": research_start,
            "research_bars": (end - research_start) // HOUR,
            "startup_history_bars": (research_start - start) // HOUR,
            "total_member_bars": (end - start) // HOUR,
            "cadence_ms": HOUR, "members": members,
            "source_inputs_sha256": {k: v["sha256"] for k, v in proof["descriptor"]["source_inputs"].items()},
            "projection_sha256": proof["descriptor"]["projection_reference"]["sha256"],
            "scope": "retained input coverage, NOT a claim that an economic run occurred",
        },
        "max_composed_lookback_bars": 240,
        "preview_rows_are_not_a_lookback_cap": True,
        "sample_class": SAMPLE,
        "material_role": "REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION",
        "historical_as_of_revision_availability": "NOT_PROVEN_BY_RETAINED_ARCHIVE",
        "coverage_does_not_prove": ["economic_value", "independent_OOS", "all_transformed_values_finite",
                                    "general_prose_math_equivalence", "capacity_or_dispatch_authority"],
    }


def verified_material(root, policy, context):
    """Missing bytes/provenance is an engineering fault, never a paid rejection."""
    try:
        verify_binding(root, policy)
        # This existing helper verifies all three source byte hashes, reconstructs
        # the projection, and checks every full-member timestamp and finite value.
        # full_member_rows, a caller status flag, or a certificate alone cannot pass.
        proof = reopen.verify_material_context(root, policy, context)
        refs = proof["descriptor"]["source_inputs"]
        manifest = reopen.json_reference(root, refs["manifest"])
        task = reopen.json_reference(root, refs["task"])
        return _summary(proof, manifest, task, policy["risk_limits"], "expression_capability" in context)
    except (ValueError, KeyError, TypeError, OSError, StopIteration) as exc:
        raise legacy.InterfaceDrift(str(exc)) from exc


def grammar(scope, material, custody_view=False, expression_v3=False, *, prospective=False):
    model_material = copy.deepcopy(material)
    if custody_view:
        coverage = model_material['verified_archive_coverage']
        # Full custody stays in the verified projection; no data values move.
        coverage.pop('source_inputs_sha256')
        coverage.pop('projection_sha256')
        for member in coverage['members']:
            member.pop('sha256')
        model_material['custody_view'] = 'model_custody_view_v2: full hashes verified in the frozen source projection bound by frozen_material_projection.projection_reference; input_request_sha256 binds this transport'
    def render(value):
        return (json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
                if custody_view else encoded(value).decode().strip())
    if expression_v3:
        return ('Material contract '+SCHEMA+'. Explicit DSL v3 is required for cross-feature '
            'add/subtract/divide. x+y, x-y and x/y retain exact operand order; temporal '
            'difference/pct_change do not substitute for them. Prior declared feature operands only. '
            'Zero/nonfinite denominator or nonfinite arithmetic output -> missing, never fill/clamp. '
            'rolling_z=(x-prior full-window mean)/prior full-window std(ddof=1), default baseline_lag=1; '
            'zero std -> missing. rolling_mean/std default baseline_lag=0; log floor defaults1e-12. '
            'Every declared node reaches a signal; no not. Raw source lag>=1; full windows; '
            'max composed lookback240 uses verified executor history, not preview length. '
            'Preview cannot estimate unseen-window statistics; historical as-of revisions remain unproven. '
            'Parent code is context, not extra permission; funding stays cost events. '
            'Material summary: '+render(model_material)+'. '+legacy.grammar(scope,True,prospective=prospective))
    description = (
        "Material contract " + (SCHEMA if expression_v3 else LEGACY_SCHEMA) + ". Permitted transform math (x is current series): "
        + render(TRANSFORMS | EXPRESSION_TRANSFORMS if expression_v3 else TRANSFORMS) + ". "
        + ("Cross-feature add/subtract/divide are explicit DSL v3 only, with prior operands and no fill. "
           if expression_v3 else "No cross-feature divide/ratio/subtract/add operator; only multiply is binary across features. ") +
        "A temporal pct_change is NOT futures/mark ratio. A parent excerpt adds no DSL permission. "
        "If your hypothesis requires unsupported math, abstain; never substitute product, rename it, "
        "or silently rewrite the economic hypothesis. Reachability is necessary, not proof of narrative equivalence. "
        "Signals compare a feature to a finite scalar, never to another feature. 'not' is forbidden. "
        "Rolling mean/std baseline_lag defaults to 0; rolling_z defaults to 1; min_periods must equal window. "
        "Every declared node must reach a signal. Do not declare standalone mean/std just to describe rolling_z. "
        "The model sees only the transmitted preview. Verified archive coverage below was checked from source "
        "bytes, not inferred from row counts. No full rows in prompt requirement. Lookback uses verified "
        "execution history and the unchanged policy bound, NOT preview length. Preview alone cannot estimate "
        "unseen-window statistics; coverage proves input availability only. Missing provenance stops request "
        "construction. Full windows/no fill/lag>=1 remain required; transformed NaNs can still occur. "
        "Verified material summary: " + render(model_material) + ". "
    )
    return description + legacy.grammar(scope, expression_v3, prospective=prospective)


def build_request(root, policy, sequence, context, observations):
    if KEY not in policy:
        return legacy.build_request(root, policy, sequence, context, observations)
    material = verified_material(root, policy, context)
    scope = context["material_projection"]["feature_scope"]
    inputs = legacy.validator_inputs(root, policy, context)
    expression_v3 = legacy.projected_request_expression_v3(
        root, policy, context, scope, inputs, historical_v3="expression_capability" in context)
    legacy.strict_validate(legacy.fixture(scope), *inputs)
    builder = (projection.build_material_request if "material_reopen" in context
               else projection.build_initial_material_request)
    task = builder(
        policy, sequence, context, observations,
        grammar(scope, material, projection.lossless_v2_enabled(policy, context)
                or projection.expression_lossless_enabled(policy, context), expression_v3,
                prospective="request_grammar_projection" in context))
    projection.request_transport_proof(task)
    return task


def validate_received(root, policy, request, model):
    if KEY not in policy:
        return legacy.validate_received(root, policy, request, model)
    verified_material(root, policy, request["context"])
    # Do not modify the proposal, interpret prose with regex, prune unreachable
    # nodes, or loosen legacy mathematical/sample validation.
    return legacy.validate_received(root, policy, request, model)
