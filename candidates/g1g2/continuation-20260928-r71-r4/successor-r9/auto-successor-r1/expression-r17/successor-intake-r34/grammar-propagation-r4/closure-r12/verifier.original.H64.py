"""Deterministic, read-only qualification verification for
closure-r12/qualification/manifest.json (native manifest-sha256 only).

Not a library, not a product tool: it is the independent reviewer's own probe.
Every check is a byte hash, exact set, exact path or exact binding.  It never
writes outside its own output file and never mutates a production artifact.
"""
import hashlib
import json
import os
import stat
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
R4 = (ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/'
      'r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/'
      'grammar-propagation-r4')
REVIEW = R4 / 'closure-r12'
TARGET = REVIEW / 'qualification/manifest.json'
TARGET_SHA = '8c8daee2c5346ca30c05642e570ee01088bd4d1af0923edfae5e632240fc11b8'
RESOURCE = ROOT / '09_configs/research_settlement_receiver_state/scoped-reviews-closure-r12/resource-v1.json'
RESOURCE_SHA = '01a9e6fe070e55f31634c76f60cf8cc0538cc9cb8ee32015c762f830628df807'
DRIVER = REVIEW / 'scoped_review_r12.py'
DRIVER_SHA = '64276f209258755300585547921e9e7effc640ec93ae34bd6d78c1364178bfa4'
CUSTODY = REVIEW / 'original-63-custody.fenced.actual.json'
CUSTODY_SHA = '6d1a81d8b8a620fde2d10f9d51d27f7318530d4e7f866a8c73490a49c8f6f65f'
HISTORY60 = REVIEW / 'r7-history-60.actual.json'
HISTORY60_SHA = '394b576604d7b98307fd282f3241c363059a802bde3f9782d40c6a45729a1132'
HELPER = R4 / 'registration-recovery-r10/candidate/recover_registered_custody_r10.py'
HELPER_SHA = 'cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4'
GUARD_MODULE = R4.parent / 'bounded_receiver_resource34_r2.py'
GUARD_MODULE_SHA = '84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee'
CANDIDATE = R4 / 'receiver-terminal-r12/retire_epoch_r12.py'
CANDIDATE_SHA = 'c2161de62ecabe8a142bd5b6abe0b3805d135f21434af01b469ad3c908cfb45b'
EVENT = 'a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state' / EVENT
ACTIVE = ROOT / '09_configs/research_settlement_receiver.json'
LIVE = ROOT / '09_configs/research_programs_v1.json'
AFTER_REGISTRY = '6837422a22f3ba437bf7f9bdd7da902794841496a8500f7d03922b6283b725bf'
BEFORE_REGISTRY = '73a0e4ab021738835c11ae34bffcd4cd729fd2e93cb5cead110e4862fd233ad4'
CONFIG_SHA = 'ed3b86024504af8c9a1d19a53b962ee5919f4fca33ff7a427af0cc462d6b0919'
UNKNOWN = {'path': '09_configs/research_settlement_receiver_state/' + EVENT
           + '/observation-1790863049025428275.json',
           'sha256': '818733244dc5106818fde794d36970a7ceebf379d49095615d06d4a838bea1f7'}
PRIOR = ROOT / '09_configs/research_settlement_receiver_state/resource-revisions/successor11-terminal-r7-20261001/revision.json'
PRIOR_SHA = 'ffe152ce203c9dc56c977b8a9bbf1f0c19cc7d7d45bc5f4c583290e0fc31ce8d'
LIMITS = {'historical_debits': 63, 'additional_calls': 2, 'global_total': 65,
          'parallel': 1, 'paid_retries': 0, 'max_turns': 24, 'run_seconds': 240,
          'timeout': 270}
PHASES = ('qualification', 'runtime')
LOCKS = ('/run/lock/quant-fabric-research-observer.lock',
         '14_ledgers/.research_development_supply.lock',
         '14_ledgers/.research_program_admission.lock',
         '09_configs/research_settlement_receiver_state/.lock',
         '09_configs/research_settlement_receiver_state/.native-call-reservations.lock')

checks = []


def rec(check_id, ok, detail, severity='P0'):
    checks.append({'id': check_id, 'ok': bool(ok),
                   'severity_if_failed': severity, 'detail': detail})
    return bool(ok)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load(path):
    return json.loads(phys(path).read_text(encoding='utf-8'))


def phys(rel):
    rel = Path(rel)
    if rel.is_absolute():
        candidate = rel
        assert candidate.is_relative_to(ROOT), 'escape'
    else:
        candidate = ROOT / rel
    return candidate


