"""Synthetic, offline calls to the unchanged Source60 strict-validation closure.

No supply/resolver, material-context qualification, package materialization,
resource admission, provider, Worker or generated strategy execution.
"""
import argparse
import ast
import copy
import hashlib
import json
import sys
import types
from contextlib import contextmanager
from pathlib import Path

PINS = {
    "artifact_rebind_template.py": "e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6",
    "research_development_materializer.py": "037686db3f351f63272e09f0ef0701d3a64745041a94463f32e5379c25e1d14f",
    "deterministic_hypothesis_dsl.py": "7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300",
    "research_proposal_interface.py": "19a7e86f78f3732096aab35fd0de55139b50d59417a7dc9e3d4cd2a8ac8773e1",
}
FRAGMENT_SHA = "de4e7826ab6561a50ca6751f0862dda8b2c4ee055614dea02bdc311a5d3330b8"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture_inputs(fragment_path):
    """Project feature/runtime fields; all remaining fields are explicitly synthetic."""
    raw = Path(fragment_path).read_bytes()
    if digest(raw) != FRAGMENT_SHA:
        raise ValueError("strict_probe:fragment_pin_drift")
    fragment = json.loads(raw)
    if fragment.get("status") != "PREPARATION_ONLY" or not fragment.get("not_an_execution_contract"):
        raise ValueError("strict_probe:fragment_class")
    contract = {
        "schema_version": fragment["consumer_schema"],
        "research_only": True, "live_forbidden": True,
        "deploy_forbidden": True, "dry_run_forbidden": True,
        "timeframe": "1h", "startup_candle_count": 240, "can_short": False,
        "features": copy.deepcopy(fragment["features"]),
        "runtime_inputs": copy.deepcopy(fragment["runtime_inputs"]),
        "signals": {"enter_long": {"op": "is_finite", "feature": "basis_z90_full_prior"}},
        "risk": {"stoploss": -0.01, "minimal_roi": {"0": 0.0}},
    }
    return {
        "scope": "SYNTHETIC_NONPRODUCTION_INTERFACE_STRUCTURE_ONLY",
        "status": "PREPARATION_ONLY", "source_fragment_sha256": FRAGMENT_SHA,
        "real_signal_or_financial_risk_choice": False,
        "risk_and_limits_are_parser_fixtures_not_grants": True,
        "manifest_is_synthetic_not_received_original": True,
        "contract": contract,
        "template_params": {
            "pair": "BTC/USDT:USDT", "timerange": "20000111-20000112",
            "informative_pairs": [{"pair": "BTC/USDT:USDT", "timeframe": "1h", "candle_type": "mark"}],
            "strategy_file_content": '@informative("1h", "BTC/USDT:USDT", candle_type="mark", fmt="mark_{column}")\ndef synthetic_binding_only(dataframe, metadata):\n    return dataframe\n',
        },
        "manifest": {"requested_window": {"start_inclusive_ms": 946684800000}},
        "limits": {"max_lookback_bars": 240, "max_loss_fraction": 0.02,
                   "max_roi_fraction": 0.1, "max_roi_minutes": 60},
        "warning": "Synthetic January2000 window/240-hour shape and risk are not evidence of actual archive coverage, economic eligibility or risk authority. No signal is evaluated."
    }


@contextmanager
def real_validator_closure(source_root):
    """Load complete pure dependency modules; bind exact original interface functions.

Only the interface module's authority-bearing unrelated imports are omitted.
require/strict_validate bodies are AST-identical, not reimplemented or mocked.
Their real materializer import resolves to the full byte-pinned original module.
All module registration is private to the one-shot process and restored.
"""
    root = Path(source_root)
    original = {}
    source_receipts = []
    for name, pin in PINS.items():
        path = root / name
        raw = path.read_bytes()
        if digest(raw) != pin:
            raise ValueError("strict_probe:source_pin_drift:" + name)
        original[name] = (path, raw)
        source_receipts.append({"name": name, "path": str(path), "sha256": pin,
                                "size_bytes": len(raw)})
    module_names = [name[:-3] for name in PINS]
    if any(name in sys.modules for name in module_names):
        raise ValueError("strict_probe:module_namespace_already_in_use")
    loaded = {}
    try:
        for name in PINS:
            path, raw = original[name]
            module = types.ModuleType(name[:-3]); module.__file__ = str(path)
            sys.modules[module.__name__] = module
            if name == "research_proposal_interface.py":
                tree = ast.parse(raw, filename=str(path))
                selected = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                            and n.name in {"require", "strict_validate"}]
                if {n.name for n in selected} != {"require", "strict_validate"}:
                    raise ValueError("strict_probe:interface_function_missing")
                closure_tree = ast.Module(body=selected, type_ignores=[])
                exec(compile(closure_tree, str(path), "exec"), module.__dict__)
                source_receipts[-1]["interface_scope"] = "Exact complete require and strict_validate; original bodies unchanged; unrelated module imports excluded"
                source_receipts[-1]["function_ast_sha256"] = digest(ast.dump(closure_tree, include_attributes=False).encode())
                source_receipts[-1]["strict_function_lines"] = [172, 204]
            else:
                # These modules only import stdlib / the pinned pure rebind helper.
                # Their callable materialization/write APIs are never invoked.
                exec(compile(raw, str(path), "exec"), module.__dict__)
            loaded[module.__name__] = module
        yield loaded, source_receipts
    finally:
        for name in module_names:
            sys.modules.pop(name, None)


def call_real(loaded, fixture):
    interface = loaded["research_proposal_interface"]
    materializer = loaded["research_development_materializer"]
    dsl = loaded["deterministic_hypothesis_dsl"]
    targets = {
        interface.strict_validate.__code__: "research_proposal_interface.strict_validate",
        materializer._validate_dsl.__code__: "research_development_materializer._validate_dsl",
        dsl.validate_execution_contract.__code__: "deterministic_hypothesis_dsl.validate_execution_contract",
    }
    trace = []
    def observe(frame, event, arg):
        if event == "call" and frame.f_code in targets:
            trace.append({"function": targets[frame.f_code], "source_file": frame.f_code.co_filename,
                          "source_line": frame.f_code.co_firstlineno})
    old_profile = sys.getprofile()
    try:
        sys.setprofile(observe)
        value = interface.strict_validate(fixture["contract"], dsl,
            fixture["template_params"], fixture["manifest"], fixture["limits"])
        return {"outcome": "STRUCTURE_VALIDATED_SYNTHETIC_ONLY", "trace": trace,
                "validated_feature_names": [f["name"] for f in value["features"]],
                "formal_material_context_verified": False, "formal_admission": False}
    except (ValueError, TypeError, KeyError) as error:
        return {"outcome": "REJECTED", "trace": trace,
                "error_type": type(error).__name__, "reason": str(error),
                "formal_material_context_verified": False, "formal_admission": False}
    finally:
        sys.setprofile(old_profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    args = parser.parse_args()
    fixture = json.loads(args.fixture.read_text())
    if fixture.get("scope") != "SYNTHETIC_NONPRODUCTION_INTERFACE_STRUCTURE_ONLY":
        raise ValueError("strict_probe:fixture_scope")
    with real_validator_closure(args.source_root) as (loaded, sources):
        result = call_real(loaded, fixture)
    print(json.dumps({"status": "PREPARATION_ONLY", "sources": sources, "result": result}, sort_keys=True))
    return 0 if result["outcome"] == "STRUCTURE_VALIDATED_SYNTHETIC_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
