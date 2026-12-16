"""Root-owned planning and settlement evidence for the development TEST portfolio."""

from datetime import timedelta
from decimal import Decimal

from executor.account_native_client import atomic_bytes, read_fixed
from producer.nr_paper_process import _need, _time, core


_RECENT_BYTES = 128_000
_RECENT_NAME = 'portfolio_recent_controls.json'


def remember_planning_gate(directory, control, ttl):
    """Keep the protected gate long enough to validate the original request."""
    path = directory / _RECENT_NAME
    observed = _time(control['observed_at'])
    try:
        saved = read_fixed(path, 0, _RECENT_BYTES)
    except FileNotFoundError:
        saved = {}
    retained = {pin: row for pin, row in saved.items()
                if observed < _time(row['valid_until']) + timedelta(seconds=ttl)}
    if control['reconciliation'] == 'PASS' and control['new_entries_allowed'] is True:
        retained[core.digest(control)] = control
    raw = core.canonical(retained)
    _need(len(raw) <= _RECENT_BYTES, 'portfolio_recent_control_capacity')
    atomic_bytes(path, raw, maximum=_RECENT_BYTES)


def check_planning_gate(record, body, control):
    plan = body['position_plan']
    scope = record['account_gate_scope']
    account = control['account_gate']
    at, until = _time(control['observed_at']), _time(control['valid_until'])
    planned_at, signal_at = _time(plan['paper_planned_at']), _time(body['signal_at'])
    _need(record['paper_development_request'] and record['mode'] == 'DRYRUN'
          and scope['environment'] == 'TEST' and scope['live_enabled'] is False
          and (control['run_id'],control['package_sha256']) == (body['run_id'],body['package_sha256'])
          == (record['run_id'],record['package_sha256'])
          and core.digest(control) == plan['paper_portfolio_control_sha256']
          and control['reconciliation'] == 'PASS' and control['new_entries_allowed'] is True
          and account['scope'] == core.canonical([scope[k] for k in ('environment','exchange','account_id')]).decode()
          and account['scope_run_ids'] == [record['run_id']] and account['live_enabled'] is False
          and account['source_sha256'] == plan['source_sha256'] and account['observed_at'] == plan['observed_at']
          and at <= planned_at < until <= at + timedelta(seconds=15)
          and _time(account['observed_at']) <= planned_at
          and signal_at <= planned_at < signal_at + timedelta(seconds=scope['signal_ttl_seconds'])
          and Decimal(plan['available_before']) <= Decimal(account['available_balance'])
          and Decimal(plan['equity']) == Decimal(account['equity'])
          and Decimal(plan['unreflected_reservations']) == Decimal(account['unreflected_reservations']),
          'portfolio_planning_gate_binding')


def original_planning_gate(directory, record, body, *, now):
    path = directory / _RECENT_NAME
    if not path.exists():
        return None
    saved = read_fixed(path, 0, _RECENT_BYTES)
    control = saved.get(body['position_plan']['paper_portfolio_control_sha256'])
    if control is not None:
        _need(_time(body['position_plan']['paper_planned_at']) <= now, 'portfolio_plan_clock')
        check_planning_gate(record, body, control)
    return control


def settled_round_source(trade, orders, local, native):
    """Later activity on a different pair cannot change the settled proof."""
    from executor.account_gate_v1 import digest

    return digest(dict(kind='PAPER_PORTFOLIO_SETTLED_ROUND', trade=trade,
                       orders=sorted(orders, key=lambda row: row['id']), local=local, native=native))
