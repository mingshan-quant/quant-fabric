"""Read-only checks against R54 frozen source snapshots; never touches production."""
import ast
import hashlib
import json
from pathlib import Path
import re

BASE = Path(__file__).with_name('feedback_sources')
REF = '25b0892a8f83fc2995da01687f7d5190e7de3a33'


def original(path):
    raw = (BASE / path).read_bytes()
    return ast.parse(raw), hashlib.sha256(raw).hexdigest()


def definition(tree, name):
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def calls(node):
    return sorted({ast.unparse(item.func) for item in ast.walk(node) if isinstance(item, ast.Call)})


out = {'frozen_commit': REF, 'scope': 'Original isolated pure-function check plus AST caller inspection; no deployment proof', 'checks': []}
path = 'core/producer/consume_feedback.py'
tree, pin = original(path)
node = definition(tree, 'validate_nr_shadow_arm')
env = {'Path': Path, 're': re}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(BASE / path), 'exec'), env)
arm = {'run_id': 'read-only-probe', 'public_config_sha256': 'a' * 64}
for pairs in [['BTC/USDT:USDT', 'ETH/USDT:USDT'], [f'ASSET{i}/USDT:USDT' for i in range(30)]]:
    try:
        env['validate_nr_shadow_arm'](arm, pairs)
        result = 'ACCEPT'
    except ValueError as error:
        result = str(error)
    out['checks'].append({'file': path, 'sha256': pin, 'function': node.name,
                          'line': node.lineno, 'pair_count': len(pairs), 'result': result})

for path, parent in [('core/producer/pack_new.py', 'publish_development_sample'),
                     ('core/producer/pack_new.py', 'package'),
                     ('core/producer/refresh_hub_status.py', 'native_prepare_forward_paper')]:
    tree, pin = original(path)
    node = definition(tree, parent)
    callbacks = [item for item in ast.walk(node) if isinstance(item, ast.FunctionDef) and item.name == 'before_outbox']
    out['checks'].append({'file': path, 'sha256': pin, 'function': parent, 'line': node.lineno,
                          'callbacks': [{'line': callback.lineno, 'calls': calls(callback)} for callback in callbacks]})

manifest = []
expected = {row['path']: row['git_blob_sha1'] for row in json.loads(Path(__file__).with_name('feedback_source_git_manifest.json').read_text())['files']}
verified = set()
for file in sorted(BASE.rglob('*')):
    if file.is_file():
        raw = file.read_bytes()
        relative = str(file.relative_to(BASE))
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if relative in expected and blob != expected[relative]:
            raise ValueError('frozen_git_blob_mismatch:' + relative)
        if relative in expected:
            verified.add(relative)
        manifest.append({'path': relative, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                         'git_blob_sha1': blob if relative in expected else None})
if verified != set(expected):
    raise ValueError('frozen_git_files_missing:' + ','.join(sorted(set(expected) - verified)))
out['verified_frozen_git_files'] = len(verified)
out['source_manifest'] = manifest
target = Path(__file__).with_name('feedback_probe_results.json')
target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({k: v for k, v in out.items() if k != 'source_manifest'}, ensure_ascii=False, indent=2))
