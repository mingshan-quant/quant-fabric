"""Exact offline metadata counterexample; no model, SDK, native or project imports."""
import json
from pathlib import Path
import types
HERE = Path(__file__).resolve().parent
path = HERE / "prepare183.py"
m = types.ModuleType("fixed_local183_preparation")
m.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), m.__dict__)
contract, install, _, _ = m.source_closure()
try:
    m.require_dispatch_contract(contract, install)
except ValueError as error:
    result = {"state": "REPRODUCED_NO_INPUT", "fixed_refusal": str(error),
              "fields": m.dispatch_discrepancies(contract, install),
              "production_writes": False, "task_calls": 0}
    print(json.dumps(result, sort_keys=True, indent=2))
else:
    raise AssertionError("fixed_counterexample_did_not_reproduce")

