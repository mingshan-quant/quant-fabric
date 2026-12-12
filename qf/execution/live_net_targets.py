"""Derive signed rule targets and reconcile them against one native account."""

from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction

from executor.account_gate_v1 import digest, number, sha, stamp
from executor.live_venue_v1 import pair, reconcile
from executor.position_policy import NET_VALIDATION_ENVELOPE
from producer.contract_v1 import ContractError, utc


ZERO = Decimal(0)
RULE_CLOSE_REASONS = {'exit_signal', 'qf_signed_retirement'}
EQUAL_VALIDATION_ENVELOPE = 'EQUAL_PER_PAIR_VALIDATION_ENVELOPE_V1'
VALIDATION_ENVELOPE_METHODS = (EQUAL_VALIDATION_ENVELOPE, NET_VALIDATION_ENVELOPE)
UNAVAILABLE_CANDLES = 'CANDLE_HISTORY_UNAVAILABLE'


def _require(condition, code):
    if not condition:
        raise ContractError(code)


def _quantity(value):
    return format(value, 'f') if value else '0'


def _check_unavailable_rule(rule):
    evidence = rule.get('unavailable_evidence')
    _require(rule['data_unavailable'] == UNAVAILABLE_CANDLES
             and type(evidence) is dict and set(evidence) == {'rows','startup_candle_count','market_sha256'}
             and type(evidence['rows']) is int and type(evidence['startup_candle_count']) is int
             and 0 < evidence['rows'] <= evidence['startup_candle_count']
             and sha(evidence['market_sha256'])
             and all(item == {'entry': None, 'exit_long': False, 'exit_short': False}
                     for item in rule['signals'].values()), 'live_net_unavailable_signal_changed')


def _sum_targets(contributions):
    totals = {}
    for positions in contributions.values():
        for symbol, quantity in positions.items():
            totals[symbol] = totals.get(symbol, ZERO) + number(quantity)
    return {symbol: _quantity(total) for symbol, total in sorted(totals.items())}


def unavailable_rule_stocks(targets):
    """Locate retained unavailable-rule longs and pairs requiring isolation."""
    limits, unsupported, affected = {}, set(), set()
    contributions = targets['contributions']
    unavailable = targets.get('unavailable_rules', {})
    _require(type(unavailable) is dict, 'live_net_unavailable_scope_changed')
    for package, symbols in unavailable.items():
        _require(package in contributions, 'live_net_unavailable_scope_changed')
        _require(type(symbols) is list and symbols == sorted(set(symbols)),
                 'live_net_unavailable_scope_changed')
        for symbol in symbols:
            affected.add(symbol)
            amount = number(contributions[package].get(symbol, '0'))
            if any(number(cells.get(symbol, '0')) < 0 for cells in contributions.values()):
                unsupported.add(symbol)
            elif amount > 0:
                limits.setdefault(symbol, set()).add(package)
            elif amount < 0:
                unsupported.add(symbol)
    return limits, unsupported, affected


def validation_weights(members):
    """Freeze equal shares of one per-pair validation envelope before signals."""
    by_pair = {}
    for member in members:
        if member.get('minimum_validation_authority') is not None and member.get('exit_only_carry') is not True:
            for symbol in member['pairs']:
                by_pair.setdefault(symbol, []).append(member['package_sha256'])
    return {symbol: {package: [1, len(packages)] for package in sorted(packages)}
            for symbol, packages in sorted(by_pair.items())}


def validation_vote_sides(revision, decision):
    counts = {}
    shares = revision['validation_weights']['shares']
    for rule in decision['rules']:
        for symbol, signal in rule['signals'].items():
            entry = signal['entry']
            if entry in ('long', 'short') and rule['package_sha256'] in shares.get(symbol, {}):
                counts[symbol] = counts.get(symbol, 0) + (1 if entry == 'long' else -1)
    return {symbol: 'buy' if count > 0 else 'sell' for symbol, count in counts.items() if count}


def _empty_expiry(prior, symbol, stock):
    """Only a bound, never-filled, fully released projection can be idle."""
    inputs = prior['expiry_inputs'][symbol]
    return (stock is not None and stock.get('pair') == symbol
            and stock.get('targets_sha256') == prior['targets_sha256']
            and isinstance(inputs.get('expired_packages'), list)
            and stock.get('expired_packages') == inputs['expired_packages']
            and stock.get('trade_id', False) is None and stock.get('latest_trade_id', False) is None
            and all(stock.get(k) == '0' for k in ('holding', 'target_quantity', 'entry_filled',
                                                  'exit_filled', 'released_stock_pending'))
            and stock.get('active') == stock.get('carried') == {}
            and inputs.get('active') == inputs.get('expired') == inputs.get('fresh') == {}
            and all(isinstance(prior.get(k), dict) for k in
                    ('targets', 'entry_boundaries', 'contributions', 'initial_order_quotes'))
            and prior['targets'].get(symbol, '0') == '0'
            and prior.get('entry_expired_targets', {}).get(symbol, '0') == '0'
            and symbol not in prior['initial_order_quotes']
            and not any(symbol in cells for cells in prior['entry_boundaries'].values()))


