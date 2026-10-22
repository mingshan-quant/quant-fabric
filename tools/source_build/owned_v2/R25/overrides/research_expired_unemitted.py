"""Explicit original-issuer retirement of an expired, unpublished-to-Task grant.

No budget subtraction, economic result, task writer, or authority from filenames.
A signed successor Scope binds this Source and a reviewed immutable decision.
"""
import copy
from contextlib import contextmanager
import hashlib
import hmac
import os
from pathlib import Path

NAME = 'research_expired_unemitted.py'
DECISION_NAME = 'Main-expired-unemitted-successor.json'
DISPOSITION = {'status': 'EXPIRED_REGISTERED_UNEMITTED', 'actual_worker_seconds': None,
               'no_refund': True, 'not_success': True}


def qualified(g, scope):
    path = Path(__file__)
    g.require(path == Path(g.__file__).parent / NAME and
              g.sha(g.raw_file(path, 131072)) == scope['source_pins'].get(NAME),
              'unemitted_loaded_helper_identity')


def decision(g, root, scope):
    qualified(g, scope)
    plan = g.epoch_plan(root, scope)
    refs = [r for row in plan['epochs'] for item in row['catalog']
            for r in item['dependencies'] if Path(r.get('path', '')).name == DECISION_NAME]
    g.require(len(refs) == 1 and refs[0] in plan['epochs'][0]['catalog'][0]['dependencies'],
              'unemitted_unique_explicit_Main_dependency')
    value = g.obj(root, refs[0], 65536)
    fields = {'schema_version', 'status', 'mission', 'batch', 'decided_by', 'decided_at',
              'owner_source', 'Main_scope_ref', 'initial_budget_ref', 'old_policy',
              'old_grant', 'old_registration_intent', 'old_registration_publication',
              'old_program', 'old_program_publication', 'old_revocation', 'new_generation',
              'new_profile', 'new_observer_owner', 'limits', 'disposition',
              'fixed_task_ids', 'original_T_run_and_deadlines_unchanged',
              'old_unknown_not_refunded', 'old_failed_tasks_not_retried'}
    g.require(set(value) == fields and value['schema_version'] == 'Main_expired_unemitted_successor_v1'
              and value['status'] == 'FINITE_REVIEWED_NOT_RUNTIME_ACCEPTANCE'
              and value['mission'] == g.MISSION and value['batch'] == g.BATCH
              and value['decided_by'] == 'Main' and value['owner_source'] == scope['owner_source']
              and value['disposition'] == DISPOSITION
              and value['fixed_task_ids'] == list(g.RECOVERY_TASK_IDS)
              and all(value[k] is True for k in ('original_T_run_and_deadlines_unchanged',
                      'old_unknown_not_refunded', 'old_failed_tasks_not_retried')),
              'unemitted_finite_Main_decision')
    g.require(value['Main_scope_ref'] == {'path': 'MAIN_FINITE_OWNED_OBJECT_POLICY_SCOPE_DECISION_R1.json',
              'sha256': '2eb8481427ae222de083c9a35124f31b2d114083f0b7141c80901b0da59ebf7c'}
              and value['initial_budget_ref'] == {'path': 'MAIN_OWNED_V2_FIRST_COST_BUDGET_AND_INITIAL_CAPTURE_R1.json',
              'sha256': 'e01d4a0bf763d6e3070099281f7275a531ccdb2baa9d42abdf857eba2cf2eee1'},
              'unemitted_original_upper_authority')
    g.ref(root, value['Main_scope_ref'])
    g.ref(root, value['initial_budget_ref'])
    g.require(value['new_profile'] == scope['consumer_load_profile']
              and value['new_observer_owner'] == scope['consumer_owners']['observer_candidate_bridge']
              and type(value['new_generation']) is int
              and value['new_generation'] == scope['revocation_generation']
              and g.timestamp(value['decided_at']) <= g.timestamp(plan['epochs'][0]['not_before']),
              'unemitted_successor_binding')
    return refs[0], value, plan


