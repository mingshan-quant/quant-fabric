"""One bounded real-Root negative check; no acceptance, registration or launch."""
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import sys
import types

ROOT = Path('/opt/quant-fabric')
PREFIX = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
PATH = PREFIX / 'successor-intake-r34/qualification_adapter34.py'
PIN = 'cb147bba055a33475df598b606f816e2eabbfeeb19af1e6f122c9f69ea0a180a'
MANIFEST = PREFIX / 'reviewed-terminal-r31/review/manifest.json'
MANIFEST_PIN = '7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f'


def require(ok, reason):
    if not ok:
        raise ValueError('qualifier34_probe:' + reason)


def audit(event, args):
    if event == 'open':
        mode, flags = args[1:3]
        require(not (isinstance(mode, str) and any(c in mode for c in 'wax+')) and
                not (isinstance(flags, int) and flags &
                     (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)), 'write_denied')
    require(event not in {'os.mkdir', 'os.remove', 'os.rename', 'os.rmdir', 'os.link',
        'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime', 'os.system',
        'os.fork', 'os.posix_spawn', 'subprocess.Popen', 'socket.connect', 'socket.bind',
        'sqlite3.connect'}, 'side_effect_denied:' + event)


def checked(path, pin):
    require(path.resolve() == path and path.is_file() and path.stat().st_size < 1048576, 'physical_source')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == pin, 'source_pin')
    return raw


def main():
    sys.dont_write_bytecode = True
    resource.setrlimit(resource.RLIMIT_AS, (536870912, 536870912))
    resource.setrlimit(resource.RLIMIT_CPU, (20, 21))
    def timeout(*_):
        raise TimeoutError('qualifier34_probe:20s_deadline')
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(20)
    sys.addaudithook(audit)
    candidate = checked(PATH, PIN)
    checked(MANIFEST, MANIFEST_PIN)
    module = types.ModuleType('qualifier34_negative_real_root')
    module.__file__ = str(PATH)
    exec(compile(candidate, str(PATH), 'exec'), module.__dict__)
    loaded = []
    original = module._module
    def record(path, pin):
        loaded.append(str(path))
        return original(path, pin)
    module._module = record
    try:
        module._runtime(ROOT, MANIFEST)
    except KeyError as exc:
        require(exc.args == ('finite_receiver_source_binding_v2',), 'different_rejection')
    else:
        raise ValueError('qualifier34_probe:old_source_acceptance_became_receiver_authority')
    require(loaded == [str(ROOT / module.IDENTITY_PATH)], 'helper_executed_before_receiver_scope')
    checked(PATH, PIN)
    checked(MANIFEST, MANIFEST_PIN)
    signal.alarm(0)
    print(json.dumps(dict(status='REAL_ROOT_ACCEPTED_SOURCE_NOT_RECEIVER_REJECTED',
        candidate_sha256=PIN, existing_source_manifest_sha256=MANIFEST_PIN,
        original_signature_verifier='EXECUTED_UNMODIFIED', identity_module_loads=1,
        receiver_helper_loads=0, new_allocation=False, production_writes=0,
        source_qualification=False, registry_acceptance=False, economic_execution=False)))


if __name__ == '__main__':
    main()
