"""Create-only six-file candidate; only existing_task is replaced, no review issued."""
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B100 = HERE.parent
SOURCE = B100 / 'worker168-readonly-diagnostic/caller-bound'
FILES = ('d_once.py', 'collect.py', 'INPUT.json', 'DEPENDENCIES.json',
         'DIAGNOSTIC_TASK.NOT_ISSUED.json', 'original_profile_once.py')
OLD_SHA = '48bcbb1027851bf7a3679ecbca25110af58cd7b1e3d7f641ba35f92a61be88f5'


def sha(raw): return hashlib.sha256(raw).hexdigest()


def main():
    target = HERE / 'candidate'
    target.mkdir(exist_ok=False)
    history = HERE / 'history'
    history.mkdir(exist_ok=False)
    review = json.loads((SOURCE / 'REVIEW.json').read_bytes())
    refs = []
    for name in FILES:
        raw = (SOURCE / name).read_bytes()
        assert sha(raw) == review['files'][name]
        if name == 'd_once.py':
            assert sha(raw) == OLD_SHA
            with (history / 'd_once.before.py').open('xb') as f: f.write(raw)
            old = raw.decode('utf-8')
            tree = ast.parse(old)
            fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'existing_task')
            lines = old.splitlines(keepends=True)
            new = ''.join(lines[:fn.lineno - 1]) + (HERE / 'existing_task_replacement.py').read_text().rstrip() + '\n' + ''.join(lines[fn.end_lineno:])
            new_tree = ast.parse(new)
            for before, after in zip(tree.body, new_tree.body):
                if before is fn: continue
                assert ast.dump(before) == ast.dump(after)
            raw = new.encode('utf-8')
            patch = ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                fromfile='a/d_once.py', tofile='b/d_once.py'))
            with (HERE / 'QUERY_DELTA.patch').open('x') as f: f.write(patch)
        with (target / name).open('xb') as f: f.write(raw)
        refs.append({'name': name, 'old_sha256': review['files'][name], 'new_sha256': sha(raw), 'bytes': len(raw)})
    for name in ('REVIEW.json', 'MANIFEST.json', 'HUB_STAGING.json'):
        with (history / ('original.' + name)).open('xb') as f: f.write((SOURCE / name).read_bytes())
    refs.append({'source': '../worker163-candidate/maintenance010_common.py',
        'sha256': sha((B100.parent / 'worker163-candidate/maintenance010_common.py').read_bytes()),
        'expected_sha256': '4749222939d3cb1382db254ae031d6bf7b272ac9607d5faf2732ff6a9bdcbfeb'})
    assert refs[-1]['sha256'] == refs[-1]['expected_sha256']
    refs.append({'source': 'worker165-d-once-bound-r3/sources/safe_task_ingestion.py',
        'sha256': sha((B100 / 'worker165-d-once-bound-r3/sources/safe_task_ingestion.py').read_bytes()),
        'expected_original_CLI_sha256': 'da3a3e243ea74582085cdfa0052455d6a268715cb8f902d348cc0f514a60bb65'})
    assert refs[-1]['sha256'] == refs[-1]['expected_original_CLI_sha256']
    with (HERE / 'SOURCE_REFERENCES.json').open('x') as f:
        json.dump(refs, f, indent=2); f.write('\n')
    print(json.dumps(refs[:6]))


if __name__ == '__main__': main()
