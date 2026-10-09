"""Frozen query-only review using local SQLite fixtures and original author tests."""
import ast
import contextlib
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

OUT=Path(__file__).resolve().parent
B=OUT.parent
C=B/'worker168-caller-query-r1'
OLD=B/'worker168-readonly-diagnostic/caller-bound'
sha=lambda b:hashlib.sha256(b).hexdigest()
AUDIT=[]
EVIDENCE={}


def audit(event,args):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','os.posix_spawn','os.fork','os.exec'}:
        AUDIT.append(event);raise AssertionError('external operation forbidden')
    if event=='sqlite3.connect':
        path=args[0]
        assert path==':memory:' or OUT in Path(path).resolve().parents,'only local fixture SQLite'
    paths=[]
    if event=='open' and not isinstance(args[0],int):
        mode,flags=args[1:]
        if (mode and any(c in mode for c in 'wax+')) or flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):paths.append(args[0])
    elif event in {'os.mkdir','os.remove','os.rmdir','os.chmod','os.utime','os.truncate'} and not isinstance(args[0],int):paths.append(args[0])
    elif event in {'os.rename','os.link','os.symlink'}:paths.extend(args[:2])
    for p in paths:
        path=Path(os.fsdecode(p)).resolve()
        if path!=OUT and OUT not in path.parents:
            AUDIT.append(event);raise AssertionError('outside write')


sys.addaudithook(audit)


def save(name,value):
    with (OUT/name).open('xb') as f:f.write(value if isinstance(value,bytes) else (json.dumps(value,indent=2)+'\n').encode())


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m


def snapshot():
    assert sha((C/'MANIFEST.json').read_bytes())=='c858b524fc5cd983f70a418d1d72fa9a49b9e396e49e487b778af9cb30fdeb0a'
    manifest=json.loads((C/'MANIFEST.json').read_bytes())
    paths=[C/'MANIFEST.json',B/'measure_D168_query.py',B/'worker168-query-live-20261009T221857Z.json',
           B.parent/'worker163-candidate/maintenance010_common.py',OLD/'REVIEW.json']
    for row in manifest['files']:
        p=C/row['path'];assert not p.is_symlink() and p.stat().st_size==row['bytes'] and sha(p.read_bytes())==row['sha256']
        paths.append(p)
    paths.extend(OLD/name for name in ('d_once.py','collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py'))
    return [{'path':str(p),'bytes':p.stat().st_size,'sha256':sha(p.read_bytes()),'mtime_ns':p.stat().st_mtime_ns} for p in paths]


class PreservedTemp:
    def __init__(self,**kwargs):
        assert kwargs.get('dir')==C
        self.name=tempfile.mkdtemp(prefix='author-wal-',dir=OUT)
    def __enter__(self):return self.name
    def __exit__(self,*args):return False


def query(rows,fn=None):
    db=author.database(rows)
    try:return (fn or candidate.existing_task)(author.begin(db))
    finally:db.close()


