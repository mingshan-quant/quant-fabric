"""Derive signed rule targets and reconcile them against one native account."""

from decimal import Decimal

from executor.account_gate_v1 import digest, number, sha, stamp
from executor.live_venue_v1 import pair, reconcile
from producer.contract_v1 import ContractError, utc


ZERO = Decimal(0)


def _require(condition, code):
    if not condition:
        raise ContractError(code)


def _quantity(value):
    return format(value, 'f') if value else '0'


def _sum_targets(contributions):
    totals = {}
    for positions in contributions.values():
        for symbol, quantity in positions.items():
            totals[symbol] = totals.get(symbol, ZERO) + number(quantity)
    return {symbol: _quantity(total) for symbol, total in sorted(totals.items())}


def apply_rule_decision(revision, decision, sizes, previous, *, now):
    """Apply once to each rule's desired quantities, independently of fills.

    Sizes are approved base quantities for the exact signals, with explicit
    None for denied entries. A complete published revision governs retirement.
    """
    pin = digest(revision)
    decision_pin = digest({key: value for key, value in decision.items() if key != 'decision_sha256'})
    writer = (revision['writer_run_id'], revision['writer_package_sha256'])
    boundary = utc(decision['boundary'])
    _require(decision.get('schema_version') == revision.get('schema_version') == 1
             and type(revision['revision']) is int and revision['revision'] > 0
             and (decision['run_id'], decision['writer_package_sha256']) == writer
             and decision['revision'] == revision['revision'] and decision['revision_sha256'] == pin
             and decision['decision_sha256'] == decision_pin
             and utc(revision['staged_at']) <= now and boundary <= now < utc(decision['valid_until']),
             'live_net_rule_decision_unbound')
    published = {member['package_sha256'] for member in revision['rules']}
    _require(len(published) == len(revision['rules']), 'live_net_rule_members_changed')
    members = [member for member in revision['rules']
               if utc(member['source_at']) <= now < utc(member['expires_at'])]
    packages = [member['package_sha256'] for member in members]
    _require(len(packages) == len(set(packages))
             and [rule['package_sha256'] for rule in decision['rules']] == packages
             and all(utc(decision['valid_until']) <= utc(member['expires_at']) for member in members)
             and set(sizes) <= set(packages), 'live_net_rule_members_changed')
    scope = {'schema_version': 1, 'run_id': writer[0], 'writer_package_sha256': writer[1],
             'revision': revision['revision'], 'revision_sha256': pin, 'boundary': decision['boundary'],
             'decision_sha256': decision_pin, 'sizes_sha256': digest(sizes)}
    if previous is not None:
        prior_pin = digest({key: value for key, value in previous.items() if key != 'targets_sha256'})
        _require(previous['targets_sha256'] == prior_pin
                 and (previous['run_id'], previous['writer_package_sha256']) == writer
                 and previous['revision'] <= revision['revision']
                 and utc(previous['boundary']) <= boundary,
                 'live_net_previous_target_changed')
        if utc(previous['boundary']) == boundary and previous['revision'] == revision['revision']:
            _require(all(previous[key] == value for key, value in scope.items()),
                     'live_net_same_decision_changed')
            return previous
        if previous['revision'] == revision['revision']:
            _require(previous['revision_sha256'] == pin, 'live_net_rule_revision_changed')
    prior_targets = previous['contributions'] if previous else {}
    # The rule lease limits new entries. Only an explicit removal from the
    # published set retires that rule's existing target.
    expired = {package: prior_targets[package] for package in (published - set(packages)) & prior_targets.keys()}
    contributions = dict(expired)
    for member, rule in zip(members, decision['rules']):
        package = member['package_sha256']
        signals = rule['signals']
        _require(set(signals) == set(member['pairs'])
                 and rule['source_sha256'] == member['strategy_sha256']
                 and rule['params_sha256'] == member['params_sha256']
                 and rule['config_sha256'] == member['config_fragment_sha256'],
                 'live_net_rule_source_changed')
        package_sizes = sizes.get(package, {})
        _require(set(package_sizes) == {symbol for symbol, item in signals.items() if item['entry'] is not None},
                 'live_net_entry_sizing_missing')
        before = prior_targets.get(package, {})
        wanted = {}
        for symbol, signal in signals.items():
            entry = signal['entry']
            _require(entry in (None, 'long', 'short') and type(signal['exit_long']) is bool
                     and type(signal['exit_short']) is bool, 'live_net_signal_invalid')
            old = number(before.get(symbol, '0'))
            exits_held = (old > 0 and signal['exit_long']) or (old < 0 and signal['exit_short'])
            quantity = ZERO if exits_held else old
            size = package_sizes.get(symbol)
            if size is not None:
                amount = number(size)
                _require(amount > 0 and not signal['exit_' + entry], 'live_net_entry_quantity')
                signed = amount if entry == 'long' else -amount
                _require(quantity * signed >= 0, 'live_net_entry_opposes_held_rule')
                quantity = signed
            if quantity:
                wanted[symbol] = _quantity(quantity)
        contributions[package] = wanted
    # Include previous pairs even if all their rules retired, so the account
    # planner can distinguish their new zero target from untouched instruments.
    targets = _sum_targets(contributions)
    for symbol in _sum_targets(prior_targets):
        targets.setdefault(symbol, '0')
    body = dict(scope, contributions=contributions, targets=targets,
                entry_expired_targets=_sum_targets(expired),
                retired_packages=sorted(set(prior_targets) - published))
    return dict(body, targets_sha256=digest(body))


