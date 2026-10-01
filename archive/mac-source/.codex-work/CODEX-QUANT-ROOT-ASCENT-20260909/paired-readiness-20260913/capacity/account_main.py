"""Read-only bounded allocation accounting; no cleanup, dispatch or all-host scan."""
import hashlib
import json
import sys
from pathlib import Path
import run_probe as transport

B=Path(__file__).resolve().parent
N=B.parent
R='/opt/quant-fabric'
RN=R+'/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913'
inventory=json.loads((B/'inventory.json').read_bytes())
decision=json.loads((B/'main-decision.json').read_bytes())
applied=json.loads((B/'main-apply-readback.json').read_bytes())
deploy=json.loads((N/'hub-deployment/plan.json').read_bytes())
published=json.loads((N/'publication116/publish-transport-receipt.json').read_bytes())
dry=json.loads((B/'dry-run-single-repo-recovered.json').read_bytes())
plan=dry['files'][0]['content']
assert decision['plan_sha256']==dry['files'][0]['sha256'] and applied['returncode']==0
assert json.loads(applied['stdout'])['gross_allocated_unlinked']==49545216
assert len(deploy['files'])==6
package='11_packages/local-worker-client_windows_v1'
payload={'node':RN,'targets':deploy['files'],'package':package,'pins':published['package_pins'],
         'cache_paths':[i['source']['path'] for i in plan['items']]}
code='PAYLOAD='+repr(payload)+'\n'+r'''
import collections,datetime,hashlib,json,os,stat,time
from pathlib import Path
start=time.time();N=Path(PAYLOAD['node']);R=Path('/opt/quant-fabric')
assert N.resolve()==N
out={'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'rows':[],
     'scope':'N tree plus exact six active files, current Worker source directory/archive/manifest and exact three cache paths',
     'errors':[],'bindings':[],'cache_state':[]}
seen=set()
def row(path,group,hash_content=False):
 try:
  s=path.lstat()
  value={'path':str(path),'group':group,'dev':s.st_dev,'inode':s.st_ino,'nlink':s.st_nlink,
         'kind':'file' if stat.S_ISREG(s.st_mode) else ('directory' if stat.S_ISDIR(s.st_mode) else 'other'),
         'bytes':s.st_size,'allocated':s.st_blocks*512,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns}
  if stat.S_ISLNK(s.st_mode):value['symlink_target']=os.readlink(path)
  if hash_content and stat.S_ISREG(s.st_mode):
   assert s.st_size<32*1024**2
   value['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
  t=path.lstat()
  value['stable']=(s.st_dev,s.st_ino,s.st_size,s.st_blocks,s.st_mtime_ns,s.st_ctime_ns)==(t.st_dev,t.st_ino,t.st_size,t.st_blocks,t.st_mtime_ns,t.st_ctime_ns)
  out['rows'].append(value)
  return value
 except FileNotFoundError:
  out['errors'].append({'path':str(path),'error':'DISAPPEARED'})
def tree(path,group):
 stack=[path]
 while stack:
  p=stack.pop();v=row(p,group)
  assert len(out['rows'])<=12000 and time.time()-start<25
  if v and v['kind']=='directory':
   with os.scandir(p) as entries:stack.extend(sorted((Path(e.path) for e in entries),reverse=True))
tree(N,'continuation')
for item in PAYLOAD['targets']:
 p=R/item['target'];live=row(p,'active_six',True)
 before=N/'preimage'/item['target']
 if not before.exists():
  before=N/'route-preimage'/p.name
 if not before.exists():before=N/'hub/live'/item['target']
 prior=None
 if item['before_sha256']:
  assert before.is_file()
  s=before.stat()
  prior={'path':str(before),'sha256':hashlib.sha256(before.read_bytes()).hexdigest(),
         'bytes':s.st_size,'current_copy_allocated':s.st_blocks*512,
         'original_before_allocated':'NOT_RECORDED_DO_NOT_EQUATE_COPY_BLOCKS'}
 out['bindings'].append({'target':str(p),'expected_after':item['after_sha256'],
    'after_matches':live and live.get('sha256')==item['after_sha256'],
    'expected_before':item['before_sha256'],'before':prior,
    'before_matches':not item['before_sha256'] or prior['sha256']==item['before_sha256']})
P=R/PAYLOAD['package'];tree(P,'worker_source_tree')
for suffix,key in [('.zip','archive'),('_manifest.json','manifest')]:
 p=Path(str(P)+suffix);v=row(p,'worker_archive_manifest',True)
 out['bindings'].append({'target':str(p),'expected_after':PAYLOAD['pins'][key],
                         'after_matches':v and v.get('sha256')==PAYLOAD['pins'][key]})
manifest=json.loads(Path(str(P)+'_manifest.json').read_bytes())
for f in manifest['files']:
 p=P/f['path'];assert p.parent==P
 out['bindings'].append({'target':str(p),'expected_after':f['sha256'],
                        'after_matches':hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256']})
for name in PAYLOAD['cache_paths']:
 p=Path(name);out['cache_state'].append({'path':name,'exists_or_symlink':p.exists() or p.is_symlink()})
out['plan_sha256']=hashlib.sha256((N/'capacity/purge-plan.json').read_bytes()).hexdigest()
out['apply_receipt']=json.loads((N/'capacity/apply-receipt.json').read_bytes())
# Hash the exact old ZIP/manifest copied by the publication transaction. Their
# current allocation is evidence about the copy only, never a historical stat.
out['worker_old_package_copies']=[]
for p in N.rglob('preimage115'):
 if p.is_dir() and not p.is_symlink():
  for name in ['local-worker-client_windows_v1.zip','local-worker-client_windows_v1_manifest.json']:
   f=p/name
   if f.is_file():
    s=f.stat();out['worker_old_package_copies'].append({'path':str(f),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),
                 'bytes':s.st_size,'current_copy_allocated':s.st_blocks*512,'original_before_allocated':'NOT_RECORDED'})
s=os.statvfs(N)
out['filesystem_observation']={'total':s.f_blocks*s.f_frsize,'available':s.f_bavail*s.f_frsize,
                             'free':s.f_bfree*s.f_frsize,'free_inodes':s.f_favail}
out['cutoff']=datetime.datetime.now(datetime.timezone.utc).isoformat()
out['elapsed_seconds']=time.time()-start
print(json.dumps(out))
'''
if '--reuse-readback' in sys.argv:
    fresh=json.loads((B/'main-accounting-readback.json').read_bytes())
