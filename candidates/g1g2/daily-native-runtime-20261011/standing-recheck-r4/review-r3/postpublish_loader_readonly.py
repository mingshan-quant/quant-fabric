"""Fixed R3 actual-wrapper check, stdin via production Python -I -B; no report main."""
import builtins
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time
import types

SPEC = '6224ab5e18db5742439c9322217495ac01e1ee162415871e747daf4cb3ab642d'
ENTRY = Path('/opt/quant-fabric/10_scripts/operating_report.py')
CONTROL = ENTRY.parent / '.qf-report-closure' / SPEC
SLOT = CONTROL / 'generations/new'
PYTHON = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/tools/python-3.14.7+20260901-linux-x64/bin/python3'
FILES = {
    'operating_report.py': (107022, 'a8db6f3be8ad848df3e433e8e4179a5bbefda82c29a063960eef6239786dd6cd'),
    'reporting_snapshot.py': (85019, '4e919fb084ae3d1c410a02c45121c0f0f33ed6cc584674c1725a542fba1da130'),
    'reporting_dimensions.py': (42065, '819d62f64c5fb29bc0b483135bd725e6f60282cbdff9db3e8aec52e2300f91d4'),
    'reporting_evidence.py': (33709, '38635bd3b4bc2e57379c2dcece1e68e2972c6072eb9da094473a6d157a8b6a71'),
    'reporting_front.py': (14283, '59c50a22cb76da3a04112d192effcc985018e63a70a4becc1f25f60d84568b4b'),
}
META = {
    ENTRY: (7927, '9ee2c02ff78852b750b04fe5e5f76de51976b32b9d8e9f0558b85204bd4dc412'),
    CONTROL / 'descriptor.json': (5308, 'c321c5b30e68117b67b8d262e0896ff9e94ff2141464818eb62489077fb17346'),
    CONTROL / 'active.json': (160, '368b2b3d01bf73eddf75f1d61bfa17cb046760c59a88c28b7cdff9f09a34ad32'),
}
SUPPLY = {
    'status': 'CONFIGURED_DAEMON_ACTIVE', 'execution_receipt': False,
    'entry_mode': 'HASH_BOUND_BOOTSTRAP',
    'cron_sha256': 'f5f22b3a647b962e4e8d5e47753624c637a9d780537c93ae68f1f7323d46ede5',
    'hook_sha256': 'f6576697b47c1ad76480c9e6875c63e1836b3748d0db91180c8e7dd79788ddd8',
    'bootstrap_sha256': 'ddcc171f35c53513182e6dd0693204af29cafefbb32ec0b5ff6d2bd73c0fad17',
    'profile_sha256': 'ad4a7a704069cc26a64e42019edeb0d8e14956109bef5fbe31f1934f1b7459e2',
    'owner_scope_sha256': 'cac82fa35e664f2be710455addc623f4042e036ee721b3bb0536c8faad921378',
}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def pinned_read(path, pin):
    require(path.resolve(strict=True) == path, 'PIN_PATH_ALIAS')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_size == pin[0], 'PIN_SIZE_OR_TYPE')
        raw = stream.read(pin[0] + 1)
        after, named = os.fstat(stream.fileno()), path.lstat()
    stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    require(stamp(before) == stamp(after) == stamp(named), 'PIN_FILE_CHANGED')
    require((len(raw), hashlib.sha256(raw).hexdigest()) == pin, 'PIN_HASH')
    return raw


class Forbidden(BaseException):
    pass


class Guard:
    def __init__(self):
        self.phase, self.calls, self.loaded, self.allowed = 'load', [], {}, set()
        self.loader_calls, self.checked_reads, self.denied = 0, 0, []
        self.report_paths = {str(SLOT / name) for name in FILES}
        self.original_import = builtins.__import__

    def stop(self, reason):
        self.denied.append(reason)
        raise Forbidden(reason)

    def imports(self, name, globals=None, locals=None, fromlist=(), level=0):
        owner = (globals or {}).get('__package__', '') if level else name
        generated_stdlib = (not level and name.startswith('_sysconfigdata_') and
                            (globals or {}).get('__name__') == 'sysconfig')
        if not generated_stdlib and owner.split('.')[0] not in sys.stdlib_module_names | {n[:-3] for n in FILES}:
            self.stop('NON_STDLIB_IMPORT:' + name)
        return self.original_import(name, globals, locals, fromlist, level)

    def audit(self, event, args):
        if event.startswith(('socket.', 'ctypes.')) or event in (
                'sqlite3.connect', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork',
                'os.forkpty', 'os.spawn', 'os.startfile', 'os.remove', 'os.rename',
                'os.rmdir', 'os.mkdir', 'os.chmod', 'os.chown', 'os.truncate',
                'os.link', 'os.symlink', 'os.utime', 'os.setxattr', 'os.removexattr'):
            self.stop('FORBIDDEN_EVENT:' + event)
        if event == 'open':
            _, mode, flags = args
            if ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                    flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                self.stop('FILE_WRITE')
        if event == 'subprocess.Popen':
            executable, argv, cwd, env = args
            if (self.phase != 'checker' or self.calls or executable != 'systemctl' or
                    argv != ['systemctl', 'is-active', 'crond'] or cwd is not None or env is not None):
                self.stop('SUBPROCESS_SCOPE')
            self.calls.append(list(argv))

    def profile(self, frame, event, arg):
        if event != 'call':
            return
        code = frame.f_code
        if code.co_filename == str(ENTRY):
            self.loader_calls += code.co_name == '_load_closure'
            self.checked_reads += code.co_name == '_checked_read'
        if code.co_filename in self.report_paths:
            if self.phase == 'load' and code.co_name in ('<module>', '<dictcomp>'):
                if code.co_name == '<module>':
                    self.loaded[code.co_filename] = self.loaded.get(code.co_filename, 0) + 1
            elif self.phase != 'checker' or code not in self.allowed:
                self.stop('REPORT_CALL:' + code.co_name)


