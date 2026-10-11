"""Run only the 39 retained scratch tests; never discover or import the API."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--scratch', required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    inventory = json.loads((root / 'ARCHIVE.json').read_text())
    for row in inventory['files']:
        relative = Path(row['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise SystemExit('invalid_archive_path')
        path = root / relative
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise SystemExit('archive_alias')
        data = path.read_bytes()
        if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
            raise SystemExit('archive_pin_mismatch:' + row['path'])
    scratch = args.scratch.absolute()
    if any(p.is_symlink() for p in (scratch, *scratch.parents)):
        raise SystemExit('scratch_alias')
    if scratch.exists() or scratch.is_relative_to(root) or root.is_relative_to(scratch):
        raise SystemExit('fresh_external_scratch_required')
    if str(scratch).startswith(('/opt/', '/etc/', '/run/', '/proc/')):
        raise SystemExit('production_scratch_forbidden')
    scratch.mkdir(mode=0o700)
    # CPython's open audit event omits dir_fd used by tempfile cleanup. Anchor
    # relative read names in scratch; mutating events retain explicit fd checks.
    os.chdir(scratch)
    reads = (root, scratch, Path(sys.base_prefix).resolve(), Path(sys.prefix).resolve())
    denied = []

    def fail(event):
        denied.append(event)
        raise RuntimeError('forbidden_effect:' + event)

    def path_for(value, dir_fd=None):
        if isinstance(value, int):
            return None
        path = Path(os.fsdecode(value))
        if not path.is_absolute() and dir_fd not in (None, -1):
            if sys.platform == 'darwin':
                import fcntl
                parent = os.fsdecode(fcntl.fcntl(dir_fd, 50, bytes(1024)).split(b'\0', 1)[0])
            else:
                parent = os.readlink('/proc/self/fd/' + str(dir_fd))
            path = Path(parent) / path
        return path.resolve()

    def writing(value, dir_fd=None):
        path = path_for(value, dir_fd)
        if path is not None and not path.is_relative_to(scratch):
            fail('write_outside_scratch')

    def audit(event, values):
        if event.startswith('socket.') or event in {
            'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.fork',
            'os.exec', 'sqlite3.connect', 'ctypes.dlopen', 'ctypes.dlsym',
        }:
            fail(event)
        if event == 'open' and not isinstance(values[0], int):
            path = path_for(values[0])
            mode, flags = values[1:3]
            write = (isinstance(mode, str) and any(x in mode for x in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if write:
                writing(path)
            elif not any(path.is_relative_to(p) for p in reads):
                fail('read_outside_code_scratch_stdlib')
        if event in {'os.mkdir', 'os.chmod'}:
            writing(values[0], values[2])
        elif event == 'os.chown':
            writing(values[0], values[3])
        elif event in {'os.remove', 'os.rmdir'}:
            writing(values[0], values[1])
        elif event == 'os.rename':
            writing(values[0], values[2])
            writing(values[1], values[3])
        elif event == 'os.symlink':
            writing(values[0])
            writing(values[1], values[2])
        elif event in {'os.link', 'os.truncate', 'os.chdir'}:
            fail(event)

    sys.addaudithook(audit)
    spec = importlib.util.spec_from_file_location('api28_retained_tests', root / 'tests/recovery_cases.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.HERE = scratch
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c)
                               for c in (module.Fixture, module.WorkerIdentity))
    if suite.countTestCases() != 39:
        raise RuntimeError('retained_case_count_changed')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'skipped': len(result.skipped), 'audit_denials': denied,
        'classes': ['Fixture', 'WorkerIdentity'], 'excluded': ['RealBundle', 'bundle_probe'],
        'qualification': 'relocated scratch transaction/CAS/Host-reader only; not native adoption or RUN',
        'API_imported': False, 'production': False, 'network': False, 'provider_calls': 0,
        'deployer_sha256': hashlib.sha256(module.SOURCE.read_bytes()).hexdigest(),
    }
    (scratch / 'RECOVERY_RESULTS.json').write_text(json.dumps(report, indent=2) + '\n')
    return int(not result.wasSuccessful() or bool(denied))


if __name__ == '__main__':
    raise SystemExit(main())
