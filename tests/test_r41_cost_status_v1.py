"""SOURCE-only projection: real temporary SQLite, auth/selection explicitly stubbed.

No listener/Root/Windows reads or production credentials. Native snapshot and
closed-position verification execute unchanged. This suite does not claim an
authenticated field read or that source applicability has been proven.
"""
from copy import deepcopy
from datetime import datetime, timezone
import ast
import gzip
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REF = Path(os.environ.get('QF_COST_REFERENCE_REPO', ROOT))
sys.path.insert(0, str(ROOT))
from executor import cost_status_v1 as H
from producer.contract_v1 import sha256


def source_delta(source):
    """Exact six local hooks; public auth/schema/ROUND body never rewritten."""
    if 'from executor.cost_status_v1 import collect, attach' in source:
        return source
    changes = [
        ('STATUS_PATH = ', 'from executor.cost_status_v1 import collect, attach\n\nSTATUS_PATH = '),
        ('        results = [self._native_results(run, observations.get(run["run_id"])) for run in prepared]',
         '        costs = {}\n        results = [self._native_results(run, observations.get(run["run_id"]), costs) for run in prepared]'),
        ('    def _native_results(self, run, observation):', '    def _native_results(self, run, observation, costs=None):'),
        ('            return {"run_id": run["run_id"], "state": "OBSERVED", "source_at": observation["source_at"], "events": events}',
         '            collect(costs,self,run,observation,tables,events)\n            return {"run_id": run["run_id"], "state": "OBSERVED", "source_at": observation["source_at"], "events": events}'),
        ('        if len(_status_response_bytes(result)) > (MAX_GZIP_LOGICAL_BYTES if gzip_transport else MAX_BYTES):',
         '        attach(result,costs,gzip_transport)\n        if len(_status_response_bytes(result)) > (MAX_GZIP_LOGICAL_BYTES if gzip_transport else MAX_BYTES):'),
        ('        body = _status_response_bytes(result)', '        attach(result,None,use_gzip)\n        body = _status_response_bytes(result)'),
    ]
    for old, new in changes:
        if source.count(old) != 1:
            raise ValueError('cost_status_exact_source_anchor')
        source = source.replace(old, new, 1)
    return source


def module_from_source(source, name):
    module = types.ModuleType(name)
    module.__file__ = str(REF / 'executor/read_projection_v1.py')
    exec(compile(source, module.__file__, 'exec'), module.__dict__)
    return module


def original_source(source):
    """Compare against the original path even after Main installs the hooks."""
    if 'from executor.cost_status_v1 import collect, attach' not in source:
        return source
    inverse = [
        ('from executor.cost_status_v1 import collect, attach\n\n', ''),
        ('        costs = {}\n        results = [self._native_results(run, observations.get(run["run_id"]), costs) for run in prepared]',
         '        results = [self._native_results(run, observations.get(run["run_id"])) for run in prepared]'),
        ('    def _native_results(self, run, observation, costs=None):', '    def _native_results(self, run, observation):'),
        ('            collect(costs,self,run,observation,tables,events)\n', ''),
        ('        attach(result,costs,gzip_transport)\n', ''),
        ('        attach(result,None,use_gzip)\n', ''),
    ]
    for new, old in inverse:
        if source.count(new) != 1:
            raise ValueError('cost_status_exact_inverse_anchor')
        source = source.replace(new, old, 1)
    return source


spec = importlib.util.spec_from_file_location('cost_status_native_dependency', REF / 'executor/cost_observation_v1.py')
N = importlib.util.module_from_spec(spec); spec.loader.exec_module(N)
SOURCE = (REF / 'executor/read_projection_v1.py').read_text()
OLD = module_from_source(original_source(SOURCE), 'cost_status_original_reader')
NEW = module_from_source(source_delta(SOURCE), 'cost_status_candidate_reader')