def code_tree(code):
    yield code
    for child in code.co_consts:
        if isinstance(child, types.CodeType):
            yield from code_tree(child)


def verify(guard, out):
    before = {str(p): pinned_read(p, pin) for p, pin in META.items()}
    require(all(n[:-3] not in sys.modules for n in FILES), 'PRELOADED_REPORT_MODULE')
    # The whole pinned entry is executed in import mode. Its real _load_closure runs.
    wrapper = types.ModuleType('operating_report')
    wrapper.__file__, wrapper.__package__ = str(ENTRY), ''
    sys.modules['operating_report'] = wrapper
    exec(compile(before[str(ENTRY)], str(ENTRY), 'exec', dont_inherit=True), wrapper.__dict__)
    loaded = sys.modules['operating_report']
    identity = loaded._QF_REPORT_CLOSURE_IDENTITY
    out['identity'] = identity
    require(identity == {
        'spec_id': SPEC, 'generation': 'new',
        'files': {n: {'size_bytes': p[0], 'sha256': p[1]} for n, p in FILES.items()},
        'source_paths': {n: str(SLOT / n) for n in FILES},
        'semantics': 'VERIFIED_BYTES_CAPTURED_BEFORE_EXECUTION_NOT_NEW_ACCEPTANCE',
    }, 'LOADED_IDENTITY')
    require(guard.loader_calls == 1 and guard.checked_reads == 5 and
            guard.loaded == {str(SLOT / n): 1 for n in FILES}, 'REAL_LOADER_CALL_COUNTS')
    for name, pin in FILES.items():
        module = sys.modules[name[:-3]]
        require(module.__file__ == str(SLOT / name) and
                module._QF_CLOSURE_CAPTURED_SHA == pin[1], 'MODULE_IDENTITY')
    snapshot = sys.modules['reporting_snapshot']
    functions = [v for n, v in vars(snapshot).items() if n.startswith('_standing_') and
                 isinstance(v, types.FunctionType)]
    require(len(functions) == 9, 'CHECKER_FUNCTION_SCOPE')
    guard.allowed = {c for fn in functions for c in code_tree(fn.__code__)}
    guard.phase = 'checker'
    out['checker_source'] = snapshot._standing_supply_recheck.__code__.co_filename
    out['result'] = snapshot._standing_supply_recheck(Path('/opt/quant-fabric'))
    guard.phase = 'postcheck'
    require(all(pinned_read(p, pin) == before[str(p)] for p, pin in META.items()), 'POST_META_DRIFT')
    out['metadata_unchanged'] = True
    require(all(out['result'].get(k) == v for k, v in SUPPLY.items()) and
            out['result'].get('execution_receipt') is False, 'CHECKER_NOT_EXPECTED_CONFIGURED')
    require(guard.calls == [['systemctl', 'is-active', 'crond']] and not guard.denied, 'GUARD_COUNTS')


def main():
    started = time.monotonic()
    out = {'scope': 'ACTUAL_WRAPPER_AND_FIVE_MODULE_LOAD_PLUS_STANDING_ONLY',
           'status': 'NOT_VERIFIED', 'python': sys.version.split()[0], 'executable': sys.executable,
           'audit_scope': 'THIS_PYTHON_PROCESS_ONLY_NOT_OS_SANDBOX',
           'production_acceptance': False, 'natural_0605_acceptance': False,
           'supply_freshness_proven': False, 'research_authorization': False}
    guard = Guard()
    code = 2
    try:
        require(sys.flags.isolated and sys.dont_write_bytecode and
                sys.version_info[:3] == (3, 14, 7) and sys.executable == PYTHON, 'RUNTIME_IDENTITY')
        sys.addaudithook(guard.audit)
        builtins.__import__ = guard.imports
        sys.setprofile(guard.profile)
        verify(guard, out)
        out['status'], code = 'LOADED_NEW_AND_CONFIGURED', 0
    except BaseException as exc:
        out['error'] = type(exc).__name__ + ':' + str(exc)[:240]
    finally:
        sys.setprofile(None)
        builtins.__import__ = guard.original_import
    out.update(elapsed_seconds=time.monotonic() - started, subprocess_calls=guard.calls,
               loader_calls=guard.loader_calls, closure_checked_reads=guard.checked_reads,
               module_initializations=guard.loaded, denied=guard.denied, exit_code=code)
    print(json.dumps(out, sort_keys=True))
    return code


if __name__ == '__main__':
    sys.exit(main())
