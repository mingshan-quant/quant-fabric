"""Offline independent pre-submission probes. No signer or native process runs."""
import ast
import copy
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import types
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SRC = HERE.parent
INPUTS = [
    'bounded_receiver_resource34.py', 'freeze_receiver34.py', 'qualify_receiver34.py',
    'runner-fresh-process-r36/research_settlement_runner_r36.py',
    'relay-continuation-r37/research_settlement_relay_r37.py',
    'qualification_adapter34.py', 'installed_sources34.py', 'prepare_native_intake34.py',
    'relay-continuation-r37/INTERFACES.md', 'relay-continuation-r37/test_relay37.py',
    'relay-continuation-r37/test_relay37.protocol-update.log', 'test_bounded_resource34.py',
    'receiver-freeze/qualification-request.txt', 'guard-main-profile-fix.log',
    '../../choices-compat-r16/choices_contract22.py',
    '../resource_runtime_r18.py', '../predecessor-source-r35/review/manifest.json',
    'runner-fresh-process-r36/research_settlement_runner_r1.readonly.py',
    'runner-fresh-process-r36/operating_resource16.readonly.py',
    'choices_contract34.py',
    'test_choices34.py',
    'deploy_receiver34.py',
]
DATA = {name: (SRC / name).read_bytes() for name in INPUTS}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def enc(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()


def write(path, value):
    if not path.is_relative_to(HERE):
        raise AssertionError('review_write_scope')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else enc(value))


def load_bytes(path, data, name):
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    exec(compile(data, str(path), 'exec', dont_inherit=True), mod.__dict__)
    return mod


def deny(*args, **kwargs):
    raise AssertionError('NO_PROCESS_NETWORK_MODEL_SIGNER')


results = []


def record(name, fn):
    try:
        detail = fn()
        results.append(dict(name=name, status='EXPECTED_OBSERVATION_CONFIRMED', detail=detail))
    except Exception as exc:
        results.append(dict(name=name, status='PROBE_ERROR', error=type(exc).__name__ + ':' + str(exc)))


def expect_error(fn, text):
    try:
        fn()
    except Exception as exc:
        assert text in str(exc), (text, type(exc).__name__, str(exc))
        return dict(exception=type(exc).__name__, reason=str(exc))
    raise AssertionError('expected refusal: ' + text)


