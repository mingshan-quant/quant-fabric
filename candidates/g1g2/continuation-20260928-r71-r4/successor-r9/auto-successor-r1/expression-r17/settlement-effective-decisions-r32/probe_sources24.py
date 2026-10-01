"""One bounded read-only SSH probe; preserves failure, never retries or deploys."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'installed_sources24.py'
PREFIX = '''import os, resource, signal, sys
def _source24_timeout(signum, frame):
    raise TimeoutError('source24_wall_12s')
signal.signal(signal.SIGALRM, _source24_timeout)
signal.alarm(12)
resource.setrlimit(resource.RLIMIT_CPU, (12, 13))
resource.setrlimit(resource.RLIMIT_AS, (536870912, 536870912))
def _source24_read_only(event, args):
    if event == 'open':
        mode, flags = args[1:3]
        if ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
            (isinstance(flags, int) and flags &
             (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))):
            raise PermissionError('source24_write_open_denied')
    if event == 'sqlite3.connect':
        if not (isinstance(args[0], str) and args[0].startswith('file:') and '?mode=ro' in args[0]):
            raise PermissionError('source24_nonro_sqlite_denied')
    if event in {'os.mkdir', 'os.remove', 'os.rename', 'os.rmdir', 'os.link',
                 'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime',
                 'os.system', 'os.fork', 'os.posix_spawn', 'subprocess.Popen',
                 'socket.connect', 'socket.bind'}:
        raise PermissionError('source24_mutation_or_external_execution_denied:' + event)
sys.addaudithook(_source24_read_only)
'''


def main():
    collector = Path(__file__).resolve()
    collector_bytes = collector.read_bytes()
    source = SOURCE.read_bytes()
    if SOURCE.is_symlink() or len(source) > 32768:
        raise ValueError('bounded_local_candidate_required')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder = HERE / ('source24-readonly-' + stamp)
    folder.mkdir(mode=0o700)
    started = datetime.now(timezone.utc).isoformat()
    before = time.monotonic()
    args = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
            '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=1',
            'cloud-hub-01', 'timeout 16s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
    try:
        result = subprocess.run(args, input=PREFIX.encode() + source, capture_output=True, timeout=25)
        rc, out, err, failure = result.returncode, result.stdout, result.stderr, None
    except subprocess.TimeoutExpired as exc:
        rc, out, err, failure = None, exc.stdout or b'', exc.stderr or b'', 'MAC_TRANSPORT_TIMEOUT_25S_NO_RETRY'
    if len(out) > 131072 or len(err) > 131072:
        raise ValueError('capture_exceeded_128KiB_bound')
    for name, raw in [('stdout.raw', out), ('stderr.raw', err)]:
        with (folder / name).open('xb') as stream:
            stream.write(raw)
    proof = None
    if rc == 0:
        proof = json.loads(out)
        if proof['candidate_independently_accepted'] or proof['registered'] or proof['new_allocation']:
            raise ValueError('candidate_scope_misrepresented')
    unchanged = SOURCE.read_bytes() == source
    collector_unchanged = collector.read_bytes() == collector_bytes
    status = ('FAILURE_LOCAL_IDENTITY_CHANGED' if not (unchanged and collector_unchanged) else
              'PASS_INSTALLED_SOURCE_IDENTITY_ONLY' if proof else 'FAILURE_PRESERVED')
    receipt = {'schema_version': 'source24_readonly_candidate_probe_receipt_v2',
               'started_at_utc': started, 'ended_at_utc': datetime.now(timezone.utc).isoformat(),
               'duration_seconds': round(time.monotonic() - before, 3), 'ssh_exit_code': rc,
               'failure': failure, 'source_sha256': hashlib.sha256(source).hexdigest(),
               'source_unchanged': unchanged,
               'collector_sha256': hashlib.sha256(collector_bytes).hexdigest(),
               'collector_unchanged': collector_unchanged,
               'stdout_sha256': hashlib.sha256(out).hexdigest(),
               'stderr_sha256': hashlib.sha256(err).hexdigest(),
               'source_provenance_readback': proof,
               'status': status,
               'production_writes': 0, 'new_policy_qualified': False,
               'new_model_calls': 0, 'receiver_deployed': False, 'automatic_retry': False}
    raw = (json.dumps(receipt, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()
    with (folder / 'receipt.json').open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'path': str(folder / 'receipt.json'), 'status': receipt['status'],
                      'sha256': hashlib.sha256(raw).hexdigest(), 'ssh_exit_code': rc,
                      'duration_seconds': receipt['duration_seconds']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
