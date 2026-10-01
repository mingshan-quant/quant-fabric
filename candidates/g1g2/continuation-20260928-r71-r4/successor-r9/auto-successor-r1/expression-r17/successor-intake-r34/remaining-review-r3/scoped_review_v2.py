"""One new bounded residual review; never reuse or erase the timed-out debit."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import types
import json
from pathlib import Path
import subprocess
import time

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
STATE = ROOT / '09_configs/research_settlement_receiver_state'
CONTROL = STATE / 'scoped-review-successor11-residual'
RUN_ID = 'successor11-remaining-facts-r3-qual'
REVISION = CONTROL / 'resource-v2.json'
PREPARED_V1 = CONTROL / 'resource.json'
INTENT = CONTROL / 'native-attempts/acceptor/launch-intent.json'
EVENT = '3b686522452ddc04817d9c0f3a2281c69c4e131c32ebe6fb8731d4ebbc9dc02e'
REPORT = PARENT / 'receiver-freeze-r2/runs' / EVENT / 'receiver-source-r34'
TARGET = REPORT / 'qualification/manifest.json'
TARGET_PIN = '8393ccf3eb537e4ded14371088e164dcf89bf6d1726278ca7fdadc0438898eaf'
PARENT_RESOURCE = STATE / 'resource-revisions/receiver-source-r34-r2/revision.json'
PARENT_RESOURCE_PIN = '82840a711b1daf1102afdcc0c4faadcb90b9ef88b9ce831a3ca4734a745bf0fb'
LIMITS = dict(historical_debits=55, additional_calls=1, global_total=56,
              parallel=1, paid_retries=0, max_turns=40, run_seconds=450, timeout=480)


def require(ok, reason):
    if not ok:
        raise ValueError('residual_review:' + reason)


def load(path, pin):
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 2097152,
            'module_physical_bound')
    source = path.read_bytes()
    require(len(source) <= 2097152 and hashlib.sha256(source).hexdigest() == pin, 'module_identity')
    mod = types.ModuleType('_residual_' + path.stem)
    mod.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), mod.__dict__)
    return mod


def runtime():
    guard = load(PARENT / 'bounded_receiver_resource34_r2.py',
                 '84b8c7b3a53a5431744ce7e730cd4dc02f11b153f02ad310a6c0eb8399ee6fee')
    relay = load(PARENT / 'relay-continuation-r37/research_settlement_relay_r37.py',
                 '3cdd5e05e80b36623bee8263ab8714e1fcc1bcdd5ac0816a6a78a9022f2f16d1')
    runner = load(PARENT / 'runner-fresh-process-r36/research_settlement_runner_r36.py',
                  '798245536b904c13b25ce047eaf7617093563f94bfef33d876adf0e229991c1a')
    runner.R = relay
    original = guard.module(ROOT, dict(path=str(guard.ORIGINAL_GUARD), sha256=guard.ORIGINAL_GUARD_SHA))
    return guard, relay, runner, original


def prepare():
    guard, R, _, original = runtime()
    require(not REVISION.exists() and not INTENT.exists(), 'prepared_once')
    context = guard.validate(ROOT, dict(path=str(PARENT_RESOURCE.relative_to(ROOT)),
                                      sha256=PARENT_RESOURCE_PIN), observe=True)
    guard.actor(ROOT, context)
    guard.quiet(context, 'acceptor')
    inventory = original.inventory(ROOT)
    require(len(inventory) == 55, 'exact_historical_55')
    history = [guard.reference(ROOT, ROOT / path) for path in sorted(inventory)]
    require(guard.reference(ROOT, TARGET)['sha256'] == TARGET_PIN, 'original_target')
    upper = guard.decode(guard.checked(ROOT, context['revision']['upper_config']))
    now = datetime.now(timezone.utc)
    deadline = min(now + timedelta(hours=3), datetime.fromisoformat(upper['expires_at']))
    require(now < deadline, 'valid_upper_delegation')
    require(CONTROL.is_dir() and CONTROL.stat().st_mode & 0o777 == 0o700, 'existing_protected_control')
    require(guard.reference(ROOT, PREPARED_V1)['sha256'] ==
            '19fb5f8a415e0bfa5a7516088b5032ce47396e319a75ddaae89b86f09ae603a8', 'prepared_v1_preserved')
    (INTENT.parent).mkdir(mode=0o700, parents=True, exist_ok=True)
    resource = dict(schema_version='remaining_independent_review_resource_v1',
        mission=guard.MISSION, at=now.isoformat(), expires_at=deadline.isoformat(),
        quantity_basis=guard.decode(guard.raw(PARENT_RESOURCE))['quantity_basis'],
        prepared_unlaunched_preimage=guard.reference(ROOT, PREPARED_V1),
        limits=LIMITS, owner_source=context['revision']['owner_source'],
        upper_config=context['revision']['upper_config'], parent_resource=guard.reference(ROOT, PARENT_RESOURCE),
        historical_intents=history, original_manifest=guard.reference(ROOT, TARGET),
        original_withheld=guard.reference(ROOT, REPORT / 'acceptor/DISPOSITION.json'),
        request=guard.reference(ROOT, HERE / 'request.txt'), runtime=guard.reference(ROOT, Path(__file__)),
        purpose='REMAINING_FACTS_NEW_SCOPED_REVIEW_NOT_RESTART_OR_AUTOMATIC_RETRY',
        old_attempt_preserved=True, economic_allocation=False, refund=False,
        automatic_retry=False, registration=False, production_config_changed=False)
    guard.freeze(REVISION, resource)
    guard.freeze(HERE / 'resource-readback.json', resource)
    print(json.dumps(dict(resource=guard.reference(ROOT, REVISION), limits=LIMITS, paid_call=False)))


def validate():
    guard, R, runner, original = runtime()
    resource = guard.decode(guard.raw(REVISION))
    require(set(resource) == {'schema_version','mission','at','expires_at','quantity_basis','limits',
        'owner_source','upper_config','parent_resource','historical_intents','original_manifest',
        'original_withheld','request','runtime','purpose','old_attempt_preserved','economic_allocation',
        'refund','automatic_retry','registration','production_config_changed','prepared_unlaunched_preimage'}
        and resource['schema_version'] == 'remaining_independent_review_resource_v1'
        and resource['mission'] == guard.MISSION and resource['old_attempt_preserved'] is True
        and all(resource[k] is False for k in ('economic_allocation','refund','automatic_retry',
            'registration','production_config_changed'))
        and resource['limits'] == LIMITS and resource['runtime'] == guard.reference(ROOT, Path(__file__)),
            'frozen_resource_runtime')
    require(resource['original_manifest'] == dict(path=str(TARGET.relative_to(ROOT)), sha256=TARGET_PIN),
            'exact_original_target')
    for reference in [resource[k] for k in ('owner_source','upper_config','parent_resource',
                      'original_manifest','original_withheld','request','runtime','prepared_unlaunched_preimage')] + resource['historical_intents']:
        guard.checked(ROOT, reference)
    upper = guard.decode(guard.checked(ROOT, resource['upper_config']))
    require(resource['owner_source'] == upper['authorization']['source']
            and upper['authorization']['mission'] == guard.MISSION, 'delegation_identity')
    now = datetime.now(timezone.utc)
    require(datetime.fromisoformat(resource['at']) <= now < datetime.fromisoformat(resource['expires_at'])
            <= datetime.fromisoformat(upper['expires_at']), 'finite_window')
    history = {x['path'] for x in resource['historical_intents']}
    require(len(history) == 55 and str(INTENT.relative_to(ROOT)) not in history, 'old_debits_unchanged')
    inventory = original.inventory(ROOT)
    require(history <= set(inventory) and set(inventory) - history <= {str(INTENT.relative_to(ROOT))}
            and len(inventory) <= 56, 'exact_global_inventory')
    parent = guard.decode(guard.raw(PARENT_RESOURCE))
    context = guard.authority(ROOT, parent['source_manifest'])
    h, verifier, registry = context[1:]
    verifier._accepted(h, registry, ROOT, ROOT / parent['manifest']['path'])
    return guard, R, runner, original, resource


def run(observe=False):
    guard, R, runner, original, resource = validate()
    folder = HERE / 'native'
    template_ref = guard.NATIVE_TEMPLATE
    template = guard.decode(guard.checked(ROOT, template_ref))['args'].copy()
    for flag, value in (('--max-turns','40'), ('--run-budget','450'), ('--timeout','480')):
        require(template.count(flag) == 1, 'native_profile_flag')
        template[template.index(flag) + 1] = value
    request_bytes = guard.checked(ROOT, resource['request'])
    request = request_bytes.decode('utf-8')
    authorization = 'manifest-sha256:' + TARGET_PIN
    args, unit = runner.inline_arguments(ROOT, folder, template, request, authorization, RUN_ID, 40)
    invocation = dict(args=args, template=template_ref, request_sha256=R.sha(request.encode()),
                      automatic_from_settlement=False)
    if not observe:
        with R.locked(STATE / '.native-call-reservations.lock'):
            validate()
            require(not INTENT.exists(), 'never_repeat_paid_review')
            guard.quiet({'purposes': {'acceptor': {
                'wrapper_unit': 'qf-residual-review-successor11-r3.service'}}}, 'acceptor')
            folder.mkdir(exist_ok=False)
            guard.freeze(folder / 'request.txt', request.encode())
            guard.freeze(folder / 'invocation.json', invocation)
            guard.freeze(INTENT.parent / 'invocation.json', invocation)
            guard.freeze(INTENT, dict(at=R.now(), unit=unit, authorization_ref=authorization,
                status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', resource_revision=guard.reference(ROOT, REVISION)))
            submitted = subprocess.run(args, capture_output=True, text=True, timeout=20)
            guard.freeze(folder / 'submission.json', dict(exit_code=submitted.returncode,
                stdout=submitted.stdout[-4000:], stderr=submitted.stderr[-4000:]))
            require(submitted.returncode == 0, 'submission_failure_preserved')
    else:
        require(INTENT.exists() and guard.decode(guard.raw(folder / 'invocation.json')) == invocation,
                'observe_existing_exact_request')
    deadline = time.monotonic() + 510
    while not list((folder / 'capture').glob('*/*/receipt.json')):
        require(time.monotonic() < deadline, 'receipt_pending_observe_only')
        state = subprocess.run(['systemctl','is-active',unit+'.service'], capture_output=True, text=True, timeout=8)
        require(state.stdout.strip() in {'active','activating','deactivating'}, 'unit_ended_without_receipt')
        time.sleep(3)
    try:
        receipt, result, proof = runner.inline_capture(ROOT, folder, invocation)
        guard.freeze(folder / 'capture-proof.json', proof)
        outcome = dict(status='NATIVE_SUCCESS_NOT_ACCEPTANCE' if proof['native_success'] else 'NATIVE_FAILURE_PRESERVED',
            receipt=guard.reference(ROOT, receipt), independent_text=result['text'] if result else None,
            signature_checked=False, allocation_registered=False, automatic_retry=False)
    except Exception as exc:
        outcome = dict(status='NATIVE_CAPTURE_FAILURE_PRESERVED', error=type(exc).__name__+':'+str(exc),
                       signature_checked=False, allocation_registered=False, automatic_retry=False)
    guard.freeze(folder / 'outcome.json', outcome)
    print(json.dumps(outcome, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare','run','observe','validate'])
    mode = parser.parse_args().mode
    if mode == 'prepare':
        prepare()
    elif mode == 'validate':
        _, _, _, _, value = validate()
        print(json.dumps(dict(valid=True, resource=value, paid_call=False)))
    else:
        run(mode == 'observe')
