"""Disjoint offline R8 review; no production writes, network or subprocesses."""
import contextlib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
TARGET = BASE / 'future-inputs-r8'
R7 = BASE / 'future-receiver-r7'
SCRATCH = HERE / 'scratch'
SCRATCH.mkdir(exist_ok=True)
sys.dont_write_bytecode = True
sys.path.insert(0, str(TARGET))
REAL_TEMP = tempfile.TemporaryDirectory


def confined_temp(*args, **kwargs):
    kwargs['dir'] = SCRATCH
    return REAL_TEMP(*args, **kwargs)


def audit(event, args):
    if event in ('subprocess.Popen', 'os.system', 'os.posix_spawn', 'socket.connect',
                 'socket.bind', 'socket.getaddrinfo'):
        raise RuntimeError('REVIEW_DENIED_EXTERNAL_OPERATION:' + event)
    if event == 'open':
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and isinstance(path, (str, bytes, os.PathLike)) and not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
            raise RuntimeError('REVIEW_DENIED_WRITE:' + str(path))
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.rename', 'os.link', 'os.symlink'):
        paths = args[:2] if event in ('os.rename', 'os.link') else args[:1]
        if event == 'os.symlink':
            paths = args[1:2]
        for path in paths:
            if isinstance(path, (str, bytes, os.PathLike)) and not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                raise RuntimeError('REVIEW_DENIED_MUTATION:' + str(path))


sys.addaudithook(audit)


def inventory(path, relative_to):
    rows = []
    for line in path.read_text().splitlines():
        expected, name = line.split('  ', 1)
        p = Path(name) if Path(name).is_absolute() else relative_to / name
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        rows.append(dict(path=str(p), expected=expected, actual=actual, match=expected == actual))
    assert all(r['match'] for r in rows), rows
    return dict(inventory=str(path), inventory_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), files=rows)


def hashes():
    return dict(r8=inventory(TARGET / 'SHA256SUMS', TARGET),
                r8_inputs=inventory(TARGET / 'SOURCE_INPUT_SHA256SUMS', TARGET),
                r7=inventory(R7 / 'IMPLEMENTATION_SHA256SUMS', R7))


def main():
    before = hashes()
    T = importlib.import_module('test_main_inputs_r8')
    output = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(T.AssemblyTests)
    with patch.object(tempfile, 'TemporaryDirectory', side_effect=confined_temp), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    (HERE / 'tests.raw.txt').write_text(output.getvalue())
    after = hashes()
    assert before == after, 'FROZEN_INPUT_DRIFT'
    report = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                  success=result.wasSuccessful(), python=sys.version, sqlite=sqlite3.sqlite_version,
                  before=before, after=after, authority='MOCK_ROOT_API_SIGNATURE_REGISTRY_DOMAIN_DATA',
                  actual_main_refs_collected=False, hub_model_signature_deploy_payments=0,
                  writes_confined_to=str(HERE))
    (HERE / 'rerun.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ('before', 'after')}, indent=2))
    return int(not result.wasSuccessful())


if __name__ == '__main__':
    raise SystemExit(main())
