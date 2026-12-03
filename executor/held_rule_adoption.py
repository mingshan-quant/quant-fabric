"""Legacy ownership adapter for one writer; no venue or storage writer.

The caller authenticates targets/exit policies and persists returned state in its
existing transaction. Legacy trades retain their original exit contract. Trades
born under a signed net-target policy continue using that policy, including zero
targets on retirement; they do not acquire the legacy natural-exit constraint.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import re


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _number(value):
    if isinstance(value, bool):
        raise ValueError('boolean_time')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('nonfinite_time')
    return result


def _pin(value):
    if not isinstance(value, str) or re.fullmatch('[0-9a-f]{64}', value) is None:
        raise ValueError('content_sha256_required')
    return value


def timeframe(value):
    """Normalize the native Trade minute count and strategy timeframe names."""
    if type(value) is int and value > 0:
        minutes = value
    elif isinstance(value, str) and re.fullmatch('[1-9][0-9]*[mhdw]', value):
        minutes = int(value[:-1]) * {'m': 1, 'h': 60, 'd': 1440, 'w': 10080}[value[-1]]
    else:
        raise ValueError('timeframe_required')
    for unit, size in [('w', 10080), ('d', 1440), ('h', 60), ('m', 1)]:
        if minutes % size == 0:
            return str(minutes // size) + unit


def rule_digest(rule):
    if (not isinstance(rule, dict) or not isinstance(rule.get('rule_id'), str)
            or not rule['rule_id'] or not isinstance(rule.get('parameters'), dict)
            or not isinstance(rule.get('pairs'), list) or not rule['pairs']
            or not all(isinstance(pair, str) and pair for pair in rule['pairs'])
            or len(set(rule['pairs'])) != len(rule['pairs'])
            or type(rule.get('startup_candles')) is not int or rule['startup_candles'] < 0):
        raise ValueError('rule_contract')
    _pin(rule['source_sha256'])
    if timeframe(rule['timeframe']) != rule['timeframe']:
        raise ValueError('rule_timeframe_not_canonical')
    if not _number(rule['starts_at']) < _number(rule['expires_at']):
        raise ValueError('rule_time_order')
    if not isinstance(rule.get('data_requirements', []), list):
        raise ValueError('rule_data_contract')
    for request in rule.get('data_requirements', []):
        if (not isinstance(request, dict)
                or set(request) != {'pair', 'timeframe', 'startup_candles'}
                or not isinstance(request['pair'], str) or not request['pair']
                or type(request['startup_candles']) is not int or request['startup_candles'] < 0
                or timeframe(request['timeframe']) != request['timeframe']):
            raise ValueError('rule_data_contract')
    return digest(rule)


def new_state(scope):
    if not isinstance(scope, str) or not scope:
        raise ValueError('scope_required')
    return dict(schema='held_rule_adoption/v1', scope=scope, target=None,
                target_sha256=None, rules={}, owners={})


def adopt(state, target, *, now):
    """Apply one already-authenticated full target; return (status, new_state).

    Omitted/NORMAL_RETIRE members lose entry eligibility. Legacy ownership stays
    pinned. RETIRED/zero quantities remain executable for TARGET_RULES positions.
    """
    if (target.get('scope') != state['scope'] or target.get('complete') is not True
            or type(target.get('revision')) is not int or target['revision'] < 0
            or not isinstance(target.get('rules'), list)
            or target.get('legacy_exit_policy') != 'ORIGINAL_RULE'
            or not isinstance(target.get('quantities'), dict)
            or not _number(target['as_of']) < _number(target['expires_at'])):
        raise ValueError('target_contract')
    policy = target['target_rules_policy']
    if policy.get('kind') != 'NET_TARGET_DELTA':
        raise ValueError('target_rules_policy_contract')
    _pin(policy['policy_sha256'])
    for quantity in target['quantities'].values():
        _number(quantity)
    rules, seen = {}, set()
    for member in target['rules']:
        if member.get('state') not in ('ACTIVE', 'NORMAL_RETIRE', 'RETIRED'):
            raise ValueError('rule_lifecycle')
        key = rule_digest(member['rule'])
        if key in seen:
            raise ValueError('duplicate_rule_version')
        seen.add(key)
        rules[key] = member['rule']
    if _number(target['as_of']) > _number(now):
        return 'FUTURE', deepcopy(state)
    key, prior = digest(target), state['target']
    if prior and target['revision'] < prior['revision']:
        return 'STALE', deepcopy(state)
    if prior and target['revision'] == prior['revision']:
        return ('DUPLICATE' if key == state['target_sha256'] else 'CONFLICT'), deepcopy(state)
    result = deepcopy(state)
    result['rules'].update(deepcopy(rules))
    result.update(target=deepcopy(target), target_sha256=key)
    return ('ACCEPTED' if _number(now) < _number(target['expires_at']) else 'EXPIRED'), result


def trade_key(trade):
    if not isinstance(trade.get('run_id'), str) or not trade['run_id'] or type(trade.get('id')) is not int:
        raise ValueError('original_trade_identity_required')
    return canonical([trade['run_id'], trade['id']])


def trade_identity(trade):
    trade_key(trade)
    _pin(trade['package_sha256'])
    fields = ('id', 'run_id', 'package_sha256', 'pair', 'is_short', 'open_date',
              'enter_tag', 'birth_entry_order_ids')
    result = {name: deepcopy(trade[name]) for name in fields}
    if (not isinstance(result['pair'], str) or not result['pair']
            or type(result['is_short']) is not bool or not isinstance(result['open_date'], str)
            or not isinstance(result['birth_entry_order_ids'], list) or not result['birth_entry_order_ids']
            or not all(isinstance(value, str) and value for value in result['birth_entry_order_ids'])
            or len(set(result['birth_entry_order_ids'])) != len(result['birth_entry_order_ids'])):
        raise ValueError('original_trade_identity_required')
    current = trade['entry_order_ids']
    if (not isinstance(current, list) or not all(isinstance(value, str) and value for value in current)
            or len(set(current)) != len(current)
            or not set(result['birth_entry_order_ids']) <= set(current)):
        raise ValueError('birth_orders_not_in_current_original_trade')
    result['birth_entry_order_ids'].sort()
    result['timeframe'] = timeframe(trade['timeframe'])
    return result


def bind_original_trade(state, trade, rule, *, original_binding_sha256):
    """Bind from the original entry evidence, never from the current target.

    Use the existing intent/order-to-trade attribution at first fill, or proven
    original entry evidence when adopting an existing book. Missing proof is not
    permission to guess an owner. Repeated identical binding is idempotent.
    """
    key, identity, owner = trade_key(trade), trade_identity(trade), rule_digest(rule)
    _pin(original_binding_sha256)
    if identity['pair'] not in rule['pairs'] or identity['timeframe'] != rule['timeframe']:
        raise ValueError('trade_rule_scope_mismatch')
    value = dict(identity=identity, rule_sha256=owner, mode='LEGACY_ORIGINAL_EXIT',
                 original_binding_sha256=original_binding_sha256)
    previous = state['owners'].get(key)
    if previous is not None and previous != value:
        raise ValueError('original_owner_conflict')
    result = deepcopy(state)
    result['rules'][owner] = deepcopy(rule)
    result['owners'][key] = value
    return result


def bind_target_trade(state, trade, *, target_rules_policy_sha256, original_binding_sha256):
    """Only for an entry proven to have been born under this signed net policy.

    Never use this function to relabel a legacy or unknown existing position.
    A rule contribution may change later; the native trade/order identity stays.
    """
    key, identity = trade_key(trade), trade_identity(trade)
    _pin(target_rules_policy_sha256)
    _pin(original_binding_sha256)
    value = dict(identity=identity, mode='TARGET_RULES',
                 target_rules_policy_sha256=target_rules_policy_sha256,
                 original_binding_sha256=original_binding_sha256)
    if key in state['owners'] and state['owners'][key] != value:
        raise ValueError('original_owner_conflict')
    result = deepcopy(state)
    result['owners'][key] = value
    return result


def execution_view(state, trades, *, now, verified_exit_policies=()):
    """Resolve original exits, eligible entries, and their market-data union.

    Bad replacement policies do not discard proven original exits. Unknown
    attribution blocks the affected pair and is reported for original management
    and reconciliation; it does not rename the trade or block other pairs.
    An unknown order/account remains subject to the existing account-wide gate.
    """
    blocked_pairs = set()
    target = state['target']
    current = bool(target and _number(target['as_of']) <= _number(now) < _number(target['expires_at']))
    view = dict(entries=[], exits=[], target_positions=[], unknown_owners=[],
                data_requests=[], policy_errors=[], data_errors=[])
    policy_groups, policies = {}, {}
    for policy in verified_exit_policies:
        key = policy.get('trade_key') if isinstance(policy, dict) else None
        if not isinstance(key, str) or not key:
            view['policy_errors'].append(dict(trade_key=None, reason='verified_exit_policy_contract'))
            continue
        policy_groups.setdefault(key, []).append(policy)
    for key, group in policy_groups.items():
        try:
            # Reject every replacement for a conflicting trade, independent of
            # input order. Never let the first or last policy silently win.
            if len(group) != 1 or group[0].get('action') != 'EXIT':
                raise ValueError('verified_exit_policy_contract')
            policy = group[0]
            _pin(policy['policy_sha256'])
            _pin(policy['owner_rule_sha256'])
            policies[key] = policy
        except (KeyError, ValueError, TypeError) as exc:
            view['policy_errors'].append(dict(trade_key=key, reason=str(exc)))
    requests = {}

    def require(pair, frame, count, consumer):
        key = (pair, timeframe(frame))
        request = requests.setdefault(key, dict(pair=pair, timeframe=key[1], startup_candles=0, consumers=[]))
        request['startup_candles'] = max(request['startup_candles'], count)
        if consumer not in request['consumers']:
            request['consumers'].append(consumer)

    def require_rule(rule, consumer):
        # A cross-sectional exit can depend on unheld members of its original
        # universe. Never shrink that universe to the trade's own pair.
        for pair in rule['pairs']:
            require(pair, rule['timeframe'], rule['startup_candles'], consumer)
        for request in rule.get('data_requirements', []):
            require(request['pair'], request['timeframe'], request['startup_candles'], consumer)

    for trade in trades:
        if isinstance(trade, dict) and trade.get('is_open') is False:
            continue
        key = None
        pair = trade.get('pair') if isinstance(trade, dict) else None
        try:
            if not isinstance(trade, dict) or trade.get('is_open') is not True:
                raise ValueError('original_trade_open_state_required')
            key = trade_key(trade)
            identity = trade_identity(trade)
            owner = state['owners'].get(key)
            if owner is None or owner['identity'] != identity:
                raise ValueError('original_owner_unknown_or_identity_changed')
            if owner['mode'] == 'TARGET_RULES':
                if (target is None or owner['target_rules_policy_sha256']
                        != target['target_rules_policy']['policy_sha256']):
                    raise ValueError('target_position_policy_unknown_or_changed')
                view['target_positions'].append(dict(trade_key=key, identity=identity,
                    target_quantity=str(target['quantities'].get(trade['pair'], '0')),
                    target_valid=current, policy_sha256=owner['target_rules_policy_sha256']))
                require(trade['pair'], trade['timeframe'], 0, dict(kind='TARGET_POSITION', trade_key=key))
                continue
            if owner['mode'] != 'LEGACY_ORIGINAL_EXIT':
                raise ValueError('original_owner_mode_unknown')
            rule = state['rules'][owner['rule_sha256']]
            if rule_digest(rule) != owner['rule_sha256']:
                raise ValueError('original_rule_content_changed')
        except (KeyError, ValueError, TypeError) as exc:
            if isinstance(pair, str) and pair:
                blocked_pairs.add(pair)
            view['unknown_owners'].append(dict(trade_key=key, pair=pair, reason=str(exc)))
            # The original timeframe remains needed even before attribution is
            # repaired. No unproven strategy parameters are invented here.
            try:
                if not isinstance(pair, str) or not pair:
                    raise ValueError('original_trade_pair_required')
                require(pair, trade['timeframe'], 0, dict(kind='UNKNOWN_OWNER', trade_key=key))
            except (KeyError, ValueError, TypeError) as data_exc:
                view['data_errors'].append(dict(trade_key=key, pair=pair, reason=str(data_exc)))
            continue
        blocked_pairs.add(trade['pair'])
        route = dict(trade_key=key, identity=identity, rule_sha256=owner['rule_sha256'],
                     rule=deepcopy(rule), mode='ORIGINAL_EXIT')
        policy = policies.get(key)
        if policy is not None:
            if policy['owner_rule_sha256'] != owner['rule_sha256']:
                view['policy_errors'].append(dict(trade_key=key, reason='exit_policy_owner_mismatch'))
            else:
                route.update(mode='VERIFIED_POLICY_EXIT', policy=deepcopy(policy))
        view['exits'].append(route)
        require_rule(rule, dict(kind='ORIGINAL_EXIT', trade_key=key, rule_sha256=owner['rule_sha256']))

    if current:
        for member in target['rules']:
            rule = member['rule']
            if (member['state'] != 'ACTIVE'
                    or not _number(rule['starts_at']) <= _number(now) < _number(rule['expires_at'])):
                continue
            key = rule_digest(rule)
            view['entries'].append(dict(rule_sha256=key, rule=deepcopy(rule),
                pairs=[pair for pair in rule['pairs'] if pair not in blocked_pairs],
                blocked_pairs=[pair for pair in rule['pairs'] if pair in blocked_pairs]))
            require_rule(rule, dict(kind='ENTRY', rule_sha256=key))
    view['data_requests'] = [requests[key] for key in sorted(requests)]
    return view


def refresh_data(view, fetch):
    """Invoke the existing reader every cycle for the full union, once per stream.

    Failures stay per stream. The caller keeps native risk/exit management running
    and applies the existing data-freshness requirements to each new entry.
    """
    result = []
    for request in view['data_requests']:
        try:
            value = fetch(request['pair'], request['timeframe'], request['startup_candles'])
            result.append(dict(request=deepcopy(request), status='READ', value=value))
        except Exception as exc:
            result.append(dict(request=deepcopy(request), status='UNAVAILABLE', error=type(exc).__name__))
    return result


def dispatch_exit(route, trade, *, original_exit, policy_exit=None):
    """Call the original rule evaluator with the same trade, or explicit policy.

    original_exit must resolve the pinned strategy/parameters and call its native
    exit stack (including stop/ROI/custom exit), not the new active strategy.
    """
    if trade_key(trade) != route['trade_key'] or trade_identity(trade) != route['identity']:
        raise ValueError('exit_trade_identity_changed')
    if rule_digest(route['rule']) != route['rule_sha256']:
        raise ValueError('exit_rule_content_changed')
    if route['mode'] == 'ORIGINAL_EXIT':
        return original_exit(deepcopy(route['rule']), trade)
    if route['mode'] == 'VERIFIED_POLICY_EXIT' and policy_exit is not None:
        return policy_exit(deepcopy(route['policy']), trade)
    raise ValueError('exit_evaluator_required')
