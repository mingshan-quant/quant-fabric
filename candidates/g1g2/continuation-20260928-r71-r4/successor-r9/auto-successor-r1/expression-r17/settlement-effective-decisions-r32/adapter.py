"""R32 Builder: bounded, read-only reuse of the accepted production consumer.

Run in a fresh Linux process using the Hub venv, python -B, via stdin. No deploy.
No callback/dictionary substitutes for migration, layout or runtime authority.
"""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import sys
import time

ROOT = Path('/opt/quant-fabric')
PREFIX = ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
          'r71-integration/auto-successor-r1/expression-r17/reviewed-terminal-r31/')
OWNER_REF = {'path': PREFIX + 'review/consumer_owner_scope.json',
             'sha256': '71197979e49ac427e6b292011b5ab1497dd8143444037e56d46e8116eb3f0387'}
BOOTSTRAP_SHA = '38d1260c56f1e7b416d01d05d23b4380895f80f9445dd63d5cc93c001bec294b'
SOURCE_MANIFEST_SHA = '7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f'
REGISTRY = '09_configs/research_programs_v1.json'
STAGE = 'startup'


def require(ok, reason):
    if not ok:
        raise ValueError('r32_adapter:' + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def decode(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, 'duplicate_json_key')
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'nonfinite_json'))


def audit_read_only(event, args):
    if event == 'open':
        mode, flags = args[1:3]
        require(not (isinstance(mode, str) and any(c in mode for c in 'wax+')) and
                not (isinstance(flags, int) and flags &
                     (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)), 'write_open_denied')
    if event == 'sqlite3.connect':
        require(isinstance(args[0], str) and args[0].startswith('file:') and
                '?mode=ro' in args[0], 'sqlite_not_readonly')
    require(event not in {'os.mkdir', 'os.remove', 'os.rename', 'os.rmdir', 'os.link',
                         'os.symlink', 'os.chmod', 'os.chown', 'os.truncate', 'os.utime',
                         'os.system', 'os.fork', 'os.posix_spawn', 'subprocess.Popen',
                         'socket.connect', 'socket.bind'}, 'mutation_or_external_execution:' + event)


def raw(root, relative, limit=2097152):
    rel = Path(relative)
    require(not rel.is_absolute() and '..' not in rel.parts, 'relative_path')
    path = root / rel
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= limit, 'physical_file:' + relative)
    with path.open('rb') as stream:
        value = stream.read(limit + 1)
    require(len(value) <= limit, 'file_bound')
    return value


def checked(root, reference):
    require(set(reference) == {'path', 'sha256'}, 'reference_fields')
    value = raw(root, reference['path'])
    require(sha(value) == reference['sha256'], 'reference_hash:' + reference['path'])
    return decode(value)


def make_draft(old_raw, old_ref, lineage, authority):
    old = decode(old_raw)
    require(sha(old_raw) == old_ref['sha256'], 'old_event_hash')
    stable = {k: old[k] for k in ('schema_version', 'policy', 'allocation', 'kind')}
    logical_id = sha(encoded(stable))
    require(old['event_id'] == logical_id and
            old['decisions'] == [r['original_decision'] for r in lineage], 'base_event_identity')
    effective = [r['effective_decision'] for r in lineage]
    require(effective != old['decisions'], 'no_effective_delta')
    body = {'schema_version': 'r32_effective_settlement_supplement_builder_draft_v1',
            'version': 1, 'logical_event_id': logical_id, 'original_event': old_ref,
            'original_decisions': old['decisions'], 'effective_decisions': effective,
            'lineage': lineage, 'verified_existing_authority': authority,
            'source_qualification': None,
            'status': 'BUILDER_DRAFT_REQUIRES_SUPPLEMENT_SOURCE_QUALIFICATION',
            'remaining_authority_dependency':
                'Exact append-only supplement scope must be independently signed/accepted and '
                'consumed by an authorized settlement reader under unchanged receiver limits.',
            'effects': {'new_event_quota': 0, 'model_calls': 0, 'production_writes': 0,
                        'economic_history_changed': False, 'resource_reset': False}}
    return copy.deepcopy(dict(body, builder_payload_sha256=sha(encoded(body))))


