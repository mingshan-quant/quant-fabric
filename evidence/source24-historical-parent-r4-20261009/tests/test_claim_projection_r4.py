"""Affected delta only; original R3 failures and suite remain frozen."""
import copy,json,sqlite3,unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_historical_observation import HistoricalObservation,supply

class ClaimProjection(HistoricalObservation):
    def add_running(self):
        running={**self.claim,'status':'running','running_at':'SYNTHETIC',
                 'running_by':'SYNTHETIC'}
        self.claim['claimed_by']='SYNTHETIC'
        self.update_row(11,self.claim)
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO outbox VALUES(?,?,?,?)',
                (str(self.root/'14_ledgers/tasks.jsonl'),json.dumps(running),11,1))
        # running includes the same claimed_by identity in the actual event.
        running['claimed_by']='SYNTHETIC'
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=11 AND ordinal=1',
                      (json.dumps(running),))
        return running

    def test_real_controller_same_commit_claimed_running(self):
        self.add_running()
        result=self.select()
        self.assertEqual(result[2]['execution_eligible'],False)

    def test_same_commit_params_conflict_rejects(self):
        row=self.add_running();row['params']=copy.deepcopy(row['params'])
        row['params']['task_mutation']='SYNTHETIC'
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=11 AND ordinal=1',
                      (json.dumps(row),))
        with self.assertRaisesRegex(ValueError,'canonical_claim_projection_conflict'):self.select()

    def test_running_only_at_declared_claim_commit_rejects(self):
        self.claim['status']='running';self.update_row(11,self.claim)
        with self.assertRaisesRegex(ValueError,'canonical_claim'):self.select()

    def test_duplicate_claimed_not_accepted(self):
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO outbox VALUES(?,?,?,1)',
                (str(self.root/'14_ledgers/tasks.jsonl'),json.dumps(self.claim),11))
        with self.assertRaisesRegex(ValueError,'canonical_claim'):self.select()

class PureProjection(unittest.TestCase):
    def setUp(self):
        self.desc={'task_id':'SYNTHETIC','claim_id':'CLAIM','claim_commit_seq':3969}
        self.claim={'task_id':'SYNTHETIC','claim_id':'CLAIM','_v8_commit_seq':3969,
            'status':'claimed','params':{'fixed':True},'worker_generation':'g',
            'lease_token_sha256':'f'*64,'_v8_commit_sha256':'a'*64,
            '_v8_command_id':'FIXED','_v8_writer_epoch':'epoch',
            '_v8_projection_ordinal':0,'_v8_payload_sha256':'b'*64,'claimed_by':'w'}
        self.running={**self.claim,'status':'running','running_at':'SYNTHETIC','running_by':'w',
            '_v8_projection_ordinal':1,'_v8_payload_sha256':'c'*64}
    def run_rows(self,rows):return supply._historical_claim_projection(rows,self.desc)
    def test_one_claim_or_exact_two_projections(self):
        self.assertEqual(self.run_rows([self.claim]),self.claim)
        self.assertEqual(self.run_rows([self.claim,self.running]),self.claim)
    def test_identity_commit_lease_generation_and_actor_conflicts(self):
        for key in ('claim_id','worker_generation','lease_token_sha256','_v8_commit_sha256',
                    '_v8_command_id','_v8_writer_epoch','running_by'):
            row={**self.running,key:'WRONG'}
            with self.subTest(key=key),self.assertRaises(ValueError):self.run_rows([self.claim,row])
    def test_bad_order_unknown_or_third_projection(self):
        for rows in ([self.claim,{**self.running,'_v8_projection_ordinal':0}],
                     [self.claim,{**self.running,'status':'UNKNOWN'}],
                     [self.claim,self.running,self.running]):
            with self.assertRaises(ValueError):self.run_rows(rows)
    def test_commits_not_merged_and_evidence_after_claim_remains_required(self):
        with self.assertRaises(ValueError):
            self.run_rows([{**self.claim,'status':'running'},
                           {**self.running,'_v8_commit_seq':3970}])

if __name__=='__main__':
    names=['test_real_controller_same_commit_claimed_running','test_same_commit_params_conflict_rejects',
        'test_running_only_at_declared_claim_commit_rejects','test_duplicate_claimed_not_accepted']
    suite=unittest.TestSuite([ClaimProjection(n) for n in names])
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(PureProjection))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
