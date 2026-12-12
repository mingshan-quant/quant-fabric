"""Account allocation policy and the native 2026.10 order planner.

No order client or scheduler. The protected prepare profile selects this policy;
signed strategy bytes select signals, parameters and pairs. Old run facts keep
their original policy. A new policy requires the existing explicit migration.
"""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext
import hashlib
import json
import math
import re
import time
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import NamedTuple


MINIMUM_ENTRY_SIZING = 'VENUE_MINIMUM'
NET_VALIDATION_ENVELOPE = 'NET_PER_IDLE_PAIR_VALIDATION_ENVELOPE_V2'
RULE_PROBE = 'REGISTERED_RETURN_RULE_MINIMUM_V1'
DAILY_PROBE_EXPOSURE = 'PROTECTED_DAILY_VENUE_MINIMUM'


LEGACY_POLICY = {'schema_version': 1, 'capital_usdt': '500', 'max_total_margin': '500',
    'max_pair_notional': '50', 'max_order_notional': '50', 'max_leverage': '1',
    'daily_loss_fraction': '0.05', 'drawdown_fraction': '0.20', 'risk_day': 'UTC',
    'signal_ttl_seconds': 60, 'max_pending_intents': 1, 'max_execution_concurrency': 1}


def dynamic_policy(drawdown_fraction=LEGACY_POLICY['drawdown_fraction'], *,
                   algorithm='VOL_STOP_SIGNAL_V1', horizon_minutes=None, rule_probe=None):
    """The existing threshold is inherited; there is no money or leverage cap."""
    policy = {'schema_version': 2, 'algorithm': algorithm,
        'capital_source': 'ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE',
        'drawdown_fraction': str(drawdown_fraction), 'risk_day': 'UTC',
        'signal_ttl_seconds': LEGACY_POLICY['signal_ttl_seconds'],
        'max_pending_intents': 1, 'max_execution_concurrency': 1,
        # Official configuration schema minimum. This is never an order amount:
        # the installed callback returns the frozen allocation or zero.
        'engine_stake_seed': '0.0001'}
    if algorithm == RULE_PROBE:
        if (horizon_minutes is not None or not isinstance(rule_probe, dict)
                or set(rule_probe) != {'strategy_sha256', 'plan_sha256'}
                or any(not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value)
                       for value in rule_probe.values())):
            raise ValueError('dynamic_rule_probe_policy')
        policy['rule_probe'] = dict(rule_probe)
    elif rule_probe is not None:
        raise ValueError('dynamic_rule_probe_policy')
    elif algorithm == 'FORECAST_HORIZON_EXPOSURE_V1':
        if type(horizon_minutes) is not int or horizon_minutes <= 0:
            raise ValueError('dynamic_policy_horizon')
        policy.update(horizon_minutes=horizon_minutes,
                      prediction_column=f'&-return_{horizon_minutes}m')
    elif algorithm != 'VOL_STOP_SIGNAL_V1' or horizon_minutes is not None:
        raise ValueError('dynamic_policy_algorithm')
    return policy


def drawdown_hit(equity, peak, fraction, *, cap=None):
    """The one drawdown and day-loss test for every executor path.

    equity and the level (peak or day start) must be on the same basis: the
    live gate rescales the level at each external transfer (unit NAV), so a
    deposit or withdrawal is never a gain or a loss. cap limits the base the
    fraction applies to (legacy capital cap).
    """
    base = peak if cap is None else min(peak, cap)
    return equity <= peak - base * fraction


def rescale_for_flow(level, equity_before, flow):
    """Unit NAV: a transfer buys or redeems units at the current unit value.

    A level measured in units (peak, day start) scales with the units, so a
    withdrawal in the middle of a drawdown leaves the drawdown percentage as it was.
    """
    return level * (equity_before + flow) / equity_before


def is_dynamic(value):
    if not isinstance(value, dict):
        return False
    policy = value.get('account_gate_scope', value).get('account_policy', value)
    return isinstance(policy, dict) and policy.get('schema_version') == 2


def policy_for(scope):
    policy = scope.get('account_policy', LEGACY_POLICY)
    return {**policy, 'signal_ttl_seconds': scope['signal_ttl_seconds']}


def decimal(value):
    if isinstance(value, bool):
        raise ValueError('position_decimal')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('position_nonfinite')
    return result


def validate_policy(policy):
    expected = dynamic_policy(policy.get('drawdown_fraction'), algorithm=policy.get('algorithm'),
                              horizon_minutes=policy.get('horizon_minutes'), rule_probe=policy.get('rule_probe'))
    expected['signal_ttl_seconds'] = policy.get('signal_ttl_seconds')
    if (policy != expected or not 0 < decimal(policy['drawdown_fraction']) < 1
            or type(policy['signal_ttl_seconds']) is not int or not 1 <= policy['signal_ttl_seconds'] <= 120):
        raise ValueError('dynamic_policy_fields')
    return policy


def liquidation_outside_stop(*, price, stop, liquidation, side):
    price, stop, liquidation = map(decimal, (price, stop, liquidation))
    return (0 <= liquidation < stop < price if side == 'long' else
            price < stop < liquidation if side == 'short' else False)


class LiquidationStopRefusal(ValueError):
    """The final rejected attempt, using the values actually checked by the planner."""

    def __init__(self, price, amount, leverage, stop, liquidation, fee, account):
        super().__init__('dynamic_liquidation_not_outside_stop')
        account_time = account.get('observed_at')
        self.observation = {
            'entry_price': str(price), 'amount': str(amount), 'leverage': str(leverage),
            'stop_price': str(stop), 'liquidation_price': None if liquidation is None else str(liquidation),
            'fee_rate': str(fee), 'account_source_sha256': str(account['source_sha256']),
            'account_observed_at': None if account_time is None else str(account_time),
        }


def allocation(*, equity, available, unreflected_reservations, weights, pair,
               volatility, stop_distance, exchange_max_leverage, fee_rate,
               notional_first=False, minimum_only=False):
    """Baseline, not an optimum: cash has unit weight; signals compete with it.

    More/stronger signals increase the allocated fraction without a fixed stake
    or account percentage. Exchange-held margin is ALREADY absent from available.
    This function subtracts only unreflected local reservations and entry fees.
    """
    equity, available, reserved, vol, stop, maximum, fee = map(decimal,
        (equity, available, unreflected_reservations, volatility, stop_distance,
         exchange_max_leverage, fee_rate))
    weights = {k: decimal(v) for k, v in weights.items()}
    if (equity <= 0 or available < 0 or reserved < 0 or vol < 0 or not 0 < stop < 1
            or maximum < 1 or not 0 <= fee < 1 or pair not in weights
            or any(w < 0 for w in weights.values()) or weights[pair] <= 0):
        raise ValueError('dynamic_allocation_inputs')
    cash = min(equity, available) - reserved
    if cash <= 0:
        raise ValueError('dynamic_no_available_balance')
    weight = weights[pair]
    # Freeze exposure from the opportunity/equity before selecting financing.
    # Available cash can reject it, but cheaper leverage must not enlarge it.
    target = equity * weight / (1 + sum(weights.values())) / (1 + fee) if notional_first else None
    leverage = min(maximum, max(Decimal(1), (1 + weight).to_integral_value(rounding=ROUND_FLOOR)))
    margin = target / leverage if notional_first else cash * weight / (1 + sum(weights.values())) / (1 + leverage * fee)
    if notional_first and not minimum_only and margin + target * fee > cash:
        raise ValueError('dynamic_target_exposure_not_funded')
    result = {'margin': str(margin), 'leverage': str(leverage),
        'available_before': str(available), 'equity': str(equity),
        'unreflected_reservations': str(reserved), 'fee_rate': str(fee),
        'weights': {k: str(v) for k, v in weights.items()},
        'volatility': str(vol), 'stop_distance': str(stop),
        'algorithm': 'FORECAST_HORIZON_EXPOSURE_V1' if notional_first else 'VOL_STOP_SIGNAL_V1'}
    if notional_first:
        result.update(target_notional=str(target), exposure_basis='EQUITY_SIGNAL_RISK_BEFORE_LEVERAGE')
    return result


class _OrderQuantityLimits(NamedTuple):
    step: Decimal
    minimum_quantity: Decimal
    maximum_quantity: Decimal
    minimum_notional: Decimal
    maximum_notional: Decimal


def _common_step(steps):
    steps = [step.normalize() for step in steps]
    scale = 10 ** max(0, *(int(-step.as_tuple().exponent) for step in steps))
    return Decimal(math.lcm(*(int(step * scale) for step in steps))) / scale


