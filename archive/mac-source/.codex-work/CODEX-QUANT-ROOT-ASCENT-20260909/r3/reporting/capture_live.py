"""Run candidate read-only provider in remote memory, retain sanitized local fixture."""
import json
import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parent
code = (BASE/'reporting_snapshot.py').read_text()
code += '''
now = datetime.now(timezone.utc)
print(json.dumps(collect_snapshot('/opt/quant-fabric', window_end='2026-09-09T22:00:00Z', observed_at=now), ensure_ascii=False))
'''
run = subprocess.run([
    'ssh', '-o', 'BatchMode=yes', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
    'root@47.239.19.85', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python', '-B', '-'
], input=code, capture_output=True, text=True, timeout=45, check=True)
data = json.loads(run.stdout)
(BASE/'fresh_snapshot.json').write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({'report_id': data['report_id'], 'observed_at': data['source_observed_at'],
                  'sources': data['source_watermarks'], 'events': len(data['events']),
                  'gaps': data['gaps'][:8]}, ensure_ascii=False, indent=2))
