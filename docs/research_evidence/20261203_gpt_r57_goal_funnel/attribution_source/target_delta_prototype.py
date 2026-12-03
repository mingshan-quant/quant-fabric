"""Offline reference planner, NOT a second executor and NOT production code.

All quantities are signed base-asset/contract amounts. Risk allocation, signing,
auth, exchange observations and execution remain the existing Hub's job. The
small SQLite helpers demonstrate fields to put in its existing persistent DB.
No exchange client, service, scheduler, credentials or network is used here.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_DOWN
import hashlib
import json
import math
import sqlite3


def dec(value):
    if isinstance(value, bool):
        raise ValueError('boolean_quantity')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('nonfinite_quantity')
    return result


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def aggregate(rows, managed_symbols=()):
    """Combine ALLOCATED alpha contributions before filters/rounding.

    ACTIVE with a zero contribution can mean waiting; it stays in the registry.
    A retired rule contributes zero, even if its last signal was nonzero. Full
    snapshots retain previous managed symbols, so omission cannot strand a coin.
    This is accounting netting, not a claim that raw alpha forecasts can be added.
    """
    seen, quantities = set(), {pair: Decimal(0) for pair in managed_symbols}
    for row in rows:
        identity = row['rule_id']
        if identity in seen or row['state'] not in ('ACTIVE', 'RETIRED'):
            raise ValueError('rule_identity_or_lifecycle')
        seen.add(identity)
        for pair, quantity in row['quantities'].items():
            amount = dec(quantity)
            quantities.setdefault(pair, Decimal(0))
            if row['state'] == 'ACTIVE':
                quantities[pair] += amount
    return {pair: str(value) for pair, value in sorted(quantities.items())}


def create_probe_tables(connection):
    connection.execute('CREATE TABLE IF NOT EXISTS target_cursor '
        '(scope TEXT PRIMARY KEY, revision INTEGER NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL)')
    connection.execute('CREATE TABLE IF NOT EXISTS target_probe_intents '
        '(intent_id TEXT PRIMARY KEY, body TEXT NOT NULL)')


def accept_target(connection, body, now):
    """Caller first authenticates the complete snapshot; transaction is caller's.

    An authenticated, well-formed expired high revision advances the watermark
    but cannot increase risk. This prevents a late older target reviving it.
    Duplicate reception may still cause reconciliation; it never is an order.
    """
    if (type(body.get('revision')) is not int or body['revision'] < 0
            or body.get('complete') is not True or not body.get('scope')):
        raise ValueError('target_identity_or_full_snapshot')
    if not dec(body['as_of']) < dec(body['expires_at']):
        raise ValueError('target_time_order')
    for quantity in body['quantities'].values():
        dec(quantity)
    if dec(body['as_of']) > dec(now):
        return 'FUTURE'
    raw = canonical(body)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    prior = connection.execute('SELECT revision,digest FROM target_cursor WHERE scope=?',
                               (body['scope'],)).fetchone()
    if prior and body['revision'] < prior[0]:
        return 'STALE'
    if prior and body['revision'] == prior[0]:
        return 'DUPLICATE' if digest == prior[1] else 'CONFLICT'
    connection.execute('INSERT INTO target_cursor VALUES(?,?,?,?) '
        'ON CONFLICT(scope) DO UPDATE SET revision=excluded.revision,digest=excluded.digest,body=excluded.body',
        (body['scope'],body['revision'],digest,raw))
    return 'ACCEPTED' if dec(now) < dec(body['expires_at']) else 'EXPIRED'


def reserve_probe_intent(connection, plan):
    """Demonstrates existing dispatch_once/outbox semantics; never calls a venue."""
    raw = canonical(plan)
    previous = connection.execute('SELECT body FROM target_probe_intents WHERE intent_id=?',
                                  (plan['intent_id'],)).fetchone()
    if previous:
        return 'DUPLICATE' if previous[0] == raw else 'CONFLICT'
    connection.execute('INSERT INTO target_probe_intents VALUES(?,?)', (plan['intent_id'],raw))
    return 'RESERVED'


def common_step(filters, market=True):
    kinds = {'LOT_SIZE', 'MARKET_LOT_SIZE'} if market else {'LOT_SIZE'}
    rows = {row['filterType']: row for row in filters if row['filterType'] in kinds}
    if set(rows) != kinds:
        raise ValueError('lot_filters_missing')
    steps = [dec(row['stepSize']).normalize() for row in rows.values() if dec(row['stepSize']) > 0]
    if not steps:
        raise ValueError('step_missing')
    scale = 10 ** max(0, *(-step.as_tuple().exponent for step in steps))
    return Decimal(math.lcm(*(int(step * scale) for step in steps))) / scale


def plan_delta(*, scope, revision, pair, target, holding, orders, filters, price,
               minimum_entry, risk_epoch_seen=0, risk_epoch=0, allow_increase=True,
               risk_exit=False, reconciled=True, unresolved_intent=False,
               target_valid=True, child_sequence=0):
    """One symbol's next action under the current one-pending-intent policy.

    Open/part-filled orders use signed ORIGINAL minus signed FILLED quantities.
    A pending cancellation stays live until terminal confirmation. Dormant
    protective orders are not presumed fills. The existing protective manager
    must continue operating; this prototype does not amend its orders.
    """
    holding, wanted, price = dec(holding), dec(target), dec(price)
    if price <= 0:
        raise ValueError('price')
    out = {'pair':pair, 'revision':revision, 'raw_target':str(wanted),
           'holding':str(holding), 'order_quantity':'0', 'reduce_only':False}
    if not reconciled or unresolved_intent:
        return dict(out, action='RECONCILE', reason='ORIGINAL_ORDER_OR_ACCOUNT_UNKNOWN')
    active, remaining = [], Decimal(0)
    for order in orders:
        if order['status'] == 'UNKNOWN':
            return dict(out, action='RECONCILE', reason='ORIGINAL_ORDER_UNKNOWN')
        if order['status'] not in ('OPEN','PARTIALLY_FILLED','PENDING_CANCEL','FILLED','CANCELED','REJECTED','EXPIRED'):
            raise ValueError('order_status')
        if order['status'] in ('FILLED','CANCELED','REJECTED','EXPIRED'):
            continue
        amount, filled = dec(order['quantity']), dec(order['filled'])
        if amount == 0 or amount * filled < 0 or abs(filled) > abs(amount):
            raise ValueError('order_quantity_or_fill')
        if order.get('protective') and not order.get('triggered'):
            continue
        rest = amount - filled
        if rest:
            active.append((order['order_id'], rest, order['status']))
            remaining += rest
    if risk_exit:
        wanted = Decimal(0)
    elif risk_epoch_seen < risk_epoch:
        # Neither a new revision nor alpha expiry cancels an existing risk stop.
        wanted = Decimal(0)
    elif not target_valid:
        # Expiry stops execution of the old alpha target; native risk still runs.
        wanted = holding
    stage_target = Decimal(0) if holding * wanted < 0 else wanted
    desired = stage_target - holding
    out.update(effective_target=str(wanted),stage_target=str(stage_target),
               outstanding_remaining=str(remaining),
               residual_after_orders=str(stage_target-holding-remaining))
    if active:
        if not allow_increase and any(holding == 0 or rest * holding > 0 for _,rest,_ in active):
            return dict(out, action='CANCEL_THEN_RECONCILE',
                        cancel_ids=[identity for identity,_,_ in active], reason='NEW_RISK_HALTED')
        aligned = (desired != 0 and all(rest * desired > 0 for _,rest,_ in active)
                   and abs(remaining) <= abs(desired))
        if not aligned:
            return dict(out, action='CANCEL_THEN_RECONCILE',
                        cancel_ids=[identity for identity,_,_ in active])
        return dict(out, action='WAIT_ORIGINAL_ORDERS')
    step = common_step(filters)
    quantity = (desired / step).to_integral_value(rounding=ROUND_DOWN) * step
    if quantity == 0:
        return dict(out, action='NOOP' if desired == 0 else 'DUST', residual=str(desired))
    reducing = holding != 0 and quantity * holding < 0
    if reducing:
        quantity = max(-abs(holding), quantity) if holding > 0 else min(abs(holding), quantity)
    elif not allow_increase:
        return dict(out, action='NEW_RISK_BLOCKED')
    lots = [row for row in filters if row['filterType'] in ('LOT_SIZE','MARKET_LOT_SIZE')]
    ceiling = min(dec(row['maxQty']) for row in lots)
    for row in filters:
        if row['filterType'] == 'NOTIONAL' and 'maxNotional' in row:
            maximum = dec(row['maxNotional'])
            if maximum <= 0:
                raise ValueError('notional_maximum')
            ceiling = min(ceiling, maximum / price)
    if abs(quantity) > ceiling:
        quantity = (ceiling / step).to_integral_value(rounding=ROUND_DOWN) * step * (1 if quantity > 0 else -1)
    if quantity == 0:
        return dict(out, action='DUST', residual=str(desired))
    if not reducing and abs(quantity) < dec(minimum_entry):
        return dict(out, action='BELOW_ENTRY_MINIMUM', residual=str(desired))
    if any(abs(quantity) < dec(row['minQty']) for row in lots):
        return dict(out, action='DUST', residual=str(desired))
    action = 'REDUCE' if reducing else 'OPEN_OR_ADD'
    identity = '|'.join(map(str,(scope,revision,pair,action,child_sequence)))
    return dict(out, action=action, order_quantity=str(quantity), reduce_only=reducing,
                intent_id='qf-t-'+hashlib.sha256(identity.encode()).hexdigest()[:24],
                residual=str(desired-quantity))


def freqtrade_adjustment_stake(*, delta_quantity, trade_amount, trade_stake,
                              trade_is_short, price, leverage):
    """Translate a base-quantity delta to native adjust_trade_position units."""
    quantity, amount, stake, price, leverage = map(dec,
        (delta_quantity,trade_amount,trade_stake,price,leverage))
    if min(amount,stake,price,leverage) <= 0:
        raise ValueError('native_trade_values')
    increases = quantity < 0 if trade_is_short else quantity > 0
    if increases:
        return abs(quantity) * price / leverage
    if abs(quantity) > amount:
        raise ValueError('close_before_crossing_zero')
    return -abs(quantity) * stake / amount