def _idle_validation_symbols(previous, symbols, resets=(), *, witnessed_projections=None):
    prior = previous or {}
    committed = set(prior.get('expiry_inputs', {}))
    # Do not clear any history or waive an offsetting contribution. Only the
    # next witnessed entry can use the ordinary idle validation envelope.
    for symbol in committed.intersection(witnessed_projections or ()):
        if _empty_expiry(prior, symbol, witnessed_projections[symbol]):
            committed.remove(symbol)
    for positions in prior.get('contributions', {}).values():
        committed.update(positions)
    return set(symbols) - (committed - set(resets))


def _pre_protection_entries(previous, symbol, closed):
    entries = [previous.get('entry_boundaries', {}).get(package, {}).get(symbol)
               for package, positions in previous['contributions'].items() if symbol in positions]
    return bool(entries) and all(at is not None and utc(at) <= closed for at in entries)


def validation_resets_after_protection(previous, snapshot, symbols, boundary):
    """Retain the latest original protective closure for proven flat symbols."""
    if previous is None:
        return {}
    latest = {}
    for trade in snapshot['trades']:
        symbol = trade['pair']
        if symbol in symbols and (symbol not in latest or trade['id'] > latest[symbol]['id']):
            latest[symbol] = trade
    resets = {}
    for symbol, trade in sorted(latest.items()):
        if trade['is_open'] or trade.get('exit_reason') in RULE_CLOSE_REASONS or not trade.get('exit_reason'):
            continue
        closed = _protective_close_time(trade)
        if closed < boundary and _pre_protection_entries(previous, symbol, closed):
            resets[symbol] = {'trade_id': trade['id'], 'closed_at': stamp(closed)}
    return resets


def _validation_sizes(revision, decision, envelopes, idle_symbols):
    weights = validation_weights(revision['rules'])
    method = revision['validation_weights']['method']
    _require(method in VALIDATION_ENVELOPE_METHODS and revision['validation_weights'] ==
             {'method': method, 'shares': weights},
             'live_net_validation_weights_changed')
    entries = {(rule['package_sha256'], symbol): signal['entry'] for rule in decision['rules']
               for symbol, signal in rule['signals'].items() if signal['entry'] is not None}
    selected = {symbol for package, symbol in entries if package in weights.get(symbol, {})}
    _require(type(envelopes) is dict and set(envelopes) == selected, 'live_net_validation_envelopes_required')
    netted = method == NET_VALIDATION_ENVELOPE
    unavailable_symbols = {symbol for rule in decision['rules'] if 'data_unavailable' in rule
                           for symbol in rule['signals']
                           if rule['package_sha256'] in weights.get(symbol,{})}
    quantities = {}
    for symbol in sorted(selected):
        if envelopes[symbol] is None:
            continue
        # A missing eligible vote cannot receive a share, and a fractional
        # minimum envelope cannot create an executable fresh position. Avoid
        # persisting that unfilled desire as if it were existing exposure.
        if netted and symbol in idle_symbols and symbol in unavailable_symbols:
            continue
        quantity = number(envelopes[symbol])
        _, digits, exponent = quantity.as_tuple()
        _require(quantity > 0 and -18 <= exponent <= 12 and len(digits) <= 18,
                 'live_net_validation_envelope_quantity')
        packages = weights[symbol]
        # Split exact integer subunits. The tiny remainders keep the cohort's
        # total exact even when a rational share is a repeating decimal.
        decimals = min(12, 27-len(digits))
        units = int(''.join(str(digit) for digit in digits)) * 10**decimals
        whole, remainder = divmod(units, len(packages))
        if netted and symbol in idle_symbols:
            longs = [package for package in packages if entries.get((package, symbol)) == 'long']
            shorts = [package for package in packages if entries.get((package, symbol)) == 'short']
            excess = abs(len(longs)-len(shorts))
            leading = longs if len(longs)>len(shorts) else shorts
            allocations = dict.fromkeys(longs+shorts, whole)
            if excess:
                top_up, rest = divmod(units-excess*whole, len(leading))
                for index, package in enumerate(leading):
                    allocations[package] += top_up + (index < rest)
        else:
            allocations = {package: whole + (index < remainder) for index, package in enumerate(packages)
                           if (package, symbol) in entries}
        for package, allocation in allocations.items():
            digits_at_share = Decimal(allocation).as_tuple().digits
            share = Decimal((0, digits_at_share, exponent-decimals)).normalize()
            quantities[package, symbol] = _quantity(share)
    sizes = {}
    for package, symbol in sorted(entries):
        sizes.setdefault(package, {})[symbol] = quantities.get((package, symbol))
    return sizes


