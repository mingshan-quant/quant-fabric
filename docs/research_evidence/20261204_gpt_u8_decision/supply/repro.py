"""Test the original selector at a pinned Git blob. Supply the repository root as argv[1]."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

COMMIT = "941d2e73d90a7b74db9049cf398d3f5c67be027a"
PATH = "producer/generated_history_supply.py"
BLOB = "6aef8fbe5c3aa416a452c751483d0310d237d0e6"
FUNCTION = "_continue_exhausted_allocation"


def load_selector(repo_root):
    raw = (repo_root / PATH).read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if actual != BLOB:
        raise ValueError(f"source_git_blob_mismatch: {actual} != {BLOB}")
    tree = ast.parse(raw, filename=PATH)
    node, = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == FUNCTION]
    return compile(ast.Module(body=[node], type_ignores=[]), PATH, "exec"), [node.lineno, node.end_lineno]


def run_case(code, name, edges, queue_scoped, expected_outcome, expected_calls):
    policy = {"generated_space_continuations": edges} if edges is not None else {}
    activate = Mock(return_value="configured_successor_dispatched")
    paths = SimpleNamespace(_read_research_slot=Mock(return_value=(None, policy)),
                            _profile_queue=Mock(return_value=[] if queue_scoped else None))
    world = {"paths": paths, "_activate_configured_successor": activate}
    exec(code, world)
    try:
        outcome = world[FUNCTION]("fixture-root", {"sha256": "spent"}, "request", previous_scope="scope")
    except ValueError as exc:
        outcome = str(exc)
    paths._read_research_slot.assert_called_once_with("fixture-root")
    if (outcome, activate.call_count) != (expected_outcome, expected_calls):
        raise AssertionError((name, outcome, activate.call_count))
    if expected_calls:
        activate.assert_called_once_with("fixture-root", "spent", edges, "request", previous_scope="scope")
    return dict(case=name, policy=policy, queue_scoped=queue_scoped, result=outcome,
                activation_calls=activate.call_count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_root", type=Path)
    code, lines = load_selector(parser.parse_args().repo_root)
    specs = [
        ("no_edge", None, True, None, 0),
        ("wrong_digest", {"other": "B"}, True, None, 0),
        ("matching_digest_without_scope", {"spent": "B"}, False, "coarse_continuation_policy_scope", 0),
        ("matching_digest_with_scope", {"spent": "B"}, True, "configured_successor_dispatched", 1),
    ]
    report = dict(commit=COMMIT, path=PATH, git_blob=BLOB, function=FUNCTION, lines=lines,
                  mocked=["paths._read_research_slot", "paths._profile_queue", "_activate_configured_successor"],
                  scope="Synthetic input and observed dispatch calls only. Mini adoption, actual READY production, reserved-window validity, and economic results are unobserved.",
                  cases=[run_case(code, *spec) for spec in specs])
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
