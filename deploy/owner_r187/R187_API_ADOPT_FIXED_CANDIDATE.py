"""Owner coordinator only: fixed API source replacement after the old parent hold. Never invoked by Main in this construction.
"""
PINS = {'target': '/opt/quant-fabric/11_packages/research_intake_v1/r55-frozen-checkpoint-renewal-20261112-r185', 'source_commit': 'df6a8593828941eb58a8693c9ca04b83b562b893', 'scope_sha256': '77583d981fe9fb1bbfe2b522be6a7ea16a56c07b212245f71f376d5eacdcfec4', 'old_pid': 369086, 'drop': '/etc/systemd/system/cloud-hub-api-tls.service.d/zzzzzzzzzzzz-20261108-reviewed-live-repair.conf', 'drop_sha256': '6ea968ef28997af6a4f7352435331ea8f5a29a901b1c8358fd9aaa1592a6877f', 'old_api_root': '/opt/quant-fabric/11_packages/research_intake_v1/r55-dynamic-account-20261112-r165', 'parent_pid': 0}
from pathlib import Path
import subprocess, json, hashlib, os, ssl, urllib.request, urllib.error, time, datetime

def live_status_matches(value):
    expected = PINS.get('live_status')
    if expected is not None:
        return (expected.get('phase') == 'ON' and expected.get('new_entries_allowed') is False
                and expected.get('manage_existing') is True and value == expected)
    return (value['actual_loaded_live'] and value['phase'] == 'ON'
            and value['new_entries_allowed'] is False
            and value['open_trade_count'] == value['open_order_count'] == 0)

def candidate_drop(raw, base):
    lines = [l for l in raw.decode().splitlines() if not l.startswith('ExecStart=') and (not l.startswith('Environment=QF_RESEARCH_READ_SOURCE_COMMIT='))]
    if PINS.get('enable_research_read') is True:
        lines = [l for l in lines if not l.startswith('Environment=QF_RESEARCH_READ_V1=')]
        lines.append('Environment=QF_RESEARCH_READ_V1=1')
    lines += ['ExecStart=', 'ExecStart=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B ' + str(base / 'research_api_bootstrap_v1.py') + ' --role tls --release ' + str(base) + ' --scope ' + str(base / 'API_OWNER_SCOPE.json') + ' --scope-sha256 ' + PINS['scope_sha256'], 'Environment=QF_RESEARCH_READ_SOURCE_COMMIT=' + PINS['source_commit']]
    return ('\n'.join(lines) + '\n').encode()

unit = 'cloud-hub-api-tls.service'
base = Path(PINS['target'])
drop = Path(PINS['drop'])
record = base / 'API_ADOPTION_RESULT.json'
assert os.geteuid() == 0 and (not record.exists()), 'UNKNOWN_PRIOR_API_RESULT_INSPECT'
now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
assert not (6, 30) <= (now.hour, now.minute) < (7, 30), 'WAIT_0630_0730'
assert hashlib.sha256((base / 'API_OWNER_SCOPE.json').read_bytes()).hexdigest() == PINS['scope_sha256']
manifest = json.loads((base / 'SOURCE_MANIFEST.json').read_bytes())
assert manifest['source_commit'] == PINS['source_commit']
for (n, pin) in manifest['files'].items():
    assert hashlib.sha256((base / n).read_bytes()).hexdigest() == pin