def apply_rule_decision(revision, decision, sizes, previous, *, now, exit_only_packages=(), validation_envelopes=None,
                        validation_basis_sha256=None, idle_validation_pairs=None, protection_resets=None,
                        initial_order_quotes=None, expired_quote_resets=(), witnessed_projections=None):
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
    active = [member for member in revision['rules'] if utc(member['source_at']) <= now < utc(member['expires_at'])]
    packages = [member['package_sha256'] for member in active]
    expired_packages = {member['package_sha256'] for member in revision['rules'] if utc(member['expires_at']) <= now}
    exit_scope = set(exit_only_packages)
    prior_targets = previous['contributions'] if previous else {}
    prior_entries = previous.get('entry_boundaries', {}) if previous else {}
    _require(exit_scope <= expired_packages, 'live_net_rule_exit_only_scope_changed')
    members = [member for member in revision['rules'] if member['package_sha256'] in set(packages) | exit_scope]
    weights = revision.get('validation_weights', {})
    resets = protection_resets or {}
    cleared = set(resets) | set(expired_quote_resets)
    if weights.get('method') == NET_VALIDATION_ENVELOPE:
        same = previous is not None and previous['decision_sha256'] == decision_pin
        idle = set(idle_validation_pairs or ())
        _require(type(idle_validation_pairs) is list and idle_validation_pairs == sorted(idle)
                 and idle <= set(validation_envelopes or {}) and sha(validation_basis_sha256)
                 and cleared <= idle
                 and (same or _idle_validation_symbols(previous, idle, cleared,
                                                        witnessed_projections=witnessed_projections) == idle),
                 'live_net_validation_idle_basis')
        if witnessed_projections and not same:
            sides = validation_vote_sides(revision, decision)
            for symbol in idle.intersection(witnessed_projections):
                quote = (initial_order_quotes or {}).get(symbol) or {}
                _require(symbol in sides and quote.get('pair') == symbol and quote.get('side') == sides[symbol]
                         and validation_envelopes[symbol] is not None
                         and utc(quote['observed_at']) <= now < utc(quote['valid_until']),
                         'live_net_validation_expiry_quote')
        if resets and not same:
            _require(previous is not None and all(
                set(item) == {'trade_id', 'closed_at'} and type(item['trade_id']) is int and item['trade_id'] > 0
                and utc(item['closed_at']) < boundary
                and _pre_protection_entries(previous, symbol, utc(item['closed_at']))
                for symbol, item in resets.items()), 'live_net_validation_protection_basis')
        if expired_quote_resets and not same:
            prior_quotes = (previous or {}).get('initial_order_quotes', {})
            _require(all(symbol in prior_quotes and utc(prior_quotes[symbol]['valid_until']) <= boundary
                         for symbol in expired_quote_resets), 'live_net_validation_quote_reset_basis')
    else:
        _require(idle_validation_pairs is None and not cleared and initial_order_quotes is None,
                 'live_net_validation_idle_basis')
    if 'validation_weights' in revision:
        if validation_envelopes is None:
            validation_envelopes = {}
        derived = _validation_sizes(revision, decision, validation_envelopes, idle_validation_pairs)
        _require(sizes is None or sizes == derived, 'live_net_validation_sizes_changed')
        sizes = derived
    _require(len(packages) == len(set(packages))
             and [rule['package_sha256'] for rule in decision['rules']] == [member['package_sha256'] for member in members]
             and all(utc(decision['valid_until']) <= utc(member['expires_at']) for member in active)
             and set(sizes) <= set(packages), 'live_net_rule_members_changed')
    scope = {'schema_version': 1, 'run_id': writer[0], 'writer_package_sha256': writer[1],
             'revision': revision['revision'], 'revision_sha256': pin, 'boundary': decision['boundary'],
             'decision_sha256': decision_pin, 'sizes_sha256': digest(sizes)}
    unavailable_rules = {}
    for rule in decision['rules']:
        if 'data_unavailable' not in rule:
            continue
        _check_unavailable_rule(rule)
        unavailable_rules[rule['package_sha256']] = sorted(rule['signals'])
    if unavailable_rules:
        scope['unavailable_rules'] = unavailable_rules
    if 'validation_weights' in revision:
        scope['validation_envelopes'] = validation_envelopes
    if idle_validation_pairs is not None:
        scope['idle_validation_pairs'] = idle_validation_pairs
    if resets:
        scope['protection_resets'] = resets
    if initial_order_quotes is not None:
        scope['initial_order_quotes'] = initial_order_quotes
        scope['expired_quote_resets'] = sorted(expired_quote_resets)
    if validation_basis_sha256 is not None:
        _require(sha(validation_basis_sha256) and 'validation_weights' in revision, 'live_net_validation_basis')
        scope['validation_basis_sha256'] = validation_basis_sha256
    if exit_scope:
        scope.update(exit_only_packages=sorted(exit_scope), exit_only_valid_until=decision['valid_until'])
    if previous is not None:
        prior_pin = digest({key: value for key, value in previous.items() if key != 'targets_sha256'})
        _require(previous['targets_sha256'] == prior_pin
                 and (previous['run_id'], previous['writer_package_sha256']) == writer
                 and previous['revision'] <= revision['revision']
                 and utc(previous['boundary']) <= boundary,
                 'live_net_previous_target_changed')
        if utc(previous['boundary']) == boundary and previous['revision'] == revision['revision']:
            _require(all(previous.get(key) == value for key, value in scope.items())
                     and previous.get('protection_resets', {}) == resets
                     and previous.get('sizes', sizes) == sizes,
                     'live_net_same_decision_changed')
            return previous
        if previous['revision'] == revision['revision']:
            _require(previous['revision_sha256'] == pin, 'live_net_rule_revision_changed')
    _require(all(prior_targets.get(package) for package in exit_scope), 'live_net_rule_exit_only_scope_changed')
    prior_symbols = _sum_targets(prior_targets)
    if cleared:
        prior_targets = {package: {symbol: amount for symbol, amount in positions.items() if symbol not in cleared}
                         for package, positions in prior_targets.items()}
        prior_entries = {package: {symbol: at for symbol, at in entries.items() if symbol not in cleared}
                         for package, entries in prior_entries.items()}
    expired_before = {package: prior_targets[package] for package in expired_packages & prior_targets.keys()}
    contributions = {package: prior_targets[package] for package in (published - set(packages)) & prior_targets.keys()}
    entry_boundaries = {package: prior_entries.get(package, {}) for package in contributions}
    fresh = {}
    for member, rule in zip(members, decision['rules']):
        package = member['package_sha256']
        signals = rule['signals']
        if 'data_unavailable' in rule:
            _check_unavailable_rule(rule)
        exit_only = package in exit_scope
        _require(set(signals) == set(member['pairs'])
                 and rule['source_sha256'] == member['strategy_sha256']
                 and rule['params_sha256'] == member['params_sha256']
                 and rule['config_sha256'] == member['config_fragment_sha256'],
                 'live_net_rule_source_changed')
        _require((rule.get('exit_only') is True and all(item['entry'] is None for item in signals.values()))
                 if exit_only else 'exit_only' not in rule, 'live_net_rule_exit_only_signal_changed')
        package_sizes = sizes.get(package, {})
        _require(set(package_sizes) == {symbol for symbol, item in signals.items() if item['entry'] is not None},
                 'live_net_entry_sizing_missing')
        before = prior_targets.get(package, {})
        previous_boundaries = prior_entries.get(package, {})
        wanted = {}
        held_boundaries = {}
        for symbol, signal in signals.items():
            entry = signal['entry']
            _require(entry in (None, 'long', 'short') and type(signal['exit_long']) is bool
                     and type(signal['exit_short']) is bool, 'live_net_signal_invalid')
            old = number(before.get(symbol, '0'))
            exits_held = (old > 0 and signal['exit_long']) or (old < 0 and signal['exit_short'])
            quantity = ZERO if exits_held else old
            entered_at = previous_boundaries.get(symbol)
            size = package_sizes.get(symbol)
            if size is not None:
                amount = number(size)
                _require(amount > 0 and not signal['exit_' + entry], 'live_net_entry_quantity')
                signed = amount if entry == 'long' else -amount
                if quantity * signed >= 0:
                    quantity = signed
                    entered_at = decision['boundary']
                    fresh.setdefault(symbol, {})[package] = _quantity(signed)
            if quantity:
                wanted[symbol] = _quantity(quantity)
                if entered_at is not None:
                    held_boundaries[symbol] = entered_at
        contributions[package] = wanted
        entry_boundaries[package] = held_boundaries
    # Include previous pairs even if all their rules retired, so the account
    # planner can distinguish their new zero target from untouched instruments.
    targets = _sum_targets(contributions)
    for symbol in prior_symbols:
        targets.setdefault(symbol, '0')
    expired = {package: contributions[package] for package in expired_packages & contributions.keys()}
    body = dict(scope, sizes=sizes, contributions=contributions, targets=targets, entry_boundaries=entry_boundaries,
                entry_expired_targets=_sum_targets(expired),
                retired_packages=sorted(set(prior_targets) - published))
    old_inputs = {symbol: item for symbol, item in (previous or {}).get('expiry_inputs', {}).items()
                  if symbol not in cleared}
    def by_rule(group, symbol):
        return {package: positions[symbol] for package, positions in group.items() if symbol in positions}
    affected = set(old_inputs) | set(_sum_targets(expired_before))
    if affected:
        active_after = {p: contributions[p] for p in packages}
        active_before = {p: cells for p, cells in prior_targets.items() if p not in expired_packages}
        body['expiry_inputs'] = {symbol: {
            'initial_active': old_inputs.get(symbol, {}).get('initial_active', by_rule(active_before, symbol)),
            'initial_expired': {**by_rule(expired_before, symbol), **old_inputs.get(symbol, {}).get('initial_expired', {})},
            'active': by_rule(active_after, symbol), 'expired': by_rule(expired, symbol),
            'expired_packages': sorted(expired_packages),
            'fresh': fresh.get(symbol, {}),
        } for symbol in sorted(affected)}
    return dict(body, targets_sha256=digest(body))


