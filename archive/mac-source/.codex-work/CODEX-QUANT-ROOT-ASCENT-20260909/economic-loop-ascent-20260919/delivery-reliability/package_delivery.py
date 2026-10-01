"""Generate a local patch and hash inventory; never deploy or contact the Hub."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
REL = "10_scripts/canonical_delivery_registry.py"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate():
    original = BASE / "evidence/initial" / REL
    candidate = BASE / "candidate" / REL
    before = original.read_text()
    after = candidate.read_text()
    compile(before, str(original), "exec")
    compile(after, str(candidate), "exec")
    trees = [ast.parse(text) for text in (before, after)]
    functions = [{node.name: ast.dump(node, include_attributes=False)
                  for node in tree.body if isinstance(node, ast.FunctionDef)}
                 for tree in trees]
    assert functions[0].keys() == functions[1].keys()
    changed = [name for name in functions[0] if functions[0][name] != functions[1][name]]
    assert changed == ["acknowledge_notification"], changed
    for tree in trees:
        tree.body = [node for node in tree.body
                     if not (isinstance(node, ast.FunctionDef)
                             and node.name == "acknowledge_notification")]
    assert ast.dump(trees[0], include_attributes=False) == ast.dump(trees[1], include_attributes=False)
    assert sha(original) == "0461dbc3cb243adf37a12d738d05dd34ffb0f9d26621f648f4d8bf88c1d63510"
    assert sha(candidate) == "e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff"
    assert sha(BASE / "evidence/recheck" / REL) == sha(original)
    dispatch_rel = "10_scripts/canonical_delivery_notification_dispatch.py"
    assert sha(BASE / "evidence/initial" / dispatch_rel) == sha(BASE / "evidence/recheck" / dispatch_rel)
    diff = "".join(difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile="a/" + REL, tofile="b/" + REL))
    (BASE / "delivery-reliability.patch").write_text(diff)
    checks = {"changed_production_files": [REL], "changed_functions": changed,
              "all_other_ast_unchanged": True, "acceptance_contract_unchanged": True,
              "dispatch_unchanged": True, "live_recheck_matches_preimage": True,
              "syntax_compile": "PASS", "deployment_performed": False,
              "independent_acceptance_performed": False,
              "preimage_sha256": sha(original), "candidate_sha256": sha(candidate)}
    (BASE / "evidence/scope-checks.json").write_text(json.dumps(checks, indent=2) + "\n")
    inventory = []
    for path in sorted(BASE.rglob("*")):
        if not path.is_file() or path.name == "artifact-inventory.json":
            continue
        rel = path.relative_to(BASE)
        assert ".test-runs" not in rel.parts and "__pycache__" not in rel.parts, rel
        inventory.append({"path": str(rel), "bytes": path.stat().st_size, "sha256": sha(path)})
    (BASE / "artifact-inventory.json").write_text(json.dumps({
        "scope": str(BASE), "files": inventory}, indent=2) + "\n")
    print(json.dumps({**checks, "artifact_file_count": len(inventory)}, indent=2))


if __name__ == "__main__":
    generate()
