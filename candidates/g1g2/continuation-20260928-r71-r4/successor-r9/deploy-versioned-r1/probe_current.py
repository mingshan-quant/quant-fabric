"""Fresh-process current-source checks, only inside a read-only bwrap view.

No observer/publisher call: observer_candidate opens a writable lock and emits
state. Its real read-only terminal selector and supply decision are tested here.
No replay_frozen07.main/replay_in_view, result replay, signature or API import.
"""
import argparse
import copy
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

sys.dont_write_bytecode = True
import pins as P
import deploy_versioned as D


def rejected(call, kind, reason):
    try:
        call()
    except kind as exc:
        D.require(str(exc) == reason, 'unexpected_rejection:' + str(exc))
        return reason
    raise RuntimeError('expected_rejection_missing:' + reason)


def terminal_now(supply, versions, replay):
    policy, records = versions.settled07_records(P.ROOT)
    versions.verify_terminal_custody(P.ROOT, policy)
    ids = [request['task']['task_id'] for request, _, _ in records]
    scope = replay.canonical_terminal_scope(P.ROOT, ids)
    deadline = time.monotonic() + 8
    with sqlite3.connect(replay.READONLY_URI, uri=True, timeout=3) as connection:
        connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        pending = connection.execute('SELECT outbox_id FROM outbox WHERE projected_at IS NULL '
                                     'AND ledger_path=? LIMIT 1',
                                     (str(P.ROOT / '14_ledgers/tasks.jsonl'),)).fetchone()
        D.require(pending is None, 'unprojected_task_state_requires_separate_reconciliation')
        statuses = {}
        for task_id in ids:
            row = connection.execute(
                "SELECT payload_json FROM outbox WHERE ledger_path=? AND instr(payload_json,?)>0 "
                "AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 1",
                (str(P.ROOT / '14_ledgers/tasks.jsonl'), task_id, task_id)).fetchone()
            D.require(row is not None, 'missing_terminal_canonical_task')
            task = json.loads(row[0])
            D.require(task.get('status') in supply.TERMINAL, 'old07_canonical_inflight')
            statuses[task_id] = task['status']
    return policy, records, {'scope': scope, 'latest_statuses': statuses, 'pending_task_projection': False}


