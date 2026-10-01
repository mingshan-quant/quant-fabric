"""Consume an actual Hermes signature, then CAS one receiver configuration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import operating_entry as E
import prepare_operation as P


def candidate_bound(guard, revision_ref):
    context = guard.validate(E.ROOT, revision_ref)
    manifest_body = guard.decode(guard.checked(E.ROOT, context['revision']['manifest']))
    candidate = P.raw(E.HERE / 'candidate-config.json')
    value = guard.decode(candidate)
    if (value.get('operating_resource_revision') != revision_ref
            or {k: v for k, v in value.items() if k != 'operating_resource_revision'}
            != manifest_body['receiver_operating_config']):
        raise ValueError('candidate_not_signed_complete_config')
    guard.actor(E.ROOT, context['revision'], context['trust'])
    return context, candidate


def quiet():
    units = subprocess.run(['systemctl','list-units','qf-native-*','qf-settlement-*',
        '--state=active,activating,deactivating','--no-legend','--plain','--no-pager'],
        check=True,capture_output=True,text=True,timeout=5).stdout
    jobs = subprocess.run(['systemctl','list-jobs','--no-legend','--plain','--no-pager'],
        check=True,capture_output=True,text=True,timeout=5).stdout
    if units.strip() or any('qf-native-' in row or 'qf-settlement-' in row for row in jobs.splitlines()):
        raise ValueError('active_or_queued_native_or_receiver_during_config_switch')


def preimage(active):
    before = P.raw(active)
    if hashlib.sha256(before).hexdigest() != P.CONFIG_PIN:
        raise ValueError('preimage_identity')
    return before


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--deploy', action='store_true')
    args = parser.parse_args()
    guard = E.module(E.HERE / 'operating_resource.py', E.GUARD_PIN, 'frozen_operating_resource_r14')
    revision_ref = P.ref(E.ROOT / guard.REVISION)
    context = guard.validate(E.ROOT, revision_ref)
    h, adapter, registry, _ = context['trust']
    manifest = E.ROOT / context['revision']['manifest']['path']
    sig, event_raw = adapter._accepted(h, registry, E.ROOT, manifest)
    row = json.loads(event_raw)
    P.freeze(E.HERE / 'review-r14/canonical-row.json', row)
    P.freeze(E.HERE / 'review-r14/actor-receipt.json', dict(signature=sig,
        registry_readback=P.ref(E.HERE / 'review-r14/canonical-row.json')))
    guard.actor(E.ROOT, context['revision'], context['trust'])
    if not args.deploy:
        print(json.dumps(dict(actor_receipt=P.ref(E.HERE / 'review-r14/actor-receipt.json'),
            canonical_event=row['event_id'], builder_signed=False, deployed=False)))
        return
    state = E.ROOT / guard.STATE
    active = E.ROOT / '09_configs/research_settlement_receiver.json'
    pending_event = state / context['event']['event_id']
    marker = E.HERE / 'review-r14/deployment.json'
    # The observer takes the state fence before the native reservation fence.
    with guard.locked(state / '.lock'), guard.locked(state / '.native-call-reservations.lock'):
        context, candidate = candidate_bound(guard, revision_ref)
        if marker.exists():
            deployed = json.loads(P.raw(marker))
            if P.ref(active) != deployed['after'] or P.raw(active) != candidate:
                raise ValueError('existing_deployment_drift')
            print(json.dumps(dict(status='EXISTING_DEPLOYMENT_READ_BACK_NO_REPLAY', deployment=P.ref(marker))))
            return
        before = preimage(active)
        if pending_event.exists():
            raise ValueError('preimage_or_event_receiver_race')
        quiet()
        proof = json.loads(P.raw(E.HERE / 'completed-repair-retirement.json'))
        for name in ('instruction','completion','registration','reconciliation','signature','original_failure'):
            guard.checked(E.ROOT,proof[name])
        before_ref = dict(path=str(active.relative_to(E.ROOT)), sha256=hashlib.sha256(before).hexdigest())
        P.freeze(E.HERE / 'review-r14/deployment-intent.json', dict(before=before_ref,
            candidate=P.ref(E.HERE / 'candidate-config.json'), acceptance=P.ref(E.HERE / 'review-r14/actor-receipt.json'),
            at=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
            source21_changed=False,database_restored=False,research_dispatch=False))
        temporary = active.with_name('.receiver-r14-' + str(os.getpid()))
        writes_started = False
        try:
            with temporary.open('xb') as stream:
                stream.write(candidate);stream.flush();os.fsync(stream.fileno())
            os.chmod(temporary,active.stat().st_mode & 0o777)
            fresh, latest_candidate = candidate_bound(guard, revision_ref)
            quiet()
            guard.actor(E.ROOT, fresh['revision'], fresh['trust'])
            if latest_candidate != candidate or P.raw(active) != before or pending_event.exists():
                raise ValueError('immediate_config_cas')
            os.replace(temporary,active);writes_started=True
            if P.raw(active) != candidate:
                raise ValueError('config_readback')
            # Load the exact original checked consumers; validate metadata only.
            runner,_ = E.retained()
            runner['R'].validate_config(E.ROOT,json.loads(candidate),context['event']['policy'])
            if runner['R'].repair_pending(E.ROOT,json.loads(candidate),json.loads(candidate)['runner']) is not None:
                raise ValueError('completed_repair_still_active')
            P.freeze(marker,dict(status='CONFIG_DEPLOYED_PENDING_NATURAL_OBSERVER_EVIDENCE',
                before=before_ref,after=P.ref(active),
                acceptance=P.ref(E.HERE / 'review-r14/actor-receipt.json'),
                at=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
                database_restored=False,services_restarted=False,task_dispatched_by_builder=False))
        except Exception as exc:
            rollback_restored = False
            if writes_started and P.raw(active)==candidate and not pending_event.exists():
                with temporary.open('xb') as stream:
                    stream.write(before);stream.flush();os.fsync(stream.fileno())
                os.chmod(temporary,active.stat().st_mode & 0o777)
                if P.raw(active) != candidate or pending_event.exists():
                    raise ValueError('rollback_cas_conflict') from exc
                os.replace(temporary,active)
                rollback_restored = P.raw(active) == before
                if not rollback_restored:
                    raise ValueError('rollback_readback_failed') from exc
            P.freeze(E.HERE / 'review-r14'/('rollback-'+str(time.time_ns())+'.json'),
                dict(error=type(exc).__name__+':'+str(exc),writes_started=writes_started,
                    current=P.ref(active),database_restored=False,pending_event=pending_event.exists(),
                    rollback_restored=rollback_restored))
            raise
        finally:
            temporary.unlink(missing_ok=True)
    print(json.dumps(dict(deployment=P.ref(marker),canonical_event=row['event_id'],
        natural_receiver_not_manually_triggered=True)))


if __name__=='__main__':main()
