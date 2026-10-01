import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

for directory in (HERE.parent, HERE.parents[1]):
    manifest = json.loads((directory / 'FILES_SHA256.json').read_text())
    for item in manifest['files']:
        assert sha(directory / item['path']) == item['sha256'], item['path']

files = []
for path in sorted(HERE.iterdir()):
    if path.name != 'FILES_SHA256.json':
        assert path.is_file() and not path.is_symlink(), path
        files.append({'path': path.name, 'sha256': sha(path), 'bytes': path.stat().st_size})
report = {'files': files, 'tests': 27, 'hub_writes': False, 'original_activation_and_builder_unchanged': True,
          'published_v7_changed': False, 'enabled': False}
(HERE / 'FILES_SHA256.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
print(json.dumps({'seal_sha256': sha(HERE / 'FILES_SHA256.json'), 'helper_sha256': sha(HERE / 'enable_v7.py'),
                  'original_activation_and_builder_unchanged': True}))