def ref_ok(ref):
    path = phys(ref['path'])
    return path.is_file() and sha(path) == ref['sha256']


def walk_refs(value, out):
    if isinstance(value, dict):
        if set(value) == {'path', 'sha256'}:
            out.append((value['path'], value['sha256']))
        for item in value.values():
            walk_refs(item, out)
    elif isinstance(value, list):
        for item in value:
            walk_refs(item, out)


def module(path, pin, name):
    body = Path(path).read_bytes()
    assert hashlib.sha256(body).hexdigest() == pin, 'module_pin:' + str(path)
    value = types.ModuleType(name)
    value.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


manifest = load(TARGET)

# ---------------------------------------------------------------- target hash
rec('T1.native_manifest_sha256_is_the_only_target',
    sha(TARGET) == TARGET_SHA,
    'sha256(qualification/manifest.json)=%s' % sha(TARGET))

# ---------------------------------------------------------------- manifest files
rows = manifest['files']
rec('T2.manifest_files_all_exact',
    len(rows) == 17 and all(
        phys(r['path']).is_file() and sha(phys(r['path'])) == r['sha256']
        and r['bytes'] == phys(r['path']).stat().st_size for r in rows),
    '%d declared files, all byte-exact' % len(rows))

# ---------------------------------------------------------------- every ref
refs = []
walk_refs(manifest, refs)
bad_refs = [(p, h) for p, h in refs if not (phys(p).is_file() and sha(phys(p)) == h)]
entrypoints = manifest['consumer_owner_scope']['entrypoints']
bad_ep = [p for p, h in entrypoints.items() if not (phys(p).is_file() and sha(phys(p)) == h)]
rec('T3.every_reference_resolves_exactly',
    not bad_refs and not bad_ep,
    '%d structured refs + %d entrypoint pins, 0 mismatched' % (len(refs), len(entrypoints)))

# ---------------------------------------------------------------- declared scope
rec('T4.declared_scope_is_receiver_closeout_only',
    manifest['scope'] == 'EXACT_POST_REGISTRATION_TERMINAL_ONLY'
    and manifest['applicability'].startswith('THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT')
    and manifest['registry_role'] == 'CURRENT_FROZEN_DELIVERY'
    and manifest['current_deployment_state'] == 'CANDIDATE_NOT_DEPLOYED'
    and manifest['source24_changed'] is False,
    'scope=%s' % manifest['scope'])

rec('T5.no_economic_or_allocation_authority',
    manifest['database_restore'] is False and manifest['economic_dispatch'] is False
    and manifest['economic_evidence'] is False and manifest['new_research_allocation'] is False
    and manifest['no_authority_for_new_events'] is True
    and manifest['old_unknown_and_all_consumption_retained'] is True
    and manifest['independent_acceptance_required'] is True,
    'all economic/allocation flags closed')

# ---------------------------------------------------------------- resource
resource = load(RESOURCE)
rec('R1.scoped_resource_exact_and_bound',
    sha(RESOURCE) == RESOURCE_SHA
    and manifest['scoped_review_resource'] == resource
    and manifest['scoped_review_resource_reference'] == {'path': str(RESOURCE.relative_to(ROOT)),
                                                         'sha256': RESOURCE_SHA},
    'resource-v1.json bound by content and reference')

rec('R2.limits_63_plus_2_parallel1_paid_retries0',
    resource['limits'] == LIMITS,
    json.dumps(resource['limits'], sort_keys=True))

rec('R3.finite_window_and_no_retry_no_refund',
    datetime.fromisoformat(resource['created_at']) < datetime.fromisoformat(resource['expires_at'])
    and datetime.now(timezone.utc) < datetime.fromisoformat(resource['expires_at'])
    and all(resource[k] is False for k in ('automatic_retry', 'economic_allocation',
                                          'refund', 'refill'))
    and resource['historical_charges_retained'] is True
    and resource['native_sandbox_unchanged'] is True,
    'created=%s expires=%s now_utc=%s' % (resource['created_at'], resource['expires_at'],
                                          datetime.now(timezone.utc).isoformat()))

rec('R4.purposes_and_driver_pins',
    resource['purposes'] == {p: dict(run_id='closure-r12-' + p + '-qual',
                                     target_path=str(REVIEW / p / 'manifest.json'),
                                     request_path=str(REVIEW / (p + '-request.txt')))
                             for p in PHASES}
    and resource['runtime'] == {'path': str(DRIVER.relative_to(ROOT)), 'sha256': DRIVER_SHA}
    and sha(DRIVER) == DRIVER_SHA,
    'two distinct purposes; driver pinned')

