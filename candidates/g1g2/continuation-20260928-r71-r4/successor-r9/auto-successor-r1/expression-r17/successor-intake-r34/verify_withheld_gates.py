"""Bounded fact collection only, never independent acceptance or registration."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import types

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
QUAL = HERE / ('receiver-freeze-r2/runs/'
    '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e/'
    'receiver-source-r34/qualification')
SOURCE = HERE.parent / 'predecessor-source-r35/review/manifest.json'
SOURCE_PIN = 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0'
FACTORY_PIN = 'a081b52fd99382d35b872b694dca514cc9e5f22e3c70e44ead7abbc61242b211'


def raw(path, maximum=2097152):
    if path.resolve() != path or path.stat().st_size > maximum:
        raise ValueError('bounded_physical_file')
    value = path.read_bytes()
    if len(value) > maximum:
        raise ValueError('bounded_file_changed')
    return value


def ref(path):
    value = raw(path)
    return dict(path=str(path.relative_to(ROOT)), bytes=len(value),
                sha256=hashlib.sha256(value).hexdigest())


def forbid_mutation(event, args):
    if event == 'open':
        mode, flags = args[1:3]
        if ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
            (isinstance(flags, int) and flags &
             (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))):
            raise PermissionError('read_only_open')
    if event == 'sqlite3.connect' and not (
            isinstance(args[0], str) and args[0].startswith('file:') and '?mode=ro' in args[0]):
        raise PermissionError('read_only_sqlite')
    if event in {'os.mkdir', 'os.remove', 'os.rename', 'os.rmdir', 'os.link',
                 'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime',
                 'os.system', 'os.fork', 'os.posix_spawn', 'subprocess.Popen',
                 'socket.connect', 'socket.bind'}:
        raise PermissionError('mutation_or_external_execution:' + event)


def child():
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('read_wall_30s')))
    signal.alarm(30)
    sys.addaudithook(forbid_mutation)
    factory_path = HERE / 'installed_sources34.py'
    source = raw(factory_path)
    if hashlib.sha256(source).hexdigest() != FACTORY_PIN:
        raise ValueError('factory_pin')
    factory = types.ModuleType('_withheld_original_source_factory')
    factory.__file__ = str(factory_path)
    exec(compile(source, str(factory_path), 'exec'), factory.__dict__)
    finite, proof = factory.installed(ROOT, SOURCE, SOURCE_PIN)
    intake_path = QUAL.parent / 'intake/intake.json'
    intake = json.loads(raw(intake_path))
    registry_before = finite.read_registry(ROOT)
    registry = finite.legacy.decode(registry_before)
    current_floor = finite.legacy.canonical_floor(ROOT)
    floor_ok = current_floor >= intake['canonical_floor']
    if not floor_ok:
        raise ValueError('floor_rollback')
    predecessor_passed, predecessor_error = False, None
    try:
        finite.settled_predecessor(ROOT, intake['predecessor_policy'], registry)
        predecessor_passed = True
    except Exception as exc:
        predecessor_error = dict(type=type(exc).__name__, message=str(exc))
    source_after = factory.recheck(ROOT, proof)
    if source_after != proof or finite.read_registry(ROOT) != registry_before:
        raise ValueError('source_or_registry_changed')
    print(json.dumps(dict(schema_version='withheld_gates_readback_v1',
        at_utc=datetime.now(timezone.utc).isoformat(),
        qualification_manifest=ref(QUAL / 'manifest.json'), intake=ref(intake_path),
        original_source_proof=proof,
        live_canonical_floor=current_floor, required_canonical_floor=intake['canonical_floor'],
        canonical_floor_gate=floor_ok, original_settled_predecessor_gate=predecessor_passed,
        predecessor_error=predecessor_error,
        predecessor=intake['predecessor_policy'],
        registry_sha256=hashlib.sha256(registry_before).hexdigest(),
        registry_unchanged=True, source_rechecked=True,
        invocation='fresh_process_original_installed_sources34_then_original_finite_functions',
        read_only_audit_enforced=True, independent_acceptance=False,
        registration=False, model_calls=0, economic_execution=False), ensure_ascii=False))


def main():
    if not HERE.is_relative_to(ROOT / '04_reports'):
        raise ValueError('actual_Hub_reports_only')
    started = datetime.now(timezone.utc).isoformat()
    completed = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--child'],
                               capture_output=True, timeout=38)
    if max(len(completed.stdout), len(completed.stderr)) > 131072:
        raise ValueError('capture_bound')
    directory = HERE / 'withheld-gate-facts' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    directory.mkdir(parents=True, exist_ok=False)
    for name, value in [('stdout.raw', completed.stdout), ('stderr.raw', completed.stderr)]:
        with (directory / name).open('xb') as stream:
            stream.write(value)
    receipt = dict(schema_version='withheld_gate_collector_v1', started_utc=started,
        ended_utc=datetime.now(timezone.utc).isoformat(), exit_code=completed.returncode,
        collector=ref(Path(__file__).resolve()),
        stdout=ref(directory / 'stdout.raw'), stderr=ref(directory / 'stderr.raw'),
        proof=json.loads(completed.stdout) if completed.returncode == 0 else None,
        acceptance=False, production_changed=False, allocation_registered=False,
        model_calls=0, original_failure_preserved=True)
    with (directory / 'receipt.json').open('x') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(dict(receipt=ref(directory / 'receipt.json'),
        exit_code=completed.returncode, proof=receipt['proof']), ensure_ascii=False))
    return completed.returncode


if __name__ == '__main__':
    if sys.argv[1:] == ['--child']:
        child()
    elif not sys.argv[1:]:
        sys.exit(main())
    else:
        raise ValueError('unsupported_arguments')
