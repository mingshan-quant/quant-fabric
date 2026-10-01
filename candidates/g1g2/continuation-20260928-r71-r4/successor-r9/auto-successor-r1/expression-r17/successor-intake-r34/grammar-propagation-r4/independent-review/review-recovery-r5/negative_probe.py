import ast, json, pathlib, types
root = pathlib.Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4")
candidate = root / "deployment-recovery-r5/recover.py"
retained = root.parent.parent / "rollout-r18/retained/deploy_accepted.py"
tree = ast.parse(candidate.read_text())
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
handler = next(n for n in ast.walk(main) if isinstance(n, ast.ExceptHandler) and any(isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "guarded_recovery" for x in ast.walk(n)))
original = ast.parse(retained.read_text())
fn = next(n for n in original.body if isinstance(n, ast.FunctionDef) and n.name == "recover_after_failure")
events = []
namespace = {
    "stop_owners": lambda: events.append("stop_owners"),
    "restore_files": lambda *a: events.append("restore_files"),
    "command": lambda *a: events.append("command:" + ":".join(a)),
    "start_owners_serialized": lambda *a: events.append("start_owners_serialized") or {"status": "ok"},
    "owner_readiness_budget": lambda: 90,
    "atomic": lambda *a: events.append("persist_rollback"),
    "encoded": lambda x: json.dumps(x).encode(),
    "OUT": pathlib.Path("/tmp"),
    "time": types.SimpleNamespace(time_ns=lambda: 1),
    "json": json,
    "sys": types.SimpleNamespace(stderr=types.SimpleNamespace(write=lambda x: None)),
}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(retained), "exec"), namespace)
result = namespace["recover_after_failure"]({}, pathlib.Path("/not-accessed"), b"before", b"after", False, ValueError("preflight_failed"))
print(json.dumps({
    "scope": "exact AST original recovery; only external effect boundaries replaced by event recorders; no authority acceptance mock",
    "candidate_handler_line": handler.lineno,
    "candidate_handler_unconditional": all(not isinstance(n, ast.If) for n in handler.body),
    "writes_started": False,
    "trace": events,
    "counterexample_confirmed": "stop_owners" in events and "start_owners_serialized" in events,
    "restore_files_called": "restore_files" in events,
    "no_production_operations": True
}, sort_keys=True))
