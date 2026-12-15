"""Root takes a retained run's history only with that run's own risk basis.

NativeAccountRoot.full_scope reads every started run of the account.  A
retained run whose trade database holds trades or orders must have its own
entry gate file naming that run, its package and the exact snapshot Root
collects; an empty history needs none.  With no account observation yet,
Root takes at most one traded history, since separate runs cannot prove a
shared peak.  The traded history here is a copy of one filled by the shared
synthetic bridge fixture.  Synthetic SQLite only; no key, network or order.
"""
from datetime import timedelta
from pathlib import Path
import json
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
from executor.account_native_client import atomic  # noqa: E402
from executor.freqtrade_supervisor import collect_native, risk_control  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

PAIR = base.PAIR


def database_bytes(fill, keep_orders=True):
    """A trade database from the fixture, empty or with one filled entry."""
    donor = base.OrdinaryBridge('setUp')
    donor.setUp()
    try:
        if fill:
            donor.filled()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'copy.sqlite'
            with sqlite3.connect(donor.db) as source, sqlite3.connect(copy) as target:
                source.backup(target)
                if not keep_orders:
                    target.execute('DELETE FROM orders')
            return copy.read_bytes()
    finally:
        donor.tearDown()


class RootRetainedBasis(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.traded = database_bytes(True)
        cls.trade_only = database_bytes(True, keep_orders=False)
        cls.empty = database_bytes(False)

    def setUp(self):
        # The fixture's setUp polls once; a cold case adds its runs first.
        self.cold = self._testMethodName.startswith('test_cold')
        super().setUp()
        self.serial = 0
        if self.cold:
            self.assertIsNone(self.peer.gate.snapshot()['account']['observation'])

    def poll(self):
        if self.cold and not hasattr(self, 'serial'):
            return None
        return super().poll()

    def retained(self, history, basis='own', **basis_fields):
        self.serial += 1
        rid, package = 'dry-' + f'{self.serial:032x}', f'{self.serial:064x}'
        scope = dict(self.record['account_gate_scope'], run_id=rid, package_sha256=package)
        record = dict(self.record, run_id=rid, package_sha256=package, account_gate_scope=scope)
        state = self.root / package / 'state'
        state.mkdir(parents=True, mode=0o700)
        (state / 'trades.dryrun.sqlite').write_bytes(history)
        if basis is not None:
            control = self.root / package / 'control'
            control.mkdir(mode=0o700)
            view = risk_control(collect_native(state, record), self.quotes([PAIR]), record, None, now=self.now)
            self.assertEqual(view['reconciliation'], 'PASS')
            atomic(control / 'entry_gate.json', dict(view, **basis_fields), mode=0o444)
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (
                package, rid, 'RUNNING', base.NOW.isoformat(), json.dumps(record).encode()))
        return record

    def drop(self, record):
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('DELETE FROM runs WHERE run_id=?', (record['run_id'],))

    def observed(self):
        self.now += timedelta(seconds=1)
        return self.poll()

    def refused(self, why):
        self.now += timedelta(seconds=1)
        with self.assertRaisesRegex(ContractError, why):
            self.poll()

    def test_traded_retained_run_with_its_own_basis_is_read(self):
        self.observed()
        record = self.retained(self.traded)
        account = self.observed()
        self.assertIn(record['run_id'], account['scope_run_ids'])

    def test_traded_retained_run_needs_its_own_basis(self):
        self.observed()
        cases = {
            'no gate file': dict(basis=None),
            'other run': dict(run_id='dry-' + 'e' * 32),
            'no run': dict(run_id=None),
            'other package': dict(package_sha256='e' * 64),
            'other snapshot': dict(snapshot_sha256='e' * 64),
        }
        for name, fields in cases.items():
            with self.subTest(name):
                record = self.retained(self.traded, **fields)
                self.refused('account_retained_risk_basis_unbound')
                self.drop(record)
        self.observed()

    def test_retained_trade_without_orders_needs_its_basis(self):
        self.observed()
        record = self.retained(self.trade_only, basis=None)
        self.refused('account_retained_risk_basis_unbound')
        self.drop(record)
        self.retained(self.trade_only)
        self.observed()

    def test_empty_retained_history_needs_no_basis(self):
        self.observed()
        record = self.retained(self.empty, basis=None)
        self.assertIn(record['run_id'], self.observed()['scope_run_ids'])

    def test_cold_scope_takes_one_traded_history(self):
        self.retained(self.traded)
        self.retained(self.empty, basis=None)
        self.assertEqual(len(self.observed()['scope_run_ids']), 3)

    def test_cold_scope_refuses_two_traded_histories(self):
        self.retained(self.traded)
        self.retained(self.traded)
        self.refused('account_cold_multirun_peak_basis_unproven')

    def test_cold_scope_counts_a_trade_without_orders_as_traded(self):
        self.retained(self.traded)
        self.retained(self.trade_only)
        self.refused('account_cold_multirun_peak_basis_unproven')

    def test_observed_scope_takes_two_traded_histories(self):
        self.observed()
        self.retained(self.traded)
        self.retained(self.traded)
        self.assertEqual(len(self.observed()['scope_run_ids']), 3)
