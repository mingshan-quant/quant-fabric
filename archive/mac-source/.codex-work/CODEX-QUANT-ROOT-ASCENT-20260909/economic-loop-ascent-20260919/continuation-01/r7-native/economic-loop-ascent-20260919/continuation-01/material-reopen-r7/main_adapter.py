"""Prepared Main-only material-pointer selection; never invokes the observer.

Run on Hub via the existing host guard after Main's native qualification and
four-file CAS deployment. Apply additionally requires --execute. No API restart.
"""
import argparse
import copy
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from contextlib import contextmanager

sys.dont_write_bytecode = True
import transaction as tx

HERE = Path(__file__).resolve().parent
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
FILES = ('research_development_supply_contract.py', 'research_material_projection.py',
         'research_development_material_reopen.py', 'research_development_supply.py')


def read(path, expected=None):
    path = Path(path)
    tx.require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16777216, 'plain_bounded_file')
    raw = path.read_bytes()
    tx.require(expected is None or tx.sha(raw) == expected, 'hash:'+path.name)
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
    tx.require(re.fullmatch('[0-9a-f]{64}', pin_sha or '') is not None, 'explicit_main_pins_required')
    pins = json.loads(read(pin_path, pin_sha))
    tx.require(pins.get('schema_version') == 'material_reopen_main_pins_v1'
               and pins.get('issuer') == 'MAIN_REVIEWED_R7_DEPLOYMENT', 'main_review_required')
    tx.require(set(pins['files']) == {'10_scripts/'+f for f in FILES}, 'runtime_scope')
    for rel, expected in pins['files'].items():
        read(root/rel, expected)
    for key in ('qualification_receipt', 'descriptor_reference'):
        ref = pins[key]; p = Path(ref['path'])
        tx.require(not p.is_absolute() and '..' not in p.parts, 'reference_path')
        read(root/p, ref['sha256'])
    read(root/'00_root_seed/current_root_package.json', ROOT_SHA)
    return pins


def load_runtime(root, pins):
    sys.path.insert(0, str(root/'10_scripts'))
    modules = []
    for filename in FILES:
        path = root/'10_scripts'/filename
        raw = read(path, pins['files']['10_scripts/'+filename])
        name = path.stem
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        # Execute exactly the verified bytes, without pyc or a read/import race.
        exec(compile(raw, str(path), 'exec'), module.__dict__)
        modules.append(module)
    return modules[-1], modules[-2]


def fresh_preparation(root, pins, supply, reopen, idle_gate, program_runtime):
    now = datetime.now(timezone.utc)
    before = read(root/supply.REGISTRY)
    policy, registry = supply.policy_from_registry(root, now)
    tx.require(policy is not None and tx.encoded(registry) == tx.encoded(json.loads(before)), 'policy_current')
    actual_ref = registry['development_supply']
    proof = reopen.resolve(root, policy, pins['descriptor_reference'])
    tx.require({k: actual_ref.get(k) for k in ('path', 'sha256')} == proof['descriptor']['policy_reference'],
               'registry_immutable_policy_reference')
    tx.require(actual_ref.get('material_reopen') != pins['descriptor_reference'], 'already_selected_no_new_plan')
    active = [ref for ref in registry['programs'] if ref.get('enabled')]
    tx.require(len(active) == 1, 'sole_active_program_owner')
    program = supply.load(supply.checked(root, active[0]))
    choice, evidence = program_runtime(program, root)
    rounds = supply.rounds_at(root, policy)
    tx.require(all(row.get('decision') and not (row['directory']/'publication.json').exists()
                   and not (row['directory']/'publication-intent.json').exists() for row in rounds),
               'pending_or_published_request')
    selected = copy.deepcopy(registry)
    selected['development_supply']['material_reopen'] = pins['descriptor_reference']
    chosen = supply.decision(policy, rounds, choice['status'], now)
    proof = reopen.eligible(root, policy, selected, rounds, chosen, now)
    tx.require(proof is not None, 'material_edge_not_eligible')
    supply.verify_material_predecessor(root, policy, proof)
    gate = idle_gate(policy)
    context = supply.compact_context(program, choice, evidence, rounds, root)
    context.update(material_reopen=proof['context'], material_projection=proof['projection'])
    template = supply.load(supply.checked(root, policy['template']))
    planned = supply.model_request(policy, proof['descriptor']['target_sequence'], context, template['model_observations'])
    from research_material_projection import request_transport_proof
    transport = request_transport_proof(planned)
    # Validate full transport capacity without freezing a request or calling a model.
    economics = sum(row['decision']['status'] == 'PROGRAM_PUBLISHED' for row in rounds)
    summary = {'policy_reference': proof['descriptor']['policy_reference'],
        'policy_sha256': supply.digest(policy), 'expires_at': policy['expires_at'],
        'descriptor_reference': pins['descriptor_reference'], 'material_fingerprint': proof['context']['material_fingerprint'],
        'source_sequence': proof['descriptor']['source_sequence'], 'target_sequence': proof['descriptor']['target_sequence'],
        'prior_decision': proof['descriptor']['prior_decision'], 'prior_request': proof['descriptor']['prior_request'],
        'prior_evidence_sha256': proof['descriptor']['prior_evidence_sha256'],
        'proposals_remaining': policy['budget']['max_proposals']-len(rounds),
        'economic_remaining': policy['budget']['max_economic_executions']-economics,
        'worker_reserved_seconds_remaining': policy['resource_bound']['maximum_reserved_worker_seconds']
            -len(rounds)*policy['budget']['max_model_seconds']-economics*policy['budget']['max_task_seconds'],
        'total_proposals_reserved_retained': policy.get('same_contract_repair', {}).get('allocation_total_reserved_proposals', 0)+len(rounds),
        'planned_task_sha256': supply.digest(planned), 'active_program_reference': active[0],
        'request_transport_proof': transport,
        'worker_identity': gate['canonical_identity'],
        'request_inventory': [{'sequence': row['sequence'], 'request_sha256': tx.sha(read(row['directory']/'request.json')),
                              'decision_sha256': tx.sha(read(row['directory']/'decision.json'))} for row in rounds],
        'no_model_call': True, 'no_request_reservation': True, 'economic_acceptance': False}
    tx.require(read(root/supply.REGISTRY) == before, 'registry_changed_during_prepare')
    return before, summary


