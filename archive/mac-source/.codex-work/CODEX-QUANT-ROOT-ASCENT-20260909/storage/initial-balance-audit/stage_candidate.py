"""Produce an unapplied future-only diff; never write a Worker/package source."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent / 'worker-v106/local_worker_client.py'
BASE_SHA = '47cb59dbf9bc45028cfc0147ca30d1e1d4bdd42a6d5cd8cf1326784cfdfe8268'
VALIDATION = '''        initial_balance = params.get("initial_balance")
        if "initial_balance" in params:
            try:
                if isinstance(initial_balance, bool) or not isinstance(initial_balance, (int, float)):
                    raise ValueError
                initial_balance = float(initial_balance)
                if not math.isfinite(initial_balance) or initial_balance <= 0:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                raise ValueError("initial_balance must be a finite positive number") from None
'''
CLI = '''        if initial_balance is not None:
            command_arguments.extend(["--dry-run-wallet", str(initial_balance)])
'''


def candidate_source():
    data = BASE.read_bytes()
    assert hashlib.sha256(data).hexdigest() == BASE_SHA, '106_source_CAS_mismatch'
    source = data.decode()
    nodes = [n for n in ast.walk(ast.parse(source))
             if isinstance(n, ast.FunctionDef) and n.name == '_run_structured_backtest']
    assert len(nodes) == 1
    node = nodes[0]
    lines = source.splitlines(keepends=True)
    old = ''.join(lines[node.lineno - 1:node.end_lineno])
    start = '        artifact_prepare = self._prepare_research_input_artifact(task_id, params)\n'
    command = '        if params.get("fee") is not None:\n'
    assert old.count(start) == old.count(command) == 1
    new = old.replace(start, VALIDATION + start).replace(command, CLI + command)
    updated = ''.join(lines[:node.lineno - 1]) + new + ''.join(lines[node.end_lineno:])
    ast.parse(updated)
    return source, updated


def patch_text(original, candidate):
    return ''.join(difflib.unified_diff(original.splitlines(keepends=True),
                                      candidate.splitlines(keepends=True),
                                      fromfile='a/local_worker_client.py',
                                      tofile='b/local_worker_client.py'))


def main():
    source, candidate = candidate_source()
    patch = patch_text(source, candidate)
    (HERE / 'future-only-initial-balance.patch').write_text(patch)
    metadata = {
        'status': 'NEW_UNPUBLISHED_FUTURE_EXECUTION_ONLY',
        'applied': False, 'package_built': False, 'study_registered': False,
        'base_source_sha256': BASE_SHA,
        'candidate_source_sha256': hashlib.sha256(candidate.encode()).hexdigest(),
        'patch_sha256': hashlib.sha256(patch.encode()).hexdigest(),
        'changed_methods': ['_run_structured_backtest'], 'added_lines': 12,
        'policy': 'Explicit JSON numeric finite positive initial_balance maps to native CLI; absent stays legacy.',
        'deployment_gate': 'New reviewed Worker identity and future study execution binding required; never relabel 104/105/106 or silently replay v6.',
    }
    (HERE / 'candidate_manifest.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps(metadata, indent=2))


if __name__ == '__main__':
    main()
