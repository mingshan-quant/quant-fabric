"""Freeze delegated bounded supply inputs, without registry activation."""
import argparse
import hashlib
import io
import json
import statistics
import sys
import zipfile
from datetime import datetime,timedelta,timezone
from pathlib import Path
from context import B,REMOTE,run,save

sys.path.insert(0,str(B/'supply'))
from research_development_supply_contract import encoded,sha,digest,model_request,SAMPLE

parser=argparse.ArgumentParser()
parser.add_argument('--worker-manifest',type=Path,required=True)
args=parser.parse_args()
worker=json.loads(args.worker_manifest.read_bytes())
worker_zip=args.worker_manifest.with_name('local-worker-client_windows_v1_v122.zip')
with zipfile.ZipFile(worker_zip) as archive:
    guard=archive.read('qf_research_profile_guard.mjs')
    profile_pins=archive.read('qf_research_profile_pins.json')
profile={'contract':'qf_research_only_profile_v122','guard_sha256':sha(guard),'pins_sha256':sha(profile_pins),
 'policy':{'contract':'qf_research_only_profile_v122','max_requests':1,'max_tokens':8192,
           'max_output_bytes':131072,'timeout_seconds':240,'tools':[],'retries':0}}
identity={'version':worker['worker_version'].lstrip('V'), 'source_hash':worker['source_hash'],
 'package_hash':worker['package_hash'],'manifest_identity_hash':sha(json.dumps(worker,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())}
assert identity['version']=='1.1.23.122'
base=B.parent/'research-input/correction-r1/package'
taskpath=base/'11_packages/research_programs/economic-loop-btc-turnover-20260919/throttle12.identity-r1.task.json'
task=json.loads(taskpath.read_bytes());params=task['params'];artifact=params['research_input_artifact']
bundlepath=base/'11_packages/research_artifacts'/artifact['bundle_url'].rsplit('/',1)[1]
manifestpath=base/'11_packages/research_artifacts'/artifact['manifest_url'].rsplit('/',1)[1]
assert sha(bundlepath.read_bytes())==artifact['bundle_sha256']
manifest=json.loads(manifestpath.read_bytes());assert sha(manifestpath.read_bytes())==artifact['manifest_sha256']
with zipfile.ZipFile(bundlepath) as z:
 comp=next(r for r in manifest['components'] if r['component']=='ohlcv')
 data=z.read(comp['artifact_path']);assert sha(data)==comp['sha256']
 rows=json.loads(data)
ret=[b[4]/a[4]-1 for a,b in zip(rows,rows[1:])]
observations=[{'kind':'frozen_development_market_coverage','pair':params['pair'],
 'timeframe':params['timeframe'],'timerange':params['timerange'],'ohlcv_rows':len(rows),
 'first_event_ms':rows[0][0],'last_event_ms':rows[-1][0],
 'source_sha256':comp['sha256'],'ohlcv_fields':['open','high','low','close','volume'],
 'descriptive_full_window_exposed_statistics':{'hour_return_mean':statistics.mean(ret),
   'hour_return_std':statistics.stdev(ret),'hour_positive_fraction':sum(x>0 for x in ret)/len(ret),
   'start_close':rows[0][4],'end_close':rows[-1][4]},
 'no_protected_outcomes':True,'statistics_not_alpha_evidence':True}]
relative=str(Path(REMOTE).relative_to('/opt/quant-fabric'))
template={'schema_version':'development_supply_template_v1',
 'market_input':{'path':'11_packages/research_artifacts/'+bundlepath.name,'sha256':sha(bundlepath.read_bytes())},
 'model_observations':observations,
 'materializer':{'dsl_source':{'path':'10_scripts/deterministic_hypothesis_dsl.py',
                              'sha256':sha((B/'source/10_scripts/deterministic_hypothesis_dsl.py').read_bytes())}},
 'sample_class':SAMPLE,'source_modes':['pinned_existing_offline_research_input'],
 'template_scope':'one futures pair, 1h; caller must publish a new explicit template for new source/time semantics',
 'model_hypothesis_not_independent_evidence':True}
out=B/'supply-inputs';out.mkdir(exist_ok=True)
def freeze(name,value):
 p=out/name;raw=encoded(value)
 if p.exists():assert p.read_bytes()==raw,name
 else:p.write_bytes(raw)
 return {'path':relative+'/supply-inputs/'+name,'sha256':sha(raw)}
tref=freeze('template.json',template)
policy_path=out/'policy.json'
if policy_path.exists():policy=json.loads(policy_path.read_bytes())
else:
 now=datetime.now(timezone.utc)
 policy={'schema_version':'research_development_supply_v1','policy_id':'economic-loop-supply-c01-20260919',
  'enabled':True,'owner_contract':'CODEX-QUANT-ROOT-ASCENT-20260909',
  'batch_id':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1','continuation':'CONTINUATION-01',
  'not_before':now.isoformat(),'expires_at':(now+timedelta(days=7)).isoformat(),
  'sample_class':SAMPLE,'research_only':True,'no_real_funds':True,'no_automatic_promotion':True,
  'no_automatic_economic_retry':True,'canonical_floor':3991,
  'budget':{'max_proposals':6,'max_economic_executions':4,'max_model_seconds':300,
            'max_task_seconds':1800,'max_concurrent_executions':1},
  'allocation_basis':'Owner CONTINUATION-01 delegated existing-project research; Builder bounded suballocation, not old ticket refund',
  'model_consumption':'existing local-01 headless profile; actual session tokens bound to each returned proposal; no new provider/subscription',
  'no_automatic_budget_refill':True,'old_allocations_modified':False,
  'mission_source':{'path':relative+'/MISSION.received.md','sha256':'1d8aecde80761114211965c2b6c4a793e1efcbf12b106ebb452f06fe98c8478b'},
  'sop_source':{'path':relative+'/SOP.received.md','sha256':sha((B/'SOP.received.md').read_bytes())},
  'template':tref,'asset':params['pair'],'worker_version':identity['version'],'worker_identity':identity,
  'research_profile':profile,
  'review_consumer':'existing Hermes governance and observer_candidate_bridge; bounded supply state consumed in current report/knowledge',
  'risk_limits':{'max_loss_fraction':0.1,'max_roi_fraction':0.2,'max_roi_minutes':4320,'max_lookback_bars':240},
  'stop_conditions':['honest_abstain_with_material_reopen','execution_failure_requires_repair',
                     'fixed_allocation_exhausted','expiry','worker_capability_or_authority_not_valid'],
  'resource_bound':{'maximum_reserved_worker_seconds':6*300+4*1800,'estimated_hub_package_peak_bytes':128*1024**2}}
freeze('policy.json',policy)
assert policy['worker_identity']==identity
print(json.dumps({'policy_sha256':sha(policy_path.read_bytes()),'template':tref,'worker':identity,
 'allocation':policy['budget'],'active':False,'dispatch':False}))
