"""Repair a pre-submission receiving record; reuse the charged, never-submitted intent once."""
import argparse
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
ROOT=Path('/opt/quant-fabric');HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('_r29_frozen_resource',HERE/'resource_runtime.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
R=P.R
def run(phase):
    entry,guard,v,inv=P.validate();number,turns=P.PHASES[phase]
    control=P.STATE/P.run_id(phase);oldintent=P.intent(phase)
    target=HERE/('review'if phase=='qualification'else'runtime-review')/'manifest.json'
    current=v['qualified_live_manifest']if phase=='qualification'else R.ref(HERE/'review/manifest.json')
    runner,_=R.retained_after_migration(entry,current)
    config=json.loads(R.checked(v['original_config']));config['expires_at']=v['expires_at'];config['authorization']['native_max_calls']=37;config['operating_resource_revision']=R.ref(P.RESOURCE)
    expected={'resource':R.ref(P.RESOURCE),'target':R.ref(target),'phase':phase,'config_sha256':R.sha(R.enc(config))}
    with runner['R'].locked(P.STATE.parent/'.lock'):
        runner['protected'](ROOT,control);runner['R'].freeze(control/'config.json',R.enc(config))
        receiving=control/'received.json'
        if receiving.exists()and 'config_sha256'not in json.loads(R.raw(receiving)):
            # Preserve the erroneous record and publish a hash-bound correction, not a fake old success.
            original=json.loads(R.raw(receiving));R.require(original=={k:expected[k]for k in('resource','target','phase')},'only_missing_binding_field')
            R.require(phase=='qualification'and len(inv)==36 and oldintent.exists(),'exact_charged_prelaunch')
            for p in(oldintent.parent/'submission.json',HERE/'native'/phase/'submission.json'):
                R.require(not p.exists(),'no_prior_submission')
            R.require(not list((HERE/'native'/phase/'capture').glob('*/*/receipt.json')),'no_prior_capture')
            failure=HERE/'outcome-qualification.json';R.require(json.loads(R.raw(failure))['error']=="'config_sha256'",'actual_prelaunch_failure')
            preimage=control/'received-pre-submission-failure.json';R.freeze(preimage,R.raw(receiving))
            correction=control/'received-correction.json'
            R.freeze(correction,{'at':datetime.now(timezone.utc).isoformat(),'old':R.ref(preimage),
                'new_sha256':R.sha(R.enc(expected)),'adapter':R.ref(Path(__file__).resolve()),
                'first_submission_only':True,'old_intent_charged':R.ref(oldintent),'refund':False,
                'permissions_or_limits_changed':False,'original_failure':R.ref(failure)})
            # The controller record, not the historical failure, is replaced after its durable custody mapping.
            import os
            temp=receiving.with_name('.received-correction.tmp')
            with temp.open('xb')as f:f.write(R.enc(expected));f.flush();os.fsync(f.fileno())
            R.require(R.raw(receiving)==R.raw(preimage),'receiving_CAS');os.replace(temp,receiving)
            fd=os.open(control,os.O_RDONLY);os.fsync(fd);os.close(fd)
        else:runner['R'].freeze(receiving,R.enc(expected))
        original_window=runner['check_native_window']
        def window(folder):original_window(folder);P.validate()
        def reserve(root,folder,path,value):
            with runner['R'].locked(P.STATE.parent/'.native-call-reservations.lock'):
                _,g,res,inventory=P.validate()
                R.require(folder==control and path==oldintent and value['unit']=='qf-native-'+P.run_id(phase)
                    and value['authorization_ref']=='manifest-sha256:'+R.ref(target)['sha256'],'same_exact_bound_invocation')
                args=json.loads(R.raw(path.parent/'invocation.json'))['args']
                for flag,wanted in(('--max-turns',turns),('--run-budget',240),('--timeout',270)):
                    R.require(args.count(flag)==1 and args[args.index(flag)+1]==str(wanted),'retained_native_limits')
                R.require('--property=ProtectSystem=strict'in args and '--property=ProtectHome=yes'in args,'retained_native_permissions')
                g.quiet(ROOT,{'run_id':P.run_id(phase),'control':str(control.relative_to(ROOT))})
                if path.exists():
                    R.require(phase=='qualification'and len(inventory)==36 and not(path.parent/'submission.json').exists(),'never_submitted_charged_intent')
                    recovery=path.parent/'first-submission-recovery-intent.json';R.require(not recovery.exists(),'no_automatic_submission_retry')
                    R.freeze(recovery,{'at':datetime.now(timezone.utc).isoformat(),'charged_intent':R.ref(path),
                        'receiving_correction':R.ref(control/'received-correction.json'),'adapter':R.ref(Path(__file__).resolve()),
                        'invocation':R.ref(path.parent/'invocation.json'),'additional_debit':False,'first_submission_not_paid_retry':True})
                    return True
                R.require(len(inventory)==number-1,'one_new_phase_only')
                R.freeze(path,{**value,'resource_revision':R.ref(P.RESOURCE)});return True
        runner['reserve_native']=reserve;runner['check_native_window']=window
        try:
            receipt,text=runner['native'](ROOT,HERE/'native'/phase,R.ref(HERE/'native-invocation.json'),
                R.raw(HERE/('request-'+phase+'.txt')).decode(),'manifest-sha256:'+R.ref(target)['sha256'],P.run_id(phase),max_turns=turns,control_dir=control)
            out={'status':'NATIVE_CAPTURE_NOT_ACCEPTANCE','receipt':R.ref(receipt),'native_final':text}
        except Exception as exc:out={'status':getattr(exc,'status','NATIVE_FAILURE_PRESERVED'),'error':str(exc),'automatic_retry':False}
        R.freeze(HERE/('outcome-'+phase+'-r2.json'),out);print(json.dumps(out,ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=list(P.PHASES),required=True);a=p.parse_args();run(a.phase)
