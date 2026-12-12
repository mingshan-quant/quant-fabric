from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from executor.account_gate_v1 import AccountGate, encoded, stamp
from executor.position_policy import dynamic_policy


PAIR = 'ETH/USDT:USDT'
RUN = 'live-' + 'a' * 32
PACKAGE = 'b' * 64
SOURCE = 'c' * 64
VERSION = 'd' * 40


class LiveTargetAddGate(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        self.now = datetime(2026, 12, 4, tzinfo=timezone.utc)
        self.policy = dynamic_policy()
        self.record = dict(run_id=RUN,package_sha256=PACKAGE,strategy_class='Fixture',mode='LIVE',pairs=[PAIR],
            account_gate_scope={'entry_mode':'STRATEGY'},expires_at=stamp(self.now+timedelta(minutes=2)))
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
            c.execute('INSERT INTO runs VALUES (?,?,?,?)',(PACKAGE,RUN,'RUNNING',encoded(self.record)))
        self.calls=[]
        self.add=self.intent('qf-add','ADD')
        self.birth=self.intent('qf-origin','OPEN')
        self.proof=dict(target_order=self.add['position_plan']['live_target_order'],source_sha256=SOURCE,
                        held_quantity='0.007',held_leverage='2',position_intent_ids=['qf-origin'],combined_risk_pass=True)
        self.add_gate=self.gate(self.check)
        self.add_gate.set_live_enabled(True)
        self.observe()
        self.seed_known(self.birth,'101')

    def gate(self,callback=None):
        return AccountGate(self.path,environment='LIVE',exchange='binance',account_id='fixture',policy=self.policy,
                           clock=lambda:self.now,live_target_order_check=callback)

    def check(self,c,record,body,observation,now):
        self.assertTrue(c.in_transaction)
        self.assertEqual(record,self.record)
        self.assertEqual(body['position_plan'],self.add['position_plan'])
        self.assertEqual(observation['observed_at'],stamp(now))
        self.calls.append(now)
        return self.proof

    def intent(self,client,action):
        is_add=action=='ADD'
        trade=dict(id=7,pair=PAIR,is_short=False,open_date=self.now.isoformat(),entry_order_id='101',
                   strategy='Fixture',exchange='binance',leverage='2')
        target=dict(run_id=RUN,writer_package_sha256=PACKAGE,trade_id=7 if is_add else None,
            target_trade=trade if is_add else None,position_quantity='0.007' if is_add else '0',
            target_quantity='0.013',in_flight_quantity='0',client_order_id=client,pair=PAIR,amount='0.006',
            rate='2000',leverage='2',order_type='market',limit_price=None,side='buy',reduce_only=False,
            signal_at=stamp(self.now),valid_until=stamp(self.now+timedelta(seconds=60)),
            revision_sha256='e'*64,decision_sha256='f'*64,action=action)
        position=dict(live_target_order=target,leverage='2',margin='6',notional='12',price='2000',
                      policy=self.policy,side='long',stop_price='1900',liquidation_price='1000')
        return dict(intent_id=client,client_order_id=client,signal_id='sig-'+client,signal_at=stamp(self.now),
            run_id=RUN,package_sha256=PACKAGE,execution_version=VERSION,strategy_id='Fixture',pair=PAIR,
            notional='12',leverage='2',fee_rate='0.01',position_plan=position)

    def observe(self,available='100'):
        self.add_gate.observe_account(dict(environment='LIVE',exchange='binance',account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS',source_sha256=SOURCE,observed_at=stamp(self.now),equity='500',
            position_margin='7',pair_notionals={PAIR:'14'},unknown_orders=0,reconciled=True,execution_version=VERSION,
            available_balance=available,reflected_client_order_ids=['qf-origin']))

    def seed_known(self,body,oid,*,unfilled='0'):
        client=body['intent_id'];gate=self.add_gate
        oid='ETHUSDT:'+oid
        with gate.tx() as c:
            c.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?,?,?,NULL,?,?,?)',
                (gate.scope,client,encoded(body),'ORDER_KNOWN','ORIGINAL',oid,client,body['strategy_id'],body['signal_id']))
        gate.observe_entry(client,dict(source='ORIGINAL_ENTRY_EXPOSURE',source_sha256=SOURCE,intent_id=client,
            order_id=oid,pair=PAIR,observed_at=stamp(self.now),unfilled_notional=unfilled))

    def test_same_trade_admission_checks_all_three_gate_checkpoints(self):
        self.assertEqual(self.gate().reserve_intent(self.add)['state'],'WAIT')
        self.assertEqual(self.add_gate.reserve_intent(self.add)['state'],'RESERVED')
        self.proof['combined_risk_pass']=False
        self.assertFalse(self.add_gate.begin_submit('qf-add')['submit_once'])
        self.proof['combined_risk_pass']=True
        self.assertTrue(self.add_gate.begin_submit('qf-add')['submit_once'])
        self.proof['source_sha256']='1'*64
        self.assertFalse(self.add_gate.revalidate_unconsumed_permit('qf-add')['allowed'])
        self.proof['source_sha256']=SOURCE
        self.assertTrue(self.add_gate.revalidate_unconsumed_permit('qf-add')['allowed'])
        self.assertFalse(self.add_gate.begin_submit('qf-add')['submit_once'])
        self.assertEqual(len(self.calls),5)

    def test_prior_complete_add_is_allowed_but_resting_or_unapproved_leg_blocks(self):
        prior=self.intent('qf-prior','ADD')
        self.seed_known(prior,'102',unfilled='1')
        self.assertEqual(self.add_gate.reserve_intent(self.add)['state'],'WAIT')
        self.proof['position_intent_ids'].append('qf-prior')
        self.assertEqual(self.add_gate.reserve_intent(self.add)['state'],'WAIT')
        self.add_gate.observe_entry('qf-prior',dict(source='ORIGINAL_ENTRY_EXPOSURE',source_sha256=SOURCE,
            intent_id='qf-prior',order_id='ETHUSDT:102',pair=PAIR,observed_at=stamp(self.now),unfilled_notional='0'))
        self.assertEqual(self.add_gate.reserve_intent(self.add)['state'],'RESERVED')

    def test_original_pair_guard_and_owner_switch_still_apply(self):
        ordinary=deepcopy(self.add)
        ordinary['position_plan'].pop('live_target_order')
        self.assertEqual(self.add_gate.reserve_intent(ordinary)['reason'],'SAME_PAIR_ALREADY_OWNED')
        self.add_gate.set_live_enabled(False)
        other=self.intent('qf-other','ADD')
        self.assertEqual(self.add_gate.reserve_intent(other)['reason'],'LIVE_DISABLED')
        self.assertEqual(self.calls,[])

    def test_binding_amount_and_remaining_margin_are_independent_requirements(self):
        wrong=self.intent('qf-wrong','ADD')
        wrong['position_plan']['live_target_order']['amount']='0.009'
        self.assertEqual(self.add_gate.reserve_intent(wrong)['reason'],'LIVE_TARGET_ADD_INVALID')
        self.now+=timedelta(seconds=1)
        self.observe(available='6.11')
        self.add_gate.observe_entry('qf-origin',dict(source='ORIGINAL_ENTRY_EXPOSURE',source_sha256=SOURCE,
            intent_id='qf-origin',order_id='ETHUSDT:101',pair=PAIR,observed_at=stamp(self.now),unfilled_notional='0'))
        self.assertEqual(self.add_gate.reserve_intent(self.add)['reason'],'INSUFFICIENT_AVAILABLE_BALANCE')


if __name__=='__main__':
    unittest.main()