class IndependentQuery(unittest.TestCase):
    def test_01_exact_function_delta_five_files_and_live_measurement_binding(self):
        oldtree=ast.parse((OLD/'d_once.py').read_bytes());newtree=ast.parse((C/'candidate/d_once.py').read_bytes())
        self.assertEqual(len(oldtree.body),len(newtree.body))
        changed=[getattr(a,'name',None) for a,b in zip(oldtree.body,newtree.body) if ast.dump(a)!=ast.dump(b)]
        self.assertEqual(changed,['existing_task'])
        for name in ('collect.py','INPUT.json','DEPENDENCIES.json','DIAGNOSTIC_TASK.NOT_ISSUED.json','original_profile_once.py'):
            self.assertEqual((OLD/name).read_bytes(),(C/'candidate'/name).read_bytes())
        live=json.loads((B/'worker168-query-live-20261009T221857Z.json').read_bytes())
        self.assertEqual(live['candidate_sha256'],sha((C/'candidate/d_once.py').read_bytes()))
        self.assertTrue(live['readonly'] and not live['dispatch_occurred'])
        self.assertEqual(live['fixed_snapshot_floor'],6946)
        self.assertFalse(live['existing'])
        EVIDENCE['main_single_readonly_observation']=live
        EVIDENCE['no_reviewer_Hub_measurement']=True

    def test_02_page_boundary_old_negative_keys_and_unprojected_duplicate(self):
        for ordinal in (0,127,128,255,256):
            rows=[author.row(-42,{'task_id':candidate.TASK if i==ordinal else 'unrelated','status':'cancelled'},ordinal=i,projected=None) for i in range(257)]
            self.assertTrue(query(rows))
            self.assertTrue(query(list(reversed(rows)),author.OLD))
        self.assertFalse(query([author.row(i,{'task_id':candidate.TASK+'x','nested':{'task_id':candidate.TASK}}) for i in range(257)]))

    def test_03_unknown_history_tail_and_exact_full_budget_fail_closed(self):
        rows=[author.row(i,{},ledger='/other') for i in range(128*128)]
        rows.append(author.row(1_000_000,{'task_id':candidate.TASK}))
        with self.assertRaisesRegex(ValueError,'page_budget_exhausted'):query(rows)
        with self.assertRaisesRegex(ValueError,'page_budget_exhausted'):query(rows[:-1])
        self.assertFalse(query(rows[:-2]))

    def test_04_total_deadline_bounds_many_individually_fast_pages(self):
        db=author.database([author.row(i,{'task_id':'other'}) for i in range(1024)])
        author.begin(db);clock=[0.0];calls=[]
        class Timed:
            in_transaction=True
            def execute(self,*args):
                calls.append(args[0]);result=db.execute(*args);clock[0]+=3.1;return result
            def set_progress_handler(self,*args):db.set_progress_handler(*args)
        try:
            with patch('time.monotonic',side_effect=lambda:clock[0]):
                with self.assertRaisesRegex(ValueError,'read_deadline'):candidate.existing_task(Timed())
            self.assertEqual(len(calls),10)
            self.assertLess(clock[0],32)
        finally:db.close()
        EVIDENCE['aggregate_deadline_fixture']={'queries':len(calls),'each_simulated_seconds':3.1,'returned_absent':False}

    def test_05_late_canonical_malformed_data_not_absence(self):
        rows=[author.row(i,{'task_id':'other'}) for i in range(256)]
        rows.extend([author.row(257,'{broken',ledger='/unrelated'),author.row(258,'{broken')])
        with self.assertRaisesRegex(sqlite3.OperationalError,'malformed JSON'):query(rows)
        self.assertFalse(query(rows[:-1]))

    def test_06_metadata_readonly_and_connection_fail_closed_after_result(self):
        db=author.database([author.row(i,{'task_id':'other'},ledger='/other') for i in range(260)])
        author.begin(db);sql=[];db.set_trace_callback(sql.append)
        try:
            self.assertFalse(candidate.existing_task(db))
            with self.assertRaisesRegex(sqlite3.OperationalError,'interrupted'):db.execute('SELECT 1').fetchall()
        finally:db.close()
        self.assertTrue(all(s.startswith(('PRAGMA index_info','SELECT ')) for s in sql))
        pages=[s for s in sql if s.startswith('SELECT commit_seq')]
        self.assertEqual(len(pages),3)
        self.assertNotIn('WHERE',pages[0])
        self.assertTrue(all('payload_json' not in s and 'OFFSET' not in s for s in pages))

    def test_07_original_invoke_timeout_closes_connection_without_intent(self):
        ns=author.extract(C/'candidate/d_once.py',{'invoke','existing_task'})
        events=[]
        class Broken:
            in_transaction=True
            def set_progress_handler(self,*args):pass
            def execute(self,*args):raise sqlite3.OperationalError('interrupted')
            def close(self):events.append('close')
        class Common:
            def database(self):return Broken()
            def ceiling(self,db):events.append('floor');return 6946
            def exclusive(self,*args):raise AssertionError('intent must not exist')
        ns.update(require_generation=lambda:None,no_prior=lambda *a:None,BASE=OUT/'not-executed',snapshot=lambda c:{'worker':{}},INPUT='INPUT.json')
        with self.assertRaisesRegex(sqlite3.OperationalError,'interrupted'):ns['invoke'](Common(),{},'dryrun','synthetic')
        self.assertEqual(events,['floor','close'])


if __name__=='__main__':
    before=snapshot();save('QUERY_SOURCEHASH_BEFORE.json',before)
    candidate=load('independent_query_candidate',C/'candidate/d_once.py')
    author=load('original_author_query_tests',C/'test_query.py')
    with (OUT/'AUTHOR_REPLAY_OUTPUT.txt').open('x') as stream,patch.object(tempfile,'TemporaryDirectory',PreservedTemp):
        with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            original=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(author.QueryTests))
    with (OUT/'QUERY_INDEPENDENT_OUTPUT.txt').open('x') as stream:
        with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(IndependentQuery))
    after=snapshot();save('QUERY_SOURCEHASH_AFTER.json',after)
    assert before==after and not AUDIT
    def status(v):return {'tests_run':v.testsRun,'passed':v.wasSuccessful(),'failures':len(v.failures),'errors':len(v.errors)}
    summary={'author_replay':status(original),'independent':status(result),'source_unchanged':True,'audit':AUDIT,
        'sqlite_version':sqlite3.sqlite_version,'network_calls':0,'dispatch_calls':0,'evidence':EVIDENCE,
        'author_fixture_only_adaptation':'TemporaryDirectory moved from candidate to independent output; retained local SQLite fixtures.',
        'scope':'Only existing_task query delta; final combined receipt also requires CAS stager review.'}
    save('QUERY_RESULT.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k!='evidence'}))
