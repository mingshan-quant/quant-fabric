"""Synthetic original DBs and ephemeral TEST signing; no node or venue access."""
import copy
import json
from datetime import datetime
from pathlib import Path
import unittest
from unittest.mock import patch

from tests import test_forward_paper_prepare as fixture

P = fixture.P


class ForwardExecutionProbe(unittest.TestCase):
    def setUp(self):
        self.case = fixture.ForwardPrepare('runTest')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.f = self.case.f
        self.probe = dict(purpose=P.E.PROBE_KIND, experiment_id=P.E.EXPERIMENT,
            origin_trial_record_id=P.E.ORIGIN, source='SYNTHETIC_OWNER_EXECUTION_ONLY#1')
        # Real SQLite fees/fills remain complete; the comparator genuinely wins.
        db = self.f.writers[P.E.ARMS[1]]
        db.execute('UPDATE trades SET close_profit_abs=1')
        db.commit()
        for path in (self.f.start, self.f.end, self.f.history):
            body = json.loads(path.read_bytes())
            for row in body.get('observations', [body]):
                minute = int((P.E._time(row['as_of']) - P.E._time(fixture.stamp(0))).total_seconds() / 60)
                row['arms'][P.E.ARMS[1]]['closed_profit_abs'] = float(min(minute, 2))
            self.f.write(path.name, body)
        self.analysis = self.f.evaluate()
        self.analysis['as_of'] = fixture.stamp(12)
        self.f.write('analysis.json', self.analysis)

    def prepare(self, **changes):
        return self.case.prepare(**dict(dict(execution_probe=self.probe), **changes))

    def read_ref(self, ref):
        return json.loads((self.case.root / ref['path']).read_bytes())

    def publish(self, result):
        import pack_new
        import refresh_hub_status as H
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key = Ed25519PrivateKey.generate()
        public = H.C.public_key_hex(key.public_key())
        P.S.atomic(self.case.root / 'handoff/HANDOFF.json', dict(producer_id='research-01', public_key=public))
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return P.E._time(fixture.stamp(12))
        with patch.object(pack_new, 'datetime', Clock):
            row = pack_new.publish_frozen(self.case.root, signer=key, **result['publish_kwargs'])
        return H, row, public, Clock

    def test_default_wait_stays_wait_and_probe_preserves_failed_comparison(self):
        self.assertEqual(self.analysis['state'], 'WAIT', self.analysis)
        self.assertEqual(self.analysis['missing'], [])
        self.assertIs(self.analysis['checks']['beats_baseline'], False)
        self.assertTrue(self.analysis['checks']['raw_costs_and_risk_budget'])
        default = self.case.prepare()
        self.assertIn('prepare_analysis_not_ready', default['missing'])
        self.assertIsNone(default['publish_kwargs'])
        result = self.prepare()
        self.assertEqual(result['state'], 'PREPARED_UNSIGNED', result)
        self.assertEqual(result['packages'], 0)
        validation = self.read_ref(result['publish_kwargs']['outbox_metadata']['validation_ref'])
        evidence = json.loads(result['publish_kwargs']['files']['evidence.json'])
        self.assertEqual(validation['comparison_checks'], self.analysis['checks'])
        self.assertIs(validation['beats_same_input_rule_baseline'], False)
        self.assertEqual(validation['economic_qualification'], 'NOT_GRANTED')
        self.assertIs(validation['counts_as_trial'], False)
        self.assertEqual(evidence['comparison_checks'], self.analysis['checks'])
        self.assertEqual(evidence['formal_qualification'], 'NOT_GRANTED')
        self.assertEqual(evidence['qualification'], P.E.PROBE_KIND)
        self.assertEqual(self.f.evaluate()['state'], 'WAIT')
        self.assertFalse((self.case.root / 'outbox').exists())

    def test_signed_probe_actual_reader_and_intake_keep_unique_unknown_receipt(self):
        from executor.intake_v1 import Intake, unpack
        from producer import contract_v1
        result = self.prepare()
        self.assertEqual(result['state'], 'PREPARED_UNSIGNED', result)
        H, row, public, clock = self.publish(result)
        rows = H._native_package_rows(self.case.root)
        self.assertEqual(len(rows), 1)
        archive = rows[0][2].read_bytes()
        manifest, files = unpack(archive)
        self.assertIs(manifest['test'], True)
        self.assertEqual(files, result['publish_kwargs']['files'])
        with patch.object(contract_v1, 'datetime', clock):
            intake = Intake(self.f.root / 'synthetic-intake')
            intake.register('research-01', public, manifest, trusted_receipt_sha256='a' * 64, receiver='Main')
            first, again = intake.package(archive), intake.package(archive)
        self.assertEqual(first['status'], 'VERIFIED', first)
        self.assertEqual(first['checks']['qualification'], 'UNKNOWN')
        self.assertIs(first['checks']['profitability_accepted'], False)
        self.assertEqual(first['receipt_id'], again['receipt_id'])
        self.assertFalse(first['duplicate'])
        self.assertTrue(again['duplicate'])
        self.assertEqual(row['manifest_sha256'], first['manifest_sha256'])

    def test_source_changes_checkpoint_and_wrong_purpose_cannot_reuse_freeze(self):
        first = self.prepare()
        self.assertEqual(first['state'], 'PREPARED_UNSIGNED', first)
        again = self.prepare()
        self.assertTrue(again['reused'])
        self.assertEqual(again['publish_kwargs'], first['publish_kwargs'])
        changed = self.prepare(execution_probe=dict(self.probe, source='SYNTHETIC_OWNER_EXECUTION_ONLY#2'))
        self.assertEqual(changed['state'], 'PREPARED_UNSIGNED', changed)
        self.assertFalse(changed['reused'])
        self.assertNotEqual(changed['publish_kwargs']['package_id'], first['publish_kwargs']['package_id'])
        bad = self.prepare(execution_probe=dict(self.probe, purpose='ECONOMIC_PASS'))
        self.assertIn('execution_probe_identity', bad['missing'])
        self.assertIsNone(bad['publish_kwargs'])

    def test_probe_does_not_bypass_missing_source_changed_model_or_expiry(self):
        bad = self.prepare(execution_probe=dict(self.probe, source=''))
        self.assertIn('execution_probe_source', bad['missing'])
        path = Path(next(iter(self.case.selection['models'].values()))['native_paths']['model'])
        raw = path.read_bytes()
        path.write_bytes(b'changed')
        self.assertIn('prepare_native_bytes_changed', self.prepare()['missing'])
        path.write_bytes(raw)
        self.f.commission.unlink()
        missing = self.prepare()
        self.assertIn('prepare_analysis_not_ready', missing['missing'])
        self.assertIsNone(missing['publish_kwargs'])
        with patch.object(P.S, 'now', return_value=fixture.stamp(100)):
            self.assertIn('prepare_checkpoint_expired', self.prepare()['missing'])
        self.assertFalse((self.case.root / 'outbox').exists())

    def test_probe_still_requires_native_costs_and_original_database_alignment(self):
        db = self.f.writers[P.E.ARMS[0]]
        for sql in ('UPDATE trades SET funding_fees=NULL WHERE id=1',
                    'UPDATE trades SET funding_fees=0,close_profit_abs=999 WHERE id=1'):
            db.execute(sql)
            db.commit()
            report = self.f.evaluate(execution_probe=self.probe)
            self.assertEqual(report['state'], 'WAIT', report)
            self.assertTrue(report['missing'])
            self.assertIsNone(report['validation'])
            result = self.prepare()
            self.assertIn('prepare_analysis_not_ready', result['missing'])
            self.assertIsNone(result['publish_kwargs'])

    def test_cross_experiment_probe_rejected_by_prepare_and_actual_reader(self):
        bad_probe = dict(self.probe, experiment_id='SYNTHETIC_OTHER_EXPERIMENT')
        self.assertIn('execution_probe_identity', self.prepare(execution_probe=bad_probe)['missing'])
        result = self.prepare()
        H, row, _, _ = self.publish(result)
        validation = self.read_ref(row['validation_ref'])
        validation['execution_probe'] = bad_probe
        path = self.case.root / row['validation_ref']['path']
        raw = P.S.canonical(validation)
        path.write_bytes(raw)
        row = copy.deepcopy(row)
        row['validation_ref'].update(sha256=P.S.digest(raw), bytes=len(raw))
        P.S.atomic(self.case.root / 'outbox' / (row['package_id'] + '.queued'), row)
        with self.assertRaisesRegex(ValueError, 'execution_probe_identity'):
            H._native_package_rows(self.case.root)


if __name__ == '__main__': unittest.main()
