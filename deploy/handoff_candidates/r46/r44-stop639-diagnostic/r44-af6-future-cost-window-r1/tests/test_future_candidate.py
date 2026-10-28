"""Offline candidate/real source62 contract checks; synthetic clocks and SQL only."""
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
import ast,copy,importlib,json,os,sys,tempfile,unittest
HERE=Path(__file__).resolve().parents[1]
W=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/local-producer-hub-executor-worktree")
sys.path[:0]=[str(HERE),str(HERE/'verification_repo'),str(W/'producer/windows_runtime/producer'),str(W/'producer')]
import freeze_candidate as F
from executor import cost_quote_runtime_v2 as R,cost_window_seal_v1 as Z
from producer import cost_quote_window_v2 as Q,cost_quote_units_v2 as U
import cost_application_preparer_v1 as B
import cost_application_runtime_v1 as BR

class FutureCandidate(unittest.TestCase):
 def setUp(self):
  self.docs={p.name:p.read_bytes()for p in (HERE/'candidate').iterdir()}
  self.rule=json.loads(self.docs[F.RULE_FILE]);self.cfg=json.loads(self.docs[F.CONFIG_FILE])
  self.old=json.loads((HERE/'original/R44_098_COST_RULE_1456.json').read_bytes())
  self.run={'mode':'DRYRUN','run_id':F.RUN,'package_sha256':F.PACKAGE,
   'strategy_class':'QFDiagShort1mV3','pairs':['ETH/USDT:USDT'],'status':'RUNNING'}
 def test_exact_predeclared_candidate_and_unchanged_economic_rule(self):
  self.assertEqual(F.validate_before_main_adoption(self.docs,now=self.rule['declared_at'])['applied'],0)
  for k in ('target','formula','decision','implementation_status','resource_authority'):
   self.assertEqual(self.rule[k],self.old[k])
  for k in ('min_closed_references','required_sides','units_required','complete_frozen_window_inventory_required'):
   self.assertEqual(self.rule['source'][k],self.old['source'][k])
 def test_missed_window_cannot_backdate(self):
  for now in (F.START,F.END,'2026-10-28T00:00:00Z'):
   with self.assertRaises(ValueError):F.validate_before_main_adoption(self.docs,now=now)
   with self.assertRaises(ValueError):F._build(now)
 def test_changed_threshold_or_target_refused(self):
  for section,key,value in (('source','min_closed_references',1),('target','configured_fee_per_leg','0'),('formula','max_engine_fee_per_leg_including_stress','1')):
   d=copy.deepcopy(self.docs);rule=copy.deepcopy(self.rule);rule[section][key]=value;d[F.RULE_FILE]=F.encoded(rule)
   with self.assertRaises(ValueError):F.validate_before_main_adoption(d,now=self.rule['declared_at'])
 def test_original_65_minute_suggestion_rejected(self):
  w=self.cfg['window']['body']
  with self.assertRaises(Q.QuoteError):Q.freeze_window(window_id=w['window_id'],run_id=F.RUN,
   package_sha256=F.PACKAGE,strategy_class=w['strategy_class'],pair=w['pair'],
   frozen_at=w['frozen_at'],starts_at='2026-10-27T07:25:00Z',ends_at=F.END)
  self.assertEqual((Q.stamp(F.END)-Q.stamp(F.START)).total_seconds(),3300)
 def synthetic_config(self,root):
  cfg=copy.deepcopy(self.cfg);w=cfg['window']['body']
  cfg['window']=Q.freeze_window(window_id=w['window_id'],run_id=F.RUN,package_sha256=F.PACKAGE,
   strategy_class=w['strategy_class'],pair=w['pair'],frozen_at=w['frozen_at'],
   starts_at='2088-01-01T07:35:00Z',ends_at='2088-01-01T08:30:00Z')
  base=root/F.PACKAGE;(base/'control').mkdir(parents=True,mode=0o700)
  (base/'control'/R.CONFIG).write_bytes(F.encoded(cfg));(base/'control'/R.CONFIG).chmod(0o600)
  return base,cfg
 def test_real_runtime_accepts_running_identity_without_prepared_gate(self):
  with tempfile.TemporaryDirectory(dir=HERE/'tmp')as d:
   base,cfg=self.synthetic_config(Path(d));o=R.open_observer(base,self.run)
   self.assertEqual(o.run['status'],'RUNNING');self.assertFalse((base/'control'/R.STORE).exists())
 def test_wrong_run_or_live_rejected(self):
  with tempfile.TemporaryDirectory(dir=HERE/'tmp')as d:
   base,cfg=self.synthetic_config(Path(d))
   for k,v in (('run_id','other'),('package_sha256','b'*64),('mode','LIVE'),('pairs',['BNB/USDT:USDT'])):
    run={**self.run,k:v}
    with self.assertRaises(R.CostError):R.open_observer(base,run)
 def test_real_runtime_late_physical_install_rejects_without_timestamp_rewrite(self):
  with tempfile.TemporaryDirectory(dir=HERE/'tmp')as d:
   base,cfg=self.synthetic_config(Path(d));w=cfg['window']['body']
   cfg['window']=Q.freeze_window(window_id=w['window_id'],run_id=F.RUN,package_sha256=F.PACKAGE,
    strategy_class=w['strategy_class'],pair=w['pair'],frozen_at='2020-01-01T07:00:00Z',
    starts_at='2020-01-01T07:35:00Z',ends_at='2020-01-01T08:30:00Z')
   p=base/'control'/R.CONFIG;p.write_bytes(F.encoded(cfg))
   with self.assertRaisesRegex(R.CostError,'physically_pre_window'):R.open_observer(base,self.run)
 def test_0711_old_fill_cannot_enter_future_window(self):
  q=F.encoded({'symbol':'ETHUSDT','time':int(Q.stamp('2026-10-27T07:35:01Z').timestamp())*1000,'bidPrice':'2300','askPrice':'2301'})
  sample=Q.capture_existing_response(raw=q,window=self.cfg['window'],request_started_at='2026-10-27T07:35:01Z',received_at='2026-10-27T07:35:01.1Z')
  trade={'id':1,'pair':'ETH/USDT:USDT','strategy':'QFDiagShort1mV3','is_open':False}
  order={'order_id':'dry_run_fixture1','ft_trade_id':1,'ft_pair':trade['pair'],'ft_order_side':'buy','order_type':'limit',
   'filled':.009,'average':2301,'order_filled_date':'2026-10-27T07:11:16Z','order_date':'2026-10-27T07:11:15Z',
   'status':'closed','ft_is_open':False,'amount':.009,'remaining':0}
  with self.assertRaises(Q.QuoteError):Q.freeze_asof_selection(window=self.cfg['window'],samples=[{'sample':sample,'raw':q}],order=order,trade=trade,units=None)
 def test_missing_fixed_units_never_promoted_by_config(self):
  with tempfile.TemporaryDirectory(dir=HERE/'tmp')as d:
   base,cfg=self.synthetic_config(Path(d));self.assertIsNone(U.load_price_only_units(base,self.run,cfg['window']))
   cfg['units']=U.PRICE_ONLY;(base/'control'/R.CONFIG).write_bytes(F.encoded(cfg))
   with self.assertRaises(R.CostError):R.open_observer(base,self.run)
 def test_unit_declaration_is_exact_fixed_originals_not_attestation(self):
  doc=json.loads(self.docs[F.UNIT_FILE]);self.assertEqual(doc['metadata'],U.METADATA_PIN)
  self.assertEqual(doc['sources'],list(U.SOURCE_PINS));self.assertEqual(doc['binding'],U._binding(self.run,self.cfg['window']))
  self.assertNotIn('verified',doc);self.assertNotIn('units',doc)
 def test_existing_B_fixed_target_and_math_accept_unchanged_rule(self):
  B._fixed_target(self.rule)
  t=self.rule['target'];b={k:t[v]for k,v in [('stage','raw_stage'),('timerange','timerange'),('pair','pair'),('engine','engine'),('config_sha256','config_sha256'),('original_result_sha256','result_sha256'),('strategy_sha256','strategy_sha256')]}
  b.update(development_scope={'source_item':str(t['item']),'historical_version':t['historical_version'],'history_protocol':t['history_protocol']},baseline_costs={'fee_rate_per_leg':t['configured_fee_per_leg']})
  p={'source_window':self.cfg['window'],'minimum_closed_references':2,'required_sides':['buy','sell'],
    'max_fee_per_leg':'0.01','policy_id':self.rule['rule_id'],'frozen_at':self.rule['declared_at']}
  BR.validate_frozen_rule(p,self.rule,b)
  bad=copy.deepcopy(self.rule);bad['formula']['max_engine_fee_per_leg_including_stress']='1'
  with self.assertRaises(ValueError):BR.validate_frozen_rule(p,bad,b)
 def test_original_native_optional_gate_and_no_new_requests(self):
  tree=ast.parse((HERE/'verification_repo/executor/freqtrade_native_supervisor.py').read_bytes())
  method=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='observe_once')
  at=next(i for i,n in enumerate(method.body)if isinstance(n,ast.Expr)and isinstance(n.value,ast.Call)and getattr(n.value.func,'id','')=='_atomic')
  following=method.body[at+1];self.assertIsInstance(following,ast.If)
  self.assertIn("value.get('reconciliation') == 'PASS'",ast.unparse(following.test))
  self.assertIn('open_observer(base, record)',ast.unparse(following))
  self.assertEqual((R.MAX_SAMPLES,R.MAX_EVENTS,R.MAX_TOTAL),(256,32,14*1024*1024))

if __name__=='__main__':unittest.main(verbosity=2)
