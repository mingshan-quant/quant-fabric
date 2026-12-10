"""The 20% drawdown stop measures trading loss, not the owner's own transfers.

12-09: the futures wallet went 771.1 -> 500 -> 1000 USDT with zero fills and the
stop latched. These tests pin that a withdrawal or deposit moves the peak, a
real trading loss still latches at the same line, and the one-off repair
refuses to clear a latch that is still a real 20% drawdown after netting.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sqlite3
import unittest

from executor.account_gate_v1 import FLOW_LATE_MS, AccountGate, GateError, stamp
from executor.live_account_v1 import FLOW_SETTLE_MS, LiveAccountRoot
from executor.live_venue_v1 import ReadError
from executor.position_policy import dynamic_policy

SOURCE = 'c' * 64
VERSION = 'd' * 40
T0 = datetime(2026, 12, 7, 8, tzinfo=timezone.utc)


def ms(t):
    return int(t.timestamp() * 1000)


def flow(tran, t, amount, kind='TRANSFER', asset='USDT'):
    return {'tranId': tran, 'time': ms(t), 'incomeType': kind, 'income': amount, 'asset': asset}


class Fixture(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.now = T0
        self.gate = AccountGate(self.path, environment='LIVE', exchange='binance', account_id='fixture',
                                policy=dynamic_policy(), clock=lambda: self.now)

    def observe(self, equity, flows=(), *, at=None):
        self.now = at or self.now
        return self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, observed_at=stamp(self.now),
            equity=equity, position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance=equity, reflected_client_order_ids=[]),
            flows={'records': list(flows), 'through_ms': ms(self.now) - FLOW_SETTLE_MS})

    def settled(self, equity, flows=(), *, at):
        """A trigger only closes new entries; it latches once the ledger is 10 minutes past it."""
        first = self.observe(equity, flows, at=at)
        if first['drawdown_pending']:
            self.assertFalse(first['drawdown_halt'])
        return self.observe(equity, flows, at=at + timedelta(minutes=11))

    def latched_by_old_code(self, final='1000'):
        # Before this change the withdrawal was not netted: 500 <= 771.1*0.8 latched.
        self.observe('771.1')
        with self.gate.tx() as c:
            c.execute('DELETE FROM account_gate_flow_cursor')
        self.now = T0 + timedelta(days=1)
        self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, observed_at=stamp(self.now),
            equity='500', position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance='500', reflected_client_order_ids=[]))
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        state = self.observe(final, at=T0 + timedelta(days=3))  # deployed: first cycle starts the cursor
        self.assertTrue(state['drawdown_halt'])
        return [flow(9, T0 + timedelta(hours=20), '-271.1'), flow(10, T0 + timedelta(days=2), '500')]


class DrawdownExternalFlows(Fixture):
    def test_withdrawal_moves_peak_and_does_not_latch(self):
        self.observe('771.1')
        out = flow(1, T0 + timedelta(hours=20), '-271.1')
        state = self.observe('500', [out], at=T0 + timedelta(days=1))
        self.assertFalse(state['drawdown_halt'])
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), 500)
        state = self.observe('1000', [out, flow(2, T0 + timedelta(days=2), '500')], at=T0 + timedelta(days=2, hours=1))
        self.assertFalse(state['drawdown_halt'])
        self.assertEqual(Decimal(state['peak_equity']).quantize(Decimal('0.01')), 1000)

    def test_real_trading_loss_still_latches_at_twenty_percent(self):
        self.observe('771.1')
        self.assertFalse(self.settled('617', at=T0 + timedelta(hours=1))['drawdown_halt'])
        self.assertTrue(self.settled('616.88', at=T0 + timedelta(hours=2))['drawdown_halt'])
        deposit = flow(3, T0 + timedelta(hours=3), '5000')
        self.assertTrue(self.observe('5616.88', [deposit], at=T0 + timedelta(hours=4))['drawdown_halt'])

    def test_main_acceptance_cases_from_1155(self):
        # Peak 1000, at 900, 800 out -> 100: unit NAV still 10% down, no latch.
        self.observe('1000')
        self.observe('900', at=T0 + timedelta(minutes=1))
        state = self.settled('100', [flow(30, T0 + timedelta(minutes=1, seconds=20), '-800')],
                             at=T0 + timedelta(minutes=2))
        self.assertFalse(state['drawdown_halt'])

    def test_main_acceptance_deposit_then_loss_latches(self):
        # Peak 1000, at 810, 990 in, then a real 30 loss: unit NAV 20.35% down, latches.
        self.observe('1000')
        self.observe('810', at=T0 + timedelta(hours=1))
        self.observe('1800', [flow(31, T0 + timedelta(hours=1, seconds=20), '990')], at=T0 + timedelta(hours=1, minutes=1))
        self.assertTrue(self.settled('1770', at=T0 + timedelta(hours=2))['drawdown_halt'])

    def test_late_transfer_record_clears_the_trigger_instead_of_latching(self):
        self.observe('1000')
        trigger = self.observe('500', at=T0 + timedelta(minutes=1))  # record not visible yet
        self.assertEqual((trigger['drawdown_pending'], trigger['drawdown_halt']), (True, False))
        late = [flow(18, T0 + timedelta(seconds=30), '-500')]  # time is before the cursor
        state = self.observe('500', late, at=T0 + timedelta(minutes=3))
        self.assertEqual((state['drawdown_pending'], state['drawdown_halt']), (False, False))
        self.assertEqual(Decimal(state['peak_equity']), 500)

    def test_deposit_raises_peak_so_later_loss_is_measured_on_it(self):
        self.observe('500')
        self.observe('1000', [flow(4, T0 + timedelta(minutes=30), '500')], at=T0 + timedelta(hours=1))
        self.assertFalse(self.settled('801', at=T0 + timedelta(hours=2))['drawdown_halt'])
        self.assertTrue(self.settled('800', at=T0 + timedelta(hours=3))['drawdown_halt'])

    def test_same_transfer_is_netted_once_and_trading_income_is_ignored(self):
        self.observe('800')
        out = flow(5, T0 + timedelta(minutes=10), '-100')
        pnl = flow(6, T0 + timedelta(minutes=10), '-50', kind='REALIZED_PNL')
        self.observe('650', [out, pnl], at=T0 + timedelta(hours=1))  # 750 or 800 before; after a gap take the larger
        state = self.observe('650', [out, pnl], at=T0 + timedelta(hours=2))
        self.assertEqual(Decimal(state['peak_equity']), 700)
        self.assertFalse(state['drawdown_halt'])

    def test_withdrawal_mid_drawdown_keeps_the_percentage(self):
        self.observe('1000')
        self.observe('900', at=T0 + timedelta(hours=1))
        state = self.observe('450', [flow(12, T0 + timedelta(hours=2), '-450')], at=T0 + timedelta(hours=3))
        self.assertEqual(Decimal(state['peak_equity']), 500)  # still 10% down, not 18%
        self.assertFalse(state['drawdown_halt'])
        self.assertTrue(self.settled('400', at=T0 + timedelta(hours=4))['drawdown_halt'])

    def test_deposit_then_withdrawal_does_not_latch(self):
        self.observe('500')
        self.observe('1500', [flow(13, T0 + timedelta(minutes=5), '1000')], at=T0 + timedelta(hours=1))
        state = self.observe('300', [flow(14, T0 + timedelta(hours=2), '-1200')], at=T0 + timedelta(hours=3))
        self.assertFalse(state['drawdown_halt'])
        self.assertEqual(Decimal(state['peak_equity']), 300)

    def test_withdrawal_then_loss_in_one_cycle_still_latches(self):
        self.observe('1000')
        state = self.settled('390', [flow(15, T0 + timedelta(seconds=10), '-500')], at=T0 + timedelta(seconds=30))
        self.assertEqual(Decimal(state['peak_equity']), 500)
        self.assertTrue(state['drawdown_halt'])  # 22% trading loss

    def test_deposit_then_loss_in_one_cycle_is_not_doubled(self):
        self.observe('1000')
        state = self.observe('1700', [flow(16, T0 + timedelta(seconds=10), '1000')], at=T0 + timedelta(seconds=30))
        self.assertEqual(Decimal(state['peak_equity']), 2000)
        self.assertFalse(state['drawdown_halt'])  # 15%, not 30%

    def test_latch_survives_a_restart(self):
        self.observe('1000')
        self.assertTrue(self.settled('790', at=T0 + timedelta(hours=1))['drawdown_halt'])
        again = AccountGate(self.path, environment='LIVE', exchange='binance', account_id='fixture',
                            policy=dynamic_policy(), clock=lambda: self.now)
        self.assertTrue(again.snapshot()['account']['drawdown_halt'])

    def test_first_cycle_only_starts_the_cursor(self):
        old = flow(7, T0 - timedelta(days=1), '-271.1')
        self.observe('771.1', [old])
        self.assertEqual(self.gate.flow_cursor(), ms(T0) - FLOW_SETTLE_MS)
        self.assertEqual(self.gate.snapshot()['account']['peak_equity'], '771.1')

    def test_non_usdt_transfer_is_outside_usdt_equity(self):
        self.observe('771.1')
        state = self.observe('771.1', [flow(8, T0 + timedelta(minutes=5), '-1', asset='BNB')], at=T0 + timedelta(hours=1))
        self.assertEqual(Decimal(state['peak_equity']), Decimal('771.1'))

    def test_repair_clears_a_latch_caused_only_by_transfers(self):
        flows = self.latched_by_old_code()
        dry = self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=flows)
        self.assertEqual((dry['cleared'], Decimal(dry['net_external_flow'])), (True, Decimal('228.9')))
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)
        account = self.gate.snapshot()['account']
        self.assertFalse(account['drawdown_halt'])
        self.assertEqual(Decimal(account['peak_equity']), 1000)
        with self.assertRaisesRegex(GateError, 'transfer_repair_no_latch'):
            self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)

    def test_repair_after_withdrawal_only_stays_open(self):
        self.observe('771.1')
        with self.gate.tx() as c:
            c.execute('DELETE FROM account_gate_flow_cursor')
        self.now = T0 + timedelta(days=1)
        self.gate.observe_account(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, observed_at=stamp(self.now),
            equity='500', position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance='500', reflected_client_order_ids=[]))
        self.observe('500', at=T0 + timedelta(days=2))
        out = [flow(17, T0 + timedelta(hours=20), '-271.1')]
        self.assertTrue(self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=out,
                                                          apply=True)['cleared'])
        self.assertFalse(self.observe('500', at=T0 + timedelta(days=2, minutes=1))['drawdown_halt'])

    def test_repair_keeps_a_latch_from_trading(self):
        flows = self.latched_by_old_code()
        loss = flow(11, T0 + timedelta(hours=10), '-1', kind='REALIZED_PNL')
        with self.assertRaisesRegex(GateError, 'transfer_repair_trading_seen'):
            self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=flows + [loss], apply=True)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_repair_keeps_a_latch_when_equity_does_not_add_up(self):
        flows = self.latched_by_old_code(final='900')  # 100 lost somewhere the income list does not show
        result = self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=flows, apply=True)
        self.assertFalse(result['cleared'])
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])


class LiveIncomeRead(unittest.TestCase):
    def read(self, records, *, cursor=ms(T0) - 3600_000, pages=None):
        calls = []

        def read(endpoint, params):
            calls.append((endpoint, params))
            return (pages or {}).get(params['page'], records if params['page'] == 1 else [])
        reader = SimpleNamespace(sources=[], read=read)
        root = SimpleNamespace(gate=SimpleNamespace(flow_cursor=lambda: cursor))
        return LiveAccountRoot._external_flows(root, reader, {'observed_at': stamp(T0)}), calls

    def test_reads_all_income_after_cursor_and_keeps_only_transfers(self):
        out, calls = self.read([flow(1, T0 - timedelta(minutes=5), '-10'),
                                flow(2, T0 - timedelta(minutes=5), '3', kind='FUNDING_FEE')])
        self.assertEqual([r['tranId'] for r in out['records']], [1])
        self.assertEqual(out['through_ms'], ms(T0) - FLOW_SETTLE_MS)
        self.assertEqual(calls[0], ('/fapi/v1/income', {'startTime': ms(T0) - 3600_000 - FLOW_LATE_MS + 1,
            'endTime': ms(T0) + FLOW_SETTLE_MS, 'limit': 1000, 'page': 1}))

    def test_transfer_at_the_balance_time_makes_the_cycle_unknown(self):
        with self.assertRaisesRegex(ReadError, 'live_flow_settling'):
            self.read([flow(1, T0 - timedelta(seconds=2), '-10')])

    def test_non_usdt_or_out_of_window_transfer_is_refused(self):
        self.assertEqual(self.read([flow(1, T0 - timedelta(minutes=5), '-1', asset='BNB')])[0]['records'], [])
        with self.assertRaisesRegex(ReadError, 'live_flow_binding'):
            self.read([flow(1, T0 - timedelta(hours=2), '-1')])

    def test_first_cycle_only_checks_the_settle_window(self):
        out, calls = self.read([flow(1, T0 - timedelta(seconds=8), '500')], cursor=None)
        self.assertEqual(len(out['records']), 1)  # the gate seeds it as already in the balance
        self.assertEqual(calls[0][1]['startTime'], ms(T0) - FLOW_SETTLE_MS - FLOW_LATE_MS + 1)
        with self.assertRaisesRegex(ReadError, 'live_flow_settling'):
            self.read([flow(1, T0 - timedelta(seconds=2), '500')], cursor=None)

    def test_endless_pages_are_refused(self):
        full = [flow(i, T0 - timedelta(minutes=5), '0', kind='COMMISSION') for i in range(1000)]
        with self.assertRaisesRegex(ReadError, 'live_flow_binding'):
            self.read(full, pages={page: full for page in range(1, 30)})


if __name__ == '__main__':
    unittest.main()


class RepairTool(Fixture):
    def run_tool(self, since_venue, records, *extra):
        import json
        from tools.clear_transfer_drawdown import main
        from executor.account_gate_v1 import digest, encoded
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', ('x', 'live-r', 'RUNNING', encoded({'account_gate_scope': dict(
                account_policy=dynamic_policy(), signal_ttl_seconds=dynamic_policy()['signal_ttl_seconds'],
                exchange='binance', account_id='fixture', credentials_file='k', credentials_identity='i')})))
        source = {'venue': since_venue}
        path = self.path.parent / (digest(source) + '.json')
        path.write_text(json.dumps(source))
        reader = SimpleNamespace(read=lambda endpoint, params: records if params['page'] == 1 else [])
        receipt = self.path.parent / 'receipt.json'
        code = main(['--db', str(self.path), '--run-id', 'live-r', '--since-source', str(path),
                     '--receipt', str(receipt), *extra], reader_factory=lambda *a, **k: reader)
        return code, receipt

    def test_tool_clears_on_apply_only(self):
        flows = self.latched_by_old_code()
        venue = {'equity': '771.1', 'position_margin': '0', 'pair_notionals': {}, 'observed_at': stamp(T0)}
        self.assertEqual(self.run_tool(venue, flows)[0], 0)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        code, receipt = self.run_tool(venue, flows, '--apply')
        self.assertEqual(code, 0)
        self.assertTrue(receipt.exists())
        self.assertFalse(self.gate.snapshot()['account']['drawdown_halt'])

    def test_netting_and_observation_commit_together(self):
        from unittest.mock import patch
        self.observe('1000')
        cursor = self.gate.flow_cursor()
        with patch.object(self.gate, '_drawdown_trigger', side_effect=RuntimeError('crash')):
            with self.assertRaisesRegex(RuntimeError, 'crash'):
                self.observe('400', [flow(19, T0 + timedelta(minutes=30), '-500')], at=T0 + timedelta(hours=1))
        self.assertEqual(Decimal(self.gate.snapshot()['account']['peak_equity']), 1000)  # nothing half-applied
        self.assertEqual(self.gate.flow_cursor(), cursor)
        state = self.observe('400', [flow(19, T0 + timedelta(minutes=30), '-500')], at=T0 + timedelta(hours=2))
        self.assertEqual(Decimal(state['peak_equity']), 500)  # applied once, on retry

    def test_repair_refuses_a_latch_from_an_earlier_real_loss(self):
        # Codex counterexample: 30% trading loss latched first, then nothing moved.
        self.observe('1000')
        self.assertTrue(self.settled('700', at=T0 + timedelta(hours=1))['drawdown_halt'])
        self.observe('700', at=T0 + timedelta(hours=3))
        args = dict(since_ms=ms(T0 + timedelta(hours=2)), since_equity='700', since_peak='1000', apply=True)
        with self.assertRaisesRegex(GateError, 'transfer_repair_no_flows'):
            self.gate.clear_transfer_drawdown(records=[], **args)
        out = [flow(20, T0 + timedelta(hours=2, minutes=30), '-100')]
        with self.assertRaisesRegex(GateError, 'transfer_repair_latched_at_start'):
            self.gate.clear_transfer_drawdown(records=out, **args)
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])

    def test_repair_refuses_transfers_that_do_not_explain_the_latch(self):
        flows = self.latched_by_old_code()
        small = [flow(21, T0 + timedelta(hours=20), '-10')]
        with self.assertRaisesRegex(GateError, 'transfer_repair_not_from_transfers'):
            self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='1010', records=small)
        with self.assertRaisesRegex(GateError, 'transfer_repair_observation_moved'):
            self.gate.clear_transfer_drawdown(since_ms=ms(T0), since_equity='771.1', records=flows,
                                              end_source_sha256='0' * 64)

    def test_withdrawal_without_transfer_back_stays_cleared(self):
        # Peak 900 at the source, equity 800 then; 400 out, nothing back. Old code: 400 <= 720.
        flows = self.latched_by_old_code(final='400')
        out = [flow(11, T0 + timedelta(hours=20), '-400')]
        venue = {'equity': '800', 'position_margin': '0', 'pair_notionals': {}, 'observed_at': stamp(T0)}
        code, _ = self.run_tool(venue, out, '--since-peak', '900', '--apply')
        self.assertEqual(code, 0)
        account = self.gate.snapshot()['account']
        self.assertFalse(account['drawdown_halt'])
        self.assertEqual(Decimal(account['peak_equity']), 450)  # 900 x 400 / 800, not max(900, 400)
        self.assertFalse(self.observe('400', at=T0 + timedelta(days=4))['drawdown_halt'])
        self.assertTrue(self.settled('360', at=T0 + timedelta(days=5))['drawdown_halt'])  # 20% of 450

    def test_tool_refuses_a_source_with_an_open_position(self):
        self.latched_by_old_code()
        venue = {'equity': '771.1', 'position_margin': '5', 'pair_notionals': {'ETH/USDT:USDT': '10'},
                 'observed_at': stamp(T0)}
        with self.assertRaisesRegex(SystemExit, 'since_source_not_flat'):
            self.run_tool(venue, [])
