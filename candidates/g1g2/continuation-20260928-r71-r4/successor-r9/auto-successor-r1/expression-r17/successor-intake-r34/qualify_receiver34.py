"""One guarded qualification of the frozen receiver; not deployment or allocation."""
import importlib.util
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'receiver-freeze'
RESOURCE = ROOT / '09_configs/research_settlement_receiver_state/resource-revisions/receiver-source-r34/revision.json'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def main():
    prior = load(HERE.parent / 'resource_runtime_r18.py', '_accepted_native_transport34')
    R = prior
    config = json.loads(R.raw(OUT / 'receiver-config.proposed.json'))
    R.require(config['operating_resource_revision'] == R.ref(RESOURCE), 'qualified_resource_identity')
    revision = json.loads(R.raw(RESOURCE))
    guard_path = ROOT / config['operating_resource_guard']['path']
    R.require(R.ref(guard_path) == config['operating_resource_guard'], 'frozen_guard_bytes')
    guard = load(guard_path, '_bounded_receiver34_guard')
    guard.validate(ROOT, R.ref(RESOURCE))
    purpose = revision['purposes']['qualification']
    control = ROOT / purpose['control']
    intent = control / 'native-attempts/acceptor/launch-intent.json'
    R.require(not intent.exists(), 'one_qualification_no_paid_retry')
    entry, _ = R.retained()
    runner, _ = R.retained_after_migration(entry, revision['source_manifest'])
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


if __name__ == '__main__':
    main()