raw = drop.read_bytes()
assert hashlib.sha256(raw).hexdigest() == PINS['drop_sha256']
pid = int(subprocess.check_output(['systemctl', 'show', unit, '--property=MainPID', '--value']))
assert pid > 0
argv = Path('/proc/' + str(pid) + '/cmdline').read_bytes()
assert PINS['old_api_root'].encode() in argv
before = json.loads(subprocess.check_output(['/usr/local/sbin/qf-live', 'status']))
assert live_status_matches(before)
trading_unit = 'qf-native-' + before['run_id'] + '.service'
trading_pid = subprocess.check_output(['systemctl', 'show', trading_unit, '--property=MainPID', '--value'])
assert int(subprocess.check_output(['systemctl', 'show', 'qf-native-supervisor.service', '--property=MainPID', '--value'])) == PINS['parent_pid']
newraw = candidate_drop(raw, base)
assert hashlib.sha256(drop.read_bytes()).hexdigest() == PINS['drop_sha256']
(base / 'API_DROP_PREIMAGE.conf').write_bytes(raw)
(base / 'API_DROP_PREIMAGE.conf').chmod(384)
def publish(body):
    tmp = drop.with_suffix('.r187-tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 420)
    with os.fdopen(fd, 'wb') as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, drop)
    fd = os.open(drop.parent, os.O_RDONLY | os.O_DIRECTORY)
    os.fsync(fd)
    os.close(fd)
try:
    publish(newraw)
    subprocess.run(['systemctl', 'daemon-reload'], check=True, timeout=20)
    subprocess.run(['systemctl', 'restart', unit], check=True, timeout=60)
    newpid = int(subprocess.check_output(['systemctl', 'show', unit, '--property=MainPID', '--value']))
    assert newpid > 0 and newpid != pid
    assert str(base).encode() in Path('/proc/' + str(newpid) + '/cmdline').read_bytes()
    ctx = ssl.create_default_context(cafile='/opt/quant-fabric/09_configs/cloud-hub-api/tls/worker-ca.pem')
    ctx.check_hostname = False
    health = None
    for _ in range(10):
        try:
            health = json.loads(urllib.request.urlopen('https://127.0.0.1:18443/health', context=ctx, timeout=2).read())
            break
        except (OSError, ValueError):
            time.sleep(0.5)
    assert health and health['status'] == 'ok'
    if PINS.get('enable_research_read') is True:
        index = json.loads(urllib.request.urlopen('https://127.0.0.1:18443/api/research/artifacts', context=ctx, timeout=2).read())
        assert index['source_commit'] == PINS['source_commit'] and 'cross_contract_vectors_v1.json' in index['files']
        try:
            urllib.request.urlopen('https://127.0.0.1:18443/api/research/status', context=ctx, timeout=2)
        except urllib.error.HTTPError as error:
            assert error.code == 401, 'READ_STATUS_ROUTE_UNAVAILABLE'
        else:
            raise AssertionError('READ_STATUS_AUTH_REQUIRED')
    after = json.loads(subprocess.check_output(['/usr/local/sbin/qf-live', 'status']))
    assert live_status_matches(after) and after['run_id'] == before['run_id']
    assert subprocess.check_output(['systemctl', 'show', trading_unit, '--property=MainPID', '--value']) == trading_pid
    assert int(subprocess.check_output(['systemctl', 'show', 'qf-native-supervisor.service', '--property=MainPID', '--value'])) == PINS['parent_pid']
    result = {'state': 'API_RECEIVER_ADOPTED', 'source_commit': PINS['source_commit'], 'api_pid': newpid, 'health': health, 'live_status': after, 'trading_restarted': False, 'live_policy_changed': False, 'drop_sha256': hashlib.sha256(newraw).hexdigest()}
except BaseException as error:
    publish(raw)
    subprocess.run(['systemctl', 'daemon-reload'], check=True, timeout=20)
    subprocess.run(['systemctl', 'restart', unit], check=True, timeout=60)
    result = {'state': 'API_ROLLED_BACK_INSPECT', 'error_type': type(error).__name__, 'trading_restarted': False, 'live_policy_changed': False}
fd = os.open(record, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 384)
with os.fdopen(fd, 'wb') as f:
    f.write((json.dumps(result, sort_keys=True) + '\n').encode())
    f.flush()
    os.fsync(f.fileno())
fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY)
os.fsync(fd)
os.close(fd)
print(json.dumps(result))
raise SystemExit(0 if result['state'] == 'API_RECEIVER_ADOPTED' else 1)
