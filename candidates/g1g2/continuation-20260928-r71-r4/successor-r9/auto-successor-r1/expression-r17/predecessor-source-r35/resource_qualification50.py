"""One new source-only qualification under continuing bounded delegation."""
import argparse
from datetime import datetime, timezone, timedelta
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_r35_prior_runtime', HERE.parent / 'reviewed-terminal-r31/resource_runtime_qualification.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R, C, ROOT = P.R, P.C, P.ROOT
FOLDER = HERE / 'source-qualification'
RESOURCE = FOLDER / 'resource.json'
RUN = 'expression-predecessor-source-r35-qual'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state/scoped-predecessor-source-r35' / RUN
INTENT = CONTROL / 'native-attempts/acceptor/launch-intent.json'
LIMITS = dict(historical_calls=49, additional_calls=1, global_total=50, parallel=1,
              max_turns=8, seconds=300, timeout=330, paid_retries=0)

def prepare():
    entry, guard = R.retained()
    prior = json.loads(R.raw(P.RESOURCE))
    inventory = guard.inventory(ROOT)
    R.require(len(inventory) == 49, 'all49_consumed')
    rows = json.loads(R.checked(prior['history']))
    captures = list((P.FOLDER / 'native/capture').glob('*/*/receipt.json'))
    R.require(len(captures) == 1, 'actual42_capture')
    receipt = json.loads(R.raw(captures[0]))
    R.require(receipt['execution']['native_exit_code'] == 1
        and receipt['execution']['raw_complete'] is True
        and receipt['session_id'] == '20261001_022806_961141', 'prior_runtime_raw_exit1_preserved_not_restarted')
    rows.append(dict(intent=R.ref(P.INTENT), receipt=R.ref(captures[0])))
    R.require(len(rows) == 48, 'all48_captures_one_prelaunch_failure')
    for row in rows:
        C.verify_capture(guard, row['intent'], row['receipt'])
    R.freeze(FOLDER / 'history49.json', rows)
    template = json.loads(R.checked(prior['native_invocation']))
    args = template['args']
    for flag, wanted in (('--run-budget', '240'), ('--timeout', '270'),
                         ('--resume', receipt['session_id'])):
        R.require(args.count(flag) == 1 and args[args.index(flag) + 1] == wanted, 'template_preflight')
    R.require(args.count('--no-restore-cwd') == 1, 'fixed_cwd')
    args[args.index('--run-budget') + 1] = '300'
    args[args.index('--timeout') + 1] = '330'
    offset = args.index('--resume')
    del args[offset:offset + 2]
    R.require('--resume' not in args, 'new_session_old_session_not_restarted')
    template['purpose'] = 'SCOPED_R35_PREDECESSOR_SOURCE_ONLY_QUALIFICATION'
    R.freeze(FOLDER / 'native-invocation.json', template)
    now = datetime.now(timezone.utc)
    upper = datetime.fromisoformat(json.loads(R.checked(prior['original_config']))['expires_at'])
    R.require(now < upper, 'valid_upper_delegation')
    value = dict(schema_version='bounded_additive_probe_owner_qualification_r30_v1',
        pre_submission_role_failure=prior['pre_submission_role_failure'],
        original_first_submission_resource=prior['original_first_submission_resource'],
        parent=R.ref(P.RESOURCE), history=R.ref(FOLDER / 'history49.json'),
        pre_submission_failure=prior['pre_submission_failure'],
        original_config=prior['original_config'], source=prior['source'],
        qualified_live_manifest=R.ref(HERE.parent / 'reviewed-terminal-r31/review/manifest.json'),
        evaluator=prior['evaluator'], evaluator_custody=prior['evaluator_custody'],
        prior_capture=R.ref(captures[0]), new_native_session=True,
        native_invocation=R.ref(FOLDER / 'native-invocation.json'),
        request=R.ref(HERE / 'request-source-qualification.txt'), objective_evaluator=R.ref(HERE / 'objective_source_check.py'), objective_custody=R.ref(HERE / 'SOURCE_TECHNICAL_REVIEW.md'), runtime=R.ref(Path(__file__).resolve()),
        created_at=now.isoformat(), expires_at=min(now + timedelta(minutes=20), upper).isoformat(),
        limits=LIMITS, old49_consumed=True, automatic_paid_retry=False, refund=False, actual_runtime_target=R.ref(HERE / 'review/manifest.json'),
        economic_quota=False, provider_changed=False, permission_changed=False,
        basis='MAIN_EXPLICIT_ADDITIVE_OPERATIONAL_SCOPE_UNDER_VALID_OWNER_ENGINEERING_DELEGATION',
        reason='Exactly one independent source-only qualification of corrected predecessor custody; no economics or allocation; old49 preserved')
    R.freeze(RESOURCE, value)
    print(json.dumps({'resource': R.ref(RESOURCE), 'new_session': True, 'old49_consumed': True}))