def execute(root, pin_path, pin_sha, action, out):
    with lock(Path('/run/lock/quant-fabric-research-observer.lock')), lock(root/'14_ledgers/.research_program_admission.lock'), lock(root/'14_ledgers/.research_development_supply.lock'):
        pins = runtime_guard(root, pin_path, pin_sha)
        supply, reopen = load_runtime(root, pins)
        bound = {'active_root_sha256': ROOT_SHA, 'runtime_pins_sha256': pin_sha, 'files': pins['files']}
        common = dict(registry_path=root/supply.REGISTRY, transaction_dir=out, pins=bound,
                      frozen=supply.frozen, replace_checked=supply.replace_checked)
        if action in ('rollback-preview', 'rollback'):
            plan = json.loads(read(out/'plan.json'))
            proof = plan['proof']; policy_path = Path(proof['policy_reference']['path'])
            read(root/policy_path, proof['policy_reference']['sha256'])
            directory = root/policy_path.parent/'requests'/str(proof['target_sequence']).zfill(3)
            return tx.rollback(**common, target_request_exists=lambda: directory.exists(),
                               preview=action == 'rollback-preview')
        from worker_dispatch_gate import evaluate_worker_dispatch
        from research_program_controller import program_runtime
        def idle(policy):
            gate = evaluate_worker_dispatch('local-01', root=root, require_idle=True,
                task_risk_class='PACKAGE_ATTESTATION', task_type='worker_package_attestation')
            tx.require(gate.get('dispatch_eligible') is True, 'worker_not_idle_eligible')
            actual = gate['canonical_identity']; expected = policy['worker_identity']
            tx.require(all(actual.get(a) == expected[e] for a, e in (
                ('worker_version', 'version'), ('package_hash', 'package_hash'),
                ('runtime_source_hash', 'source_hash'), ('manifest_identity_hash', 'manifest_identity_hash'))), 'worker_exact_identity')
            return gate
        def prepare():
            runtime_guard(root, pin_path, pin_sha)
            return fresh_preparation(root, pins, supply, reopen, idle, program_runtime)
        def before_cas(plan):
            before, proof = prepare()
            tx.require(tx.sha(before) == plan['before']['sha256'] and proof == plan['proof'], 'fresh_facts_changed')
        if (out/'plan.json').exists():
            tx.require(action in ('apply', 'replay'), 'existing_plan_use_replay')
            return tx.apply_or_recover(**common, before_cas=before_cas)
        tx.require(action != 'replay', 'replay_requires_existing_plan')
        before, proof = prepare()
        plan = tx.build_plan(before, pins['descriptor_reference'], proof, bound)
        if action == 'preview':
            return {'status': 'PREVIEW_ONLY_NO_RESERVATION', 'proof': proof, 'plan_sha256': tx.sha(plan)}
        return tx.apply_or_recover(**common, plan_raw=plan, before_cas=before_cas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('preview', 'apply', 'replay', 'rollback-preview', 'rollback'), required=True)
    parser.add_argument('--runtime-pins', type=Path, required=True)
    parser.add_argument('--expected-runtime-pins-sha256', required=True)
    parser.add_argument('--transaction-dir', type=Path, required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    tx.require(args.execute == (args.action in ('apply', 'replay', 'rollback')), 'mutation_requires_explicit_execute')
    root = Path('/opt/quant-fabric')
    out = args.transaction_dir.absolute()
    tx.require(root/'04_reports' in HERE.parents and root/'04_reports' in out.parents
               and out.resolve() == out, 'hub_stage_and_transaction_scope')
    print(json.dumps(execute(root, args.runtime_pins.absolute(), args.expected_runtime_pins_sha256,
                             args.action, out), sort_keys=True))


if __name__ == '__main__':
    main()
