"""TEST-only hooks that watch Freqtrade's own cancel and model delete.

The cancel hook is installed only off LIVE and only over the known fetch
and cancel prototypes. Inside one dry-run cancel it copies the single
fetch of that order before the cancel can change it, and hands the copy
and the cancel's return to the account; a fetch of another order or a
second fetch is refused, and outside a cancel nothing is captured. The
model delete hook needs the TEST opt-in, the known prototypes and one
install; it watches only an unposted single-order entry of a signed pair
and records the delete of that trade before the delete runs. The entry
side of a cancel is buy except for the Mini paper profile, where it
follows the frozen position side. Synthetic classes only; no exchange,
key or order.
"""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.account_native_client import (MINI_PAPER_PROFILE, cancel_entry_side,
                                            install_cancel_terminal_hooks,
                                            install_model_delete_terminal_hooks)
from executor.daily_probe_ctl import Blocked

PAIR, OTHER = 'ETH/USDT:USDT', 'BNB/USDT:USDT'
TEST_BINDING = dict(mode='DRYRUN', pairs=[PAIR])
LIVE_BINDING = dict(mode='LIVE', pairs=[PAIR], account_gate_scope=dict(environment='LIVE', live_enabled=True))


def order(**kw):
    return dict(dict(id='9001', symbol=PAIR, side='buy', status='open', amount='0.2', filled='0',
                     remaining='0.2'), **kw)