else:
    fresh=transport.context.run(code,45)
    transport.context.save('capacity/main-accounting-readback.json',fresh)
assert not fresh['errors'] and all(x['stable'] for x in fresh['rows'])
assert all(x['after_matches'] and x.get('before_matches',True) for x in fresh['bindings'])
assert fresh['plan_sha256']==decision['plan_sha256']
assert not any(x['exists_or_symlink'] for x in fresh['cache_state'])

# One inode receives one charge across the full bounded union, not by path.
seen={};groups={};aliases=[]
for r in fresh['rows']:
    key=(r['dev'],r['inode'])
    if key in seen:
        aliases.append({'first':seen[key]['path'],'alias':r['path'],'allocated_shared':r['allocated']})
        continue
    seen[key]=r
    group=groups.setdefault(r['group'],{'allocated_unique':0,'apparent_unique':0,'inodes':0})
    group['allocated_unique']+=r['allocated'];group['apparent_unique']+=r['bytes'];group['inodes']+=1
external_links=[]
for key,r in seen.items():
    if r['kind']=='file':
        observed=len({x['path'] for x in fresh['rows'] if (x['dev'],x['inode'])==key})
        if observed!=r['nlink']:external_links.append({'path':r['path'],'links':r['nlink'],'observed':observed})
initial_n=inventory['buckets'][RN]['unique_allocated']
initial_source=inventory['buckets'][R+'/'+package]['unique_allocated']
delta_n=groups['continuation']['allocated_unique']-initial_n
delta_worker=groups['worker_source_tree']['allocated_unique']-initial_source
after_replacements=groups['active_six']['allocated_unique']+groups['worker_archive_manifest']['allocated_unique']
# Old per-file st_blocks were not captured in either deployment receipt. Never
# invent an exact before allocation from new copies or today's rounded sizes.
lower_bound_net=49545216-delta_n-delta_worker-after_replacements
strict_lower_bound=49545216-sum(v['allocated_unique'] for v in groups.values())
proxy_before=sum(b['before']['current_copy_allocated'] for b in fresh['bindings'] if b.get('before'))
proxy_before+=sum(x['current_copy_allocated'] for x in fresh['worker_old_package_copies'])
assert len(fresh['worker_old_package_copies'])==2
refs={}
for p in [B/'inventory.json',B/'main-decision.json',B/'main-apply-readback.json',B/'main-accounting-readback.json',
          N/'hub-deployment/plan.json',N/'hub-deployment/application-transport-receipt.json',
          N/'publication116/publish-transport-receipt.json']:
    raw=p.read_bytes();refs[str(p.relative_to(N))]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
