"""Prepared Main-only adapter. Never run apply without --execute.

Stage this frozen folder beside existing repair3-preparation; execute with the
Hub native Python. This script does not stage itself, enqueue or call a model.
"""
import argparse
import copy
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
from contextlib import contextmanager

sys.dont_write_bytecode = True
import capture
import transition as t
import transaction as tx


def read(path, expected=None):
    t.require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16777216,
              'BOUNDED_PLAIN_FILE_REQUIRED')
    raw = path.read_bytes()
    t.require(expected is None or t.sha(raw) == expected, 'FILE_HASH_'+path.name)
    return raw


@contextmanager
def lock(path):
    fd = os.open(path, os.O_RDWR|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def runtime_guard(root, pin_path, pin_sha):
    t.require(re.fullmatch('[0-9a-f]{64}', pin_sha or '') is not None, 'EXPLICIT_RUNTIME_PIN_REQUIRED')
    pins = t.load(read(pin_path, pin_sha))
    t.require(pins.get('schema_version') == 'repair4_main_runtime_pins_v1'
              and pins.get('issuer') == 'MAIN_REVIEWED_R6_DEPLOYMENT'
              and pins.get('prompt_contract') == t.PROMPT
              and pins.get('qualification_scope') == 'legacy_and_typed_dsl_guidance_v2', 'MAIN_R6_REVIEW_REQUIRED')
    required = {'10_scripts/research_development_supply.py',
                '10_scripts/research_development_supply_contract.py'}
    t.require(set(pins['files']) == required, 'R6_RUNTIME_PIN_SCOPE')
    for path, expected in pins['files'].items():
        t.require(re.fullmatch('[0-9a-f]{64}', expected) is not None, 'R6_FILE_PIN')
        read(root/path, expected)
    q = pins['qualification_receipt']; rel = Path(q['path'])
    t.require(not rel.is_absolute() and '..' not in rel.parts and rel.parts[0] == '04_reports', 'R6_QUALIFICATION_SCOPE')
    t.require(re.fullmatch('[0-9a-f]{64}', q['sha256']) is not None, 'QUALIFICATION_HASH_REQUIRED')
    read(root/rel, q['sha256'])
    read(root/'00_root_seed/current_root_package.json', t.r.ROOT_SHA)
    return pins


def execute(root, pin_path, pin_sha, action, hold_path=None, hold_sha=None):
    """Called only by Main. Existing durable recovery precedes fresh allocation."""
    base = t.HERE.parent
    reg = root/'09_configs/research_programs_v1.json'
    policy = root/'11_packages/research_supply'/t.NEW/'policy.json'
    out = t.HERE/'main-transaction'
    with lock(Path('/run/lock/quant-fabric-research-observer.lock')), lock(root/'14_ledgers/.research_program_admission.lock'), lock(root/'14_ledgers/.research_development_supply.lock'):
        pins = runtime_guard(root, pin_path, pin_sha)
        sys.path.insert(0, str(root/'10_scripts'))
        source = '10_scripts/research_development_supply.py'
        contract = '10_scripts/research_development_supply_contract.py'
        # Verify all imported changed runtime surfaces before import, under locks.
        rc = t.pinned_module('research_development_supply_contract', root/contract, pins['files'][contract])
        sys.modules['research_development_supply_contract'] = rc
        supply = t.pinned_module('research_development_supply', root/source, pins['files'][source])
        runtime_guard(root, pin_path, pin_sha)
        tx_pins = {'active_root_sha256': t.r.ROOT_SHA, 'receiver_sha256': pins['files'][source],
                   'runtime_pin_document_sha256': pin_sha,
                   'contract_sha256': pins['files'][contract]}
        common = dict(registry_path=reg, policy_path=policy, transaction_dir=out, pins=tx_pins,
                      frozen=supply.frozen, replace_checked=supply.replace_checked)
        if (out/'transaction-plan.json').exists():
            t.require(action == 'apply', 'EXISTING_PLAN_REQUIRES_APPLY_RECOVERY')
            return tx.apply_or_recover(**common)
        from worker_dispatch_gate import evaluate_worker_dispatch
        from research_program_controller import program_runtime
        def idle():
            gate = evaluate_worker_dispatch('local-01', root=root, require_idle=True,
                task_risk_class='PACKAGE_ATTESTATION', task_type='worker_package_attestation')
            t.require(gate.get('dispatch_eligible') is True, 'WORKER_NOT_QUIESCENT_ELIGIBLE')
            return gate
        gate = idle()
        facts = capture.capture(root, base)
        hold_raw = read(hold_path, hold_sha) if hold_path else None
        prepared = t.prepare(facts, datetime.now(timezone.utc).isoformat(), hold_raw, hold_sha)
        before = t.blob(facts, '09_configs/research_programs_v1.json'); registry = t.load(before)
        programs = [x for x in registry['programs'] if x.get('enabled')]
        t.require(len(programs) == 1, 'SOLE_ACTIVE_PROGRAM_OWNER')
        previous = t.load(read(supply.checked(root, programs[0])))
        choice, _ = program_runtime(previous, root)
        t.require(choice['status'] in rc.QUIESCENT, 'CURRENT_PROGRAM_NOT_QUIESCENT')
        rc.validate_policy(prepared['policy'], datetime.now(timezone.utc))
        after_value = copy.deepcopy(registry)
        ref = {'enabled': True, 'path': str(policy.relative_to(root)), 'sha256': prepared['policy_file_sha256']}
        after_value['development_supply'] = ref; after = supply.encoded(after_value)
        receipt = {'at': datetime.now(timezone.utc).isoformat(), 'status': 'SAME_ALLOCATION_REPAIR4_ACTIVE',
            'old_policy': registry['development_supply'], 'new_policy': ref,
            'registry_before_sha256': t.sha(before), 'registry_after_sha256': t.sha(after),
            'policy_identity': prepared['policy_identity_sha256'], 'remaining_budget': t.REMAINING,
            'total_reserved_proposals_retained': 4, 'execution_failure_reservations': 3,
            'proposal_rejection_reservations': 1, 'reservation_refunded': False,
            'expiry_unchanged': prepared['expires_at'], 'direct_dispatch': False,
            'economic_acceptance': False, 'runtime_pins': tx_pins, 'capture_sha256': t.digest(facts),
            'hold_proof': prepared['hold_proof'], 'worker_gate': gate}
        if action == 'preview':
            return {'status': 'PREVIEW_ONLY', 'prepared': prepared, 'planned_receipt': receipt}
        plan = tx.build_plan(registry_path=reg, policy_path=policy, transaction_dir=out, pins=tx_pins,
            before=before, after=after, prepared=t.encoded(prepared), receipt=t.encoded(receipt),
            policy=t.encoded(prepared['policy']))
        runtime_guard(root, pin_path, pin_sha); idle()
        # Preserve current records byte-for-byte; recheck all captured mutable files.
        for rel, entry in facts['files'].items():
            read(root/rel, entry['sha256'])
        t.require(read(reg) == before, 'REGISTRY_CHANGED_BEFORE_CAS')
        # Re-enumerate requests/publications under both locks, not only old files.
        final = capture.capture(root, base)
        t.require(final['inventory'] == facts['inventory']
                  and final['allocation_program_paths'] == facts['allocation_program_paths']
                  and final['history'] == facts['history'], 'ALLOCATION_CHANGED_BEFORE_CAS')
        return {'receipt': receipt, 'transaction': tx.apply_or_recover(**common, plan_raw=plan)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('preview', 'apply'), required=True)
    parser.add_argument('--runtime-pins', type=Path, required=True)
    parser.add_argument('--expected-runtime-pins-sha256', required=True)
    parser.add_argument('--hold-receipt', type=Path)
    parser.add_argument('--expected-hold-sha256')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    t.require(args.execute == (args.action == 'apply'), 'APPLY_REQUIRES_EXPLICIT_EXECUTE')
    root = Path('/opt/quant-fabric')
    t.require(root/'04_reports' in t.HERE.parents, 'MAIN_STAGE_TO_HUB_REPORT_SCOPE_REQUIRED')
    result = execute(root, args.runtime_pins.absolute(), args.expected_runtime_pins_sha256,
                     args.action, args.hold_receipt.absolute() if args.hold_receipt else None,
                     args.expected_hold_sha256)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
