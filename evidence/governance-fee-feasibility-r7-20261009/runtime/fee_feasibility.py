"""Offline integer cost feasibility; no dispatch, session, receipt or grant issuer.

The joint model capacity is a generic upper bound, never an actual prompt count.
Conditional input caps are mathematics, not provider or tokenizer certificates.
"""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path

CONTRACT_SHA = 'd452d127e68acb09135a9ffb550f88c08c5dd426d78b4c3d3327b283ee906344'
MODEL_CONTEXT = 1048576
OUTPUT_CAP = 8192
INPUT_RATE = 2  # micro-CNY/token; peak cache miss
OUTPUT_RATE = 8


def need(ok, reason):
    if not ok: raise ValueError('fee_feasibility:' + reason)


def integer(value, minimum, maximum):
    need(type(value) is int and minimum <= value <= maximum, 'integer_bound')
    return value


def strict(raw):
    need(type(raw) is bytes and len(raw) <= 131072, 'json_bytes')
    def pairs(items):
        out = {}
        for key, value in items:
            need(key not in out, 'duplicate_key'); out[key] = value
        return out
    def invalid(value): raise ValueError('fee_feasibility:nonfinite')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def peak_ceiling(output_cap=OUTPUT_CAP, *, physical_sends=1, conditional_input_cap=None):
    """Maximize 2I+8O with I+O<=M, O<=cap, optional hypothetical I<=bound.

    Pure analysis only. Nothing supplied here is a financial/send qualification.
    Output is more expensive, so maximize O first, then fill available input.
    """
    output_cap = integer(output_cap, 1, OUTPUT_CAP)
    physical_sends = integer(physical_sends, 1, 8)
    input_cap = MODEL_CONTEXT if conditional_input_cap is None else integer(conditional_input_cap, 1, MODEL_CONTEXT)
    worst_output = output_cap
    worst_input = min(input_cap, MODEL_CONTEXT - worst_output)
    amount = physical_sends * (INPUT_RATE * worst_input + OUTPUT_RATE * worst_output)
    return {'maximum_micro_cny': amount, 'worst_input_tokens': worst_input,
        'worst_output_tokens': worst_output, 'physical_sends': physical_sends,
        'basis': 'MODEL_JOINT_CAPACITY' if conditional_input_cap is None else 'HYPOTHETICAL_INPUT_CAP_UNQUALIFIED',
        'actual_input_tokens': None, 'provider_send_permitted': False}


def required_input_bound(owner_cap, output_cap=OUTPUT_CAP, *, physical_sends=1):
    """Sufficient per-request input bound under the stated output/send caps.

    This inverse inequality does not establish that any request satisfies it.
    """
    owner_cap = integer(owner_cap, 1, 10**12)
    output_cap = integer(output_cap, 1, OUTPUT_CAP)
    physical_sends = integer(physical_sends, 1, 8)
    remaining = owner_cap // physical_sends - OUTPUT_RATE * output_cap
    return max(-1, remaining // INPUT_RATE)


def original_authority():
    p = Path(__file__).resolve().with_name('approval_contract.py')
    need(not p.is_symlink() and p.resolve() == p and p.is_file(), 'contract_path')
    raw = p.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == CONTRACT_SHA, 'contract_pin')
    spec = importlib.util.spec_from_file_location('_fixed_original_approval_r6', p)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def fixed_report(owner_raw, now):
    """Read original approval bytes; no amount override, no state consumption."""
    need(isinstance(now, datetime) and now.tzinfo is not None, 'aware_time')
    a = original_authority()
    owner = a.approval(owner_raw, strict)
    cap = owner['owner_cap_micro_cny']
    before = now.astimezone(timezone.utc) < a.START
    expired = now.astimezone(timezone.utc) >= a.EXPIRES
    rows = []
    for output in (1, 512, 1024, 2048, 4096, 8192):
        row = peak_ceiling(output)
        row.update(output_cap=output, within_original_owner_cap=row['maximum_micro_cny'] <= cap,
            sufficient_input_bound_required=required_input_bound(cap, output),
            narrower_input_bound_proved=False)
        rows.append(row)
    status = ('HELD_BEFORE_ORIGINAL_INTERVAL' if before else 'HELD_ORIGINAL_APPROVAL_EXPIRED' if expired else
        'HELD_NO_AUTHENTICATED_NARROW_INPUT_BOUND')
    return {'schema': 'qf_governance_fee_feasibility_r7', 'status': status,
        'owner_source_sha256': owner['source_sha256'], 'owner_cap_micro_cny': cap,
        'original_expires_utc': owner['expires_utc'], 'observed_utc': now.astimezone(timezone.utc).isoformat(),
        'original_independent_rectangle_reservation_micro_cny': a.RESERVED_MICRO_CNY,
        'joint_capacity_maximum_micro_cny': peak_ceiling()['maximum_micro_cny'],
        'overreservation_removed_by_joint_arithmetic_micro_cny': a.RESERVED_MICRO_CNY - peak_ceiling()['maximum_micro_cny'],
        'output_only_profiles': rows,
        'one_send_input_bound_needed_at_8192_output': required_input_bound(cap),
        'eight_send_input_bound_needed_at_8192_output': required_input_bound(cap, physical_sends=8),
        'existing_dispatch_guard_changed': False, 'provider_send_permitted': False,
        'business_sessions': 0, 'physical_sends': 0, 'actual_charge_micro_cny': None,
        'charge_status': 'NO_PHYSICAL_SEND_BY_THIS_ANALYSIS_PRIOR_UNKNOWN_PRESERVED',
        'discount_assumed': False, 'cache_hit_assumed': False, 'server_cancellation_assumed': False,
        'formal_acceptance': False, 'grant_effective': False, 'automatic_retry': False}


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    need(argv == ['--offline-report'], 'fixed_cli_only')
    p = Path(__file__).resolve().parents[1] / 'fixtures/current-owner.json'
    need(not p.is_symlink() and p.resolve() == p, 'fixture_path')
    report = fixed_report(p.read_bytes(), datetime.now(timezone.utc))
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 2  # Accurate HELD; this CLI has no execute/inspect/session path.


if __name__ == '__main__':
    try: code = main()
    except BaseException as exc:
        print(json.dumps({'status': 'HELD_ANALYSIS_ERROR', 'exception_type': type(exc).__name__, 'provider_send_permitted': False}))
        code = 2
    raise SystemExit(code)
