"""Consume genuine independent acceptance; CAS config, preserve original FAIL."""
import argparse
import hashlib
import json
import os
import time
import operating_entry as E
import prepare_operation as P
import recovery_binding as B


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--deploy',action='store_true');args=parser.parse_args()
    guard=E.module(E.HERE/'operating_resource.py',E.GUARD_PIN,'r15_deploy_guard')
    revision_ref=P.ref(E.ROOT/guard.REVISION)
    context=guard.validate(E.ROOT,revision_ref)
    h,adapter,registry,_=context['trust']
    sig,rowraw=adapter._accepted(h,registry,E.ROOT,E.ROOT/context['revision']['manifest']['path'])
    row=json.loads(rowraw)
    P.freeze(E.HERE/'review-r16/canonical-row.json',row)
    P.freeze(E.HERE/'review-r16/actor-receipt.json',dict(signature=sig,
        registry_readback=P.ref(E.HERE/'review-r16/canonical-row.json')))
    guard.actor(E.ROOT,context['revision'],context['trust'])
    if not args.deploy:
        print(json.dumps(dict(actor=P.ref(E.HERE/'review-r16/actor-receipt.json'),deployed=False)));return
    state=E.ROOT/guard.STATE;active=E.ROOT/'09_configs/research_settlement_receiver.json'
    marker=E.HERE/'review-r16/deployment.json'
    with guard.locked(state/'.lock'),guard.locked(state/'.native-call-reservations.lock'):
        context=guard.validate(E.ROOT,revision_ref)
        candidate=P.raw(E.HERE/'candidate-config.json');value=json.loads(candidate)
        expected=dict(json.loads(guard.checked(E.ROOT,context['revision']['manifest']))['receiver_operating_config'],
            operating_resource_revision=revision_ref)
        if value!=expected:raise ValueError('candidate_not_complete_signed_config')
        if marker.exists():
            if P.raw(active)!=candidate:raise ValueError('existing_deployment_drift')
            print(json.dumps(dict(deployment=P.ref(marker),replay=False)));return
        proof=json.loads(P.raw(E.HERE/'pre-native-recovery.json'))
        B.verify(proof,require_fresh=True)
        before=P.raw(active)
        before_ref=dict(path=str(active.relative_to(E.ROOT)),sha256=hashlib.sha256(before).hexdigest())
        if before_ref['sha256']!=P.CONFIG_PIN:raise ValueError('preimage_identity')
        P.freeze(E.HERE/'review-r16/deployment-intent.json',dict(before=before_ref,
            candidate=P.ref(E.HERE/'candidate-config.json'),acceptance=P.ref(E.HERE/'review-r16/actor-receipt.json')))
        temp=active.with_name('.receiver-r15-'+str(os.getpid()));started=False
        try:
            with temp.open('xb') as stream:
                stream.write(candidate);stream.flush();os.fsync(stream.fileno())
            os.chmod(temp,active.stat().st_mode&0o777)
            context=guard.validate(E.ROOT,revision_ref)
            B.verify(proof,require_fresh=True)
            guard.actor(E.ROOT,context['revision'],context['trust'])
            if P.raw(active)!=before:raise ValueError('immediate_config_cas')
            os.replace(temp,active);started=True
            if P.raw(active)!=candidate:raise ValueError('config_readback')
            runner,_=E.retained()
            runner['R'].validate_config(E.ROOT,value,context['event']['policy'])
            B.verify(proof,require_fresh=True)
            P.freeze(marker,dict(status='CONFIG_DEPLOYED_PENDING_TYPED_ENGINEERING_RESUME',
                before=P.ref(E.HERE/'config-before.json'),after=P.ref(active),
                acceptance=P.ref(E.HERE/'review-r16/actor-receipt.json'),
                original_failure=proof['bindings']['completion'],database_restored=False,
                services_restarted=False,economic_dispatch=False))
        except Exception as exc:
            restored=False
            attempt=state/B.EVENT/'repairs/choices-r16'
            if started and P.raw(active)==candidate and not attempt.exists():
                with temp.open('xb') as stream:
                    stream.write(before);stream.flush();os.fsync(stream.fileno())
                os.chmod(temp,active.stat().st_mode&0o777)
                if P.raw(active)!=candidate or attempt.exists():raise ValueError('rollback_cas_conflict') from exc
                os.replace(temp,active);restored=P.raw(active)==before
                if not restored:raise ValueError('rollback_readback_failed') from exc
            P.freeze(E.HERE/'review-r16'/('rollback-'+str(time.time_ns())+'.json'),
                dict(error=type(exc).__name__+':'+str(exc),writes_started=started,
                    rollback_restored=restored,current=P.ref(active),original_failure_preserved=True))
            raise
        finally:temp.unlink(missing_ok=True)
    print(json.dumps(dict(deployment=P.ref(marker),builder_signed=False)))


if __name__=='__main__':main()

