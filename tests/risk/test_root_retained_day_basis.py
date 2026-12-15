"""Root starts a day from a retained run only on a basis it can prove.

When a retained run's own risk basis is from another day, NativeAccountRoot
takes that run's equity as today's starting point only if every trade in
its history was closed before today began (UTC).  An open trade, or one
closed at or after midnight, refuses with account_day_basis_unknown, even
beside a trade closed earlier; a basis from today is used as it is. On
Root's first whole-account basis the day starts from the wallet plus that
run's result.  The histories are copies of trade databases
made by the shared synthetic bridge fixture.  Synthetic SQLite only; no
key, network or order.
"""
from datetime import timedelta
from decimal import Decimal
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


def history(close_at=None, profit=None):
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
            if profit is not None:
                # The synthetic exit books no result; give the closed trade one.
                with sqlite3.connect(donor.db) as c:
                    c.execute('UPDATE trades SET realized_profit=?,close_profit_abs=?', (profit, profit))
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'copy.sqlite'
            with sqlite3.connect(donor.db) as source, sqlite3.connect(copy) as target:
                source.backup(target)
            return copy.read_bytes()
    finally:
        donor.tearDown()


def split_history(first_close, second_close):
    """Two closed trades on one database: the fixture's and a copy of it."""
    data = history(first_close)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'split.sqlite'
        path.write_bytes(data)
        with sqlite3.connect(path) as c:
            for table in ('trades', 'orders'):
                columns = [r[1] for r in c.execute(f'PRAGMA table_info({table})')]
                rows = c.execute(f'SELECT {",".join(columns)} FROM {table}').fetchall()
                for row in rows:
                    value = dict(zip(columns, row))
                    if table == 'trades':
                        value['id'] += 100
                        value['close_date'] = second_close.isoformat()
                    else:
                        value['ft_trade_id'] += 100
                        value['order_id'] = 'dry_run_copy_' + str(value['order_id'])
                    c.execute(f'INSERT INTO {table}({",".join(columns)}) VALUES({",".join("?" * len(columns))})',
                              [value[k] for k in columns])
        return path.read_bytes()


class RootDayBasis(base.OrdinaryBridge):
    locals().update({n: None for n in dir(base.OrdinaryBridge) if n.startswith('test')})

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.open = history()
        cls.closed_at_midnight = history(base.NOW + DAY)
        cls.closed_after_midnight = history(base.NOW + DAY + timedelta(seconds=1))
        cls.closed_on_the_first_day = history(base.NOW + timedelta(hours=1), profit='12')
        cls.split = split_history(base.NOW + timedelta(hours=1), base.NOW + DAY + timedelta(seconds=1))

    def setUp(self):
        # The fixture's setUp polls once; a cold case reads its runs first.
        self.cold = self._testMethodName.startswith('test_cold')
        super().setUp()
        self.serial = 0
        if self.cold:
            self.assertIsNone(self.peer.gate.snapshot()['account']['observation'])

    def poll(self):
        if self.cold and not hasattr(self, 'serial'):
            return None
        return super().poll()

    def retained(self, trades, basis_day, **gate):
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
        atomic(control / 'entry_gate.json', dict(view, risk_date=basis_day.date().isoformat(), **gate), mode=0o444)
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

    def test_one_trade_closed_after_midnight_refuses_the_whole_history(self):
        self.at(base.NOW + DAY + timedelta(seconds=5))
        self.retained(self.split, self.now - DAY)
        self.refused()

    def test_history_closed_before_midnight_on_two_trades_starts_the_day(self):
        self.at(base.NOW + 2 * DAY)
        self.retained(self.split, self.now - DAY)
        self.read()

    def test_cold_day_start_carries_the_retained_run_s_result(self):
        # Root's first whole-account basis: today's start is the wallet
        # plus the retained run's result, which here is a gain.
        self.at(base.NOW + DAY + timedelta(seconds=5))
        record = self.retained(self.closed_on_the_first_day, self.now - DAY)
        state = self.root / record['package_sha256'] / 'state'
        run = risk_control(collect_native(state, record), self.quotes([PAIR]), record, None, now=self.now)
        seed = Decimal(self.record['account_gate_scope'].get('simulation_wallet', '500'))
        gain = Decimal(run['equity']) - seed
        self.assertGreater(gain, 0)
        self.read()
        account = self.peer.gate.snapshot()['account']
        self.assertEqual(account['risk_day'], self.now.date().isoformat())
        self.assertEqual(Decimal(account['day_start_equity']), seed + gain)

    def test_cold_same_day_start_takes_the_retained_basis_s_day_start(self):
        # Seed, the retained run's day start and its equity all differ, so
        # only its recorded day start (not the seed, not its equity) passes.
        self.at(base.NOW + timedelta(hours=2))
        self.assertEqual(self.now.date(), base.NOW.date())
        seed = Decimal(self.record['account_gate_scope'].get('simulation_wallet', '500'))
        start = seed + 6
        record = self.retained(self.closed_on_the_first_day, self.now, day_start_equity=str(start))
        state = self.root / record['package_sha256'] / 'state'
        run = risk_control(collect_native(state, record), self.quotes([PAIR]), record, None, now=self.now)
        self.assertEqual(Decimal(run['equity']), seed + 12)
        self.read()
        account = self.peer.gate.snapshot()['account']
        self.assertEqual(account['risk_day'], self.now.date().isoformat())
        self.assertEqual(Decimal(account['day_start_equity']), start)

    def test_trade_closed_exactly_at_midnight_is_refused(self):
        self.at(base.NOW + DAY + timedelta(hours=12))
        self.retained(self.closed_at_midnight, self.now - DAY)
        self.refused()
