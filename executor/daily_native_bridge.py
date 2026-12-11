"""Opt-in diagnostic bridge in the original Freqtrade worker.

The bootstrap owns worker.lock. TEST and LIVE orders use that bot, EntryGuard,
account permit, exchange and ORM. LIVE can share the existing strategy worker.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import fcntl
import functools
import hashlib
import json
import os
from pathlib import Path
from executor.position_policy import RULE_PROBE,is_dynamic,native_plan
import re
import sqlite3
import stat
import threading

from executor.daily_probe_ctl import (
    Blocked, Controller, Incompatible, PAIRS, WINDOW, dec, encoded, minimum_order,
    JST, business_day, next_slot, stamp, utc, validate_config,
)
from executor.daily_native_intents import DailyNativeIntents, install_association


def need(ok, reason):
    if not ok:
        raise Blocked(reason)


def read_protected(path, *, owner=0, limit=16384):
    """Fixed trusted configuration/control; no symlink, FIFO or oversized read."""
    p = Path(path)
    need(p.is_absolute() and p.parent.resolve() == p.parent, 'physical_control_parent')
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_uid == owner and st.st_nlink == 1
             and not st.st_mode & 0o022 and st.st_size <= limit, 'protected_control_file')
        raw = os.read(fd, limit + 1)
        need(len(raw) <= limit, 'control_file_bound')
    finally:
        os.close(fd)
    def pairs(rows):
        out = {}
        for k, v in rows:
            need(k not in out, 'duplicate_control_key')
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(Blocked('nonfinite_control')))


def validate_command(value, config, now):
    required = {'schema_version','command_id','config_sha256','mode','account_id',
                'writer_id','native_run_id','enabled','issued_at','next_slot'}
    need(type(value) is dict and set(value) == required and type(value['schema_version']) is int
         and value['schema_version'] == 1 and type(value['enabled']) is bool
         and type(value['command_id']) is str and re.fullmatch('[0-9a-f]{32}', value['command_id']),
         'daily_command_fields')
    need(config['mode'] == value['mode']
         and value['config_sha256'] == hashlib.sha256(encoded(config).encode()).hexdigest()
         and all(value[k] == config[k] for k in ('account_id','writer_id','native_run_id')),
         'daily_command_identity')
    issued = utc(value['issued_at'])
    need(issued <= now, 'future_daily_command')
    expected = stamp(max(next_slot(issued,config['slot_jst']), utc(config['window']['valid_from']))) if value['enabled'] else None
    need(value['next_slot'] == expected, 'next_future_slot_only')
    if value['enabled']:
        need(utc(expected) < utc(config['window']['valid_until']), 'daily_command_window_expired')
    return value


def registered_daily_entry(binding, config, command, *, client_id, pair, slot, now):
    """Bind the existing S23 protected command to its current priced entry."""
    validate_config(config)
    validate_command(command, config, now)
    now, slot = utc(now), utc(slot)
    rolled = now.astimezone(JST)
    hour, minute = map(int, config['slot_jst'].split(':'))
    current_slot = rolled.replace(hour=hour, minute=minute, second=0, microsecond=0)
    window = config['window']
    cycle = f"{config['mode']}:{config['account_id']}:{business_day(slot)}:1"
    expected_client = 'qf-dp-' + hashlib.sha256(cycle.encode()).hexdigest()[:24]
    scope = binding['account_gate_scope']
    need(binding['mode'] == config['mode'] == 'LIVE'
         and binding['daily_execution_role'] == 'OWNER_DAILY_DIAGNOSTIC'
         and binding['run_id'] == config['native_run_id'] and scope['account_id'] == config['account_id']
         and scope['account_policy']['algorithm'] == RULE_PROBE
         and config['account_policy'] == scope['account_policy']
         and pair in binding['pairs'] and config['pair'] in ('AUTO', pair)
         and command['config_sha256'] == binding['daily_config_sha256']
         and command['enabled'] and slot == current_slot and client_id == expected_client
         and utc(window['valid_from']) <= utc(command['next_slot']) <= slot <= now < utc(window['valid_until'])
         and now < slot + timedelta(seconds=min(window['entry_window_s'], scope['signal_ttl_seconds'])),
         'unbound_registered_daily_entry')
    return {'command_id':command['command_id'], 'config_sha256':command['config_sha256'], 'slot':stamp(slot)}


class WorkerLease:
    """Validate the original already-held worker lock; do not acquire another."""
    def __init__(self, stream, expected_path):
        self.stream, self.path = stream, Path(expected_path)
        self.pid, self.thread = os.getpid(), threading.get_ident()
        self.identity = self._stat()
        self.verify()

    def _stat(self):
        st = os.fstat(self.stream.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid(), 'native_worker_lock_file')
        pt = self.path.lstat()
        need(self.path.resolve() == self.path and not self.path.is_symlink()
             and (pt.st_dev,pt.st_ino) == (st.st_dev,st.st_ino), 'native_worker_lock_path')
        return st.st_dev, st.st_ino

    def verify(self):
        need((os.getpid(),threading.get_ident()) == (self.pid,self.thread)
             and self._stat() == self.identity, 'original_worker_thread_required')
        fd = os.open(self.path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            fcntl.flock(fd, fcntl.LOCK_UN)
            raise Blocked('original_worker_lock_not_held')
        finally:
            os.close(fd)


class NativeWriter:
    """Call only the bot/ORM already owned by this bootstrap worker."""
    def __init__(self, runtime, bot, *, collect, quotes, trade_get, commit, exit_check):
        self.runtime, self.bot = runtime, bot
        self.collect, self.quotes = collect, quotes
        self.trade_get, self.commit, self.exit_check = trade_get, commit, exit_check
        self.last = None

    @property
    def requires_account_permit(self):
        return self.runtime.account is not None

    def prepare_account(self, connection, run, request, snapshot):
        account = self.runtime.account
        rate = dec(snapshot['ask'])
        fee = max(Decimal(0), dec(self.bot.exchange.get_fee(
            symbol=snapshot['pair'], taker_or_maker='taker')))
        row = account.row(connection, run['entry_id'])
        prior = row['body'] if row else None
        if prior and prior.get('position_plan') is not None:
            request.update(position_plan=prior['position_plan'],leverage=prior['leverage'])
        plan = prior.get('order_plan') if prior else None
        if plan is not None:
            need(plan['ordertype'] == 'market', 'daily_original_market_plan_required')
            current = dec(plan['amount']) * rate
            if (current > dec(plan['notional']) or fee > dec(plan['fee_rate'])
                    or dec(request['amount']) > dec(plan['amount'])):
                return False  # Same REQUESTED client; no journal dispatch/signal consumption.
            request.update(amount=plan['amount'], notional=str(current),
                margin=str(current/dec(prior['leverage'])))
        elif prior:
            if (dec(request['notional']) > dec(prior['notional'])
                    or 'fee_rate' in prior and fee > dec(prior['fee_rate'])):
                return False
        else:
            signed = request.get('commission_quote')
            if signed is not None:
                if fee > dec(signed['fee_rate']):
                    raise Blocked('native_daily_fee_above_protected_quote')
                fee = dec(signed['fee_rate'])
            plan = dict(amount=request['amount'], price=str(rate), notional=request['notional'],
                        fee_rate=str(fee), ordertype='market')
        quote = prior.get('commission_quote') if prior else request.get('commission_quote')
        try:
            return account.predispatch(connection, client_id=run['entry_id'], slot=run['slot'],
                pair=snapshot['pair'], notional=plan['notional'] if plan else request['notional'],
                fee_rate=plan['fee_rate'] if plan else str(fee), order_plan=plan,
                position_plan=request.get('position_plan'),
                **({'commission_quote': quote} if quote is not None else {}))
        except ValueError as error:
            if quote is not None and str(error) == 'commission_quote_expired':
                raise Blocked('commission_quote_expired') from error
            raise

    def abort_account(self, connection, run, reason):
        if self.runtime.account is not None:
            return self.runtime.account.abort(connection,run['entry_id'],reason)

    def _cycle(self, request):
        with closing(sqlite3.connect(self.runtime.guard.db)) as c:
            rows = c.execute("SELECT body FROM daily_probe_cycles WHERE "
                             "json_extract(body,'$.entry_id')=? OR json_extract(body,'$.exit_id')=?",
                             (request, request)).fetchall()
        found = [json.loads(r[0]) for r in rows]
        need(len(found) == 1, 'existing_daily_cycle_required')
        return found[0]

    def _snapshot(self, *, attach=True):
        self.runtime.lease.verify()
        s = self.collect(self.runtime.guard.state, self.runtime.binding)
        need(s['source'] == 'native_freqtrade_sqlite_readonly', 'original_native_collector_required')
        if attach:
            rows = self.runtime.journal.attach_snapshot(s)
        else:
            with closing(sqlite3.connect(self.runtime.guard.db)) as c:
                c.row_factory = sqlite3.Row
                rows = [dict(r) for r in c.execute('SELECT * FROM daily_native_bindings LIMIT 129')]
                need(len(rows) <= 128,'daily_binding_history_bound')
        return s, rows

    def observe(self, *, pair, client_ids):
        self.entry_client_id=client_ids[0]
        s, rows = self._snapshot(attach=False)
        need(len(client_ids) == 2 and len(set(client_ids)) == 2, 'daily_two_intent_ids')
        by_id = {str(o['order_id']):o for o in s['orders']}
        trades = {t['id']:t for t in s['trades']}
        entry_row = next((r for r in rows if r['request_id'] == client_ids[0]), None)
        if pair == 'AUTO':
            pair = entry_row['pair'] if entry_row else self._choose_pair(
                exclude={t['pair'] for t in s['trades'] if t['is_open']})
        need((is_dynamic(self.runtime.binding) or pair in PAIRS) and pair in self.runtime.binding['pairs'], 'signed_pair_binding')
        orders = {}
        entry_trade = None
        for request in client_ids:
            candidates = [r for r in rows if r['request_id'] == request or
                          request == client_ids[1] and r['request_id'].startswith(request + '-')]
            if not candidates:
                continue
            actual = []
            for row in candidates:
                order = by_id.get(row['order_id']); trade = trades.get(row['trade_id'])
                if order is None or trade is None:
                    continue
                need(trade['enter_tag'] == client_ids[0] and trade['pair'] == pair
                     and not trade['is_short'] and trade['strategy'] == self.runtime.binding['strategy_class']
                     and order['ft_trade_id'] == trade['id'] and order['ft_pair'] == pair,
                     'original_daily_trade_identity')
                expected_side = 'buy' if request == client_ids[0] else 'sell'
                need(order['ft_order_side'] == expected_side, 'original_daily_order_side')
                filled, amount = dec(order['filled']), dec(order['amount'])
                need(0 <= filled <= amount and type(order['ft_is_open']) in (bool,int)
                     and bool(order['ft_is_open']) == (order['status'] == 'open'), 'native_order_state_unknown')
                actual.append((row,order,trade,filled,amount))
            if not actual:
                continue
            if request == client_ids[0]:
                need(len(actual) == 1, 'one_initial_entry_only')
                entry_trade = actual[0][2]
            need(len({a[2]['id'] for a in actual}) == 1, 'exit_child_trade_mismatch')
            pending = any(bool(a[1]['ft_is_open']) for a in actual)
            filled = sum((a[3] for a in actual), Decimal(0))
            raw = actual[-1][1]
            normalized = ('PARTIALLY_FILLED' if filled else 'OPEN') if pending else (
                'FILLED' if (request == client_ids[0] and filled == actual[0][4] and filled > 0)
                or (request == client_ids[1] and filled > 0 and not actual[-1][2]['is_open'])
                else {'canceled':'CANCELED','expired':'EXPIRED','rejected':'REJECTED','closed':'TERMINAL_PARTIAL'}.get(raw['status']))
            need(normalized is not None, 'native_order_status_unknown')
            orders[request] = dict(order_id=raw['order_id'],order_ids=[a[1]['order_id'] for a in actual],
                                   trade_id=actual[-1][2]['id'], status=normalized,filled=str(filled))
        opened = [t for t in s['trades'] if t['is_open']]
        pending_entry = any(o['ft_pair']==pair and o['ft_order_side'] == 'buy' and o['ft_is_open'] for o in s['orders'])
        known_orders = {r['order_id'] for r in rows}
        if self.runtime.binding.get('account_execution_role')=='ORIGINAL_STRATEGY':
            # Normal positions belong to this same bot. They are not foreign
            # and cannot prevent the diagnostic's own exits/reconciliation.
            with closing(sqlite3.connect(self.runtime.guard.db)) as c:
                for order in s['orders']:
                    if c.execute('SELECT 1 FROM order_bindings WHERE pair=? AND order_id=?',
                            (order['ft_pair'],str(order['order_id']))).fetchone():
                        known_orders.add(str(order['order_id']))
        unknown_open = any(o['ft_is_open'] and str(o['order_id']) not in known_orders for o in s['orders'])
        foreign = unknown_open or any((not entry_trade or t['id'] != entry_trade['id'])
            and (self.runtime.binding.get('account_execution_role')!='ORIGINAL_STRATEGY'
                 or t['strategy']!=self.runtime.binding['strategy_class'] or t['pair']not in self.runtime.binding['pairs'])
            for t in opened)
        pending_entry |= any(t['pair']==pair and (not entry_trade or t['id']!=entry_trade['id']) for t in opened)
        position = dec(entry_trade['amount']) if entry_trade and entry_trade['is_open'] and dec(orders[client_ids[0]]['filled']) > 0 else Decimal(0)
        gate = self.runtime.read_entry_gate()
        now = utc(self.runtime.clock())
        risk = gate.get('account_gate',{}) if self.runtime.account is not None else gate
        risk_day = risk.get('risk_day_utc') if self.runtime.account is not None else risk.get('risk_date')
        result = dict(execution_path='FREQTRADE_NATIVE',mode=self.runtime.config['mode'],pair=pair,
            run_id=self.runtime.binding['run_id'],writer_id=self.runtime.config['writer_id'],
            account_id=self.runtime.config['account_id'],observed_at=stamp(now),orders=orders,
            position_amount=str(position),position_entry_client_id=client_ids[0] if position else None,
            pending_entry=pending_entry,reconciled=not foreign,
            market_ready=False,kill_switch=self.runtime.entry_block_reason is not None or not self.runtime.guard.allow(now=now)[0],
            equity=risk.get('equity'),day_start_equity=risk.get('day_start_equity'),
            peak_equity=risk.get('peak_equity'),risk_day_utc=risk_day,
            snapshot_sha256=s['snapshot_sha256'],cost_receipt='UNKNOWN')
        if not foreign:
            try:
                q = self.quotes([pair])[pair]
                rate = dec(self.bot.exchange.get_rate(pair, side='entry', is_short=False, refresh=True))
                need(0 <= (utc(self.runtime.clock()) - utc(q['observed_at'])).total_seconds() <= 15
                     and dec(q['mark']) * dec('.99') <= rate <= dec(q['mark']) * dec('1.01'), 'native_quote_stale_or_divergent')
                result.update(ask=str(rate),quote_at=q['observed_at'],quote_sha256=q['raw_sha256'],
                    available_usdt=str(self.bot.wallets.get_available_stake_amount()),market_ready=True)
                # A matching observer snapshot is required for new risk only.
                if gate.get('snapshot_sha256') != s['snapshot_sha256']:
                    result['market_ready'] = False
            except Exception:
                result['market_ready'] = False
        self.last = result
        return result

    def _choose_pair(self, *, exclude=frozenset()):
        if is_dynamic(self.runtime.binding) and getattr(self,'entry_client_id',None):
            with closing(sqlite3.connect(self.runtime.guard.db))as c:
                prior=self.runtime.account.row(c,self.entry_client_id)
            if prior is not None:return prior['body']['pair']
        choices=self.runtime.binding['pairs'] if is_dynamic(self.runtime.binding) else PAIRS
        signed = set(choices).intersection(self.runtime.binding['pairs'])
        need(not signed or not signed.issubset(exclude), 'daily_pairs_temporarily_occupied')
        failures = []
        for pair in choices:
            if pair in exclude:
                failures.append(pair+':ORDINARY_POSITION_PRESENT');continue
            if pair not in self.runtime.binding['pairs']:
                failures.append(pair + ':NOT_SIGNED'); continue
            # An unavailable quote or unknown native failure is not a fallback.
            q = self.quotes([pair])[pair]
            rate = dec(self.bot.exchange.get_rate(pair, side='entry', is_short=False, refresh=True))
            need(0 <= (utc(self.runtime.clock())-utc(q['observed_at'])).total_seconds() <= 15
                 and dec(q['mark'])*dec('.99') <= rate <= dec(q['mark'])*dec('1.01'), 'native_quote_stale_or_divergent')
            try:
                self._minimum(pair,rate,self.bot.wallets.get_available_stake_amount())
                return pair
            except Incompatible as error:
                failures.append(pair + ':' + str(error))
            except Blocked as error:
                # Funds are a fact of the account, not of this pair. Choosing the pair lets
                # the controller's minimum_order on the same snapshot refuse the entry as
                # SKIPPED with this reason; escaping here left the cycle PLANNED with an
                # UNKNOWN observation and no reason, retried on every step.
                if str(error) != 'native_available_funds_insufficient':
                    raise
                return pair
        raise Incompatible('no_signed_compatible_pair:' + ';'.join(failures))

    def _minimum(self, pair, rate, available):
        if is_dynamic(self.runtime.binding):
            if getattr(self,'entry_client_id',None):
                with closing(sqlite3.connect(self.runtime.guard.db))as c:
                    prior=self.runtime.account.row(c,self.entry_client_id)
                if prior is not None:
                    body=prior['body'];order=body['order_plan'];position=body['position_plan']
                    need(body['pair']==pair,'daily_frozen_pair_changed')
                    current=dec(order['amount'])*rate
                    # prepare_account checks the frozen budget before consuming
                    # the permit. A higher quote waits on the same REQUESTED
                    # row; it must not turn into an incompatible/aborted cycle.
                    return dict(amount=order['amount'],notional=str(current),
                        margin=str(current/dec(body['leverage'])),leverage=body['leverage'],position_plan=position)
            control = self.runtime.read_entry_gate()
            binding = self.runtime.binding
            extra = {}
            scope = binding['account_gate_scope']
            if binding['mode'] == 'LIVE' and scope['account_policy']['algorithm'] == RULE_PROBE:
                from executor.current_commission import check_quote
                self.runtime.authorize_entry()
                now = utc(self.runtime.clock())
                hour, minute = map(int, self.runtime.config['slot_jst'].split(':'))
                slot = now.astimezone(JST).replace(hour=hour, minute=minute, second=0, microsecond=0)
                proof = registered_daily_entry(binding,self.runtime.config,self.runtime.command(),
                    client_id=self.entry_client_id,pair=pair,slot=slot,now=now)
                quote = dict(control.get('commission_quotes', {}).get(pair) or {}, decided_at=stamp(now))
                try:
                    check_quote(binding, quote, pair, proof['slot'], now=now)
                except ValueError as error:
                    raise Blocked(str(error)) from error
                extra = dict(fee_rate=quote['fee_rate'], daily_diagnostic=proof)
            try:
                order,position=native_plan(self.bot,binding,control,pair,rate,'long','market',**extra)
            except ValueError as error:
                if extra and str(error) in ('dynamic_native_minimum_or_available_balance',
                    'dynamic_native_target_exceeds_tier','dynamic_liquidation_not_outside_stop'):
                    raise Incompatible(str(error)) from error
                raise
            result = dict(amount=order['amount'],notional=order['notional'],margin=position['margin'],
                leverage=position['leverage'],position_plan=position)
            if extra: result['commission_quote'] = quote
            return result
        market = self.bot.exchange.markets.get(pair)
        need(type(market) is dict and type(market.get('active')) is bool
             and type(market.get('linear')) is bool, 'native_market_metadata_unknown')
        if not market['active'] or not market['linear']:
            raise Incompatible('native_market_not_active_linear')
        # These two Binance markets are base-quantity contracts. Other contract
        # units need real engine evidence, rather than guessed conversion.
        need(market.get('contractSize') is not None and dec(market['contractSize']) > 0,'native_contract_unit_unknown')
        if dec(market['contractSize']) != 1:
            raise Incompatible('native_contract_unit_not_one')
        filters = market.get('info',{}).get('filters')
        need(type(filters) is list and len(filters) <= 64, 'native_filters_unknown')
        native_min = self.bot.exchange.get_min_pair_stake_amount(pair,float(rate),self.bot.strategy.stoploss,1.0)
        need(native_min is not None and dec(native_min) > 0, 'native_minimum_unknown')
        try:
            result = minimum_order(rate, filters + [{'filterType':'MIN_NOTIONAL','notional':str(native_min)}],
                                   self.runtime.config['capital_usdt'],1,dec(self.runtime.config['capital_usdt']))
        except Blocked as error:
            if str(error) in ('minimum_quantity_exceeds_filter','minimum_exceeds_owner_or_balance_cap'):
                raise Incompatible(str(error)) from None
            raise
        if dec(result['notional'])*dec('1.05') > min(dec(50),dec(self.runtime.config['capital_usdt'])*dec('.10')):
            raise Incompatible('native_dry_market_worst_fill_exceeds_cap')
        need(dec(result['margin']) <= dec(available), 'native_available_funds_insufficient')
        need(dec(self.bot.exchange.amount_to_precision(pair,float(result['amount']))) == dec(result['amount']),
             'native_amount_precision_mismatch')
        return result

    def minimum_order(self, snapshot):
        need(snapshot is self.last, 'original_native_observation_required')
        return self._minimum(snapshot['pair'],dec(snapshot['ask']),snapshot['available_usdt'])

    def enter_once(self, *, client_id, pair, amount, max_notional, leverage, direction):
        self.runtime.lease.verify()
        try: self.runtime.authorize_entry()
        except Exception:
            self.runtime.prove_no_create(client_id,'BEFORE_NATIVE_AUTHORIZATION')
            raise
        need((is_dynamic(self.runtime.binding) or leverage == 1) and direction == 'long' and self.last and self.last['pair'] == pair,
             'native_entry_binding')
        fresh = self.minimum_order(self.last)
        with closing(sqlite3.connect(self.runtime.guard.db)) as connection:
            row = self.runtime.account.row(connection, client_id) if self.runtime.account else None
        plan = row['body'].get('order_plan') if row else None
        request = fresh
        if plan is not None:
            need(dec(leverage)==dec(row['body']['leverage']),'daily_frozen_leverage_changed')
            current = dec(plan['amount']) * dec(self.last['ask'])
            need(plan['ordertype'] == 'market' and dec(fresh['amount']) <= dec(plan['amount'])
                 and current <= dec(plan['notional']), 'daily_frozen_market_cost_changed')
            request = dict(fresh,amount=plan['amount'], notional=str(current),margin=str(current/dec(leverage)))
        need(dec(request['amount']) == dec(amount) and dec(request['notional']) == dec(max_notional),
             'native_minimum_changed')
        cycle = self._cycle(client_id)
        def original_entry():
            result=self.bot.execute_entry(pair,float(dec(max_notional)/dec(leverage)),float(self.last['ask']),
                is_short=False,ordertype='market',enter_tag=client_id,leverage_=float(leverage))
            if result is False:
                prior=self.runtime.journal.lookup(client_id)
                if prior and prior['state']=='DISPATCHED' and prior['original_order_id'] is None:
                    self.runtime.prove_no_create(client_id,'ORIGINAL_ENTRY_RETURNED_FALSE_BEFORE_CREATE')
            return result
        return self.runtime.journal.dispatch_once(request_id=client_id,cycle_id=cycle['cycle'],kind='ENTRY',pair=pair,
            params={'amount':amount,'max_notional':max_notional},entry_authorized=True,
            call_native=original_entry)

    def _trade(self, cycle):
        s, rows = self._snapshot()
        row = next((r for r in rows if r['request_id'] == cycle['entry_id']),None)
        need(row is not None, 'native_entry_mapping_unknown')
        trade = self.trade_get(row['trade_id'])
        need(trade is not None and trade.id == row['trade_id'] and trade.pair == row['pair']
             and trade.enter_tag == cycle['entry_id'] and not trade.is_short, 'native_ORM_trade_binding')
        return trade, s

    def cancel_once(self, *, client_id, pair):
        self.runtime.lease.verify()
        cycle = self._cycle(client_id); trade, snapshot = self._trade(cycle)
        intent = self.runtime.journal.lookup(client_id)
        need(intent and intent['original_order_id'] and trade.pair == pair, 'native_cancel_original_ID_unknown')
        oid = intent['original_order_id']
        actual = [o for o in trade.orders if str(o.order_id) == oid]
        need(len(actual) == 1, 'native_cancel_original_ORM_order_unknown')
        order = self.bot.exchange.fetch_order(oid,pair)
        need(str(order['id']) == oid, 'native_cancel_query_ID_changed')
        with self.bot._exit_lock:
            result = self.bot.handle_cancel_enter(trade,order,actual[0],'R39_DAILY_DISABLE_OR_HOLD',replacing=False)
            self.commit()
        return {'original_order_id':oid,'cancel_result':result,'reconciled':False}

    def exit_once(self, *, client_id, pair, amount, reduce_only):
        self.runtime.lease.verify()
        cycle = self._cycle(client_id); trade, s = self._trade(cycle)
        need(reduce_only is True and trade.pair == pair and dec(trade.amount) == dec(amount) > 0,
             'native_exit_actual_remaining_only')
        need(not any(o['ft_trade_id'] == trade.id and o['ft_is_open'] for o in s['orders']), 'native_exit_existing_open_order')
        with self.bot._exit_lock:
            return self._dispatch_exit(cycle,trade,amount,
                lambda:self.bot.execute_trade_exit(trade,self.bot.exchange.get_rate(pair,side='exit',is_short=False,refresh=True),
                    self.exit_check(),exit_tag=client_id,ordertype='market',skip_custom_exit_price=True))

    def _dispatch_exit(self, cycle, trade, amount, callback):
        """Known terminal partial -> stable next child; UNKNOWN never creates."""
        s, rows = self._snapshot()
        oidmap = {str(o['order_id']):o for o in s['orders']}
        root = cycle['exit_id']; seq = 0
        while True:
            rid = root if seq == 0 else root + '-' + str(seq)
            prior = self.runtime.journal.lookup(rid)
            if prior is None: break
            if prior['state'] == 'NO_CREATE' and prior['original_order_id'] is None:
                seq += 1
                need(seq <= 16, 'native_partial_exit_child_cap')
                continue
            oid = prior['original_order_id']; order = oidmap.get(oid)
            if order is None or prior['state'] != 'BOUND' or order['ft_is_open']:
                return {**prior,'resubmission':False}
            need(order['ft_trade_id'] == trade.id and order['ft_order_side'] == 'sell', 'native_exit_child_binding')
            if not trade.is_open or dec(trade.amount) <= 0:
                return prior
            need(order['status'] in ('closed','canceled','expired','rejected'), 'native_exit_predecessor_unknown')
            seq += 1
            need(seq <= 16, 'native_partial_exit_child_cap')
        return self.runtime.journal.dispatch_once(request_id=rid,cycle_id=cycle['cycle'],
            kind='EXIT' if seq == 0 else 'EXIT:' + str(seq),pair=trade.pair,
            params={'amount':str(amount)},call_native=callback)


class DailyNativeRuntime:
    def __init__(self, config, binding, guard, worker_lock, *, command_path='/control/daily_enable.json',
                 clock=None, control_owner=0):
        validate_config(config)
        from executor.execution_environment import environment
        need(config['mode'] == environment(binding)
             and config['native_run_id'] == binding['run_id'], 'native_daily_environment_binding')
        need(binding.get('mode') != 'LIVE' or 'account_gate_scope' in binding,
             'native_live_daily_shared_account_required')
        need(binding.get('daily_execution_role') == 'OWNER_DAILY_DIAGNOSTIC','explicit_daily_diagnostic_role_required')
        need(binding.get('daily_config_sha256') == hashlib.sha256(encoded(config).encode()).hexdigest(), 'daily_binding_hash_before_write')
        self.config,self.binding,self.guard = config,dict(binding),guard
        self.clock = clock or (lambda:datetime.now(timezone.utc))
        self.command_path,self.control_owner = Path(command_path),control_owner
        self.lease = WorkerLease(worker_lock,Path(guard.state)/'worker.lock')
        dbst = Path(guard.db).lstat()
        need(Path(guard.db).resolve() == Path(guard.db) and stat.S_ISREG(dbst.st_mode)
             and dbst.st_uid == os.getuid() and dbst.st_nlink == 1, 'physical_existing_guard_DB')
        self.controller = Controller(guard.db,config,execution_path='FREQTRADE_NATIVE')
        self.journal = DailyNativeIntents(guard.db,config,binding,clock=self.clock)
        with closing(sqlite3.connect(guard.db)) as c,c:
            c.execute('CREATE TABLE IF NOT EXISTS daily_native_no_create (request_id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        self.account = None
        if 'account_gate_scope' in binding:
            from executor.account_native_client import WorkerPermit
            self.account = WorkerPermit(binding,guard,control_owner=control_owner,clock=self.clock)
        self.command_id = None; self.writer = None; self.entry_block_reason = None
        self._original_before = self.journal.before_create
        self.journal.before_create = self.before_create
        self._original_wrap = self.journal.wrap_create_order
        self.journal.wrap_create_order = self.wrap_create_order

    def command(self):
        return validate_command(read_protected(self.command_path,owner=self.control_owner),self.config,utc(self.clock()))

    def read_entry_gate(self):
        try: return read_protected(self.guard.control,owner=self.control_owner)
        except Exception: return {}

    def sync_command(self):
        try: cmd = self.command()
        except Exception:
            self.controller.disable(now=self.clock()); self.command_id = None; return
        if self.command_id == cmd['command_id']: return
        if cmd['enabled']:
            self.controller.enable(owner_confirm=True,now=utc(cmd['issued_at']),readiness={
                'mode':self.config['mode'],'execution_path':'freqtrade_native','config_sha256':cmd['config_sha256'],
                'native_run_id':cmd['native_run_id'],'receipt_id':cmd['command_id'],'valid_until':self.config['window']['valid_until']})
        else:
            self.controller.disable(now=self.clock())
        self.command_id = cmd['command_id']

    def authorize_entry(self):
        self.lease.verify(); cmd = self.command()
        need(cmd['enabled'] is True and cmd['command_id'] == self.command_id
             and self.entry_block_reason is None
             and self.guard.allow(now=utc(self.clock()))[0], 'native_daily_entry_disabled_or_guard_closed')

    def confirm_registered_entry(self, original, **kwargs):
        request = self.journal.context.get()
        if request is None:
            return original(**kwargs)
        context = self.guard.context.get()
        if (type(context) is not dict or context.get('daily_request_id') != request
                or context.get('client_id') != request or context.get('kind') != 'ENTRY'):
            return False
        try:
            self.authorize_entry()
            now = self.clock()
            proof=registered_daily_entry(self.binding,self.config,self.command(),client_id=request,
                                         pair=kwargs['pair'],slot=context['signal_at'],now=now)
            plan=context['position_plan']
            order=context['order_plan']
            rate=dec(kwargs['rate'])
            amount=dec(order['amount'])
            leverage=dec(plan['leverage'])
            native_quantity=(float(amount*rate/leverage)/float(rate))*float(leverage)
            cycle=self.writer._cycle(request)
            intent=self.journal.lookup(request)
            return (intent is not None and intent['state']=='DISPATCHED'
                    and plan.get('daily_diagnostic')==proof and cycle['status']=='ENTRY_INTENT'
                    and cycle['slot']==proof['slot'] and kwargs['entry_tag']==request
                    and cycle['pair']==kwargs['pair'] and kwargs['side']=='long'
                    and kwargs['order_type']==order['ordertype']=='market'
                    and amount==dec(plan['amount']) and 0<amount*rate<=dec(order['notional'])
                    and kwargs['amount']==native_quantity)
        except Exception:
            # The upstream SDK defaults to allowing entry when a callback raises.
            return False

    def ordinary_entry_allowed(self):
        with closing(sqlite3.connect(self.guard.db)) as c:
            return not c.execute("SELECT 1 FROM daily_native_intents WHERE state NOT IN ('BOUND','NO_CREATE','NO_FILL') LIMIT 1").fetchone()

    def before_create(self, kwargs):
        self.lease.verify()
        if kwargs.get('reduceOnly') is not True:
            if self.journal.context.get() is not None:
                try:
                    self.authorize_entry()
                    scope = self.binding.get('account_gate_scope', {})
                    if 'entry_sizing' in scope:
                        from executor.position_policy import MINIMUM_ENTRY_SIZING, check_minimum_at_submit
                        need(scope['entry_sizing'] == MINIMUM_ENTRY_SIZING, 'native_entry_sizing_profile')
                        check_minimum_at_submit(self.writer.bot, scope['account_policy'], kwargs)
                    need(is_dynamic(self.binding) or dec(kwargs['amount'])*dec(kwargs['rate'])*dec('1.05') <=
                         min(dec(50),dec(self.config['capital_usdt'])*dec('.10')), 'native_dry_worst_fill_cap')
                except Exception:
                    self.prove_no_create(self.journal.context.get(),'FINAL_ENTRY_GATE_BEFORE_CREATE')
                    raise
        if self.account is not None and kwargs.get('reduceOnly') is not True:
            request = self.journal.context.get()
            if request is None:
                need(self.binding.get('account_execution_role') == 'ORIGINAL_STRATEGY'
                     and self.binding.get('account_gate_scope',{}).get('entry_mode') == 'STRATEGY',
                     'shared_account_non_daily_entry_closed')
            else:
                try:self.account.before_create(request,kwargs)
                except Blocked:
                    self.prove_no_create(request,'FINAL_SHARED_ACCOUNT_BEFORE_CREATE')
                    raise
        try: return self._original_before(kwargs)
        except Blocked:
            if kwargs.get('reduceOnly') is not True and self.journal.context.get() is not None:
                self.prove_no_create(self.journal.context.get(),'FINAL_NATIVE_VALIDATION_BEFORE_CREATE')
            raise

    def prove_no_create(self, request, phase):
        """Only called on a locally observed rejection before original create.

        A missing intent is safe only at enter_once's first authorization. A
        DISPATCHED intent is safe only in the final create wrapper. Anything
        CREATE_ATTEMPTED/returned/unknown remains reserved and is never reset.
        """
        self.lease.verify()
        allowed={'BEFORE_NATIVE_AUTHORIZATION','FINAL_ENTRY_GATE_BEFORE_CREATE',
                 'FINAL_NATIVE_VALIDATION_BEFORE_CREATE','FINAL_COMMAND_LOCK_BUSY_BEFORE_CREATE',
                 'FINAL_SHARED_ACCOUNT_BEFORE_CREATE','ORIGINAL_ENTRY_RETURNED_FALSE_BEFORE_CREATE'}
        need(phase in allowed,'known_no_create_phase_required')
        with closing(sqlite3.connect(self.guard.db,timeout=2)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            prior=c.execute('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?',(request,)).fetchone()
            if prior is not None and prior != ('DISPATCHED',None): return False
            if prior is None and phase != 'BEFORE_NATIVE_AUTHORIZATION': return False
            rows=c.execute("SELECT body FROM daily_probe_cycles WHERE json_extract(body,'$.entry_id')=?", (request,)).fetchall()
            cycles=[json.loads(r[0]) for r in rows]
            need(len(cycles)==1,'no_create_exact_cycle_required')
            cycle=cycles[0]
            need(cycle.get('status')=='ENTRY_INTENT' and cycle.get('entry_dispatched') is True
                 and cycle.get('config_sha256')==self.journal.config_sha256,'no_create_original_dispatch_required')
            proof=encoded(dict(request_id=request,cycle_id=cycle['cycle'],phase=phase,
                 config_sha256=self.journal.config_sha256,run_id=self.binding['run_id'],at=stamp(self.clock())))
            c.execute('INSERT OR IGNORE INTO daily_native_no_create VALUES(?,?)',(request,proof))
            if prior is not None:
                c.execute("UPDATE daily_native_intents SET state='NO_CREATE' WHERE request_id=? AND state='DISPATCHED' AND original_order_id IS NULL",(request,))
            if self.account is not None:
                self.account.abort(c,request,'ORIGINAL_DAILY_NO_CREATE:'+phase)
            return True

    def finalize_no_create(self, result):
        request=result.get('entry_id')
        if not request: return result
        with closing(sqlite3.connect(self.guard.db)) as c:
            proof=c.execute('SELECT body FROM daily_native_no_create WHERE request_id=?',(request,)).fetchone()
        if proof is None: return result
        proof=json.loads(proof[0])
        self.lease.verify()
        snapshot=self.writer.collect(self.guard.state,self.binding)
        # A native row or any returned ID makes this UNKNOWN again. This is
        # rejection recovery, never a guess that an ambiguous POST did not run.
        if any(t.get('enter_tag')==request for t in snapshot['trades']): return result
        with self.controller.locked() as c:
            row=c.execute('SELECT body FROM daily_probe_cycles WHERE cycle=?',(proof['cycle_id'],)).fetchone()
            if row is None: return result
            cycle=json.loads(row[0])
            intent=c.execute('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?',(request,)).fetchone()
            terminal_zero_fill = (proof['phase'] == 'LIVE_VENUE_TERMINAL_ZERO_FILL'
                                  and intent == ('NO_FILL', proof['original_order_id']))
            if intent not in (None,('NO_CREATE',None)) and not terminal_zero_fill: return result
            if cycle['status']!='ENTRY_INTENT': return result
            need(cycle['entry_id']==request and proof['config_sha256']==cycle['config_sha256']==self.journal.config_sha256
                 and proof['run_id']==self.binding['run_id'],'no_create_identity_changed')
            cycle.update(status='REJECTED',reason='CONFIRMED_NO_CREATE:'+proof['phase'],diagnostic_cycles=0)
            if terminal_zero_fill:
                cycle.update(reason='LIVE_VENUE_TERMINAL_ZERO_FILL', entry_order_id=proof['original_order_id'])
            c.execute('DELETE FROM executor_reservations WHERE cycle=? AND account=? AND writer=?',
                      (cycle['cycle'],self.config['account_id'],self.config['writer_id']))
            state=self.controller.state(c)
            try: enabled=self.command()['enabled'] is True
            except Exception: enabled=False
            state['enabled']=state['enabled'] and enabled
            state['next_slot']=stamp(next_slot(self.clock(),self.config['slot_jst'])) if state['enabled'] else None
            self.controller.save_cycle(c,cycle);self.controller.save(c,state)
            return cycle

    def wrap_create_order(self, original, *, blocked_error=Blocked):
        wrapped = self._original_wrap(original,blocked_error=blocked_error)
        @functools.wraps(original)
        def order(exchange,**kwargs):
            if kwargs.get('reduceOnly') is True or self.journal.context.get() is None:
                return wrapped(exchange,**kwargs)
            fd = os.open(self.command_path.with_suffix('.lock'),os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                st = os.fstat(fd)
                need(stat.S_ISREG(st.st_mode) and st.st_uid == self.control_owner and st.st_nlink == 1
                     and not st.st_mode & 0o022, 'protected_command_lock')
                # Shared final-dispatch lease: disable waits for this existing
                # create call to return; after disable returns no later entry
                # can pass the old command. Reduce-only management bypasses it.
                try: fcntl.flock(fd,fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    self.prove_no_create(self.journal.context.get(),'FINAL_COMMAND_LOCK_BUSY_BEFORE_CREATE')
                    raise Blocked('final_command_lock_busy_before_create') from None
                try:
                    result = wrapped(exchange,**kwargs)
                    if self.account is not None:
                        self.account.returned(self.journal.context.get(),result)
                    return result
                except Exception:
                    if self.account is not None:self.account.unknown(self.journal.context.get())
                    raise
            except Blocked as error:
                raise blocked_error(str(error)) from None
            finally:
                os.close(fd)
        return order

    def attach_bot(self, bot, *, collect=None, quotes=None, trade_get=None, commit=None, exit_check=None):
        from executor.execution_environment import exchange_mode_matches, environment, unlimited_open_trades
        live=environment(self.binding)=='LIVE'
        credentials=bot.config.get('exchange',{})
        # Official Freqtrade removes config credentials after building CCXT.
        api=getattr(bot.exchange,'_api',None)
        need(exchange_mode_matches(self.binding,bot.config) and exchange_mode_matches(self.binding,bot.exchange._config)
             and unlimited_open_trades(bot.config.get('max_open_trades'))
             and bot.config.get('position_adjustment_enable') is False
             and not bot.strategy.order_types.get('stoploss_on_exchange',False)
             and (bool(getattr(api,'apiKey',None)) and bool(getattr(api,'secret',None)) if live else
                  not any(credentials.get(k) or bot.exchange._config.get('exchange',{}).get(k)
                          for k in ('key','secret','password','uid'))), 'native_single_environment_bound_bot_required')
        if collect is None:
            from qf_daily_readonly_support import collect_native, public_quotes
            from freqtrade.persistence import Trade
            from freqtrade.enums import ExitCheckTuple, ExitType
            collect,quotes = collect_native,public_quotes
            trade_get,commit = lambda tid:Trade.session.get(Trade,tid),Trade.commit
            exit_check = lambda:ExitCheckTuple(exit_type=ExitType.FORCE_EXIT,exit_reason='R39_DAILY_HOLD')
        self.writer = NativeWriter(self,bot,collect=collect,quotes=quotes,trade_get=trade_get,commit=commit,exit_check=exit_check)

    def step(self):
        self.lease.verify(); need(self.writer is not None,'native_bot_not_attached')
        self.sync_command()
        # Association commits precede Controller's transaction. observe() is
        # read-only: it must not nest a second SQLite writer inside that lock.
        try: self.writer._snapshot()
        except Exception: pass  # observe will report UNKNOWN, no new dispatch
        result = self.controller.tick(self.writer,now=self.clock())
        result = self.finalize_no_create(result)
        # Continue only a proved terminal partial exit. UNKNOWN and open orders
        # never advance the suborder sequence. Native ORM remains authoritative.
        if result.get('status') in ('EXIT_TERMINAL_RECONCILIATION_REQUIRED','EXIT_PENDING'):
            view = self.writer.last or {}
            order = view.get('orders',{}).get(result['exit_id'])
            if (order and order['status'] in ('TERMINAL_PARTIAL','CANCELED','EXPIRED','REJECTED')
                    and dec(view['position_amount']) > 0 and not view['pending_entry']):
                self.writer.exit_once(client_id=result['exit_id'],pair=result['pair'],
                                      amount=view['position_amount'],reduce_only=True)
        return result

    def managed_exit(self, original, bot, trade, limit, exit_check, **kw):
        # The original process already owns _exit_lock here. A daily-origin call
        # has its context already; never recursively dispatch or acquire it.
        if self.journal.context.get() is not None:
            return original(bot,trade,limit,exit_check,**kw)
        with closing(sqlite3.connect(self.guard.db)) as c:
            row = c.execute('SELECT body FROM daily_probe_cycles WHERE json_extract(body,\'$.entry_id\')=?',
                            (trade.enter_tag,)).fetchone()
        if row is None: return original(bot,trade,limit,exit_check,**kw)
        cycle = json.loads(row[0])
        with self.controller.locked() as c:
            cycle.update(exit_dispatched=True,status='EXIT_INTENT')
            self.controller.save_cycle(c,cycle)
        amount = kw.get('sub_trade_amt') or trade.amount
        need(dec(amount) == dec(trade.amount) > 0,'daily_managed_exit_full_remaining_only')
        result = self.writer._dispatch_exit(cycle,trade,amount,lambda:original(bot,trade,limit,exit_check,**kw))
        return result.get('state') in ('ORDER_RETURNED','BOUND')


def prepare_test_bridge(binding, guard, worker_lock, *, input_root=Path('/input'), control_root=Path('/control'), control_owner=0):
    """Missing opt-in is exactly no-op. Existing A1 binding remains untouched."""
    if 'daily_config_sha256' not in binding:
        return None
    config = read_protected(input_root/'daily_config.json',owner=control_owner)
    if 'account_gate_scope' in binding:
        scope = read_protected(input_root/'account_gate_config.json',owner=control_owner)
        need(scope==binding['account_gate_scope'] and hashlib.sha256(encoded(scope).encode()).hexdigest()==binding['account_gate_config_sha256'], 'account_input_hash_or_scope')
    need(hashlib.sha256(encoded(config).encode()).hexdigest() == binding['daily_config_sha256'], 'daily_input_hash')
    return DailyNativeRuntime(config,binding,guard,worker_lock,command_path=control_root/'daily_enable.json',control_owner=control_owner)


def install_before_original_hooks(runtime, exchange_class, bot_class):
    if runtime is None: return {'installed':False,'reason':'NO_DAILY_OPT_IN'}
    return install_association(exchange_class,bot_class,runtime.journal,activate=True)


def install_after_original_hooks(runtime, bot_class, *, blocked_error):
    if runtime is None: return
    original = bot_class.execute_trade_exit
    @functools.wraps(original)
    def exit_trade(bot,trade,limit,exit_check,**kw):
        try: return runtime.managed_exit(original,bot,trade,limit,exit_check,**kw)
        except Blocked as error: raise blocked_error(str(error)) from None
    bot_class.execute_trade_exit = exit_trade