class CostStatus(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.digest = 'a' * 64
        self.intake = self.root / 'intake.sqlite'; self.consumer = self.root / 'consumer.sqlite'
        with sqlite3.connect(self.intake) as db:
            db.executescript('CREATE TABLE packages(digest,receipt,status,reason,checks,manifest,producer);CREATE TABLE events(id,receipt,status,at,evidence);')
        self.run = {'package_sha256': self.digest, 'run_id': 'SYNTHETIC-ETH-7', 'strategy_class': 'QFDiagPulse',
                    'intake_status': 'VERIFIED', 'mode': 'DRYRUN', 'status': 'STOPPED', 'prepared_at': '2026-10-25T07:00:00Z'}
        self.trade = {'id': 7, 'strategy': 'QFDiagPulse', 'pair': 'ETH/USDT:USDT', 'is_open': 0, 'is_short': 0,
            'close_date': '2026-10-24 06:28:31.097000', 'fee_open': '0.0002', 'fee_close': '0.0002', 'funding_fees': '0.0'}
        self.orders = [self.order('buy','2026-10-24 06:26:23.710000','2377.28'),
                       self.order('sell','2026-10-24 06:28:31.097000','2377.86')]
        self.database = self.root / self.digest / 'state/trades.dryrun.sqlite'
        self.database.parent.mkdir(parents=True)
        self.write_tables()
        self.observation = {'run_id': self.run['run_id'], 'run_status': 'STOPPED', 'source_at': '2026-10-25T08:00:00Z',
            'valid_until': '2026-10-25T08:00:00Z', 'reconciliation': 'PASS', 'snapshot_sha256': self.snapshot_hash(),
            'reconcile_state': 'STALE', 'runtime_state': 'NOT_RUNNING', 'fresh': False}
        import executor
        self.dep = patch.dict(sys.modules, {'executor.cost_observation_v1': N}); self.dep.start(); self.addCleanup(self.dep.stop)
        self.attr = patch.object(executor, 'cost_observation_v1', N, create=True); self.attr.start(); self.addCleanup(self.attr.stop)

    def order(self, side, at, average):
        return {'order_id': 'dry_run_' + side + '_ETH/USDT:USDT_SYNTHETIC', 'ft_trade_id': 7, 'ft_pair': 'ETH/USDT:USDT',
            'ft_order_side': side, 'order_type': 'limit', 'filled': '0.008', 'average': average, 'price': average,
            'cost': '19', 'order_filled_date': at, 'order_date': at, 'status': 'closed', 'ft_is_open': 0}

    def write_tables(self):
        with sqlite3.connect(self.database) as db:
            for name, rows in [('trades',getattr(self,'trades',[self.trade])),('orders',self.orders)]:
                db.execute('DROP TABLE IF EXISTS ' + name)
                columns = list(rows[0])
                db.execute('CREATE TABLE ' + name + '(' + ','.join(columns) + ')')
                db.executemany('INSERT INTO '+name+' VALUES('+','.join('?' for _ in columns)+')',
                               [tuple(row[k] for k in columns) for row in rows])

    def snapshot_hash(self):
        with sqlite3.connect(self.database) as db:
            db.row_factory = sqlite3.Row
            tables = {n:[dict(r) for r in db.execute('SELECT * FROM '+n+' LIMIT 257')] for n in ('trades','orders')}
        return sha256(json.dumps(tables, ensure_ascii=False, sort_keys=True, separators=(',',':'), allow_nan=False).encode())

    def reader(self, module):
        reader = module.ReadProjection(self.intake, consumer_db=self.consumer,
            clock=lambda:datetime(2026,10,25,8,2,tzinfo=timezone.utc))
        reader._envelope = lambda *a,**k: {}  # Not an auth success claim.
        reader._authenticate = lambda *a: None
        reader._consumer = lambda *a,**k: ([deepcopy(self.run)], [], 'SYNTHETIC_SELECTED', {})
        reader._native_observation = lambda *a: deepcopy(self.observation)
        return reader

    def snapshot(self, module=NEW, **kwargs):
        return self.reader(module).snapshot(b'SYNTHETIC_AUTH_STUB', **kwargs)

    def test_real_sqlite_native_round_is_unchanged_and_cost_is_correct_source_only(self):
        before = self.snapshot(OLD, gzip_transport=True)
        after = self.snapshot(NEW, gzip_transport=True)
        self.assertEqual({k:v for k,v in after.items() if k not in H.KEYS}, before)
        self.assertEqual(after['simulation']['result_events'], before['simulation']['result_events'])
        event = after['cost_observations'][0]
        self.assertEqual(event['pair'],'ETH/USDT:USDT'); self.assertEqual(event['package_sha256'],self.digest)
        self.assertNotIn('source_scope',event)
        self.assertEqual(event['costs']['fee_configuration']['open_rate'],'0.0002')
        for leg in ('entry','exit'):
            self.assertEqual(event['costs'][leg]['order_types'],['limit'])
            self.assertEqual(event['costs'][leg]['price_notional_quote'],'UNKNOWN')
            self.assertEqual(event['costs'][leg]['reference_price'],'UNKNOWN')
            self.assertEqual(event['costs'][leg]['samples']['bound_fill_quotes'],0)
        self.assertEqual(after['cost_observation_status']['cross_pair_transfer'],'NOT_PERFORMED')
        self.assertEqual(after['cost_observation_status']['cost_application'],'NOT_APPLIED')
        self.assertNotEqual(event['costs']['fill_time_range']['last_filled_at'],event['evidence']['source_at'])

    def test_repoll_changes_observation_witness_not_event_identity_or_trade(self):
        first = self.snapshot(gzip_transport=True)['cost_observations'][0]
        self.observation['source_at'] = self.observation['valid_until'] = '2026-10-25T08:01:00Z'
        second = self.snapshot(gzip_transport=True)['cost_observations'][0]
        self.assertEqual(first['event_id'],second['event_id'])
        self.assertEqual(first['trade_id'],second['trade_id'])
        self.assertNotEqual(first['evidence'],second['evidence'])

    def test_bad_cost_order_metadata_does_not_turn_valid_round_unknown(self):
        self.orders[0]['order_id'] = 'dry_run_' + 'x' * 249
        self.write_tables();self.observation['snapshot_sha256'] = self.snapshot_hash()
        before = self.snapshot(OLD,gzip_transport=True); after = self.snapshot(gzip_transport=True)
        self.assertEqual(after['simulation']['result_events'],before['simulation']['result_events'])
        self.assertEqual(len(after['simulation']['result_events']),1)
        self.assertEqual(after['cost_observations'],[])
        self.assertEqual(after['cost_observation_status']['failed_events'],1)

    def test_bad_optional_dependency_keeps_every_old_round(self):
        before = self.snapshot(OLD,gzip_transport=True)
        with patch.object(N,'build_cost_observation_v1',side_effect=RuntimeError('SYNTHETIC_OPTIONAL_FAILURE')):
            after = self.snapshot(gzip_transport=True)
        self.assertEqual(after['simulation'],before['simulation'])
        self.assertEqual(after['cost_observations'],[])

    def test_one_bad_cost_does_not_starve_the_next_real_closed_round(self):
        next_trade={**self.trade,'id':8,'close_date':'2026-10-24 06:30:00'}
        next_orders=[{**order,'order_id':order['order_id']+'_8','ft_trade_id':8} for order in self.orders]
        self.trades=[self.trade,next_trade]
        self.orders[0]['order_id']='dry_run_'+'x'*249
        self.orders+=next_orders
        self.write_tables();self.observation['snapshot_sha256']=self.snapshot_hash()
        before=self.snapshot(OLD,gzip_transport=True);after=self.snapshot(gzip_transport=True)
        self.assertEqual(after['simulation']['result_events'],before['simulation']['result_events'])
        self.assertEqual(len(after['simulation']['result_events']),2)
        self.assertEqual([e['trade_id'] for e in after['cost_observations']],[8])
        self.assertEqual(after['cost_observation_status']['failed_events'],1)

    def test_no_consumer_and_no_native_round_keep_old_shape(self):
        for module in (OLD,NEW):
            reader=self.reader(module); reader.consumer_db=None
            reader._consumer=lambda *a,**k:([],[],'NO_CONSUMER',{})
            result=reader.snapshot(b'SYNTHETIC_AUTH_STUB')
            self.assertNotIn('cost_observations',result)
        self.trade['is_open']=1; self.write_tables(); self.observation['snapshot_sha256']=self.snapshot_hash()
        result=self.snapshot(gzip_transport=True)
        self.assertEqual(result['simulation']['result_events'],[]);self.assertNotIn('cost_observations',result)

    def test_top_level_budget_wait_never_trims_old_business_or_some_costs(self):
        doc=self.snapshot(gzip_transport=True); costs=deepcopy(doc['cost_observations'])
        base={k:v for k,v in doc.items() if k not in H.KEYS}
        base['engineering_receipts']={'SYNTHETIC':'x'*(49000-len(H._raw(base)))}
        doc={**base,'cost_observations':costs,'cost_observation_status':{'state':'SOURCE_ONLY'}}
        result=H.attach(doc,None,False)
        self.assertEqual(result,'COST_BRANCH_CAPACITY_WAIT')
        self.assertEqual({k:v for k,v in doc.items() if k not in H.KEYS},base)
        self.assertEqual(doc.get('cost_observations',[]),[])
        self.assertLessEqual(len(H._raw(doc)),50000)

    def test_wire_logical_ratio_and_no_room_for_even_wait_preserve_base(self):
        for compressed in (False,True):
            base={'simulation':{'result_events':[]},'SYNTHETIC':'x'*60000}
            doc={**base,'cost_observations':[{'a':'b'}],'cost_observation_status':{'state':'SOURCE_ONLY'}}
            H.attach(doc,None,compressed)
            self.assertEqual(doc,base)  # Original over-cap/ratio fault stays original.
        base={'simulation':{'result_events':[]},'x':''}
        base['x']='x'*(49999-len(H._raw(base)))
        self.assertEqual(len(H._raw(base)),49999)
        doc={**base,'cost_observations':[{}]};H.attach(doc,None,False)
        self.assertEqual(doc,base)

    def test_same_visible_32_window_no_cross_run_shared_state(self):
        first=self.snapshot(gzip_transport=True); second=self.snapshot(gzip_transport=True)
        self.assertEqual(first,second)
        bucket={}; reader=self.reader(NEW); event=first['simulation']['result_events'][0]
        with sqlite3.connect(self.database) as db:
            db.row_factory=sqlite3.Row; tables={n:[dict(x) for x in db.execute('SELECT * FROM '+n)] for n in ('trades','orders')}
        for i in range(40):
            e={**event,'event_id':'SYNTHETIC-'+str(i).zfill(2),'closed_at':'2026-10-24T06:28:'+str(i).zfill(2)+'Z'}
            H.collect(bucket,reader,self.run,self.observation,tables,[e])
        self.assertEqual(len(bucket['items']),32)
        self.assertEqual(bucket['items'][0]['event']['event_id'],'SYNTHETIC-39')

    def test_wrong_producer_and_collector_fault_remain_optional_only(self):
        reader=self.reader(NEW);reader.producer_id='SYNTHETIC-OTHER';bucket={}
        H.collect(bucket,reader,self.run,self.observation,{},[])
        self.assertEqual(bucket['failed_events'],1)
        H.collect({'failed_events':'bad'},reader,self.run,self.observation,{},[])

    def test_exact_reader_wire_budget_and_auth_unchanged(self):
        updated=source_delta(SOURCE)
        self.assertEqual(source_delta(original_source(updated)),updated)
        oldtree=ast.parse(original_source(SOURCE));newtree=ast.parse(updated)
        # The reader module is not a 50KB source-download artifact. Preserve
        # the actual signed status wire ceiling, not an obsolete source-size cap.
        self.assertNotIn('read_projection_v1.py',NEW.ARTIFACT_NAMES)
        for tree in (oldtree,newtree):
            budget=next(n.value for n in tree.body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name)and t.id=='MAX_BYTES'for t in n.targets))
            self.assertEqual(ast.literal_eval(budget),50000)
        for name in ('_envelope','_authenticate','authenticate'):
            def method(tree):
                cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ReadProjection')
                return ast.dump(next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name))
            self.assertEqual(method(oldtree),method(newtree))


if __name__=='__main__':unittest.main(verbosity=2)
