import ast
import ctypes
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import struct
import sys
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
sha = lambda b: hashlib.sha256(b).hexdigest()
out = {'schema': 'quant-fabric/actual-material-preflight/1',
       'started_at_utc': datetime.now(timezone.utc).isoformat(),
       'pid': os.getpid(), 'python': sys.version, 'executable': sys.executable,
       'production_writes': 0, 'provider_calls': 0, 'worker_calls': 0,
       'formal_acceptance': False, 'economic_result': False}
started = time.monotonic()
try:
    assert os.uname().machine == 'x86_64'
    binary = Path(sys.executable).resolve(strict=True)
    out['binary_sha256'] = sha(binary.read_bytes())
    assert out['binary_sha256'] == 'c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
    candidate = HERE/'preflight_material.py'
    assert sha(candidate.read_bytes()) == '8fd0fb8ea32c9f4b78330b153fc7d46ccc106e29cfb1e58e8cff276734ad8557'
    source_map = json.loads((HERE/'source-map.json').read_bytes())
    job = json.loads((HERE/'actual-input-bindings.json').read_bytes())
    assert sha((HERE/'actual-input-bindings.json').read_bytes()) == '6bf4347eef98372d2285445e52a30298f2fa6ba808ce4083f946ee7a5bf08450'
except AssertionError:
    # The exact input pin is asserted below as well; errors retain stage identity.
    out['qualification_error'] = 'BOOTSTRAP_PIN_OR_ARCH_MISMATCH'
    print(json.dumps(out)); raise SystemExit(2)

try:
    out['phase'] = 'VERIFY_BOUND_INPUTS'
    index = json.loads((HERE/'source-index.json').read_bytes())
    before = {}
    for entry in index['sources']:
        p = Path(source_map[entry['role']])
        assert p.resolve(strict=True) == p
        raw = p.read_bytes()
        assert len(raw) == entry['size_bytes'] and sha(raw) == entry['sha256']
        before[str(p)] = sha(raw)
    for field in ('policy_reference', 'request_reference'):
        ref = job[field]; p = ROOT/ref['path']
        assert sha(p.read_bytes()) == ref['sha256']
        before[str(p)] = ref['sha256']
    out['source_pins_before'] = before
    out['phase'] = 'VERIFY_OS_PROTECTION'
    flags = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
    assert flags['NoNewPrivs'].strip() == '1' and flags['CapEff'].strip() == '0000000000000000'
    denied = []
    for family in (socket.AF_UNIX, socket.AF_INET, socket.AF_INET6):
        try:
            s = socket.socket(family, socket.SOCK_STREAM); s.close()
        except OSError as error:
            denied.append({'family': family, 'errno': error.errno})
        else:
            raise AssertionError('NATIVE_SOCKET_NOT_DENIED')
    out['native_socket_denials'] = denied
    try:
        fd = os.open('/opt/quant-fabric/09_configs', os.O_RDONLY); os.close(fd)
    except OSError as error:
        out['production_config_read_denied'] = error.errno
    else:
        raise AssertionError('PRODUCTION_CONFIG_VISIBLE')
    instructions = json.loads((HERE/'FIXED_FILTER_INSTRUCTIONS.json').read_bytes())
    encoded = b''.join(struct.pack('<HBBI', *i) for i in instructions['instructions'])
    assert len(instructions['instructions']) == 147
    assert sha(encoded) == '2d54aeca439d5e534b9de08adead5270e7c26cc7f6ed12fb54737def82c14734'
    class Filter(ctypes.Structure):
        _fields_ = [('code', ctypes.c_ushort), ('jt', ctypes.c_ubyte), ('jf', ctypes.c_ubyte), ('k', ctypes.c_uint)]
    class Program(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ushort), ('filters', ctypes.POINTER(Filter))]
    array = (Filter*147)(*(Filter(*i) for i in instructions['instructions']))
    assert sha(bytes(array)) == sha(encoded)
    libc = ctypes.CDLL(None, use_errno=True)
    assert libc.prctl(38, 1, 0, 0, 0) == 0
    program = Program(147, array)
    assert libc.prctl(22, 2, ctypes.byref(program), 0, 0) == 0
    try:
        fd = os.open('/tmp/qf-material-preflight-deny-'+str(os.getpid()), os.O_CREAT|os.O_WRONLY, 0o600)
        os.close(fd)
    except OSError as error:
        out['native_write_denied'] = error.errno
        assert error.errno in (errno.EACCES, errno.EROFS, errno.EPERM)
    else:
        raise AssertionError('NATIVE_WRITE_NOT_DENIED')
    out['filter'] = {'count': 147, 'sha256': sha(encoded), 'child_only': True}
    out['phase'] = 'ACTUAL_FROZEN_MATERIAL_SEMANTICS'
    module = type(sys)('qf_engineering_material_preflight_r2')
    module.__file__ = str(candidate)
    exec(compile(candidate.read_bytes(), str(candidate), 'exec'), module.__dict__)
    result = module.preflight(str(ROOT), source_map, job)
    assert result['status'] == 'NOT_QUALIFIED'
    assert result['formal_admission'] is False and result['runtime_acceptance'] is False
    out['result'] = result
    out['source_pins_after'] = {p: sha(Path(p).read_bytes()) for p in before}
    assert out['source_pins_before'] == out['source_pins_after']
    out['protected_sources_unchanged'] = True
    out['duration_seconds'] = time.monotonic()-started
    out['finished_at_utc'] = datetime.now(timezone.utc).isoformat()
    out['phase'] = 'COMPLETE_ENGINEERING_ONLY'
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    raise SystemExit(0 if result['outcome'] == 'ENGINEERING_INITIAL_CONTEXT_SEMANTICS_VALID' else 2)
except Exception as error:
    out['qualification_error'] = type(error).__name__
    out['qualification_reason'] = str(error) if isinstance(error, AssertionError) else 'CONTROLLED_QUALIFICATION_FAILURE'
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    raise SystemExit(2)
