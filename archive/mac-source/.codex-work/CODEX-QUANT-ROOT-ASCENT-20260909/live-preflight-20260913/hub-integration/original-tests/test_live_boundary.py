"""Source-derived HTTP/task roundtrip plus canonical preflight boundary tests."""
import ast,copy,hashlib,importlib.util,json,sqlite3,sys,tempfile,unittest,time
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

B=Path(__file__).resolve().parents[1]
C=B/'hub/candidate'
sys.path[:0]=[str(C/'10_scripts'),str(B.parent/'paired-readiness-20260913/publication116/worker-v116')]
import paired_research_contract as gate
import qf_paired_worker as old_worker

P0=json.loads((B/'initial-p0.json').read_bytes())
ORIGINAL=next(r['record'] for r in P0['records'] if r['commit']==3333 and r['ledger'].endswith('/tasks.jsonl'))


def endpoint_wire(path, name, task):
    tree=ast.parse(path.read_bytes())
    if name=='claim_task':name='task_claim'
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
    exprs=[]
    for node in ast.walk(fn):
        if isinstance(node,ast.Return) and isinstance(node.value,ast.Dict):
            pairs={k.value:v for k,v in zip(node.value.keys,node.value.values) if isinstance(k,ast.Constant)}
            if isinstance(pairs.get('status'),ast.Constant) and pairs['status'].value=='claimed' and 'task' in pairs:
                exprs.append(pairs['task'])
    assert len(exprs)==1,(name,len(exprs))
    ns={'task':task,'running':task,'task_type':task['task_type'], 'risk':'RESEARCH_EXECUTION',
        'task_risk_class':'RESEARCH_EXECUTION','params':task['params']}
    helpers=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='worker_claim_task_envelope']
    if helpers:exec(compile(ast.Module(body=helpers,type_ignores=[]),str(path),'exec'),ns)
    return eval(compile(ast.Expression(exprs[0]),str(path),'eval'),ns)


def receive(task):
    # Exercise the actual Worker HTTP receiving method, not a handbuilt merge.
    path=B/'preimage/11_packages/local-worker-client_windows_v1/local_worker_client.py'
    tree=ast.parse(path.read_bytes())
    method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='claim_task')
    response={'status':'claimed','task':copy.deepcopy(task),'claim_id':ORIGINAL['claim_id'],
              'worker_generation':ORIGINAL['worker_generation'],'lease_token':'isolated-test-token',
              'lease_expires_at':'2099-01-01T00:00:00Z'}
    ns={'retry_request':lambda call,*a,**k:call(),'Optional':Optional}
    exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),ns)
    worker=SimpleNamespace(config={},node_id='local-01',_runtime_instance_id=ORIGINAL['worker_generation'],
        _runtime_source_hash=ORIGINAL['params']['require_cashflow_worker_identity']['source_hash'],
        logger=SimpleNamespace(info=lambda *a:None,warning=lambda *a:None),
        client=SimpleNamespace(post=lambda *a:response),_record_hub_http_success=lambda *a:None,
        _record_hub_http_failure=lambda *a:None,_write_active_task_state=lambda *a:None)
    actual=ns['claim_task'](worker)
    worker.config['current_task']=actual['task_id']
    pin=ORIGINAL['params']['require_cashflow_worker_identity']
    worker._local_package_identity=lambda **k:dict(identity_proven=True,worker_version=pin['version'],
        runtime_source_hash=pin['source_hash'],package_hash=pin['package_hash'],manifest_identity_hash=pin['manifest_identity_hash'])
    worker._research_artifact_url_allowed=lambda url:url==ORIGINAL['params']['paired_input']['url']
    return worker,actual


