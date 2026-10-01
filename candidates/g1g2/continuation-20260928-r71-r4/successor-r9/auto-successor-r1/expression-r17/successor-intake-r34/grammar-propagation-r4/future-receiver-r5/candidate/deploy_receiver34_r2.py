"""CAS only the independently accepted Relay/config; never restore live databases."""
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'receiver-freeze-r2'
DAEMON = 'quant-fabric-self-operating-daemon.service'


def require(ok, reason):
    if not ok:
        raise ValueError('receiver_deployment:' + reason)


def raw(path):
    require(path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        data = stream.read(2097153)
    require(len(data) <= 2097152, 'bounded_file')
    return data


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()


def ref(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=sha(raw(path)))


def atomic(path, data, mode):
    require(path.resolve() == path, 'physical_target')
    temp = path.with_name(path.name + '.receiver-tmp-' + str(os.getpid()))
    try:
        with temp.open('xb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


def restore_owned(before, after, modes):
    # A later writer is never overwritten by this bounded rollback.
    for path, data in before.items():
        require(raw(path) in (data, after[path]), 'rollback_no_later_writer')
    for path, data in before.items():
        atomic(path, data, modes[path])
    require(all(raw(path) == data for path, data in before.items()), 'rollback_readback')


def load(path):
    spec = importlib.util.spec_from_file_location('_accepted_receiver_guard', path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def command(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=60)


def main(epoch_config=None, epoch_config_sha256=None):
    global OUT
    if epoch_config is None:
        print(json.dumps(dict(status='INERT_QUALIFIED_EPOCH_CONFIG_REQUIRED', production_writes=0)))
        return
    require(os.geteuid() == 0 and HERE.is_relative_to(ROOT / '04_reports'), 'authorized_Hub_only')
    require(epoch_config.resolve() == epoch_config
            and epoch_config.is_relative_to(HERE.parent / 'freeze')
            and epoch_config.name == 'receiver-config.proposed.json', 'epoch_deployer_config_scope')
    require(sha(raw(epoch_config)) == epoch_config_sha256, 'explicit_epoch_config_pin')
    OUT = epoch_config.parent
    config_path = ROOT / '09_configs/research_settlement_receiver.json'
    new_config = raw(OUT / 'receiver-config.proposed.json')
    config = json.loads(new_config)
    require('receiving_epoch' in config and 'receiving_continuation' not in config, 'epoch_deployer_mode')
    guard_path = ROOT / config['operating_resource_guard']['path']
    require(ref(guard_path) == config['operating_resource_guard'], 'candidate_guard_identity')
    guard = load(guard_path)
    context = guard.validate(ROOT, config['operating_resource_revision'])
    signature, event = guard.actor(ROOT, context)
    manifest = context['manifest']
    require(config == guard.actual_config(context, config['operating_resource_revision'])
            and OUT == (ROOT / context['revision']['manifest']['path']).parent
            and sha(new_config) == epoch_config_sha256, 'epoch_deployer_exact_target')
    require(manifest['candidate_deployed'] is False and manifest['resource_grant'] is False,
            'engineering_not_economic_authority')
    rows = {row['path']: row for row in manifest['files']}
    require(rows[str(Path(__file__).relative_to(ROOT))]['sha256'] == sha(raw(Path(__file__))),
            'independently_reviewed_deployer')
    mapping = manifest['receiver_runtime_installation']['relay']
    relay_path = ROOT / mapping['destination']
    require(relay_path == ROOT / '10_scripts/research_settlement_relay.py'
            and mapping['source'] == config['relay'], 'one_real_observer_entry')
    before = {config_path: raw(ROOT / manifest['receiver_config_preimage']['path']),
              relay_path: raw(ROOT / mapping['preimage']['path'])}
    after = {config_path: new_config, relay_path: raw(ROOT / config['relay']['path'])}
    require(sha(after[relay_path]) == mapping['sha256'] == config['relay']['sha256'], 'candidate_to_production')
    modes = {path: path.stat().st_mode & 0o777 for path in before}
    expected_intent = dict(schema_version='receiver_two_file_deployment_intent_v1',
        manifest=context['revision']['manifest'], signature=signature,
        before={str(p.relative_to(ROOT)): sha(v) for p, v in before.items()},
        after={str(p.relative_to(ROOT)): sha(v) for p, v in after.items()},
        helper=ref(Path(__file__)), database_restored=False, paid_call=False)
    intent_path = OUT / 'deployment-intent.json'
    recovering = intent_path.exists()
    if recovering:
        require(json.loads(raw(intent_path)) == expected_intent, 'same_deployment_recovery_identity')
        require(all(raw(path) in (before[path], after[path]) for path in before),
                'partial_recovery_no_later_writer')
    else:
        require(all(raw(path) == data for path, data in before.items()), 'original_two_file_CAS')
        guard.freeze(intent_path, expected_intent)
    if (OUT / 'deployment.json').exists():
        record = json.loads(raw(OUT / 'deployment.json'))
        require(record['manifest'] == context['revision']['manifest']
                and record['receiver_signature'] == signature
                and record['deployment_helper'] == ref(Path(__file__))
                and record['before'] == expected_intent['before']
                and record['after'] == expected_intent['after'], 'completed_record_identity')
        if all(raw(path) == data for path, data in after.items()):
            load(relay_path).epoch_authority(ROOT, config)
            command('systemctl', 'is-active', DAEMON)
            print(json.dumps(dict(deployment=ref(OUT / 'deployment.json'),
                                  replay=True, current_readback=True, no_new_dispatch=True)))
            return
        # A historical record may survive a failing fsync followed by rollback.
        # It stays auditable; it never prevents recovery or proves current state.
    receipt_path = (OUT / 'deployment.json' if not (OUT / 'deployment.json').exists()
                    else OUT / ('deployment-recovery-' + str(time.time_ns()) + '.json'))
    capacity = os.statvfs(ROOT)
    require(capacity.f_bavail * capacity.f_frsize >= 4294967296, 'capacity_floor')
    status = subprocess.run(['systemctl', 'is-active', DAEMON], capture_output=True,
                            text=True, timeout=10)
    require(status.returncode == 0 or (recovering and status.returncode == 3),
            'known_service_state_before_recovery')
    # No Worker interruption, ledger/database restoration, or API restart.
    started = False
    restart_allowed = all(raw(path) == data for path, data in before.items())
    try:
        command('systemctl', 'stop', DAEMON)
        with ExitStack() as stack:
            for path in (Path('/run/lock/quant-fabric-research-observer.lock'),
                         ROOT / '14_ledgers/.research_development_supply.lock',
                         ROOT / '14_ledgers/.research_program_admission.lock',
                         ROOT / '09_configs/research_settlement_receiver_state/.lock'):
                stream = stack.enter_context(path.open('a'))
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                context = guard.validate(ROOT, config['operating_resource_revision'])
                require(guard.actor(ROOT, context) == (signature, event), 'signature_still_current')
                guard.quiet(context, 'qualification')
                require(all(raw(path) in (before[path], after[path]) for path in before),
                        'fenced_original_or_owned_partial_CAS')
                started = True
                restart_allowed = False
                for path in (relay_path, config_path):
                    atomic(path, after[path], modes[path])
                require(all(raw(path) == data for path, data in after.items()), 'installed_exact_readback')
                # Preserve resource/old event and authenticate real installed identity.
                relay = load(relay_path)
                relay.epoch_authority(ROOT, config)
                command('systemctl', 'start', DAEMON)
                command('systemctl', 'is-active', DAEMON)
                restart_allowed = True
                record = dict(schema_version='receiver_source_deployment34_v1',
                    at=datetime.now(timezone.utc).isoformat(), manifest=context['revision']['manifest'],
                    receiver_signature=signature, registry_event_id=json.loads(event)['event_id'],
                    before={str(p.relative_to(ROOT)): sha(v) for p, v in before.items()},
                    after={str(p.relative_to(ROOT)): sha(v) for p, v in after.items()},
                    deployment_helper=ref(Path(__file__)), observer_entry='observer_candidate_bridge.reconcile',
                    paid_calls_submitted=0, manual_dispatch=False, database_restored=False,
                    old_event_rewritten=False, economic_allocation=False,
                    historical_observation_only=True, requires_current_readback=True,
                    service_active_after_switch=True,
                    runtime_independent_acceptance='PENDING_REAL_DEPLOYMENT_REVIEW')
                atomic(receipt_path, encode(record), 0o644)
            except BaseException:
                if started:
                    restart_allowed = False
                    stopped = True
                    try:
                        command('systemctl', 'stop', DAEMON)
                    except Exception as exc:
                        stopped = False
                        try:
                            guard.freeze(OUT / 'rollback-service-stop-failure.json',
                                dict(error=type(exc).__name__ + ':' + str(exc),
                                     rejected_candidate_restart=False, loaded_identity='NOT_VERIFIED'))
                        except Exception:
                            pass
                    restore_owned(before, after, modes)
                    restart_allowed = stopped
                raise
    finally:
        if restart_allowed:
            command('systemctl', 'start', DAEMON)
            command('systemctl', 'is-active', DAEMON)
    print(json.dumps(dict(deployment=ref(receipt_path),
                         runtime_independent_acceptance=False,
                         next_consumer='existing natural observer, not Main manual dispatch')))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--epoch-config', type=Path)
    parser.add_argument('--epoch-config-sha256')
    args = parser.parse_args()
    main(args.epoch_config, args.epoch_config_sha256)
