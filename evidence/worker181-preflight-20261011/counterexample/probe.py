"""Offline reproduction of original pin guards. No candidate module is imported."""
import ast
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sha = lambda raw: hashlib.sha256(raw).hexdigest()
index = json.loads((ROOT / "SOURCE_INDEX.json").read_bytes())
for row in index["members"]:
    raw = (ROOT / row["path"]).read_bytes()
    assert (len(raw), sha(raw)) == (row["size_bytes"], row["sha256"])
HELPERS = ("qf_process_scope.py", "qf_freqtrade_candidate_health.py")
old = {n: (ROOT / "helpers180" / n).read_bytes() for n in HELPERS}
new = {n: (ROOT / "helpers181" / n).read_bytes() for n in HELPERS}

def need(ok, code):
    if not ok:
        raise ValueError(code)

def literal(tree, name):
    node = next(n for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
    return ast.literal_eval(node.value)

def outcome(code, env):
    try:
        exec(code, env)
        return "PASS"
    except ValueError as error:
        return str(error)

cost_name = "qf_freqtrade_cost_consumer.py"
cost_tree = ast.parse((ROOT / "consumers" / cost_name).read_bytes())
fn = next(n for n in cost_tree.body if isinstance(n, ast.FunctionDef) and n.name == "prepare_producer")
loop = next(n for n in ast.walk(fn) if isinstance(n, ast.For)
            and isinstance(n.iter, ast.Name) and n.iter.id == "required")
cost_code = compile(ast.Module(body=[loop], type_ignores=[]), cost_name, "exec")
cost_pins = literal(cost_tree, "TREE_PINS")

class Reads:
    def __init__(self, raw):
        self.raw = raw
    def file(self, path, limit, expected):
        assert len(self.raw) <= limit and sha(self.raw) == expected
        return self.raw

core_name = "qf_freqtrade_core_maintenance.py"
core_tree = ast.parse((ROOT / "consumers" / core_name).read_bytes())
fn = next(n for n in core_tree.body if isinstance(n, ast.FunctionDef) and n.name == "_recheck")
guard = next(n for n in ast.walk(fn) if isinstance(n, ast.If)
             and ast.unparse(n.test) == "name in TREE_PROVIDER_PINS")
core_code = compile(ast.Module(body=[guard], type_ignores=[]), core_name, "exec")
core_pins = literal(core_tree, "TREE_PROVIDER_PINS")
rows = []
for member in HELPERS:
    observed = {"member": member, "old_sha256": sha(old[member]), "new_sha256": sha(new[member])}
    for label, data in (("180", old), ("181", new)):
        raw = data[member]
        env = dict(required=(member,), TREE_PINS=cost_pins, need=need, package=Path("inert"),
                   reads=Reads(raw), checks={}, manifest={"files":[{"path":member,"sha256":sha(raw)}]})
        observed["cost_" + label] = outcome(cost_code, env)
        env = dict(name=member, raw=raw, digest=sha, TREE_PROVIDER_PINS=core_pins, need=need)
        observed["core_" + label] = outcome(core_code, env)
    assert observed["cost_180"] == observed["core_180"] == "PASS"
    assert observed["cost_181"] == "producer_provider_pin"
    assert observed["core_181"] == "tree_provider_changed"
    rows.append(observed)
result = {
    "schema": "claimed_preflight181_original_guard_repro_v1",
    "finding": "CE_PREFLIGHT181_SHARED_PINS_01", "severity": "P2",
    "verdict": "REPRODUCED_OLD_PASS_NEW_REJECT", "cases": rows,
    "cost_guard": "need(rows[0]['sha256'] == TREE_PINS.get(name, rows[0]['sha256']), 'producer_provider_pin')",
    "core_guard": "if name in TREE_PROVIDER_PINS: need(digest(raw) == TREE_PROVIDER_PINS[name], 'tree_provider_changed')",
    "method": "Unmodified AST statements from full original consumers, exact helper bytes. Cost manifest rows are explicit projections, not full original manifests.",
    "limits": "Prior custody, READY and claim predicates assumed; not full route execution. No candidate import/native/engine/DB/network/Provider.",
}
text = json.dumps(result, indent=2) + "\n"
if len(sys.argv) == 2:
    output = Path(sys.argv[1])
    with output.open("x") as stream:
        stream.write(text)
elif len(sys.argv) != 1:
    raise SystemExit("usage: probe.py [new_result_path]")
print(text, end="")

