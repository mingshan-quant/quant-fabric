"""Exercise the configured signer through the existing feedback and package cycle."""
import base64
from datetime import datetime, timezone, timedelta
import io
import json
import runpy
import zipfile
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import URLError

from tests.research import test_nr_feedback_replay as nr
from producer import native_paper_host, paper_forward_comparison as paper
from producer.contract_v1 import canonical as custody_canonical
from producer.node_runtime_v1 import LOCAL_IMAGE

IO, P, S = nr.IO, nr.P, nr.S


class SelectedPaper(unittest.TestCase):
    def setUp(self):
        scenario = self.scenario = nr.NRReplay()
        scenario.setUp()
        self.addCleanup(scenario.doCleanups)
        self.root, self.key = scenario.root, scenario.key
        self.config = self.root/'config/forward_prepare.json'
        self.inputs = S.load(self.config)
        prepared = P.prepare(self.root, **self.inputs)['publish_kwargs']
        self.name = prepared['package_id']
        marker = (self.root/prepared['outbox_metadata']['deployment_ref']['path']).with_name('PREPARED.json')
        self.selector = dict(package_id=self.name, prepared_sha256=S.file_hash(marker))
        self.signing = self.root/'freeze/forward_signing'/(self.name+'.json')
        self.manifest = self.root/'packages'/self.name/'manifest.json'
        self.outbox = self.root/'outbox'/(self.name+'.queued')
        from tests.test_r55_feedback_native_mini import Response
        class LocalHub(nr.Hub):
            commission = None
            drop_package_response = False
            package_status = 'VERIFIED'

            def __init__(hub,key):
                super().__init__(key)
                hub.package_receipts = {}

            def open(hub,request,timeout=20):
                if request.get_method() == 'GET' and request.full_url.endswith('/api/research/status'):
                    header=next(value for key,value in request.header_items() if key.lower()=='x-qf-read-envelope')
                    auth=hub.verify(json.loads(header))
                    assert auth['path']=='/api/research/status' and auth['producer_id']=='research-01'
                    raw=hub.commission
                    return Response(S.canonical(dict(producer_id='research-01',execution_commission=dict(
                        state='AVAILABLE',body_base64=base64.b64encode(raw).decode(),bytes=len(raw),sha256=S.digest(raw)))))
                if request.get_method() == 'GET' and '/api/research/package_receipt/' in request.full_url:
                    header=next(value for key,value in request.header_items() if key.lower()=='x-qf-read-envelope')
                    auth=hub.verify(json.loads(header))
                    digest=request.full_url.rsplit('/',1)[1]
                    assert auth['path']=='/api/research/package_receipt/research-01/'+digest
                    hub.calls.append(('GET','/api/research/package_receipt'))
                    return Response(S.canonical(dict(hub.package_receipts[digest],duplicate=True)))
                if request.get_method() != 'POST' or not request.full_url.endswith('/api/research/package'):
                    return super().open(request,timeout=timeout)
                with zipfile.ZipFile(io.BytesIO(request.data)) as archive:
                    manifest=json.loads(archive.read('manifest.json'))
                signature=bytes.fromhex(manifest.pop('signature'))
                raw=IO.C.canonical_bytes(manifest)
                hub.public.verify(signature,raw)
                digest=S.digest(raw)
                hub.calls.append(('POST','/api/research/package'))
                receipt = dict(receipt_id='package-'+digest,manifest_sha256=digest,
                    status=hub.package_status,reason='SYNTHETIC_TEST',checks={},duplicate=False)
                hub.package_receipts[digest] = receipt
                if hub.drop_package_response:
                    raise URLError('SYNTHETIC_RESPONSE_LOST_AFTER_RECEIPT')
                return Response(S.canonical(receipt))
        self.hub = LocalHub(self.key)
        self.enterContext(patch.object(IO,'datetime',nr.pack_new.datetime))

    def tick(self):
        report = nr.cycle(self.root, self.key, self.hub)
        self.assertEqual(report['state'], 'SIGNED_CURSOR_SYNCHRONIZED', report)
        self.last_prepare = report['forward_prepare']
        return self.last_prepare['state']

    def test_wait_ready_and_reopen_use_same_unsigned_bytes(self):
        arm = None
        calls = []
        def provider(raw, digest, prepared):
            self.assertEqual(S.digest(raw), digest)
            self.assertEqual(prepared, self.selector['prepared_sha256'])
            calls.append(raw)
            return arm
        self.enterContext(patch.object(IO,'_native_shadow_ready',side_effect=provider))
        S.atomic(self.config,dict(self.inputs,paper_shadow=self.selector))
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
        first = self.signing.read_bytes()
        self.assertFalse(self.outbox.exists() or self.manifest.exists())
        for selection in (None,dict(self.selector, package_id='other'),dict(self.selector,prepared_sha256='1'*64)):
            S.atomic(self.config, dict(self.inputs,**({'paper_shadow':selection} if selection else {})))
            self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
            self.assertEqual(self.signing.read_bytes(),first)
            self.assertFalse(self.outbox.exists() or self.manifest.exists())
        S.atomic(self.config,dict(self.inputs,paper_shadow=self.selector))
        arm = dict(run_id='paper-'+S.digest(calls[0])[:32], public_config_sha256='a'*64)
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertEqual(calls,[calls[0],calls[0]])
        manifest = S.load(self.manifest)
        sig = manifest.pop('signature')
        self.assertEqual(IO.C.canonical_bytes(manifest),calls[0])
        self.assertTrue(IO.C.verify_hex(self.key.public_key(),sig,calls[0]))
        self.assertEqual(S.load(self.outbox)['manifest_sha256'],S.digest(calls[0]))
        frozen = S.load(self.signing)
        self.assertEqual(frozen,dict(unsigned_manifest=manifest,shadow_arm=arm))
        arm = None
        receipt = S.load(self.outbox)
        receipt_path = self.root/receipt['receipt_ref']
        self.assertEqual(S.file_hash(receipt_path),receipt['receipt_sha256'])
        saved_paths = (self.manifest,self.signing,self.outbox,receipt_path)
        original = [path.read_bytes() for path in saved_paths]
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_VERIFIED')
        self.assertEqual(len(calls),2)
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)
        out=S.load(self.outbox)
        self.assertEqual(out['receipt']['receipt_id'],'package-'+S.digest(calls[0]))
        self.assertEqual(out['native_package_state'],'CONFIRMED')
        self.assertEqual(original,[path.read_bytes() for path in saved_paths])

    def test_exact_selection_survives_live_fee_rollover(self):
        now = P.E._time(nr.stamp(12))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        self.enterContext(patch.object(S,'now',side_effect=lambda:now.isoformat()))
        self.enterContext(patch.object(IO,'datetime',Clock))
        self.enterContext(patch.object(nr.pack_new,'datetime',Clock))
        self.hub.commission = self.scenario.commission_packet(10,13).read_bytes()
        inputs = dict(self.inputs,runtime_commission=True,execution_commission_read=dict(
            account_scope=['LIVE','binance','SYNTHETIC'],reader_source_commit='5'*40))

        def rolling():
            fresh = IO._native_execution_commission_inputs(self.root,dict(inputs),signer=self.key,
                opener_factory=lambda:self.hub)
            return P.prepare(self.root,**fresh)['publish_kwargs']

        a = rolling()
        name = a['package_id']
        marker = (self.root/a['outbox_metadata']['deployment_ref']['path']).with_name('PREPARED.json')
        selection = dict(package_id=name,prepared_sha256=S.file_hash(marker),
            checkpoint_id=a['outbox_metadata']['checkpoint_id'])
        request = self.root/'freeze/forward_signing'/(name+'.json')
        S.atomic(self.config,dict(inputs,paper_shadow=selection))
        calls, arm = [], None

        def provider(raw, digest, prepared):
            self.assertEqual((digest,prepared),(S.digest(raw),selection['prepared_sha256']))
            calls.append(raw)
            return arm

        self.enterContext(patch.object(IO,'_native_shadow_ready',side_effect=provider))
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
        original = request.read_bytes()
        now = P.E._time(nr.stamp(15))
        replacement = self.scenario.commission_packet(14,20,'.0007').read_bytes()
        self.hub.commission = replacement
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
        public = self.root/'state/paper_execution_commission/CURRENT.json'
        self.assertEqual(public.read_bytes(),replacement)
        self.assertEqual(request.read_bytes(),original)
        b = rolling()
        self.assertNotEqual(a['package_id'],b['package_id'])
        b_dir = self.root/'packages'/b['package_id']
        original_marker = marker.read_bytes()
        marker.write_bytes(original_marker+b'\n')
        self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
        self.assertFalse(b_dir.exists())
        self.assertEqual(request.read_bytes(),original)
        self.assertNotIn(('POST','/api/research/package'),self.hub.calls)
        marker.write_bytes(original_marker)

        arm = dict(run_id='paper-'+S.digest(calls[0])[:32],public_config_sha256='a'*64)
        self.hub.drop_package_response = True
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.hub.drop_package_response = False
        outbox = self.root/'outbox'/(name+'.queued')
        unknown = outbox.read_bytes()
        state = S.load(outbox)
        self.assertEqual(state['native_package_state'],'UNKNOWN_HOLD_RECEIPT_LOOKUP')
        self.assertEqual(calls,[calls[0]]*3)
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)

        S.atomic(self.config,dict(inputs,paper_shadow=selection,runtime_commission=False))
        resumed = IO.native_prepare_forward_paper(self.root,signer=self.key,opener_factory=lambda:self.hub)
        self.assertEqual(resumed['state'],'FORWARD_PACKAGE_UNKNOWN')
        self.assertEqual(outbox.read_bytes(),unknown)
        self.assertFalse(b_dir.exists())
        S.atomic(self.config,dict(inputs,paper_shadow=selection))
        with patch.object(IO.time,'time',return_value=state['next_attempt_epoch']+1):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertEqual(self.hub.calls.count(('GET','/api/research/package_receipt')),1)
        self.assertEqual(self.last_prepare['paper_selection']['state'],'FORWARD_PACKAGE_VERIFIED')
        self.assertEqual(self.last_prepare['package_id'],b['package_id'])
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_VERIFIED')
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),2)
        self.assertEqual(calls,[calls[0]]*3)
        self.assertEqual(S.file_hash(marker),selection['prepared_sha256'])
        row = S.load(outbox)
        self.assertEqual(row['manifest_sha256'],S.digest(calls[0]))

    def test_exact_selection_never_substitutes_unknown_or_changed_checkpoint(self):
        kw = P.prepare(self.root,**self.inputs)['publish_kwargs']
        checkpoint = kw['outbox_metadata']['checkpoint_id']
        for selected in (dict(self.selector,checkpoint_id=checkpoint[:32]+'f'*32),
                         dict(self.selector,checkpoint_id=checkpoint,prepared_sha256='1'*64)):
            S.atomic(self.config,dict(self.inputs,paper_shadow=selected))
            with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('wrong checkpoint read')):
                self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
            self.assertFalse(self.manifest.exists() or self.signing.exists() or self.outbox.exists())

        selected = dict(self.selector,checkpoint_id=checkpoint)
        S.atomic(self.config,dict(self.inputs,paper_shadow=selected))
        target = self.root/kw['outbox_metadata']['deployment_ref']['path']
        marker = target.with_name('PREPARED.json')
        relocated = marker.with_name('tmp-original.json')
        marker.rename(relocated)
        marker.symlink_to(relocated)
        self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
        marker.unlink()
        relocated.rename(marker)
        with patch.object(S,'now',return_value=kw['not_after']):
            self.assertEqual(self.tick(),'EXPIRED_UNSIGNED')
        target.write_bytes(target.read_bytes()+b'\n')
        self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
        self.assertFalse(self.manifest.exists() or self.signing.exists() or self.outbox.exists())

    def test_exact_selection_cannot_claim_an_already_signed_ordinary_package(self):
        checkpoint = P.prepare(self.root,**self.inputs)['publish_kwargs']['outbox_metadata']['checkpoint_id']
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        originals = (self.outbox.read_bytes(),self.manifest.read_bytes())
        S.atomic(self.config,dict(self.inputs,paper_shadow=dict(self.selector,checkpoint_id=checkpoint)))
        with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('already signed')):
            self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
        self.assertEqual(originals,(self.outbox.read_bytes(),self.manifest.read_bytes()))
        self.assertFalse(self.signing.exists())
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)

    def test_expired_selection_cannot_block_a_distinct_current_package(self):
        now = P.E._time(nr.stamp(12))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        self.enterContext(patch.object(S,'now',side_effect=lambda:now.isoformat()))
        self.enterContext(patch.object(IO,'datetime',Clock))
        self.enterContext(patch.object(nr.pack_new,'datetime',Clock))
        inputs = dict(self.inputs,execution_commission_read=dict(
            account_scope=['LIVE','binance','SYNTHETIC'],reader_source_commit='5'*40))
        self.hub.commission = self.scenario.commission_packet(10,13).read_bytes()
        fresh = IO._native_execution_commission_inputs(self.root,dict(inputs),signer=self.key,
            opener_factory=lambda:self.hub)
        old = P.prepare(self.root,**fresh)['publish_kwargs']
        name = old['package_id']
        marker = (self.root/old['outbox_metadata']['deployment_ref']['path']).with_name('PREPARED.json')
        selection = dict(package_id=name,prepared_sha256=S.file_hash(marker),
            checkpoint_id=old['outbox_metadata']['checkpoint_id'])
        S.atomic(self.config,dict(inputs,paper_shadow=selection))
        with patch.object(IO,'_native_shadow_ready',return_value=None):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
        pending = self.root/'freeze/forward_signing'/(name+'.json')
        original = pending.read_bytes()
        now = P.E._time(nr.stamp(15))
        self.hub.commission = self.scenario.commission_packet(14,20,'.0007').read_bytes()
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertEqual(self.last_prepare['paper_selection']['state'],'EXPIRED_UNSIGNED')
        self.assertNotEqual(self.last_prepare['package_id'],name)
        self.assertFalse((self.root/'packages'/name).exists())
        self.assertEqual(pending.read_bytes(),original)
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)

    def test_exact_selection_rejects_a_different_frozen_purpose_or_fee_mode(self):
        checkpoint = P.prepare(self.root,**self.inputs)['publish_kwargs']['outbox_metadata']['checkpoint_id']
        selected = dict(self.selector,checkpoint_id=checkpoint)
        probe = dict(purpose=P.E.PROBE_KIND,experiment_id=P.E.EXPERIMENT,
            origin_trial_record_id=P.E.ORIGIN,source='SYNTHETIC')
        for profile in (dict(execution_probe=probe),dict(runtime_commission=True)):
            with self.subTest(profile=profile),self.assertRaisesRegex(ValueError,'prepare_selected_profile_changed'):
                P.resume_selected(self.root,selected,package_version=self.inputs['package_version'],**profile)
        self.assertFalse(self.manifest.exists() or self.signing.exists() or self.outbox.exists())

    def test_selected_and_rollover_entries_recheck_the_declared_risk_original(self):
        checkpoint=P.prepare(self.root,**self.inputs)['publish_kwargs']['outbox_metadata']['checkpoint_id']
        selected=dict(self.selector,checkpoint_id=checkpoint)
        selection_id='7'*64
        slot=self.root/'state/native_paper_selections'/(selection_id+'.json')
        S.atomic(slot,dict(selected,selection_id=selection_id,origin_trial_record_id=P.E.ORIGIN))
        original_slot=slot.read_bytes()
        expected='b'*64
        settings=dict(self.inputs['eligibility_inputs'],risk_original_sha256=expected)
        choices=((selected,False),(dict(selection_id=selection_id),True))
        for selection,rollover in choices:
            with self.subTest(rollover=rollover):
                S.atomic(self.config,dict(self.inputs,eligibility_inputs=settings,
                    paper_shadow=selection,paper_shadow_rollover=rollover))
                with patch.object(P,'resume_selected',wraps=P.resume_selected) as resume:
                    self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
                self.assertEqual(resume.call_args.kwargs['risk_original_sha256'],expected)
                self.assertEqual(self.last_prepare['missing'],['original_drawdown_policy_changed'])
                self.assertEqual(slot.read_bytes(),original_slot)
                self.assertFalse(self.manifest.exists() or self.signing.exists() or self.outbox.exists())

    def test_resident_selects_next_unsigned_package_before_first_sign(self):
        now = P.E._time(nr.stamp(12))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        self.enterContext(patch.object(S,'now',side_effect=lambda:now.isoformat()))
        self.enterContext(patch.object(IO,'datetime',Clock))
        self.enterContext(patch.object(nr.pack_new,'datetime',Clock))
        config = dict(self.inputs,runtime_commission=True,execution_commission_read=dict(
            account_scope=['LIVE','binance','SYNTHETIC'],reader_source_commit='5'*40))
        self.hub.commission = self.scenario.commission_packet(10,13).read_bytes()
        S.atomic(self.config,config)
        self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        old_name = self.last_prepare['package_id']
        selection_id = 'a'*64
        control = self.root/'state'/'native_paper_selections'/(selection_id+'.json')
        S.atomic(self.config,dict(config,paper_shadow=dict(selection_id=selection_id)))
        self.assertEqual(self.tick(),'WAIT_NEXT_UNSIGNED_FREEZE')
        self.assertEqual(self.last_prepare['package_id'],old_name)
        self.assertFalse(control.exists())

        now = P.E._time(nr.stamp(15))
        self.hub.commission = self.scenario.commission_packet(14,16,'.0007').read_bytes()
        arm = None
        calls = []
        receipt_reader = Path(__file__).resolve().parents[1]/'deploy/owner_r187/R187_ORIGINAL_FORWARD_RECEIPT_READ.py'
        resolver = runpy.run_path(str(receipt_reader))
        guest = {'__name__': 'readonly_paper_receipt_fixture'}
        exec(resolver['READ'], guest)
        guest['datetime'] = Clock
        read = guest['read_rows']
        with patch.object(IO,'_native_shadow_ready',side_effect=lambda *args: calls.append(args) or arm):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
            record = S.load(control)
            self.assertNotEqual(record['package_id'],old_name)
            self.assertEqual(record['selection_id'],selection_id)
            pending = self.root/'freeze/forward_signing'/(record['package_id']+'.json')
            original = control.read_bytes(),pending.read_bytes()
            pin = S.file_hash(self.config)
            self.assertEqual(record['origin_trial_record_id'],P.E.ORIGIN)
            view = native_paper_host.selection_view(self.root,pin)
            raw,digest,prepared = calls[0]
            self.assertEqual(raw,custody_canonical(S.load(pending)['unsigned_manifest']))
            self.assertEqual((view['package_sha256'],view['prepared_sha256']),(digest,prepared))
            now = P.E._time(nr.stamp(18))
            self.hub.commission = self.scenario.commission_packet(17,25,'.0006').read_bytes()
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
            self.assertEqual(self.last_prepare['paper_selection']['state'],'FORWARD_PACKAGE_WAIT_SHADOW')
            self.assertNotIn(self.last_prepare['package_id'],(old_name,record['package_id']))
            self.assertEqual(original,(control.read_bytes(),pending.read_bytes()))
            self.assertFalse((self.root/'packages'/record['package_id']).exists())
            ordinary_id = self.last_prepare['package_id']
            self.assertIn(ordinary_id, [row['package_id'] for row in read(self.root, [])['rows']
                if row['status'] == 'VERIFIED' and not row['expired']])
            self.assertEqual(read(self.root, [], pin)['rows'], [])
            wait = resolver['wait_original_unique_receipt']
            def fixture_read(_container, excluded, *, paper_config_sha256=None):
                return read(self.root, excluded, paper_config_sha256)
            with patch.dict(wait.__globals__,read_original_forward_rows=fixture_read):
                self.assertEqual(wait('fixture', [], deadline_seconds=0)['package_id'], ordinary_id)
                with self.assertRaisesRegex(RuntimeError, 'ORIGINAL_FORWARD_RECEIPT_NOT_READY_INSPECT'):
                    wait('fixture', [], deadline_seconds=0, paper_config_sha256=pin)
            arm = dict(run_id='paper-'+digest[:32],public_config_sha256='c'*64)
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertEqual(calls,[calls[0]]*3)
        self.assertEqual(S.load(pending)['shadow_arm'],arm)
        self.assertEqual(pending.stat().st_nlink,1)
        self.assertEqual(native_paper_host.selection_view(self.root,pin),view)
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),3)
        with patch.dict(wait.__globals__,read_original_forward_rows=fixture_read):
            chosen = wait('fixture', [], deadline_seconds=0, paper_config_sha256=pin)
        self.assertEqual((chosen['digest'], chosen['paper_selection_id']), (digest, selection_id))
        self.assertEqual(read(self.root, [digest], pin)['rows'], [])
        with self.assertRaisesRegex(ValueError, 'SELECTED_PAPER_FORWARD_CONFIG_CHANGED'):
            read(self.root, [], '0'*64)
        local_rule = self.root/'freeze/feedback_replay_rules'/(digest+'.json')
        original = local_rule.read_bytes()
        local_rule.unlink()
        with self.assertRaisesRegex(ValueError, 'SELECTED_PAPER_REPLAY_ORIGINAL_REQUIRED'):
            read(self.root, [], pin)
        local_rule.write_bytes(original)
        S.atomic(pending, dict(S.load(pending), shadow_arm=dict(arm, public_config_sha256='d'*64)))
        with self.assertRaisesRegex(ValueError, 'SELECTED_PAPER_SIGNING_ORIGINAL_CHANGED'):
            read(self.root, [], pin)
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),3)

    def test_original_signed_before_selecting_is_recovered_without_a_new_signature(self):
        self.enterContext(patch.object(S,'now',return_value=nr.stamp(12)))
        original_atomic=S.atomic
        def fail_outbox(path,value):
            if path==self.outbox:
                raise OSError('interrupted after persisting the original signature')
            return original_atomic(path,value)
        with patch.object(S,'atomic',side_effect=fail_outbox):
            self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
        saved=self.manifest.read_bytes()
        self.assertFalse(self.outbox.exists())
        selector='d'*64
        S.atomic(self.config,dict(self.inputs,paper_shadow=dict(selection_id=selector)))
        with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('original package was already signed')):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
            self.assertEqual(self.tick(),'WAIT_NEXT_UNSIGNED_FREEZE')
        self.assertEqual(self.manifest.read_bytes(),saved)
        self.assertFalse(self.signing.exists())
        self.assertFalse((self.root/'state/native_paper_selections'/(selector+'.json')).exists())
        self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)

    def test_registration_change_cannot_reassign_an_original_pending_or_terminal_selection(self):
        self.enterContext(patch.object(S, 'now', return_value=nr.stamp(12)))
        selection_id = 'd'*64
        original = dict(self.inputs, paper_shadow=dict(selection_id=selection_id), paper_shadow_rollover=True)
        S.atomic(self.config, original)
        slot = self.root/'state/native_paper_selections'/(selection_id+'.json')
        successor = dict(experiment_id='NEXT_EXPERIMENT', origin_trial_record_id='8'*64,
                         baseline_experiment_id='NEXT_BASELINE')
        changed = dict(original, eligibility_inputs=dict(original['eligibility_inputs'], registration_identity=successor))

        def reject_reassignment(slot_bytes):
            S.atomic(self.config, changed)
            with patch.object(P, 'prepare', side_effect=AssertionError('cannot prepare under the old selector')):
                self.assertEqual(self.tick(), 'WAIT_PRIOR_PAPER_REGISTRATION')
            self.assertEqual(slot.read_bytes(), slot_bytes)

        with patch.object(IO, '_native_shadow_ready', return_value=None):
            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_WAIT_SHADOW')
        prior = slot.read_bytes()
        originals = self.signing.read_bytes()
        reject_reassignment(prior)
        self.assertEqual(self.signing.read_bytes(), originals)
        self.assertFalse(self.manifest.exists())
        self.assertEqual(self.hub.calls.count(('POST', '/api/research/package')), 0)

        S.atomic(self.config, original)
        self.hub.drop_package_response = True
        def ready(_, digest, __):
            return dict(run_id='paper-'+digest[:32], public_config_sha256='c'*64)
        with patch.object(IO, '_native_shadow_ready', side_effect=ready):
            self.tick()
        manifest = self.manifest.read_bytes()
        unknown = S.load(self.outbox)
        self.assertEqual(unknown['native_package_state'], 'UNKNOWN_HOLD_RECEIPT_LOOKUP')
        self.hub.drop_package_response = False
        reject_reassignment(prior)
        self.assertEqual(self.manifest.read_bytes(), manifest)
        self.assertEqual(S.load(self.outbox), unknown)
        S.atomic(self.config, original)
        with patch.object(IO.time, 'time', return_value=unknown['next_attempt_epoch']+1):
            self.tick()
        self.assertEqual(S.load(self.outbox)['native_package_state'], 'CONFIRMED')
        self.assertEqual(self.hub.calls.count(('GET', '/api/research/package_receipt')), 1)

        reject_reassignment(prior)
        changed['paper_shadow'] = dict(selection_id='e'*64)
        S.atomic(self.config, changed)
        with patch.object(P, 'prepare', return_value=dict(state='NEEDS_EVIDENCE',
                packages=0, missing=['next_originals'], publish_kwargs=None)) as prepare:
            self.assertEqual(self.tick(), 'NEEDS_EVIDENCE')
            self.assertEqual(prepare.call_args.kwargs['eligibility_inputs']['registration_identity'], successor)
        self.assertEqual(slot.read_bytes(), prior)
        self.assertEqual(self.manifest.read_bytes(), manifest)
        self.assertEqual(self.hub.calls.count(('POST', '/api/research/package')), 1)

    def later_model_exports(self):
        config = S.load(self.config)
        for chosen in config['model_selection']['models'].values():
            old_export = Path(chosen['export_path'])
            model = S.load(old_export)
            model.pop('export_sha256')
            model['trained_timestamp'] += 60
            model['model_version'] = 'test_'+str(model['trained_timestamp'])
            model['export_sha256'] = P.G.F.digest(model)
            later_export = old_export.with_name('later_export.json')
            S.atomic(later_export,model)
            chosen.update(export_path=str(later_export),model_version=model['model_version'])
        S.atomic(self.config,config)
        return S.file_hash(self.config)

    def test_rollover_waits_for_each_paper_and_preserves_the_previous_selection(self):
        self.assert_paper_rollover_respects_original_deadline()

    def test_rejected_paper_keeps_the_original_deadline_floor(self):
        self.hub.package_status = 'REJECTED'
        self.assert_paper_rollover_respects_original_deadline()

    def assert_paper_rollover_respects_original_deadline(self):
        now = P.E._time(nr.stamp(12))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        self.enterContext(patch.object(S,'now',side_effect=lambda:now.isoformat()))
        self.enterContext(patch.object(IO,'datetime',Clock))
        self.enterContext(patch.object(nr.pack_new,'datetime',Clock))
        selector = 'c'*64
        S.atomic(self.config,dict(self.inputs,paper_shadow=dict(selection_id=selector),
            paper_shadow_rollover=True,runtime_commission=True,execution_commission_read=dict(
                account_scope=['LIVE','binance','SYNTHETIC'],reader_source_commit='5'*40)))
        slot = self.root/'state/native_paper_selections'/(selector+'.json')
        self.hub.commission = self.scenario.commission_packet(10,16).read_bytes()
        eligible = set()

        def ready(_raw,digest,_prepared):
            if digest in eligible:
                return dict(run_id='paper-'+digest[:32],public_config_sha256='d'*64)

        with patch.object(IO,'_native_shadow_ready',side_effect=ready):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
            pin = S.file_hash(self.config)
            first = native_paper_host.selection_view(self.root,pin)
            first_slot = slot.read_bytes()
            self.assertTrue(first['rollover'])

            now = P.E._time(nr.stamp(14))
            self.hub.commission = self.scenario.commission_packet(13,26,'.0007').read_bytes()
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
            self.assertEqual(slot.read_bytes(),first_slot)
            self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),0)
            eligible.add(first['package_sha256'])
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
            receipt = self.root/'outbox'/(first['package_id']+'.queued')
            signed = self.root/'packages'/first['package_id']/'manifest.json'
            originals = signed.read_bytes(),receipt.read_bytes()
            now = P.E._time(nr.stamp(18))
            self.hub.commission = self.scenario.commission_packet(17,26,'.0007').read_bytes()

            prepared_before = set((self.root/'freeze/forward').iterdir())
            self.assertEqual(self.tick(),'WAIT_LATER_MODEL_WINDOW')
            self.assertEqual((slot.read_bytes(),signed.read_bytes(),receipt.read_bytes()),
                             (first_slot,*originals))
            self.assertEqual(set((self.root/'freeze/forward').iterdir()),prepared_before)
            self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)

            pin = self.later_model_exports()

            atomic = S.atomic
            def interrupted_replace(path,value):
                if path == slot:
                    raise OSError('SIMULATED_CRASH_AFTER_ARCHIVING_BEFORE_POINTER_REPLACE')
                return atomic(path,value)

            with patch.object(S,'atomic',side_effect=interrupted_replace):
                self.assertEqual(self.tick(),'NEEDS_EVIDENCE')
            archive = slot.with_name(selector+'.'+first['checkpoint_id']+'.json')
            self.assertEqual((slot.read_bytes(),archive.read_bytes()),(first_slot,first_slot))
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_WAIT_SHADOW')
            second = native_paper_host.selection_view(self.root,pin)
            self.assertNotEqual(second['package_sha256'],first['package_sha256'])
            self.assertGreater(P.E._time(second['expires_at']),P.E._time(first['expires_at']))
            self.assertEqual(native_paper_host.selection_view(self.root,pin,first['checkpoint_id']),first)
            self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),1)
            eligible.add(second['package_sha256'])
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
            self.assertEqual(self.hub.calls.count(('POST','/api/research/package')),2)
            rule = S.load(self.root/'freeze/feedback_replay_rules'/(second['package_sha256']+'.json'))
            self.assertEqual(rule['shadow_arm']['run_id'],'paper-'+second['package_sha256'][:32])
            self.assertEqual((signed.read_bytes(),receipt.read_bytes()),originals)

    @unittest.skipUnless(os.geteuid()==0, 'Root-owned paper observer fixture')
    def test_later_model_replaces_only_unclaimed_already_selected_equal_expiry(self):
        self.assert_later_model_replaces_only_unclaimed_equal_expiry()

    @unittest.skipUnless(os.geteuid()==0, 'protected source requires root fixture')
    def test_rejected_predecessor_allows_repair_of_unclaimed_equal_expiry(self):
        self.hub.package_status = 'REJECTED'
        self.assert_later_model_replaces_only_unclaimed_equal_expiry()

    def assert_later_model_replaces_only_unclaimed_equal_expiry(self):
        from types import SimpleNamespace

        now = P.E._time(nr.stamp(12))

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        self.enterContext(patch.object(S,'now',side_effect=lambda: now.isoformat()))
        self.enterContext(patch.object(IO,'datetime',Clock))
        self.enterContext(patch.object(nr.pack_new,'datetime',Clock))
        selector = 'c'*64
        S.atomic(self.config,dict(self.inputs,paper_shadow=dict(selection_id=selector),
            paper_shadow_rollover=True,runtime_commission=True,execution_commission_read=dict(
                account_scope=['LIVE','binance','SYNTHETIC'],reader_source_commit='5'*40)))
        slot = self.root/'state/native_paper_selections'/(selector+'.json')
        root_share = self.root/'test-papers'/'native_frozen_rounds'
        root_share.mkdir(parents=True)
        self.enterContext(patch.object(paper, 'PAPER_SHARED_STATE', root_share))
        statvfs = os.statvfs
        self.enterContext(patch.object(os, 'statvfs', side_effect=lambda path:
            SimpleNamespace(f_flag=os.ST_RDONLY) if path in (root_share.parent, root_share) else statvfs(path)))
        self.hub.commission = self.scenario.commission_packet(10,16).read_bytes()
        eligible = set()
        prepare = P.prepare

        def ready(_raw, digest, _prepared):
            if digest in eligible:
                return dict(run_id='paper-'+digest[:32],public_config_sha256='d'*64)

        with patch.object(IO, '_native_shadow_ready', side_effect=ready):
            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_WAIT_SHADOW', self.last_prepare)
            first = native_paper_host.selection_view(self.root, S.file_hash(self.config))
            eligible.add(first['package_sha256'])
            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_QUEUED')
            signed = self.root/'packages'/first['package_id']/'manifest.json'
            receipt = self.root/'outbox'/(first['package_id']+'.queued')
            now = P.E._time(nr.stamp(18))
            self.hub.commission = self.scenario.commission_packet(17,26,'.0007').read_bytes()
            # Recreate the older deployed selector that populated B before
            # the future equal-deadline prevention existed.
            def legacy_prepare(root, **kwargs):
                kwargs.pop('successor_after', None)
                return prepare(root, **kwargs)
            with patch.object(P, 'prepare', side_effect=legacy_prepare):
                self.assertEqual(self.tick(), 'FORWARD_PACKAGE_WAIT_SHADOW', self.last_prepare)
            stalled = native_paper_host.selection_view(self.root, S.file_hash(self.config))
            self.assertNotEqual(stalled['package_sha256'], first['package_sha256'])
            self.assertEqual(stalled['expires_at'], first['expires_at'])
            stalled_body = slot.read_bytes()
            request = self.root/'freeze/forward_signing'/(stalled['package_id']+'.json')
            old_bytes = [p.read_bytes() for p in (signed, receipt, request)]
            self.assertEqual(self.tick(), 'WAIT_LATER_MODEL_WINDOW')
            self.assertEqual(slot.read_bytes(), stalled_body)
            pin = self.later_model_exports()

            # A claimed book or lack of a fresh original predecessor is a hold.
            existing_book = root_share/stalled['package_sha256']
            existing_book.mkdir()
            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_WAIT_SHADOW', self.last_prepare)
            self.assertEqual(slot.read_bytes(), stalled_body)
            existing_book.rmdir()
            eligible.clear()
            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_WAIT_SHADOW', self.last_prepare)
            self.assertEqual(slot.read_bytes(), stalled_body)
            eligible.add(first['package_sha256'])

            # Publication uncertainty appearing after preparation but before
            # the locked pointer move cannot be left behind.
            possible_signature = self.root/'packages'/(stalled['package_id']+'.zip')
            def later_prepare(root, **kwargs):
                result = prepare(root, **kwargs)
                possible_signature.write_bytes(b'test-only unknown original')
                return result
            with patch.object(P, 'prepare', side_effect=later_prepare):
                self.assertEqual(self.tick(), 'WAIT_ORIGINAL_UNSIGNED_PAPER')
            self.assertEqual(slot.read_bytes(), stalled_body)
            possible_signature.unlink()

            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_WAIT_SHADOW', self.last_prepare)
            selected = native_paper_host.selection_view(self.root, pin)
            self.assertGreater(P.E._time(selected['expires_at']), P.E._time(stalled['expires_at']))
            self.assertEqual(native_paper_host.selection_view(self.root, pin, stalled['checkpoint_id']), stalled)
            self.assertEqual(native_paper_host.selection_view(self.root, pin, first['checkpoint_id']), first)
            self.assertEqual([p.read_bytes() for p in (signed, receipt, request)], old_bytes)
            self.assertEqual(self.hub.calls.count(('POST','/api/research/package')), 1)
            eligible.add(selected['package_sha256'])
            self.assertEqual(self.tick(), 'FORWARD_PACKAGE_QUEUED')
            self.assertEqual(self.hub.calls.count(('POST','/api/research/package')), 2)

    def test_other_selected_package_leaves_ordinary_publication_available(self):
        S.atomic(self.config,dict(self.inputs,paper_shadow=dict(self.selector,package_id='other')))
        with patch.object(IO,'_native_shadow_ready',side_effect=AssertionError('unexpected reader')):
            self.assertEqual(self.tick(),'FORWARD_PACKAGE_QUEUED')
        self.assertTrue(self.manifest.exists() and self.outbox.exists())
        self.assertFalse(self.signing.exists())


