"""One guarded qualification of the frozen receiver; not deployment or allocation."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'receiver-freeze-r2'
RESOURCE = ROOT / '09_configs/research_settlement_receiver_state/resource-revisions/receiver-source-r34-r2/revision.json'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def legacy_main(preflight_only=False):
    path = HERE.parent / 'rollout-r18/resource_runtime.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != 'a59dc83a647163c8c6fbe98b9e1a5f8329476d8246765dcd46a5c4a5e49644ea':
        raise ValueError('immutable_original_r18_transport_identity')
    prior = load(path, '_accepted_native_transport34')
    R = prior
    config = json.loads(R.raw(OUT / 'receiver-config.proposed.json'))
    R.require(config['operating_resource_revision'] == R.ref(RESOURCE), 'qualified_resource_identity')
    revision = json.loads(R.raw(RESOURCE))
    guard_path = ROOT / config['operating_resource_guard']['path']
    R.require(R.ref(guard_path) == config['operating_resource_guard'], 'frozen_guard_bytes')
    guard = load(guard_path, '_bounded_receiver34_guard')
    context = guard.validate(ROOT, R.ref(RESOURCE))
    purpose = revision['purposes']['qualification']
    control = ROOT / purpose['control']
    intent = control / 'native-attempts/acceptor/launch-intent.json'
    R.require(not intent.exists(), 'one_qualification_no_paid_retry')
    entry, _ = R.retained()
    runner, _ = R.retained_after_migration(entry, revision['source_manifest'])
    if preflight_only:
        guard.quiet(context, 'qualification')
        print(json.dumps(dict(status='REAL_ENTRY_PREFLIGHT_ONLY',
            manifest=revision['manifest'], historical_debits=len(context['inventory']),
            paid_call=False, control_created=False, active_config_changed=False)))
        return
    pending = []

    def reserve(root, directory, path, value):
        R.require(directory == control and path == intent, 'exact_qualification_control')
        result = guard.reserve(root, directory, path, value, R.ref(RESOURCE))
        pending[:] = [path, value]
        return result

    old_window = runner['check_native_window']

    def window(directory):
        old_window(directory)
        R.require(directory == control and pending, 'reserved_qualification_window')
        guard.submission_window(ROOT, directory, pending[0], pending[1], R.ref(RESOURCE))

    runner['reserve_native'], runner['check_native_window'] = reserve, window
    with runner['R'].locked(ROOT / '09_configs/research_settlement_receiver_state/.lock'):
        runner['protected'](ROOT, control)
        runner['R'].freeze(control / 'config.json', config)
        runner['R'].freeze(control / 'received.json', dict(config_sha256=R.sha(R.enc(config)),
            economic_allocation=False,
            resource=R.ref(RESOURCE), target=revision['manifest'],
            receiving_time_semantics='NEW_QUALIFICATION_NOT_HISTORICAL_EVENT_OR_RESOURCE_GRANT'))
        try:
            receipt, final = runner['native'](ROOT, ROOT / config['reports'] / 'receiver-qualification',
                config['acceptor_invocation'], R.raw(OUT / 'qualification-request.txt').decode(),
                'manifest-sha256:' + revision['manifest']['sha256'], purpose['run_id'],
                max_turns=purpose['max_turns'], control_dir=control)
            outcome = dict(status='NATIVE_CAPTURE_NOT_ACCEPTANCE', receipt=R.ref(receipt), native_final=final)
        except Exception as exc:
            outcome = dict(status=getattr(exc, 'status', 'NATIVE_FAILURE_PRESERVED'),
                           error=type(exc).__name__ + ':' + str(exc), automatic_paid_retry=False)
        R.freeze(OUT / 'qualification-native-outcome.json', outcome)
        print(json.dumps(outcome, ensure_ascii=False))


def main(preflight_only=False, epoch_config=None, epoch_config_sha256=None):
    global OUT, RESOURCE
    if epoch_config is None:
        print(json.dumps(dict(status='INERT_MAIN_FROZEN_EPOCH_REQUIRED', paid_calls=0)))
        return
    if (epoch_config.resolve() != epoch_config or not epoch_config.is_relative_to(HERE.parent / 'freeze')
            or epoch_config.stat().st_size > 2097152):
        raise ValueError('epoch_qualification_config_scope')
    data = epoch_config.read_bytes()
    if len(data) > 2097152 or hashlib.sha256(data).hexdigest() != epoch_config_sha256:
        raise ValueError('explicit_epoch_config_pin')
    config = json.loads(data)
    if 'receiving_epoch' not in config or 'receiving_continuation' in config:
        raise ValueError('epoch_qualification_mode')
    OUT, RESOURCE = epoch_config.parent, ROOT / config['operating_resource_revision']['path']
    if epoch_config != OUT / 'receiver-config.proposed.json':
        raise ValueError('epoch_config_name')
    guard_path = HERE / 'bounded_receiver_resource34_r2.py'
    if dict(path=str(guard_path.relative_to(ROOT)), sha256=hashlib.sha256(guard_path.read_bytes()).hexdigest()) != config['operating_resource_guard']:
        raise ValueError('epoch_qualification_guard')
    guard = load(guard_path, '_epoch_qualification_preflight')
    context = guard.validate(ROOT, config['operating_resource_revision'])
    if config != guard.actual_config(context, config['operating_resource_revision']) or OUT != (ROOT / context['revision']['manifest']['path']).parent:
        raise ValueError('epoch_qualification_target')
    legacy_main(preflight_only)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preflight-only', action='store_true')
    parser.add_argument('--epoch-config', type=Path)
    parser.add_argument('--epoch-config-sha256')
    args = parser.parse_args()
    main(args.preflight_only, args.epoch_config, args.epoch_config_sha256)