def validate():
    entry, guard = R.retained()
    v = json.loads(R.raw(RESOURCE))
    R.require(v['runtime'] == R.ref(Path(__file__).resolve()) and v['limits'] == LIMITS, 'exact_bound')
    now = datetime.now(timezone.utc)
    created, deadline = (datetime.fromisoformat(v[k]) for k in ('created_at', 'expires_at'))
    upper = datetime.fromisoformat(json.loads(R.checked(v['original_config']))['expires_at'])
    R.require(created <= now < deadline <= upper and deadline - created <= timedelta(minutes=20), 'bounded_upper_window')
    for key in ('pre_submission_role_failure', 'original_first_submission_resource', 'parent', 'source', 'qualified_live_manifest', 'evaluator', 'evaluator_custody', 'actual_runtime_target', 'objective_evaluator', 'request', 'native_invocation', 'prior_capture'):
        R.checked(v[key])
    R.checked(v['objective_custody'])
    rows = json.loads(R.checked(v['history']))
    R.require(len(rows) == 48 and len({r['intent']['path'] for r in rows}) == 48, 'history49')
    for row in rows:
        C.verify_capture(guard, row['intent'], row['receipt'])
    failure = json.loads(R.checked(v['pre_submission_failure']))
    for key in ('intent', 'config', 'received', 'outcome', 'invocation'):
        R.checked(failure[key])
    known = {r['intent']['path'] for r in rows} | {failure['intent']['path']}
    inventory = guard.inventory(ROOT)
    allowed = str(INTENT.relative_to(ROOT))
    R.require(known <= set(inventory) and set(inventory) - known <= {allowed} and len(inventory) <= 50, 'monotonic_no_refund')
    if allowed in inventory:
        R.require(inventory[allowed]['resource_revision'] == R.ref(RESOURCE), 'this_reservation')
    return entry, guard, v, inventory

def run():
    entry, guard, v, inventory = validate()
    R.require(len(inventory) == 49 and not INTENT.exists(), 'one_explicit_continuation')
    runner, _ = R.retained_after_migration(entry, v['qualified_live_manifest'])
    target = HERE / 'review/manifest.json'
    R.require(v['objective_evaluator'] == R.ref(HERE / 'objective_source_check.py'), 'independent_fixed_evaluator_pin')
    config = json.loads(R.checked(v['original_config']))
    config['expires_at'] = v['expires_at']
    config['authorization']['native_max_calls'] = 50
    config['operating_resource_revision'] = R.ref(RESOURCE)
    old_window = runner['check_native_window']
    def reserve(root, folder, path, value):
        with runner['R'].locked(CONTROL.parent.parent / '.native-call-reservations.lock'):
            _, g, _, inv = validate()
            R.require(len(inv) == 49 and folder == CONTROL and path == INTENT, 'single_new_slot')
            R.require(value['unit'] == 'qf-native-' + RUN and value['authorization_ref'] == 'manifest-sha256:' + R.ref(target)['sha256'], 'exact_target')
            args = json.loads(R.raw(path.parent / 'invocation.json'))['args']
            for flag, wanted in (('--max-turns', '8'), ('--run-budget', '300'), ('--timeout', '330')):
                R.require(args.count(flag) == 1 and args[args.index(flag) + 1] == wanted, 'actual_preflight')
            R.require(args.count('--no-restore-cwd') == 1 and '--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args, 'permissions_and_fixed_cwd')
            R.require('--resume' not in args and v['new_native_session'] is True, 'new_session_not_old_resume')
            g.quiet(ROOT, {'run_id': RUN, 'control': str(CONTROL.relative_to(ROOT))})
            runner['R'].freeze(path, {**value, 'resource_revision': R.ref(RESOURCE), 'new_native_session': True})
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
