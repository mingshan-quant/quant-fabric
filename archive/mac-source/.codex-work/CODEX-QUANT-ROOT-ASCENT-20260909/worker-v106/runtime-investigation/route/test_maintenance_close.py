import ast
import copy
from datetime import datetime,timezone,timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
import uuid
import zipfile
import shutil
from unittest.mock import Mock

import maintenance_stage_failure_close as m
import v8_canonical_kernel as kernel

ROOT = Path(__file__).resolve().parent
MISSION = ROOT.parents[2]
NOW = datetime(2026,9,9,10,16,tzinfo=timezone.utc)


def selected(path,names,namespace):
    tree = ast.parse(path.read_text())
    functions = [node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name in names]
    require_names = {node.name for node in functions}
    assert require_names == set(names),(require_names,names)
    exec(compile(ast.Module(body=functions,type_ignores=[]),str(path),'exec'),namespace)
    return namespace


def fixture():
    snapshot = json.loads((ROOT.parent/'hub-snapshot-20260909T101139Z.json').read_text())
    rows = [copy.deepcopy(r) for r in snapshot['canonical_rows'] if r['commit_seq'] in (2607,2608)]
    history = []
    for item in rows:
        row = item['row']
        if 'lease_token_sha256' in row:
            row['lease_token_sha256'] = 'a'*64
        bare = {k:v for k,v in row.items() if not k.startswith('_v8_')}
        hashed = m.digest(bare)
        row['_v8_payload_sha256'] = hashed
        history.append(dict(row=row,ledger=item['ledger'].split('/')[-1],
            commit_seq=item['commit_seq'],payload_sha256=hashed,ordinal=0,preprojection_record=bare))
        projection(history[-1])
    task,index = history[0]['row'],history[1]['row']
    evidence = copy.deepcopy(snapshot['update_evidence'][0]['document'])
    raw = json.dumps(evidence).encode()
    evidence_sha = hashlib.sha256(raw).hexdigest()
    index['content_sha256'] = evidence_sha
    index['producer_attestation']['artifact_binding']['artifact_sha256'] = evidence_sha
    rehash(history[1])
    runtime = copy.deepcopy(snapshot['node_state'])
    runtime['timestamp'] = NOW.isoformat()
    auth = dict(schema_version='maintenance_stage_failure_close_authorization_v1',
        authorization_id='SYNTHETIC-TEST-ONLY',approved_by='test-fixture',status='APPROVED',action=m.ACTION,
        task_id=task['task_id'],node_id='local-01',claim_id=task['claim_id'],worker_generation=task['worker_generation'],
        task_commit_seq=history[0]['commit_seq'],task_payload_sha256=history[0]['payload_sha256'],
        task_projection_sha256=history[0]['projection_sha256'],evidence_projection_sha256=history[1]['projection_sha256'],
        evidence_id=index['evidence_id'],evidence_commit_seq=history[1]['commit_seq'],
        evidence_payload_sha256=history[1]['payload_sha256'],evidence_sha256=evidence_sha,
        original_runtime_identity=m.identity(index['producer_attestation']['runtime_identity']),
        replacement_runtime_identity=m.identity(runtime),target_identity={k:task['params'][k] for k in m.TARGET_KEYS},
        issued_at=NOW.isoformat(),expires_at=(NOW+timedelta(minutes=10)).isoformat(),
        retry_task_id='synthetic-update-retry-once')
    return history,raw,auth,runtime


def rehash(item):
    item['preprojection_record'] = copy.deepcopy({k:v for k,v in item['row'].items() if not k.startswith('_v8_')})
    item['payload_sha256'] = m.digest(item['preprojection_record'])
    item['row']['_v8_payload_sha256'] = item['payload_sha256']
    projection(item)


def projection(item):
    item['projection_json']=json.dumps(item['row'],ensure_ascii=False,sort_keys=True,separators=(',',':'))
    item['projection_sha256']=hashlib.sha256(item['projection_json'].encode()).hexdigest()


