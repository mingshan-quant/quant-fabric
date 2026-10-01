"""Offline independent rerun. No production authority or native dispatch."""
import contextlib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TARGET = HERE.parent.parent / 'future-receiver-r7'
sys.dont_write_bytecode = True
sys.path.insert(0, str(TARGET))
SCRATCH = HERE / 'scratch'
SCRATCH.mkdir(exist_ok=True)
REAL_TEMP = tempfile.TemporaryDirectory


def confined_temp(*args, **kwargs):
    kwargs['dir'] = SCRATCH
    return REAL_TEMP(*args, **kwargs)


def audit(event, args):
    if event in ('subprocess.Popen', 'os.system', 'os.posix_spawn', 'socket.connect',
                 'socket.getaddrinfo', 'socket.bind'):
        raise RuntimeError('REVIEW_DENIED_EXTERNAL_OPERATION:' + event)
    if event == 'open':
        path, mode, flags = args
        if isinstance(path, (str, bytes, os.PathLike)):
            writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                raise RuntimeError('REVIEW_DENIED_WRITE:' + str(path))
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.rename', 'os.symlink', 'os.link'):
        paths = args[:2] if event in ('os.rename', 'os.link') else args[:1]
        if event == 'os.symlink':
            paths = args[1:2]
        for path in paths:
            if isinstance(path, (str, bytes, os.PathLike)) and not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                raise RuntimeError('REVIEW_DENIED_MUTATION:' + str(path))


def hashes():
    inventory = TARGET / 'IMPLEMENTATION_SHA256SUMS'
    result = {'inventory_sha256': hashlib.sha256(inventory.read_bytes()).hexdigest(), 'files': {}}
    for line in inventory.read_text().splitlines():
        expected, relative = line.split('  ', 1)
        actual = hashlib.sha256((TARGET / relative).read_bytes()).hexdigest()
        result['files'][relative] = {'expected': expected, 'actual': actual, 'match': actual == expected}
    assert all(row['match'] for row in result['files'].values()), result
    return result


sys.addaudithook(audit)


def main():
    before = hashes()
    T = importlib.import_module('test_epoch_r7')
    L = importlib.import_module('test_loader_paths_r7')
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(T.EpochTests),
                              unittest.defaultTestLoader.loadTestsFromTestCase(L.LoaderPathTests)])
    output = io.StringIO()
    with patch.object(tempfile, 'TemporaryDirectory', side_effect=confined_temp), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    (HERE / 'tests.raw.txt').write_text(output.getvalue())
    after = hashes()
    assert before == after, 'CANDIDATE_DRIFT'
    report = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                  success=result.wasSuccessful(), python=sys.version, sqlite=sqlite3.sqlite_version,
                  platform=list(os.uname()), scratch=str(SCRATCH), before=before, after=after,
                  external_authority='MOCK_NOT_REAL_ROOT_API_SIGNATURE_OR_REGISTRY_ACCEPTANCE',
                  actual_main_integration=False, real_network_model_signature_dispatch=0)
    (HERE / 'rerun.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ('before', 'after')}, indent=2))
    return int(not result.wasSuccessful())


if __name__ == '__main__':
    raise SystemExit(main())
