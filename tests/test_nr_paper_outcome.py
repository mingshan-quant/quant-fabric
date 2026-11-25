"""Isolated ARM64 component handoff using the actual FT paper bot and account journals."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
import platform
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_nr_paper_process as arm


@unittest.skipUnless(platform.system() == 'Linux' and platform.machine() == 'aarch64',
                     'fixed ARM64 Freqtrade 2026.10')
class PaperOutcome(unittest.TestCase):
    def setUp(self):
        from executor.account_native_client import MINI_PAPER_PROFILE, MINI_TEST_FT10_ENGINE, h
        from executor.account_native_ordinary import OrdinaryAccount
        from executor.account_native_root import NativeAccountRoot
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.freqtrade_consumer import Consumer
        from producer.nr_paper_process import load_staged

        f = self.f = arm.PaperProcess()
        f.peer_signal = True
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.staged = f.stage()
        load_staged(self.staged)
        self.bot = f.make_bot(self.staged)
        self.frames = f.analyze(self.bot)
        self.pair = f.pairs[0]
        self.gate = f.gate(self.staged, register=True)
        self.state = f.db.parent
        self.control = self.state.parent/'control/entry_gate.json'
        self.control.parent.mkdir(mode=0o700)
        consumer = Consumer(None, f.state_root)
        # Complete the local fixture's worker registration before any plan or request.
        with consumer.connect() as db:
            record = json.loads(db.execute('SELECT record FROM runs WHERE run_id=?',(f.run_id,)).fetchone()[0])
            scope = record['account_gate_scope']
            profile = dict(scope=MINI_PAPER_PROFILE, engine=MINI_TEST_FT10_ENGINE)
            scope.update(entry_mode='STRATEGY', source_commit='95726cb08aa3a90cbe6004762f9849e4d2cec956',
                         execution_profile_sha256=h(profile))
            record.update(account_gate_config_sha256=h(scope), account_execution_role='ORIGINAL_STRATEGY',
                          execution_profile=profile, execution_profile_sha256=h(profile),
                          paper_stage_sha256=h(self.staged),
                          expires_at=self.staged['expires_at'])
            db.execute('UPDATE runs SET record=? WHERE run_id=?', (json.dumps(record), f.run_id))
        self.record = record
        self.now = datetime.now(timezone.utc)
        self.guard = EntryGuard(record, self.control, self.state)
        lock = self.enterContext((self.state/'worker.lock').open('a'))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.worker = OrdinaryAccount(record, self.guard, lock, control_owner=os.getuid(), clock=lambda:self.now)
        self.peer = NativeAccountRoot(consumer, record, worker_uid=os.getuid(), clock=lambda:self.now)
        self.last = None

    def poll(self):
        from executor.account_native_client import atomic, h
        from executor.daily_probe_ctl import stamp
        from executor.freqtrade_supervisor import collect_native, risk_control

        def quotes(pairs):
            result = {}
            for pair in pairs:
                original = dict(pair=pair, synthetic=True, mark=str(self.f.rates[pair]), observed_at=stamp(self.now))
                result[pair] = dict(mark=original['mark'], observed_at=original['observed_at'], raw_sha256=h(original))
            return result
        self.now = max(datetime.now(timezone.utc), self.now + timedelta(microseconds=1))
        native = collect_native(self.state, self.record)
        self.last = risk_control(native, quotes(self.f.pairs), self.record, self.last, now=self.now)
        whole = self.peer.update(native, self.last, quotes)
        atomic(self.control, dict(self.last, account_gate=whole), mode=0o444)
        return whole

    def test_authorized_native_close(self):
        from executor.daily_probe_ctl import stamp
        from executor.feedback_v1 import native_bytes
        from executor.position_policy import LiquidationStopRefusal
        from freqtrade.enums import ExitCheckTuple, ExitType
        from freqtrade.persistence import Trade
        from producer.nr_paper_process import plan_before_entry
        from producer.nr_paper_outcome import read_closed_round, read_retained_round, retain_closed_round
        from producer.paper_forward_comparison import paper_slot_directory, read_retained_paper_slot
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, get_ident

        self.poll()
        peer = self.f.pairs[1]
        refusal = LiquidationStopRefusal(100, 1, 1, 90, 100, 0,
                                         {'source_sha256': 'a' * 64, 'observed_at': None})
        refusal.observation['entry_price'] = datetime.now(timezone.utc)
        with patch('executor.position_policy.native_plan', side_effect=refusal):
            with self.assertRaises(LiquidationStopRefusal) as refused:
                plan_before_entry(self.bot, self.record, self.staged, peer, 100., 'long')
        self.assertIs(refused.exception, refusal)
        with patch.object(self.bot.exchange, 'dry_run_liquidation_price', side_effect=lambda **kw: kw['open_rate']):
            for price in (100., 100.01):
                with self.assertRaises(LiquidationStopRefusal):
                    plan_before_entry(self.bot, self.record, self.staged, peer, price, 'long')
        self.assertEqual(Trade.get_open_trades(), [])
        order, position = plan_before_entry(self.bot, self.record, self.staged, self.pair, self.f.rates[self.pair], 'long')
        plan_path, = (self.state/'paper_entry_plans').glob('*.json')
        def pins():
            return dict(run_id=self.f.run_id, package_sha256=self.f.digest,
                        public_config_sha256=self.staged['public_config_sha256'], plan_sha256=plan_path.stem,
                        control_sha256=arm.P.S.file_hash(self.control))
        def read(root=None, **changes):
            return read_closed_round(self.f.state_root if root is None else root, **dict(pins(), **changes))
        inputs = json.loads(self.frames[self.pair].iloc[-1]['qf_frozen_signal_context'])
        signal = stamp(datetime.fromisoformat(inputs['candle_closed_at']))
        self.now = datetime.now(timezone.utc)
        def request():
            return self.worker.begin_entry(self.pair, signal, 'long', notional=order['notional'], fee_rate=order['fee_rate'],
                                           order_plan=order, position_plan=position)
        def worker_row(client):
            with closing(sqlite3.connect(self.guard.db.as_uri()+'?mode=ro',uri=True)) as db:
                raw,phase,oid,reason = db.execute('SELECT body,phase,order_id,reason FROM account_native_requests WHERE client_id=?',
                                                  (client,)).fetchone()
            return dict(phase=phase, order_id=oid, reason=reason, client_id=client, body_sha256=arm.P.S.digest(raw.encode()))
        allowed, reason, client = request()
        self.assertEqual((allowed, reason), (False, 'WAIT_ROOT_ACCOUNT_PERMIT'))
        phases = [worker_row(client)]
        permit = self.poll()
        self.assertEqual(permit['permit_state'], 'AUTHORIZED', permit)
        grant_bytes = self.worker.account.permit.read_bytes()
        self.assertEqual(json.loads(grant_bytes)['state'], 'AUTHORIZED')
        self.assertTrue(request()[0])
        phases.append(worker_row(client))

        exchange = self.bot.exchange
        native_create = exchange.create_order
        def guarded_create(**kwargs):
            allowed, reason = self.guard.validate_order(kwargs, exchange=exchange)
            self.assertTrue(allowed, reason)
            entry = not kwargs.get('reduceOnly')
            if entry:
                from executor.daily_probe_ctl import Blocked
                with self.assertRaisesRegex(Blocked, 'account_paper_order_direction_binding'):
                    self.worker.before_create(dict(kwargs, side='sell'))
                self.assertEqual(worker_row(client)['phase'],'ARMED')
                self.worker.before_create(kwargs)
                phases.append(worker_row(client))
            result = native_create(**kwargs)
            self.guard.note_order(kwargs, result)
            if entry:
                self.worker.returned(client, result)
                phases.append(worker_row(client))
            return result
        self.enterContext(patch.object(exchange, 'create_order', guarded_create))
        token = self.guard.context.set(dict(kind='ENTRY', signal_at=signal, client_id=client))
        try:
            self.assertTrue(self.bot.execute_entry(self.pair, float(position['margin']), float(order['price']),
                            enter_tag=self.frames[self.pair].iloc[-1]['enter_tag']))
        finally:
            self.worker.finish_entry(client)
            self.guard.context.reset(token)
        Trade.commit()
        trade, = Trade.get_open_trades()
        self.poll()
        self.assertEqual(self.peer.gate.snapshot()['intent_counts'][0]['state'],'ORDER_KNOWN')
        with self.assertRaisesRegex(ValueError,'unsettled_request'):
            read()
        archive_path = self.state.parent/'paper_closed_rounds'/(plan_path.stem+'.json')
        with self.assertRaisesRegex(ValueError,'unsettled_request'):
            retain_closed_round(self.f.state_root, **pins())
        self.assertFalse(archive_path.exists())
        open_control_sha = arm.P.S.file_hash(self.control)
        self.f.rates[self.pair] = 103.
        self.now = trade.open_date_utc + timedelta(minutes=60,seconds=1)
        decision = self.now
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return decision.astimezone(tz) if tz else decision.replace(tzinfo=None)
        for module in ('freqtrade.freqtradebot', 'freqtrade.persistence.trade_model', 'executor.freqtrade_bootstrap'):
            self.enterContext(patch(module+'.datetime', Clock))
        for module in ('freqtrade.freqtradebot','freqtrade.exchange.exchange','freqtrade.persistence.trade_model','freqtrade.wallets'):
            self.enterContext(patch(module+'.dt_now', return_value=decision))
        self.enterContext(patch('freqtrade.util.datetime_helpers.time', return_value=decision.timestamp()))
        reason = self.bot.strategy.custom_exit(self.pair,trade,decision,103.,0.)
        self.assertEqual(reason,'freqai_horizon_due')
        # Advance the fixture's public candles and analyze them with the loaded strategy.
        import pandas as pd
        from freqtrade.exchange import timeframe_to_seconds
        history = self.frames[self.pair][['date','open','high','low','close','volume']]
        minute = pd.Timedelta(minutes=1)
        dates = pd.date_range(history.iloc[-1]['date']+minute, pd.Timestamp(decision).floor('min')-minute, freq=minute)
        follow = pd.DataFrame(dict(date=dates,open=103.,high=103.,low=103.,close=103.,volume=100.))
        bars = pd.concat([history,follow],ignore_index=True)
        analyzed = self.bot.strategy.advise_indicators(bars, {'pair':self.pair})
        self.frames[self.pair] = self.bot.strategy.advise_exit(analyzed, {'pair':self.pair})
        frame, _ = self.bot.dataprovider.get_analyzed_dataframe(trade.pair,self.bot.strategy.timeframe)
        exit_at = frame.iloc[-1]['date'].to_pydatetime() + timedelta(seconds=timeframe_to_seconds(self.bot.strategy.timeframe))
        self.assertEqual(exit_at, decision.replace(second=0,microsecond=0))
        token = self.guard.context.set(dict(kind='EXIT', signal_at=stamp(exit_at), trade=trade, trade_id=trade.id,
                                           pair=trade.pair, exchange=exchange))
        try:
            self.assertTrue(self.bot.execute_trade_exit(trade,103.,ExitCheckTuple(ExitType.CUSTOM_EXIT,reason)))
        finally:
            self.guard.context.reset(token)
        Trade.commit()
        with self.assertRaisesRegex(ValueError,'unsettled_request'):
            read()
        self.poll()
        self.assertLessEqual(abs((trade.close_date_utc-decision).total_seconds()), .001)
        self.assertGreaterEqual((trade.close_date_utc-trade.open_date_utc).total_seconds(), 3600)
        with self.peer.gate.tx() as db:
            intent = self.peer.gate._row(db, client)
        self.assertEqual(intent['state'],'SETTLED',intent)
        result = read()
        self.assertEqual(result, read())
        closed_pins = pins()
        round_with_originals = read_closed_round(self.f.state_root, **closed_pins, include_originals=True)
        self.assertEqual({k:v for k,v in round_with_originals.items() if k!='originals'}, result)
        peer_observations = json.loads(round_with_originals['originals']['peer_refusals'])
        self.assertEqual(peer_observations['state'], 'OBSERVED')
        self.assertEqual(len(peer_observations['receipts']), 2)
        self.assertEqual(len(peer_observations['wallets']), 2)
        self.assertNotIn(position['source_sha256'], peer_observations['wallets'])
        for raw in peer_observations['receipts'].values():
            refusal = json.loads(raw)['refusal']
            saved_wallet = json.loads(peer_observations['wallets'][refusal['account_source_sha256']])
            self.assertEqual(saved_wallet['observed_at'], refusal['account_observed_at'])
        refusal_dir = paper_slot_directory(self.state/'paper_entry_refusals', peer, signal)
        invalid = refusal_dir/('a'*64+'.json')
        invalid.write_bytes(b'{}')
        invalid_originals = read_closed_round(self.f.state_root, **closed_pins, include_originals=True)
        self.assertEqual(json.loads(invalid_originals['originals']['peer_refusals'])['state'], 'INCOMPLETE')
        self.assertEqual(invalid_originals['round_execution'], result['round_execution'])
        invalid.unlink()
        original_receipt = json.loads(next(iter(peer_observations['receipts'].values())))
        for corrupt in (arm.P.S.canonical(dict(original_receipt, signal_at=0)), b'[' * 3500 + b']' * 3500):
            with self.subTest(malformed=corrupt[:48]):
                invalid = refusal_dir/(arm.P.S.digest(corrupt)+'.json')
                invalid.write_bytes(corrupt)
                try:
                    rejected = read_closed_round(self.f.state_root, **closed_pins, include_originals=True)
                    self.assertEqual(json.loads(rejected['originals']['peer_refusals'])['state'], 'INCOMPLETE')
                    self.assertEqual(rejected['round_execution'], result['round_execution'])
                finally:
                    invalid.unlink()
        foreign_wallet = json.loads(next(iter(peer_observations['wallets'].values())))
        foreign_wallet.pop('source_sha256')
        foreign_wallet['account_scope'] = ['TEST','binance','different-paper-account']
        foreign_pin = arm.P.S.digest(foreign_wallet)
        foreign = self.state/'paper_wallet_before_entry'/(foreign_pin+'.json')
        foreign.write_bytes(arm.P.S.canonical(dict(foreign_wallet, source_sha256=foreign_pin)))
        forged_receipt = dict(original_receipt, refusal=dict(original_receipt['refusal'],
            account_source_sha256=foreign_pin, account_observed_at=foreign_wallet['observed_at']))
        corrupt = arm.P.S.canonical(forged_receipt)
        invalid = refusal_dir/(arm.P.S.digest(corrupt)+'.json')
        invalid.write_bytes(corrupt)
        try:
            rejected = read_closed_round(self.f.state_root, **closed_pins, include_originals=True)
            self.assertEqual(json.loads(rejected['originals']['peer_refusals']),
                             {'state':'INCOMPLETE', 'reason':'nr_paper_outcome_peer_refusal_wallet_pin'})
            self.assertEqual(rejected['round_execution'], result['round_execution'])
        finally:
            invalid.unlink()
            foreign.unlink()
        start = Barrier(2, timeout=10)
        def first_retain():
            start.wait()
            return get_ident(), retain_closed_round(self.f.state_root, **closed_pins)
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(first_retain) for _ in range(2)]
            (thread_a, locator), (thread_b, other) = [call.result(timeout=20) for call in calls]
        self.assertNotEqual(thread_a, thread_b)
        self.assertEqual(locator, other)
        self.assertEqual(locator, retain_closed_round(self.f.state_root, **closed_pins))
        self.assertEqual(locator['source_sha256'],result['source_sha256'])
        saved = {k:locator[k] for k in ('run_id','package_sha256','plan_sha256','source_sha256','archive_sha256')}
        originals = round_with_originals['originals']
        self.assertEqual(originals['permit'].encode(), grant_bytes)
        self.assertEqual(originals['plan'].encode(), plan_path.read_bytes())
        self.assertEqual(originals['control'].encode(), self.control.read_bytes())
        for k,file in [('public_config','public_config.json'),('staged','staged.json')]:
            self.assertEqual(originals[k].encode(),(self.state.parent/'input'/file).read_bytes())
        self.assertEqual(originals['wallet'].encode(),
            (self.state/'paper_wallet_before_entry'/(position['source_sha256']+'.json')).read_bytes())
        self.assertEqual(json.loads(originals['settlement']),intent['receipt'])
        self.assertEqual(json.loads(originals['intent']),intent['body'])
        archive_raw = archive_path.read_bytes()
        self.assertEqual(arm.P.S.digest(archive_raw),saved['archive_sha256'])
        def history(**changes):
            return read_retained_round(self.f.state_root, **dict(saved, **changes))
        self.assertEqual(history(), round_with_originals)
        def slot(**changes):
            query = dict(run_id=self.f.run_id, package_sha256=self.f.digest,
                         public_config_sha256=closed_pins['public_config_sha256'],
                         pair=self.pair, signal_at=signal, owner=os.getuid())
            return read_retained_paper_slot(self.f.state_root, **dict(query, **changes))
        self.assertEqual(slot(), round_with_originals)
        self.assertIsNone(slot(pair=self.f.pairs[1]))
        self.assertIsNone(slot(signal_at=stamp(datetime.fromisoformat(signal)+timedelta(minutes=1))))
        with self.assertRaisesRegex(ValueError, 'slot_binding'):
            slot(public_config_sha256='b'*64)
        with self.assertRaisesRegex(ValueError, 'nr_paper_slot_owner'):
            slot(owner=os.getuid()+1)
        duplicate = paper_slot_directory(archive_path.parent, self.pair, signal)/('a'*64+'.json')
        duplicate.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'slot_ambiguous'):
            slot()
        duplicate.unlink()
        for field in saved:
            with self.subTest(wrong_archive_pin=field), self.assertRaises((ValueError,FileNotFoundError)):
                history(**{field:self.f.run_id+'-other' if field=='run_id' else 'b'*64})
        self.assertEqual((result['state'],result['plan_sha256']),('CLOSED',plan_path.stem))
        self.assertEqual(result['event']['entry_order_id'],trade.orders[0].order_id)
        self.assertEqual(result['event']['exit_order_id'],trade.orders[1].order_id)
        self.assertEqual(result['round_execution']['entry_request_evidence']['status'],'AVAILABLE')
        self.assertEqual(result['settlement'],intent['receipt'])
        self.assertEqual(result['permit_sha256'],arm.P.S.digest(grant_bytes))
        self.assertNotEqual(self.worker.account.permit.read_bytes(),grant_bytes)
        self.assertEqual([item['phase'] for item in phases], ['REQUESTED','ARMED','CREATE_ATTEMPTED','ORDER_RETURNED'])
        with closing(sqlite3.connect(self.guard.db.as_uri()+'?mode=ro',uri=True)) as db:
            bindings = list(db.execute('SELECT pair,order_id,signal_at,kind,at FROM order_bindings ORDER BY rowid'))
        self.assertEqual(result['source_sha256'],arm.P.S.digest(
            native_bytes(result['source'])))
        alias = self.f.state_root.with_name('paper-alias')
        alias.symlink_to(self.f.state_root,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'state_root'):
            read(root=alias)
        with self.assertRaisesRegex(ValueError,'source_pin'):
            read(control_sha256=open_control_sha)
        with self.assertRaisesRegex(ValueError,'registered_plan'):
            read(run_id=self.f.run_id+'-other')
        original, = result['source']['snapshot']['entry_request_originals']
        self.assertEqual(original['body_sha256'],phases[-1]['body_sha256'])
        wallet = json.loads((self.state/'paper_wallet_before_entry'/(position['source_sha256']+'.json')).read_bytes())
        public = json.loads((self.state.parent/'input/public_config.json').read_bytes())
        late_consume = trade.orders[0].order_date_utc + timedelta(milliseconds=20)
        self.assertLess(late_consume, datetime.fromisoformat(json.loads(grant_bytes)['valid_until']))
        # Advance the actual account registry and replace its control using the original Root observer.
        self.poll()
        next_control_sha = arm.P.S.file_hash(self.control)
        self.assertNotEqual(next_control_sha,closed_pins['control_sha256'])
        with self.assertRaisesRegex(ValueError,'archive_capture_conflict'):
            retain_closed_round(self.f.state_root, **pins())
        self.assertEqual(retain_closed_round(self.f.state_root, **closed_pins), locator)
        self.assertEqual(archive_path.read_bytes(), archive_raw)
        self.assertEqual(slot(), round_with_originals)
        with closing(sqlite3.connect(self.gate.path.as_uri()+'?mode=ro',uri=True)) as db:
            current = json.loads(db.execute('SELECT body FROM account_gate_scope WHERE scope=?',(self.gate.scope,)).fetchone()[0])
        self.assertNotEqual(current['observation']['source_sha256'],result['source']['control']['account_gate']['source_sha256'])
        with self.assertRaisesRegex(ValueError,'source_pin'):
            read_closed_round(self.f.state_root, **closed_pins)
        self.assertEqual(history(), round_with_originals)
        # Damage each SQLite source independently, restoring its genuine bytes between worker cases.
        with closing(sqlite3.connect(self.guard.db)) as journal, closing(sqlite3.connect(':memory:')) as pristine:
            journal.backup(pristine)
            for statement, values, expected in [
                    ('DELETE FROM order_bindings WHERE kind=?', ('ENTRY',), 'returned_plan'),
                    ('DELETE FROM order_bindings WHERE kind=?', ('EXIT',), 'order_binding'),
                    ('DELETE FROM account_native_requests WHERE client_id=?', (client,), 'returned_plan'),
                    ('DELETE FROM account_native_paper_permits WHERE client_id=?', (client,), 'permit_missing'),
                    ('UPDATE account_native_paper_permits SET permit_sha256=? WHERE client_id=?', ('a'*64,client), 'permit_digest'),
                    ('UPDATE account_native_paper_permits SET consumed_at=? WHERE client_id=?', (stamp(self.now),client), 'permit_identity'),
                    ('UPDATE account_native_paper_permits SET consumed_at=? WHERE client_id=?', (stamp(late_consume),client), 'permit_order_chronology'),
                    ('UPDATE account_native_requests SET phase=? WHERE client_id=?', ('UNKNOWN',client), 'unsettled_request')]:
                with self.subTest(worker_mutation=statement, expected=expected), journal:
                    journal.execute(statement,values)
                    journal.commit()
                    with self.assertRaisesRegex(ValueError,expected):
                        read()
                pristine.backup(journal)
        with closing(sqlite3.connect(self.gate.path)) as db, closing(sqlite3.connect(':memory:')) as pristine:
            db.backup(pristine)
            with db:
                db.execute("UPDATE account_gate_intents SET receipt=json_set(receipt,'$.source_sha256',?) WHERE intent_id=?",
                           ('a'*64,client))
            with self.assertRaisesRegex(ValueError,'settlement'):
                read()
            pristine.backup(db)
        with closing(sqlite3.connect(self.f.db)) as db, db:
            db.execute('UPDATE trades SET fee_close_cost=NULL WHERE id=?',(trade.id,))
        with self.assertRaisesRegex(ValueError,'feedback_original_snapshot_binding'):
            read()
        self.assertEqual(history(),round_with_originals)
        changed = bytearray(archive_raw)
        changed[len(changed)//2] ^= 1
        archive_path.write_bytes(changed)
        with self.assertRaises(ValueError):
            history()
        print('NR_PAPER_RETAIN '+json.dumps(dict(locator=saved, first_threads=[thread_a,thread_b],
            first_control=closed_pins['control_sha256'], next_control=next_control_sha,
            archive_utf8=archive_raw.decode('utf-8')),sort_keys=True),flush=True)
        print('NR_PAPER_OUTCOME '+json.dumps(dict(outcome=result, phases=phases, order_bindings=bindings,
            worker_returned=dict(phases[-1],body=original['body']), wallet=wallet, public=public,
            grant=json.loads(grant_bytes), grant_sha256=arm.P.S.digest(grant_bytes),
            plan=json.loads(plan_path.read_bytes()),control_sha256=closed_pins['control_sha256']),
            sort_keys=True),flush=True)
