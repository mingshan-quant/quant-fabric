"""Real local filesystem tests against isolated exact producer AST; no Hub writes."""
import ast
import concurrent.futures
from datetime import datetime,timezone
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unittest
from unittest.mock import patch
import uuid

B=Path(__file__).resolve().parent
REL=Path('06_services/cloud-hub-api/main.py')
FIXED='2026-09-19T21:30:21.183419+00:00'

def load(source,root):
    names={'write_recovery_evidence','publish_recovery_evidence_bytes','atomic_write_bytes',
           'recover_stale_current_task_if_needed'}
    nodes=[n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]
    records=[]
    ns={'Path':Path,'hashlib':hashlib,'json':json,'os':os,'re':re,'stat':stat,'uuid':uuid,
        'datetime':datetime,'timezone':timezone,'now_iso':lambda:FIXED,
        'EVIDENCE_INBOX':root/'inbox','EVIDENCE_INDEX':root/'evidence_index.jsonl',
        'evidence_identity_context':lambda task,payload:{'contract_identity_status':'NOT_APPLICABLE_OR_LEGACY_TASK'},
        'remember_evidence_record':lambda row:None}
    def append(path,row):
        if path==ns['EVIDENCE_INDEX']:
            raw=(ns['EVIDENCE_INBOX']/row['stored_as']).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==row['content_sha256']
        records.append((path,row))
    ns['append_jsonl']=append
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),ns)
    return ns,records

