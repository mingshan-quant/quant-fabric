"""Read-only candidate review using synthetic files in a temporary directory.
Usage: python -B independent_delta.py PATH_TO_R14_PAYLOAD
Never point the argument at a live report directory. No collection or delivery.
"""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
PAYLOAD = Path(sys.argv[1]).resolve(strict=True)
PINS = {
    'candidate/operating_report.py': (105470, 'f3f803834988d36ffe530380d8436cd8a68cee22bb1b2ef38e27d02d82c46ed7'),
    'candidate/reporting_dimensions.py': (42065, '819d62f64c5fb29bc0b483135bd725e6f60282cbdff9db3e8aec52e2300f91d4'),
    'candidate/reporting_evidence.py': (33709, '38635bd3b4bc2e57379c2dcece1e68e2972c6072eb9da094473a6d157a8b6a71'),
    'candidate/reporting_front.py': (14283, '59c50a22cb76da3a04112d192effcc985018e63a70a4becc1f25f60d84568b4b'),
    'candidate/reporting_snapshot.py': (71248, '1c3f24ab7eb4d45e4371f1744b706fcb5e3a01eef23266cc6535ef816a395dc3'),
    'upgrade/bridge_template.py': (6405, '2869a8597350a6b980890bc56c8b53690f9adff8254909a9dee1012c19ad4a0f'),
    'upgrade/closure_publish.py': (13751, 'd4b07a028d50e1e273668c94f3f0d88b58b834c4f9686673bef62e4a642bfb32'),
    'upgrade/closure_upgrade.py': (18293, '42b748af1fcfee1b7cf2b4b88db533ad78197dfa9089e776f475e8a3d96ed5fe'),
}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()

def tree_hashes(folder):
    return {str(p.relative_to(folder)): sha(p.read_bytes()) for p in folder.rglob('*') if p.is_file()}

def verify_payload():
    for name, (size, digest) in PINS.items():
        raw = (PAYLOAD / name).read_bytes()
        assert len(raw) == size and sha(raw) == digest, name

verify_payload()
sys.path.insert(0, str(PAYLOAD / 'candidate'))
import operating_report as report
import reporting_snapshot as snapshot

fixture = BASE / 'fixture'
original_files = tree_hashes(fixture)
good = json.loads((fixture / 'revisions/0001.json').read_bytes())
assert original_files['revisions/0001.json'] == '279a1ac580f4af6c41818cbf6b90c767f4cc4034d80c16f8ada1e734c25aca34'
assert original_files['revisions/0001.md'] == '4bd09b1f85b891829efcf4d204fab0cd2bcf683e31b107f4c64160ae9a9b3710'
assert type(good['revision']) is int and good['revision'] == 1
assert type(good['owner_first_screen']['items'][0]['economic_runs']['observed_count']) is int

cases = [
    ('strict_integer_positive', None, True),
    ('front_revision_bool', True, False),
    ('front_revision_float', 1.0, False),
    ('nested_count_bool', False, False),
    ('nested_count_float', 0.0, False),
    ('key_order_positive', None, True),
]
results = []
for name, value, expected in cases:
    body = copy.deepcopy(good)
    if name.startswith('front_revision'):
        body['owner_first_screen']['revision'] = value
    elif name.startswith('nested_count'):
        body['owner_first_screen']['items'][0]['economic_runs']['observed_count'] = value
    elif name == 'key_order_positive':
        body['owner_first_screen'] = dict(reversed(list(body['owner_first_screen'].items())))
    with tempfile.TemporaryDirectory(prefix='independent-r14-delta-') as temp:
        folder = Path(temp) / 'synthetic-report'
        shutil.copytree(fixture, folder)
        (folder / 'delivery_message.md').write_bytes((folder / 'revisions/0001.md').read_bytes())
        raw = json_bytes(body)
        (folder / 'revisions/0001.json').write_bytes(raw)
        pointer = json.loads((folder / 'current.json').read_bytes())
        custody = json.loads((folder / 'delivery.json').read_bytes())
        pointer['json']['sha256'] = custody['artifact']['json_sha256'] = sha(raw)
        (folder / 'current.json').write_bytes(json_bytes(pointer))
        (folder / 'delivery.json').write_bytes(json_bytes(custody))
        before = tree_hashes(folder)
        # This optional old display helper reads a live absolute path. Isolate
        # only that helper; the actual parser, renderer, custody and gate run.
        with patch.object(report, '_result_dispositions', return_value={}):
            accepted = report.read_ready(folder, snapshot.stamp(good['window']['end'])) is not None
            gate = report._known_legacy_front(body)
        unchanged = before == tree_hashes(folder)
        results.append({'case': name, 'accepted': accepted, 'legacy_gate': gate,
                        'expected': expected, 'files_unchanged': unchanged,
                        'pass': accepted is expected and gate is expected and unchanged})

verify_payload()
assert tree_hashes(fixture) == original_files
output = {'payload': '3376241156982e88d5edee58a2aee109f037f0d9',
          'scope': 'R14_LEGACY_JSON_TYPE_IDENTITY_ONLY', 'runtime_files_pinned': 8,
          'synthetic_fixture_only': True, 'real_sealed_replay': False,
          'collect_generate_send_publish_sdk_calls': 0, 'candidate_and_fixture_unchanged': True,
          'results': results, 'pass': all(row['pass'] for row in results)}
print(json.dumps(output, ensure_ascii=False, indent=2))
sys.exit(0 if output['pass'] else 1)
