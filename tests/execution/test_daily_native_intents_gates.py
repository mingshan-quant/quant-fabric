"""The daily native journal opens, dispatches and creates only as frozen.

DailyNativeIntents opens only the worker's own EntryGuard database
(entry_attempts.sqlite3, resolved, one link, with its signals and bindings)
for a config whose mode, run and hash match the binding, and keeps the first
identity it wrote. dispatch_once takes only the frozen request fields and
positive text amounts in a body of at most 8192 bytes, replays one request
only with the same body, opens an ENTRY only when authorised inside the slot
window for the business day's cycle, and an EXIT only after the entry has
its original order. before_create lets a create through once per request on
its pair: an ENTRY as an initial market buy, an EXIT only as the same
reduce-only sell; with no request, only reduce-only orders pass while an
intent is unresolved; an ENTRY stays within the smallest of its request,
fifty and a tenth of capital. A returned order binds only to the attempted
create of its pair, with an order id of the run's environment. Synthetic
SQLite only; no exchange client, key or order.
"""
from datetime import timedelta
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.daily_native_intents import DailyNativeIntents  # noqa: E402
from executor.daily_probe_ctl import Blocked, encoded, utc  # noqa: E402
from executor.freqtrade_bootstrap import EntryGuard  # noqa: E402

SLOT = utc('2026-11-09T17:00:00Z')  # 02:00 JST
CYCLE_DAY = '2026-11-09'  # business day of the slot (JST minus seven hours)


