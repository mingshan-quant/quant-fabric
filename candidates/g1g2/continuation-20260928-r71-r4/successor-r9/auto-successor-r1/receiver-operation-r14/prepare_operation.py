"""Freeze a bounded operating revision; never sign or dispatch research."""
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
HERE = BASE / 'receiver-operation-r14'
STATE = ROOT / '09_configs/research_settlement_receiver_state'
OLD = STATE / '65f4a0b583cee82017219e4d5047b53764c21532b137c53c4e1ac0ec38181b2d'
NEW = '3c2b5fd2e9c3e8feb733e1754f588b2fca579581fc3cab232b78ee6bb01c9ef1'
CONFIG_PIN = '09214c3f2eb299eb0377d0fe3ca972ea8925f8da27721f044defda05b1ecca17'


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()


def raw(path):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2097152:
        raise ValueError('bounded_physical_file:' + str(path))
    return path.read_bytes()


def ref(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(raw(path)).hexdigest())


def freeze(path, value):
    data = value if isinstance(value, bytes) else encoded(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if raw(path) != data:
            raise ValueError('immutable_artifact_conflict:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(data)


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def retirement(guard):
    before = json.loads(raw(HERE / 'config-before.json'))
    refs = before['repair_instructions']
    if len(refs) != 1:
        raise ValueError('single_known_completed_repair_required')
    instruction = json.loads(guard.checked(ROOT, refs[0]))
    folder = ROOT / refs[0]['path']
    folder = folder.parent
    completed = json.loads(raw(folder / 'completion.json'))
    if (completed.get('status') != 'REGISTERED_AWAITING_ORIGINAL_OBSERVER'
            or completed.get('repair_instruction') != refs[0]
            or completed.get('event_id') != OLD.name
            or completed.get('original_event') != ref(OLD / 'event.json')
            or completed.get('original_failure') != instruction['completion']
            or completed.get('registration') != dict(path=str((folder / 'registration-result.json').relative_to(ROOT)),
                sha256='cb78ba51c1e180e1789e6fa281c4d3392c0c405f6834fa99989ce5a41872c412')
            or completed.get('signed_side_effect_reconciliation') != dict(
                path=str((folder / 'signed-side-effect-reconciliation.json').relative_to(ROOT)),
                sha256='4811a2ccfb771ab3bf689c7dfa3ec997b7aa7beafeedaf3ae5a437656f206e00')):
        raise ValueError('unfinished_or_wrong_repair_cannot_retire')
    registration = json.loads(guard.checked(ROOT, completed['registration']))
    reconciliation = json.loads(guard.checked(ROOT, completed['signed_side_effect_reconciliation']))
    h, adapter, registry, _ = guard.qualified(ROOT)
    manifest = BASE / 'events' / OLD.name / 'repair-r1/qualification/manifest.json'
    signature = ROOT / '15_hub_acceptance/92bddebffac6ade5dab905b4c38c31717737d341f8053118e052247e18695bd2.f63ba6d41f0c4edcbdbb97c3af0f6c86.json'
    sig, event_raw = adapter._accepted(h, registry, ROOT, manifest, signature,
        '827b88e61a23dbf5e6aa173570d79785c91f09440c1c8055b41c330c75684dea')
    policy_ref = dict(path='11_packages/research_supply/economic-loop-c01-finite-governed-successor-09/policy.json',
        sha256='28fee3b13f25dffd039c37ae17c88254c133ca2ea0f4c4b472b6d1a1cda38103')
    manifest_body = json.loads(raw(manifest))
    intent = json.loads(guard.checked(ROOT, registration['intent']))
    bindings = manifest_body['qualification_bindings']
    qualification = json.loads(guard.checked(ROOT, intent['bindings']['qualification']))
    accepted = json.loads(guard.checked(ROOT, qualification['adapter_qualification']))
    expected_manifest = dict(path=str(manifest.relative_to(ROOT)),
        sha256='bd60e2689cd518e7bdede90df2ade91f261c387e259a99c1b9f73045a1cd99ee')
    if (registration.get('status') != 'REGISTERED_READ_BACK_NOT_ACCEPTANCE'
            or registration['policy'] != policy_ref or policy_ref not in before['eligible_predecessors']
            or reconciliation.get('schema_version') != 'signed_side_effect_reconciliation_v1'
            or reconciliation.get('manifest') != expected_manifest or ref(manifest) != expected_manifest
            or reconciliation.get('signature') != sig
            or reconciliation.get('registry_event_id') != json.loads(event_raw)['event_id']
            or reconciliation.get('native_exit_preserved') != 1
            or reconciliation.get('no_signing_or_refresh_retry') is not True
            or accepted.get('signature') != sig
            or json.loads(guard.checked(ROOT, accepted['registry_readback'])) != json.loads(event_raw)
            or qualification.get('policy_id') != 'economic-loop-c01-finite-governed-successor-09'
            or any(intent['bindings'][key] != bindings[key] or qualification[key] != bindings[key]
                for key in ('decision', 'receiving'))
            or hashlib.sha256(encoded(intent['policy'])).hexdigest() != policy_ref['sha256']
            or guard.checked(ROOT, registration['initial_material']) != encoded(intent['initial_material'])):
        raise ValueError('exact_registered_policy_missing')
    guard.checked(ROOT, registration['policy'])
    proof = dict(schema_version='completed_repair_active_retirement_v1',
        at=datetime.now(timezone.utc).isoformat(), instruction=refs[0],
        completion=ref(folder / 'completion.json'), registration=completed['registration'],
        reconciliation=ref(folder / 'signed-side-effect-reconciliation.json'),
        signature=sig, canonical_event=json.loads(event_raw),
        original_failure=instruction['completion'], original_config=instruction['original_config'],
        historical_bytes_preserved=True, current_policy=registration['policy'],
        native_exit_not_rewritten=True, signed_registered_side_effect_not_outer_exit_used=True,
        action='RETIRE_COMPLETED_INSTRUCTION_FROM_CURRENT_CONFIG_ONLY',
        acceptance=False, economic_evidence=False)
    destination = HERE / 'completed-repair-retirement.json'
    if destination.exists():
        proof['at'] = json.loads(raw(destination))['at']
    freeze(destination, proof)
    return proof


def main():
    if ref(ROOT / '09_configs/research_settlement_receiver.json')['sha256'] != CONFIG_PIN:
        raise ValueError('current_config_drift_before_prepare')
    if raw(ROOT / '09_configs/research_settlement_receiver.json') != raw(HERE / 'config-before.json'):
        raise ValueError('captured_current_config_identity')
    guard = module(HERE / 'operating_resource.py')
    relay = module(HERE / 'operating_entry.py').retained()[0]['R']
    event = relay.event(ROOT)
    if event['event_id'] != NEW:
        raise ValueError('new09_settlement_event_changed')
    freeze(HERE / 'settlement-event.json', event)
    retirement(guard)
    freeze(HERE / 'RECEIVED.txt', raw(BASE / 'resource-revision-r13/RECEIVED.txt'))
    freeze(HERE / 'OPERATING_PROFILE_SOP-2.15.md', raw(BASE / 'resource-revision-r13/OPERATING_PROFILE_SOP-2.15.md'))
    old_revision = json.loads(raw(STATE / 'resource-revisions/r13-20260930/revision.json'))
    history = old_revision['historical_debits']
    for phase, output in [('consumer-migration-r13', 'independent-consumer-review-r13'),
                          ('consumer-migration-r13-runtime', 'independent-runtime-review-r13')]:
        receipts = list((BASE / output / 'capture').glob('*/*/receipt.json'))
        if len(receipts) != 1:
            raise ValueError('single_r13_terminal_capture_required')
        history.append(dict(intent=ref(OLD / 'repairs' / phase / 'native-attempts/acceptor/launch-intent.json'),
                            receipt=ref(receipts[0])))
    if len(history) != 13:
        raise ValueError('exact_thirteen_prior_debits')
    template = json.loads(raw(BASE / 'resource-revision-r13/native-invocation.json'))
    template['purpose'] = 'R14 qualification and one original09 settlement governance/acceptance; no research allocation'
    freeze(HERE / 'native-invocation.json', template)
    candidate = json.loads(raw(HERE / 'config-before.json'))
    candidate['repair_instructions'] = []
    candidate['runner'] = ref(HERE / 'operating_entry.py')
    candidate['governance_invocation'] = ref(HERE / 'native-invocation.json')
    candidate['acceptor_invocation'] = ref(HERE / 'native-invocation.json')
    candidate['pinned_inputs'] += [ref(HERE / n) for n in
        ('operating_entry.py', 'operating_resource.py', 'completed-repair-retirement.json', 'native-invocation.json')]
    freeze(HERE / 'candidate-config-payload.json', candidate)
    at = datetime.now(timezone.utc)
    record = dict(at=at.isoformat(), expires_at=min(at + timedelta(hours=6),
        datetime.fromisoformat(candidate['expires_at'])).isoformat(), source=ref(HERE / 'RECEIVED.txt'),
        source_references=[ref(BASE / 'resource-revision-r13/RECEIVED.txt'),
            ref(STATE / 'resource-revisions/r13-20260930/revision.json'),
            ref(HERE / 'OPERATING_PROFILE_SOP-2.15.md')],
        original_config=ref(HERE / 'config-before.json'), event=ref(HERE / 'settlement-event.json'),
        historical_debits=history, limits=guard.LIMITS, purposes=guard.purpose_map(event),
        runtime_inputs=[ref(HERE / n) for n in ('operating_resource.py', 'operating_entry.py')]
            + [ref(ROOT / guard.RUNNER)], research_allocation=False,quantity_basis=guard.QUANTITY_BASIS)
    files = [ref(HERE / n) for n in ('operating_resource.py','operating_entry.py','prepare_operation.py',
        'test_operating_resource.py','record_tests.py','test-results.json','test_deployment.py',
        'deployment-test-results-r2.json','technical-review-r14.json','run_qualification.py','bind_and_deploy.py','request-qualification.txt',
        'RECEIVED.txt','OPERATING_PROFILE_SOP-2.15.md','config-before.json',
        'settlement-event.json','completed-repair-retirement.json','candidate-config-payload.json',
        'native-invocation.json')]
    files += [ref(ROOT / guard.RUNNER)]
    files += [row['terminal_reconciliation'] for row in history if 'terminal_reconciliation' in row]
    manifest = dict(schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/receiver-operation-r14',
        registry_role='CURRENT_FROZEN_DELIVERY',status='CURRENT_FROZEN',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909', builder='OpenAI Codex',
        scope='receiver-operation-r14: completed-repair active retirement and bounded original09 receiving',
        receiver_operating_resource=record, receiver_operating_config=candidate,
        numerical_caps_selected_by='Builder engineering HOW under existing explicit continuous delegation; not Owner numeric quotation',
        original_calls_not_refunded=True, economic_allocation_granted=False,
        original_runner_permission_signature_and_F_register_gates_unchanged=True,
        acceptance=False, production_adoption=False, files=files)
    freeze(HERE / 'review-r14/manifest.json', manifest)
    revision = dict(schema_version='receiver_operating_resource_revision_v1',
        manifest=ref(HERE / 'review-r14/manifest.json'), **record)
    revision_path = ROOT / guard.REVISION
    freeze(revision_path, revision)
    candidate['operating_resource_revision'] = ref(revision_path)
    freeze(HERE / 'candidate-config.json', candidate)
    print(json.dumps(dict(manifest=ref(HERE / 'review-r14/manifest.json'),
        revision=ref(revision_path), candidate_config=ref(HERE / 'candidate-config.json'),
        economic_dispatch=False, old_history_untouched=True)))


if __name__ == '__main__':
    main()
