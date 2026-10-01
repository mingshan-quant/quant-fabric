"""Actual request custody and offline publication preflight; never dispatch."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import traceback

ROOT=Path('/opt/quant-fabric')
POLICY='economic-loop-c01-governed-successor-06'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--candidate-dir');ap.add_argument('--output',required=True)
    ap.add_argument('--history');ap.add_argument('--history-sha256')
    ap.add_argument('--expect',choices=['old_stopiteration','qualified'],required=True);args=ap.parse_args()
    sys.path.insert(0,str(ROOT/'10_scripts'))
    if args.candidate_dir:
        for name in ['research_development_materializer','research_development_publication']:
            path=Path(args.candidate_dir)/(name+'.py')
            spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
            sys.modules[name]=mod;spec.loader.exec_module(mod)
    import research_development_supply as s
    import research_development_publication as pub
    import research_development_materializer as mat
    import deterministic_validator_metadata_artifact_producer as producer
    from deterministic_hypothesis_dsl import validate_execution_contract
    q=ROOT/'11_packages/research_supply'/POLICY
    protected=[q/n for n in ['policy.json','publication.json','registration-intent.json','initial-material.json',
                             'requests/001/request.json','requests/001/decision.json','requests/002/request.json']]
    before={str(p.relative_to(ROOT)):sha(p) for p in protected}
    out={'kind':'BUILDER_OFFLINE_NO_DISPATCH','protected_hashes':before,'economic_execution':False,
         'sources':{Path(m.__file__).name:sha(Path(m.__file__)) for m in [pub,mat]}}
    try:
        policy=s.load(q/'policy.json');request=s.load(q/'requests/002/request.json')
        s.validate_request(request['task'],ROOT,for_admission=False)
        if args.history:
            hp=Path(args.history);assert sha(hp)==args.history_sha256
            frozen_history=json.loads(hp.read_bytes())
            assert frozen_history['task_id']==request['task']['task_id']
            history=frozen_history['history']
            out['history_scope']=frozen_history['scope']
            out['history_snapshot_sha256']=sha(hp)
        else:
            history=s.canonical_request(ROOT,request['task']['task_id'],policy['canonical_floor'])
        received=s.received_proposal(ROOT,request,history)
        assert received['status']=='RECEIVED'
        out['source_reference']=received['reference']
        proposal=s.normalize_proposal(received['model'],prior_keys=set(),validate_dsl=validate_execution_contract,
                  feature_scope=request['context']['material_projection']['feature_scope'])
        directory=Path(args.output);directory.mkdir(exist_ok=True)
        s.frozen(directory/'request.json',s.encoded(request))
        template=pub.template_for_parent(ROOT,policy,request,directory,producer)
        _,task,_,manifest,_=mat._template(template)
        dsl=mat._dsl_module(template['dsl_source'])
        try:
            mat._validate_dsl(proposal['execution_contract'],dsl,task['params'],manifest,policy['risk_limits'])
            out['actual_proposal_preflight']='VALID'
        except ValueError as exc:
            out['actual_proposal_preflight']='REJECT:'+str(exc)
        origin=pub.parent_context(ROOT,request,proposal,template)
        mat._validate_parent_origin(origin,proposal,template,{'research_root':str(ROOT)},task['params'])
        assert origin['parent_lineage'] is None and origin['parent_candidate_ids']==[]
        replay=pub.template_for_parent(ROOT,policy,request,directory,producer)
        assert replay==template
        # A separately identified non-executing fixture tests package formation;
        # the paid proposal above stays unchanged and rejected.
        fixture={'proposal_id':'builder-parentless-origin-fixture','mechanism':'NON_ECONOMIC_FIXTURE',
          'hypothesis':'Package custody test only; never admitted or executed.',
          'fresh_reason':'Verify null economic ancestry without inventing a parent.',
          'falsifiers':['Wrong origin or source must fail closed.'],
          'experiment_kind':'MECHANISM','parent_lineage':None,'information_role':'NEW_INFORMATION_RELATION',
          'execution_contract':{'schema_version':'deterministic_hypothesis_dsl_v2',
            'research_only':True,'live_forbidden':True,'deploy_forbidden':True,'dry_run_forbidden':True,
            'timeframe':'1h','startup_candle_count':240,'can_short':True,
            'features':[{'name':'fixture_return','source':{'kind':'candle','column':'close','lag_buckets':1},
                         'transforms':[{'op':'pct_change','periods':1}]}],
            'signals':{'enter_long':{'op':'gt','feature':'fixture_return','value':0.01},
                       'exit_long':{'op':'lt','feature':'fixture_return','value':0},
                       'enter_short':None,'exit_short':None},
            'runtime_inputs':{'data_quality':{'schema_version':'feature_sidecar_data_quality_v2',
              'missing_value_policy':'propagate_missing_no_fill','sidecar_payload_schema':'quant_fabric_feature_sidecar_v2'}},
            'risk':{'stoploss':-0.01,'minimal_roi':{'0':0.01}}}}
        fixture['execution_key']=s.digest(fixture['execution_contract'])
        fp=directory/'non-economic-fixture.json';s.frozen(fp,s.encoded(fixture))
        fparent=pub.parent_context(ROOT,request,fixture,template)
        fparent['evidence_refs']=[{'path':str(fp.relative_to(ROOT)),'sha256':sha(fp)}]
        fpolicy={**policy,'created_at':request['created_at'],'program_id':'builder-origin-r7-not-admitted',
            'research_root':str(ROOT),'owner_allocation':{'path':str(fp.relative_to(ROOT)),'sha256':sha(fp)}}
        package=mat.build_proposal_package(fixture,template,fpolicy,fparent,directory/'fixture-package')
        again=mat.build_proposal_package(fixture,template,fpolicy,fparent,directory/'fixture-package')
        assert package==again
        out['non_economic_fixture']={'package_replay_identical':True,'manifest_sha256':package['manifest_sha256'],
            'admitted':False,'executed':False,'scope':'package formation only, not economic evidence'}
        out.update(status='qualified',template=template,research_origin=origin['research_origin'],
                   replay_identical=True,legacy_parent_not_fabricated=True)
    except StopIteration:
        out.update(status='old_stopiteration',traceback=traceback.format_exc())
    except Exception as exc:
        out.update(status='unexpected_failure',error=repr(exc),traceback=traceback.format_exc())
    out['protected_unchanged']=before=={str(p.relative_to(ROOT)):sha(p) for p in protected}
    out['expectation_met']=out['protected_unchanged'] and out['status']==args.expect
    print(json.dumps(out,ensure_ascii=True,sort_keys=True));return 0 if out['expectation_met'] else 2


if __name__=='__main__':raise SystemExit(main())
