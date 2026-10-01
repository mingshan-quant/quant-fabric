"""Bounded CAS activation through the existing governed program registry.

No task creation or acceptance here. The existing observer remains task owner.
The caller supplies an immutable plan, frozen input references, and raw Owner
authorization; an old allocation is never extended or refunded.
"""
import argparse
import copy
import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# The exact received bytes, not this module, are the authority source.
MISSION_SHA = 'c3eb40a6a8452eea62fb87507e001421c424622fb952a30bf847d2b971663a41'
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
BATCH = 'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1'
ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports' / MISSION / 'economic-loop-ascent-20260919'
REGISTRY = Path('09_configs/research_programs_v1.json')
QUIESCENT = {'PROGRAM_COMPLETE', 'BUDGET_COMPLETE', 'PROGRAM_EXPIRED'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode()


def checked(root, ref):
    path = (root / ref['path']).resolve(strict=True)
    path.relative_to(root.resolve())
    if not path.is_file() or sha(path.read_bytes()) != ref['sha256']:
        raise ValueError('frozen_reference_mismatch:' + ref['path'])
    return path


def frozen(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('immutable_receipt_conflict:' + str(path))
        return
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_checked(path, before, after):
    if path.is_symlink() or path.read_bytes() != before:
        raise ValueError('registry_compare_and_swap_failed')
    stat = path.stat()
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(after)
            stream.flush()
            os.fchmod(stream.fileno(), stat.st_mode & 0o777)
            if os.geteuid() == 0:
                os.fchown(stream.fileno(), stat.st_uid, stat.st_gid)
            os.fsync(stream.fileno())
        if path.read_bytes() != before:
            raise ValueError('registry_changed_before_replace')
        os.replace(temporary, path)
        parent_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def lock(path):
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def candidate(before, plan):
    value = json.loads(before)
    if value.get('schema_version') != 'governed_research_program_registry_v1':
        raise ValueError('registry_schema')
    active = [row for row in value['programs'] if row.get('enabled')]
    if active != [plan['previous_program']]:
        raise ValueError('current_owner_changed')
    if any(row['path'] == plan['program']['path'] for row in value['programs']):
        raise ValueError('program_already_registered')
    result = copy.deepcopy(value)
    for row in result['programs']:
        if row.get('enabled'):
            row.update(enabled=False, historical_economic_result_preserved=True,
                       completed_followed_by=plan['program'])
    result['programs'].append(dict(plan['program'], enabled=True))
    return encoded(result)


def validate_inputs(root, plan, controller):
    if plan.get('mission') != MISSION or plan.get('batch') != BATCH:
        raise ValueError('mission_scope')
    if plan['mission_source']['sha256'] != MISSION_SHA:
        raise ValueError('owner_mission_identity')
    checked(root, plan['mission_source'])
    checked(root, plan['owner_approval_source'])
    checked(root, plan['sop_source'])
    for ref in plan['frozen_inputs']:
        checked(root, ref)
    program = json.loads(checked(root, plan['program']).read_bytes())
    controller.validate_program(program, datetime.now(timezone.utc))
    if program['owner_contract'] != MISSION:
        raise ValueError('parent_authority')
    allocation = program.get('owner_allocation') or {}
    if allocation != plan['allocation']:
        raise ValueError('allocation_binding')
    allocation_body = json.loads(checked(root, allocation).read_bytes())
    if (allocation_body.get('batch') != BATCH or allocation_body.get('mission_sha256') != MISSION_SHA
            or allocation_body.get('no_real_funds') is not True
            or allocation_body.get('new_model_calls') != 0
            or allocation_body.get('max_concurrent_executions') != 1
            or allocation_body.get('expires_at') != program['expires_at']
            or allocation_body.get('revoked') is not False
            or allocation_body.get('budget') != program['budget']
            or type(program['budget']['max_executions']) is not int
            or type(program['budget']['max_task_seconds']) is not int
            or not 1 <= program['budget']['max_executions'] <= 3
            or not 60 <= program['budget']['max_task_seconds'] <= 1800):
        raise ValueError('bounded_development_allocation')
    return program


def activate(root, directory, plan, controller, *, apply=False):
    """Caller holds both existing observer and admission locks."""
    directory.mkdir(parents=True, exist_ok=True)
    program = validate_inputs(root, plan, controller)
    before = (root / REGISTRY).read_bytes()
    commit = directory / 'commit.json'
    if commit.exists():
        prior = json.loads(commit.read_bytes())
        if prior['plan_sha256'] != sha(encoded(plan)):
            raise ValueError('committed_plan_conflict')
        return dict(prior, replay=True, live_registry_matches=sha(before) == prior['registry_sha256'])
    if sha(before) != plan['registry_preimage_sha256']:
        # Atomic registry publication can outlive a killed registrar. Never
        # re-admit or roll back work the existing observer may already see.
        intent_path = directory / 'intent.json'
        preimage_path = directory / 'registry.preimage.json'
        if not intent_path.is_file() or not preimage_path.is_file():
            raise ValueError('registry_preimage_changed')
        intent = json.loads(intent_path.read_bytes())
        preimage = preimage_path.read_bytes()
        if (intent['plan_sha256'] != sha(encoded(plan))
                or sha(preimage) != plan['registry_preimage_sha256']
                or before != candidate(preimage, plan)):
            raise ValueError('foreign_registry_change_preserved')
        selection, _ = controller.program_runtime(program, root)
        receipt = dict(intent, status='REGISTERED_EXISTING_OBSERVER',
                       recovery='REGISTRY_ALREADY_PUBLISHED_NO_REDISPATCH',
                       recovered_program_state=selection['status'],
                       committed_at=datetime.now(timezone.utc).isoformat())
        if not apply:
            return dict(receipt, status='RECOVERY_READY_NO_REGISTRY_WRITE')
        frozen(commit, encoded(receipt))
        return receipt
    old = json.loads(checked(root, plan['previous_program']).read_bytes())
    selection, _ = controller.program_runtime(old, root)
    if selection['status'] not in QUIESCENT:
        raise ValueError('previous_program_not_quiescent:' + selection['status'])
    after = candidate(before, plan)
    choice, _ = controller.program_runtime(program, root)
    if choice['status'] != 'READY':
        raise ValueError('new_program_not_ready:' + choice['status'])
    task = controller.build_task(program, choice, root)
    if task['target_node'] != 'local-01' or task['params'].get('research_only') is not True:
        raise ValueError('development_receiver_scope')
    proof = {'plan_sha256': sha(encoded(plan)), 'program_id': program['program_id'],
             'previous_status': selection['status'], 'first_task_id': task['task_id'],
             'registry_preimage_sha256': sha(before), 'registry_sha256': sha(after),
             'budget': program['budget'], 'task_owner': 'observer_candidate_bridge',
             'economic_acceptance': False, 'enqueue_by_builder': False}
    frozen(directory / 'registry.preimage.json', before)
    frozen(directory / 'registry.successor.json', after)
    frozen(directory / 'intent.json', encoded(dict(proof, status='PREPARED')))
    if not apply:
        return dict(proof, status='PREVIEW_READY')
    replace_checked(root / REGISTRY, before, after)
    try:
        controller.validate_registered_task(task, root)
        if (root / REGISTRY).read_bytes() != after:
            raise ValueError('post_install_registry_changed')
        receipt = dict(proof, status='REGISTERED_EXISTING_OBSERVER',
                       committed_at=datetime.now(timezone.utc).isoformat())
        frozen(commit, encoded(receipt))
        return receipt
    except BaseException:
        # Locks exclude task admission; restore only this transaction's bytes.
        if not commit.exists():
            replace_checked(root / REGISTRY, after, before)
        raise


def rollback(root, directory, plan, controller, *, apply=False):
    """Restore the registry only after this program has no in-flight work."""
    before = (directory / 'registry.preimage.json').read_bytes()
    after = (directory / 'registry.successor.json').read_bytes()
    if sha(before) != plan['registry_preimage_sha256'] or candidate(before, plan) != after:
        raise ValueError('rollback_preimage_identity')
    current = (root / REGISTRY).read_bytes()
    if current not in (before, after):
        raise ValueError('rollback_foreign_registry_preserved')
    program = json.loads(checked(root, plan['program']).read_bytes())
    rows, _ = controller.canonical_program_rows(program, root)
    latest = {row['task_id']: row for row in rows
              if row.get('params', {}).get('research_program_id') == program['program_id']}
    if any(row.get('status') not in controller.TERMINAL for row in latest.values()):
        raise ValueError('rollback_wait_for_existing_inflight_work')
    proof = {'status': 'ROLLBACK_READY', 'plan_sha256': sha(encoded(plan)),
             'tasks_preserved': sorted(latest), 'before_sha256': sha(current),
             'restore_sha256': sha(before), 'economic_history_mutation': False}
    if apply:
        if current != before:
            replace_checked(root / REGISTRY, after, before)
        old = json.loads(checked(root, plan['previous_program']).read_bytes())
        old_choice, _ = controller.program_runtime(old, root)
        proof.update(status='ROLLBACK_COMPLETE', restored_program_status=old_choice['status'])
        frozen(directory / 'rollback.json', encoded(proof))
    return proof


def main():
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--rollback', action='store_true')
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_program_controller as controller
    plan = json.loads(args.plan.read_bytes())
    directory = BASE / 'activation' / sha(encoded(plan))[:16]
    with lock(Path('/run/lock/quant-fabric-research-observer.lock')), \
            lock(ROOT / '14_ledgers/.research_program_admission.lock'):
        action = rollback if args.rollback else activate
        result = action(ROOT, directory, plan, controller, apply=args.apply)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
