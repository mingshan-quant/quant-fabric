"""Isolated fixture regressions. No Root calls, signing or deployment."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ast,hashlib,importlib.util,json,os,sqlite3,sys,tempfile,unittest
HERE=Path(__file__).resolve().parents[1]
SUPPORT=HERE/'tests/source_fixtures/r44_stopped098'
sys.path.insert(0,str(SUPPORT))
def load(name,file):
    spec=importlib.util.spec_from_file_location(name,file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
P=load('candidate_provider',HERE/'executor/keyless_test_incident_root_source_v1.py')
K=load('candidate_r5',HERE/'executor/keyless_test_incident_v1.py')
A=load('candidate_parent',HERE/'tools/r44_stopped098_adopt.py')
def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def record_fixture():
    return {'package_sha256':P.STOPPED098_PACKAGE,'run_id':P.STOPPED098_RUN,'account_gate_scope':
      {'environment':'TEST','exchange':'binance','account_id':'qfthin-binance-test'},'retained':'FIXTURE_NOT_REAL_RECORD'}
def row_fixture():
    return {'digest':P.STOPPED098_PACKAGE,'run_id':P.STOPPED098_RUN,'status':'UNVERIFIED',
      'prepared_at':P.STOPPED098_PREPARED,'record':{'sqlite_blob_hex':P.canonical(record_fixture()).hex()}}
def db_fixture():
    row=row_fixture();root={'schema':[{'type':'table','name':'runs','sql':'fixture'}],
      'tables':{'runs':[{'digest':'old','run_id':K.OLD_RUN,'status':'UNVERIFIED'},row],
      'account_gate_intents':[{'body':'{"run_id":"old","notional":"50"}','state':'ORDER_KNOWN'}],
      'order_events':[],'cost_quotes':[{'key':'old','amount':'.89406564'}]}}
    trades={'schema':[{'type':'table','name':'trades'}],'tables':{'trades':[],'orders':[],'alembic_version':[{'version':'unchanged'}]}}
    journal={'schema':[{'type':'table','name':n}for n in sorted(P.STOPPED098_JOURNAL)],'tables':{n:[]for n in P.STOPPED098_JOURNAL}}
    return root,trades,journal

class PureRetention(unittest.TestCase):
    def setUp(self):
        self.pin=patch.object(P,'STOPPED098_RECORD_PIN',pin(P.canonical(record_fixture())));self.pin.start();self.addCleanup(self.pin.stop)
    def test_exact_zero_executed_bridge_preserves_other_books(self):
        root,trades,journal=db_fixture();P._stopped098_empty(trades,journal)
        want=P._stopped098_remove(root,row_fixture());before=deepcopy(root)
        ref={'row':row_fixture(),'root_after':pin(P.post_bytes(root)),'root_without098':pin(P.post_bytes(want))}
        out=P._stopped098_bridge(root,ref)
        self.assertEqual(root,before);self.assertEqual(out['tables']['cost_quotes'],root['tables']['cost_quotes'])
        self.assertEqual(out['tables']['account_gate_intents'],root['tables']['account_gate_intents'])
        self.assertEqual(out['tables']['runs'],[root['tables']['runs'][0]])
    def test_old_status_record_or_any_financial_change_rejected(self):
        root,_,_=db_fixture();want=P._stopped098_remove(root,row_fixture());ref={'row':row_fixture(),'root_after':pin(P.post_bytes(root)),'root_without098':pin(P.post_bytes(want))}
        for path,value in [('status','RUNNING'),('record',{'sqlite_blob_hex':b'{}'.hex()})]:
            bad=deepcopy(root);bad['tables']['runs'][1][path]=value
            with self.assertRaises(P.SourceError):P._stopped098_bridge(bad,ref)
        bad=deepcopy(root);bad['tables']['account_gate_intents'][0]['state']='RELEASED'
        with self.assertRaises(P.SourceError):P._stopped098_bridge(bad,ref)
    def test_unknown_old_run_or_duplicate_cannot_use_exact_exception(self):
        root,_,_=db_fixture();row=row_fixture();row['run_id']='dry-'+'f'*32
        with self.assertRaises(P.SourceError):P._stopped098_remove(root,row)
        root['tables']['runs'].append(row_fixture())
        with self.assertRaises(P.SourceError):P._stopped098_remove(root,row_fixture())
    def test_zero_trades_cannot_hide_each_local_table_or_root_order(self):
        root,trades,journal=db_fixture()
        for name in P.STOPPED098_JOURNAL:
            j=deepcopy(journal);j['tables'][name]=[{'retained':'unknown'}]
            with self.subTest(table=name),self.assertRaises(P.SourceError):P._stopped098_empty(trades,j)
        for table in ('trades','orders'):
            t=deepcopy(trades);t['tables'][table]=[{'id':1}]
            with self.assertRaises(P.SourceError):P._stopped098_empty(t,journal)
        for table in ('order_events','account_gate_intents'):
            r=deepcopy(root);r['tables'][table].append({'body':json.dumps({'run_id':P.STOPPED098_RUN})})
            with self.assertRaises(P.SourceError):P._stopped098_remove(r,row_fixture())
    def test_full_schema_and_table_sets_required(self):
        _,t,j=db_fixture();del j['tables']['account_native_cancel_terminal']
        with self.assertRaises(P.SourceError):P._stopped098_empty(t,j)
        root,_,_=db_fixture();ref={'row':row_fixture(),'root_after':pin(P.post_bytes(root)),'root_without098':{}}
        root['schema'].append({'type':'trigger','name':'x'})
        with self.assertRaises(P.SourceError):P._stopped098_bridge(root,ref)
    def test_reference_default_unsealed_rejects_before_read(self):
        with patch.object(P,'STOPPED098_REFERENCE_PIN',None),patch.object(P.os.path,'lexists',return_value=True),patch.object(P,'protected')as read:
            with self.assertRaisesRegex(P.SourceError,'NOT_SEALED'):P.stopped098_reference()
            read.assert_not_called()

class OriginalR5Slots(unittest.TestCase):
    def fixture(self,status='PREPARED'):
        c=sqlite3.connect(':memory:');c.executescript('''CREATE TABLE runs(digest,run_id,status,prepared_at,record);
        CREATE TABLE order_events(run_id,body);CREATE TABLE account_gate_scope(body,policy_hash,scope);
        CREATE TABLE account_gate_intents(body,client_order_id,intent_id,order_id,reason,receipt,scope,signal_id,state,strategy_id);''')
        obj=object.__new__(K.IncidentContract);obj.hids={K.OLD_RUN,*('dry-'+str(i)*32 for i in range(1,6))};obj.history={}
        # This fixture isolates the original cold _db contract, not warm recovery
        # or a transaction batch. The real constructor initializes both fields.
        obj.warm=False;obj._batch=None
        def row(pkg,rid,state):
            rec={'package_sha256':pkg,'run_id':rid,'account_gate_scope':{'environment':'TEST','exchange':'binance','account_id':'qfthin-binance-test'}}
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(pkg,rid,state,'2026-10-26T18:00:00Z',P.canonical(rec)));return rec
        for i,rid in enumerate(sorted(obj.hids)):
            rec=row(str(i+1)*64,rid,'UNVERIFIED'if rid==K.OLD_RUN else 'STOPPED')
            obj.history[rid]={'run':{'record':rec,'status':'UNVERIFIED'if rid==K.OLD_RUN else 'STOPPED','prepared_at':'2026-10-26T18:00:00Z'}}
        obj.record=row('a'*64,'dry-'+'a'*32,status);obj.doc={'target_prepared_at':'2026-10-26T18:00:00Z'}
        old=row(P.STOPPED098_PACKAGE,P.STOPPED098_RUN,'UNVERIFIED')
        obj.scope_row={'body':'{"fixture":true}','policy_hash':'policy','scope':K.SCOPE};c.execute('INSERT INTO account_gate_scope VALUES(?,?,?)',tuple(obj.scope_row.values()))
        obj.old_rows=[]
        for i in range(54):
            v={'body':json.dumps({'run_id':K.OLD_RUN,'notional':'50'if i==0 else'0'}),'client_order_id':'c'+str(i),'intent_id':'i'+str(i),
              'order_id':'dry_run_1'if i==0 else None,'reason':None,'receipt':None,'scope':K.SCOPE,'signal_id':'s'+str(i),'state':'ORDER_KNOWN'if i==0 else'ABORTED','strategy_id':'old'}
            c.execute('INSERT INTO account_gate_intents VALUES(?,?,?,?,?,?,?,?,?,?)',tuple(v.values()));obj.old_rows.append(v)
        obj.old_ids={v['intent_id']for v in obj.old_rows};obj.target={'intent_id':'new'};proof={'good':True}
        def guard(conn,r,events):
            K.need(proof['good']and r['run_id']==P.STOPPED098_RUN and r['status']=='UNVERIFIED'and K.parsed(r['record'])==old,'fixture_full_stopped098_guard')
            return True
        obj.provider=SimpleNamespace(stopped098_row=guard,stopped098_slot=lambda conn,record:proof['good'])
        c.commit();return c,obj,proof
    def test_original_db_scope_accepts_only_verified_stopped098_and_preserves54(self):
        c,obj,_=self.fixture();before=c.serialize();self.assertEqual(obj._db(c,obj.record,'native_slot'),[]);self.assertEqual(c.serialize(),before)
        self.assertEqual(c.execute("SELECT count(*) FROM account_gate_intents").fetchone(),(54,));c.close()
    def test_original_db_rejects_missing_stop_proof_status_and_extra_unverified(self):
        for effect in ('no_guard','bad_guard','wrong_status','unknown_run'):
            c,obj,proof=self.fixture()
            if effect=='no_guard':obj.provider=SimpleNamespace()
            if effect=='bad_guard':proof['good']=False
            if effect=='wrong_status':c.execute('UPDATE runs SET status="RUNNING" WHERE run_id=?',(P.STOPPED098_RUN,))
            if effect=='unknown_run':c.execute('UPDATE runs SET run_id=? WHERE run_id=?',('dry-'+'f'*32,P.STOPPED098_RUN))
            with self.subTest(effect=effect),self.assertRaises(K.ContractError):obj._db(c,obj.record,'native_slot')
            c.close()
    def test_native_slot_accepts_exact_two_only_after_original_check(self):
        c,obj,_=self.fixture();calls=[];obj.check=lambda *a:calls.append('original_full_check')
        obj.native_slot(c,obj.record,[(P.STOPPED098_RUN,),(K.OLD_RUN,)])
        self.assertEqual(calls,['original_full_check'])
        for rows in ([(K.OLD_RUN,),(P.STOPPED098_RUN,),('third',)],[(P.STOPPED098_RUN,),(P.STOPPED098_RUN,)],[(K.OLD_RUN,),('unknown',)]):
            with self.assertRaises(K.ContractError):obj.native_slot(c,obj.record,rows)
        obj.provider.stopped098_slot=lambda *a:False
        with self.assertRaises(K.ContractError):obj.native_slot(c,obj.record,[(K.OLD_RUN,),(P.STOPPED098_RUN,)])
        c.close()
    def test_native_slot_original_failure_cannot_be_bypassed_by_stop_exception(self):
        c,obj,_=self.fixture()
        def failed(*a):raise K.ContractError('original_R5_fact_failed')
        obj.check=failed
        with self.assertRaisesRegex(K.ContractError,'original_R5_fact_failed'):obj.native_slot(c,obj.record,[(K.OLD_RUN,),(P.STOPPED098_RUN,)])
        c.close()
    def test_unknown_future_status_still_denied(self):
        c,obj,_=self.fixture('UNVERIFIED')
        with self.assertRaisesRegex(K.ContractError,'target_authoritative'):obj._db(c,obj.record,'native_slot')
        c.close()
    def test_original_check_rejects_next_UTC_day_without_changing_basis(self):
        c,obj,_=self.fixture();before=c.serialize();obj.basis={'risk_day':'2026-10-26'}
        obj.doc.update(stop_completed_at='2026-10-26T03:00:00Z',effective_source_commit='f'*40,effective_code_hashes={})
        for item in obj.history.values():item['tables_sha256']='fixture-history-pin'
        frame={'stop_result_sha256':K.STOP_SHA,'old_kernel_reappeared':[],'old_run_cgroup_members':[],'old_restart_sources':[],
          'history_tables':{rid:v['tables_sha256']for rid,v in obj.history.items()},'actual_config_dry_run':True,
          'actual_runmode':'DRY_RUN','credential_keys_present':[],'external_order_sources':[],'sdk_pins_verified':True,
          'effective_source_commit':'f'*40,'effective_code_hashes':{},'target_prepared_source_verified':True,
          'local_phase':None,'local_request_body':None,'local_order_id':None,'signal_consumed':False,'native_dispatches':[]}
        obj.provider.capture=lambda *args:frame
        for day in('2026-10-26','2026-10-27'):
            frame['sampled_at']=day+'T18:00:00Z';obj.clock=lambda:P.utc(frame['sampled_at'])
            if day=='2026-10-26':obj.check(c,obj.record,'native_slot')
            else:
                with self.assertRaisesRegex(K.ContractError,'incident_no_day_reset'):obj.check(c,obj.record,'native_slot')
        self.assertEqual(c.serialize(),before);self.assertEqual(obj.basis,{'risk_day':'2026-10-26'});c.close()

class ExistingWiring(unittest.TestCase):
    def test_parent_has_one_exact_profile_and_original_limits(self):
        argv=A.parent_argv('/opt/quant-fabric/06_services/research-executor-v1/releases/'+'a'*40)
        binds=[x for x in argv if 'Bind'in x]
        self.assertEqual(len(binds),1);self.assertTrue(binds[0].endswith('/R44_PREPARE_TEST_ONCE_'+P.INACTIVE_PACKAGE+'/NATIVE_PROFILE.json'))
        self.assertIn('--property=ProtectHome=tmpfs',argv);self.assertIn('--property=MemoryMax=134217728',argv)
        self.assertIn('--property=MemorySwapMax=0',argv);self.assertIn('--property=TasksMax=32',argv)
    # Current order configuration and its generated-file hash are covered by
    # test_freqtrade_consumer.ConsumerTests.test_prepared_config_pins_complete_keyless_order_types.
    # This historical fixture namespace must not pin the whole current consumer.
    def test_R5_provider_pin_and_preserved_v1_risk_methods(self):
        self.assertEqual(K.ROOT_PROVIDER_SHA256,pin((HERE/'executor/keyless_test_incident_root_source_v1.py').read_bytes())['sha256'])
        authority=(HERE/'tools/r44_stopped098_authority.py').read_text()
        original_authority=(SUPPORT/'original_authority_builder.py').read_text()
        def top_function(source,name):
            return ast.dump(next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name==name),include_attributes=False)
        # V2 adds warm recovery below the preserved V1 builder. Compare the
        # original builder itself; whole-file equality would reject that extension.
        self.assertEqual(top_function(authority,'build'),top_function(original_authority,'build'))
        warm_pin=next(ast.literal_eval(n.value)for n in ast.parse(authority).body if isinstance(n,ast.Assign)
          and any(isinstance(t,ast.Name)and t.id=='WARM_PROVIDER_SHA'for t in n.targets))
        self.assertEqual(warm_pin,K.ROOT_PROVIDER_SHA256)
        old=(SUPPORT/'original_r5.py').read_text();new=(HERE/'executor/keyless_test_incident_v1.py').read_text()
        def method(s,name):
            cls=next(n for n in ast.parse(s).body if isinstance(n,ast.ClassDef)and n.name=='IncidentContract')
            return ast.dump(next(n for n in cls.body if isinstance(n,ast.FunctionDef)and n.name==name),include_attributes=False)
        # check/risk_view now include batch freshness and warm-state handling;
        # the unchanged financial and immutable-history guards stay bound here.
        for name in ('entry_reason','reconcile_targets','assert_mutable_intent'):
            self.assertEqual(method(old,name),method(new,name))


class RootOriginalBuilderFixture:
    """Actual SQLite backups under an isolated directory; crypto/kernel mocked
    at those explicit outer boundaries. No fixture is a Root fact."""
    def __enter__(self):
        import shutil
        from contextlib import ExitStack
        self.stack=ExitStack();self.temp=self.stack.enter_context(tempfile.TemporaryDirectory(dir=HERE));self.root=Path(self.temp)
        self.base=self.root/'base';self.base.mkdir();self.work=self.root/'private-root/stop';self.work.mkdir(parents=True,mode=0o700)
        self.control=self.base/'control';self.control.mkdir();self.config=self.root/'native_runtime.json'
        self.proc=self.root/'proc';self.proc.mkdir()
        self.record=record_fixture();rawconfig=P.canonical({'dry_run':True});strategy=b'fixture strategy';profile=b'{"fixture":true}'
        self.record.update(config_sha256=P.sha(rawconfig),strategy_sha256=P.sha(strategy),native_profile_sha256=P.sha(profile))
        self.row=dict(row_fixture(),record={'sqlite_blob_hex':P.canonical(self.record).hex()})
        self.oldruns={};self.allpaths=[];db=self.base/'consumer.sqlite3';self.db=db
        with sqlite3.connect(db)as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,prepared_at,record);CREATE TABLE order_events(run_id,body);CREATE TABLE account_gate_intents(body,state);CREATE TABLE costs(amount);')
            c.execute('INSERT INTO costs VALUES(?)',('-.89406564',));c.execute('INSERT INTO account_gate_intents VALUES(?,?)',('{"run_id":"legacy","notional":"50"}','ORDER_KNOWN'))
            for i in range(1,7):
                pkg=str(i)*64;rid=K.OLD_RUN if i==1 else'dry-'+str(i)*32
                rec={'package_sha256':pkg,'run_id':rid};self.oldruns[rid]={'run':{'record':rec}}
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(pkg,rid,'UNVERIFIED'if i==1 else'STOPPED','legacy',P.canonical(rec)))
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(P.INACTIVE_PACKAGE,P.INACTIVE_RUN,'PREPARED','inactive',b'{}'))
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(P.STOPPED098_PACKAGE,P.STOPPED098_RUN,'UNVERIFIED',P.STOPPED098_PREPARED,P.canonical(self.record)))
        self.allpaths=[db]
        for pkg in (P.STOPPED098_PACKAGE,*(str(i)*64 for i in range(1,7))):
            state=self.base/pkg/'state';state.mkdir(parents=True)
            for name in P.STATE_NAMES:
                path=state/name
                with sqlite3.connect(path)as c:
                    if name.startswith('trades'):
                        c.executescript('CREATE TABLE trades(id,profit);CREATE TABLE orders(id);CREATE TABLE alembic_version(version);')
                        c.execute('INSERT INTO alembic_version VALUES(?)',('fixture',))
                        if pkg!=P.STOPPED098_PACKAGE:c.execute('INSERT INTO trades VALUES(?,?)',(1,'-.14901094'))
                    else:
                        for table in sorted(P.STOPPED098_JOURNAL):c.execute('CREATE TABLE '+table+'(key,body)')
                path.chmod(0o600);self.allpaths.append(path)
        def logical(path):
            with sqlite3.connect(path)as c:return P.dump_connection(c)
        root=logical(db);trades=logical(self.base/P.STOPPED098_PACKAGE/'state'/P.STATE_NAMES[0]);journal=logical(self.base/P.STOPPED098_PACKAGE/'state'/P.STATE_NAMES[1])
        business={'root':root,'trades':trades,'journal':journal,'history':{'fixture':'preserved'}}
        self.inactive_row=next(v for v in root['tables']['runs']if v['run_id']==P.INACTIVE_RUN)
        without=deepcopy(root);without['tables']['runs'].remove(self.row)
        original=deepcopy(without);original['tables']['runs'].remove(self.inactive_row)
        self.oldroot={'schema':original['schema'],'POST_logical_sha256':P.sha(P.post_bytes(original))}
        self.inactive={'row':self.inactive_row,'root_after':pin(P.post_bytes(without)),'original386_root_sha256':self.oldroot['POST_logical_sha256']}
        self.reference={'root_consumer_database':self.oldroot,'history_databases':[{'source':str(path),'logical_sha256':P.sha(P.post_bytes(logical(path)))}for path in self.allpaths[3:]]}
        base=self.base/P.STOPPED098_PACKAGE;inp=base/'input';(inp/'strategies').mkdir(parents=True);(base/'control').mkdir()
        bootstrap=(SUPPORT/'original_bootstrap.py').read_bytes()
        objects={'input/binding.json':P.canonical(self.record),'input/config.json':rawconfig,'input/manifest.json':b'{"test":true}',
                 'input/strategies/strategy.py':strategy,'input/qf_runtime_bootstrap.py':bootstrap,'state/loaded_runtime.json':b'{"dry_run":true}',
                 'control/entry_gate.json':b'{"new_entries_allowed":false}'}
        for name,raw in objects.items():f=base/name;f.write_bytes(raw);f.chmod(0o600)
        self.config.write_bytes(P.canonical({'selected_package_sha256':P.STOPPED098_PACKAGE,'preflight':{'run_id':P.STOPPED098_RUN,'valid_until':'2026-10-26T15:01:00Z'}}));self.config.chmod(0o600)
        profile_path=self.work.parent/('R44_PREPARE_TEST_ONCE_'+P.STOPPED098_PACKAGE)/'NATIVE_PROFILE.json';profile_path.parent.mkdir();profile_path.write_bytes(profile);profile_path.chmod(0o600)
        protected={str(base/name):pin(objects[name])for name in('state/loaded_runtime.json','control/entry_gate.json')};protected[str(self.config)]=pin(self.config.read_bytes())
        for name in A.AUTH_NAMES:protected[str(self.control/name)]=pin(('old-authority:'+name).encode())
        members={'3062013':167102000,'3062015':167102025}
        runtime={'pid':3062013,'birth':167102000,'members':members,'bootstrap':3062015,'bootstrap_inner_pid':2,'uid_processes':members,
                 'parent_quiet':True,'account_request_exists':False,'gate':{'run_id':P.STOPPED098_RUN,'package_sha256':P.STOPPED098_PACKAGE,'new_entries_allowed':False},
                 'heartbeat':{'run_id':P.STOPPED098_RUN,'new_entries_allowed':False}}
        pre={'business':business,'protected':protected,'healthy':{},'runtime':runtime};post={k:pre[k]for k in('business','protected','healthy')}
        result={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False}
        unit='qf-native-'+P.STOPPED098_RUN+'.service'
        intent={'unit':unit,'argv':['/usr/bin/systemctl','stop','--no-block',unit],'members':members,'pre_sha256':P.sha(P.canonical(pre)),
                'disposition':'ONE_EXACT_CHILD_STOP_UNRECONCILED','restore_authorized':False}
        self.docs={'PRE.json':pre,'POST.json':post,'RESULT.json':result,'STOP_INTENT.json':intent,'SUBMITTED.json':{'returncode':0}}
        self.cert={}
        for name,value in self.docs.items():raw=P.post_bytes(value);f=self.work/name;f.write_bytes(raw);f.chmod(0o600);self.cert[name]=pin(raw)
        for phase in('sqlite','sqlite_post'):
            folder=self.work/phase;folder.mkdir(mode=0o700)
            for i,path in enumerate(self.allpaths):
                dest=folder/(str(i)+'.sqlite3');shutil.copyfile(path,dest);dest.chmod(0o600)
                meta={'source':str(path),'backup':dest.name,'pin':pin(dest.read_bytes()),'logical_sha256':P.sha(P.canonical(logical(dest))),'restore_authorized':False}
                f=folder/(str(i)+'.json');f.write_bytes(P.post_bytes(meta));f.chmod(0o600)
        originalprotected=P.protected
        def fixtureprotected(path,cap=50000,owner=0,pin=None,private=False,empty=False):return originalprotected(path,cap,os.getuid(),pin,private,empty)
        @contextmanager
        def ro(path,owner,historical_quiet=False):
            c=sqlite3.connect(Path(path).as_uri()+'?mode=ro',uri=True)
            try:c.execute('PRAGMA query_only=ON');c.execute('BEGIN');yield c
            finally:c.close()
        for key,value in {'BASE':self.base,'ROOT':self.root,'CONTROL':self.control,'NATIVE_CONFIG':self.config,'STOPPED098_WORK':self.work,
                          'STOPPED098_CERTIFICATE':self.cert,'STOPPED098_RECORD_PIN':pin(P.canonical(self.record))}.items():self.stack.enter_context(patch.object(P,key,value))
        original_lstat=Path.lstat
        fixture_work=self.work
        class RootDirectoryStat:
            st_uid=0
            def __init__(self,original):self.original=original
            def __getattr__(self,key):return getattr(self.original,key)
        def fixture_lstat(path):
            value=original_lstat(path)
            return RootDirectoryStat(value)if path==fixture_work else value
        self.stack.enter_context(patch.object(Path,'lstat',fixture_lstat))
        self.stack.enter_context(patch.object(P.os,'geteuid',return_value=0))
        self.stack.enter_context(patch.object(P,'protected',side_effect=fixtureprotected))
        self.stack.enter_context(patch.object(P,'readonly_db',side_effect=ro))
        self.stack.enter_context(patch.object(P,'inactive_reference',return_value=self.inactive))
        self.stack.enter_context(patch.object(P,'read_original_baseline',return_value=P.post_bytes({'runs':self.oldruns})))
        self.stack.enter_context(patch.object(P,'fixed_copy',return_value=P.post_bytes(self.reference)))
        self.stack.enter_context(patch.object(P,'_stopped098_signed'))
        return self
    def seal(self,ref):
        raw=P.post_bytes(ref);self.stack.enter_context(patch.object(P,'STOPPED098_REFERENCE_PIN',pin(raw)))
        for name,data in ((P.STOPPED098_REFERENCE_NAME,raw),(P.STOPPED098_REFERENCE_SHA_NAME,(P.sha(raw)+'\n').encode())):
            path=self.control/name;path.write_bytes(data);path.chmod(0o600)
        self.stack.enter_context(patch.object(P,'root_tree'))
    def fresh_mocks(self):
        realpath=Path
        self.stack.enter_context(patch.object(P,'Path',side_effect=lambda *a,**k:self.proc if a==('/proc',)else realpath(*a,**k)))
        self.stack.enter_context(patch.object(P,'_birth',side_effect=FileNotFoundError))
        self.stack.enter_context(patch.object(P,'_cgroup_members',return_value=set()))
        self.stack.enter_context(patch.object(P,'_unit',return_value={'LoadState':'not-found','ActiveState':'inactive','MainPID':'0','ControlPID':'0'}))
        self.stack.enter_context(patch.object(P.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'LoadState=not-found\nActiveState=inactive\nMainPID=0\nControlPID=0\n',stderr=b'')))
    def __exit__(self,*args):return self.stack.__exit__(*args)

class ActualSQLiteDescriptorBuilder(unittest.TestCase):
    def test_full_root_builder_and_15_backups_both_phases(self):
        with RootOriginalBuilderFixture()as f:
            ref=P.stopped098_build_reference()
            self.assertEqual(ref['row'],f.row);self.assertEqual(ref['root_without098'],f.inactive['root_after'])
            self.assertEqual(len(ref['backups']['sqlite']),15);self.assertEqual(len(ref['backups']['sqlite_post']),15)
            self.assertFalse(ref['admission_authorized']);self.assertFalse(ref['restore_authorized'])
            # Real386 historical items use logical_sha256; root alone POST_logical_sha256.
            self.assertEqual(set(f.reference['history_databases'][0]),{'source','logical_sha256'})
    def test_missing_backup_or_metadata_source_alias_is_rejected(self):
        for change in('missing','alias'):
            with RootOriginalBuilderFixture()as f:
                if change=='missing':(f.work/'sqlite/14.sqlite3').unlink()
                else:
                    m=f.work/'sqlite/14.json';v=json.loads(m.read_text());v['source']=str(f.db);m.write_bytes(P.post_bytes(v))
                with self.subTest(change=change),self.assertRaises(P.SourceError):P.stopped098_build_reference()
    def test_intact_result_alone_cannot_hide_changed_pre_or_backup(self):
        for name in('PRE.json','sqlite_post/9.sqlite3'):
            with RootOriginalBuilderFixture()as f:
                path=f.work/name;path.write_bytes(path.read_bytes()+b'changed')
                with self.subTest(name=name),self.assertRaises(P.SourceError):P.stopped098_build_reference()
    def test_bootstrap_cannot_be_frozen_from_unbound_current_bytes(self):
        with RootOriginalBuilderFixture()as f:
            (f.base/P.STOPPED098_PACKAGE/'input/qf_runtime_bootstrap.py').write_bytes(b'unknown bootstrap')
            with self.assertRaisesRegex(P.SourceError,'original396_bootstrap'):P.stopped098_build_reference()
    def test_sealed_runtime_never_reads_root_stop_evidence(self):
        with RootOriginalBuilderFixture()as f:
            ref=P.stopped098_build_reference();f.seal(ref);f.fresh_mocks()
            # Entire old Root WORK made invisible, equivalent to parent tmpfs.
            renamed=f.work.with_name('hidden');f.work.rename(renamed)
            with sqlite3.connect(f.db)as c:self.assertTrue(P.stopped098_fresh_guard(ref,c))
    def test_current_journal_change_or_old_pid_reappearance_is_rejected(self):
        for effect in('journal','birth'):
            with RootOriginalBuilderFixture()as f:
                ref=P.stopped098_build_reference();f.seal(ref);f.fresh_mocks()
                if effect=='journal':
                    with sqlite3.connect(f.base/P.STOPPED098_PACKAGE/'state/entry_attempts.sqlite3')as c:c.execute('INSERT INTO signals VALUES(?,?)',('new','{}'))
                    guard=patch.object(P,'_birth',side_effect=FileNotFoundError)
                else:guard=patch.object(P,'_birth',return_value=167102000)
                with guard,sqlite3.connect(f.db)as c,self.assertRaises(P.SourceError):P.stopped098_fresh_guard(ref,c)
    def test_expired_original_config_can_support_prepare_but_cannot_be_renewed(self):
        with RootOriginalBuilderFixture()as f:
            ref=P.stopped098_build_reference();f.seal(ref);f.fresh_mocks()
            with sqlite3.connect(f.db)as c:self.assertTrue(P.stopped098_fresh_guard(ref,c))
            cfg=json.loads(f.config.read_text());cfg['preflight']['valid_until']='2030-01-01T00:00:00Z';f.config.write_bytes(P.canonical(cfg))
            with sqlite3.connect(f.db)as c,self.assertRaisesRegex(P.SourceError,'only_original_expired_config'):P.stopped098_fresh_guard(ref,c)
    def test_original_root_projection_filters_only_future_target_then_bridges_098_and_e1(self):
        with RootOriginalBuilderFixture()as f:
            ref=P.stopped098_build_reference();f.seal(ref);f.fresh_mocks()
            r={'run_id':'dry-'+'a'*32,'package_sha256':'a'*64}
            with sqlite3.connect(f.db)as c:
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(r['package_sha256'],r['run_id'],'PREPARED','future',P.canonical(r)));c.commit()
                provider=object.__new__(P.RootProvider);provider.record=r;provider.hids=set(f.oldruns);provider.inactive=f.inactive;provider.stopped098=ref;provider.ref=f.reference
                with patch.object(P,'inactive_fresh_guard'):
                    got=provider.root_projection(c);self.assertEqual(len(got),9)
                    c.execute('UPDATE costs SET amount="0"')
                    with self.assertRaisesRegex(P.SourceError,'full_root_preimage'):provider.root_projection(c)
    def test_private_prepare_projection_uses_same_stop_guard_and_preserves_books(self):
        source=(SUPPORT/'original_prepare.py').read_text()
        anchor="    if ROOT_SOURCE is not None and hasattr(ROOT_SOURCE,'inactive_projection'):out=ROOT_SOURCE.inactive_projection(out,ref)"
        self.assertEqual(source.count(anchor),1)
        added="    if ROOT_SOURCE is not None and hasattr(ROOT_SOURCE,'stopped098_projection'):out=ROOT_SOURCE.stopped098_projection(out)"
        self.assertIn('+'+added,(SUPPORT/'PREPARATION_PROJECTION.patch').read_text())
        node=next(n for n in ast.parse(source.replace(anchor,added+'\n'+anchor)).body if isinstance(n,ast.FunctionDef)and n.name=='original_projection')
        env={'ROOT_SOURCE':P,'PACKAGE':'b'*64,'RUN':'dry-'+'b'*32,'need':A.need,'sha':P.sha,'encoded':P.post_bytes}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'fixture-existing-prepare','exec'),env)
        with RootOriginalBuilderFixture()as f:
            ref=P.stopped098_build_reference();f.seal(ref);f.fresh_mocks()
            with patch.object(P,'inactive_fresh_guard'),sqlite3.connect(f.db)as c:
                before=c.serialize();logical=P.dump_connection(c)
                self.assertIsNone(env['original_projection'](logical,f.reference['root_consumer_database']))
                self.assertEqual(c.serialize(),before)
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(env['PACKAGE'],env['RUN'],'PREPARED','future',b'{}'));c.commit()
                logical=P.dump_connection(c);target=next(r for r in logical['tables']['runs']if r['run_id']==env['RUN']);before=c.serialize()
                self.assertEqual(env['original_projection'](logical,f.reference['root_consumer_database'],prepared=target),target)
                self.assertEqual(c.serialize(),before)
                changed=deepcopy(logical);changed['tables']['costs'][0]['amount']='0'
                with self.assertRaisesRegex(P.SourceError,'full_root_preimage'):env['original_projection'](changed,f.reference['root_consumer_database'],prepared=target)


class ExactForwardAuthorityCAS(unittest.TestCase):
    @contextmanager
    def fixture(self):
        with tempfile.TemporaryDirectory(dir=HERE)as td:
            d=Path(td);paths=[d/('authority'+str(i))for i in range(6)]
            old={p:('old'+str(i)).encode()for i,p in enumerate(paths)};new={p:('new'+str(i)).encode()for i,p in enumerate(paths)}
            for path,raw in old.items():path.write_bytes(raw)
            proxy=SimpleNamespace(read=lambda p:Path(p).read_bytes(),stamp=lambda:'fixture')
            yield d,paths,old,new,proxy
    def test_archives_all_six_raw_preimages_and_replaces_once(self):
        with self.fixture()as(d,paths,old,new,proxy):
            work=d/'work';A._forward_cas_files(proxy,work,old,new,paths)
            for i,path in enumerate(paths):
                self.assertEqual(path.read_bytes(),new[path]);self.assertEqual((work/('BEFORE.'+str(i))).read_bytes(),old[path])
            with self.assertRaisesRegex(ValueError,'EXISTING_WORK'):A._forward_cas_files(proxy,work,old,new,paths)
    def test_partial_replace_keeps_complete_old_raw_and_cannot_retry(self):
        with self.fixture()as(d,paths,old,new,proxy):
            work=d/'work';replace=os.replace;calls=[]
            def interrupted(src,dst):
                if calls:raise KeyboardInterrupt()
                calls.append(str(dst));replace(src,dst)
            with patch.object(A.os,'replace',side_effect=interrupted),self.assertRaises(KeyboardInterrupt):A._forward_cas_files(proxy,work,old,new,paths)
            self.assertTrue((work/'FAILURE.json').exists());self.assertFalse((work/'INSTALL.receipt.json').exists())
            for i,path in enumerate(paths):self.assertEqual((work/('BEFORE.'+str(i))).read_bytes(),old[path])
            self.assertEqual(paths[0].read_bytes(),new[paths[0]]);self.assertEqual(paths[1].read_bytes(),old[paths[1]])
            with self.assertRaisesRegex(ValueError,'EXISTING_WORK'):A._forward_cas_files(proxy,work,old,new,paths)
    def test_preimage_drift_rejected_before_event_or_any_write(self):
        with self.fixture()as(d,paths,old,new,proxy):
            paths[4].write_bytes(b'changed');before={p:p.read_bytes()for p in paths}
            with self.assertRaisesRegex(ValueError,'OLD_PREIMAGE'):A._forward_cas_files(proxy,d/'work',old,new,paths)
            self.assertFalse((d/'work').exists());self.assertEqual({p:p.read_bytes()for p in paths},before)
    def test_archive_parent_fsync_failure_never_replaces_authority(self):
        with self.fixture()as(d,paths,old,new,proxy):
            work=d/'work'
            with patch.object(A.os,'fsync',side_effect=OSError('parent directory sync failed')),patch.object(A.os,'replace')as replace:
                with self.assertRaisesRegex(OSError,'parent directory sync failed'):A._forward_cas_files(proxy,work,old,new,paths)
                replace.assert_not_called()
            self.assertEqual({p:p.read_bytes()for p in paths},old)
            self.assertEqual(list(work.iterdir()),[])
            self.assertFalse(any(d.glob('*.stopped098-forward.tmp')))
            with self.assertRaisesRegex(ValueError,'EXISTING_WORK'):A._forward_cas_files(proxy,work,old,new,paths)
    def test_no_future_target_calls_no_source_or_host_operation(self):
        with patch.object(A,'FORWARD_AFTER_STOPPED098_PACKAGE',None),patch.object(A,'source_and_bundle')as builder:
            with self.assertRaisesRegex(ValueError,'NEW_TARGET_NOT_BOUND'):A.forward_install_after_stopped098(None,None,None,None,None,None,None)
            builder.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
