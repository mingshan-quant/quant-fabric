"""Synthetic codec/CLI contracts; no SDK, market data or engine execution."""
from copy import deepcopy
from datetime import timedelta
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import backtest_observation as O
from tests.test_backtest_observation import BINDING, START, records, write_stream
from tests import test_research_pbo as pbo_fixtures


class ObservationCodec(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.binding = dict(deepcopy(BINDING), backtest_observation=dict(codec='gzip'))
        self.path = self.folder / O.observation_name(self.binding)

    def store(self, rows=None, *, complete=True):
        rows = records() if rows is None else deepcopy(rows)
        rows[0]['binding'] = deepcopy(self.binding)
        plain = self.folder / 'source.jsonl'
        write_stream(plain, rows, complete=complete)
        raw = plain.read_bytes()
        self.path.write_bytes(gzip.compress(raw, mtime=0))
        return raw

    def read(self, **kwargs):
        return O.read_observation(self.path, binding=self.binding,
            initial_capital='1000', final_balance='1009', **kwargs)

    def test_gzip_snapshot_retains_bytes_when_original_is_replaced(self):
        self.store()
        with BytesIO(self.path.read_bytes()) as snapshot:
            changed = records()
            changed[1]['gaps'] = ['fixture_gap']
            self.store(changed)
            self.assertEqual(self.read()['unknown_points'], 1)
            self.assertEqual(self.read(source=snapshot)['unknown_points'], 0)

    def test_opt_in_name_and_compressed_plain_views_are_equal(self):
        self.assertEqual(O.observation_name(BINDING), 'observations.jsonl')
        self.assertEqual(self.path.name, 'observations.jsonl.gz')
        for setting in (None, 'gzip', dict(codec='zip'), dict(codec=None)):
            with self.subTest(setting=setting), self.assertRaisesRegex(ValueError, 'observation_codec'):
                O.observation_name(dict(BINDING, backtest_observation=setting))
        plain = self.folder / 'legacy.jsonl'
        write_stream(plain, records())
        expected = O.read_observation(plain, binding=BINDING,
            initial_capital='1000', final_balance='1009')
        raw = self.store(); before = self.path.read_bytes()
        self.assertEqual(gzip.decompress(before), raw)
        self.assertEqual(self.read(), expected)
        self.assertEqual(self.path.read_bytes(), before)

    def test_writer_is_deterministic_and_uses_original_uncompressed_bytes(self):
        raw = self.store()
        outputs = []
        for name in ('one.gz', 'two.gz'):
            path = self.folder / name
            with O._observation_writer(path, self.binding) as stream:
                stream.write(raw[:101]); stream.write(raw[101:])
            outputs.append(path.read_bytes())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(gzip.decompress(outputs[0]), raw)
        with self.assertRaises(FileExistsError):
            with O._observation_writer(self.folder / 'one.gz', self.binding):
                pass

    def test_corrupt_crc_truncation_trailing_bytes_and_second_member_are_rejected(self):
        self.store(); original = self.path.read_bytes()
        corrupt = bytearray(original); corrupt[-8] ^= 1
        cases = dict(crc=bytes(corrupt), truncated=original[:-1],
            tail=original+b'x', member=original+gzip.compress(b'\n', mtime=0))
        for kind, raw in cases.items():
            with self.subTest(kind=kind):
                self.path.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, 'observation_gzip_'):
                    self.read()

    def test_end_hash_incomplete_and_duplicate_json_checks_survive_compression(self):
        self.store(complete=False)
        with self.assertRaisesRegex(ValueError, 'observation_incomplete'):
            self.read()
        raw = self.store()
        changed = raw.replace(b'"1009"', b'"9009"', 1)
        self.path.write_bytes(gzip.compress(changed, mtime=0))
        with self.assertRaisesRegex(ValueError, 'observation_end_binding'):
            self.read()
        duplicate = raw.replace(b'"equity_usdt":"1000"',
            b'"equity_usdt":"1000","equity_usdt":"0"', 1)
        self.path.write_bytes(gzip.compress(duplicate, mtime=0))
        with self.assertRaisesRegex(ValueError, 'observation_duplicate_json_key'):
            self.read()

    def test_unknown_record_kinds_cannot_grow_unbounded_counters(self):
        rows = records()
        rows.insert(1, dict(kind='ARBITRARY_NEW_COUNTER'))
        self.store(rows)
        with self.assertRaisesRegex(ValueError, 'observation_record_kind'):
            self.read()

    def test_existing_native_coverage_record_remains_readable(self):
        rows = records()
        rows.insert(1, dict(kind='COVERAGE', pair='BTC/USDT:USDT', rows=4))
        self.store(rows)
        self.assertEqual(self.read()['counts']['COVERAGE'], 1)

    def test_physical_logical_and_line_bounds_are_independent(self):
        raw = self.store()
        # Same storage-bound separation without allocating a 256 MiB fixture:
        # stored bytes fit, logical bytes exceed that physical cap but remain
        # below the independent inflation bound.
        self.assertGreater(len(raw), self.path.stat().st_size)
        with patch.object(O, 'MAX_BYTES', self.path.stat().st_size):
            self.assertEqual(self.read()['unknown_points'], 0)
        with patch.object(O, 'MAX_BYTES', self.path.stat().st_size-1):
            with self.assertRaisesRegex(ValueError, 'observation_artifact_bound'):
                self.read()
        with patch.object(O, 'MAX_LOGICAL_BYTES', len(raw)-1):
            with self.assertRaisesRegex(ValueError, 'observation_logical_bound'):
                self.read()
        oversized = b' '*(1024*1024+1)+b'\n'
        self.path.write_bytes(gzip.compress(oversized, mtime=0))
        self.assertLess(self.path.stat().st_size, 2048)
        with self.assertRaisesRegex(ValueError, 'observation_line_or_tail'):
            self.read()
        with patch.object(O, 'MAX_BYTES', 1):
            with self.assertRaisesRegex(ValueError, 'observation_artifact_bound'):
                with O._observation_writer(self.folder / 'bounded.gz', self.binding) as stream:
                    stream.write(raw)

    def test_unknown_unselected_native_minute_is_not_hidden_by_gzip_or_projection(self):
        rows = records(); rows[0].update(step_seconds=60)
        rows = [rows[0]] + [dict(kind='POINT',
            at=(START+timedelta(minutes=i)).isoformat(),
            phase='INITIAL' if i==0 else 'FINAL' if i==180 else 'BEFORE_BAR',
            equity_usdt='1000' if i<180 else '1009', gaps=[]) for i in range(181)]
        for fault in ('missing', 'unknown'):
            with self.subTest(fault=fault):
                case = deepcopy(rows)
                if fault=='missing': del case[32]
                else: case[32].update(equity_usdt='UNKNOWN', gaps=['NATIVE_MARK_UNKNOWN'])
                self.store(case)
                result = self.read(grid_step_seconds=3600)
                self.assertEqual(result['unknown_points'], 4)
                self.assertEqual(result['projection']['native_'+fault+'_points'], 1)
                self.assertFalse(result['ranking_allowed'])

    def cli_case(self):
        trace, spec, run = pbo_fixtures.CSCVTests().native_case(self.folder)
        rows = records(); spec['binding'] = deepcopy(self.binding)
        raw = self.store(rows)
        spec['observation'].update(path=str(self.path), bytes=self.path.stat().st_size,
            sha256=hashlib.sha256(self.path.read_bytes()).hexdigest())
        return spec, run, raw

    def test_real_cli_reads_bound_gzip_and_checks_the_physical_pin(self):
        spec, run, raw = self.cli_case()
        process, result = run()
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(result['risk_scale']['status'], 'IS_SCALE_PLAN_ONLY')
        self.assertEqual(result['unknown_points'], 0)
        self.assertFalse(result['ranking_allowed'])
        self.assertFalse(result['risk_scale']['applied'])
        self.path.write_bytes(gzip.compress(raw, mtime=1))
        process, result = run()
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertEqual(result['error'], 'native_observation_changed')

    def test_real_cli_rejects_sealed_header_before_invalid_compressed_financial_body(self):
        spec, run, _ = self.cli_case()
        row = records()[0]; row['binding'] = deepcopy(self.binding)
        row.update(start='2026-10-01T00:00:00Z', end='2026-10-02T00:00:00Z')
        raw = (json.dumps(row)+'\nNOT_DECODEABLE_FINANCIAL_BODY\n').encode()
        self.path.write_bytes(gzip.compress(raw, mtime=0))
        spec['observation'].update(bytes=self.path.stat().st_size,
            sha256=hashlib.sha256(self.path.read_bytes()).hexdigest())
        process, result = run()
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertEqual(result['error'], 'native_is_window_sealed_or_unbound')
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertFalse(result['ranking_allowed'])


if __name__ == '__main__':
    unittest.main()
