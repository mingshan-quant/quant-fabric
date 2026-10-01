"""Build and test one pinned, undeployed governance-only compatibility fix."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "hub-versioned-source/snapshot/10_scripts/research_proposal_abstention.py"
PIN = "99dd82ace4a1710a7acc06673c0c3663e374b89a8382cda320ae41c41bac8687"
OLD = "    _require(all(isinstance(v, str) for k, v in follow.items() if k != 'execution_contract'))"
NEW = """    _require(all(
        isinstance(v, str) or (
            k == 'parent_lineage' and v is None
            and follow.get('experiment_kind') == 'MECHANISM'
        )
        for k, v in follow.items() if k != 'execution_contract'
    ))"""


def build(source):
    if hashlib.sha256(source).hexdigest() != PIN:
        raise ValueError("source_identity_mismatch")
    text = source.decode()
    if text.count(OLD) != 1:
        raise ValueError("nonunique_patch_site")
    candidate = text.replace(OLD, NEW)
    compile(candidate, "undeployed_research_proposal_abstention.py", "exec")
    return candidate


def predicate(block):
    tree = ast.parse(block.strip())
    call = tree.body[0].value
    assert isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
    assert call.func.id == "_require" and len(call.args) == 1
    return compile(ast.Expression(call.args[0]), "changed_predicate_only", "eval")


def main():
    raw = SOURCE.read_bytes()
    candidate = build(raw)
    old, new = predicate(OLD), predicate(NEW)
    cases = [
        ("mechanism_null_parent", {"experiment_kind": "MECHANISM", "parent_lineage": None}, False, True),
        ("old_named_parent", {"experiment_kind": "MECHANISM", "parent_lineage": "p1"}, True, True),
        ("old_omitted_parent", {"experiment_kind": "MECHANISM"}, True, True),
        ("old_empty_parent", {"experiment_kind": "MECHANISM", "parent_lineage": ""}, True, True),
        ("empty_followup_unchanged", {}, True, True),
    ]
    for kind in ("REPLICATION", "IMPROVEMENT", "UNKNOWN", "", None, 1, True):
        cases.append(("other_kind_null_" + repr(kind), {"experiment_kind": kind, "parent_lineage": None}, False, False))
    for value in (False, 0, 1.0, [], {}):
        cases.append(("nonstring_parent_" + repr(value), {"experiment_kind": "MECHANISM", "parent_lineage": value}, False, False))
    for key in ("fresh_reason", "information_source", "mechanism_relation"):
        cases.append(("other_null_" + key, {"experiment_kind": "MECHANISM", "parent_lineage": None, key: None}, False, False))
    checks = []
    for name, follow, expected_old, expected_new in cases:
        scope = {"follow": {"execution_contract": None, **follow}}
        actual = [eval(old, scope), eval(new, scope)]
        assert actual == [expected_old, expected_new], (name, actual)
        checks.append({"name": name, "baseline": actual[0], "candidate": actual[1]})
    assert candidate.replace(NEW, OLD) == raw.decode()
    assert SOURCE.read_bytes() == raw
    try:
        build(raw + b"\n")
    except ValueError:
        checks.append({"name": "wrong_source_hash_rejected", "passed": True})
    else:
        raise AssertionError("mutated source accepted")
    patch = "".join(difflib.unified_diff(raw.decode().splitlines(True), candidate.splitlines(True),
        fromfile="a/research_proposal_abstention.py", tofile="b/research_proposal_abstention.py"))
    (HERE / "candidate.patch").write_text(patch)
    (HERE / "research_proposal_abstention.py").write_text(candidate)
    result = {
        "status": "OFFLINE_CANDIDATE_NOT_DEPLOYED_NOT_ACCEPTED",
        "scope": "only changed predicate and pinned source integrity; not full authentication or live consumer proof",
        "tests": len(checks), "checks": checks,
        "source_sha256": PIN,
        "candidate_sha256": hashlib.sha256(candidate.encode()).hexdigest(),
        "patch_sha256": hashlib.sha256(patch.encode()).hexdigest(),
        "contract": "verified_null_execution_abstention_v1",
        "compatibility_revision": "null_parent_mechanism_r1",
        "worker_failure_unchanged": True, "economic_dispatches": 0, "model_calls": 0,
    }
    (HERE / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "checks"}))


if __name__ == "__main__":
    main()