# ---------------------------------------------------------------- original 63
prior = load(PRIOR)
history60 = load(HISTORY60)
custody = load(CUSTODY)
expected = {}
for ref in history60:
    expected[ref['path']] = ref
purpose_intents = []
for name, value in prior['purposes'].items():
    control = phys(value['control'])
    path = control / 'native-attempts' / value['role'] / 'launch-intent.json'
    ref = {'path': str(path.relative_to(ROOT)), 'sha256': sha(path)}
    purpose_intents.append(ref)
    expected[ref['path']] = ref

rec('O1.history60_and_three_purpose_intents_are_exact_63',
    sha(HISTORY60) == HISTORY60_SHA and len(history60) == 60
    and len(purpose_intents) == 3 and len(expected) == 63
    and all(ref_ok(ref) for ref in expected.values()),
    '60 retained history refs + 3 purpose debits == 63 unique exact intents')

rec('O2.original_resource_revision_preserved',
    sha(PRIOR) == PRIOR_SHA and prior['limits']['global_total'] == 63
    and manifest['receiver_terminal_r12']['qualified_resource_revision']
    == {'path': str(RESOURCE.relative_to(ROOT)), 'sha256': RESOURCE_SHA}
    and manifest['scoped_review_resource']['prior_prepared_resource']
    == {'path': str(PRIOR.relative_to(ROOT)), 'sha256': PRIOR_SHA},
    'prior spent cap 63 retained; prior revision byte-identical')

proof = custody['original_proof']
imm = proof['immutable_proof']
rec('O3.five_fences_and_fenced_custody_proof',
    sha(CUSTODY) == CUSTODY_SHA
    and custody['schema_version'] == 'original_registration_fenced_custody_v1'
    and custody['all_five_original_fences_held'] is True
    and custody['original_helper'] == {'path': str(HELPER.relative_to(ROOT)), 'sha256': HELPER_SHA}
    and custody['paid_calls'] == 0 and custody['production_writes'] is False
    and custody['signing'] is False
    and proof['status'] == 'ORIGINAL_REGISTRATION_PROVEN_RECEIVER_INTEGRATION_UNQUALIFIED'
    and proof['live_receiver_completion_written'] is False
    and proof['registration_calls'] == proof['paid_calls'] == 0
    and proof['registry_transition']['after_sha256'] == AFTER_REGISTRY
    and sha(LIVE) == AFTER_REGISTRY,
    'all five original fences held; F12 registration proven; live registry still F-after')

custody_intents = proof['retained_native_intents']
rec('O4.custody_63_intent_set_identity',
    len(custody_intents) == 63 and len({i['path'] for i in custody_intents}) == 63
    and [i for i in custody_intents] == [expected[p] for p in sorted(expected)]
    and all(ref_ok(i) for i in custody_intents),
    'custody retained_native_intents == sorted original 63 == current bytes')

immutable_bad = [i['path'] for i in imm if i['semantics'] == 'IMMUTABLE_EXACT'
                 and not (phys(i['path']).is_file() and sha(phys(i['path'])) == i['sha256'])]
live_rows = [i for i in imm if i['semantics'] == 'HISTORICAL_F_REGISTRATION_PREIMAGE']
rec('O5.immutable_proof_set_exact',
    len(imm) == 54 and not immutable_bad
    and len({i['path'] for i in imm}) == 54
    and len(live_rows) == 1
    and live_rows[0]['path'] == '09_configs/research_programs_v1.json'
    and live_rows[0]['sha256'] == BEFORE_REGISTRY
    and ref_ok(live_rows[0]['immutable_snapshot'])
    and sha(LIVE) == AFTER_REGISTRY,
    '%d immutable refs verified; live registry kept as historical F preimage' % len(imm))

rec('O6.old_unknown_left_in_place',
    phys(UNKNOWN['path']).parent == CONTROL
    and sha(phys(UNKNOWN['path'])) == UNKNOWN['sha256']
    and manifest['receiver_terminal_r12'].get('_unknown') is None,
    'old UNKNOWN observation-%s untouched at original address' % UNKNOWN['sha256'][:8])