def _order_quantity_limits(filters, ordertype):
    if ordertype not in ('market', 'limit') or type(filters) is not list:
        raise ValueError('dynamic_minimum_entry_filters')
    lots = {'LOT_SIZE', 'MARKET_LOT_SIZE'} if ordertype == 'market' else {'LOT_SIZE'}
    relevant = lots | {'MIN_NOTIONAL', 'NOTIONAL'}
    rows = {}
    for row in filters:
        kind = row.get('filterType')
        if kind in relevant:
            if kind in rows:
                raise ValueError('dynamic_minimum_entry_filter_duplicate')
            rows[kind] = row
    if not lots <= rows.keys() or not {'MIN_NOTIONAL', 'NOTIONAL'} & rows.keys():
        raise ValueError('dynamic_minimum_entry_filters')
    steps, minimums, maximums = [], [], []
    for kind in lots:
        row = rows[kind]
        low, high, step = map(decimal, (row['minQty'], row['maxQty'], row['stepSize']))
        if not 0 <= low <= high or step < 0 or (step and low % step):
            raise ValueError('dynamic_minimum_entry_lot_grid')
        minimums.append(low)
        maximums.append(high)
        if step:
            steps.append(step)
    if not steps:
        raise ValueError('dynamic_minimum_entry_lot_grid')
    minimum_notional = Decimal(0)
    maximum_notional = Decimal('Infinity')
    for kind in ('MIN_NOTIONAL', 'NOTIONAL'):
        if kind not in rows:
            continue
        row = rows[kind]
        minimum = decimal(row.get('notional', row.get('minNotional')))
        if minimum < 0:
            raise ValueError('dynamic_minimum_entry_notional_filter')
        minimum_notional = max(minimum_notional, minimum)
        if 'maxNotional' in row:
            maximum_notional = min(maximum_notional, decimal(row['maxNotional']))
    return _OrderQuantityLimits(_common_step(steps), max(minimums), min(maximums),
                                minimum_notional, maximum_notional)


def minimum_entry_quantity(filters, ordertype, price, engine_floor):
    """Use both Binance lot grids for market entries and the engine's own floor."""
    limits = _order_quantity_limits(filters, ordertype)
    price, floor = decimal(price), decimal(engine_floor)
    if price <= 0 or floor <= 0:
        raise ValueError('dynamic_minimum_entry_reference')
    floor = max(floor, limits.minimum_quantity, limits.minimum_notional / price)
    amount = (floor / limits.step).to_integral_value(rounding=ROUND_CEILING) * limits.step
    if amount > min(limits.maximum_quantity, limits.maximum_notional / price):
        raise ValueError('dynamic_minimum_entry_filter_ceiling')
    return amount


def _minimum_price(exchange, pair, ordertype, price, ttl):
    if ordertype != 'market':
        return price
    raw = exchange.fetch_funding_rate(pair)
    # USD-M evaluates minimum notional for MARKET using its current mark.
    try:
        mark = decimal(raw['info']['markPrice'])
        stamp = raw['timestamp']
        valid = (raw['symbol'] == pair and type(stamp) is int and mark > 0
                 and 0 <= time.time() - stamp / 1000 <= ttl)
    except (KeyError, ValueError, TypeError, ArithmeticError):
        valid = False
    if not valid:
        raise ValueError('dynamic_minimum_entry_mark_stale_or_unknown')
    return mark


def check_minimum_at_submit(bot, policy, order):
    """Check the permitted quantity against the current mark and engine floor."""
    pair, ordertype = order['pair'], order['ordertype']
    rate, leverage = decimal(order['rate']), decimal(order['leverage'])
    exchange = bot.exchange
    price = _minimum_price(exchange, pair, ordertype, rate, policy['signal_ttl_seconds'])
    minimum = exchange.get_min_pair_stake_amount(pair, float(rate), float(bot.strategy.stoploss), float(leverage))
    if minimum is None:
        raise ValueError('dynamic_minimum_entry_engine_floor_missing')
    amount = minimum_entry_quantity(exchange.markets[pair]['info']['filters'], ordertype, price,
                                    decimal(minimum) * leverage / rate)
    if amount != decimal(order['amount']):
        raise ValueError('dynamic_minimum_entry_quantity_changed')


def _live_net_grid(exchange, pair, ordertype, rate):
    from ccxt import TICK_SIZE

    market = exchange.markets[pair]
    if (exchange.id != 'binance' or market.get('active') is not True or market.get('linear') is not True
            or market.get('swap') is not True or market.get('settle') != 'USDT'
            or exchange.get_contract_size(pair) != 1 or exchange.precisionMode != TICK_SIZE):
        raise ValueError('live_net_quantity_market')
    if ordertype == 'limit' and decimal(exchange.price_to_precision(pair, float(rate))) != rate:
        raise ValueError('live_net_quantity_limit_price_precision')
    limits = _order_quantity_limits(market['info']['filters'], ordertype)
    native_tick = decimal(exchange.get_precision_amount(pair))
    if native_tick <= 0:
        raise ValueError('live_net_quantity_native_tick')
    return limits, _common_step([limits.step, native_tick])