def signed(g, root, value, expected, code):
    unsigned = {k: v for k, v in value.items() if k != 'signature'}
    signature = hmac.new(g.key(root), g.DOMAIN + g.encoded(unsigned), hashlib.sha256).hexdigest()
    g.require(set(value) == set(expected) | {'signature'} and unsigned == expected
              and type(value.get('signature')) is str
              and hmac.compare_digest(value['signature'], signature), code)


def retired_registry(g, before, active_ref):
    g.require(type(before) is dict and type(before.get('programs')) is list
              and sum(r.get('enabled') is True for r in before['programs']) == 1,
              'unemitted_one_original_active')
    after = copy.deepcopy(before)
    matches = [r for r in after['programs'] if {k: r.get(k) for k in ('path', 'sha256')} == active_ref]
    g.require(len(matches) == 1 and matches[0].get('enabled') is True,
              'unemitted_exact_active_ref')
    matches[0].update(enabled=False, historical_economic_result_preserved=True)
    g.require(after['development_supply'] == before['development_supply']
              and not any(r.get('enabled') is True for r in after['programs']),
              'unemitted_only_active_bit')
    return after


def history(g, root, prior, registry, value):
    base = g.policy_dir(prior)
    refs = {'old_policy': base / 'policy.json', 'old_grant': base / 'issued-grant.json',
            'old_registration_intent': base / 'registration-intent.json',
            'old_registration_publication': base / 'publication.json',
            'old_program': base / 'requests/001/active-program.json',
            'old_program_publication': base / 'requests/001/publication.json',
            'old_revocation': base / 'revocation.json'}
    g.require(all(value[k]['path'] == str(v) for k, v in refs.items())
              and g.obj(root, value['old_policy']) == prior and len(prior['catalog']) == 1,
              'unemitted_exact_current_registered_leaf')
    grant, old_scope = g.signed_grant(root, value['old_grant'], live=False)
    g.require(grant['policy'] == prior, 'unemitted_original_signed_policy')
    old_plan = g.verify_policy(root, prior, registry, live=False)
    g.require(old_plan == g.obj(root, value['old_registration_intent'], 16777216)
              and old_plan['grant'] == value['old_grant']
              and old_plan['receipt'] == g.obj(root, value['old_registration_publication'])
              and old_plan['receipt']['reserved_executions'] == 1
              and old_plan['receipt']['reserved_worker_seconds'] == 300
              and old_plan['receipt']['actual_worker_seconds'] is None
              and old_plan['receipt']['acceptance'] is False,
              'unemitted_original_reservations_retained')
    tx = g.obj(root, value['old_program_publication'], 16777216)
    g.require(tx == g.decode(g.raw_file(g.physical(root, base / 'requests/001/publication-intent.json'), 16777216))
              and tx['grant'] == value['old_grant'] and tx['program'] == value['old_program']
              and tx['catalog'] == prior['catalog'][0] and tx['task_write'] is False
              and tx['economic_acceptance'] is False and type(tx['new_model_calls']) is int
              and tx['new_model_calls'] == 0, 'unemitted_committed_program_publication')
    program = g.obj(root, prior['catalog'][0]['program'])
    program.update(enabled=True, registered=True, deterministic_grant=value['old_policy'])
    g.require(g.obj(root, value['old_program']) == program, 'unemitted_exact_active_program')
    preview = g.decode(g.raw_file(g.physical(root, base / 'requests/001/prepublication-validation.json')))
    g.require(preview.get('semantic_admission') == 'PASS' and preview.get('canonical_write') is False
              and preview.get('registry_after_sha256') == g.sha(tx['after'].encode())
              and preview.get('program_sha256') == g.digest(program), 'unemitted_original_prevalidation')
    revoke = g.obj(root, value['old_revocation'], 16777216)
    before = g.decode(tx['after'])
    g.require(before['development_supply'] == g.decode(old_plan['registry_after'])['development_supply'],
              'unemitted_original_revocation_preimage')
    after = copy.deepcopy(before)
    after['development_supply'].update(enabled=False, revocation_path=value['old_revocation']['path'])
    expected = dict(schema_version='hermes_deterministic_revoke_v1', grant=value['old_grant'],
                    delegation=prior['delegation'], registry_before=tx['after'],
                    registry_after=g.encoded(after).decode(), at_utc=revoke.get('at_utc'), no_refund=True)
    signed(g, root, revoke, expected, 'unemitted_original_revocation_HMAC')
    g.require(g.timestamp(prior['expires_at']) <= g.timestamp(revoke['at_utc'])
              <= g.timestamp(value['decided_at']), 'unemitted_expired_before_decision')
    return dict(old_plan=old_plan, old_scope=old_scope, old_program=program,
                old_revoke=revoke, revoked_registry=after)


