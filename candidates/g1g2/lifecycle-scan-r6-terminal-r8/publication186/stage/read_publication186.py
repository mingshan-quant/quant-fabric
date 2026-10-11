"""Fixed186 publication receipt projection only; original185 read functions, stdout only."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import time

ROOT = Path('/opt/quant-fabric')
RELEASE = ROOT / '04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release186-terminal-r8/main-transport'
PATHS = {'identity': RELEASE / 'RELEASE_IDENTITY.json'}
LIMITS = {'identity': 65536}
IDENTITY_SHA = 'e8f24155a8d48a37fb34e9a1e304e77b818b15f29a72e949bb0211c4f95a689c'
VERSION = '1.1.23.186'
OWNER = 'task_scheduler_worker_host'
TOTAL_SECONDS = 12
OUTPUT_LIMIT = 16384
RECORD_LIMIT = 65536
STREAM_LIMIT = 2097152
PROPERTIES = ('Id', 'LoadState', 'ActiveState', 'SubState', 'Result', 'Restart',
              'ExecMainStatus', 'ExecMainStartTimestamp', 'ExecMainExitTimestamp')
sha = lambda raw: hashlib.sha256(raw).hexdigest()


class Held(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Held('invalid_arguments')


def need(ok, code):
    if not ok:
        raise Held(code)


def signature(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)


def ancestors(path):
    need(path.is_absolute() and '..' not in path.parts, 'absolute_no_dotdot')
    for parent in reversed(path.parents):
        need(stat.S_ISDIR(parent.lstat().st_mode), 'ancestor_not_plain_directory')


def read(path, limit):
    # Original180 lstat/open/fstat/recheck contract, plus ancestor rejection.
    ancestors(path)
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
         and before.st_size <= limit, 'plain_bounded_source:' + path.name)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    ancestors(path)
    need(signature(before) == signature(opened) == signature(after) == signature(path.lstat())
         and len(raw) == before.st_size, 'source_changed:' + path.name)
    return raw


def identity(raw):
    need(sha(raw) == IDENTITY_SHA, 'fixed186_release_identity_changed')
    ident = json.loads(raw)
    need(ident['worker_version'] == VERSION, 'fixed186_required')
    return ident


def receipt_paths(phase, attempt):
    need(phase in ('publication', 'dryrun', 'ingest', 'capture'), 'fixed_phase')
    need(type(attempt) is int and 1 <= attempt <= (20 if phase == 'capture' else 1), 'fixed_attempt')
    prefix = 'orchestration/' if phase == 'publication' else ''
    log = prefix + 'runlogs/' + phase + '-' + str(attempt) + '/'
    paths = {log + 'LAUNCH_INTENT.json': RECORD_LIMIT, log + 'RETURN.json': RECORD_LIMIT,
             log + 'stdout': STREAM_LIMIT}
    if phase == 'publication':
        paths['publication.json'] = RECORD_LIMIT
    elif phase in ('dryrun', 'ingest'):
        paths['preflight/' + phase + '.intent.json'] = RECORD_LIMIT
        paths['preflight/' + phase + '.result.json'] = RECORD_LIMIT
    return paths


def sample(path, limit, optional=False):
    try:
        before = signature(path.lstat())
        raw = read(path, limit)
        need(signature(path.lstat()) == before, 'sample_identity_changed')
        return raw, before
    except FileNotFoundError:
        if optional:
            return None, None
        raise


def digest_info(raw):
    return {'exists': False} if raw is None else {'exists': True, 'bytes': len(raw), 'sha256': sha(raw)}


def safe_record(name, raw, ident):
    out = digest_info(raw)
    if raw is None or name.endswith('/stdout') or name.endswith('.intent.json'):
        return out
    value = json.loads(raw)
    need(type(value) is dict, 'receipt_object_required')
    if name == 'publication.json':
        out['phase_is_published_pending_native_activation'] = value.get('phase') == 'PUBLISHED_PENDING_NATIVE_ACTIVATION'
        out['release_pins_match'] = all(value.get(k) == ident[k] for k in
            ('package_sha256', 'manifest_sha256', 'source_hash', 'manifest_identity_hash', 'binding_delta_manifest_sha256'))
    elif name.endswith('/LAUNCH_INTENT.json'):
        out['one_attempt_no_retry'] = value.get('state') == 'ONE_ATTEMPT_NO_RETRY'
        out['argv_exported'] = False
    else:
        for key in ('returncode', 'owned_child_exit_proven', 'automatic_retry', 'stored_stdout_bytes'):
            v = value.get(key)
            if v is None or type(v) in (bool, int):
                out[key] = v
        out['returned_confirmed'] = value.get('state') == 'RETURNED_CONFIRMED'
        out['child_returned_not_business_qualification'] = value.get('state') == 'CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION'
    return out


def unit_command(unit):
    need(type(unit) is str and re.fullmatch(r'qf186-[a-z0-9][a-z0-9-]{1,100}(?:\.service)?', unit), 'exact186_unit_required')
    return ['/usr/bin/systemctl', '--no-pager', 'show', unit,
            '--property=' + ','.join(PROPERTIES)]


def parse_unit(raw, unit):
    need(len(raw) <= 8192, 'unit_output_bound')
    values = {}
    for line in raw.decode('utf-8').splitlines():
        key, sep, value = line.partition('=')
        need(sep and key in PROPERTIES and key not in values, 'unit_properties')
        values[key] = value
    need(set(values) == set(PROPERTIES), 'unit_properties_incomplete')
    need(values['Id'] == unit.removesuffix('.service') + '.service', 'unit_identity')
    out = {'unit': values['Id'], 'properties_sha256': sha(raw)}
    for key in ('LoadState', 'ActiveState', 'SubState', 'Result', 'Restart'):
        value = values[key]
        need(value == '' or re.fullmatch('[a-z0-9_-]{1,64}', value), 'unit_enum')
        out[key] = value
    need(re.fullmatch('[0-9]{1,10}', values['ExecMainStatus']), 'unit_exit_status')
    out['ExecMainStatus'] = int(values['ExecMainStatus'])
    for key in ('ExecMainStartTimestamp', 'ExecMainExitTimestamp'):
        value = values[key]
        need(len(value) <= 96 and all(32 <= ord(c) < 127 for c in value), 'unit_timestamp')
        out[key] = value
    return out


def unit_read(unit):
    argv = unit_command(unit)
    deadline = time.monotonic() + 3
    streams = {'stdout': bytearray(), 'stderr': bytearray()}
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C',
                               'SYSTEMD_PAGER': '', 'SYSTEMD_COLORS': '0'})
    try:
        with selectors.DefaultSelector() as selector:
            for label, pipe in (('stdout', process.stdout), ('stderr', process.stderr)):
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, label)
            while selector.get_map():
                need(time.monotonic() < deadline, 'unit_deadline')
                for key, _ in selector.select(0.05):
                    chunk = os.read(key.fileobj.fileno(), 8193)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    streams[key.data].extend(chunk)
                    need(len(streams[key.data]) <= 8192, 'unit_output_bound')
        process.wait(timeout=max(0.001, deadline - time.monotonic()))
        need(process.returncode == 0 and not streams['stderr'], 'unit_read_failed')
        return parse_unit(bytes(streams['stdout']), unit)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=1)
        process.stdout.close()
        process.stderr.close()


def receipts(phase, attempt, unit):
    unit_command(unit)
    identity_sample = sample(PATHS['identity'], LIMITS['identity'])
    identity_raw = identity_sample[0]
    ident = identity(identity_raw)
    paths = receipt_paths(phase, attempt)
    first_unit = unit_read(unit)
    samples = {name: sample(RELEASE / name, limit, optional=True) for name, limit in paths.items()}
    raw = {name: value[0] for name, value in samples.items()}
    for name, limit in paths.items():
        need(sample(RELEASE / name, limit, optional=True) == samples[name], 'receipt_sampling_changed')
    need(sample(PATHS['identity'], LIMITS['identity']) == identity_sample, 'identity_sampling_changed')
    need(unit_read(unit) == first_unit, 'unit_sampling_changed')
    return {'schema': 'fixed186_unit_receipt_observation_v1', 'phase': phase, 'attempt': attempt,
            'observed_utc': datetime.now(timezone.utc).isoformat(), 'unit': first_unit,
            'files': {name: safe_record(name, data, ident) for name, data in raw.items()},
            'status': 'STABLE_OBSERVATION_NOT_BUSINESS_ACCEPTANCE',
            'unit_to_receipt_binding_proven': False, 'absence_is_not_no_effect': True,
            'raw_result_or_argv_exported': False, 'automatic_retry': False}


def emit(value):
    value.update(readonly=True, SDK_calls=0, Provider_calls=0, task_calls=0, DB_opened=False,
                 explicit_filesystem_writes=False)
    raw = json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2)
    need(len(raw.encode()) + 1 <= OUTPUT_LIMIT, 'output_bound')
    print(raw)


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest='mode', required=True)
    r = sub.add_parser('receipts')
    r.add_argument('--phase', choices=('publication',), required=True)
    r.add_argument('--attempt', type=int, required=True)
    r.add_argument('--unit', required=True)
    args = None
    try:
        args = parser.parse_args(argv)
        need(sys.platform.startswith('linux'), 'Main_Linux_read_only')
        need(os.environ.get('QF_ROOT') in (None, '', str(ROOT)), 'root_override')
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(Held('completion_deadline')))
        signal.setitimer(signal.ITIMER_REAL, TOTAL_SECONDS)
        value = receipts(args.phase, args.attempt, args.unit)
        emit(value)
        return 0
    except Exception as exc:
        emit({'status': 'HELD', 'mode': None if args is None else args.mode,
              'code': str(exc) if isinstance(exc, Held) else type(exc).__name__,
              'raw_error_exported': False, 'admission_qualified': False})
        return 2
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


if __name__ == '__main__':
    raise SystemExit(main())
