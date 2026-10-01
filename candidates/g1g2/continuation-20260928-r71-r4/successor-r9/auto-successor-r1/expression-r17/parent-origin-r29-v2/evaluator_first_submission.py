"""Recover a rejected-before-reservation submission; no paid retry or refund."""
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_evaluator_bound', HERE / 'evaluator_qualification.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
R, ROOT = P.R, P.ROOT
CORRECTION = P.FOLDER / 'first-submission-correction'

def atomic(path, data):
    temporary = path.with_name(path.name + '.correction-tmp')
    with temporary.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def run():
    entry, guard, v, inventory = P.validate()
    R.require(len(inventory) == 37 and not P.INTENT.exists(), 'no_reservation_no_paid_submission')
    state = P.INTENT.parent
    folder = P.FOLDER / 'native'
    R.require(not (state / 'submission.json').exists() and not (folder / 'submission.json').exists()
              and not list((folder / 'capture').glob('*/*/receipt.json')), 'first_actual_submission_only')
    inactive = subprocess.run(['systemctl', 'show', 'qf-native-' + P.RUN, '--property=ActiveState', '--value'],
                              capture_output=True, text=True, timeout=8)
    R.require(inactive.returncode == 0 and inactive.stdout.strip() == 'inactive', 'no_existing_actor_unit')
    failure_path = P.FOLDER / 'outcome.json'
    failure = json.loads(R.raw(failure_path))
    R.require(failure['status'] == 'NATIVE_FAILURE_PRESERVED' and failure['error'] == 'r17_resource:actual_bounds', 'exact_pre_submission_failure')
    old_template_path = HERE / 'native-invocation.json'
    template = json.loads(R.raw(old_template_path))
    args = template['args']
    for flag, before, after in (('--run-budget', '240', '300'), ('--timeout', '270', '330')):
        R.require(args.count(flag) == 1 and args[args.index(flag) + 1] == before, 'exact_time_only_template_delta')
        args[args.index(flag) + 1] = after
    template['purpose'] = 'FIRST_ACTUAL_SUBMISSION_AFTER_BOUNDS_REJECTION_NO_RESERVATION_NO_PAID_RETRY'
    template_path = CORRECTION / 'native-invocation.json'
    R.freeze(template_path, template)
    template_ref = R.ref(template_path)
    paths = (state / 'invocation.json', folder / 'invocation.json')
    before = [R.raw(p) for p in paths]
    R.require(before[0] == before[1], 'two_old_invocation_copies')
    original = json.loads(before[0])
    R.require(original['template'] == R.ref(old_template_path), 'old_template_bound')
    corrected = json.loads(before[0])
    for flag, old, new in (('--run-budget', '240', '300'), ('--timeout', '270', '330')):
        R.require(corrected['args'].count(flag) == 1 and corrected['args'][corrected['args'].index(flag) + 1] == old, 'exact_generated_delta')
        corrected['args'][corrected['args'].index(flag) + 1] = new
    corrected['template'] = template_ref
    R.freeze(CORRECTION / 'invocation-before.json', before[0])
    R.freeze(CORRECTION / 'receipt.json', dict(at=datetime.now(timezone.utc).isoformat(),
        original_resource=R.ref(P.RESOURCE), runtime=R.ref(Path(__file__).resolve()),
        failure=R.ref(failure_path), old_template=R.ref(old_template_path), corrected_template=template_ref,
        old_invocation=R.ref(CORRECTION / 'invocation-before.json'),
        new_invocation_sha256=R.sha(R.enc(corrected)), old37_consumed=True,
        no_intent_existed=True, model_calls_before_correction=0, paid_retry=False,
        authority_budget_permissions_and_frozen_target_unchanged=True))
    runner, _ = R.retained_after_migration(entry, v['qualified_live_manifest'])
    target = HERE / 'review/manifest.json'
    old_window = runner['check_native_window']
    def reserve(root, directory, path, value):
        with runner['R'].locked(P.CONTROL.parent.parent / '.native-call-reservations.lock'):
            _, g, _, inv = P.validate()
            R.require(len(inv) == 37 and directory == P.CONTROL and path == P.INTENT, 'one_first_reservation')
            R.require(value['unit'] == 'qf-native-' + P.RUN and value['authorization_ref'] == 'manifest-sha256:' + R.ref(target)['sha256'], 'frozen_target')
            actual = json.loads(R.raw(path.parent / 'invocation.json'))
            R.require(actual == corrected, 'exact_corrected_invocation')
            for flag, wanted in (('--max-turns', '6'), ('--run-budget', '300'), ('--timeout', '330')):
                R.require(actual['args'].count(flag) == 1 and actual['args'][actual['args'].index(flag) + 1] == wanted, 'actual_bounds')
            R.require('--property=ProtectSystem=strict' in actual['args'] and '--property=ProtectHome=yes' in actual['args'], 'retained_permissions')
            g.quiet(ROOT, {'run_id': P.RUN, 'control': str(P.CONTROL.relative_to(ROOT))})
            runner['R'].freeze(path, {**value, 'resource_revision': R.ref(P.RESOURCE), 'first_submission_correction': R.ref(CORRECTION / 'receipt.json')})
            return True
    def window(directory):
        old_window(directory)
        P.validate()
    runner['reserve_native'], runner['check_native_window'] = reserve, window
    with runner['R'].locked(P.CONTROL.parent.parent / '.lock'):
        P.validate()
        R.require(not P.INTENT.exists(), 'no_competing_first_submission')
        for path, data in zip(paths, before):
            R.require(R.raw(path) == data, 'owned_invocation_CAS')
            atomic(path, R.enc(corrected))
        try:
            receipt, final = runner['native'](ROOT, folder, template_ref, R.checked(v['request']).decode(),
                'manifest-sha256:' + R.ref(target)['sha256'], P.RUN, max_turns=6, control_dir=P.CONTROL)
            outcome = dict(status='NATIVE_CAPTURE_NOT_ACCEPTANCE', receipt=R.ref(receipt), native_final=final)
        except Exception as exc:
            outcome = dict(status=getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'), error=str(exc), automatic_retry=False)
        R.freeze(CORRECTION / 'outcome.json', outcome)
        print(json.dumps(outcome, ensure_ascii=False))

if __name__ == '__main__':
    run()