def limits(g, root, scope, old_scope, old_plan, plan, value):
    def unchanged(a, b):
        return set(a) == set(b) and all(a[k] == b[k] for k in a if k != 'max_epoch_seconds')
    rows = plan['epochs']
    old_rows = g.epoch_plan(root, old_scope)['epochs']
    prior_total = old_plan['total_reserved_executions']
    new_count = sum(r['limits']['max_executions'] for r in rows)
    g.require(scope['schema_version'] == g.RUN_ISSUER_SCHEMA
              and scope['revocation_generation'] == old_scope['revocation_generation'] + 1
              and scope['max_total_executions'] == old_scope['max_total_executions'] == 6
              and type(prior_total) is int and prior_total == 4
              and new_count == len(rows) == scope['max_epochs'] == 2
              and prior_total + new_count <= scope['max_total_executions']
              and scope['consumer_owners']['main'] == old_scope['consumer_owners']['main']
              and scope['source_pins']['v8_canonical_kernel.py'] == old_scope['source_pins']['v8_canonical_kernel.py']
              and unchanged(old_scope['limits'], scope['limits']), 'unemitted_original_additive_budget_and_owners')
    seconds = scope['limits']['max_epoch_seconds']
    g.require(type(seconds) is int and 14400 <= seconds <= 21600
              and (g.timestamp(scope['expires_at']) - g.timestamp(scope['not_before'])).total_seconds() <= 86400,
              'unemitted_finite_scope_window')
    expected = dict(historical_reserved_executions=prior_total,
                    historical_reserved_worker_seconds=prior_total * 300,
                    new_reserved_executions=new_count, new_reserved_worker_seconds=new_count * 300,
                    cumulative_reserved_executions=6, cumulative_reserved_worker_seconds=1800,
                    epoch_window_seconds=seconds, actual_worker_seconds=None, no_refund=True)
    g.require(value['limits'] == expected, 'unemitted_explicit_no_subtraction_limits')
    for index, row in enumerate(rows):
        old = old_rows[index]
        g.require(len(row['catalog']) == len(old['catalog']) == 1
                  and unchanged(old['limits'], row['limits']) and row['limits']['max_epoch_seconds'] == seconds
                  and (g.timestamp(row['expires_at']) - g.timestamp(row['not_before'])).total_seconds() == seconds
                  and row['limits']['max_task_seconds'] == 300,
                  'unemitted_original_per_leaf_caps')
        a, b = old['catalog'][0], row['catalog'][0]
        pa, pb = g.obj(root, a['program']), g.obj(root, b['program'])
        g.require({k: v['sha256'] for k, v in a['execution_inputs'].items()}
                  == {k: v['sha256'] for k, v in b['execution_inputs'].items()}
                  and all(g.encoded(pa[k]) == g.encoded(pb[k]) for k in ('cost_model', 'budget'))
                  and pa['trials'][0]['research_identity'] == pb['trials'][0]['research_identity'],
                  'unemitted_same_original_computations')
        for program in (pa, pb):
            trial = program['trials'][0]
            task = g.obj(root, {'path': trial['task_payload_path'], 'sha256': trial['task_payload_sha256']})
            g.require(task['task_id'] == g.RECOVERY_TASK_IDS[index], 'unemitted_same_fixed_TaskIDs')


