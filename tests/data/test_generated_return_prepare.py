"""Generated returns must match the existing native ledger before signing."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO/'core/producer')]
import refresh_hub_status as H
import supply_core as S
from producer import generated_return_probe as rule
from producer.forward_paper_eligibility import PROBE_KIND


class GeneratedReturnPrepare(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        row = dict(experiment_id='test-rule', record_id='a'*64)
        path = self.root/'test-row.json'
        raw = json.dumps(row).encode()
        path.write_bytes(raw)
        self.ledger = self.root/'records/qfthin_research.jsonl'
        S.append_once(self.ledger, row, 'record_id', row['record_id'])
        self.inputs = dict(
            strategy_class=rule.STRATEGY_CLASS, package_version='TEST',
            eligibility_inputs={'ledger_path': str(self.ledger)},
            execution_probe=dict(experiment_id=row['experiment_id'], origin_trial_record_id=row['record_id'],
                                 purpose=PROBE_KIND, source='TEST_ONLY'),
            generated_return_selection=dict(family='GENERATED_PAST_RETURN_1H', prereg_path=str(path),
                                            prereg_sha256=S.digest(raw), paper_root=str(self.root)))

    def assert_rejected_before_signing(self, reason):
        S.atomic(self.root/'config/forward_prepare.json', self.inputs)
        with patch('pack_new.publish_frozen', side_effect=AssertionError('unexpected sign')) as publish:
            result = H.native_prepare_forward_paper(self.root, signer=object())
        self.assertEqual(result['state'], 'NEEDS_EVIDENCE')
        self.assertEqual(result['missing'], [reason])
        self.assertIsNone(result['package_id'])
        publish.assert_not_called()
        self.assertFalse((self.root/'packages').exists())
        self.assertFalse((self.root/'outbox').exists())

    def test_fee_expired_unsigned_replacement_keeps_one_original_and_resumes_after_restart(self):
        from generated_return_package import _unsigned_replacement
        from producer.contract_v1 import IDENTIFIER

        checkpoint = '1'*64
        registration = {'sha256':'2'*64}
        producer, version = 'research-01', 'cost-probe'
        package = producer+'-forward-'+checkpoint[:32]
        directory = self.root/'freeze'/'forward'/('return-'+checkpoint)
        marker = directory/'PREPARED.json'
        deadline = '2026-12-04T05:20:14Z'
        deploy = dict(checkpoint_id=checkpoint, prereg_ref=registration,
                      freqtrade_version='2026.11', execution_commission_read={'mode':'ROOT_REGISTERED_PROBE_V1'},
                      signing_fee_valid_until=deadline, prepared_at='2026-12-04T05:14:20Z',
                      not_after='2026-12-05T05:20:14Z')
        meta = dict(checkpoint_id=checkpoint, prereg_ref=registration, deployment_ref='deployment', validation_ref='validation')
        body = dict(schema_version=1, publish_kwargs=dict(package_id=package, producer_id=producer,
                    package_version=version, outbox_metadata=meta))
        S.atomic(marker, dict(body, body_sha256=S.digest(body)))
        before = marker.read_bytes()
        receipt = directory/'UNSIGNED_REPLACEMENT.json'
        inputs = dict(prereg_sha256=registration['sha256'], policy_status_ref='new-status')

        def original(ref):
            return S.canonical(deploy) if ref == 'deployment' else b'{}'

        def read(allowed=True):
            return _unsigned_replacement(self.root, directory, checkpoint, version, producer, inputs, original,
                                         allow_replacement=allowed)

        with patch.object(S, 'now', return_value='2026-12-04T05:20:13Z') as clock, \
             patch('generated_return_package.verify_financial_evidence') as verify, \
             patch('generated_return_package.status_original') as status:
            self.assertEqual(read(), (None, False))
            clock.return_value = deadline
            self.assertEqual(read(allowed=False), (None, False))
            self.assertEqual(read(), (None, True))
            inputs['execution_fee_quote'] = dict(valid_until=deadline, source_ref='new-fee', sha256='3'*64)
            self.assertEqual(read(), (None, False))
            inputs['execution_fee_quote']['valid_until'] = '2026-12-04T05:28:05Z'
            unknown = self.root/'freeze'/'forward_signing'/(package+'.json')
            S.atomic(unknown, {'unsigned_manifest':{}, 'shadow_arm':None})
            self.assertEqual(read(), (None, False))
            self.assertFalse(receipt.exists())
            unknown.unlink()
            status.side_effect = ValueError('bad authenticated status')
            with self.assertRaisesRegex(ValueError,'bad authenticated status'):
                read()
            self.assertFalse(receipt.exists())
            status.side_effect = None
            replacement, needs_quote = read()
            self.assertFalse(needs_quote)
            self.assertNotEqual(replacement['next_version'], version)
            self.assertRegex(replacement['next_version'], IDENTIFIER)
            self.assertEqual(replacement['prepared_sha256'], S.digest(before))
            self.assertEqual(S.load(receipt), replacement)
            inputs.pop('execution_fee_quote')
            clock.return_value = '2026-12-05T05:20:14Z'
            self.assertEqual(read(), (replacement, False))
            self.assertEqual(marker.read_bytes(), before)
            self.assertEqual(verify.call_count, 2)
            self.assertEqual(status.call_count, 2)
            S.atomic(unknown, {'unsigned_manifest':{}, 'shadow_arm':None})
            with self.assertRaisesRegex(ValueError, 'return_prepare_original_delivery_inspect'):
                read()

            unknown.unlink()
            version = replacement['next_version']
            checkpoint = '4'*64
            package = producer+'-forward-'+checkpoint[:32]
            directory = self.root/'freeze'/'forward'/('return-'+checkpoint)
            body['publish_kwargs'].update(package_id=package, package_version=version)
            body['publish_kwargs']['outbox_metadata']['checkpoint_id'] = checkpoint
            deploy.update(checkpoint_id=checkpoint, signing_fee_valid_until='2026-12-04T05:28:05Z')
            S.atomic(directory/'PREPARED.json', dict(body, body_sha256=S.digest(body)))
            clock.return_value = deploy['signing_fee_valid_until']
            inputs['execution_fee_quote'] = dict(valid_until='2026-12-04T05:35:00Z', source_ref='newer-fee', sha256='4'*64)
            second, waiting = read()
            self.assertFalse(waiting)
            self.assertNotEqual(second['next_version'], version)
            self.assertEqual(len(second['next_version']), len(version))
            self.assertRegex(second['next_version'], IDENTIFIER)

    def test_replacement_takes_over_a_selection_written_before_the_signing_request(self):
        from hashlib import sha256

        prereg, origin = '1'*64, '2'*64
        old, middle, new = '3'*64, '4'*64, '5'*64
        producer = 'research-01'
        old_version, middle_version, new_version = 'initial', 'replaced-once', 'replaced-twice'

        def prepared(checkpoint, version):
            folder = self.root/'freeze'/'forward'/('return-'+checkpoint)
            deploy = folder/'deployment.json'
            marker = folder/'PREPARED.json'
            S.atomic(deploy, {'checkpoint_id':checkpoint})
            meta = dict(checkpoint_id=checkpoint, origin_trial_record_id=origin,
                        prereg_ref=dict(sha256=prereg), deployment_ref=dict(path=str(deploy.relative_to(self.root)),
                        sha256=sha256(deploy.read_bytes()).hexdigest()))
            kw = dict(package_id=producer+'-forward-'+checkpoint[:32], producer_id=producer,
                      package_version=version, outbox_metadata=meta)
            body = dict(publish_kwargs=kw)
            S.atomic(marker, dict(body, body_sha256=S.digest(body)))
            return folder, marker, dict(publish_kwargs=kw)

        folder, marker, older = prepared(old, old_version)
        mid_folder, mid_marker, mid = prepared(middle, middle_version)
        _, later, newer = prepared(new, new_version)
        older_pin = H._fixed_return_paper_selection(self.root, older, prereg, signed=False)
        old_package = older['publish_kwargs']['package_id']
        mid_package = mid['publish_kwargs']['package_id']
        replacement = dict(package_id=old_package, checkpoint_id=old, original_version=old_version, next_version=middle_version,
                           prepared_sha256=sha256(marker.read_bytes()).hexdigest())
        next_step = dict(package_id=mid_package, checkpoint_id=middle, original_version=middle_version, next_version=new_version,
                         prepared_sha256=sha256(mid_marker.read_bytes()).hexdigest())
        newer['unsigned_replacements'] = [replacement, next_step]
        S.atomic(folder/'UNSIGNED_REPLACEMENT.json', replacement)
        S.atomic(mid_folder/'UNSIGNED_REPLACEMENT.json', next_step)
        unknown = self.root/'outbox'/(mid_package+'.queued')
        S.atomic(unknown, {'original':'unknown'})
        with self.assertRaisesRegex(ValueError, 'return_prepare_original_delivery_inspect'):
            H._fixed_return_paper_selection(self.root, newer, prereg, signed=False)
        unknown.unlink()
        pin = H._fixed_return_paper_selection(self.root, newer, prereg, signed=False)
        self.assertEqual(pin, sha256(later.read_bytes()).hexdigest())
        path = self.root/'state'/'native_paper_selections'
        self.assertEqual(S.load(path/(prereg+'.'+old+'.json'))['prepared_sha256'], older_pin)
        self.assertEqual(S.load(path/(prereg+'.json'))['checkpoint_id'], new)
        self.assertEqual(H._fixed_return_paper_selection(self.root, newer, prereg, signed=False), pin)

    def test_live_original_requires_ft11_frozen_launch_and_independent_policy(self):
        base=dict(self.inputs['eligibility_inputs'],risk_path='/registered-return/account',
                  risk_original_sha256='9'*64,registered_probe_plan_ref={},risk_scope_proof={},
                  paper_log_source='ROOT_ORIGINAL_CONTAINER_V1',paper_bound_originals={'start':{},'initial':{}})
        self.inputs['eligibility_inputs']=base
        self.assert_rejected_before_signing('return_prepare_paper_source_contract')
        self.inputs['paper_engine']='2026.11'
        self.inputs['eligibility_inputs']=dict(base,paper_bound_originals=dict(start={},initial={},log={},observation={}))
        self.assert_rejected_before_signing('return_prepare_paper_source_contract')
        self.inputs['eligibility_inputs']=dict(base, paper_log_source='arbitrary')
        self.assert_rejected_before_signing('return_prepare_paper_source_contract')
        self.inputs['eligibility_inputs']=dict(base)
        del self.inputs['eligibility_inputs']['risk_scope_proof']
        self.assert_rejected_before_signing('return_prepare_paper_source_contract')

    def test_ft11_request_cannot_repurpose_an_unmarked_registration(self):
        import forward_paper_prepare as prepare
        self.inputs['paper_engine'] = '2026.11'
        with patch.object(prepare,'prepare_generated_return_inputs',wraps=prepare.prepare_generated_return_inputs) as lookup:
            self.assert_rejected_before_signing('prepare_return_registered_engine')
        lookup.assert_called_once()

    def test_ft11_unsigned_waits_for_root_arm_and_recovers_only_the_original_unknown_delivery(self):
        from executor.account_native_client import paper_run_id
        from tests.test_frozen_package_publication import CountedKey
        from datetime import datetime, timedelta, timezone
        from contextlib import ExitStack
        key = CountedKey()
        S.atomic(self.root/'handoff/HANDOFF.json', dict(producer_id='research-01',public_key=H.C.public_key_hex(key.public_key())))
        S.atomic(self.root/'config/forward_prepare.json', dict(self.inputs, paper_engine='2026.11'))
        checkpoint = 'b'*64
        directory = self.root/('freeze/forward/return-'+checkpoint)
        deploy = directory/'deployment.json'
        replay_ref = {'path':'fixture','sha256':'d'*64}
        S.atomic(deploy,{'generated_return_replay_ref':replay_ref})
        fields = {'config_fragment.json': S.canonical({'pairs':['BNB','BTC','ETH','SOL']}),
                  'strategy.py': b'fixture', 'params.json': b'{}', 'evidence.json': b'{}'}
        package = 'research-01-forward-'+checkpoint[:32]
        expiry = (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        kw = dict(package_id=package, producer_id='research-01', files=fields,
                  strategy_class=rule.STRATEGY_CLASS, package_version='test',not_after=expiry,
                  outbox_metadata=dict(kind='NATIVE_FORWARD_PAPER_TEST_PACKAGE',not_after=expiry,checkpoint_id=checkpoint, origin_trial_record_id='a'*64,
                      prereg_ref={'sha256':self.inputs['generated_return_selection']['prereg_sha256']},
                      deployment_ref={'path':str(deploy.relative_to(self.root)), 'sha256':S.file_hash(deploy)},
                      source_refs={k:{'bytes':len(v),'sha256':S.digest(v)} for k,v in fields.items()}))
        body = dict(schema_version=1,publish_kwargs={k:v for k,v in kw.items() if k!='files'})
        S.atomic(directory/'PREPARED.json',dict(body,body_sha256=S.digest(body)))
        prepared = dict(state='PREPARED_UNSIGNED',missing=[],publish_kwargs=kw)
        def tick():
            return H.native_prepare_forward_paper(self.root,signer=key)
        delivery = self.root/'outbox'/(package+'.queued')
        with ExitStack() as ctx:
            prepare_fn = ctx.enter_context(patch('forward_paper_prepare.prepare',return_value=prepared))
            ready = ctx.enter_context(patch.object(H,'_native_shadow_ready',return_value=None))
            import consume_feedback as feedback
            import generated_return_replay as replay
            ctx.enter_context(patch.object(replay, 'fields', return_value=dict(engine='2026.11', rule=replay.KIND,
                sampling={'end':expiry}, generated_return_replay_ref=replay_ref, comparison_scope='SINGLE_SHARED_PAPER')))
            ctx.enter_context(patch.object(feedback,'transport_cursor',return_value={'fetch_cursor':7}))
            self.assertEqual(tick()['state'],'FORWARD_PACKAGE_WAIT_SHADOW')
            pending = self.root/'freeze/forward_signing'/(package+'.json')
            selection_id = self.inputs['generated_return_selection']['prereg_sha256']
            selected_path = self.root/'state/native_paper_selections'/(selection_id+'.json')
            selected = S.load(selected_path)
            self.assertEqual(selected, dict(selection_id=selection_id, checkpoint_id=checkpoint,
                             origin_trial_record_id='a'*64, package_id=package,
                             prepared_sha256=S.file_hash(directory/'PREPARED.json')))
            from generated_return_package import _require_absent_delivery
            with self.assertRaisesRegex(ValueError,'return_prepare_original_delivery_inspect'):
                _require_absent_delivery(self.root,package)
            _require_absent_delivery(self.root,package,pending_checkpoint=directory/'PREPARED.json')
            S.atomic(selected_path,dict(selected,checkpoint_id='e'*64))
            self.assertEqual(tick()['missing'], ['return_prepare_root_selection_changed'])
            self.assertEqual(S.load(selected_path)['checkpoint_id'],'e'*64)
            S.atomic(selected_path,selected)
            digest = S.digest(S.load(pending)['unsigned_manifest'])
            marker = S.file_hash(directory/'PREPARED.json')
            self.assertEqual(ready.call_args.args[1:],(digest,marker))
            self.assertEqual(ready.call_args.kwargs,{'paper_engine':'2026.11'})
            self.assertEqual(key.calls,0)
            self.assertFalse(delivery.exists())
            ready.return_value = dict(run_id=paper_run_id(digest,'2026.10'), public_config_sha256='a'*64)
            self.assertEqual(tick()['state'],'NEEDS_EVIDENCE')
            self.assertEqual(key.calls,0)
            self.assertIsNone(S.load(pending)['shadow_arm'])
            ready.return_value = dict(run_id=paper_run_id(digest,'2026.11'), public_config_sha256='a'*64)
            # A late signer can resume the same Root request after a fresh proof.
            # Failure and an arm that expires while saving that proof both precede signing intent.
            from unittest.mock import Mock
            witness = Mock(side_effect=ValueError('return_prepare_current_paper_observation_missing'))
            prepared['before_arm'] = witness
            self.assertEqual(tick()['missing'], ['return_prepare_current_paper_observation_missing'])
            self.assertIsNone(S.load(pending)['shadow_arm'])
            witness.side_effect = None
            ready.side_effect = [ready.return_value, None]
            self.assertEqual(tick()['state'], 'FORWARD_PACKAGE_WAIT_SHADOW')
            self.assertIsNone(S.load(pending)['shadow_arm'])
            ready.side_effect = None
            self.assertEqual(key.calls, 0)

            # The real closed-minute check crosses the boundary during the final custody read.
            import pack_new
            from generated_return_package import _check_sampling_coverage
            boundary = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=2)
            now = boundary - timedelta(milliseconds=100)
            observed = {'last': (boundary-timedelta(seconds=90)).isoformat()}
            sampling = {'start': (boundary-timedelta(hours=1)).isoformat(), 'end': expiry}
            def check_minute(when):
                _check_sampling_coverage(observed, sampling, when.isoformat())
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return now
            def seal(when):
                nonlocal now
                check_minute(when)
                now = boundary
            with patch.object(H, 'datetime', Clock), patch.object(pack_new, 'datetime', Clock):
                prepared.update(before_arm=seal, before_sign=check_minute)
                original = pending.read_bytes()
                self.assertEqual(tick()['missing'], ['return_prepare_current_paper_observation_missing'])
                self.assertEqual(pending.read_bytes(), original)
                self.assertEqual(key.calls, 0)
            prepared['before_arm'] = witness
            del prepared['before_sign']
            self.assertEqual(tick()['state'],'FORWARD_PACKAGE_QUEUED')
            self.assertEqual(witness.call_count, 3)
            registered = feedback._bar_replay_rule(self.root,digest)
            self.assertEqual(registered['shadow_arm'],ready.return_value)
            self.assertEqual(registered['after_cursor'],7)
            self.assertEqual(registered['comparison_scope'],'SINGLE_SHARED_PAPER')
            replay.verify_rule(self.root,registered)
            receipt = dict(S.load(delivery),status='UNKNOWN',native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP')
            S.atomic(delivery,receipt)
            receipt_raw = delivery.read_bytes()
            ready.side_effect = AssertionError('signed recovery must use the saved signing record')
            prepared['state'] = 'PREPARED_SIGNED_RECOVERY'
            self.assertEqual(tick()['state'],'FORWARD_PACKAGE_UNKNOWN')
            self.assertEqual(delivery.read_bytes(),receipt_raw)
            self.assertEqual(key.calls,1)
            self.assertEqual(feedback._bar_replay_rule(self.root,digest),registered)
            replay.verify_rule(self.root,registered)
            original = S.load(pending)
            S.atomic(pending,dict(original,shadow_arm=dict(original['shadow_arm'],public_config_sha256='f'*64)))
            with self.assertRaisesRegex(ValueError,'return_replay_package_shadow_binding'):
                replay.verify_rule(self.root,registered)
            self.assertEqual(H.native_prepare_forward_paper(self.root,signer=key,
                shadow_provider=lambda *args:{} )['missing'], ['native_forward_ft11_root_shadow_required'])

            # The same original remains the only delivery until the prior POST has a
            # typed receipt and the signed lifetime ends. A fresh fee alone is inert.
            after = datetime.fromisoformat(expiry) + timedelta(seconds=1)
            self.assertIsNone(H._registered_return_generation(self.root,selection_id,key,after))
            with self.assertRaisesRegex(ValueError,'return_prepare_original_delivery_inspect'):
                H._registered_return_generation(self.root,selection_id,key,
                    after-timedelta(minutes=2),active_handoff=True)
            row = S.load(delivery)
            actor = 'research-01'
            reply = dict(status='VERIFIED', manifest_sha256=digest, receipt_id='package-'+digest,
                         reason='verified', checks={}, duplicate=False)
            H._native_package_receipt(self.root,delivery,row,S.canonical(reply),method='ORIGINAL_ARCHIVE_POST')
            self.assertIsNone(H._registered_return_generation(self.root,selection_id,key,after-timedelta(minutes=2)))
            active = H._registered_return_generation(self.root,selection_id,key,after-timedelta(minutes=2),
                                                      active_handoff=True)
            self.assertEqual(active['manifest_sha256'],digest)
            self.assertEqual(active['prepared_sha256'],selected['prepared_sha256'])
            self.assertEqual(active['expires_at'],json.loads((self.root/'packages'/package/'manifest.json').read_bytes())['expires_at'])
            self.assertEqual(active['handoff'],'ACTIVE_CONFIRMED_V1')
            self.assertLess(datetime.fromisoformat(active['not_before']),datetime.fromisoformat(active['expires_at']))
            self.assertEqual(active,H._registered_return_generation(self.root,selection_id,key,
                after-timedelta(minutes=2),active_handoff=True))
            receipt_path=self.root/S.load(delivery)['receipt_ref']
            original_receipt=receipt_path.read_bytes()
            receipt_path.write_bytes(original_receipt+b' ')
            with self.assertRaisesRegex(ValueError,'return_prepare_predecessor_receipt'):
                H._registered_return_generation(self.root,selection_id,key,
                    after-timedelta(minutes=2),active_handoff=True)
            receipt_path.write_bytes(original_receipt)
            # A selected successor carrying that original predecessor must be
            # recovered as-is, even when its delivery is still unknown.
            saved_deploy=deploy.read_bytes(); saved_marker=(directory/'PREPARED.json').read_bytes()
            S.atomic(deploy,dict(json.loads(saved_deploy),registered_predecessor=active))
            altered=json.loads(saved_marker)
            altered['publish_kwargs']['outbox_metadata']['deployment_ref']['sha256']=S.file_hash(deploy)
            S.atomic(directory/'PREPARED.json',altered)
            S.atomic(selected_path,dict(selected,prepared_sha256=S.file_hash(directory/'PREPARED.json')))
            receipt_raw=delivery.read_bytes()
            S.atomic(delivery,dict(S.load(delivery),status='UNKNOWN',native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP'))
            self.assertEqual(active,H._registered_return_generation(self.root,selection_id,key,
                after-timedelta(minutes=2),active_handoff=True))
            self.assertEqual(active,H._registered_return_generation(self.root,selection_id,key,
                after,active_handoff=True))
            delivery.write_bytes(receipt_raw);deploy.write_bytes(saved_deploy)
            (directory/'PREPARED.json').write_bytes(saved_marker);S.atomic(selected_path,selected)
            parent = H._registered_return_generation(self.root,selection_id,key,after)
            self.assertEqual((parent['manifest_sha256'], parent['prepared_sha256']), (digest, selected['prepared_sha256']))
            self.assertEqual(parent, H._registered_return_generation(self.root,selection_id,key,after))

            # A zero receipt before expiry followed by another POST cannot authorize a successor.
            from io import BytesIO
            from urllib.error import HTTPError
            from unittest.mock import Mock
            path = '/api/research/package_receipt/'+actor+'/'+digest
            client = Mock()
            client.open.side_effect = HTTPError(path,404,'Not found',{},BytesIO(b'{"detail":"research_package_not_received"}'))
            proof = {}
            class AfterExpiry(datetime):
                @classmethod
                def now(cls,tz=None):
                    return after
            with patch.object(H,'datetime',AfterExpiry), patch.object(S,'now',return_value=after.isoformat()):
                self.assertIsNone(H.native_signed_get(path,signer=key,opener_factory=lambda:client,
                                                      missing=True,missing_proof=proof))
            self.assertGreater(datetime.fromisoformat(proof['received_at']), datetime.fromisoformat(expiry))
            raw = H.C.canonical_bytes(proof)
            ref = 'outbox/package_receipts/'+S.digest(raw)+'.negative.json'
            S.exclusive(self.root/ref,raw)
            absent = dict(row,status='UNKNOWN',native_package_state='EXPIRED_ABSENT_NO_RESIGN',
                          native_negative_read_ref=ref,native_negative_read_sha256=S.digest(raw),
                          native_send_intent_at=(after+timedelta(seconds=1)).isoformat())
            S.atomic(delivery,absent)
            with self.assertRaisesRegex(ValueError,'return_prepare_predecessor_negative_receipt'):
                H._registered_return_generation(self.root,selection_id,key,after)
            S.atomic(delivery,dict(absent,native_send_intent_at=proof['request']['generated_at']))
            negative_parent = H._registered_return_generation(self.root,selection_id,key,after)
            self.assertEqual(negative_parent,dict(parent,receipt_sha256=S.digest(raw)))
            self.assertEqual(S.load(selected_path),selected)

            # Feed the actual coordinator a distinct same-rule successor. The
            # model/paper input remains a fixture, but selection, signing,
            # outbox and recovery use the existing real publisher path.
            delivery.write_bytes(receipt_raw)
            successor_ck='c'*64
            successor_dir=self.root/('freeze/forward/return-'+successor_ck)
            successor_deploy=successor_dir/'deployment.json'
            S.atomic(successor_deploy,{'generated_return_replay_ref':replay_ref,
                                       'registered_predecessor':active})
            successor_kw=dict(kw,package_id='research-01-forward-'+successor_ck[:32],
                outbox_metadata=dict(kw['outbox_metadata'],checkpoint_id=successor_ck,
                    deployment_ref={'path':str(successor_deploy.relative_to(self.root)),
                                    'sha256':S.file_hash(successor_deploy)}))
            successor_body=dict(schema_version=1,publish_kwargs={k:v for k,v in successor_kw.items() if k!='files'})
            S.atomic(successor_dir/'PREPARED.json',dict(successor_body,body_sha256=S.digest(successor_body)))
            successor=dict(state='PREPARED_UNSIGNED',missing=[],publish_kwargs=successor_kw)
            prepare_fn.return_value=successor
            calls_before_successor=key.calls
            S.atomic(self.root/'config/forward_prepare.json',dict(self.inputs,paper_engine='2026.11',candidate_fee_stage=True))
            ready.side_effect=None;ready.return_value=None
            # This successor reuses the original's files, so its unsigned manifest
            # differs from the original only by generated_at, in whole seconds.
            # Signed within the same second, both are one package; wait for the next.
            import time
            first=S.load(pending)['unsigned_manifest']['generated_at']
            while datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')==first: time.sleep(0.01)
            self.assertEqual(tick()['state'],'FORWARD_PACKAGE_WAIT_SHADOW')
            self.assertEqual(prepare_fn.call_args.kwargs['_return_predecessor'],active)
            successor_package=successor_kw['package_id']
            successor_pending=self.root/'freeze/forward_signing'/(successor_package+'.json')
            successor_digest=S.digest(S.load(successor_pending)['unsigned_manifest'])
            ready.return_value=dict(run_id=paper_run_id(successor_digest,'2026.11'),public_config_sha256='d'*64)
            self.assertEqual(tick()['state'],'FORWARD_PACKAGE_QUEUED')
            successor_delivery=self.root/'outbox'/(successor_package+'.queued')
            self.assertEqual(S.load(selected_path)['checkpoint_id'],successor_ck)
            self.assertEqual(key.calls,calls_before_successor+1)
            S.atomic(successor_delivery,dict(S.load(successor_delivery),status='UNKNOWN',
                                             native_package_state='UNKNOWN_HOLD_RECEIPT_LOOKUP'))
            saved=successor_delivery.read_bytes()
            successor['state']='PREPARED_SIGNED_RECOVERY'
            ready.side_effect=AssertionError('unknown delivery must recover the signed original')
            self.assertEqual(tick()['state'],'FORWARD_PACKAGE_UNKNOWN')
            self.assertEqual(successor_delivery.read_bytes(),saved)
            self.assertEqual(key.calls,calls_before_successor+1)
            confirmed = dict(reply,manifest_sha256=successor_digest,receipt_id='package-'+successor_digest)
            H._native_package_receipt(self.root,successor_delivery,S.load(successor_delivery),
                                      S.canonical(confirmed),method='ORIGINAL_RECEIPT_GET')
            config=self.root/'config/forward_prepare.json'
            S.atomic(config,dict(S.load(config),execution_commission_read={
                'account_scope':['LIVE','binance','fixture'],'reader_source_commit':'2'*40}))
            successor['rule_inputs']={'pairs':['ETH/USDT:USDT'],'sampling_window':{
                'start':(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),'end':expiry}}
            with patch.object(H,'_native_execution_commission_inputs') as refresh:
                before=successor_delivery.read_bytes()
                for _ in range(2):
                    self.assertEqual(tick()['state'],'FORWARD_PACKAGE_VERIFIED')
                    self.assertEqual(refresh.call_args.kwargs['adopted_package'],successor_digest)
                    self.assertEqual(successor_delivery.read_bytes(),before)
                self.assertEqual(refresh.call_count,2)
            self.assertEqual(key.calls,calls_before_successor+1)

    def test_active_predecessor_has_distinct_identity_and_keeps_the_old_expiry(self):
        from generated_return_package import checkpoint_id, _predecessor_fee_not_before
        old=dict(checkpoint_id='1'*64,prepared_sha256='2'*64,manifest_sha256='3'*64,
                 receipt_sha256='4'*64,expires_at='2026-12-31T00:00:00Z')
        active=dict(old,handoff='ACTIVE_CONFIRMED_V1',not_before='2026-12-01T00:00:00Z')
        scope={'account_scope':['LIVE','binance','fixture'],'reader_source_commit':'a'*40}
        args=('2026.11','5'*64,'6'*64,scope,'7'*64)
        self.assertNotEqual(checkpoint_id(*args,old),checkpoint_id(*args,active))
        self.assertLess(_predecessor_fee_not_before(active),_predecessor_fee_not_before(old))
        from generated_return_replay import _utc
        self.assertLess(_utc('2026-11-30T23:59:59Z'),_predecessor_fee_not_before(active))
        self.assertGreater(_utc('2026-12-02T00:00:00Z'),_predecessor_fee_not_before(active))
        for changed in (dict(active,handoff='UNKNOWN'),dict(active,not_before=old['expires_at']),
                        {k:v for k,v in active.items() if k!='not_before'}):
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ValueError,'return_prepare_predecessor_identity'):
                    checkpoint_id(*args,changed)

    def test_signed_expiry_uses_the_earliest_registered_deadline(self):
        from generated_return_package import _admission_end
        start, middle, last = ('2026-11-30T18:00:00Z','2026-11-30T18:10:00Z','2026-11-30T18:20:00Z')
        probe = {'mode':'ROOT_REGISTERED_PROBE_V1','plan_valid_until':middle}
        self.assertEqual(_admission_end({'end':last}, {'valid_until':last}, probe), middle)
        self.assertEqual(_admission_end({'end':last}, {'valid_until':start}, probe), start)
        self.assertEqual(_admission_end({'end':start}, {'valid_until':last}, probe), start)
        self.assertEqual(_admission_end({'end':last}, {'valid_until':middle}, {}), middle)
        self.assertEqual(_admission_end({'end':last}, {'valid_until':start}, probe,per_entry_fees=True),middle)
        self.assertEqual(_admission_end({'end':start}, {'valid_until':middle}, probe,per_entry_fees=True),start)

    def test_replaced_or_corrected_trial_stops_at_registration(self):
        with self.ledger.open('ab') as ledger:
            ledger.write(S.canonical(dict(experiment_id='test-rule', correction_of='a'*64)) + b'\n')
        self.assert_rejected_before_signing('prepare_return_current_registration')

    def test_signed_recovery_preserves_receipt_and_refreshes_paper_fees_only_when_due(self):
        self.check_recovery_fee('PREPARED_SIGNED_RECOVERY', [], 'FORWARD_PACKAGE_UNKNOWN')

    def test_candidate_cycle_keeps_paper_fee_separate_and_failure_does_not_start_signing(self):
        scope=dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='2'*40)
        pairs=['ETH/USDT:USDT']
        S.atomic(self.root/'config/forward_prepare.json',dict(self.inputs,paper_engine='2026.11',
            candidate_fee_stage=True,execution_commission_read=scope))
        original=dict(handoff='ACTIVE_CONFIRMED_V1')
        result=dict(state='NEEDS_EVIDENCE',missing=['fixture_wait'],publish_kwargs=None,
                    rule_inputs={'pairs':pairs})
        with patch.object(H,'_registered_return_generation',return_value=original), \
             patch('forward_paper_prepare.prepare',return_value=result), \
             patch('generated_return_package.refresh_paper_fee_from_candidate',return_value='CURRENT_AUTHENTICATED') as paper, \
             patch('pack_new.publish_frozen',side_effect=AssertionError('must not sign')):
            out=H.native_prepare_forward_paper(self.root,signer=object())
            self.assertEqual(out['state'],'NEEDS_EVIDENCE')
            self.assertEqual(out['paper_current_fee_state'],'CURRENT_AUTHENTICATED')
            paper.assert_called_once_with(self.root,scope,pairs,original)
            paper.side_effect=ValueError('fixture_bad_paper_original')
            out=H.native_prepare_forward_paper(self.root,signer=object())
            self.assertEqual(out['state'],'NEEDS_EVIDENCE')
            self.assertEqual(out['paper_current_fee_error'],'ValueError')

    def test_candidate_cache_renews_from_current_only_for_the_observed_signed_successor(self):
        import base64
        from generated_return_package import original_status_read, status_original

        actor, pair, digest, run = 'research-01', 'ETH/USDT:USDT', '3'*64, 'live-successor'
        scope = dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='2'*40)
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=actor))
        stamp, now = '2026-12-01T21:14:10Z', '2026-12-01T21:14:16Z'
        body = S.canonical(dict(symbol='ETHUSDT',makerCommissionRate='0.0002',takerCommissionRate='0.0005'))
        reference = dict(endpoint='/fapi/v1/commissionRate',received_at=stamp,bytes=len(body),
                         sha256=S.digest(body),body_base64=base64.b64encode(body).decode())
        quote = S.canonical(dict(schema_version=1,producer_id=actor,valid_until='2026-12-01T21:24:10Z',
                                 original_sources=[reference],**scope))
        current = dict(state='AVAILABLE',bytes=len(quote),sha256=S.digest(quote),
                       body_base64=base64.b64encode(quote).decode())
        selected = dict(mode='LIVE',status='RUNNING',package_sha256=digest,run_id=run)
        account = dict(state='PASS',fresh=True,package_sha256=digest,run_id=run,
                       scope=S.canonical(scope['account_scope']).decode())
        observed = dict(package_sha256=digest,run_id=run,run_status='RUNNING',runtime_state='RUNNING_OBSERVED',
                        reconcile_state='PASS',fresh=True,source_at=stamp,valid_until='2026-12-01T21:14:30Z',
                        account_reconciliation=account)
        status = dict(producer_id=actor,generated_at='2026-12-01T21:14:13Z',execution_commission=current,
                      simulation=dict(prepared_runs=[selected],native_observations=[observed]))
        state = self.root/'state/native_execution_commission_candidate.json'
        candidate = self.root/'state/candidate_execution_commission/CURRENT.json'
        incumbent = self.root/'state/paper_execution_commission/CURRENT.json'
        S.atomic_bytes(incumbent,b'original incumbent cache',50000)

        def get(path, *, proof, **_):
            wire = S.canonical(status)
            proof.update(path=path,request_sha256='a'*64,http_content_encoding='identity',
                         http_wire_body_base64=base64.b64encode(wire).decode(),
                         http_wire_sha256=S.digest(wire),http_wire_bytes=len(wire))
            return wire

        def refresh(adopted_package):
            return H._native_execution_commission_inputs(self.root,dict(execution_commission_read=scope),
                signer=object(),opener_factory=None,rule_pairs=[pair],candidate_fee_stage=True,
                adopted_package=adopted_package)

        with patch.object(H,'native_signed_get',side_effect=get), patch.object(S,'now',return_value=now):
            for approved, observations in ((None,[observed]), ('9'*64,[observed]),
                    (digest,[dict(observed,fresh=False)]), (digest,[observed,observed]),
                    (digest,[dict(observed,account_reconciliation=dict(account,scope='other'))])):
                status['simulation']['native_observations'] = observations
                with self.assertRaisesRegex(ValueError,'native_current_commission_unavailable'):
                    refresh(approved)
                self.assertFalse(candidate.exists())
                state.unlink()
            status['simulation']['native_observations'] = [observed]
            # Preserve the signed staging transport before the READY quote is
            # retired. The promoted quote must differ from the frozen quote.
            staged = S.canonical(dict(json.loads(quote), valid_until='2026-12-01T21:19:10Z'))
            status['execution_commission_candidate'] = dict(state='AVAILABLE',bytes=len(staged),
                sha256=S.digest(staged),body_base64=base64.b64encode(staged).decode())
            refresh(None)
            frozen = original_status_read(self.root,staged,scope,[pair],candidate_fee_stage=True)
            del status['execution_commission_candidate']
            renewal_at = '2026-12-01T21:19:11Z'
            status['generated_at'] = renewal_at
            observed.update(source_at=renewal_at,valid_until='2026-12-01T21:19:30Z')
            with patch.object(S,'now',return_value=renewal_at):
                refresh(digest)
                refresh(digest)
            self.assertEqual(S.load(state)['adopted_package'],digest)
            self.assertEqual(candidate.read_bytes(),quote)
            self.assertEqual(incumbent.read_bytes(),b'original incumbent cache')
            with self.assertRaisesRegex(ValueError,'authenticated_fee_transport_changed'):
                original_status_read(self.root,quote,scope,[pair],candidate_fee_stage=True)
            self.assertEqual(status_original(self.root,frozen,staged,actor)
                             ['execution_commission_candidate']['sha256'],S.digest(staged))
            with self.assertRaisesRegex(ValueError,'authenticated_fee_transport_changed'):
                status_original(self.root,frozen,S.canonical({'unrelated': True}),actor)

    def test_expired_unsigned_keeps_original_state_and_refreshes_paper_fees_only_when_due(self):
        self.check_recovery_fee('EXPIRED_UNSIGNED', ['return_prepare_checkpoint_expired'], 'EXPIRED_UNSIGNED')

    def test_delivery_inspect_keeps_original_state_and_refreshes_paper_fees_only_when_due(self):
        self.check_recovery_fee('NEEDS_EVIDENCE', ['return_prepare_original_delivery_inspect'], 'NEEDS_EVIDENCE')

    def check_recovery_fee(self, state, missing, expected_state):
        import base64
        pairs = ['ETH/USDT:USDT']
        scope = dict(account_scope=['LIVE','binance','fixture'], reader_source_commit='0'*40)
        S.atomic(self.root/'handoff/HANDOFF.json', {'producer_id':'research-01'})
        S.atomic(self.root/'config/forward_prepare.json', dict(self.inputs, execution_commission_read=scope))
        stamp = '2026-11-30T18:00:00Z'
        end = '2026-11-30T18:30:00Z'
        signed = state == 'PREPARED_SIGNED_RECOVERY'
        recovered = dict(state=state, missing=missing, rule_inputs={
            'pairs':pairs, 'sampling_window':{'start':stamp,'end':end}},
            publish_kwargs={'package_id':'original'} if signed else None, reused=signed)
        calls = []

        def recover(*args, **kwargs):
            self.assertTrue(kwargs['recover_only'])
            calls.append('recover')
            return dict(status='UNKNOWN', package_id='original')

        raw = S.canonical(dict(symbol='ETHUSDT', makerCommissionRate='0.0002', takerCommissionRate='0.0005'))
        ref = dict(endpoint='/fapi/v1/commissionRate', received_at=stamp, bytes=len(raw),
                   sha256=S.digest(raw), body_base64=base64.b64encode(raw).decode())
        packet = S.canonical(dict(schema_version=1, producer_id='research-01', original_sources=[ref],
                                  valid_until='2026-11-30T18:10:00Z', **scope))

        renewed = S.canonical(dict(json.loads(packet), valid_until='2026-11-30T18:20:00Z'))

        def prepare(*args, **kwargs):
            calls.append('classify')
            return recovered

        def read(path, *, proof, **kw):
            self.assertEqual(path, '/api/research/status')
            calls.append('read')
            if calls.count('read') > 2:
                raise OSError('fixture offline')
            current = packet if calls.count('read') == 1 else renewed
            row = dict(state='AVAILABLE', bytes=len(current), sha256=S.digest(current),
                       body_base64=base64.b64encode(current).decode())
            wire = S.canonical(dict(producer_id='research-01', execution_commission=row))
            proof.update(http_content_encoding='identity', http_wire_body_base64=base64.b64encode(wire).decode())
            return wire

        with patch('forward_paper_prepare.prepare', side_effect=prepare), \
                patch('pack_new.publish_frozen', side_effect=recover), patch.object(H, 'native_signed_get', side_effect=read):
            for now, due, error in [
                    ('2026-11-30T17:59:59Z', False, None), (stamp, True, None), (stamp, False, None),
                    ('2026-11-30T18:11:00Z', True, None), ('2026-11-30T18:21:00Z', True, 'fixture offline'),
                    ('2026-11-30T18:21:01Z', False, 'native_current_commission_backoff'), (end, False, None)]:
                with self.subTest(now=now), patch.object(S, 'now', return_value=now):
                    before = len(calls)
                    result = H.native_prepare_forward_paper(self.root, signer=object())
                    self.assertEqual(result['state'], expected_state)
                    self.assertEqual(result['missing'], missing)
                    self.assertEqual(calls[before:], ['classify'] + (['recover'] if signed else []) + (['read'] if due else []))
                    self.assertEqual(result.get('commission_refresh_error'), error)
            self.assertEqual((self.root/'state/paper_execution_commission/CURRENT.json').read_bytes(), renewed)

    def test_registered_fee_wait_resumes_legacy_scope_without_bypassing_transport(self):
        import base64
        from datetime import datetime, timedelta
        from io import BytesIO
        from urllib.error import HTTPError
        from unittest.mock import Mock
        from tests.test_frozen_package_publication import CountedKey

        scope = dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='1'*40)
        pairs = [symbol+'/USDT:USDT' for symbol in ('BNB','BTC','ETH','SOL')]
        actor = 'research-01'
        signer = CountedKey()
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=actor))
        state = self.root/'state/native_execution_commission.json'
        at = datetime.fromisoformat('2026-12-01T21:14:16+00:00')
        prior = dict(state='UNKNOWN_RETAIN_ORIGINALS',error='ValueError',
                     error_code='generated_return_current_commission_scope',failures=5,
                     at='2026-12-01T21:08:31.781873Z',next_attempt_epoch=1796160271,
                     scope_sha256=S.digest(dict(scope=scope, producer_id=actor, template={'registered_rule_pairs':pairs})))
        rows = []
        for pair in pairs:
            body = S.canonical(dict(symbol=pair.split('/')[0]+'USDT',makerCommissionRate='0.0002',takerCommissionRate='0.0005'))
            rows.append(dict(endpoint='/fapi/v1/commissionRate',received_at='2026-12-01T21:12:12Z',
                             bytes=len(body),sha256=S.digest(body),body_base64=base64.b64encode(body).decode()))
        quote = dict(schema_version=1,producer_id=actor,valid_until='2026-12-01T21:22:12Z',original_sources=rows,**scope)
        def wire(doc):
            raw=S.canonical(doc)
            source=dict(state='AVAILABLE',bytes=len(raw),sha256=S.digest(raw),body_base64=base64.b64encode(raw).decode())
            response=BytesIO(S.canonical(dict(producer_id=actor,execution_commission=source)))
            response.status=200
            return response
        client = Mock()
        def read(when):
            with patch.object(H.time,'time',return_value=when.timestamp()), patch.object(H.time,'sleep'), \
                    patch.object(S,'now',return_value=when.isoformat()):
                return H._native_execution_commission_inputs(self.root,dict(execution_commission_read=scope),
                    signer=signer, opener_factory=lambda:client,rule_pairs=pairs)
        S.atomic(state,prior)
        client.open.return_value=wire(dict(quote,reader_source_commit='2'*40))
        with self.assertRaisesRegex(ValueError,'generated_return_current_commission_reader_source'):
            read(at)
        self.assertEqual(S.load(state)['state'],'WAIT_REGISTERED_FEE_ORIGINAL')
        with self.assertRaisesRegex(ValueError,'native_current_commission_backoff'):
            read(at+timedelta(seconds=59))
        self.assertEqual(client.open.call_count,1)
        client.open.return_value=wire(dict(quote,original_sources=rows[:-1]))
        with self.assertRaisesRegex(ValueError,'native_return_fee_packet_incomplete'):
            read(at+timedelta(seconds=60))
        self.assertEqual(S.load(state)['next_attempt_epoch'],at.timestamp()+120)
        client.open.return_value=wire(quote)
        read(at+timedelta(seconds=120))
        self.assertEqual(S.load(state)['state'],'RECEIVED')
        self.assertEqual((self.root/'state/paper_execution_commission/CURRENT.json').read_bytes(),S.canonical(quote))
        self.assertEqual(client.open.call_count,3)
        for fields in (dict(account_scope=['LIVE','binance','unrelated']), dict(producer_id='unrelated'),
                       dict(schema_version=2), dict(reader_source_commit='not-a-commit'), dict(original_sources={}),
                       dict(reader_source_commit='2'*40,original_sources=[dict(rows[0],sha256='0'*64)])):
            with self.subTest(fields=fields):
                S.atomic(state,prior)
                client.open.return_value=wire(dict(quote,**fields))
                with self.assertRaises(ValueError):
                    read(at)
                recorded=S.load(state)
                self.assertEqual((recorded['state'],recorded['failures'],recorded['next_attempt_epoch']),
                                 ('UNKNOWN_RETAIN_ORIGINALS',6,int(at.timestamp()+1920)))
                before=client.open.call_count
                with self.assertRaisesRegex(ValueError,'native_current_commission_backoff'):
                    read(at+timedelta(seconds=120))
                self.assertEqual(client.open.call_count,before)
                client.open.return_value=wire(dict(quote,**fields))
                with self.assertRaises(ValueError):
                    read(at+timedelta(seconds=1920))
                self.assertEqual((S.load(state)['failures'],S.load(state)['next_attempt_epoch']),
                                 (7,int(at.timestamp()+5520)))
                self.assertEqual((self.root/'state/paper_execution_commission/CURRENT.json').read_bytes(),S.canonical(quote))
        S.atomic(state,prior)
        client.open.side_effect=KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            read(at)
        before=client.open.call_count
        with self.assertRaisesRegex(ValueError,'native_current_commission_backoff'):
            read(at+timedelta(seconds=60))
        self.assertEqual(client.open.call_count,before)
        for error in (HTTPError('fixture',403,'forbidden',{},None), HTTPError('fixture',429,'limited',{},None),
                      TimeoutError('offline'), ValueError('status_gzip_not_canonical_json')):
            with self.subTest(error=error):
                if isinstance(error,HTTPError):
                    self.addCleanup(error.close)
                S.atomic(state,prior)
                client.open.side_effect=error
                with self.assertRaises(type(error)):
                    read(at)
                recorded=S.load(state)
                self.assertEqual(recorded['state'],'UNKNOWN_RETAIN_ORIGINALS')
                self.assertEqual(recorded['next_attempt_epoch'],int(at.timestamp()+1920))
                attempts=client.open.call_count
                with self.assertRaisesRegex(ValueError,'native_current_commission_backoff'):
                    read(at+timedelta(seconds=120))
                self.assertEqual(client.open.call_count,attempts)
        S.atomic(state,dict(prior,error_code='native_current_commission_read_actor'))
        at_before=client.open.call_count
        with self.assertRaisesRegex(ValueError,'native_current_commission_backoff'):
            read(at)
        self.assertEqual(client.open.call_count,at_before)

    def test_candidate_fee_is_isolated_and_bound_to_signed_status(self):
        import base64
        from generated_return_package import original_status_read, status_original, refresh_paper_fee_from_candidate

        actor='research-01'
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id=actor))
        old_scope=dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='1'*40)
        new_scope=dict(old_scope,reader_source_commit='2'*40)
        pairs=['ETH/USDT:USDT']
        body=S.canonical(dict(symbol='ETHUSDT',makerCommissionRate='0.0002',takerCommissionRate='0.0005'))
        ref=dict(endpoint='/fapi/v1/commissionRate',received_at='2026-12-01T21:12:12Z',
                 bytes=len(body),sha256=S.digest(body),body_base64=base64.b64encode(body).decode())
        def packet(scope):
            return S.canonical(dict(schema_version=1,producer_id=actor,valid_until='2026-12-01T21:22:12Z',
                                    original_sources=[ref],**scope))
        old,new=packet(old_scope),packet(new_scope)
        def offer(raw):
            return dict(state='AVAILABLE',bytes=len(raw),sha256=S.digest(raw),
                        body_base64=base64.b64encode(raw).decode())
        wire=S.canonical(dict(producer_id=actor,execution_commission=offer(old),
                              execution_commission_candidate=offer(new)))
        def signed_get(path,*,proof,**kwargs):
            proof.update(path=path,request_sha256='a'*64,http_content_encoding='identity',
                         http_wire_body_base64=base64.b64encode(wire).decode(),
                         http_wire_sha256=S.digest(wire),http_wire_bytes=len(wire))
            return wire
        with patch.object(H,'native_signed_get',side_effect=signed_get), \
             patch.object(S,'now',return_value='2026-12-01T21:14:16Z'):
            H._native_execution_commission_inputs(self.root,dict(execution_commission_read=old_scope),
                signer=object(),opener_factory=None,rule_pairs=pairs)
            old_state=(self.root/'state/native_execution_commission.json').read_bytes()
            H._native_execution_commission_inputs(self.root,dict(execution_commission_read=new_scope),
                signer=object(),opener_factory=None,rule_pairs=pairs,candidate_fee_stage=True)
        self.assertEqual((self.root/'state/native_execution_commission.json').read_bytes(),old_state)
        self.assertEqual((self.root/'state/paper_execution_commission/CURRENT.json').read_bytes(),old)
        self.assertEqual((self.root/'state/candidate_execution_commission/CURRENT.json').read_bytes(),new)
        reference=original_status_read(self.root,new,new_scope,pairs,candidate_fee_stage=True)
        self.assertEqual(status_original(self.root,reference,new,actor)['producer_id'],actor)
        with self.assertRaisesRegex(ValueError,'authenticated_fee_transport_changed'):
            status_original(self.root,reference,b'different',actor)
        with self.assertRaisesRegex(ValueError,'authenticated_fee_original_missing'):
            original_status_read(self.root,new,new_scope,pairs)
        leaf=self.root/('freeze/forward/return-'+'3'*64)
        deployment=leaf/'deployment.json'
        S.atomic(deployment,{'execution_commission_read':old_scope})
        marker=leaf/'PREPARED.json'
        S.atomic(marker,{'publish_kwargs':{'outbox_metadata':{'deployment_ref':{
            'path':str(deployment.relative_to(self.root)),'sha256':S.file_hash(deployment)}}}})
        predecessor=dict(checkpoint_id='3'*64,prepared_sha256=S.file_hash(marker),manifest_sha256='4'*64,
            receipt_sha256='5'*64,expires_at='2026-12-02T00:00:00Z',
            handoff='ACTIVE_CONFIRMED_V1',not_before='2026-12-01T20:00:00Z')
        paper=self.root/'state/paper_execution_commission/CURRENT.json'
        with patch.object(S,'now',return_value='2026-12-01T21:14:16Z'):
            self.assertEqual(refresh_paper_fee_from_candidate(self.root,new_scope,pairs,predecessor),'RETAINED_CURRENT')
            paper.unlink()
            self.assertEqual(refresh_paper_fee_from_candidate(self.root,new_scope,pairs,predecessor),'CURRENT_AUTHENTICATED')
            self.assertEqual(paper.read_bytes(),old)
        # The incumbent paper retains its original reader, even when Root starts
        # serving the successor or receives a quote for an unrelated reader.
        for normal in (new,packet(dict(new_scope,reader_source_commit='9'*40))):
            wire=S.canonical(dict(producer_id=actor,execution_commission=offer(normal),
                                  execution_commission_candidate=offer(new)))
            (self.root/'state/native_execution_commission_candidate.json').unlink()
            with patch.object(H,'native_signed_get',side_effect=signed_get), \
                 patch.object(S,'now',return_value='2026-12-01T21:14:16Z'):
                H._native_execution_commission_inputs(self.root,dict(execution_commission_read=new_scope),
                    signer=object(),opener_factory=None,rule_pairs=pairs,candidate_fee_stage=True)
                with self.assertRaisesRegex(ValueError,'return_prepare_paper_fee_scope'):
                    refresh_paper_fee_from_candidate(self.root,new_scope,pairs,predecessor)
                self.assertEqual(paper.read_bytes(),old)
        for primary,incumbent,error in (
            (new,offer(old),None),
            (old,offer(new),'return_prepare_paper_fee_scope'),
            (old,{'state':'UNKNOWN'},'return_prepare_paper_fee_unavailable'),
        ):
            wire=S.canonical(dict(producer_id=actor,execution_commission=offer(primary),
                                  execution_commission_candidate=offer(new),
                                  execution_commission_paper_incumbent=incumbent))
            (self.root/'state/native_execution_commission_candidate.json').unlink()
            with patch.object(H,'native_signed_get',side_effect=signed_get), \
                 patch.object(S,'now',return_value='2026-12-01T21:14:16Z'):
                H._native_execution_commission_inputs(self.root,dict(execution_commission_read=new_scope),
                    signer=object(),opener_factory=None,rule_pairs=pairs,candidate_fee_stage=True)
                if error:
                    with self.assertRaisesRegex(ValueError,error):
                        refresh_paper_fee_from_candidate(self.root,new_scope,pairs,predecessor)
                else:
                    paper.unlink()
                    self.assertEqual(refresh_paper_fee_from_candidate(self.root,new_scope,pairs,predecessor),
                                     'CURRENT_AUTHENTICATED')
                self.assertEqual(paper.read_bytes(),old)
        marker.write_bytes(marker.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'return_prepare_paper_fee_predecessor'):
            refresh_paper_fee_from_candidate(self.root,new_scope,pairs,predecessor)

    def test_pin_is_verified_before_reading_paper_or_contacting_fee_provider(self):
        self.inputs['generated_return_selection']['prereg_sha256'] = '0'*64
        self.assert_rejected_before_signing('prepare_return_prereg_pin')

    def test_ridge_shadow_cannot_replace_the_registered_rule(self):
        self.inputs['paper_shadow'] = {'selection_id': 'a'*64}
        self.assert_rejected_before_signing('native_return_mixed_selection')

    def test_native_paper_owner_must_match_for_both_empty_and_nonempty_books(self):
        import sqlite3
        from contextlib import closing
        from generated_return_package import _check_owner

        for nonempty in (False, True):
            with self.subTest(nonempty=nonempty), closing(sqlite3.connect(':memory:')) as db:
                db.executescript("""
                    CREATE TABLE KeyValueStore(key TEXT, string_value TEXT);
                    CREATE TABLE trades(id INTEGER PRIMARY KEY);
                    CREATE TABLE orders(id INTEGER PRIMARY KEY);
                    INSERT INTO KeyValueStore VALUES ('qf_generated_return_owner','original');
                """)
                if nonempty:
                    db.execute('INSERT INTO trades VALUES(1)')
                _check_owner(db, 'original')
                with self.assertRaisesRegex(ValueError, 'return_prepare_native_owner'):
                    _check_owner(db, 'other')

    def test_observed_drawdown_stays_bound_to_sampling_start_and_last_closed_mark(self):
        from generated_return_package import _check_sampling_coverage

        sampling = dict(start='2026-11-30T16:00:00Z', end='2026-12-01T16:00:00Z')
        last = dict(last='2026-11-30T17:00:33.824225201Z')
        _check_sampling_coverage(last, sampling, '2026-11-30T17:01:00Z')
        for mark in ('2026-11-30T15:59:59Z', '2026-11-30T17:02:00Z'):
            with self.assertRaisesRegex(ValueError, 'return_prepare_current_paper_observation_missing'):
                _check_sampling_coverage(dict(last=mark), sampling, '2026-11-30T17:01:00Z')
        with self.assertRaisesRegex(ValueError, 'return_prepare_current_paper_observation_missing'):
            _check_sampling_coverage(last, sampling, '2026-11-30T17:05:12Z')

    def test_unsigned_stale_checkpoint_requires_same_flat_scope_and_new_original_log(self):
        import gzip
        from contextlib import ExitStack
        import generated_return_package as package
        from generated_return_replay import _utc
        at = _utc('2026-12-01T19:10:58Z')
        base = dict(first='2026-12-01T11:00:00Z', last='2026-12-01T19:00:11Z',
                    trade_count=0, native_orders=0, drawdown_fraction=0.0)
        extended = dict(base, last='2026-12-01T19:10:55Z')
        saved = {k:k.encode() for k in ('start','initial','log','observation')}
        refs = {k:dict(source_ref=k, logical_bytes=len(v), logical_sha256=S.digest(v)) for k,v in saved.items()}
        frozen = dict(paper_risk_sources=refs), dict(paper_risk_window=base)
        orig = {'config.json':b'{}', 'strategies/FORWARD.json':b'{}'}
        inputs = dict(prereg_sha256='a'*64, origin_trial_record_id='b'*64, sampling_window={
            'start':'2026-12-01T11:00:00Z', 'end':'2026-12-01T20:00:00Z'})
        packet = dict(log=b'log plus heartbeat', observation=b'independent')
        call = lambda:package._later_flat_observation(frozen,orig,inputs,
                                 lambda name:gzip.compress(saved[name],mtime=0),at)
        with ExitStack() as stack:
            stack.enter_context(patch.object(package,'_capture_book',return_value=b'original-db'))
            rows = stack.enter_context(patch.object(package,'native_rows',return_value=([],[])))
            live = stack.enter_context(patch.object(package,'current_paper_log',return_value=packet))
            window = stack.enter_context(patch.object(package,'risk_window',return_value=base))
            with self.assertRaisesRegex(ValueError,'current_paper_observation_missing'):
                call()
            window.return_value = extended
            self.assertEqual(call(),(extended,dict(packet,book=b'original-db')))
            self.assertEqual(window.call_args.args[0],dict(packet,start=b'start',initial=b'initial'))
            for changed in (dict(extended,drawdown_fraction=.1),dict(extended,first='2026-12-01T12:00:00Z')):
                window.return_value = changed
                with self.assertRaisesRegex(ValueError,'signing_risk_changed'):
                    call()
            live.return_value = dict(packet,log=b'unrelated history')
            with self.assertRaisesRegex(ValueError,'signing_log_origin_changed'):
                call()
            for nonempty in (([{}],[]),([],[{}])):
                rows.return_value = nonempty
                with self.assertRaisesRegex(ValueError,'signing_book_changed'):
                    call()

    def test_unsigned_expiry_uses_frozen_paper_and_package_clocks(self):
        from generated_return_package import _unsigned_expiry_reason
        from generated_return_replay import _utc
        last = '2026-11-30T17:24:05Z'
        deadline = '2026-11-30T17:29:00Z'
        self.assertIsNone(_unsigned_expiry_reason(deadline, last, _utc('2026-11-30T17:25:59.999999Z')))
        self.assertEqual(_unsigned_expiry_reason(deadline, last, _utc('2026-11-30T17:26:00Z')),
                         'return_prepare_frozen_paper_observation_expired')
        self.assertEqual(_unsigned_expiry_reason(deadline, last, _utc(deadline)), 'return_prepare_checkpoint_expired')

    def test_unsigned_expiry_treats_partial_signing_and_old_outbox_receipts_as_unknown(self):
        from generated_return_package import _require_absent_delivery
        package = 'p-forward-' + 'a' * 32
        for relative in (f'packages/{package}', f'packages/{package}.zip.part', f'outbox/{package}.queued',
                         f'freeze/forward_signing/{package}.json', f'packages/{package}.staging',
                         f'outbox/recovery/{package}.old.json'):
            with self.subTest(relative=relative):
                path = self.root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'partial original')
                with self.assertRaisesRegex(ValueError, 'return_prepare_original_delivery_inspect'):
                    _require_absent_delivery(self.root, package)
                path.unlink()
                _require_absent_delivery(self.root, package)

    def test_archived_log_reuses_original_decompressed_bytes(self):
        import gzip
        from generated_return_package import _risk_source

        raw = b'2026-11-30T17:00:33Z original paper log\n'
        path = self.root / 'paper.log.gz'
        path.write_bytes(gzip.compress(raw,mtime=0))
        self.assertEqual(_risk_source('log', dict(path=str(path), sha256=S.file_hash(path))), raw)
        with self.assertRaisesRegex(ValueError, 'return_prepare_equity_original_changed'):
            _risk_source('log', dict(path=str(path), sha256=S.digest(raw)))

    def test_unpinned_rule_uses_current_loaded_account_policy_and_its_independent_ledger(self):
        from generated_return_replay import _utc
        from generated_return_risk import scoped_policy_limit

        now = '2026-11-30T17:24:02Z'
        scope = dict(account_scope=['LIVE','binance','SYNTHETIC'])
        registration = {'result':{'promotion':{'kind':'TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION'}}}
        ident = dict(run_id='live-test',package_sha256='1'*64)
        policy = dict(schema_version=2,capital_source='ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE',drawdown_fraction='0.17')
        hashes = dict(account_scope_sha256=S.digest(scope['account_scope']),account_policy_sha256=S.digest(policy),
                      loaded_runtime_sha256='2'*64,record_sha256='3'*64)
        readback = dict(source='14_ledgers/research_live_consumer_v1/consumer.sqlite3::runs.record.account_gate_scope.account_policy',
                        at=now,account_policy=policy,**hashes,**ident,
                        record_source=dict(source_commit='4'*40,**ident),
                        loaded_runtime_source=dict(account_gate_config_sha256='5'*64,
                                                   account_gate_source_commit='4'*40,**ident))
        proof = dict(source='4'*40,at=now,account_gate_config_sha256='5'*64,
                     original_matches_record_and_loaded=True,**hashes,**ident)
        independent = dict(state='PASS',fresh=True,scope=S.canonical(scope['account_scope']).decode(),
                           account_policy_sha256=hashes['account_policy_sha256'],run_record_sha256=hashes['record_sha256'])
        obs = dict(**ident,fresh=True,run_status='RUNNING',source_sha256='6'*64,source_at=now,
                   valid_until='2026-11-30T17:24:20Z', account_reconciliation=independent)
        status = dict(generated_at=now,simulation=dict(
            prepared_runs=[dict(mode='LIVE',status='RUNNING',**ident)],native_observations=[obs]))

        def read(doc=readback, selected=status, original=proof):
            return scoped_policy_limit(doc, registration, scope, selected, _utc(now),original)

        self.assertEqual(read(),.17)
        for state, fresh in [('STALE',False), ('PENDING',True), ('UNRECONCILED',True), ('PASS',False)]:
            with self.subTest(state=state, fresh=fresh), patch.dict(independent,state=state,fresh=fresh):
                with self.assertRaisesRegex(ValueError, 'return_prepare_current_risk_account_unreconciled'):
                    read()
        with self.assertRaisesRegex(ValueError, 'return_prepare_current_risk_scope'):
            read(doc=dict(readback,source='OTHER_POLICY'))
        with self.assertRaisesRegex(ValueError, 'return_prepare_current_risk_loaded_binding'):
            read(original=dict(proof,record_sha256='8'*64))
        for field in ('scope','run_record_sha256','account_policy_sha256'):
            with self.subTest(field=field):
                with patch.dict(independent,{field:'MISMATCH'}):
                    with self.assertRaisesRegex(ValueError, 'return_prepare_current_risk_account_binding'):
                        read()
        from generated_return_risk import ExpiredPolicyObservation
        late = _utc('2026-11-30T17:24:35Z')
        with self.assertRaises(ExpiredPolicyObservation) as expired:
            scoped_policy_limit(readback, registration, scope, status, late, proof, pending_drawdown=0.10)
        with self.assertRaisesRegex(ValueError,'return_prepare_original_drawdown_limit'):
            scoped_policy_limit(readback, registration, scope, status, late, proof, pending_drawdown=0.18)
        with patch.dict(obs, {'source_at':'2026-11-30T17:24:31Z','valid_until':'2026-11-30T17:24:51Z'}), \
                patch.dict(status, {'generated_at':'2026-11-30T17:24:34Z'}):
            self.assertEqual(expired.exception.validate(status,late),0.17)
            with patch.dict(independent, {'account_policy_sha256':'7'*64}):
                with self.assertRaisesRegex(ValueError,'return_prepare_current_risk_account_binding'):
                    expired.exception.validate(status,late)
        with patch.dict(obs,{'valid_until':now}):
            with self.assertRaisesRegex(ValueError,'return_prepare_current_risk_selection_expired'):
                read()
