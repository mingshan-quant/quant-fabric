#!/usr/bin/env python3
"""Additive hook rebase onto read-only Main snapshots; local output only."""
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
MAIN = BASE.parent / 'candidate'
OUT = BASE / 'handoff-20260909-0925'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def function(text, name):
    return next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name)


def segment(text, node):
    return ''.join(text.splitlines(keepends=True)[node.lineno - 1:node.end_lineno])


def insert_before(text, node, value):
    lines = text.splitlines(keepends=True)
    lines.insert(node.lineno - 1, value)
    return ''.join(lines)


def rebase(text, tested, name):
    original = text
    if name == 'observer_candidate_bridge.py':
        for fname, count in [('bnb_strategy_family_artifact_candidate', 2), ('build_task', 1)]:
            src = function(tested, fname)
            body = src.body
            if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            additions = ''.join(segment(tested, n) for n in body[:count])
            target = function(text, fname).body
            index = 1 if isinstance(target[0], ast.Expr) and isinstance(target[0].value, ast.Constant) else 0
            if 'autonomous_development' in segment(text, function(text, fname)):
                raise ValueError('Main_already_has_hook_review_required')
            text = insert_before(text, target[index], additions)
            if text.count(additions) != 1:
                raise ValueError('nonunique_observer_addition')
    else:
        src = function(tested, 'validate_task_semantics')
        additions = ''.join(segment(tested, n) for n in src.body[1:3])
        target = function(text, 'validate_task_semantics')
        anchor = next(n for n in target.body if isinstance(n, ast.ImportFrom) and n.module == 'research_program_controller')
        text = insert_before(text, anchor, additions)
        target = function(text, 'ingest_tasks')
        old = '    with admission_guard(raw_tasks, ROOT):\n'
        new = ('    from autonomous_development import admission_guard as development_admission_guard\n'
               '    with admission_guard(raw_tasks, ROOT), development_admission_guard(raw_tasks, ROOT):\n')
        fragment = segment(text, target)
        if fragment.count(old) != 1:
            raise ValueError('Main_admission_guard_changed_rebase_required')
        text = text.replace(fragment, fragment.replace(old, new), 1)
        if text.replace(additions, '', 1).replace(new, old, 1) != original:
            raise ValueError('Main_source_not_preserved')
    compile(ast.parse(text), name, 'exec')
    return text


def main():
    if '--verify' in sys.argv:
        results = {}
        for filename, label in [('test_native_route.py', 'frozen_route'), ('test_current_main_handoff.py', 'current_Main_rebase')]:
            proc = subprocess.run([sys.executable, str(BASE / 'tests' / filename)], cwd=BASE,
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, timeout=120)
            (OUT / (label + '_TEST_OUTPUT.txt')).write_text(proc.stdout)
            count = re.search(r'Ran (\d+) tests', proc.stdout)
            results[label] = {'status': 'PASS' if proc.returncode == 0 else 'FAIL',
                              'tests': int(count.group(1)) if count else None}
            if proc.returncode:
                print(proc.stdout)
                raise SystemExit(proc.returncode)
        verify = subprocess.run(['shasum', '-a', '256', '-c', 'release/SHA256SUMS'], cwd=BASE,
                                capture_output=True, text=True, timeout=30)
        if verify.returncode:
            raise ValueError('frozen_release_changed')
        results.update(frozen_release_61_files='HASH_VERIFIED_UNCHANGED', live_writes=0,
            actual_model_calls=0, independent_acceptance=False,
            scope='STAGED_REBASE_AND_FIXTURE_TESTS_NOT_PRODUCTION_PROOF')
        (OUT / 'TEST_RESULTS.json').write_text(json.dumps(results, indent=2, sort_keys=True) + '\n')
        files = [p for p in OUT.rglob('*') if p.is_file() and p.name not in {'SHA256SUMS', 'HANDOFF_ID.json'}]
        files += [BASE / 'HANDOFF.md', Path(__file__), BASE / 'tests/test_current_main_handoff.py']
        sums = ''.join(f'{sha(p.read_bytes())}  {p.relative_to(BASE)}\n' for p in sorted(files))
        (OUT / 'SHA256SUMS').write_text(sums)
        identity = dict(status='STAGED_HANDOFF_WITH_EXPLICIT_INTEGRATION_GATES',
            manifest_sha256=sha(sums.encode()), files=len(files),
            rebased_hook_sha256=sha((OUT / 'main-owner-hooks-rebased.patch').read_bytes()))
        (OUT / 'HANDOFF_ID.json').write_text(json.dumps(identity, indent=2, sort_keys=True) + '\n')
        print(json.dumps({'tests': results, 'identity': identity}, indent=2))
        return
    OUT.mkdir(exist_ok=True)
    info, patches = {}, []
    for name in ('observer_candidate_bridge.py', 'safe_task_ingestion.py'):
        path = MAIN / name
        raw = path.read_bytes()
        tested = (BASE / 'candidate' / name).read_text()
        result = rebase(raw.decode(), tested, name)
        for dirname, data in [('main-baseline', raw), ('rebased', result.encode())]:
            target = OUT / dirname / name
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(data)
        # Recheck after generating local copies; do not bless a mixed Main revision.
        if path.read_bytes() != raw:
            raise ValueError('Main_changed_during_snapshot')
        info[name] = {'main_sha256': sha(raw), 'rebased_sha256': sha(result.encode())}
        patches.append(''.join(difflib.unified_diff(raw.decode().splitlines(keepends=True), result.splitlines(keepends=True),
            fromfile='a/' + name, tofile='b/' + name)))
    for name in ('research_program_controller.py', 'research_runtime_compatibility.py',
                 'strategy_compatibility.py', 'original_export_consumer.py', 'original_export_custody.py'):
        info[name] = {'Main_candidate_readonly_sha256': sha((MAIN / name).read_bytes()), 'not_a_final_live_pin': True}
    (OUT / 'main-owner-hooks-rebased.patch').write_text(''.join(patches))
    (OUT / 'MAIN_SOURCE_OBSERVATION.json').write_text(json.dumps(info, indent=2, sort_keys=True) + '\n')
    print(json.dumps(info, indent=2))


if __name__ == '__main__':
    main()
