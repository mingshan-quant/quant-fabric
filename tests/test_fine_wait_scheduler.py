"""The original owner may prepare a diagnostic request only on a safe wait."""
from contextlib import nullcontext
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HERE),str(HERE/'core/producer'),str(HERE/'producer')]
import loop as L
from producer import fine_analysis_bridge as B, runtime_context_v1 as R


class FineWaitSchedulerTest(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'QF_LOCAL_RESEARCH_ONLY':'1'})
        self.env.start();self.addCleanup(self.env.stop)
    def test_progress_and_nonwait_never_scan(self):
        with patch.object(B,'advance_one') as advance:
            self.assertEqual(L._fine_when_waiting('/tmp','PROGRESS'),'PROGRESS')
            self.assertEqual(L._fine_when_waiting('/tmp','DOWNLOAD_RUNNING'),'DOWNLOAD_RUNNING')
        advance.assert_not_called()
    def test_pause_or_pressure_leave_original_wait(self):
        with patch.object(B,'advance_one') as advance,patch.object(L.S,'control',return_value={'pause_new':True}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_PAUSE'),'WAIT_PAUSE')
        advance.assert_not_called()
        with patch.object(B,'advance_one') as advance,patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':False}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        advance.assert_not_called()
    def test_one_creation_advances_but_failure_preserves_wait(self):
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'CREATED_OR_RECOVERED'}) as advance:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_HOST_CHILD_CAPACITY'),'FINE_PROGRESS|WAIT_HOST_CHILD_CAPACITY')
            advance.assert_called_once_with('/tmp',minimum_trades=30)
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',side_effect=ValueError('broken')):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'INSPECT'}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'NO_CANDIDATES'}):
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
    def test_other_resident_mode_never_scans(self):
        with patch.dict(os.environ,{'QF_LOCAL_RESEARCH_ONLY':'0'}),patch.object(B,'advance_one') as advance:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        advance.assert_not_called()
    def test_retry_status_is_observable_without_replacing_wait(self):
        with patch.object(L.S,'control',return_value={'pause_new':False}),patch.object(L,'guardrails',return_value={'ok':True}),patch.object(B,'advance_one',return_value={'state':'WAIT_FINE_RETRY','candidates':2}),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L.S,'observe_changed') as observe:
            self.assertEqual(L._fine_when_waiting('/tmp','WAIT_RESOURCE'),'WAIT_RESOURCE')
        observe.assert_called_once_with('/tmp',fine_status='WAIT_FINE_RETRY',fine_candidates=2)

    def test_native_loop_prioritizes_original_and_invokes_on_wait(self):
        with patch.object(R,'native_policy'),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L,'_native_before_registered',return_value=('PROGRESS',None)),patch.object(L,'_fine_when_waiting') as fine:
            self.assertEqual(L.native_iteration('/tmp'),'PROGRESS')
            fine.assert_not_called()
        with patch.object(R,'native_policy'),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L,'_native_before_registered',return_value=(None,None)),patch.object(L,'_native_registered_evaluation',return_value=None),patch.object(L,'_native_after_registered',return_value='WAIT_RESOURCE'),patch.object(L,'_fine_when_waiting',return_value='PROGRESS') as fine:
            self.assertEqual(L.native_iteration('/tmp'), 'WAIT_RESOURCE')
            fine.assert_not_called()
            self.assertEqual(L.native_iteration('/tmp', research_only=True), 'PROGRESS')
            fine.assert_called_once_with(Path('/tmp'), 'WAIT_RESOURCE')
    def test_fine_progress_keeps_original_wait_and_error_fields(self):
        from producer import native_daily_summary as daily
        class Stop:
            def __init__(self):self.calls=0
            def is_set(self):
                self.calls+=1
                return self.calls>1
            def wait(self,_):raise AssertionError('fine progress should immediately continue')
        with patch.object(R,'native_mode',return_value=True),patch.object(R,'bootstrap_native'),patch.object(L.S,'lock',return_value=nullcontext()),patch.object(L,'snapshot_writes',return_value=nullcontext()),patch.object(L,'native_iteration',return_value='FINE_PROGRESS|WAIT_RESOURCE'),patch.object(L.S,'observe') as observe,patch.object(daily,'write_operational_snapshot'):
            L.native_resident('/tmp',research_only=True,stop=Stop())
        args=observe.call_args.kwargs
        self.assertEqual(args['action'],'WAIT_RESOURCE')
        self.assertEqual(args['fine_preparation'],'PREPARED')
        self.assertEqual(args['next_check_seconds'],0)
        self.assertNotIn('native_error',args)
        self.assertNotIn('native_reason',args)

    def test_signed_resident_keeps_original_observation_fields(self):
        class Stop:
            calls = 0
            def is_set(self):
                self.calls += 1
                return self.calls > 1
        with patch.object(R, 'native_mode', return_value=True), patch.object(R, 'bootstrap_native'), \
             patch.object(R.C, 'research_queue', return_value=None), patch.object(L.S, 'lock', return_value=nullcontext()), \
             patch.object(L, 'snapshot_writes', return_value=nullcontext()), patch.object(L, 'SideWork'), \
             patch.object(L, 'native_iteration', return_value='PROGRESS') as iteration, patch.object(L.S, 'observe') as observe:
            L.native_resident('/tmp', signer=object(), opener=object(), stop=Stop())
        self.assertFalse(iteration.call_args.kwargs['research_only'])
        self.assertEqual(set(observe.call_args.kwargs),
                         {'action', 'native_error', 'native_reason', 'checked_at', 'next_check_seconds'})


if __name__=='__main__':unittest.main()