class CloseTests(unittest.TestCase):
    def setUp(self):
        self.history,self.raw,self.auth,self.runtime = fixture()

    def plan(self,now=NOW):
        # Synthetic mutated cases explicitly re-authorize their projection hash.
        self.auth['task_projection_sha256']=self.history[0]['projection_sha256']
        self.auth['evidence_projection_sha256']=self.history[1]['projection_sha256']
        return m.prepare_close(self.history,self.raw,self.auth,m.digest(self.auth),self.runtime,now)

    def test_superseded_preserves_claim_params_no_result(self):
        plan = self.plan()
        row = plan['record']
        self.assertEqual(row['status'],'superseded')
        for key in ('params','claim_id','worker_generation','lease_token_sha256'):
            self.assertEqual(row[key],self.history[0]['row'][key])
        self.assertFalse(any(key.startswith('result_') for key in row))
        self.assertEqual(self.plan(),plan)

    def test_authorization_hash_required(self):
        with self.assertRaisesRegex(m.Refused,'authorization_hash'):
            m.prepare_close(self.history,self.raw,self.auth,'0'*64,self.runtime,NOW)

    def test_operator_projection_hash_cannot_be_replaced_by_kernel_payload_hash(self):
        for key,item in [('task_projection_sha256',self.history[0]),('evidence_projection_sha256',self.history[1])]:
            auth=copy.deepcopy(self.auth);auth[key]=item['payload_sha256']
            with self.assertRaisesRegex(m.Refused,'projection_cas'):
                m.prepare_close(self.history,self.raw,auth,m.digest(auth),self.runtime,NOW)

    def test_authorization_closed_schema_and_expiry(self):
        for key,value in [('unexpected',True),('status','DRAFT'),('expires_at',NOW.isoformat())]:
            with self.subTest(key=key):
                original=copy.deepcopy(self.auth)
                self.auth[key]=value
                with self.assertRaises(m.Refused): self.plan()
                self.auth=original

    def test_research_task_and_protected_task_rejected(self):
        for key,value in [('task_type','freqtrade_backtest'),('protected',True),('protected_lease_until','future')]:
            with self.subTest(key=key):
                before=copy.deepcopy(self.history)
                self.history[0]['row'][key]=value
                rehash(self.history[0])
                self.auth['task_payload_sha256']=self.history[0]['payload_sha256']
                with self.assertRaises(m.Refused): self.plan()
                self.history=before

    def test_claim_generation_task_cas_and_unexpired_lease(self):
        for field,value in [('claim_id','wrong'),('worker_generation','wrong'),('task_commit_seq',999)]:
            before=copy.deepcopy(self.auth)
            self.auth[field]=value
            with self.assertRaises(m.Refused): self.plan()
            self.auth=before
        self.auth['issued_at']=(NOW-timedelta(minutes=2)).isoformat()
        with self.assertRaisesRegex(m.Refused,'lease_not_expired'):
            self.plan(NOW-timedelta(minutes=1))

    def test_result_race_blocks(self):
        item=copy.deepcopy(self.history[0])
        item['ledger']='results.jsonl'
        self.history.append(item)
        with self.assertRaisesRegex(m.Refused,'result_already_exists'): self.plan()

    def test_physical_hash_and_extra_evidence_block(self):
        self.history[0]['row']['priority']=1
        with self.assertRaisesRegex(m.Refused,'projection_content_conflict'): self.plan()
        self.setUp()
        self.history.append(copy.deepcopy(self.history[1]))
        with self.assertRaisesRegex(m.Refused,'evidence_ambiguous'): self.plan()

    def test_wrong_evidence_bytes(self):
        self.raw += b' '
        with self.assertRaisesRegex(m.Refused,'evidence_hash'): self.plan()

    def test_ed1_source_hash_alias_is_supported_but_conflict_rejected(self):
        att=self.history[1]['row']['producer_attestation']['runtime_identity']
        att.pop('runtime_source_hash')
        rehash(self.history[1]);self.auth['evidence_payload_sha256']=self.history[1]['payload_sha256']
        self.assertEqual(self.plan()['record']['status'],'superseded')
        att['runtime_source_hash']='0'*64
        rehash(self.history[1]);self.auth['evidence_payload_sha256']=self.history[1]['payload_sha256']
        with self.assertRaisesRegex(m.Refused,'source_alias_conflict'):self.plan()

    def test_wrong_attestation_and_claim(self):
        for field,value in [('authenticated_scope','bootstrap'),('conflicts',['source']),('runtime_identity_match',False)]:
            self.setUp()
            self.history[1]['row']['producer_attestation'][field]=value
            rehash(self.history[1]); self.auth['evidence_payload_sha256']=self.history[1]['payload_sha256']
            with self.assertRaisesRegex(m.Refused,'evidence_authentication'): self.plan()

    def test_stage_or_semantic_error_cannot_be_transport_retried(self):
        for field,value in [('update_state','STAGED_WAITING_RESULT_ACK'),('activation_pending',True),
                            ('error','package hash mismatch'),('status_ok',True)]:
            self.setUp()
            doc=json.loads(self.raw); doc[field]=value
            self.raw=json.dumps(doc).encode()
            hashed=hashlib.sha256(self.raw).hexdigest()
            self.auth['evidence_sha256']=hashed
            self.history[1]['row']['content_sha256']=hashed
            self.history[1]['row']['producer_attestation']['artifact_binding']['artifact_sha256']=hashed
            rehash(self.history[1]); self.auth['evidence_payload_sha256']=self.history[1]['payload_sha256']
            with self.assertRaises(m.Refused): self.plan()

    def test_runtime_freshness_future_and_identity(self):
        for field,value in [('timestamp',(NOW+timedelta(seconds=1)).isoformat()),
                            ('timestamp',(NOW-timedelta(seconds=181)).isoformat()),
                            ('runtime_instance_id','unapproved'),('current_claim_id','wrong'),
                            ('canonical_authoritative',False)]:
            self.setUp(); self.runtime[field]=value
            with self.assertRaises(m.Refused): self.plan()

    def test_duplicate_and_nonfinite_json(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}'):
            with self.assertRaises(m.Refused): m.strict_json(raw)

    def test_actual_hub_no_result_fallback_and_terminal_evidence_release(self):
        state=self.plan()['record']
        ns={'latest_task_states':lambda:{state['task_id']:state}}
        selected(ROOT/'base/hub_main.py',['result_from_task_lifecycle','task_completion_truth'],ns)
        self.assertEqual(ns['result_from_task_lifecycle'](state['task_id'],state),{})
        ns.update(task_latest_result=lambda *_: {}, latest_evidence_by_task=lambda:{state['task_id']:self.history[1]['row']},
            STATE_STALE_TASK_STATUSES={'superseded','failed','completed','partial'})
        truth=ns['task_completion_truth'](state['task_id'],state)
        self.assertTrue(truth['release_current_task'])
        self.assertEqual(truth['truth_source'],'terminal_lifecycle_with_evidence')
        self.assertFalse(truth['has_result'])
        bad=copy.deepcopy(state);bad['status']='failed'
        self.assertEqual(ns['result_from_task_lifecycle'](state['task_id'],bad)['status'],'failed')

    def test_actual_hub_recovery_emits_terminal_release_without_result_ledger(self):
        task=self.plan()['record'];tid=task['task_id'];written=[]
        ns={'datetime':datetime,'timezone':timezone,'uuid':uuid,'now_iso':lambda:NOW.isoformat(),
            'latest_task_states':lambda:{tid:task},'task_latest_result':lambda *_:{},
            'latest_evidence_by_task':lambda:{tid:self.history[1]['row']},
            'parse_iso':lambda value:m.parse_time(value) if value else None,
            'latest_result_time':lambda *_:None,'latest_evidence_time':lambda _:m.parse_time(self.history[1]['row']['timestamp']),
            'task_has_evidence':lambda _:True,'INSTALL_TASK_TYPES':{'install_freqtrade'},
            'STALE_CURRENT_TASK_SECONDS':600,'STATE_STALE_TASK_STATUSES':{'superseded'},
            'TASKS_LEDGER':'tasks.jsonl','WORKER_STATE_LEDGER':'worker_state.jsonl',
            'write_recovery_evidence':lambda *a,**k:{'stored_as':'synthetic-release.json'},
            'append_jsonl':lambda path,row:written.append((path,row))}
        selected(ROOT/'base/hub_main.py',['task_completion_truth','recover_stale_current_task_if_needed'],ns)
        released=ns['recover_stale_current_task_if_needed']('local-01',{'current_task':tid,'heartbeat_ok':True})
        self.assertTrue(released['current_task_terminal_released'])
        self.assertTrue(released['can_claim_task'])
        self.assertFalse(released['completion_truth']['has_result'])
        self.assertEqual([path for path,row in written],['tasks.jsonl','worker_state.jsonl'])

    def test_actual_worker_heartbeat_clears_running_and_commit_phases(self):
        ns={'retry_request':lambda call,*a,**k:call(),'now_iso':lambda:NOW.isoformat(),'os':__import__('os'),'json':json}
        selected(MISSION/'worker-v105/local_worker_client.py',['heartbeat'],ns)
        # Use the exact release block, excluding unrelated resource/network probing.
        method=ast.parse((MISSION/'worker-v105/local_worker_client.py').read_text())
        fn=next(n for n in ast.walk(method) if isinstance(n,ast.FunctionDef) and n.name=='heartbeat')
        block=next(n for n in ast.walk(fn) if isinstance(n,ast.If) and ast.unparse(n.test).startswith('release_signal and'))
        for phase in ('RUNNING','COMMITTING','WAITING_HANDOFF','RESULT_QUEUED'):
            with tempfile.TemporaryDirectory(dir=ROOT) as directory:
                path=Path(directory)/'active.json';path.write_text(json.dumps({'phase':phase,'task':{'task_id':'update'}}))
                obj=types.SimpleNamespace(config={'current_task':'update'},_current_claim_context={'claim_id':'old'},
                    _active_task_state_path=path,_write_active_task_state=Mock(),_clear_active_task_state=Mock(),_write_runtime_identity=Mock())
                exec(compile(ast.Module(body=[block],type_ignores=[]),'actual_105_heartbeat_release','exec'),
                    {'self':obj,'json':json,'release_signal':True,'resp':{'current_task_terminal_released':True}})
                self.assertEqual(obj.config['current_task'],'')
                self.assertEqual(obj._current_claim_context,{})
                obj._clear_active_task_state.assert_called_once()

    def test_retry_requires_real_release_new_task_and_one_budget(self):
        closed=self.plan()['record']
        runtime=copy.deepcopy(self.runtime)
        release={'task_id':self.auth['task_id'],'node_id':'local-01','current_task_terminal_released':True,'timestamp':NOW.isoformat()}
        with self.assertRaisesRegex(m.Refused,'worker_not_released'):
            m.prepare_retry(closed,self.auth,m.digest(self.auth),runtime,release,NOW,lambda _:False)
        runtime.update(current_task='',current_claim_id='')
        retry=m.prepare_retry(closed,self.auth,m.digest(self.auth),runtime,release,NOW,lambda _:False)
        self.assertEqual(retry['params'],closed['params'])
        self.assertNotEqual(retry['task_id'],closed['task_id'])
        self.assertFalse(any(k in retry for k in ('claim_id','lease_token','worker_generation')))
        with self.assertRaisesRegex(m.Refused,'retry_already_exists'):
            m.prepare_retry(closed,self.auth,m.digest(self.auth),runtime,release,NOW,lambda _:True)


