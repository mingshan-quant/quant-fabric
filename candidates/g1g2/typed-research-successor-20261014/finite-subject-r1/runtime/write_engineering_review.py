"""Wrap an actual source review run in original intake activity schema.

The caller supplies their own raw result, layer and real reviewer identity.
No PASS is generated unless the supplied run is PASS for this exact manifest.
Unknown inference/backend/billing telemetry stays null with explicit reasons.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent;ROOT=HERE/'root'
sys.path.insert(0,str(BASE/'native-assembly-r2/runtime'))
import research_deterministic_grant as g
PREFIX='04_reports/finite-research187-20261014-r1'
def put(rel,value):
 p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True)
 raw=value if isinstance(value,bytes) else g.encoded(value)
 with p.open('xb') as f:f.write(raw)
 return {'path':rel,'sha256':g.sha(raw)}
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--layer',choices=('p0','p1','p2'),required=True)
 parser.add_argument('--reviewer',required=True);parser.add_argument('--raw-run',required=True,type=Path)
 args=parser.parse_args();refs=json.loads((HERE/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes())
 raw=args.raw_run.read_bytes();run=json.loads(raw)
 if run.get('status')!='PASS' or run.get('subject_manifest_sha256')!=refs['manifest']['sha256']:
  raise ValueError('review:actual_pass_same_subject_required')
 activity={'schema_version':'engineering_review_activity_v1','stage':'engineering_source_review',
  'layer':args.layer,'execution_id':'finite-subject-r1-'+args.layer+'-'+run['actual_utc'],
  'reviewer_identity':args.reviewer,'subject_manifest_sha256':refs['manifest']['sha256'],
  'requested_model':{'name':None,'effort':None},'observed_model':{'name':None,'effort':None},
  'usage':{'model_calls':None,'provider_calls':None,'external_provider_cost_cny_micros':None},
  'unknown_reasons':{}}
 for group in ('requested_model','observed_model','usage'):
  for key in activity[group]:activity['unknown_reasons'][group+'.'+key]='Platform did not provide verified per-review inference/backend/billing telemetry.'
 raw_ref=put(PREFIX+'/activity/'+args.layer+'-raw-run.json',raw)
 proof_ref=put(PREFIX+'/activity/'+args.layer+'-evidence.json',{
  'schema_version':'engineering_review_activity_evidence_v1','activity_sha256':g.sha(g.encoded(activity)),
  'raw_run_refs':[raw_ref]})
 activity['evidence_refs']=[proof_ref]
 result={'status':'PASS','reviewer_identity':args.reviewer,'subject_manifest_sha256':refs['manifest']['sha256'],
  'review_scope':'DETERMINISTIC_RESEARCH_DELEGATION_ONLY','engineering_activity':activity,
  'decision_scope':'Actual new-subject source checks; no native acceptance/resource admission/economic result',
  'reviewed_utc':datetime.now(timezone.utc).isoformat()}
 ref=put(PREFIX+'/'+args.layer+'.json',result)
 print(json.dumps(ref,sort_keys=True))
if __name__=='__main__':main()