def reconcile_rule_targets(targets, snapshot, venue, *, target_trade_ids, unknown_pairs):
    """Explain each delta using the original exchange position and open order."""
    verified = reconcile(snapshot, venue)
    _require(verified['reconciled'], 'live_net_account_unreconciled')
    trades = {}
    for trade in snapshot['trades']:
        if trade['is_open']:
            trades.setdefault(trade['pair'], []).append(trade['id'])
    native_orders = {(order['ft_pair'], str(order['order_id'])): order
                     for order in snapshot['orders'] if order['ft_is_open']}
    open_orders = {}
    for order in venue['open_orders']:
        symbol, order_id = pair(order['symbol']), str(order['orderId'])
        native = native_orders[symbol, order_id]
        side = order['side']
        _require(side in ('BUY', 'SELL') and native['ft_order_side'] in (side.lower(), 'stoploss'),
                 'live_net_working_order_side')
        amount, filled = number(order['origQty']), number(order['executedQty'])
        _require(0 <= filled < amount, 'live_net_working_order_quantity')
        remaining = amount - filled
        # Protection is managed by the original native path and acquires no
        # scheduled-target reservation in the net calculation.
        if native['ft_order_side'] != 'stoploss':
            signed = remaining if side == 'BUY' else -remaining
            open_orders.setdefault(symbol, []).append((order_id, native['ft_trade_id'], signed))

    result = {}
    wanted = targets['targets']
    symbols = set(wanted) | {symbol for symbol, ids in trades.items() if set(ids) & target_trade_ids}
    for symbol in sorted(symbols):
        ids, pending = trades.get(symbol, []), open_orders.get(symbol, [])
        holding = number(venue['quantities'].get(symbol, '0'))
        target = number(wanted.get(symbol, '0'))
        effective = ZERO if holding * target < 0 else target
        change = effective - holding
        row = {'target_quantity': _quantity(target), 'position_quantity': _quantity(holding),
               'effective_target_quantity': _quantity(effective), 'trade_id': ids[0] if len(ids) == 1 else None,
               'order_ids': [order_id for order_id, _, _ in sorted(pending)]}
        if (symbol in unknown_pairs or len(ids) > 1 or len(pending) > 1
                or (pending and pending[0][1] not in ids) or (holding and not ids)):
            row.update(state='UNKNOWN', in_flight_quantity=None, residual_quantity=None)
        elif ids and ids[0] not in target_trade_ids:
            row.update(state='ORIGINAL_TRADE', in_flight_quantity=None, residual_quantity=None)
        elif pending:
            quantity = pending[0][2]
            state = ('WAIT_ORDER' if quantity * change > 0 and abs(quantity) <= abs(change)
                     else 'CANCEL_THEN_RECONCILE')
            row.update(state=state, in_flight_quantity=_quantity(quantity),
                       residual_quantity=_quantity(change - quantity))
        else:
            if not change:
                state = 'AT_TARGET'
            elif not holding:
                state = 'OPEN'
            elif holding * change > 0:
                state = 'ADD'
            else:
                state = 'CLOSE' if effective == 0 else 'REDUCE'
            expired = number(targets.get('entry_expired_targets', {}).get(symbol, '0'))
            if state in ('OPEN', 'ADD') and expired * change > 0:
                state = 'WAIT_RULE_ENTRY_AUTHORITY'
            row.update(state=state, in_flight_quantity='0', residual_quantity=_quantity(change))
        result[symbol] = row
    return result


