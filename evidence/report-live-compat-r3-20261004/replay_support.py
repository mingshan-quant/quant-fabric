"""Pinned offline modules; no collector, sender or external child is permitted."""
import contextlib
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
INPUTS = Path(os.environ.get('QF_LIVE_INPUTS', '/workspace/live-review-report-r1/inputs'))
LIVE = Path(os.environ.get('QF_LIVE_REPORT_CODE', '/workspace/quant-fabric/runtime/hub'))
PR8 = Path(os.environ.get('QF_PR8_REPORT_CODE', str(HERE / 'pr8-source')))
R2 = Path(os.environ.get('QF_R2_REPORT_CODE', '/workspace/daily-report-evidence-r2/candidate'))
SOURCE_ID = '9458981cdac42b987522acd84cf1a0095aa451e18f77df8c448cf7ddafbc6ed6'
LIVE_PINS = {
    'operating_report': '026cc17ec05172422f70a6fd18539a5ac448eb34c873a6a3cd1c30a73d795f69',
    'reporting_snapshot': '3d00c6f7005eb71ef6a0516eee8424f06a5ffd6534c782e3c5eac6bd57e3b850',
    'reporting_dimensions': '27d3601f37d0d71585684787ccff5f5015286f99489bd135b056c4bbfc9ab841',
}
R2_PINS = {
    'operating_report': 'd024237dafe4b74444a4a70597b7138b027103214b612e687bc523c0138a523c',
    'reporting_snapshot': 'e327ddf7393f6fa33c2d1562aa5acc9b999567be961f822c578c1c60ffba2c24',
    'reporting_dimensions': 'c34ba68901ba097ca1dcc0226fab2bb37677d458521ef9d7c02aff7f1e2c79c1',
    'reporting_evidence': '3ba5d041d40b392892072dde75dec1cc71028bd89a767e0465f720c69d853fa6',
}


def forbidden(*args, **kwargs):
    raise AssertionError('OFFLINE_REPLAY_EXTERNAL_OR_COLLECTOR_CALL_FORBIDDEN')


def verify_originals():
    raw = (INPUTS / 'source-manifest.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == '5ecf68199d16d4f50ef0c9e16a62ef9f1e0032ea3cbc590abb4f3eeba49791a0'
    manifest = json.loads(raw)
    for f in manifest['files']:
        p = Path(f['path'])
        assert not p.is_absolute() and '..' not in p.parts
        data = (INPUTS / p).read_bytes()
        assert len(data) == f['bytes'] and hashlib.sha256(data).hexdigest() == f['sha256']
    return manifest


def original_report():
    verify_originals()
    return json.loads((INPUTS / 'report-originals/revisions/0001.json').read_bytes())


@contextlib.contextmanager
def code(version):
    """Load exact original definitions, blocking all child/sender/collector calls."""
    if version == 'live':
        paths = {n: LIVE / (n + '.py') for n in LIVE_PINS}
        pins = LIVE_PINS
    elif version == 'pr8':
        paths = {n: PR8 / (n + '.py') for n in LIVE_PINS}
        pins = dict(LIVE_PINS, reporting_snapshot='f6dc69c95264076a0bff58031db74f3c37b6199befd891a9f9a4648e6e2bcfde')
    elif version in ('r2', 'r3'):
        paths = {n: R2 / (n + '.py') for n in R2_PINS}
        pins = dict(R2_PINS)
        if version == 'r3':
            paths['operating_report'] = HERE / 'candidate/operating_report.py'
            pins['operating_report'] = '18f39b7092b9b6ca4fce0cede1b3c3a476b15720d447c3a36702c4ef970e43f7'
    else:
        raise ValueError('UNKNOWN_CODE_VERSION')
    for n, p in paths.items():
        assert hashlib.sha256(p.read_bytes()).hexdigest() == pins[n], (version, n)
    saved = {n: sys.modules.get(n) for n in R2_PINS}
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch('subprocess.run', forbidden))
        stack.enter_context(patch('subprocess.Popen', forbidden))
        try:
            for n in ('reporting_snapshot', 'reporting_evidence', 'reporting_dimensions', 'operating_report'):
                if n not in paths:
                    sys.modules.pop(n, None)
                    continue
                spec = importlib.util.spec_from_file_location(n, paths[n])
                module = importlib.util.module_from_spec(spec)
                sys.modules[n] = module
                spec.loader.exec_module(module)
                if n == 'reporting_snapshot':
                    module.collect_snapshot = forbidden
            module = sys.modules['operating_report']
            module.collect_snapshot = forbidden
            module.native_sender = forbidden
            yield module
        finally:
            for n, old in saved.items():
                if old is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = old
