"""Read-only Hub audit. Invoked over SSH stdin; never imports production jobs."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import urllib.request

ROOT = Path('/opt/quant-fabric')
MISSION = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
FILES = [
    '04_reports/r2r3_accept_health_20260910.json',
    MISSION + '/continuation-20260910-045339/OWNER_CONTINUATION.txt',
    MISSION + '/MISSION.md',
    MISSION + '/closure_R2_manifest.json',
    MISSION + '/r3/operating_delivery_manifest.json',
    MISSION + '/r3/independent_acceptance_request.md',
    '10_scripts/daily_report.sh',
    '10_scripts/daily_report_v6.py',
    '10_scripts/operating_report.py',
    '10_scripts/reporting_snapshot.py',
    '09_configs/hermes/scripts/daily_report_deliver_existing.sh',
    '06_services/hermes/hermes-agent/cron/scheduler.py',
    '06_services/hermes/hermes-agent/cron/jobs.py',
    '06_services/hermes/hermes-agent/cron/scheduler_script.py',
    '06_services/hermes/hermes-agent/cron/scheduler_delivery.py',
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    data = path.read_bytes()
    return {'sha256': digest(data), 'bytes': len(data),
            'mtime_ns': path.stat().st_mtime_ns,
            'base64': base64.b64encode(data).decode()}


def main():
    identity = {'hostname': socket.gethostname()}
    for key in ('instance-id', 'region-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/' + key,
                                    timeout=5) as response:
            identity[key] = response.read().decode().strip()
    assert identity == {'hostname': 'cloud-hub-01',
                        'instance-id': 'i-j6c5p1lit9c8w4oq4wlr',
                        'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
    result = {'registry_role': 'HISTORICAL_ATTACHMENT', 'identity': identity,
              'observed_at': datetime.now(timezone.utc).isoformat(),
              'files': {}, 'commands': []}
    for rel in FILES:
        path = ROOT/rel
        result['files'][rel] = read(path) if path.is_file() else {'status': 'ABSENT'}
    cron = subprocess.run(['crontab', '-l'], capture_output=True, text=True, timeout=10)
    result['commands'].append({'argv': ['crontab', '-l'], 'returncode': cron.returncode,
                               'stdout_sha256': digest(cron.stdout.encode()),
                               'selected_lines': [line for line in cron.stdout.splitlines()
                                                  if any(s in line for s in
                                                         ('daily_report', 'observer', '4-59/10', 'CRON_TZ=', 'TZ='))]})
    for argv in (['date', '--iso-8601=seconds'],
                 ['timedatectl', 'show', '-p', 'Timezone', '-p', 'NTPSynchronized'],
                 ['systemctl', 'show', 'crond', 'hermes-gateway-cloud-hub.service',
                  '-p', 'Id', '-p', 'ActiveState', '-p', 'MainPID', '-p', 'ExecMainStartTimestamp']):
        run = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        result['commands'].append({'argv': argv, 'returncode': run.returncode,
                                   'stdout': run.stdout, 'stderr': run.stderr})
    result['localtime_target'] = str(Path('/etc/localtime').resolve())
    jobs_path = ROOT/'09_configs/hermes/cron/jobs.json'
    jobs_data = jobs_path.read_bytes()
    jobs = json.loads(jobs_data)['jobs']
    result['jobs_source'] = {'path': str(jobs_path), 'sha256': digest(jobs_data),
                             'mtime_ns': jobs_path.stat().st_mtime_ns,
                             'projection': 'allowlisted fields; no prompts, origin, destination, payload, or errors'}
    result['jobs'] = []
    for job in jobs:
        if (job.get('id') == 'fa3182fe5911' or
                any(s in str(job.get(k, '')).lower() for k in ('name', 'script', 'schedule')
                    for s in ('observer', 'daily-report', 'daily_report', '4-59/10'))):
            safe = {k: job.get(k) for k in ('id', 'name', 'enabled', 'state', 'schedule',
                                           'timezone', 'no_agent', 'script', 'next_run_at',
                                           'last_run_at', 'last_status', 'last_delivery_status')}
            safe['destination_identity_sha256'] = digest(json.dumps(
                {k: job.get(k) for k in ('deliver', 'origin')}, sort_keys=True).encode())
            result['jobs'].append(safe)
    result['report_directory_listing'] = []
    reports = ROOT/'04_reports/operating_daily'
    if reports.is_dir():
        for path in sorted(reports.glob('*/*')):
            if path.is_file():
                result['report_directory_listing'].append({
                    'path': str(path), 'sha256': digest(path.read_bytes()),
                    'bytes': path.stat().st_size, 'mtime_ns': path.stat().st_mtime_ns})
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