def target_order_offer(plan, symbol, lot, *, trade, rate, leverage, quote_until, now):
    """Freeze one sized lot from the reconciled plan for an account permit.

    The caller verifies the lot and quote in the original market source. The
    observation digest belongs to the retained evidence, so fresh equivalent
    account observations can validate this same immutable proposal.
    """
    delta = plan['pairs'][symbol]
    action = delta['state']
    _require(action in ('OPEN', 'ADD', 'REDUCE', 'CLOSE') and lot['state'] == 'READY'
             and not delta['order_ids'] and number(delta['in_flight_quantity']) == ZERO,
             'live_net_offer_action_unavailable')
    basis = {key: value for key, value in plan.items() if key != 'net_plan_sha256'}
    _require(plan['net_plan_sha256'] == digest(basis)
             and all(sha(plan[key]) for key in ('revision_sha256', 'decision_sha256', 'targets_sha256')),
             'live_net_offer_plan_changed')
    position, target, residual = (number(delta[key]) for key in (
        'position_quantity', 'effective_target_quantity', 'residual_quantity'))
    reduce_only = action in ('REDUCE', 'CLOSE')
    quantity, price, multiple = number(lot['amount']), number(rate), number(leverage)
    expected_side = 'buy' if residual > ZERO else 'sell'
    _require(residual != ZERO and target - position == residual and position * target >= ZERO
             and reduce_only == (position * residual < ZERO)
             and (position == ZERO) == (action == 'OPEN') and (target == ZERO) == (action == 'CLOSE')
             and number(lot['requested_amount']) == abs(residual)
             and ZERO < quantity <= abs(residual)
             and (action != 'CLOSE' or quantity == abs(position))
             and (action != 'REDUCE' or quantity < abs(position))
             and lot['pair'] == symbol and lot['side'] == expected_side and lot['reduce_only'] is reduce_only,
             'live_net_offer_quantity_changed')
    if action == 'OPEN':
        _require(trade is None and delta['trade_id'] is None, 'live_net_offer_original_trade_changed')
    else:
        _require(type(trade) is dict and type(delta['trade_id']) is int
                 and trade['id'] == delta['trade_id'] and trade['pair'] == symbol
                 and trade['is_short'] is (position < ZERO) and number(trade['leverage']) == multiple,
                 'live_net_offer_original_trade_changed')
    if lot['order_type'] == 'limit':
        _require(number(lot['limit_price']) == price, 'live_net_offer_price_changed')
    else:
        _require(lot['order_type'] == 'market' and lot['limit_price'] is None,
                 'live_net_offer_price_changed')
    deadline = min(utc(plan['valid_until']), utc(quote_until))
    _require(price > ZERO and multiple >= 1 and number(lot['notional']) == quantity * price
             and utc(plan['boundary']) <= now < deadline, 'live_net_offer_price_or_expiry')
    client = 'qf-' + digest([plan['run_id'], plan['revision_sha256'], plan['decision_sha256'],
                             symbol, action, _quantity(position), _quantity(target)])[:28]
    return {'run_id': plan['run_id'], 'writer_package_sha256': plan['writer_package_sha256'],
            'revision_sha256': plan['revision_sha256'], 'decision_sha256': plan['decision_sha256'],
            'targets_sha256': plan['targets_sha256'], 'client_order_id': client,
            'trade_id': delta['trade_id'], 'target_trade': trade, 'pair': symbol,
            'action': action, 'side': expected_side, 'reduce_only': reduce_only,
            'order_type': lot['order_type'], 'limit_price': lot['limit_price'], 'amount': _quantity(quantity),
            'rate': _quantity(price), 'leverage': _quantity(multiple), 'position_quantity': _quantity(position),
            'target_quantity': _quantity(target), 'in_flight_quantity': '0',
            'signal_at': plan['boundary'], 'valid_until': stamp(deadline)}