def authority(g, root, scope_ref, scope, prior, pointer, registry, policy=None,
              *, before_retirement=False, preparing=False):
    g.require(prior.get('delegation') != scope_ref, 'unemitted_new_accepted_Scope_only')
    ref, value, plan = decision(g, root, scope)
    data = history(g, root, prior, registry, value)
    limits(g, root, scope, data['old_scope'], data['old_plan'], plan, value)
    retired = retired_registry(g, data['revoked_registry'], value['old_program'])
    expected = data['revoked_registry'] if before_retirement else retired
    g.require(g.encoded(registry) == g.encoded(expected) and pointer == expected['development_supply'],
              'unemitted_exact_revoked_or_retired_preimage')
    if policy is not None:
        g.require(policy['epoch'] == 1 and policy['delegation'] == scope_ref
                  and policy['predecessor'] == value['old_policy']
                  and all(policy[k] == v for k, v in plan['epochs'][0].items()),
                  'unemitted_new_first_epoch_only')
    data.update(decision_ref=ref, decision=value, plan=plan, task_id=g.RECOVERY_TASK_IDS[0],
                new_scope=scope_ref, old_grant_ref=value['old_grant'], old_policy_ref=value['old_policy'],
                disposition=copy.deepcopy(DISPOSITION), unemitted_v1=True, retired_registry=retired)
    if not before_retirement and not preparing:
        retirement_record(g, root, data, first_policy(g, scope_ref, scope, data))
    return data


def first_policy(g, scope_ref, scope, recovery):
    return dict(copy.deepcopy(recovery['plan']['epochs'][0]), schema_version=g.SCHEMA,
                enabled=True, mission=g.MISSION, batch=g.BATCH, delegation=scope_ref,
                revocation_generation=scope['revocation_generation'], boundaries=copy.deepcopy(g.ZERO),
                predecessor=recovery['decision']['old_policy'],
                registry_before_sha256=g.sha(g.encoded(recovery['retired_registry'])))


def no_spend_or_successor(g, root, recovery):
    old = recovery['old_plan']['policy']
    base = g.policy_dir(old)
    g.require(all(not g.physical(root, base / name).exists()
                  for name in ('spend-intent.json', 'spent.json')),
              'unemitted_spend_record_present')
    # Original .finite-consumed records are verified by verify_policy and retained.
    for row in g.epoch_plan(root, recovery['old_scope'])['epochs'][old['epoch']:]:
        directory = g.policy_dir(row)
        for name in ('epoch-policy-input.json', 'issued-grant.json', 'policy.json',
                     'publication.json', 'registration-intent.json', 'spend-intent.json',
                     'spent.json', 'requests/001/active-program.json'):
            g.require(not g.physical(root, directory / name).exists(),
                      'unemitted_old_successor_artifact_present')


def fresh_cut(g, root, recovery, policy):
    import fcntl
    import time
    lock = g.physical(root, '14_ledgers/v8_canonical_core.project.lock')
    start = time.monotonic()
    with lock.open('rb') as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        identity = (os.fstat(held.fileno()).st_dev, os.fstat(held.fileno()).st_ino)
        g.require(identity == (lock.stat().st_dev, lock.stat().st_ino), 'unemitted_project_lock_identity')
        no_spend_or_successor(g, root, recovery)
        before = bound_absence(g, root, recovery, held.fileno())
        original = g.published_k_unmaterialized_cut(root, recovery, policy)
        after = bound_absence(g, root, recovery, held.fileno())
        no_spend_or_successor(g, root, recovery)
        g.require({k: v for k, v in before.items() if k != 'observed_at'}
                  == {k: v for k, v in after.items() if k != 'observed_at'} and identity == (lock.stat().st_dev, lock.stat().st_ino)
                  and 0 <= time.monotonic() - start <= 30, 'unemitted_cut_changed_or_timeout')
    return dict(at_utc=g.datetime.now(g.timezone.utc).isoformat(), canonical_bound_absence=after,
                original_complete_Task_cut=original, fixed_task_ids=list(g.RECOVERY_TASK_IDS),
                actual_worker_seconds=None, no_refund=True, local_Windows_outbox_file_read=False,
                full_outbox_history_scan=False)


