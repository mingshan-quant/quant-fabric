"""Each field the account gate checks on a live target ADD, one at a time.

Before it asks the live check for a proof, the gate compares the signed target
with the request, the held trade, the plan and the order. Only two of those
comparisons ran in a test (the amount and the order plan). Here each one is
changed alone on an otherwise valid ADD: the result must be the named refusal
LIVE_TARGET_ADD_INVALID, and the live check must not be asked. The edges that
must still pass (a limit order at the target price, an amount below or equal to
what is left, a matching order plan, a target valid one second longer) are
reserved. Synthetic SQLite only; no key, network or order.
"""
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_live_target_add_gate as fixture
from executor.account_gate_v1 import encoded, stamp


class AddFields(fixture.LiveTargetAddGate):
    # Only the shared fixture's helpers are wanted here, not its own tests.
    locals().update({n: None for n in dir(fixture.LiveTargetAddGate) if n.startswith('test')})

    def check(self, c, record, body, observation, now):
        self.calls.append(now)
        return dict(self.proof, target_order=body['position_plan']['live_target_order'])

    def changed(self, client, change):
        body = self.intent(client, 'ADD')
        plan = body['position_plan']
        target = plan['live_target_order']
        change(body, plan, target, target['target_trade'])
        return body

    def refused(self, client, change):
        result = self.add_gate.reserve_intent(self.changed(client, change))
        self.assertEqual(result.get('reason'), 'LIVE_TARGET_ADD_INVALID', result)
        self.assertEqual(self.calls, [])

    def reserved(self, client, change):
        result = self.add_gate.reserve_intent(self.changed(client, change))
        self.assertEqual(result.get('state'), 'RESERVED', result)
        self.assertEqual(len(self.calls), 1)

    def test_target_that_names_another_request_is_invalid(self):
        later = stamp(self.now - timedelta(seconds=1))
        cases = {
            'run': lambda b, p, t, tr: t.update(run_id='live-' + '9' * 32),
            'package': lambda b, p, t, tr: t.update(writer_package_sha256='9' * 64),
            'pair': lambda b, p, t, tr: t.update(pair='BTC/USDT:USDT'),
            'client order': lambda b, p, t, tr: t.update(client_order_id='qf-other'),
            'signal time': lambda b, p, t, tr: t.update(signal_at=later),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-req{n}', change)

    def test_target_digests_and_expiry_are_checked(self):
        cases = {
            'revision short': lambda b, p, t, tr: t.update(revision_sha256='e' * 63),
            'revision upper': lambda b, p, t, tr: t.update(revision_sha256='E' * 64),
            'decision long': lambda b, p, t, tr: t.update(decision_sha256='f' * 65),
            'decision missing': lambda b, p, t, tr: t.pop('decision_sha256'),
            'expires now': lambda b, p, t, tr: t.update(valid_until=stamp(self.now)),
            'expired': lambda b, p, t, tr: t.update(valid_until=stamp(self.now - timedelta(seconds=1))),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-dig{n}', change)

    def test_target_and_held_trade_ids_must_be_the_same_positive_int(self):
        cases = {
            'target id bool': lambda b, p, t, tr: t.update(trade_id=True),
            'target id zero': lambda b, p, t, tr: (t.update(trade_id=0), tr.update(id=0)),
            'target id negative': lambda b, p, t, tr: (t.update(trade_id=-7), tr.update(id=-7)),
            'target id text': lambda b, p, t, tr: t.update(trade_id='7'),
            'trade id text': lambda b, p, t, tr: tr.update(id='7'),
            'trade id other': lambda b, p, t, tr: tr.update(id=8),
            'trade missing': lambda b, p, t, tr: t.update(target_trade=None),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-id{n}', change)

    def test_held_trade_must_be_this_strategy_pair_exchange_and_side(self):
        cases = {
            'pair': lambda b, p, t, tr: tr.update(pair='BTC/USDT:USDT'),
            'strategy': lambda b, p, t, tr: tr.update(strategy='Other'),
            'exchange': lambda b, p, t, tr: tr.update(exchange='okx'),
            'short': lambda b, p, t, tr: tr.update(is_short=True),
            'short as zero': lambda b, p, t, tr: tr.update(is_short=0),
            'entry order leading zero': lambda b, p, t, tr: tr.update(entry_order_id='0101'),
            'entry order dry run': lambda b, p, t, tr: tr.update(entry_order_id='dry_run_101'),
            'entry order number': lambda b, p, t, tr: tr.update(entry_order_id=101),
            'trade leverage': lambda b, p, t, tr: tr.update(leverage='3'),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-trade{n}', change)

    def test_target_side_leverage_and_flags_must_match_an_add_to_the_holding(self):
        def plan_short(b, p, t, tr):
            # A short plan that is valid by itself, so only the side disagrees.
            p.update(side='short', stop_price='2100', liquidation_price='3000')
        cases = {
            'target leverage': lambda b, p, t, tr: t.update(leverage='3'),
            'target side': lambda b, p, t, tr: t.update(side='sell'),
            'plan side': plan_short,
            'reduce only': lambda b, p, t, tr: t.update(reduce_only=True),
            'reduce only zero': lambda b, p, t, tr: t.update(reduce_only=0),
            'reduce only missing': lambda b, p, t, tr: t.update(reduce_only=None),
            'nothing held': lambda b, p, t, tr: t.update(position_quantity='0'),
            'in flight': lambda b, p, t, tr: t.update(in_flight_quantity='0.001'),
            'leverage as number': lambda b, p, t, tr: t.update(leverage=2),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-side{n}', change)

    def test_amount_and_price_must_fit_what_is_left_and_the_notional(self):
        def over(b, p, t, tr):
            # 0.007 is more than the 0.006 left, with notional and margin kept consistent.
            b.update(notional='14')
            p.update(notional='14', margin='7')
            t.update(amount='0.007')

        def smaller_target(b, p, t, tr):
            t.update(target_quantity='0.012')

        def price(b, p, t, tr):
            t.update(rate='2001')
            p.update(price='2001')

        cases = {
            'over what is left': over,
            'target lowered': smaller_target,
            'zero amount': lambda b, p, t, tr: t.update(amount='0'),
            'zero rate': lambda b, p, t, tr: t.update(rate='0'),
            'rate breaks notional': price,
            'plan price': lambda b, p, t, tr: p.update(price='2001'),
            'amount as number': lambda b, p, t, tr: t.update(amount=0.006),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-amt{n}', change)

    def test_order_type_and_limit_price_are_bound(self):
        cases = {
            'stop order': lambda b, p, t, tr: t.update(order_type='stop'),
            'market with limit': lambda b, p, t, tr: t.update(limit_price='2000'),
            'limit without price': lambda b, p, t, tr: t.update(order_type='limit'),
            'limit off price': lambda b, p, t, tr: t.update(order_type='limit', limit_price='2001'),
        }
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                self.refused(f'qf-type{n}', change)

    def test_order_plan_must_repeat_amount_price_and_type(self):
        # The gate already requires amount x price to equal the notional, so a
        # plan that differs in amount also differs in price; the matching plan
        # below is the case that pins each comparison to its own field.
        good = dict(amount='0.006', price='2000', notional='12', fee_rate='0.01', ordertype='market')
        for n, change in enumerate((dict(amount='0.005', price='2400'), dict(amount='0.0048', price='2500'),
                                    dict(ordertype='limit'))):
            with self.subTest(**change):
                self.refused(f'qf-op{n}', lambda b, p, t, tr: b.update(order_plan=dict(good, **change)))

    def test_matching_order_plan_is_reserved(self):
        good = dict(amount='0.006', price='2000', notional='12', fee_rate='0.01', ordertype='market')
        self.reserved('qf-op-ok', lambda b, p, t, tr: b.update(order_plan=good))

    def test_limit_order_at_the_target_price_is_reserved(self):
        self.reserved('qf-limit', lambda b, p, t, tr: t.update(order_type='limit', limit_price='2000'))

    def test_amount_below_what_is_left_is_reserved(self):
        def below(b, p, t, tr):
            b.update(notional='10')
            p.update(notional='10', margin='5')
            t.update(amount='0.005')
        self.reserved('qf-below', below)

    def test_amount_equal_to_what_is_left_is_reserved(self):
        self.reserved('qf-equal', lambda b, p, t, tr: None)

    def test_target_valid_one_second_longer_is_reserved(self):
        self.reserved('qf-valid', lambda b, p, t, tr: t.update(valid_until=stamp(self.now + timedelta(seconds=1))))

    def test_scope_other_than_strategy_entry_is_invalid(self):
        record = dict(self.record, account_gate_scope={'entry_mode': 'MANUAL'})
        with closing(sqlite3.connect(self.path)) as c, c:
            c.execute('UPDATE runs SET record=? WHERE run_id=?', (encoded(record), fixture.RUN))
        self.refused('qf-scope', lambda b, p, t, tr: None)


if __name__ == '__main__':
    import unittest
    unittest.main()
