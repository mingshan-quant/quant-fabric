import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from tools import export_fine_analysis as e
from producer import fine_analysis_bridge as bridge, freqai_research as research


def encode(body):
    return json.dumps(body, sort_keys=True).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class FineExportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.state = self.root / 'state/continuation.json'
        self.state.parent.mkdir()
        self.state.write_bytes(encode({'supply': {'jobs': []}}))
        self.journal = self.root / 'records/qfthin_research.jsonl'
        self.journal.parent.mkdir()
        self.journal.write_bytes(b'{"experiment_id":"different-owner"}\n{"experiment_id":"this"}\n')
        self.experiment = 'coarse-panel-' + 'a' * 64
        self.terminal = 'b' * 64
        self.run = self.journal.parent / self.experiment / 'native_history'
        results = self.run / 'user_data/backtest_results'
        results.mkdir(parents=True)
        (results / 'backtest-result-2026-11-12_11-22-33.zip').write_bytes(b'zip')
        (self.run / 'config.json').write_bytes(b'{}')
        (self.run / 'main.execution.json').write_bytes(b'{}')
        for stream in ('stdout', 'stderr'):
            (self.run / f'main.{stream}.txt').write_bytes(b'')
        self.normal = 'BTC-1h-futures.json'
        self.funding = 'BTC-8h-funding_rate.json'
        packet = encode(dict(coarse_original_block='d' * 64, coarse_original_receipt=sha(b'receipt'),
                             path_members={self.normal: dict(bytes=3, sha256=sha(b'bar'))}))
        pid = sha(packet)
        self.book = self.root / 'freeze/coarse-books' / pid
        self.futures = self.book / 'futures'
        self.futures.mkdir(parents=True)
        (self.futures / self.normal).write_bytes(b'bar')
        (self.futures / self.funding).write_bytes(b'fee')
        (self.futures / 'extra.json').write_bytes(b'not pinned')
        (self.book / 'PACKET.json').write_bytes(packet)
        (self.book / 'RECEIPT.json').write_bytes(b'receipt')
        plan = self.book / ('plan-' + 'e' * 64 + '.json')
        plan.write_bytes(b'plan')
        binding = dict(experiment_id=self.experiment, coarse_replay=dict(packet_sha256=pid),
                       execution_config_sha256=sha(b'{}'), data_sha256={self.funding: sha(b'fee')})
        execution = dict(argv=['backtesting'], binding=binding, plan=dict(path=str(plan), sha256=sha(b'plan')))
        (self.run / 'REQUEST.json').write_bytes(encode(execution))
        invocation = dict(argv=execution['argv'], input_binding=binding, execution_config_sha256=sha(b'{}'))
        self.request = dict(schema='qf.fine-analysis-request.v1', terminal_record_id=self.terminal,
                            experiment_id=self.experiment, packet_sha256=pid, fee_multiplier=2,
                            selection_scope='DEVELOPMENT_FINE_ONLY', economic_qualification='NOT_GRANTED',
                            execution_config_sha256=sha(b'{}'), archive_sha256=sha(b'zip'), trades=30,
                            invocation_binding=research._core_supply(self.root).digest(invocation))
        self.request['request_id'] = research.digest(self.request)
        self.policy, value = bridge._request_selection(self.root, self.request, bridge.RESIDENT_MINIMUM_TRADES)
        self.policy.parent.mkdir()
        self.policy.write_bytes(research._core_supply(self.root).canonical(value) + b'\n')
        (self.policy.parent / (self.terminal + '.json')).write_bytes(encode(self.request))

    def test_full_journal_and_both_data_sets_no_unrelated_files(self):
        dst = io.BytesIO()
        manifest = e.export(self.root, dst)
        with tarfile.open(fileobj=io.BytesIO(dst.getvalue())) as f:
            self.assertEqual(f.getnames()[-1], 'source-evidence.json')
            self.assertEqual(json.load(f.extractfile('source-evidence.json')), manifest)
            for path, (size, digest) in manifest['pins'].items():
                data = f.extractfile('runtime/' + path).read()
                self.assertEqual((len(data), sha(data)), (size, digest))
            self.assertEqual(f.extractfile('runtime/records/qfthin_research.jsonl').read(), self.journal.read_bytes())
            self.assertEqual({Path(k).name for k in f.getnames() if '/futures/' in k}, {self.normal, self.funding})
        self.assertEqual(json.loads(self.state.read_bytes())['supply']['jobs'], [])

    def test_unresolved_and_terminal_requests_are_skipped(self):
        for status in ('RECONCILE_REQUIRED', 'FINE_ANALYSIS_FAILED', 'FINE_ANALYSIS_RESULT_READY'):
            job = dict(stage='FINE_ANALYSIS', status=status, analysis_request_id=self.request['request_id'],
                       candidate_hash='f' * 64, param_id='fixture', item='1')
            self.state.write_bytes(encode({'supply': {'jobs': [job]}}))
            target = io.BytesIO()
            self.assertIsNone(e.export(self.root, target))
            self.assertEqual(target.getvalue(), b'')

    def test_other_request_in_flight_or_reserving_blocks_all_output(self):
        other = dict(stage='FINE_ANALYSIS', analysis_request_id='c' * 64,
                     candidate_hash='f' * 64, param_id='other', item='2')
        for status in (None, 'FINE_ANALYSIS_RESERVED', 'RESEARCHING', 'RECONCILE_REQUIRED', 'UNKNOWN'):
            with self.subTest(status=status):
                if status is None:
                    intent = dict(job=dict(other, status='FINE_ANALYSIS_RESERVED'))
                    state = dict(supply=dict(jobs=[]), native_test=dict(fine_analysis=dict(reservation_intent=intent)))
                else:
                    state = dict(supply=dict(jobs=[dict(other, status=status)]))
                before = encode(state)
                self.state.write_bytes(before)
                stream = io.BytesIO()
                self.assertIsNone(e.export(self.root, stream))
                self.assertEqual(stream.getvalue(), b'')
                self.assertEqual(self.state.read_bytes(), before)

    def test_other_terminal_or_non_analysis_job_does_not_block(self):
        for stage, status in (('FINE_ANALYSIS', 'FINE_ANALYSIS_FAILED'),
                              ('FINE_ANALYSIS', 'FINE_ANALYSIS_RESULT_READY'),
                              ('FINE_ANALYSIS', 'FINE_ANALYSIS_CANCELLED'),
                              ('RESEARCH', 'RESEARCHING')):
            with self.subTest(status=status):
                job = dict(stage=stage, status=status, analysis_request_id='c' * 64,
                           candidate_hash='f' * 64, param_id='other', item='2')
                self.state.write_bytes(encode(dict(supply=dict(jobs=[job]))))
                self.assertEqual(e.export(self.root, io.BytesIO())['request'], self.request['request_id'])

    def test_changed_execution_funding_packet_config_and_selection(self):
        for path, error in [(self.futures / self.funding, 'execution_data'), (self.futures / self.normal, 'packet_data'),
                            (self.run / 'config.json', 'execution'), (self.policy, 'selection_changed')]:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                path.write_bytes(raw + b' ')
                with self.assertRaisesRegex(ValueError, error):
                    e.export(self.root, io.BytesIO())
                path.write_bytes(raw)

    def test_missing_or_redirected_funding_is_not_ignored(self):
        path = self.futures / self.funding
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            e.export(self.root, io.BytesIO())
        path.symlink_to(self.futures / self.normal)
        with self.assertRaisesRegex(ValueError, 'path'):
            e.export(self.root, io.BytesIO())

    def test_change_during_export_leaves_no_commit_record(self):
        original = e.add
        def raced(out, name, raw):
            original(out, name, raw)
            if name.endswith('PACKET.json'):
                with self.journal.open('ab') as f:
                    f.write(b'{}\n')
        target = io.BytesIO()
        with patch.object(e, 'add', raced), self.assertRaisesRegex(ValueError, 'changed'):
            e.export(self.root, target)
        self.assertNotIn(b'source-evidence.json', target.getvalue())