def proof(g, root, recovery, policy, *, create=False, fresh=False, grant=None):
    from research_development_supply import frozen
    path = g.physical(root, g.policy_dir(policy) / 'expired-unemitted-cut.json')
    expected = dict(schema_version='hermes_expired_unemitted_cut_v1',
                    decision=recovery['decision_ref'], new_delegation=recovery['new_scope'],
                    new_policy_sha256=g.digest(policy), registry_before_sha256=policy['registry_before_sha256'],
                    history={k: recovery['decision'][k] for k in ('old_policy', 'old_grant',
                        'old_registration_intent', 'old_registration_publication', 'old_program',
                        'old_program_publication', 'old_revocation')}, disposition=DISPOSITION)
    made = False
    if not path.exists():
        g.require(create, 'unemitted_frozen_cut_missing')
        value = dict(expected, cut=fresh_cut(g, root, recovery, policy))
        g.require(g.timestamp(recovery['decision']['decided_at']) <= g.timestamp(value['cut']['at_utc'])
                  <= g.timestamp(policy['not_before']), 'unemitted_cut_time_before_freeze')
        value['signature'] = hmac.new(g.key(root), g.DOMAIN + g.encoded(value), hashlib.sha256).hexdigest()
        frozen(path, g.encoded(value))
        made = True
    value = g.decode(g.raw_file(path, 16777216))
    cut = value.get('cut')
    signed(g, root, value, dict(expected, cut=cut), 'unemitted_cut_exact_HMAC')
    g.require(type(cut) is dict and cut.get('fixed_task_ids') == list(g.RECOVERY_TASK_IDS)
              and cut.get('actual_worker_seconds') is None and cut.get('no_refund') is True
              and cut.get('local_Windows_outbox_file_read') is False
              and cut.get('full_outbox_history_scan') is False
              and g.timestamp(recovery['decision']['decided_at']) <= g.timestamp(cut['at_utc'])
              <= g.timestamp(policy['not_before']), 'unemitted_cut_time_and_scope')
    if grant is not None:
        g.require(g.timestamp(cut['at_utc']) <= g.timestamp(grant['issued_at']), 'unemitted_cut_before_issue')
    if fresh and not made:
        fresh_cut(g, root, recovery, policy)
    return value


def retirement_record(g, root, recovery, policy, *, create=False):
    from research_development_supply import frozen
    cut = proof(g, root, recovery, policy)
    path = g.physical(root, g.policy_dir(policy) / 'expired-unemitted-retirement.json')
    expected = dict(schema_version='hermes_expired_unemitted_retirement_v1',
                    decision=recovery['decision_ref'], new_delegation=recovery['new_scope'],
                    old_grant=recovery['decision']['old_grant'], old_program=recovery['decision']['old_program'],
                    registry_before=g.encoded(recovery['revoked_registry']).decode(),
                    registry_after=g.encoded(recovery['retired_registry']).decode(),
                    cut={'path': str(g.policy_dir(policy) / 'expired-unemitted-cut.json'),
                         'sha256': g.sha(g.encoded(cut))}, at_utc=cut['cut']['at_utc'],
                    actual_worker_seconds=None, no_refund=True)
    if not path.exists():
        g.require(create, 'unemitted_retirement_missing')
        value = dict(expected)
        value['signature'] = hmac.new(g.key(root), g.DOMAIN + g.encoded(value), hashlib.sha256).hexdigest()
        frozen(path, g.encoded(value))
    value = g.decode(g.raw_file(path, 16777216))
    signed(g, root, value, expected, 'unemitted_retirement_exact_HMAC')
    return value


def typed_disposition(g, root, recovery, policy):
    cut = proof(g, root, recovery, policy)
    record = retirement_record(g, root, recovery, policy)
    return dict(schema_version='hermes_expired_unemitted_transition_v1',
                status='EXPIRED_REGISTERED_UNEMITTED_NO_REFUND', disposition=DISPOSITION,
                old_program=recovery['decision']['old_program'], decision=recovery['decision_ref'],
                cut_sha256=g.sha(g.encoded(cut)), retirement_sha256=g.sha(g.encoded(record)),
                economic_acceptance=False, actual_worker_seconds=None, no_refund=True)


