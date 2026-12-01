"""Explicit execution namespaces; no enable switch, key access or order API."""
from datetime import datetime
import re


def unlimited_open_trades(value):
    """Official -1 is converted to positive infinity by Freqtrade's loader."""
    return (type(value) is int and value == -1
            or type(value) is float and value == float('inf'))


def environment(binding):
    """Resolve trusted prepared execution metadata, never an observed order ID."""
    mode = binding.get('mode')
    if mode not in ('DRYRUN', 'LIVE'):
        raise ValueError('explicit_execution_mode_required')
    expected = 'LIVE' if mode == 'LIVE' else 'TEST'
    scope = binding.get('account_gate_scope')
    if scope is not None and (type(scope) is not dict or scope.get('environment') != expected):
        raise ValueError('execution_account_environment_mismatch')
    if expected == 'LIVE' and (scope is None or scope.get('live_enabled') is not True):
        raise ValueError('live_prepared_scope_required')
    return expected


def dry_run(binding):
    return environment(binding) == 'TEST'


def entry_deadline(binding):
    """The prepared receipt can only shorten the signed package's entry life."""
    def timestamp(value):
        return datetime.fromisoformat(value.replace('Z', '+00:00'))

    deadline = timestamp(binding['expires_at'])
    admission = binding.get('live_entry_admission')
    if binding.get('mode') == 'LIVE' and admission is not None:
        deadline = min(deadline, timestamp(admission['valid_until']))
    return deadline


def database_name(binding):
    mode = binding.get('mode')
    if mode not in ('DRYRUN', 'LIVE'):
        raise ValueError('explicit_execution_mode_required')
    return 'trades.dryrun.sqlite' if mode == 'DRYRUN' else 'trades.live.sqlite'


def order_id_valid(value, execution='DRYRUN'):
    if type(value) is not str:
        return False
    if execution in ('DRYRUN', 'TEST'):
        return re.fullmatch(r'dry_run_[A-Za-z0-9_./:-]{1,248}', value) is not None
    if execution == 'LIVE':
        return re.fullmatch(r'[1-9][0-9]{0,39}', value) is not None
    return False


def exchange_mode_matches(binding, config):
    return type(config) is dict and type(config.get('dry_run')) is bool and config['dry_run'] is dry_run(binding)