def behavior(state, supply, versions, replay):
    import research_proposal_interface as legacy
    policy, records, canonical = terminal_now(supply, versions, replay)
    facts = {'canonical': canonical, 'consumed_calls': len(records),
             'consumed_tokens': sum(row[1]['source_reference']['usage']['total_tokens'] for row in records)}
    D.require(facts['consumed_calls'] == 2 and facts['consumed_tokens'] == 17828, 'old07_consumption_drift')
    if state == 'old':
        legacy.verify_interface(P.ROOT, policy)
        rounds = supply.rounds_at(P.ROOT, policy)
        D.require(len(rounds) == 2 and all(row.get('decision') for row in rounds), 'nonterminal_old_rounds')
        now = datetime.now(timezone.utc)
        if not supply.timestamp(policy['not_before']) <= now < supply.timestamp(policy['expires_at']):
            facts['current_policy'] = rejected(
                lambda: supply.decision(policy, rounds, 'PROGRAM_COMPLETE', now), ValueError,
                'supply_policy_outside_window')
        else:
            decision = supply.decision(policy, rounds, 'PROGRAM_COMPLETE', now)
            D.require(decision['status'] == 'WAIT_BOUNDED_ALLOCATION_REVIEW'
                      and decision['proposals_reserved'] == 2 and decision['programs_published'] == 0,
                      'old_budget_behavior_changed')
            facts['current_policy'] = decision
        return facts
    terminal_policy, terminal = versions.terminal_if_current(P.ROOT)
    D.require(terminal_policy == policy and terminal['status'] == 'WAIT_BOUNDED_ALLOCATION_REVIEW'
              and terminal['proposal_reserved'] == 2 and terminal['total_tokens'] == 17828
              and terminal['programs_published'] == 0 and terminal['admission_allowed'] is False
              and terminal['old_active_fallback'] is False, 'new_terminal_behavior_changed')
    facts['terminal_projection'] = terminal
    facts['old_live_policy'] = rejected(
        lambda: supply.policy_from_registry(P.ROOT, datetime.now(timezone.utc)), versions.VersionDrift,
        'supply_version:retired07_no_live_use')
    for request, _, _ in records:
        rejected(lambda: supply.validate_request(request['task'], P.ROOT, for_admission=True),
                 versions.VersionDrift, 'supply_version:retired07_replay_only')
    rejected(lambda: legacy.verify_interface(P.ROOT, policy), legacy.InterfaceDrift,
             'proposal_interface:source_or_contract_drift')
    fixture = P.ROOT / P.PROBE_DIR
    probe_policy = json.loads(D.read(fixture / 'policy.json'))
    context = json.loads(D.read(fixture / 'context.json'))
    D.require(probe_policy['policy_id'] == P.PROBE_ID and 'operational_allocation' not in probe_policy,
              'sandbox_request_scope')
    interface = supply._proposal_interface(probe_policy, P.ROOT)
    D.require(interface.__name__ == 'research_material_contract', 'candidate_dispatch_selector')
    template = supply.load(supply.checked(P.ROOT, probe_policy['template']))
    task = interface.build_request(P.ROOT, probe_policy, 1, context, template['model_observations'])
    raw = supply.encoded(task)
    D.require(task['task_id'] == P.PROBE_ID + '-idea-01' and b'research_material_contract_v1' in raw,
              'candidate_request_missing_material')
    D.require(task['params']['supply_policy_sha256'] == supply.digest(probe_policy), 'candidate_policy_digest')
    for key in ('consumer_version', 'material_contract'):
        invalid = copy.deepcopy(probe_policy)
        invalid.pop(key)
        rejected(lambda: supply._proposal_interface(invalid, P.ROOT), versions.VersionDrift,
                 'supply_version:explicit_material_and_consumer_binding_required')
    D.require(supply._proposal_interface({}, P.ROOT) is legacy, 'legacy_selector_changed')
    facts['candidate_request'] = {'sha256': D.digest(raw), 'bytes': len(raw),
                                  'built_with_real_material_reconstruction': True,
                                  'persisted_or_admitted': False, 'fixture_only': True}
    facts['finite_contract'] = finite_checks(supply, versions, probe_policy)
    return facts


