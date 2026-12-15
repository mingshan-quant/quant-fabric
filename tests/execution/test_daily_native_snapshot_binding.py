"""The daily native journal joins only its own originals to collector output.

attach_snapshot reads only the validated read-only collector output with
unique order and trade ids, and at most 4096 intents. An intent binds only
when its original order is in the snapshot, its trade has the intent's pair,
this run's strategy and the cycle's ENTRY request as tag, and a binding once
written is never overwritten. In a LIVE run, an unresolved intent first
joins its one adopted wire original: a returned order of the LIVE format
that the snapshot holds becomes its original order, a venue-terminal ENTRY
with no fill becomes NO_FILL and a wire-confirmed missing order becomes
NO_CREATE, each with its evidence; anything else stays reserved. Synthetic
SQLite only; no exchange client, key or order.
"""
from contextlib import closing
from datetime import timedelta
import hashlib
import json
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
DAY = '2026-11-09'


class Snapshot(unittest.TestCase):
    mode = 'TEST'
    oid = 'dry_run_entry'

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name).resolve()
        config = json.loads((ROOT / 'tests/fixtures/r40_native_daily.TEST.json').read_text())
        config['mode'] = self.mode
        config['slot_jst'] = '02:00'
        config['window'].update(first_date_jst='2026-11-10', last_date_jst='2026-11-16', slot_jst='02:00',
                                slot_utc='17:00', valid_from='2026-11-09T17:00:00Z',
                                valid_until='2026-11-16T17:00:00Z')
        self.config = config
        self.pair = config['pair']
        self.binding = dict(mode='DRYRUN' if self.mode == 'TEST' else 'LIVE', run_id=config['native_run_id'],
                            package_sha256='a' * 64, pairs=[self.pair], strategy_class='SyntheticOnly',
                            daily_config_sha256=hashlib.sha256(encoded(config).encode()).hexdigest())
        if self.mode == 'LIVE':
            self.binding['account_gate_scope'] = {'environment': 'LIVE', 'live_enabled': True}
        self.db = EntryGuard({}, self.dir / 'entry_gate.json', self.dir).db
        self.now = SLOT
        self.journal = DailyNativeIntents(self.db, config, self.binding, clock=lambda: self.now)
        self.cycle = self.mode + ':' + config['account_id'] + ':' + DAY + ':1'

    def sql(self, statement, *args):
        with closing(sqlite3.connect(self.db)) as c, c:
            return c.execute(statement, args).fetchall()

    def intent(self, request='qf-entry', kind='ENTRY', state='ORDER_RETURNED', oid=None, cycle=None, pair=None):
        body = {'request_id': request, 'cycle_id': cycle or self.cycle, 'kind': kind, 'pair': pair or self.pair,
                'params': {'amount': '.01'}, 'run_id': self.binding['run_id'],
                'package_sha256': self.binding['package_sha256'], 'config_sha256': self.journal.config_sha256}
        self.sql('INSERT INTO daily_native_intents VALUES(?,?,?,?,?,?)',
                 request, cycle or self.cycle, kind, encoded(body), state, oid)

    def snapshot(self, orders=None, trades=None, **fields):
        value = dict(source='native_freqtrade_sqlite_readonly', snapshot_sha256='b' * 64,
                     orders=[dict(order_id=self.oid, ft_trade_id=1, ft_pair=self.pair)] if orders is None else orders,
                     trades=[dict(id=1, pair=self.pair, strategy='SyntheticOnly', enter_tag='qf-entry')]
                     if trades is None else trades)
        value.update(fields)
        return value

    def refused(self, why, call):
        with self.assertRaisesRegex(Blocked, why):
            call()

    def states(self):
        return dict(self.sql('SELECT request_id,state FROM daily_native_intents'))


