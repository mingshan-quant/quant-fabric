"""Exact pure interface extraction; synthetic offline tests only."""
import hashlib,json,re
from pathlib import Path

STATE = Path('09_configs/research_settlement_receiver_state')

EPOCH_SCHEMA = 'settlement_receiving_epoch_r5_v1'

def require(ok, reason):
    if not ok:
        raise ValueError('receiver_resource34:' + reason)

def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()

def epoch_contract(epoch, event):
    require(type(epoch) is dict and set(epoch) == {'schema_version', 'epoch_id', 'policy', 'event'}
            and epoch['schema_version'] == EPOCH_SCHEMA
            and type(epoch['epoch_id']) is str and 1 <= len(epoch['epoch_id']) <= 40
            and epoch['epoch_id'].isascii()
            and all(c.isalnum() or c == '-' for c in epoch['epoch_id']), 'epoch_fields')
    require(type(event) is dict and set(event) ==
            {'schema_version', 'policy', 'decisions', 'allocation', 'kind', 'event_id'}
            and event['schema_version'] == 'research_settlement_event_v1'
            and event['kind'] == 'FINITE_ALLOCATION_SETTLED'
            and event['policy'] == epoch['policy']
            and type(event['decisions']) is list and len(event['decisions']) <= 6,
            'epoch_event_fields')
    stable = {k: event[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    require(event['event_id'] == hashlib.sha256(encoded(stable)).hexdigest(), 'epoch_stable_event')
    return STATE / event['event_id']

def epoch_limits(limits):
    require(type(limits) is dict and set(limits) ==
            {'historical_debits', 'additional_calls', 'global_total', 'parallel', 'paid_retries'}
            and all(type(v) is int for v in limits.values())
            and 0 <= limits['historical_debits'] <= 125
            and limits['additional_calls'] == 3
            and limits['global_total'] == limits['historical_debits'] + 3
            and limits['parallel'] == 1 and limits['paid_retries'] == 0,
            'epoch_exact_n_plus_three')
