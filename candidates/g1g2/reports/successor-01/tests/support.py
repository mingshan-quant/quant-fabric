"""Local test fixtures only. No fixture is a report or a channel receipt for deployment."""
import contextlib
import copy
import hashlib
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import report_render_context as context

REPORTS = Path(__file__).resolve().parents[1]
BASE = REPORTS.parent.parent
FRESH = BASE / 'fresh-report'
PROOF = BASE / 'fresh-report-proof'
HISTORY = FRESH / '04_reports/operating_daily/qf-daily-20260926-bj0600'
RUN_ROOT = None


def raw_json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else raw_json(value))


def real_report(revision=2):
    return load(HISTORY / f'revisions/{revision:04d}.json')


def source_path(root, key):
    return root / context.SOURCE_PATHS[key]


def annotation_sources(root, report):
    """Narrow synthetic annotation inputs, not a reconstruction of Hub source bytes."""
    observed = datetime.fromisoformat(report['generated_at'])
    data = {
        'consumer': {'status': 'VERIFIED', 'readback_verified': True},
        'lifecycle': {'token_lifecycle': {'issued_at': (observed - timedelta(days=1.4)).isoformat()}},
        'pending': {'count': 0, 'bytes': 0},
        'dispositions': {'schema': 'development_result_dispositions_v1', 'entries': {}},
    }
    for key, value in data.items():
        write(source_path(root, key), value)
    write(source_path(root, 'token_metadata'), b'SYNTHETIC_TOKEN_MUST_NEVER_BE_READ')
    return data


def freeze(root, report=None):
    report = copy.deepcopy(report or real_report())
    report['render_context'] = context.capture_render_context(root, report)
    return report


def rehash(report):
    value = report['render_context']
    value['sha256'] = context._sha(context._bytes({k: v for k, v in value.items() if k != 'sha256'}))


def history_copy(root):
    folder = root / HISTORY.relative_to(FRESH)
    for path in HISTORY.rglob('*'):
        if path.is_file():
            write(folder / path.relative_to(HISTORY), path.read_bytes())
    return folder


def point_to(folder, revision):
    report = load(folder / f'revisions/{revision:04d}.json')
    pointer = {'report_id': report['report_id'], 'source_identity': report['source_identity']}
    for kind in ('json', 'md'):
        relative = f'revisions/{revision:04d}.{kind}'
        pointer[kind] = {'path': relative, 'sha256': sha((folder / relative).read_bytes())}
    write(folder / 'current.json', pointer)
    return pointer


def publish_fixture(root, report, operating):
    """Synthetic new-format fixture in the test tree; no historical input is modified."""
    folder = operating.directory(root, report['window']['end'])
    write(folder / 'seal.json', report['seal'])
    write(folder / f"revisions/{report['revision']:04d}.json", report)
    write(folder / f"revisions/{report['revision']:04d}.md", operating.render_markdown(report).encode())
    point_to(folder, report['revision'])
    return folder


class LocalCase(unittest.TestCase):
    def setUp(self):
        if RUN_ROOT is None:
            raise RuntimeError('USE_RUN_ISOLATED_TESTS_NOT_DISCOVERY')
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-', dir=RUN_ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.report = real_report()
        annotation_sources(self.root, self.report)


@contextlib.contextmanager
def forbid_render_io(operating, snapshot):
    class NoClock(datetime):
        @classmethod
        def now(cls, *args, **kwargs):
            raise AssertionError('RENDER_CLOCK_FORBIDDEN')

        utcnow = today = now

    with contextlib.ExitStack() as stack:
        for name in ('open', 'stat', 'lstat', 'exists', 'resolve', 'read_bytes', 'read_text', 'iterdir', 'glob'):
            stack.enter_context(patch.object(Path, name, side_effect=AssertionError('RENDER_FILESYSTEM_FORBIDDEN')))
        for name in ('time', 'monotonic', 'perf_counter', 'sleep', 'time_ns'):
            stack.enter_context(patch.object(time, name, side_effect=AssertionError('RENDER_CLOCK_FORBIDDEN')))
        stack.enter_context(patch('builtins.open', side_effect=AssertionError('RENDER_OPEN_FORBIDDEN')))
        stack.enter_context(patch.object(os, 'open', side_effect=AssertionError('RENDER_OPEN_FORBIDDEN')))
        for module in (operating, snapshot, context):
            stack.enter_context(patch.object(module, 'datetime', NoClock))
        yield