# ---------------------------------------------------------------- event identity
scope = manifest['receiver_terminal_r12']
rec('E1.one_exact_exhausted_r7_event',
    scope['event_id'] == EVENT
    and scope['action'] == 'RETIRE_EXHAUSTED_EXACT_EPOCH'
    and scope['max_events'] == 4 and scope['native_intents'] == 63
    and scope['paid_calls'] == 0 and scope['database_restore'] is False
    and scope['expected_registry_sha256'] == AFTER_REGISTRY,
    'single R7 terminal epoch, max_events=4, paid_calls=0')

active = load(ACTIVE)
rec('E2.owned_config_is_exactly_one_exhausted_enabled_receiver',
    sha(ACTIVE) == CONFIG_SHA and scope['expected_config_sha256'] == CONFIG_SHA
    and sha(CONTROL / 'config.json') == CONFIG_SHA
    and active['enabled'] is True and active['max_events'] == 4
    and active['include_registered_descendants'] is False
    and active['receiving_epoch']['epoch_id'] == 'successor11-terminal-r7-20261001'
    and active['operating_resource_guard']['sha256']
    == '2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3',
    'enabled=true/max_events=4/descendants=false; guard unchanged (2c11c792...)')

reg_ref = scope['original_registration']
publication = phys('11_packages/research_supply/economic-loop-c01-finite-governed-successor-12/publication.json')
rec('E3.original_F12_registration_and_readback_preserved',
    ref_ok(reg_ref) and load(reg_ref['path'])['status'] == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE'
    and load(reg_ref['path'])['acceptance'] is False
    and publication.is_file() and load(publication) == load(reg_ref['path'])
    and sha(publication) == sha(phys(reg_ref['path'])),
    'F12 registered-receipt == original F publication, unchanged')

rec('E4.original_engineering_and_child_manifests_bound',
    ref_ok(scope['original_engineering_manifest']) and ref_ok(scope['original_child_manifest'])
    and scope['original_engineering_manifest']['sha256']
    == '8fe5e454a36ffc50910c92951ef0d2f21fc5a6f69236d37285b6de8a259bf94b'
    and scope['original_child_manifest']['sha256']
    == '8f85c95fd17c0a0c1e3ef4ffb3b5a56a104b7d794d296e69e0ae0475f93b7f1b',
    'R7 freeze package and child qualification manifest unchanged')

helper = load(HELPER) if False else None
helper_module = module(HELPER, HELPER_SHA, '_review_helper')
rec('E5.original_H63_signature_and_registry_event_bound',
    sha(ROOT / helper_module.SIGNATURE) == helper_module.SIGNATURE_PIN
    and scope['original_engineering_manifest']
    == {'path': str(helper_module.FREEZE / 'manifest.json'),
        'sha256': helper_module.ENGINEERING_PIN}
    and scope['original_child_manifest']
    == {'path': str(helper_module.REPORT / 'qualification/manifest.json'),
        'sha256': helper_module.CHILD_PIN},
    'H63 signature %s unchanged; ACCEPTED_EVENT %s'
    % (helper_module.SIGNATURE_PIN[:12], helper_module.ACCEPTED_EVENT[:12]))

# ---------------------------------------------------------------- no rewrite
rec('N1.no_original_registration_or_history_rewrite',
    not (CONTROL / 'registration-result.json').exists()
    and not (CONTROL / 'completion.json').exists()
    and not (R4 / 'receiver-terminal-r12/retirement-intent.json').exists()
    and not (R4 / 'receiver-terminal-r12/retirement-receipt.json').exists()
    and not (R4 / 'receiver-terminal-r12/rollback-receipt.json').exists()
    and load(CONTROL / 'registration-intent.json')['event_id'] == EVENT
    and sha(ROOT / '11_packages/research_supply/economic-loop-c01-finite-governed-successor-11/policy.json')
    == '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863',
    'candidate has written nothing; predecessor-11 policy and F history intact')

# ---------------------------------------------------------------- H64 identity
guard = module(GUARD_MODULE, GUARD_MODULE_SHA, '_review_guard')
oldguard = guard.module(ROOT, dict(path=str(guard.ORIGINAL_GUARD), sha256=guard.ORIGINAL_GUARD_SHA))
inventory = oldguard.inventory(ROOT) if callable(getattr(oldguard, 'inventory', None)) else oldguard.inventory
inventory = dict(inventory)
qual_path = scope['qualified_native_intent']['path']
runtime_path = scope['optional_runtime_intent']['path']
qual_intent = load(phys(qual_path))
extra = set(inventory) - set(expected)