out={'schema':'qf_final_main_capacity_accounting_v1','mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
     'continuation':'paired-readiness-20260913','cutoff':fresh['cutoff'],'read_only':True,
     'measurement_scope':fresh['scope'],'evidence':refs,
     'gross_unlinked_allocated_bytes':49545216,'retained_exact_recovery_allocated_bytes':29016064,
     'cleanup_net_before_other_artifacts':20529152,
     'baseline':{'inventory_started_at':inventory['at'],'non_atomic_scan_finished_unix':inventory['after']['at'],
                 'N_unique_allocated':initial_n,'worker_source_tree_unique_allocated':initial_source},
     'current_unique_groups':groups,'inode_aliases':aliases,'unresolved_external_hardlinks':external_links,
     'exact_observed_deltas':{'N_incremental_allocated':delta_n,'worker_source_tree_incremental_allocated':delta_worker,
                              'includes_recovery_in_N_not_add_again':True},
     'replacement_original_allocation_gap':{'active_six_plus_archive_manifest_current_allocated':after_replacements,
       'original_before_allocated':'UNKNOWN; CAS preserves bytes/mode but not original st_blocks/dev/inode/nlink',
       'conservative_credit_for_unrecorded_original_blocks':0,
       'current_preimage_copy_allocated_proxy':proxy_before,
       'proxy_is_not_historical_measurement':True},
     'attributed_net_reclaimed':{'exact_total_bytes':None,
       'conservative_lower_bound_bytes':strict_lower_bound,
       'conservative_bound_formula':'49,545,216 minus ALL current bounded-union unique inode allocation; no baseline credit at all',
       'conservative_bound_overdebits_existing_baseline_bytes':initial_n+initial_source,
       'baseline_subtracted_path_scope_balance_bytes':lower_bound_net,
       'path_scope_balance_is_not_exact_global_reclamation':True,
       'sign_convention':'positive is reclaimed; negative is net added storage',
       'formula':'49,545,216 - (current N unique - 53,248) - (current Worker source tree unique - 1,019,904) - current active6+ZIP+manifest allocation + UNKNOWN historical replaced blocks',
       'copy_allocation_proxy_estimate_bytes':lower_bound_net+proxy_before,
       'estimate_requires_same_original_allocation_as_retained_copies':True,
       'bounded_union_only':True,'unresolved_hardlinks_invalidate_exact_subtree_delta':bool(external_links)},
     'mount_delta_not_attributed':fresh['filesystem_observation']['available']-inventory['before']['available'],
     'filesystem_observation':fresh['filesystem_observation'],
     'excluded':['other live logs/ledgers/DB growth','unrelated changes outside the bounded union',
       '214,523,904 bytes of self-created failed test scratch: neither reclaim nor remaining increment',
       'filesystem journal/inode-table/global metadata and parent-directory changes outside N/source tree',
       'this accounting readback/output file and later Main freeze/readback publications after the cutoff'],
     'limits':['N tree scan is not atomic; each sampled entry was stable, but additions after traversal remain possible',
       'Historical inode information for replaced active files and archive/manifest is absent; no exact net claim',
       'Current preimage copy blocks are explicitly a proxy, never claimed historical bytes',
       'Main expects less than 1 MiB of subsequent freeze/readback additions; not measured or guaranteed here',
       'No further cleanup, service/runtime changes, model calls, formal acceptance or economic results'],
     'next_receiver':'Main integration/final freeze capacity accounting'}
transport.context.save('capacity/final-main-accounting.json',out)
print(json.dumps({k:out[k] for k in ['cutoff','exact_observed_deltas','replacement_original_allocation_gap','attributed_net_reclaimed']}))
