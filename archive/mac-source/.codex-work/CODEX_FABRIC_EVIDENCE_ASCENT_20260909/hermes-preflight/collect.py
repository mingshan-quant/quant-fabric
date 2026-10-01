"""Capture explicitly allowlisted observations only, into this evidence folder."""
import datetime
import json
from pathlib import Path
import subprocess
import sys
import urllib.request

BASE = Path(__file__).resolve().parent
mode = sys.argv[1]
if mode == 'release':
    url = 'https://api.github.com/repos/NousResearch/hermes-agent/releases/latest'
    request = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json',
                                                 'User-Agent': 'hermes-readonly-preflight',
                                                 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = {'observed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'url': url, 'response_date': response.headers.get('Date'),
                'etag': response.headers.get('ETag'), 'release': json.load(response)}
    (BASE / 'release-fresh.json').write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps({k: data['release'][k] for k in
                      ('tag_name', 'name', 'published_at', 'draft', 'prerelease', 'html_url')}))
elif mode in ('hub-before', 'hub-after'):
    result = subprocess.run(['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'),
        '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-o', 'StrictHostKeyChecking=yes',
        'root@47.239.19.85',
        '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
        input=(BASE / 'hub_probe.py').read_text(), capture_output=True, text=True, timeout=90)
    (BASE / (mode + '.stderr.txt')).write_text(result.stderr)
    if result.returncode:
        print('Hub probe failed; inspect recorded stderr; do not automatically retry.')
        sys.exit(result.returncode)
    data = json.loads(result.stdout)
    (BASE / (mode + '.json')).write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps({k: data[k] for k in ('observed_at', 'repo_realpath', 'head', 'status',
                                         'resources', 'service', 'unit_paths', 'entrypoint')}, indent=2))
else:
    raise SystemExit('Unknown collection mode')
