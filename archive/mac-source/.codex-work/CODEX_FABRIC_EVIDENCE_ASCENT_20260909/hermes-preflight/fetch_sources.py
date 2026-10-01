"""Fetch official immutable source archives; no installation or imported code."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import urllib.request

BASE = Path(__file__).resolve().parent
API = 'https://api.github.com/repos/NousResearch/hermes-agent'

def get_json(route):
    request = urllib.request.Request(API + route,
        headers={'User-Agent': 'hermes-readonly-preflight', 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)

ref = get_json('/git/ref/tags/v2026.9.7')
objects = [ref]
obj = ref['object']
while obj['type'] == 'tag':
    tag = get_json('/git/tags/' + obj['sha'])
    objects.append(tag)
    obj = tag['object']
assert obj['type'] == 'commit'
assert obj['sha'] == '2237be355906fbe6065ce1815711eee52b2d646e', obj
evidence = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'peeled_commit': obj['sha'], 'tag_objects': objects, 'archives': [],
            'transport_note': 'One git smart-HTTP clone stopped after no objects arrived; '
                              'no retry. API-verified commit archives used instead.'}
(BASE / 'source-provenance.json').write_text(json.dumps(evidence, indent=2) + '\n')
for label, commit in [('candidate', obj['sha']),
                       ('baseline', '29112bef099274229cadff79cdff7bf7b99c4b77')]:
    target = BASE / (label + '.tar.gz')
    result = subprocess.run(['curl', '--fail', '--location', '--silent', '--show-error',
        '--connect-timeout', '15', '--max-time', '120', '--max-filesize', '200000000',
        '--output', str(target), API + '/tarball/' + commit], timeout=125)
    if result.returncode:
        raise SystemExit('Archive fetch failed without retry: ' + label)
    destination = BASE / label
    with tarfile.open(target) as archive:
        for member in archive.getmembers():
            parts = Path(member.name).parts[1:]
            if not parts or '..' in parts or member.issym() or member.islnk():
                continue
            member.name = str(Path(*parts))
            archive.extract(member, destination, filter='data')
    evidence['archives'].append({'label': label, 'commit': commit,
        'archive_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
        'archive_bytes': target.stat().st_size})
    (BASE / 'source-provenance.json').write_text(json.dumps(evidence, indent=2) + '\n')
    print(label, commit, target.stat().st_size, flush=True)
