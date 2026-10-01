#!/usr/bin/env python3
"""CAS deploy of the one expressly authorized weekly CLI fix; no scheduler edit."""
import base64
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path('/opt/quant-fabric')
TARGET = ROOT / '09_configs/hermes/scripts/maintenance_retention_v2.py'
OWN = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/weekly-minimal'
OLD_SHA = 'b231cbf446e1e82d325cd0b879cdec5c40c935c8b03a2ce9cb1540ebde3f22f7'
PYTHON = ROOT / '06_services/cloud-hub-api/venv/bin/python'
sys.path.insert(0, str(ROOT / '10_scripts'))
from pre_mutation_consumer_proof import mutation_lock


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, raw, mode=0o600):
    with path.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    path.chmod(mode)


def main(encoded):
    ident = {'host': socket.gethostname()}
    for k in ('region-id', 'instance-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k, timeout=3) as r:
            ident[k] = r.read(256).decode().strip()
    assert ident == {'host': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                     'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
    assert TARGET.resolve() == TARGET and OWN.resolve() == OWN
    raw = base64.b64decode(encoded)
    compile(raw, str(TARGET), 'exec')
    run = OWN / str(int(time.time()))
    run.mkdir(parents=True, mode=0o700)
    with mutation_lock(ROOT):
        old = TARGET.read_bytes()
        assert sha(old) == OLD_SHA, 'live code changed; main/other owner must rebase'
        jobs_path = ROOT / '09_configs/hermes/cron/jobs.json'
        jobs_raw = jobs_path.read_bytes()
        jobs = json.loads(jobs_raw)['jobs']
        owners = [j for j in jobs if j.get('enabled') and Path(j.get('script', '')).name == TARGET.name]
        assert len(owners) == 1 and owners[0]['id'] == 'e9f0a3c158d2', 'non-unique weekly owner'
        for p in Path('/proc').glob('[0-9]*'):
            if p.name == str(os.getpid()):
                continue
            try:
                assert TARGET.name.encode() not in (p/'cmdline').read_bytes(), 'weekly script is running'
            except FileNotFoundError:
                pass
        s = TARGET.lstat()
        write(run/'preimage.py', old)
        write(run/'candidate.py', raw, s.st_mode & 0o7777)
        os.chown(run/'candidate.py', s.st_uid, s.st_gid)
        pre = {'identity': ident, 'target': str(TARGET), 'old_sha256': OLD_SHA,
               'new_sha256': sha(raw), 'job_id': owners[0]['id'], 'jobs_sha256': sha(jobs_raw),
               'authorization': 'USER_DELEGATED_UNIQUE_WEEKLY_ENTRY_CLI_FIX',
               'restore_preimage': str(run/'preimage.py'), 'scheduler_changed': False}
        write(run/'pre-deploy.json', (json.dumps(pre, indent=2, sort_keys=True)+'\n').encode())
        assert sha(TARGET.read_bytes()) == OLD_SHA and jobs_path.read_bytes() == jobs_raw
        assert TARGET.stat().st_dev == (run/'candidate.py').stat().st_dev
        os.replace(run/'candidate.py', TARGET)
        fd = os.open(str(TARGET.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    checks = []
    for args in ([], ['--mode', 'audit']):
        p = subprocess.run([str(PYTHON), '-B', str(TARGET)]+args, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        assert p.returncode == 0, 'audit canary failed; retained preimage requires CAS restore'
        output = json.loads(p.stdout)
        report = Path(output['report'])
        body = json.loads(report.read_text())
        assert body['mode'] == 'audit' and body['audit_status'] == 'CAPACITY_SAMPLED_NO_RETENTION_MUTATION'
        assert not any(k in body for k in ('targets', 'recurring_actions'))
        assert sha(report.read_bytes()) == output['sha256']
        checks.append({'argv': args, 'exit': p.returncode, 'report': str(report),
                       'sha256': output['sha256'], 'pressure': body['disk_after']})
        time.sleep(1.1)
    result = dict(pre, status='COMPLETE', checks=checks,
                  live_sha256=sha(TARGET.read_bytes()), jobs_unchanged=jobs_path.read_bytes() == jobs_raw,
                  receipt=str(run/'receipt.json'), no_new_module_service_or_scheduler=True,
                  automatic_native_cleanup_installed=False, original_recurring_mode_preserved=True)
    assert result['live_sha256'] == sha(raw) and result['jobs_unchanged']
    write(run/'receipt.json', (json.dumps(result, indent=2, sort_keys=True)+'\n').encode())
    print(json.dumps(result, indent=2, sort_keys=True))
