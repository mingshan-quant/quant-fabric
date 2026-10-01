"""Bounded post-freeze integrity, actual intake and storage accounting."""
import json
from context import B, REMOTE, run, save, stage_files

CODE='N='+repr(REMOTE)+r'''
from pathlib import Path
import collections,datetime,hashlib,json,os,stat,sys,time
N=Path(N);D=N.parent;R=Path('/opt/quant-fabric')
def ref(p):
 b=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
manifest=N/'frozen/delivery-manifest.json';m=json.loads(manifest.read_bytes())
assert ref(manifest)['sha256']=='ef7c99a5c6cbe2401998ade4110e9669ac56c6364b058efb3ca66771f90cb452'
checked=[]
for row in m['files']+m['evidence_references']+m['deployed_runtime']+[m['worker_manifest'],m['worker_archive'],m['parent_delivery']]:
 actual=ref(Path(row['path']));assert actual['sha256']==row['sha256'];checked.append(actual)
sys.path.insert(0,str(R/'10_scripts'))
import canonical_delivery_registry as registry
state=json.loads(registry.STATE.read_bytes())
delivery=[r for r in state['deliveries'] if r.get('manifest_path')==str(manifest)]
events=[r for r in registry.read_jsonl(registry.LEDGER) if r.get('delivery_identity')=='888bfc70e64e77eab422bb3a82e0b60b48f839c6dc5547846b7f38167611f3ba']
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
rows=[];t=time.monotonic()
def item(p,group):
 s=p.lstat();assert not stat.S_ISLNK(s.st_mode)
 rows.append({'path':str(p),'group':group,'dev':s.st_dev,'inode':s.st_ino,'nlink':s.st_nlink,'allocated':s.st_blocks*512,'file':stat.S_ISREG(s.st_mode)})
 assert len(rows)<=6000 and time.monotonic()-t<25
 if stat.S_ISDIR(s.st_mode):
  for child in sorted(p.iterdir()):item(child,group)
item(N,'continuation_including_freeze_cloud_recovery')
item(D/'knowledge-closure-20260913-paired-readiness','existing_index_new_records')
item(R/'11_packages/local-worker-client_windows_v1','worker_current')
for row in json.loads((N/'hub-deployment/plan.json').read_bytes())['files']:item(R/row['target'],'active_six')
for row in [m['worker_manifest'],m['worker_archive']]:item(Path(row['path']),'current_package')
counts=collections.Counter((r['dev'],r['inode']) for r in rows);unique={(r['dev'],r['inode']):r for r in rows}
external=[r for key,r in unique.items() if r['file'] and r['nlink']!=counts[key]]
assert not external
allocated=sum(r['allocated'] for r in unique.values());fs=os.statvfs(R)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'frozen_manifest':ref(manifest),
 'verified_file_references':checked,'registry_current':delivery,'registry_events':events,
 'qualified_review_claimed':False,'formal_acceptance_proven':any(r.get('canonical_accepted') is True for r in delivery),
 'worker':{k:node.get(k) for k in ('timestamp','worker_version','current_task','runtime_instance_id','runtime_source_hash','package_hash','manifest_identity_hash')},
 'knowledge_receipt':ref(D/'knowledge-closure-20260913-paired-readiness/final-publication-receipt.json'),
 'capacity':{'scope':'N + this continuation knowledge records + Worker current tree + six exact active files + current ZIP/manifest; charge every unique inode fully, no historical baseline credit',
   'gross_cache_unlinked':49545216,'unique_allocated_debit':allocated,
   'bounded_net_reclaimed_lower_bound_before_final_receipt':49545216-allocated,
   'final_small_receipt_and_summary_reserve':1048576,
   'conservative_reclaimed_lower_bound_with_reserve':49545216-allocated-1048576,
   'exact_global_net':'UNKNOWN; unrelated runtime growth and global filesystem metadata excluded',
   'available':fs.f_bavail*fs.f_frsize,'total':fs.f_blocks*fs.f_frsize,'free_inodes':fs.f_favail,
   'objects':rows,'unresolved_hardlinks':external},
 'economic_increment':0,'acceptance_not_created_by_builder':True,'new_scheduler':False}
print(json.dumps(out))
'''
result=run(CODE,90)
p=save('final-readback.json',result);stage_files([p])
print(json.dumps({k:result[k] for k in ('at','registry_current','worker','knowledge_receipt','economic_increment')}))
print(json.dumps({k:v for k,v in result['capacity'].items() if k!='objects'}))