rec('H64.inventory_is_exactly_64_and_not_disguised_as_63',
    len(expected) == 63 and len(inventory) == 64 and extra == {qual_path}
    and set(expected) <= set(inventory)
    and resource['limits']['historical_debits'] == 63
    and resource['limits']['additional_calls'] == 2
    and resource['limits']['global_total'] == 65
    and proof['retained_native_intents'] == [expected[p] for p in sorted(expected)],
    'live inventory=64 (63 historical + H64); declared history stays exactly 63')

rec('H64b.h64_intent_exact_identity',
    qual_intent == {'at': qual_intent['at'],
                    'authorization_ref': 'manifest-sha256:' + TARGET_SHA,
                    'resource_revision': {'path': str(RESOURCE.relative_to(ROOT)),
                                          'sha256': RESOURCE_SHA},
                    'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                    'unit': 'qf-native-' + resource['purposes']['qualification']['run_id']}
    and set(qual_intent) == {'at', 'authorization_ref', 'resource_revision', 'status', 'unit'}
    and inventory[qual_path] == {'path': qual_path, 'sha256': sha(phys(qual_path))},
    'H64 bound to manifest-sha256:%s, resource revision and unit' % TARGET_SHA[:12])

rec('H65.distinct_runtime_manifest_identity_declared',
    runtime_path != qual_path
    and scope['qualified_native_intent']['unit'] == 'qf-native-closure-r12-qualification-qual'
    and scope['optional_runtime_intent']['unit'] == 'qf-native-closure-r12-runtime-qual'
    and resource['purposes']['runtime']['target_path'] == str(REVIEW / 'runtime/manifest.json')
    and not (REVIEW / 'runtime/manifest.json').exists(),
    'runtime target is a distinct, not-yet-existing manifest with its own authorization hash')

driver_src = DRIVER.read_text(encoding='utf-8')
candidate_src = CANDIDATE.read_text(encoding='utf-8')
rec('H65b.runtime_binding_enforced_in_source_not_only_declared',
    "manifest['qualification_manifest']==qualification_ref" in driver_src
    and "manifest['qualification_acceptance']" in driver_src
    and "runtime_manifest.get('qualification_manifest') == plan['qualification']['manifest']" in candidate_src
    and "'manifest-sha256:' + target['sha256']" in candidate_src,
    'driver + candidate both bind H65 to the exact H64 manifest and to its own manifest hash')

# ---------------------------------------------------------------- native limits
invocation = load(REVIEW / 'native/qualification/invocation.json')
args = invocation['args']
def flag(name):
    return args[args.index(name) + 1] if name in args else None
rec('L1.native_limits_240s_parallel1_paid_retries0',
    flag('--max-turns') == '24' and flag('--run-budget') == '240'
    and flag('--timeout') == '270' and args.count('--unit=qf-native-closure-r12-qualification-qual') == 1
    and args.count('--model') == 1 and flag('--model') == 'deepseek-flash'
    and args.count('--toolsets') == 1
    and '--max-events' in args and flag('--max-events') == '10000',
    'single unit, single model, run-budget 240s, timeout 270s')

upper = load(R4 / 'receiver-freeze-r2/active-config.preimage.json')
auth = upper['authorization']
rec('L2.upper_authorization_bounds_unchanged',
    auth['parallel'] == 1 and auth['automatic_paid_retries'] == 0
    and isinstance(auth['per_native_seconds'], int) and auth['per_native_seconds'] >= 240
    and resource['limits']['parallel'] == 1 and resource['limits']['paid_retries'] == 0
    and sha(R4 / 'receiver-freeze-r2/active-config.preimage.json')
    == 'a75376301801979e2eb145f72bedf210e90f19d110360081d62e91fad2e3ad1e',
    'parallel=1, paid_retries=0, per_native_seconds>=240')

rec('L3.request_and_authorization_binding',
    invocation['request_sha256'] == sha(REVIEW / 'qualification-request.txt')
    and invocation['template'] == {'path': '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/choices-compat-r16/native-invocation.json',
                                   'sha256': '03901e00e609b00988723fb5c9898c8833f118b35ce9bdb6ace085e482c566cc'}
    and invocation['automatic_from_settlement'] is False
    and 'manifest-sha256:' + TARGET_SHA in args,
    'native invocation binds this exact manifest hash and request bytes')

# ---------------------------------------------------------------- fences / fail closed
rec('F1.original_five_locks_present',
    all((Path(p) if p.startswith('/') else ROOT / p).is_file() for p in LOCKS)
    and 'all_five_original_fences_held' in CUSTODY.read_text(encoding='utf-8'),
    '5 original lock files present and named in the fenced capture')

fail_closed = {
    'append_conflict_exact_bytes_only': "require(read(path) == body, 'append_conflict:'" in candidate_src,
    'no_partial_receipt_via_link': "os.link(temp, path)" in candidate_src,
    'config_compare_and_swap': "require(current == before, 'config_CAS_conflict')" in candidate_src,
    'recheck_inside_fence': "with fences():" in candidate_src and 'def recheck' in candidate_src,
    'foreign_intent_rejected': "'intent_conflict'" in candidate_src
                               and "'unowned_partial_before_intent'" in candidate_src,
    'foreign_retirement_receipt_rejected': "'retirement_receipt_conflict'" in candidate_src,
    'foreign_rollback_receipt_rejected': "'rollback_receipt_conflict'" in candidate_src
                                         and "'rolled_back_epoch_not_rearmed'" in candidate_src,
    'mutated_proof_rejected': "plan['proof_sha256']" in candidate_src
                              and "'original_full_proof_hash'" in candidate_src
                              and "'exact_bytes'" in HELPER.read_text(encoding='utf-8'),
    'exactly_one_new_intent': "'new_or_missing_native_intent'" in candidate_src
                              and "extra == {qualified} or (permit_runtime and extra == {qualified, runtime})" in candidate_src,
    'original_signature_and_unknown_rechecked': "'original_signature_changed'" in candidate_src
                                                and "'original_unknown_changed'" in candidate_src,
    'signed_acceptance_required': "'independent_acceptance_required'" in candidate_src
                                  and "original_signer_only" in candidate_src,
    'rollback_reports_not_operational': "'receiver_operational': False" in candidate_src,
    'rollback_keeps_history': "'historical_receipts_preserved': True" in candidate_src
                              and "'database_restored': False" in candidate_src,
    'recovery_capacity_floor': "recovery_capacity_floor" in candidate_src,
    'fenced_recheck_timeout_no_write': "'fenced_recheck_timeout_no_write'" in candidate_src,
}
rec('F2.fail_closed_paths_present_in_candidate_source',
    all(fail_closed.values()),
    json.dumps(fail_closed, sort_keys=True))

relay = R4 / 'future-receiver-r7/candidate/research_settlement_relay_r37.py'
relay_src = relay.read_text(encoding='utf-8')
disabled_line = relay_src.index("return {'status': 'DISABLED', 'launched': False}")
guard_use = relay_src.index('def legacy_event')
rec('F3.installed_relay_returns_disabled_before_registry_guard',
    disabled_line < guard_use
    and "if config.get('enabled') is not True:" in relay_src
    and "require(ref == expected_policy, 'epoch_current_policy_changed')" in relay_src
    and sha(relay) == 'db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97bEEA22'.lower(),
    'DISABLED precedes any registry-derived dispatch decision in the same entry')

rec('F4.recovery_only_restores_owned_config',
    "'OWNED_ACTIVE_CONFIG_RESTORED'" in candidate_src
    and "'owned_receipt_required'" in candidate_src
    and "atomic_exact(physical(root, ACTIVE), after, before)" in candidate_src
    and "def restore_config_only" in candidate_src,
    'rollback needs the owned receipt, flips only the owned active pointer, appends a rolled-back receipt')

rec('F5.candidate_is_builder_candidate_only',
    'BUILDER_CANDIDATE_ONLY' in (R4 / 'receiver-terminal-r12/DELIVERY.md').read_text(encoding='utf-8')
    and "No production write, independent signature" in (R4 / 'receiver-terminal-r12/DELIVERY.md').read_text(encoding='utf-8'),
    'DELIVERY.md states candidate-only; no signature/Registry/deploy claimed')

summary = {
    'subject': str(TARGET),
    'subject_sha256': sha(TARGET),
    'checked_at_utc': datetime.now(timezone.utc).isoformat(),
    'checks_total': len(checks),
    'checks_passed': sum(1 for c in checks if c['ok']),
    'checks_failed': [c for c in checks if not c['ok']],
    'p0_failures': [c for c in checks if not c['ok'] and c['severity_if_failed'] == 'P0'],
    'p1_conditions': [c for c in checks if not c['ok'] and c['severity_if_failed'] == 'P1'],
    'inventory_live': len(inventory),
    'inventory_historical': len(expected),
    'checks': checks,
}
print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
sys.exit(0 if not summary['p0_failures'] else 1)