class Integrity(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=B,prefix='fixture-')
        self.root=Path(self.temp.name)
        self.ns,self.rows=load(B/'candidate'/REL,self.root)
    def tearDown(self):self.temp.cleanup()
    def emit(self,payload=None,node='local-01',task='synthetic-no-economic-task'):
        return self.ns['write_recovery_evidence'](node,task,payload or {'release_id':'fixture-A'},evidence_type='current_task_terminal_release')
    def assert_bound(self,row):
        raw=(self.ns['EVIDENCE_INBOX']/row['stored_as']).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),row['content_sha256'])
        self.assertEqual(len(raw),row['size_bytes'])
        return raw

    def test_preimage_reproduces_same_second_collision(self):
        old,rows=load(B/'preimage'/REL,self.root)
        a=old['write_recovery_evidence']('local-01','fixture',{'release_id':'A'})
        b=old['write_recovery_evidence']('local-01','fixture',{'release_id':'B'})
        self.assertEqual(a['stored_as'],b['stored_as'])
        self.assertNotEqual(a['content_sha256'],b['content_sha256'])
        self.assertEqual(hashlib.sha256((old['EVIDENCE_INBOX']/a['stored_as']).read_bytes()).hexdigest(),b['content_sha256'])

    def test_same_second_different_release_both_preserved(self):
        a=self.emit({'release_id':'A'});a_bytes=self.assert_bound(a)
        b=self.emit({'release_id':'B'})
        self.assertNotEqual(a['stored_as'],b['stored_as'])
        self.assertEqual(self.assert_bound(a),a_bytes);self.assert_bound(b)

    def test_identical_content_replay_keeps_inode_bytes_and_index_identity(self):
        a=self.emit();p=self.ns['EVIDENCE_INBOX']/a['stored_as'];before=p.stat()
        b=self.emit();after=p.stat()
        self.assertEqual(a,b);self.assertEqual(before.st_ino,after.st_ino)
        self.assertEqual(before.st_mtime_ns,after.st_mtime_ns)
        self.assert_bound(a)

    def test_existing_corrupt_content_is_not_repaired_over_history(self):
        a=self.emit();p=self.ns['EVIDENCE_INBOX']/a['stored_as'];p.write_bytes(b'corrupt fixture')
        with self.assertRaisesRegex(ValueError,'existing_content_conflict'):self.emit()
        self.assertEqual(p.read_bytes(),b'corrupt fixture');self.assertEqual(len(self.rows),1)

    def test_existing_symlink_is_not_followed(self):
        a=self.emit();p=self.ns['EVIDENCE_INBOX']/a['stored_as'];p.unlink()
        other=self.root/'unrelated';other.write_bytes(b'do not replace');p.symlink_to(other)
        with self.assertRaises(OSError):self.emit()
        self.assertEqual(other.read_bytes(),b'do not replace');self.assertTrue(p.is_symlink())
        self.assertEqual(len(self.rows),1)

    def test_existing_directory_fails_without_index_or_overwrite(self):
        a=self.emit();p=self.ns['EVIDENCE_INBOX']/a['stored_as'];p.unlink();p.mkdir()
        with self.assertRaises(ValueError):self.emit()
        self.assertTrue(p.is_dir());self.assertEqual(len(self.rows),1)

    def test_link_failure_does_not_append_or_leave_partial_final(self):
        with patch.object(os,'link',side_effect=OSError(errno.EXDEV,'fixture unsupported')):
            with self.assertRaises(OSError):self.emit()
        self.assertEqual(self.rows,[]);self.assertEqual(list((self.root/'inbox').iterdir()),[])

    def test_fsync_failure_prepublication_leaves_no_final(self):
        with patch.object(os,'fsync',side_effect=OSError('fixture fsync')):
            with self.assertRaises(OSError):self.emit()
        self.assertEqual(self.rows,[]);self.assertEqual(list((self.root/'inbox').iterdir()),[])

    def test_ledger_failure_leaves_complete_recoverable_file(self):
        append=self.ns['append_jsonl']
        self.ns['append_jsonl']=lambda *a:(_ for _ in ()).throw(OSError('fixture ledger unavailable'))
        with self.assertRaises(OSError):self.emit()
        files=list((self.root/'inbox').glob('*.json'));self.assertEqual(len(files),1)
        before=files[0].read_bytes();self.ns['append_jsonl']=append
        row=self.emit();self.assertEqual(self.assert_bound(row),before);self.assertEqual(len(self.rows),1)

    def test_concurrent_same_content_cannot_truncate_or_replace(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            rows=list(executor.map(lambda _:self.emit(),range(32)))
        self.assertEqual(len({r['stored_as'] for r in rows}),1)
        for row in rows:self.assert_bound(row)
        self.assertEqual(len(list((self.root/'inbox').iterdir())),1)

    def test_concurrent_distinct_content_all_hash_bound(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            rows=list(executor.map(lambda i:self.emit({'release_id':str(i)}),range(32)))
        self.assertEqual(len({r['stored_as'] for r in rows}),32)
        for row in rows:self.assert_bound(row)

    def test_long_unicode_and_pathlike_ids_bounded_no_collision(self):
        a=self.emit(node='../../node',task='研究/'*300+'A')
        b=self.emit(node='../../node',task='研究/'*300+'B')
        self.assertNotEqual(a['stored_as'],b['stored_as'])
        for row in (a,b):
            self.assertLessEqual(len(row['stored_as'].encode()),255)
            self.assertNotIn('/',row['stored_as']);self.assert_bound(row)

    def test_existing_legacy_raw_untouched(self):
        old,_=load(B/'preimage'/REL,self.root);row=old['write_recovery_evidence']('local-01','synthetic-no-economic-task',{'release_id':'fixture-A'},evidence_type='current_task_terminal_release')
        path=self.root/'inbox'/row['stored_as'];raw=path.read_bytes()
        new=self.emit();self.assertNotEqual(row['stored_as'],new['stored_as']);self.assertEqual(path.read_bytes(),raw)

    def test_atomic_replace_for_mutable_state_remains_unchanged(self):
        p=self.root/'state';self.ns['atomic_write_bytes'](p,b'old');self.ns['atomic_write_bytes'](p,b'new')
        self.assertEqual(p.read_bytes(),b'new')

    def test_release_consumer_carries_returned_file_reference(self):
        ns=self.ns;stamp=datetime.fromisoformat(FIXED)
        ns.update(worker_state_info=lambda node:{},latest_task_states=lambda:{'task':{'task_id':'task','task_type':'diagnostic','status':'failed','timestamp':FIXED}},
                  task_completion_truth=lambda *a:{'release_current_task':True,'truth_source':'result','release_status':'failed'},
                  parse_iso=lambda text:datetime.fromisoformat(text) if text else None,
                  latest_result_time=lambda *a:stamp,latest_evidence_time=lambda *a:stamp,
                  task_latest_result=lambda *a:{'status':'failed'},task_has_evidence=lambda *a:True,
                  INSTALL_TASK_TYPES=set(),STALE_CURRENT_TASK_SECONDS=600,
                  TASKS_LEDGER=self.root/'tasks.jsonl',WORKER_STATE_LEDGER=self.root/'worker_state.jsonl')
        out=ns['recover_stale_current_task_if_needed']('local-01',{'raw_current_task':'task','heartbeat_ok':True})
        self.assertEqual([p.name for p,_ in self.rows],['evidence_index.jsonl','tasks.jsonl','worker_state.jsonl'])
        evidence=self.rows[0][1];self.assert_bound(evidence)
        self.assertEqual(out['recovery_evidence'],evidence['stored_as'])
        self.assertEqual(self.rows[1][1]['recovery_evidence'],evidence['stored_as'])
        self.assertTrue(out['current_task_terminal_released'])

    def test_scope_ast_only_new_writer_and_recovery_producer(self):
        before=ast.parse((B/'preimage'/REL).read_text());after=ast.parse((B/'candidate'/REL).read_text())
        before_nodes={n.name:ast.dump(n) for n in before.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        after_nodes={n.name:ast.dump(n) for n in after.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        changed={k for k in before_nodes.keys()|after_nodes.keys() if before_nodes.get(k)!=after_nodes.get(k)}
        self.assertEqual(changed,{'write_recovery_evidence','publish_recovery_evidence_bytes'})

if __name__=='__main__':
    output=io.StringIO();suite=unittest.defaultTestLoader.loadTestsFromTestCase(Integrity)
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    source=B/'candidate'/REL
    compile(source.read_bytes(),str(source),'exec')
    report={'builder_test_only':True,'tests':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),
            'stdout':output.getvalue(),'candidate_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'preimage_sha256':hashlib.sha256((B/'preimage'/REL).read_bytes()).hexdigest(),
            'network_in_tests':False,'hub_deployment':False,'economic_effect':False,
            'scope':'actual producer AST, real local filesystem, ledger append boundary stubbed'}
    (B/'test-results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='stdout'},indent=2))
    if not result.wasSuccessful():print(output.getvalue())
    raise SystemExit(0 if result.wasSuccessful() else 1)