def finite_checks(supply, versions, probe_policy):
    import research_development_finite_allocation as finite
    import research_development_operational_allocation as operational
    import research_development_publication as publication
    D.require(len(finite.REQUIRED_SOURCES) == 17 and
              set(finite._LOADED_SOURCE_SHA) == set(finite.REQUIRED_SOURCES), 'finite_source_closure')
    pins = {}
    for name in finite.REQUIRED_SOURCES:
        module = importlib.import_module(name[:-3])
        path = P.ROOT / '10_scripts' / name
        D.require(Path(module.__file__) == path and D.sha(path) == finite._LOADED_SOURCE_SHA[name],
                  'finite_loaded_identity:' + name)
        pins[name] = finite._LOADED_SOURCE_SHA[name]
    rejected(lambda: finite.read_decision(P.ROOT, {}), ValueError, 'finite_allocation:binding_fields')
    # Exercise the actual allocation dispatcher with no authority fixture. It
    # must reach the missing registration intent, never a legacy success route.
    rejected(lambda: operational.verify_operational_policy(P.ROOT, probe_policy, {}),
             versions.VersionDrift, 'supply_version:physical_file:' +
             str(P.ROOT / P.PROBE_DIR / 'registration-intent.json'))
    zero = copy.deepcopy(probe_policy)
    zero['budget']['max_economic_executions'] = 0
    rejected(lambda: supply.validate_policy(zero, supply.timestamp(zero['not_before'])), ValueError,
             'supply_budget:max_economic_executions')
    zero['finite_allocation'] = {'schema_version': finite.SCHEMA}
    now = supply.timestamp(zero['not_before'])  # Pure fixture contract check, not live authority.
    supply.validate_policy(zero, now)
    first = supply.decision(zero, [], 'PROGRAM_COMPLETE', now)
    D.require(first == {'status': 'PREPARE_REQUEST', 'sequence': 1}, 'zero_economic_planning')
    rounds = [{'sequence': n, 'decision': {'status': 'PROPOSAL_VALIDATED_NO_EXECUTION'}}
              for n in range(1, zero['budget']['max_proposals'] + 1)]
    final = supply.decision(zero, rounds, 'PROGRAM_COMPLETE', now)
    D.require(final['status'] == 'WAIT_BOUNDED_ALLOCATION_REVIEW' and final['programs_published'] == 0,
              'finite_budget_refilled')
    rejected(lambda: publication.publish_program(P.ROOT, zero, None, None, None, None),
             ValueError, 'finite_zero_economic_publication_forbidden')
    return {'source_pins': pins, 'missing_authority_rejected': True,
            'zero_economic_publication_rejected': True, 'finite_budget_not_refilled': True,
            'positive_signature_or_registration': 'NOT_TESTED_NOT_PERFORMED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', choices=('old', 'new'), required=True)
    parser.add_argument('--host-mount', required=True)
    parser.add_argument('--host-network', required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    args = parser.parse_args()
    D.load_release(args.manifest, args.manifest_sha256, production=True)
    D.require(sys.platform == 'linux' and sys.executable == str(P.PYTHON), 'exact_linux_runtime')
    D.require(os.readlink('/proc/self/ns/mnt') != args.host_mount
              and os.readlink('/proc/self/ns/net') != args.host_network, 'private_namespaces_required')
    for path in (Path('/'), P.ROOT, P.ROOT / '10_scripts', P.ROOT / '14_ledgers'):
        D.require(os.statvfs(path).f_flag & os.ST_RDONLY, 'readonly_mount_required:' + str(path))
    sources = D.snapshot(P.ROOT / P.CUSTODY)
    if args.state == 'new':
        sources.update(P.REPLACEMENTS)
    for path, pin in sources.items():
        D.read(P.ROOT / path, pin)
    sys.path.insert(0, str(P.ROOT / '10_scripts'))
    import research_development_supply_contract
    # During pre-install failure recovery, versions is only a pinned read-only
    # custody driver. It is never passed off as installed/current old code.
    if not (P.ROOT / '10_scripts/research_supply_versions.py').exists():
        sys.modules['research_supply_versions'] = D.load(
            P.FINAL / '10_scripts/research_supply_versions.py',
            P.ADDITIONS['10_scripts/research_supply_versions.py'], 'research_supply_versions')
    import research_supply_versions as versions
    replay = D.load(P.TARGET / 'replay_frozen07.py', P.REPLAY_SHA, 'readonly_utilities')
    runtime = replay.verified_runtime(P.TARGET / 'qualification-01/runtime.json', P.RECEIPTS['runtime.json'])
    sys.path[:] = [str(P.ROOT / '10_scripts')] + runtime['runtime']['stdlib_paths'] + runtime['runtime']['dependency_paths']
    importlib.invalidate_caches()
    replay.READONLY_URI = (P.ROOT / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro'
    sqlite3.connect = replay.readonly_connect
    sys.addaudithook(replay.readonly_audit)
    D.require('research_development_supply' not in sys.modules, 'fresh_supply_import_required')
    import research_development_supply as supply
    D.require(Path(supply.__file__) == P.ROOT / P.SUPPLY, 'not_current_supply_origin')
    facts = behavior(args.state, supply, versions, replay)
    origins = {}
    for name, module in tuple(sys.modules.items()):
        path = Path(module.__file__) if getattr(module, '__file__', None) else None
        if path and path.is_relative_to(P.ROOT / '10_scripts'):
            rel = str(path.relative_to(P.ROOT))
            pin = {**sources, **P.ADDITIONS}.get(rel)
            D.require(pin is not None, 'unbound_current_import:' + str(path))
            D.read(path, pin)
            origins[name] = {'path': str(path), 'sha256': pin}
    result = {'status': 'CURRENT_READ_ONLY_BEHAVIOR', 'code': args.state,
              'live_supply_sha256': sources[P.SUPPLY], 'facts': facts, 'imported_sources': origins,
              'runtime_modules': replay.verify_imported_dependencies(runtime),
              'historical_replay_rerun': False, 'admission': False, 'dispatch': False,
              'database_copy': False, 'external_side_effects': False, 'production_acceptance': False}
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