class Journal(unittest.TestCase):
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
        self.now = SLOT

    def journal(self, config=None, binding=None, db=None):
        return DailyNativeIntents(db or self.db, config or self.config, binding or self.binding,
                                  clock=lambda: self.now)

    def refused(self, why, call):
        with self.assertRaisesRegex(Blocked, why):
            call()

    def cycle(self, day=CYCLE_DAY):
        return 'TEST:' + self.config['account_id'] + ':' + day + ':1'

    def dispatch(self, journal, request='qf-entry', kind='ENTRY', callback=None, **fields):
        args = dict(request_id=request, cycle_id=self.cycle(), kind=kind, pair=self.pair,
                    params={'amount': '.01', 'max_notional': '20'} if kind == 'ENTRY' else {'amount': '.01'},
                    call_native=callback or (lambda: None), entry_authorized=True)
        args.update(fields)
        return journal.dispatch_once(**args)

    def entry(self, **fields):
        return dict(dict(pair=self.pair, side='buy', ordertype='market', leverage=1, initial_order=True,
                         reduceOnly=False, amount='.01', rate='2000'), **fields)

    # Opening the journal.

    def test_config_must_be_this_binding_s_mode_run_and_hash(self):
        self.journal()
        for name, (config, binding) in {
            'LIVE config for a DRYRUN binding': (dict(self.config, mode='LIVE'), None),
            'other run in the binding': (None, dict(self.binding, run_id='OTHER_NATIVE_RUN')),
        }.items():
            with self.subTest(name):
                self.refused('native_intents_environment_binding', lambda: self.journal(config, binding))
        for name, binding in {
            'other hash': dict(self.binding, daily_config_sha256='0' * 64),
            'no hash': {k: v for k, v in self.binding.items() if k != 'daily_config_sha256'},
        }.items():
            with self.subTest(name):
                self.refused('native_daily_config_hash', lambda: self.journal(binding=binding))

    def test_journal_opens_only_the_worker_s_own_database_file(self):
        renamed = self.dir / 'other.sqlite3'
        renamed.write_bytes(self.db.read_bytes())
        (self.dir / 'link').mkdir()
        (self.dir / 'link' / 'entry_attempts.sqlite3').symlink_to(self.db)
        (self.dir / 'via').symlink_to(self.dir)
        (self.dir / 'folder' / 'entry_attempts.sqlite3').mkdir(parents=True)
        cases = {
            'other name': renamed,
            'symbolic link': self.dir / 'link' / 'entry_attempts.sqlite3',
            'parent through a link': self.dir / 'via' / 'entry_attempts.sqlite3',
            'directory': self.dir / 'folder' / 'entry_attempts.sqlite3',
            'missing': self.dir / 'none' / 'entry_attempts.sqlite3',
        }
        for name, path in cases.items():
            with self.subTest(name):
                self.refused('existing_EntryGuard_database_required', lambda: self.journal(db=path))
        (self.dir / 'second').mkdir()
        os.link(self.db, self.dir / 'second' / 'entry_attempts.sqlite3')
        self.refused('physical_EntryGuard_database_required', lambda: self.journal())
        (self.dir / 'second' / 'entry_attempts.sqlite3').unlink()
        self.journal()

    def test_journal_needs_the_entry_guard_tables(self):
        for table in ('signals', 'order_bindings'):
            with self.subTest(table):
                with sqlite3.connect(self.db) as c:
                    c.execute(f'ALTER TABLE {table} RENAME TO {table}_gone')
                try:
                    self.refused('existing_EntryGuard_schema_required', lambda: self.journal())
                finally:
                    with sqlite3.connect(self.db) as c:
                        c.execute(f'ALTER TABLE {table}_gone RENAME TO {table}')
        self.journal()

    def test_journal_keeps_the_identity_it_first_wrote(self):
        self.journal()
        self.journal()
        self.refused('native_control_journal_identity_changed',
                     lambda: self.journal(binding=dict(self.binding, package_sha256='b' * 64)))
        with sqlite3.connect(self.db) as c:
            c.execute('DELETE FROM daily_native_identity')
        self.refused('native_control_journal_identity_changed', lambda: self.journal())

    # Dispatching.

    def test_request_fields_are_frozen_before_anything_is_written(self):
        self.binding['pairs'] = [self.pair, 'BNB/USDT:USDT', 'BTC/USDT:USDT']
        journal = self.journal()
        bad = {
            'request id not text': dict(request_id=1),
            'request id without a suffix': dict(request_id='qf-'),
            'request id with another prefix': dict(request_id='qx-entry'),
            'request id suffix of thirty-one': dict(request_id='qf-' + 'a' * 31),
            'request id with a dot': dict(request_id='qf-a.b'),
            'cycle not text': dict(cycle_id=1),
            'empty cycle': dict(cycle_id=''),
            'cycle of 161': dict(cycle_id='c' * 161),
            'exit zero': dict(kind='EXIT:0'),
            'exit one hundred': dict(kind='EXIT:100'),
            'exit without a number': dict(kind='EXIT:'),
            'lower-case exit': dict(kind='exit'),
            'numbered entry': dict(kind='ENTRY:1'),
            'pair outside the binding': dict(pair='SOL/USDT:USDT'),
            'pair outside the fixed pairs': dict(pair='BTC/USDT:USDT'),
        }
        for name, fields in bad.items():
            with self.subTest(name):
                self.refused('native_frozen_daily_intent_fields',
                             lambda: self.dispatch(journal, **dict(dict(kind='EXIT'), **fields)))
        good = {
            'request id suffix of thirty': dict(request_id='qf-' + 'a' * 30),
            'request id of one': dict(request_id='qf-a'),
            'cycle of 160': dict(cycle_id='c' * 160),
            'cycle of one': dict(cycle_id='c'),
            'exit ninety-nine': dict(kind='EXIT:99'),
            'exit one': dict(kind='EXIT:1'),
            'other fixed pair in the binding': dict(pair='BNB/USDT:USDT'),
        }
        for name, fields in good.items():
            with self.subTest(name):
                self.refused('native_exit_entry_original_id_unknown',
                             lambda: self.dispatch(journal, **dict(dict(kind='EXIT'), **fields)))
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM daily_native_intents').fetchone()[0], 0)

    def test_params_are_exactly_the_kind_s_positive_amounts(self):
        journal = self.journal()
        bad = {
            'entry params not a dict': ('ENTRY', [('amount', '.01'), ('max_notional', '20')]),
            'entry without a cap': ('ENTRY', {'amount': '.01'}),
            'entry with an extra field': ('ENTRY', {'amount': '.01', 'max_notional': '20', 'rate': '1'}),
            'exit with a cap': ('EXIT', {'amount': '.01', 'max_notional': '20'}),
            'amount not text': ('EXIT', {'amount': 1}),
            'empty amount': ('EXIT', {'amount': ''}),
            'amount of 81 characters': ('EXIT', {'amount': '0' * 80 + '1'}),
            'zero amount': ('EXIT', {'amount': '0'}),
            'negative amount': ('EXIT', {'amount': '-1'}),
            'zero cap': ('ENTRY', {'amount': '.01', 'max_notional': '0'}),
        }
        for name, (kind, params) in bad.items():
            with self.subTest(name):
                self.refused('native_frozen_params_fields', lambda: self.dispatch(journal, kind=kind, params=params))
        for name, amount in {'amount of 80 characters': '0' * 79 + '1', 'one character': '1'}.items():
            with self.subTest(name):
                self.refused('native_exit_entry_original_id_unknown',
                             lambda: self.dispatch(journal, kind='EXIT', params={'amount': amount}))

    def test_request_body_is_at_most_8192_bytes(self):
        body = {'request_id': 'qf-exit', 'cycle_id': self.cycle(), 'kind': 'EXIT', 'pair': self.pair,
                'params': {'amount': '.01'}, 'run_id': self.binding['run_id'], 'package_sha256': '',
                'config_sha256': self.binding['daily_config_sha256']}
        fill = 8192 - len(encoded(body).encode())
        for size, why in ((fill, 'native_exit_entry_original_id_unknown'), (fill + 1, 'native_intent_body_bound')):
            with self.subTest(size=size):
                self.setUp()
                self.binding['package_sha256'] = 'a' * size
                self.refused(why, lambda: self.dispatch(self.journal(), request='qf-exit', kind='EXIT'))

    def test_request_replays_only_with_the_same_body(self):
        journal = self.journal()
        calls = []
        self.dispatch(journal, callback=lambda: calls.append(1))
        self.assertEqual(self.dispatch(journal, callback=lambda: calls.append(2))['state'], 'DISPATCHED')
        self.assertEqual(calls, [1])
        self.refused('native_existing_request_binding_changed',
                     lambda: self.dispatch(journal, params={'amount': '.02', 'max_notional': '20'}))

    def test_entry_needs_authority_inside_the_slot_window(self):
        journal = self.journal()
        cases = {
            'not authorised': (SLOT, dict(entry_authorized=False)),
            'authority not exactly true': (SLOT, dict(entry_authorized=1)),
            'before the slot': (SLOT - timedelta(seconds=1), {}),
            'at the end of the slot': (SLOT + timedelta(seconds=self.config['entry_window_s']), {}),
            'after the valid window': (utc(self.config['window']['valid_until']), {}),
        }
        for name, (now, fields) in cases.items():
            with self.subTest(name):
                self.now = now
                self.refused('native_daily_entry_disabled_or_window_closed',
                             lambda: self.dispatch(journal, **fields))
        self.now = SLOT + timedelta(seconds=self.config['entry_window_s'] - 1)
        self.assertEqual(self.dispatch(journal)['state'], 'DISPATCHED')

    def test_slot_and_valid_window_each_bound_the_entry(self):
        # Each case meets one lower bound and misses only the other, with the
        # cycle of its own business day, so neither bound stands in for the other.
        cases = {
            'inside the window, a second before that day\'s slot':
                (SLOT + timedelta(days=1, seconds=-1), '2026-11-10'),
            'the day\'s slot reached, before the window opens':
                (SLOT - timedelta(days=1) + timedelta(seconds=4), '2026-11-08'),
        }
        for name, (now, day) in cases.items():
            with self.subTest(name):
                journal = self.journal()
                self.now = now
                self.refused('native_daily_entry_disabled_or_window_closed',
                             lambda: self.dispatch(journal, request='qf-entry-' + day[-2:], cycle_id=self.cycle(day)))

    def test_entry_cycle_is_the_business_day_s_first(self):
        journal = self.journal()
        for name, cycle in {
            'other day': self.cycle('2026-11-10'),
            'other account': 'TEST:OTHER:' + CYCLE_DAY + ':1',
            'other environment': 'LIVE:' + self.config['account_id'] + ':' + CYCLE_DAY + ':1',
            'second cycle': self.cycle()[:-1] + '2',
        }.items():
            with self.subTest(name):
                self.refused('native_daily_cycle_identity_changed', lambda: self.dispatch(journal, cycle_id=cycle))

    def test_exit_needs_the_entry_s_original_order(self):
        journal = self.journal()
        self.refused('native_exit_entry_original_id_unknown',
                     lambda: self.dispatch(journal, request='qf-exit', kind='EXIT'))
        self.dispatch(journal)
        self.refused('native_exit_entry_original_id_unknown',
                     lambda: self.dispatch(journal, request='qf-exit', kind='EXIT'))
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily_native_intents SET original_order_id='dry_run_entry' WHERE request_id='qf-entry'")
        self.now = SLOT + timedelta(hours=1)
        self.assertEqual(self.dispatch(journal, request='qf-exit', kind='EXIT')['state'], 'DISPATCHED')

    def test_failed_callback_is_never_replayed(self):
        journal = self.journal()
        calls = []

        def boom():
            calls.append(1)
            raise RuntimeError('callback failed after sending')
        self.assertEqual(self.dispatch(journal, callback=boom)['native_callback'], 'UNKNOWN_NO_RESUBMIT')
        self.dispatch(journal, callback=boom)
        self.assertEqual(calls, [1])
        self.assertIsNone(journal.context.get())

    # Creating.

    def create(self, journal, request, order):
        token = journal.context.set(request)
        try:
            journal.before_create(order)
        finally:
            journal.context.reset(token)

    def test_create_passes_once_per_request_on_its_pair(self):
        journal = self.journal()
        self.dispatch(journal)
        self.refused('native_create_pair_binding',
                     lambda: self.create(journal, 'qf-entry', self.entry(pair='BTC/USDT:USDT')))
        self.assertEqual(journal.lookup('qf-entry')['state'], 'DISPATCHED')
        self.create(journal, 'qf-entry', self.entry())
        self.assertEqual(journal.lookup('qf-entry')['state'], 'CREATE_ATTEMPTED')
        self.refused('native_create_already_attempted', lambda: self.create(journal, 'qf-entry', self.entry()))
        self.refused('native_create_already_attempted', lambda: self.create(journal, 'qf-none', self.entry()))
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily_native_intents SET state='DISPATCHED',original_order_id='dry_run_entry'")
        self.refused('native_create_already_attempted', lambda: self.create(journal, 'qf-entry', self.entry()))

    def test_entry_create_is_one_initial_market_buy_within_the_cap(self):
        journal = self.journal()
        self.dispatch(journal, params={'amount': '.01', 'max_notional': '60'})
        cases = {
            'reduce-only': dict(reduceOnly=True),
            'sell side': dict(side='sell'),
            'not the initial order': dict(initial_order=False),
            'limit order': dict(ordertype='limit'),
            'leverage two': dict(leverage=2),
            'other amount': dict(amount='.02'),
            'zero rate': dict(rate='0'),
            'over the fifty cap': dict(rate='5000.0001'),
        }
        for name, fields in cases.items():
            with self.subTest(name):
                self.refused('native_entry_one_times_fifty_cap',
                             lambda: self.create(journal, 'qf-entry', self.entry(**fields)))
        self.now = SLOT + timedelta(seconds=self.config['entry_window_s'])
        self.refused('native_entry_one_times_fifty_cap', lambda: self.create(journal, 'qf-entry', self.entry()))
        self.now = SLOT
        self.assertEqual(journal.lookup('qf-entry')['state'], 'DISPATCHED')
        self.create(journal, 'qf-entry', self.entry(rate='5000', initial_order=None, leverage='1.0'))
        self.assertEqual(journal.lookup('qf-entry')['state'], 'CREATE_ATTEMPTED')

    def test_entry_cap_is_the_smallest_of_request_fifty_and_a_tenth_of_capital(self):
        for name, (capital, notional, rate) in {
            'request': ('500', '20', '2000'),
            'a tenth of capital': ('300', '40', '3000'),
            'fifty, a tenth of the largest capital': ('500', '80', '5000'),
        }.items():
            with self.subTest(name):
                self.setUp()
                self.config['capital_usdt'] = capital
                self.binding['daily_config_sha256'] = hashlib.sha256(encoded(self.config).encode()).hexdigest()
                journal = self.journal()
                self.dispatch(journal, params={'amount': '.01', 'max_notional': notional})
                over = str(Decimal(rate) + Decimal('.0001'))
                self.refused('native_entry_one_times_fifty_cap',
                             lambda: self.create(journal, 'qf-entry', self.entry(rate=over)))
                self.create(journal, 'qf-entry', self.entry(rate=rate))

    def test_exit_create_is_the_same_reduce_only_sell(self):
        journal = self.journal()
        self.dispatch(journal)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily_native_intents SET original_order_id='dry_run_entry',state='BOUND'")
        self.dispatch(journal, request='qf-exit', kind='EXIT')
        exit_order = dict(pair=self.pair, side='sell', reduceOnly=True, amount='.010')
        for name, fields in {
            'not reduce-only': dict(reduceOnly=False),
            'reduce-only not exactly true': dict(reduceOnly=1),
            'buy side': dict(side='buy'),
            'other amount': dict(amount='.02'),
        }.items():
            with self.subTest(name):
                self.refused('native_exit_reduce_only_required',
                             lambda: self.create(journal, 'qf-exit', dict(exit_order, **fields)))
        self.create(journal, 'qf-exit', exit_order)
        self.assertEqual(journal.lookup('qf-exit')['state'], 'CREATE_ATTEMPTED')

    def test_outside_a_request_only_reduce_only_passes_while_an_intent_is_open(self):
        journal = self.journal()
        journal.before_create(self.entry())
        self.dispatch(journal)
        journal.before_create(self.entry(reduceOnly=True))
        for state in ('DISPATCHED', 'CREATE_ATTEMPTED', 'ORDER_RETURNED'):
            with self.subTest(state):
                with sqlite3.connect(self.db) as c:
                    c.execute('UPDATE daily_native_intents SET state=?', (state,))
                self.refused('native_unresolved_daily_intent_blocks_new_exposure',
                             lambda: journal.before_create(self.entry()))
                self.refused('native_unresolved_daily_intent_blocks_new_exposure',
                             lambda: journal.before_create(self.entry(reduceOnly=1)))
        for state in ('BOUND', 'NO_CREATE', 'NO_FILL'):
            with self.subTest(state):
                with sqlite3.connect(self.db) as c:
                    c.execute('UPDATE daily_native_intents SET state=?', (state,))
                journal.before_create(self.entry())


