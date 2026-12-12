"""Independent deterministic rev2 audit; only private synthetic local fixtures."""
from pathlib import Path
from datetime import datetime
from contextlib import ExitStack, contextmanager
import ast, builtins, copy, gzip, hashlib, json, os, sqlite3, sys, types, unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r41_cost_quote_wiring_v2 as T
R,Q,N,O,D,P=T.R,T.Q,T.N,T.O,T.D,T.P
EVIDENCE={}

class Independent(unittest.TestCase):
    def setUp(self):
        self.f=T.Wiring('test_01_default_absent_no_store_or_file');self.f.setUp()
    def tearDown(self):self.f.tearDown()

    @contextmanager
    def native(self,*,enabled=True,account=False):
        f=self.f
        f.base=f.base/'consumer'/f.run['package_sha256']
        (f.base/'control').mkdir(parents=True,mode=0o700);(f.base/'state').mkdir()
        if enabled:f.enable()
        loaded={k:f.run[k] for k in ('run_id','package_sha256','strategy_class','strategy_sha256','params_sha256')}
        loaded.update(freqtrade_version='2026.9',dry_run=True,exchange_credentials_present=False,pid=7)
        if account:
            f.run.update(account_gate_scope={'source_commit':'d'*40},account_gate_config_sha256='e'*64,daily_support_sha256='f'*64)
            loaded.update(account_gate_source_commit='d'*40,account_gate_config_sha256='e'*64,daily_support_sha256='f'*64)
        (f.base/'state/loaded_runtime.json').write_bytes(T.js(loaded))
        (f.base/'state/guardian_heartbeat.json').write_bytes(T.js({'run_id':f.run['run_id'],'pid':7,'at':'2026-10-25T12:00:03Z'}))
        sequence=[]; gate=f.base/'control/entry_gate.json';requests=[];captured=[]
        class Consumer:
            directory=f.base.parent
            def _authoritative(inner,record):return record
            def bind_order(inner,*a,**kw):raise AssertionError('no real/order event allowed')
            def connect(inner):
                c=sqlite3.connect(':memory:');c.execute('CREATE TABLE runs(digest,status)');return c
        sup=N.NativeSupervisor(Consumer(),types.SimpleNamespace(uid=os.getuid(),pids=8,python_entry='/synthetic/python',state_bytes=16000000))
        snapshot=f.snapshot();snapshot['events']=[]
        def collect(*a):sequence.append('sqlite');return snapshot
        def controller(*a):sequence.append('risk');return {'reconciliation':'PASS','new_entries_allowed':False}
        class Account:
            incident=None  # Ordinary adapter fixture; no incident contract.
            def __init__(inner,*a,**kw):pass
            def update(inner,*a,**kw):sequence.append('account');return {'day_halt':False,'drawdown_halt':False}
        text,rawread=Path.read_text,Path.read_bytes
        def read_text(p,*a,**kw):
            if str(p).startswith('/sys/fs/cgroup/'):return '99'
            if str(p)=='/proc/99/status':return 'NSpid:\t99 7\nUid:\t'+' '.join([str(os.getuid())]*4)+'\nCapEff:\t0\nNoNewPrivs:\t1\n'
            if str(p)=='/proc/99/stat':return 'synthetic'
            return text(p,*a,**kw)
        def read_bytes(p,*a,**kw):
            if str(p)=='/proc/99/cmdline':return b'/synthetic/python\0-B\0/input/qf_runtime_bootstrap.py\0'
            return rawread(p,*a,**kw)
        native_read=N._read;original_atomic=N._atomic;real_open=R.open_observer;real_config=R.configuration
        real_import=builtins.__import__
        def import_trace(name,*a,**kw):
            if name=='executor.cost_quote_runtime_v2':
                sequence.append('cost_import' if gate.exists() else 'cost_import_BEFORE_GATE')
            return real_import(name,*a,**kw)
        def atomic(p,value):original_atomic(p,value);sequence.append('gate_saved')
        def config(*a,**kw):sequence.append('cost_config' if gate.exists() else 'cost_config_BEFORE_GATE');return real_config(*a,**kw)
        def opened(*a,**kw):
            sequence.append('cost_open' if gate.exists() else 'cost_open_BEFORE_GATE');observer=real_open(*a,**kw)
            if observer is None:return None
            capture=observer.capture;observe=observer.observe
            def capture_trace(*row):sequence.append('cost_capture');captured.append(row);return capture(*row)
            def observe_trace(*row):sequence.append('cost_observe');return observe(*row)
            observer.capture=capture_trace;observer.observe=observe_trace;return observer
        class Response:
            def __enter__(inner):return inner
            def __exit__(inner,*a):pass
            def read(inner,n):self.assertEqual(n,50001);return f.raw
        def http(url,timeout):requests.append((url,timeout));return Response()
        with ExitStack() as stack:
            for p in [patch.object(sup,'_inspect',return_value={}),patch.object(sup,'plan',return_value={}),patch.object(sup,'_verify_unit'),
                      patch.object(N,'_same_birth',return_value=True),patch.object(Path,'read_text',read_text),patch.object(Path,'read_bytes',read_bytes),
                      patch.object(N.os,'readlink',side_effect=lambda p:'inner' if '/99/' in str(p) else 'host'),patch.object(N,'_host_memory',return_value=(16*1024**3,8*1024**3)),
                      patch.object(N,'_read',side_effect=lambda p,maximum=50000,owner=0:native_read(p,maximum,owner=os.getuid() if owner==0 else owner)),
                      patch.object(N,'_atomic',side_effect=atomic),patch.object(R,'open_observer',side_effect=opened),patch.object(R,'configuration',side_effect=config),
                      patch.object(builtins,'__import__',side_effect=import_trace),
                      patch.object(O.urllib.request,'build_opener',return_value=types.SimpleNamespace(open=http))]:stack.enter_context(p)
            nd=stack.enter_context(patch.object(N,'datetime',wraps=datetime));nd.now.return_value=T.utc('2026-10-25T12:00:03Z')
            od=stack.enter_context(patch.object(O,'datetime',wraps=datetime));od.now.side_effect=[T.utc('2026-10-25T12:00:01Z'),T.utc('2026-10-25T12:00:01.1Z'),T.utc('2026-10-25T12:00:03Z')]
            if account:stack.enter_context(patch.dict(sys.modules,{'executor.account_native_root':types.SimpleNamespace(NativeAccountRoot=Account)}))
            yield types.SimpleNamespace(sup=sup,collect=collect,controller=controller,sequence=sequence,gate=gate,requests=requests,captured=captured,snapshot=snapshot)

    def call(self,ctx,**kw):return ctx.sup.observe_once(self.f.run,collector=ctx.collect,controller=kw.pop('controller',ctx.controller),**kw)

    def test_native_actual_gate_account_precede_all_cost_io_same_http_clocks(self):
        with self.native(account=True) as c:
            got=self.call(c)
            method_sequence=list(c.sequence)
            self.assertEqual(c.sequence[:4],['sqlite','risk','account','gate_saved'])
            self.assertLess(c.sequence.index('gate_saved'),c.sequence.index('cost_import'))
            self.assertLess(c.sequence.index('cost_open'),c.sequence.index('cost_config'))
            self.assertEqual(len(c.requests),1);self.assertEqual(len(c.captured),1)
            row=c.captured[0];self.assertIs(row[1],self.f.raw)
            self.assertEqual(row[2:],('2026-10-25T12:00:01Z','2026-10-25T12:00:01.100000Z'))
            self.assertEqual(set(got),{'control','native_snapshot','live','stage_promotion'})
            self.assertEqual(json.loads(c.gate.read_bytes()),got['control'])
            store=R.open_observer(self.f.base,self.f.run)
            event=json.loads(next((store.window_dir/'events').glob('*.json')).read_bytes())
            self.assertEqual(event['reference']['filled_at'],'2026-10-25T12:00:02Z')
            self.assertEqual(event['reference']['exchange_at'],'2026-10-25T12:00:01Z')
            EVIDENCE['actual_native_order']=method_sequence

    def test_original_risk_exception_persists_fail_closed_without_cost_open(self):
        with self.native() as c:
            def fail(*a):c.sequence.append('risk_failure');raise N.ContractError('synthetic_risk_failure')
            got=self.call(c,controller=fail)
            self.assertEqual(got['control']['reason'],'synthetic_risk_failure')
            self.assertEqual(got['control']['reconciliation'],'UNKNOWN_OR_FAILED')
            self.assertFalse(got['control']['new_entries_allowed']);self.assertIsNone(got['native_snapshot'])
            self.assertEqual(c.sequence,['sqlite','risk_failure','gate_saved'])
            self.assertEqual(json.loads(c.gate.read_bytes()),got['control'])
            EVIDENCE['risk_failure_order']=c.sequence

    def test_original_gate_write_failure_propagates_before_optional_open(self):
        with self.native() as c:
            with patch.object(N,'_atomic',side_effect=OSError('synthetic_gate_failure')):
                with self.assertRaisesRegex(OSError,'synthetic_gate_failure'):self.call(c)
            self.assertEqual(c.sequence,['sqlite','risk']);self.assertFalse(c.gate.exists())

    def test_bad_optional_config_leaves_original_risk_and_return_shape(self):
        with self.native() as c:
            (self.f.base/'control'/R.CONFIG).write_bytes(b'not valid json')
            got=self.call(c)
            self.assertEqual(got['control'],{'reconciliation':'PASS','new_entries_allowed':False})
            self.assertEqual(set(got),{'control','native_snapshot','live','stage_promotion'})
            self.assertEqual(c.sequence[:3],['sqlite','risk','gate_saved'])
            self.assertEqual(json.loads(c.gate.read_bytes()),got['control'])
            self.assertFalse((self.f.base/'control'/R.STORE).exists())

    def test_default_absent_config_produces_no_cost_window_or_shape_change(self):
        with self.native(enabled=False) as c:
            got=self.call(c)
            self.assertEqual(set(got),{'control','native_snapshot','live','stage_promotion'})
            self.assertEqual(got['control'],{'reconciliation':'PASS','new_entries_allowed':False})
            self.assertEqual(len(c.requests),1)
            self.assertEqual(sorted(p.name for p in (self.f.base/'control').iterdir()),['entry_gate.json'])

    def test_256th_complete_pending_raw_resumes_same_slot_and_preserves_raw(self):
        f=self.f;o=f.enable()
        with o.locked():
            for i in range(255):
                raw=T.js({**json.loads(f.raw),'independent_index':i})
                o.write(o.window_dir/'raw'/(Q.raw_hash(raw)+'.bin'),raw,R.MAX_RAW,immutable=True)
        original=R.os.replace
        def interrupt(src,dst):
            if str(dst).endswith('.bin'):raise OSError('synthetic_before_256th_rename')
            return original(src,dst)
        with patch.object(R.os,'replace',side_effect=interrupt):
            with self.assertRaises(OSError):f.sample(o)
        target=o.window_dir/'raw'/(Q.raw_hash(f.raw)+'.bin');tmp=target.with_name(target.name+'.tmp')
        self.assertEqual(tmp.read_bytes(),f.raw);self.assertFalse(target.exists())
        self.assertEqual(o.inventory()[1]['raw'],256)
        resumed=R.open_observer(f.base,f.run);f.sample(resumed)
        self.assertEqual(target.read_bytes(),f.raw);self.assertFalse(tmp.exists())
        self.assertEqual(resumed.inventory()[1]['raw'],256)
        self.assertEqual(resumed.observe(f.snapshot(),'2026-10-25T12:00:03Z')['received'],1)
        EVIDENCE['slot256']={'raw_slots':256,'published':True,'same_sha256':Q.raw_hash(target.read_bytes()),'sample_count':resumed.inventory()[1]['samples']}

    def test_real_14MiB_physical_cap_exact_pending_resume_and_new_byte_rejected(self):
        f=self.f;o=f.enable();self.assertEqual(R.MAX_TOTAL,14680064)
        with o.locked():
            for part,number,width in [('raw',256,R.MAX_RAW),('samples',256,R.MAX_SAMPLE)]:
                suffix=R.PARTS[part][2]
                for i in range(number):o.write(o.window_dir/part/(f'{i:064x}'+suffix),b'x'*width,width,immutable=True)
            i=0
            while R.MAX_TOTAL-o.inventory()[0]>R.MAX_EVENT:
                o.write(o.window_dir/'events'/(f'{i:064x}.json'),b'y'*R.MAX_EVENT,R.MAX_EVENT,immutable=True);i+=1
            remainder=R.MAX_TOTAL-o.inventory()[0];target=o.window_dir/'events'/(f'{i:064x}.json')
            tmp=target.with_name(target.name+'.tmp');pending=b'z'*remainder;tmp.write_bytes(pending);tmp.chmod(0o600)
            self.assertEqual(o.inventory()[0],R.MAX_TOTAL)
            o.write(target,pending,R.MAX_EVENT,immutable=True)
            self.assertEqual(target.read_bytes(),pending);self.assertFalse(tmp.exists());self.assertEqual(o.inventory()[0],R.MAX_TOTAL)
            with self.assertRaisesRegex(R.CostError,'total_capacity'):o.write(o.window_dir/'latest'/('a'*64+'.json'),b'1',R.MAX_LATEST,immutable=False)
        EVIDENCE['physical_cap']={'bytes':o.inventory()[0],'cap':R.MAX_TOTAL,'new_byte_rejected':True,'pending_resume':True}

    def test_partial_mismatch_and_unsafe_pending_are_retained_wait(self):
        f=self.f;o=f.enable();f.sample(o)
        changed=T.js({**json.loads(f.raw),'independent_index':999})
        target=o.window_dir/'raw'/(Q.raw_hash(changed)+'.bin');tmp=target.with_name(target.name+'.tmp')
        for value in [changed[:7],b'q'*len(changed)]:
            tmp.write_bytes(value);tmp.chmod(0o600)
            with self.assertRaisesRegex(R.CostError,'interrupted_temporary_mismatch'):f.sample(o,raw=changed)
            self.assertEqual(tmp.read_bytes(),value);self.assertFalse(target.exists())
        tmp.chmod(0o666)
        with self.assertRaisesRegex(R.CostError,'owner_or_type'):f.sample(o,raw=changed)
        self.assertEqual(tmp.read_bytes(),b'q'*len(changed))

    def test_published_and_pending_one_logical_slot_both_physical_bytes(self):
        f=self.f;o=f.enable()
        with o.locked():
            target=o.window_dir/'latest'/('a'*64+'.json');o.write(target,b'old',R.MAX_LATEST,immutable=False)
            base_total=o.inventory()[0];tmp=target.with_name(target.name+'.tmp');tmp.write_bytes(b'new-value');tmp.chmod(0o600)
            self.assertEqual(o.inventory()[1]['latest'],1);self.assertEqual(o.inventory()[0],base_total+9)
            with patch.object(R,'MAX_TOTAL',base_total+8):
                with self.assertRaisesRegex(R.CostError,'total_capacity'):o.write(target,b'new-value',R.MAX_LATEST,immutable=False)
            self.assertEqual(target.read_bytes(),b'old');self.assertEqual(tmp.read_bytes(),b'new-value')

    def gzip_doc(self,root,doc):
        logical=T.js(doc);wire=gzip.compress(logical,mtime=0)
        (root/'inbox/hub_status.json').write_bytes(logical);(root/'inbox/hub_status.http_body.gz').write_bytes(wire)
        meta={'state':'RECEIVED','source_representation':'HTTP_CONTENT_DECODED_JSON','http_content_encoding':'gzip','http_wire_bytes':len(wire),'http_wire_sha256':Q.raw_hash(wire),'logical_bytes':len(logical),'logical_sha256':Q.raw_hash(logical),'http_wire_ref':'inbox/hub_status.http_body.gz','source_sha256':Q.raw_hash(logical),'source_generated_at':doc['generated_at']}
        (root/'state/hub_feedback.json').write_bytes(T.js(meta))

    def test_receiver_real_32_sources_32_conflicts_duplicate_then_overflow_wait(self):
        f=self.f;o=f.enable();f.sample(o);sample=o.samples()[0]
        def compact(i,price):
            order={**f.order,'order_id':'dry_run_independent_'+str(i),'average':price}
            snap=f.snapshot([order]);selection=Q.freeze_asof_selection(window=f.window,samples=[sample],order=order,trade=f.trade,units=None)
            ref=Q.bind_fill(window=f.window,sample=sample['sample'],raw=sample['raw'],selection=selection,order=order,trade=f.trade,units=None,native_snapshot_sha256=snap['snapshot_sha256'],snapshot_at='2026-10-25T12:00:03Z')
            event={'schema_version':2,'kind':'ROOT_COST_REFERENCE_SOURCE_V2','window':f.window,'selection':selection,'reference':ref}
            event['source_body_sha256']=Q.raw_hash(Q.canonical(event));raw=T.js(event)
            item=P._compact(event,raw,o.policy,'events',ref['cost_sample_key'].removeprefix('cost-order-')+'.json');D.validate(item);return item
        doc={'schema_version':1,'projection_kind':'hub_receipts_v1','producer_id':'local-01-qfthin','generated_at':'2026-10-25T12:00:04Z','simulation':{'result_events':[]},'cost_quote_observations_v2':[compact(i,101.1) for i in range(32)]}
        root=f.worker(doc);sentinel=root/'state/continuation.json';sentinel.write_bytes(b'{"original":"retain"}')
        self.gzip_doc(root,doc);first=D.consume(root);self.assertEqual(first['received'],32)
        originals={p.name:p.read_bytes() for p in (root/D.SOURCES).iterdir()}
        doc['cost_quote_observations_v2']=[compact(i,102.1) for i in range(32)];self.gzip_doc(root,doc)
        conflict=D.consume(root);self.assertEqual(conflict['conflicts'],32)
        self.assertEqual((len(list((root/D.SOURCES).iterdir())),len(list((root/D.CONFLICTS).iterdir()))),(32,32))
        self.assertEqual(conflict['reserved_bytes'],655360);self.assertLessEqual(conflict['reserved_bytes'],D.MAX_TOTAL)
        doc['cost_quote_observations_v2']=[compact(0,101.1)];self.gzip_doc(root,doc);duplicate=D.consume(root);self.assertEqual(duplicate['duplicates'],1)
        doc['cost_quote_observations_v2']=[compact(0,103.1),compact(33,101.1)];self.gzip_doc(root,doc);overflow=D.consume(root)
        self.assertEqual(overflow['failed'],2);self.assertEqual(overflow['received'],0);self.assertEqual(overflow['applied'],0);self.assertFalse(overflow['blocks_original_research'])
        self.assertEqual({p.name:p.read_bytes() for p in (root/D.SOURCES).iterdir()},originals)
        self.assertEqual(sentinel.read_bytes(),b'{"original":"retain"}')
        self.assertEqual((D.MAX_RECORDS,D.MAX_CONFLICTS,D.MAX_TOTAL),(32,32,4194304))
        EVIDENCE['receiver_capacity']={'sources':32,'conflicts':32,'reserved_bytes':conflict['reserved_bytes'],'configured_total_cap':D.MAX_TOTAL,'full_duplicate':duplicate['duplicates'],'overflow_failures':overflow['failed'],'applied':overflow['applied']}

    def test_unknown_units_cannot_become_numeric_qualified_or_old_v1(self):
        f=self.f;o,doc=f.new_event();item=doc['cost_quote_observations_v2'][0];ref=item['reference']
        self.assertEqual([ref[k] for k in ('signed_adverse_deviation_bps','price_notional_quote','signed_adverse_deviation_quote')],['UNKNOWN']*3)
        self.assertFalse(ref['readiness']['closed_sample']);self.assertEqual(ref['readiness']['profile_use'],'NOT_ELIGIBLE')
        forged=copy.deepcopy(item);fr=forged['reference'];fr['signed_adverse_deviation_bps']='1'
        core={k:v for k,v in fr.items() if k not in ('evidence','reference_id')};fr['reference_id']='cost-ref-'+Q.raw_hash(Q.canonical(core))
        with self.assertRaisesRegex(ValueError,'unknown_units'):D.validate(forged)
        old={'simulation':{'result_events':[{'old':11}]},'cost_observations':[{'old':'v1'}]};before=copy.deepcopy(old)
        P.attach(old,{'quote_v2_state':'SOURCE_ONLY','quote_v2_items':{'x':item}},False,lambda *_:True)
        self.assertEqual(old['simulation'],before['simulation']);self.assertEqual(old['cost_observations'],before['cost_observations'])

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Independent)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    EVIDENCE['tests']={'run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped)}
    print(json.dumps(EVIDENCE,sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() else 1)
