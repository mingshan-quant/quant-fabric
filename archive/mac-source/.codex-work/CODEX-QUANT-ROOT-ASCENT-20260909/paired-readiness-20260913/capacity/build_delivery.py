"""Freeze evidence references and counters; never run cleanup or research."""
import datetime
import hashlib
import json
from pathlib import Path
import statistics

B=Path(__file__).resolve().parent
inv=json.loads((B/'inventory.json').read_bytes())
proof=json.loads((B/'consumers.json').read_bytes())
dry=json.loads((B/'dry-run-single-repo-recovered.json').read_bytes())
final=json.loads((B/'final-readback.json').read_bytes())
assert dry['returncode']==0 and final['tests']['returncode']==0
run=json.loads(dry['stdout']); plan=dry['files'][0]['content']
assert not final['production_apply_receipt_exists'] and not final['production_delete_intent_exists']
assert not final['remaining_trial_dirs']
for p in B.glob('*.py'):
    compile(p.read_bytes(),str(p),'exec')
history=[x['content']['samples'] for x in inv['capacity_state'] if 'samples' in x['content']][0]
points=[s for s in history if s['at']>=inv['after']['at']-86400]
rates=[(b['used_bytes']-a['used_bytes'])/(b['at']-a['at']) for a,b in zip(points,points[1:]) if 3000<=b['at']-a['at']<=4200]
files=[]
for p in sorted(B.rglob('*')):
    if p.is_file() and p.name!='DELIVERY.json':
        raw=p.read_bytes(); files.append({'path':str(p.relative_to(B)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
free=final['capacity']; used=free['total']-free['free']; effective=used+free['available']
out={'schema':'qf_capacity_sidecar_delivery_v1','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
     'continuation':'paired-readiness-20260913','sop':'SOP-2.12','fact_cutoff':final['at'],
     'status':'BOUNDED_PREPARATION_COMPLETE_MAIN_APPLY_NOT_AUTHORIZED',
     'files':files,'remote_tool_and_recovery_files':[{k:v for k,v in row.items() if k!='content'} for row in final['files']],
     'inventory':{'roots':inv['roots'],'entries':inv['entries'],'elapsed_seconds':inv['elapsed_seconds'],
                  'cpu_seconds':inv['cpu_seconds'],'max_rss_kib':inv['max_rss_kib'],'errors':inv['errors'],
                  'before':inv['before'],'after':free,'usage_percent_effective':100*used/effective,
                  'usage_percent_physical':100*used/free['total'],'free_inode_percent':100*free['free_inodes']/free['inodes'],
                  'project_unique_allocated':inv['buckets']['/opt/quant-fabric']['unique_allocated'],
                  'project_entry_allocated':inv['buckets']['/opt/quant-fabric']['allocated']},
     'growth':{'basis':'existing capacity history, same device, signed hourly differences, last 24h selection',
               'points':len(points),'eligible_hour_intervals':len(rates),'window_start_unix':points[0]['at'],
               'window_end_unix':points[-1]['at'],'net_used_bytes':points[-1]['used_bytes']-points[0]['used_bytes'],
               'median_bytes_per_second':statistics.median(rates),'min_bytes_per_second':min(rates),'max_bytes_per_second':max(rates),
               'forecast_is_not_guarantee':True},
     'consumer_graph':{'evidence':'consumers.json','current_reference_hits':proof['references']['hits'],
                       'existing_maintenance_jobs':inv['maintenance_jobs'],'static_and_open_scope':plan['reference_proof'],
                       'open_check':plan['consumer_proof'],'known_frozen_report_runtime_dependency':'continuation-20260913/capacity/rotation_guard.py -> existing logrotate config'},
     'candidate_plan':{'path':dry['files'][0]['path'],'sha256':dry['files'][0]['sha256'],
                       'items':[x['source'] for x in plan['items']], 'gross_allocated_bytes':plan['candidate_allocated_bytes'],
                       'exact_recovery_allocated_bytes':plan['compressed_recovery_allocated_bytes'],
                       'potential_net_before_report_overhead':plan['candidate_allocated_bytes']-plan['compressed_recovery_allocated_bytes'],
                       'recommended_action':'KEEP_NOW_NORMAL_PRESSURE_SMALL_TEMPORARY_NET_BENEFIT',
                       'apply_authorized':False,'dry_run':run,'package_set_identity':plan['baseline'],
                       'retained_source_objects':len(plan['retained'])},
     'tests':{'local':'22 synthetic PASS','Hub':final['tests'],'native_regeneration':run,
              'failure_history':['dry-run.json rc=-6 memory bound; full repo route retired',
                                 'dry-run-single-repo.json empty recovery directory; fixed with 2 regression tests'],
              'production_apply':'NOT_RUN','production_restore':'NOT_RUN','isolated_exact_restore':'PASS',
              'independent_acceptance':'NOT_CLAIMED'},
     'accounting':{'production_files_purged':0,'production_bytes_reclaimed':0,
                   'branch_files_allocated_at_readback':sum(x['allocated'] for x in final['files']),
                   'new_evidence_and_preimage_consume_space':True,
                   'failed_isolated_scratch_removed':214523904,
                   'failed_scratch_is_not_production_reclaim':True,
                   'whole_fs_available_delta':free['available']-inv['before']['available'],
                   'whole_fs_delta_has_concurrent_writers':True},
     'preserved':['all active runtime','root and canonical','all frozen deliveries','all raw and economic evidence',
                  'all historical rollback/preimage sets','both Freqtrade envs with unresolved references',
                  'all nonselected DNF objects','native scheduler/config','failed probe receipts'],
     'gaps':['No production apply authorized or run','No purge eligibility proof for large backups/old envs; retained',
             'No global negative reachability proof for arbitrary future/manual/dynamic readers; only fixed native cache class',
             'No outside-project full OS scan or disk-expansion necessity established',
             'No independent acceptance or off-Hub recovery copy','Future cache regeneration/rotation and workload remain conditional'],
     'next_receiver':'Main integration plus existing capacity/maintenance consumer; no new task/scheduler',
     'boundaries':{'runtime_changes':0,'service_restarts':0,'scheduler_changes':0,'research_calls':0,
                   'Windows_direct_operations':0,'secret_contents_exported':0,'Main_writefaces_changed':False}}
raw=(json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode()
with (B/'DELIVERY.json').open('xb') as f:f.write(raw)
print(json.dumps({'manifest':str(B/'DELIVERY.json'),'sha256':hashlib.sha256(raw).hexdigest(),
                  'status':out['status'],'candidate_bytes':plan['candidate_allocated_bytes']}))
