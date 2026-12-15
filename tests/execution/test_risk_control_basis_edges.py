"""Edges of the entry control that the risk-basis tests left open.

A mutation sweep of freqtrade_supervisor.risk_control and EntryGuard.allow,
run with the risk-basis tests and the existing guard, ledger and window tests
together, found these lines changed without any failure: which open trades
count toward equity, the leverage and quote-age bounds, the LIVE control's
entry window, and every freshness, identity, retirement, paper-process,
entry-source and signed-target check the guard makes before the loss limits.
Synthetic ledgers and control files only; no engine, account or order.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from executor import account_native_client as A, freqtrade_bootstrap as B, freqtrade_supervisor as S
from executor.position_policy import dynamic_policy

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
PAIR = 'BNB/USDT:USDT'


def z(moment):
    return moment.isoformat().replace('+00:00', 'Z')


def binding(**changes):
    body = dict(package_sha256='1' * 64, run_id='one', mode='DRYRUN', expires_at='2026-12-02T00:00:00Z',
                leverage_max=3, pairs=[PAIR])
    body.update(changes)
    return body


def quote(mark='110', age=0):
    return {PAIR: dict(mark=mark, observed_at=z(NOW - timedelta(seconds=age)))}


def open_trade(**changes):
    body = dict(id=7, pair=PAIR, is_open=True, leverage=1, is_short=False, amount='1', open_rate='100',
                fee_open='0.001', fee_close='0.001', funding_fees='-0.5', realized_profit='0')
    body.update(changes)
    return body


def fill(side='buy', filled='1', is_open=False, trade=7):
    return dict(ft_trade_id=trade, ft_order_side=side, filled=filled, ft_is_open=is_open)


def snap(trades, orders, positions=None):
    out = dict(trades=trades, orders=orders, snapshot_sha256='2' * 64)
    if positions is not None:
        out['filled_positions'] = positions
    return out


def equity(snapshot, quotes=None, **changes):
    return Decimal(S.risk_control(snapshot, quote() if quotes is None else quotes, binding(**changes), None, now=NOW)['equity'])


# 500 + (110 - 100) - 100 * 0.001 - 110 * 0.001 - 0.5
OPEN_LONG = Decimal('509.29')


class OwnedPositions(unittest.TestCase):
    def test_only_a_filled_entry_order_of_the_trade_makes_it_count(self):
        self.assertEqual(equity(snap([open_trade()], [fill()])), OPEN_LONG)
        for label, orders in (('no order', []), ('other trade', [fill(trade=8)]),
                              ('exit side', [fill('sell')]), ('nothing filled', [fill(filled='0')])):
            with self.subTest(label):
                self.assertEqual(equity(snap([open_trade()], orders)), Decimal('500'))

    def test_a_short_counts_its_sell_fill_and_gains_as_the_mark_falls(self):
        short = open_trade(is_short=True)
        # 500 + (100 - 90) - 0.1 - 0.09 - 0.5
        self.assertEqual(equity(snap([short], [fill('sell')]), quote('90')), Decimal('509.31'))
        self.assertEqual(equity(snap([short], [fill('buy')]), quote('90')), Decimal('500'))

    def test_an_open_filled_order_without_its_position_is_refused(self):
        with self.assertRaisesRegex(S.ContractError, 'native_filled_position_mismatch'):
            equity(snap([open_trade()], [fill(is_open=True)], positions={}))
        for orders in ([fill(), fill(is_open=True, filled='0')], [fill(), fill(is_open=True, trade=8)]):
            with self.subTest(orders=orders):
                self.assertEqual(equity(snap([open_trade()], orders, positions={})), OPEN_LONG)

    def test_a_partly_filled_position_uses_its_own_cashflows(self):
        position = dict(amount='1', open_rate='100', pending_filled=True, realized_gross='2',
                        entry_value='200', exit_value='100')
        got = equity(snap([open_trade(amount='9', open_rate='1')], [fill(is_open=True)], {'7': position}))
        # 500 + 10 + 2 - 200 * 0.001 - (100 + 110) * 0.001 - 0.5
        self.assertEqual(got, Decimal('511.09'))
        settled = dict(position, pending_filled=False)
        self.assertEqual(equity(snap([open_trade(amount='9')], [fill()], {'7': settled})), OPEN_LONG)


class LeverageAndQuotes(unittest.TestCase):
    def test_leverage_must_be_at_least_one_and_within_the_bound(self):
        closed = dict(id=1, pair=PAIR, is_open=False, close_profit_abs='0')
        for value in ('0.5', '4'):
            with self.subTest(value=value), self.assertRaisesRegex(S.ContractError, 'native_position_leverage'):
                equity(snap([dict(closed, leverage=value)], []))
        self.assertEqual(equity(snap([dict(closed, leverage='3')], [])), Decimal('500'))
        scope = dict(account_policy=dict(dynamic_policy('0.10'), signal_ttl_seconds=30))
        self.assertEqual(equity(snap([dict(closed, leverage='4')], []), account_gate_scope=scope), Decimal('500'))
        with self.assertRaisesRegex(S.ContractError, 'native_position_leverage'):
            equity(snap([dict(closed, leverage='0.5')], []), account_gate_scope=scope)

    def test_a_quote_older_than_twenty_seconds_is_refused(self):
        self.assertEqual(equity(snap([open_trade()], [fill()]), quote(age=20)), OPEN_LONG)
        with self.assertRaisesRegex(S.ContractError, 'independent_market_stale'):
            equity(snap([open_trade()], [fill()]), quote(age=20.001))
        with self.assertRaisesRegex(S.ContractError, 'independent_market_stale'):
            equity(snap([open_trade()], [fill()]), quote(age=-20.001))

    def test_every_bound_pair_needs_a_fresh_quote(self):
        empty = snap([], [])
        self.assertEqual(equity(empty, quote(age=20)), Decimal('500'))
        for quotes in ({}, quote(age=20.001)):
            with self.subTest(quotes=quotes), self.assertRaisesRegex(S.ContractError, 'independent_market_unavailable'):
                equity(empty, quotes)


class LiveWindow(unittest.TestCase):
    def live(self, admission_until):
        body = binding(mode='LIVE', live_entry_admission=dict(valid_until=z(admission_until)))
        return S.risk_control(snap([], []), quote(), body, None, now=NOW)

    def test_the_live_control_never_outlives_the_entry_deadline(self):
        soon = self.live(NOW + timedelta(seconds=5))
        self.assertTrue(soon['live_candidate_entry_eligible'])
        self.assertEqual(soon['valid_until'], z(NOW + timedelta(seconds=5)))
        late = self.live(NOW + timedelta(minutes=5))
        self.assertEqual(late['valid_until'], z(NOW + timedelta(seconds=15)))
        self.assertFalse(late['new_entries_allowed'])

    def test_no_entry_at_or_after_the_deadline(self):
        self.assertFalse(self.live(NOW)['live_candidate_entry_eligible'])
        self.assertEqual(self.live(NOW)['valid_until'], z(NOW + timedelta(seconds=15)))
        self.assertTrue(self.live(NOW + timedelta(microseconds=1))['live_candidate_entry_eligible'])


class GuardChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.binding = binding()

    def control(self, **changes):
        body = dict(package_sha256='1' * 64, run_id='one', observed_at=z(NOW - timedelta(seconds=5)),
                    valid_until=z(NOW + timedelta(seconds=10)), reconciliation='PASS', new_entries_allowed=True,
                    equity='500', day_start_equity='500', peak_equity='500')
        body.update(changes)
        return {k: v for k, v in body.items() if v is not None}

    def allow(self, control, *, binding=None, target=None, **guard):
        path = self.path / 'control.json'
        path.write_text(json.dumps(control))
        gate = B.EntryGuard(binding or self.binding, path, self.path, **guard)
        gate.control_owner = 'owner'
        return gate.allow(now=NOW, target=target)

    def test_identity_freshness_and_reconciliation_are_each_required(self):
        self.assertEqual(self.allow(self.control()), (True, 'PASS'))
        closed = (False, 'entry_control_closed')
        for label, change in (
                ('package', dict(package_sha256='3' * 64)), ('run', dict(run_id='two')),
                ('observed zone', dict(observed_at=z(NOW)[:-1] + '+00:00')),
                ('valid zone', dict(valid_until=z(NOW + timedelta(seconds=10))[:-1] + '+00:00')),
                ('observed ahead', dict(observed_at=z(NOW + timedelta(seconds=1)))),
                ('observed too old', dict(observed_at=z(NOW - timedelta(seconds=20, microseconds=1)))),
                ('valid now', dict(valid_until=z(NOW))), ('not reconciled', dict(reconciliation='WAIT')),
                ('allowed as text', dict(new_entries_allowed='true'))):
            with self.subTest(label):
                self.assertEqual(self.allow(self.control(**change)), closed)
        for label, change in (('observed now', dict(observed_at=z(NOW))),
                              ('observed at 20s', dict(observed_at=z(NOW - timedelta(seconds=20)))),
                              ('valid just after', dict(valid_until=z(NOW + timedelta(microseconds=1))))):
            with self.subTest(label):
                self.assertEqual(self.allow(self.control(**change)), (True, 'PASS'))

    def test_the_binding_expiry_closes_entries(self):
        self.assertEqual(self.allow(self.control(), binding=binding(expires_at=z(NOW))),
                         (False, 'entry_control_closed'))
        self.assertEqual(self.allow(self.control(), binding=binding(expires_at=z(NOW + timedelta(microseconds=1)))),
                         (True, 'PASS'))

    def test_maintenance_and_an_unobserved_paper_process_close_entries(self):
        self.assertEqual(self.allow(self.control(), maintenance=object()),
                         (False, 'native_live_maintenance_entries_closed'))
        self.assertEqual(self.allow(self.control(paper_process='p1'), paper_process='p2'),
                         (False, 'paper_process_unobserved'))
        self.assertEqual(self.allow(self.control(), paper_process='p2'), (False, 'paper_process_unobserved'))
        self.assertEqual(self.allow(self.control(paper_process='p2'), paper_process='p2'), (True, 'PASS'))
        self.assertEqual(self.allow(self.control(paper_process='p1')), (True, 'PASS'))

    def test_a_due_signed_retirement_closes_live_entries_only(self):
        live = binding(mode='LIVE')
        due = self.control(live_retirement=dict(execute_at=z(NOW)))
        self.assertEqual(self.allow(due, binding=live), (False, 'signed_retirement_close_only'))
        later = self.control(live_retirement=dict(execute_at=z(NOW + timedelta(microseconds=1))))
        self.assertEqual(self.allow(later, binding=live), (True, 'PASS'))
        self.assertEqual(self.allow(due), (True, 'PASS'))

    def test_the_live_admission_shortens_the_entry_life_only_in_live(self):
        admission = dict(valid_until=z(NOW))
        self.assertEqual(self.allow(self.control(), binding=binding(mode='LIVE', live_entry_admission=admission)),
                         (False, 'entry_control_closed'))
        self.assertEqual(self.allow(self.control(), binding=binding(live_entry_admission=admission)), (True, 'PASS'))
        later = dict(valid_until=z(NOW + timedelta(microseconds=1)))
        self.assertEqual(self.allow(self.control(), binding=binding(mode='LIVE', live_entry_admission=later)),
                         (True, 'PASS'))

    def source(self, **changes):
        body = dict(entry_authority_version=1, writer_run_id='one', selected_at=z(NOW),
                    expires_at=z(NOW + timedelta(seconds=30)))
        body.update(changes)
        return body

    def test_a_dryrun_entry_source_must_match_the_account_gate_and_bounds_the_life(self):
        def with_source(source, gate_source=None):
            return self.control(entry_authority=source, account_gate=dict(entry_source=gate_source or source))

        self.assertEqual(self.allow(with_source(self.source())), (True, 'PASS'))
        changed = (False, 'entry_control_source_changed')
        for label, source in (('version', self.source(entry_authority_version=2)),
                              ('writer', self.source(writer_run_id='two')),
                              ('selected ahead', self.source(selected_at=z(NOW + timedelta(microseconds=1))))):
            with self.subTest(label):
                self.assertEqual(self.allow(with_source(source)), changed)
        self.assertEqual(self.allow(with_source(self.source(), self.source(writer_run_id='x'))), changed)
        self.assertEqual(self.allow(with_source(self.source()), binding=binding(mode='LIVE')), changed)
        self.assertEqual(self.allow(with_source(self.source(expires_at=z(NOW)))), (False, 'entry_control_closed'))

    def test_a_signed_target_must_be_the_published_one_and_bounds_the_life(self):
        target = dict(pair=PAIR, valid_until=z(NOW + timedelta(seconds=5)))
        signed = dict(live_target_order=target, live_rule_execution='SIGNED_NET_TARGET_V1')
        far = mock.patch.object(A, 'net_entry_deadline', return_value=NOW + timedelta(hours=1))
        with far:
            self.assertEqual(self.allow(self.control(**signed), target=target), (True, 'PASS'))
            for label, control in (
                    ('other target', self.control(**dict(signed, live_target_order=dict(target, pair='X')))),
                    ('other rule', self.control(**dict(signed, live_rule_execution='OTHER')))):
                with self.subTest(label):
                    self.assertEqual(self.allow(control, target=target), (False, 'entry_control_closed'))
            due = dict(target, valid_until=z(NOW))
            self.assertEqual(self.allow(self.control(**dict(signed, live_target_order=due)), target=due),
                             (False, 'entry_control_closed'))
        with mock.patch.object(A, 'net_entry_deadline', return_value=NOW):
            self.assertEqual(self.allow(self.control(**signed), target=target), (False, 'entry_control_closed'))


if __name__ == '__main__':
    unittest.main()