class KernelTests(unittest.TestCase):
    def test_nested_prior_tags_have_distinct_payload_and_projection_hash_scopes(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root=Path(directory);tid='synthetic-prior-tags'
            kernel.submit_command('seed','fixture',[(root/'14_ledgers/tasks.jsonl',
                {'task_id':tid,'status':'running','params':{'nested':{'_v8_old':'preserve'}}})],root=root)
            with kernel._connect(root) as conn:previous=m.transaction_history(conn,root,tid)[0]['row']
            renewal=copy.deepcopy(previous);renewal['lease_renewed_at']=NOW.isoformat()
            kernel.submit_command('renew','fixture',[(root/'14_ledgers/tasks.jsonl',renewal)],root=root)
            with kernel._connect(root) as conn:
                rows=m.transaction_history(conn,root,tid)
                latest=rows[-1]
                self.assertEqual(m.digest(renewal),latest['payload_sha256'])
                self.assertNotEqual(m.digest({k:v for k,v in latest['row'].items() if not k.startswith('_v8_')}),latest['payload_sha256'])
                self.assertEqual(latest['projection_sha256'],hashlib.sha256(latest['projection_json'].encode()).hexdigest())
                self.assertNotEqual(latest['projection_sha256'],latest['payload_sha256'])
                m.physical_rows(rows,tid)
                tampered=copy.deepcopy(latest['row']);tampered['_v8_projection_ordinal']=99
                conn.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=?',
                    (json.dumps(tampered),latest['commit_seq']))
                with self.assertRaisesRegex(m.Refused,'physical_ordinal_conflict'):
                    m.physical_rows(m.transaction_history(conn,root,tid),tid)

    def test_result_preflight_before_close_commit_after_is_preserved(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root=Path(directory);history,raw,auth,runtime=fixture()
            old=history[0]['row'];tid=auth['task_id']
            plan=m.prepare_close(history,raw,auth,m.digest(auth),runtime,NOW)
            # Model /api/task/result having read the old active claim before close.
            genuine={'task_id':tid,'node_id':'local-01','claim_id':old['claim_id'],
                'worker_generation':old['worker_generation'],'status':'failed',
                'summary':'worker_self_update failed target=unknown state=STAGE_FAILED'}
            late_task={k:v for k,v in old.items() if not k.startswith('_v8_')}
            late_task.update(status='failed',result_status='failed',result_summary=genuine['summary'])
            kernel.submit_command(plan['command_id'],plan['command_type'],
                [(root/'14_ledgers/tasks.jsonl',plan['record'])],root=root)
            kernel.submit_command('real-original-worker-result','task_result',
                [(root/'14_ledgers/results.jsonl',genuine),(root/'14_ledgers/tasks.jsonl',late_task)],root=root)
            with kernel._connect(root) as conn:
                rows=m.transaction_history(conn,root,tid)
            self.assertEqual(len([r for r in rows if r['ledger']=='results.jsonl']),1)
            self.assertEqual(rows[-1]['row']['status'],'failed')
            self.assertEqual(rows[0]['row']['status'],'superseded')
            with self.assertRaises(m.Refused):
                m.prepare_retry(rows[-1]['row'],auth,m.digest(auth),runtime,{},NOW,lambda _:False)
            # Neither history row can authorize research, activation, or a second retry.
            self.assertNotIn('activation_verified_at',rows[-1]['row'])

    def test_guard_is_inside_transaction_and_atomic_on_failure(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root=Path(directory)
            called=[]
            def reject(conn):
                called.append(conn.in_transaction)
                raise m.Refused('task_cas')
            with self.assertRaises(m.Refused):
                kernel.submit_command('test:reject','maintenance_stage_failure_close',
                    [(root/'14_ledgers/tasks.jsonl',{'task_id':'synthetic','status':'superseded'})],
                    root=root,precommit_check=reject)
            self.assertEqual(called,[True])
            with kernel._connect(root) as conn:
                self.assertEqual(conn.execute('select count(*) from commands').fetchone()[0],0)
                self.assertEqual(conn.execute('select count(*) from outbox').fetchone()[0],0)

    def test_real_kernel_cas_result_and_renewal_races_and_idempotency(self):
        for race in ('none','result','renewal'):
            with self.subTest(race=race),tempfile.TemporaryDirectory(dir=ROOT) as directory:
                root=Path(directory);history,raw,auth,runtime=fixture()
                for item in history:
                    bare={k:v for k,v in item['row'].items() if not k.startswith('_v8_')}
                    kernel.submit_command('seed:'+item['ledger'],'fixture',[(root/'14_ledgers'/item['ledger'],bare)],root=root)
                with kernel._connect(root) as conn: history=m.transaction_history(conn,root,auth['task_id'])
                auth.update(task_commit_seq=history[0]['commit_seq'],task_payload_sha256=history[0]['payload_sha256'],
                    evidence_commit_seq=history[1]['commit_seq'],evidence_payload_sha256=history[1]['payload_sha256'],
                    task_projection_sha256=history[0]['projection_sha256'],evidence_projection_sha256=history[1]['projection_sha256'])
                plan=m.prepare_close(history,raw,auth,m.digest(auth),runtime,NOW)
                if race!='none':
                    row={'task_id':auth['task_id'],'status':'failed'} if race=='result' else {k:v for k,v in history[0]['row'].items() if not k.startswith('_v8_')}
                    if race=='renewal':row['lease_expires_at']=(NOW+timedelta(minutes=15)).isoformat()
                    name='results.jsonl' if race=='result' else 'tasks.jsonl'
                    kernel.submit_command('race','fixture',[(root/'14_ledgers'/name,row)],root=root)
                def check(conn):
                    fresh=m.transaction_history(conn,root,auth['task_id'])
                    self.assertEqual(m.prepare_close(fresh,raw,auth,m.digest(auth),runtime,NOW),plan)
                def submit():
                    return kernel.submit_command(plan['command_id'],plan['command_type'],
                        [(root/'14_ledgers/tasks.jsonl',plan['record'])],metadata=plan['metadata'],root=root,precommit_check=check)
                if race!='none':
                    with self.assertRaises(m.Refused):submit()
                else:
                    first=submit(); second=submit()
                    self.assertTrue(second['idempotent']);self.assertEqual(first['commit_seq'],second['commit_seq'])
                    with kernel._connect(root) as conn:
                        self.assertEqual(conn.execute("select count(*) from outbox where ledger_path like '%results.jsonl'").fetchone()[0],0)


class Actual105RetryTests(unittest.TestCase):
    def test_same_106_package_new_attempt_single_manifest_read_each(self):
        source=MISSION/'worker-v105/local_worker_client.py'
        manifest=json.loads((MISSION/'worker-v106/local-worker-client_windows_v1_v106_manifest.json').read_text())
        counter=iter([NOW,NOW+timedelta(seconds=2)])
        class Clock:
            @staticmethod
            def now(_):return next(counter)
        ns={'datetime':Clock,'timezone':timezone,'now_iso':lambda:NOW.isoformat(),'VERSION':'1.1.23.105',
            'Path':Path,'json':json,'hashlib':hashlib,'uuid':uuid,'os':__import__('os'),'zipfile':zipfile,
            'normalize_worker_version':lambda value:str(value).lstrip('Vv'),
            'file_hash':lambda path:hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            'atomic_write_json':lambda path,obj:path.write_text(json.dumps(obj))}
        selected(source,['_execute_worker_self_update','_manifest_identity_hash'],ns)
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            obj=types.SimpleNamespace(work_dir=Path(directory)/'work',evidence_dir=Path(directory)/'evidence',
                node_id='local-01',_runtime_source_hash='1eeb1bffc664e5af6b0c8a9db30eb61e56e9808f94268e1532b3ee6f874fae30',
                _runtime_instance_id='synthetic-current-runtime')
            obj.evidence_dir.mkdir()
            obj._manifest_url=lambda:'https://example.invalid/manifest.json'
            obj._fetch_worker_manifest=Mock(side_effect=[TimeoutError('The read operation timed out'),manifest])
            obj._manifest_identity_hash=types.MethodType(ns['_manifest_identity_hash'],obj)
            obj._local_package_identity=Mock(return_value={})
            obj._download_url_to_file=Mock(side_effect=lambda url,dest,timeout:shutil.copyfile(
                MISSION/'worker-v106/local-worker-client_windows_v1_v106.zip',dest))
            obj._ensure_persistent_supervisor_contract=Mock(return_value={'status':'installed'})
            obj._safe_write_json=lambda path,data:Path(path).write_text(json.dumps(data))
            obj.upload_evidence=Mock(return_value={'status':'stored','file_id':'synthetic-only'})
            params={k:manifest.get(k) for k in ('package_hash','source_hash')}
            params['manifest_identity_hash']=obj._manifest_identity_hash(manifest)
            method=types.MethodType(ns['_execute_worker_self_update'],obj)
            first=method('synthetic-attempt-one',params)
            first_bytes=Path(first['evidence_file']).read_bytes()
            self.assertEqual(first['status'],'failed')
            self.assertFalse((obj.work_dir/'pending_worker_release.json').exists())
            second=method('synthetic-new-task-once',params)
            self.assertEqual(second['status'],'success')
            self.assertTrue(second['activation_pending'])
            self.assertEqual(Path(first['evidence_file']).read_bytes(),first_bytes)
            self.assertEqual(obj._fetch_worker_manifest.call_count,2)
            self.assertTrue(all(call.kwargs['timeout']==30 for call in obj._fetch_worker_manifest.call_args_list))
            obj._download_url_to_file.assert_called_once()
            self.assertEqual(obj._download_url_to_file.call_args.kwargs['timeout'],600)
            pending=json.loads((obj.work_dir/'pending_worker_release.json').read_text())
            self.assertEqual(pending['source_hash'],manifest['source_hash'])
            self.assertEqual(pending['task_id'],'synthetic-new-task-once')


if __name__=='__main__':
    unittest.main(verbosity=2)