with tempfile.TemporaryDirectory(prefix='offline-cross-', dir=HERE) as temp:
    root = Path(temp)
    base = root / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
    target = base / 'expression-r17/successor-intake-r34'
    state = root / '09_configs/research_settlement_receiver_state'
    state.mkdir(parents=True, mode=0o700)
    state.chmod(0o700)
    out = target / 'receiver-freeze'
    local_files = INPUTS[:8] + ['receiver-freeze/qualification-request.txt', 'choices_contract34.py', 'deploy_receiver34.py']
    for name in local_files:
        write(target / name, DATA[name])
    write(base / 'choices-compat-r16/choices_contract22.py', DATA['../../choices-compat-r16/choices_contract22.py'])
    source = json.loads(DATA['../predecessor-source-r35/review/manifest.json'])
    source_path = target.parent / 'predecessor-source-r35/review/manifest.json'
    write(source_path, DATA['../predecessor-source-r35/review/manifest.json'])
    relay_data = (SRC / 'relay-continuation-r37/research_settlement_relay.readonly.py').read_bytes()
    write(root / '10_scripts/research_settlement_relay.py', relay_data)
    owner = base / 'RECEIVED.md'
    write(owner, b'OFFLINE SPECIMEN, NOT OWNER AUTHORIZATION\n')
    policy_path = root / '04_reports/specimen/policy.json'
    write(policy_path, dict(policy_id='offline', finite_allocation='offline'))

    def ref(path):
        return dict(path=str(path.relative_to(root)), sha256=digest(path.read_bytes()))

    event_core = dict(schema_version='research_settlement_event_v1', kind='FINITE_ALLOCATION_SETTLED',
                      policy=ref(policy_path), allocation='offline')
    eid = digest(enc(event_core))
    original = state / eid
    write(original / 'event.json', dict(event_core, decisions=[], event_id=eid))
    write(original / 'received.json', dict(event_id=eid, trigger='NATURAL_OBSERVER', economic_allocation=False,
        config_sha256='a' * 64, received_at=(datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()))
    original_template = base / 'choices-compat-r16/native-invocation.json'
    prior_folder = str(root / '04_reports/original-native')
    args = ['systemd-run', '--unit=qf-old', '--property=CPUQuota=40%', '--property=MemoryMax=768M',
        '--property=RuntimeMaxSec=300', '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
        '--property=ReadWritePaths=' + prior_folder, '--property=StandardOutput=append:' + prior_folder + '/stdout',
        '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS', 'TMPDIR=/run/qf-old',
        '/usr/bin/python', '-B', '/original/native_run.py', 'run', '--state-dir', prior_folder + '/capture',
        '--task-id', 'CODEX-QUANT-ROOT-ASCENT-20260909', '--source-id', 'existing-hermes-governance-acceptor',
        '--run-id', 'original', '--attempt-id', 'original', '--authorization-ref', 'original', '--timeout', '480',
        '--', '/original/hermes', 'chat', '--toolsets', 'file,terminal', '--max-turns', '48',
        '--run-budget', '450', '--query-file', prior_folder + '/request.txt']
    write(original_template, dict(args=args))
    evidence = root / '04_reports/evidence.json'
    feedback = root / '04_reports/feedback.txt'
    write(evidence, {})
    write(feedback, b'OFFLINE')
    write(target / 'template-current34.json', {})
    old = dict(schema_version='research_settlement_receiver_v1', max_events=3,
        expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        authorization=dict(source=ref(owner), mission='CODEX-QUANT-ROOT-ASCENT-20260909',
                           native_max_calls=6, parallel=1, automatic_paid_retries=0),
        governance_invocation=ref(original_template), acceptor_invocation=ref(original_template),
        evidence_index=ref(evidence), research_feedback=ref(feedback))
    active = root / '09_configs/research_settlement_receiver.json'
    write(active, old)
    for i in range(52):
        write(state / ('offline-history-' + str(i)) / 'native-attempts/acceptor/launch-intent.json',
              dict(unit='qf-native-offline-' + str(i), status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'))
    old_guard = load_bytes(SRC / 'runner-fresh-process-r36/operating_resource16.readonly.py',
        (SRC / 'runner-fresh-process-r36/operating_resource16.readonly.py').read_bytes(), 'offline_inventory')
    assembler = load_bytes(target / 'freeze_receiver34.py', DATA['freeze_receiver34.py'], 'offline_assembler')
    assembler.ROOT, assembler.HERE, assembler.OUT, assembler.STATE = root, target, out, state
    assembler.EVENT, assembler.OLD_CONFIG_SHA = eid, ref(active)['sha256']
    assembler.REVISION = state / 'resource-revisions/receiver-source-r34/revision.json'
    projection = dict(offline_projection_not_acceptance=True)
    pins = source['consumer_migration_scope']['replacement_source_pins']

    def assembler_module(path, pin=None):
        if path.name == 'installed_sources34.py':
            return types.SimpleNamespace(installed=lambda *a: (None, dict(source_pins=pins, active_root_sha256='c' * 64)))
        if path.name == 'operating_resource.py':
            return old_guard
        if path.name == 'qualification_adapter34.py':
            return types.SimpleNamespace(engineering_projection=lambda *a: projection)
        raise AssertionError('unexpected assembler module')

    assembler.module = assembler_module
    with patch.object(subprocess, 'run', deny), redirect_stdout(io.StringIO()):
        assembler.prepare()
    actual = json.loads((out / 'receiver-config.proposed.json').read_bytes())
    revision_ref = ref(assembler.REVISION)
    guard = load_bytes(target / 'bounded_receiver_resource34.py', DATA['bounded_receiver_resource34.py'], 'offline_guard')
    guard.ROOT, guard.UPPER_SHA, guard.OWNER_REF, guard.NATIVE_TEMPLATE = root, ref(active)['sha256'], ref(owner), ref(original_template)
    # Source35 is an accepted external dependency. This probe does not sign or
    # requalify it, and does not pretend to test its live cryptographic authority.
    guard.authority = lambda *a: (old_guard, None, None, None)
    guard.quiet = lambda *a: None
    relay = load_bytes(target / 'relay-continuation-r37/research_settlement_relay_r37.py',
                       DATA['relay-continuation-r37/research_settlement_relay_r37.py'], 'offline_relay')
    relay.ROOT = root

    def assembly_positive():
        ctx = guard.validate(root, revision_ref)
        assert len(ctx['inventory']) == 52
        assert actual == guard.actual_config(ctx, revision_ref)
        assert actual['authorization'] == dict(old['authorization'], native_max_calls=55)
        assert ctx['purposes']['qualification']['wrapper_unit'] == 'qf-source-qualification.service'
        snapshot = ctx['configuration']
        late_paths = {actual['engineering_manifest']['path'], revision_ref['path']}
        assert not {'engineering_manifest', 'operating_resource_revision'} & set(snapshot)
        assert not late_paths & {r['path'] for r in snapshot['pinned_inputs']}
        assert not late_paths & {r['path'] for r in ctx['manifest']['files']}
        assert actual['pinned_inputs'] == snapshot['pinned_inputs'] + [actual['engineering_manifest'], revision_ref]
        assert actual['choices_contract'] == ref(target / 'choices_contract34.py')
        direct = {r['path']: r['sha256'] for r in ctx['manifest']['files']}
        assert direct[actual['choices_contract']['path']] == actual['choices_contract']['sha256']
        assert actual['choices_contract'] in ctx['revision']['runtime_inputs']
        assert actual['receiving_continuation']['original_event'] == ref(original / 'event.json')
        assert ctx['purposes']['governance']['run_id'] == eid[:20] + '-receiver-source-r34-gov'
        assert ctx['purposes']['governance']['wrapper_unit'] == 'qf-settlement-' + eid[:24] + '-receiver-source-r34.service'
        assert ctx['revision']['economic_allocation'] is False
        assert actual['native_query_transport'] == 'literal_argv_v1'
        assert not (root / ctx['purposes']['qualification']['control'] / 'event.json').exists()
        return dict(old_debits=52, native_max_calls=55, signature_tested=False)

    record('actual_assembler_to_actual_guard_structure', assembly_positive)

    def assembly_replay():
        paths = [out / 'manifest.json', out / 'receiver-config.snapshot.json',
                 out / 'receiver-config.proposed.json', assembler.REVISION,
                 original / 'event.json', original / 'received.json', active]
        before = {str(p): p.read_bytes() for p in paths}
        with patch.object(subprocess, 'run', deny), redirect_stdout(io.StringIO()):
            assembler.prepare()
        assert all(p.read_bytes() == before[str(p)] for p in paths)
        assert len(old_guard.inventory(root)) == 52
        return 'Existing manifest recovery preserves all frozen producer and historical bytes, with no debit.'

    record('full_producer_configuration_immutable_replay', assembly_replay)

    def restore_upper():
        write(active, actual)
        guard.validate(root, revision_ref)
        write(active, old)
        guard.validate(root, revision_ref)
        return 'Immutable upper preimage survives active config install and return; no DB is read or written.'

    record('upper_preimage_not_mutable_active_config', restore_upper)
    old_choices = load_bytes(base / 'choices-compat-r16/choices_contract22.py',
                            DATA['../../choices-compat-r16/choices_contract22.py'], 'offline_old_choices')
    choices = load_bytes(target / 'choices_contract34.py', DATA['choices_contract34.py'], 'offline_choices34')
    old_text = DATA['../../choices-compat-r16/choices_contract22.py'].decode()
    new_text = DATA['choices_contract34.py'].decode()

    def choices_exact_delta():
        assert old_text.count('source21') == 3
        assert new_text == old_text.replace('source21', 'source35').replace(old_choices.FINITE_SHA, choices.FINITE_SHA)
        old_ast, new_ast = ast.parse(old_text), ast.parse(new_text)
        funcs = lambda tree: {n.name: ast.dump(n, include_attributes=False) for n in tree.body if isinstance(n, ast.FunctionDef)}
        a, b = funcs(old_ast), funcs(new_ast)
        assert set(a) == set(b)
        for name in ('require', 'validate', 'correction'):
            assert a[name] == b[name], name
        for name in ('ID', 'POLICY_ID', 'FIELDS', 'CAPS'):
            assert getattr(old_choices, name) == getattr(choices, name), name
        assert digest(DATA['../../choices-compat-r16/choices_contract22.py']) == '9dd7ed48148d1e96ac87475e114249f8d33b6b7630939618e4be0b6a4637d379'
        return dict(exact_changed_literals=4, unchanged_function_asts=['require', 'validate', 'correction'], old_file_unchanged=True)

    record('choices_literal_only_delta_and_old_file_preservation', choices_exact_delta)
    intake = dict(source_pins=pins, skeletons=dict(policy=dict(research_profile=dict(policy=dict(timeout_seconds=60, max_tokens=128)))),
                  predecessor_policy=dict(path='04_reports/economic-loop-c01-finite-old/policy.json'),
                  evidence=[dict(id='offline-governance-evidence', role='governance_candidates')])
    now = datetime.now(timezone.utc)
    valid = dict(allocate=True, exclusive_new_reservation=True, policy_id='economic-loop-c01-finite-new',
        decision_id='offline-decision', resource_id='offline-resource',
        at_utc=(now - timedelta(minutes=10)).isoformat(), not_before=(now - timedelta(minutes=5)).isoformat(),
        expires_at=(now + timedelta(minutes=30)).isoformat(), resource_source_ids=['offline-governance-evidence'],
        caps=dict(max_proposals=1, max_economic_executions=0, max_model_seconds=60, max_task_seconds=60,
                  max_concurrent_executions=1, max_output_tokens_per_call=128))

    def choices_positive():
        assert choices.validate(intake, valid) == valid
        assert 'Accepted source35' in choices.prompt(intake)
        prior_intake = copy.deepcopy(intake)
        prior_intake['source_pins']['research_development_finite_allocation.py'] = old_choices.FINITE_SHA
        assert choices.contract(intake) == old_choices.contract(prior_intake)
        return 'Actual selected new contract accepts Source35; schemas are identical for equivalent source identity.'

    record('actual_selected_choices_source35_positive', choices_positive)

    def choices_negatives():
        refused = []
        for pin in (old_choices.FINITE_SHA, '0' * 64, True):
            bad = copy.deepcopy(intake)
            bad['source_pins']['research_development_finite_allocation.py'] = pin
            expect_error(lambda: choices.contract(bad), 'accepted_source35_F_pin')
            refused.append('wrong_source_identity')
        mutations = [
            ('allocate', 1, 'affirmative_only'), ('exclusive_new_reservation', False, 'affirmative_only'),
            ('decision_id', 'x' * 82, 'decision_id'), ('resource_id', '$not-ASCII-ID', 'resource_id'),
            ('policy_id', 'economic-loop-c01-finite-old', 'new_policy_not_predecessor'),
            ('resource_source_ids', [], 'resource_source_ids'),
            ('resource_source_ids', ['unknown'], 'resource_source_ids'),
            ('resource_source_ids', ['offline-governance-evidence'] * 2, 'resource_source_ids'),
            ('at_utc', '2026-10-01T00:00:00', 'UTC:at_utc'),
            ('at_utc', (now - timedelta(minutes=10)).astimezone(timezone(timedelta(hours=1))).isoformat(), 'UTC:at_utc'),
            ('not_before', (now + timedelta(minutes=5)).isoformat(), 'currently_active_window'),
            ('expires_at', (now - timedelta(minutes=1)).isoformat(), 'currently_active_window'),
            ('expires_at', valid['not_before'], 'absolute_window'),
        ]
        for key, value, reason in mutations:
            bad = copy.deepcopy(valid)
            bad[key] = value
            expect_error(lambda: choices.validate(intake, bad), reason)
            refused.append(reason)
        for key, value in [('max_proposals', True), ('max_proposals', '1'), ('max_proposals', 1.0),
                           ('max_proposals', 13), ('max_economic_executions', 9), ('max_model_seconds', 301),
                           ('max_task_seconds', 1801), ('max_concurrent_executions', 2), ('max_output_tokens_per_call', 127)]:
            bad = copy.deepcopy(valid)
            bad['caps'][key] = value
            expect_error(lambda: choices.validate(intake, bad), 'cap:' + key)
            refused.append('cap:' + key)
        expect_error(lambda: choices.validate(intake, dict(valid, ignored=True)), 'fields')
        return dict(refused_case_count=len(refused) + 1, reasons=sorted(set(refused + ['fields'])))

    record('new_choices_negative_identity_types_caps_ids_evidence_dates', choices_negatives)

    def choices_correction():
        original_value = dict(valid, decision_id='x' * 82)
        assert choices.correction(intake, original_value, valid) == valid
        altered = copy.deepcopy(valid)
        altered['caps']['max_proposals'] = 2
        expect_error(lambda: choices.correction(intake, original_value, altered), 'only_decision_id_may_change')
        expect_error(lambda: choices.correction(intake, valid, valid), 'original_defect_not_oversize_id')
        return 'One-ID-only correction remains exact; changing valid caps or correcting a valid original is refused.'

    record('new_choices_original_one_id_correction_boundary', choices_correction)

    native_tree = ast.parse((SRC / 'runner-fresh-process-r36/research_settlement_runner_r1.readonly.py').read_bytes())
    selected = [n for n in native_tree.body if isinstance(n, ast.FunctionDef)
                and n.name in {'native', 'protected', 'check_native_window'}]
    runner = dict(R=relay, Path=Path, datetime=datetime, timezone=timezone,
                  subprocess=subprocess, time=time, os=os, PROTECTED_STATE=relay.STATE,
                  RecoveryPending=type('OfflinePending', (RuntimeError,), {}))
    exec(compile(ast.Module(body=selected, type_ignores=[]), '<unchanged-native-AST>', 'exec'), runner)
    prior = types.SimpleNamespace(raw=relay.raw, require=relay.require, ref=ref, sha=digest, enc=enc,
        freeze=relay.freeze, retained=lambda: (None, None), retained_after_migration=lambda *a: (runner, None))
    qualifier = load_bytes(target / 'qualify_receiver34.py', DATA['qualify_receiver34.py'], 'offline_qualifier')
    qualifier.ROOT, qualifier.HERE, qualifier.OUT, qualifier.RESOURCE = root, target, out, assembler.REVISION
    qualifier.load = lambda path, name: prior if path.name == 'resource_runtime_r18.py' else guard
    processes = []

    def no_process(*a, **kw):
        processes.append(a)
        return deny(*a, **kw)

    def qualifier_positive():
        with patch.object(subprocess, 'run', no_process), redirect_stdout(io.StringIO()):
            qualifier.main()
        outcome = json.loads((out / 'qualification-native-outcome.json').read_bytes())
        assert outcome['error'] == 'AssertionError:NO_PROCESS_NETWORK_MODEL_SIGNER', outcome
        assert len(processes) == 1
        control = root / json.loads(assembler.REVISION.read_bytes())['purposes']['qualification']['control']
        receipt = json.loads((control / 'received.json').read_bytes())
        assert receipt['economic_allocation'] is False
        native_intent = control / 'native-attempts/acceptor/launch-intent.json'
        assert native_intent.is_file()
        invocation = json.loads((native_intent.parent / 'invocation.json').read_bytes())
        assert processes[0][0] == invocation['args']
        assert len(old_guard.inventory(root)) == 53
        return dict(reached_process_denial_after_real_guard_hooks=True, simulated_debits=53,
                    actual_processes_executed=0, outcome=outcome)

    record('actual_corrected_qualifier_to_actual_guard_pre_submission', qualifier_positive)
    context = guard.validate(root, revision_ref)
    p = context['purposes']['qualification']
    control = root / p['control']
    intent = control / 'native-attempts/acceptor/launch-intent.json'
    value = dict(at=datetime.now(timezone.utc).isoformat(), unit='qf-native-' + p['run_id'],
        authorization_ref='manifest-sha256:' + context['revision']['manifest']['sha256'],
        status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
    value = {k: json.loads(intent.read_bytes())[k] for k in ('at', 'unit', 'authorization_ref', 'status')}
    def missing_receipt_negative():
        saved = (control / 'received.json').read_bytes()
        malformed = json.loads(saved)
        del malformed['economic_allocation']
        write(control / 'received.json', malformed)
        try:
            return expect_error(lambda: guard.invocation(root, control, intent, value, revision_ref, context, 'qualification'), 'economic_allocation')
        finally:
            write(control / 'received.json', saved)

    record('missing_qualification_receipt_field_still_fails_closed', missing_receipt_negative)
    def qualifier_folder_positive():
        guard.invocation(root, control, intent, value, revision_ref, context, 'qualification')
        return 'Actual corrected qualifier produces exact receipt and the guard-required report folder.'

    record('actual_qualifier_folder_and_complete_argv_match', qualifier_folder_positive)

    def correct_invocation():
        folder = root / actual['reports'] / 'receiver-qualification'
        folder.mkdir(parents=True, exist_ok=True)
        write(folder / 'request.txt', DATA['receiver-freeze/qualification-request.txt'])
        invocation = json.loads((intent.parent / 'invocation.json').read_bytes())
        wrong = str(out / 'qualification-native')
        invocation['args'] = [a.replace(wrong, str(folder)) for a in invocation['args']]
        write(intent.parent / 'invocation.json', invocation)
        guard.invocation(root, control, intent, value, revision_ref, context, 'qualification')
        assert guard.reserve(root, control, intent, value, revision_ref) is False
        guard.submission_window(root, control, intent, value, revision_ref)
        assert len(old_guard.inventory(root)) == 53
        assert len(processes) == 1
        return 'Actual corrected qualifier charged exactly once; replay returns False; no process was executed.'

    record('qualification_exact_argv_debit_idempotence_positive_control', correct_invocation)

    def argv_negative():
        invocation = json.loads((intent.parent / 'invocation.json').read_bytes())
        invocation['args'].append('--property=ReadWritePaths=' + str(state))
        write(intent.parent / 'invocation.json', invocation)
        return expect_error(lambda: guard.invocation(root, control, intent, value, revision_ref,
            context, 'qualification'), 'duplicate_native_option')

    record('extra_native_permissions_refused', argv_negative)

    class ActorGateReached(RuntimeError):
        pass

    def inline_invocation(body, *, role='governance', query_file=False, literal=None, hash_override=None,
                          extra_controls=None):
        p = context['purposes'][role]
        control = root / p['control']
        folder = root / actual['reports'] / eid / guard.CONTINUATION / p['role']
        request = folder / 'request.txt'
        write(request, body)
        write(control / 'config.json', actual)
        write(control / 'received.json', dict(config_sha256=digest(enc(actual)), economic_allocation=False))
        planned = control / 'native-attempts' / p['role'] / 'launch-intent.json'
        value = dict(at=datetime.now(timezone.utc).isoformat(), unit='qf-native-' + p['run_id'],
                     authorization_ref='not-accepted-offline', status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        template_ref = actual[p['role'] + '_invocation']
        command = json.loads((root / template_ref['path']).read_bytes())['args']
        old_folder = str(Path(command[command.index('--query-file') + 1]).parent)
        old_unit = next(s.split('=', 1)[1] for s in command if s.startswith('--unit='))
        argv = [s.replace(old_folder, str(folder)).replace(old_unit, value['unit']) for s in command]
        argv.insert(argv.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(state))
        for flag, value_arg in {'--query-file': str(request), '--state-dir': str(folder / 'capture'),
            '--run-id': p['run_id'], '--attempt-id': 'event-bound-first-attempt',
            '--authorization-ref': value['authorization_ref']}.items():
            argv[argv.index(flag) + 1] = value_arg
        if not query_file:
            i = argv.index('--query-file')
            argv[i:i + 2] = ['--query', literal if literal is not None else body.decode('utf-8', errors='replace')]
        if extra_controls:
            i = argv.index('/usr/bin/env') + 5
            argv[i:i] = extra_controls
        write(planned.parent / 'invocation.json', dict(args=argv, template=template_ref,
              request_sha256=hash_override or digest(body), automatic_from_settlement=True))
        # Never fake a signed receiver. Stop at the original actor gate, after
        # argv/request validation and before any signature acceptance or debit.
        with patch.object(guard, 'actor', side_effect=ActorGateReached('ORIGINAL_ACTOR_GATE_NOT_BYPASSED')):
            return guard.invocation(root, control, planned, value, revision_ref, context, role)

    def inline_positive():
        for role in ('governance', 'acceptor'):
            expect_error(lambda: inline_invocation('限定只读请求\n原件 SHA 不得代签\n'.encode('utf-8'), role=role),
                         'ORIGINAL_ACTOR_GATE_NOT_BYPASSED')
        return 'Exact multilingual UTF-8 literal argv reaches, but never bypasses, the original actor gate for both roles.'

    record('literal_query_complete_argv_utf8_governance_acceptor', inline_positive)

    def inline_negatives():
        cases = [
            (b'offline-request', dict(query_file=True), 'one_versioned_query_input'),
            (b'offline-request', dict(literal='changed-body'), 'complete_original_argv'),
            (b'offline-request', dict(hash_override='0' * 64), 'request_custody'),
            (b'', {}, 'bounded_literal_request'),
            (b'x' * 65537, {}, 'bounded_literal_request'),
            (b'x' * 65536, {}, 'bounded_actual_inline_argv'),
            (b'x\x00y', {}, 'bounded_literal_request'),
            (b'\xff', {}, 'utf-8'),
        ]
        for body, kwargs, why in cases:
            expect_error(lambda: inline_invocation(body, **kwargs), why)
        return dict(refused_cases=len(cases), original_actor_never_reached=True)

    record('literal_query_stale_transport_drift_hash_bounds_nul_utf8_negatives', inline_negatives)

    def request_content_and_real_controls():
        body = b'Example: HERMES_YOLO=0 and HERMES_ACCEPT_HOOKS=0 are forbidden; never set them.'
        for role in ('governance', 'acceptor'):
            expect_error(lambda: inline_invocation(body, role=role), 'ORIGINAL_ACTOR_GATE_NOT_BYPASSED')
            for key in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS'):
                expect_error(lambda: inline_invocation(body, role=role, extra_controls=[key + '=0']),
                             'no_approval_bypass')
        return dict(literal_roles_reach_original_actor_gate=2, real_env_overrides_refused=4,
                    no_signature_or_process=True)

    record('literal_data_not_controls_real_env_overrides_still_refused', request_content_and_real_controls)

guard_text = DATA['bounded_receiver_resource34.py'].decode()
baseline_guard = guard_text.replace(
    "for flag, want in (('--max-turns', str(p['max_turns'])),\n"
    "                           ('--run-budget', str(p['seconds'])), ('--timeout', str(p['timeout']))):",
    "for flag, want in (('--max-turns', str(p['max_turns'])),):"
).replace('bounded_inherited_template_only_profile_bounds', 'bounded_inherited_template_only_turns')
changes = [name for name, data in DATA.items() if (SRC / name).read_bytes() != data]
proof_ranges = {
    'bounded_receiver_resource34.py': [(254, 268), (331, 348), (482, 534), (535, 578)],
    'freeze_receiver34.py': [(131, 166)],
    'qualify_receiver34.py': [(50, 67)],
    'choices_contract34.py': [(1, 23), (52, 108)],
    '../../choices-compat-r16/choices_contract22.py': [(6, 6), (21, 23), (52, 54)],
    'runner-fresh-process-r36/research_settlement_runner_r36.py': [(522, 550), (631, 662), (785, 792)],
}
evidence = dict(schema_version='independent_offline_receiver_review38_v2',
    recorded_at=datetime.now(timezone.utc).isoformat(), status='PARTIAL_INDEPENDENT_TECHNICAL_REVIEW_NOT_ACCEPTANCE',
    inputs=[dict(path=str((SRC / name).resolve()), sha256=digest(data), bytes=len(data)) for name, data in DATA.items()],
    changed_during_review=changes, probes=results,
    guard_delta=dict(current_sha256=digest(DATA['bounded_receiver_resource34.py']),
        reverse_three_profile_values_and_error_label_sha256=digest(baseline_guard.encode()),
        exact_historical_builder_hash_recovered=digest(baseline_guard.encode()) == '33dd5f12f4e1884fb0db5e0044f7863f248ca5f5993b47538973bee9b988124e',
        known_previous_profile_guard_sha256='bfa94c841915a2b04d16ce11f68e897650ac6699f5a43d2b3038392920ff6c98',
        additional_literal_argv_delta_in_current_candidate=True),
    line_proofs=[dict(path=str((SRC / name).resolve()), sha256=digest(DATA[name]),
        start=start, end=end, text='\n'.join(DATA[name].decode().splitlines()[start - 1:end]))
        for name, ranges in proof_ranges.items() for start, end in ranges],
    exclusions=['SSH', 'native/model submission', 'signing/HMAC creation', 'production deployment', 'economic actions'],
    mocked_boundaries=['accepted Source35 source authority and loader', 'systemd quiet inventory',
                       'qualification retained_after_migration', 'source engineering projection'],
    warning='Probe confirmations include expected failures; their count is not package PASS. Final R36 review is separate in R36_FINAL_BOUNDED_ADDENDUM.md; no live acceptance.')
write(HERE / 'evidence-p1-recheck.json', evidence)
print(json.dumps(dict(recorded_at=evidence['recorded_at'], changed_during_review=changes,
                     inputs=evidence['inputs'], probes=results), ensure_ascii=False, indent=2))
raise SystemExit(1 if any(r['status'] == 'PROBE_ERROR' for r in results) else 0)