def _trade_fills(snapshot, symbol, trade_id):
    trade = next((trade for trade in snapshot['trades'] if trade['id'] == trade_id and trade['pair'] == symbol), None)
    if trade is None or 'is_short' not in trade:
        return ZERO, ZERO
    entry_side = 'sell' if trade['is_short'] else 'buy'
    entered = exited = ZERO
    for order in snapshot['orders']:
        if order['ft_trade_id'] == trade_id:
            qty = number(str(order.get('filled') or 0))
            if order['ft_order_side'] == entry_side:
                entered += qty
            else:
                exited += qty
    return entered, exited


def _advance_expiry_stock(projection, snapshot, holding, trade_id, latest, exits):
    target = number(projection['target_quantity'])
    old = number(projection['holding'])
    if projection['trade_id'] != trade_id or projection['latest_trade_id'] != latest:
        original_closed = not holding and latest == projection['latest_trade_id']
        watermark = projection['latest_trade_id'] or 0
        replacement = (holding * target > 0 and trade_id == latest and not any(
            trade['pair'] == projection['pair'] and watermark < trade['id'] < trade_id for trade in snapshot['trades']))
        sign = -1 if target < 0 else 1
        if target * old < 0 and original_closed:
            return target, {}, ZERO
        if (not old or target * old < 0) and replacement:
            return max(ZERO, abs(target) - exits) * sign, {}, ZERO
        # A new, live same-direction grant can survive the original exit. Only
        # the proven unfilled part may enter, and only the original lifecycle
        # may be followed when the replacement also closes between polls.
        if target * old > 0 and (original_closed or replacement):
            entered, exited = _trade_fills(snapshot, projection['pair'], projection['trade_id'])
            baseline = number(projection['entry_filled'])
            if entered == exited and entered >= baseline > 0:
                residual = max(ZERO, abs(target) - abs(old) - (entered-baseline))
                return max(ZERO, residual - exits) * sign, {}, ZERO
        return holding, {}, ZERO
    direction = -1 if old < 0 else 1
    gross_exit = exits - number(projection['exit_filled'])
    _require(gross_exit >= 0, 'live_net_expiry_original_fills_regressed')
    released = number(projection.get('released_stock_pending', '0'))
    closed = max(ZERO, gross_exit - released)
    carry = {}
    for package, value in sorted(projection['carried'].items()):
        size = abs(number(value))
        remaining = max(ZERO, size - closed)
        closed = max(ZERO, closed - size)
        if remaining:
            carry[package] = _quantity(remaining * direction)
    # Do not recreate original stock removed outside the previously authorized
    # net reduction. The subtraction is from the frozen cumulative exit basis.
    planned_exit = max(ZERO, abs(old) - max(ZERO, target * direction))
    if target * direction > 0:
        target = direction * max(ZERO, abs(target) - max(ZERO, gross_exit - planned_exit))
    return target, carry, max(ZERO, released - gross_exit)


