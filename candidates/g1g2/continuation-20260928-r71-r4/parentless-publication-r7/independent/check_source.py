"""Read-only AST probes over retained source and real idea02; no producer imports."""
import ast
import copy
import hashlib
import json
import math
import re
import traceback
import types
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "source"
BUNDLE = HERE.parents[2]
env = dict(ast=ast, copy=copy, hashlib=hashlib, json=json, math=math, re=re,
           Path=Path, datetime=datetime, timezone=timezone)
checks = []


def extract(path, names):
    tree = ast.parse(path.read_bytes(), filename=str(path))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), env)
    return tree


def check(name, condition, **detail):
    assert condition, name
    checks.append(dict(name=name, status="PASS", **detail))


def expect(name, call, exception, message=None):
    try:
        call()
    except exception as exc:
        assert message is None or str(exc) == message, (name, repr(exc))
        checks.append(dict(name=name, status="PASS", observed=type(exc).__name__,
                           message=str(exc), traceback=traceback.format_exc()))
    else:
        raise AssertionError(name + ": expected rejection not raised")


helper = BUNDLE / "fresh-report/10_scripts/artifact_rebind_template.py"
extract(helper, {"canonical", "sha", "digest", "require"})
supply = SOURCE / "10_scripts/research_development_supply.py"
extract(supply, {"load", "checked"})
publication = SOURCE / "10_scripts/research_development_publication.py"
extract(publication, {"template_for_parent", "parent_context"})
materializer = SOURCE / "10_scripts/research_development_materializer.py"
tree = extract(materializer, {"keys", "integer", "number", "_validate_dsl"})
env["COLUMNS"] = {"open", "high", "low", "close", "volume"}
env["encoded"] = lambda v: env["canonical"](v) + b"\n"


def no_write(*args, **kwargs):
    raise AssertionError("unexpected source write reached")


env["frozen"] = no_write
root = SOURCE / "11_packages/research_supply/economic-loop-c01-governed-successor-06"
request_path = root / "requests/002/request.json"
request = env["load"](request_path)
policy = env["load"](root / "policy.json")
evidence_path, = (SOURCE / "03_evidence/inbox").glob("*.json")
evidence = env["load"](evidence_path)
evidence = evidence.get("evidence", evidence)
model = evidence["model_response"]
contract = model["freqtrade_followup"]["execution_contract"]
baseline = env["digest"](contract)
previous = env["load"](env["checked"](SOURCE, request["predecessor_program"]))
base = env["load"](env["checked"](SOURCE, policy["template"]))
trial, = previous["trials"]
task_path = env["checked"](SOURCE, {"path": trial["task_payload_path"], "sha256": trial["task_payload_sha256"]})
env["checked"](SOURCE, {"path": trial["strategy_contract_path"], "sha256": trial["strategy_contract_sha256"]})
check("retained_request_policy_context_and_nonce_binding",
      request["policy_sha256"] == env["digest"](policy)
      and request["context_sha256"] == env["digest"](request["context"])
      and model["challenge_nonce"] == request["task"]["params"]["challenge_nonce"]
      and model["input_request_sha256"] == evidence["input_request_sha256"]
      and evidence["input_artifact"] == request["task"]["params"]["input_artifact"])
check("real_parentless_mechanism_shape",
      request["context"]["parent_trial"] is None
      and request["context"]["parent_lineage"] is None
      and request["context"]["parent_evidence_refs"] == []
      and request["context"]["review_settled"]["parentless"] is True
      and model["freqtrade_followup"]["experiment_kind"] == "MECHANISM"
      and model["freqtrade_followup"]["parent_lineage"] is None)
expect("original_template_selection_stop_iteration", lambda: env["template_for_parent"](
    SOURCE, policy, request, request_path.parent, types.SimpleNamespace()), StopIteration)
expect("parent_context_has_second_unconditional_parent_lookup", lambda: env["parent_context"](
    SOURCE, request, model["freqtrade_followup"], {"task": {"path": str(task_path)}}), StopIteration)
market = base["market_input"]
projection = request["context"]["material_projection"]
predecessor_bundle = env["load"](task_path)["params"]["research_input_artifact"]["bundle_sha256"]
check("predecessor_first_trial_is_not_exact_frozen_bundle",
      market["sha256"] == projection["custody"]["bundle_sha256"] != predecessor_bundle,
      frozen_market_sha256=market["sha256"], predecessor_bundle_sha256=predecessor_bundle,
      source_bundle_present=(SOURCE / market["path"]).exists())
expect("raw_model_rejected_before_template_dependent_validation", lambda: env["_validate_dsl"](
    contract, None, {}, {}, policy["risk_limits"]), ValueError, "dsl_unknown_field")
dsl_path = SOURCE / "10_scripts/deterministic_hypothesis_dsl.py"
dsl = types.ModuleType("independent_retained_dsl")
exec(compile(dsl_path.read_bytes(), str(dsl_path), "exec"), dsl.__dict__)
check("front_shape_validator_accepts_but_does_not_qualify_materialization",
      dsl.validate_execution_contract(contract) == contract)
features = {f["name"]: f for f in contract["features"]}
used = set()


def walk(value):
    if isinstance(value, dict):
        if "feature" in value:
            used.add(value["feature"])
        for v in value.values():
            walk(v)
    elif isinstance(value, list):
        for v in value:
            walk(v)


walk(contract["signals"])
while True:
    old = set(used)
    for name in old:
        walk(features[name])
    if used == old:
        break
check("signal_dependency_graph_never_uses_mark_or_basis",
      "mark_lag" not in used and "basis" not in used
      and features["gap"]["source"] == {"kind": "feature", "feature": "basis_raw"}
      and features["gap"]["transforms"] == [{"op": "difference", "periods": 1}],
      signal_feature_closure=sorted(used), unused_features=sorted(set(features) - used))
rendered = dsl.render_strategy_source("IndependentReadOnlyShape", contract)
check("retained_renderer_difference_is_temporal_diff",
      'return series.diff(int(transform["periods"]))' in rendered)
validator = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_validate_dsl")
start = next(i for i, n in enumerate(validator.body) if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == "lookbacks" for t in n.targets))
loop = validator.body[start:start + 3]
assert isinstance(loop[-1], ast.For)
env.update(value=contract, maximum=policy["risk_limits"]["max_lookback_bars"],
           allowed_informative={"mark_close"}, declared=["mark_close"])
expect("unchanged_composed_lookback_loop_rejects_242", lambda: exec(compile(
    ast.Module(body=loop, type_ignores=[]), str(materializer), "exec"), env),
    ValueError, "composed_lookback_exceeds_policy")
check("exact_rejecting_feature_and_age", env["name"] == "gap_z" and env["age"] == 242,
      feature=env["name"], age=env["age"], maximum=env["maximum"], prior_lookbacks=env["lookbacks"])
check("real_model_object_unchanged", env["digest"](contract) == baseline)
files = sorted(SOURCE.rglob("*")) + [helper, Path(__file__)]
print(json.dumps(dict(scope="local data-free AST/function checks; no publication or canonical authentication; downstream loop isolated without repairing model",
                     checks=checks, passed=len(checks),
                     model_contract_sha256=baseline,
                     source_sha256={str(p): env["sha"](p.read_bytes()) for p in files if p.is_file()}), indent=2))
