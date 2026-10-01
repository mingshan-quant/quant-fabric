"""One scoped Actor review of an independently fixed objective evaluator.

All 37 old reservations remain consumed. No automatic retries or economic grant.
"""
import argparse
from datetime import datetime, timezone, timedelta
import importlib.util
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_r29_prior', HERE / 'resource_runtime.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R, C = P.R, P.C
FOLDER = HERE / 'evaluator-review'
RESOURCE = FOLDER / 'resource.json'
RUN = 'expression-parent-r29-independent-evaluator-qual'
CONTROL = ROOT / '09_configs/research_settlement_receiver_state/scoped-evaluator-r29' / RUN
INTENT = CONTROL / 'native-attempts/acceptor/launch-intent.json'
LIMITS = dict(historical_calls=37, additional_calls=1, global_total=38,
              parallel=1, max_turns=6, seconds=300, timeout=330, paid_retries=0)

def prepare():
    entry, guard = R.retained()
    prior = json.loads(R.raw(HERE / 'completion/resource.json'))
    rows = json.loads(R.checked(prior['history']))
    captures = list((HERE / 'completion/native/capture').glob('*/*/receipt.json'))
    R.require(len(captures) == 1, 'actual37_capture')
    old_intent = ROOT / '09_configs/research_settlement_receiver_state/scoped-parent-r29-v2-completion/expression-parent-r29-v2-completion-qual/native-attempts/acceptor/launch-intent.json'
    rows.append(dict(intent=R.ref(old_intent), receipt=R.ref(captures[0])))
    R.require(len(rows) == 36 and len(guard.inventory(ROOT)) == 37, 'all37_consumed')
    for row in rows:
        C.verify_capture(guard, row['intent'], row['receipt'])
    R.freeze(FOLDER / 'history37.json', rows)
    config = json.loads(R.checked(prior['original_config']))
    now = datetime.now(timezone.utc)
    upper = datetime.fromisoformat(config['expires_at'])
    R.require(now < upper, 'real_upper_authority')
    evaluator = HERE / 'independent_evaluator/evaluate.py'
    custody = HERE / 'independent_evaluator/EVALUATOR_CUSTODY.md'
    value = dict(schema_version='bounded_independent_evaluator_review_r29_v1',
                 parent=R.ref(HERE / 'completion/resource.json'),
                 history=R.ref(FOLDER / 'history37.json'),
                 pre_submission_failure=prior['pre_submission_failure'],
                 original_config=prior['original_config'], source=prior['source'],
                 qualified_live_manifest=prior['qualified_live_manifest'],
                 evaluator=R.ref(evaluator), evaluator_custody=R.ref(custody),
                 request=R.ref(HERE / 'request-evaluator.txt'),
                 runtime=R.ref(Path(__file__).resolve()), limits=LIMITS,
                 created_at=now.isoformat(), expires_at=min(now + timedelta(minutes=25), upper).isoformat(),
                 upper_authority_expires_at=upper.isoformat(),
                 basis='CONTINUING_OWNER_ENGINEERING_DELEGATION_MAIN_SELECTED_OBJECTIVE_EVALUATOR_SCOPE',
                 old37_consumed=True, economic_quota=False, refund=False,
                 automatic_paid_retry=False, provider_changed=False, permission_changed=False)
    R.freeze(RESOURCE, value)
    print(json.dumps({'resource': R.ref(RESOURCE), 'old37_consumed': True, 'additional_calls': 1}))

