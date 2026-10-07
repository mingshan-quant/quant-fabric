"""Compare syntax identity representations using only frozen code, no data."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import sys
import types

root = Path(__file__).resolve().parent / "candidate"
raw = (root / "originals/deterministic_hypothesis_dsl.py").read_bytes()
assert hashlib.sha256(raw).hexdigest() == "7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300"
module = types.ModuleType("_pinned_render_only")
module.__file__ = str(root / "originals/deterministic_hypothesis_dsl.py")
exec(compile(raw, module.__file__, "exec"), module.__dict__)
contract = json.loads((root / "execution-contract.json").read_bytes())
rendered = module.render_strategy_source("QFBasisCompressionConfirmationR1", contract)
assert hashlib.sha256(rendered.encode()).hexdigest() == "8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de"
cls = next(n for n in ast.parse(rendered).body if isinstance(n, ast.ClassDef))
names = {"_source_series", "_transform", "_condition", "populate_indicators", "populate_entry_trend", "populate_exit_trend"}
tree = ast.Module(body=[copy.deepcopy(n) for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
def digest(t):
    return hashlib.sha256(ast.dump(t, include_attributes=False).encode()).hexdigest()
original = digest(tree)
variant = copy.deepcopy(tree)
for node in ast.walk(variant):
    if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and "type_params" not in node._fields:
        node._fields = node._fields + ("type_params",)
        node.type_params = []
print(json.dumps({"python": sys.version, "ast_function_fields": ast.FunctionDef._fields,
    "rendered_sha256": hashlib.sha256(rendered.encode()).hexdigest(),
    "actual_original_method_ast_sha256": original,
    "with_empty_type_params_ast_sha256": digest(variant),
    "expected_cloud_ast_sha256": "294b00fb1772d5cf869fff5b3fb3553f543f6af21b098d9b389e6f9b49a7ad93",
    "comparison_only_not_execution_override": True}, sort_keys=True))
