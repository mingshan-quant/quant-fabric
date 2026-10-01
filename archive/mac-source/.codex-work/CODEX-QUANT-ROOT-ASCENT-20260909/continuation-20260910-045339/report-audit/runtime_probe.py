"""Bounded metadata/source readback, no production entrypoint execution."""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import time
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path('/opt/quant-fabric')
MISSION = ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    identity = {'hostname': socket.gethostname()}
    for key in ('instance-id', 'region-id', 'eipv4'):
        with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key, timeout=5) as response:
            identity[key] = response.read().decode().strip()
    assert identity == {'hostname': 'cloud-hub-01', 'instance-id': 'i-j6c5p1lit9c8w4oq4wlr',
                        'region-id': 'cn-hongkong', 'eipv4': '47.239.19.85'}
    out = {'registry_role': 'HISTORICAL_ATTACHMENT', 'identity': identity,
           'observed_at': datetime.now(timezone.utc).isoformat(), 'files': {}, 'commands': []}
    files = [ROOT/'06_services/hermes/hermes-agent/hermes_time.py',
             ROOT/'06_services/hermes/hermes-agent/cron/executions.py',
             ROOT/'06_services/hermes/hermes-agent/hermes_cli/send_cmd.py',
             MISSION/'r3/DELIVERY.md', MISSION/'r3/FROZEN/scope.json',
             MISSION/'r3/FROZEN/freeze_receipt.json',
             MISSION/'r3/runtime-smoke-20260910T035547Z.json',
             ROOT/'04_reports/operating_daily/qf-daily-20260910-bj0600/seal.json',
             ROOT/'04_reports/operating_daily/qf-daily-20260910-bj0600/current.json',
             ROOT/'04_reports/operating_daily/qf-daily-20260910-bj0600/delivery.json',
             ROOT/'04_reports/operating_daily/qf-daily-20260910-bj0600/revisions/0001.json',
             ROOT/'04_reports/operating_daily/qf-daily-20260910-bj0600/revisions/0001.md']
    for path in files:
        if path.is_file():
            raw = path.read_bytes()
            out['files'][str(path)] = {'sha256': sha(raw), 'bytes': len(raw),
                                      'base64': base64.b64encode(raw).decode()}
        else:
            out['files'][str(path)] = {'status': 'ABSENT'}
    # Selected non-secret runtime settings, not a config/environment dump.
    out['process_settings'] = {}
    for service in ('crond', 'hermes-gateway-cloud-hub.service'):
        run = subprocess.run(['systemctl', 'show', service, '-p', 'MainPID', '--value'],
                             capture_output=True, text=True, check=True, timeout=5)
        pid = int(run.stdout.strip())
        settings = {}
        for entry in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0'):
            key, _, value = entry.partition(b'=')
            if key.decode() in ('TZ', 'HERMES_TIMEZONE', 'HERMES_CRON_SCRIPT_TIMEOUT', 'HERMES_HOME'):
                settings[key.decode()] = value.decode()
        out['process_settings'][service] = {'pid': pid, 'allowlisted_settings': settings}
    import yaml
    config = ROOT/'09_configs/hermes/config.yaml'
    raw = config.read_bytes()
    parsed = yaml.safe_load(raw)
    out['config_settings'] = {'path': str(config), 'sha256': sha(raw),
                              'timezone': parsed.get('timezone'),
                              'cron_script_timeout_seconds': (parsed.get('cron') or {}).get('script_timeout_seconds')}
    out['dotenv_allowlisted_settings'] = {}
    for line in (ROOT/'09_configs/hermes/.env').read_text().splitlines():
        key, separator, value = line.strip().partition('=')
        if separator and key in ('HERMES_TIMEZONE', 'HERMES_CRON_SCRIPT_TIMEOUT'):
            out['dotenv_allowlisted_settings'][key] = value.strip().strip('\"\'')
    arithmetic = '''from croniter import croniter
from datetime import datetime
from zoneinfo import ZoneInfo
import importlib.metadata, json
base = datetime(2026, 9, 10, 6, 0, tzinfo=ZoneInfo('Asia/Shanghai'))
out = {'croniter_version': importlib.metadata.version('croniter'), 'schedule_arithmetic': {}}
for expr in ('4-59/10 * * * *', '0 6 * * *', '5 6 * * *'):
    iterator = croniter(expr, base)
    out['schedule_arithmetic'][expr] = {'base': base.isoformat(),
        'next_six': [iterator.get_next(datetime).isoformat() for _ in range(6)]}
print(json.dumps(out))
'''
    argv = [str(ROOT/'06_services/hermes/hermes-agent/venv/bin/python'), '-B', '-c', arithmetic]
    run = subprocess.run(argv, capture_output=True, text=True, timeout=10, check=True)
    out.update(json.loads(run.stdout))
    out['commands'].append({'argv': argv, 'returncode': run.returncode, 'stdout': run.stdout})
    argv = ['journalctl', '-u', 'crond', '--since', '2026-09-10 05:55:00',
            '--until', '2026-09-10 06:10:00', '--no-pager', '-o', 'short-iso']
    run = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    out['commands'].append({'argv': argv, 'returncode': run.returncode,
                            'stdout_sha256': sha(run.stdout.encode()),
                            'selected_lines': [s for s in run.stdout.splitlines() if 'daily_report.sh' in s]})
    log = Path('/var/log/cron')
    if log.is_file():
        with log.open('rb') as stream:
            stream.seek(max(0, log.stat().st_size-1024*1024))
            tail = stream.read(1024*1024)
        out['os_cron_log'] = {'path': str(log), 'tail_bytes': len(tail), 'tail_sha256': sha(tail),
                              'selected_lines': [s for s in tail.decode(errors='replace').splitlines()
                                                 if 'daily_report.sh' in s][-4:]}
    db = ROOT/'09_configs/hermes/cron/executions.db'
    conn = sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=1)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA query_only=ON')
        deadline = time.monotonic()+5
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.execute('BEGIN')
        columns = [row[1] for row in conn.execute('PRAGMA table_info(executions)')]
        safe_columns = [k for k in ('id', 'job_id', 'status', 'state', 'created_at', 'started_at',
                                     'finished_at', 'scheduled_at', 'delivery_status') if k in columns]
        query = 'SELECT '+','.join(safe_columns)+' FROM executions WHERE job_id=? ORDER BY started_at DESC LIMIT 3'
        rows = [dict(row) for job in ('fa3182fe5911', 'd786d873fc34') for row in conn.execute(query, (job,))]
        out['executions'] = {'path': str(db), 'query': query, 'columns': safe_columns,
                             'params_per_query': [['fa3182fe5911'], ['d786d873fc34']], 'query_only': True,
                             'rows': rows, 'rows_sha256': sha(json.dumps(rows, sort_keys=True).encode())}
    finally:
        conn.close()
    out['delivery_output_refs'] = []
    for path in sorted((ROOT/'09_configs/hermes/cron/output/fa3182fe5911').glob('*'))[-3:]:
        if path.is_file():
            raw = path.read_bytes()
            out['delivery_output_refs'].append({'path': str(path), 'sha256': sha(raw),
                                                'bytes': len(raw), 'mtime_ns': path.stat().st_mtime_ns})
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main()
