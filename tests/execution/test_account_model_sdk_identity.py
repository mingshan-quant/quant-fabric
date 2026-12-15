"""The model delete hooks bind to the engine files they were reviewed on.

model_sdk_identity finds the engine root from the bot class's own file,
requires the trade class to live in persistence/trade_model.py under
that root, and hashes each file the run's binding names: each must be a
regular, unlinked-through file under 500,000 bytes, and every hash must
equal the binding's. model_projection reduces one trade with exactly its
one original order to plain, comparable facts. Synthetic files only; no
engine, exchange, key or order.
"""
from decimal import Decimal
from pathlib import Path
import hashlib
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
from executor.daily_probe_ctl import Blocked

FILES = {'freqtradebot.py': b'class Bot:\n    pass\n',
         'persistence/trade_model.py': b'class Trade:\n    pass\n',
         'exchange/exchange.py': b'# exchange\n'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class SdkIdentity(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / 'freqtrade'
        for rel, raw in FILES.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.bot = self.load('freqtradebot.py', 'Bot')
        self.trade = self.load('persistence/trade_model.py', 'Trade')
        self.expected = {rel: sha(raw) for rel, raw in FILES.items()}
        self.bindings = []
        patcher = patch.object(client, 'model_sdk_files', side_effect=self.files)
        patcher.start()
        self.addCleanup(patcher.stop)

    def files(self, binding=None):
        self.bindings.append(binding)
        return dict(self.expected)

    def load(self, rel, name, root=None):
        path = (root or self.root) / rel
        spec = importlib.util.spec_from_file_location('qf_sdk_' + str(abs(hash(str(path)))), path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(module)
        return getattr(module, name)

    def refused(self, why, trade=None):
        with self.assertRaises(Blocked) as caught:
            client.model_sdk_identity(self.bot, trade or self.trade)
        self.assertEqual(str(caught.exception), why)

    def test_the_named_files_hash_to_the_binding(self):
        binding = {'run_id': 'R1'}
        pins = client.model_sdk_identity(self.bot, self.trade, binding)
        self.assertEqual(pins, self.expected)
        self.assertEqual(self.bindings, [binding])
        self.assertEqual(client.model_sdk_identity(self.bot, self.trade), self.expected)
        self.assertEqual(self.bindings[-1], None)

    def test_only_the_named_files_are_read(self):
        (self.root / 'other.py').write_bytes(b'unrelated')
        del self.expected['exchange/exchange.py']
        (self.root / 'exchange/exchange.py').write_bytes(b'changed but not named')
        self.assertEqual(client.model_sdk_identity(self.bot, self.trade), self.expected)

    def test_the_trade_class_must_be_this_root_s_trade_model(self):
        other = self.root.parent / 'other'
        for rel, raw in FILES.items():
            path = other / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.refused('account_model_SDK_class_source', self.load('persistence/trade_model.py', 'Trade', other))
        (self.root / 'persistence/trade.py').write_bytes(FILES['persistence/trade_model.py'])
        self.refused('account_model_SDK_class_source', self.load('persistence/trade.py', 'Trade'))
        self.refused('account_model_SDK_class_source', self.load('freqtradebot.py', 'Bot'))

    def test_a_changed_file_is_refused(self):
        for rel in FILES:
            with self.subTest(rel=rel):
                path = self.root / rel
                path.write_bytes(FILES[rel] + b'#')
                self.refused('account_model_SDK_source_changed')
                path.write_bytes(FILES[rel])
        self.expected['extra.py'] = sha(b'')
        (self.root / 'extra.py').write_bytes(b'x')
        self.refused('account_model_SDK_source_changed')

    def test_each_file_must_be_a_plain_file_under_the_bound(self):
        self.expected['big.py'] = sha(b'')
        big = self.root / 'big.py'
        big.write_bytes(b'#' * 500_000)
        self.refused('account_model_SDK_file')
        big.write_bytes(b'#' * 499_999)
        self.expected['big.py'] = sha(b'#' * 499_999)
        self.assertIn('big.py', client.model_sdk_identity(self.bot, self.trade))
        del self.expected['big.py']
        self.expected['missing.py'] = sha(b'')
        self.refused('account_model_SDK_file')
        del self.expected['missing.py']
        self.expected['folder'] = sha(b'')
        (self.root / 'folder').mkdir()
        self.refused('account_model_SDK_file')
        del self.expected['folder']
        exchange = self.root / 'exchange/exchange.py'
        real = self.root / 'exchange/real.py'
        exchange.rename(real)
        os.symlink(real, exchange)
        self.refused('account_model_SDK_file')
        exchange.unlink()
        os.symlink(self.root / 'exchange', self.root / 'linked')
        self.expected = {'linked/real.py': sha(FILES['exchange/exchange.py'])}
        self.refused('account_model_SDK_file')


class Order:
    def __init__(self, **values):
        self.__dict__.update(values)

    def __eq__(self, other):  # An equal copy is still not the original order.
        return type(other) is Order and other.__dict__ == self.__dict__

    __hash__ = object.__hash__


class Projection(unittest.TestCase):
    def setUp(self):
        self.order = Order(order_id='o1', ft_trade_id=3, ft_pair='ETH/USDT:USDT', ft_order_side='buy',
                           filled=Decimal('0.5'), ft_is_open=1, status='open')
        self.trade = Order(orders=[self.order], id=3, pair='ETH/USDT:USDT', is_open=1, is_short=0,
                           amount=1.25, realized_profit=Decimal('0'), fee_open_cost=None, fee_close_cost=0.1,
                           nr_of_successful_entries=0)

    def test_one_trade_and_its_order_become_plain_facts(self):
        self.assertEqual(client.model_projection(self.trade, self.order), {
            'trade_id': 3, 'pair': 'ETH/USDT:USDT', 'is_open': True, 'is_short': False, 'amount': '1.25',
            'realized_profit': '0', 'fee_open_cost': None, 'fee_close_cost': '0.1', 'successful_entries': 0,
            'order_id': 'o1', 'order_trade_id': 3, 'order_pair': 'ETH/USDT:USDT', 'order_side': 'buy',
            'order_filled': '0.5', 'order_is_open': True, 'order_status': 'open'})

    def test_values_keep_their_types_where_the_model_compares_them(self):
        self.trade.is_open = 0
        self.trade.is_short = 2
        self.trade.amount = None
        self.trade.fee_open_cost = Decimal('1E-8')
        self.trade.nr_of_successful_entries = False
        self.order.filled = None
        self.order.ft_is_open = None
        self.order.ft_trade_id = '3'
        self.order.ft_pair = 'BTC/USDT:USDT'
        model = client.model_projection(self.trade, self.order)
        self.assertIs(model['is_open'], False)
        self.assertIs(model['is_short'], True)
        self.assertIsNone(model['amount'])
        self.assertEqual(model['fee_open_cost'], '1E-8')
        self.assertIs(model['successful_entries'], False)
        self.assertIsNone(model['order_filled'])
        self.assertIs(model['order_is_open'], False)
        self.assertEqual(model['order_trade_id'], '3')
        self.assertEqual((model['pair'], model['order_pair']), ('ETH/USDT:USDT', 'BTC/USDT:USDT'))

    def test_the_trade_must_hold_exactly_this_one_order(self):
        twin = Order(**{k: v for k, v in self.order.__dict__.items()})
        for orders in ([], [self.order, self.order], [twin], [self.order, twin], [twin, self.order]):
            with self.subTest(orders=len(orders)):
                self.trade.orders = orders
                with self.assertRaises(Blocked) as caught:
                    client.model_projection(self.trade, self.order)
                self.assertEqual(str(caught.exception), 'account_model_single_original_order')


if __name__ == '__main__':
    unittest.main()
