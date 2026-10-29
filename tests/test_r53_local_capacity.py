"""Synthetic full local outbox must wait, not impersonate another parent."""
from pathlib import Path
import contextlib,io,os,sys,tempfile,unittest
from unittest.mock import patch
BASE=Path(__file__).resolve().parents[1];sys.path[:0]=[str(BASE/'core/producer'),str(BASE/'producer')]
import supply_core as S
import loop as L
import runtime_context_v1 as R

class Capacity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.env=patch.dict(os.environ,QF_LOCAL_RESEARCH_ONLY='1');self.env.start();self.addCleanup(self.env.stop)
        self.job={'item':'1','candidate_hash':'a'*64,'attempt_id':'SYNTHETIC','param_id':'P1','status':'RESULT_READY'}
        self.result={'research_status':'COMPLETE','candidate_hash':self.job['candidate_hash'],'attempt_id':'SYNTHETIC','input_binding':{'synthetic':True}}
        S.atomic(self.root/'items/1/result.json',self.result)
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        S.atomic(self.root/'freeze/rules.json',{'ranges':{'in_sample':'20250601-20260228'}})
    def test_full_count_keeps_result_ready_and_does_not_claim(self):
        p=self.root/'local_outbox/old.json';S.atomic(p,{'synthetic':True});old=p.read_bytes()
        with patch.object(R,'MAX_LOCAL_RESULTS',1):
            value=L.iteration(self.root,run=lambda *x:self.fail('no research'),guard=lambda *x:self.fail('no new admission'))
        self.assertEqual(value,'WAIT_CAPACITY');self.assertEqual(S.jobs(self.root)[0]['status'],'RESULT_READY')
        self.assertEqual(p.read_bytes(),old);state=S.load(self.root/'state/continuation.json')
        self.assertEqual(state['local_outbox']['state'],'FULL');self.assertEqual(state['local_outbox']['next_check_seconds'],30)
    def test_projected_raw_bytes_are_charged_before_write(self):
        # Learn this synthetic reference's exact encoded size, then use a new
        # root state with an existing reference just below the byte ceiling.
        R.local_result(self.root,self.job);target=next((self.root/'local_outbox').glob('*.json'));raw=target.read_bytes();target.unlink()
        p=self.root/'local_outbox/old.json';p.write_bytes(b'{}\n')
        with patch.object(R,'MAX_LOCAL_BYTES',len(raw)+2):
            with self.assertRaisesRegex(BlockingIOError,'local_outbox_capacity'):R.local_result(self.root,self.job)
        self.assertFalse(target.exists());self.assertEqual(p.read_bytes(),b'{}\n')
    def test_existing_reference_at_limit_is_idempotent(self):
        R.local_result(self.root,self.job);p=next((self.root/'local_outbox').glob('*.json'));raw=p.read_bytes()
        with patch.object(R,'MAX_LOCAL_RESULTS',1),patch.object(R,'MAX_LOCAL_BYTES',len(raw)):
            R.local_result(self.root,self.job)
        self.assertEqual(p.read_bytes(),raw)
    def test_full_without_pending_result_also_blocks_new_claims(self):
        R.local_result(self.root,self.job)
        with patch.object(R,'MAX_LOCAL_RESULTS',1):
            self.assertEqual(L.iteration(self.root,guard=lambda *x:self.fail('no admission')),'WAIT_CAPACITY')
    def test_resident_wait_rechecks_after_30_seconds_not_successful_exit(self):
        argv=['loop','--root',str(self.root),'--resident'];waits=[]
        def sleep(value):waits.append(value);raise KeyboardInterrupt('finite fixture stop')
        with patch.object(sys,'argv',argv),patch.object(L,'iteration',return_value='WAIT_CAPACITY'),patch.object(L.time,'sleep',side_effect=sleep):
            with self.assertRaises(KeyboardInterrupt):L.main()
        self.assertEqual(waits,[30])
    def test_inner_blocking_error_is_not_reported_as_existing_parent(self):
        stdout=io.StringIO()
        with patch.object(sys,'argv',['loop','--root',str(self.root)]),patch.object(L,'iteration',side_effect=BlockingIOError('inner-fault')),contextlib.redirect_stdout(stdout):
            with self.assertRaisesRegex(BlockingIOError,'inner-fault'):L.main()
        self.assertNotIn('existing_loop_already_running',stdout.getvalue())

if __name__=='__main__':unittest.main(verbosity=2)
