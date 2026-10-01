"""Use the retained native transport once; observe never submits another call."""
import argparse
import json
from pathlib import Path
import time
import operating_entry as entry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--observe', action='store_true')
    args = parser.parse_args()
    runner, _ = entry.retained()
    guard = entry.module(entry.HERE / 'operating_resource.py', entry.GUARD_PIN, 'operating_resource_r14')
    root, here = entry.ROOT, entry.HERE
    revision_path = root / guard.REVISION
    revision_ref = runner['reference'](root, revision_path)
    context = guard.validate(root, revision_ref, observe=args.observe)
    purpose = context['revision']['purposes']['qualification']
    control = root / purpose['control']
    intent = root / guard.intent_rel(purpose)
    if intent.exists() != args.observe:
        raise ValueError('existing_attempt_observe_only_or_missing_attempt')
    report = entry.BASE / 'independent-receiver-review-r14'
    template_ref = runner['reference'](root, here / 'native-invocation.json')
    request = runner['R'].raw(here / 'request-qualification.txt').decode()
    pending = []
    original_window = runner['check_native_window']

    def reserve(root, directory, path, value):
        result = guard.reserve(root, directory, path, value, revision_ref)
        pending[:] = [path, value]
        return result

    def window(directory):
        original_window(directory)
        guard.validate(root, revision_ref)
        if pending:
            guard.submission_window(root, directory, pending[0], pending[1], revision_ref)

    runner['reserve_native'] = reserve
    runner['check_native_window'] = window
    with runner['R'].locked(root / guard.STATE / '.lock'):
        runner['protected'](root, control)
        candidate = runner['R'].raw(here / 'candidate-config.json')
        runner['R'].freeze(control / 'config.json', candidate)
        runner['R'].freeze(control / 'received.json', dict(config_sha256=runner['R'].sha(candidate),
            operating_resource_revision=revision_ref, manifest=context['revision']['manifest'],
            builder_initiated_engineering_review=True, economic_dispatch=False))
        try:
            receipt, final = runner['native'](root, report, template_ref, request,
                'manifest-sha256:' + context['revision']['manifest']['sha256'], purpose['run_id'],
                max_turns=48, control_dir=control)
            outcome = dict(status='NATIVE_EXIT0_CAPTURED_NOT_ACCEPTANCE',
                receipt=runner['reference'](root, receipt), native_final=final)
        except Exception as exc:
            outcome = dict(status=getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'),
                error=type(exc).__name__ + ':' + str(exc)[:2000], paid_retry=False,
                qualification_acceptance=False)
        runner['R'].freeze(control / ('observation-' + str(time.time_ns()) + '.json'), outcome)
        print(json.dumps(outcome, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
