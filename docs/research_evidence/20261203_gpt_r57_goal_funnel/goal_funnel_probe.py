#!/usr/bin/env python3
"""Reproduce the r57 synthetic coarse-to-fine BY gate counterexample.

Run with Python 3 stdlib only:
  python goal_funnel_probe.py --source-root /path/to/quant-fabric

Three exact Git blobs are pinned to main 739d5800. No repository module is
imported. AST extraction executes only the named original pure functions;
P supplies local canonical JSON/SHA256 helpers, B supplies original bh/SCOPE.
Synthetic DONE records and their positive net fields are assumptions, not market
observations, receipt validation, or formal lookahead/recursive qualification.
No source, state, account, receipt, or result file is written by this script.
"""

import argparse
import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace


PINS = {
    "tools/run_research_block.py": "762d617559210e7b8fe41ec59256171a450a3054",
    "tools/research_batch.py": "3aac949f955825f61f1e10b83651f01fe746c1c5",
    "tools/alpha_factory.py": "f7b5282f2d44d3e37b25173dedea701d178d9f65",
}
RUNNER_FUNCTIONS = (
    "_sha", "decode_log", "family_test_id", "screened",
    "select_family_result", "family_results", "by_survivors",
    "survivor_row", "handoff_of",
)


def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def extract(source, filename, names, namespace, constants=()):
    """Keep exact original AST nodes; never execute imports or other top-level code."""
    tree = ast.parse(source, filename=filename)
    nodes = []
    found = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            nodes.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign):
            assigned = {n.id for t in node.targets for n in ast.walk(t) if isinstance(n, ast.Name)}
            if assigned.intersection(constants):
                nodes.append(node)
                found.update(assigned.intersection(constants))
    missing = set(names).union(constants) - found
    if missing:
        raise RuntimeError("missing_original_AST_nodes:" + repr(sorted(missing)))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), filename, "exec"), namespace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path,
                        help="Checkout root containing tools/; exact pinned bytes required")
    args = parser.parse_args()
    sources = {}
    for relative, expected in PINS.items():
        raw = (args.source_root / relative).read_bytes()
        actual = blob_sha(raw)
        if actual != expected:
            raise SystemExit("SOURCE_BLOB_MISMATCH " + relative + " expected=" + expected + " actual=" + actual)
        sources[relative] = raw.decode("utf-8")

    batch = {}
    extract(sources["tools/research_batch.py"], "tools/research_batch.py", ("bh",), batch, ("SCOPE",))
    runner = {"json": json, "Path": Path,
              "P": SimpleNamespace(canonical=canonical, digest=digest),
              "B": SimpleNamespace(bh=batch["bh"], SCOPE=batch["SCOPE"])}
    extract(sources["tools/run_research_block.py"], "tools/run_research_block.py",
            RUNNER_FUNCTIONS, runner, ("ALPHA", "SCHEMA"))

    # Full synthetic input: 100 distinct scientific families, all DONE.
    # Only family 0 has positive net and a small p. The remaining p=1 families
    # increase the global BY denominator. No row has a genuine market receipt.
    rows = []
    for i in range(100):
        spec = {"generator": "synthetic_family_" + str(i),
                "window": [0, 1], "pool": ["SYNTHETIC"], "draws": 9999}
        rows.append({"block_id": digest(canonical(spec)), "spec": spec,
                     "status": "DONE", "wait_reason": None,
                     "p": 0.0001 if i == 0 else 1.0,
                     "best": {"question_id": "synthetic_question_" + str(i),
                              "net": 1.0 if i == 0 else -1.0},
                     "receipt_sha256": "SYNTHETIC_NOT_A_RECEIPT"})

    def handoff(selected):
        raw = b"".join(canonical(row) + b"\n" for row in selected)
        # Explicit raw means original handoff_of never opens its state path.
        return runner["handoff_of"](Path("SYNTHETIC_STATE_NEVER_OPENED"), raw=raw)

    full = handoff(rows)
    control = handoff(rows[:1])
    if full["m"] != 100 or full["current"] != []:
        raise AssertionError("full_denominator_should_block_positive_family")
    if len(control["current"]) != 1 or control["current"][0]["net"] != 1.0:
        raise AssertionError("single_family_control_should_admit_same_positive_family")
    result = {
        "status": "PASS",
        "scope": "SYNTHETIC_ORIGINAL_PURE_FUNCTIONS_NO_FILES_NO_FORMAL_LOOKAHEAD_OR_RECURSIVE_EVIDENCE",
        "positive_best_net": rows[0]["best"]["net"],
        "positive_best_p": rows[0]["p"],
        "full_denominator_m": full["m"],
        "full_handoff_current": full["current"],
        "single_family_control_count": len(control["current"]),
        "proof": "Global BY membership is a hard coarse-to-fine handoff gate, not only a ranking metric",
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
