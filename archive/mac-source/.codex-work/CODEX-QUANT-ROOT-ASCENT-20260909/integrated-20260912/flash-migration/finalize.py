"""Freeze local sidecar evidence; never publish, mutate Hub, or invoke a model."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

BASE = Path(__file__).resolve().parent


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def write(name, obj):
    (BASE / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n')


raw = Path('/Users/dengmingshan/Downloads/Codex_原Mission与SOP_离线补交_只发送这一份.txt').read_bytes()
components = []
for name, start, end, size, expected in [
    ('MISSION_R1', b'=== BEGIN ORIGINAL MISSION R1 ===\n', b'=== END ORIGINAL MISSION R1 ===', 12141,
     '283b4b1c0d1e3e07213bfe8ae1f1dc75b5ba8d7d3bbe44027cbdffea57394c68'),
    ('SOP_2.11', b'=== BEGIN SOP 2.11 SNAPSHOT ===\n', b'=== END SOP 2.11 SNAPSHOT ===', 30854,
     'b15fd46c15f90fdffda3f1534f7bdae1f43d3956f56e25d32f7369a87fd061f4')]:
    offset = raw.index(start) + len(start)
    content = raw[offset:offset + size]
    assert digest(content) == expected
    assert not raw[offset + size:raw.index(end)].strip()
    components.append({'name': name, 'bytes': size, 'sha256': expected, 'verified': True})
write('source-receipt.json', {'same_mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
    'role': 'bounded_flash_sidecar', 'attachment_sha256': digest(raw), 'components': components,
    'scope': 'local candidate only; Hub read only; no model calls or approvals'})

stream = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromNames(['test_flash', 'test_dsh_candidate'])
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
(BASE / 'tests.log').write_text(stream.getvalue())
test_result = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'python': sys.version.split()[0], 'tests_run': result.testsRun,
               'failures': len(result.failures), 'errors': len(result.errors),
               'passed': result.wasSuccessful(), 'model_calls': 0, 'hub_writes': 0,
               'windows_direct_operations': 0, 'independent_acceptance': 'NOT_PERFORMED'}
write('tests.json', test_result)
assert result.wasSuccessful(), stream.getvalue()

manifest = {'scope': 'ENGINEERING_CANDIDATE_NOT_ACTIVE', 'task_id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
            'generated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': []}
for p in sorted(BASE.iterdir()):
    if p.is_file() and p.name not in ('manifest.json', 'dsh-official-tree.json'):
        b = p.read_bytes()
        manifest['files'].append({'path': p.name, 'bytes': len(b), 'sha256': digest(b)})
write('manifest.json', manifest)
print(json.dumps({'tests': test_result, 'manifest_sha256': digest((BASE / 'manifest.json').read_bytes()),
                  'frozen_canary_sha256': digest((BASE / 'flash_canary.py').read_bytes())}, indent=2))
