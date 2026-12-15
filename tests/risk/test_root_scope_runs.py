"""Root bounds and binds the runs it reads into one account scope.

NativeAccountRoot.full_scope reads at most 128 runs; every run needs a
lower-case package hash; a run of this account must be a DRYRUN of its own
id, and unless it was only prepared it must have its trade database; every
snapshot must come from the native read-only collector; the runs may name
at most 32 pairs together, counted across the runs; and the current run must be among them.  Runs
of another account are skipped.  Each case adds or edits rows in the
synthetic consumer database before a poll and checks Root's refusal.
Synthetic SQLite only; no key, network or order.
"""
import copy
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

# The shared fixtures sit in the view's top tests folder; put it and the view
# root on the path so this file also collects when it runs alone.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
for path in (ROOT, ROOT / 'tests'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_r40_ordinary_account_bridge as base  # noqa: E402
from executor.freqtrade_supervisor import collect_native, risk_control  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

PAIR = base.PAIR


def empty_database_bytes():
    """The fixture's trade database before any trade."""
    donor = base.OrdinaryBridge('setUp')
    donor.setUp()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'copy.sqlite'
            with sqlite3.connect(donor.db) as source, sqlite3.connect(copy) as target:
                source.backup(target)
            return copy.read_bytes()
    finally:
        donor.tearDown()


class RootScopeRuns(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.empty = empty_database_bytes()

    def setUp(self):
        super().setUp()
        self.serial = 0

    def run_record(self, account='SYNTHETIC_SHARED', **fields):
        self.serial += 1
        rid = 'dry-' + f'{self.serial:032x}'
        scope = dict(self.record['account_gate_scope'], account_id=account, run_id=rid)
        # Its own package folder, which holds no trade database.
        fields.setdefault('package_sha256', f'{self.serial:064x}')
        return dict(self.record, run_id=rid, account_gate_scope=scope, **fields)

    def add_run(self, record, status='PREPARED', run_id=None):
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (
                f'{self.serial:064x}', run_id or record['run_id'], status,
                base.NOW.isoformat(), json.dumps(record).encode()))

    def other_runs(self, count):
        for _ in range(count):
            self.add_run(self.run_record(account='OTHER_ACCOUNT'), status='RUNNING')

    def refused(self, why):
        self.now += timedelta(seconds=1)
        with self.assertRaisesRegex(ContractError, why):
            self.poll()
        self.assertEqual(self.roots(), [])

    def booked(self):
        self.now += timedelta(seconds=1)
        self.poll()
        self.assertEqual(self.roots(), [])

    def test_runs_of_another_account_are_skipped(self):
        self.other_runs(3)
        self.booked()

    def test_root_reads_128_runs_and_not_one_more(self):
        self.other_runs(127)
        self.booked()
        self.other_runs(1)
        self.refused('account_scope_run_bound')

    def test_every_run_needs_a_lower_case_package_hash(self):
        cases = {
            'upper case': 'A' * 64,
            'short': 'a' * 63,
            'long': 'a' * 65,
            'not hex': 'g' * 64,
            'number': 7,
        }
        for name, package in cases.items():
            with self.subTest(name):
                record = self.run_record(account='OTHER_ACCOUNT', package_sha256=package)
                self.add_run(record, status='RUNNING')
                self.refused('account_retained_package_path')
                with sqlite3.connect(self.consumer.db) as c:
                    c.execute('DELETE FROM runs WHERE run_id=?', (record['run_id'],))
        self.booked()

    def test_run_of_this_account_must_be_a_dryrun_of_its_own_id(self):
        cases = {
            'live mode': (self.run_record(mode='LIVE'), None),
            'no mode': ({k: v for k, v in self.run_record().items() if k != 'mode'}, None),
            'other id in the record': (self.run_record(), 'dry-' + 'e' * 32),
        }
        for name, (record, row_id) in cases.items():
            with self.subTest(name):
                self.add_run(record, run_id=row_id)
                self.refused('account_retained_run_identity')
                with sqlite3.connect(self.consumer.db) as c:
                    c.execute('DELETE FROM runs WHERE run_id=?', (row_id or record['run_id'],))
        self.booked()

    def test_prepared_run_of_this_account_needs_no_trade_database(self):
        self.add_run(self.run_record(), status='PREPARED')
        self.booked()

    def test_started_run_of_this_account_needs_its_trade_database(self):
        self.add_run(self.run_record(), status='RUNNING')
        self.refused('account_retained_native_ledger_missing')

    def test_snapshot_must_come_from_the_native_collector(self):
        self.now += timedelta(seconds=1)
        snapshot = collect_native(self.state, self.record)
        view = risk_control(snapshot, self.quotes([PAIR]), self.record, self.last, now=self.now)
        edited = copy.deepcopy(snapshot)
        edited['source'] = 'other_reader'
        with self.assertRaisesRegex(ContractError, 'account_original_collector_required'):
            self.peer.update(edited, view, self.quotes)
        self.peer.update(snapshot, view, self.quotes)

    def test_runs_may_name_32_pairs_and_not_one_more(self):
        # A run that was only prepared adds no pairs, so the current run's
        # own row names them.
        def name_pairs(count):
            pairs = [PAIR] + [f'C{i:02d}/USDT:USDT' for i in range(count - 1)]
            with sqlite3.connect(self.consumer.db) as c:
                c.execute('UPDATE runs SET record=? WHERE run_id=?',
                          (json.dumps(dict(self.record, pairs=pairs)).encode(), self.record['run_id']))
        self.add_run(self.run_record(pairs=['PREPARED_ONLY/USDT:USDT']), status='PREPARED')
        name_pairs(32)
        self.booked()
        name_pairs(33)
        self.refused('account_scope_pair_bound')

    def test_32_pairs_count_across_the_runs_read(self):
        # The current run names 32 pairs; a started run of this account with
        # an empty history adds its one pair.  One shared pair keeps the
        # union at 32, a 33rd different pair is refused.
        pairs = [PAIR] + [f'C{i:02d}/USDT:USDT' for i in range(31)]
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('UPDATE runs SET record=? WHERE run_id=?',
                      (json.dumps(dict(self.record, pairs=pairs)).encode(), self.record['run_id']))
        for pair, why in (('C30/USDT:USDT', None), ('NEW/USDT:USDT', 'account_scope_pair_bound')):
            with self.subTest(pair):
                record = self.run_record(pairs=[pair])
                state = self.root / record['package_sha256'] / 'state'
                state.mkdir(parents=True, mode=0o700)
                (state / 'trades.dryrun.sqlite').write_bytes(self.empty)
                self.add_run(record, status='RUNNING')
                if why is None:
                    self.now += timedelta(seconds=1)
                    self.assertIn(record['run_id'], self.poll()['scope_run_ids'])
                else:
                    self.refused(why)

    def test_current_run_must_be_in_the_scope(self):
        # Its row now names another account, so Root skips it as not its own.
        record = dict(self.record, account_gate_scope=dict(
            self.record['account_gate_scope'], account_id='OTHER_ACCOUNT'))
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('UPDATE runs SET record=? WHERE run_id=?',
                      (json.dumps(record).encode(), self.record['run_id']))
        self.refused('account_current_native_ledger_missing')