def project_rule_expiry(targets, snapshot, venue, *, target_trade_ids, unknown_pairs, retained, preceding):
    """Anchor one rule decision to original stock before consuming its live changes."""
    rows = reconcile_rule_targets(targets, snapshot, venue, target_trade_ids=target_trade_ids,
                                  unknown_pairs=unknown_pairs)
    for symbol, inputs in targets.get('expiry_inputs', {}).items():
        if symbol in retained or symbol not in rows:
            continue
        row = rows[symbol]
        if row['state'] in ('UNKNOWN', 'ORIGINAL_TRADE') or row['order_ids']:
            continue
        holding = number(row['position_quantity'])
        trade_id = row['trade_id']
        latest = max((trade['id'] for trade in snapshot['trades'] if trade['pair'] == symbol), default=None)
        entered, exits = _trade_fills(snapshot, symbol, trade_id)
        prior = preceding.get(symbol)
        base, carry, released = ((holding, {}, ZERO) if prior is None
                                 else _advance_expiry_stock(prior, snapshot, holding, trade_id, latest, exits))
        expired_packages = set(inputs['expired_packages'])
        already_expired = set(prior['expired_packages']) if prior is not None else set()
        old_active = inputs['initial_active'] if prior is None else prior['active']
        active_before = {p:q for p,q in old_active.items() if p not in expired_packages}
        active = inputs['active']
        eligible_carry = {**inputs['initial_expired'], **inputs['expired']}
        direction = -1 if holding < 0 else 1
        before = {p:number(q) for p,q in active_before.items()}
        active_backing = max(ZERO, direction * sum(before.values(), ZERO))
        # Aggregate fills do not assign old stock to an individual rule.
        # Reserve the existing active net on the held side before expired carry.
        collateral_stock = max(ZERO, abs(holding) - active_backing - sum(abs(number(q)) for q in carry.values()))
        for package, quantity in sorted(eligible_carry.items()):
            position = number(quantity) * direction
            if package not in already_expired and package not in carry and position > 0 and collateral_stock > 0:
                backed = min(position, collateral_stock)
                carry[package] = _quantity(direction * backed)
                collateral_stock -= backed
        retired_stock = sum((number(q) for package,q in carry.items() if package not in inputs['expired']), ZERO)
        carry = {p:q for p,q in carry.items() if p in inputs['expired']}
        if base * retired_stock > 0:
            retiring = min(abs(base), abs(retired_stock))
            base -= direction * retiring
            released += retiring
        after = {p:number(q) for p,q in active.items()}
        movement = sum(after.values(), ZERO) - sum(before.values(), ZERO)
        increase = {
            sign: sum(max(ZERO, max(ZERO, sign * q) - max(ZERO, sign * before.get(p, ZERO)))
                      for p,q in after.items()) for sign in (1,-1)
        }
        # Withdrawing an opposite intent can spare expired stock that was
        # never sold. An already executed exit or explicit retirement stays out.
        withdrawn = (sum(min(ZERO, direction * q) for q in after.values())
                     - sum(min(ZERO, direction * q) for q in before.values()))
        expired_offsets = sum(max(ZERO, -direction * number(q)) for package,q in old_active.items()
                              if package in expired_packages)
        unfilled_reduction = max(ZERO, abs(holding) - max(ZERO, direction * base) - released)
        backed_stock = sum(abs(number(q)) for q in carry.values())
        restorable = min(max(ZERO, withdrawn + expired_offsets), unfilled_reduction, backed_stock)
        movement += direction * min(expired_offsets, restorable)
        increase[direction] += restorable
        if not holding and not base and not movement:
            # On a new original signal an active sleeve may enter after the
            # previous Trade closed. Existing opposite active intent still nets.
            movement = sum(after.values(), ZERO)
            increase = {sign: sum(max(ZERO, sign * number(q)) for q in inputs['fresh'].values()) for sign in (1,-1)}
        target = min(max(base + movement, min(ZERO, base) - increase[-1]), max(ZERO, base) + increase[1])
        if holding and direction * retired_stock >= abs(holding):
            # A signed release of the entire original holding leaves only
            # net active intent supported by fresh authority in that direction.
            active_net = sum(after.values(), ZERO)
            active_direction = -1 if active_net < 0 else 1
            fresh_authority = sum(max(ZERO, active_direction * number(q)) for q in inputs['fresh'].values())
            target = active_direction * min(abs(active_net), fresh_authority)
        pending_exit = max(ZERO, abs(holding) - max(ZERO, direction * target))
        yield symbol, {'targets_sha256': targets['targets_sha256'], 'pair': symbol, 'trade_id': trade_id,
                       'latest_trade_id': latest, 'holding': _quantity(holding),
                       'entry_filled': _quantity(entered), 'exit_filled': _quantity(exits),
                       'target_quantity': _quantity(target), 'active': active, 'carried': carry,
                       'released_stock_pending': _quantity(min(released, pending_exit)),
                       'expired_packages': sorted(expired_packages)}