def inspect(root=ROOT):
    global STAGE
    require(root == ROOT, 'production_root_only')
    STAGE = 'registered_scope_and_loader'
    registry_raw = raw(root, REGISTRY)
    registry = decode(registry_raw)
    pointer = registry['development_supply']
    require(pointer.get('enabled') is True, 'supply_disabled')
    policy_ref = {k: pointer[k] for k in ('path', 'sha256')}
    policy = checked(root, policy_ref)
    migration_ref = pointer['consumer_migration']
    migration = checked(root, migration_ref)
    scope = migration['scope']
    receipt = checked(root, migration['acceptance'])
    signature = checked(root, receipt['signature'])
    manifest_ref = {'path': str(Path(signature['manifest_path']).relative_to(root)),
                    'sha256': signature['manifest_sha256']}
    require(manifest_ref['sha256'] == SOURCE_MANIFEST_SHA, 'current_r31_manifest')
    manifest = checked(root, manifest_ref)
    owners = checked(root, OWNER_REF)
    require([f for f in manifest['files'] if f.get('path') == OWNER_REF['path'] and
             f.get('sha256') == OWNER_REF['sha256']] and
            owners == manifest['consumer_owner_scope'], 'signed_manifest_owner_binding')
    require(owners.get('schema_version') == 'research_consumer_owner_scope_v1', 'owner_schema')
    ledger = root / '14_ledgers/canonical_delivery_registry.jsonl'
    require(ledger.resolve() == ledger and ledger.stat().st_size <= 16777216, 'canonical_signature_ledger_16MiB_bound')
    bootstrap_path = root / '10_scripts/research_consumer_bootstrap.py'
    bootstrap_raw = raw(root, str(bootstrap_path.relative_to(root)), 524288)
    require(sha(bootstrap_raw) == BOOTSTRAP_SHA, 'accepted_bootstrap_identity')
    boot_spec = importlib.util.spec_from_file_location('_r32_original_bootstrap', bootstrap_path)
    boot = importlib.util.module_from_spec(boot_spec)
    exec(compile(bootstrap_raw, str(bootstrap_path), 'exec', dont_inherit=True), boot.__dict__)
    sys.path.insert(0, str(root / '10_scripts'))
    sys.path.insert(0, str(root / '06_services/cloud-hub-api'))
    boot.install(root, scope['replacement_source_pins'], owners['import_modules'])
    import research_supply_migration as M
    import research_development_supply as S
    import research_proposal_layout_resume as L
    import research_development_publication as P
    import research_program_controller as C
    STAGE = 'original_M_resolve_signed_scope'
    require(M.resolve(root, policy) == scope, 'accepted_scope_changed')
    base = root / Path(policy_ref['path']).parent / 'requests'
    directories = list(base.iterdir())
    require(len(directories) <= 8 and all(p.is_dir() and p.resolve() == p and
            len(p.name) == 3 and p.name.isdigit() for p in directories), 'round_inventory')
    directories.sort(key=lambda p: p.name)
    require([int(p.name) for p in directories] == list(range(1, len(directories) + 1)) and
            len(directories) <= policy['budget']['max_proposals'], 'round_sequence_bound')
    originals = []
    base_refs = []
    def reference(path):
        rel = str(path.relative_to(root))
        return {'path': rel, 'sha256': sha(raw(root, rel))}
    for directory in directories:
        request = checked(root, reference(directory / 'request.json'))
        decision_ref = reference(directory / 'decision.json')
        require(request['sequence'] == int(directory.name) and
                request['policy_sha256'] == S.digest(policy), 'original_request_identity')
        originals.append({'sequence': request['sequence'], 'request': request,
                          'directory': directory, 'decision': checked(root, decision_ref)})
        base_refs.append(decision_ref)
    stable = {'schema_version': 'research_settlement_event_v1', 'policy': policy_ref,
              'allocation': policy['finite_allocation'], 'kind': 'FINITE_ALLOCATION_SETTLED'}
    logical_id = sha(encoded(stable))
    STAGE = 'frozen_receiver_custody'
    old_path = root / '09_configs/research_settlement_receiver_state' / logical_id / 'event.json'
    old_ref = reference(old_path)
    old_raw = raw(root, old_ref['path'])
    require(decode(old_raw) == dict(stable, decisions=base_refs, event_id=logical_id), 'frozen_base_event')
    received_ref = reference(old_path.with_name('received.json'))
    received = checked(root, received_ref)
    config_path = old_path.with_name('config.json')
    config_ref = reference(config_path) if config_path.exists() else None
    require(received.get('event_id') == logical_id and received.get('economic_allocation') is False,
            'original_received_binding')
    if config_ref:
        require(received.get('config_sha256') == config_ref['sha256'], 'original_received_config_binding')
    STAGE = 'original_layout_project_rounds_exact_request'
    projected = L.project_rounds(root, policy, originals, prepare=False)
    require(len(projected) == len(originals), 'same_rounds')
    lineage = []
    for original, row, original_ref in zip(originals, projected, base_refs):
        require(row['sequence'] == original['sequence'] and row['request'] == original['request'], 'sequence_identity')
        directory = row['directory']
        effective_ref = reference(directory / 'decision.json')
        decision = checked(root, effective_ref)
        entry = {'sequence': row['sequence'], 'original_decision': original_ref,
                 'effective_decision': effective_ref, 'original_status': original['decision']['status'],
                 'effective_status': decision['status']}
        if directory != original['directory']:
            require(row['correction_origin'] == original_ref and
                    not any((original['directory'] / n).exists() for n in
                            ('publication.json', 'publication-intent.json')), 'correction_origin_or_competing_publication')
            entry['derivation'] = reference(directory / 'derivation.json')
            require(decision['source_reference']['layout_derivation'] == entry['derivation'], 'effective_derivation_binding')
        if decision['status'] == 'PROGRAM_PUBLISHED':
            STAGE = 'original_publication_authority'
            pub_ref = reference(directory / 'publication.json')
            pub = checked(root, pub_ref)
            program_ref = pub['program']
            require(decision['program'] == pub and pub['status'] == 'PUBLISHED', 'decision_publication')
            plan, _, _ = P.checked_publication_plan(directory, row['request'], program_ref)
            require(all(pub.get(k) == v for k, v in plan.items()), 'publication_plan')
            P.checked_current_publication(root, program_ref)
            proof_ref = reference(directory / 'prepublication-validation.json')
            proof = checked(root, proof_ref)
            program = checked(root, program_ref)
            require(proof['program'] == program_ref and proof['validated_before_cas'] is True and
                    proof['registry_after_sha256'] == pub['registry_after_sha256'] and
                    proof['package_manifest_sha256'] == program['package_manifest_sha256'] and
                    proof['admission_preview']['semantic_admission'] == 'PASS', 'prepublication_binding')
            STAGE = 'original_R31_program_runtime'
            state, evidence = C.program_runtime(program, root, deadline_monotonic=DEADLINE)
            require(state['status'] in {'BUDGET_COMPLETE', 'PROGRAM_COMPLETE', 'PROGRAM_EXPIRED'}, 'program_not_terminal')
            entry.update(publication=pub_ref, program=program_ref, prepublication_validation=proof_ref,
                         original_runtime=state, original_runtime_evidence=evidence,
                         operational_only_economic_result_not_upgraded=True)
        lineage.append(entry)
    require(raw(root, REGISTRY) == registry_raw and raw(root, old_ref['path']) == old_raw, 'authority_snapshot_changed')
    STAGE = 'draft_without_sourcequalification'
    return make_draft(old_raw, old_ref, lineage,
                      {'migration': migration_ref, 'migration_acceptance': migration['acceptance'],
                       'signature': receipt['signature'], 'registry_readback': receipt['registry_readback'],
                       'source_manifest': manifest_ref, 'qualification': pointer['proposal_layout_resume'],
                       'receiver_received_custody': received_ref,
                       'receiver_original_config_custody': config_ref,
                       'receiver_config_sha256_in_received': received.get('config_sha256'),
                       'receiver_config_custody_status': 'PRESENT_HASH_MATCH' if config_ref else
                           'ABSENT_REMAINING_RECEIVER_AUTHORITY_DEPENDENCY_NO_LAUNCH',
                       'replacement_source_pins': scope['replacement_source_pins']})


def main():
    import resource
    global DEADLINE
    started = time.monotonic()
    DEADLINE = started + 12
    def timeout(*_):
        raise TimeoutError('r32_adapter:12s_hard_deadline:' + STAGE)
    signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, 12)
    resource.setrlimit(resource.RLIMIT_AS, (536870912, 536870912))
    resource.setrlimit(resource.RLIMIT_CPU, (12, 13))
    sys.dont_write_bytecode = True
    sys.addaudithook(audit_read_only)
    try:
        result = inspect()
    except Exception as exc:
        result = {'status': 'READ_ONLY_PROBE_BLOCKED', 'stage': STAGE,
                  'original_api_error': type(exc).__name__ + ':' + str(exc)[:500],
                  'source_qualification': None, 'production_writes': 0}
    signal.setitimer(signal.ITIMER_REAL, 0)
    result['elapsed_seconds'] = round(time.monotonic() - started, 3)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True))


if __name__ == '__main__':
    main()
