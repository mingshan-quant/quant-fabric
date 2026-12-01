"""Diagnostic association in the existing EntryGuard control DB.

No default installation, keys, network client, service, timer, trading SQLite
writes or invented order IDs. The process callback and existing account/risk
gate authorize entry. LIVE recovery joins adopted original wire receipts.
"""
from contextlib import closing
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import functools
import hashlib
import inspect
import json
from pathlib import Path
import re
import sqlite3
import stat

from executor.daily_probe_ctl import Blocked, PAIRS, WINDOW, JST, business_day, dec, encoded, utc, validate_config
from executor.position_policy import is_dynamic
from executor.execution_environment import environment, exchange_mode_matches, order_id_valid

INSTALLED_SOURCE_SHA256 = {
    'exchange': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb',
    'bot': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294'}


def need(ok, reason):
    if not ok:
        raise Blocked(reason)


class DailyNativeIntents:
    def __init__(self, db, config, binding, *, clock=None):
        validate_config(config)
        need(config['mode'] == environment(binding)
             and config['native_run_id'] == binding['run_id'], 'native_intents_environment_binding')
        self.config = json.loads(encoded(config))
        self.binding = dict(binding)
        self.config_sha256 = hashlib.sha256(encoded(config).encode()).hexdigest()
        need(binding.get('daily_config_sha256') == self.config_sha256, 'native_daily_config_hash')
        self.db = Path(db).absolute()
        need(self.db.name == 'entry_attempts.sqlite3' and self.db.resolve() == self.db
             and self.db.is_file() and not self.db.is_symlink(), 'existing_EntryGuard_database_required')
        st = self.db.stat()
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'physical_EntryGuard_database_required')
        self.context = ContextVar('qf_daily_native_request', default=None)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        with closing(sqlite3.connect(self.db)) as c, c:
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            need({'signals', 'order_bindings'} <= tables, 'existing_EntryGuard_schema_required')
            identity = encoded({'config_sha256': self.config_sha256, 'run_id': binding['run_id'],
                                'package_sha256': binding['package_sha256'], 'mode': config['mode']})
            if 'daily_native_identity' in tables:
                existing = c.execute('SELECT body FROM daily_native_identity WHERE id=1').fetchone()
                need(existing and existing[0] == identity, 'native_control_journal_identity_changed')
            c.executescript('''
                CREATE TABLE IF NOT EXISTS daily_native_identity (id INTEGER PRIMARY KEY CHECK(id=1),body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS daily_native_intents (
                  request_id TEXT PRIMARY KEY, cycle_id TEXT NOT NULL, kind TEXT NOT NULL,
                  body TEXT NOT NULL, state TEXT NOT NULL, original_order_id TEXT UNIQUE,
                  UNIQUE(cycle_id,kind));
                CREATE TABLE IF NOT EXISTS daily_native_bindings (
                  request_id TEXT PRIMARY KEY, cycle_id TEXT NOT NULL, run_id TEXT NOT NULL,
                  package_sha256 TEXT NOT NULL, config_sha256 TEXT NOT NULL, kind TEXT NOT NULL,
                  pair TEXT NOT NULL, order_id TEXT NOT NULL UNIQUE, trade_id INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS daily_native_no_create (request_id TEXT PRIMARY KEY, body TEXT NOT NULL);
            ''')
            c.execute('INSERT OR IGNORE INTO daily_native_identity VALUES(1,?)', (identity,))

    def entry_window(self):
        now = utc(self.clock())
        hour,minute=map(int,self.config['slot_jst'].split(':'))
        slot = now.astimezone(JST).replace(hour=hour, minute=minute, second=0, microsecond=0)
        window=self.config['window']
        return utc(window['valid_from']) <= now < utc(window['valid_until']) and slot <= now < slot + timedelta(seconds=self.config['entry_window_s'])

    def lookup(self, request_id):
        with closing(sqlite3.connect(self.db)) as c:
            row = c.execute('SELECT body,state,original_order_id FROM daily_native_intents WHERE request_id=?', (request_id,)).fetchone()
        return None if row is None else {'body': json.loads(row[0]), 'state': row[1],
                                        'original_order_id': row[2], 'resubmission': False}

    def dispatch_once(self, *, request_id, cycle_id, kind, pair, params, call_native, entry_authorized=False):
        need(type(request_id) is str and re.fullmatch(r'qf-[A-Za-z0-9_-]{1,30}', request_id)
             and type(cycle_id) is str and 0 < len(cycle_id) <= 160 and (kind == 'ENTRY' or kind == 'EXIT' or re.fullmatch(r'EXIT:[1-9][0-9]{0,1}', kind))
             and (is_dynamic(self.binding) or pair in PAIRS) and pair in self.binding['pairs'], 'native_frozen_daily_intent_fields')
        expected_params = {'amount', 'max_notional'} if kind == 'ENTRY' else {'amount'}
        need(type(params) is dict and set(params) == expected_params
             and all(type(v) is str and 0 < len(v) <= 80 and dec(v) > 0 for v in params.values()),
             'native_frozen_params_fields')
        body = {'request_id': request_id, 'cycle_id': cycle_id, 'kind': kind, 'pair': pair,
                'params': params, 'run_id': self.binding['run_id'],
                'package_sha256': self.binding['package_sha256'], 'config_sha256': self.config_sha256}
        raw = encoded(body)
        need(len(raw.encode()) <= 8192, 'native_intent_body_bound')
        with closing(sqlite3.connect(self.db, timeout=2)) as c, c:
            c.execute('PRAGMA synchronous=FULL')
            c.execute('BEGIN IMMEDIATE')
            old = c.execute('SELECT body FROM daily_native_intents WHERE request_id=?', (request_id,)).fetchone()
            if old:
                need(old[0] == raw, 'native_existing_request_binding_changed')
                return self.lookup(request_id)
            if kind == 'ENTRY':
                need(entry_authorized is True and self.entry_window(), 'native_daily_entry_disabled_or_window_closed')
                day = business_day(self.clock())
                expected_cycle = self.config['mode'] + ':' + self.config['account_id'] + ':' + day + ':1'
                need(cycle_id == expected_cycle, 'native_daily_cycle_identity_changed')
            else:
                entry = c.execute("SELECT original_order_id FROM daily_native_intents WHERE cycle_id=? AND kind='ENTRY'", (cycle_id,)).fetchone()
                need(entry and entry[0], 'native_exit_entry_original_id_unknown')
            try:
                c.execute('INSERT INTO daily_native_intents VALUES(?,?,?,?,?,NULL)',
                          (request_id, cycle_id, kind, raw, 'DISPATCHED'))
            except sqlite3.IntegrityError:
                raise Blocked('native_cycle_kind_already_dispatched') from None
        # The original process already owns worker.lock. The callback stays in
        # that same thread/lock; no controller thread or exchange POST here.
        token = self.context.set(request_id)
        try:
            call_native()
        except Exception:
            # Original callback may have sent an order. Never replay it.
            return {**self.lookup(request_id), 'native_callback': 'UNKNOWN_NO_RESUBMIT'}
        finally:
            self.context.reset(token)
        return self.lookup(request_id)

    def before_create(self, kwargs):
        request = self.context.get()
        with closing(sqlite3.connect(self.db, timeout=2)) as c, c:
            c.execute('PRAGMA synchronous=FULL')
            c.execute('BEGIN IMMEDIATE')
            if request is None:
                if kwargs.get('reduceOnly') is True:
                    return  # existing stock management never loses authority
                unresolved = c.execute("SELECT 1 FROM daily_native_intents WHERE state NOT IN ('BOUND','NO_CREATE','NO_FILL') LIMIT 1").fetchone()
                need(not unresolved, 'native_unresolved_daily_intent_blocks_new_exposure')
                return
            row = c.execute('SELECT body,state,original_order_id FROM daily_native_intents WHERE request_id=?', (request,)).fetchone()
            need(row and row[1] == 'DISPATCHED' and row[2] is None, 'native_create_already_attempted')
            body = json.loads(row[0])
            need(kwargs['pair'] == body['pair'], 'native_create_pair_binding')
            if body['kind'] == 'ENTRY':
                need(self.entry_window() and kwargs.get('reduceOnly') is not True and kwargs['side'] == 'buy'
                     and kwargs.get('initial_order') is not False and kwargs['ordertype'] == 'market' and (is_dynamic(self.binding) or dec(kwargs['leverage']) == 1)
                     and dec(kwargs['amount']) == dec(body['params']['amount'])
                     and 0 < dec(kwargs['amount']) * dec(kwargs['rate']) <= (dec(body['params']['max_notional']) if is_dynamic(self.binding) else min(dec(body['params']['max_notional']), dec(50), dec(self.config['capital_usdt']) * dec('.10'))),
                     'native_entry_one_times_fifty_cap')
            else:
                need(kwargs.get('reduceOnly') is True and kwargs['side'] == 'sell'
                     and dec(kwargs['amount']) == dec(body['params']['amount']), 'native_exit_reduce_only_required')
            c.execute("UPDATE daily_native_intents SET state='CREATE_ATTEMPTED' WHERE request_id=?", (request,))

    def capture_returned_order(self, kwargs, order):
        request = self.context.get()
        if request is None:
            return
        oid = str(order['id'])
        need(order_id_valid(oid,self.binding['mode']), 'native_order_environment_mismatch')
        with closing(sqlite3.connect(self.db, timeout=2)) as c, c:
            c.execute('PRAGMA synchronous=FULL')
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT body,state,original_order_id FROM daily_native_intents WHERE request_id=?', (request,)).fetchone()
            need(row and row[1] == 'CREATE_ATTEMPTED' and row[2] is None
                 and json.loads(row[0])['pair'] == kwargs['pair'], 'native_return_binding_changed')
            c.execute("UPDATE daily_native_intents SET original_order_id=?,state='ORDER_RETURNED' WHERE request_id=?", (oid, request))

    def wrap_create_order(self, original, *, blocked_error=Blocked):
        @functools.wraps(original)
        def create(exchange, **kwargs):
            try:
                need(exchange_mode_matches(self.binding,exchange._config), 'native_association_environment_mismatch')
                self.before_create(kwargs)
                result = original(exchange, **kwargs)
                self.capture_returned_order(kwargs, result)
                return result
            except Blocked as error:
                raise blocked_error(str(error)) from None
        return create

    def attach_snapshot(self, snapshot):
        """Only join captured original ID to validated native collector output."""
        need(snapshot.get('source') == 'native_freqtrade_sqlite_readonly'
             and snapshot.get('snapshot_sha256'), 'native_existing_collector_required')
        orders = {str(o['order_id']): o for o in snapshot['orders']}
        trades = {t['id']: t for t in snapshot['trades']}
        need(len(orders) == len(snapshot['orders']) and len(trades) == len(snapshot['trades']), 'native_original_ids_ambiguous')
        with closing(sqlite3.connect(self.db, timeout=2)) as c, c:
            c.execute('BEGIN IMMEDIATE')
            if self.binding['mode'] == 'LIVE':
                self.recover_live_receipts(c, orders)
            rows = c.execute('SELECT request_id,cycle_id,kind,body,original_order_id FROM daily_native_intents LIMIT 4097').fetchall()
            need(len(rows) <= 4096, 'native_intent_history_bound')
            for request, cycle, kind, raw, oid in rows:
                if oid is None or oid not in orders:
                    continue
                body = json.loads(raw); order = orders[oid]; trade = trades.get(order['ft_trade_id'])
                entry = c.execute("SELECT request_id FROM daily_native_intents WHERE cycle_id=? AND kind='ENTRY'", (cycle,)).fetchone()
                need(trade and entry and trade['pair'] == order['ft_pair'] == body['pair']
                     and trade['strategy'] == self.binding['strategy_class'] and trade.get('enter_tag') == entry[0],
                     'native_original_order_trade_binding')
                values = (request, cycle, body['run_id'], body['package_sha256'], body['config_sha256'], kind, body['pair'], oid, trade['id'])
                previous = c.execute('SELECT * FROM daily_native_bindings WHERE request_id=?', (request,)).fetchone()
                need(previous is None or previous == values, 'native_unknown_mapping_never_overwritten')
                if previous is None:
                    c.execute('INSERT INTO daily_native_bindings VALUES(?,?,?,?,?,?,?,?,?)', values)
                c.execute("UPDATE daily_native_intents SET state='BOUND' WHERE request_id=?", (request,))
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute('SELECT * FROM daily_native_bindings ORDER BY request_id')]

    def recover_live_receipts(self, c, orders):
        """Join only adopted wire originals; an unresolved send stays reserved."""
        after = ''
        while True:
            rows = c.execute("SELECT request_id,cycle_id,kind,body,original_order_id FROM daily_native_intents "
                "WHERE state IN ('DISPATCHED','CREATE_ATTEMPTED','ORDER_RETURNED') AND request_id>? "
                "ORDER BY request_id LIMIT 64", (after,)).fetchall()
            if not rows: return
            after = rows[-1][0]
            for request, cycle, kind, raw, captured_oid in rows:
                intent = json.loads(raw)
                wire = c.execute("SELECT w.client_id,w.body,w.seed,w.state,w.returned,n.proof "
                                 "FROM live_wire_v1 w LEFT JOIN live_wire_no_orders_v1 n USING(client_id) "
                                 "WHERE json_extract(w.seed,'$.daily_request_id')=? LIMIT 2", (request,)).fetchall()
                need(len(wire) <= 1, 'daily_wire_original_ambiguous')
                if not wire:
                    continue
                client, body, seed, state, returned, proof = wire[0]
                body, seed = json.loads(body), json.loads(seed)
                expected_kind = 'ENTRY' if kind == 'ENTRY' else 'EXIT'
                need(seed['daily_request_id'] == request and seed['kind'] == expected_kind
                     and seed['pair'] == intent['pair'] == body['symbol']
                     and body['run_id'] == self.binding['run_id'],
                     'daily_wire_intent_binding')
                phase = None
                oid = None
                if state == 'ADOPTED' and returned is not None:
                    order = json.loads(returned)
                    oid = str(order['id'])
                    need(order_id_valid(oid, self.binding['mode']) and captured_oid in (None, oid),
                         'daily_recovered_order_environment')
                    if oid in orders:
                        c.execute("UPDATE daily_native_intents SET original_order_id=?,state='ORDER_RETURNED' "
                                  "WHERE request_id=? AND original_order_id IS NULL", (oid, request))
                        continue
                    if (kind == 'ENTRY' and order['status'] in ('canceled', 'expired', 'rejected')
                            and dec(order.get('filled') or 0) == 0):
                        phase = 'LIVE_VENUE_TERMINAL_ZERO_FILL'
                elif state == 'ADOPTED_NO_ORDER' and returned is None:
                    evidence = json.loads(proof) if proof is not None else {}
                    need(evidence.get('terminal') is True
                         and evidence.get('request_timestamp') == body['params']['timestamp']
                         and evidence.get('recvWindow') == body['params']['recvWindow'],
                         'daily_wire_terminal_no_order_proof')
                    phase = 'LIVE_WIRE_CONFIRMED_NO_ORDER'
                if phase is None:
                    continue
                evidence = encoded(dict(request_id=request, cycle_id=cycle, phase=phase,
                    config_sha256=self.config_sha256, run_id=self.binding['run_id'],
                    wire_client_id=client, original_order_id=oid, at=self.clock().isoformat()))
                c.execute('INSERT OR IGNORE INTO daily_native_no_create VALUES(?,?)', (request, evidence))
                c.execute("UPDATE daily_native_intents SET original_order_id=?,state=? WHERE request_id=?",
                          (oid, 'NO_FILL' if oid is not None else 'NO_CREATE', request))


