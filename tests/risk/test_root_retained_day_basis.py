"""Root starts a day from a retained run only on a basis it can prove.

When a retained run's own risk basis is from another day, NativeAccountRoot
takes that run's equity as today's starting point only if every trade in
its history was closed before today began (UTC).  An open trade, or one
closed at or after midnight, refuses with account_day_basis_unknown; a basis
from today is used as it is.  The histories are copies of trade databases
made by the shared synthetic bridge fixture.  Synthetic SQLite only; no
key, network or order.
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
DAY = timedelta(days=1)


def history(close_at=None):
    """A filled entry from the fixture, still open or closed at close_at."""
    donor = base.OrdinaryBridge('setUp')
    donor.setUp()
    try:
        donor.filled()
        if close_at is not None:
            donor.now = close_at
            donor.bot.execute_trade_exit(donor.trades()[0], 2400, None)
            with sqlite3.connect(donor.db) as c:
                (closed,) = c.execute('SELECT close_date FROM trades WHERE is_open=0').fetchone()
            assert closed == close_at.isoformat(), closed
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'copy.sqlite'
            with sqlite3.connect(donor.db) as source, sqlite3.connect(copy) as target:
                source.backup(target)
            return copy.read_bytes()
    finally:
        donor.tearDown()


class RootDayBasis(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.open = history()
        cls.closed_at_midnight = history(base.NOW + DAY)
        cls.closed_after_midnight = history(base.NOW + DAY + timedelta(seconds=1))

    def setUp(self):
        super().setUp()
        self.serial = 0

    def retained(self, trades, basis_day):
        """A started run of this account with its own basis, dated basis_day."""
        self.serial += 1
        rid, package = 'dry-' + f'{self.serial:032x}', f'{self.serial:064x}'
        scope = dict(self.record['account_gate_scope'], run_id=rid, package_sha256=package)
        record = dict(self.record, run_id=rid, package_sha256=package, account_gate_scope=scope)
        state = self.root / package / 'state'
        state.mkdir(parents=True, mode=0o700)
        (state / 'trades.dryrun.sqlite').write_bytes(trades)
        control = self.root / package / 'control'
        control.mkdir(mode=0o700)
        view = risk_control(collect_native(state, record), self.quotes([PAIR]), record, None, now=self.now)
        self.assertEqual(view['reconciliation'], 'PASS')
        atomic(control / 'entry_gate.json', dict(view, risk_date=basis_day.date().isoformat()), mode=0o444)
        with sqlite3.connect(self.consumer.db) as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (
                package, rid, 'RUNNING', base.NOW.isoformat(), json.dumps(record).encode()))
        return record

    def at(self, when):
        self.now = when

    def read(self):
        account = self.poll()
        self.assertEqual(len(account['scope_run_ids']), 2)
        return account

    def refused(self):
        with self.assertRaisesRegex(ContractError, 'account_day_basis_unknown'):
            self.poll()

    def test_basis_from_today_is_used_with_an_open_trade(self):
        self.at(base.NOW + timedelta(seconds=5))
        self.retained(self.open, self.now)
        self.read()

    def test_basis_from_another_day_with_an_open_trade_is_refused(self):
        self.at(base.NOW + timedelta(seconds=5))
        self.retained(self.open, self.now - DAY)
        self.refused()

    def test_trade_closed_before_midnight_starts_the_day(self):
        self.at(base.NOW + 2 * DAY)
        self.retained(self.closed_after_midnight, self.now - DAY)
        self.read()

    def test_trade_closed_after_midnight_is_refused(self):
        self.at(base.NOW + DAY + timedelta(seconds=5))
        self.retained(self.closed_after_midnight, self.now - DAY)
        self.refused()

    def test_trade_closed_exactly_at_midnight_is_refused(self):
        self.at(base.NOW + DAY + timedelta(hours=12))
        self.retained(self.closed_at_midnight, self.now - DAY)
        self.refused()
