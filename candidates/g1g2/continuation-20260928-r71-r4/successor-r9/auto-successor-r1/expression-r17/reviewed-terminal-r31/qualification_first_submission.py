"""One explicitly bounded continuation of the same independent Actor session."""
import argparse
from datetime import datetime, timezone, timedelta
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_r31_terminal_own_check_completion', HERE / 'qualification.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R, C, ROOT = P.R, P.C, P.ROOT
FOLDER = HERE / 'qualification-first-submission'
RESOURCE = FOLDER / 'resource.json'
RUN = 'expression-reviewed-terminal-r31-own-check-finish-qual'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state/scoped-reviewed-terminal-r31-completion' / RUN
INTENT = CONTROL / 'native-attempts/acceptor/launch-intent.json'
LIMITS = dict(historical_calls=46, additional_calls=1, global_total=47, parallel=1,
              max_turns=8, seconds=300, timeout=330, paid_retries=0)

def prepare():
    entry, guard = R.retained()
    failed = json.loads(R.raw(HERE / 'qualification-completion/outcome.json'))
    R.require(failed.get('error') == 'settlement_receiver:native_attempt_role'
        and not list((HERE / 'qualification-completion/native/capture').glob('*/*/receipt.json')),
        'pre_reservation_role_error_no_model')
    failed_control = ROOT / '09_configs/research_settlement_receiver_state/scoped-reviewed-terminal-r31-completion/expression-reviewed-terminal-r31-qual-completion'
    R.require(not (failed_control / 'native-attempts/acceptor/launch-intent.json').exists(),
        'failed_submission_not_charged')
    prior = json.loads(R.raw(P.RESOURCE))
    inventory = guard.inventory(ROOT)
    R.require(len(inventory) == 46, 'all46_consumed')
    rows = json.loads(R.checked(prior['history']))
    captures = list((P.FOLDER / 'native/capture').glob('*/*/receipt.json'))
    R.require(len(captures) == 1, 'actual42_capture')
    receipt = json.loads(R.raw(captures[0]))
    R.require(receipt['execution']['native_exit_code'] == 1
        and receipt['result_available'] is True
        and receipt['session_id'] == '20261001_022806_961141', 'actual_independent_actor_own_checker_failure_preserved')
    rows.append(dict(intent=R.ref(P.INTENT), receipt=R.ref(captures[0])))
    R.require(len(rows) == 45, 'all45_captures_one_prelaunch_failure')
    for row in rows:
        C.verify_capture(guard, row['intent'], row['receipt'])
    R.freeze(FOLDER / 'history46.json', rows)
    template = json.loads(R.checked(prior['native_invocation']))
    args = template['args']
    for flag, wanted in (('--run-budget', '300'), ('--timeout', '330'),
                         ('--resume', receipt['session_id'])):
        R.require(args.count(flag) == 1 and args[args.index(flag) + 1] == wanted, 'template_preflight')
    R.require(args.count('--no-restore-cwd') == 1, 'fixed_cwd')
    template['purpose'] = 'SCOPED_REVIEWED_SINGLE_TRIAL_TERMINAL_R31_DEPLOYMENT_QUALIFICATION'
    R.freeze(FOLDER / 'native-invocation.json', template)
    now = datetime.now(timezone.utc)
    upper = datetime.fromisoformat(json.loads(R.checked(prior['original_config']))['expires_at'])
    R.require(now < upper, 'valid_upper_delegation')
    value = dict(schema_version='bounded_additive_probe_owner_qualification_r30_v1',
        pre_submission_role_failure=R.ref(HERE / 'qualification-completion/outcome.json'),
        original_first_submission_resource=R.ref(HERE / 'qualification-completion/resource.json'),
        parent=R.ref(P.RESOURCE), history=R.ref(FOLDER / 'history46.json'),
        pre_submission_failure=prior['pre_submission_failure'],
        original_config=prior['original_config'], source=prior['source'],
        qualified_live_manifest=R.ref(HERE.parent / 'probe-recovery-r30/review/manifest.json'),
        evaluator=prior['evaluator'], evaluator_custody=prior['evaluator_custody'],
        resumed_capture=R.ref(captures[0]), resumed_session_id=receipt['session_id'],
        native_invocation=R.ref(FOLDER / 'native-invocation.json'),
        request=R.ref(HERE / 'request-qualification-completion.txt'), objective_evaluator=R.ref(HERE / 'independent_probe_v2.py'), runtime=R.ref(Path(__file__).resolve()),
        created_at=now.isoformat(), expires_at=min(now + timedelta(minutes=20), upper).isoformat(),
        limits=LIMITS, old46_consumed=True, automatic_paid_retry=False, refund=False, actual_runtime_target=R.ref(HERE / 'review/manifest.json'),
        economic_quota=False, provider_changed=False, permission_changed=False,
        basis='MAIN_EXPLICIT_ADDITIVE_OPERATIONAL_SCOPE_UNDER_VALID_OWNER_ENGINEERING_DELEGATION',
        reason='Scoped original operational-terminal gate ordering with immutable effective cost binding; no new economics or allocation')
    R.freeze(RESOURCE, value)
    print(json.dumps({'resource': R.ref(RESOURCE), 'same_session': value['resumed_session_id'], 'old46_consumed': True}))

