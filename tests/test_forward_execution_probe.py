"""Synthetic original DBs and ephemeral TEST signing; no node or venue access."""
import base64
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

    def bounded_clock_inputs(self):
        # These tests isolate capture/selection binding, not the DD algorithm.
        # The real bound is separately tested; the node's real unsigned capture
        # also has its own original SDK/price/funding readback.
        self.f.args.update(price_path=self.f.write('clock-prices.json',{'pairs':{}}),
            funding_history_path=self.f.write('clock-funding.json',{}),equity_history_path=None)
        from producer import paper_account_snapshot
        guard=patch.object(paper_account_snapshot,'drawdown_bound',return_value=dict(status='KNOWN',
            drawdown_upper_bound=0,scope='CLOCK_FIXTURE_ONLY'))
        guard.start();self.addCleanup(guard.stop)

    def test_registry_probe_uses_new_measurement_but_keeps_explicit_time_binding(self):
        self.bounded_clock_inputs()
        registry=self.case.native_registry()
        older=json.loads(self.case.analysis_path.read_bytes());older['as_of']=fixture.stamp(11)
        self.f.write('analysis.json',older);original=self.case.analysis_path.read_bytes()
        explicit=copy.deepcopy(self.case.selection);explicit['as_of']=older['as_of']
        self.assertEqual(self.prepare(model_selection=explicit)['missing'],['prepare_capture_time'])

        with patch.object(P.E,'read_plan',wraps=P.E.read_plan)as read:
            result=self.prepare(model_selection=registry)
        self.assertEqual(result['state'],'PREPARED_UNSIGNED',result)
        self.assertEqual(sum('.forward-capture-'in str(call.kwargs['public_sources_path'])
            for call in read.call_args_list),1)
        self.assertEqual(self.case.analysis_path.read_bytes(),original)
        deployment=self.read_ref(result['publish_kwargs']['outbox_metadata']['deployment_ref'])
        self.assertEqual(deployment['model_selection']['as_of'],fixture.stamp(12))
        public=json.loads(Path(result['frozen_read_plan_inputs']['public_sources_path']).read_bytes())
        self.assertEqual(public['at'],fixture.stamp(12))
        for path,ref in public['capture_originals'].items():
            raw=base64.b64decode(ref['body_base64'],validate=True)
            self.assertEqual((len(raw),P.S.digest(raw)),(ref['bytes'],ref['sha256']))
            self.assertEqual(Path(path).read_bytes(),raw)
        validation=self.read_ref(result['publish_kwargs']['outbox_metadata']['validation_ref'])
        self.assertEqual(validation['kind'],P.E.PROBE_KIND)
        self.assertEqual(validation['economic_qualification'],'NOT_GRANTED')
        self.assertIs(validation['beats_same_input_rule_baseline'],False)
        self.assertFalse((self.case.root/'outbox').exists())
        self.assertFalse((self.case.root/'packages').exists())
        self.assertEqual(list((self.case.root/'tmp').glob('.forward-capture-*')),[])
        with patch.object(P,'_probe_capture',side_effect=AssertionError('cached checkpoint must not recapture')):
            again=self.prepare(model_selection=registry)
        self.assertTrue(again['reused'])
        self.assertEqual(again['publish_kwargs']['package_id'],result['publish_kwargs']['package_id'])

    def test_registry_current_capture_does_not_mask_a_later_database_change(self):
        self.bounded_clock_inputs()
        registry=self.case.native_registry();capture=P._probe_capture
        def changed(*args,**kwargs):
            value=capture(*args,**kwargs)
            db=self.f.writers[P.E.ARMS[0]]
            db.execute('UPDATE trades SET close_profit_abs=close_profit_abs+1 WHERE id=1');db.commit()
            return value
        with patch.object(P,'_probe_capture',side_effect=changed):result=self.prepare(model_selection=registry)
        self.assertEqual(result['state'],'NEEDS_EVIDENCE')
        self.assertIn('prepare_db_changed',result['missing'])
        self.assertIsNone(result['publish_kwargs'])
        self.assertFalse((self.case.root/'outbox').exists())
        self.assertEqual(list((self.case.root/'tmp').glob('.forward-capture-*')),[])

    def test_registry_capture_does_not_launder_old_price_boundary(self):
        self.bounded_clock_inputs();registry=self.case.native_registry()
        original=json.loads(self.f.end.read_bytes())
        for changes in (dict(price_timeframe='1h'),dict(as_of=fixture.stamp(11),price_at=fixture.stamp(11.5)),
                dict(price_source_ref='UNKNOWN'),dict(prices={self.f.pairs[0]:0})):
            with self.subTest(changes=changes):
                self.f.write('end.json',dict(original,**changes))
                result=self.prepare(model_selection=registry)
                self.assertEqual(result['state'],'NEEDS_EVIDENCE')
                self.assertIsNone(result['publish_kwargs'])
                self.assertFalse((self.case.root/'freeze').exists())

    def test_registry_capture_reads_a_shared_public_endpoint_once(self):
        self.bounded_clock_inputs();registry=self.case.native_registry()
        merged=dict(json.loads(self.f.end.read_bytes()),accounts=self.f.accounts,at=fixture.stamp(12))
        path=self.f.write('public.json',merged);self.f.args['end_path']=path
        raw=P._raw;calls=[]
        def counted(value):
            if Path(value)==path:calls.append(value)
            return raw(value)
        with patch.object(P,'_raw',side_effect=counted):result=self.prepare(model_selection=registry)
        self.assertEqual(result['state'],'PREPARED_UNSIGNED',result)
        self.assertEqual(len(calls),1)

    def test_registry_probe_does_not_relabel_a_full_equity_history_endpoint(self):
        registry=self.case.native_registry()
        older=json.loads(self.case.analysis_path.read_bytes());older['as_of']=fixture.stamp(11)
        self.f.write('analysis.json',older)
        with patch.object(P,'_probe_capture',side_effect=AssertionError('frozen trajectory must not recapture')):
            result=self.prepare(model_selection=registry)
        self.assertEqual(result['missing'],['prepare_capture_time'])
        self.assertIsNone(result['publish_kwargs'])

    def rewrite_reader_documents(self, row, validation, evidence=None):
        row = copy.deepcopy(row)
        def rewrite(ref, value):
            raw = P.S.canonical(value)
            (self.case.root / ref['path']).write_bytes(raw)
            ref.update(sha256=P.S.digest(raw), bytes=len(raw))
        rewrite(row['validation_ref'], validation)
        if evidence is not None:
            evidence['forward_refs']['validation_ref'] = copy.deepcopy(row['validation_ref'])
            rewrite(row['source_refs']['evidence.json'], evidence)
        P.S.atomic(self.case.root / 'outbox' / (row['package_id'] + '.queued'), row)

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
        for source in ('', ' ', '\t', ' prefix', 'suffix '):
            with self.subTest(source=source):
                bad = self.prepare(execution_probe=dict(self.probe, source=source))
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

    def test_nine_negative_rounds_probe_preserves_all_three_failed_comparisons(self):
        db = self.f.writers[P.E.ARMS[0]]
        db.execute('DELETE FROM orders WHERE ft_trade_id=10')
        db.execute('DELETE FROM trades WHERE id=10')
        db.execute('UPDATE trades SET close_profit_abs=-.1')
        db.commit()
        for path in (self.f.start, self.f.end, self.f.history):
            body = json.loads(path.read_bytes())
            for row in body.get('observations', [body]):
                minute = int((P.E._time(row['as_of']) - P.E._time(fixture.stamp(0))).total_seconds() / 60)
                row['arms'][P.E.ARMS[0]]['closed_profit_abs'] = -min(minute, 9) * .1
            self.f.write(path.name, body)
        default = self.f.evaluate()
        self.assertEqual(default['state'], 'WAIT_SAMPLE', default)
        self.f.write('analysis.json', dict(default, as_of=fixture.stamp(12)))
        self.assertIn('prepare_analysis_not_ready', self.case.prepare()['missing'])
        result = self.prepare()
        self.assertEqual(result['state'], 'PREPARED_UNSIGNED', result)
        validation = self.read_ref(result['publish_kwargs']['outbox_metadata']['validation_ref'])
        self.assertEqual(validation['completed_paper_rounds'], 9)
        self.assertEqual({k: validation['comparison_checks'][k] for k in P.E.COMPARISON_CHECKS},
            dict(sample_sufficient=False, net_positive=False, beats_baseline=False))
        self.assertTrue(all(validation['comparison_checks'][k] is True for k in P.E.ORIGINAL_CHECKS))
        self.assertEqual(validation['economic_qualification'], 'NOT_GRANTED')
        self.assertIs(validation['counts_as_trial'], False)
        self.assertIs(validation['net_after_cost_positive'], False)
        self.assertIs(validation['beats_same_input_rule_baseline'], False)
        frozen_default = P.E.read_plan(**dict(result['frozen_read_plan_inputs'], execution_probe=None))
        self.assertEqual(frozen_default['state'], 'WAIT', frozen_default)
        self.assertIsNone(frozen_default['validation'])
        H, _, _, _ = self.publish(result)
        self.assertEqual(len(H._native_package_rows(self.case.root)), 1)

    def test_reader_rejects_malformed_or_nonexact_comparison_checks(self):
        H, row, _, _ = self.publish(self.prepare())
        original = self.read_ref(row['validation_ref'])
        checks = original['comparison_checks']
        variants = [None, [], {k: v for k, v in checks.items() if k != 'sample_sufficient'},
            dict(checks, additional_check=False), dict(checks, sample_sufficient=1)]
        for bad in variants:
            with self.subTest(checks=bad):
                self.rewrite_reader_documents(row, dict(original, comparison_checks=bad))
                with self.assertRaisesRegex(ValueError, 'native_forward_package_probe_evidence'):
                    H._native_package_rows(self.case.root)

    def test_removing_probe_cannot_relabel_failed_comparison_as_original_promotion(self):
        H, row, _, _ = self.publish(self.prepare())
        validation = self.read_ref(row['validation_ref'])
        evidence = self.read_ref(row['source_refs']['evidence.json'])
        qualification = self.read_ref(row['prereg_ref'])['result']['promotion']['kind']
        validation.pop('execution_probe')
        validation['kind'] = qualification
        evidence.pop('execution_probe')
        evidence['qualification'] = qualification
        for keep_comparison_checks in (True, False):
            if not keep_comparison_checks:
                validation.pop('comparison_checks')
                evidence.pop('comparison_checks')
            self.rewrite_reader_documents(row, validation, evidence)
            with self.subTest(keep_comparison_checks=keep_comparison_checks), self.assertRaisesRegex(
                    ValueError, 'native_forward_package_probe_relabelled'):
                H._native_package_rows(self.case.root)
        nominal = dict(validation, net_after_cost_positive=True, beats_same_input_rule_baseline=True)
        for field in ('net_after_cost_positive', 'beats_same_input_rule_baseline'):
            for bad in ('ABSENT', 0, None):
                changed = copy.deepcopy(nominal)
                if bad == 'ABSENT': changed.pop(field)
                else: changed[field] = bad
                self.rewrite_reader_documents(row, changed, evidence)
                with self.subTest(field=field, value=bad), self.assertRaisesRegex(
                        ValueError, 'native_forward_package_probe_relabelled'):
                    H._native_package_rows(self.case.root)
        short = dict(nominal, completed_paper_rounds=nominal['completed_paper_rounds'] - 1,
            completed_paper_round_ids=nominal['completed_paper_round_ids'][:-1])
        self.rewrite_reader_documents(row, short, evidence)
        with self.assertRaisesRegex(ValueError, 'native_forward_package_probe_relabelled'):
            H._native_package_rows(self.case.root)

    def test_original_default_prepare_and_signed_checkpoint_remain_readable(self):
        db = self.f.writers[P.E.ARMS[1]]
        db.execute('UPDATE trades SET close_profit_abs=0')
        db.commit()
        for path in (self.f.start, self.f.end, self.f.history):
            body = json.loads(path.read_bytes())
            for row in body.get('observations', [body]):
                row['arms'][P.E.ARMS[1]]['closed_profit_abs'] = 0.
            self.f.write(path.name, body)
        analysis = self.f.evaluate()
        self.assertEqual(analysis['state'], 'READONLY_ANALYSIS_READY', analysis)
        self.f.write('analysis.json', dict(analysis, as_of=fixture.stamp(12)))
        result = self.case.prepare()
        self.assertEqual(result['state'], 'PREPARED_UNSIGNED', result)
        evidence = json.loads(result['publish_kwargs']['files']['evidence.json'])
        self.assertNotIn('execution_probe', evidence)
        H, _, _, _ = self.publish(result)
        self.assertEqual(len(H._native_package_rows(self.case.root)), 1)

    def test_adapter_labels_only_valid_probe_scope(self):
        import refresh_hub_status as H
        inputs = {k: str(v) if isinstance(v, Path) else v for k, v in self.f.args.items()}
        config = dict(analysis_path=str(self.case.analysis_path), eligibility_inputs=inputs,
            model_selection=self.case.selection, commission_observations=self.case.costs,
            package_version='TEST_FORWARD', execution_probe=self.probe)
        path = self.case.root / 'config/forward_prepare.json'
        P.S.atomic(path, config)
        valid = H.native_prepare_forward_paper(self.case.root)
        self.assertEqual(valid['state'], 'PREPARED_UNSIGNED', valid)
        self.assertEqual(valid['purpose'], P.E.PROBE_KIND)
        config['execution_probe'] = dict(self.probe, purpose='ECONOMIC_PASS')
        P.S.atomic(path, config)
        invalid = H.native_prepare_forward_paper(self.case.root)
        self.assertEqual(invalid['state'], 'NEEDS_EVIDENCE', invalid)
        self.assertNotIn('purpose', invalid)
        self.assertFalse((self.case.root / 'outbox').exists())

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