def _protective_close_time(trade):
    # Freqtrade stores UTC in SQLite, including timestamps without a zone suffix.
    try:
        closed = datetime.fromisoformat(trade['close_date'])
    except (KeyError, TypeError, ValueError):
        return datetime.max.replace(tzinfo=timezone.utc)
    return closed.replace(tzinfo=timezone.utc) if closed.tzinfo is None else closed.astimezone(timezone.utc)


def _fresh_net_after_protection(targets, symbol, protected_at):
    entries = targets.get('entry_boundaries', {})
    total = ZERO
    for package, cells in targets.get('contributions', {}).items():
        quantity = number(cells.get(symbol, '0'))
        boundary = entries.get(package, {}).get(symbol)
        if boundary is not None and utc(boundary) > protected_at:
            total += quantity
    return total


def reconcile_rule_targets(targets, snapshot, venue, *, target_trade_ids, unknown_pairs,
                           expiry_projections=None, timed_limits=None, unproved_timed_stock=(),
                           unavailable_short_reductions=()):
    """Explain each delta using the original exchange position and open order."""
    verified = reconcile(snapshot, venue)
    _require(verified['reconciled'], 'live_net_account_unreconciled')
    trades = {}
    protections = {}
    for trade in snapshot['trades']:
        if trade['is_open']:
            trades.setdefault(trade['pair'], []).append(trade['id'])
        elif trade.get('exit_reason') not in RULE_CLOSE_REASONS:
            symbol = trade['pair']
            closed_at = _protective_close_time(trade)
            protections[symbol] = max(protections.get(symbol, closed_at), closed_at)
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
    projections = expiry_projections or {}
    expired_scope = targets.get('expiry_inputs', {})
    symbols = set(wanted) | set(expired_scope) | {symbol for symbol, ids in trades.items() if set(ids) & target_trade_ids}
    for symbol in sorted(symbols):
        ids, pending = trades.get(symbol, []), open_orders.get(symbol, [])
        holding = number(venue['quantities'].get(symbol, '0'))
        target = number(wanted.get(symbol, '0'))
        projection = projections.get(symbol)
        if projection is not None and len(ids) <= 1:
            trade_id = ids[0] if ids else None
            latest = max((trade['id'] for trade in snapshot['trades'] if trade['pair'] == symbol), default=None)
            _, exits = _trade_fills(snapshot, symbol, trade_id)
            target, _, _ = _advance_expiry_stock(projection, snapshot, holding, trade_id, latest, exits)
            if timed_limits and symbol in timed_limits:
                floor = min(target,ZERO)
                target = max(floor,min(target,number(wanted.get(symbol,'0'))))
        protection_limited = False
        if symbol in protections:
            refreshed = _fresh_net_after_protection(targets, symbol, protections[symbol])
            if projection is not None or (timed_limits and symbol in timed_limits):
                # Expired-rule stock cannot reappear when fresh authority is smaller.
                if target * refreshed <= ZERO:
                    refreshed = ZERO
                elif abs(target) < abs(refreshed):
                    refreshed = target
            protection_limited = refreshed != target
            target = refreshed
        effective = ZERO if holding * target < 0 else target
        change = effective - holding
        row = {'target_quantity': _quantity(target), 'position_quantity': _quantity(holding),
               'effective_target_quantity': _quantity(effective), 'trade_id': ids[0] if len(ids) == 1 else None,
               'order_ids': [order_id for order_id, _, _ in sorted(pending)]}
        # Missing history may spare a proven short reduction only. A working
        # order or an opposite target still requires the original isolation.
        blocked_short = (symbol in unavailable_short_reductions
                         and not (len(ids) == 1 and ids[0] in target_trade_ids
                                  and not pending and holding < target <= ZERO))
        if (symbol in unknown_pairs or blocked_short or len(ids) > 1 or len(pending) > 1
                or (pending and pending[0][1] not in ids) or (holding and not ids)):
            row.update(state='UNKNOWN', in_flight_quantity=None, residual_quantity=None)
        elif ids and ids[0] not in target_trade_ids:
            row.update(state='ORIGINAL_TRADE', in_flight_quantity=None, residual_quantity=None)
        elif symbol in expired_scope and expiry_projections is not None and projection is None:
            row.update(state='WAIT_ORIGINAL_EXPIRY_STOCK', in_flight_quantity=None, residual_quantity=None)
        elif pending:
            quantity = pending[0][2]
            state = ('WAIT_ORDER' if quantity * change > 0 and abs(quantity) <= abs(change)
                     else 'CANCEL_THEN_RECONCILE')
            row.update(state=state, in_flight_quantity=_quantity(quantity),
                       residual_quantity=_quantity(change - quantity))
        else:
            if not change:
                state = 'WAIT_FRESH_RULE_AFTER_PROTECTION' if protection_limited and not holding else 'AT_TARGET'
            elif not holding:
                state = 'OPEN'
            elif holding * change > 0:
                state = 'ADD'
            else:
                state = 'CLOSE' if effective == 0 else 'REDUCE'
            expired = number(targets.get('entry_expired_targets', {}).get(symbol, '0'))
            if projection is None and state in ('OPEN', 'ADD') and expired * change > 0:
                state = 'WAIT_RULE_ENTRY_AUTHORITY'
            if state in ('OPEN','ADD') and symbol in unproved_timed_stock:
                state = 'WAIT_ORIGINAL_TIMED_STOCK'
            row.update(state=state, in_flight_quantity='0', residual_quantity=_quantity(change))
        result[symbol] = row
    return result


