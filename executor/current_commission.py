"""Existing Root fee originals -> bounded per-entry evidence; no I/O or grants.

Only explicitly signed-in records use this contract. Package/model deadlines
remain independent immutable bounds; an original quote is never a fill cost.
Provider cache refresh is not instant permit revocation: Worker compares the
last protected Root publication and its original <=15-second grant. A newly
published Root quote cannot relabel an older cached decision or request.
"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import re


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _time(value):
    _need(type(value) is str and re.fullmatch(
        r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z', value), 'commission_quote_time')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


REGISTERED_RULE_FEES = 'ROOT_REGISTERED_PROBE_V1'


def read_policy(value, *, scope=None, producer=None, pairs=None):
    fields = {'schema_version', 'mode', 'producer_id', 'account_scope', 'reader_source_commit'}
    registered = isinstance(value, dict) and value.get('mode') == REGISTERED_RULE_FEES
    extra = {'pairs', 'plan_sha256', 'plan_valid_until'} if registered else {'model_valid_until'}
    _need(type(value) is dict and set(value) == fields | extra and type(value['schema_version']) is int
          and ((registered and value['schema_version'] == 2)
               or (value['schema_version'] == 1 and value['mode'] == 'ROOT_CURRENT_V1')), 'commission_read_policy')
    account = value['account_scope']
    _need(type(account) is list and len(account) == 3 and account[0] in ('LIVE', 'TEST')
          and account[1] == 'binance' and all(type(x) is str and x for x in account)
          and type(value['producer_id']) is str and value['producer_id']
          and type(value['reader_source_commit']) is str
          and re.fullmatch('[0-9a-f]{40}', value['reader_source_commit']), 'commission_read_scope')
    if registered:
        limits = value['pairs']
        _need(account[0] == 'LIVE' and type(limits) is list
              and type(value['plan_sha256']) is str and re.fullmatch('[0-9a-f]{64}', value['plan_sha256']),
              'commission_read_rule_plan')
        _time(value['plan_valid_until'])
    else:
        limits = value['model_valid_until']
        _need(type(limits) is dict, 'commission_read_pairs')
        for deadline in limits.values():
            _time(deadline)
    _need(limits and len(limits) <= 128
          and all(type(p) is str and re.fullmatch('[A-Z0-9]+/USDT:USDT', p) for p in limits)
          and (not registered or limits == sorted(set(limits))), 'commission_read_pairs')
    _need((scope is None or account == scope) and (producer is None or value['producer_id'] == producer)
          and (pairs is None or set(limits) == set(pairs)), 'commission_read_binding')
    return json.loads(json.dumps(value))


def quotes(raw, policy, *, at):
    """Reuse the existing pure original-HTTP projection, without a research run.

    A partial provider response only omits its missing pairs. Scope/hash/clock
    failure remains a failure; callers must not turn UNKNOWN into zero fees.
    """
    policy = read_policy(policy)
    if policy['mode'] != REGISTERED_RULE_FEES:
        from producer.freqai_research import _commission_rates, execution_commission_projection
        rates, _ = _commission_rates(raw)
        template = {p: {'60': {'complete': True, 'long': {'funding_cost_rate': None},
                     'short': {'funding_cost_rate': None}}} for p in policy['model_valid_until'] if p in rates}
        if not template:
            return {}
        projected = execution_commission_projection(raw, template, producer=policy['producer_id'],
            account_scope=policy['account_scope'], reader_source_commit=policy['reader_source_commit'], at=at)
        source = hashlib.sha256(raw).hexdigest()
        return {p: {'schema_version': 1, 'policy_sha256': digest(policy), 'source_sha256': source,
                    'pair': p, 'observed_at': row['60']['observed_at'], 'valid_until': row['60']['valid_until'],
                    'fee_rate': str(Decimal(str(row['60']['long']['entry_fee_rate'])))} for p, row in projected.items()}
    try:
        from producer.freqai_research import commission_packet
    except ImportError as exc:
        raise ValueError('commission_rule_reader_unavailable') from exc
    doc, rates, observed, expires, now = commission_packet(raw, producer=policy['producer_id'],
        account_scope=policy['account_scope'], reader_source_commit=policy['reader_source_commit'], at=at)
    source = hashlib.sha256(raw).hexdigest()
    plan_deadline = _time(policy['plan_valid_until'])
    _need(now < plan_deadline, 'commission_rule_plan_expired')
    usable_until = doc['valid_until'] if expires <= plan_deadline else policy['plan_valid_until']
    result = {}
    for pair in policy['pairs']:
        if pair not in rates:
            continue
        _need(observed[pair] <= now < expires, 'prepare_current_commission_expired')
        result[pair] = {'schema_version': 1, 'policy_sha256': digest(policy), 'source_sha256': source,
                        'pair': pair, 'observed_at': observed[pair].isoformat().replace('+00:00', 'Z'),
                        'valid_until': usable_until, 'fee_rate': str(Decimal(str(rates[pair])))}
    return result


def base_quote(quote):
    return {k: v for k, v in quote.items() if k != 'decided_at'}


def check_quote(binding, quote, pair, signal_at, *, now, fee_rate=None):
    """Validate mandatory, non-trimmable evidence against the immutable record.

    Root additionally reproduces it from its own protected original; Worker
    additionally compares the final protected control and short permit.
    """
    cfg = binding['account_gate_scope']
    policy = read_policy(binding.get('execution_commission_read'),
        scope=[cfg[k] for k in ('environment', 'exchange', 'account_id')],
        producer=binding['producer_id'], pairs=binding['pairs'])
    if policy['mode'] == REGISTERED_RULE_FEES:
        proof = binding.get('live_entry_admission', {})
        scope = proof.get('registered_rule', {})
        pin = cfg.get('account_policy', {}).get('rule_probe', {}).get('plan_sha256')
        _need(pin == proof.get('original_sha256') == policy['plan_sha256']
              and scope.get('end') == policy['plan_valid_until'] and scope.get('pairs') == policy['pairs']
              and pair in policy['pairs'] and _time(scope['start']) <= _time(signal_at), 'commission_rule_plan_binding')
        policy_deadline = min(_time(policy['plan_valid_until']), _time(proof['valid_until']))
    else:
        _need(pair in policy['model_valid_until'], 'commission_quote_binding')
        policy_deadline = _time(policy['model_valid_until'][pair])
    return _check_quote_fields(binding, policy, policy_deadline, quote, pair, signal_at, now, fee_rate)


def check_paper_rule_quote(binding, quote, pair, signal_at, *, now, fee_rate=None):
    """A keyless native TEST uses an identified tariff from the shared read-only packet."""
    from executor.account_native_client import native_paper_engine
    native_paper_engine(binding)
    cfg = binding['account_gate_scope']
    _need(binding.get('mode') == 'DRYRUN' and cfg.get('environment') == 'TEST' and cfg.get('live_enabled') is False
          and binding.get('execution_commission_read') is None and binding.get('live_entry_admission') is None,
          'paper_fee_test_binding')
    policy = read_policy(binding.get('paper_rule_commission'), pairs=binding['pairs'])
    captured = binding['paper_rule']
    rule = captured['registered_rule']
    _need(policy['mode'] == REGISTERED_RULE_FEES and policy['plan_sha256'] == captured['plan_sha256']
          == cfg['account_policy']['rule_probe']['plan_sha256'] and pair in rule['pairs'] == policy['pairs']
          and _time(rule['start']) <= _time(signal_at) and rule['end'] == policy['plan_valid_until'],
          'commission_rule_plan_binding')
    return _check_quote_fields(binding, policy, _time(rule['end']), quote, pair, signal_at, now, fee_rate)


def _check_quote_fields(binding, policy, policy_deadline, quote, pair, signal_at, now, fee_rate):
    cfg = binding['account_gate_scope']
    keys = {'schema_version', 'policy_sha256', 'source_sha256', 'pair',
            'observed_at', 'valid_until', 'fee_rate', 'decided_at'}
    _need(type(quote) is dict and set(quote) == keys and type(quote['schema_version']) is int
          and quote['schema_version'] == 1 and quote['policy_sha256'] == digest(policy)
          and quote['pair'] == pair
          and type(quote['source_sha256']) is str
          and re.fullmatch('[0-9a-f]{64}', quote['source_sha256']), 'commission_quote_binding')
    _need(type(quote['fee_rate']) is str, 'commission_quote_rate')
    rate = Decimal(quote['fee_rate'])
    _need(rate.is_finite() and 0 <= rate <= 1
          and (fee_rate is None or rate == Decimal(str(fee_rate))), 'commission_quote_rate')
    current = now if isinstance(now, datetime) else _time(now)
    _need(current.tzinfo is not None, 'commission_quote_time')
    observed, decided, slot = (_time(quote['observed_at']), _time(quote['decided_at']), _time(signal_at))
    deadline = min(_time(quote['valid_until']), policy_deadline, _time(binding['expires_at']))
    _need(observed <= decided <= current and slot <= decided and current < deadline
          and 0 <= (current-slot).total_seconds() < cfg['signal_ttl_seconds'], 'commission_quote_expired')
    return deadline