def prepare(g, root):
    from research_development_supply import lock, replace_checked
    from qf_current_eligible_issuer_r8 import original_resource_writer_claim_guard
    root = Path(root)
    with original_resource_writer_claim_guard(root), lock(g.physical(root, '14_ledgers/.research_development_supply.lock')), lock(g.physical(root, '14_ledgers/.research_program_admission.lock')), project_guard(g, root):
        scope_ref, scope = g.delegation(root)
        g.issuer_process(root, scope)
        _, value, _ = decision(g, root, scope)
        current = g.raw_file(g.physical(root, g.REGISTRY), 16777216)
        registry = g.decode(current)
        prior = g.obj(root, value['old_policy'])
        data = history(g, root, prior, registry, value)
        before = g.encoded(data['revoked_registry'])
        after = g.encoded(retired_registry(g, data['revoked_registry'], value['old_program']))
        g.require(current in (before, after), 'unemitted_prepare_foreign_registry')
        recovery = authority(g, root, scope_ref, scope, prior, registry['development_supply'],
                             registry, before_retirement=current == before, preparing=True)
        policy = first_policy(g, scope_ref, scope, recovery)
        g.require(not g.physical(root, g.policy_dir(policy) / 'issued-grant.json').exists()
                  and all(not g.physical(root, p).exists() for p in g.spent_paths(policy)),
                  'unemitted_prepare_before_new_reservation')
        g.validate_catalog(root, policy)
        cut = proof(g, root, recovery, policy, create=True, fresh=current == before)
        record = retirement_record(g, root, recovery, policy, create=True)
        g.require(g.delegation(root) == (scope_ref, scope), 'unemitted_Scope_changed')
        g.issuer_process(root, scope)
        g.require(g.raw_file(g.physical(root, g.REGISTRY), 16777216) == current,
                  'unemitted_prepare_registry_changed')
        if current == before:
            replace_checked(g.physical(root, g.REGISTRY), before, after)
        g.require(g.raw_file(g.physical(root, g.REGISTRY), 16777216) == after, 'unemitted_retirement_readback')
        return dict(status='EXPIRED_UNEMITTED_PROGRAM_RETIRED_NO_REFUND_NOT_ACCEPTANCE',
                    historical_reserved_executions=recovery['old_plan']['total_reserved_executions'],
                    new_reserved_executions=0, actual_worker_seconds=None, no_refund=True,
                    task_write=False, claim_write=False, lease_write=False, outbox_write=False,
                    local_Windows_outbox_file_read=False, replay=current == after,
                    cut_sha256=g.sha(g.encoded(cut)), retirement_sha256=g.sha(g.encoded(record)))


@contextmanager
def project_guard(g, root):
    import fcntl
    path = g.physical(root, '14_ledgers/v8_canonical_core.project.lock')
    with path.open('rb') as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        identity = (os.fstat(held.fileno()).st_dev, os.fstat(held.fileno()).st_ino)
        g.require(identity == (path.stat().st_dev, path.stat().st_ino), 'unemitted_outer_project_inode')
        yield held.fileno()
        g.require(identity == (path.stat().st_dev, path.stat().st_ino), 'unemitted_outer_project_inode_changed')


def bound_absence(g, root, recovery, fd):
    d = recovery['decision']
    return canonical_bound_absence(root, fd, fixed_task_ids=list(g.RECOVERY_TASK_IDS),
        old_grant_ref=d['old_grant'], old_policy_ref=d['old_policy'], old_program_ref=d['old_program'],
        program_id=recovery['old_program']['program_id'], grant_id=recovery['old_plan']['policy']['grant_id'])