def _live_net_minimum(step, minimum_quantity, minimum_notional, reference, rate, leverage, minimum_stake):
    # The SDK reports floating margin after dividing by leverage. Test the
    # lower tick in those same units before rounding up.
    native_amount = (minimum_stake * leverage / rate // step) * step
    if float(native_amount * rate / leverage) < float(minimum_stake):
        native_amount += step
    floor = max(minimum_quantity, minimum_notional / reference, native_amount)
    return max(step, (floor / step).to_integral_value(rounding=ROUND_CEILING) * step)


def live_validation_pairs(revision, decision):
    """Only authorized, actually signaled pairs need a new validation basis."""
    shares = revision['validation_weights']['shares']
    return sorted({pair for rule in decision['rules'] for pair, signal in rule['signals'].items()
                   if signal['entry'] is not None and rule['package_sha256'] in shares.get(pair, {})})


def _validation_sdk_stake(model, rate, stoploss):
    if type(model) is not dict or set(model) != {'cost', 'quantity', 'reserve'}:
        raise ValueError('live_net_validation_sdk_minimum')
    cost, quantity = (float(decimal(model[key])) for key in ('cost', 'quantity'))
    reserve = 1.0 + float(decimal(model['reserve']))
    price, stop = float(rate), abs(float(stoploss))
    if not (math.isfinite(reserve) and reserve >= 1 and 0 <= stop < 1 and math.isfinite(price)):
        raise ValueError('live_net_validation_sdk_minimum')
    if any(not math.isfinite(item) or item < 0 for item in (cost, quantity)):
        raise ValueError('live_net_validation_sdk_minimum')
    stake = max(cost * max(min(reserve / (1.0 - stop), 1.5), 1.0), quantity * price * reserve)
    if not math.isfinite(stake) or stake <= 0:
        raise ValueError('live_net_validation_sdk_minimum')
    return decimal(stake)


def live_validation_envelope(exchange, pair, reference, stoploss, *, quote_basis=False):
    """Read the loaded SDK at the original close without issuing a quote or order."""
    rate, stoploss = decimal(reference), decimal(stoploss)
    if rate <= 0 or not -1 < stoploss < 0 or pair not in (getattr(exchange, '_markets', None) or {}):
        raise ValueError('live_net_validation_cached_market')
    limits, step = _live_net_grid(exchange, pair, 'limit', rate)
    minimum = exchange.get_min_pair_stake_amount(pair, float(rate), float(stoploss), 1.0)
    stake = decimal(minimum) if minimum is not None else Decimal(0)
    if stake <= 0:
        raise ValueError('live_net_quantity_native_minimum')
    amount = _live_net_minimum(step, limits.minimum_quantity, limits.minimum_notional, rate, rate, Decimal(1), stake)
    if (amount > limits.maximum_quantity or amount * rate > limits.maximum_notional
            or decimal(exchange.amount_to_contract_precision(pair, float(amount))) != amount):
        raise ValueError('live_net_validation_amount')
    row = {'state': 'READY', 'reference_price': str(rate), 'native_minimum_stake': str(stake),
            'step': str(step), 'venue_minimum_quantity': str(limits.minimum_quantity),
            'venue_minimum_notional': str(limits.minimum_notional), 'amount': str(amount), 'stoploss': str(stoploss)}
    if quote_basis:
        from freqtrade.constants import DEFAULT_AMOUNT_RESERVE_PERCENT

        sdk_limits = exchange.markets[pair]['limits']
        model = {'cost': sdk_limits['cost']['min'], 'quantity': sdk_limits['amount']['min'],
                 'reserve': exchange._config.get('amount_reserve_percent', DEFAULT_AMOUNT_RESERVE_PERCENT)}
        row['sdk_minimum'] = {key: str(decimal(0 if value is None else value)) for key, value in model.items()}
        if _validation_sdk_stake(row['sdk_minimum'], rate, stoploss) != stake:
            raise ValueError('live_net_validation_sdk_minimum')
    return row


def replay_live_validation_envelope(row, *, quote=None):
    """Recompute the amount from the canonical SDK witness on Root, without an SDK."""
    fields = ('reference_price', 'native_minimum_stake', 'step', 'venue_minimum_quantity',
              'venue_minimum_notional', 'amount', 'stoploss')
    if (type(row) is not dict or set(row) - {'sdk_minimum'} != {'state', *fields}
            or row['state'] != 'READY'):
        raise ValueError('live_net_validation_row')
    if any(type(row[key]) is not str or len(row[key]) > 48 for key in fields):
        raise ValueError('live_net_validation_row')
    rate, stake, step, quantity, notional, amount, stop = (decimal(row[key]) for key in fields)
    if (min(rate, stake, step, quantity, amount) <= 0 or notional < 0 or not -1 < stop < 0
            or _live_net_minimum(step, quantity, notional, rate, rate, Decimal(1), stake) != amount):
        raise ValueError('live_net_validation_row')
    model = row.get('sdk_minimum')
    if 'sdk_minimum' in row and _validation_sdk_stake(model, rate, stop) != stake:
        raise ValueError('live_net_validation_sdk_minimum')
    if quote is not None:
        rate = decimal(quote['rate'])
        limits = quote['market']
        if (quote['order_type'] != 'limit' or rate <= 0 or rate % decimal(limits['price_tick'])
                or step % decimal(limits['amount_step']) or quantity != decimal(limits['minimum_quantity'])
                or notional != decimal(limits['minimum_notional'])):
            raise ValueError('live_net_validation_quote_market_changed')
        amount = _live_net_minimum(step, quantity, notional, rate, rate, Decimal(1),
                                   _validation_sdk_stake(model, rate, stop))
        ceiling = limits['maximum_notional']
        if amount > decimal(limits['maximum_quantity']) or (ceiling is not None and amount * rate > decimal(ceiling)):
            raise ValueError('live_net_validation_quote_market_changed')
        return format(amount, 'f')
    return row['amount']


def _live_net_quantity_status(action, held, amount, minimum, maximum, ceiling, rate, leverage, reference, stake):
    increasing = action in ('OPEN','ADD')
    if action == 'CLOSE' and amount != held:
        return 'FULL_CLOSE_QUANTITY_NOT_REPRESENTABLE'
    if amount < minimum or (increasing and float(amount*rate/leverage) < float(stake)):
        return 'BELOW_MINIMUM'
    if amount > maximum or amount*reference > ceiling:
        return 'ABOVE_MAXIMUM'
    if action == 'REDUCE':
        remaining = (float(held)-float(amount))*float(rate)
        if remaining and remaining < float(stake):
            return 'NATIVE_REMAINING_BELOW_MINIMUM'
    return 'READY'


def _live_net_executable_quantity(action, held, amount, minimum, maximum, ceiling, rate, leverage,
                                  reference, stake, step):
    status = _live_net_quantity_status(action, held, amount, minimum, maximum, ceiling,
                                       rate, leverage, reference, stake)
    if status != 'NATIVE_REMAINING_BELOW_MINIMUM':
        return amount, status

    # For a reduction which crossed the SDK's remaining-stake floor, each
    # smaller grid quantity leaves at least as much stock. Use the same float
    # check as the SDK at the boundary and keep the largest valid reduction.
    first = int(minimum / step)
    lower, upper = first, int(amount / step) - 1
    while lower <= upper:
        middle = (lower + upper) // 2
        remaining_stake = (float(held) - float(middle * step)) * float(rate)
        if remaining_stake >= float(stake):
            lower = middle + 1
        else:
            upper = middle - 1
    return (upper * step, 'READY') if upper >= first else (amount, status)


def replay_live_limit_lot(lot, delta, quote, leverage, *, initial_minimum=False):
    """Recompute the Worker quantity and disposition against the original LIMIT grid."""
    action = delta['state']
    leverage, rate = decimal(leverage), decimal(quote['rate'])
    held, residual = map(decimal,(delta['position_quantity'],delta['residual_quantity']))
    venue = quote['market']
    step = decimal(lot['lot_step'])
    venue_step = decimal(venue['amount_step'])
    minimum_qty = decimal(venue['minimum_quantity'])
    minimum_notional = decimal(venue['minimum_notional'])
    maximum = decimal(venue['maximum_quantity'])
    ceiling = Decimal('Infinity') if venue['maximum_notional'] is None else decimal(venue['maximum_notional'])
    reducing = action in ('CLOSE','REDUCE')
    stake = None if lot['native_minimum_stake'] is None else decimal(lot['native_minimum_stake'])
    if (action not in ('OPEN','ADD','REDUCE','CLOSE') or min(rate, step, venue_step, minimum_qty) <= 0
            or leverage < 1 or step % venue_step or minimum_notional < 0
            or (stake is not None if action=='CLOSE' else stake is None or stake <= 0)
            or lot['pair'] != quote['pair'] or lot['reduce_only'] is not reducing or lot['order_type'] != 'limit'
            or lot['side'] != quote['side'] or quote['side'] != ('buy' if residual > 0 else 'sell')
            or not residual or decimal(lot['limit_price']) != rate or decimal(lot['notional_reference_price']) != rate):
        raise ValueError('live_net_pricing_quantity_changed')
    requested = abs(residual)
    rounded = (requested//step)*step
    minimum = max(step, (minimum_qty/step).to_integral_value(rounding=ROUND_CEILING)*step)
    if not reducing:
        minimum = _live_net_minimum(step, minimum_qty, minimum_notional, rate, rate, leverage, stake)
    if action == 'OPEN' and initial_minimum:
        rounded = min(rounded, minimum)
    rounded, state = _live_net_executable_quantity(action, abs(held), rounded, minimum, maximum, ceiling,
                                                  rate, leverage, rate, stake, step)
    if (decimal(lot['requested_amount']) != requested or decimal(lot['rounded_amount']) != rounded
            or decimal(lot['minimum_amount']) != minimum or lot['state'] != state
            or (state=='READY' and (decimal(lot['amount']) != rounded or decimal(lot['notional']) != rounded*rate))
            or (state!='READY' and ('amount' in lot or 'notional' in lot))
            or (state=='NATIVE_REMAINING_BELOW_MINIMUM' and decimal(lot['remaining_quantity']) != abs(held)-rounded)):
        raise ValueError('live_net_pricing_quantity_changed')
    return state


def live_net_order_quantity(exchange, pair, delta, *, ordertype, rate, leverage, stoploss, market_mark=None,
                            initial_minimum=False):
    """Size one reconciled net delta using cached Binance books and native precision.

    The caller supplies the current executable rate and freshly witnessed market
    mark. A quote or quantity in this receipt carries no submission authority.
    """
    state = delta['state']
    if state not in ('OPEN', 'ADD', 'REDUCE', 'CLOSE'):
        return {'state': state}
    if delta['order_ids'] or decimal(delta['in_flight_quantity']) != 0:
        raise ValueError('live_net_quantity_working_order')
    residual, position, target = (decimal(delta[key]) for key in (
        'residual_quantity', 'position_quantity', 'effective_target_quantity'))
    increasing = state in ('OPEN', 'ADD')
    if (not residual or target - position != residual or position * target < 0
            or increasing != (position * residual >= 0)
            or (state == 'OPEN') != (position == 0) or (state == 'CLOSE') != (target == 0)):
        raise ValueError('live_net_quantity_direction')

    rate, leverage = decimal(rate), decimal(leverage)
    if rate <= 0 or leverage < 1:
        raise ValueError('live_net_quantity_price_or_leverage')
    limits, step = _live_net_grid(exchange, pair, ordertype, rate)
    requested = residual.copy_abs()
    held = position.copy_abs()
    candidate = (requested // step) * step

    reference = rate
    if ordertype == 'market' and (increasing or limits.maximum_notional.is_finite()):
        if market_mark is None:
            raise ValueError('live_net_quantity_market_mark')
        reference = decimal(market_mark)
        if reference <= 0:
            raise ValueError('live_net_quantity_market_mark')
    minimum_stake = None
    minimum_amount = max(step, (limits.minimum_quantity / step).to_integral_value(rounding=ROUND_CEILING) * step)
    if state != 'CLOSE':
        native_stop = 0.0 if state == 'ADD' else float(stoploss)
        minimum = exchange.get_min_pair_stake_amount(pair, float(rate), native_stop, float(leverage))
        if minimum is None:
            raise ValueError('live_net_quantity_native_minimum')
        minimum_stake = decimal(minimum)
        if increasing:
            minimum_amount = _live_net_minimum(step, limits.minimum_quantity, limits.minimum_notional,
                                               reference, rate, leverage, minimum_stake)
    if state == 'OPEN' and initial_minimum:
        candidate = min(candidate, minimum_amount)

    candidate, disposition = _live_net_executable_quantity(state, held, candidate, minimum_amount,
                                                          limits.maximum_quantity, limits.maximum_notional,
                                                          rate, leverage, reference, minimum_stake, step)
    amount = decimal(exchange.amount_to_contract_precision(pair, float(candidate)))
    if amount != candidate or amount > requested:
        raise ValueError('live_net_quantity_native_precision_changed')

    def fixed(value):
        return format(value.normalize(), 'f') if value else '0'

    evidence = {'pair': pair, 'side': 'buy' if residual > 0 else 'sell',
                'reduce_only': not increasing, 'order_type': ordertype,
                'limit_price': fixed(rate) if ordertype == 'limit' else None,
                'requested_amount': fixed(requested), 'rounded_amount': fixed(amount),
                'lot_step': fixed(step), 'minimum_amount': fixed(minimum_amount),
                'notional_reference_price': fixed(reference),
                'native_minimum_stake': None if minimum_stake is None else fixed(minimum_stake)}
    if disposition == 'NATIVE_REMAINING_BELOW_MINIMUM':
        evidence['remaining_quantity'] = fixed(held-amount)
    if disposition != 'READY':
        return dict(evidence,state=disposition)
    return dict(evidence, state='READY', amount=fixed(amount), notional=fixed(amount * rate))


def _live_target_bracket_tiers(bracket, number):
    rows = bracket.get('brackets')
    if (number(bracket.get('notionalCoef', 1)) != 1 or type(rows) is not list
            or not 1 <= len(rows) <= 100):
        raise ValueError('live_target_add_risk_brackets')
    tiers = []
    for row in rows:
        if type(row) is not dict or type(row.get('bracket')) is not int or row['bracket'] != len(tiers) + 1:
            raise ValueError('live_target_add_risk_brackets')
        floor, cap, ratio, deduction, leverage = (number(row.get(key)) for key in (
            'notionalFloor', 'notionalCap', 'maintMarginRatio', 'cum', 'initialLeverage'))
        if (floor != (tiers[-1][1] if tiers else 0) or cap <= floor or not 0 < ratio < 1
                or deduction < 0 or leverage < 1 or leverage % 1):
            raise ValueError('live_target_add_risk_brackets')
        tiers.append((floor, cap, ratio, leverage))
    return tiers


def live_target_open_risk(order, *, bracket, stoploss, price_tick, fee_rate):
    """Conservative isolated one-times liquidation bound for the first net open."""
    side = order['side']
    if (order['action'] != 'OPEN' or order['order_type'] != 'limit' or order['reduce_only'] is not False
            or side not in ('buy','sell') or decimal(order['leverage']) != 1
            or bracket['symbol'] != order['pair'].split('/')[0]+'USDT'):
        raise ValueError('live_net_open_risk_scope')
    rate, amount, stoploss, tick, fee = map(decimal,(order['limit_price'],order['amount'],stoploss,price_tick,fee_rate))
    if min(rate, amount, tick) <= 0 or rate % tick or not -1 < stoploss < 0 or not 0 <= fee < 1:
        raise ValueError('live_net_open_risk_input')
    tiers = _live_target_bracket_tiers(bracket,decimal)
    maintenance = max(tier[2] for tier in tiers)
    short = side=='sell'
    rounding = ROUND_FLOOR if short else ROUND_CEILING
    with localcontext() as context:
        context.prec = 80
        stop = (rate*(1-stoploss if short else 1+stoploss)/tick).to_integral_value(rounding=rounding)*tick
        equilibrium = rate*((2-fee)/(1+maintenance) if short else fee/(1-maintenance))
        liquidation = (equilibrium/tick).to_integral_value(rounding=rounding)*tick
        # Require room through the stop, dropping the maintenance deduction
        # and using the greatest maintenance rate of the signed tiers.
        if (max(stop,rate)*amount >= tiers[-1][1]
                or not liquidation_outside_stop(price=rate,stop=stop,liquidation=liquidation,
                                                side='short' if short else 'long')):
            raise ValueError('live_net_open_risk_stop_headroom')
    return {'stop_price':str(stop),'liquidation_price':str(liquidation),
            'stoploss':str(stoploss),'price_tick':str(tick),'maintenance_upper':str(maintenance)}


def live_target_add_risk(order, *, position, bracket, leverage, stop_price, fee_rate,
                         liquidation_buffer, maximum_notional):
    """Bound the original stop after a same-position isolated Binance LIMIT add.

    The caller provides the independently read position, symbol configuration
    and brackets. The test takes no credit for new collateral and uses the
    greatest maintenance ratio across all tiers, with no maintenance deduction.
    """
    def number(value):
        # Bound signed decimal fields before exact scaled-surplus arithmetic.
        try:
            result = decimal(value)
        except (ValueError, ArithmeticError) as error:
            raise ValueError('live_target_add_risk_decimal') from error
        if not -24 <= result.adjusted() <= 24 or result.as_tuple().exponent < -24:
            raise ValueError('live_target_add_risk_decimal')
        return result

    if not all(type(value) is dict for value in (order, position, bracket)):
        raise ValueError('live_target_add_risk_source')
    pair = order.get('pair')
    if (order.get('action') != 'ADD' or order.get('order_type') != 'limit'
            or order.get('reduce_only') is not False or order.get('side') not in ('buy', 'sell')
            or type(pair) is not str or re.fullmatch(r'[A-Z0-9]{1,32}/USDT:USDT', pair) is None):
        raise ValueError('live_target_add_risk_order')
    symbol = pair.split('/')[0] + 'USDT'
    if (position.get('symbol') != symbol or position.get('positionSide') != 'BOTH'
            or position.get('marginAsset') != 'USDT' or bracket.get('symbol') != symbol):
        raise ValueError('live_target_add_risk_symbol')

    signed_held, entry, wallet, mark = (number(position.get(key)) for key in (
        'positionAmt', 'entryPrice', 'isolatedWallet', 'markPrice'))
    side = 1 if order['side'] == 'buy' else -1
    if (signed_held * side <= 0 or signed_held != number(order.get('position_quantity'))
            or number(order.get('in_flight_quantity', '0')) != 0 or min(entry, wallet, mark) <= 0):
        raise ValueError('live_target_add_risk_position')
    quantity, price = (number(order.get(key)) for key in ('amount', 'limit_price'))
    leverage, stop, fee, buffer, maximum_notional = map(number, (
        leverage, stop_price, fee_rate, liquidation_buffer, maximum_notional))
    if (min(quantity, price, stop, maximum_notional) <= 0 or leverage < 1 or leverage % 1
            or ('leverage' in order and leverage != number(order['leverage']))
            or not 0 <= fee < 1 or not 0 <= buffer < 1):
        raise ValueError('live_target_add_risk_policy')
    if side * (mark - stop) <= 0 or side * (price - stop) <= 0:
        raise ValueError('live_target_add_risk_stop_already_crossed')

    tiers = _live_target_bracket_tiers(bracket,number)

    with localcontext() as context:
        context.prec = 160  # Products and sums of the bounded input decimals are exact.
        held = abs(signed_held)
        full_amount = held + quantity
        old_value = held * entry
        added_value = quantity * price
        full_value = old_value + added_value
        # A short LIMIT can fill above its limit. Stress the entire pre-stop
        # interval here; the exchange's signed leverage cap also applies at fill.
        cap_reference = max(mark, price, stop)
        projected_notional = max(full_value, full_amount * cap_reference)
        if (projected_notional > maximum_notional or not any(
                floor <= projected_notional < cap and leverage <= tier_leverage
                for floor, cap, _, tier_leverage in tiers)):
            raise ValueError('live_target_add_risk_notional_cap')

        maintenance = max(tier[2] for tier in tiers)
        if side == -1 and (1 + buffer) * fee >= 1 - buffer * maintenance:
            raise ValueError('live_target_add_risk_fee_bound')
        entry_fee = added_value * fee
        # The SDK uses abs(liquidation - blended entry) as its buffer distance.
        # Test both linear branches. Each surplus is affine in fill quantity;
        # a better LIMIT fill helps even after accounting for its changed fee.
        base_surpluses, full_surpluses = [], []
        for shift in (buffer, -buffer):
            scale = 1 - shift
            base = scale * wallet + (side - maintenance) * held * stop - (side - shift * maintenance) * old_value
            full = (scale * (wallet - entry_fee) + (side - maintenance) * full_amount * stop
                    - (side - shift * maintenance) * full_value)
            if max(held * stop - shift * old_value, full_amount * stop - shift * full_value) >= scale * tiers[-1][1]:
                raise ValueError('live_target_add_risk_stop_headroom')
            base_surpluses.append(base)
            full_surpluses.append(full)
        base, full = min(base_surpluses), min(full_surpluses)
        if base <= 0 or full <= 0 or wallet <= entry_fee:
            raise ValueError('live_target_add_risk_stop_headroom')

        collateral = wallet-entry_fee
        liquidation = ((full_value-collateral) / (full_amount*(1-maintenance)) if side==1
                       else (full_value+collateral) / (full_amount*(1+maintenance)))
        liquidation = max(Decimal(0),liquidation).quantize(Decimal('0.000000000000000001'),
                         rounding=ROUND_CEILING if side==1 else ROUND_FLOOR)
        if not liquidation_outside_stop(price=price,stop=stop,liquidation=liquidation,
                                        side='long' if side==1 else 'short'):
            raise ValueError('live_target_add_risk_stop_headroom')

        def fixed(value):
            return format(value.normalize(), 'f') if value else '0'

        return {'state': 'READY', 'pair': pair, 'side': order['side'], 'leverage': fixed(leverage),
                'position_quantity': fixed(signed_held), 'amount': fixed(quantity), 'limit_price': fixed(price),
                'entry_price': fixed(entry), 'mark_price': fixed(mark), 'isolated_wallet': fixed(wallet),
                'stop_price': fixed(stop), 'liquidation_price': fixed(liquidation),
                'liquidation_buffer': fixed(buffer), 'fee_rate': fixed(fee),
                'entry_fee_at_limit': fixed(entry_fee), 'credited_collateral': '0',
                'maintenance_rate_upper_bound': fixed(maintenance), 'maintenance_deduction': '0',
                'current_scaled_stop_surplus': fixed(base), 'full_scaled_stop_surplus': fixed(full),
                'pre_stop_reference_price': fixed(cap_reference), 'projected_notional': fixed(projected_notional),
                'maximum_notional': fixed(maximum_notional)}


def _quote_clock():
    """Clock for checking peer commission quotes in the forecast sizing path."""
    return datetime.now(timezone.utc)


def _nr_peer_input(row, strategy, binding, pair, opened):
    """Keep the original same-candle analysis seen by the planner."""
    from executor.current_commission import check_quote

    raw, quote_raw = row.get('qf_frozen_signal_context'), row.get('qf_commission_quote_json')
    if type(raw) is not str or not 0 < len(raw.encode()) <= 4096:
        return None
    if type(quote_raw) is not str or not 0 < len(quote_raw.encode()) <= 1024:
        return None
    context, quote = json.loads(raw), json.loads(quote_raw)
    export = strategy.model_exports[pair]
    features = export['features']
    model = export['model_version']
    if row['qf_frozen_model_version'] != model:
        return None
    closed = opened + timedelta(minutes=1)
    decided = datetime.fromisoformat(context['decision_observed_at'].replace('Z', '+00:00'))
    next_funding = datetime.fromisoformat(context['commission_funding_observation']['funding_timestamp'].replace('Z', '+00:00'))
    slot = closed.isoformat().replace('+00:00', 'Z')
    check_quote(binding, quote, pair, slot, now=decided)
    flags = [row['enter_long'], row['enter_short']]
    if flags not in ([0, 0], [1, 0], [0, 1]) or row['do_predict'] != 1:
        return None
    flags = list(map(int, flags))
    if next_funding - decided <= timedelta(minutes=60):
        return None
    costs = deepcopy(strategy.commission_observations[pair]['60'])
    costs.update(observed_at=quote['observed_at'], valid_until=quote['valid_until'],
                 source_ref='CURRENT_ACCOUNT_COMMISSION#' + quote['source_sha256'],
                 funding_observed_at=context['decision_observed_at'], funding_timestamp=next_funding.isoformat(),
                 funding_source_ref=f'Freqtrade.DataProvider.funding_rate:{pair}:fundingTimestamp')
    for side in ('long', 'short'):
        costs[side].update(entry_fee_rate=float(quote['fee_rate']), exit_fee_rate=float(quote['fee_rate']),
                           funding_cost_rate=0.0)
    expected = dict(schema_version=1, pair=pair, model_version=model, feature_columns=features,
                    feature_values=[float(row[name]) for name in features], prediction_column='&-return_60m',
                    prediction=float(row['&-return_60m']), do_predict=1, candle_open_at=opened.isoformat(),
                    candle_closed_at=closed.isoformat(), decision_observed_at=decided.isoformat(),
                    entry_side={(0, 0):None, (1, 0):'long', (0, 1):'short'}[tuple(flags)],
                    commission_funding_observation=costs, model_valid_until=strategy.model_valid_until[pair])
    if costs['complete'] is not True or raw != json.dumps(expected, sort_keys=True, separators=(',', ':'), allow_nan=False):
        return None
    return dict(pair=pair, flags=flags, analysis_json=raw, analysis_sha256=hashlib.sha256(raw.encode()).hexdigest(),
                quote_body=dict(commission_quote=quote, fee_rate=quote['fee_rate'], signal_at=slot))


def _rule_probe_close(strategy, binding, policy, pair, side, now):
    """Return the decision hour of the authorized signed rule, using the worker clock."""
    pin = policy['rule_probe']
    scope = binding['account_gate_scope']
    if binding.get('mode') == 'DRYRUN':
        from executor.account_native_client import native_paper_engine
        if native_paper_engine(binding)['freqtrade_version'] != '2026.11':
            raise ValueError('dynamic_rule_probe_binding')
        proof = binding.get('paper_rule')
        if (scope.get('environment') != 'TEST' or scope.get('live_enabled') is not False
                or binding.get('live_entry_admission') is not None or not isinstance(proof, dict)
                or set(proof) != {'registered_rule', 'plan_sha256', 'prereg_sha256', 'replay_sha256'}
                or any(not re.fullmatch('[0-9a-f]{64}', str(proof[k]))
                       for k in ('plan_sha256', 'prereg_sha256', 'replay_sha256'))
                or proof['plan_sha256'] != pin['plan_sha256']):
            raise ValueError('dynamic_rule_probe_binding')
        rule = proof['registered_rule']
        valid_until = rule['end']
    else:
        authority = binding.get('live_entry_admission')
        if (binding.get('mode') != 'LIVE' or scope.get('environment') != 'LIVE'
                or not isinstance(authority, dict) or not isinstance(authority.get('probe_binding'), dict)
                or not isinstance(authority.get('registered_rule'), dict)):
            raise ValueError('dynamic_rule_probe_binding')
        seal, rule = authority['probe_binding'], authority['registered_rule']
        if (any(not isinstance(item, str) or not re.fullmatch('[0-9a-f]{64}', item)
                for item in (authority.get('receipt_sha256'), seal.get('registration_sha256'), seal.get('authority_sha256')))
                or authority.get('kind') != 'OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC'
                or authority.get('original_sha256') != pin['plan_sha256'] or seal.get('plan_sha256') != pin['plan_sha256']):
            raise ValueError('dynamic_rule_probe_binding')
        registered = datetime.fromisoformat(seal['registered_at'].replace('Z', '+00:00'))
        if registered > datetime.fromisoformat(rule['start'].replace('Z', '+00:00')):
            raise ValueError('dynamic_rule_probe_window')
        valid_until = authority['valid_until']
    settings = rule['settings']
    actual = {name: getattr(strategy, name, None) for name in settings}
    actual.update(threshold=str(strategy.threshold), stoploss=str(strategy.stoploss))
    if (scope.get('entry_sizing') != MINIMUM_ENTRY_SIZING
            or binding.get('strategy_sha256') != pin['strategy_sha256']
            or type(strategy).__name__ != binding['strategy_class'] or side != 'long'
            or binding['pairs'] != rule['pairs'] or strategy._pairs != frozenset(rule['pairs']) or pair not in strategy._pairs
            or actual != settings
            or strategy._start != datetime.fromisoformat(rule['source_start'].replace('Z', '+00:00'))
            or strategy._sample_end != datetime.fromisoformat(rule['sample_end'].replace('Z', '+00:00'))
            or strategy.end != datetime.fromisoformat(rule['paper_end'].replace('Z', '+00:00'))):
        raise ValueError('dynamic_rule_probe_binding')
    decision = now.replace(minute=0, second=0, microsecond=0)
    start = datetime.fromisoformat(rule['start'].replace('Z', '+00:00'))
    end = datetime.fromisoformat(rule['end'].replace('Z', '+00:00'))
    deadline = min(datetime.fromisoformat(binding['expires_at'].replace('Z', '+00:00')),
                   datetime.fromisoformat(valid_until.replace('Z', '+00:00')), end, strategy._sample_end)
    if (not max(start, strategy._start) <= decision <= now < deadline
            or (now-decision).total_seconds() >= policy['signal_ttl_seconds']
            or now + timedelta(hours=strategy.hold_hours) >= strategy.end):
        raise ValueError('dynamic_rule_probe_window')
    return decision, rule


def _rule_probe_signal(frame, rule, decision):
    """Measure holding-period returns on precisely the closes available to the delayed signal."""
    import pandas as pd

    settings, delay = rule['settings'], rule['delay_hours']
    required = settings['startup_candle_count']
    if frame is None or frame.empty:
        raise ValueError('dynamic_rule_history_incomplete')
    if 'date' not in frame:
        raise ValueError('dynamic_rule_history_clock')
    frame = frame.tail(required)
    dates = pd.DatetimeIndex(frame['date'])
    if dates.tz is not None and (dates + pd.Timedelta(hours=1) > decision).any():
        raise ValueError('dynamic_rule_future_candle')
    if len(frame) < required:
        raise ValueError('dynamic_rule_history_incomplete')
    if (dates.tz is None or dates[-1] + pd.Timedelta(hours=1) != decision
            or not (dates[1:] - dates[:-1] == pd.Timedelta(hours=1)).all()):
        raise ValueError('dynamic_rule_history_clock')
    if 'close' not in frame:
        raise ValueError('dynamic_rule_history_incomplete')
    closes = pd.to_numeric(frame['close'].iloc[:-delay], errors='coerce').astype(float)
    if not closes.map(lambda price: math.isfinite(price) and price > 0).all():
        raise ValueError('dynamic_rule_history_price')
    # The signed expression observes closes through the registered decision delay.
    observed = float(closes.iloc[-1] / closes.iloc[0] - 1)
    row = frame.iloc[-1]
    if row.get('qf_commission_quote_status'):
        raise ValueError('dynamic_rule_pair_commission_unavailable')
    active = observed > float(settings['threshold'])
    if (not math.isfinite(observed) or float(row['closed_return']) != observed
            or row['enter_long'] != int(active) or row.get('enter_short', 0) != 0):
        raise ValueError('dynamic_rule_signal_changed')
    if not active:
        return None
    hold = settings['hold_hours']
    returns = closes.pct_change(periods=hold, fill_method=None).iloc[hold:]
    risk = float(returns.std())
    if not math.isfinite(risk) or risk <= 0:
        raise ValueError('dynamic_rule_holding_risk_unknown')
    return dict(strength=str(observed), allocation_risk_distance=str(risk), holding_hours=hold,
                sample_count=len(returns), risk_distance_kind='REALIZED_HOLDING_RETURN_VOLATILITY',
                strength_basis='DELAYED_CLOSED_RETURN', from_candle=dates[0].isoformat(),
                through_candle=dates[-delay-1].isoformat(), decision_at=decision.isoformat())


def native_plan(bot, binding, control, pair, rate, side, ordertype, *, fee_rate=None, daily_diagnostic=None):
    """Read-only planning against the same native wallet, markets and strategy.

    The native Binance liquidation estimator uses cached leverage tiers. Re-evaluate
    the tier after quantity precision. Nothing here submits or alters an order.
    """
    scope = binding['account_gate_scope']
    policy = validate_policy(scope['account_policy'])
    minimum_only = scope.get('entry_sizing') == MINIMUM_ENTRY_SIZING
    account = control['account_gate']
    if account['source_sha256'] != control.get('live_venue', {}).get('source_sha256',
            account['source_sha256']):
        raise ValueError('dynamic_account_source_binding')
    stop = abs(decimal(bot.strategy.stoploss))
    if not 0 < stop < 1:
        raise ValueError('dynamic_initial_stop_required')
    # The protected policy explicitly selects this allocation algorithm. A
    # strategy attribute alone must never migrate an existing account policy.
    horizon = policy.get('horizon_minutes') if policy['algorithm'] == 'FORECAST_HORIZON_EXPOSURE_V1' else None
    rule_probe = policy['algorithm'] == RULE_PROBE
    scheduled = daily_diagnostic is not None
    if scheduled and (not rule_probe or not minimum_only or ordertype != 'market' or side != 'long'
                      or not isinstance(daily_diagnostic, dict)
                      or set(daily_diagnostic) != {'command_id','config_sha256','slot'}
                      or binding['mode'] != 'LIVE'
                      or binding.get('daily_execution_role') != 'OWNER_DAILY_DIAGNOSTIC'
                      or daily_diagnostic['config_sha256'] != binding.get('daily_config_sha256')):
        raise ValueError('unbound_registered_daily_entry')
    if rule_probe:
        rule_now = datetime.now(timezone.utc)
        decision, rule = _rule_probe_close(bot.strategy, binding, policy, pair, side, rule_now)
        from executor.current_commission import REGISTERED_RULE_FEES, check_paper_rule_quote, check_quote
        verify_rule_quote = check_paper_rule_quote if binding.get('mode') == 'DRYRUN' else check_quote
        tariff = (binding.get('paper_rule_commission') if binding.get('mode') == 'DRYRUN'
                  else binding.get('execution_commission_read'))
        if fee_rate is None or (tariff or {}).get('mode') != REGISTERED_RULE_FEES:
            raise ValueError('dynamic_rule_commission_quote_required')
        if scheduled and daily_diagnostic['slot'] != decision.isoformat().replace('+00:00', 'Z'):
            raise ValueError('unbound_registered_daily_entry')
    selected_frame, cutoff = None, None
    if horizon is not None:
        import pandas as pd
        if getattr(bot.strategy, 'trade_horizon', None) != horizon:
            raise ValueError('dynamic_forecast_policy_strategy_mismatch')
        selected_frame, _ = bot.dataprovider.get_analyzed_dataframe(pair, bot.strategy.timeframe)
        if selected_frame is None or selected_frame.empty:
            raise ValueError('dynamic_causal_signal_inputs_missing')
        cutoff = pd.Timestamp(selected_frame.iloc[-1]['date'])
    weights, selected_vol, signal_inputs, excluded_signals = {}, None, {}, {}
    peer_input = None
    # A horizon prediction is an expected return; it only pays if it beats the
    # round-trip fee. The selected pair uses the same fee source as the order plan
    # below. With a signed commission read bound, every other fee must pass the same
    # check the order path applies to the selected pair's quote (this pair, the bound
    # policy and source, the signal clock, still valid, equal to the protected control's
    # current quote); one that fails stays in the budget at its gross strength (below).
    def entry_fee(name, row):
        if name == pair and fee_rate is not None:
            return decimal(fee_rate), 'SELECTED_ORDER_FEE'
        if binding.get('execution_commission_read') is None:
            return max(decimal(bot.exchange.get_fee(symbol=name, taker_or_maker=kind))
                       for kind in ('maker', 'taker')), 'EXCHANGE_FEE_SCHEDULE'
        from executor.current_commission import base_quote, check_quote
        from freqtrade.exchange import timeframe_to_seconds
        try:
            quote = json.loads(row['qf_commission_quote_json'])
            closed = pd.Timestamp(row['date']).to_pydatetime() + timedelta(seconds=timeframe_to_seconds(bot.strategy.timeframe))
            check_quote(binding, quote, name, closed.isoformat().replace('+00:00', 'Z'), now=_quote_clock())
            # The protected control's current quote for this pair, as the entry guard compares it:
            # a quote from a superseded source passes the field check but is no longer the fee.
            if control.get('commission_quotes', {}).get(name) != base_quote(quote):
                return None, 'UNKNOWN'
            return decimal(quote['fee_rate']), 'PAIR_COMMISSION_QUOTE'
        except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
            return None, 'UNKNOWN'
    for name in () if scheduled else binding['pairs']:
        frame, _ = ((selected_frame, None) if name == pair and selected_frame is not None else
                    bot.dataprovider.get_analyzed_dataframe(name, bot.strategy.timeframe))
        if rule_probe:
            try:
                observation = _rule_probe_signal(frame, rule, decision)
            except ValueError as error:
                missing = ('dynamic_rule_history_incomplete', 'dynamic_rule_history_clock',
                           'dynamic_rule_history_price', 'dynamic_rule_pair_commission_unavailable')
                if name == pair or str(error) not in missing:
                    raise
                excluded_signals[name] = dict(reason=str(error))
                continue
            if observation is None:
                if name == pair:
                    raise ValueError('dynamic_rule_signal_absent')
                excluded_signals[name] = dict(reason='RULE_SIGNAL_ABSENT')
                continue
            try:
                marker = json.loads(frame.iloc[-1]['qf_commission_quote_json'])
                verify_rule_quote(binding, marker, name, decision.isoformat().replace('+00:00', 'Z'),
                            now=rule_now, fee_rate=fee_rate if name == pair else None)
            except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
                if name == pair:
                    raise ValueError('dynamic_rule_pair_commission_unavailable') from exc
                excluded_signals[name] = dict(reason='dynamic_rule_pair_commission_unavailable')
                continue
            signal_inputs[name] = observation
            risk = decimal(observation['allocation_risk_distance'])
            weights[name] = decimal(observation['strength']) / risk
            if name == pair:
                selected_vol = risk
            continue
        if frame is not None and not frame.empty and cutoff is not None and name != pair:
            last_at = pd.Timestamp(frame.iloc[-1]['date'])
            if last_at != cutoff:
                excluded_signals[name] = dict(reason='NOT_SAME_CURRENT_SIGNAL_CANDLE', last_candle_at=last_at.isoformat())
                continue
        if frame is None or len(frame) < 3:
            continue
        row = frame.iloc[-1]
        if (name != pair and horizon == 60 and bot.strategy.timeframe == '1m' and len(binding['pairs']) == 2
                and binding.get('execution_commission_read') is not None):
            try:
                peer_input = _nr_peer_input(row, bot.strategy, binding, name, cutoff)
            except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
                pass  # Absent evidence leaves the original financial decision alone.
        if name != pair and not (row.get('enter_long') == 1 or row.get('enter_short') == 1):
            continue
        returns = frame['close'].astype(float).pct_change().dropna()
        # Existing frozen strategy warm-up controls the causal estimation window.
        count = max(2, int(bot.strategy.startup_candle_count))
        risk_distance = stop
        if horizon is not None:
            dates = pd.DatetimeIndex(pd.to_datetime(frame['date'], utc=True))
            if dates.hasnans or dates.has_duplicates or not dates.is_monotonic_increasing:
                raise ValueError('dynamic_forecast_candle_time_order')
            closes = frame['close'].astype(float).set_axis(dates)
            # Elapsed-time lookup: missing candles never become a shorter horizon.
            returns = (closes / closes.reindex(dates - pd.Timedelta(minutes=horizon)).to_numpy() - 1).dropna()
            column = policy['prediction_column']
            prediction = float(row.get(column, float('nan')))
            if row.get('do_predict') != 1 or not math.isfinite(prediction):
                continue
            direction = 'long' if prediction > 0 else 'short' if prediction < 0 else None
            flags = (row.get('enter_long') == 1, row.get('enter_short') == 1)
            matching = flags == ((True, False) if direction == 'long' else (False, True))
            if name == pair and direction != side:
                raise ValueError('dynamic_forecast_side_mismatch')
            if not matching:
                if name == pair:
                    raise ValueError('dynamic_forecast_current_signal_missing')
                excluded_signals[name] = dict(reason='CURRENT_SIGNAL_DIRECTION_MISMATCH')
                continue
            if len(returns.tail(count)) < count or dates[-1] not in returns.index:
                if name == pair:
                    raise ValueError('dynamic_forecast_sample_window_incomplete')
                excluded_signals[name] = dict(reason='SAMPLE_WINDOW_INCOMPLETE')
                continue
            strength = abs(prediction)
        else:
            strength = abs(float(returns.iloc[-1]))
        vol = float(returns.tail(count).std())
        if not math.isfinite(vol) or not math.isfinite(strength) or vol < 0:
            continue
        if horizon is not None:
            if vol <= 0:
                continue
            fee_one_way, fee_source = entry_fee(name, row)
            if fee_one_way is None and name == pair:
                raise ValueError('dynamic_forecast_fee_unknown')
            from executor.net_edge import net_edge, round_trip_cost  # forecast path only
            if fee_one_way is None:
                # The selected pair's share is equity*w/(1+sum(w)): dropping a peer would
                # enlarge it. An unverified peer fee keeps the peer at its gross strength,
                # the largest weight any real fee could give it, so bad peer data can only
                # shrink the selected position. The peer is only a budget share here; it is
                # never tradeable on this read.
                round_trip_fee, net_strength, fee_source = 'UNKNOWN', decimal(strength), 'UNVERIFIED_GROSS_FOR_BUDGET'
            else:
                round_trip_fee = round_trip_cost(fee_one_way, 0, 0, 0)
                net_strength = net_edge(strength, fee_one_way, 0, 0, 0)
            if net_strength <= 0:
                if name == pair:
                    raise ValueError('dynamic_forecast_net_edge_not_positive')
                excluded_signals[name] = dict(reason='NET_EDGE_NOT_POSITIVE', prediction=str(prediction),
                                              round_trip_fee_rate=str(round_trip_fee), fee_source=fee_source)
                continue
            risk_distance = decimal(vol)
            signal_inputs[name] = dict(column=column, prediction=str(prediction),
                horizon_minutes=horizon, volatility=str(vol), sample_count=len(returns.tail(count)),
                allocation_risk_distance=str(risk_distance), capital_stop_ratio=str(stop),
                risk_distance_kind='HOLDING_RETURN_VOLATILITY_ESTIMATE', strength_basis='GROSS_FROZEN_PREDICTION',
                round_trip_fee_rate=str(round_trip_fee), fee_source=fee_source, net_strength=str(net_strength),
                weight_basis=('GROSS_PREDICTION_FEE_UNVERIFIED' if fee_one_way is None
                              else 'PREDICTION_NET_OF_ROUND_TRIP_FEE'),
                last_candle_at=dates[-1].isoformat(),
                model_version=str(row.get('qf_frozen_model_version', 'UNKNOWN')))
            try:
                context = row.get('qf_frozen_signal_context')
                if type(context) is str and context and len(context.encode()) <= 16_000:
                    signal_inputs[name]['signal_context_sha256'] = hashlib.sha256(context.encode()).hexdigest()
                    if name == pair:
                        signal_inputs[name]['signal_context_json'] = context
                    else:
                        signal_inputs[name]['signal_context_status'] = 'HASH_ONLY'
                else:
                    signal_inputs[name]['signal_context_status'] = 'UNKNOWN'
            except Exception:
                signal_inputs[name]['signal_context_status'] = 'UNKNOWN'
        weights[name] = (net_strength if horizon is not None else decimal(strength)) / (decimal(vol) + risk_distance)
        if name == pair:
            selected_vol = vol
    if selected_vol is None and not scheduled:
        raise ValueError('dynamic_causal_signal_inputs_missing')
    rate = decimal(rate)
    market = bot.exchange.markets[pair]
    if (not market.get('active') or not market.get('linear') or market.get('settle') != 'USDT'
            or not market.get('swap') or decimal(market.get('contractSize')) != 1):
        raise ValueError('dynamic_active_usdm_contract_required')
    if (fee_rate is not None and binding.get('execution_commission_read') is None
            and not (rule_probe and binding.get('mode') == 'DRYRUN')):
        raise ValueError('dynamic_commission_override_without_signed_policy')
    fee = (decimal(fee_rate) if fee_rate is not None else
           max(decimal(bot.exchange.get_fee(symbol=pair, taker_or_maker=kind))for kind in ('maker','taker')))
    available = min(decimal(account['available_balance']),
                    decimal(bot.wallets.get_available_stake_amount()))
    minimum_price = (_minimum_price(bot.exchange, pair, ordertype, rate, policy['signal_ttl_seconds'])
                     if minimum_only else None)
    maximum = decimal(bot.exchange.get_max_leverage(pair, float(available)))
    notional_first = horizon is not None or rule_probe
    if scheduled:
        available = min(decimal(account['equity']), available)
        if (available - decimal(account['unreflected_reservations']) <= 0
                or maximum < 1 or not 0 <= fee < 1):
            raise ValueError('dynamic_allocation_inputs')
        # Only the venue minimum is requested. No signal strength is fabricated
        # and borrowing never enlarges this diagnostic exposure.
        plan = dict(leverage='1', margin='0', algorithm=policy['algorithm'], fee_rate=str(fee),
                    exposure_basis=DAILY_PROBE_EXPOSURE, daily_diagnostic=daily_diagnostic)
    else:
        plan = allocation(equity=account['equity'], available=available,
            unreflected_reservations=account['unreflected_reservations'], weights=weights,
            pair=pair, volatility=selected_vol, stop_distance=stop,
            exchange_max_leverage=maximum, fee_rate=fee, notional_first=notional_first,
            minimum_only=minimum_only)
    if notional_first and not scheduled:
        plan.update(algorithm=policy['algorithm'], signal_inputs=signal_inputs, excluded_signals=excluded_signals,
                    allocation_risk_distance=signal_inputs[pair]['allocation_risk_distance'])
        if horizon is not None:
            # net_edge(strength, fee, 0, 0, 0): funding and slippage are not estimated here.
            plan['net_edge_costs'] = 'ROUND_TRIP_FEE_ONLY_FUNDING_SLIPPAGE_ZERO'
        if peer_input is not None:
            plan['nr_peer_input'] = peer_input
    leverage, margin = decimal(plan['leverage']), decimal(plan['margin'])
    maximum = decimal(bot.exchange.get_max_leverage(pair, float(margin)))
    leverage = min(leverage, maximum)
    attempts=[]
    while True:
        attempt={'leverage':str(leverage)}
        try:
            if scheduled:
                target = None  # Only the native and exchange quantity floors set exposure.
            elif notional_first:
                target = decimal(plan['target_notional'])
                margin = target / leverage
                if not minimum_only and (leverage > decimal(bot.exchange.get_max_leverage(pair, float(margin)))
                        or margin > decimal(bot.exchange.get_max_pair_stake_amount(pair, float(rate), float(leverage)))):
                    raise ValueError('dynamic_native_target_exceeds_tier')
            else:
                margin = min(margin, decimal(bot.exchange.get_max_pair_stake_amount(pair, float(rate), float(leverage))))
                target = margin * leverage
            minimum = bot.exchange.get_min_pair_stake_amount(pair, float(rate), float(bot.strategy.stoploss), float(leverage))
            quantity = None if scheduled else target / rate
            if minimum_only:
                if minimum is None:
                    raise ValueError('dynamic_minimum_entry_engine_floor_missing')
                quantity = minimum_entry_quantity(market['info']['filters'], ordertype, minimum_price,
                                                  decimal(minimum) * leverage / rate)
            amount = decimal(bot.exchange.amount_to_precision(pair, float(quantity)))
            if minimum_only and quantity != amount:
                raise ValueError('dynamic_minimum_entry_engine_precision_changed')
            notional = amount * rate
            if scheduled:
                target = notional
            margin = notional / leverage
            if minimum_only and (leverage > decimal(bot.exchange.get_max_leverage(pair, float(margin)))
                    or margin > decimal(bot.exchange.get_max_pair_stake_amount(pair, float(rate), float(leverage)))):
                raise ValueError('dynamic_native_target_exceeds_tier')
            attempt.update(margin=str(margin),notional=str(notional),amount=str(amount))
            if (amount <= 0 or minimum is None or margin < decimal(minimum)
                    or margin + notional * fee > available - decimal(account['unreflected_reservations'])):
                raise ValueError('dynamic_native_minimum_or_available_balance')
            # Binance's isolatedWallet is collateral AFTER the entry commission.
            # Keep the gross margin/fee reservation above unchanged.
            entry_fee = notional * fee
            liquidation_wallet = margin - entry_fee
            if liquidation_wallet <= 0:
                raise ValueError('dynamic_native_minimum_or_available_balance')
            attempt.update(estimated_entry_fee=str(entry_fee),
                           liquidation_wallet_balance=str(liquidation_wallet))
            liquidation = bot.exchange.dry_run_liquidation_price(pair=pair, open_rate=float(rate),
                is_short=side == 'short', amount=float(amount), stake_amount=float(margin),
                leverage=float(leverage), wallet_balance=float(liquidation_wallet), open_trades=[])
            if (horizon is not None and type(liquidation) is float and liquidation < 0 and side == 'long' and leverage == 1
                    and bot.exchange.margin_mode == 'isolated' and bot.exchange.trading_mode == 'futures'
                    and liquidation_wallet == amount * rate):
                ratio, maintenance = bot.exchange.get_maintenance_ratio_and_amt(pair, float(margin))
                if decimal(maintenance) == 0 and 0 <= decimal(ratio) < 1:
                    # The pinned SDK's isolated formula is exactly zero with full
                    # collateral. Require its same float result; no epsilon or
                    # permission for arbitrary negative liquidation observations.
                    expected = (float(margin) - float(amount) * float(rate)) / (
                        float(amount) * ratio - float(amount))
                    if liquidation == expected:
                        attempt['liquidation_zero_adjustment'] = dict(raw_sdk=str(liquidation),
                            basis='ISOLATED_1X_LONG_EXACT_ZERO', maintenance_amount=str(maintenance),
                            maintenance_margin_rate=str(ratio))
                        liquidation = 0.0
            from freqtrade.exchange.exchange_utils import ROUND_DOWN, ROUND_UP
            # Exact native Trade.adjust_stop_loss semantics: capital ratio / leverage,
            # then short rounds DOWN and long rounds UP. No invented adverse-tick guard.
            raw_stop_price = float(rate) * (1 + abs(float(stop) / float(leverage)) if side == 'short'
                                           else 1 - abs(float(stop) / float(leverage)))
            stop_tick = decimal(bot.exchange.price_get_one_pip(pair, raw_stop_price))
            stop_price = decimal(bot.exchange.price_to_precision(pair, raw_stop_price,
                rounding_mode=ROUND_DOWN if side == 'short' else ROUND_UP))
            attempt.update(stop_price=str(stop_price),liquidation_price=str(liquidation))
            if liquidation is None or not liquidation_outside_stop(price=rate, stop=stop_price,
                    liquidation=liquidation, side=side):
                raise LiquidationStopRefusal(rate, amount, leverage, stop_price, liquidation, fee, account)
            attempt.update(state='ACCEPTED',margin=str(margin),notional=str(notional),
                stop_price=str(stop_price),liquidation_price=str(liquidation))
            attempts.append(attempt)
            break
        except ValueError as error:
            reason=str(error)
            attempt.update(state='REJECTED',reason=reason)
            attempts.append(attempt)
            if (not notional_first or leverage<=1 or reason not in (
                    'dynamic_native_target_exceeds_tier','dynamic_native_minimum_or_available_balance',
                    'dynamic_liquidation_not_outside_stop')):
                raise
            # Same fixed target/quantity; cheaper financing never creates exposure.
            leverage=max(Decimal(1),leverage.to_integral_value(rounding=ROUND_FLOOR)-1)
    if notional_first:plan['leverage_attempts']=attempts
    if minimum_only:
        plan.update(entry_sizing=MINIMUM_ENTRY_SIZING, minimum_filter_price=str(minimum_price),
                    original_allocation_notional=str(target))
    plan.update(margin=str(margin), leverage=str(leverage), notional=str(notional),
        amount=str(amount), price=str(rate), side=side, stop_price=str(stop_price),
        raw_stop_price=str(raw_stop_price), stop_price_tick=str(stop_tick), capital_stop_ratio=str(stop),
        liquidation_price=str(liquidation), source_sha256=account['source_sha256'],
        policy=policy, observed_at=account['observed_at'])
    order = dict(amount=str(amount), price=str(rate), notional=str(notional),
                 fee_rate=str(fee), ordertype=ordertype)
    return order, plan


def frozen_stake(context, proposed_stake=None):
    """Installed custom_stake_amount must never expose Freqtrade's fallback."""
    try:
        plan = context.get()['position_plan']
        frozen = decimal(plan['margin'])
        value = min(decimal(proposed_stake), frozen)
        result = float(value)
        return result if frozen > 0 and value > 0 and math.isfinite(float(frozen)) and math.isfinite(result) else 0.0
    except Exception:
        return 0.0
