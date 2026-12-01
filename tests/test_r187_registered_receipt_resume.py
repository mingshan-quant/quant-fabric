"""Resume only an independently received four-pair package from its original Mini switch."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


class RegisteredReceiptResume(unittest.TestCase):
    def setUp(self):
        path=Path(__file__).resolve().parents[1]/'deploy/owner_r187/OWNER_R187_COORDINATED_ADOPT.py'
        spec=importlib.util.spec_from_file_location('registered_resume',path)
        self.local=local=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(local)
        self.root=local.OUT=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        local.HEALTHY_REFRESH_PLAN_SHA256='c'*64
        self.old,self.new='1'*64,'2'*64
        self.meta,self.plan,self.config,self.fee=('a'*64,'b'*64,'d'*64,'e'*64)
        self.prereg='3'*64
        self.source='4'*40
        pin=lambda value:hashlib.sha256(value).hexdigest()
        raw=json.dumps(dict(source_commit=self.source,forward_prepare={'sha256':self.config})).encode()
        (self.root/'RESIDENT_FIXED.json').write_bytes(raw)
        self.profile=dict(old_container_id=self.old,new_container_id=self.new)
        pairs=['BNB/USDT:USDT','BTC/USDT:USDT','ETH/USDT:USDT','SOL/USDT:USDT']
        query=dict(account_scope=['LIVE','binance','TEST_ONLY'],reader_source_commit=self.source)
        fee=dict(query,producer_id='research-01',obtained_pairs=pairs,sha256=self.fee,
                 state='CURRENT_EXECUTION_FEE_PUBLISHED',cache_published=True)
        refresh=dict(registered_rule={'prereg_sha256':self.prereg,'start':'2000-01-01T00:00:00Z',
            'end':'2100-01-01T00:00:00Z','policy':{'rule_probe':{'plan_sha256':'8'*64}}},
            config_sha256=pin(raw),source_commit=self.source,profile=self.profile,pairs=pairs,
            commission_read=query,producer_id='research-01',paper_forward_config_sha256=self.config,
            new_container_id=self.new,plan_sha256=local.HEALTHY_REFRESH_PLAN_SHA256)
        public=dict(old_run='before',old_package_sha256='6'*64,source_commit=self.source,
                    api_loaded_source_required_later='7'*40)
        self.intent=dict(hub=dict(public=public,meta_sha256=self.meta,current_predecessor_plan_sha256=self.plan),
                         healthy_refresh=refresh,mini=self.profile,forward_outbox_before={'rows':[{'digest':'previous'}]})
        self.ready=dict(state='HUB_OBSERVING_READY_FOR_REGISTERED_MINI',parent_stopped=False,start_fence_armed=False,
            entries_closed=True,meta_sha256=self.meta,source_commit=self.source,receiver_source_commit='7'*40,
            old_run_id='before',original={'run_id':'before','package_sha256':public['old_package_sha256'],
            'parent_invocation':'f'*32,'parent_pid':42,'child':{'generation':'one'}},rule_plan_sha256='8'*64,
            current_execution_commission=fee,atUTC='2026-12-01T12:00:00Z',publication_until='2026-12-01T12:09:00Z')
        self.packet=dict(digest='5'*64,archive_sha256='9'*64,receipt_id='package-'+'5'*64,expires_at='2100-01-01T00:00:00Z')
        ready_sha=pin(json.dumps(self.ready,sort_keys=True,separators=(',',':')).encode())
        self.hub=dict(state='ORIGINAL_OBSERVING_VERIFIED_RECEIPT_READONLY',financial_write=False,
            original_ready_sha256=ready_sha,ready=self.ready,packet=self.packet,
            before_post_meta_sha256=self.meta,current_predecessor_plan_sha256=self.plan,old_run='before',source_commit=self.source)
        self.row=dict(self.packet,expired=False,status='VERIFIED',paper_selection_id=self.prereg,received_at='2026-12-01T12:02:00Z')
        self.reader=Mock(return_value={'rows':[self.row]})
        self.running={self.old:False,self.new:True}
        switch={'_switch_bindings':lambda p:(None,self.root,self.old,self.new,pin(raw),None,None),
                'inspect':lambda cid:{'State':{'Running':self.running[cid]}}}
        self.enterContext(patch.object(local,'healthy_refresh_profile',return_value=self.profile))
        helpers={'R187_ORIGINAL_FORWARD_RECEIPT_READ.py':{'read_original_forward_rows':self.reader},
                 'R187_MINI_OWNER_SWITCH_DRAFT.py':switch}
        self.enterContext(patch.object(local,'original',side_effect=helpers.__getitem__))
        self.events=[self.ready,{'phase':'MINI_SWITCHED','loaded':{'source_commit':self.source}},
                     {'state':'UNKNOWN_INSPECT_NO_REPLAY','last_phase':'MINI_SWITCHED_WAIT_ORIGINAL_RECEIPT'}]
        self.write_events()

    def write_events(self):
        (self.root/'OWNER_R187_COORDINATED_PHASES.jsonl').write_text(
            ''.join(json.dumps(event)+'\n' for event in self.events))

    def check(self):
        response=subprocess.CompletedProcess([],0,json.dumps(self.hub).encode(),b'')
        with patch.object(self.local.subprocess,'run',return_value=response):
            return self.local.current_resume_precheck(self.intent)

    def test_one_current_receipt_precheck_and_resume_no_second_delivery(self):
        check=self.check()
        self.reader.assert_called_once_with(self.new,{'previous'},paper_config_sha256=self.config,expected_fee_sha256=self.fee)
        self.assertEqual(check['state'],'CURRENT_OBSERVING_ORIGINAL_RECEIPT_READONLY_READY')
        self.assertFalse((self.root/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').exists())
        frames=[dict(state='ORIGINAL_VERIFIED_RECEIPT_HELD',packet=self.packet,original_ready_sha256=self.hub['original_ready_sha256']),
                dict(state='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM')]
        with patch.object(self.local.subprocess,'run',return_value=subprocess.CompletedProcess([],0,
                '\n'.join(json.dumps(f) for f in frames).encode(),b'')) as ssh,patch('builtins.print'):
            self.assertEqual(self.local.resume_current_hold(check),frames[1])
            self.assertEqual(json.loads(ssh.call_args.kwargs['input']),self.packet)
            code=shlex.split(ssh.call_args.args[0][-1])[-1]
            self.assertIn("'_EXPECTED_OBSERVING_READY_SHA256': "+repr(self.hub['original_ready_sha256']),code)
            with self.assertRaises(FileExistsError):self.local.resume_current_hold(check)
            self.assertEqual(ssh.call_count,1)
        self.assertEqual(json.loads((self.root/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').read_text()),self.row)

    def test_unknown_return_or_other_applied_identity_cannot_be_reported_as_this_run(self):
        check=self.check()
        applied=dict(state='ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY',
                     packet=dict(self.packet,digest='0'*64),original_ready_sha256=self.hub['original_ready_sha256'])
        with patch.object(self.local.subprocess,'run',return_value=subprocess.CompletedProcess(
                [],0,json.dumps(applied).encode(),b'')) as ssh:
            with self.assertRaisesRegex(RuntimeError,'APPLIED_IDENTITY_UNKNOWN'):
                self.local.resume_current_hold(check)
            with self.assertRaisesRegex(RuntimeError,'WAIT_OR_READY_CHANGED'):
                self.check()
            self.assertEqual(ssh.call_count,1)
        self.assertFalse((self.root/'OWNER_R187_COORDINATED_RESULT.json').exists())

    def test_unknown_or_mismatched_receipt_and_phase_cannot_resume(self):
        for target,key,value,error in [
            (self.running,self.old,True,'SWITCHED_PUBLISHER_CHANGED'),
            (self.running,self.new,False,'SWITCHED_PUBLISHER_CHANGED'),
            (self.hub,'original_ready_sha256','0'*64,'WAIT_OR_READY_CHANGED'),
            (self.row,'digest','0'*64,'TIMELY_RECEIPT_MISMATCH'),
            (self.row,'status','UNKNOWN','AMBIGUOUS_OR_MISSING'),
            (self.row,'expired',True,'AMBIGUOUS_OR_MISSING'),
            (self.row,'received_at',self.ready['publication_until'],'TIMELY_RECEIPT_MISMATCH')]:
            with self.subTest(key=key,value=value),patch.dict(target,{key:value}),self.assertRaisesRegex(RuntimeError,error):
                self.check()
        self.events.append({'last_phase':'EXACT_PACKAGE_HUB_PREPARE_COMMIT_REQUESTED','state':'UNKNOWN_INSPECT_NO_REPLAY'})
        self.write_events()
        with self.assertRaisesRegex(RuntimeError,'WAIT_OR_READY_CHANGED'):self.check()
