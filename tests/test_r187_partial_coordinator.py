"""Partial-attempt routing using real records/pipes; all external effects mocked."""
import contextlib
import copy
import io
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_r187_uninitialized_successor as previous


class PartialCoordinator(unittest.TestCase):
    def setUp(self):
        self.f=previous.ExistingPublisherContinuation('test_wait_or_applied_is_not_a_new_financial_action')
        self.f.setUp();self.addCleanup(self.f.doCleanups);self.o=self.f.o
        self.folder=self.f.root/'R187_FAILED_SELECTED_SUCCESSOR';self.folder.mkdir()
        self.prior=b'original completed switch; preserved, never overwritten'
        (self.folder/'OWNER_R187_RESUME_INTENT.json').write_bytes(self.prior)
        self.fee={'producer_id':'research-01','account_scope':['LIVE','binance','frozen-account'],
            'reader_source_commit':'e'*40,'obtained_pairs':['ETH/USDT:USDT','SOL/USDT:USDT'],
            'state':'CURRENT_EXECUTION_FEE_PUBLISHED','cache_published':True,'valid_until':'2099-01-01T00:00:00Z'}
        self.details={'state':'PARTIAL_PUBLISHER_READONLY_PRECHECKED_NOT_STARTED',
            'new_container_id':'cold-841','config_sha256':'f'*64,'producer_id':'research-01',
            'commission_read':{'account_scope':self.fee['account_scope'],'reader_source_commit':'e'*40},
            'pairs':self.fee['obtained_pairs'],'trade_horizon':60,'forward_rows':[]}
        self.f.hub.update(target_policy={'algorithm':'FORECAST_HORIZON_EXPOSURE_V1',
            'horizon_minutes':60,'prediction_column':'&-return_60m'},current_execution_commission=self.fee)
        self.f.mini.update(PARTIAL_BINDING={'intent_sha256':self.o.sha(self.prior)},
            partial_refresh_precheck=Mock(return_value=self.details),partial_refresh_switch=Mock())
        self.switch={'synthetic_readonly_switch_namespace':True}

    def imports(self,name):
        return self.switch if name=='R187_MINI_OWNER_SWITCH_DRAFT.py'else self.f.imports(name)

    def check(self):
        response=SimpleNamespace(returncode=0,stdout=json.dumps(self.f.hub).encode(),stderr=b'')
        with patch.object(self.o,'original',side_effect=self.imports),\
             patch.object(self.o.subprocess,'run',return_value=response):
            return self.o.published_resume_precheck()

    def test_final_readonly_driver_name_is_bound_without_overwriting_original(self):
        with patch.object(self.o,'HUB_RESUME_DRIVER_NAME','R187_OWNER_HUB_RESUME_R418.py'),\
             patch.object(self.o,'HUB_RESUME_DRIVER_SHA256','f'*64):
            command=self.o.remote_argv('--resume-precheck')
        self.assertIn('/R187_OWNER_HUB_RESUME_R418.py',command[-1])
        self.assertIn('f'*64,command[-1]);self.assertIn('--resume-precheck',command[-1])

    def test_precheck_uses_failed_partial_instead_of_claiming_old_publisher_healthy(self):
        check=self.check()
        self.assertEqual(check['state'],'SAME_ENVIRONMENT_PARTIAL_PUBLISHER_READONLY_READY')
        self.assertFalse(check['financial_write']);self.assertIs(check['partial_refresh'],self.details)
        self.f.mini['partial_refresh_precheck'].assert_called_once_with(self.switch,self.f.pub,[self.f.old])
        self.f.mini['running_precheck'].assert_not_called();self.f.mini['repair'].assert_not_called()
        self.f.pub['read_original_forward_rows'].assert_not_called()

    def test_changed_prior_attempt_or_receiver_policy_never_falls_back_to_old_running_path(self):
        intent=self.folder/'OWNER_R187_RESUME_INTENT.json';intent.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError,'PARTIAL_ORIGINAL_LOCAL_INTENT_CHANGED'):self.check()
        intent.write_bytes(self.prior)
        for change in ({'horizon_minutes':15},{'prediction_column':'wrong'},{'algorithm':'other'}):
            old=copy.deepcopy(self.f.hub['target_policy']);self.f.hub['target_policy'].update(change)
            with self.subTest(change=change),self.assertRaisesRegex(RuntimeError,'PARTIAL_TARGET_POLICY_OR_READER_CHANGED'):
                self.check()
            self.f.hub['target_policy']=old
        self.f.mini['running_precheck'].assert_not_called()

    def process(self,frame):
        r,w=os.pipe();os.write(w,(json.dumps(frame)+'\n').encode());os.close(w)
        stdout=os.fdopen(r,'rb');self.addCleanup(stdout.close);sent=[]
        class Input(io.BytesIO):
            def write(self,raw):sent.append(raw);return super().write(raw)
        process=SimpleNamespace(stdout=stdout,stdin=Input(),returncode=0,poll=lambda:0,terminate=Mock())
        process.communicate=lambda **_:(json.dumps({'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM'}).encode(),None)
        return process,sent

    def frame(self):
        return dict(state='HUB_HELD_READY_FOR_EXISTING_MINI',source_commit='e'*40,old_run_id='old-failed',
            parent_stopped=True,child_quiet=True,child_managing=False,entries_closed=True,
            start_fence_armed=True,intake_ready=True,receiver_source_commit='d'*40,current_execution_commission=self.fee)

    def test_one_original_root_session_repairs_partial_then_forwards_one_original_receipt(self):
        check=self.check();order=[];process,sent=self.process(self.frame())
        (self.folder/'OWNER_R187_HUB_RESUME.stderr').write_bytes(b'original failed attempt\n')
        self.f.mini['partial_refresh_switch'].side_effect=lambda *a,**kw:(order.append('partial-switch')or{'new_container_id':'cold-841'})
        def receipt(*a,**kw):
            self.assertEqual(a,('cold-841',[self.f.old]));order.append('original-receipt');return self.f.receipt
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o,'original',side_effect=self.imports),\
             patch.object(self.o.subprocess,'Popen',side_effect=lambda *a,**kw:(order.append('root-resume')or process))as start,\
             patch.dict(self.f.pub,{'wait_original_unique_receipt':Mock(side_effect=receipt)}),\
             contextlib.redirect_stdout(io.StringIO()):
            self.o.adopt(continuation=True)
        self.assertEqual(order,['root-resume','partial-switch','original-receipt']);self.assertEqual(start.call_count,1)
        self.assertEqual(len(sent),1);self.assertEqual(json.loads(sent[0])['digest'],self.f.new)
        self.assertEqual((self.folder/'OWNER_R187_RESUME_INTENT.json').read_bytes(),self.prior)
        self.assertTrue((self.folder/'OWNER_R187_PARTIAL_RESUME_INTENT.json').exists())
        self.assertTrue((self.folder/'OWNER_R187_HUB_RESUME.stderr').read_bytes().startswith(b'original failed attempt\n'))
        self.f.mini['repair'].assert_not_called()
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o.subprocess,'Popen')as again:
            with self.assertRaisesRegex(RuntimeError,'PARTIAL_ATTEMPT_ALREADY_EXISTS_INSPECT_NO_REPLAY'):
                self.o.adopt(continuation=True)
        again.assert_not_called()

    def test_invalid_root_frame_cannot_request_any_host_repair(self):
        check=self.check();frame=dict(self.frame(),child_quiet=False);process,_=self.process(frame)
        with patch.object(self.o,'resume_precheck',return_value=check),patch.object(self.o,'original',side_effect=self.imports),\
             patch.object(self.o.subprocess,'Popen',return_value=process),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,'HUB_HOLD_NOT_CONFIRMED_INSPECT'):
                self.o.adopt(continuation=True)
        self.f.mini['partial_refresh_switch'].assert_not_called()