def validate():
    entry, guard = R.retained()
    v = json.loads(R.raw(RESOURCE))
    R.require(v['runtime'] == R.ref(Path(__file__).resolve()) and v['limits'] == LIMITS, 'exact_bound')
    now = datetime.now(timezone.utc)
    upper = datetime.fromisoformat(json.loads(R.checked(v['original_config']))['expires_at'])
    created, deadline = (datetime.fromisoformat(v[k]) for k in ('created_at', 'expires_at'))
    R.require(created <= now < deadline <= upper and deadline - created <= timedelta(minutes=25), 'bounded_window')
    for key in ('parent', 'source', 'qualified_live_manifest', 'evaluator', 'evaluator_custody', 'request'):
        R.checked(v[key])
    rows = json.loads(R.checked(v['history']))
    R.require(len(rows) == 36 and len({r['intent']['path'] for r in rows}) == 36, 'all36_captures')
    for row in rows:
        C.verify_capture(guard, row['intent'], row['receipt'])
    failure = json.loads(R.checked(v['pre_submission_failure']))
    for key in ('intent', 'config', 'received', 'outcome', 'invocation'):
        R.checked(failure[key])
    known = {r['intent']['path'] for r in rows} | {failure['intent']['path']}
    inv = guard.inventory(ROOT)
    allowed = str(INTENT.relative_to(ROOT))
    R.require(known <= set(inv) and set(inv) - known <= {allowed} and len(inv) <= 38, 'monotonic_history')
    if allowed in inv:
        R.require(inv[allowed]['resource_revision'] == R.ref(RESOURCE), 'exact_reservation')
    return entry, guard, v, inv

def run():
    entry, guard, v, inv = validate()
    R.require(len(inv) == 37 and not INTENT.exists(), 'one_first_submission')
    runner, _ = R.retained_after_migration(entry, v['qualified_live_manifest'])
    target = HERE / 'review/manifest.json'
    config = json.loads(R.checked(v['original_config']))
    config['expires_at'] = v['expires_at']
    config['authorization']['native_max_calls'] = 38
    config['operating_resource_revision'] = R.ref(RESOURCE)
    old_window = runner['check_native_window']
    def reserve(root, folder, path, value):
        with runner['R'].locked(CONTROL.parent.parent / '.native-call-reservations.lock'):
            _, g, _, inventory = validate()
            R.require(len(inventory) == 37 and folder == CONTROL and path == INTENT, 'single_slot')
            R.require(value['unit'] == 'qf-native-' + RUN and value['authorization_ref'] == 'manifest-sha256:' + R.ref(target)['sha256'], 'bound_target')
            g.quiet(ROOT, {'run_id': RUN, 'control': str(CONTROL.relative_to(ROOT))})
            args = json.loads(R.raw(path.parent / 'invocation.json'))['args']
            for flag, wanted in (('--max-turns', 6), ('--run-budget', 300), ('--timeout', 330)):
                R.require(args.count(flag) == 1 and args[args.index(flag) + 1] == str(wanted), 'actual_bounds')
            R.require('--property=ProtectSystem=strict' in args and '--property=ProtectHome=yes' in args, 'retained_permissions')
            runner['R'].freeze(path, {**value, 'resource_revision': R.ref(RESOURCE)})
            return True
    def window(folder):
        old_window(folder)
        validate()
    runner['reserve_native'], runner['check_native_window'] = reserve, window
    with runner['R'].locked(CONTROL.parent.parent / '.lock'):
        runner['protected'](ROOT, CONTROL)
        runner['R'].freeze(CONTROL / 'config.json', R.enc(config))
        runner['R'].freeze(CONTROL / 'received.json', {'resource': R.ref(RESOURCE), 'config_sha256': R.sha(R.enc(config)), 'target': R.ref(target)})
        try:
            receipt, final = runner['native'](ROOT, FOLDER / 'native', R.ref(HERE / 'native-invocation.json'),
                R.checked(v['request']).decode(), 'manifest-sha256:' + R.ref(target)['sha256'], RUN,
                max_turns=6, control_dir=CONTROL)
            outcome = {'status': 'NATIVE_CAPTURE_NOT_ACCEPTANCE', 'receipt': R.ref(receipt), 'native_final': final}
        except Exception as exc:
            outcome = {'status': getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'), 'error': str(exc), 'automatic_retry': False}
        R.freeze(FOLDER / 'outcome.json', outcome)
        print(json.dumps(outcome, ensure_ascii=False))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    prepare() if args.prepare else run()
