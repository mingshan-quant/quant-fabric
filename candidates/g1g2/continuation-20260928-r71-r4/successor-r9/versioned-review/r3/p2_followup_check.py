"""One focused R3 P2 check; no production main or service calls."""
import ast
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "run_versioned_probe_r9.py"
EXPECTED = "a437393b5b800aa53f579d46a286761ec48d287fd4d975f50cc201b936bdda78"
raw = SOURCE.read_bytes()
assert hashlib.sha256(raw).hexdigest() == EXPECTED
text = raw.decode()
tree = ast.parse(text)
helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "finish_summary")
assert (helper.lineno, helper.end_lineno) == (65, 71)
lines = text.splitlines(keepends=True)
parent = "".join(lines[:64] + lines[73:]).replace(
    "        summary_receipt = finish_summary(OUT / 'summary.json', summary)\n",
    "        summary_receipt = persist_receipt(OUT / 'summary.json', summary)\n"
    "        print(json.dumps(summary), flush=True)\n")
assert hashlib.sha256(parent.encode()).hexdigest() == (
    "10781696d638f3e3d053ab2d102cf384d16b783b904992305bdcad209f8ec717")

spec = importlib.util.spec_from_file_location("summary_delta", SOURCE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
out = HERE / "p2-followup-fixture"
out.mkdir(exist_ok=False)
(out / "summary.json").mkdir()
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
outer_with = next(n for n in main.body if isinstance(n, ast.With))
assignment, returning = outer_with.body[-1], main.body[-1]
assert (assignment.lineno, returning.lineno) == (212, 213)
assert assignment.value.func.id == "finish_summary"
function = ast.FunctionDef(name="focused_exit", args=ast.arguments(
    posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
    body=[assignment, returning], decorator_list=[])
code = compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
               str(SOURCE), "exec")
summary = {"status": "REPLAY_QUALIFIED_NOT_DEPLOYED",
           "restoration": {"status": "BASELINE_RESTORED"}, "error": None}
env = dict(probe.__dict__, OUT=out, summary=summary, complete=True, error=None)
stdout, stderr = io.StringIO(), io.StringIO()
with redirect_stdout(stdout), redirect_stderr(stderr):
    exec(code, env)
    exit_code = env["focused_exit"]()
printed, fallback = json.loads(stdout.getvalue()), json.loads(stderr.getvalue())
assert exit_code == 1
assert printed["status"] == "SUMMARY_RECEIPT_FAILED"
assert printed["summary_receipt_error"] == fallback["error"]
assert printed["summary_receipt_error"]["type"] in {"FileExistsError", "IsADirectoryError"}
assert printed["restoration"] == {"status": "BASELINE_RESTORED"}
assert summary["status"] == "REPLAY_QUALIFIED_NOT_DEPLOYED"
assert not (out / "summary.json").is_file()
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == EXPECTED
print(json.dumps({"status": "PASS", "focused_failure_cases": 1,
    "source_sha256": EXPECTED, "reverse_delta_matches_prior_r3": True,
    "stdout": printed, "stderr_fallback": fallback, "exit_code": exit_code,
    "failure": "REAL_LOCAL_EXCLUSIVE_OPEN_COLLISION",
    "executed": "actual finish_summary plus original main assignment/return AST only",
    "hub_service_network_model_calls": 0, "production_main_executed": False},
    ensure_ascii=True, indent=2))

