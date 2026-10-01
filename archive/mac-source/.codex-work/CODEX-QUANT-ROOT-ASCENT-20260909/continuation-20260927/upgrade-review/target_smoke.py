"""Pinned source contracts and in-memory FTS only; never import/start Hermes."""
import argparse
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
import unittest

KERNEL_SHA = 'c918f806b7145f37f2bb0daf61e3ce56e9e95379ecd9df5208dc23376a38a057'
TARGET = 'f97608f178d1ffeca59860195ab7da295f7c8e5f'
OLD = '345cd2b057a452236de401d3534b8502a7465e8d'
TESTS = ('test_packaging_and_entrypoint_changes_are_explicit',
    'test_gateway_wrapper_arguments_parse_without_starting', 'test_qq_changed_methods_only_stt',
    'test_worker_memory_bound_preserved', 'test_worker_scope_argv_keeps_memory_accounting',
    'test_schema_number_is_not_storage_identity',
    'test_real_sqlite_fts_migration_preserves_messages_and_integrity',
    'test_busy_fts_admission_defers_and_marks_stale')


def bounded(path, cap=2000000):
    with Path(path).open('rb') as handle:
        raw = handle.read(cap + 1)
    if len(raw) > cap:
        raise ValueError('FILE_CAP')
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet', type=Path, required=True)
    parser.add_argument('--old-sources', type=Path, required=True)
    parser.add_argument('--target-sources', type=Path, required=True)
    args = parser.parse_args()
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, 'REQUIRE_-I_-S_-B'
    assert (3, 11) <= sys.version_info[:2] < (3, 14), 'PYTHON_RANGE'
    if sys.platform == 'darwin':
        with socket.socket() as sock:
            assert sock.connect_ex(('127.0.0.1', 9)) in (errno.EPERM, errno.EACCES), 'OS_NETWORK_DENIAL_REQUIRED'
    elif sys.platform.startswith('linux'):
        parent = os.environ.get('QF_PARENT_NETNS', '')
        assert re.fullmatch(r'net:\[\d+\]', parent), 'PARENT_NETWORK_NAMESPACE_REQUIRED'
        assert os.readlink('/proc/self/ns/net') != parent, 'ISOLATED_NETWORK_NAMESPACE_REQUIRED'
    else:
        raise RuntimeError('UNSUPPORTED_NETWORK_ISOLATION')
    denied = []
    def audit(event, values):
        blocked = event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.posix_spawn')) or event in (
            'os.system', 'os.fork', 'os.remove', 'os.rename', 'os.mkdir', 'os.rmdir', 'os.link',
            'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime')
        if event == 'open':
            blocked = any(c in (values[1] or '') for c in 'wax+') or bool(values[2] & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if event == 'sqlite3.connect':
            blocked = values[0] != ':memory:'
        if blocked:
            denied.append(event)
            raise PermissionError('SMOKE_FORBIDDEN_' + event)
    sys.addaudithook(audit)
    pins = json.loads(bounded(args.packet / 'source-pins.json', 65536))
    assert pins['target_commit'] == TARGET and pins['old_commit'] == OLD
    checked = []
    roots = {'old': args.old_sources.resolve(), 'new': args.target_sources.resolve()}
    for name, versions in pins['files'].items():
        relative = Path(name)
        assert not relative.is_absolute() and '..' not in relative.parts
        for which, expected in versions.items():
            path = (roots[which] / relative).resolve()
            assert path.is_relative_to(roots[which])
            assert hashlib.sha256(bounded(path)).hexdigest() == expected, 'SOURCE_PIN_MISMATCH:' + which + ':' + name
            checked.append(which + '/' + name)
    kernel = args.packet / 'contract_kernel.py'
    assert hashlib.sha256(bounded(kernel)).hexdigest() == KERNEL_SHA
    spec = importlib.util.spec_from_file_location('pinned_contract_kernel', kernel)
    contracts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contracts)
    class SourceMap:
        def __truediv__(self, value):
            # Existing tests use both version/name strings and version-only paths.
            version, _, suffix = value.partition('/')
            return roots[version] / suffix
    contracts.S = SourceMap()
    output = io.StringIO()
    suite = unittest.TestSuite(contracts.Contracts(name) for name in TESTS)
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    print(json.dumps({'kind': 'PINNED_SOURCE_SMOKE_NOT_NATIVE_STARTUP_OR_ACCEPTANCE',
        'target_commit': TARGET, 'baseline_commit': OLD, 'selected_files_checked': len(checked),
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'denied_operations': denied, 'python': sys.version.split()[0], 'executable': sys.executable,
        'sqlite': sqlite3.sqlite_version, 'production_db_opened': False,
        'application_imports': False, 'service_or_sender_started': False,
        'custom_qq_guard_qualified': False, 'output': output.getvalue()}, indent=2))
    return int(not result.wasSuccessful() or bool(denied))


if __name__ == '__main__':
    raise SystemExit(main())