@unittest.skipUnless(os.geteuid()==0,'root-authored isolated fixture required')
class RootReadiness(unittest.TestCase):
    def test_control_and_time_are_pinned_before_selection(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        with TemporaryDirectory() as temporary:
            share = Path(temporary).resolve()/'shared'
            self.enterContext(patch.object(paper,'PAPER_SHARED_STATE',share))
            now = datetime.now(timezone.utc).replace(microsecond=0)
            stamp = lambda t:t.isoformat().replace('+00:00','Z')
            unsigned = S.canonical(dict(generated_at=stamp(now-timedelta(seconds=5)),
                                        expires_at=stamp(now+timedelta(minutes=1))))
            package, prepared = S.digest(unsigned), 'b'*64
            control = share/package/package/'control'
            control.mkdir(mode=0o750,parents=True)
            gate = dict(run_id='paper-'+package[:32],package_sha256=package,observed_at=stamp(now),
                        valid_until=stamp(now+timedelta(seconds=15)),reconciliation='PASS')
            gate_path, ready_path = control/'entry_gate.json',control/'shadow_ready.json'
            gate_path.write_bytes(S.canonical(gate))
            ready = dict(gate, schema_version=1,state='RUNNING_KEYLESS_TEST',prepared_sha256=prepared,
                public_config_sha256='a'*64,control_sha256=S.file_hash(gate_path),engine='2026.10',
                engine_image=LOCAL_IMAGE,dry_run=True,exchange_credentials_present=False)
            del ready['reconciliation']
            ready_path.write_bytes(S.canonical(ready))
            def read():
                return IO._native_shadow_ready(unsigned,package,prepared)
            self.assertIsNone(read())  # Synthetic staging is on a writable filesystem.
            self.enterContext(patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)))
            self.assertEqual(read(),dict(run_id=gate['run_id'],public_config_sha256='a'*64))
            for changed in (dict(prepared_sha256='c'*64),dict(package_sha256='e'*64),
                            dict(run_id='other'),dict(exchange_credentials_present=True),dict(schema_version=True)):
                ready_path.write_bytes(S.canonical(dict(ready,**changed)))
                self.assertIsNone(read())
            for observed,valid in ((-20,-5),(2,12),(0,20),(-10,1)):
                voter=dict(gate,observed_at=stamp(now+timedelta(seconds=observed)),valid_until=stamp(now+timedelta(seconds=valid)))
                gate_path.write_bytes(S.canonical(voter))
                ready_path.write_bytes(S.canonical(dict(ready,observed_at=voter['observed_at'],valid_until=voter['valid_until'],
                                                        control_sha256=S.file_hash(gate_path))))
                self.assertIsNone(read())
            ready_path.write_bytes(S.canonical(ready))
            self.assertIsNone(read())  # Current control bytes differ from the READY digest.
            gate_path.write_bytes(S.canonical(gate))
            control.chmod(0o770)
            self.assertIsNone(read())
            control.chmod(0o750)
            ready_path.rename(control/'original.json')
            ready_path.symlink_to(control/'original.json')
            self.assertIsNone(read())
