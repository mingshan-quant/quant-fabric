"""Only temporary local caches/journals; no real source or adoption claims."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'))
import consume_cost_observation as R
import cost_feedback_v1 as F
import supply_core as S


class CostReception(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'state').mkdir(); (self.root / 'inbox').mkdir()
        self.old = self.root / 'state/feedback_consumed.json'
        self.old.write_bytes(b'{"pending_result":{"original":true},"result_events":{"old":"NO_ACTION"}}\n')
        self.old_raw = self.old.read_bytes()

    def event(self, number=7, scope=False):
        core = {'schema_version': 1, 'kind': 'NATIVE_COST_OBSERVATION', 'producer_id': 'local-01-qfthin',
            'run_id': 'synthetic-cost-run', 'package_sha256': 'a' * 64, 'strategy_class': 'QFDiagPulse',
            'trade_id': number, 'pair': 'ETH/USDT:USDT', 'mode': 'DRYRUN', 'order_ids_sha256': 'b' * 64,
            'round_event_id': 'round-' + F.digest({'run_id': 'synthetic-cost-run', 'event_type': 'ROUND_CLOSED', 'sequence': number}),
            'costs': {'direction': 'LONG', 'units': {'amount_unit': 'UNKNOWN', 'price_unit': 'UNKNOWN', 'quote_currency': 'UNKNOWN'},
                'fee_configuration': {'source': 'NATIVE_TRADE_CONFIG_RATE', 'open_rate': '0.0002', 'close_rate': '0.0002'},
                'funding': {'amount': '0', 'currency': 'UNKNOWN'}, 'entry': {'price_notional_quote': 'UNKNOWN'},
                'exit': {'price_notional_quote': 'UNKNOWN'}, 'market_reference': {'state': 'UNKNOWN'},
                'fill_time_range': {'state': 'UNKNOWN'}}}
        if scope:
            core['source_scope'] = {'schema_version': 1, 'exchange': 'binance', 'market': 'futures', 'engine': '2026.9',
                'order_types': ['limit'], 'fee_source': 'NATIVE_TRADE_CONFIG_RATE', 'evidence_sha256': 'c' * 64,
                'verification': 'CALLER_VERIFIED_SOURCE_CONFIGURATION'}
        key = F.digest(core)
        return {**core, 'event_id': 'cost-' + key, 'semantic_sha256': key,
            'evidence': {'native_snapshot_sha256': 'd' * 64, 'observer_body_sha256': 'e' * 64,
                'source_at': '2026-10-25T08:00:00Z', 'collected_at': '2026-10-25T08:01:00Z',
                'source': 'CALLER_VERIFIED_NATIVE_SNAPSHOT', 'original_round_unchanged': True}}

    def status(self, events=None, *, as_of='2026-10-25T08:02:00Z', compressed=False):
        doc = {'generated_at': as_of, 'simulation': {'result_events': [{'original_round': True}]}}
        if events is not None:
            doc['cost_observations'] = events
        raw = S.canonical(doc) + b'\n'
        (self.root / 'inbox/hub_status.json').write_bytes(raw)
        meta = self.root / 'state/hub_feedback.json'
        if compressed:
            wire = gzip.compress(raw, mtime=0)
            (self.root / 'inbox/hub_status.http_body.gz').write_bytes(wire)
            meta.write_bytes(S.canonical({'state': 'RECEIVED', 'source_sha256': S.digest(raw), 'source_generated_at': as_of,
                'source_representation': 'HTTP_CONTENT_DECODED_JSON', 'http_content_encoding': 'gzip',
                'http_wire_bytes': len(wire), 'http_wire_sha256': S.digest(wire), 'logical_bytes': len(raw),
                'logical_sha256': S.digest(raw), 'http_wire_ref': 'inbox/hub_status.http_body.gz'}) + b'\n')
        elif meta.exists():
            meta.unlink()
        return doc

    def files(self, partition):
        return sorted((self.root / partition).glob('*.json'))

    def record(self, event):
        return json.loads((self.root / R.RECORDS / (event['semantic_sha256'] + '.json')).read_bytes())

    def assert_old_unchanged(self):
        self.assertEqual(self.old.read_bytes(), self.old_raw)

    def test_old_status_without_optional_field_is_compatible_and_does_not_create_partition(self):
        self.status()
        report = R.consume(self.root)
        self.assertEqual(report['state'], 'OPTIONAL_NOT_PRESENT')
        self.assertFalse((self.root / R.SOURCES).exists()); self.assertFalse((self.root / R.RECORDS).exists())
        self.assert_old_unchanged()

    def test_first_typed_event_immutable_duplicate_only_replaces_latest_witness(self):
        event = self.event(); self.status([event])
        first = R.consume(self.root); self.assertEqual(first['received'], 1)
        path = self.files(R.SOURCES)[0]; raw = path.read_bytes()
        updated = deepcopy(event)
        updated['evidence'].update(native_snapshot_sha256='f' * 64, source_at='2026-10-25T08:03:00Z', collected_at='2026-10-25T08:04:00Z')
        self.status([updated], as_of='2026-10-25T08:05:00Z')
        second = R.consume(self.root)
        self.assertEqual((second['received'], second['duplicates'], second['applied']), (0, 1, 0))
        self.assertEqual(path.read_bytes(), raw); self.assertEqual(len(self.files(R.SOURCES)), 1)
        record = self.record(event)
        self.assertEqual(record['reception']['first_event'], event)
        self.assertEqual(record['reception']['first_source_ref']['sha256'], S.digest(raw))
        self.assertEqual(path.stem, event['semantic_sha256'])
        self.assertEqual(record['reception']['latest_witness']['evidence'], updated['evidence'])
        self.assertIsNone(record['reception']['latest_witness']['source_ref'])
        self.assertEqual(record['disposition']['state'], 'WAITING_VERIFIED_COST_APPLICABILITY_SCOPE')
        self.assertFalse(record['disposition']['applied']); self.assert_old_unchanged()

    def test_source_scope_does_not_authorize_application_or_create_successor(self):
        event = self.event(scope=True); self.status([event])
        report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_RECEIVED_WAITING')
        self.assertEqual(self.record(event)['disposition']['state'], 'WAITING_TARGET_POLICY_SCOPE')
        self.assertEqual(report['applied'], 0)
        self.assertEqual(set(p.name for p in (self.root / 'state').iterdir()),
            {'feedback_consumed.json', 'cost_feedback.lock', 'cost_feedback_sources', 'cost_feedback_records'})
        self.assert_old_unchanged()

    def test_complete_gzip_cache_binds_wire_and_logical_hashes_separately(self):
        event = self.event(); self.status([event], compressed=True)
        report = R.consume(self.root); self.assertEqual(report['received'], 1)
        source = json.loads(self.files(R.SOURCES)[0].read_bytes())
        self.assertEqual(source['source_get']['wire_representation'], R.FS.GZIP_REP)
        self.assertNotEqual(source['source_get']['wire_sha256'], source['source_get']['logical_sha256'])
        self.assertEqual(source['event'], event); self.assert_old_unchanged()

    def test_torn_source_cache_stops_only_cost_branch_without_journal_write(self):
        self.status([self.event()], compressed=True)
        (self.root / 'inbox/hub_status.http_body.gz').write_bytes(b'wrong')
        report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_BRANCH_WAIT'); self.assertFalse(report['blocks_original_research'])
        self.assertEqual(self.files(R.SOURCES), []); self.assert_old_unchanged()

    def test_over_32_visible_events_fails_without_partial_reception(self):
        self.status([self.event(i + 1) for i in range(33)], compressed=True)
        report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_BRANCH_WAIT'); self.assertEqual(report['received'], 0)
        self.assertEqual(self.files(R.SOURCES), []); self.assert_old_unchanged()

    def test_actual_256_identity_capacity_257_wait_and_duplicate_still_updates(self):
        for start in range(0, 256, 32):
            self.status([self.event(i + 1) for i in range(start, start + 32)], compressed=True)
            report = R.consume(self.root)
            self.assertEqual(report['received'], 32, report)
        self.assertEqual(report['records'], 256)
        self.assertEqual(report['reserved_bytes'], R.MAX_TOTAL)
        self.assertLess(report['actual_bytes'], R.MAX_TOTAL)
        self.status([self.event(257)])
        full = R.consume(self.root)
        self.assertEqual(full['state'], 'COST_BRANCH_WAIT'); self.assertEqual(full['received'], 0)
        self.assertEqual(len(self.files(R.SOURCES)), 256)
        self.status([self.event(1)], as_of='2026-10-25T08:06:00Z')
        self.assertEqual(R.consume(self.root)['duplicates'], 1)
        self.assertEqual(len(self.files(R.SOURCES)), 256); self.assert_old_unchanged()

    def test_source_first_record_crash_recovers_exact_event_without_current_row(self):
        event = self.event(); self.status([event])
        with patch.object(R.S, 'atomic_bytes', side_effect=OSError('SYNTHETIC_RECORD_CRASH')):
            report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_BRANCH_WAIT')
        self.assertEqual(len(self.files(R.SOURCES)), 1); self.assertEqual(self.files(R.RECORDS), [])
        raw = self.files(R.SOURCES)[0].read_bytes()
        self.status([])
        recovered = R.consume(self.root)
        self.assertEqual((recovered['recovered'], recovered['received']), (1, 0))
        self.assertEqual(self.record(event)['reception']['first_event'], event)
        self.assertEqual(self.files(R.SOURCES)[0].read_bytes(), raw); self.assert_old_unchanged()

    def test_repeated_record_crash_does_not_grow_source_orphans(self):
        event = self.event()
        for i in range(3):
            self.status([event], as_of='2026-10-25T08:0' + str(2 + i) + ':00Z')
            with patch.object(R.S, 'atomic_bytes', side_effect=OSError('SYNTHETIC_RECORD_CRASH')):
                report = R.consume(self.root)
            self.assertEqual(report['state'], 'COST_BRANCH_WAIT')
            self.assertEqual(len(self.files(R.SOURCES)), 1)
        self.assertEqual(R.consume(self.root)['recovered'], 1); self.assert_old_unchanged()

    def test_crash_after_record_replace_restarts_as_duplicate_not_new_event(self):
        event = self.event(); self.status([event]); real = R.S.atomic_bytes
        def write_then_crash(*args, **kwargs):
            real(*args, **kwargs)
            raise OSError('SYNTHETIC_AFTER_REPLACE')
        with patch.object(R.S, 'atomic_bytes', side_effect=write_then_crash):
            self.assertEqual(R.consume(self.root)['state'], 'COST_BRANCH_WAIT')
        next_report = R.consume(self.root)
        self.assertEqual((next_report['received'], next_report['duplicates']), (0, 1))
        self.assertEqual(len(self.files(R.SOURCES)), 1); self.assert_old_unchanged()

    def test_corrupt_or_missing_original_fails_closed_and_preserves_all_files(self):
        event = self.event(); self.status([event]); R.consume(self.root)
        path = self.files(R.SOURCES)[0]; path.write_bytes(path.read_bytes() + b' ')
        old = {str(p): p.read_bytes() for p in self.files(R.SOURCES) + self.files(R.RECORDS)}
        report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_BRANCH_WAIT')
        self.assertEqual(old, {str(p): p.read_bytes() for p in self.files(R.SOURCES) + self.files(R.RECORDS)})
        self.assert_old_unchanged()
        path.unlink()
        record_raw = self.files(R.RECORDS)[0].read_bytes()
        self.assertEqual(R.consume(self.root)['state'], 'COST_BRANCH_WAIT')
        self.assertEqual(self.files(R.RECORDS)[0].read_bytes(), record_raw)

    def test_bad_event_does_not_touch_old_feedback_and_does_not_claim_applied(self):
        bad = self.event(); bad['mode'] = 'LIVE'
        self.status([bad])
        report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_BRANCH_WAIT'); self.assertEqual(report['applied'], 0)
        self.assertFalse(report['blocks_original_research']); self.assert_old_unchanged()

    def test_old_status_witness_does_not_roll_back_newest_source_time(self):
        event = self.event(); self.status([event], as_of='2026-10-25T08:06:00Z'); R.consume(self.root)
        before = self.record(event)
        self.status([event], as_of='2026-10-25T08:02:00Z')
        self.assertEqual(R.consume(self.root)['duplicates'], 1)
        self.assertEqual(self.record(event), before); self.assert_old_unchanged()

    def test_exclusive_lock_prevents_competing_cost_writer(self):
        self.status([self.event()])
        with R.S.lock(self.root / 'state/cost_feedback.lock', wait=False):
            report = R.consume(self.root)
        self.assertEqual(report['state'], 'COST_BRANCH_WAIT')
        self.assertEqual(self.files(R.SOURCES), []); self.assert_old_unchanged()

    def test_source_is_revalidated_under_cost_lock_not_trusted_from_fast_probe(self):
        first, latest = self.event(7), self.event(8)
        self.status([first]); actual = R.FS.status_source; calls = []
        def change_before_locked_read(*args, **kwargs):
            calls.append(True)
            if len(calls) == 2:
                self.status([latest], as_of='2026-10-25T08:05:00Z')
            return actual(*args, **kwargs)
        with patch.object(R.FS, 'status_source', side_effect=change_before_locked_read):
            self.assertEqual(R.consume(self.root)['received'], 1)
        self.assertEqual(self.files(R.SOURCES)[0].stem, latest['semantic_sha256'])
        self.assert_old_unchanged()

    def test_source_ref_compatibility_is_two_explicit_partitions_not_arbitrary_path(self):
        event = self.event()
        ref = {'path': R.SOURCES + '/' + 'c' * 64 + '.json', 'sha256': 'c' * 64, 'bytes': 1500,
               'representation': R.REPRESENTATION}
        self.assertEqual(F.reception_proposal(event, ref)['first_source_ref'], ref)
        for bad in ('state/other/' + 'c' * 64 + '.json', R.SOURCES + '/pack-' + 'c' * 64 + '.zip',
                    R.SOURCES + '/../' + 'c' * 64 + '.json'):
            with self.assertRaises(ValueError):
                F.reception_proposal(event, {**ref, 'path': bad})

    def test_real_child_process_respects_existing_cost_file_lock(self):
        self.status([self.event()])
        script = ('import json,sys;sys.path.insert(0,sys.argv[1]);'
                  'import consume_cost_observation as R;print(json.dumps(R.consume(sys.argv[2])))')
        with R.S.lock(self.root / 'state/cost_feedback.lock', wait=False):
            result = subprocess.run([sys.executable, '-B', '-c', script,
                str((ROOT / ("core" if (ROOT / "core").is_dir() else "producer/windows_runtime")) / 'producer'), str(self.root)],
                check=True, capture_output=True, text=True, timeout=15)
        self.assertEqual(json.loads(result.stdout)['state'], 'COST_BRANCH_WAIT')
        self.assertEqual(self.files(R.SOURCES), []); self.assert_old_unchanged()

    def test_partition_symlink_and_unrecognized_name_fail_without_following(self):
        self.status([self.event()])
        outside = self.root / 'outside'; outside.mkdir()
        (self.root / R.SOURCES).symlink_to(outside, target_is_directory=True)
        self.assertEqual(R.consume(self.root)['state'], 'COST_BRANCH_WAIT')
        self.assertEqual(list(outside.iterdir()), []); self.assert_old_unchanged()


if __name__ == '__main__':
    unittest.main(verbosity=2)
