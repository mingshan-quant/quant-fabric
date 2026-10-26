"""Synthetic local source lifecycle, never connects, deploys or trades."""
from pathlib import Path
from datetime import datetime, timezone
from contextlib import ExitStack
import copy, importlib, json, os, sys, tempfile, types, unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
W=HERE.parent
C=W
for name in ('producer','executor'):
    module=types.ModuleType(name);module.__path__=[str(C/name),str(W/name)];sys.modules[name]=module
Q=importlib.import_module('producer.cost_quote_window_v2')
U=importlib.import_module('producer.cost_quote_units_v2')
R=importlib.import_module('executor.cost_quote_runtime_v2')
Z=importlib.import_module('executor.cost_window_seal_v1')
P=importlib.import_module('executor.cost_quote_status_v2')

def utc(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
def raw(v):return Q.canonical(v)+b'\n'

class Seal(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.base=self.root/('a'*64);(self.base/'control').mkdir(parents=True,mode=0o700)
        self.run={'mode':'DRYRUN','run_id':'dry-synthetic-seal','package_sha256':'a'*64,
                  'strategy_class':'SyntheticStrategy','pairs':['ETH/USDT:USDT']}
        self.window=Q.freeze_window(window_id='SYNTHETIC_WINDOW_SEAL',run_id=self.run['run_id'],
            package_sha256='a'*64,strategy_class='SyntheticStrategy',pair='ETH/USDT:USDT',
            frozen_at='2026-10-25T17:02:01Z',starts_at='2088-01-01T12:00:00Z',ends_at='2088-01-01T12:10:00Z')
        self.config={'schema_version':2,'enabled':True,'window':self.window,'units':None}
        cfg=self.base/'control'/R.CONFIG;cfg.write_bytes(raw(self.config));cfg.chmod(0o600)
        self.now=utc('2088-01-01T12:10:21Z')
        self.observer=R.Observer(self.base,self.run,clock=lambda:self.now)
        template=json.loads((W/'tests/fixtures/r41_cost_quote_units.synthetic.json').read_bytes())['synthetic_result']
        self.units=copy.deepcopy(template);self.units['provenance']['binding']=U._binding(self.run,self.window)
        self.rule={'schema_version':1,'kind':'FROZEN_BENCHMARK_DERIVED_FEE_EQUIVALENT_SENSITIVITY_RULE',
            'role':'RESEARCH_RULE_NOT_RESOURCE_AUTHORIZATION','mode':'TEST_RESEARCH_ONLY','LIVE':False,
            'declared_at':'2026-10-25T17:02:02Z','source':{**{k:self.window['body'][k]for k in
            ('window_id','run_id','package_sha256','strategy_class','pair','starts_at','ends_at')},
            'policy_sha256':self.window['policy_sha256'],'complete_frozen_window_inventory_required':True}}
        path=self.base/'control'/Z.RULE;path.write_bytes(raw(self.rule));path.chmod(0o600)
        self.config['decision_rule_sha256']=Q.raw_hash(raw(self.rule))
        cfg.write_bytes(raw(self.config));cfg.chmod(0o600)
        self.observer=R.Observer(self.base,self.run,clock=lambda:self.now)
        self.trade={'id':1,'pair':'ETH/USDT:USDT','strategy':'SyntheticStrategy','is_open':False}
        self.orders=[]
        self.stack=ExitStack();self.stack.enter_context(patch.object(Z,'_root_uid',return_value=os.getuid()))
        self.stack.enter_context(patch.object(U,'load_price_only_units',return_value=self.units))
    def tearDown(self):self.stack.close();self.tmp.cleanup()
    def snapshot(self):
        tables={'trades':[self.trade],'orders':self.orders}
        return {**tables,'snapshot_sha256':Q.raw_hash(Q.canonical(tables))}
    def source(self,sides=('buy','sell'),partial=False):
        for i,side in enumerate(sides,1):
            sec=i*10
            market=raw({'symbol':'ETHUSDT','time':int(utc(f'2088-01-01T12:00:{sec:02d}Z').timestamp())*1000,
                        'bidPrice':'100','askPrice':'101'})
            self.observer.capture('ETH/USDT:USDT',market,f'2088-01-01T12:00:{sec:02d}Z',f'2088-01-01T12:00:{sec:02d}.1Z')
            order={'order_id':f'dry_run_synthetic_{side}_{i}','ft_trade_id':1,'ft_pair':'ETH/USDT:USDT',
                'ft_order_side':side,'order_type':'limit','filled':.1,'average':101.1 if side=='buy' else 99.9,
                'order_filled_date':f'2088-01-01T12:00:{sec+1:02d}Z','order_date':f'2088-01-01T12:00:{sec:02d}Z',
                'status':'closed','ft_is_open':False,'amount':.1,'remaining':0}
            if partial:order.update(status='open',ft_is_open=True,amount=1,remaining=.9)
            self.orders.append(order)
            self.observer.observe(self.snapshot(),f'2088-01-01T12:00:{sec+2:02d}Z')
        return self.observer
    def seal(self):return Z.finalize(self.observer,self.snapshot(),self.now.isoformat())
    def project(self):
        snap=self.snapshot();obs={'snapshot_sha256':snap['snapshot_sha256'],'source_at':self.now.isoformat()}
        return Z.project(self.observer,self.run,obs,{k:snap[k]for k in ('trades','orders')})
    def rewrite_seal(self,change):
        path=self.observer.window_dir/Z.SEAL;value=json.loads(path.read_bytes());change(value)
        value['source_body_sha256']=Q.raw_hash(Q.canonical({k:v for k,v in value.items()if k!='source_body_sha256'}))
        path.write_bytes(raw(value));path.chmod(0o600)
    def test_complete_two_sides_and_root_members_projected(self):
        self.source();result=self.seal();view=self.project()
        self.assertEqual(result['state'],'WINDOW_SEALED_SOURCE_ONLY')
        self.assertEqual(len(view['inventory']['body']['members']),2)
        self.assertEqual(view['inventory']['body']['conflict_count'],0)
        self.assertEqual(view['rule']['document'],self.rule)
        self.assertTrue(view['source_complete']);self.assertEqual(view['application_readiness'],'SOURCE_ONLY_NOT_AUTHORIZATION')
        self.assertTrue(view['rule']['ctime_ns'].isdigit())
        self.assertEqual(self.observer.inventory()[0],sum(p.stat().st_size for p in self.observer.window_dir.rglob('*')if p.is_file()))
    def test_actual_clock_before_end_cannot_follow_future_snapshot(self):
        self.source();self.now=utc('2088-01-01T12:10:19Z')
        with self.assertRaisesRegex(R.CostError,'seal_before_window_end'):self.seal()
        self.assertFalse((self.observer.window_dir/Z.SEAL).exists())
    def test_stale_native_snapshot_cannot_seal(self):
        self.source()
        with self.assertRaisesRegex(R.CostError,'seal_native_freshness'):
            Z.finalize(self.observer,self.snapshot(),'2088-01-01T12:00:30Z')
    def test_omitted_high_member_and_rehashed_seal_rejects(self):
        self.source();self.seal()
        def omit(v):
            v['inventory']['body']['members'].pop()
            v['inventory']['sha256']=Q.raw_hash(Q.canonical(v['inventory']['body']))
        self.rewrite_seal(omit)
        with self.assertRaisesRegex(R.CostError,'seal_source_or_member_changed'):self.project()
    def test_file_inventory_rehash_cannot_hide_changed_root_bytes(self):
        self.source();self.seal()
        p=next((self.observer.window_dir/'samples').iterdir());value=json.loads(p.read_bytes())
        value['body']['bid']='99';value['sample_sha256']=Q.raw_hash(Q.canonical(value['body']));p.write_bytes(raw(value))
        self.rewrite_seal(lambda v:None)
        with self.assertRaises((R.CostError,Q.QuoteError)):self.project()
    def test_pending_old_timestamp_capture_cannot_bypass_seal(self):
        self.source();self.seal();before=self.observer.inventory()
        market=next((self.observer.window_dir/'raw').iterdir()).read_bytes()
        value=json.loads(market);sec=10 if value['time']==int(utc('2088-01-01T12:00:10Z').timestamp())*1000 else 20
        with self.assertRaisesRegex(R.CostError,'sealed_window_no_capture'):
            self.observer.capture('ETH/USDT:USDT',market,f'2088-01-01T12:00:{sec}Z',f'2088-01-01T12:00:{sec}.1Z')
        with self.assertRaisesRegex(R.CostError,'sealed_window_no_observe'):
            self.observer.observe(self.snapshot(),'2088-01-01T12:00:40Z')
        self.assertEqual(self.observer.inventory(),before)
    def test_rule_missing_or_wrong_window_never_creates_seal(self):
        self.source();p=self.base/'control'/Z.RULE;p.unlink()
        with self.assertRaises(OSError):self.seal()
        wrong=copy.deepcopy(self.rule);wrong['source']['run_id']='dry-other';p.write_bytes(raw(wrong));p.chmod(0o600)
        with self.assertRaisesRegex(R.CostError,'rule_pre_frozen_expected_hash'):self.seal()
        self.assertFalse((self.observer.window_dir/Z.SEAL).exists())
    def test_ctime_late_even_if_mtime_backdated_rejects(self):
        self.source();original=R.checked;path=self.base/'control'/Z.RULE
        late=int(utc(self.window['body']['starts_at']).timestamp()*1_000_000_000)+1
        def changed(p,*a,**kw):
            stat=original(p,*a,**kw)
            if p!=path:return stat
            attrs={n:getattr(stat,n)for n in dir(stat)if n.startswith('st_')};attrs['st_ctime_ns']=late
            return types.SimpleNamespace(**attrs)
        with patch.object(R,'checked',side_effect=changed):
            with self.assertRaisesRegex(R.CostError,'rule_not_physically_pre_window'):self.seal()
    def test_control_ctime_late_even_if_mtime_pre_window_rejects(self):
        path=self.base/'control'/R.CONFIG;original=Path.stat
        late=int(utc(self.window['body']['starts_at']).timestamp()*1_000_000_000)+1
        def changed(p,*a,**kw):
            actual=original(p,*a,**kw)
            if p!=path:return actual
            attrs={n:getattr(actual,n)for n in dir(actual)if n.startswith('st_')};attrs['st_ctime_ns']=late
            return types.SimpleNamespace(**attrs)
        with patch.object(Path,'stat',changed):
            with self.assertRaisesRegex(R.CostError,'config_rule_not_physically_pre_window'):
                R.configuration(self.base,self.run)
    def test_rule_self_hash_replacement_not_pre_frozen_control_hash(self):
        self.source();p=self.base/'control'/Z.RULE
        value=json.loads(p.read_bytes());value['formula']={'replacement':'not authorized by original expected SHA'}
        p.write_bytes(raw(value));p.chmod(0o600)
        with self.assertRaisesRegex(R.CostError,'rule_pre_frozen_expected_hash'):self.seal()
    def test_all_temporaries_retained_but_not_sealed(self):
        self.source();p=self.observer.window_dir/'latest'/('a'*64+'.json.tmp');p.write_bytes(b'{');p.chmod(0o600)
        with self.assertRaisesRegex(R.CostError,'seal_unpublished_temporary'):self.seal()
        self.assertEqual(p.read_bytes(),b'{');self.assertFalse((self.observer.window_dir/Z.SEAL).exists())
    def test_seal_bytes_use_original_total_capacity(self):
        self.source();total=self.observer.inventory()[0]
        with patch.object(R,'MAX_TOTAL',total+1):
            with self.assertRaisesRegex(R.CostError,'total_capacity'):self.seal()
        self.assertFalse((self.observer.window_dir/Z.SEAL).exists())
    def test_unknown_complete_inventory_never_promoted(self):
        with patch.object(U,'load_price_only_units',return_value=None):self.source()
        self.seal();view=self.project()
        self.assertEqual(len(view['inventory']['body']['members']),2)
        self.assertEqual(view['application_readiness'],'SOURCE_ONLY_NOT_AUTHORIZATION')
        for p in (self.observer.window_dir/'events').iterdir():
            self.assertEqual(json.loads(p.read_bytes())['reference']['readiness']['level'],'DIAGNOSTIC_ONLY')
    def test_orphan_raw_cannot_be_hidden_by_valid_file_name(self):
        self.source();p=self.observer.window_dir/'raw'/('a'*64+'.bin');p.write_bytes(b'{}');p.chmod(0o600)
        with self.assertRaisesRegex(R.CostError,'seal_orphan_raw'):self.seal()
    def test_oversize_closed_projection_keeps_old_rows_and_rounds(self):
        self.source();self.seal();view=self.project()
        rows=[{'reference_id':'old'}]
        bucket={'quote_v2_state':'SOURCE_ONLY','quote_v2_items':{'old':rows[0]},'quote_v2_closed_windows':{'x':view}}
        doc={'simulation':{'result_events':[{'event_id':'oldround'}]},'cost_observations':[{'event_id':'oldv1'}]}
        P.attach(doc,bucket,False,lambda value,_:len(raw(value))<1200)
        self.assertEqual(doc['cost_quote_observations_v2'],rows)
        self.assertEqual(doc['simulation']['result_events'],[{'event_id':'oldround'}])
        self.assertEqual(doc['cost_observations'],[{'event_id':'oldv1'}])
        self.assertEqual(doc['cost_quote_status_v2']['closed_windows'],[])
        self.assertEqual(doc['cost_quote_status_v2']['closed_window_state'],'WAIT_CLOSED_WINDOW_RESPONSE_CAPACITY')
    def test_actual_optional_collect_and_refit_deliver_exact_complete_members(self):
        self.source();self.seal();db=self.base.parent/'consumer.sqlite3';db.touch()
        snapshot=self.snapshot();obs={'reconciliation':'PASS','snapshot_sha256':snapshot['snapshot_sha256'],'source_at':self.now.isoformat()}
        bucket={};P.collect(bucket,types.SimpleNamespace(consumer_db=db),self.run,obs,{k:snapshot[k]for k in ('trades','orders')})
        doc={'simulation':{'result_events':[{'event_id':'original'}]}}
        P.attach(doc,bucket,True,lambda *_:True)
        closed=doc['cost_quote_status_v2']['closed_windows'][0]
        self.assertEqual(len(doc['cost_quote_observations_v2']),2)
        self.assertEqual({x['reference']['cost_sample_key']for x in doc['cost_quote_observations_v2']},
                         {x['cost_sample_key']for x in closed['inventory']['body']['members']})
        self.assertEqual(closed['rule']['control']['document']['decision_rule_sha256'],closed['rule']['sha256'])
        before=copy.deepcopy(doc);previous={k:doc.pop(k)for k in P.KEYS}
        P.attach(doc,None,True,lambda *_:True,previous)
        self.assertEqual(doc,before)
    def test_corrupt_seal_drops_only_optional_complete_claim(self):
        self.source();self.seal();self.rewrite_seal(lambda v:v['inventory']['body']['members'].pop())
        db=self.base.parent/'consumer.sqlite3';db.touch();snapshot=self.snapshot()
        bucket={};P.collect(bucket,types.SimpleNamespace(consumer_db=db),self.run,
            {'reconciliation':'PASS','snapshot_sha256':snapshot['snapshot_sha256'],'source_at':self.now.isoformat()},
            {k:snapshot[k]for k in ('trades','orders')})
        self.assertTrue(bucket['quote_v2_failed']);self.assertNotIn('quote_v2_closed_windows',bucket)
        self.assertEqual(len(bucket['quote_v2_items']),2)
    def test_all_256_sample_files_count_without_large_inline_manifest(self):
        self.source()
        for i in range(254):
            when=utc('2088-01-01T12:03:00Z').timestamp()+i/1000
            body=raw({'symbol':'ETHUSDT','time':int(when*1000),'bidPrice':'100','askPrice':'101','synthetic_index':i})
            start=datetime.fromtimestamp(when,timezone.utc).isoformat()
            end=datetime.fromtimestamp(when+.1,timezone.utc).isoformat()
            self.observer.capture('ETH/USDT:USDT',body,start,end)
        self.seal();value=json.loads((self.observer.window_dir/Z.SEAL).read_bytes())
        self.assertEqual(self.observer.inventory()[1]['samples'],256)
        self.assertGreater(value['store_inventory']['file_count'],512)
        self.assertLess(len(raw(value)),Z.MAX_SEAL)
        self.assertEqual(len(self.project()['inventory']['body']['members']),2)
    def test_fresh_rehashed_snapshot_average_change_blocks_finalization(self):
        self.source();source=next((self.observer.window_dir/'events').iterdir());first=source.read_bytes()
        self.orders[0]['average']=121.2
        with self.assertRaisesRegex(R.CostError,'seal_current_native_economics_changed'):self.seal()
        self.assertEqual(source.read_bytes(),first)
        self.assertFalse((self.observer.window_dir/Z.SEAL).exists())
    def test_fresh_rehashed_snapshot_average_change_blocks_projection(self):
        self.source();self.seal();p=self.observer.window_dir/Z.SEAL;first=p.read_bytes()
        self.orders[0]['average']=121.2
        with self.assertRaisesRegex(R.CostError,'seal_current_native_economics_changed'):self.project()
        self.assertEqual(p.read_bytes(),first)
    def test_trade_open_witness_change_preserves_first_without_flat_requirement(self):
        self.trade['is_open']=True;self.source()
        sources={p:p.read_bytes()for p in (self.observer.window_dir/'events').iterdir()}
        self.trade['is_open']=False;self.seal();self.assertTrue(self.project()['source_complete'])
        for p,first in sources.items():
            self.assertEqual(p.read_bytes(),first)
            self.assertIs(json.loads(first)['reference']['evidence']['trade_is_open'],True)
        self.trade['is_open']=True
        self.assertTrue(self.project()['source_complete'])
    def test_missing_current_native_order_blocks_finalize_and_projection(self):
        self.source();original=copy.deepcopy(self.orders);self.orders.pop(0)
        with self.assertRaisesRegex(R.CostError,'seal_event_identity'):self.seal()
        self.orders=copy.deepcopy(original);self.seal();self.orders.pop(0)
        with self.assertRaisesRegex(R.CostError,'seal_event_identity'):self.project()
    def test_current_order_economic_fields_and_partial_open_reversion_block(self):
        self.source();original=copy.deepcopy(self.orders)
        changes=[{'filled':.05,'remaining':.05,'status':'open','ft_is_open':True},
                 {'amount':.2},{'remaining':.01},{'status':'open','ft_is_open':True},
                 {'order_filled_date':'2088-01-01T12:00:12Z'},
                 {'order_date':'2088-01-01T12:00:10.01Z'}]
        for change in changes:
            with self.subTest(change=change):
                self.orders=copy.deepcopy(original);self.orders[0].update(change)
                with self.assertRaisesRegex(R.CostError,'seal_current_native_economics_changed'):self.seal()
        self.orders=copy.deepcopy(original);self.seal()
        self.orders[0].update(status='open',ft_is_open=True)
        with self.assertRaisesRegex(R.CostError,'seal_current_native_economics_changed'):self.project()
    def test_first_partial_reference_cannot_be_promoted_after_current_completion(self):
        self.source(partial=True);original={p:p.read_bytes()for p in (self.observer.window_dir/'events').iterdir()}
        for order in self.orders:order.update(status='closed',ft_is_open=False,amount=.1,remaining=0)
        with self.assertRaisesRegex(R.CostError,'seal_current_native_economics_changed'):self.seal()
        for p,first in original.items():self.assertEqual(p.read_bytes(),first)
    def fractional_fixture(self,start='2026-10-25T23:45:00.000001Z'):
        # Physical metadata below is explicitly synthetic. The actual config/
        # Rule decision functions run; other lifecycle tests cover real I/O.
        self.window=Q.freeze_window(window_id='SYNTHETIC_NS_BOUNDARY',run_id=self.run['run_id'],
            package_sha256='a'*64,strategy_class='SyntheticStrategy',pair='ETH/USDT:USDT',
            frozen_at='2026-10-25T17:02:01Z',starts_at=start,ends_at='2026-10-25T23:55:00Z')
        self.rule['source'].update({**{k:self.window['body'][k]for k in
            ('window_id','run_id','package_sha256','strategy_class','pair','starts_at','ends_at')},
            'policy_sha256':self.window['policy_sha256']})
        self.config={'schema_version':2,'enabled':True,'window':self.window,'units':None,
            'decision_rule_sha256':Q.raw_hash(raw(self.rule))}
        (self.base/'control'/Z.RULE).write_bytes(raw(self.rule))
        (self.base/'control'/R.CONFIG).write_bytes(raw(self.config))
        self.observer.config=copy.deepcopy(self.config);self.observer.config_raw=raw(self.config)
        self.observer.policy=self.window['policy_sha256']
    def ns_witness(self,value,mtime_ns,ctime_ns=None):
        attrs={n:getattr(value,n)for n in dir(value)if n.startswith('st_')}
        attrs.update(st_mtime_ns=mtime_ns,st_ctime_ns=mtime_ns if ctime_ns is None else ctime_ns,
            st_mtime=mtime_ns/1e9,st_ctime=(mtime_ns if ctime_ns is None else ctime_ns)/1e9)
        return types.SimpleNamespace(**attrs)
    def test_integer_epoch_exact_microsecond_and_timezone(self):
        self.assertEqual(R.utc_epoch_ns(utc('2026-10-25T23:45:00.000001Z')),1792971900000001000)
        self.assertEqual(R.utc_epoch_ns(datetime.fromisoformat('2026-10-26T08:45:00.000001+09:00')),1792971900000001000)
        self.assertEqual(R.utc_epoch_ns(utc('1970-01-01T00:00:00Z')),0)
        self.assertEqual(R.utc_epoch_ns(utc('1969-12-31T23:59:59.999999Z')),-1000)
    def test_config_precise_before_equal_after_one_to_23ns(self):
        self.fractional_fixture();cfg=self.base/'control'/R.CONFIG;original=Path.stat
        boundary=1792971900000001000
        for field in ('mtime_ns','ctime_ns'):
            for delta in [-1,0]+list(range(1,24)):
                with self.subTest(field=field,ns_delta=delta):
                    values={'mtime_ns':boundary-1000,'ctime_ns':boundary-1000};values[field]=boundary+delta
                    def changed(p,*a,**kw):
                        result=original(p,*a,**kw)
                        return self.ns_witness(result,values['mtime_ns'],values['ctime_ns']) if p==cfg else result
                    with patch.object(Path,'stat',changed),patch.object(R,'read_raw',side_effect=lambda p,*a:p.read_bytes()):
                        if delta<0:self.assertIsNotNone(R.configuration(self.base,self.run))
                        else:
                            with self.assertRaisesRegex(R.CostError,'config_rule_not_physically_pre_window'):
                                R.configuration(self.base,self.run)
    def test_rule_precise_before_equal_after_one_to_23ns(self):
        self.fractional_fixture();cfg=self.base/'control'/R.CONFIG;rule=self.base/'control'/Z.RULE
        original=R.checked;boundary=1792971900000001000
        for field in ('mtime_ns','ctime_ns'):
            for delta in [-1,0]+list(range(1,24)):
                with self.subTest(field=field,ns_delta=delta):
                    values={'mtime_ns':boundary-1000,'ctime_ns':boundary-1000};values[field]=boundary+delta
                    def changed(p,*a,**kw):
                        result=original(p,*a,**kw)
                        if p==rule:return self.ns_witness(result,values['mtime_ns'],values['ctime_ns'])
                        return self.ns_witness(result,boundary-1000) if p==cfg else result
                    with patch.object(R,'checked',side_effect=changed),patch.object(R,'read_raw',side_effect=lambda p,*a:p.read_bytes()):
                        if delta<0:self.assertEqual(Z.rule(self.observer)['sha256'],self.config['decision_rule_sha256'])
                        else:
                            with self.assertRaisesRegex(R.CostError,'rule_not_physically_pre_window'):Z.rule(self.observer)
    def test_integer_second_old_rule_and_config_boundary_still_strict(self):
        self.fractional_fixture('2026-10-25T23:45:00Z');cfg=self.base/'control'/R.CONFIG;rule=self.base/'control'/Z.RULE
        original=R.checked;original_stat=Path.stat;boundary=1792971900000000000
        for delta in [-1,0,1]:
            with self.subTest(target='rule',ns_delta=delta):
                def changed(p,*a,**kw):
                    result=original(p,*a,**kw)
                    return self.ns_witness(result,boundary+delta if p==rule else boundary-1000) if p in (cfg,rule) else result
                with patch.object(R,'checked',side_effect=changed),patch.object(R,'read_raw',side_effect=lambda p,*a:p.read_bytes()):
                    if delta<0:self.assertEqual(Z.rule(self.observer)['sha256'],self.config['decision_rule_sha256'])
                    else:
                        with self.assertRaisesRegex(R.CostError,'rule_not_physically_pre_window'):Z.rule(self.observer)
            with self.subTest(target='config',ns_delta=delta):
                def changed_stat(p,*a,**kw):
                    result=original_stat(p,*a,**kw)
                    return self.ns_witness(result,boundary+delta) if p==cfg else result
                with patch.object(Path,'stat',changed_stat),patch.object(R,'read_raw',side_effect=lambda p,*a:p.read_bytes()):
                    if delta<0:self.assertIsNotNone(R.configuration(self.base,self.run))
                    else:
                        with self.assertRaisesRegex(R.CostError,'config_rule_not_physically_pre_window'):R.configuration(self.base,self.run)
    def test_original_four_key_config_ignores_new_ctime_gate_exactly_as_before(self):
        self.fractional_fixture();cfg=self.base/'control'/R.CONFIG;original=Path.stat
        self.config.pop('decision_rule_sha256');cfg.write_bytes(raw(self.config));boundary=1792971900000001000
        def changed(p,*a,**kw):
            result=original(p,*a,**kw)
            return self.ns_witness(result,boundary-1,boundary+23) if p==cfg else result
        with patch.object(Path,'stat',changed),patch.object(R,'read_raw',side_effect=lambda p,*a:p.read_bytes()):
            self.assertIsNotNone(R.configuration(self.base,self.run))
    def test_protected_0555_and_0700_control_read_without_permission_changes(self):
        control=self.base/'control';rule=control/Z.RULE;cfg=control/R.CONFIG
        original={p:p.read_bytes()for p in (rule,cfg)}
        try:
            for mode in (0o555,0o700):
                with self.subTest(mode=oct(mode)):
                    control.chmod(mode)
                    witness=Z.rule(self.observer)
                    self.assertEqual(witness['sha256'],self.config['decision_rule_sha256'])
                    self.assertEqual(control.stat().st_mode&0o777,mode)
                    for p,expected in original.items():self.assertEqual(p.read_bytes(),expected)
        finally:control.chmod(0o700)
    def test_control_group_or_world_write_rejected(self):
        control=self.base/'control'
        try:
            for mode in (0o720,0o702,0o777):
                with self.subTest(mode=oct(mode)):
                    control.chmod(mode)
                    with self.assertRaisesRegex(R.CostError,'owner_or_type'):Z.rule(self.observer)
        finally:control.chmod(0o700)
    def test_non_root_control_owner_is_not_asserted_by_config(self):
        with patch.object(Z,'_root_uid',return_value=os.getuid()+1):
            with self.assertRaisesRegex(R.CostError,'rule_control_owner'):Z.rule(self.observer)
    def test_rule_stays_exact0600_under_traversable_control(self):
        control=self.base/'control';rule=control/Z.RULE
        try:
            control.chmod(0o555)
            for mode in (0o640,0o644):
                with self.subTest(mode=oct(mode)):
                    rule.chmod(mode)
                    with self.assertRaisesRegex(R.CostError,'rule_mode'):Z.rule(self.observer)
        finally:
            control.chmod(0o700);rule.chmod(0o600)
    def test_config_stays_exact0600_under_traversable_control(self):
        control=self.base/'control';cfg=control/R.CONFIG
        try:
            control.chmod(0o555);cfg.chmod(0o644)
            with self.assertRaisesRegex(R.CostError,'rule_control_custody'):Z.rule(self.observer)
        finally:
            control.chmod(0o700);cfg.chmod(0o600)
    def test_symlink_control_is_not_protected_root_custody(self):
        control=self.base/'control';saved=self.base/'control-original'
        control.rename(saved);control.symlink_to(saved,target_is_directory=True)
        try:
            with self.assertRaisesRegex(R.CostError,'symlink'):Z.rule(self.observer)
        finally:control.unlink();saved.rename(control)

if __name__=='__main__':unittest.main(verbosity=2)
