"""Unspent-review revision, retaining all 65 historical debits unchanged."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import types

ROOT = Path('/opt/quant-fabric')
BASE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34'
HERE = Path(__file__).resolve().parent
EXPECTED = BASE / 'grammar-propagation-r4/closure-r14'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state/scoped-reviews-closure-r14'
RESOURCE = CONTROL / 'resource-v2.json'
PREPARED_V1 = CONTROL / 'resource-v1.json'
PREPARED_V1_SHA = 'f8f1b8e4b6a9c6e407865c7824c2d5bcf3ec4717cea60fc956a382c0e523dcd0'
OLD = HERE.parent / 'closure-r13'
OLD_DRIVER = OLD / 'scoped_review_r13.py'
OLD_DRIVER_SHA = 'f3ccf534c8a2144edaf0833a141876b6be6eb0581153b342175e1884df7988bf'
OLD_RESOURCE_SHA = 'bea2af4a4e348a8099a78e5f9b4a1c52e65fda25f34df04464711fa975a1a63e'
OLD_H65_SHA = 'e0c967841dae194ef5041392ea10fb79666f930a73a24bf41ae9a542d2c008d1'
LIMITS = dict(historical_debits=65, additional_calls=1, global_total=66,
              parallel=1, paid_retries=0, max_turns=32, run_seconds=240, timeout=270)
PHASES = ('qualification',)
MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'


def require(ok, reason):
    if not ok:
        raise ValueError('closure_r14:' + reason)


def module(path, pin):
    require(path.resolve() == path and path.is_relative_to(ROOT / '04_reports'), 'physical_module')
    with path.open('rb') as stream:
        raw = stream.read(2097153)
    require(len(raw) <= 2097152 and hashlib.sha256(raw).hexdigest() == pin, 'module_pin')
    value = types.ModuleType('_phase_legal_' + path.stem)
    value.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def helpers():
    require(HERE == EXPECTED and HERE.resolve() == HERE, 'Hub_namespace')
    return module(OLD_DRIVER, OLD_DRIVER_SHA).helpers()


def purpose(phase):
    require(phase in PHASES, 'single_review_scope')
    return dict(run_id='closure-r14-phase-legal-review',
                target_path=str((HERE / 'qualification/manifest.json').relative_to(ROOT)),
                request_path=str((HERE / 'request.txt').relative_to(ROOT)))


def intent(phase):
    return CONTROL / purpose(phase)['run_id'] / 'native-attempts/acceptor/launch-intent.json'


def history_check(g, old, value, allow_new):
    refs = value['historical_intents']
    require(len(refs) == len({x['path'] for x in refs}) == 65, 'exact_65_history')
    inventory = old.inventory(ROOT)
    for ref in refs:
        require(g.reference(ROOT, ROOT / ref['path']) == ref, 'historical_bytes_changed')
        require(ref['path'] in inventory and g.decode(g.checked(ROOT, ref)) == inventory[ref['path']],
                'historical_debit_identity')
    extra = set(inventory) - {x['path'] for x in refs}
    permitted = {str(intent('qualification').relative_to(ROOT))} if allow_new else set()
    require(extra <= permitted and len(inventory) <= 66, 'new_global_debits_or_competing_review')
    require(g.reference(ROOT, OLD / 'scoped_review_r13.py')['sha256'] == OLD_DRIVER_SHA,
            'original_driver_preserved')
    for ref in value['historical_qualification'].values():
        g.checked(ROOT, ref)


def anchored_history(g, value):
    history = value['historical_qualification']
    require(history['resource']['sha256'] == OLD_RESOURCE_SHA
            and history['intent']['sha256'] == OLD_H65_SHA, 'original_65_anchor_pins')
    original = g.decode(g.checked(ROOT, history['resource']))
    debit = g.decode(g.checked(ROOT, history['intent']))
    require(value['historical_intents'] == sorted([*original['historical_intents'], history['intent']],
                                                key=lambda ref: ref['path']),
            'original_64_plus_exact_H65_not_resnapshot')
    require(debit['authorization_ref'] == 'manifest-sha256:' + history['manifest']['sha256']
            and debit['resource_revision'] == history['resource']
            and debit['unit'] == 'qf-native-closure-r13-corrective-qualification'
            and debit['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', 'original_H65_scope')
    for ref in value['historical_intents']:
        g.checked(ROOT, ref)


def preintent(g, phase, folder, request, invocation):
    report_native = HERE / 'native'
    purpose_root = CONTROL / purpose(phase)['run_id']
    directories = ((report_native, {'qualification'}), (folder, {'request.txt', 'invocation.json'}),
                   (purpose_root, {'native-attempts'}), (purpose_root / 'native-attempts', {'acceptor'}),
                   (intent(phase).parent, {'invocation.json'}))
    require(not intent(phase).exists(), 'no_prior_debit')
    for path, allowed in directories:
        require(path.resolve() == path, 'preintent_physical_directory')
        if os.path.lexists(path):
            require(path.is_dir() and {child.name for child in path.iterdir()} <= allowed,
                    'dirty_preintent_directory')
    files = ((folder / 'request.txt', request), (folder / 'invocation.json', g.encoded(invocation)),
             (intent(phase).parent / 'invocation.json', g.encoded(invocation)))
    for path, expected in files:
        if os.path.lexists(path):
            require(g.raw(path) == expected, 'preintent_existing_bytes')
    for path, _ in directories:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    for path, expected in files:
        g.freeze(path, expected)


def prepare():
    g, r, _, old = helpers()
    lock = CONTROL.parent / '.native-call-reservations.lock'
    require(lock.is_file(), 'original_reservation_fence')
    with r.locked(lock):
        require(not RESOURCE.exists(), 'new_revision_once')
        inventory = old.inventory(ROOT)
        require(len(inventory) == 65, 'old_65_charges_retained')
        original = g.decode(g.raw(OLD / 'resource-readback-v2.json'))
        original_ref = g.reference(ROOT, ROOT / '09_configs/research_settlement_receiver_state/scoped-reviews-closure-r13/resource-v2.json')
        require(original_ref['sha256'] == OLD_RESOURCE_SHA
                and original == g.decode(g.checked(ROOT, original_ref)) and original['limits']['global_total'] == 65,
                'old_resource_not_refilled')
        current_source = g.reference(ROOT, HERE / 'OWNER_RECEIVED.txt')
        sop = g.reference(ROOT, HERE / 'OPERATING_PROFILE_SOP-2.16.md')
        require(sop['sha256'] == 'f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e',
                'current_SOP_identity')
        require('不复活已耗65次旧票' in g.checked(ROOT, current_source).decode('utf-8'),
                'current_delegation_source')
        prepared_ref = g.reference(ROOT, PREPARED_V1)
        require(prepared_ref['sha256'] == PREPARED_V1_SHA and not intent('qualification').exists(),
                'exact_unspent_prepared_v1')
        prepared = g.decode(g.checked(ROOT, prepared_ref))
        anchored_history(g, prepared)
        created = datetime.fromisoformat(prepared['created_at'])
        expires = datetime.fromisoformat(prepared['expires_at'])
        require(datetime.now(timezone.utc) < expires and prepared['limits'] == LIMITS,
                'same_unspent_window_not_extended')
        h65 = CONTROL.parent / 'scoped-reviews-closure-r13/closure-r13-corrective-qualification/native-attempts/acceptor/launch-intent.json'
        history = dict(manifest=g.reference(ROOT, OLD / 'qualification-r2/manifest.json'),
                       resource=original_ref, intent=g.reference(ROOT, h65),
                       capture=g.reference(ROOT, OLD / 'native/qualification/capture-proof.json'),
                       outcome=g.reference(ROOT, OLD / 'native/qualification/outcome.json'))
        value = dict(schema_version='same_mission_phase_legal_review_resource_v1', mission=MISSION,
                     created_at=created.isoformat(), expires_at=expires.isoformat(),
                     owner_source=current_source, sop_source=sop, limits=LIMITS,
                     historical_intents=prepared['historical_intents'],
                     historical_qualification=history, recovery_contract=original['recovery_contract'],
                     prior_prepared_resource=original_ref, purposes={'qualification': purpose('qualification')},
                     driver=g.reference(ROOT, Path(__file__).resolve()),
                     quantity_basis='ONE_NARROW_NEW_REVIEW_UNDER_CURRENT_CONTINUING_DELEGATION_NOT_RETRY_OF_H65',
                     native_sandbox_unchanged=True, historical_charges_retained=True,
                     old_runtime_authorization_retired=True, no_runtime_purpose=True,
                     automatic_retry=False, economic_allocation=False, refund=False, refill=False,
                     cash_billing_unobserved=True)
        value['superseded_unspent_resource'] = prepared_ref
        value['revision_reason'] = 'PRELAUNCH_IDENTITY_AND_PREINTENT_FIXES_NO_NEW_CALL_OR_EXPIRY'
        require(value['owner_source'] == prepared['owner_source'] and value['sop_source'] == prepared['sop_source']
                and value['historical_qualification'] == prepared['historical_qualification'], 'same_unspent_scope')
        history_check(g, old, value, False)
        CONTROL.mkdir(mode=0o700, exist_ok=True)
        require(CONTROL.stat().st_mode & 0o777 == 0o700, 'protected_new_control')
        g.freeze(RESOURCE, value)
        g.freeze(HERE / 'resource-readback-v2.json', value)
        print(json.dumps(dict(resource=g.reference(ROOT, RESOURCE), paid_calls=0, limits=LIMITS)))


def validate(phase, observe=False):
    g, r, runner, old = helpers()
    value = g.decode(g.raw(RESOURCE))
    require(value['schema_version'] == 'same_mission_phase_legal_review_resource_v1'
            and value['mission'] == MISSION and value['limits'] == LIMITS
            and all(type(value['limits'][key]) is int for key in LIMITS)
            and value['driver'] == g.reference(ROOT, Path(__file__).resolve())
            and value['purposes'] == {'qualification': purpose('qualification')}
            and value['native_sandbox_unchanged'] is True
            and value['historical_charges_retained'] is True
            and all(value[key] is False for key in ('automatic_retry', 'economic_allocation', 'refund', 'refill')),
            'new_bounded_revision')
    for key in ('owner_source', 'sop_source', 'prior_prepared_resource'):
        g.checked(ROOT, value[key])
    prepared_ref = value['superseded_unspent_resource']
    require(prepared_ref == dict(path=str(PREPARED_V1.relative_to(ROOT)), sha256=PREPARED_V1_SHA),
            'unspent_revision_identity')
    prepared = g.decode(g.checked(ROOT, prepared_ref))
    require(all(value[key] == prepared[key] for key in ('created_at', 'expires_at', 'limits',
            'owner_source', 'sop_source', 'historical_intents', 'historical_qualification', 'purposes')),
            'unspent_revision_no_scope_or_budget_extension')
    anchored_history(g, value)
    created, expires = map(datetime.fromisoformat, (value['created_at'], value['expires_at']))
    now = datetime.now(timezone.utc)
    require(created.tzinfo is not None and expires.tzinfo is not None
            and created <= now and created < expires <= created + timedelta(hours=4)
            and (observe or now < expires), 'new_window_not_old_ticket_extension')
    history_check(g, old, value, observe or intent(phase).exists())
    target = g.reference(ROOT, ROOT / purpose(phase)['target_path'])
    manifest = g.decode(g.checked(ROOT, target))
    candidate = g.reference(ROOT, HERE.parent / 'receiver-terminal-r14/retire_epoch_r14.py')
    require(manifest['registry_role'] == 'CURRENT_FROZEN_DELIVERY'
            and manifest['scope'] == 'EXACT_POST_REGISTRATION_TERMINAL_ONLY'
            and manifest['scoped_review_resource'] == value
            and manifest['scoped_review_resource_reference'] == g.reference(ROOT, RESOURCE)
            and manifest['historical_qualification'] == value['historical_qualification']
            and manifest['candidate_sources'] == {'receiver_terminal_r14': candidate}
            and manifest['source24_changed'] is False and manifest['no_runtime_authority'] is True,
            'exact_phase_legal_frozen_target')
    scope = manifest['receiver_terminal_r14']
    old_scope = g.decode(g.checked(ROOT, value['historical_qualification']['manifest']))['receiver_terminal_r13']
    unchanged = set(old_scope) - {'schema_version', 'candidate', 'qualified_resource_revision', 'qualified_native_intent'}
    require(all(scope[key] == old_scope[key] for key in unchanged)
            and scope['schema_version'] == 'receiver_terminal_r14_v1' and scope['candidate'] == candidate
            and scope['qualified_resource_revision'] == g.reference(ROOT, RESOURCE)
            and scope['qualified_native_intent'] == dict(path=str(intent(phase).relative_to(ROOT)),
                unit='qf-native-' + purpose(phase)['run_id'])
            and scope['historical_qualification'] == value['historical_qualification'], 'exact_candidate_scope')
    rows = manifest['files']
    require(0 < len(rows) <= 96 and len({x['path'] for x in rows}) == len(rows), 'bounded_files')
    for row in rows:
        ref = {key: row[key] for key in ('path', 'sha256')}
        require(type(row['bytes']) is int and len(g.checked(ROOT, ref)) == row['bytes'], 'manifest_file_identity')
        path = ROOT / row['path']
        require(not path.is_relative_to(HERE / 'native') and not path.is_relative_to(HERE / 'qualification/accepted')
                and not path.is_relative_to(intent(phase).parent), 'no_own_future_proof_prereview')
    request = g.reference(ROOT, HERE / 'request.txt')
    for ref in (request, value['driver'], candidate, g.reference(ROOT, HERE / 'consume_review_r14.py')):
        require(any({key: row[key] for key in ('path', 'sha256')} == ref for row in rows), 'manifest_input_bound')
    stat = os.statvfs(ROOT)
    require(stat.f_bavail * stat.f_frsize >= 4294967296, 'recovery_floor')
    if intent(phase).exists():
        debit = g.decode(g.raw(intent(phase)))
        require(set(debit) == {'at', 'unit', 'authorization_ref', 'status', 'resource_revision'}
                and debit['unit'] == 'qf-native-' + purpose(phase)['run_id']
                and debit['authorization_ref'] == 'manifest-sha256:' + target['sha256']
                and debit['resource_revision'] == g.reference(ROOT, RESOURCE)
                and debit['status'] == 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'
                and created <= datetime.fromisoformat(debit['at']) < expires,
                'new_debit_payload_binding')
    return g, r, runner, value, target, request


def run(phase, observe=False):
    g, r, runner, resource, target, request_ref = validate(phase, observe)
    folder = HERE / 'native' / phase
    template = g.decode(g.checked(ROOT, g.NATIVE_TEMPLATE))['args'].copy()
    for flag, number in (('--max-turns', '32'), ('--run-budget', '240'), ('--timeout', '270')):
        require(template.count(flag) == 1, 'original_native_option')
        template[template.index(flag) + 1] = number
    request = g.checked(ROOT, request_ref)
    args, unit = runner.inline_arguments(ROOT, folder, template, request.decode('utf-8'),
                                       'manifest-sha256:' + target['sha256'], purpose(phase)['run_id'], 32)
    invocation = dict(args=args, template=g.NATIVE_TEMPLATE, request_sha256=r.sha(request),
                      automatic_from_settlement=False)
    if not observe:
        with r.locked(CONTROL.parent / '.native-call-reservations.lock'):
            *_, current_resource, current_target, current_request = validate(phase)
            require((current_resource, current_target, current_request) == (resource, target, request_ref), 'fenced_identity')
            require(not intent(phase).exists(), 'no_paid_retry')
            g.quiet({'purposes': {'acceptor': {'wrapper_unit': unit + '.service'}}}, 'acceptor')
            preintent(g, phase, folder, request, invocation)
            g.freeze(intent(phase), dict(at=r.now(), unit=unit, authorization_ref='manifest-sha256:' + target['sha256'],
                                        status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                                        resource_revision=g.reference(ROOT, RESOURCE)))
            submitted = subprocess.run(args, capture_output=True, text=True, timeout=20)
            g.freeze(folder / 'submission.json', dict(exit_code=submitted.returncode,
                     stdout=submitted.stdout[-4000:], stderr=submitted.stderr[-4000:]))
            require(submitted.returncode == 0, 'submission_failure_preserved_no_retry')
    else:
        require(intent(phase).exists() and g.decode(g.raw(folder / 'invocation.json')) == invocation,
                'observe_exact_existing_invocation')
    deadline = time.monotonic() + 300
    while not list((folder / 'capture').glob('*/*/receipt.json')):
        require(time.monotonic() < deadline, 'pending_observe_only_no_paid_retry')
        state = subprocess.run(['systemctl', 'is-active', unit + '.service'], capture_output=True, text=True, timeout=8)
        require(state.stdout.strip() in {'active', 'activating', 'deactivating'}, 'native_ended_without_capture')
        time.sleep(3)
    receipt, result, proof = runner.inline_capture(ROOT, folder, invocation)
    g.freeze(folder / 'capture-proof.json', proof)
    outcome = dict(status='NATIVE_SUCCESS_NOT_ACCEPTANCE' if proof['native_success'] else 'NATIVE_FAILURE_PRESERVED',
                   receipt=g.reference(ROOT, receipt), independent_text=result['text'] if result else None,
                   signature_checked=False, automatic_retry=False, registration=False)
    g.freeze(folder / 'outcome.json', outcome)
    print(json.dumps(outcome, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'validate', 'run', 'observe'))
    parser.add_argument('--phase', choices=PHASES, default='qualification')
    args = parser.parse_args()
    if args.mode == 'prepare':
        prepare()
    elif args.mode == 'validate':
        *_, resource, target, request = validate(args.phase)
        print(json.dumps(dict(valid=True, target=target, paid_calls=0)))
    else:
        run(args.phase, args.mode == 'observe')
