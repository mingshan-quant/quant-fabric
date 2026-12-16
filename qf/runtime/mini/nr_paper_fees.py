"""Account-scoped public research quotes used as a tariff by one keyless TEST simulator."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sqlite3

from executor.account_native_client import h, read_fixed_bytes
from executor.current_commission import REGISTERED_RULE_FEES, check_paper_rule_quote, quotes, read_policy
from producer.nr_paper_process import _need, _raw, _time, core, research


def _now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def check_spec(value, public, state_root, *, require_mount=False):
    _need(type(value) is dict and set(value) == {'directory','owner_uid'}
          and type(value['owner_uid']) is int and value['owner_uid'] >= 0, 'paper_fee_mount')
    directory = Path(value['directory'])
    _need(directory.is_absolute() and directory == directory.resolve()
          and not (directory.is_relative_to(state_root) or state_root.is_relative_to(directory)), 'paper_fee_mount')
    if require_mount:
        _need(os.statvfs(directory).f_flag & os.ST_RDONLY, 'paper_fee_mount')
    policy = read_policy(public['execution_commission_read'], pairs=public['pairs'])
    _need(policy['account_scope'][:2] == ['LIVE','binance'], 'paper_fee_source_scope')
    return policy


def _rates(raw, policy, pair, at):
    quote = quotes(raw, policy, at=at)[pair]
    roles = research._commission_tariff_roles(raw,pair)
    _need(max(roles.values()) == Decimal(quote['fee_rate']), 'paper_fee_rates')
    return quote, roles


def _fill_path(state, order_id):
    _need(type(order_id) is str and 0 < len(order_id.encode()) <= 256, 'paper_fee_order_id')
    return state/'paper_fill_fees'/(core.digest(order_id.encode())+'.json')


def _source_path(state, sha):
    _need(type(sha) is str and re.fullmatch('[0-9a-f]{64}', sha), 'paper_fee_source_digest')
    return state/'paper_fee_sources'/(sha+'.json')


class PaperFees:
    def __init__(self, binding, receipt):
        folder = Path(receipt['input_dir'])
        public = _raw(folder/'public_config.json')
        _need(core.digest(public) == receipt['public_config_sha256'] and binding['paper_stage_sha256'] == h(receipt)
              and (binding['run_id'],binding['package_sha256']) == (receipt['run_id'],receipt['package_sha256'])
              and binding['mode'] == 'DRYRUN' and binding['account_gate_scope']['environment'] == 'TEST'
              and binding['account_gate_scope']['live_enabled'] is False and binding.get('execution_commission_read') is None,
              'paper_fee_test_binding')
        self.binding, self.state = binding, folder.parent/'state'
        self.spec = binding['paper_commission']
        self.policy = check_spec(self.spec, json.loads(public), folder.parent.parent)
        self.tariff = ContextVar('paper_fee_tariff', default=None)

    def current(self):
        path = Path(self.spec['directory'])/'CURRENT.json'
        _need(all(os.statvfs(p).f_flag & os.ST_RDONLY for p in (path.parent,path)), 'paper_fee_mount')
        return read_fixed_bytes(path, self.spec['owner_uid'], 50000)

    def check_plan_source(self, position, pair):
        raw = self.current()
        at = _now()
        quote, _ = _rates(raw, self.policy, pair, at)
        deadline = (self.policy['plan_valid_until'] if self.policy['mode'] == REGISTERED_RULE_FEES
                    else self.policy['model_valid_until'][pair])
        _need(position.get('paper_fee_source_sha256') == quote['source_sha256']
              and _time(at) < min(_time(self.binding['expires_at']), _time(quote['valid_until']), _time(deadline)),
              'paper_fee_plan_changed')

    @contextmanager
    def use(self, pair, roles):
        token = self.tariff.set((pair, roles))
        try:
            yield
        finally:
            self.tariff.reset(token)

    def install(self, bot):
        from freqtrade.enums import RunMode
        from freqtrade.exchange import Exchange
        from freqtrade.exchange.binance import Binance
        from freqtrade.freqtradebot import FreqtradeBot
        exchange = bot.exchange
        _need(type(bot) is FreqtradeBot and type(exchange) is Binance and bot.config['runmode'] is RunMode.DRY_RUN
              and bot.config['dry_run'] is True and exchange._config['dry_run'] is True and bot.config.get('fee') is None
              and bot.config['db_url'] == 'sqlite:///'+str(self.state/'trades.dryrun.sqlite')
              and not any(bot.config['exchange'].get(k) for k in ('key','secret','uid','password','apiKey','privateKey',
                           'walletAddress','ccxt_config','ccxt_sync_config','ccxt_async_config'))
              and exchange.get_fee.__func__ is Exchange.get_fee
              and exchange.add_dry_order_fee.__func__ is Exchange.add_dry_order_fee, 'paper_fee_sdk')
        original = exchange.get_fee
        def get_fee(symbol, order_type='', side='', amount=1, price=1, taker_or_maker='maker'):
            active = self.tariff.get()
            if active is None:
                return original(symbol, order_type, side, amount, price, taker_or_maker)
            _need(active[0] == symbol and taker_or_maker in active[1], 'paper_fee_sdk_role')
            return float(active[1][taker_or_maker])
        exchange.get_fee = get_fee
        sdk_fill = exchange.add_dry_order_fee
        def filled(pair, dry_order, taker_or_maker):
            # The SDK has already marked its cached object closed. Acquisition
            # failures must leave its ordinary dry-run accounting and exits usable.
            at = _now()
            try:
                path = _fill_path(self.state, dry_order['id'])
                replay = path.exists()
                if replay:
                    prior = json.loads(_raw(path))
                    order = prior['order']
                    if (prior['role'] != taker_or_maker or prior['run_id'] != self.binding['run_id']
                            or prior['package_sha256'] != self.binding['package_sha256']
                            or order.get('symbol') != pair or any(dry_order.get(k) != v for k,v in order.items() if k != 'fee')):
                        core.exclusive(path.with_suffix('.conflict'), b'ambiguous SDK fill')
                        raise ValueError('paper_fee_conflicting_fills')
                    # A crash can leave the durable fee before the ORM commit. Replay
                    # that order's original tariff, never a later published tariff.
                    raw = _raw(_source_path(self.state, prior['source_sha256']), 50000)
                    quote, roles = _rates(raw, self.policy, pair, prior['observed_at'])
                    _need(quote['source_sha256'] == prior['source_sha256']
                          and order['fee']['rate'] == float(roles[taker_or_maker]), 'paper_fee_replay')
                else:
                    raw = self.current()
                    quote, roles = _rates(raw, self.policy, pair, at)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
                return sdk_fill(pair, dry_order, taker_or_maker)
            with self.use(pair, roles):
                result = sdk_fill(pair, dry_order, taker_or_maker)
            if replay:
                return result
            try:
                after = _now()
                _need(self.current() == raw and _time(at) <= _time(after) < _time(quote['valid_until']), 'paper_fee_fill_changed')
                fields = {k:result[k] for k in ('id','symbol','side','type','amount','filled','remaining','price',
                                                 'average','cost','timestamp','status','fee')}
                fill = dict(schema='qf.test-simulated-fee/1', run_id=self.binding['run_id'],
                            package_sha256=self.binding['package_sha256'], order=fields, role=taker_or_maker,
                            observed_at=at, confirmed_at=after, source_sha256=quote['source_sha256'])
                core.exclusive(_source_path(self.state, quote['source_sha256']), raw)
                core.exclusive(path, core.canonical(fill))
            except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
                pass  # No verified fee receipt for a missing or changing view.
            return result
        exchange.add_dry_order_fee = filled
        strategy = bot.strategy
        populate = strategy.populate_entry_trend
        def rule_entry(frame, metadata):
            result = populate(frame, metadata)
            if result.empty:
                return result
            pair, at = metadata['pair'], _now()
            last = result.index[-1]
            result['qf_commission_quote_json'] = ''
            result['qf_commission_quote_status'] = ''
            try:
                _need(strategy.timeframe == '1h', 'paper_rule_timeframe')
                closed = (result.iloc[-1]['date'] + timedelta(hours=1)).isoformat().replace('+00:00', 'Z')
                packet = self.current()
                quote, _ = _rates(packet, self.policy, pair, at)
                marker = dict(quote, decided_at=at)
                _need(packet == self.current(), 'paper_fee_rule_changed')
                check_paper_rule_quote(self.binding, marker, pair, closed, now=_now())
                result.at[last, 'qf_commission_quote_json'] = json.dumps(marker, sort_keys=True)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError) as error:
                result.loc[last, ['enter_long', 'enter_short']] = 0
                result.at[last, 'qf_commission_quote_status'] = 'paper_fee_rule_unavailable:' + type(error).__name__
            return result

        def entry(frame, metadata):
            saved = strategy.commission_observations
            pair = metadata['pair']
            try:
                at, raw = _now(), self.current()
                quote, _ = _rates(raw, self.policy, pair, at)
                strategy.commission_observations = research.execution_commission_projection(
                    raw, {pair:saved[pair]}, producer=self.policy['producer_id'], account_scope=self.policy['account_scope'],
                    reader_source_commit=self.policy['reader_source_commit'], at=at)
                result = populate(frame, metadata)
                _need(self.current() == raw and _time(_now()) < _time(quote['valid_until']), 'paper_fee_model_changed')
                return result
            except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
                result = frame.copy()
                result['enter_long'] = result['enter_short'] = 0
                result['qf_frozen_signal_context'] = ''
                return result
            finally:
                strategy.commission_observations = saved
        if self.policy['mode'] == REGISTERED_RULE_FEES:
            _need(self.policy == self.binding.get('paper_rule_commission') and 'paper_rule' in self.binding,
                  'paper_rule_fee_binding')
            strategy.populate_entry_trend = rule_entry
        else:
            strategy.populate_entry_trend = entry
        bot._qf_paper_fees = self


def _registered_sources(state_root, binding):
    root = Path(state_root)
    _need(root.is_absolute() and root == root.resolve() and not root.stat().st_mode & 0o022
          and re.fullmatch('[0-9a-f]{64}', binding['package_sha256']), 'paper_fee_root')
    base = root/binding['package_sha256']
    folder, state = base/'input', base/'state'
    _need(json.loads(_raw(folder/'binding.json')) == binding and binding.get('paper_commission') is not None
          and binding['mode'] == 'DRYRUN' and binding['account_gate_scope']['environment'] == 'TEST'
          and binding['account_gate_scope']['live_enabled'] is False and binding.get('execution_commission_read') is None
          and binding['account_gate_scope']['exchange'] == 'binance',
          'paper_fee_test_binding')
    registry = root/'consumer.sqlite3'
    _need(registry.resolve() == registry and registry.stat().st_nlink == 1, 'paper_fee_database')
    with closing(sqlite3.connect(registry.as_uri()+'?mode=ro', uri=True)) as c:
        rows = c.execute('SELECT record FROM runs WHERE digest=? AND run_id=?',
                         (binding['package_sha256'],binding['run_id'])).fetchall()
    _need(len(rows) == 1 and json.loads(rows[0][0]) == binding, 'paper_fee_registry')
    receipt = json.loads(_raw(folder/'staged.json'))
    public = _raw(folder/'public_config.json')
    _need(h(receipt) == binding['paper_stage_sha256'] and core.digest(public) == receipt['public_config_sha256']
          and receipt['input_dir'] == str(folder) and receipt['package_sha256'] == binding['package_sha256']
          and receipt['run_id'] == binding['run_id'],
          'paper_fee_stage')
    config = json.loads(public)
    policy = read_policy(config['execution_commission_read'], pairs=binding['pairs'])
    if policy['mode'] == REGISTERED_RULE_FEES:
        _need(config.get('paper_rule') == binding.get('paper_rule') and policy == binding.get('paper_rule_commission'),
              'paper_rule_fee_binding')
    _need(policy['account_scope'][:2] == ['LIVE','binance'], 'paper_fee_source_scope')
    return state, policy, receipt


def registered_rule_contexts(bot, binding, raw, policy, now):
    """Freeze the actual hourly decision inputs, including no-signal peers, before order creation."""
    from executor.position_policy import _rule_probe_signal
    rule = binding['paper_rule']['registered_rule']
    _need(bot.strategy.timeframe == rule['settings']['timeframe'] == '1h'
          and policy == binding.get('paper_rule_commission') and policy['mode'] == REGISTERED_RULE_FEES,
          'paper_rule_frames')
    rows, flags = {}, {}
    for pair in rule['pairs']:
        frame, _ = bot.dataprovider.get_analyzed_dataframe(pair, bot.strategy.timeframe)
        _need(frame is not None and not frame.empty, 'paper_rule_frame_missing')
        frame = frame.tail(rule['settings']['startup_candle_count'])
        last = frame.iloc[-1]
        closed = last['date'] + timedelta(hours=1)
        signal = closed.isoformat().replace('+00:00', 'Z')
        observation = _rule_probe_signal(frame, rule, closed)
        marker = json.loads(last['qf_commission_quote_json'])
        check_paper_rule_quote(binding, marker, pair, signal, now=now)
        expected, _ = _rates(raw, policy, pair, marker['decided_at'])
        _need(marker == dict(expected, decided_at=marker['decided_at']), 'paper_rule_fee_changed')
        flags[pair] = [int(observation is not None), 0]
        context = dict(schema='qf.paper.registered-return-context/1', pair=pair, plan_sha256=policy['plan_sha256'],
                       first_candle_at=frame.iloc[0]['date'].isoformat().replace('+00:00', 'Z'),
                       candle_closed_at=signal, entry_side='long' if observation is not None else None,
                       closed_return=str(last['closed_return']), observation=observation, quote=marker,
                       # Only the closes actually available to the delayed rule affect its calculation.
                       decision_closes=[str(float(v)) for v in frame['close'].iloc[:-rule['delay_hours']]])
        rows[pair] = json.dumps(context, sort_keys=True, separators=(',', ':'), allow_nan=False)
    _need(len({json.loads(text)['candle_closed_at'] for text in rows.values()}) == 1, 'paper_rule_frame_clocks')
    return rows, flags


def _rule_decision_rows(raw, policy, opportunities, flags, binding):
    rule = binding['paper_rule']['registered_rule']
    _need(binding.get('paper_rule_commission') == policy
          and set(opportunities) == set(flags) == set(rule['pairs']) == set(policy['pairs']), 'paper_rule_fee_inputs')
    decisions = {}
    for pair, text in opportunities.items():
        ctx = json.loads(text)
        signal = ctx['candle_closed_at']
        marker = ctx['quote']
        check_paper_rule_quote(binding, marker, pair, signal, now=marker['decided_at'])
        quote, _ = _rates(raw, policy, pair, marker['decided_at'])
        side = ctx['entry_side']
        _need(ctx['schema'] == 'qf.paper.registered-return-context/1' and ctx['pair'] == pair
              and ctx['plan_sha256'] == policy['plan_sha256'] and rule['settings']['timeframe'] == '1h'
              and _time(ctx['first_candle_at']) + timedelta(hours=rule['settings']['startup_candle_count']) == _time(signal)
              and len(ctx['decision_closes']) == rule['settings']['startup_candle_count'] - rule['delay_hours']
              and side in ('long',None) and (ctx['observation'] is not None) == (side == 'long')
              and flags[pair] == [int(side == 'long'),0] and marker == dict(quote,decided_at=marker['decided_at']),
              'paper_rule_fee_decision')
        decisions[pair] = dict(flags=flags[pair], analysis_sha256=core.digest(text.encode()), signal_at=signal, quote=marker)
    _need(len({r['signal_at'] for r in decisions.values()}) == 1, 'paper_fee_decision_slot')
    return decisions


def decision_rows(raw, policy, opportunities, flags, *, binding=None):
    if policy['mode'] == REGISTERED_RULE_FEES:
        return _rule_decision_rows(raw, policy, opportunities, flags, binding)
    result = {}
    _need(set(opportunities) == set(flags) == set(policy['model_valid_until']), 'paper_fee_decision_inputs')
    for pair, text in opportunities.items():
        ctx = json.loads(text)
        at, slot = ctx['decision_observed_at'], ctx['candle_closed_at']
        quote, _ = _rates(raw, policy, pair, at)
        obs = ctx['commission_funding_observation']
        _need(ctx['pair'] == pair and _time(ctx['candle_open_at'])+timedelta(minutes=1) == _time(slot)
              and _time(slot) <= _time(at) < _time(policy['model_valid_until'][pair])
              and _time(ctx['model_valid_until']) == _time(policy['model_valid_until'][pair])
              and ctx['entry_side'] == {(0,0):None,(1,0):'long',(0,1):'short'}[tuple(flags[pair])]
              and obs['source_ref'] == 'CURRENT_ACCOUNT_COMMISSION#'+quote['source_sha256']
              and all(Decimal(str(obs[s][k])) == Decimal(quote['fee_rate']) for s in ('long','short')
                      for k in ('entry_fee_rate','exit_fee_rate')), 'paper_fee_decision')
        result[pair] = dict(flags=flags[pair], analysis_sha256=core.digest(text.encode()),
                            signal_at=_time(slot).isoformat().replace('+00:00','Z'),
                            quote=dict(quote,decided_at=_time(at).isoformat().replace('+00:00','Z')))
    _need(len({r['signal_at'] for r in result.values()}) == 1, 'paper_fee_decision_slot')
    return result


def read_paper_plan_fees(state_root, binding, *, plan_sha256):
    state, policy, receipt = _registered_sources(state_root, binding)
    _need(re.fullmatch('[0-9a-f]{64}', plan_sha256), 'paper_fee_plan')
    data = _raw(state/'paper_entry_plans'/(plan_sha256+'.json'))
    plan = json.loads(data)
    _need(core.digest(data) == plan_sha256 and plan['run_id'] == binding['run_id']
          and plan['package_sha256'] == binding['package_sha256'] and plan['public_config_sha256'] == receipt['public_config_sha256'],
          'paper_fee_plan')
    position = plan['position_plan']
    raw = _raw(_source_path(state, position['paper_fee_source_sha256']), 50000)
    decisions = decision_rows(raw, policy, plan['opportunities'], plan['opportunity_flags'], binding=binding)
    _need(core.digest(raw) == position['paper_fee_source_sha256'] and core.digest(decisions) == position['paper_fee_decisions_sha256']
          and Decimal(decisions[plan['pair']]['quote']['fee_rate']) == Decimal(plan['order_plan']['fee_rate'])
          and all(_time(row['quote']['decided_at']) < min(_time(receipt['expires_at']),
                  _time(row['signal_at'])+timedelta(seconds=binding['account_gate_scope']['signal_ttl_seconds']))
                  for row in decisions.values()), 'paper_fee_decision')
    if policy['mode'] == REGISTERED_RULE_FEES:
        contexts = {p: json.loads(t) for p, t in plan['opportunities'].items()}
        _need(position['signal_inputs'] == {p: ctx['observation'] for p, ctx in contexts.items()
                                           if ctx['observation'] is not None},
              'paper_rule_plan_frames_changed')
    db = state/'entry_attempts.sqlite3'
    _need(db.resolve() == db and db.stat().st_nlink == 1, 'paper_fee_database')
    slot = decisions[plan['pair']]['signal_at']
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
        conn.execute('PRAGMA trusted_schema=OFF')
        rows = conn.execute("""SELECT r.body,r.phase,r.order_id,r.client_id FROM account_native_requests r
            WHERE json_extract(r.body,'$.pair')=? AND datetime(json_extract(r.body,'$.signal_at'))=datetime(?) LIMIT 2""",
            (plan['pair'],slot)).fetchall()
    _need(len(rows) == 1 and rows[0][1] == 'ORDER_RETURNED' and rows[0][2], 'paper_fee_request')
    request, _, order_id, client = rows[0]
    body = json.loads(request)
    _need((body['run_id'],body['package_sha256']) == (binding['run_id'],binding['package_sha256'])
          and body['intent_id'] == body['client_order_id'] == client and _time(body['signal_at']) == _time(slot)
          and body['position_plan'] == position and body['order_plan'] == plan['order_plan'], 'paper_fee_request')
    return dict(decisions=decisions, source_raw=raw.decode('utf-8'), order_id=order_id,
                request_sha256=core.digest(request.encode()))


def read_paper_fill_fee(state_root, binding, *, pair, order_id):
    """Verify one simulation fee against its retained tariff and FT's settled leg."""
    from executor.account_native_root import native_time
    from producer.paper_forward_comparison import paper_fee_amount_matches
    state, policy, _ = _registered_sources(state_root, binding)
    _need(pair in binding['pairs'], 'paper_fee_pair')
    path = _fill_path(state, order_id)
    _need(not path.with_suffix('.conflict').exists(), 'paper_fee_conflicting_fills')
    fill = json.loads(_raw(path))
    raw = _raw(_source_path(state, fill['source_sha256']), 50000)
    quote, rates = _rates(raw, policy, pair, fill['observed_at'])
    order, role = fill['order'], fill['role']
    _need(fill['schema'] == 'qf.test-simulated-fee/1' and fill['run_id'] == binding['run_id']
          and fill['package_sha256'] == binding['package_sha256'] and fill['source_sha256'] == quote['source_sha256']
          and _time(fill['observed_at']) <= _time(fill['confirmed_at']) < _time(quote['valid_until'])
          and order['id'] == order_id and order['symbol'] == pair and order['status'] == 'closed'
          and order['filled'] == order['amount'] > 0 and order['remaining'] == 0
          and order['cost'] == order['filled']*order['average'] > 0
          and order['fee'] == dict(currency='USDT', rate=float(rates[role]), cost=order['cost']*float(rates[role])),
          'paper_fee_receipt')
    db = state/'trades.dryrun.sqlite'
    _need(db.resolve() == db and db.stat().st_nlink == 1, 'paper_fee_database')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as c:
        rows = c.execute("""SELECT o.side,o.filled,o.average,o.cost,o.status,o.ft_is_open,t.is_open,t.is_short,
            t.fee_open,t.fee_open_cost,t.fee_open_currency,t.fee_close,t.fee_close_cost,t.fee_close_currency,
            o.order_type,o.price,o.amount,o.remaining,o.order_date,o.order_filled_date
            FROM orders o JOIN trades t ON t.id=o.ft_trade_id WHERE o.order_id=? AND o.ft_pair=? AND t.pair=?
            AND (SELECT count(*) FROM orders f WHERE f.ft_trade_id=t.id AND f.filled>0)=2
            AND (SELECT count(DISTINCT f.ft_order_side) FROM orders f WHERE f.ft_trade_id=t.id
                 AND f.ft_order_side IN ('buy','sell') AND f.filled=t.amount AND f.remaining=0 AND f.status='closed')=2""",
            (order_id,pair,pair)).fetchall()
    _need(len(rows)==1 and tuple(rows[0][:7]) == (order['side'],order['filled'],order['average'],order['cost'],'closed',0,0),
          'paper_fee_native_fill')
    r = rows[0]
    created, filled = map(native_time, r[18:20])
    _need(r[14:18] == (order['type'],order['price'],order['amount'],0)
          and round(created.timestamp()*1000) == order['timestamp']
          and created <= _time(fill['observed_at']) <= _time(fill['confirmed_at']) < filled+timedelta(milliseconds=1),
          'paper_fee_native_fill_time')
    leg = r[8:11] if order['side'] == ('sell' if r[7] else 'buy') else r[11:14]
    rate, charge, currency = leg
    _need(rate == order['fee']['rate'] and currency == 'USDT'
          and paper_fee_amount_matches(order, charge), 'paper_fee_native_charge')
    return dict(fill=fill, source_raw=raw.decode('utf-8'))
