"""The daily native association installs only on request, over known sources.

install_association stays off unless activate is exactly True; then it
takes only a DailyNativeIntents journal, checks the exchange and bot source
files against the frozen hashes (or the model SDK hashes for another
Freqtrade version) and the create_order prototype, and wraps create_order
so that every Blocked reason reaches Freqtrade as its own error. The wrapper
refuses an exchange of the other environment before anything is created,
lets the journal gate the create and binds the returned order. Synthetic
classes and SQLite only; no exchange client, key or order.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor import daily_native_intents as intents  # noqa: E402
from executor.daily_native_intents import DailyNativeIntents, install_association  # noqa: E402
from executor.daily_probe_ctl import Blocked, encoded, utc  # noqa: E402
from executor.freqtrade_bootstrap import EntryGuard  # noqa: E402

SLOT = utc('2026-11-09T17:00:00Z')  # 02:00 JST
HERE = hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()


class Exchange:
    def __init__(self, dry_run=True):
        self._config = {'dry_run': dry_run}

    def create_order(self, pair, ordertype, side, amount, rate, leverage, time_in_force, reduceOnly, initial_order):
        return {'id': 'dry_run_entry'}


class Bot:
    def execute_entry(self, pair):
        return True


class Refused(Exception):
    pass


class Association(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()
        config = json.loads((ROOT / 'tests/fixtures/r40_native_daily.TEST.json').read_text())
        config['slot_jst'] = '02:00'
        config['window'].update(first_date_jst='2026-11-10', last_date_jst='2026-11-16', slot_jst='02:00',
                                slot_utc='17:00', valid_from='2026-11-09T17:00:00Z',
                                valid_until='2026-11-16T17:00:00Z')
        self.config = config
        self.pair = config['pair']
        self.binding = dict(mode='DRYRUN', run_id=config['native_run_id'], package_sha256='a' * 64,
                            pairs=[self.pair], strategy_class='SyntheticOnly',
                            daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
        self.db = EntryGuard({}, self.dir / 'entry_gate.json', self.dir).db
        self.journal = DailyNativeIntents(self.db, config, self.binding, clock=lambda: SLOT)
        self.cycle = 'TEST:' + config['account_id'] + ':2026-11-09:1'

    def classes(self, create=None, entry=None):
        exchange = type('SyntheticExchange', (Exchange,), {})
        exchange.create_order = create or Exchange.create_order
        bot = type('SyntheticBot', (Bot,), {})
        bot.execute_entry = entry or Bot.execute_entry
        return exchange, bot

    def hashes(self, exchange=HERE, bot=HERE):
        return mock.patch.dict(intents.INSTALLED_SOURCE_SHA256, {'exchange': exchange, 'bot': bot})

    def refused(self, why, call, error=Blocked):
        with self.assertRaisesRegex(error, why):
            call()

    def entry(self, **fields):
        return dict(dict(pair=self.pair, side='buy', ordertype='market', leverage=1, initial_order=True,
                         reduceOnly=False, amount='.01', rate='2000', time_in_force='GTC'), **fields)

    def state(self):
        with sqlite3.connect(self.db) as c:
            return c.execute('SELECT state,original_order_id FROM daily_native_intents').fetchall()

    def test_association_is_off_unless_activated(self):
        exchange, bot = self.classes()
        for activate in (False, None, 1, 'True'):
            with self.subTest(activate=activate):
                self.assertEqual(install_association(exchange, bot, None, activate=activate),
                                 {'installed': False, 'reason': 'DISABLED_DEFAULT'})
                self.assertIs(exchange.create_order, Exchange.create_order)
        self.assertEqual(install_association(exchange, bot, None),
                         {'installed': False, 'reason': 'DISABLED_DEFAULT'})

    def test_activation_needs_a_daily_native_journal(self):
        exchange, bot = self.classes()
        for journal in (None, object(), mock.Mock()):
            with self.subTest(journal=type(journal).__name__):
                with self.hashes():
                    self.refused('native_test_journal_required',
                                 lambda: install_association(exchange, bot, journal, activate=True))
                self.assertIs(exchange.create_order, Exchange.create_order)

    def test_both_source_files_must_match_their_frozen_hashes(self):
        for name, hashes in {'exchange source': dict(exchange='0' * 64), 'bot source': dict(bot='0' * 64),
                             'shipped hashes': dict(exchange=intents.INSTALLED_SOURCE_SHA256['exchange'],
                                                    bot=intents.INSTALLED_SOURCE_SHA256['bot'])}.items():
            with self.subTest(name):
                exchange, bot = self.classes()
                with self.hashes(**hashes):
                    self.refused('native_installed_source_mismatch',
                                 lambda: install_association(exchange, bot, self.journal, activate=True))
                self.assertIs(exchange.create_order, Exchange.create_order)

    def test_another_freqtrade_version_uses_the_model_sdk_hashes(self):
        self.journal.binding['freqtrade_version_required'] = '2026.10'
        exchange, bot = self.classes()
        sdk = {'exchange/exchange.py': HERE, 'freqtradebot.py': HERE}
        with self.hashes('0' * 64, '0' * 64), \
                mock.patch('executor.account_native_client.model_sdk_files', return_value=sdk) as files:
            result = install_association(exchange, bot, self.journal, activate=True)
        files.assert_called_once_with(self.journal.binding)
        self.assertEqual(result['source_sha256'], {'exchange': HERE, 'bot': HERE})
        for name, sdk in {'exchange': {'exchange/exchange.py': '0' * 64, 'freqtradebot.py': HERE},
                          'bot': {'exchange/exchange.py': HERE, 'freqtradebot.py': '0' * 64}}.items():
            with self.subTest(name):
                exchange, bot = self.classes()
                with self.hashes(), mock.patch('executor.account_native_client.model_sdk_files', return_value=sdk):
                    self.refused('native_installed_source_mismatch',
                                 lambda: install_association(exchange, bot, self.journal, activate=True))

    def test_each_hash_is_of_its_own_method_s_file(self):
        # The bot method lives in a second file, so each hash names one file.
        path = self.dir / 'synthetic_bot_source.py'
        path.write_text('def execute_entry(self, pair):\n    return True\n')
        spec = importlib.util.spec_from_file_location('synthetic_bot_source', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        bot_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertNotEqual(bot_hash, HERE)
        exchange, bot = self.classes(entry=module.execute_entry)
        with self.hashes(exchange=bot_hash, bot=HERE):
            self.refused('native_installed_source_mismatch',
                         lambda: install_association(exchange, bot, self.journal, activate=True))
        self.assertIs(exchange.create_order, Exchange.create_order)
        # Both entries naming one file must refuse the method in the other file.
        for both in (HERE, bot_hash):
            with self.subTest(both=both), self.hashes(exchange=both, bot=both):
                self.refused('native_installed_source_mismatch',
                             lambda: install_association(exchange, bot, self.journal, activate=True))
        self.assertIs(exchange.create_order, Exchange.create_order)
        self.journal.binding['freqtrade_version_required'] = '2026.11'
        for sdk in ({'exchange/exchange.py': HERE, 'freqtradebot.py': HERE},
                    {'exchange/exchange.py': bot_hash, 'freqtradebot.py': HERE}):
            with self.subTest(sdk=sdk), self.hashes(), \
                    mock.patch('executor.account_native_client.model_sdk_files', return_value=sdk):
                self.refused('native_installed_source_mismatch',
                             lambda: install_association(exchange, bot, self.journal, activate=True))
        self.assertIs(exchange.create_order, Exchange.create_order)
        sdk = {'exchange/exchange.py': HERE, 'freqtradebot.py': bot_hash}
        with self.hashes('0' * 64, '0' * 64), \
                mock.patch('executor.account_native_client.model_sdk_files', return_value=sdk):
            result = install_association(exchange, bot, self.journal, activate=True)
        self.assertEqual(result['source_sha256'], {'exchange': HERE, 'bot': bot_hash})
        exchange, bot = self.classes(entry=module.execute_entry)
        del self.journal.binding['freqtrade_version_required']
        with self.hashes(exchange=HERE, bot=bot_hash):
            result = install_association(exchange, bot, self.journal, activate=True)
        self.assertEqual(result['source_sha256'], {'exchange': HERE, 'bot': bot_hash})

    def test_create_order_keeps_freqtrade_s_prototype(self):
        def renamed(self, pair, ordertype, side, amount, rate, leverage, time_in_force, reduce_only, initial_order):
            return {}

        def reordered(self, pair, side, ordertype, amount, rate, leverage, time_in_force, reduceOnly, initial_order):
            return {}

        def extended(self, pair, ordertype, side, amount, rate, leverage, time_in_force, reduceOnly, initial_order,
                     params=None):
            return {}

        def shortened(self, pair, ordertype, side, amount, rate, leverage, time_in_force, reduceOnly):
            return {}
        for create in (renamed, reordered, extended, shortened):
            with self.subTest(create.__name__):
                exchange, bot = self.classes(create)
                with self.hashes():
                    self.refused('native_create_order_prototype_changed',
                                 lambda: install_association(exchange, bot, self.journal, activate=True))
                self.assertIs(exchange.create_order, create)

    def test_installed_wrapper_refuses_as_freqtrade_s_dependency_error(self):
        from freqtrade.exceptions import DependencyException
        exchange, bot = self.classes()
        with self.hashes():
            result = install_association(exchange, bot, self.journal, activate=True)
        self.assertEqual(result, {'installed': True, 'mode': 'TEST', 'source_sha256': {'exchange': HERE, 'bot': HERE}})
        self.assertIs(exchange.create_order.__wrapped__, Exchange.create_order)
        self.assertEqual(exchange.create_order(exchange(), **self.entry()), {'id': 'dry_run_entry'})
        self.refused('^native_association_environment_mismatch$',
                     lambda: exchange.create_order(exchange(dry_run=False), **self.entry()), DependencyException)

    def test_wrapper_refuses_the_other_environment_before_creating(self):
        calls = []
        create = self.journal.wrap_create_order(lambda exchange, **kw: calls.append(kw) or {'id': 'dry_run_entry'},
                                                blocked_error=Refused)
        for name, config in {'live exchange': {'dry_run': False}, 'no mode': {}, 'mode as text': {'dry_run': 'true'},
                             'not a dict': [('dry_run', True)]}.items():
            with self.subTest(name):
                exchange = Exchange()
                exchange._config = config
                self.refused('^native_association_environment_mismatch$', lambda: create(exchange, **self.entry()),
                             Refused)
        self.assertEqual(calls, [])

    def test_wrapper_gates_the_create_and_binds_the_returned_order(self):
        calls = []

        def original(exchange, **kwargs):
            calls.append(kwargs['pair'])
            return {'id': 'dry_run_entry'}
        create = self.journal.wrap_create_order(original, blocked_error=Refused)
        self.journal.dispatch_once(request_id='qf-entry', cycle_id=self.cycle, kind='ENTRY', pair=self.pair,
                                   params={'amount': '.01', 'max_notional': '20'}, call_native=lambda: None,
                                   entry_authorized=True)
        self.refused('^native_unresolved_daily_intent_blocks_new_exposure$',
                     lambda: create(Exchange(), **self.entry()), Refused)
        self.assertEqual(calls, [])
        self.assertEqual(create(Exchange(), **self.entry(reduceOnly=True)), {'id': 'dry_run_entry'})
        token = self.journal.context.set('qf-entry')
        try:
            self.assertEqual(create(Exchange(), **self.entry()), {'id': 'dry_run_entry'})
            self.refused('^native_create_already_attempted$', lambda: create(Exchange(), **self.entry()), Refused)
        finally:
            self.journal.context.reset(token)
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.state(), [('ORDER_RETURNED', 'dry_run_entry')])

    def test_wrapper_passes_other_errors_unchanged(self):
        def original(exchange, **kwargs):
            raise RuntimeError('exchange said no')
        create = self.journal.wrap_create_order(original, blocked_error=Refused)
        self.refused('exchange said no', lambda: create(Exchange(), **self.entry(reduceOnly=True)), RuntimeError)
        default = self.journal.wrap_create_order(lambda exchange, **kw: {'id': 'live'})
        self.refused('^native_association_environment_mismatch$',
                     lambda: default(Exchange(dry_run=False), **self.entry()))


if __name__ == '__main__':
    unittest.main()