class SnapshotBinding(Snapshot):
    def test_only_the_read_only_collector_output_is_read(self):
        self.intent(oid=self.oid)
        for name, fields in {
            'other source': dict(source='native_freqtrade_sqlite'),
            'no source': dict(source=None),
            'empty hash': dict(snapshot_sha256=''),
            'no hash': dict(snapshot_sha256=None),
        }.items():
            with self.subTest(name):
                self.refused('native_existing_collector_required',
                             lambda: self.journal.attach_snapshot(self.snapshot(**fields)))
        self.assertEqual(self.states(), {'qf-entry': 'ORDER_RETURNED'})

    def test_order_and_trade_ids_are_unique(self):
        self.intent(oid=self.oid)
        order = dict(order_id=self.oid, ft_trade_id=1, ft_pair=self.pair)
        trade = dict(id=1, pair=self.pair, strategy='SyntheticOnly', enter_tag='qf-entry')
        for name, (orders, trades) in {
            'same order twice': ([order, order], None),
            'number and text of one order id': ([dict(order, order_id=7), dict(order, order_id='7')], None),
            'same trade twice': (None, [trade, trade]),
        }.items():
            with self.subTest(name):
                self.refused('native_original_ids_ambiguous',
                             lambda: self.journal.attach_snapshot(self.snapshot(orders, trades)))
        self.assertEqual(self.states(), {'qf-entry': 'ORDER_RETURNED'})

    def test_original_binds_once_and_unknown_originals_wait(self):
        self.intent(oid=self.oid)
        self.intent('qf-exit', 'EXIT', oid='dry_run_exit')
        self.intent('qf-other', 'ENTRY', 'DISPATCHED', cycle=self.cycle.replace(DAY, '2026-11-10'))
        expected = [dict(request_id='qf-entry', cycle_id=self.cycle, run_id=self.binding['run_id'],
                         package_sha256='a' * 64, config_sha256=self.journal.config_sha256, kind='ENTRY',
                         pair=self.pair, order_id=self.oid, trade_id=1)]
        self.assertEqual(self.journal.attach_snapshot(self.snapshot()), expected)
        self.assertEqual(self.journal.attach_snapshot(self.snapshot()), expected)
        self.assertEqual(self.states(), {'qf-entry': 'BOUND', 'qf-exit': 'ORDER_RETURNED', 'qf-other': 'DISPATCHED'})
        orders = [dict(order_id=self.oid, ft_trade_id=1, ft_pair=self.pair),
                  dict(order_id='dry_run_exit', ft_trade_id=1, ft_pair=self.pair)]
        bound = self.journal.attach_snapshot(self.snapshot(orders))
        self.assertEqual([(b['request_id'], b['kind'], b['order_id']) for b in bound],
                         [('qf-entry', 'ENTRY', self.oid), ('qf-exit', 'EXIT', 'dry_run_exit')])
        self.assertEqual(self.states()['qf-exit'], 'BOUND')

    def test_trade_must_carry_the_intent_s_pair_strategy_and_entry_tag(self):
        self.intent(oid=self.oid)
        order = dict(order_id=self.oid, ft_trade_id=1, ft_pair=self.pair)
        trade = dict(id=1, pair=self.pair, strategy='SyntheticOnly', enter_tag='qf-entry')
        for name, (orders, trades) in {
            'no trade for the order': ([dict(order, ft_trade_id=2)], None),
            'trade of another pair': (None, [dict(trade, pair='BNB/USDT:USDT')]),
            'order of another pair': ([dict(order, ft_pair='BNB/USDT:USDT')], None),
            'other strategy': (None, [dict(trade, strategy='OtherStrategy')]),
            'other tag': (None, [dict(trade, enter_tag='qf-other')]),
            'no tag': (None, [{k: v for k, v in trade.items() if k != 'enter_tag'}]),
        }.items():
            with self.subTest(name):
                self.refused('native_original_order_trade_binding',
                             lambda: self.journal.attach_snapshot(self.snapshot(orders, trades)))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM daily_native_bindings'), [(0,)])
        self.assertEqual(self.states(), {'qf-entry': 'ORDER_RETURNED'})

    def test_intent_pair_and_cycle_entry_are_required(self):
        self.intent(oid=self.oid, pair='BNB/USDT:USDT')
        self.refused('native_original_order_trade_binding', lambda: self.journal.attach_snapshot(self.snapshot()))
        self.sql('DELETE FROM daily_native_intents')
        self.intent('qf-exit', 'EXIT', oid='dry_run_exit')
        orders = [dict(order_id='dry_run_exit', ft_trade_id=1, ft_pair=self.pair)]
        self.refused('native_original_order_trade_binding', lambda: self.journal.attach_snapshot(self.snapshot(orders)))
        self.intent('qf-entry', 'ENTRY', 'DISPATCHED')
        self.assertEqual([b['request_id'] for b in self.journal.attach_snapshot(self.snapshot(orders))], ['qf-exit'])

    def test_entry_of_another_cycle_does_not_stand_for_this_cycle_s(self):
        # Only another cycle's ENTRY and this cycle's EXIT; the trade carries that ENTRY's tag.
        for day in ('2026-11-08', '2026-11-10'):
            with self.subTest(day):
                self.setUp()
                other = self.mode + ':' + self.config['account_id'] + ':' + day + ':1'
                self.intent('qf-entry', 'ENTRY', 'DISPATCHED', cycle=other)
                self.intent('qf-exit', 'EXIT', oid='dry_run_exit')
                orders = [dict(order_id='dry_run_exit', ft_trade_id=1, ft_pair=self.pair)]
                self.refused('native_original_order_trade_binding',
                             lambda: self.journal.attach_snapshot(self.snapshot(orders)))
                self.assertEqual(self.sql('SELECT COUNT(*) FROM daily_native_bindings'), [(0,)])

    def test_a_written_binding_is_never_overwritten(self):
        self.intent(oid=self.oid)
        self.journal.attach_snapshot(self.snapshot())
        orders = [dict(order_id=self.oid, ft_trade_id=2, ft_pair=self.pair)]
        trades = [dict(id=2, pair=self.pair, strategy='SyntheticOnly', enter_tag='qf-entry')]
        self.refused('native_unknown_mapping_never_overwritten',
                     lambda: self.journal.attach_snapshot(self.snapshot(orders, trades)))
        self.assertEqual(self.sql('SELECT trade_id FROM daily_native_bindings'), [(1,)])

    def test_at_most_4096_intents_are_read(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executemany("INSERT INTO daily_native_intents VALUES(?,?,'ENTRY','{}','DISPATCHED',NULL)",
                          [(f'qf-{n}', f'cycle-{n}') for n in range(4096)])
        self.assertEqual(self.journal.attach_snapshot(self.snapshot()), [])
        self.sql("INSERT INTO daily_native_intents VALUES('qf-last','cycle-last','ENTRY','{}','DISPATCHED',NULL)")
        self.refused('native_intent_history_bound', lambda: self.journal.attach_snapshot(self.snapshot()))


class LiveRecovery(Snapshot):
    mode = 'LIVE'
    oid = '8001'

    def setUp(self):
        super().setUp()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE IF NOT EXISTS live_wire_v1(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,'
                      'seed TEXT NOT NULL,state TEXT NOT NULL,returned TEXT,created_at TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS live_wire_no_orders_v1(client_id TEXT PRIMARY KEY,proof TEXT NOT NULL)')
        self.serial = 0

    def wire(self, state, returned=None, request='qf-entry', kind='ENTRY', pair=None, symbol=None, run=None,
             proof=None):
        self.serial += 1
        client = f'wire-{self.serial}'
        body = dict(symbol=symbol or self.pair, run_id=run or self.binding['run_id'],
                    params=dict(timestamp=1700000000000, recvWindow=5000))
        seed = dict(daily_request_id=request, kind=kind, pair=pair or self.pair)
        self.sql('INSERT INTO live_wire_v1 VALUES(?,?,?,?,?,?)', client, encoded(body), encoded(seed), state,
                 None if returned is None else encoded(returned), '2026-11-09T17:00:01Z')
        if proof is not None:
            self.sql('INSERT INTO live_wire_no_orders_v1 VALUES(?,?)', client, encoded(proof))
        return client

    def proof(self, **fields):
        return dict(dict(terminal=True, request_timestamp=1700000000000, recvWindow=5000), **fields)

    def row(self, request='qf-entry'):
        return self.sql('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?', request)[0]

    def evidence(self, request='qf-entry'):
        rows = self.sql('SELECT body FROM daily_native_no_create WHERE request_id=?', request)
        return json.loads(rows[0][0]) if rows else None

    def test_adopted_returned_original_joins_then_binds(self):
        self.intent(state='CREATE_ATTEMPTED')
        self.wire('ADOPTED', dict(id=8001, status='open', filled='0'))
        bound = self.journal.attach_snapshot(self.snapshot())
        self.assertEqual([(b['request_id'], b['order_id']) for b in bound], [('qf-entry', '8001')])
        self.assertEqual(self.row(), ('BOUND', '8001'))
        self.assertIsNone(self.evidence())

    def test_adopted_original_waits_until_the_snapshot_holds_it(self):
        self.intent(state='DISPATCHED')
        self.wire('ADOPTED', dict(id=8001, status='open', filled='0'))
        self.assertEqual(self.journal.attach_snapshot(self.snapshot([], [])), [])
        self.assertEqual(self.row(), ('DISPATCHED', None))

    def test_recovered_order_id_is_live_and_the_captured_one(self):
        for name, (returned, captured) in {
            'dry-run id': (dict(id='dry_run_1', status='open'), None),
            'zero id': (dict(id=0, status='open'), None),
            'other captured id': (dict(id=8001, status='open'), '8002'),
        }.items():
            with self.subTest(name):
                self.setUp()
                self.intent(state='ORDER_RETURNED', oid=captured)
                self.wire('ADOPTED', returned)
                self.refused('daily_recovered_order_environment', lambda: self.journal.attach_snapshot(self.snapshot()))
                self.assertEqual(self.row(), ('ORDER_RETURNED', captured))
        self.setUp()
        self.intent(state='ORDER_RETURNED', oid='8001')
        self.wire('ADOPTED', dict(id=8001, status='open'))
        self.assertEqual(self.journal.attach_snapshot(self.snapshot())[0]['order_id'], '8001')

    def test_wire_must_be_the_intent_s_own(self):
        cases = {
            'exit seed for an entry': dict(kind='EXIT'),
            'other pair in the seed': dict(pair='BNB/USDT:USDT'),
            'other symbol in the body': dict(symbol='BNB/USDT:USDT'),
            'other run in the body': dict(run='OTHER_NATIVE_RUN'),
        }
        for name, fields in cases.items():
            with self.subTest(name):
                self.setUp()
                self.intent(state='DISPATCHED')
                self.wire('ADOPTED', dict(id=8001, status='open'), **fields)
                self.refused('daily_wire_intent_binding', lambda: self.journal.attach_snapshot(self.snapshot()))
        self.setUp()
        self.intent(state='DISPATCHED', pair='BNB/USDT:USDT')
        self.wire('ADOPTED', dict(id=8001, status='open'))
        self.refused('daily_wire_intent_binding', lambda: self.journal.attach_snapshot(self.snapshot()))
        self.setUp()
        self.intent('qf-exit', 'EXIT:2', 'DISPATCHED')
        self.wire('ADOPTED', dict(id=8002, status='canceled', filled='0'), request='qf-exit', kind='EXIT')
        self.journal.attach_snapshot(self.snapshot())
        self.assertEqual(self.row('qf-exit'), ('DISPATCHED', None))

    def test_two_wire_originals_for_one_intent_are_refused(self):
        self.intent(state='DISPATCHED')
        self.wire('ADOPTED', dict(id=8001, status='open'))
        self.wire('SENT')
        self.refused('daily_wire_original_ambiguous', lambda: self.journal.attach_snapshot(self.snapshot()))

    def test_venue_terminal_entry_without_fill_becomes_no_fill(self):
        for name, (status, filled, kind, state) in {
            'canceled with zero': ('canceled', '0', 'ENTRY', 'NO_FILL'),
            'expired without a fill field': ('expired', None, 'ENTRY', 'NO_FILL'),
            'rejected': ('rejected', 0, 'ENTRY', 'NO_FILL'),
            'canceled after a fill': ('canceled', '0.001', 'ENTRY', 'ORDER_RETURNED'),
            'still open': ('open', '0', 'ENTRY', 'ORDER_RETURNED'),
            'closed': ('closed', '0', 'ENTRY', 'ORDER_RETURNED'),
            'canceled exit': ('canceled', '0', 'EXIT', 'ORDER_RETURNED'),
        }.items():
            with self.subTest(name):
                self.setUp()
                self.now = SLOT + timedelta(minutes=5)
                request = 'qf-' + kind.lower()
                if kind == 'EXIT':
                    self.intent(state='BOUND', oid='7000')
                self.intent(request, kind, 'ORDER_RETURNED', oid='8001')
                returned = dict(id=8001, status=status)
                if filled is not None:
                    returned['filled'] = filled
                client = self.wire('ADOPTED', returned, request=request, kind=kind)
                self.journal.attach_snapshot(self.snapshot([], []))
                self.assertEqual(self.row(request), (state, '8001'))
                if state == 'NO_FILL':
                    self.assertEqual(self.evidence(request), dict(
                        request_id=request, cycle_id=self.cycle, phase='LIVE_VENUE_TERMINAL_ZERO_FILL',
                        config_sha256=self.journal.config_sha256, run_id=self.binding['run_id'],
                        wire_client_id=client, original_order_id='8001', at=self.now.isoformat()))
                else:
                    self.assertIsNone(self.evidence(request))

    def test_wire_confirmed_missing_order_becomes_no_create(self):
        self.intent(state='CREATE_ATTEMPTED')
        client = self.wire('ADOPTED_NO_ORDER', proof=self.proof())
        self.journal.attach_snapshot(self.snapshot([], []))
        self.assertEqual(self.row(), ('NO_CREATE', None))
        self.assertEqual(self.evidence(), dict(
            request_id='qf-entry', cycle_id=self.cycle, phase='LIVE_WIRE_CONFIRMED_NO_ORDER',
            config_sha256=self.journal.config_sha256, run_id=self.binding['run_id'],
            wire_client_id=client, original_order_id=None, at=SLOT.isoformat()))

    def test_missing_order_needs_its_terminal_proof(self):
        for name, proof in {
            'no proof': None,
            'not terminal': self.proof(terminal=False),
            'terminal not exactly true': self.proof(terminal=1),
            'other timestamp': self.proof(request_timestamp=1700000000001),
            'other receive window': self.proof(recvWindow=6000),
        }.items():
            with self.subTest(name):
                self.setUp()
                self.intent(state='DISPATCHED')
                self.wire('ADOPTED_NO_ORDER', proof=proof)
                self.refused('daily_wire_terminal_no_order_proof',
                             lambda: self.journal.attach_snapshot(self.snapshot([], [])))
                self.assertEqual(self.row(), ('DISPATCHED', None))

    def test_unsettled_or_mismatched_wire_states_stay_reserved(self):
        for name, (state, returned) in {
            'sent': ('SENT', None),
            'adopted without a returned order': ('ADOPTED', None),
            'no-order with a returned order': ('ADOPTED_NO_ORDER', dict(id=8001, status='canceled', filled='0')),
        }.items():
            with self.subTest(name):
                self.setUp()
                self.intent(state='DISPATCHED')
                self.wire(state, returned, proof=self.proof())
                self.journal.attach_snapshot(self.snapshot([], []))
                self.assertEqual(self.row(), ('DISPATCHED', None))
                self.assertIsNone(self.evidence())

    def test_only_an_adopted_wire_joins_a_returned_order_the_snapshot_holds(self):
        # The snapshot holds the returned order, so only the wire state decides.
        for state in ('SENT', 'ADOPTED_NO_ORDER'):
            with self.subTest(state):
                self.setUp()
                self.intent(state='DISPATCHED')
                self.wire(state, dict(id=8001, status='open', filled='0'), proof=self.proof())
                self.assertEqual(self.journal.attach_snapshot(self.snapshot()), [])
                self.assertEqual(self.row(), ('DISPATCHED', None))
                self.assertIsNone(self.evidence())

    def test_only_unresolved_intents_are_recovered(self):
        for state in ('BOUND', 'NO_CREATE', 'NO_FILL'):
            with self.subTest(state):
                self.setUp()
                self.intent(state=state)
                self.wire('ADOPTED_NO_ORDER', proof=self.proof(terminal=False))
                self.journal.attach_snapshot(self.snapshot([], []))
                self.assertEqual(self.row(), (state, None))

    def test_existing_evidence_is_kept(self):
        self.intent(state='DISPATCHED')
        self.sql("INSERT INTO daily_native_no_create VALUES('qf-entry','earlier')")
        self.wire('ADOPTED_NO_ORDER', proof=self.proof())
        self.journal.attach_snapshot(self.snapshot([], []))
        self.assertEqual(self.row(), ('NO_CREATE', None))
        self.assertEqual(self.sql('SELECT body FROM daily_native_no_create'), [('earlier',)])

    def test_recovery_reads_every_page_of_unresolved_intents(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            for n in range(130):
                request = f'qf-{n:03d}'
                c.execute("INSERT INTO daily_native_intents VALUES(?,?,'ENTRY',?,'DISPATCHED',NULL)",
                          (request, f'cycle-{n}', encoded({'pair': self.pair})))
        for n in range(130):
            self.wire('ADOPTED_NO_ORDER', request=f'qf-{n:03d}', proof=self.proof())
        self.journal.attach_snapshot(self.snapshot([], []))
        self.assertEqual(set(self.states().values()), {'NO_CREATE'})
        self.assertEqual(self.sql('SELECT COUNT(*) FROM daily_native_no_create'), [(130,)])



if __name__ == '__main__':
    unittest.main()