def canonical_bound_absence(root, project_lock_fd, *, fixed_task_ids,
                            old_grant_ref, old_policy_ref, old_program_ref,
                            program_id, grant_id):
    import hashlib
    import json
    import os
    from pathlib import Path
    import re
    import sqlite3
    import stat
    import time
    from datetime import datetime, timezone

    def need(ok, code):
        if not ok:
            raise ValueError('expired_unemitted_absence:' + code)

    root = Path(root)
    need(root.is_absolute() and root.resolve(strict=True) == root, 'PHYSICAL_ROOT')
    need(type(project_lock_fd) is int and project_lock_fd >= 0, 'HELD_PROJECT_FD')
    identifier = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}')
    need(type(fixed_task_ids) is list and len(fixed_task_ids) == 3 and
         len(set(fixed_task_ids)) == 3 and
         all(type(v) is str and identifier.fullmatch(v) for v in fixed_task_ids),
         'THREE_BOUND_TASK_IDS')
    need(all(type(v) is str and identifier.fullmatch(v)
             for v in (program_id, grant_id)), 'BOUND_IDENTIFIERS')

    def reference(value):
        need(type(value) is dict and set(value) == {'path', 'sha256'}, 'REFERENCE_FIELDS')
        name, pin = value['path'], value['sha256']
        need(type(name) is str and 1 <= len(name) <= 2048 and
             not name.startswith('/') and '\\' not in name and
             all(part not in ('', '.', '..') for part in name.split('/')) and
             type(pin) is str and re.fullmatch(r'[0-9a-f]{64}', pin), 'REFERENCE_IDENTITY')
        return dict(path=name, sha256=pin)

    refs = [reference(v) for v in (old_grant_ref, old_policy_ref, old_program_ref)]
    need(len({v['path'] for v in refs}) == 3 and
         len({v['sha256'] for v in refs}) == 3, 'DISTINCT_BOUND_REFERENCES')
    bindings = dict(fixed_task_ids=list(fixed_task_ids), old_grant_ref=refs[0],
                    old_policy_ref=refs[1], old_program_ref=refs[2],
                    program_id=program_id, grant_id=grant_id)
    # Match text atoms at every JSON depth. A binding hidden in a nested params,
    # lineage or evidence object still refuses; partial path/pin matches refuse
    # conservatively too. No alternate JSON field spelling can bypass this cut.
    needles = sorted(set([*fixed_task_ids, program_id, grant_id,
                          *(v[k] for v in refs for k in ('path', 'sha256'))]))

    def protected(relative):
        path = root / relative
        need(path.resolve(strict=True) == path, 'PHYSICAL_SOURCE')
        for entry in (path, *path.parents):
            info = entry.lstat()
            need(info.st_uid == 0 and not stat.S_ISLNK(info.st_mode) and
                 not info.st_mode & 0o022, 'SOURCE_PROTECTION')
            if entry != path:
                need(stat.S_ISDIR(info.st_mode), 'SOURCE_PARENT')
        info = path.lstat()
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'SOURCE_FILE')
        return path

    lock_path = protected('14_ledgers/v8_canonical_core.project.lock')
    held = os.fstat(project_lock_fd)
    identity = (held.st_dev, held.st_ino)

    def held_project_lock():
        info = os.fstat(project_lock_fd)
        current = lock_path.lstat()
        need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and
             info.st_nlink == 1 and not info.st_mode & 0o022 and
             not stat.S_ISLNK(current.st_mode) and
             (info.st_dev, info.st_ino) == (current.st_dev, current.st_ino) == identity,
             'HELD_PROJECT_INODE')
        with open('/proc/self/fdinfo/' + str(project_lock_fd), 'rb') as stream:
            raw = stream.read(8193)
        need(len(raw) <= 8192, 'HELD_PROJECT_FDINFO_BOUND')
        rows = [line.split(b':', 1)[1].strip().split()
                for line in raw.splitlines() if line.startswith(b'lock:')]
        need(len(rows) == 1 and len(rows[0]) == 8, 'HELD_PROJECT_FLOCK')
        row = rows[0]
        need(row[1:4] == [b'FLOCK', b'ADVISORY', b'READ'] and
             row[4] == str(os.getpid()).encode() and row[6:] == [b'0', b'EOF'],
             'HELD_PROJECT_SHARED_OWNER')
        parts = row[5].split(b':')
        need(len(parts) == 3 and
             (int(parts[0], 16), int(parts[1], 16), int(parts[2])) ==
             (os.major(identity[0]), os.minor(identity[0]), identity[1]),
             'HELD_PROJECT_FLOCK_INODE')

    held_project_lock()
    database = protected('14_ledgers/v8_canonical_core.sqlite3')
    db_identity = (database.stat().st_dev, database.stat().st_ino)
    started = time.monotonic()
    deadline = started + 2.0
    steps = 0

    def progress():
        nonlocal steps
        steps += 1000
        return int(steps > 2_000_000 or time.monotonic() >= deadline)

    connection = None
    try:
        connection = sqlite3.connect(database.as_uri() + '?mode=ro', uri=True,
                                     timeout=0.05, isolation_level=None)
        connection.set_progress_handler(progress, 1000)
        connection.execute('PRAGMA query_only=ON')
        connection.execute('PRAGMA cache_size=-2048')
        connection.execute('PRAGMA mmap_size=0')
        connection.execute('BEGIN')
        expected_columns = {'outbox_id': 'TEXT', 'commit_seq': 'INTEGER',
                            'ordinal': 'INTEGER', 'ledger_path': 'TEXT',
                            'payload_sha256': 'TEXT', 'payload_json': 'TEXT',
                            'projected_at': 'TEXT', 'projection_error': 'TEXT'}
        columns = {row[1]: row[2].upper()
                   for row in connection.execute('PRAGMA table_info(outbox)')}
        need(columns == expected_columns, 'CANONICAL_OUTBOX_SCHEMA')
        paths = tuple(str(root / '14_ledgers' / name)
                      for name in ('tasks.jsonl', 'evidence_index.jsonl'))
        count, total, largest = connection.execute(
            'SELECT COUNT(*), COALESCE(SUM(length(CAST(payload_json AS BLOB))),0), '
            'COALESCE(MAX(length(CAST(payload_json AS BLOB))),0) '
            'FROM outbox WHERE ledger_path IN (?,?)', paths).fetchone()
        need(type(count) is int and count <= 65536 and
             type(total) is int and total <= 134217728 and
             type(largest) is int and largest <= 262144, 'CANONICAL_SNAPSHOT_BOUND')
        invalid = connection.execute(
            "SELECT 1 FROM outbox WHERE ledger_path IN (?,?) AND "
            "(typeof(payload_json)!='text' OR NOT json_valid(payload_json) OR "
            "CASE WHEN json_valid(payload_json) THEN json_type(payload_json)!='object' ELSE 1 END) LIMIT 1",
            paths).fetchone()
        need(invalid is None, 'CANONICAL_PAYLOAD_SCHEMA')
        marks = ','.join('?' for _ in needles)
        present = connection.execute(
            'SELECT 1 FROM outbox AS o WHERE o.ledger_path IN (?,?) AND EXISTS '
            '(SELECT 1 FROM json_tree(o.payload_json) AS j '
            "WHERE j.type='text' AND j.atom IN (" + marks + ')) LIMIT 1',
            (*paths, *needles)).fetchone()
        need(present is None, 'BOUND_TASK_OR_EVIDENCE_PRESENT')
        need(time.monotonic() < deadline, 'CANONICAL_QUERY_DEADLINE')
        need((database.stat().st_dev, database.stat().st_ino) == db_identity,
             'CANONICAL_DATABASE_REPLACED')
        held_project_lock()
        need(time.monotonic() < deadline, 'CANONICAL_TERMINAL_DEADLINE')
        binding_sha = hashlib.sha256(json.dumps(bindings, sort_keys=True,
            separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        return dict(schema='canonical_bound_unemitted_absence_v1',
                    bindings=bindings, binding_sha256=binding_sha,
                    matched_records={'tasks.jsonl': 0, 'evidence_index.jsonl': 0},
                    observed_at=datetime.now(timezone.utc).isoformat(),
                    scope='BOUND_IDENTITIES_ONLY_NOT_GLOBAL_OUTBOX_OR_EXECUTION',
                    complete_snapshot=True, query_only=True,
                    actual_worker_seconds=None, no_refund=True)
    except sqlite3.Error as error:
        raise ValueError('expired_unemitted_absence:CANONICAL_QUERY_UNPROVEN') from error
    finally:
        if connection is not None:
            if connection.in_transaction:
                connection.rollback()
            connection.close()
