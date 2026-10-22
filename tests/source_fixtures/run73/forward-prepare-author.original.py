"""Actual extracted issuer functions, explicit synthetic authorization fixtures.

Tests control-flow on a fresh local tempRoot; not Root authority acceptance,
ReaderR2 qualification, production ledger reconciliation, or a real signature.
"""
import ast,copy,hashlib,json,sys,tempfile,types,unittest
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from pathlib import Path

D=Path(__file__).resolve().parent
CURRENT=D/'research_deterministic_grant.py'
OLD=D.parent/'FROZEN_SOURCE_R1/research_deterministic_grant.py'
def encoded(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def require(ok,code):
    if not ok:raise ValueError(code)
def timestamp(value):return datetime.fromisoformat(value.replace('Z','+00:00'))
@contextmanager
def fixture_lock(*args):yield

class Fixture:
    def __init__(self,source=CURRENT):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.root.joinpath('14_ledgers').mkdir();self.events=[];self.cut=False;self.record=False
        tree=ast.parse(source.read_bytes());self.scope={}
        names=('PUBLISHED_OLD_ACTIVE','PUBLISHED_OLD_GRANT','PUBLISHED_OLD_POLICY','RECOVERY_TASK_IDS')
        for n in tree.body:
            if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id in names:
                self.scope[n.targets[0].id]=ast.literal_eval(n.value)
        assert all(n in self.scope for n in names)
        self.ref={'path':'synthetic/n/scope.json','sha256':'n'*64}
        self.before={'development_supply':{'enabled':False},'historical':'UNKNOWN_NOT_REFUNDED'}
        self.after=copy.deepcopy(self.before);self.after['old_k_enabled']=False
        self.reg=self.root/'14_ledgers/Registry.json';self.reg.write_bytes(encoded(self.after))
        limits={'cpu':180,'max_epoch_seconds':300}
        owner={'path':'06_services/cloud-hub-api/main.py','sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'}
        self.authority={'consumer_owners':{'main':owner},'source_pins':{'v8_canonical_kernel.py':'20ae057b03146f5b00bf870acd3a7e87dd048faacb48ba5def4a84725c67fb97'},
            'limits':dict(limits,max_epoch_seconds=1800),'not_before':'2026-10-22T00:00:00Z','expires_at':'2026-10-22T01:30:00Z','revocation_generation':13}
        self.oldscope=copy.deepcopy(self.authority);self.oldscope['limits']=limits
        self.objects={};self.rows=[];self.oldrows=[]
        for i,task_id in enumerate(self.scope['RECOVERY_TASK_IDS']):
            start=datetime(2026,10,22,tzinfo=timezone.utc)+timedelta(minutes=30*i)
            newrow={'epoch':i+1,'not_before':start.isoformat(),'expires_at':(start+timedelta(minutes=30)).isoformat(),
                'limits':dict(limits,max_epoch_seconds=1800),'catalog':[{'program':{'path':'new-program-'+str(i)},'execution_inputs':{'market':{'sha256':'same-market'}}}]}
            oldrow=copy.deepcopy(newrow);oldrow['limits']=limits;oldrow['catalog'][0]['program']={'path':'old-program-'+str(i)}
            for prefix in ('old','new'):
                task={'task_id':task_id};taskpath=prefix+'-task-'+str(i)
                self.objects[taskpath]=task
                self.objects[prefix+'-program-'+str(i)]={'cost_model':{'fees':'fixed'},'budget':{'seconds':180},
                    'trials':[{'research_identity':{'strategy':'same-cost-candidate'},'task_payload_path':taskpath,'task_payload_sha256':'synthetic'}]}
            self.rows.append(newrow);self.oldrows.append(oldrow)
        self.plan={'epochs':self.rows};self.prior={'delegation':{'path':'old-k-scope'}}
        self.decision={'limits':{'epoch_window_seconds':1800}}
        self.scope.update(Path=Path,copy=copy,encoded=encoded,decode=json.loads,require=require,timestamp=timestamp,
            published_k_decision=lambda *a:({'path':'synthetic/new-decision'},self.decision,self.plan),
            published_k_original_history=lambda *a:{'old_scope':self.oldscope,'revoked_registry':self.before},
            published_k_retired_registry=lambda *a:copy.deepcopy(self.after),
            epoch_plan=lambda root,scope:{'epochs':self.oldrows},obj=self.obj,
            PUBLISHED_DISPOSITION={'synthetic':'no_refund'},published_k_recovery_proof=self.proof,
            published_k_retirement_record=self.retirement,sha=lambda x:hashlib.sha256(x).hexdigest(),
            delegation=lambda *a:(self.ref,self.authority),issuer_process=lambda *a:None,
            raw_file=lambda path,cap:path.read_bytes(),physical=lambda root,path:root/path,
            REGISTRY='14_ledgers/Registry.json',policy_dir=lambda policy:Path('synthetic-new-policy'),
            spent_paths=lambda p:('synthetic-new-policy/spent.json','synthetic-new-policy/spend-intent.json'),
            SCHEMA='synthetic-schema',MISSION='synthetic-mission',BATCH='synthetic-batch',ZERO={},
            validate_catalog=lambda *a:self.events.append('catalog_validated'))
        for name in ('published_k_authority','prepare_k_published_recovery'):
            node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==name)
            exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),'exec'),self.scope)
        self.saved={}
        supply=types.ModuleType('research_development_supply');supply.lock=fixture_lock
        def replace(path,before,after):
            require(path.read_bytes()==before,'fixture_CAS_preimage');path.write_bytes(after);self.events.append('registry_replaced')
        supply.replace_checked=replace
        helper=types.ModuleType('qf_current_eligible_issuer_r8');helper.original_resource_writer_claim_guard=fixture_lock
        for name,module in [('research_development_supply',supply),('qf_current_eligible_issuer_r8',helper)]:
            self.saved[name]=sys.modules.get(name);sys.modules[name]=module
    def obj(self,root,ref):
        if ref==self.scope['PUBLISHED_OLD_POLICY']:return self.prior
        return self.objects[ref['path']]
    def proof(self,root,recovery,policy,*,create=False,fresh=False):
        if not self.cut:
            require(create,'published_k_frozen_cut_missing');self.cut=True;self.events.append('fresh_cut_created')
        return {'synthetic_cut':'no-refund-not-runtime-acceptance'}
    def retirement(self,root,recovery,policy,*,create=False):
        self.proof(root,recovery,policy)
        if not self.record:
            require(create,'published_k_retirement_record_missing');self.record=True;self.events.append('retirement_created')
        return {'synthetic_retirement':'old-k-already-disabled'}
    def ordinary(self):
        current=json.loads(self.reg.read_bytes())
        return self.scope['published_k_authority'](self.root,self.ref,self.authority,self.prior,current['development_supply'],current)
    def prepare(self):return self.scope['prepare_k_published_recovery'](self.root)
    def close(self):
        for name,value in self.saved.items():
            if value is None:sys.modules.pop(name,None)
            else:sys.modules[name]=value
        self.temp.cleanup()