def target_client_id(plan, symbol):
    delta = plan['pairs'][symbol]
    position, target = (number(delta[key]) for key in ('position_quantity', 'effective_target_quantity'))
    return 'qf-' + digest([plan['run_id'], plan['revision_sha256'], plan['decision_sha256'],
                           symbol, delta['state'], _quantity(position), _quantity(target)])[:28]


def entry_attribution_basis(offer, targets, previous, *, inventory=None):
    """Freeze which rules contributed to this reconciled entry order."""
    if offer['action'] not in ('OPEN', 'ADD'):
        return None
    symbol = offer['pair']
    direction = 1 if offer['side'] == 'buy' else -1

    def signed_contributions(target):
        return {member: direction * Fraction(number(positions[symbol]))
                for member, positions in target.get('contributions', {}).items() if symbol in positions}

    before, after = signed_contributions(previous), signed_contributions(targets)
    if inventory is not None:
        if direction != 1 or inventory['offer_sha256'] != digest(offer):
            return None
        before = {member: Fraction(*quantity) for member,quantity in inventory['shares'].items()}
        for member, limit in inventory['timed_limits'].items():
            quantity = Fraction(number(limit))
            if not 0 <= quantity <= after.get(member,-1):
                return None
            after[member] = quantity
    position = direction * Fraction(number(offer['position_quantity']))
    target = direction * Fraction(number(offer['target_quantity']))
    amount = Fraction(number(offer['amount']))
    if (sum(before.values()) != position or sum(after.values()) != target
            or position < 0 or not 0 < amount <= target - position
            or any(after.get(member, 0) > size for member, size in before.items() if size < 0)):
        return None
    weights = {}
    for member, value in sorted(after.items()):
        added = value - max(0, before.get(member, 0))
        if added > 0:
            if targets.get('entry_boundaries', {}).get(member, {}).get(symbol) != offer['signal_at']:
                return None
            weights[member] = added
    total = sum(weights.values())
    if total < amount:
        return None
    shares = {}
    for member, weight in weights.items():
        share = weight / total
        shares[member] = [share.numerator, share.denominator]
    basis = {'order_sha256': digest(offer), 'prior_targets_sha256': previous.get('targets_sha256'),
             'targets_sha256': targets['targets_sha256'], 'shares': shares}
    if inventory is not None:
        basis['inventory_sha256'] = digest(inventory)
    return basis


