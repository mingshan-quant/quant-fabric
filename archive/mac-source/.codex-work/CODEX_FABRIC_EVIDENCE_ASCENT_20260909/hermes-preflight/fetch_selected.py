"""Bounded official-source reads after archive transport failure; no retries."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

BASE = Path(__file__).resolve().parent
COMMITS = {'candidate': '2237be355906fbe6065ce1815711eee52b2d646e',
           'baseline': '29112bef099274229cadff79cdff7bf7b99c4b77'}
label = sys.argv[1]
commit = COMMITS[label]
for path in sys.argv[2:]:
    if path == 'TREE':
        url = f'https://api.github.com/repos/NousResearch/hermes-agent/git/trees/{commit}?recursive=1'
        target = BASE / (label + '-tree.json')
    else:
        assert not Path(path).is_absolute() and '..' not in Path(path).parts
        url = f'https://raw.githubusercontent.com/NousResearch/hermes-agent/{commit}/{path}'
        target = BASE / label / path
    if target.exists():
        print('already captured', label, path, flush=True)
        continue
    request = urllib.request.Request(url, headers={'User-Agent': 'hermes-readonly-preflight'})
    with urllib.request.urlopen(request, timeout=25) as response:
        payload = response.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    with (BASE / 'selected-source-manifest.jsonl').open('a') as log:
        log.write(json.dumps({'label': label, 'commit': commit, 'path': path, 'url': url,
                              'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()}) + '\n')
    print(label, path, len(payload), flush=True)
