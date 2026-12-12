"""One real paper writer, two independently signed packages. No live account."""
import fcntl
import inspect
import io
import json
import os
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path
import platform
import sqlite3
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from freqtrade.enums import ExitCheckTuple, ExitType
from freqtrade.resolvers import StrategyResolver
from freqtrade.persistence import PairLocks, Trade, init_db
from freqtrade.plugins.protectionmanager import ProtectionManager
from executor import freqtrade_native_supervisor as supervisor, native_test_rotation as rotation
from executor.account_native_ordinary import OrdinaryAccount
from executor.account_native_root import NativeAccountRoot, ordinary_slot
from executor.daily_probe_ctl import Blocked
from executor.feedback_v1 import retain_entry_request_originals
from producer.contract_v1 import ContractError, canonical
from producer.package_v1 import build
from tests import test_multicoin_official_ft10 as sdk


@unittest.skipUnless(platform.machine() in ('arm64','aarch64','x86_64','amd64'),
                     'Requires the ARM ordinary SDK bridge or the bound official amd64 SDK.')
class HeldEntry(unittest.TestCase):
    def setUp(self):
        f=self.f=sdk.OfficialMultiCoin('test_eth_open_then_sol_and_no_duplicate_stack_or_overspend')
        self.assertIn(sdk.freqtrade.__version__, ('2026.10', '2026.11'))
        f.engine_version = sdk.freqtrade.__version__
        # Register first: if f.setUp() fails after patching, its patches must still be undone,
        # or they leak into every later test in the process.
        self.addCleanup(f.doCleanups)
        f.setUp()
        if platform.machine() in ('x86_64', 'amd64'):
            self.assertTrue(f.hooks, 'amd64 must use the native account hooks')
            self.assertEqual(f.record['execution_profile']['engine']['image'],
                             sdk.OFFICIAL_AMD64_IMAGES[f.engine_version])
            for cls, name, original in f.official_hooks:
                if name in ('execute_entry', 'execute_trade_exit', 'create_order'):
                    self.assertIsNot(getattr(cls, name), original)
        f.now = f.now.replace(hour=1, minute=0, second=0)
        f.signal_at = f.now
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return f.now.astimezone(tz) if tz is not None else f.now.replace(tzinfo=None)
        self.enterContext(patch('producer.contract_v1.datetime',Clock))
        self.enterContext(patch('executor.account_native_root.datetime',Clock))
        f.bot._exit_reason_cache={}
        self.enterContext(patch.object(PairLocks,'timeframe',f.bot.strategy.timeframe))
        f.bot.protections=ProtectionManager(f.bot.config,f.bot.strategy.protections)
        source=('from freqtrade.strategy import IStrategy\n\n'+inspect.getsource(sdk.EntryStrategy)).encode()
        sidecar=dict(strategy_name='EntryStrategy',params=dict(roi={'0':.10},stoploss={'stoploss':-.035}),
                     ft_stratparam_v=1,export_time=sdk.stamp(f.now))
        key=Ed25519PrivateKey.generate()
        with patch.object(Ed25519PrivateKey,'generate',return_value=key):
            consumer,a,prepared_input,state=f.prepare_signed_two_coin(source,sidecar)
        config=dict(f.bot.config,strategy=a['strategy_class'],strategy_path=str(prepared_input/'strategies'),
                    user_data_dir=f.root)
        f.bot.strategy=StrategyResolver.load_strategy(config)
        f.bot.strategy.wallets=f.bot.wallets
        f.bot.strategy.dp=f.bot.dataprovider
        self.assertEqual(f.bot.strategy.minimal_roi,{0:.1})
        self.assertEqual(f.bot.strategy.stoploss,-.035)
        original_params=(f.root/'signed-source/params.json').read_bytes()
        def signed(version, changed=False, minutes=35):
            src=f.root/'signed-source'
            if changed:
                changed_params=json.loads(original_params)
                changed_params['params']['stoploss']['stoploss']=-.07
                (src/'params.json').write_text(json.dumps(changed_params,sort_keys=True))
            else:
                (src/'params.json').write_bytes(original_params)
            archive=build(src,dict(schema_version=1,producer_id=a['producer_id'],package_version=version,
                    test=True,strategy_class=a['strategy_class'],generated_at=sdk.stamp(f.now),
                    expires_at=sdk.stamp(f.now+timedelta(minutes=minutes))),key)
            receipt=consumer.intake.package(archive)
            self.assertEqual(receipt['status'],'VERIFIED')
            return consumer.prepare(receipt['manifest_sha256'],now=f.now,
                                    native_profile=f.root/'signed-native-profile.json')
        self.b=signed('renewal-identical',minutes=self.renewal_minutes())
        self.changed=signed('changed-stop',True,minutes=self.renewal_minutes())
        self.signed=signed
        f.consumer,f.record,f.state=consumer,a,state
        f.control=state.parent/'control'
        f.control.mkdir()
        f.guard=sdk.boot.EntryGuard(a,f.control/'entry_gate.json',state)
        f.lock=f.enterContext(open(state/'worker.lock','a'))
        fcntl.flock(f.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.reopen()
        with consumer.connect() as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(a['package_sha256'],))
        f.last=None
        f.poll()
        self.assertFalse(f.enter(sdk.ETH));f.poll()
        self.assertTrue(f.enter(sdk.ETH));f.poll()
        self.original=self.journal(sdk.ETH)
        (prepared_input/'qf_runtime_bootstrap.py').write_bytes(Path(sdk.boot.__file__).read_bytes())
        (prepared_input/'qf_runtime_bootstrap.py').chmod(0o444)

    def renewal_minutes(self):
        return 120 if 'expired_writer' in self._testMethodName else 35

    def reopen(self):
        f=self.f
        Trade.session.remove()
        init_db('sqlite:///'+str(f.state/'trades.dryrun.sqlite'))
        f.ordinary=OrdinaryAccount(f.record,f.guard,f.lock,control_owner=os.getuid(),clock=lambda:f.now)
        f.peer=NativeAccountRoot(f.consumer,f.record,worker_uid=os.getuid(),clock=lambda:f.now)
        if f.hooks:
            f.rebind_official_hooks()

    def journal(self,pair):
        f=self.f
        with sqlite3.connect(f.guard.db) as c:
            row=c.execute("SELECT client_id,phase,order_id,body FROM account_native_requests "
                          "WHERE json_extract(body,'$.pair')=?",(pair,)).fetchone()
        with f.peer.gate.tx() as c:
            root=f.peer.gate._row(c,row[0])
        return row,root

    def select(self):
        f=self.f
        with self.assertRaisesRegex(ContractError,'held_TEST_entry_recipe_changed'):
            f.peer.select_equivalent_entry(self.changed)
        # Exit right after Root commits, before the worker sees any published control.
        script = """
import json, os, sys
from pathlib import Path
from datetime import datetime
from executor.freqtrade_consumer import Consumer
from executor.intake_v1 import Intake
from executor.account_native_root import NativeAccountRoot
root=Path(sys.argv[1]); consumer=Consumer(Intake(root/'signed-intake'),root/'signed-consumer')
with consumer.connect() as db:
    records=[json.loads(db.execute('SELECT record FROM runs WHERE digest=?',(package,)).fetchone()[0]) for package in sys.argv[2:4]]
account=NativeAccountRoot(consumer, records[0], worker_uid=os.getuid(),clock=lambda:datetime.fromisoformat(sys.argv[4]))
account.select_equivalent_entry(records[1])
os._exit(47)
"""
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(f.root),
                               f.record['package_sha256'], self.b['package_sha256'], f.now.isoformat()],
                              capture_output=True,text=True)
        self.assertEqual(proc.returncode,47,proc.stderr)
        choice=f.peer.gate.snapshot()['account']['entry_source']
        self.assertEqual((choice['writer_run_id'],choice['run_id'],choice['package_sha256']),
                         (f.record['run_id'],self.b['run_id'],self.b['package_sha256']))
        self.reopen()
        self.assertEqual(f.peer.gate.snapshot()['account']['entry_source'],choice)
        self.assertEqual(f.peer.select_equivalent_entry(self.b),choice)
        f.poll();f.signal_at=f.now
        self.assertEqual(f.peer.gate.snapshot()['account']['entry_source'],choice)
        return choice

    def advance_writer_past_expiry(self,*,legacy=False):
        f=self.f
        def poll_after_expiry():
            f.now+=timedelta(seconds=1)
            snap=sdk.collect_native(f.state,f.record)
            def controller(s,q,r,p):return sdk.risk_control(s,q,r,p,now=f.now)
            view=f.peer.expired_writer_control(controller,snap,f.quotes(f.record['pairs']),f.last)
            f.last=view
            account=f.peer.update(snap,view,f.quotes)
            sdk.atomic(f.control/'entry_gate.json',dict(view,account_gate=account),mode=0o444)
        f.poll=poll_after_expiry
        f.now+=timedelta(minutes=61);f.signal_at=f.now;f.poll()
        self.assertFalse(f.guard.allow(now=f.now)[0])
        self.assertIsNone(self.journal(sdk.ETH)[1]['body'].get('entry_source'))
        bare=f.ordinary.account.expected('qf-old-expired',sdk.stamp(f.now),sdk.SOL)
        refusal=f.peer.gate.reserve_intent(bare)
        self.assertEqual((refusal['state'],refusal['reason']),
                         ('REJECTED','ENTRY_SOURCE_NOT_SELECTED' if legacy else 'RUN_BINDING_OR_EXPIRY_CHANGED'))

    def test_expired_writer_uses_only_B_for_new_SOL_and_A_for_old_ETH_exit(self):
        self.advance_writer_past_expiry()
        f=self.f
        choice=self.select()
        self.assertGreater(datetime.fromisoformat(choice['expires_at'].replace('Z','+00:00')),f.now)
        self.assertFalse(f.enter(sdk.SOL));f.poll();self.assertTrue(f.enter(sdk.SOL));f.poll()
        local, authorization=self.journal(sdk.SOL)
        self.assertEqual(authorization['body']['entry_source'],choice)
        self.assertEqual(authorization['order_id'],local[2])
        self.assertEqual(f.last['entry_authority'],choice)
        # A naked request by A is still refused after B is authorized.
        bare=f.ordinary.account.expected('qf-expired-with-B',sdk.stamp(f.now),sdk.SOL)
        self.assertEqual(f.peer.gate.reserve_intent(bare)['reason'],'ENTRY_SOURCE_NOT_SELECTED')
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])
        old=next(t for t in Trade.get_open_trades() if t.pair==sdk.ETH)
        rate=float(old.open_rate)*1.15
        roi=next(reason for reason in f.bot.strategy.should_exit(old,rate,f.now,enter=False,exit_=False)
                 if reason.exit_type==ExitType.ROI)
        self.assertTrue(f.bot.execute_trade_exit(old,rate,roi))
        self.assertEqual([t.pair for t in Trade.get_open_trades()],[sdk.SOL])
        print(json.dumps(dict(expiry_handoff='B_source_A_manages',writer=f.record['run_id'],
            writer_expires=f.record['expires_at'], authority=choice,
            observed=f.last['observed_at'], source_on_control=f.last['entry_authority'],
            unscoped_entry_reason=f.peer.gate.reserve_intent(bare)['reason'],
            entry_order_known=bool(local[2]),logical_source_in_journal=authorization['body']['entry_source'],
            original_exit=old.exit_reason, original_eth_closed=not old.is_open,
            remaining=[t.pair for t in Trade.get_open_trades()]),sort_keys=True),flush=True)

    def test_expired_writer_pre_upgrade_selection_never_acquires_new_authority(self):
        f=self.f; choice=self.select()
        legacy={k:v for k,v in choice.items() if k!='entry_authority_version'}
        with f.peer.gate.tx() as c:
            state=f.peer.gate._state(c);state['entry_source']=legacy;f.peer.gate._save(c,state)
        self.advance_writer_past_expiry(legacy=True)
        self.assertFalse(f.enter(sdk.SOL))
        self.assertNotIn('entry_authority',f.last)
        body=f.ordinary.account.expected('qf-original-binding',sdk.stamp(f.now),sdk.SOL)
        self.assertEqual(f.peer.gate.reserve_intent(dict(body,entry_source=legacy))['reason'],'RUN_BINDING_OR_EXPIRY_CHANGED')
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_expired_writer_reconciles_B_partial_and_reduces_original_ETH(self):
        self.advance_writer_past_expiry()
        self.test_partial_B_order_is_bound_before_return_and_A_keeps_its_exit()

    def test_expired_writer_unknown_B_does_not_resubmit(self):
        self.advance_writer_past_expiry()
        self.test_unknown_return_after_B_selection_never_reissues()

    def test_expired_writer_cannot_use_B_after_effective_risk_close_or_B_expiry(self):
        f=self.f; self.advance_writer_past_expiry(); choice=self.select()
        self.assertEqual(f.last['entry_authority'],choice)
        self.assertTrue(f.guard.allow(now=f.now)[0])
        gate=f.control/'entry_gate.json'
        closed=dict(json.loads(gate.read_bytes()),new_entries_allowed=False,capacity_blocker='TEST_capacity')
        sdk.atomic(gate,closed,mode=0o444)
        self.assertFalse(f.enter(sdk.SOL))
        f.poll()
        f.now=datetime.fromisoformat(choice['expires_at'].replace('Z','+00:00'))
        f.signal_at=f.now;f.poll()
        self.assertNotIn('entry_authority',f.last)
        self.assertFalse(f.enter(sdk.SOL))
        body=f.ordinary.account.expected('qf-expired-both',sdk.stamp(f.now),sdk.SOL)
        self.assertEqual(f.peer.gate.reserve_intent(dict(body,entry_source=choice))['reason'],'ENTRY_SOURCE_CHANGED_OR_EXPIRED')
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_B_permit_requires_its_current_entry_source_before_A_expires(self):
        f=self.f
        self.assertLess(f.now,datetime.fromisoformat(f.record['expires_at'].replace('Z','+00:00')))
        self.assert_permit_matches_selected_source()

    def test_expired_writer_B_permit_requires_both_source_projections(self):
        self.advance_writer_past_expiry()
        self.assert_permit_matches_selected_source()

    def assert_permit_matches_selected_source(self):
        f=self.f;choice=self.select()
        self.assertFalse(f.enter(sdk.SOL));f.poll()
        local,root=self.journal(sdk.SOL)
        body=json.loads(local[3])
        self.assertEqual(body['entry_source'],choice)
        self.assertEqual(root['state'],'SUBMITTING')
        account=f.ordinary.account
        gate=f.control/'entry_gate.json'
        projection=json.loads(gate.read_bytes())
        self.assertEqual(account._permit(body)['state'],'AUTHORIZED')
        with f.ordinary.tx() as connection:
            self.assertTrue(account.predispatch(connection,client_id=local[0],slot=body['signal_at'],
                pair=sdk.SOL,notional=body['notional'],fee_rate=body.get('fee_rate'),
                order_plan=body.get('order_plan'),entry_source=choice))
        armed,_=self.journal(sdk.SOL)
        self.assertEqual(armed[1],'ARMED')
        plan=body.get('order_plan',{'amount':body['notional'],'price':'1','ordertype':'market'})
        request=dict(pair=sdk.SOL,side='buy',amount=plan['amount'],rate=plan['price'],
                     ordertype=plan['ordertype'],leverage=body['leverage'],initial_order=True)
        changed=dict(choice,package_sha256=self.changed['package_sha256'])
        variants=[
            dict(projection,entry_authority=changed),
            dict(projection,account_gate=dict(projection['account_gate'],entry_source=changed)),
            dict(projection,account_gate={key:value for key,value in projection['account_gate'].items()
                                         if key!='entry_source'}),
        ]
        if 'entry_authority' in projection:
            variants.append({key:value for key,value in projection.items() if key!='entry_authority'})
        for variant in variants:
            with self.subTest(projection=variant.get('entry_authority')):
                sdk.atomic(gate,variant,mode=0o444)
                with self.assertRaisesRegex(Blocked,'account_entry_source_not_current'):
                    account.before_create(local[0],request)
                self.assertEqual(self.journal(sdk.SOL)[0],armed)
        sdk.atomic(gate,projection,mode=0o444)
        self.assertEqual(account._permit(body)['state'],'AUTHORIZED')
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_partial_B_order_is_bound_before_return_and_A_keeps_its_exit(self):
        f=self.f;choice=self.select()
        self.use_resting_limit()
        self.assertFalse(f.enter(sdk.SOL))
        with sqlite3.connect(f.guard.db) as c:
            before=c.execute("SELECT body,phase FROM account_native_requests "
                             "WHERE json_extract(body,'$.pair')=?",(sdk.SOL,)).fetchone()
        self.assertEqual(before[1],'REQUESTED')
        self.assertEqual(json.loads(before[0])['entry_source'],choice)
        f.poll()
        local,root=self.journal(sdk.SOL)
        self.assertEqual((root['state'],root['body']['run_id'],root['body']['entry_source']),
                         ('SUBMITTING',f.record['run_id'],choice))
        self.assert_A_is_sole_writer()
        fill=.04
        order_id=self.fill_open_SOL_order(fill)
        f.poll();self.reopen();f.exchange._dry_run_open_orders.clear()
        self.assertEqual(f.exchange.fetch_dry_run_order(order_id)['filled'],fill)
        f.poll()
        after,root=self.journal(sdk.SOL)
        self.assertEqual(after[2:],(order_id,before[0]))
        self.assertEqual(root['body']['entry_source'],choice)
        snap=sdk.collect_native(f.state,f.record)
        evidence=retain_entry_request_originals(f.state,f.record,snap)
        origins={r['pair']:json.loads(r['body']).get('entry_source') for r in evidence['entry_request_originals']}
        self.assertEqual(origins,{sdk.ETH:None,sdk.SOL:choice})
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])
        old=next(t for t in Trade.get_open_trades() if t.pair==sdk.ETH)
        old_id=old.id
        rate=float(old.open_rate)*1.15
        exits=f.bot.strategy.should_exit(old,rate,f.now+timedelta(minutes=2),enter=False,exit_=False)
        roi=next(reason for reason in exits if reason.exit_type==ExitType.ROI)
        self.assertTrue(f.bot.execute_trade_exit(old,rate,roi))
        self.assertFalse(Trade.session.get(Trade,old_id).is_open)
        self.assertEqual([t.pair for t in Trade.get_open_trades()],[sdk.SOL])
        self.assert_A_is_sole_writer()
        self.assertFalse(f.enter(sdk.SOL))
        print(json.dumps(dict(TEST_entry_handoff='partial_then_old_exit', writer_A=f.record['run_id'],
            writer_expires=f.record['expires_at'],observed=f.last['observed_at'],
            entry_B=choice['run_id'], package_B=choice['package_sha256'], root_body=root['body']['entry_source'],
            root_state=root['state'], old_exit=Trade.session.get(Trade,old_id).exit_reason,
            new_fill_recovered=f.exchange.fetch_dry_run_order(order_id)['filled'],
            open_pairs=[t.pair for t in Trade.get_open_trades()],
            same_order_id=(after[2]==order_id), worker_phase=after[1]),sort_keys=True),flush=True)

    def test_original_rotation_selects_signed_identical_B_while_A_remains_open(self):
        f=self.f
        # Drive three closed rounds with the SDK while A's original ETH stays open.
        for _ in range(3):
            f.now+=timedelta(minutes=2);f.signal_at=f.now;f.poll()
            self.assertFalse(f.enter(sdk.SOL));f.poll();self.assertTrue(f.enter(sdk.SOL))
            t=next(t for t in Trade.get_open_trades() if t.pair==sdk.SOL)
            self.assertTrue(f.bot.execute_trade_exit(t,float(t.open_rate)*1.01,ExitCheckTuple(ExitType.ROI)))
            f.poll()
        snap=sdk.collect_native(f.state,f.record)
        self.assertEqual(snap['completed_rounds'],3)
        self.assertEqual([t['pair'] for t in snap['trades'] if t['is_open']],[sdk.ETH])
        self.assert_normal_rotation(snap)

    def test_expired_writer_is_selected_by_existing_rotation_with_no_prior_close(self):
        f=self.f; self.advance_writer_past_expiry()
        snap=sdk.collect_native(f.state,f.record)
        self.assertEqual(snap['completed_rounds'],0)
        self.assert_normal_rotation(snap)
        self.assertTrue(f.guard.allow(now=f.now)[0])

    @contextmanager
    def rotation_driver(self):
        f=self.f
        config=f.root/'selected.json';config.write_text(json.dumps({'selected_package_sha256':f.record['package_sha256']}))
        (f.consumer.directory/'single_bot.lock').touch()
        rotation.save(f.control/'native_rotation_clock.json',dict(run_id=f.record['run_id'],started_at=sdk.stamp(f.now)))
        profile=f.root/'ordinary-test-profile.json'
        profile.write_bytes((f.root/'signed-native-profile.json').read_bytes());profile.chmod(0o444)
        native=SimpleNamespace(consumer=f.consumer,limits=SimpleNamespace(uid=os.getuid()))
        symbols=[dict(symbol=p.split('/')[0]+'USDT',status='TRADING') for p in f.record['pairs']]
        def exchange_info(*args,**kwargs):return io.BytesIO(json.dumps(dict(symbols=symbols)).encode())
        with (patch.object(supervisor,'CONFIG',config),
              patch.object(rotation,'__file__',str(f.root/'executor/rotation.py')),
              patch.object(rotation.urllib.request,'urlopen',side_effect=exchange_info)):
            def consider(control,snapshot):
                return rotation.consider(native,f.record,dict(control=control,native_snapshot=snapshot),now=f.now)
            yield consider
        self.assertEqual(json.loads(config.read_bytes())['selected_package_sha256'],f.record['package_sha256'])

    def assert_normal_rotation(self,snap):
        f=self.f
        with self.rotation_driver() as consider:
            for _ in range(2):
                control=json.loads((f.control/'entry_gate.json').read_bytes())
                self.assertIsNone(consider(control,snap))
                f.now+=timedelta(seconds=6);f.poll()
        choice=f.peer.gate.snapshot()['account'].get('entry_source')
        self.assertIsNotNone(choice)
        self.assertEqual(choice['package_sha256'],self.b['package_sha256'])
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_expired_writer_rotates_expired_B_to_C_once_while_A_manages_ETH(self):
        f=self.f
        self.advance_writer_past_expiry()
        before_B=json.loads((f.control/'entry_gate.json').read_bytes())
        b=self.select()
        c=self.signed('serial-C',minutes=120)
        with self.assertRaisesRegex(ContractError,'held_TEST_source_already_selected'):
            f.peer.select_equivalent_entry(c,expected_previous=b)
        f.now=datetime.fromisoformat(b['expires_at']);f.signal_at=f.now;f.poll()
        stale=f.ordinary.account.expected('qf-expired-b',sdk.stamp(f.now),sdk.SOL)
        self.assertEqual(f.peer.gate.reserve_intent(dict(stale,entry_source=b))['reason'],'ENTRY_SOURCE_CHANGED_OR_EXPIRED')
        with self.rotation_driver() as consider:
            snapshot=sdk.collect_native(f.state,f.record)
            self.assertIsNone(consider(before_B,snapshot))
            self.assertEqual(f.peer.gate.snapshot()['account']['entry_source'],b)
            f.now+=timedelta(seconds=6);f.poll()
            control=json.loads((f.control/'entry_gate.json').read_bytes())
            self.assertEqual(control['account_gate']['entry_source'],b)
            self.assertIsNone(consider(control,sdk.collect_native(f.state,f.record)))
        selected=f.peer.gate.snapshot()['account']['entry_source']
        self.assertEqual((selected['package_sha256'],selected['writer_run_id']),(c['package_sha256'],f.record['run_id']))
        self.reopen()
        self.assertEqual(f.peer.select_equivalent_entry(c,expected_previous=b),selected)
        other=self.signed('serial-D',minutes=120)
        with self.assertRaisesRegex(ContractError,'held_TEST_selection_changed'):
            f.peer.select_equivalent_entry(other,expected_previous=b)
        with f.peer.gate.tx() as db:
            rows=db.execute('SELECT previous_choice,next_choice FROM held_test_entry_handoffs WHERE scope=? AND writer_run_id=?',
                            (f.peer.gate.scope,f.record['run_id'])).fetchall()
        self.assertEqual([(json.loads(old),json.loads(new)) for old,new in rows],[(b,selected)])
        f.poll();f.signal_at=f.now
        old=f.ordinary.account.expected('qf-superseded-b',sdk.stamp(f.now),sdk.SOL)
        self.assertEqual(f.peer.gate.reserve_intent(dict(old,entry_source=b))['reason'],'ENTRY_SOURCE_NOT_SELECTED')
        self.assertFalse(f.enter(sdk.SOL));f.poll();self.assertTrue(f.enter(sdk.SOL));f.poll()
        self.assertEqual(self.journal(sdk.SOL)[1]['body']['entry_source'],selected)
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])
        eth=next(t for t in Trade.get_open_trades() if t.pair==sdk.ETH)
        rate=float(eth.open_rate)*1.15
        exit_check=next(r for r in f.bot.strategy.should_exit(eth,rate,f.now,enter=False,exit_=False)
                        if r.exit_type==ExitType.ROI)
        self.assertTrue(f.bot.execute_trade_exit(eth,rate,exit_check))
        self.assertEqual([t.pair for t in Trade.get_open_trades()],[sdk.SOL])

    def test_expired_writer_competing_successors_commit_one_handoff(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        f=self.f;self.advance_writer_past_expiry();b=self.select()
        candidates=[self.signed(name,minutes=120) for name in ('serial-C','serial-D')]
        f.now=datetime.fromisoformat(b['expires_at']);f.poll()
        self.assertEqual([t.pair for t in Trade.get_open_trades()],[sdk.ETH])
        barrier=Barrier(2)
        def compete(package):
            root=NativeAccountRoot(f.consumer,f.record,worker_uid=os.getuid(),clock=lambda:f.now)
            barrier.wait(timeout=5)
            try:
                return root.select_equivalent_entry(package,expected_previous=b)
            except ContractError as error:
                self.assertEqual(str(error),'held_TEST_selection_changed')
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            decisions=list(pool.map(compete,candidates))
        self.assertEqual(decisions.count(None),1)
        winner=next(choice for choice in decisions if choice is not None)
        self.reopen()
        self.assertEqual(f.peer.gate.snapshot()['account']['entry_source'],winner)
        with f.peer.gate.tx() as db:
            rows=db.execute('SELECT previous_choice,next_choice FROM held_test_entry_handoffs WHERE scope=? AND writer_run_id=?',
                            (f.peer.gate.scope,f.record['run_id'])).fetchall()
        self.assertEqual([(json.loads(old),json.loads(new)) for old,new in rows],[(b,winner)])
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def assert_A_is_sole_writer(self):
        f=self.f
        with f.consumer.connect() as c:
            with self.assertRaisesRegex(ContractError,'single_bot_slot_occupied'):
                ordinary_slot(f.consumer,f.consumer._authoritative(self.b),c)
        self.assertFalse((f.consumer.directory/self.b['package_sha256']/'state/trades.dryrun.sqlite').exists())

    def use_resting_limit(self):
        f=self.f
        f.bot.strategy.order_types={**f.bot.strategy.order_types,'entry':'limit'}
        f.exchange.fetch_l2_order_book=lambda pair,limit:{'bids':[[f.rates[pair]*.99,1000.]],
                                                        'asks':[[f.rates[pair]*1.05,1000.]]}

    def fill_open_SOL_order(self,fill):
        f=self.f
        self.assertTrue(f.enter(sdk.SOL))
        item=next(t for t in Trade.get_open_trades() if t.pair==sdk.SOL)
        order_id=item.orders[0].order_id
        order=f.exchange.fetch_dry_run_order(order_id)
        self.assertEqual(order['status'],'open')
        order.update(filled=fill,remaining=order['amount']-fill,cost=fill*order['price'])
        f.exchange.add_dry_order_fee(sdk.SOL,order,'maker')
        f.bot.update_trade_state(item,order_id,action_order=dict(order),send_msg=False)
        return order_id

    def assert_unresolved_B_blocks_C(self,b):
        f=self.f
        c=self.signed('serial-C',minutes=120)
        f.now=datetime.fromisoformat(b['expires_at']);f.signal_at=f.now;f.poll()
        local,root=self.journal(sdk.SOL)
        self.assertEqual(root['body']['entry_source'],b)
        with self.rotation_driver() as consider:
            self.assertIsNone(consider(json.loads((f.control/'entry_gate.json').read_bytes()),
                                       sdk.collect_native(f.state,f.record)))
        with self.assertRaisesRegex(ContractError,'held_TEST_(unresolved_or_flat|current_observation_required)'):
            f.peer.select_equivalent_entry(c,expected_previous=b)
        self.assertEqual(f.peer.gate.snapshot()['account']['entry_source'],b)
        self.assertEqual(self.journal(sdk.SOL)[0],local)
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_expired_writer_partial_B_blocks_C(self):
        f=self.f;self.advance_writer_past_expiry();b=self.select()
        self.use_resting_limit()
        self.assertFalse(f.enter(sdk.SOL));f.poll()
        order_id=self.fill_open_SOL_order(.04);f.poll()
        self.assertTrue(f.exchange.fetch_dry_run_order(order_id)['remaining']>0)
        self.assert_unresolved_B_blocks_C(b)

    def test_expired_writer_unknown_B_blocks_C(self):
        f=self.f;self.advance_writer_past_expiry();b=self.select()
        self.lose_SOL_return()
        self.assertEqual(self.journal(sdk.SOL)[0][1:3],('UNKNOWN',None))
        self.assert_unresolved_B_blocks_C(b)

    def test_expired_writer_new_native_exit_requires_current_observation_before_C(self):
        f=self.f;self.advance_writer_past_expiry();b=self.select()
        c=self.signed('serial-C',minutes=120)
        self.assertFalse(f.enter(sdk.SOL));f.poll();self.assertTrue(f.enter(sdk.SOL));f.poll()
        f.now=datetime.fromisoformat(b['expires_at']);f.signal_at=f.now;f.poll()
        previous=json.loads((f.control/'entry_gate.json').read_bytes())
        before=sdk.collect_native(f.state,f.record)
        sol=next(t for t in Trade.get_open_trades() if t.pair==sdk.SOL)
        self.assertTrue(f.bot.execute_trade_exit(sol,float(sol.open_rate)*1.15,ExitCheckTuple(ExitType.ROI)))
        after=sdk.collect_native(f.state,f.record)
        self.assertNotEqual(before['snapshot_sha256'],after['snapshot_sha256'])
        self.assertEqual([t.pair for t in Trade.get_open_trades()],[sdk.ETH])
        with self.rotation_driver() as consider:
            self.assertIsNone(consider(previous,before))
            self.assertEqual(f.peer.gate.snapshot()['account']['entry_source'],b)
            f.now+=timedelta(seconds=6);f.poll()
            self.assertIsNone(consider(json.loads((f.control/'entry_gate.json').read_bytes()),after))
        self.assertEqual(f.peer.gate.snapshot()['account']['entry_source']['package_sha256'],c['package_sha256'])

    def test_forged_or_absent_source_does_not_receive_B_permit(self):
        f=self.f;choice=self.select()
        for key,marker in (('forged',dict(choice,package_sha256=self.changed['package_sha256'])),('absent',None)):
            body=f.ordinary.account.expected('qf-'+key,sdk.stamp(f.now),sdk.SOL)
            if marker is not None:body['entry_source']=marker
            result=f.peer.gate.reserve_intent(body)
            self.assertEqual((result['state'],result['reason']),('REJECTED','ENTRY_SOURCE_NOT_SELECTED'))
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_root_upgrade_cannot_attach_to_an_earlier_worker_build(self):
        from executor import account_native_root
        f=self.f
        release=f.root/'next-release';release.mkdir()
        for name in ('account_native_ordinary.py','account_native_client.py'):
            src=Path(account_native_root.__file__).with_name(name)
            (release/name).write_bytes(src.read_bytes()+b'\n# example revised worker build\n')
        with patch.object(account_native_root,'__file__',str(release/'account_native_root.py')):
            with self.assertRaisesRegex(ContractError,'held_TEST_writer_support_changed'):
                f.peer.select_equivalent_entry(self.b)
        self.assertNotIn('entry_source',f.peer.gate.snapshot()['account'])
        self.assertEqual(self.journal(sdk.ETH)[0],self.original[0])

    def test_bad_original_signature_after_prepare_cannot_select(self):
        f=self.f; digest=self.b['package_sha256']
        with f.consumer.intake.connect() as c:
            archive=c.execute('SELECT archive FROM packages WHERE digest=?',(digest,)).fetchone()[0]
            buf=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(archive)) as src, zipfile.ZipFile(buf,'w') as dst:
                for info in src.infolist():
                    b=src.read(info)
                    if info.filename=='manifest.json':
                        manifest=canonical(dict(json.loads(b),signature='00'*64));b=manifest
                    dst.writestr(info,b)
            c.execute('UPDATE packages SET archive=?,manifest=? WHERE digest=?',(buf.getvalue(),manifest,digest))
        with self.assertRaisesRegex(ContractError,'signature_invalid'):
            f.peer.select_equivalent_entry(self.b)
        self.assertNotIn('entry_source',f.peer.gate.snapshot()['account'])

    def test_old_request_prevents_selection_and_is_never_relabelled(self):
        f=self.f
        self.assertFalse(f.enter(sdk.SOL))
        with self.assertRaisesRegex(ContractError,'held_TEST_unresolved_or_flat'):
            f.peer.select_equivalent_entry(self.b)
        f.poll();self.assertTrue(f.enter(sdk.SOL));f.poll()
        self.assertNotIn('entry_source',self.journal(sdk.SOL)[1]['body'])

    def test_expired_B_independently_refuses_new_request_before_A_expiry(self):
        f=self.f;choice=self.select()
        f.now+=timedelta(minutes=36)
        self.assertLess(f.now,datetime.fromisoformat(f.record['expires_at'].replace('Z','+00:00')))
        body=f.ordinary.account.expected('qf-later',sdk.stamp(f.now),sdk.SOL)
        result=f.peer.gate.reserve_intent(dict(body,entry_source=choice))
        self.assertEqual((result['state'],result['reason']),('REJECTED','ENTRY_SOURCE_CHANGED_OR_EXPIRED'))

    def test_unknown_return_after_B_selection_never_reissues(self):
        f=self.f;choice=self.select()
        self.lose_SOL_return()
        self.reopen()
        local,root=self.journal(sdk.SOL)
        self.assertEqual((local[1],local[2],root['body']['entry_source']),('UNKNOWN',None,choice))
        with patch.object(f.exchange, 'create_dry_run_order',
                          wraps=f.exchange.create_dry_run_order) as submission:
            self.assertFalse(f.enter(sdk.SOL))
        submission.assert_not_called()
        self.assertEqual(self.journal(sdk.SOL)[0],local)
        self.assertEqual([t.pair for t in Trade.get_open_trades()],[sdk.ETH])
        self.assert_A_is_sole_writer()
        print(json.dumps(dict(TEST_entry_handoff='unknown',logical_entry=root['body']['entry_source']['run_id'],
            writer_expires=f.record['expires_at'],observed=f.last['observed_at'],
            writer=f.record['run_id'], local_phase=local[1],root_state=root['state'],
            returned_order=local[2],native_open_pairs=[t.pair for t in Trade.get_open_trades()],
            original_key_reused=self.journal(sdk.SOL)[0][0]==local[0]),sort_keys=True),flush=True)

    def lose_SOL_return(self):
        f=self.f
        self.assertFalse(f.enter(sdk.SOL));f.poll()
        if f.hooks:
            # Preserve the real hooks and fail only at the SDK's dry order call.
            with patch.object(f.exchange, 'create_dry_run_order',
                              side_effect=TimeoutError('isolated_lost_return')), self.assertRaises(TimeoutError):
                f.enter(sdk.SOL)
            return
        def lost(*args,**kwargs):
            # before_create has already committed; mark that original request unknown.
            f.ordinary.unknown(f.guard.context.get()['client_id'])
            raise TimeoutError('isolated_lost_return')
        with patch.object(f.bot,'execute_entry',side_effect=lost),self.assertRaises(TimeoutError):
            f.enter(sdk.SOL)