def install_association(exchange_class, bot_class, journal, *, activate=False):
    if activate is not True:
        return {'installed': False, 'reason': 'DISABLED_DEFAULT'}
    need(isinstance(journal, DailyNativeIntents), 'native_test_journal_required')
    original = exchange_class.create_order
    hashes = INSTALLED_SOURCE_SHA256
    from executor.account_native_client import hub_engine_for, native_hub_engine
    if hub_engine_for(journal.binding.get('freqtrade_version_required')) is not None:
        sdk = native_hub_engine(journal.binding)['sdk_sha256']
        hashes = {'exchange': sdk['exchange/exchange.py'], 'bot': sdk['freqtradebot.py']}
    for kind, function in (('exchange', original), ('bot', bot_class.execute_entry)):
        path = Path(inspect.getsourcefile(function)).absolute()
        need(path.resolve() == path and path.is_file()
             and hashlib.sha256(path.read_bytes()).hexdigest() == hashes[kind],
             'native_installed_source_mismatch')
    need(list(inspect.signature(original).parameters) == ['self','pair','ordertype','side','amount','rate',
         'leverage','time_in_force','reduceOnly','initial_order'], 'native_create_order_prototype_changed')
    from freqtrade.exceptions import DependencyException
    exchange_class.create_order = journal.wrap_create_order(original, blocked_error=DependencyException)
    return {'installed': True, 'mode': journal.config['mode'], 'source_sha256': dict(hashes)}