class ReturnedOrder(Journal):
    locals().update({n: None for n in dir(Journal) if n.startswith('test')})

    def returned(self, journal, request, order, kwargs=None):
        token = journal.context.set(request) if request else None
        try:
            journal.capture_returned_order(kwargs or {'pair': self.pair}, order)
        finally:
            if token:
                journal.context.reset(token)

    def state(self):
        with sqlite3.connect(self.db) as c:
            return c.execute("SELECT state,original_order_id FROM daily_native_intents WHERE request_id='qf-entry'").fetchone()

    def test_returned_order_binds_only_its_attempted_create(self):
        journal = self.journal()
        self.dispatch(journal)
        self.refused('native_return_binding_changed',
                     lambda: self.returned(journal, 'qf-entry', {'id': 'dry_run_entry'}))
        self.create(journal, 'qf-entry', self.entry())
        self.returned(journal, None, {'id': 'dry_run_entry'})
        self.assertEqual(self.state(), ('CREATE_ATTEMPTED', None))
        for name, (request, order, kwargs, why) in {
            'live order id in a DRYRUN run': ('qf-entry', {'id': 123}, None, 'native_order_environment_mismatch'),
            'bare id': ('qf-entry', {'id': 'dry_run_'}, None, 'native_order_environment_mismatch'),
            'other pair': ('qf-entry', {'id': 'dry_run_entry'}, {'pair': 'BNB/USDT:USDT'},
                           'native_return_binding_changed'),
            'unknown request': ('qf-none', {'id': 'dry_run_entry'}, None, 'native_return_binding_changed'),
        }.items():
            with self.subTest(name):
                self.refused(why, lambda: self.returned(journal, request, order, kwargs))
        self.assertEqual(self.state(), ('CREATE_ATTEMPTED', None))
        self.returned(journal, 'qf-entry', {'id': 'dry_run_entry'})
        self.assertEqual(self.state(), ('ORDER_RETURNED', 'dry_run_entry'))
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily_native_intents SET state='CREATE_ATTEMPTED'")
        self.refused('native_return_binding_changed',
                     lambda: self.returned(journal, 'qf-entry', {'id': 'dry_run_other'}))
        self.assertEqual(self.state(), ('CREATE_ATTEMPTED', 'dry_run_entry'))


if __name__ == '__main__':
    unittest.main()