def validate():
    entry, guard = R.retained()
    v = json.loads(R.raw(RESOURCE))
    R.require(v['runtime'] == R.ref(Path(__file__).resolve()) and v['limits'] == LIMITS, 'exact_bound')
    now = datetime.now(timezone.utc)
    created, deadline = (datetime.fromisoformat(v[k]) for k in ('created_at', 'expires_at'))
    upper = datetime.fromisoformat(json.loads(R.checked(v['original_config']))['expires_at'])
    R.require(created <= now < deadline <= upper and deadline - created <= timedelta(minutes=20), 'bounded_upper_window')
    for key in ('pre_submission_role_failure', 'original_first_submission_resource', 'parent', 'source', 'qualified_live_manifest', 'evaluator', 'evaluator_custody', 'actual_runtime_target', 'objective_evaluator', 'request', 'native_invocation', 'resumed_capture'):
        R.checked(v[key])
    rows = json.loads(R.checked(v['history']))
    R.require(len(rows) == 45 and len({r['intent']['path'] for r in rows}) == 45, 'history46')
    for row in rows:
        C.verify_capture(guard, row['intent'], row['receipt'])
    failure = json.loads(R.checked(v['pre_submission_failure']))
    for key in ('intent', 'config', 'received', 'outcome', 'invocation'):
        R.checked(failure[key])
    known = {r['intent']['path'] for r in rows} | {failure['intent']['path']}
    inventory = guard.inventory(ROOT)
    allowed = str(INTENT.relative_to(ROOT))
    R.require(known <= set(inventory) and set(inventory) - known <= {allowed} and len(inventory) <= 47, 'monotonic_no_refund')
    if allowed in inventory:
        R.require(inventory[allowed]['resource_revision'] == R.ref(RESOURCE), 'this_reservation')
    return entry, guard, v, inventory

def run():
    entry, guard, v, inventory = validate()
    R.require(len(inventory) == 46 and not INTENT.exists(), 'one_explicit_continuation')
    runner, _ = R.retained_after_migration(entry, v['qualified_live_manifest'])
    target = HERE / 'review/manifest.json'
    R.require(v['objective_evaluator'] == R.ref(HERE / 'independent_probe_v2.py'), 'independent_fixed_evaluator_pin')
    config = json.loads(R.checked(v['original_config']))
    config['expires_at'] = v['expires_at']
    config['authorization']['native_max_calls'] = 47
    config['operating_resource_revision'] = R.ref(RESOURCE)
    old_window = runner['check_native_window']
    def reserve(root, folder, path, value):
        with runner['R'].locked(CONTROL.parent.parent / '.native-call-reservations.lock'):
            _, g, _, inv = validate()
            R.require(len(inv) == 46 and folder == CONTROL and path == INTENT, 'single_new_slot')
            R.require(value['unit'] == 'qf-native-' + RUN and value['authorization_ref'] == 'manifest-sha256:' + R.ref(target)['sha256'], 'exact_target')
            args = json.loads(R.raw(path.parent / 'invocation.json'))['args']
            for flag, wanted in (('--max-turns', '8'), ('--run-budget', '300'), ('--timeout', '330'), ('--resume', v['resumed_session_id'])):
                R.require(args.count(flag) == 1 and args[args.index(flag) + 1] == wanted, 'actual_preflight')
            R.require(args.count('--no-restore-cwd') == 1 and '--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args, 'permissions_and_fixed_cwd')
            g.quiet(ROOT, {'run_id': RUN, 'control': str(CONTROL.relative_to(ROOT))})
            runner['R'].freeze(path, {**value, 'resource_revision': R.ref(RESOURCE), 'resumed_session_id': v['resumed_session_id']})
            return True
    def window(folder):
        old_window(folder)
        validate()
    runner['reserve_native'], runner['check_native_window'] = reserve, window
    with runner['R'].locked(CONTROL.parent.parent / '.lock'):
        runner['protected'](ROOT, CONTROL)
        runner['R'].freeze(CONTROL / 'config.json', R.enc(config))
        runner['R'].freeze(CONTROL / 'received.json', {'config_sha256': R.sha(R.enc(config)), 'resource': R.ref(RESOURCE), 'target': R.ref(target)})
        try:
            receipt, final = runner['native'](ROOT, FOLDER / 'native', v['native_invocation'],
                R.checked(v['request']).decode(), 'manifest-sha256:' + R.ref(target)['sha256'], RUN,
                max_turns=8, control_dir=CONTROL)
            outcome = dict(status='NATIVE_CAPTURE_NOT_ACCEPTANCE', receipt=R.ref(receipt), native_final=final)
        except Exception as exc:
            outcome = dict(status=getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'), error=str(exc), automatic_retry=False)
        R.freeze(FOLDER / 'outcome.json', outcome)
        print(json.dumps(outcome, ensure_ascii=False))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    prepare() if args.prepare else run()