class Tests(unittest.TestCase):
    def fixture(self,source=CURRENT):
        f=Fixture(source);self.addCleanup(f.close);return f
    def test_old_frozen_Source_reproduces_missing_new_cut_before_create(self):
        f=self.fixture(OLD)
        with self.assertRaisesRegex(ValueError,'published_k_frozen_cut_missing'):f.prepare()
        self.assertFalse(f.cut);self.assertFalse(f.record);self.assertEqual(f.events,[])
    def test_new_prepare_old_k_already_retired_creates_new_records_without_CAS_or_reserve(self):
        f=self.fixture();before=f.reg.read_bytes();out=f.prepare()
        self.assertEqual(f.events,['catalog_validated','fresh_cut_created','retirement_created'])
        self.assertEqual(f.reg.read_bytes(),before);self.assertEqual(out['new_reserved_executions'],0)
        self.assertEqual(out['old_reserved_worker_seconds'],900);self.assertIsNone(out['actual_worker_seconds'])
        self.assertTrue(out['no_refund']);self.assertTrue(out['replay'])
        self.assertFalse(out['new_grant']);self.assertFalse(out['task_write'])
        f.ordinary()
    def test_ordinary_authority_still_refuses_missing_cut(self):
        f=self.fixture()
        with self.assertRaisesRegex(ValueError,'published_k_frozen_cut_missing'):f.ordinary()
    def test_ordinary_authority_still_refuses_missing_retirement(self):
        f=self.fixture();f.cut=True
        with self.assertRaisesRegex(ValueError,'published_k_retirement_record_missing'):f.ordinary()
    def test_prepare_refuses_foreign_registry_before_creating_records(self):
        f=self.fixture();f.reg.write_bytes(encoded({'development_supply':{},'foreign':True}))
        with self.assertRaisesRegex(ValueError,'published_k_prepare_foreign_registry'):f.prepare()
        self.assertFalse(f.cut);self.assertFalse(f.record)
    def test_prepare_refuses_existing_new_grant_before_creating_records(self):
        f=self.fixture();p=f.root/'synthetic-new-policy/issued-grant.json';p.parent.mkdir();p.write_bytes(b'fixture-only')
        with self.assertRaisesRegex(ValueError,'published_k_prepare_before_new_issue_or_spend'):f.prepare()
        self.assertFalse(f.cut);self.assertFalse(f.record)
    def test_original_before_retirement_path_still_CASes_exact_once(self):
        f=self.fixture();f.reg.write_bytes(encoded(f.before));out=f.prepare()
        self.assertEqual(f.events,['catalog_validated','fresh_cut_created','retirement_created','registry_replaced'])
        self.assertEqual(f.reg.read_bytes(),encoded(f.after));self.assertFalse(out['replay'])
    def test_preparing_keyword_is_only_present_in_original_prepare_callsite(self):
        tree=ast.parse(CURRENT.read_bytes());calls=[]
        for node in tree.body:
            if isinstance(node,ast.FunctionDef):
                for c in ast.walk(node):
                    if isinstance(c,ast.Call)and isinstance(c.func,ast.Name)and c.func.id=='published_k_authority'and any(k.arg=='preparing'for k in c.keywords):calls.append(node.name)
        self.assertEqual(calls,['prepare_k_published_recovery'])

if __name__=='__main__':
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    print(json.dumps({'methods':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),
        'authorization_and_record_signing':'EXPLICIT_SYNTHETIC_FIXTURES','Root_actions':False}))
    raise SystemExit(not r.wasSuccessful())