class WireTests(unittest.TestCase):
    def test_old_fresh_and_replay_reproduce_exact_receiver_rejection(self):
        for endpoint in ['claim_task','replay_active_claim_reply']:
            wire=endpoint_wire(B/'preimage/06_services/cloud-hub-api/main.py',endpoint,ORIGINAL)
            self.assertNotIn('require_worker_version',wire)
            worker,task=receive(wire)
            with self.assertRaisesRegex(old_worker.ExecutionError,'^governed_program_required$'):
                old_worker.validate(worker,task)

    def test_new_fresh_and_replay_preserve_contract_and_pass_actual_old_validator(self):
        wires=[endpoint_wire(C/'06_services/cloud-hub-api/main.py',f,ORIGINAL) for f in ['claim_task','replay_active_claim_reply']]
        self.assertEqual(wires[0],wires[1])
        for wire in wires:
            self.assertNotIn('lease_token_sha256',wire)
            self.assertNotIn('producer_attestation_hash',wire)
            worker,task=receive(wire)
            result=old_worker.validate(worker,task)
            self.assertEqual(result[0]['claim_id'],ORIGINAL['claim_id'])

    def test_missing_version_is_not_silent_default(self):
        wire=endpoint_wire(C/'06_services/cloud-hub-api/main.py','claim_task',ORIGINAL)
        del wire['require_worker_version']
        worker,task=receive(wire)
        with self.assertRaisesRegex(old_worker.ExecutionError,'^worker_version_contract$'):
            old_worker.validate(worker,task)

    def test_legacy_envelope_unchanged(self):
        legacy={'task_id':'legacy','task_type':'heartbeat_probe','params':{},'target_node':'local-01'}
        self.assertEqual(endpoint_wire(C/'06_services/cloud-hub-api/main.py','claim_task',legacy),
                         endpoint_wire(B/'preimage/06_services/cloud-hub-api/main.py','claim_task',legacy))


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        (self.root/'14_ledgers').mkdir();(self.root/'11_packages').mkdir()
        self.con=sqlite3.connect(self.root/'14_ledgers/v8_canonical_core.sqlite3')
        self.con.execute('CREATE TABLE outbox(ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
        self.con.execute('CREATE TABLE commits(commit_seq INTEGER,created_at TEXT)')
        self.original=copy.deepcopy(ORIGINAL)
        self.write_original()
        self.manifest={'worker_version':'V1.1.23.117','source_hash':'1'*64,'package_hash':'2'*64,
                       'capabilities':[gate.CAPABILITY,gate.PREFLIGHT_CAPABILITY]}
        self.mp=self.root/'11_packages/local-worker-client_windows_v1_manifest.json'
        self.mp.write_text(json.dumps(self.manifest))
        identity={'version':'1.1.23.117','source_hash':'1'*64,'package_hash':'2'*64,'manifest_identity_hash':gate.digest(self.manifest)}
        marker={'schema':'qf_paired_live_preflight_v1','original_task_id':ORIGINAL['task_id'],
                'original_claim_id':ORIGINAL['claim_id'],'original_worker_generation':ORIGINAL['worker_generation'],
                'original_params_sha256':gate.digest(ORIGINAL['params']),
                'original_worker_identity':copy.deepcopy(ORIGINAL['params']['require_cashflow_worker_identity']),
                'economic_execution_forbidden':True,'max_seconds':120}
        self.task={k:copy.deepcopy(ORIGINAL[k]) for k in ['task_type','target_node','params','required_capabilities','require_worker_version']}
        self.task.update(task_id=gate.live_preflight_id(ORIGINAL['task_id'],ORIGINAL['claim_id'],identity),require_worker_version='V1.1.23.117')
        self.task['required_capabilities'].append(gate.PREFLIGHT_CAPABILITY)
        self.task['params'].update(require_cashflow_worker_identity=identity,paired_live_preflight=marker)

    def write_original(self):
        self.con.execute('DELETE FROM outbox')
        self.con.execute('INSERT INTO outbox VALUES(?,?,3333,1)',(str(self.root/'14_ledgers/tasks.jsonl'),json.dumps(self.original)))
        self.con.commit()

    def tearDown(self):self.con.close();self.tmp.cleanup()

    def test_valid_probe_does_not_authorize_economic_execution(self):
        receipt=gate.validate_live_preflight_task(self.task,self.root)
        self.assertEqual(receipt['allocation_consumption'],0)
        self.assertFalse(receipt['economic_execution_authorized'])

    def test_material_or_lineage_mutations_fail(self):
        for key,val in [('fee',0),('timeout_seconds',120),('research_semantic_sha256','f'*64),('dedup_key','changed')]:
            task=copy.deepcopy(self.task);task['params'][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):gate.validate_live_preflight_task(task,self.root)
        for key,val in [('max_seconds',121),('economic_execution_forbidden',False),('original_params_sha256','f'*64),('original_claim_id','changed'),('extra','field')]:
            task=copy.deepcopy(self.task);task['params']['paired_live_preflight'][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):gate.validate_live_preflight_task(task,self.root)

    def test_active_original_not_disturbed(self):
        self.original['status']='running';self.write_original()
        with self.assertRaisesRegex(ValueError,'original_not_terminal'):gate.validate_live_preflight_task(self.task,self.root)

    def test_nonmatching_projection_fail_closed(self):
        with self.assertRaisesRegex(ValueError,'projection_conflict'):gate.validate_live_preflight_task(self.task,self.root,states={})

    def test_old_worker_or_missing_cap_cannot_receive(self):
        for task in [copy.deepcopy(self.task),copy.deepcopy(self.task)]:
            if task==self.task:task['required_capabilities']=[gate.CAPABILITY]
            with self.assertRaises(ValueError):gate.validate_live_preflight_task(task,self.root)
        task=copy.deepcopy(self.task);task['params']['require_cashflow_worker_identity']['version']='1.1.23.116';task['require_worker_version']='V1.1.23.116'
        with self.assertRaisesRegex(ValueError,'preflight_worker_version'):gate.validate_live_preflight_task(task,self.root)

    def test_history_remains_valid_after_future_runtime_publication(self):
        self.mp.write_text(json.dumps(dict(self.manifest,worker_version='V1.1.23.118')))
        with self.assertRaisesRegex(ValueError,'published_runtime_mismatch'):gate.validate_live_preflight_task(self.task,self.root)
        self.assertFalse(gate.validate_live_preflight_task(self.task,self.root,historical=True)['economic_execution_authorized'])

    def test_replay_id_deterministic_and_contract_mutation_not_new_evidence(self):
        a=gate.validate_live_preflight_task(self.task,self.root)
        b=gate.validate_live_preflight_task(copy.deepcopy(self.task),self.root)
        self.assertEqual(a,b)
        self.task['task_id']+='-retry'
        with self.assertRaisesRegex(ValueError,'stable_identity'):gate.validate_live_preflight_task(self.task,self.root)

    def test_actual_program_reader_excludes_only_validated_engineering_probe(self):
        self.con.execute('INSERT INTO outbox VALUES(?,?,3338,1)',(str(self.root/'14_ledgers/tasks.jsonl'),json.dumps(self.task)))
        self.con.commit()
        path=C/'10_scripts/research_program_controller.py'
        fn=next(n for n in ast.parse(path.read_bytes()).body if isinstance(n,ast.FunctionDef) and n.name=='canonical_program_rows')
        ns={'ROOT':self.root,'sqlite3':sqlite3,'time':time,'digest':gate.digest,'json':json}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),ns)
        program={'program_id':ORIGINAL['params']['research_program_id'],'trials':[{'research_identity':{'test':'isolated'}}]}
        tasks,evidence=ns['canonical_program_rows'](program,self.root)
        self.assertEqual([t['task_id'] for t in tasks],[ORIGINAL['task_id']]);self.assertEqual(evidence,[])
        self.task['params']['paired_live_preflight']['economic_execution_forbidden']=False
        self.con.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=3338',(json.dumps(self.task),));self.con.commit()
        with self.assertRaisesRegex(ValueError,'execution_forbidden'):ns['canonical_program_rows'](program,self.root)


if __name__=='__main__':unittest.main(verbosity=2)