class CancelHooks(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.stored = order()
        test = self

        class Exchange:
            def __init__(self, dry_run=True):
                self._config = dict(dry_run=dry_run)

            def fetch_dry_run_order(self, order_id):
                test.calls.append(('fetch', order_id))
                return test.stored

            def cancel_order(self, order_id, pair, params=None):
                test.calls.append(('cancel', order_id, pair, params))
                value = self.fetch_dry_run_order(order_id)
                # Freqtrade changes the fetched dict in place.
                if type(value) is dict:
                    value.update(status='canceled')
                return dict(value) if type(value) is dict else {'id': order_id, 'status': 'canceled'}

        self.Exchange = Exchange
        self.original_fetch = Exchange.fetch_dry_run_order
        self.original_cancel = Exchange.cancel_order
        self.account = Mock(binding=dict(TEST_BINDING), spec=['binding', 'cancel_return'])

    def install(self):
        return install_cancel_terminal_hooks(self.Exchange, self.account)

    def test_live_installs_nothing(self):
        self.account.binding = dict(LIVE_BINDING)
        self.assertEqual(self.install(), {})
        self.assertIs(self.Exchange.fetch_dry_run_order, self.original_fetch)
        self.assertIs(self.Exchange.cancel_order, self.original_cancel)

    def test_hooks_replace_the_two_methods(self):
        hooks = self.install()
        self.assertEqual(set(hooks), {'fetch_dry_run_order', 'cancel_order'})
        self.assertIs(self.Exchange.fetch_dry_run_order, hooks['fetch_dry_run_order'])
        self.assertIs(self.Exchange.cancel_order, hooks['cancel_order'])

    def test_changed_prototypes_are_refused(self):
        def fetch(self, order_id, params=None):
            return None

        def cancel(self, order_id, pair):
            return None
        for name, replace in dict(fetch=('fetch_dry_run_order', fetch), cancel=('cancel_order', cancel)).items():
            with self.subTest(name):
                self.setUp()
                setattr(self.Exchange, *replace)
                with self.assertRaisesRegex(Blocked, '^account_original_cancel_signature_changed$'):
                    self.install()
                self.assertIs(getattr(self.Exchange, replace[0]), replace[1])

    def test_cancel_hands_the_copy_taken_before_the_change(self):
        self.install()
        result = self.Exchange().cancel_order('9001', PAIR, {'x': 1})
        self.assertEqual(result['status'], 'canceled')
        self.assertEqual(self.calls, [('cancel', '9001', PAIR, {'x': 1}), ('fetch', '9001')])
        self.account.cancel_return.assert_called_once()
        oid, pair, before, after = self.account.cancel_return.call_args.args
        self.assertEqual((oid, pair), ('9001', PAIR))
        self.assertEqual(before, order())
        self.assertEqual(after, result)
        self.assertIsNot(after, result)

    def test_params_default_to_none(self):
        self.install()
        self.Exchange().cancel_order('9001', PAIR)
        self.assertEqual(self.calls[0], ('cancel', '9001', PAIR, None))

    def test_live_exchange_cancel_is_refused_before_cancelling(self):
        self.install()
        for dry_run in (False, None, 'true', 1):
            with self.subTest(dry_run):
                with self.assertRaisesRegex(Blocked, '^account_cancel_live_forbidden$'):
                    self.Exchange(dry_run).cancel_order('9001', PAIR)
        self.assertEqual(self.calls, [])

    def test_fetch_outside_a_cancel_captures_nothing(self):
        self.install()
        self.assertIs(self.Exchange().fetch_dry_run_order('9001'), self.stored)
        self.Exchange().fetch_dry_run_order('9002')
        self.account.cancel_return.assert_not_called()

    def test_fetch_of_another_order_or_a_second_fetch_is_refused(self):
        def other(self, order_id, pair, params=None):
            self.fetch_dry_run_order('9002')

        def twice(self, order_id, pair, params=None):
            self.fetch_dry_run_order(order_id)
            self.fetch_dry_run_order(order_id)
        for name, cancel in dict(other=other, twice=twice).items():
            with self.subTest(name):
                self.setUp()
                self.Exchange.cancel_order = cancel
                self.install()
                with self.assertRaisesRegex(Blocked, '^account_cancel_fetch_identity_or_count$'):
                    self.Exchange().cancel_order('9001', PAIR)
                self.account.cancel_return.assert_not_called()

    def test_no_capture_means_no_return(self):
        for name, value in dict(sell=order(side='sell'), not_dict=None, listed=[order()]).items():
            with self.subTest(name):
                self.setUp()
                self.stored = value
                self.install()
                self.Exchange().cancel_order('9001', PAIR)
                self.account.cancel_return.assert_not_called()

    def test_retained_paper_permit_also_captures_a_sell(self):
        self.account = Mock(binding=dict(TEST_BINDING), retain_paper_permit=True)
        self.stored = order(side='sell')
        self.install()
        self.Exchange().cancel_order('9001', PAIR)
        self.assertEqual(self.account.cancel_return.call_args.args[2], order(side='sell'))
        self.setUp()
        self.account = Mock(binding=dict(TEST_BINDING), retain_paper_permit=False)
        self.stored = order(side='sell')
        self.install()
        self.Exchange().cancel_order('9001', PAIR)
        self.account.cancel_return.assert_not_called()

    def test_cancel_context_ends_with_the_cancel(self):
        def failing(self, order_id, pair, params=None):
            self.fetch_dry_run_order(order_id)
            raise RuntimeError('venue')
        self.Exchange.cancel_order = failing
        self.install()
        with self.assertRaisesRegex(RuntimeError, 'venue'):
            self.Exchange().cancel_order('9001', PAIR)
        # A later fetch is outside any cancel again.
        self.Exchange().fetch_dry_run_order('9002')
        self.Exchange().fetch_dry_run_order('9002')
        self.account.cancel_return.assert_not_called()

    def test_oversized_copy_is_refused(self):
        self.stored = order(info='x' * 7000)
        self.install()
        with self.assertRaisesRegex(Blocked, '^account_cancel_order_bound$'):
            self.Exchange().cancel_order('9001', PAIR)
        self.account.cancel_return.assert_not_called()


class ModelDeleteHooks(unittest.TestCase):
    def setUp(self):
        self.events = []
        test = self

        class Bot:
            def handle_cancel_enter(self, trade, order, order_obj, reason, replacing=False):
                test.events.append(('cancel', reason, replacing))
                trade.delete()
                return 'cancelled'

        class Trade:
            def delete(self):
                test.events.append(('delete', self))

        self.Bot, self.Trade = Bot, Trade
        self.original_enter, self.original_delete = Bot.handle_cancel_enter, Trade.delete
        self.account = SimpleNamespace(binding=dict(TEST_BINDING),
                                       cfg=dict(terminal_model_delete_v2=True, environment='TEST'),
                                       model_delete_terminal=Mock(side_effect=lambda *a: self.events.append('terminal')))
        self.pins = patch.object(client, 'model_sdk_identity', return_value={'pin': 'x'})
        self.identity = self.pins.start()
        self.addCleanup(self.pins.stop)

    def install(self):
        return install_model_delete_terminal_hooks(self.Bot, self.Trade, self.account)

    def trade(self, **kw):
        order = SimpleNamespace(order_id='9001', ft_trade_id=4, ft_pair=kw.get('pair', PAIR), ft_order_side='buy',
                                filled=0, ft_is_open=True, status='open')
        trade = self.Trade()
        values = dict(id=4, pair=PAIR, is_open=True, is_short=False, amount=0, realized_profit=0,
                      fee_open_cost=None, fee_close_cost=None, nr_of_successful_entries=0, orders=[order])
        values.update(kw)
        trade.__dict__.update(values)
        return trade, order

    def bot(self, dry_run=True, exchange_dry_run=True):
        bot = self.Bot()
        bot.config = dict(dry_run=dry_run)
        bot.exchange = SimpleNamespace(_config=dict(dry_run=exchange_dry_run))
        return bot

    def test_live_installs_nothing(self):
        self.account.binding = dict(LIVE_BINDING)
        self.assertEqual(self.install(), {})
        self.assertIs(self.Bot.handle_cancel_enter, self.original_enter)
        self.assertIs(self.Trade.delete, self.original_delete)
        self.assertFalse(hasattr(self.account, '_model_delete_context'))

    def test_install_needs_the_test_opt_in(self):
        for name, cfg in dict(off=dict(terminal_model_delete_v2=False), one=dict(terminal_model_delete_v2=1),
                              live=dict(environment='LIVE'), missing=dict(terminal_model_delete_v2=None)).items():
            with self.subTest(name):
                self.setUp()
                self.account.cfg.update(cfg)
                with self.assertRaisesRegex(Blocked, '^account_model_TEST_opt_in_required$'):
                    self.install()
                self.assertIs(self.Bot.handle_cancel_enter, self.original_enter)

    def test_install_needs_the_known_prototypes(self):
        def enter(self, trade, order, order_obj, reason):
            return None

        def delete(self, now=None):
            return None
        for name, (owner, attr, value) in dict(enter=('Bot', 'handle_cancel_enter', enter),
                                                delete=('Trade', 'delete', delete)).items():
            with self.subTest(name):
                self.setUp()
                setattr(getattr(self, owner), attr, value)
                with self.assertRaisesRegex(Blocked, '^account_model_original_signature_changed$'):
                    self.install()
                self.identity.assert_not_called()

    def test_install_replaces_both_methods_once(self):
        hooks = self.install()
        self.identity.assert_called_once_with(self.Bot, self.Trade, self.account.binding)
        self.assertEqual(hooks['sdk_sha256'], {'pin': 'x'})
        self.assertIs(self.Bot.handle_cancel_enter, hooks['handle_cancel_enter'])
        self.assertIs(self.Trade.delete, hooks['Trade.delete'])
        # Even over the original methods, one account takes the hooks once.
        self.Bot.handle_cancel_enter, self.Trade.delete = self.original_enter, self.original_delete
        with self.assertRaisesRegex(Blocked, '^account_model_hooks_already_installed$'):
            self.install()
        self.assertIs(self.Bot.handle_cancel_enter, self.original_enter)

    def test_unposted_entry_delete_is_recorded_before_the_delete(self):
        self.install()
        trade, order = self.trade()
        self.assertEqual(self.bot().handle_cancel_enter(trade, {'id': '9001'}, order, 'timeout'), 'cancelled')
        self.assertEqual(self.events, [('cancel', 'timeout', False), 'terminal', ('delete', trade)])
        context, after, pins = self.account.model_delete_terminal.call_args.args
        self.assertIs(context['trade'], trade)
        self.assertIs(context['order'], order)
        self.assertEqual((context['order_id'], context['pair'], context['replacing'], context['cancel']),
                         ('9001', PAIR, False, None))
        self.assertEqual(context['model_before'], client.model_projection(trade, order))
        self.assertEqual(after, client.model_projection(trade, order))
        self.assertEqual(pins, {'pin': 'x'})
        self.assertIsNone(self.account._model_delete_context.get())

    def test_live_bot_is_refused(self):
        self.install()
        trade, order = self.trade()
        for name, bot in dict(config=self.bot(dry_run=False), exchange=self.bot(exchange_dry_run=False),
                              truthy=self.bot(dry_run=1)).items():
            with self.subTest(name):
                with self.assertRaisesRegex(Blocked, '^account_model_live_forbidden$'):
                    bot.handle_cancel_enter(trade, {}, order, 'timeout')
        self.assertEqual(self.events, [])

    def test_other_cancels_pass_through_unrecorded(self):
        self.install()
        trade, order = self.trade()
        other_order = SimpleNamespace(**vars(order))
        cases = dict(
            replacing=dict(replacing=True),
            replacing_none=dict(replacing=None),
            two_orders=dict(trade=dict(orders=[order, other_order])),
            other_order=dict(order_obj=other_order),
            # Trade and order agree on the pair, so only the signed-pair rule refuses.
            unsigned_pair=dict(trade=dict(pair=OTHER)),
            posted=dict(trade=dict(amount='0.1')))
        for name, case in cases.items():
            with self.subTest(name):
                self.events.clear()
                trade, order = self.trade(**case.get('trade', {}))
                obj = case.get('order_obj', order)
                self.bot().handle_cancel_enter(trade, {}, obj, 'timeout', case.get('replacing', False))
                self.assertEqual(self.events[0], ('cancel', 'timeout', case.get('replacing', False)))
                self.assertEqual(self.events[-1], ('delete', trade))
                self.assertNotIn('terminal', self.events)
        self.account.model_delete_terminal.assert_not_called()

    def test_delete_of_another_trade_is_not_recorded(self):
        test = self

        def enter(self, trade, order, order_obj, reason, replacing=False):
            other, _ = test.trade()
            other.delete()
            return None
        self.Bot.handle_cancel_enter = enter
        self.install()
        trade, order = self.trade()
        self.bot().handle_cancel_enter(trade, {}, order, 'timeout')
        self.account.model_delete_terminal.assert_not_called()

    def test_context_ends_with_the_cancel(self):
        def enter(self, trade, order, order_obj, reason, replacing=False):
            raise RuntimeError('engine')
        self.Bot.handle_cancel_enter = enter
        self.install()
        trade, order = self.trade()
        with self.assertRaisesRegex(RuntimeError, 'engine'):
            self.bot().handle_cancel_enter(trade, {}, order, 'timeout')
        self.assertIsNone(self.account._model_delete_context.get())
        trade.delete()
        self.account.model_delete_terminal.assert_not_called()


class CancelEntrySide(unittest.TestCase):
    def test_buy_unless_the_mini_paper_profile(self):
        short = dict(position_plan=dict(side='short'))
        for binding in (dict(), dict(execution_profile=None), dict(execution_profile=dict(scope='OTHER')),
                        dict(execution_profile=[('scope', MINI_PAPER_PROFILE)])):
            with self.subTest(binding):
                self.assertEqual(cancel_entry_side(binding, short), 'buy')

    def test_mini_paper_follows_the_frozen_side(self):
        binding = dict(execution_profile=dict(scope=MINI_PAPER_PROFILE))
        self.assertEqual(cancel_entry_side(binding, dict(position_plan=dict(side='long'))), 'buy')
        self.assertEqual(cancel_entry_side(binding, dict(position_plan=dict(side='short'))), 'sell')
        for body in (dict(position_plan=dict(side='LONG')), dict(position_plan=dict()),
                     dict(position_plan=None), dict()):
            with self.subTest(body):
                self.assertIsNone(cancel_entry_side(binding, body))


if __name__ == '__main__':
    unittest.main()
