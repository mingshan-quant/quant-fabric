"""Read-only interface shape preflight. No authority, dispatch or validation calls."""
import ast
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
P = HERE.parent
REPO = next(parent for parent in P.parents
            if (parent / "runtime/hub/research_development_supply_contract.py").is_file())
INPUTS = json.loads((HERE / "source-inputs.json").read_text())


def checked(relative):
    row = next(row for row in INPUTS["files"] if row["path"] == relative)
    path = REPO / relative
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise RuntimeError("preflight_input_pin_drift:" + relative)
    return path, row["sha256"]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


def check():
    supply_path, supply_pin = checked(str((P / "candidate/research_development_supply.py").relative_to(REPO)))
    dependency = INPUTS["offline_retained_dependency"]
    reopen_path, reopen_pin = checked(dependency["fixture_path"])
    baseline_path, baseline_pin = checked(str((P.parent / "transition/baseline/research_development_material_reopen.py").relative_to(REPO)))
    contract_path, _ = checked("runtime/hub/research_development_supply_contract.py")
    tree = ast.parse(supply_path.read_bytes())
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "verify_initial_context"]
    if len(calls) != 1 or ast.unparse(calls[0]) != (
            "verify_initial_context(root, policy, context, for_admission=for_admission)"):
        raise RuntimeError("preflight_exact_candidate_call_changed")
    imports = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
               and node.module == "research_development_material_reopen"
               and any(alias.name == "prospective_request_grammar" for alias in node.names)]
    if len(imports) != 1:
        raise RuntimeError("preflight_exact_candidate_grammar_import_changed")
    # Both pinned modules have reviewed standard-library-only top-level behavior.
    # Neither verifier nor grammar function is executed; no policy/receipt stubs.
    module("research_development_supply_contract", contract_path)
    reopen = module("_offline_available_reopen_preflight", reopen_path)
    verifier = getattr(reopen, "verify_initial_context", None)
    signature = str(inspect.signature(verifier)) if callable(verifier) else None
    binding_error = None
    if callable(verifier):
        try:
            inspect.signature(verifier).bind(None, {}, {}, for_admission=True)
        except TypeError as error:
            binding_error = str(error)
    else:
        binding_error = "verify_initial_context is not callable"
    grammar_callable = callable(getattr(reopen, "prospective_request_grammar", None))
    baseline = module("_offline_old_baseline_reopen_preflight", baseline_path)
    baseline_signature = inspect.signature(baseline.verify_initial_context)
    try:
        baseline_signature.bind(None, {}, {}, for_admission=True)
    except TypeError as error:
        baseline_error = str(error)
    else:
        raise RuntimeError("preflight_baseline_counterexample_changed")
    blocked = binding_error is not None or not grammar_callable
    return {
        "schema": "quant-fabric/source24-reopen-interface-preflight/1",
        "status": "BLOCKED_RETAINED_REOPEN_INTERFACE" if blocked else
                  "INTERFACE_SHAPE_MATCH_ONLY_NOT_ACCEPTANCE",
        "source_commit": INPUTS["source_commit"],
        "candidate_supply_sha256": supply_pin,
        "candidate_call": ast.unparse(calls[0]),
        "candidate_call_line": calls[0].lineno,
        "candidate_grammar_import_line": imports[0].lineno,
        "available_reopen_role": "VERIFIED_REPOSITORY_BYTES_OFFLINE_RETAINED_DEPENDENCY_ALIAS",
        "available_reopen_sha256": reopen_pin,
        "available_verify_initial_context_signature": signature,
        "keyword_bind_error": binding_error,
        "prospective_request_grammar_callable": grammar_callable,
        "expected_retained_source_name": "research_development_material_reopen.py",
        "expected_retained_source_sha256": dependency["sha256"],
        "expected_hash_status": "VERIFIED_REPOSITORY_BYTES_MATCH_PARENT_H65_PIN_FULL_SOURCE60_UNAUTHENTICATED",
        "retained_dependency_mapping": dependency,
        "baseline_negative_evidence": {
            "sha256": baseline_pin,
            "verify_initial_context_signature": str(baseline_signature),
            "keyword_bind_error": baseline_error,
            "prospective_request_grammar_callable": callable(getattr(baseline, "prospective_request_grammar", None)),
            "historical_result_file": "reopen-interface-result.json",
        },
        "required_Source60_manifest_sha256":
            "a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6",
        "production_replay": "NOT_RUN_NO_ACCEPTED_V4_SCOPE",
        "authority_stubs": [],
        "source_replacements": [],
        "real_validation_or_dispatch_executed": False,
        "full_Source24_compatibility_proved": False,
    }


if __name__ == "__main__":
    result = check()
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(2 if result["status"] == "BLOCKED_RETAINED_REOPEN_INTERFACE" else 0)