def attributed_entry_fill(basis, offer, receipt, native):
    """Distribute the exact matched fill and each native-unit commission."""
    order, fills = receipt['order'], receipt['fills']
    order_id = str(native['order_id'])
    symbol = offer['pair'].split('/')[0] + 'USDT'
    side = offer['side'].upper()
    quantity = Fraction(number(order['executedQty']))
    offered = Fraction(number(offer['amount']))
    if (offer['action'] not in ('OPEN', 'ADD') or offer['reduce_only']
            or native['ft_pair'] != offer['pair'] or native['ft_order_side'].upper() != side
            or not receipt['complete'] or order['status'] not in ('FILLED', 'CANCELED', 'EXPIRED', 'EXPIRED_IN_MATCH')
            or not 0 < quantity <= offered
            or str(order['orderId']) != order_id or order['clientOrderId'] != offer['client_order_id']
            or (order['symbol'], order['side']) != (symbol, side) or order['reduceOnly'] is not False
            or Fraction(number(order['origQty'])) != offered
            or Fraction(number(str(native['filled']))) != quantity
            or Fraction(number(str(native['amount']))) != offered
            or basis['order_sha256'] != digest(offer) or basis['targets_sha256'] != offer['targets_sha256']):
        return None
    shares = {member: Fraction(*value) for member, value in basis['shares'].items()}
    if sum(shares.values()) != 1 or any(share <= 0 for share in shares.values()):
        return None
    fees, matched, fill_ids = {}, Fraction(0), set()
    for fill in fills:
        fill_id = fill['id']
        filled = Fraction(number(fill['qty']))
        if ((str(fill['orderId']), fill['symbol'], fill['side']) != (order_id, symbol, side)
                or type(fill_id) is not int or fill_id < 0 or fill_id in fill_ids or filled <= 0):
            return None
        fill_ids.add(fill_id)
        matched += filled
        asset = fill['commissionAsset']
        fee = Fraction(number(fill['commission']))
        if not isinstance(asset, str) or not asset.isalnum() or fee < 0:
            return None
        fees[asset] = fees.get(asset, 0) + fee
    if matched != quantity:
        return None
    created = _native_order_created(native)
    if created < utc(offer['signal_at']):
        return None

    def exact(value):
        return [value.numerator, value.denominator]

    return {'order_id': order_id, 'trade_id': native['ft_trade_id'], 'order_created_at': stamp(created),
            'client_order_id': offer['client_order_id'], 'basis_sha256': digest(basis),
            'venue_receipt_sha256': digest(receipt), 'fill_ids': sorted(fill_ids),
            'rules': {member: {'quantity': exact(quantity * share),
                               'commissions': {asset: exact(fee * share) for asset, fee in fees.items()}}
                      for member, share in shares.items()}}


def _native_order_created(native):
    created = datetime.fromisoformat(native['order_date'])
    # Freqtrade stores UTC, including timezone-less SQLite dates.
    return created.replace(tzinfo=timezone.utc) if created.tzinfo is None else created


def entry_fill_custody(proof, offer, native):
    """Retain the original fill identity across SDK updates of mutable order metadata."""
    try:
        owned = [Fraction(*item['quantity']) for item in proof['rules'].values()]
        return (str(native['order_id']) == proof['order_id'] and native['ft_trade_id'] == proof['trade_id']
                and native['ft_pair'] == offer['pair'] and native['ft_order_side'] == offer['side']
                and native['ft_is_open'] in (False,0) and stamp(_native_order_created(native)) == proof['order_created_at']
                and number(str(native['amount'])) == number(offer['amount'])
                and all(q > 0 for q in owned) and 0 < sum(owned) == Fraction(number(str(native['filled']))))
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return False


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
    offer = {'run_id': plan['run_id'], 'writer_package_sha256': plan['writer_package_sha256'],
            'revision_sha256': plan['revision_sha256'], 'decision_sha256': plan['decision_sha256'],
            'targets_sha256': plan['targets_sha256'], 'client_order_id': target_client_id(plan, symbol),
            'trade_id': delta['trade_id'], 'target_trade': trade, 'pair': symbol,
            'action': action, 'side': expected_side, 'reduce_only': reduce_only,
            'order_type': lot['order_type'], 'limit_price': lot['limit_price'], 'amount': _quantity(quantity),
            'rate': _quantity(price), 'leverage': _quantity(multiple), 'position_quantity': _quantity(position),
            'target_quantity': _quantity(target), 'in_flight_quantity': '0',
            'signal_at': plan['boundary'], 'valid_until': stamp(deadline)}
    if 'timed_exit' in plan:
        _require(reduce_only, 'live_timed_reduce_only')
        offer['timed_exit'] = plan['timed_exit']
    return offer
