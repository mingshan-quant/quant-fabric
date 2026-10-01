"""Run only this local candidate. Deny network, subprocesses and all external writes."""
from __future__ import annotations

import ast
import contextlib
import difflib
import hashlib
import importlib
import importlib.abc
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

REPORTS = Path(__file__).resolve().parent
PREVIOUS = REPORTS.parent
BASE = PREVIOUS.parent
FRESH = BASE / 'fresh-report'
PROOF = BASE / 'fresh-report-proof'
PREVIOUS_FREEZE_SHA = '5a6b71a75958e2b1286afc85e63aaae22194412d610aa24cea657c92081c1b23'
previous_freeze_raw = (PREVIOUS / 'FREEZE.json').read_bytes()
if hashlib.sha256(previous_freeze_raw).hexdigest() != PREVIOUS_FREEZE_SHA:
    raise ValueError('PREVIOUS_FREEZE_IDENTITY_CHANGED')
previous_manifest = json.loads(previous_freeze_raw)
PRESERVED = {PREVIOUS / row['path']: row['sha256'] for row in previous_manifest['immutable_files']}
PRESERVED[PREVIOUS / 'FREEZE.json'] = PREVIOUS_FREEZE_SHA
READ_FILES = set(PRESERVED)
RUN = REPORTS / ('test-run-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ'))
RUN.mkdir()
sys.dont_write_bytecode = True
# Prime the real standard-library time zone before the renderer's no-IO probes.
ZoneInfo('Asia/Shanghai')
READ_ROOTS = [REPORTS, FRESH, PROOF, Path(sys.base_prefix).resolve(), Path(sysconfig.get_path('stdlib')).resolve()]
DENIED = []
COUNTS = {'network_attempts': 0, 'process_attempts': 0, 'outside_writes': 0, 'outside_reads': 0}
FD_PATHS = {}
REAL_OPEN, REAL_CLOSE = os.open, os.close
LEGACY_PATH_DIAGNOSIS = {}


def inside(path, root):
    return path == root or path.is_relative_to(root)


def deny(event, reason):
    DENIED.append({'event': event, 'reason': reason})
    raise PermissionError('ISOLATION_DENIED_' + reason)


def resolved_path(value, dir_fd=None):
    if isinstance(value, int):
        if value not in FD_PATHS:
            deny('filesystem', 'UNTRACKED_DESCRIPTOR')
        return FD_PATHS[value]
    path = Path(os.fsdecode(value))
    if not path.is_absolute() and dir_fd not in (None, -1):
        if dir_fd not in FD_PATHS:
            deny('filesystem', 'UNTRACKED_DIRECTORY_DESCRIPTOR')
        path = FD_PATHS[dir_fd] / path
    return path.resolve()


def diagnose_legacy_path(event, value, writing, dir_fd, actual):
    if isinstance(value, int) or Path(os.fsdecode(value)).is_absolute() or dir_fd in (None, -1):
        return
    old_path = Path(os.fsdecode(value)).resolve()
    old_allowed = inside(old_path, REPORTS) if writing else old_path in READ_FILES or any(inside(old_path, root) for root in READ_ROOTS)
    if old_allowed:
        return
    key = event + (':write' if writing else ':read')
    group = LEGACY_PATH_DIAGNOSIS.setdefault(key, {'count': 0, 'samples': []})
    group['count'] += 1
    if len(group['samples']) < 3:
        group['samples'].append({'argument': os.fsdecode(value), 'dir_fd': dir_fd,
                                 'directory_fd_path': str(FD_PATHS[dir_fd]),
                                 'old_cwd_resolution': str(old_path), 'actual_resolution': str(actual)})


def path_check(value, writing=False, dir_fd=None, *, event='filesystem'):
    path = resolved_path(value, dir_fd)
    diagnose_legacy_path(event, value, writing, dir_fd, path)
    allowed = inside(path, REPORTS) if writing else path in READ_FILES or any(inside(path, root) for root in READ_ROOTS)
    if not allowed:
        COUNTS['outside_writes' if writing else 'outside_reads'] += 1
        deny('filesystem', 'OUTSIDE_REPORTS_WRITE' if writing else 'OUTSIDE_READ_ALLOWLIST')


def tracked_open(path, flags, mode=0o777, *, dir_fd=None):
    # Audit 'open' omits dir_fd. Normalize it before the real call and track the FD.
    absolute = resolved_path(path, dir_fd)
    writing = bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
    diagnose_legacy_path('os.open', path, writing, dir_fd, absolute)
    fd = REAL_OPEN(absolute, flags, mode)
    FD_PATHS[fd] = absolute
    return fd


def tracked_close(fd):
    try:
        return REAL_CLOSE(fd)
    finally:
        FD_PATHS.pop(fd, None)


def audit(event, args):
    if event.startswith('socket.'):
        COUNTS['network_attempts'] += 1
        deny(event, 'NETWORK')
    if event.startswith(('subprocess.', 'os.exec', 'os.posix_spawn')) or event in ('os.system', 'os.fork', 'os.forkpty'):
        COUNTS['process_attempts'] += 1
        deny(event, 'PROCESS')
    if event == 'open':
        path, mode, flags = args
        writing = any(c in (mode or '') for c in 'wax+') or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        path_check(path, writing)
    elif event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.utime'):
        path_check(args[0], True, args[-1], event=event)
    elif event == 'os.truncate':
        path_check(args[0], True)
    elif event in ('os.rename', 'os.link'):
        path_check(args[0], True, args[2])
        path_check(args[1], True, args[3])
    elif event == 'os.symlink':
        path_check(args[1], True, args[2])
    elif event in ('os.listdir', 'os.scandir'):
        path_check(args[0])
    elif event == 'sqlite3.connect':
        target = args[0]
        if target != ':memory:':
            if not isinstance(target, str) or not target.startswith('file:') or 'mode=ro' not in target:
                deny(event, 'SQLITE_NOT_READ_ONLY')
            path_check(unquote(urlsplit(target).path))
    elif event == 'exec':
        name = args[0].co_filename
        if any(s in name for s in ('owner_attention_gate', 'evolution_sentinel', 'qq_gateway', 'native_qq')):
            deny(event, 'REAL_GATE_OR_QQ_EXECUTION')


class NoNativeImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(s in fullname.lower() for s in ('owner_attention_gate', 'evolution_sentinel', 'qq_gateway', 'hermes_cli')):
            deny('import', 'REAL_GATE_OR_QQ_IMPORT')
        return None


sys.addaudithook(audit)
os.open, os.close = tracked_open, tracked_close
sys.meta_path.insert(0, NoNativeImports())
sys.path[:0] = [str(REPORTS / 'candidate'), str(PROOF / '10_scripts'), str(FRESH / '10_scripts'), str(REPORTS / 'tests')]


def hashes(root):
    return {str(p.relative_to(BASE)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


before = {**hashes(FRESH), **hashes(PROOF)}
preserved_before = {str(path.relative_to(BASE)): hashlib.sha256(path.read_bytes()).hexdigest() for path in PRESERVED}
expected_preserved = {str(path.relative_to(BASE)): digest for path, digest in PRESERVED.items()}
if preserved_before != expected_preserved:
    raise ValueError('PREVIOUS_FROZEN_BYTES_CHANGED')
output = io.StringIO()
try:
    import support
    support.RUN_ROOT = RUN
    import reporting_snapshot
    import reporting_dimensions
    import operating_report
    suite = unittest.TestSuite()
    for name in ('test_context', 'test_integration', 'test_rpt1', 'test_rpt2'):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module(name)))
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    status = 'PASS' if result.wasSuccessful() else 'FAIL'
    summary = {'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
               'skipped': len(result.skipped)}
except Exception:
    import traceback
    traceback.print_exc(file=output)
    status = 'IMPORT_OR_HARNESS_ERROR'
    summary = {'tests_run': 0}
after = {**hashes(FRESH), **hashes(PROOF)}
unchanged = before == after
preserved_after = {str(path.relative_to(BASE)): hashlib.sha256(path.read_bytes()).hexdigest() for path in PRESERVED}
preserved_unchanged = preserved_before == preserved_after == expected_preserved
if not unchanged or not preserved_unchanged or DENIED:
    status = 'FAIL_ISOLATION_OR_INPUT_CHANGE'
summary.update(status=status, input_hashes_unchanged=unchanged, input_hashes=before,
               candidate_hashes=hashes(REPORTS / 'candidate'), harness_hashes=hashes(REPORTS / 'tests'),
               runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               previous_freeze_sha256=PREVIOUS_FREEZE_SHA,
               previous_frozen_files_unchanged=preserved_unchanged, previous_frozen_hashes=preserved_after,
               rpt1_cases=getattr(sys.modules.get('test_rpt1'), 'EVIDENCE', {}),
               rpt2_cases=getattr(sys.modules.get('test_rpt2'), 'EVIDENCE', {}),
               isolation_counts=COUNTS, denied=DENIED, production_fixed=False, deployed=False,
               legacy_dir_fd_diagnosis=LEGACY_PATH_DIAGNOSIS,
               isolation_allowance='SUCCESSOR_01_ONLY_WRITES; PREVIOUS_FROZEN_FILES_READ_ONLY; FD_RELATIVE_PATHS_RESOLVED_TO_TRACKED_OPEN_DIRECTORY',
               dependency_imports={name: str(Path(sys.modules[name].__file__).resolve())
                                   for name in ('reporting_snapshot', 'reporting_dimensions') if name in sys.modules},
               scope='RPT1_UNREADY_POINTER_RPT2_LEGACY_JSON_CUSTODY_AND_PRIOR_49_REGRESSIONS',
               collector_end_to_end='NOT_RUN_MISSING_FRESH_MISSION_LIVE_FACTS_AND_AUTHORIZED_LEDGER_INPUTS',
               fixtures='SYNTHETIC_ANNOTATION_INPUTS_AND_STUB_SENDERS_NOT_HUB_RECEIPTS')
(RUN / 'test-output.txt').write_text(output.getvalue())
(RUN / 'test-report.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
original = (FRESH / '10_scripts/operating_report.py').read_text().splitlines(keepends=True)
candidate = (REPORTS / 'candidate/operating_report.py').read_text().splitlines(keepends=True)
diff = ''.join(difflib.unified_diff(original, candidate, fromfile='fresh-report/10_scripts/operating_report.py',
                                    tofile='reports/candidate/operating_report.py'))
(RUN / 'operating_report.diff').write_text(diff)
previous = (PREVIOUS / 'candidate/operating_report.py').read_text().splitlines(keepends=True)
(RUN / 'successor-vs-frozen.diff').write_text(''.join(difflib.unified_diff(
    previous, candidate, fromfile='reports/candidate/operating_report.py',
    tofile='reports/successor-01/candidate/operating_report.py')))
print(output.getvalue(), end='')
print(json.dumps({k: summary[k] for k in ('status', 'tests_run', 'input_hashes_unchanged', 'previous_frozen_files_unchanged', 'isolation_counts')}, sort_keys=True))
print('Evidence: ' + str(RUN))
sys.exit(0 if status == 'PASS' else 1)
