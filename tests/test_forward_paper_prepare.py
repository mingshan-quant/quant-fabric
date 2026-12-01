"""Hermetic WAL/original-byte prepare tests; no SDK, real key or publication."""
import base64, copy, gzip, inspect, json, shutil, sqlite3, sys, unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/'core/producer')]
import forward_paper_prepare as P
from executor.intake_v1 import validate_contents
from tests import test_forward_paper_eligibility as fixture
from tests.test_forward_paper_eligibility import stamp
from tests.test_freqai_frozen_strategy import exports


class ForwardPrepare(unittest.TestCase):
    def setUp(self):
        f=self.f=fixture.ForwardEligibility();f.setUp();self.addCleanup(f.doCleanups);f.active()
        db=f.writers[P.E.ARMS[0]];db.execute('CREATE TABLE original_extra(note TEXT)');db.execute("INSERT INTO original_extra VALUES('WAL-only original')");db.commit()
        self.root=f.root/'core';P.S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01'))
        patch.object(P.S,'now',return_value=stamp(12)).start()
        self.analysis=f.evaluate();self.analysis['as_of']=stamp(12);self.analysis_path=f.write('analysis.json',self.analysis)
        self.selection=dict(experiment_id=P.E.EXPERIMENT,origin_trial_record_id=P.E.ORIGIN,as_of=stamp(12),identifier='TEST_EXPLICIT',models={})
        for n,(pair,model)in enumerate(exports().items()):
            folder=f.root/('model'+str(n));folder.mkdir();model['identifier']='TEST_EXPLICIT'
            native={};sources={};paths={};source_paths={}
            for role in('model','features','labels','metadata'):
                path=folder/(model['model_version']+'_'+role);raw=('TEST_NATIVE_'+role).encode();path.write_bytes(raw)
                native[role]=dict(filename=path.name,bytes=len(raw),sha256=P.S.digest(raw));paths[role]=str(path)
            for i,name in enumerate(model['sources']):
                path=folder/('source'+str(i));raw=('TEST_SOURCE_'+name).encode();path.write_bytes(raw)
                sources[name]=P.S.digest(raw);source_paths[name]=str(path)
            config=dict(freqai=dict(identifier='TEST_EXPLICIT',expiration_hours=2))
            config_path=f.write('model-config'+str(n)+'.json',config)
            model.update(native_files=native,sources=sources,configuration_sha256=P.G.F.digest(config))
            model.pop('export_sha256');model['export_sha256']=P.G.F.digest(model)
            path=folder/'explicit_export.json';path.write_text(json.dumps(model))
            self.selection['models'][pair]=dict(export_path=str(path),model_version=model['model_version'],
                configuration_path=str(config_path),native_paths=paths,source_paths=source_paths)
        self.costs={pair:{'60':dict(complete=True,observed_at=stamp(0),valid_until=stamp(100),source_ref='TEST_COMMISSION#'+f.fee_sha,
            **{side:dict(entry_fee_rate=.0005,exit_fee_rate=.0005,funding_cost_rate=None)for side in('long','short')})}for pair in f.pairs}
    def prepare(self,**kw):
        return P.prepare(self.root,**dict(dict(analysis_path=self.analysis_path,eligibility_inputs=self.f.args,
            model_selection=self.selection,commission_observations=self.costs,package_version='TEST_FORWARD'),**kw))
    def directory(self):
        checkpoint,_,_=P._checkpoint(self.selection,'TEST_FORWARD','QFThinNRFrozenRidge',self.costs)
        return self.root/'freeze/forward'/(P.E.ORIGIN+'-'+checkpoint)

    def current_commission(self,observed_at=stamp(13),valid_until=stamp(20)):
        sources=[]
        for pair in self.f.pairs:
            raw=P.S.canonical(dict(symbol=pair.split('/')[0]+'USDT',makerCommissionRate='.0004',takerCommissionRate='.0008'))
            sources.append(dict(endpoint='/fapi/v1/commissionRate',received_at=observed_at,
                body_base64=base64.b64encode(raw).decode(),bytes=len(raw),sha256=P.S.digest(raw)))
        path=self.f.write('execution-commission.json',dict(original_sources=sources));sha=P.S.digest(path.read_bytes())
        costs=copy.deepcopy(self.costs)
        for row in costs.values():
            row['60'].update(observed_at=observed_at,valid_until=valid_until,source_ref='TEST_EXECUTION#'+sha)
            for side in('long','short'):row['60'][side].update(entry_fee_rate=.0008,exit_fee_rate=.0008)
        return path,costs

    def register_successor(self, experiment, baseline, sampling=None):
        f = self.f
        original = dict(f.rows[0]['result'], experiment_id=experiment, at=stamp(-1))
        if sampling is not None:
            original['execution_cost_sampling'] = sampling
        risk_sha=P.S.digest(f.risk.read_bytes())
        original['promotion']=dict(original['promotion'],drawdown_policy_sha256=risk_sha)
        origin = f.row(experiment, original, core=True)['record_id']
        control = f.row(baseline, dict(f.rows[1]['result'], parent_experiment=experiment))
        method = dict(registered_at=stamp(-.5), start=stamp(0), end=stamp(14*24*60-1))
        comparison = f.row(baseline, dict(control['result'], prospective_comparison=method),
                           parent=control['record_id'])
        identity = dict(experiment_id=experiment, origin_trial_record_id=origin, baseline_experiment_id=baseline)
        ledger = f.root/'mixed_originals.jsonl'
        ledger.write_text(''.join(json.dumps(row)+'\n' for row in f.rows))
        registration = f.write('next_registration.json',
            dict(method=method, original_ledger_record=comparison, record_id=comparison['record_id']))
        inputs = dict(f.args, ledger_path=ledger, registration_identity=identity, registration_path=registration)
        return inputs, method, control, comparison

    def bind_successor_captures(self, comparison):
        f = self.f
        f.write(f.start.name, f.snapshot(0))
        for path in (f.public, f.start, f.end):
            value = json.loads(path.read_bytes())
            f.write(path.name, dict(value, registration_record_id=comparison['record_id']))
        history = json.loads(f.history.read_bytes())
        for boundary in history['observations']:
            boundary['registration_record_id'] = comparison['record_id']
        f.write(f.history.name, history)

    def test_independent_registration_freezes_and_resumes_without_legacy_probe(self):
        f = self.f
        experiment, baseline = 'NEW_RIDGE_WINDOW', 'NEW_SAME_INPUT_BASELINE'
        inputs, method, control, comparison = self.register_successor(experiment, baseline)
        identity = inputs['registration_identity']
        origin, risk_sha = identity['origin_trial_record_id'], P.S.digest(f.risk.read_bytes())
        wrong_window = f.write('wrong_registration.json', dict(method=method, original_ledger_record=f.rows[2]))
        self.assertIn('registered_correction_missing',
                      P.E.read_plan(**dict(inputs, registration_path=wrong_window))['missing'])
        self.assertEqual(P.E.read_plan(**inputs)['missing'], ['successor_registration_window'])
        self.enterContext(patch.object(P.E, 'R160_COMPARISON_END', P.E._time(stamp(-2))))
        self.assertEqual(P.E.read_plan(**inputs)['missing'], ['registration_capture_identity'])
        self.bind_successor_captures(comparison)
        stale_start = f.write('old_capture.json', dict(f.snapshot(1), registration_record_id=f.rows[2]['record_id']))
        self.assertEqual(P.E.read_plan(**dict(inputs, start_path=stale_start))['missing'],
                         ['registration_capture_identity'])
        late_start = f.write('late_capture.json', dict(f.snapshot(5), registration_record_id=comparison['record_id']))
        self.assertEqual(P.E.read_plan(**dict(inputs, start_path=late_start))['missing'], ['native_trial_time'])
        probe = dict(purpose=P.E.PROBE_KIND, experiment_id=P.E.EXPERIMENT,
                     origin_trial_record_id=P.E.ORIGIN, source='TEST ORIGINAL LEGACY AUTHORIZATION')
        refused = self.prepare(eligibility_inputs=inputs, execution_probe=probe)
        self.assertEqual(refused['missing'], ['execution_probe_identity'])
        self.assertEqual(P.E.read_plan(**inputs, execution_probe=probe)['missing'], refused['missing'])

        selection = dict(self.selection, experiment_id=experiment, origin_trial_record_id=origin)
        unsigned_probe = dict(probe, experiment_id=experiment, origin_trial_record_id=origin)
        missing = self.prepare(eligibility_inputs=inputs, model_selection=selection, execution_probe=unsigned_probe)
        self.assertIsNone(missing['publish_kwargs'], missing)
        self.assertIn('analysis_reported:live_probe_trial_scope', missing['missing'])
        refused = self.prepare(eligibility_inputs=inputs, model_selection=selection)
        self.assertEqual(refused['missing'], ['prepare_origin'])
        original_evidence = P.E.read_plan(**inputs)
        self.assertEqual(original_evidence['state'], 'READONLY_ANALYSIS_READY', original_evidence)
        original_risk=f.risk.read_bytes()
        f.write('risk.json',dict(drawdown_fraction='.99'))
        self.assertEqual(P.E.read_plan(**inputs)['missing'], ['original_drawdown_policy_changed'])
        f.risk.write_bytes(original_risk)
        self.assertEqual(P.E.read_plan(**inputs,risk_original_sha256='b'*64)['missing'],
                         ['original_drawdown_policy_changed'])
        bounded = f.bound_inputs()
        profit_for = bounded.pop('profit_for')
        inputs.update(bounded)
        price = inputs['price_path']
        raw = json.loads(price.read_bytes())
        def read_bounded():
            return P.E.read_plan(**inputs, profit_for=profit_for)
        self.assertEqual(read_bounded()['missing'], ['successor_drawdown_price_identity'])
        raw.update(status='COMPLETE', registration_record_id=comparison['record_id'], capture_asof=stamp(12))
        price.write_text(json.dumps(raw))
        self.assertEqual(read_bounded()['missing'], ['successor_drawdown_price_volume_required'])
        for candles in raw['pairs'].values():
            for candle in candles:
                candle['volume'] = 1.0
        first_candle = raw['pairs'][f.pairs[0]][0]
        first_candle['volume'] = 0.0
        price.write_text(json.dumps(raw))
        self.assertEqual(read_bounded()['missing'], ['successor_drawdown_price_volume_required'])
        first_candle['volume'] = 1.0
        other_pair_candles = raw['pairs'][f.pairs[1]]
        last = other_pair_candles.pop()
        price.write_text(json.dumps(raw))
        self.assertEqual(read_bounded()['missing'], ['successor_drawdown_price_coverage'])
        other_pair_candles.append(last)
        price.write_text(json.dumps(raw))
        self.enterContext(patch('producer.paper_account_snapshot.native_profit', side_effect=profit_for))
        analysis = read_bounded()
        self.assertEqual(analysis['state'], 'READONLY_ANALYSIS_READY', analysis)
        self.assertEqual({r['record_id'] for r in analysis['source_refs'] if 'line' in r},
                         {origin, control['record_id'], comparison['record_id']})
        path = f.write('next_analysis.json', dict(analysis, as_of=stamp(12)))
        prepared = self.prepare(analysis_path=path, eligibility_inputs=inputs, model_selection=selection)
        self.assertEqual(prepared['state'], 'PREPARED_UNSIGNED', prepared['missing'])
        kwargs = prepared['publish_kwargs']
        metadata = kwargs['outbox_metadata']
        marker = (self.root/metadata['deployment_ref']['path']).with_name('PREPARED.json')
        selected = dict(package_id=kwargs['package_id'], checkpoint_id=metadata['checkpoint_id'],
                        prepared_sha256=P.S.file_hash(marker))
        resumed = P.resume_selected(self.root, selected, package_version='TEST_FORWARD',
                                    registration_identity=identity)
        self.assertEqual(resumed['publish_kwargs'], kwargs)
        self.assertEqual(resumed['frozen_read_plan_inputs']['risk_original_sha256'],risk_sha)
        with self.assertRaisesRegex(ValueError, 'prepare_selected_registration_changed'):
            P.resume_selected(self.root, selected, package_version='TEST_FORWARD',
                              registration_identity=dict(identity, baseline_experiment_id='OTHER_BASELINE'))
        with self.assertRaisesRegex(ValueError, 'prepare_selected_freeze_missing'):
            P.resume_selected(self.root, selected, package_version='TEST_FORWARD')
        evidence = json.loads(kwargs['files']['evidence.json'])
        self.assertEqual((evidence['experiment_id'], evidence['origin_trial_record_id']), (experiment, origin))
        self.assertNotIn('execution_probe', evidence)
        self.assertEqual(evidence['data_interval']['start'], method['start'])
        files = kwargs['files']
        self.verify_isolated_intake(files)
        frozen = P.E.read_plan(**resumed['frozen_read_plan_inputs'])
        self.assertEqual(frozen['validation']['kind'], 'TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION')
        self.assertEqual(frozen['validation']['origin_trial_record_id'], origin)
        original_marker = marker.read_bytes()
        older_marker = json.loads(original_marker)
        frozen_risk = Path(older_marker['read_plan_inputs']['risk_path'])
        original_frozen_risk = frozen_risk.read_bytes()
        # Simulate a pre-support marker that froze an inconsistent risk file
        # without saving the digest in its reader inputs. Keep the prereg intact.
        older_marker['read_plan_inputs'].pop('risk_original_sha256')
        different_risk = P.S.canonical(dict(drawdown_fraction='.99'))
        frozen_risk.write_bytes(different_risk)
        older_marker['files'][frozen_risk.name] = dict(bytes=len(different_risk),sha256=P.S.digest(different_risk))
        older_marker.pop('body_sha256')
        older_marker['body_sha256'] = P.S.digest(older_marker)
        marker.write_bytes(P.S.canonical(older_marker))
        older_selection = dict(selected,prepared_sha256=P.S.file_hash(marker))
        with self.assertRaisesRegex(ValueError,'original_drawdown_policy_changed'):
            P.resume_selected(self.root,older_selection,package_version='TEST_FORWARD',registration_identity=identity)
        self.assertIn('original_drawdown_policy_changed',self.prepare(eligibility_inputs=inputs,
            analysis_path=path,model_selection=selection)['missing'])
        self.assertFalse((self.root/'packages').exists())
        frozen_risk.write_bytes(original_frozen_risk)
        marker.write_bytes(original_marker)
        self.assertFalse(frozen['validation']['counts_as_trial'])
        self.assertEqual(frozen['validation']['drawdown_price_basis'], P.E.SUCCESSOR_PRICE_BASIS)

        validation_path = marker.with_name('validation.json')
        validation_raw, marker_raw = validation_path.read_bytes(), marker.read_bytes()
        stale_validation, stale_marker = json.loads(validation_raw), json.loads(marker_raw)
        stale_validation.pop('drawdown_price_basis')
        stale_raw = P.S.canonical(stale_validation)
        stale_marker['files']['validation.json'] = dict(bytes=len(stale_raw), sha256=P.S.digest(stale_raw))
        stale_marker.pop('body_sha256')
        stale_marker['body_sha256'] = P.S.digest(stale_marker)
        try:
            validation_path.write_bytes(stale_raw)
            marker.write_bytes(P.S.canonical(stale_marker))
            stale_selection = dict(selected, prepared_sha256=P.S.file_hash(marker))
            with self.assertRaisesRegex(ValueError, 'prepare_existing_drawdown_price_provenance'):
                P.resume_selected(self.root, stale_selection, package_version='TEST_FORWARD',
                                  registration_identity=identity)
            refused = self.prepare(analysis_path=path, eligibility_inputs=inputs, model_selection=selection)
            self.assertEqual(refused['missing'], ['prepare_existing_drawdown_price_provenance'])
        finally:
            validation_path.write_bytes(validation_raw)
            marker.write_bytes(marker_raw)

        import refresh_hub_status as hub
        selection_id = 'd'*64
        native_inputs = dict(eligibility_inputs=inputs, analysis_path=path, model_selection=selection,
                             commission_observations=self.costs, package_version='TEST_FORWARD')
        actual, waiting = hub._next_native_paper_selection(self.root, native_inputs, selection_id)
        self.assertEqual(actual, selected)
        self.assertIsNone(waiting)
        stored = self.root/'state/native_paper_selections'/(selection_id+'.json')
        before = stored.read_bytes()
        changed = dict(native_inputs, eligibility_inputs=dict(inputs,
                       registration_identity=dict(identity, baseline_experiment_id='OTHER_BASELINE')))
        with patch.object(P, 'prepare', side_effect=AssertionError('must keep the original selector')):
            for previous in (None, selected):
                _, refused = hub._next_native_paper_selection(self.root, changed, selection_id,
                                                             previous=previous)
                self.assertEqual(refused['state'], 'WAIT_PRIOR_PAPER_REGISTRATION')
        self.assertEqual(stored.read_bytes(), before)

    def test_registered_cost_probe_freezes_and_reaches_native_outbox(self):
        from datetime import datetime
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        import pack_new
        import refresh_hub_status as hub

        experiment, baseline = 'TEST_COST_SAMPLING_NEW', 'TEST_COST_SAMPLING_CONTROL'
        sampling = dict(purpose=P.E.PROBE_KIND, authorization_source='fixture:confirmed-sampling#1',
                        entry_sizing='VENUE_MINIMUM', start=stamp(0).replace('+00:00', 'Z'),
                        end=stamp(18).replace('+00:00', 'Z'))
        inputs, _, _, comparison = self.register_successor(experiment, baseline, sampling)
        self.enterContext(patch.object(P.E, 'R160_COMPARISON_END', P.E._time(stamp(-2))))
        self.bind_successor_captures(comparison)
        origin = inputs['registration_identity']['origin_trial_record_id']
        probe = dict(purpose=P.E.PROBE_KIND, experiment_id=experiment, origin_trial_record_id=origin,
                     source=sampling['authorization_source'])
        args = dict(eligibility_inputs=inputs,
                    model_selection=dict(self.selection, experiment_id=experiment, origin_trial_record_id=origin))
        wrong_source = self.prepare(**args, execution_probe=dict(probe, source='fixture:other-source'))
        self.assertIsNone(wrong_source['publish_kwargs'], wrong_source)
        self.assertIn('analysis_reported:live_probe_trial_scope', wrong_source['missing'])
        with patch.object(P.S, 'now', return_value=stamp(18)):
            expired = self.prepare(**args, execution_probe=probe)
        self.assertIsNone(expired['publish_kwargs'], expired)
        self.assertIn('prepare_probe_window_expired', expired['missing'])
        self.assertFalse((self.root / 'outbox').exists())

        prepared = self.prepare(**args, execution_probe=probe)
        self.assertEqual(prepared['state'], 'PREPARED_UNSIGNED', prepared['missing'])
        kw = prepared['publish_kwargs']
        self.assertEqual(P.E._time(kw['not_after']), P.E._time(sampling['end']))
        meta = kw['outbox_metadata']
        marker = (self.root / meta['deployment_ref']['path']).with_name('PREPARED.json')
        selected = dict(package_id=kw['package_id'], checkpoint_id=meta['checkpoint_id'],
                        prepared_sha256=P.S.file_hash(marker))
        resume_args = dict(package_version=kw['package_version'], execution_probe=probe,
                           registration_identity=inputs['registration_identity'])
        resumed = P.resume_selected(self.root, selected, **resume_args)
        self.assertTrue(resumed['reused'])
        self.assertEqual(resumed['publish_kwargs'], kw)
        with patch.object(P.S, 'now', return_value=stamp(18)):
            expired_frozen = P.resume_selected(self.root, selected, **resume_args)
        self.assertEqual(expired_frozen['state'], 'EXPIRED_UNSIGNED')
        self.assertIsNone(expired_frozen['publish_kwargs'])
        registration = json.loads((self.root / meta['prereg_ref']['path']).read_bytes())
        self.assertEqual(registration['record_id'], origin)
        self.assertEqual(registration['result']['execution_cost_sampling'], sampling)
        validation = json.loads((self.root / meta['validation_ref']['path']).read_bytes())
        self.assertEqual(validation['execution_probe'], probe)
        self.assertIs(validation['counts_as_trial'], False)
        evidence = json.loads(kw['files']['evidence.json'])
        self.assertEqual(evidence['execution_probe'], probe)
        self.assertEqual(evidence['formal_qualification'], 'NOT_GRANTED')

        class FrozenClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return P.E._time(stamp(12))

        signer = Ed25519PrivateKey.generate()
        P.S.atomic(self.root/'handoff/HANDOFF.json',
                   dict(producer_id='research-01', public_key=hub.C.public_key_hex(signer.public_key())))
        with patch.object(pack_new, 'datetime', FrozenClock):
            published = pack_new.publish_frozen(self.root, signer=signer, **kw)
        rows = hub._native_package_rows(self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1]['manifest_sha256'], published['manifest_sha256'])

    def verify_isolated_intake(self, files):
        import io
        import zipfile
        from datetime import datetime, timedelta, timezone
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from executor.intake_v1 import Intake
        from pack_new import C as contract

        clock = datetime.now(timezone.utc).replace(microsecond=0)
        signer = Ed25519PrivateKey.generate()
        manifest = dict(schema_version=1, test=True, producer_id='research-01', package_version='TEST_FORWARD',
            strategy_class='QFThinNRFrozenRidge', generated_at=contract.rfc3339_z(clock-timedelta(seconds=1)),
            expires_at=contract.rfc3339_z(clock+timedelta(minutes=1)),
            files={name: dict(bytes=len(raw), sha256=P.S.digest(raw)) for name, raw in files.items()})
        manifest['signature'] = signer.sign(contract.canonical_bytes(manifest)).hex()
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as zipped:
            for name, raw in files.items():
                zipped.writestr(name, raw)
            zipped.writestr('manifest.json', contract.canonical_bytes(manifest))
        store = Intake(self.f.root/'isolated-intake')
        store.register('research-01', contract.public_key_hex(signer.public_key()), manifest,
                       trusted_receipt_sha256='1'*64, receiver='Main')
        first = store.package(archive.getvalue())
        again = store.package(archive.getvalue())
        self.assertEqual(first['status'], 'VERIFIED')
        self.assertIs(first['checks']['profitability_accepted'], False)
        self.assertEqual(again, dict(first, duplicate=True))

    def test_frozen_price_storage_preserves_original_and_legacy_checkpoint(self):
        f=fixture.ForwardEligibility()
        f.setUp()
        self.addCleanup(f.doCleanups)
        bounded=f.bound_inputs()
        profit_for=bounded.pop('profit_for')
        f.active()
        inputs=dict(f.args,**bounded)
        analysis=f.evaluate(**bounded,profit_for=profit_for)
        self.assertEqual(analysis['state'],'READONLY_ANALYSIS_READY',analysis)
        analysis['as_of']=stamp(12)
        p=f.write('bounded_analysis.json',analysis)
        kwargs=dict(analysis_path=p,eligibility_inputs=inputs,profit_for=profit_for)
        result=self.prepare(**kwargs)
        self.assertEqual(result['state'],'PREPARED_UNSIGNED',result)
        price=Path(result['frozen_read_plan_inputs']['price_path'])
        archive=price.with_name(price.name+'.gz')
        original=bounded['price_path'].read_bytes()
        self.assertFalse(price.exists())
        encoded=archive.read_bytes()
        self.assertEqual(gzip.decompress(encoded),original)
        pin=json.loads((price.parent/'PREPARED.json').read_bytes())['files'][price.name]
        self.assertEqual(pin,dict(bytes=len(original),sha256=P.S.digest(original)))
        validation=P.E.read_plan(**result['frozen_read_plan_inputs'],profit_for=profit_for)
        self.assertEqual(validation['state'],'READY_TEST_VALIDATION',validation)
        archive.unlink()
        price.write_bytes(original)
        self.assertEqual(P.E.read_plan(**result['frozen_read_plan_inputs'],profit_for=profit_for),validation)
        self.assertEqual(self.prepare(**kwargs)['publish_kwargs'],result['publish_kwargs'])
        price.unlink()
        archive.write_bytes(encoded)
        with patch.object(P.E,'MAX_PRICE_SOURCE_BYTES',len(original)-1):
            refused=P.E.read_plan(**result['frozen_read_plan_inputs'],profit_for=profit_for)
        self.assertIn('price_original_bound',refused['missing'])
        archive.write_bytes(gzip.compress(original+b'PRIVATE KEY-----'))
        refused=P.E.read_plan(**result['frozen_read_plan_inputs'],profit_for=profit_for)
        self.assertIn('price_original_scope',refused['missing'])

    def test_current_fee_wire_subset_and_UTC_stay_strict_in_Core_layout(self):
        path,_=self.current_commission();doc=json.loads(path.read_bytes())
        scope={'producer_id':'research-01','account_scope':['LIVE','binance','SYNTHETIC'],
               'reader_source_commit':'5'*40}
        doc.update(schema_version=1,valid_until=stamp(20).replace('+00:00','Z'),**scope)
        for ref in doc['original_sources']:ref['received_at']=stamp(13).replace('+00:00','Z')
        kwargs=dict(template=self.costs,producer='research-01',at=stamp(14),
                    account_scope=scope['account_scope'],reader_source_commit=scope['reader_source_commit'])
        raw=P.S.canonical(doc)
        import contract_v1 as installed_contract
        self.assertFalse(hasattr(installed_contract,'strict_json'))
        with patch.dict(sys.modules,{'producer.contract_v1':installed_contract}):
            self.assertTrue(P.execution_commission_projection(raw,**kwargs))
        bad=[b'\xef\xbb\xbf'+raw,raw.decode().encode('utf-16'),
             raw.replace(b'"schema_version":1',b'"schema_version":1,"schema_version":1')]
        for value in(None,0.25,'\ufdd0',2**53,float('nan')):
            changed=copy.deepcopy(doc);changed['original_sources'][0]['extra']=value
            bad.append(json.dumps(changed,ensure_ascii=False).encode())
        deep=0
        for _ in range(17):deep=[deep]
        changed=copy.deepcopy(doc);changed['original_sources'][0]['extra']=deep;bad.append(json.dumps(changed).encode())
        changed=copy.deepcopy(doc);changed['valid_until']=stamp(20);bad.append(P.S.canonical(changed))
        bad.append(b' '*50001)
        for original in bad:
            with self.subTest(raw_prefix=original[:80]),self.assertRaises(ValueError):
                P.execution_commission_projection(original,**kwargs)

    def test_shared_projection_preserves_prepare_errors_and_historical_rates_parser(self):
        path,_=self.current_commission()
        from producer import freqai_research as F
        self.assertEqual(P._commission_rates(path.read_bytes()),F._commission_rates(path.read_bytes()))
        with self.assertRaises(P.E.MissingOriginal) as error:
            P._commission_document(b"\xef\xbb\xbf{}")
        self.assertEqual(str(error.exception),"prepare_current_commission_json")
        changed=json.loads(path.read_bytes());changed['original_sources'][0]['sha256']='0'*64
        with self.assertRaises(P.E.MissingOriginal) as error:
            P._commission_rates(json.dumps(changed).encode())
        self.assertEqual(str(error.exception),"prepare_execution_commission_original")
        for key in ('non_ascii_é','bad_\ud800'):
            with self.assertRaises(ValueError):F._commission_document(json.dumps({key:1}).encode())

    def test_current_execution_fee_does_not_rewrite_historical_comparison_and_caps_expiry(self):
        historical={p:p.read_bytes()for p in (self.f.commission,self.f.start,self.f.end,self.f.history,self.analysis_path)}
        path,costs=self.current_commission();raw=path.read_bytes();sha=P.S.digest(raw)
        with patch.object(P.S,'now',return_value=stamp(14)):
            result=self.prepare(execution_commission_path=path,commission_observations=costs)
            self.assertEqual(result['state'],'PREPARED_UNSIGNED',result)
            kw=result['publish_kwargs'];self.assertEqual(P.E._time(kw['not_after']),P.E._time(stamp(20)))
            evidence=json.loads(kw['files']['evidence.json'])
            self.assertEqual(evidence['fee_basis'],self.f.fee_sha)
            self.assertEqual(evidence['execution_fee_basis'],sha)
            deployment=json.loads((self.root/kw['outbox_metadata']['deployment_ref']['path']).read_bytes())
            fee=deployment['execution_commission'];self.assertEqual(fee['observations'],costs)
            self.assertEqual(fee['prepared_at'],stamp(14));self.assertNotEqual(fee['prepared_at'],self.analysis['as_of'])
            self.assertEqual((self.root/fee['source_ref']['path']).read_bytes(),raw)
            self.assertEqual(deployment['original_refs'][str(path)],fee['source_ref'])
            self.assertEqual({p:p.read_bytes()for p in historical},historical)
            again=self.prepare(execution_commission_path=path,commission_observations=costs)
            self.assertTrue(again['reused']);self.assertEqual(again['publish_kwargs'],kw)
            # Same rates in different original bytes cannot reuse the old identity.
            path.write_bytes(raw+b' ')
            stale=self.prepare(execution_commission_path=path,commission_observations=costs)
            self.assertIn('prepare_execution_commission_projection',stale['missing'])
            for row in costs.values():row['60']['source_ref']='TEST_EXECUTION#'+P.S.digest(path.read_bytes())
            changed=self.prepare(execution_commission_path=path,commission_observations=costs)
            self.assertEqual(changed['state'],'PREPARED_UNSIGNED',changed)
            self.assertNotEqual(changed['publish_kwargs']['package_id'],kw['package_id'])
            self.assertEqual((self.root/fee['source_ref']['path']).read_bytes(),raw)
        with patch.object(P.S,'now',return_value=stamp(20)):
            expired=self.prepare(execution_commission_path=path,commission_observations=costs)
        self.assertIn('prepare_execution_commission_projection',expired['missing'])
        self.assertFalse((self.root/'outbox').exists())

    def test_native_signed_current_cost_refreshes_twice_preserving_history_and_originals(self):
        import asyncio,urllib.error
        from datetime import datetime
        from email.message import Message
        import refresh_hub_status as IO,pack_new
        from tests.test_read_projection_v1 import Fixtures,http
        from executor.read_projection_v1 import attach_read_routes
        from fastapi import FastAPI
        reader=Fixtures();reader.setup_fixture();self.addCleanup(reader.tmp.cleanup)
        with sqlite3.connect(reader.db)as db:
            db.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',reader.pub,'SYNTHETIC'))
        P.S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01',public_key=reader.pub))
        source=reader.root/'COMMISSION_CURRENT.json';artifact=reader.root/'PIPELINE.md';artifact.write_bytes(b'SYNTHETIC')
        scope={'account_scope':['LIVE','binance','SYNTHETIC'],'reader_source_commit':'5'*40}
        config=dict(analysis_path=str(self.analysis_path),eligibility_inputs={k:str(v)if isinstance(v,Path)else v for k,v in self.f.args.items()},
            model_selection=self.selection,commission_observations=self.costs,package_version='TEST_CURRENT_READ',execution_commission_read=scope)
        config_path=self.root/'config/forward_prepare.json';P.S.atomic(config_path,config);pinned_config=config_path.read_bytes()
        history={p:p.read_bytes()for p in(self.f.commission,self.f.start,self.f.end,self.f.history,self.analysis_path)}
        def packet(observed,until,rate):
            path,_=self.current_commission();value=json.loads(path.read_bytes())
            for ref in value['original_sources']:
                row=json.loads(base64.b64decode(ref['body_base64']));row['takerCommissionRate']=rate
                raw=P.S.canonical(row);ref.update(received_at=stamp(observed).replace('+00:00','Z'),
                    body_base64=base64.b64encode(raw).decode(),bytes=len(raw),sha256=P.S.digest(raw))
            value.update(schema_version=1,producer_id='research-01',valid_until=stamp(until).replace('+00:00','Z'),**scope)
            source.write_bytes(P.S.canonical(value));return source.read_bytes()
        app=FastAPI();attach_read_routes(app,reader.db,artifact_files={'PIPELINE.md':artifact},source_commit='1'*40,
            read_scope_policy={'research-01':['research-01']},clock=lambda:P.E._time(P.S.now()),execution_commission_path=source)
        class Response:
            def __init__(self,code,body,headers):
                self.status=code;self.body=body;self.headers=Message()
                for k,v in headers.items():self.headers[k.decode()]=v.decode()
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return self.body[:n]
        class Opener:
            def __init__(self):self.requests=[];self.fail=False
            def open(self,request,timeout):
                self.requests.append(request)
                if self.fail:raise urllib.error.URLError('SYNTHETIC_UNAVAILABLE')
                h={k.lower():v for k,v in request.header_items()}
                code,body,headers=asyncio.run(http(app,envelope=h['x-qf-read-envelope'].encode(),
                    extra_headers=((b'accept-encoding',h['accept-encoding'].encode()),)))
                if code!=200:raise AssertionError((code,body))
                return Response(code,body,headers)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return P.E._time(P.S.now())
        transport=Opener();first_raw=packet(13,20,'.0008')
        with patch.object(IO,'datetime',Clock),patch.object(pack_new,'datetime',Clock),patch.object(IO.time,'sleep'):
            with patch.object(P.S,'now',return_value=stamp(14)):
                public=self.root/'state/paper_execution_commission/CURRENT.json'
                original_atomic=P.S.atomic_bytes
                def unavailable(path,*args,**kwargs):
                    if Path(path)==public:raise PermissionError('SYNTHETIC_PUBLIC_READONLY')
                    return original_atomic(path,*args,**kwargs)
                with patch.object(P.S,'atomic_bytes',side_effect=unavailable):
                    first=IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(first['state'],'FORWARD_PACKAGE_QUEUED',first)
                self.assertEqual(first['public_cache_error'],'PermissionError')
                state_path=self.root/'state/native_execution_commission.json'
                self.assertEqual(P.S.load(state_path)['state'],'RECEIVED');self.assertFalse(public.exists())
                received=state_path.read_bytes()
                with patch.object(P.S,'atomic_bytes',side_effect=unavailable):
                    cached=IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(cached['state'],'FORWARD_PACKAGE_QUEUED',cached)
                self.assertEqual(cached['public_cache_error'],'PermissionError')
                self.assertEqual(state_path.read_bytes(),received);self.assertEqual(len(transport.requests),1)
                IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(public.read_bytes(),first_raw)
                self.assertEqual([p.name for p in public.parent.iterdir()],['CURRENT.json'])
                again=IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(again['package_id'],first['package_id']);self.assertEqual(len(transport.requests),1)
                unknown=P.S.load(state_path);unknown['state']='UNKNOWN_RETAIN_ORIGINALS';P.S.atomic(state_path,unknown)
                state_before=state_path.read_bytes();public.unlink()
                reused=IO._native_execution_commission_inputs(self.root,copy.deepcopy(config),signer=None,
                    opener_factory=lambda:transport)
                self.assertEqual(public.read_bytes(),first_raw);self.assertEqual(state_path.read_bytes(),state_before)
                self.assertEqual(len(transport.requests),1);self.assertEqual(reused['commission_observations'],P.execution_commission_projection(
                    first_raw,self.costs,producer='research-01',at=stamp(14),**scope))
                old_inode=public.open('rb');self.addCleanup(old_inode.close)
            second_raw=packet(19,30,'.0009')
            with patch.object(P.S,'now',return_value=stamp(19)):
                second=IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(second['state'],'FORWARD_PACKAGE_QUEUED',second)
                self.assertNotEqual(second['package_id'],first['package_id']);self.assertEqual(len(transport.requests),2)
                self.assertEqual(old_inode.read(),first_raw)  # A single-file bind would retain these old bytes.
                self.assertEqual(public.read_bytes(),second_raw)  # Directory reader sees atomic replacement.
                self.assertEqual([p.name for p in public.parent.iterdir()],['CURRENT.json'])
            for raw in(first_raw,second_raw):
                saved=self.root/'inbox/execution_commission'/(P.S.digest(raw)+'.json');self.assertEqual(saved.read_bytes(),raw)
            cache=P.S.load(self.root/'state/native_execution_commission.json')
            self.assertEqual(cache['transport_ref']['proof']['http_content_encoding'],'gzip')
            wire=(self.root/cache['transport_ref']['path']).read_bytes()
            self.assertEqual(P.S.digest(wire),cache['transport_ref']['sha256'])
            transport.fail=True
            with patch.object(P.S,'now',return_value=stamp(29)):
                still_current=IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(still_current['package_id'],second['package_id'])
                self.assertEqual(P.S.load(state_path)['early_probe_sha256'],P.S.digest(second_raw))
                self.assertEqual(len(transport.requests),3)
                self.assertEqual(public.read_bytes(),second_raw)
                IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(len(transport.requests),3)  # No repeated early probe for the same original.
            with patch.object(P.S,'now',return_value=stamp(31)):
                failed=IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)
                self.assertEqual(failed['state'],'NEEDS_EVIDENCE');self.assertEqual(len(transport.requests),4)
                self.assertEqual(IO.native_prepare_forward_paper(self.root,signer=reader.key,opener_factory=lambda:transport)['state'],'NEEDS_EVIDENCE')
                self.assertEqual(len(transport.requests),4)  # Existing tick does not busy-retry a failed read.
                self.assertEqual(public.read_bytes(),second_raw)
                paper=dict(dry_run=True,timeframe='1m',qf_freqai=dict(signal_costs=self.costs,
                    execution_commission_read=dict(root=str(public.parent),producer='research-01',**scope)))
                self.assertEqual(P.F.paper_commission_costs(paper,at=stamp(31))['state'],'WAIT')
        self.assertEqual(config_path.read_bytes(),pinned_config)
        self.assertEqual({p:p.read_bytes()for p in history},history)
        self.assertEqual(len(IO._native_package_rows(self.root)),2)  # Expired packets retained for receipt lookup.
        self.assertFalse((self.root/'state/feedback_transport_v1').exists())

    def test_current_costs_reject_future_expired_maker_only_and_missing_raw_original(self):
        for defect in('future','expired','maker','raw','received_at','endpoint'):
            with self.subTest(defect=defect),patch.object(P.S,'now',return_value=stamp(14)):
                path,costs=self.current_commission()
                if defect=='future':path,costs=self.current_commission(observed_at=stamp(15))
                elif defect=='expired':path,costs=self.current_commission(valid_until=stamp(14))
                elif defect=='maker':costs[self.f.pairs[0]]['60']['long']['entry_fee_rate']=.0004
                else:
                    doc=json.loads(path.read_bytes());ref=doc['original_sources'][0]
                    if defect=='raw':ref['body_base64']=base64.b64encode(b'{}').decode()
                    elif defect=='received_at':ref['received_at']=stamp(12)
                    else:ref['endpoint']='/fapi/v1/order'
                    self.f.write(path.name,doc)
                    for row in costs.values():row['60']['source_ref']='TEST_EXECUTION#'+P.S.digest(path.read_bytes())
                result=self.prepare(execution_commission_path=path,commission_observations=costs)
                self.assertEqual(result['state'],'NEEDS_EVIDENCE',result)
                self.assertIsNone(result['publish_kwargs']);self.assertFalse((self.root/'freeze').exists())

    def test_current_fee_changed_during_freeze_is_not_published(self):
        path,costs=self.current_commission();render=P.G.render
        def change(*args,**kwargs):
            source=render(*args,**kwargs);path.write_bytes(path.read_bytes()+b' ');return source
        with patch.object(P.S,'now',return_value=stamp(14)),patch.object(P.G,'render',side_effect=change):
            result=self.prepare(execution_commission_path=path,commission_observations=costs)
        self.assertIn('prepare_original_changed',result['missing']);self.assertIsNone(result['publish_kwargs'])
        self.assertEqual(list((self.root/'freeze/forward').glob('*/PREPARED.json')),[])

    def test_existing_publish_and_reader_use_fee_deadline_and_retain_expired_original(self):
        import refresh_hub_status as IO,pack_new
        from datetime import datetime
        from tests.test_frozen_package_publication import CountedKey
        path,costs=self.current_commission();key=CountedKey()
        P.S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01',public_key=IO.C.public_key_hex(key.public_key())))
        P.S.atomic(self.root/'config/forward_prepare.json',dict(analysis_path=str(self.analysis_path),
            eligibility_inputs={k:str(v)if isinstance(v,Path)else v for k,v in self.f.args.items()},
            model_selection=self.selection,commission_observations=costs,package_version='TEST_CURRENT_COST',execution_commission_path=str(path)))
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return P.E._time(stamp(14)).replace(microsecond=400000)
        # Prepare precedes publish in the same second; manifest drops microseconds.
        with patch.object(P.S,'now',return_value=P.E._time(stamp(14)).replace(microsecond=200000).isoformat()),patch.object(pack_new,'datetime',Clock):
            first=IO.native_prepare_forward_paper(self.root,signer=key)
            self.assertEqual(first['state'],'FORWARD_PACKAGE_QUEUED',first)
            self.assertEqual(IO.native_prepare_forward_paper(self.root,signer=key)['package_id'],first['package_id'])
        self.assertEqual(key.calls,1);rows=IO._native_package_rows(self.root);self.assertEqual(len(rows),1)
        self.assertEqual(P.E._time(rows[0][3]['expires_at']),P.E._time(stamp(20)))
        with patch.object(P.S,'now',return_value=stamp(21)):
            self.assertEqual(len(IO._native_package_rows(self.root)),1)  # needed for original receipt GET
            self.assertEqual(IO.native_prepare_forward_paper(self.root,signer=key)['state'],'NEEDS_EVIDENCE')
        self.assertEqual(key.calls,1)
        row=rows[0][1];deployment=P.S.load(self.root/row['deployment_ref']['path'])
        original=self.root/deployment['execution_commission']['source_ref']['path'];original.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'native_forward_package_original_changed'):IO._native_package_rows(self.root)

    def test_explicit_runtime_cost_policy_passes_original_publish_and_receipt_reader(self):
        import refresh_hub_status as IO,pack_new
        from datetime import datetime
        from tests.test_frozen_package_publication import CountedKey
        path,_costs=self.current_commission();doc=json.loads(path.read_bytes())
        doc.update(schema_version=1,producer_id='research-01',account_scope=['LIVE','binance','SYNTHETIC'],
            reader_source_commit='5'*40,valid_until=stamp(20).replace('+00:00','Z'))
        for ref in doc['original_sources']:ref['received_at']=stamp(13).replace('+00:00','Z')
        path.write_bytes(P.S.canonical(doc))
        costs=P.execution_commission_projection(path.read_bytes(),self.costs,producer='research-01',
            account_scope=doc['account_scope'],reader_source_commit='5'*40,at=stamp(14))
        key=CountedKey();P.S.atomic(self.root/'handoff/HANDOFF.json',
            dict(producer_id='research-01',public_key=IO.C.public_key_hex(key.public_key())))
        P.S.atomic(self.root/'config/forward_prepare.json',dict(analysis_path=str(self.analysis_path),
            eligibility_inputs={k:str(v)if isinstance(v,Path)else v for k,v in self.f.args.items()},
            model_selection=self.selection,commission_observations=costs,package_version='TEST_RUNTIME_COST',
            execution_commission_path=str(path),runtime_commission=True))
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return P.E._time(stamp(14))
        errors=[];original=pack_new.publish_frozen
        def traced(*a,**kw):
            try:return original(*a,**kw)
            except Exception as error:
                errors.append(type(error).__name__+':'+str(error));raise
        with patch.object(P.S,'now',return_value=stamp(14)),patch.object(pack_new,'datetime',Clock),patch.object(pack_new,'publish_frozen',side_effect=traced):
            result=IO.native_prepare_forward_paper(self.root,signer=key)
        self.assertEqual(result['state'],'FORWARD_PACKAGE_QUEUED',(result,errors))
        row=IO._native_package_rows(self.root)[0]
        self.assertGreater(P.E._time(row[3]['expires_at']),P.E._time(stamp(20)))
        with patch.object(P.S,'now',return_value=stamp(21)):
            self.assertEqual(len(IO._native_package_rows(self.root)),1)
        self.assertEqual(key.calls,1)

    def test_execution_fee_preparation_in_later_second_than_manifest_is_rejected(self):
        import refresh_hub_status as IO,pack_new
        from datetime import datetime
        from tests.test_frozen_package_publication import CountedKey
        path,costs=self.current_commission();key=CountedKey()
        P.S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01',public_key=IO.C.public_key_hex(key.public_key())))
        prepared=self.prepare  # actual originals and freeze, never a producer PASS fixture
        with patch.object(P.S,'now',return_value=stamp(14)):
            candidate=prepared(execution_commission_path=path,commission_observations=costs)
        self.assertEqual(candidate['state'],'PREPARED_UNSIGNED',candidate)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return P.E._time(stamp(13))
        with patch.object(pack_new,'datetime',Clock):
            pack_new.publish_frozen(self.root,signer=key,**candidate['publish_kwargs'])
        with self.assertRaisesRegex(ValueError,'native_forward_package_execution_commission'):IO._native_package_rows(self.root)

    def test_real_frozen_recheck_includes_WAL_and_all_tables_without_publication(self):
        self.assertNotIn('signer',inspect.signature(P.prepare).parameters)
        db=Path(self.f.accounts[P.E.ARMS[0]]['active_db_path']);before=db.read_bytes();result=self.prepare()
        self.assertEqual(result['state'],'PREPARED_UNSIGNED',result);self.assertEqual(result['packages'],0)
        self.assertEqual(db.read_bytes(),before);self.assertFalse((self.root/'outbox').exists());self.assertFalse((self.root/'packages').exists())
        kw=result['publish_kwargs'];self.assertNotIn('signer',kw);meta=kw['outbox_metadata'];read=lambda ref:json.loads((self.root/ref['path']).read_bytes())
        validate_contents(dict(test=True,files={n:dict(bytes=len(b),sha256=P.S.digest(b))for n,b in kw['files'].items()}),kw['files'])
        validation=read(meta['validation_ref']);self.assertTrue(validation['source_bytes_verified']);self.assertEqual(validation['completed_paper_rounds'],10)
        self.assertEqual(read(meta['prereg_ref'])['record_id'],P.E.ORIGIN);self.assertEqual(meta['prereg_ref']['record_digest_algorithm'],'CORE_CANONICAL_V1')
        deployment=read(meta['deployment_ref']);self.assertEqual(deployment['checkpoint_scope'],'EXPLICIT_DEPLOYMENT_CHECKPOINT_NOT_ROLLING_TRIAL_COHORT')
        ref=deployment['original_refs'][str(db)]
        with sqlite3.connect((self.root/ref['path']).as_uri()+'?mode=ro&immutable=1',uri=True)as copied:
            self.assertEqual(copied.execute('SELECT * FROM original_extra').fetchall(),[('WAL-only original',)])
            self.assertEqual(copied.execute('SELECT count(*) FROM trades').fetchone()[0],10)
        evidence=json.loads(kw['files']['evidence.json']);self.assertNotIn('evidence.json',evidence['forward_refs']['source_refs'])
        self.assertEqual(deployment['source_refs'],evidence['forward_refs']['source_refs']);self.assertEqual(set(meta['source_refs']),set(kw['files']))
        self.assertEqual(json.loads(kw['files']['config_fragment.json'])['timeframe'],'1m');self.assertIn(b'FROZEN_EXPORTS',kw['files']['strategy.py'])
        again=self.prepare();self.assertEqual(again['publish_kwargs'],kw,again)
        selected=next(iter(self.selection['models'].values()));path=Path(selected['export_path']);model=json.loads(path.read_bytes())
        model['coefficients'][0][0]+=.001;model.pop('export_sha256');model['export_sha256']=P.G.F.digest(model);path.write_text(json.dumps(model))
        changed=self.prepare();self.assertFalse(changed['reused']);self.assertNotEqual(changed['publish_kwargs']['package_id'],kw['package_id'])
        self.assertEqual((self.root/meta['source_refs']['strategy.py']['path']).read_bytes(),kw['files']['strategy.py'])
        self.assertEqual(P.E.read_plan(**changed['frozen_read_plan_inputs'])['state'],'READY_TEST_VALIDATION')
    def test_native_cycle_optional_adapter_calls_actual_unsigned_prepare_and_returns_JSON_only(self):
        import refresh_hub_status as IO
        inputs={k:str(v)if isinstance(v,Path)else v for k,v in self.f.args.items()}
        P.S.atomic(self.root/'config/forward_prepare.json',dict(analysis_path=str(self.analysis_path),eligibility_inputs=inputs,
            model_selection=self.selection,commission_observations=self.costs,package_version='TEST_FORWARD'))
        path=self.root/'config/forward_prepare.json';cfg=P.S.load(path);cfg['analysis_path']=str(self.f.root/'absent.json');P.S.atomic(path,cfg)
        self.assertEqual(IO.native_prepare_forward_paper(self.root)['state'],'NEEDS_EVIDENCE')
        cfg['analysis_path']=str(self.analysis_path);P.S.atomic(path,cfg)
        report=IO.native_prepare_forward_paper(self.root)
        self.assertEqual(report['state'],'PREPARED_UNSIGNED');self.assertEqual(set(report),{'state','missing','package_id','reused'})
        json.dumps(report);self.assertTrue(IO.native_prepare_forward_paper(self.root)['reused'])
        self.assertFalse((self.root/'outbox').exists())

    def test_unknown_selection_and_analysis_cannot_freeze(self):
        self.assertIn('explicit_model_selection_required',self.prepare(model_selection=None)['missing'])
        for state in('WAIT_SAMPLE','READY_TEST_VALIDATION'):
            self.f.write('analysis.json',dict(self.analysis,state=state));result=self.prepare()
            self.assertEqual(result['state'],'NEEDS_EVIDENCE');self.assertIsNone(result['publish_kwargs'])
        self.assertFalse((self.root/'freeze').exists())
    def test_stale_time_model_source_and_fee_projection_are_not_guessed(self):
        selected=copy.deepcopy(self.selection);selected['as_of']=stamp(13)
        self.assertIn('prepare_selection_identity_or_time',self.prepare(model_selection=selected)['missing'])
        self.assertIn('explicit_commission_projection_required',self.prepare(commission_observations=None)['missing'])
        path=Path(next(iter(self.selection['models'].values()))['native_paths']['model']);path.write_bytes(b'changed')
        self.assertIn('prepare_native_bytes_changed',self.prepare()['missing']);self.assertFalse((self.root/'freeze').exists())
    def test_changed_original_and_WAL_rows_reject_old_analysis(self):
        original=self.f.commission.read_bytes();self.f.commission.write_bytes(original+b' ')
        self.assertIn('prepare_analysis_source_changed',self.prepare()['missing']);self.f.commission.write_bytes(original)
        db=self.f.writers[P.E.ARMS[0]];db.execute('UPDATE trades SET close_profit_abs=2 WHERE id=1');db.commit()
        self.assertIn('prepare_db_changed',self.prepare()['missing']);self.assertFalse((self.root/'freeze').exists())
    def test_failed_stage_and_final_recheck_leave_same_origin_retryable(self):
        real=P.E.read_plan;directory=self.directory()
        for fail_at in(1,2):
            calls=[]
            def reject(**kwargs):
                calls.append(1)
                return dict(state='WAIT',missing=['INJECTED'],validation=None)if len(calls)==fail_at else real(**kwargs)
            with patch.object(P.E,'read_plan',side_effect=reject):failed=self.prepare()
            self.assertEqual(failed['state'],'NEEDS_EVIDENCE');self.assertFalse(directory.exists())
            self.assertEqual(list(directory.parent.glob('.prepare-*')),[])
        self.assertEqual(self.prepare()['state'],'PREPARED_UNSIGNED')
    def test_half_directory_and_truncated_frozen_file_or_marker_are_not_complete(self):
        directory=self.directory();directory.mkdir(parents=True);(directory/'strategy.py').write_bytes(b'partial')
        self.assertIn('prepare_incomplete_freeze_inspect_required',self.prepare()['missing']);shutil.rmtree(directory)
        self.assertEqual(self.prepare()['state'],'PREPARED_UNSIGNED')
        source=directory/'strategy.py';original=source.read_bytes();source.write_bytes(b'partial')
        self.assertIn('prepare_completed_file_changed',self.prepare()['missing']);source.write_bytes(original)
        (directory/'PREPARED.json').write_bytes(b'{')
        self.assertEqual(self.prepare()['state'],'NEEDS_EVIDENCE');self.assertIsNone(self.prepare()['publish_kwargs'])

    def test_forged_ready_still_uses_real_frozen_read_plan_and_no_resign_identity(self):
        db=self.f.writers[P.E.ARMS[0]];db.execute('DELETE FROM trades WHERE id=10');db.commit()
        latest=self.f.evaluate();actual=copy.deepcopy(self.analysis)
        changed={r['path']:r for r in latest['source_refs']if r.get('mutable')}
        actual['source_refs']=[changed.get(r['path'],r)for r in actual['source_refs']]
        self.f.write('analysis.json',actual);result=self.prepare()
        self.assertEqual(result['state'],'NEEDS_EVIDENCE');self.assertTrue(result['missing'][0].startswith('frozen_eligibility:'),result)
        self.assertFalse((self.root/'packages').exists());self.assertFalse((self.root/'outbox').exists())

    def test_fresh_analysis_cannot_replace_the_declared_risk_original(self):
        f=self.f
        expected=P.S.digest(f.risk.read_bytes())
        f.write('risk.json',dict(drawdown_fraction='.99'))
        newer=f.evaluate()
        self.assertEqual(newer['state'],'READONLY_ANALYSIS_READY')
        f.write('analysis.json',dict(newer,as_of=stamp(12)))
        self.assertEqual(self.prepare(eligibility_inputs=dict(f.args,risk_original_sha256=None))['missing'],
                         ['original_drawdown_policy_digest'])
        rejected=self.prepare(eligibility_inputs=dict(f.args,risk_original_sha256=expected))
        self.assertEqual(rejected['missing'],['original_drawdown_policy_changed'])
        self.assertFalse(self.directory().exists())
        self.assertFalse((self.root/'packages').exists())

    def test_previous_unsigned_marker_must_match_policy_but_signed_recovery_keeps_identity(self):
        first=self.prepare()
        self.assertEqual(first['state'],'PREPARED_UNSIGNED')
        original=P.S.digest(self.f.risk.read_bytes())
        wrong='b'*64
        kwargs=first['publish_kwargs']; marker=self.directory()/'PREPARED.json'
        selection=dict(package_id=kwargs['package_id'],checkpoint_id=kwargs['outbox_metadata']['checkpoint_id'],
                       prepared_sha256=P.S.file_hash(marker))
        accepted=P.resume_selected(self.root,selection,package_version='TEST_FORWARD',risk_original_sha256=original)
        self.assertEqual(accepted['publish_kwargs'],kwargs)
        with self.assertRaisesRegex(ValueError,'original_drawdown_policy_changed'):
            P.resume_selected(self.root,selection,package_version='TEST_FORWARD',risk_original_sha256=wrong)
        self.assertEqual(self.prepare(eligibility_inputs=dict(self.f.args,risk_original_sha256=wrong))['missing'],
                         ['original_drawdown_policy_changed'])
        self.assertEqual(P.S.file_hash(marker),selection['prepared_sha256'])
        (self.root/'packages'/kwargs['package_id']).mkdir(parents=True)
        result=P.resume_selected(self.root,selection,package_version='TEST_FORWARD',risk_original_sha256=wrong)
        self.assertEqual(result['state'],'PREPARED_SIGNED_RECOVERY')
        self.assertEqual(result['publish_kwargs'],kwargs)

    def test_empty_package_directory_can_only_attempt_recovery_in_the_ordinary_path(self):
        import pack_new
        import refresh_hub_status as IO
        from tests.test_frozen_package_publication import CountedKey
        first=self.prepare()
        package=self.root/'packages'/first['publish_kwargs']['package_id']
        package.mkdir(parents=True)
        key=CountedKey()
        P.S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01',
            public_key=IO.C.public_key_hex(key.public_key())))
        inputs={name:str(value) if isinstance(value,Path) else value for name,value in self.f.args.items()}
        inputs['risk_original_sha256']='b'*64
        P.S.atomic(self.root/'config/forward_prepare.json',dict(analysis_path=str(self.analysis_path),
            eligibility_inputs=inputs,model_selection=self.selection,commission_observations=self.costs,
            package_version='TEST_FORWARD'))
        with patch.object(pack_new,'publish_frozen',wraps=pack_new.publish_frozen) as publish:
            result=IO.native_prepare_forward_paper(self.root,signer=key)
        self.assertTrue(publish.call_args.kwargs['recover_only'])
        self.assertEqual(publish.call_args.kwargs['package_id'],package.name)
        self.assertEqual(result['state'],'NEEDS_EVIDENCE')
        self.assertEqual(key.calls,0)
        self.assertEqual(list(package.iterdir()),[])
        self.assertFalse((self.root/'outbox').exists())

    def test_model_config_and_absolute_age_do_not_reset_on_prepare_retry(self):
        first=self.prepare();self.assertEqual(first['state'],'PREPARED_UNSIGNED',first)
        marker=self.directory()/'PREPARED.json';before=marker.read_bytes()
        self.assertEqual(first['publish_kwargs']['not_after'],'2026-11-12T00:40:40Z')
        with patch.object(P.S,'now',return_value='2026-11-12T00:40:40Z'):
            expired=self.prepare()
        self.assertEqual(expired['state'],'EXPIRED_UNSIGNED');self.assertIsNone(expired['publish_kwargs'])
        self.assertEqual(marker.read_bytes(),before);self.assertFalse((self.root/'outbox').exists())
        chosen=next(iter(self.selection['models'].values()));config=Path(chosen['configuration_path'])
        value=json.loads(config.read_bytes());value['freqai']['expiration_hours']=30;config.write_text(json.dumps(value))
        self.assertIn('prepare_model_configuration_changed',self.prepare()['missing'])

    def test_native_registry_renews_checkpoint_not_latest_directory_and_retry_deduplicates(self):
        registry={};source_root=self.f.root/'paper-source'
        for pair,chosen in self.selection['models'].items():
            old_folder=Path(chosen['export_path']).parent
            folder=self.f.root/'models/TEST_EXPLICIT'/old_folder.name;shutil.copytree(old_folder,folder)
            model=json.loads(Path(chosen['export_path']).read_bytes())
            (folder/(model['model_version']+'_qf_affine_export.json')).write_text(json.dumps(model))
            registry[pair]=dict(data_path=str(folder),model_filename=model['model_version'],trained_timestamp=model['trained_timestamp'])
            for name,path in chosen['source_paths'].items():
                target=source_root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(Path(path).read_bytes())
        registry_path=self.f.write('native_registry.json',registry)
        selection=dict(registry_path=str(registry_path),source_root=str(source_root),pairs=list(registry),
            configuration_path=next(iter(self.selection['models'].values()))['configuration_path'])
        legacy=self.root/'freeze/forward'/P.E.ORIGIN;legacy.mkdir(parents=True)
        (legacy/'PREPARED.json').write_bytes(b'ORIGINAL_R178_FREEZE')
        render=P.G.render
        def registry_changed(*args,**kwargs):
            source=render(*args,**kwargs);registry_path.write_bytes(registry_path.read_bytes()+b' ');return source
        with patch.object(P.G,'render',side_effect=registry_changed):
            changed=self.prepare(model_selection=selection)
        self.assertIn('prepare_original_changed',changed['missing'])
        first=self.prepare(model_selection=selection)
        self.assertEqual(first['state'],'PREPARED_UNSIGNED',first)
        self.assertEqual(list(legacy.iterdir()),[legacy/'PREPARED.json'])
        self.assertEqual((legacy/'PREPARED.json').read_bytes(),b'ORIGINAL_R178_FREEZE')
        # A directory with a greater timestamp is not the actual loaded selection.
        unused=self.f.root/'sub-train-UNSELECTED_9999999999';unused.mkdir()
        self.assertTrue(self.prepare(model_selection=selection)['reused'])
        pair=next(iter(registry));chosen=registry[pair];folder=Path(chosen['data_path'])
        old=folder/(chosen['model_filename']+'_qf_affine_export.json');model=json.loads(old.read_bytes())
        model['trained_timestamp']+=1;model['model_version']='test_'+str(model['trained_timestamp'])
        model.pop('export_sha256');model['export_sha256']=P.G.F.digest(model)
        (folder/(model['model_version']+'_qf_affine_export.json')).write_text(json.dumps(model))
        registry[pair].update(model_filename=model['model_version'],trained_timestamp=model['trained_timestamp']);self.f.write('native_registry.json',registry)
        new=self.prepare(model_selection=selection)
        self.assertEqual(new['state'],'PREPARED_UNSIGNED',new)
        self.assertNotEqual(new['publish_kwargs']['package_id'],first['publish_kwargs']['package_id'])
        self.assertTrue(self.prepare(model_selection=selection)['reused'])
        # The original freeze and future signing identity are untouched by renewal.
        self.assertTrue((self.root/first['publish_kwargs']['outbox_metadata']['deployment_ref']['path']).exists())
        self.assertFalse((self.root/'outbox').exists())
        model['trained_timestamp']=int(P.E._time(self.analysis['as_of']).timestamp())+60
        model['model_version']='test_'+str(model['trained_timestamp']);model.pop('export_sha256');model['export_sha256']=P.G.F.digest(model)
        (folder/(model['model_version']+'_qf_affine_export.json')).write_text(json.dumps(model))
        registry[pair].update(model_filename=model['model_version'],trained_timestamp=model['trained_timestamp']);self.f.write('native_registry.json',registry)
        self.assertIn('prepare_checkpoint_identity',self.prepare(model_selection=selection)['missing'])

    def test_existing_native_cycle_publishes_once_and_reader_accepts_checkpoint(self):
        import refresh_hub_status as IO
        from tests.test_frozen_package_publication import CountedKey
        key=CountedKey();P.S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='research-01',
            public_key=IO.C.public_key_hex(key.public_key())))
        inputs={k:str(v)if isinstance(v,Path)else v for k,v in self.f.args.items()}
        P.S.atomic(self.root/'config/forward_prepare.json',dict(analysis_path=str(self.analysis_path),eligibility_inputs=inputs,
            model_selection=self.selection,commission_observations=self.costs,package_version='TEST_FORWARD'))
        from datetime import datetime
        import pack_new
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):return P.E._time(stamp(12))
        with patch.object(pack_new,'datetime',Clock):
            first=IO.native_prepare_forward_paper(self.root,signer=key)
            again=IO.native_prepare_forward_paper(self.root,signer=key)
        self.assertEqual(first['state'],'FORWARD_PACKAGE_QUEUED',first);self.assertEqual(first['package_id'],again['package_id'])
        self.assertEqual(key.calls,1)
        rows=IO._native_package_rows(self.root);self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][3]['expires_at'],'2026-11-12T00:40:40Z')
        row_path,row=rows[0][:2];row.pop('not_after');P.S.atomic(row_path,row)
        with self.assertRaisesRegex(ValueError,'native_forward_package_checkpoint_binding'):
            IO._native_package_rows(self.root)

    def ft11_config(self, stamp=stamp, *, check_rejections=False):
        f = self.f
        experiment, baseline = 'FT11_FORWARD', 'FT11_BASELINE'
        original = dict(f.rows[0]['result'], experiment_id=experiment, at=stamp(-1))
        original['promotion'] = dict(original['promotion'], drawdown_policy_sha256=P.S.file_hash(f.risk))
        origin = f.row(experiment, original, core=True)['record_id']
        control = f.row(baseline, dict(f.rows[1]['result'], parent_experiment=experiment))
        method = dict(registered_at=stamp(-.5), start=stamp(0), end=stamp(14*24*60-1),
                      native_engine='2026.11')
        comparison = f.row(baseline, dict(control['result'], prospective_comparison=method),
                           parent=control['record_id'])
        identity = dict(experiment_id=experiment, origin_trial_record_id=origin,
                        baseline_experiment_id=baseline)
        ledger = f.root/'ft11.jsonl'
        ledger.write_text(''.join(json.dumps(row)+'\n' for row in f.rows))
        registration = f.write('ft11_registration.json', dict(
            original_ledger_record=comparison, record_id=comparison['record_id'], method=method))
        inputs = dict(f.args, ledger_path=ledger, registration_path=registration, registration_identity=identity)
        bindings = dict(registration_record_id=comparison['record_id'], native_engine='2026.11')
        f.write(f.start.name, dict(f.snapshot(0), **bindings))
        f.write(f.end.name, dict(f.snapshot(12), **bindings))
        f.write(f.public.name, dict(json.loads(f.public.read_bytes()), **bindings))
        f.write(f.history.name, dict(observations=[dict(f.snapshot(i), **bindings) for i in range(13)]))
        self.enterContext(patch.object(P.E, 'R160_COMPARISON_END', P.E._time(stamp(-2))))
        if check_rejections:
            self.assertEqual(P.E.read_plan(**inputs)['missing'], ['forward_capture_writer_missing'])
        for arm, db in f.writers.items():
            db.execute('CREATE TABLE "KeyValueStore"(key TEXT, string_value TEXT)')
            db.execute('INSERT INTO "KeyValueStore" VALUES(?,?)', (P.E.FORWARD_CAPTURE_WRITER_KEY,
                       P.E.forward_capture_writer(comparison['record_id'], arm)))
            db.commit()
        if check_rejections:
            model_db = f.writers[P.E.ARMS[0]]
            model_db.execute('UPDATE "KeyValueStore" SET string_value=?',
                             (P.E.forward_capture_writer(comparison['record_id'], P.E.ARMS[1]),))
            model_db.commit()
            self.assertEqual(P.E.read_plan(**inputs)['missing'], ['forward_capture_writer_changed'])
            model_db.execute('UPDATE "KeyValueStore" SET string_value=?',
                             (P.E.forward_capture_writer(comparison['record_id'], P.E.ARMS[0]),))
            model_db.commit()
            with patch.dict(sys.modules, freqtrade=SimpleNamespace(__version__='2026.10')):
                self.assertEqual(P.E.read_plan(**inputs)['missing'], ['forward_capture_reader_engine'])
        try:
            from freqtrade import __version__
        except ImportError:
            __version__ = None
        if __version__ != '2026.11':
            self.enterContext(patch.dict(sys.modules, freqtrade=SimpleNamespace(__version__='2026.11')))
        if check_rejections:
            wrong_end = f.write('ft10_end.json', dict(f.snapshot(12), **dict(bindings, native_engine='2026.10')))
            self.assertEqual(P.E.read_plan(**dict(inputs, end_path=wrong_end))['missing'],
                             ['forward_capture_engine_binding'])
        analysis = P.E.read_plan(**inputs)
        self.assertEqual(analysis['state'], 'READONLY_ANALYSIS_READY', analysis)
        self.assertEqual(analysis['paper_engine'], dict(capture='2026.11', reader_sdk='2026.11'))
        path = f.write('ft11_analysis.json', dict(analysis, as_of=stamp(12)))
        selection = dict(self.selection, experiment_id=experiment, origin_trial_record_id=origin)
        if check_rejections:
            self.assertEqual(self.prepare(analysis_path=path, eligibility_inputs=inputs,
                model_selection=selection)['missing'], ['prepare_paper_engine_analysis'])
        return dict(analysis_path=str(path), eligibility_inputs={k:str(v) if isinstance(v,Path) else v
                    for k,v in inputs.items()}, model_selection=selection, commission_observations=self.costs,
                    package_version='TEST_FORWARD', paper_engine='2026.11')

    def test_ft11_new_signing_requires_the_exact_selected_shadow_on_every_branch(self):
        from datetime import datetime
        import pack_new
        import refresh_hub_status as IO
        from tests.test_frozen_package_publication import CountedKey

        key = CountedKey()
        public = IO.C.public_key_hex(key.public_key())
        P.S.atomic(self.root/'handoff/HANDOFF.json', dict(producer_id='research-01', public_key=public))
        cfg = self.ft11_config()
        path = self.root/'config/forward_prepare.json'

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return P.E._time(stamp(12))

        with patch.object(IO,'datetime',Clock), patch.object(pack_new,'datetime',Clock), \
                patch.object(IO,'_native_shadow_ready',return_value=None):
            P.S.atomic(path, cfg)
            refused = IO.native_prepare_forward_paper(self.root, signer=key)
            self.assertEqual(refused['missing'], ['native_forward_ft11_root_shadow_required'], refused)
            self.assertEqual(key.calls, 0)
            self.assertFalse((self.root/'packages'/refused['package_id']).exists())
            self.assertFalse((self.root/'outbox'/(refused['package_id']+'.queued')).exists())

            cfg = dict(cfg, paper_shadow={'selection_id':'f'*64}, paper_shadow_rollover=False)
            P.S.atomic(path, cfg)
            waiting = IO.native_prepare_forward_paper(self.root, signer=key)
            self.assertEqual(waiting['state'], 'FORWARD_PACKAGE_WAIT_SHADOW', waiting)
            original = self.root/'freeze/forward_signing'/(waiting['package_id']+'.json')
            pending = original.read_bytes()
            for row in cfg['commission_observations'].values():
                for side in ('long','short'):
                    row['60'][side]['entry_fee_rate'] = .0002
            P.S.atomic(path, cfg)
            other = IO.native_prepare_forward_paper(self.root, signer=key)
            self.assertEqual(other['paper_selection']['package_id'], waiting['package_id'])
            self.assertNotEqual(other['package_id'], waiting['package_id'], other)
            self.assertEqual(other['missing'], ['native_forward_ft11_root_shadow_required'], other)
            self.assertEqual(original.read_bytes(), pending)
            self.assertFalse((self.root/'packages'/other['package_id']).exists())
            self.assertFalse((self.root/'outbox'/(other['package_id']+'.queued')).exists())
            self.assertEqual(key.calls, 0)

    def test_expired_ft11_signed_before_outbox_looks_up_original_before_rotation(self):
        self._check_expired_ft11_receipt(received=False)

    def test_expired_ft11_signed_before_outbox_recovers_existing_receipt(self):
        self._check_expired_ft11_receipt(received=True)

    def _check_expired_ft11_receipt(self, *, received):
        import io
        import urllib.error
        from datetime import datetime
        from executor.account_native_client import paper_run_id
        import consume_feedback
        import pack_new
        import refresh_hub_status as IO
        from tests.test_frozen_package_publication import CountedKey

        key = CountedKey()
        public = IO.C.public_key_hex(key.public_key())
        P.S.atomic(self.root/'handoff/HANDOFF.json', dict(producer_id='research-01',public_key=public))
        cfg = self.ft11_config()
        path = self.root/'config/forward_prepare.json'
        P.S.atomic(path, dict(cfg, paper_shadow={'selection_id':'f'*64}))
        when = P.E._time(stamp(12))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return when

        def publish():
            return IO.native_prepare_forward_paper(self.root, signer=key)

        with patch.object(IO,'datetime',Clock), patch.object(pack_new,'datetime',Clock), \
                patch.object(P.S,'now',side_effect=lambda:when.isoformat()):
            with patch.object(IO,'_native_shadow_ready',return_value=None):
                waiting = publish()
            self.assertEqual(waiting['state'],'FORWARD_PACKAGE_WAIT_SHADOW')
            package = waiting['package_id']
            outbox = self.root/'outbox'/(package+'.queued')
            signing = self.root/'freeze/forward_signing'/(package+'.json')
            original = P.S.load(signing)
            digest = P.S.digest(P.S.canonical(original['unsigned_manifest']))
            arm = dict(run_id=paper_run_id(digest,'2026.11'),public_config_sha256='a'*64)
            with (patch.object(consume_feedback,'freeze_forward_package_replay',side_effect=OSError('interrupted before replay')),
                    patch.object(IO,'_native_shadow_ready',return_value=arm)):
                self.assertEqual(publish()['state'],'NEEDS_EVIDENCE')
            manifest = self.root/'packages'/package/'manifest.json'
            signed = manifest.read_bytes()
            self.assertFalse(outbox.exists())
            registration = consume_feedback._bar_rule_path(self.root,digest)
            self.assertFalse(registration.exists())
            original_signing = signing.read_bytes()
            mixed = dict(arm,run_id=paper_run_id(digest,'2026.10'))
            P.S.atomic_bytes(signing,P.S.canonical(dict(P.S.load(signing),shadow_arm=mixed)))
            self.assertEqual(publish()['missing'],['native_paper_shadow_recovery_run_changed'])
            self.assertFalse(registration.exists())
            self.assertFalse(outbox.exists())
            P.S.atomic_bytes(signing,original_signing)
            when = P.E._time(json.loads(signed)['expires_at'])
            with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('already signed')):
                self.assertEqual(publish()['state'],'FORWARD_PACKAGE_EXPIRED_EXISTING_RECEIPT')
            row = P.S.load(outbox)
            self.assertEqual((row['status'],row['attempts'],row['native_package_state']),
                             ('UNKNOWN',0,'UNKNOWN_HOLD_RECEIPT_LOOKUP'))
            self.assertEqual(key.calls,1)

            def no_post():
                self.fail('expired archive cannot be posted')

            IO.native_upload_h9_package(self.root,opener_factory=no_post)
            self.assertEqual(P.S.load(outbox),row)
            calls = []

            class Endpoint:
                def open(self,request,timeout):
                    calls.append((request.get_method(),request.full_url))
                    if received:
                        body = io.BytesIO(P.S.canonical(dict(receipt_id='package-'+digest,manifest_sha256=digest,
                            status='VERIFIED',reason='awaiting_isolated_dryrun',checks={},duplicate=True)))
                        body.status = 200
                        return body
                    body = io.BytesIO(b'{"detail":"research_package_not_received"}')
                    raise urllib.error.HTTPError(request.full_url,404,'absent',{},body)

            reconciled = IO.native_reconcile_packages(self.root,signer=key,opener_factory=Endpoint)
            self.assertEqual(reconciled['queries'],1,reconciled)
            self.assertEqual(calls,[('GET',IO.HUB+'/api/research/package_receipt/research-01/'+digest)])
            if received:
                confirmed = P.S.load(outbox)
                self.assertEqual(confirmed['native_confirmation'],'SIGNED_RECEIPT_GET')
                self.assertEqual(confirmed['receipt']['receipt_id'],'package-'+digest)
                IO.native_upload_h9_package(self.root,opener_factory=no_post)
                self.assertEqual(P.S.load(outbox),confirmed)
            else:
                self.assertEqual(IO.native_upload_h9_package(self.root,opener_factory=no_post)['state'],'PACKAGE_EXPIRED_NO_RESIGN')
                self.assertEqual(P.S.load(outbox)['native_package_state'],'EXPIRED_ABSENT_NO_RESIGN')
            state = 'FORWARD_PACKAGE_VERIFIED' if received else 'FORWARD_PACKAGE_EXPIRED_NO_RESIGN'
            replay_original, receipt_original = registration.read_bytes(), outbox.read_bytes()
            for rollover in (False, True):
                P.S.atomic(path, dict(P.S.load(path), paper_shadow_rollover=rollover))
                reported = publish()
                self.assertEqual((reported['package_id'], reported['state'], reported['missing']),
                                 (package, state, []))
                self.assertEqual((registration.read_bytes(),outbox.read_bytes()),(replay_original,receipt_original))
            self.assertEqual(key.calls,2)  # Original manifest once and its authenticated GET once.
            self.assertEqual(manifest.read_bytes(),signed)

    def test_ft11_captures_keep_the_engine_through_test_publication_and_intake(self):
        from datetime import datetime
        import pack_new
        import refresh_hub_status as IO
        from executor import intake_v1 as intake
        from tests.test_frozen_package_publication import CountedKey

        key = CountedKey()
        public = IO.C.public_key_hex(key.public_key())
        P.S.atomic(self.root/'handoff/HANDOFF.json', dict(producer_id='research-01', public_key=public))
        selection_id = 'f'*64
        cfg = self.ft11_config(check_rejections=True)
        P.S.atomic(self.root/'config/forward_prepare.json', dict(cfg, paper_shadow={'selection_id':selection_id}))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return P.E._time(stamp(12))

        with patch.object(IO,'datetime',Clock), patch.object(pack_new,'datetime',Clock):
            waiting = IO.native_prepare_forward_paper(self.root, signer=key)
            self.assertEqual(waiting['state'], 'FORWARD_PACKAGE_WAIT_SHADOW', waiting)
            self.assertEqual(waiting['missing'], ['independent_pre_sign_paper_arm'])
            self.assertEqual(key.calls, 0)
            self.assertFalse((self.root/'packages'/waiting['package_id']).exists())
            refused = IO.native_prepare_forward_paper(self.root, signer=key,
                shadow_provider=lambda *args: self.fail('unexpected provider'))
            self.assertEqual(refused['missing'], ['native_forward_ft11_root_shadow_required'])
            selection = P.S.load(self.root/'state/native_paper_selections'/(selection_id+'.json'))
            original = P.S.load(self.root/'freeze/forward_signing'/(waiting['package_id']+'.json'))
            manifest = P.S.canonical(original['unsigned_manifest'])
            digest = P.S.digest(manifest)
            from executor.account_native_client import paper_run_id
            arm = dict(run_id=paper_run_id(digest,'2026.11'), public_config_sha256='a'*64)
            with patch.object(IO,'_native_shadow_ready',return_value=arm) as ready:
                first = IO.native_prepare_forward_paper(self.root, signer=key)
                ready.assert_called_once_with(manifest,digest,selection['prepared_sha256'],paper_engine='2026.11')
            with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('duplicate signing')):
                again = IO.native_prepare_forward_paper(self.root, signer=key)
        self.assertEqual(first['state'], 'FORWARD_PACKAGE_QUEUED', first)
        self.assertEqual(again['package_id'], first['package_id'])
        self.assertEqual(key.calls, 1)
        signing = self.root/'freeze/forward_signing'/(first['package_id']+'.json')
        self.assertEqual(P.S.load(signing)['shadow_arm'],arm)
        with patch.object(IO,'datetime',Clock), patch.object(pack_new,'datetime',Clock), \
                patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('recovery reads original arm')):
            P.S.atomic(self.root/'config/forward_prepare.json', cfg)
            reopened = IO.native_prepare_forward_paper(self.root, signer=key)
            self.assertEqual(reopened['state'], 'FORWARD_PACKAGE_QUEUED', reopened)
            self.assertEqual(reopened['package_id'], first['package_id'])
            saved = signing.read_bytes()
            signing.unlink()
            blocked = IO.native_prepare_forward_paper(self.root, signer=key)
            self.assertEqual(blocked['state'], 'NEEDS_EVIDENCE', blocked)
            self.assertEqual(key.calls, 1)
            P.S.exclusive(signing, saved)
        [(outbox, row, archive, manifest)] = IO._native_package_rows(self.root)
        raw = archive.read_bytes()
        _, files = intake.unpack(raw)
        evidence = json.loads(files['evidence.json'])
        self.assertEqual((evidence['freqtrade_version'], evidence['decision']), ('2026.11', 'TEST'))
        self.assertEqual(evidence['formal_qualification'], 'NOT_GRANTED')
        validate = intake.validate_manifest
        with patch.object(intake, 'validate_manifest', side_effect=lambda m: validate(m, now=Clock.now())):
            store = intake.Intake(self.f.root/'ft11-isolated-intake')
            store.register('research-01', public, manifest, trusted_receipt_sha256='1'*64, receiver='Main')
            receipt = store.package(raw)
            self.assertEqual(receipt['status'], 'VERIFIED')
            self.assertFalse(receipt['checks']['profitability_accepted'])
            self.assertEqual(store.package(raw), dict(receipt, duplicate=True))


if __name__=='__main__':unittest.main()
