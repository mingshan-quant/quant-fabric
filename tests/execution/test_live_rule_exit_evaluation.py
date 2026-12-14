"""Evaluate exact published rule bytes through the official SDK in isolation."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor.account_native_client import WorkerPermit, atomic, h
from executor.account_native_ordinary import LiveRuleEvaluator, RuleDataProvider, _reuse_frozen_panel
from executor.daily_probe_ctl import Blocked, stamp
from executor.freqtrade_bootstrap import verify_evaluated_rule_source
from executor.position_policy import dynamic_policy


PAIR = 'ETH/USDT:USDT'
BOUNDARY = datetime(2026, 12, 4, 1, tzinfo=timezone.utc)
OLD, ACTIVE = 'a'*64, 'b'*64
STRATEGY = """
from freqtrade.strategy import IStrategy

class {name}(IStrategy):
    timeframe = '1h'
    minimal_roi = {{}}
    stoploss = -0.1
    startup_candle_count = 1

    def populate_indicators(self, dataframe, metadata):
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe['enter_long'] = 1
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe['exit_long'] = {exit_signal}
        return dataframe
"""


class LiveRuleExitEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import pandas as pd
            from freqtrade.strategy import IStrategy
        except ModuleNotFoundError as error:
            if error.name in ('freqtrade', 'pandas'):
                raise unittest.SkipTest('official Freqtrade SDK required') from error
            raise
        cls.pd, cls.strategy_type = pd, IStrategy

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        self.state = root/'state'
        self.controls = root/'control'
        self.state.mkdir()
        self.controls.mkdir()
        self.blobs = self.controls/'rule-sources'
        self.blobs.mkdir()
        self.receipt = self.state/'live_rule_decision.json'
        self.now = BOUNDARY+timedelta(seconds=5)
        sdk_clock = patch('freqtrade.strategy.interface.dt_now', side_effect=lambda: self.now)
        sdk_clock.start()
        self.addCleanup(sdk_clock.stop)
        dbpath = self.state/'entry_attempts.sqlite3'
        with closing(sqlite3.connect(dbpath)) as db, db:
            db.executescript('''
                CREATE TABLE signals(key TEXT PRIMARY KEY, at TEXT);
                CREATE TABLE order_bindings(pair TEXT, order_id TEXT, signal_at TEXT, kind TEXT, at TEXT);
            ''')
        self.guard = SimpleNamespace(db=dbpath, state=self.state, control=self.controls/'entry_gate.json')
        run, package = 'live-'+'c'*32, 'c'*64
        scope = dict(environment='LIVE', exchange='binance', account_id='FIXTURE_EXIT_RULES',
                     run_id=run, package_sha256=package, adapter_status='LIVE_NATIVE_SHARED_BRIDGE_V1',
                     live_enabled=True, entry_mode='STRATEGY', signal_ttl_seconds=60, account_policy=dynamic_policy())
        self.binding = dict(mode='LIVE', run_id=run, package_sha256=package, pairs=[PAIR],
                            account_gate_scope=scope)
        self.worker = WorkerPermit(self.binding,self.guard,control_owner=os.geteuid(),clock=lambda:self.now)
        self.evaluator = LiveRuleEvaluator(SimpleNamespace(account=self.worker),verify_evaluated_rule_source)
        self.old = self.member(OLD,'ExpiredRule',True,BOUNDARY-timedelta(seconds=1))
        self.active = self.member(ACTIVE,'ActiveRule',False,BOUNDARY+timedelta(seconds=30))
        self.revision = dict(schema_version=1, revision=1, writer_run_id=run, writer_package_sha256=package,
                             staged_at=stamp(BOUNDARY-timedelta(hours=1)), rules=[self.old,self.active])

        rows = [(BOUNDARY+timedelta(hours=offset), 100+offset, 102+offset, 98+offset, 101+offset, 5)
                for offset in range(-3, 0)]
        frame = self.pd.DataFrame(rows,columns=['date','open','high','low','close','volume'])
        witness = [[int(at.timestamp()*1000), *values] for at,*values in rows]
        self.bot = SimpleNamespace(strategy=SimpleNamespace(timeframe='1h'),
                                   dataprovider=SimpleNamespace(ohlcv=lambda *a, **kw:frame),
                                   _qf_closed_candle_snapshot=lambda _: {PAIR:witness})

    def member(self, package, name, exit_signal, expiry, *, strategy=STRATEGY, pairs=None):
        pairs = [PAIR] if pairs is None else pairs
        fragment = dict(pairs=pairs, timeframe='1h', trading_mode='futures', margin_mode='isolated')
        body = dict(strategy_sha256=strategy.format(name=name, exit_signal=int(exit_signal)).encode(),
                    config_fragment_sha256=json.dumps(fragment).encode(), params_sha256=b'{}')
        member = dict(package_sha256=package, strategy_class=name, params_mode='DEFAULTS',
                      pairs=pairs, timeframe='1h', source_at=stamp(BOUNDARY-timedelta(days=1)),
                      expires_at=stamp(expiry))
        for key, raw in body.items():
            pin = hashlib.sha256(raw).hexdigest()
            path = self.blobs/(pin+'.blob')
            if path.exists():
                self.assertEqual(path.read_bytes(),raw)
            else:
                path.write_bytes(raw)
                path.chmod(0o444)
            member[key] = pin
        return member

    def publish(self, exit_only):
        control = dict(run_id=self.binding['run_id'], package_sha256=self.binding['package_sha256'],
                       live_rule_revision_sha256=h(self.revision), observed_at=stamp(self.now),
                       valid_until=stamp(self.now+timedelta(seconds=15)))
        if exit_only is not None:
            control['live_rule_exit_only_packages'] = exit_only
        atomic(self.guard.control,control,mode=0o444)

    def evaluate(self, sources=None):
        return self.evaluator.evaluate(self.bot,self.revision,h(self.revision),
                                       [self.active] if sources is None else sources)

    def test_expired_signed_rule_uses_original_exit_hook_with_no_entry_signal(self):
        self.publish([OLD])
        invoked = []
        entry = self.strategy_type.get_entry_signal

        def record_entry(strategy, *args, **kwargs):
            invoked.append(type(strategy).__name__)
            return entry(strategy,*args,**kwargs)

        with patch.object(self.strategy_type,'get_entry_signal',record_entry):
            status = self.evaluate()
        receipt = json.loads(self.receipt.read_bytes())
        self.assertEqual(status['decision_sha256'],receipt['decision_sha256'])
        self.assertEqual(status['rule_count'],2)
        self.assertEqual(invoked,['ActiveRule'])
        expired, active = receipt['rules']
        self.assertIs(expired['exit_only'],True)
        self.assertEqual(expired['source_sha256'],self.old['strategy_sha256'])
        self.assertEqual(expired['signals'][PAIR],dict(entry=None,exit_long=True,exit_short=False))
        self.assertNotIn('exit_only', active)
        self.assertEqual(active['signals'][PAIR],dict(entry='long',exit_long=False,exit_short=False))
        self.assertEqual(receipt['valid_until'],self.active['expires_at'])
        self.assertEqual(self.evaluate(),status)

        old_bytes = self.receipt.read_bytes()
        blob = self.blobs/(self.old['strategy_sha256']+'.blob')
        blob.chmod(0o600)
        blob.write_bytes(b'invalid original bytes')
        with self.assertRaisesRegex(Blocked,'worker_source_changed'):
            self.evaluate()
        self.assertEqual(self.receipt.read_bytes(),old_bytes)

    def test_unselected_expired_package_never_enters_the_evaluation_cohort(self):
        self.publish(None)
        self.assertEqual(self.evaluate()['rule_count'],1)
        self.assertEqual([rule['package_sha256'] for rule in json.loads(self.receipt.read_bytes())['rules']],
                         [ACTIVE])

    def test_rule_scope_keeps_long_history_and_binds_its_full_window(self):
        long_pair = 'BTC/USDT:USDT'
        self.binding['pairs'] = [PAIR, long_pair]
        self.worker.binding['pairs'] = self.binding['pairs']
        long_rule = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
                                strategy=STRATEGY.replace('startup_candle_count = 1',
                                                          'startup_candle_count = 4'),
                                pairs=[long_pair])
        self.revision['rules'] = [self.active, long_rule]
        original = self.bot.dataprovider.ohlcv()
        rows = [(BOUNDARY+timedelta(hours=offset), 100+offset, 102+offset, 98+offset, 101+offset, 5)
                for offset in range(-6, 0)]
        extended = self.pd.DataFrame(rows, columns=['date','open','high','low','close','volume'])
        frames = {PAIR: original, long_pair: extended}
        witness = {pair: [[int(row[0].timestamp()*1000), *row[1:]]
                          for row in frame.itertuples(index=False, name=None)]
                   for pair, frame in frames.items()}
        self.bot.dataprovider.ohlcv = lambda pair, *args, **kwargs: frames[pair]
        self.bot._qf_closed_candle_snapshot = lambda _: witness
        self.publish(None)
        status = self.evaluate([self.active, long_rule])
        self.assertEqual(status['rule_count'], 2)
        self.assertEqual(self.evaluate([self.active, long_rule]), status)
        saved = self.receipt.read_bytes()
        # Change a long-only candle outside the common short window; both its
        # cache and witness change, so only the scoped receipt pin detects it.
        frames[long_pair].loc[0, 'close'] += 1
        witness[long_pair][0][4] += 1
        with self.assertRaisesRegex(Blocked, 'live_rule_decision_market_changed'):
            self.evaluate([self.active, long_rule])
        self.assertEqual(self.receipt.read_bytes(), saved)

    def test_empty_rule_scope_keeps_the_original_common_market_behavior(self):
        empty = self.member('e'*64, 'EmptyRule', False, BOUNDARY+timedelta(seconds=30), pairs=[])
        self.revision['rules'] = [self.active, empty]
        self.publish(None)
        result = self.evaluate([self.active, empty])
        self.assertEqual(result['rule_count'], 2)
        self.assertEqual(json.loads(self.receipt.read_bytes())['rules'][1]['signals'], {})
        self.assertEqual(self.evaluate([self.active, empty]), result)

    def test_short_candidate_history_is_recorded_and_frozen_for_this_boundary(self):
        long_pair = 'BTC/USDT:USDT'
        self.binding['pairs'] = self.worker.binding['pairs'] = [PAIR, long_pair]
        candidate = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1', 'startup_candle_count = 4'), pairs=[long_pair])
        self.revision['rules'] = [self.active, candidate]
        short = self.bot.dataprovider.ohlcv()
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        extended = self.pd.DataFrame(rows,columns=['date','open','high','low','close','volume'])
        frames = {PAIR: extended, long_pair: short.copy()}
        def make_witness():
            return {pair:[[int(row[0].timestamp()*1000), *row[1:]]
                          for row in frame.itertuples(index=False, name=None)]
                    for pair,frame in frames.items()}
        self.bot.dataprovider.ohlcv = lambda pair,*args,**kwargs: frames[pair]
        self.bot._qf_closed_candle_snapshot = lambda _:make_witness()
        self.publish(None)
        result = self.evaluate([self.active, candidate])
        saved = self.receipt.read_bytes()
        receipt = json.loads(saved)
        self.assertEqual(receipt['rules'][0]['signals'][PAIR]['entry'], 'long')
        self.assertEqual(receipt['rules'][1]['data_unavailable'], 'CANDLE_HISTORY_UNAVAILABLE')
        self.assertEqual(receipt['rules'][1]['signals'][long_pair],
                         {'entry':None, 'exit_long':False, 'exit_short':False})
        # Recovery is deferred until the next boundary; it cannot produce a
        # second decision or change the other rule's receipt in this window.
        frames[long_pair] = extended.copy()
        self.assertEqual(self.evaluate([self.active, candidate]), result)
        self.assertEqual(self.receipt.read_bytes(), saved)

    def test_short_history_cannot_bypass_source_verification(self):
        candidate = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1', 'startup_candle_count = 4'))
        self.revision['rules'] = [candidate]
        self.publish(None)
        with patch.object(self.evaluator, 'source_check', side_effect=RuntimeError('source mismatch')):
            with self.assertRaisesRegex(RuntimeError, 'source mismatch'):
                self.evaluate([candidate])
        self.assertFalse(self.receipt.exists())

    def test_shared_pair_history_recovery_keeps_available_rules_original_window(self):
        shared = 'BTC/USDT:USDT'
        self.binding['pairs'] = self.worker.binding['pairs'] = [PAIR,shared]
        self.active = self.member(ACTIVE, 'ActiveRule', False, BOUNDARY+timedelta(seconds=30),
                                  pairs=[PAIR,shared])
        candidate = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'), pairs=[shared])
        self.revision['rules'] = [self.active,candidate]
        short = self.bot.dataprovider.ohlcv()
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        long = self.pd.DataFrame(rows,columns=['date','open','high','low','close','volume'])
        frames = {PAIR:long.copy(),shared:short.copy()}
        def witness():
            return {pair:[[int(row[0].timestamp()*1000), *row[1:]]
                          for row in frame.itertuples(index=False,name=None)] for pair,frame in frames.items()}
        self.bot.dataprovider.ohlcv = lambda pair,*args,**kwargs:frames[pair]
        self.bot._qf_closed_candle_snapshot = lambda _:witness()
        self.publish(None)
        status = self.evaluate([self.active,candidate])
        saved = self.receipt.read_bytes()
        self.assertEqual(json.loads(saved)['rules'][0]['frozen_market_rows'],3)
        frames[shared] = long.copy()
        self.assertEqual(self.evaluate([self.active,candidate]),status)
        self.assertEqual(self.receipt.read_bytes(),saved)
        frames[shared].loc[frames[shared].index[-1],'close'] += 1
        with self.assertRaisesRegex(Blocked,'live_rule_decision_market_changed'):
            self.evaluate([self.active,candidate])

    def test_short_sidecar_loads_real_sdk_parameters_before_unavailable(self):
        strategy = STRATEGY.replace('from freqtrade.strategy import IStrategy',
                                    'from freqtrade.strategy import IStrategy, IntParameter')
        strategy = strategy.replace('    startup_candle_count = 1',
                                    "    startup_candle_count = 4\n    buy_len = IntParameter(1, 10, default=2, space='buy')")
        candidate = self.member('d'*64, 'SidecarRule', False, BOUNDARY+timedelta(seconds=30),
                                strategy=strategy)
        raw = json.dumps({'strategy_name':'SidecarRule','params':{'buy':{'buy_len':7}},
                          'ft_stratparam_v':1}).encode()
        pin = hashlib.sha256(raw).hexdigest()
        (self.blobs/(pin+'.blob')).write_bytes(raw)
        (self.blobs/(pin+'.blob')).chmod(0o444)
        candidate.update(params_mode='OFFICIAL_SIDECAR',params_sha256=pin)
        self.revision['rules'] = [self.active, candidate]
        self.publish(None)
        status = self.evaluate([self.active,candidate])
        self.assertEqual(status['rule_count'],2)
        result = json.loads(self.receipt.read_bytes())['rules'][1]
        self.assertEqual(result['data_unavailable'],'CANDLE_HISTORY_UNAVAILABLE')
        self.assertEqual(result['unavailable_evidence']['startup_candle_count'],4)

    def test_short_panel_rule_does_not_require_unavailable_panel_or_start_hook(self):
        strategy = STRATEGY.replace('    startup_candle_count = 1',
            '''    startup_candle_count = 4

    def bind_closed_panel(self, panel):
        self.panel = panel

    def bot_start(self, **kwargs):
        raise RuntimeError('must not start with insufficient history')''')
        candidate = self.member('d'*64,'PanelRule',False,BOUNDARY+timedelta(seconds=30),strategy=strategy)
        self.revision['rules'] = [self.active,candidate]
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        extended = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:extended}
        self.publish(None)
        status = self.evaluate([self.active,candidate])
        self.assertEqual(status['rule_count'],2)
        self.assertEqual(json.loads(self.receipt.read_bytes())['rules'][1]['data_unavailable'],
                         'CANDLE_HISTORY_UNAVAILABLE')

    def test_start_hook_increasing_warmup_cannot_emit_signal(self):
        strategy = STRATEGY.replace('    def populate_indicators', '''    def bot_start(self, **kwargs):
        self.startup_candle_count = 4

    def populate_indicators''')
        candidate = self.member('d'*64,'ChangedWarmup',False,BOUNDARY+timedelta(seconds=30),strategy=strategy)
        self.revision['rules'] = [self.active,candidate]
        self.publish(None)
        self.evaluate([self.active,candidate])
        rule = json.loads(self.receipt.read_bytes())['rules'][1]
        self.assertEqual(rule['data_unavailable'],'CANDLE_HISTORY_UNAVAILABLE')
        self.assertEqual(rule['unavailable_evidence']['startup_candle_count'],4)
        self.assertIsNone(rule['signals'][PAIR]['entry'])

    def test_extended_history_must_match_fresh_witness_and_sdk_cache(self):
        candidate = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
        self.revision['rules'] = [self.active,candidate]
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        long = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:long}
        self.publish(None)
        result = self.evaluate([self.active,candidate])
        self.assertEqual(result['rule_count'],2)
        receipt = json.loads(self.receipt.read_bytes())
        self.assertNotIn('data_unavailable',receipt['rules'][1])
        altered = list(long)
        last = list(altered[-1]); last[4] += 1; altered[-1] = tuple(last)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:tuple(altered)}
        with self.assertRaisesRegex(Blocked,'live_rule_history_witness_changed'):
            self.evaluate([self.active,candidate])
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:long}
        original = self.bot.dataprovider.ohlcv()
        broken = original.copy(); broken.loc[broken.index[-1],'close'] += 1
        self.bot.dataprovider.ohlcv = lambda *args,**kwargs:broken
        with self.assertRaisesRegex(Blocked,'live_rule_candle_provenance_changed'):
            self.evaluate([self.active,candidate])
        older_cache = self.pd.DataFrame(rows,columns=['date','open','high','low','close','volume'])
        older_cache.loc[0,'close'] += 1  # Outside the short fresh witness.
        self.bot.dataprovider.ohlcv = lambda *args,**kwargs:older_cache
        with self.assertRaisesRegex(Blocked,'live_rule_history_cache_changed'):
            self.evaluate([self.active,candidate])

    def test_extended_history_cannot_change_a_short_rule_signal(self):
        sensitive = STRATEGY.replace("dataframe['enter_long'] = 1",
                                     "dataframe['enter_long'] = (dataframe['close'] - dataframe['close'].min() >= 4).astype(int)")
        self.active = self.member(ACTIVE,'ActiveRule',False,BOUNDARY+timedelta(seconds=30),strategy=sensitive)
        candidate = self.member('d'*64,'LongRule',False,BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
        self.revision['rules'] = [self.active,candidate]
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        long = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:long}
        self.publish(None)
        self.evaluate([self.active,candidate])
        active, extended = json.loads(self.receipt.read_bytes())['rules']
        self.assertIsNone(active['signals'][PAIR]['entry'])
        self.assertEqual(extended['signals'][PAIR]['entry'],'long')
        self.assertTrue(extended['used_extended_history'])
        self.assertEqual((active['frozen_market_rows'],extended['frozen_market_rows']),(3,5))

    def test_simulated_restart_loses_conflict_before_real_evaluator_reuse(self):
        candidate = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1', 'startup_candle_count = 4'))
        self.revision['rules'] = [self.active, candidate]
        rows = [(BOUNDARY+timedelta(hours=i),100+i,102+i,98+i,101+i,5) for i in range(-6,0)]
        history = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        pages, conflicts = [{PAIR:history}], [frozenset()]
        def capture(_, pin): return pages[0]
        capture.conflicts = lambda _, pin: conflicts[0]
        self.bot._qf_closed_history_snapshot = capture
        self.publish(None)
        original = self.evaluate([self.active,candidate])
        receipt = self.receipt.read_bytes()
        pages[0] = {}; conflicts[0] = frozenset({PAIR})
        with self.assertRaisesRegex(Blocked, 'live_rule_candle_window_changed'):
            self.evaluate([self.active,candidate])
        # Model restart by replacing evaluator and losing only the volatile
        # conflict set. The protected receipt retains its own history.
        self.evaluator = LiveRuleEvaluator(SimpleNamespace(account=self.worker),verify_evaluated_rule_source)
        conflicts[0] = frozenset()
        self.assertEqual(self.evaluate([self.active,candidate]), original)
        self.assertEqual(self.receipt.read_bytes(), receipt)
        changed = list(history)
        changed[-1] = (*changed[-1][:4], changed[-1][4]+1, changed[-1][5])
        pages[0] = {PAIR:tuple(changed)}
        with self.assertRaisesRegex(Blocked, 'live_rule_history_witness_changed'):
            self.evaluate([self.active,candidate])

    def test_missing_history_reuses_only_matching_legacy_backup_without_conflict(self):
        candidate = self.member('d'*64,'LongRule',False,BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
        self.revision['rules'] = [self.active,candidate]
        rows = [(BOUNDARY+timedelta(hours=i),100+i,102+i,98+i,101+i,5) for i in range(-6,0)]
        history = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        pages, conflicts = [{PAIR:history}], [frozenset()]
        def capture(_, pin): return pages[0]
        capture.conflicts = lambda _, pin: conflicts[0]
        self.bot._qf_closed_history_snapshot = capture
        self.publish(None)
        first = self.evaluate([self.active,candidate])
        original = self.receipt.read_bytes()
        backup = self.state/'live_rule_history_recovery.json'
        self.assertFalse(backup.exists())
        legacy = json.loads(original)
        pages_at_decision = legacy.pop('history_pages')
        del legacy['decision_sha256']
        legacy['decision_sha256'] = h(legacy)
        original = json.dumps(legacy,sort_keys=True,separators=(',',':')).encode()
        self.receipt.write_bytes(original)
        saved = json.dumps({'decision_sha256': legacy['decision_sha256'], 'pages': pages_at_decision,
                            'pages_sha256': h(pages_at_decision)},sort_keys=True,separators=(',',':')).encode()
        backup.write_bytes(saved)
        first['decision_sha256'] = legacy['decision_sha256']
        pages[0] = {}
        self.assertEqual(self.evaluate([self.active,candidate]),first)
        self.assertEqual(self.receipt.read_bytes(),original)
        conflicts[0] = frozenset({PAIR})
        with self.assertRaisesRegex(Blocked,'live_rule_candle_window_changed'):
            self.evaluate([self.active,candidate])
        conflicts[0] = frozenset()
        changed = list(history); changed[-1] = (*changed[-1][:4],changed[-1][4]+1,changed[-1][5])
        pages[0] = {PAIR:tuple(changed)}
        with self.assertRaisesRegex(Blocked,'live_rule_history_witness_changed'):
            self.evaluate([self.active,candidate])
        pages[0] = {}
        bad = json.loads(saved); bad['pages'][PAIR][0][1] += 1
        backup.write_text(json.dumps(bad))
        with self.assertRaises(Blocked): self.evaluate([self.active,candidate])
        bad = json.loads(saved); bad['pages'][PAIR][-1][4] += 1
        bad['pages_sha256'] = h(bad['pages'])
        backup.write_text(json.dumps(bad))
        with self.assertRaisesRegex(Blocked,'live_rule_history_witness_changed'):
            self.evaluate([self.active,candidate])
        bad = json.loads(saved); bad['decision_sha256'] = 'f'*64
        backup.write_text(json.dumps(bad))
        with self.assertRaisesRegex(Blocked,'live_rule_candle_window_changed'):
            self.evaluate([self.active,candidate])
        backup.write_bytes(saved)
        # A protected-file error in an obsolete sidecar must not invalidate
        # fresh, independently witnessed history for the same signed inputs.
        backup.chmod(0o666)
        pages[0] = {PAIR:history}
        self.assertEqual(self.evaluate([self.active,candidate]),first)
        self.assertEqual(self.receipt.read_bytes(),original)
        self.now = BOUNDARY+timedelta(seconds=61)
        with self.assertRaisesRegex(Blocked,'live_rule_outside_decision_window'):
            self.evaluate([self.active,candidate])
        self.assertEqual(self.receipt.read_bytes(),original)

    def test_embedded_history_uses_only_pages_consumed_by_the_rule(self):
        peer = 'BTC/USDT:USDT' if PAIR != 'BTC/USDT:USDT' else 'ETH/USDT:USDT'
        self.binding['pairs'] = self.worker.binding['pairs'] = [PAIR,peer]
        self.active = self.member(ACTIVE, 'ActiveRule', True, BOUNDARY+timedelta(seconds=30))
        candidate = self.member('d'*64, 'MixedWarmup', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'),pairs=[PAIR,peer])
        members = [self.active,candidate]
        self.revision['rules'] = members
        original = self.bot.dataprovider.ohlcv()
        rows = [(BOUNDARY+timedelta(hours=i),100+i,102+i,98+i,101+i,5) for i in range(-6,0)]
        extended = self.pd.DataFrame(rows,columns=['date','open','high','low','close','volume'])
        frames = {PAIR:original,peer:extended}
        self.bot.dataprovider.ohlcv = lambda pair,*args,**kwargs:frames[pair]
        def observed(frame):
            return [[int(row[0].timestamp()*1000), *row[1:]] for row in frame.itertuples(index=False,name=None)]
        witness = {pair:observed(frame) for pair,frame in frames.items()}
        history = tuple(tuple(row) for row in observed(extended))
        pages = {PAIR:history}
        self.bot._qf_closed_candle_snapshot = lambda _:witness
        def capture(_,pin):
            return pages
        capture.conflicts = lambda _,pin:frozenset()
        self.bot._qf_closed_history_snapshot = capture
        self.publish(None)
        first = self.evaluate(members)
        saved = self.receipt.read_bytes()
        receipt = json.loads(saved)
        self.assertEqual(set(receipt['history_pages']),{PAIR})
        self.assertTrue(receipt['rules'][0]['signals'][PAIR]['exit_long'])
        self.assertTrue(receipt['rules'][1]['used_extended_history'])
        self.assertEqual(receipt['rules'][1]['frozen_market_rows'],5)
        pages.clear()
        self.evaluator = LiveRuleEvaluator(SimpleNamespace(account=self.worker),verify_evaluated_rule_source)
        self.assertEqual(self.evaluate(members),first)
        self.assertEqual(self.receipt.read_bytes(),saved)

    def test_history_one_byte_over_limit_preserves_the_original_exit(self):
        self.active = self.member(ACTIVE, 'ActiveRule', True, BOUNDARY+timedelta(seconds=30))
        candidate = self.member('d'*64, 'LongRule', False, BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1', 'startup_candle_count = 4'))
        members = [self.active,candidate]
        self.revision['rules'] = members
        rows = [(BOUNDARY+timedelta(hours=i),100+i,102+i,98+i,101+i,5) for i in range(-6,0)]
        history = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        pages = {}
        self.bot._qf_closed_history_snapshot = lambda _,pin:pages
        self.publish(None)
        short = self.evaluate(members)
        short_receipt = self.receipt.read_bytes()
        self.receipt.unlink()
        pages[PAIR] = history
        self.evaluate(members)
        full_receipt = self.receipt.read_bytes()
        self.assertIn('history_pages',json.loads(full_receipt))
        self.assertGreater(len(full_receipt),len(short_receipt))
        self.receipt.unlink()
        self.evaluator.receipt_limit = len(full_receipt)-1
        with patch.object(self.evaluator,'_signals',wraps=self.evaluator._signals) as evaluate:
            self.assertEqual(self.evaluate(members),short)
        self.assertEqual(sum(call.args[0]['package_sha256']==ACTIVE for call in evaluate.call_args_list),1)
        self.assertTrue(json.loads(self.receipt.read_bytes())['rules'][0]['signals'][PAIR]['exit_long'])
        self.assertEqual(self.receipt.read_bytes(),short_receipt)
        self.assertEqual(self.evaluate(members),short)

    def test_extended_rules_use_their_own_frozen_warmup_windows(self):
        short = self.member('d'*64,'ShortWarmup',False,BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
        long = self.member('e'*64,'LongWarmup',False,BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 5'))
        self.revision['rules'] = [self.active,short,long]
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        history = tuple((int(at.timestamp()*1000),*values) for at,*values in rows)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:history}
        self.publish(None)
        status = self.evaluate([self.active,short,long])
        rules = json.loads(self.receipt.read_bytes())['rules']
        self.assertEqual([rule['frozen_market_rows'] for rule in rules],[3,5,6])
        self.assertEqual(self.evaluate([self.active,short,long]),status)

    def test_sufficient_saved_page_reuses_decision_when_requirement_decreases(self):
        from executor.account_native_ordinary import ClosedHistoryPrefetch
        boundary = int(BOUNDARY.timestamp()*1000)
        hour = 3_600_000
        clock = [boundary-2000]
        required = [6]
        raw = [[boundary+i*hour, str(100+i), str(102+i), str(98+i), str(101+i), '5',
                boundary+(i+1)*hour-1, '10', 1, '1', '1'] for i in range(-7,-2)]
        plan = lambda:('a'*64,{PAIR:required[0]})
        kwargs = dict(markets={PAIR:'BTCUSDT'},candle_limit=5,clock_ms=lambda:clock[0],
                      plan=plan,state_dir=self.state)
        bank = ClosedHistoryPrefetch(**kwargs,fetch=lambda *args:raw)
        bank.collect(boundary)
        candidate = self.member('d'*64,'LongRule',False,BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
        self.revision['rules'] = [self.active,candidate]
        def history_from(bank):
            saved = bank.get(PAIR,boundary)
            older = [tuple([row[0],*map(float,row[1:6])]) for row in saved['raw']]
            recent = [(boundary+i*hour,100+i,102+i,98+i,101+i,5) for i in (-2,-1)]
            return tuple(older+recent)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:history_from(bank)}
        self.publish(None)
        result = self.evaluate([self.active,candidate])
        self.assertTrue(json.loads(self.receipt.read_bytes())['rules'][1]['used_extended_history'])
        clock[0] = boundary+2000
        required[0] = 5
        restored = ClosedHistoryPrefetch(**kwargs)
        restored.restore(boundary)
        self.assertIsNotNone(restored.get(PAIR,boundary))
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:history_from(restored)}
        self.assertEqual(self.evaluate([self.active,candidate]),result)
        required[0] = 7  # A new rule can require more without invalidating the prior decision.
        restored_again = ClosedHistoryPrefetch(**kwargs)
        restored_again.restore(boundary)
        self.assertIsNotNone(restored_again.get(PAIR,boundary))
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:history_from(restored_again)}
        self.assertEqual(self.evaluate([self.active,candidate]),result)

    def test_bad_optional_history_does_not_block_other_rules_first_decision(self):
        candidate = self.member('d'*64,'LongRule',False,BOUNDARY+timedelta(seconds=30),
            strategy=STRATEGY.replace('startup_candle_count = 1','startup_candle_count = 4'))
        self.revision['rules'] = [self.active,candidate]
        rows = [(BOUNDARY+timedelta(hours=offset),100+offset,102+offset,98+offset,101+offset,5)
                for offset in range(-6,0)]
        extra = [(int(at.timestamp()*1000),*values) for at,*values in rows]
        changed = list(extra[-1]); changed[4] += 1; extra[-1] = tuple(changed)
        self.bot._qf_closed_history_snapshot = lambda _,pin:{PAIR:tuple(extra)}
        self.publish(None)
        self.evaluate([self.active,candidate])
        active, missing = json.loads(self.receipt.read_bytes())['rules']
        self.assertEqual(active['signals'][PAIR]['entry'],'long')
        self.assertEqual(missing['data_unavailable'],'CANDLE_HISTORY_UNAVAILABLE')

    def test_signed_panel_rule_receipt_reuses_only_the_same_closed_activity(self):
        from executor.daily_probe_ctl import utc

        strategy = STRATEGY.replace("    def populate_indicators", """
    def bind_closed_panel(self, panel):
        self.panel = panel

    def populate_indicators""").replace("        return dataframe", """
        boundary = int(dataframe.iloc[-1]['date'].timestamp()*1000) + 3600000
        assert self.panel(boundary)[metadata['pair']][-1][2] == 19
        peer = self.dp.get_pair_dataframe(metadata['pair'])
        assert peer.iloc[-1]['quote_volume'] == '123.5'
        assert peer.iloc[0]['count'] != peer.iloc[0]['count']
        return dataframe""",1)
        self.active = self.member(ACTIVE,'ActiveRule',False,utc(self.active['expires_at']),strategy=strategy)
        self.revision['rules'] = [self.old,self.active]
        self.publish(None)
        original = {PAIR:((int(BOUNDARY.timestamp()*1000)-3_600_000,'123.5',19,'41.0'),)}
        self.bot._qf_closed_panel_snapshot = lambda _:original
        status = self.evaluate()
        saved = self.receipt.read_bytes()
        self.assertEqual(json.loads(saved)['rules'][0]['closed_panel_sha256'],h(original))
        self.assertEqual(self.evaluate(),status)
        self.bot._qf_closed_panel_snapshot = lambda _:{PAIR:()}
        with self.assertRaisesRegex(Blocked,'decision_panel_changed'):
            self.evaluate()
        self.assertEqual(self.receipt.read_bytes(),saved)

    def test_closed_panel_provider_reuses_join_and_returns_independent_frames(self):
        frame = self.bot.dataprovider.ohlcv()
        market = SimpleNamespace(timeframe='1h', candle_type='futures', frames={PAIR: frame})
        provider = RuleDataProvider(market, [PAIR], None, reuse_closed_panel=True)
        anchor = int(frame['date'].iloc[-1].timestamp() * 1000)
        rows = [[anchor, '123.5', 19, '41.0']]
        provider.bind_closed_panel({PAIR: rows})

        with patch.object(self.pd.DataFrame, 'join', autospec=True,
                          side_effect=self.pd.DataFrame.join) as join:
            first = provider.get_pair_dataframe(PAIR)
            first.loc[first.index[-1], 'close'] = 55
            first.loc[first.index[-1], 'quote_volume'] = '0'
            rows[0][1] = '1'
            second = provider.ohlcv(PAIR)
            self.assertEqual(second.iloc[-1]['close'], frame.iloc[-1]['close'])
            self.assertEqual(second.iloc[-1]['quote_volume'], '123.5')
            self.assertEqual(join.call_count, 1)

            provider.bind_closed_panel({PAIR: rows})
            self.assertEqual(provider.ohlcv(PAIR).iloc[-1]['quote_volume'], '1')
            self.assertEqual(join.call_count, 2)

    def test_frozen_result_cannot_leak_across_clock_funding_or_evaluation_scope(self):
        calls = []

        def original(spec, peers, clocks, *, funding=None):
            calls.append((tuple(clocks), funding))
            return [{'long': [PAIR], 'scores': {PAIR: len(calls)}}]

        namespace = {'evaluate_panel': original}
        exec("def indicators(self): return evaluate_panel", namespace)
        strategy = type('PinnedPanel', (), {'populate_indicators': namespace['indicators']})()
        strategy.panel_spec = object()
        provider = SimpleNamespace(pairs=(PAIR,), _panel_rows={PAIR: [(1, 2, 3, 4)]})
        source = {'strategy_sha256': '1175fab38d2179eca37dbabd18f5b890ec577c52f20205f6e4bc6e97aa0f289c'}
        peers = {PAIR: object()}
        with self.assertRaisesRegex(RuntimeError, 'evaluation failed'):
            with _reuse_frozen_panel(source, strategy, provider):
                calculate = strategy.populate_indicators()
                first = calculate(strategy.panel_spec, peers, [1])
                self.assertIs(calculate(strategy.panel_spec, peers, [1]), first)
                with self.assertRaises(TypeError):
                    first[0]['scores'][PAIR] = 0
                calculate(strategy.panel_spec, peers, [2])
                calculate(strategy.panel_spec, peers, [1], funding={PAIR: {}})
                raise RuntimeError('evaluation failed')
        self.assertIs(strategy.populate_indicators(), original)
        self.assertEqual(calls, [((1,), None), ((2,), None), ((1,), {PAIR: {}})])
        with _reuse_frozen_panel(source, strategy, provider):
            self.assertEqual(strategy.populate_indicators()(strategy.panel_spec, peers, [1])[0]['scores'][PAIR], 4)
        with _reuse_frozen_panel({'strategy_sha256': '0'*64}, strategy, provider):
            self.assertIs(strategy.populate_indicators(), original)

    def test_forward_panel_reuses_only_bound_unchanged_frames_for_one_analysis(self):
        for digest in (
                'c4e89d7794f8997ff92008a39e2e7bd6d25aa18fb017142c44ba49800ff32b77',
                '22d4a1168e245e9cfdd64e0a364ee27dd29b428bc15bd66e622b7ae3c834ed7a',
                'f19da7f682639853674478cc6a7051515758b138a10327d9b1c78aa5cf9e905c'):
            with self.subTest(source=digest):
                self._check_forward_panel(digest)

    def _check_forward_panel(self, digest):
        from executor.account_native_ordinary import _FROZEN_PANEL_JOIN_REUSE_SOURCES

        frame = self.bot.dataprovider.ohlcv()
        market = SimpleNamespace(timeframe='1h', candle_type='futures', frames={PAIR: frame})
        provider = RuleDataProvider(market, [PAIR], None, reuse_closed_panel=digest in _FROZEN_PANEL_JOIN_REUSE_SOURCES)
        anchor = int(frame['date'].iloc[-1].timestamp()*1000)
        provider.bind_closed_panel({PAIR: [(anchor, 123.5, 19, 41.0)]})
        source = {'strategy_sha256': digest}
        other = digest[:-1] + ('1' if digest[-1] == '0' else '0')
        self.assertNotIn(other, _FROZEN_PANEL_JOIN_REUSE_SOURCES)
        calls = []

        class Adapter:
            dp = provider
            panel_spec = SimpleNamespace(pairs=(PAIR,), expression='close')
            _panel_evaluation_cache = None

            def _evaluate_panel(self, peers, clocks, funding):
                calls.append((tuple(clocks), funding))
                result = [{'scores': {PAIR: len(calls)}}]
                snapshots = tuple(f.copy(deep=True) for f in peers.values())
                self._panel_evaluation_cache = (self.panel_spec, tuple(clocks), snapshots, result)
                return result

        strategy = Adapter()
        peers = {PAIR: provider.get_pair_dataframe(PAIR)}
        def score(clock=1, funding=None):
            return strategy._evaluate_panel(peers, [clock], funding)[0]['scores']

        with self.assertRaisesRegex(RuntimeError, 'abort analysis'):
            with _reuse_frozen_panel(source, strategy, provider):
                self.assertEqual(score()[PAIR], 1)
                peers[PAIR] = provider.get_pair_dataframe(PAIR)
                self.assertEqual(score()[PAIR], 1)
                with self.assertRaises(TypeError):
                    score()[PAIR] = 0
                peers[PAIR].loc[frame.index[-1], 'close'] += 1
                self.assertEqual(score()[PAIR], 2)
                self.assertEqual(score(2)[PAIR], 3)
                self.assertEqual(score(2, {PAIR: {}})[PAIR], 4)
                self.assertEqual(score(2)[PAIR], 5)
                provider.bind_closed_panel({PAIR: [(anchor, 123.5, 20, 41.0)]})
                self.assertEqual(score(2)[PAIR], 6)
                raise RuntimeError('abort analysis')
        self.assertNotIn('_evaluate_panel', vars(strategy))
        with _reuse_frozen_panel(source, strategy, provider):
            self.assertEqual(score(2)[PAIR], 7)
            self.assertEqual(score(2)[PAIR], 7)
            strategy._panel_evaluation_cache = None
            self.assertEqual(score(2)[PAIR], 8)
            self.assertEqual(score(2)[PAIR], 8)
        self.assertNotIn('_evaluate_panel', vars(strategy))
        with _reuse_frozen_panel({'strategy_sha256': '0'*64}, strategy, provider):
            self.assertNotIn('_evaluate_panel', vars(strategy))
        strategy.panel_spec.expression = 'funding_rate_last'
        with _reuse_frozen_panel(source, strategy, provider):
            self.assertNotIn('_evaluate_panel', vars(strategy))
        strategy.panel_spec.expression = 'close'
        provider.bind_closed_panel({})
        with _reuse_frozen_panel(source, strategy, provider):
            self.assertNotIn('_evaluate_panel', vars(strategy))

    def test_worker_retains_cached_sdk_validation_without_rewriting_original_decision(self):
        from executor.live_net_targets import validation_weights
        from executor.position_policy import replay_live_validation_envelope
        from test_live_net_quantity import LiveNetQuantity

        LiveNetQuantity.setUpClass()
        self.bot.exchange = LiveNetQuantity.CachedExchange(.001,'.001','.001',None)
        self.bot.strategy.stoploss = -.1
        self.worker.cfg['source_commit'] = '7'*40
        self.evaluator.process_ticks = lambda: 55
        self.active['minimum_validation_authority'] = 'FROZEN_DEVELOPMENT_MINIMUM_V1'
        self.revision['validation_weights'] = {'method':'EQUAL_PER_PAIR_VALIDATION_ENVELOPE_V1',
                                               'shares':validation_weights(self.revision['rules'])}
        self.publish([OLD])
        status = self.evaluate()
        original_decision = self.receipt.read_bytes()
        basis_path = self.state/'live_rule_validation.json'
        original_basis = basis_path.read_bytes()
        basis = json.loads(original_basis)
        self.assertEqual(basis['decision_sha256'], status['decision_sha256'])
        self.assertEqual(basis['validation_sha256'],status['native_validation']['validation_sha256'])
        self.assertEqual(basis['process_start_ticks'],55)
        self.assertEqual(basis['pairs'][PAIR]['reference_price'],'100')
        self.assertEqual(replay_live_validation_envelope(basis['pairs'][PAIR]),'0.056')
        self.bot.exchange._markets = {}
        self.assertEqual(self.evaluate(),status)
        self.assertEqual((self.receipt.read_bytes(),basis_path.read_bytes()),(original_decision,original_basis))
        self.bot.exchange = LiveNetQuantity.CachedExchange(.001,'.001','.001',None)
        decision = json.loads(original_decision)
        challenge = {key:decision[key] for key in ('run_id','writer_package_sha256','revision_sha256',
                                                  'decision_sha256','boundary','valid_until')}
        challenge.update(pair=PAIR, leverage='1', delta={'state':'OPEN', 'position_quantity':'0',
            'effective_target_quantity':'0.056','residual_quantity':'0.056','order_ids':[],'in_flight_quantity':'0'},
            quote={'pair':PAIR,'side':'buy','order_type':'limit','rate':'100','observed_at':stamp(self.now),
                   'valid_until':challenge['valid_until']})
        challenge['pricing_sha256'] = h(challenge)
        control = dict(json.loads(self.guard.control.read_bytes()), live_rule_execution='SIGNED_NET_TARGET_V1',
                       reconciliation='PASS', new_entries_allowed=True)
        pricing_path = self.controls/'live_rule_pricing.json'
        atomic(pricing_path,{'request':challenge,'result':None},mode=0o444)
        atomic(self.guard.control,control,mode=0o444)
        result = self.evaluate()['native_target_pricing']
        priced = json.loads((self.state/'live_rule_priced_target.json').read_bytes())
        self.assertEqual(result,dict(state='READY',quantity_sha256=priced['quantity_sha256']))
        self.assertEqual((priced['pricing_sha256'],priced['quantity']['amount']),(challenge['pricing_sha256'],'0.056'))
        challenge['decision_sha256'] = 'f'*64
        atomic(pricing_path,{'request':challenge,'result':None},mode=0o444)
        self.assertEqual(self.evaluate()['native_target_pricing'],{'state':'NATIVE_TARGET_PRICING_UNAVAILABLE'})
        self.assertEqual(json.loads((self.state/'live_rule_priced_target.json').read_bytes()),priced)

    def test_worker_prices_due_reduction_outside_the_candle_window(self):
        from test_live_net_quantity import LiveNetQuantity

        LiveNetQuantity.setUpClass()
        self.bot.exchange = LiveNetQuantity.CachedExchange(.001,'.001','.001',None)
        self.bot.strategy.stoploss = -.1
        self.worker.cfg['source_commit'] = '7'*40
        self.evaluator.process_ticks = lambda: 55
        self.now = BOUNDARY + timedelta(minutes=23,seconds=5)
        self.publish(None)
        revision = h(self.revision)
        control = dict(json.loads(self.guard.control.read_bytes()), live_rule_execution='SIGNED_NET_TARGET_V1',
                       reconciliation='PASS', new_entries_allowed=False)
        atomic(self.guard.control,control,mode=0o444)
        boundary = stamp(self.now.replace(second=0))
        timed = dict(pair=PAIR, trade_id=18, holding='0.01', target_quantity='0.008', quantity='0.002',
                     boundary=boundary, due_at=stamp(self.now-timedelta(seconds=2)))
        pin = h(timed)
        request = dict(run_id=self.binding['run_id'],writer_package_sha256=self.binding['package_sha256'],
                       revision_sha256=revision,decision_sha256=pin,targets_sha256=pin,
                       validation_basis_sha256=pin,boundary=boundary,valid_until=control['valid_until'],
                       pair=PAIR,leverage='1',timed_exit=timed,delta=dict(state='REDUCE',trade_id=18,
                           position_quantity='0.01',effective_target_quantity='0.008',
                           residual_quantity='-0.002',order_ids=[],in_flight_quantity='0'),
                       quote=dict(pair=PAIR,side='sell',order_type='limit',rate='2000',
                                  observed_at=stamp(self.now),valid_until=control['valid_until']))
        pricing_path = self.controls/'live_rule_pricing.json'
        atomic(pricing_path,{'request':dict(request,pricing_sha256=h(request)),'result':None},mode=0o444)
        self.assertIsNone(self.evaluator._price_net_target(self.bot,None))
        response = self.evaluator._price_net_target(self.bot,None,timed_revision=revision)
        priced_path = self.state/'live_rule_priced_target.json'
        original = priced_path.read_bytes()
        priced = json.loads(original)
        self.assertEqual(response,dict(state='READY',quantity_sha256=priced['quantity_sha256']))
        self.assertEqual((priced['quantity']['side'],priced['quantity']['amount']),('sell','0.002'))
        request['delta'] = dict(request['delta'],state='ADD')
        atomic(pricing_path,{'request':dict(request,pricing_sha256=h(request)),'result':None},mode=0o444)
        self.assertEqual(self.evaluator._price_net_target(self.bot,None,timed_revision=revision),
                         {'state':'NATIVE_TARGET_PRICING_UNAVAILABLE'})
        self.assertEqual(priced_path.read_bytes(),original)

    def test_exit_only_receipt_lives_through_the_current_candle_ttl(self):
        self.now = BOUNDARY+timedelta(seconds=31)
        self.publish([OLD])
        self.assertEqual(self.evaluate([])['rule_count'],1)
        saved = json.loads(self.receipt.read_bytes())
        self.assertEqual(saved['valid_until'],stamp(BOUNDARY+timedelta(seconds=60)))
        self.assertEqual(saved['rules'][0]['signals'][PAIR],dict(entry=None,exit_long=True,exit_short=False))

    def test_expiry_crossing_cannot_replace_an_earlier_decision_for_same_candle(self):
        self.old['expires_at'] = stamp(BOUNDARY+timedelta(seconds=10))
        self.publish(None)
        self.assertEqual(self.evaluate([self.old,self.active])['rule_count'],2)
        first = self.receipt.read_bytes()
        self.now = BOUNDARY+timedelta(seconds=11)
        self.publish([OLD])
        with self.assertRaisesRegex(Blocked,'decision_members_changed'):
            self.evaluate()
        self.assertEqual(self.receipt.read_bytes(),first)

    def test_changed_protected_exit_scope_prevents_a_receipt(self):
        self.publish([OLD])

        def change_after_load(source, strategy, *, input_root):
            verify_evaluated_rule_source(source,strategy,input_root=input_root)
            if source['package_sha256'] == OLD:
                self.publish([])

        with patch.object(self.evaluator,'source_check',side_effect=change_after_load):
            with self.assertRaisesRegex(Blocked,'exit_only_scope_changed'):
                self.evaluate()
        self.assertFalse(self.receipt.exists())

    def test_protected_scope_must_list_unique_expired_signed_members(self):
        for selection in ([ACTIVE], ['f'*64], [OLD,OLD], OLD):
            with self.subTest(selection=selection):
                self.publish(selection)
                with self.assertRaisesRegex(Blocked,'exit_only_scope_changed'):
                    self.evaluate()
                self.assertFalse(self.receipt.exists())


if __name__ == '__main__':
    unittest.main()
