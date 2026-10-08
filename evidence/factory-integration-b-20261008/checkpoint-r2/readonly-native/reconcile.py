"""Post-hoc owned-unit reconciliation, without rerunning either consumer."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

BASE = Path(__file__).resolve().parent
OUT = BASE / 'factory-integration-20261008-b/READONLY_CGROUP_RECONCILIATION.json'
assert not OUT.exists(), 'existing_reconciliation_reuse_not_overwrite'
mounts = []
for line in Path('/proc/self/mountinfo').read_text().splitlines():
    fields = line.split()
    split = fields.index('-')
    if fields[split + 1] == 'cgroup' and 'name=systemd' in fields[split + 3].split(','):
        mounts.append(fields)
assert len(mounts) == 1 and mounts[0][3] == '/', 'actual_cgroup_mapping_unknown'
m = mounts[0]
root = Path(m[4])
before = root.stat()
rows = []
for name in ('READONLY_CONSUMER_R2_EXECUTION.json', 'READONLY_CONSUMER_DUE_R3_EXECUTION.json'):
    raw = (OUT.parent / name).read_bytes()
    doc = json.loads(raw)
    unit = doc['unit']
    expected = '/system.slice/' + unit + '.service'
    assert doc['owned_cgroup'] == expected and unit.startswith('qf-factory-b-ro-')
    path = root / expected.lstrip('/') / 'cgroup.procs'
    try:
        pids = [int(v) for v in path.read_text().split()]
        exists = True
    except FileNotFoundError:
        pids, exists = [], False
    status = subprocess.run(['/usr/bin/systemctl', 'show', unit,
                             '--property=LoadState,ActiveState,MainPID'],
                            capture_output=True, text=True, timeout=4)
    values = dict(v.split('=', 1) for v in status.stdout.splitlines() if '=' in v)
    rows.append({'execution_record': name, 'execution_sha256': hashlib.sha256(raw).hexdigest(),
                 'unit': unit, 'actual_path': str(path), 'exists': exists, 'pids': pids,
                 'systemctl_returncode': status.returncode, 'systemctl': values,
                 'old_naive_path_proof_valid': False,
                 'current_cleanup_verified': not pids and values.get('MainPID') == '0'
                 and values.get('ActiveState') == 'inactive'})
after = root.stat()
assert (before.st_dev, before.st_ino) == (after.st_dev, after.st_ino)
doc = {'schema': 'factory-readonly-cleanup-reconciliation/1',
       'observed_utc': datetime.now(timezone.utc).isoformat(),
       'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
       'mountpoint': str(root), 'mount_id': m[0], 'mount_device': m[2],
       'root_inode': before.st_ino, 'root_device': before.st_dev, 'rows': rows,
       'same_instant_as_old_execution': False, 'consumer_queries_rerun': 0,
       'old_execution_records_overwritten': False}
with OUT.open('xb') as stream:
    stream.write((json.dumps(doc, indent=2) + '\n').encode())
print(json.dumps(doc))
