"""Offline counterexamples only; no subprocess, model, SSH or production writes."""
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import recovery008_r2 as r

C, _ = r.dependencies()
ROOT = Path(__file__).resolve().parent
FIXED = json.loads((ROOT/'FIXED_INPUTS.json').read_text())
RAW = {n:(r.ORIGINAL/n).read_bytes() for n in FIXED['first_attempt']}
POST = (r.ORIGINAL/'POOL_OBSERVATION_POST_DRYRUN.json').read_bytes()
FIRST = json.loads(RAW['dryrun-008.intent.json'])

class RecoveryTests(unittest.TestCase):
    def check_failure(self, change=None):
        raw = dict(RAW)
        if change:
            intent=json.loads(raw['dryrun-008.intent.json'])
            result=json.loads(raw['dryrun-008.result.json'])
            stdout=json.loads(raw['dryrun-008.stdout'])
            change(intent,result,stdout)
            raw['dryrun-008.intent.json']=C.encode(intent)
            raw['dryrun-008.stdout']=C.encode(stdout)
            result['intent_sha256']=r.sha(raw['dryrun-008.intent.json'])
            result['stdout_sha256']=r.sha(raw['dryrun-008.stdout'])
            raw['dryrun-008.result.json']=C.encode(result)
        pins={n:r.sha(b) for n,b in raw.items()}
        with patch.object(C,'pinned',side_effect=lambda p,s:raw[Path(p).name]):
            return r.old_failure(C,pins)

    def test_exact_returned_failure_qualifies_for_reconciliation_only(self):
        first,result=r.old_failure(C,FIXED['first_attempt'])
        self.assertEqual(first['pre_call_canonical_ceiling'],6662)
        self.assertFalse(result['qualified'])

    def test_unknown_rejected(self):
        with self.assertRaisesRegex(ValueError,'unknown_or_other_failure'):
            self.check_failure(lambda i,r,s:r.update(error='timeout',error_type='TimeoutExpired'))

    def test_missing_return_rejected(self):
        with self.assertRaises(ValueError):
            self.check_failure(lambda i,r,s:r.pop('returncode'))

    def test_actual_commit_rejected(self):
        with self.assertRaisesRegex(ValueError,'business_effect'):
            self.check_failure(lambda i,r,s:s['manifest'].update(canonical_transaction={'commit_seq':6663}))

    def test_other_error_rejected(self):
        with self.assertRaisesRegex(ValueError,'unique_pool'):
            self.check_failure(lambda i,r,s:s['manifest']['errors'][0].update(error='different_error'))

    def test_multiple_errors_rejected(self):
        with self.assertRaises(ValueError):
            self.check_failure(lambda i,result,s:s['manifest']['errors'].append({'error':r.ERROR}))

    def test_old_input_rejected(self):
        def change(i,result,s):
            i['bindings']['input_sha256']='0'*64
            result['bindings']=copy.deepcopy(i['bindings'])
        with self.assertRaisesRegex(ValueError,'old_binding'):
            self.check_failure(change)

    def test_skip_or_ingested_rejected(self):
        for key in ('ingested','skipped'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.check_failure(lambda i,r,s:s['manifest'].update({key:[{'task_id':C.TASK}]}))

    def test_not_dryrun_rejected(self):
        with self.assertRaises(ValueError):
            self.check_failure(lambda i,r,s:s['manifest'].update(dry_run=False))

    def test_post_convergence(self):
        r.validate_post_pool(C,POST,json.loads(RAW['dryrun-008.result.json']))

    def test_pool_still_refuses(self):
        value=json.loads(POST)
        value['durable_worker_autonomy_state.json']['worker']['blockers']=['desired_runtime_identity_mismatch']
        with self.assertRaisesRegex(ValueError,'not_converged'):
            r.validate_post_pool(C,C.encode(value),json.loads(RAW['dryrun-008.result.json']))

    def test_no_new_observation(self):
        value=json.loads(POST);value['utc']='2026-10-09T04:50:00+00:00'
        with self.assertRaises(ValueError):
            r.validate_post_pool(C,C.encode(value),json.loads(RAW['dryrun-008.result.json']))

    def test_duplicate_r2_and_original_ingest_stop(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            p=Path(tmp);(p/'original').mkdir();(p/'new').mkdir()
            with patch.object(r,'HERE',p/'new'),patch.object(r,'ORIGINAL',p/'original'):
                r.no_attempt('dryrun')
                (p/'new/dryrun-008-r2.intent.json').write_text('{}')
                with self.assertRaisesRegex(ValueError,'already_attempted'):
                    r.no_attempt('dryrun')
                (p/'new/dryrun-008-r2.intent.json').unlink()
                (p/'original/ingest-008.intent.json').write_text('{}')
                with self.assertRaisesRegex(ValueError,'original_ingest'):
                    r.no_attempt('dryrun')

    def db(self):
        db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
        db.executescript('CREATE TABLE commits(commit_seq INTEGER); INSERT INTO commits VALUES(6663); '
                        'CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY,commit_seq INTEGER,ordinal INTEGER,payload_json TEXT);'
                        'CREATE INDEX outbox_commit_idx ON outbox(commit_seq,ordinal);')
        self.addCleanup(db.close)
        return db

    def test_bounded_delta_no_history_scan(self):
        db=self.db()
        db.execute('INSERT INTO outbox VALUES(?,?,?,?)',('old',1,0,C.TASK))
        db.execute('INSERT INTO outbox VALUES(?,?,?,?)',('new',6663,0,'{}'))
        result=r.canonical_delta(db,C,6662)
        self.assertEqual(result['rows_checked'],1)
        self.assertFalse(result['global_orphan_result_absence_proven'])

    def test_found_commit_claim_result_rejected(self):
        for kind in ('pending','claimed','success'):
            db=self.db()
            db.execute('INSERT INTO outbox VALUES(?,?,?,?)',('new',6663,0,json.dumps({'task_id':C.TASK,'status':kind})))
            with self.subTest(kind=kind),self.assertRaisesRegex(ValueError,'reference_found'):
                r.canonical_delta(db,C,6662)

    def test_invalid_ceiling_rejected(self):
        with self.assertRaises(ValueError):
            r.canonical_delta(self.db(),C,None)

    def test_range_bound(self):
        db=self.db();db.execute('INSERT INTO commits VALUES(9000)')
        with self.assertRaisesRegex(ValueError,'range_bound'):
            r.canonical_delta(db,C,6662)

    def test_skipped_old_task_is_not_success(self):
        _,original=r.dependencies()
        response=json.loads(RAW['dryrun-008.stdout'])
        response['manifest'].update(errors=[],skipped=[{'task_id':C.TASK,'reason':'task_id_seen'}])
        with self.assertRaisesRegex(ValueError,'skip_or_wrong_task'):
            original.accepted(C.encode(response),'dryrun')

    def test_missing_canonical_table_is_unknown_not_clear(self):
        db=self.db();db.execute('DROP TABLE outbox')
        with self.assertRaises(sqlite3.OperationalError):
            r.canonical_delta(db,C,6662)

    def test_escaped_reference_in_delta_rejected(self):
        db=self.db()
        raw=json.dumps({'task_id':C.TASK}).replace('qf-','\\u0071f-')
        db.execute('INSERT INTO outbox VALUES(?,?,?,?)',('new',6663,0,raw))
        with self.assertRaisesRegex(ValueError,'reference_found'):
            r.canonical_delta(db,C,6662)

    def test_current_gate_refusal_not_overridden(self):
        from types import SimpleNamespace
        gate=SimpleNamespace(evaluate_worker_dispatch=lambda *a,**kw:
                             {'dispatch_eligible':False,'blockers':['desired_runtime_identity_mismatch']})
        with patch.object(r,'load_pinned',return_value=gate), \
             patch.object(C,'read',return_value=C.encode({'workers':{'local-01':{}}})), \
             patch.object(C,'fresh',return_value={'generation':'test'}), \
             self.assertRaisesRegex(ValueError,'current_pool_gate_refuses'):
            r.pool_snapshot(C)

    def test_current_gate_sources_preserve_actual_timestamps(self):
        from types import SimpleNamespace
        gate=SimpleNamespace(evaluate_worker_dispatch=lambda *a,**kw:
                             {'dispatch_eligible':True,'blockers':[]})
        source={'generated_at':'2026-10-09T04:54:40+00:00','workers':{'local-01':{}}}
        raw=C.encode(source)
        with patch.object(r,'load_pinned',return_value=gate),patch.object(C,'read',return_value=raw), \
             patch.object(C,'fresh',return_value={'generation':'test'}):
            result=r.pool_snapshot(C)
        self.assertEqual(result['sources']['durable']['generated_at'],source['generated_at'])
        self.assertEqual(result['sources']['durable']['sha256'],r.sha(raw))

    def test_original_command_retains_bootstrap_and_dryrun(self):
        _, original=r.dependencies()
        args=original.command('dryrun')
        self.assertEqual(args[-1],'--dry-run')
        self.assertIn(str(C.BOOT),args)
        self.assertIn(C.PINS['owner'],args)
        self.assertIn(str(C.BASE/C.INPUT),args)

    def test_collector_preserves_read_before_budget_guards(self):
        import collect008_recovery_r2 as collector
        row={'ledger_path':str(C.ROOT/'14_ledgers/evidence_index.jsonl'), 'commit_seq':6670,
             'payload':{'stored_as':'small.json','content_sha256':'3'*64,'size_bytes':256*1024}}
        rows=[]
        for n in range(17):
            item=copy.deepcopy(row);item['payload']['stored_as']=str(n)+'.json';rows.append(item)
        valid=json.dumps({'task_id':C.TASK}).encode()
        # A failed hash/size read still reserves its requested budget.
        with patch.object(collector,'read_small_report',return_value=valid) as read:
            result=collector.evidence(rows)
        self.assertEqual(read.call_count,16)
        self.assertEqual(result[-1]['error'],'small_report_budget_exceeded')

if __name__=='__main__':
    unittest.main()
