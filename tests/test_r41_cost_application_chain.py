"""Synthetic source path via current pinned projection/seal + actual refresh/FS.
Port of reviewed R3 tests; old R3/a196 evidence stays immutable.
Current seal 05af is asserted as itself, never relabelled as historical a196.
No Root/Windows/network/adoption. Root UID, protected unit original loading,
clocks, data/target constants and FT execution are explicit private seams.
No production key or secret is read; signing uses an ephemeral fixture key.
"""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import ExitStack
from email.message import Message
import argparse,base64,gzip,importlib.util,json,os,sys,tempfile,unittest
HERE=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--repo',type=Path,default=HERE.parent);ap.add_argument('--overlay',type=Path)
args,rest=ap.parse_known_args();sys.argv=[sys.argv[0],*rest];sys.dont_write_bytecode=True
RUNTIME=args.overlay or (args.repo / ("core" if (args.repo / "core").is_dir() else "producer/windows_runtime"))
sys.path[:0]=[str(RUNTIME/'producer'),str((args.repo / ("core" if (args.repo / "core").is_dir() else "producer/windows_runtime")) / 'producer'),str(args.repo/'producer'),str(args.repo)]
import cost_application_proposal_v1 as M
import cost_application_preparer_v1 as Prep
import cost_application_target_v1 as T
import cost_application_runtime_v1 as C
import supply_core as S
import input_versions as I
import historical_research_v1 as H
import history_runtime as HR
import pack_new as Pack
import result_delivery as Delivery
import loop as Loop
import refresh_hub_status as Refresh
import feedback_state as FS
from executor import cost_quote_runtime_v2 as RR,cost_window_seal_v1 as Z,cost_quote_status_v2 as Projection
from producer import cost_quote_window_v2 as QQ,cost_quote_units_v2 as UU
Q,F,D=M.Q,M.F,M.Receiver
spec=importlib.util.spec_from_file_location('actual_cost_runner',RUNTIME/'runner/research_item.py');RUN=importlib.util.module_from_spec(spec);spec.loader.exec_module(RUN)
def iso(v):return v.isoformat().replace('+00:00','Z')
def utc(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
def raw(v):return QQ.canonical(v)+b'\n'
class Chain(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='integration-',dir=HERE);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for rel in ('freeze/history','items/93','data/history/ETH/futures','strategies','outbox','handoff','user_data/backtest_results'):
            (self.root/rel).mkdir(parents=True,exist_ok=True)
        self.cfg=dict(datadir=str(self.root/'data/history/ETH'),timeframe='1h',trading_mode='futures',
            fee=0.0005,exchange=dict(name='binance',pair_whitelist=['ETH/USDT:USDT']))
        self.cfg['order_types']=dict(entry='limit',exit='limit')
        self.rules=dict(ranges=dict(in_sample=H.IS_RANGE,out_of_sample_reserved=H.OLD_OOS),
            engine=dict(version_expected='2026.9'),costs=dict(fee_declared=0.0005),
            keep_rules=dict(min_trades=20,min_profit_total_abs_usdt=0,min_profit_factor=1.05,max_drawdown_abs_usdt=50),
            params=dict(consumption='KEEP -> same param promoted to reserved out-of-sample'))
        self.source_base=self.root/'data/history/ETH'
        S.atomic(self.source_base/'config.json',self.cfg);S.atomic(self.source_base/'rules.json',self.rules)
        S.atomic(self.root/'config/qfthin_bt.json',self.cfg);S.atomic(self.root/'freeze/rules.json',self.rules)
        data={}
        for kind in ('futures','mark','funding_rate'):
            name='ETH_USDT_USDT-1h-'+kind+'.json';raw=S.canonical([[1,1]])+b'\n'
            S.exclusive(self.source_base/'futures'/name,raw);data[name]=S.digest(raw)
        self.param='SyntheticETH';strategy=S.render(H.frozen_row('trend'),self.param).encode()
        S.exclusive(self.root/'strategies/qfthin_syntheticeth.py',strategy)
        original_key=S.digest(dict(kind='SYNTHETIC_ORIGINAL_STRATEGY_IDENTITY',source=S.digest(strategy)))
        identity=dict(request=dict(authority=dict(kind='R41_CONTINUING_OWNER',source_sha256=HR.OWNER_R41_SHA256),
            budget=dict(cpu_seconds=7200,wall_seconds=10800,max_candidates=36)),
            source_module_sha256=S.file_hash(Path(HR.__file__)),strategy_module_sha256=S.file_hash(Path(H.__file__)))
        version=S.digest(identity)
        manifest=dict(version=version,identity=identity,contexts={'ETH/USDT:USDT':dict(relative='data/history/ETH',
            config_sha256=S.file_hash(self.source_base/'config.json'),rules_sha256=S.file_hash(self.source_base/'rules.json'),data_sha256=data)},
            candidates=[dict(candidate_hash=original_key,identity=dict(pair='ETH/USDT:USDT'),param_id=self.param)])
        S.exclusive(self.root/'freeze/history'/(version+'.json'),S.canonical(manifest)+b'\n')
        self.original_job=dict(item='93',param_id=self.param,stage='HISTORICAL_IS',timerange=H.IS_RANGE,
            candidate_hash=original_key,batch_id='B10',status='PACKAGED',strategy_sha256=S.digest(strategy),
            historical_version=version,config_sha256=S.file_hash(self.source_base/'config.json'),
            evaluation_sha256=S.digest(self.rules),data_sha256=data)
        bound=dict(strategy_sha256=S.digest(strategy),config_sha256=self.original_job['config_sha256'],
            evaluation_sha256=S.digest(self.rules),data_sha256=data,historical_version=version,history_protocol='R41-history-v1')
        metrics={'trades':3,'Absolute profit':-2,'Profit factor':0.8,'Absolute drawdown':4}
        original_result=dict(item='93',param_id=self.param,stage='HISTORICAL_IS',timerange=H.IS_RANGE,
            candidate_hash=original_key,strategy_class='QFThin'+self.param,engine_version='2026.9',
            research_status='COMPLETE',history_protocol='R41-history-v1',historical_version=version,
            formal_qualification='NOT_EVALUATED',new_forward_evidence=False,fees=dict(declared=.0005,doubled=.001),
            input_binding=bound,main=dict(metrics=metrics),cost2x=dict(metrics=metrics),walk_forward=[],
            completed_at='2026-10-25T17:00:00Z')
        S.atomic(self.root/'items/93/result.json',original_result)
        state=dict(supply=dict(version=S.VERSION,jobs=[self.original_job],last_batch='B10'),
            historical_research=dict(enabled=False,version=version,manifest_sha256=S.file_hash(self.root/'freeze/history'/(version+'.json')),
                cumulative_search_count=36,closed=True))
        S.save_state(self.root,state)
        self.old_history=deepcopy(state['historical_research'])
        S.atomic(self.root/'handoff/HANDOFF.json',dict(producer_id='local-01-qfthin'))
        S.atomic(self.root/'freeze/result_delivery.json',dict(schema_version=1,enabled=True,path='/api/research/result',
            compatible_reader_commit='a'*40,authority_ref='synthetic-local-review-only',full_package_candidates={}))
        self.install_target_fixture()
        self.install_root_fixture()
        self.publish_status()
        self.original_bytes={p:p.read_bytes() for p in (self.root/'items/93/result.json',self.source_base/'config.json',self.source_base/'rules.json')}

    def run_job(self,job,metrics=None):
        calls=[]
        def engine(argv,tag,item_dir,**kwargs):
            self.assertIsNone(RUN.HISTORICAL_JOB) # history provenance cannot charge the closed study.
            cfg=Path(argv[argv.index('--config')+1]);calls.append((tag,S.load(cfg)['fee']))
            binding=S.digest(dict(argv=argv,tag=tag,input_binding=RUN.INPUT_BINDING))
            result=dict(tag=tag,exit_code=0,timed_out=False,resource_stop=None,cpu_seconds=.1,wall_seconds=.2,
                metrics=metrics or {'trades':3,'Absolute profit':-3,'Profit factor':.7,'Absolute drawdown':5},artifacts=[])
            return result
        argv=['runner','--item',job['item'],'--param',job['param_id'],'--stage',job['stage'],
            '--timerange',job['timerange'],'--skip-extra']
        with patch.object(RUN,'ROOT',str(self.root)),patch.object(sys,'argv',argv),\
             patch.object(RUN.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='2026.9\n')),\
             patch.object(RUN,'run_freqtrade',side_effect=engine),\
             patch.object(HR,'admission',side_effect=AssertionError('closed old study admission forbidden')),\
             patch.object(HR,'reserve_stage',side_effect=AssertionError('closed old study charge forbidden')),\
             patch.object(HR,'settle_stage',side_effect=AssertionError('closed old study refund/settle forbidden')):code=RUN.main()
        self.assertEqual(code,0)
        Loop.finish_research(self.root,job,code)
        return calls,S.load(self.root/'items'/job['item']/'result.json')

    def install_target_fixture(self):
        result=S.load(self.root/'items/93/result.json')
        for tag in ('main','cost2x'):result[tag].update(exit_code=0,timed_out=False,resource_stop=None)
        result['walk_forward']=[dict(exit_code=0,timed_out=False,resource_stop=None,metrics=deepcopy(result['main']['metrics']),
            timerange=f['validation_interval']) for f in H.folds(H.IS_RANGE)]
        S.atomic(self.root/'items/93/result.json',result)
        expected=deepcopy(T.TARGET);expected.update(item='93',param_id=self.param,strategy_class='QFThin'+self.param,
            candidate_hash=self.original_job['candidate_hash'],historical_version=self.original_job['historical_version'],
            result_sha256=S.file_hash(self.root/'items/93/result.json'),result_bytes=(self.root/'items/93/result.json').stat().st_size,
            input_sha256=S.digest(result['input_binding']['data_sha256']),evaluation_sha256=result['input_binding']['evaluation_sha256'],
            config_sha256=result['input_binding']['config_sha256'],strategy_sha256=result['input_binding']['strategy_sha256'])
        self.stack=ExitStack();self.addCleanup(self.stack.close);self.stack.enter_context(patch.object(T,'TARGET',expected))

    def install_root_fixture(self):
        self.now=utc('2088-01-01T12:10:21Z');self.stack.enter_context(patch.object(S,'now',side_effect=lambda:iso(self.now)))
        self.rbase=self.root/'synthetic-root'/('b'*64);(self.rbase/'control').mkdir(parents=True,mode=0o700)
        self.rrun=dict(mode='DRYRUN',run_id='dry-synthetic-trusted-source',package_sha256='b'*64,strategy_class='SyntheticStrategy',pairs=['ETH/USDT:USDT'])
        self.rwindow=QQ.freeze_window(window_id='SYNTHETIC_R3_SOURCE',run_id=self.rrun['run_id'],package_sha256=self.rrun['package_sha256'],
            strategy_class=self.rrun['strategy_class'],pair='ETH/USDT:USDT',frozen_at='2026-10-25T17:02:01Z',
            starts_at='2088-01-01T12:00:00Z',ends_at='2088-01-01T12:10:00Z')
        self.rrule=json.loads((HERE/'fixtures/r41_cost_application_RULE.synthetic_schema.json').read_bytes())
        # Rule schema is real; this is explicitly a new synthetic fixture document.
        self.rrule.update(rule_id='synthetic-r3-window-rule',declared_at='2026-10-25T17:05:00Z')
        self.rrule['source'].update({k:self.rwindow['body'][k] for k in ('window_id','run_id','package_sha256','strategy_class','pair','starts_at','ends_at')})
        self.rrule['source']['policy_sha256']=self.rwindow['policy_sha256'];t=T.TARGET
        self.rrule['target'].update(item=93,raw_stage=t['stage'],timerange=t['timerange'],pair=t['pair'],engine=t['engine'],
            config_sha256=t['config_sha256'],strategy_sha256=t['strategy_sha256'],result_sha256=t['result_sha256'],result_bytes=t['result_bytes'],
            strategy_class=t['strategy_class'],historical_version=t['historical_version'],history_protocol=t['history_protocol'],configured_fee_per_leg=t['fee'])
        rule=self.rbase/'control'/Z.RULE;rule.write_bytes(raw(self.rrule));rule.chmod(0o600)
        config=dict(schema_version=2,enabled=True,window=self.rwindow,units=None,decision_rule_sha256=QQ.raw_hash(raw(self.rrule)))
        cfg=self.rbase/'control'/RR.CONFIG;cfg.write_bytes(raw(config));cfg.chmod(0o600)
        template=json.loads((args.repo/'tests/fixtures/r41_cost_quote_units.synthetic.json').read_bytes())['synthetic_result']
        self.units=deepcopy(template);self.units['provenance']['binding']=UU._binding(self.rrun,self.rwindow)
        self.stack.enter_context(patch.object(Z,'_root_uid',return_value=os.getuid()))
        self.stack.enter_context(patch.object(UU,'load_price_only_units',return_value=self.units))
        self.robserver=RR.Observer(self.rbase,self.rrun,clock=lambda:self.now)
        self.rtrade=dict(id=1,pair='ETH/USDT:USDT',strategy='SyntheticStrategy',is_open=True);self.rorders=[]
        for i,(side,average) in enumerate([('buy','100.012345'),('sell','99.99')],1):self.add_reference(i,side,average)
        self.rtrade['is_open']=False
        Z.finalize(self.robserver,self.rsnapshot(),iso(self.now))
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,NoEncryption
        self.key=Ed25519PrivateKey.generate();keys=self.root/'handoff/keys';keys.mkdir()
        (keys/'producer_ed25519.pem').write_bytes(self.key.private_bytes(Encoding.PEM,PrivateFormat.PKCS8,NoEncryption()))

    def add_reference(self,i,side,average):
        at=utc('2088-01-01T12:00:00Z')+timedelta(seconds=i*10)
        market=raw(dict(symbol='ETHUSDT',time=int(at.timestamp()*1000),bidPrice='100',askPrice='100'))
        self.robserver.capture('ETH/USDT:USDT',market,iso(at),iso(at+timedelta(milliseconds=100)))
        self.rorders.append(dict(order_id='dry_run_r3_'+str(i),ft_trade_id=1,ft_pair='ETH/USDT:USDT',ft_order_side=side,
            order_type='limit',filled='0.1',average=average,order_filled_date=iso(at+timedelta(seconds=1)),order_date=iso(at),
            status='closed',ft_is_open=False,amount='0.1',remaining='0'))
        self.robserver.observe(self.rsnapshot(),iso(at+timedelta(seconds=2)))

    def rsnapshot(self):
        tables=dict(trades=[self.rtrade],orders=self.rorders)
        return {**tables,'snapshot_sha256':QQ.raw_hash(QQ.canonical(tables))}

    def status_document(self):
        db=self.rbase.parent/'consumer.sqlite3';db.touch(exist_ok=True);snapshot=self.rsnapshot();bucket={}
        Projection.collect(bucket,SimpleNamespace(consumer_db=db),self.rrun,
            dict(reconciliation='PASS',snapshot_sha256=snapshot['snapshot_sha256'],source_at=iso(self.now)),
            {k:snapshot[k] for k in ('trades','orders')})
        doc=dict(schema_version=1,projection_kind='hub_receipts_v1',producer_id='local-01-qfthin',generated_at=iso(self.now),simulation={})
        Projection.attach(doc,bucket,True,lambda *_:True)
        return doc

    def publish_status(self,mutation=None,coding='gzip'):
        doc=self.status_document()
        if mutation:mutation(doc)
        logical=S.canonical(doc)+b'\n';wire=gzip.compress(logical,mtime=0) if coding=='gzip' else logical
        class Response:
            status=200
            headers=Message()
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return wire[:n]
        if coding=='gzip':Response.headers['Content-Encoding']='gzip'
        class Open:
            def open(self,request,timeout):return Response()
        with patch.object(Refresh,'opener',return_value=Open()):Refresh.refresh(self.root,accept_gzip=True)
        return doc

    def no_reservation(self,reason=None):
        state=(self.root/'state/continuation.json').read_bytes()
        with self.assertRaises(C.SourceError) as error:C.poll(self.root)
        if reason:self.assertIn(reason,str(error.exception))
        self.assertEqual((self.root/'state/continuation.json').read_bytes(),state)
        self.assertEqual(len(S.jobs(self.root)),1)

    def repin_rule(self,closed):
        rule=closed['rule'];rule['bytes']=len(raw(rule['document']));rule['sha256']=QQ.raw_hash(raw(rule['document']))
        control=rule['control'];control['document']['decision_rule_sha256']=rule['sha256']
        control['bytes']=len(raw(control['document']));control['sha256']=QQ.raw_hash(raw(control['document']))

    def valid_diagnostic(self,*,unknown=False):
        """Pure native order fixture, validated by the actual v2 receiver.

        It is not written into a Root store or asserted as a real Root event.
        """
        at=utc('2088-01-01T12:00:10Z');market=raw(dict(symbol='ETHUSDT',time=int(at.timestamp()*1000),bidPrice='100',askPrice='100'))
        sample=QQ.capture_existing_response(raw=market,window=self.rwindow,request_started_at=iso(at),received_at=iso(at+timedelta(milliseconds=100)))
        order=deepcopy(self.rorders[0]);order.update(filled='0.05',remaining='0.05',status='open',ft_is_open=True)
        units=None if unknown else self.units['units']
        selection=QQ.freeze_asof_selection(window=self.rwindow,samples=[dict(sample=sample,raw=market)],order=order,trade=self.rtrade,units=units)
        ref=QQ.bind_fill(window=self.rwindow,sample=sample,raw=market,selection=selection,order=order,trade=self.rtrade,
            native_snapshot_sha256='d'*64,snapshot_at=iso(at+timedelta(seconds=2)),units=units)
        if not unknown:ref['evidence']['unit_evidence']=deepcopy(self.units['provenance'])
        event=dict(window=self.rwindow,reference=ref,selection=selection)
        item=Projection._compact(event,raw(event),self.rwindow['policy_sha256'],'events',ref['cost_sample_key'][11:]+'.json')
        D.validate(item)
        return item

    def reserve(self):
        got=C.poll(self.root);self.assertEqual(got['state'],'RESERVED_NOT_APPLIED');return got['job']

    def test_00_current_root_source_pins_runtime_and_status_269a_seal_e730(self):
        for module,pin in ((RR,'4ff0bfa6b01925e380eaa43a4ee6ec853f19c30a37115bc444f6aa820b5723c6'),
                           (Z,'05af4c8c631c758480e1c0ff74a63e56871a12db910ac041710314ff970ba48f'),
                           (Projection,'18801dd2b7309fc462840f28af11d71cae42f28c460e417b951b03b88007c098')):
            self.assertEqual(S.file_hash(Path(module.__file__)),pin)

    def test_01_real_root_projection_refresh_fs_reserves_exact_source(self):
        source,capture=Prep.read_current(self.root);self.assertEqual(len(source['items']),2)
        self.assertTrue(all(i['reference']['evidence']['trade_is_open'] is True for i in source['items']))
        self.assertFalse(self.rtrade['is_open']) # first witness remains immutable.
        job=self.reserve();context=I.resolve(self.root,job)
        self.assertEqual(context['config']['fee'],.000624)
        self.assertEqual(context['rules'],self.rules);self.assertEqual(job['stage'],'HISTORICAL_IS')
        self.assertEqual(job['original_candidate_hash'],T.TARGET['candidate_hash'])
        self.assertEqual(C.poll(self.root)['state'],'ALREADY_RESERVED')
        self.assertEqual(len(S.jobs(self.root)),2)
        for path,value in self.original_bytes.items():self.assertEqual(path.read_bytes(),value)

    def test_02_actual_runner_seven_stages_and_same_decision_is_not_application(self):
        job=self.reserve();calls,result=self.run_job(job)
        self.assertEqual(calls,[('main',.000624),('cost2x',.001248)]+[('wf'+str(i),.000624) for i in range(1,6)])
        self.assertTrue(result['cost_reevaluation']['metrics_different']);self.assertFalse(result['cost_reevaluation']['decision_different'])
        self.assertEqual(result['cost_reevaluation']['applied'],0)
        self.assertEqual(result['cost_reevaluation']['G2'],'UNPROVEN')
        first=Pack.package(self.root,job['item'],job['param_id']);second=Pack.package(self.root,job['item'],job['param_id'])
        self.assertEqual(first['result_sha256'],second['result_sha256']);self.assertEqual(len(list((self.root/'outbox').glob('*.result-queued'))),1)
        self.assertFalse(list((self.root/'packages').glob('*')))
        self.assertEqual(S.load(self.root/'state/continuation.json')['historical_research'],self.old_history)

    def test_03_caller_request_and_metadata_free_document_never_authorize(self):
        S.atomic(self.root/C.REQUEST,dict(verification='CALLER_VERIFIED',proof_ref=dict(sha256='a'*64),inputs=self.status_document()))
        (self.root/'state/hub_feedback.json').unlink()
        self.assertFalse(C.poll(self.root)['reserve_allowed'])
        with self.assertRaisesRegex(ValueError,'legacy_caller'):C.checked_request(self.root)
        self.assertEqual(len(S.jobs(self.root)),1)

    def test_04_torn_actual_cache_is_rejected_not_downgraded(self):
        meta=S.load(self.root/'state/hub_feedback.json');meta['http_wire_sha256']='a'*64
        S.atomic(self.root/'state/hub_feedback.json',meta);self.no_reservation('cache_validation')

    def test_05_all_typed_members_must_equal_complete_inventory(self):
        for name in ('row_omitted','member_omitted','duplicate_row','conflict'):
            def mutate(doc):
                closed=doc['cost_quote_status_v2']['closed_windows'][0];inv=closed['inventory']
                if name=='row_omitted':doc['cost_quote_observations_v2'].pop()
                if name=='member_omitted':inv['body']['members'].pop()
                if name=='duplicate_row':doc['cost_quote_observations_v2'].append(deepcopy(doc['cost_quote_observations_v2'][0]))
                if name=='conflict':inv['body']['conflict_count']=1
                inv['sha256']=S.digest(inv['body']) # rehashing a subset is not completeness.
            with self.subTest(name=name):self.publish_status(mutate);self.no_reservation()

    def test_06_rule_control_expected_pin_and_window_are_independent(self):
        for name in ('wrong_expected','wrong_rule_window','wrong_rule_math','missing_control','old_rule'):
            def mutate(doc):
                closed=doc['cost_quote_status_v2']['closed_windows'][0];rule=closed['rule'];control=rule['control']
                if name=='wrong_expected':
                    control['document']['decision_rule_sha256']='a'*64
                    control['bytes']=len(raw(control['document']));control['sha256']=QQ.raw_hash(raw(control['document']))
                elif name=='wrong_rule_window':rule['document']['source']['run_id']='dry-wrong';self.repin_rule(closed)
                elif name=='wrong_rule_math':rule['document']['formula']['engine_rate_precision']='0.01';self.repin_rule(closed)
                elif name=='missing_control':rule.pop('control')
                elif name=='old_rule':rule['sha256']=Prep.OLD_RULE
            with self.subTest(name=name):self.publish_status(mutate);self.no_reservation()

    def test_07_integer_ns_boundary_and_wrong_ns_type_fail_closed(self):
        boundary=Prep.ns(utc(self.rwindow['body']['starts_at']))
        for kind in ('rule','control'):
            for field in ('mtime_ns','ctime_ns'):
                for val in (str(boundary),str(boundary+1),boundary-1,True):
                    def mutate(doc):
                        pin=doc['cost_quote_status_v2']['closed_windows'][0]['rule']
                        if kind=='control':pin=pin['control']
                        pin[field]=val
                    with self.subTest(kind=kind,field=field,val=val):self.publish_status(mutate);self.no_reservation()

    def test_08_nested_source_types_raise_valueerror_before_any_reservation(self):
        baseline=C._local_baseline(self.root,S.jobs(self.root))
        for value in (None,[],False,'source'):
            rule=deepcopy(self.rrule);rule['source']=value
            with self.subTest(value=value),self.assertRaises(ValueError):C.policy_from_frozen_rule(rule,baseline,self.rwindow)
        for value in (None,[],False,'source'):
            def mutate(doc):
                closed=doc['cost_quote_status_v2']['closed_windows'][0];closed['rule']['document']['source']=value;self.repin_rule(closed)
            with self.subTest(status_value=value):self.publish_status(mutate);self.no_reservation()

    def test_09_partial_and_unknown_are_retained_but_never_eligible(self):
        for unknown in (False,True):
            diagnostic=self.valid_diagnostic(unknown=unknown)
            def mutate(doc):
                rows=doc['cost_quote_observations_v2'];rows[0]=diagnostic
                inv=doc['cost_quote_status_v2']['closed_windows'][0]['inventory']
                inv['body']['members']=sorted([M.inventory_member(i) for i in rows],key=lambda m:m['cost_sample_key'])
                inv['sha256']=S.digest(inv['body'])
            with self.subTest(unknown=unknown):self.publish_status(mutate);self.no_reservation('price_only_complete_orders')

    def test_10_missing_changed_full_original_and_454_byte_receipt_are_not_baseline(self):
        original=self.root/'items/93/result.json';old=original.read_bytes()
        for raw_value in (None,b'{}\n',S.canonical(dict(original_ref='items/93/result.json',result_sha256=T.TARGET['result_sha256']))):
            if raw_value is None:original.unlink()
            else:original.write_bytes(raw_value)
            with self.subTest(raw_value=raw_value):self.no_reservation()
            original.write_bytes(old)

    def test_11_optional_source_input_wait_continues_ordinary_research_but_io_is_not_swallowed(self):
        ordinary={**self.original_job,'item':'94','candidate_hash':'c'*64,'stage':'IS','status':'RESERVED'}
        ordinary.pop('historical_version');state=S.load(self.root/'state/continuation.json');state['supply']['jobs'].append(ordinary);S.save_state(self.root,state)
        seen=[]
        self.publish_status(lambda doc:doc['cost_quote_status_v2']['closed_windows'][0]['rule'].__setitem__('control',None))
        self.assertEqual(Loop.iteration(self.root,guard=lambda _:dict(ok=True),run=lambda root,job:seen.append(job['item']) or 0),'PROGRESS')
        self.assertEqual(seen,['94']);self.assertEqual(len(S.jobs(self.root)),2)
        with patch.object(Prep.FS,'status_source',side_effect=OSError('synthetic disk fault')),self.assertRaises(OSError):
            Loop.iteration(self.root,guard=lambda _:dict(ok=True),run=lambda *_:self.fail('must propagate I/O'))
        with patch.object(C,'poll',side_effect=ValueError('synthetic Core state fault')),self.assertRaises(ValueError):
            Loop.iteration(self.root,guard=lambda _:dict(ok=True),run=lambda *_:self.fail('must propagate state fault'))

    def test_12_guard_pause_and_owner_before_any_new_reservation(self):
        self.assertEqual(Loop.iteration(self.root,guard=lambda _:dict(ok=False),run=lambda *_:self.fail('no child')),'WAIT_RESOURCE')
        with patch.object(S,'control',return_value=dict(pause_new=True,pause_upload=False)):
            self.assertEqual(Loop.iteration(self.root,guard=lambda _:self.fail('pause precedes guard')),'WAIT_PAUSE')
        import continuing_plan as Continuing
        with patch.object(Continuing,'_authorized',return_value=False):self.assertEqual(C.poll(self.root)['state'],'WAIT_EXISTING_CONTINUING_OWNER')
        self.assertEqual(len(S.jobs(self.root)),1);self.assertEqual(S.load(self.root/'state/continuation.json')['historical_research'],self.old_history)

    def test_13_original_pending_batch_recovers_exactly_once_without_new_live_source(self):
        finish=S._finish_intent
        with patch.object(S,'_finish_intent',side_effect=lambda root,state:None if state['supply'].get('pending_batch') else finish(root,state)):
            self.assertEqual(C.poll(self.root)['state'],'RESERVED_NOT_APPLIED')
        state=S.load(self.root/'state/continuation.json');self.assertTrue(state['supply']['pending_batch'])
        # Original recovery uses the already durably frozen wire/context; a
        # missing current source does not manufacture another reservation.
        (self.root/'state/hub_feedback.json').unlink();(self.root/'inbox/hub_status.json').unlink()
        jobs=S.jobs(self.root);self.assertEqual(len(jobs),2);self.assertEqual(I.resolve(self.root,jobs[-1])['config']['fee'],.000624)
        self.assertFalse(C.poll(self.root)['reserve_allowed']);self.assertEqual(len(S.jobs(self.root)),2)

    def test_14_unknown_child_exit_never_recomputes(self):
        job=self.reserve();changed=Loop.recover(self.root,{**job,'status':'RESEARCHING'})
        self.assertEqual(changed['status'],'RECONCILE_REQUIRED')
        with patch.object(Loop,'run_research',side_effect=AssertionError('no rerun')):
            self.assertEqual(Loop.iteration(self.root,guard=lambda _:dict(ok=True)),'WAIT_RECOVERY')

    def test_15_same_numeric_profile_across_rewitnessed_get_has_one_job(self):
        job=self.reserve();first=I.resolve(self.root,job)['cost_proposal']['reevaluation_id']
        self.now+=timedelta(seconds=1);self.publish_status()
        self.assertEqual(C.poll(self.root)['state'],'ALREADY_RESERVED')
        self.assertEqual(I.resolve(self.root,job)['cost_proposal']['reevaluation_id'],first)
        self.assertEqual(len(S.jobs(self.root)),2)
        frozen=self.root/job['cost_context']['relative']/'source.http';old=frozen.read_bytes();frozen.write_bytes(old+b' ')
        with self.assertRaises(C.FrozenStateError):I.resolve(self.root,job)
        with self.assertRaises(C.FrozenStateError):Loop.ready_job(self.root,[job])

    def test_16_real_unique_intake_retry_no_research_or_application_promotion(self):
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        from executor.intake_v1 import Intake
        from producer.contract_v1 import canonical
        now=datetime.now(timezone.utc);key=self.key
        manifest=dict(schema_version=1,producer_id='local-01-qfthin',package_version='synthetic-registration-only',test=True,
            strategy_class='SyntheticRegistrationOnly',generated_at=iso(now),expires_at=iso(now+timedelta(days=1)),
            files={name:dict(bytes=1,sha256='0'*64) for name in Pack.FILES})
        manifest['signature']=key.sign(canonical(manifest)).hex();hub=Intake((self.root/'synthetic-private-intake').resolve())
        hub.register('local-01-qfthin',key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex(),manifest,
            trusted_receipt_sha256='0'*64,receiver='Main') # synthetic local registration, no production authorization.
        job=self.reserve();_,result=self.run_job(job);Pack.package(self.root,job['item'],job['param_id'])
        source=self.root/'items'/job['item']/'result.json';original=source.read_bytes()
        class Failure:
            def open(self,*a,**kw):raise OSError('synthetic transport loss')
        Delivery.upload_once(self.root,opener=Failure,signer=key);queued=next((self.root/'outbox').glob('*.result-queued'))
        value=S.load(queued);self.assertEqual(value['attempts'],1);self.assertGreater(value['next_attempt_epoch'],0)
        class Response:
            status=200
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return self.raw[:n]
        class Open:
            def open(self,request,timeout):
                response=Response();response.raw=canonical(hub.research_result(request.data));return response
        self.assertEqual(Delivery.upload_once(self.root,opener=Open,signer=key)['state'],'NO_DUE_RESULT_OUTBOX')
        # The real sender uses second-granularity sent_at. Advance this test's
        # sender stamp, without sleeping or changing its production algorithm.
        import contract_v1 as Contract
        original_stamp=Contract.rfc3339_z;next_stamp=now+timedelta(seconds=2)
        with patch.object(Contract,'rfc3339_z',side_effect=lambda _:original_stamp(next_stamp)):
            value.update(next_attempt_epoch=0);S.atomic(queued,value)
            self.assertEqual(Delivery.upload_once(self.root,opener=Open,signer=key)['state'],'VERIFIED')
            accepted=S.load(queued);receipt=accepted['receipt']['receipt_id'];accepted.update(status='RETRY',next_attempt_epoch=0);S.atomic(queued,accepted)
            self.assertEqual(Delivery.upload_once(self.root,opener=Open,signer=key)['state'],'VERIFIED')
        self.assertEqual(S.load(queued)['receipt']['receipt_id'],receipt);self.assertTrue(S.load(queued)['receipt']['duplicate'])
        with hub.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM research_results_v1').fetchone()[0],1)
        self.assertEqual(source.read_bytes(),original);self.assertEqual(result['cost_reevaluation']['applied'],0)
        self.assertEqual(S.load(self.root/'state/continuation.json')['historical_research'],self.old_history)

if __name__=='__main__':unittest.main(verbosity=2)
