"""Main-owned repair2 preview/CAS, after qualified R4 receiver and native129 proof."""
import argparse
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

REMOTE_CODE = r'''
import datetime,hashlib,importlib.util,io,json,sqlite3,sys,time,zipfile
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'repair2-preparation'
if hashlib.sha256((P/'repair2.py').read_bytes()).hexdigest()!='7813fbbea21fdcaa53c00397ef19a523707f214a963c2dbfeb9cdae2ceb81204':
 raise RuntimeError('remote_repair_helper_changed')
sys.path.insert(0,str(R/'10_scripts'));sys.path.insert(0,str(P))
import repair2 as r
T=B/'repair2-transaction-control'
if hashlib.sha256((T/'transaction.py').read_bytes()).hexdigest()!='e84152cf079d8f29b09ed28d47fe548c1e0519a9ae8cea394d8271ddf68e8063':
 raise RuntimeError('remote_transaction_helper_changed')
spec=importlib.util.spec_from_file_location('repair2_transaction',T/'transaction.py')
tx=importlib.util.module_from_spec(spec);spec.loader.exec_module(tx)
from research_development_supply_contract import validate_policy,QUIESCENT
from research_development_supply import checked,lock,frozen,replace_checked,encoded
from research_program_controller import program_runtime
from worker_dispatch_gate import evaluate_worker_dispatch
require=r.require
trusted_raw=(P/'main-trusted129.json').read_bytes()
trusted=r.exact(trusted_raw,'03b7f297021be053af839fa25f27ca940602b8d22f62dc24c35ac95da8138e3f','trusted')
receiver_path=R/'10_scripts/research_development_supply.py'
outdir=B/'same-allocation-repair2-v129'
reg=R/'09_configs/research_programs_v1.json'
with lock(Path('/run/lock/quant-fabric-research-observer.lock')),lock(R/'14_ledgers/.research_program_admission.lock'):
 receiver=json.loads((B/'supply-r4-install.json').read_bytes())
 require(receiver['status']=='SCOPED_COMPLETION_RECEIVER_R4_INSTALLED','receiver_not_installed')
 require(r.sha(receiver_path.read_bytes())==receiver['candidate_sha256'],'receiver_runtime_changed')
 root_sha=r.sha((R/'00_root_seed/current_root_package.json').read_bytes())
 require(root_sha=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d','root_changed')
 path=R/'11_packages/research_supply'/r.NEW_ID/'policy.json'
 pins={'active_root_sha256':root_sha,'receiver_sha256':receiver['candidate_sha256']}
 common=dict(registry_path=reg,policy_path=path,transaction_dir=outdir,pins=pins,
             frozen=frozen,replace_checked=replace_checked)
 if (outdir/'transaction-plan.json').exists():
  require(ACTION=='activate','existing_transaction_use_recovery_not_new_preview')
  recovered=tx.apply_or_recover(**common)
  receipt=json.loads((outdir/'receipt.json').read_bytes())
  print(json.dumps({**receipt,'transaction_observation':recovered}))
  sys.exit(0)
 before=reg.read_bytes();registry=json.loads(before)
 original_path=R/'11_packages/research_supply'/r.ORIGINAL_ID/'policy.json'
 old_path=R/'11_packages/research_supply'/r.OLD_ID/'policy.json'
 oldraw=old_path.read_bytes();old=r.exact(oldraw,r.OLD_SHA,'old')
 gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,
     task_risk_class='PACKAGE_ATTESTATION',task_type='worker_package_attestation')
 require(gate['dispatch_eligible'] is True,'worker_not_idle_eligible')
 node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
 worker={'version':str(node.get('worker_version','')).lstrip('Vv'),
   'source_hash':node.get('runtime_source_hash'),'package_hash':node.get('package_hash'),
   'manifest_identity_hash':node.get('manifest_identity_hash')}
 manifest_raw=(R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes()
 archive=(R/'11_packages/local-worker-client_windows_v1.zip').read_bytes()
 require(r.sha(archive)==trusted['worker_identity']['package_hash'],'archive_changed')
 with zipfile.ZipFile(io.BytesIO(archive)) as z:
  reviewed={key:z.read(name) for key,name in (
   ('reviewed_helper_raw','deepseek_harness_canary.py'),
   ('reviewed_guard_raw','qf_research_profile_guard.mjs'),
   ('reviewed_pins_raw','qf_research_profile_pins.json'))}
 c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
 deadline=time.monotonic()+15;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
 c.execute('BEGIN')
 head=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
 def history(tid):
  out={}
  for name in ('tasks','results','evidence_index'):
   rows=c.execute("SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",
    (old['canonical_floor'],str(R/'14_ledgers'/f'{name}.jsonl'),tid)).fetchall()
   require(len(rows)<=100,'history_unbounded')
   out[name]=[dict(json.loads(raw),_v8_commit_seq=seq) for seq,raw in rows]
  return out
 fail_history=history(r.FAILED_TASK);pre_history=history(trusted['preflight_task_id'])
 rows=c.execute('SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? ORDER BY commit_seq,ordinal LIMIT 20001',
   (old['canonical_floor'],str(R/'14_ledgers/tasks.jsonl'))).fetchall()
 require(len(rows)<=20000,'task_inventory_unbounded')
 latest={}
 for seq,raw in rows:
  value=json.loads(raw);tid=value.get('task_id','')
  if tid.startswith(r.ORIGINAL_ID):latest[tid]=dict(value,_v8_commit_seq=seq)
 active=[{'task_id':tid,'status':v.get('status')} for tid,v in latest.items()
         if v.get('status') not in ('completed','failed','rejected','cancelled','expired','superseded')]
 c.close()
 def raw_evidence(hist,kind):
  candidates=[x for x in hist['evidence_index'] if x.get('evidence_type')==kind]
  require(bool(candidates),'raw_evidence_missing');item=candidates[-1];name=item['stored_as']
  require(Path(name).name==name,'raw_evidence_path')
  raw=(R/'03_evidence/inbox'/name).read_bytes()
  require(r.sha(raw)==item['content_sha256'],'raw_evidence_mutated')
  return raw
 publication_paths=[];round_inventory={}
 for identifier in (r.ORIGINAL_ID,r.OLD_ID):
  root=R/'11_packages/research_supply'/identifier/'requests'
  dirs=sorted(x for x in root.iterdir() if not x.name.startswith('.'))
  require(all(x.is_dir() and x.name.isdigit() for x in dirs),'invalid_round_directory')
  require(len(dirs)==1 and dirs[0].name=='001','additional_reserved_round')
  round_inventory[identifier]=[str(x.relative_to(R)) for x in dirs]
  for directory in dirs:
   names=sorted(x.name for x in directory.iterdir())
   if names!=['decision.json','request.json']:
    publication_paths.extend(str(x.relative_to(R)) for x in directory.iterdir()
                             if x.name not in ('request.json','decision.json'))
 publication_paths.extend(str(x.relative_to(R)) for x in
      (R/'11_packages/research_programs').glob(r.ORIGINAL_ID+'*'))
 publication_paths.extend(v['path'] for v in registry['programs']
                          if r.ORIGINAL_ID in v['path'])
 enabled=[v for v in registry['programs'] if v.get('enabled')]
 require(len(enabled)==1,'program_owner_cardinality')
 previous=json.loads(checked(R,enabled[0]).read_bytes())
 choice,_=program_runtime(previous,R)
 require(choice['status'] in QUIESCENT,'predecessor_not_quiescent')
 now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 fresh={'observed_at':now,'canonical_head':head,
  'active_root_sha256':r.sha((R/'00_root_seed/current_root_package.json').read_bytes()),
  'worker_idle':True,'worker_identity':worker,'active_policy':registry['development_supply'],
  'repair2_exists':(R/'11_packages/research_supply'/r.NEW_ID).exists(),
  'repair1_request_count':len(round_inventory[r.OLD_ID]),
  'repair1_round_files':sorted(p.name for p in (old_path.parent/'requests/001').iterdir()),
  'allocation_publications':publication_paths,'active_research_tasks':active,
  'active_task_inventory_scope':'All tasks in this allocation since its immutable canonical floor; global Worker idle independently checked',
  'round_inventory':round_inventory,'predecessor_program':enabled[0],'predecessor_selection':choice}
 facts={'original_raw':original_path.read_bytes(),'predecessor_raw':oldraw,
  'repair1_receipt_raw':(B/'same-allocation-repair1-v128/receipt.json').read_bytes(),
  'settlement_raw':(B/'repair1-final-settlement-observation.json').read_bytes(),
  'request_raw':(old_path.parent/'requests/001/request.json').read_bytes(),
  'decision_raw':(old_path.parent/'requests/001/decision.json').read_bytes(),
  'failure_raw':raw_evidence(fail_history,'deepseek_harness_real_research'),
  'preflight_raw':raw_evidence(pre_history,'deepseek_harness_attestation'),
  'failure_history':fail_history,'preflight_history':pre_history,'fresh_state':fresh,
  'manifest_raw':manifest_raw,**reviewed}
 prepared=r.prepare(facts,trusted_raw,'03b7f297021be053af839fa25f27ca940602b8d22f62dc24c35ac95da8138e3f',now)
 helper_candidate_sha256=prepared['policy_file_sha256']
 new=prepared['policy']
 new['research_profile']['route_selection_basis']='CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN'
 prepared['policy_file_sha256']=r.sha(r.json_bytes(new))
 prepared['policy_identity_sha256']=r.digest(new)
 prepared['receiver_contract_addition']={'route_selection_basis':'CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN',
  'helper_candidate_before_addition_sha256':helper_candidate_sha256,
  'approved_route_pretended':False,'meaning':'Existing registered model selection frozen per run; no invented model identity or provider override'}
 validate_policy(new,datetime.datetime.now(datetime.timezone.utc))
 newraw=r.json_bytes(new);path=R/'11_packages/research_supply'/r.NEW_ID/'policy.json'
 after_registry=json.loads(before)
 after_registry['development_supply']={'enabled':True,'path':str(path.relative_to(R)),'sha256':r.sha(newraw)}
 after=encoded(after_registry)
 receipt={'at':now,'status':'SAME_ALLOCATION_REPAIR2_PREVIEW_VALID' if ACTION=='preview' else 'SAME_ALLOCATION_REPAIR2_ACTIVE',
  'old_policy':registry['development_supply'],'new_policy':after_registry['development_supply'],
  'policy_identity':prepared['policy_identity_sha256'],'remaining_budget':prepared['budget_remaining'],
  'expiry_unchanged':prepared['expires_at'],'reservation_refunded':False,'total_failed_reservations_retained':2,
  'registry_before_sha256':r.sha(before),'registry_after_sha256':r.sha(after),
  'fresh_state':fresh,'preflight':new['same_contract_repair']['proof'],
  'receiver_sha256':receiver['candidate_sha256'],'trusted_input_sha256':r.sha(trusted_raw),
  'facts_hashes':{k:r.sha(v) if isinstance(v,bytes) else r.digest(v) for k,v in facts.items()},
  'task_writer':'existing observer_candidate_bridge and safe_task_ingestion',
  'direct_dispatch':False,'economic_acceptance':False}
 if ACTION=='activate':
  plan=tx.build_plan(registry_path=reg,policy_path=path,transaction_dir=outdir,
      pins=pins,before=before,after=after,prepared=encoded(prepared),
      receipt=encoded(receipt),policy=newraw)
  require(r.sha(receiver_path.read_bytes())==receiver['candidate_sha256'],'receiver_changed_before_cas')
  require(r.sha((R/'00_root_seed/current_root_package.json').read_bytes())==root_sha,'root_changed_before_cas')
  transaction=tx.apply_or_recover(**common,plan_raw=plan)
  receipt={**receipt,'transaction_observation':transaction}
print(json.dumps(receipt))
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--action', choices=['preview', 'activate'], required=True)
    args = parser.parse_args()
    tx_folder=B/'repair2-transaction-control'
    tx_manifest=tx_folder/'MANIFEST.json'
    if hashlib.sha256(tx_manifest.read_bytes()).hexdigest()!='829c95a02b3fd444eb9e4c1d9fa3f4357e2bf42e5220a00253168428d7896b55':
        raise RuntimeError('transaction_manifest_changed')
    tx_paths=[tx_manifest]
    for row in json.loads(tx_manifest.read_bytes())['files']:
        p=tx_folder/row['path']
        if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:
            raise RuntimeError('transaction_file_changed:'+row['path'])
        tx_paths.append(p)
    if not (B/'repair2-transaction-stage.json').exists():
        save('repair2-transaction-stage.json',stage_files(tx_paths))
    paths = [B/'repair1-final-settlement-observation.json']
    paths.extend(p for p in (B/'repair2-preparation').rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts)
    if not (B/'repair2-preparation-stage.json').exists():
        save('repair2-preparation-stage.json', stage_files(paths))
    else:
        staged=json.loads((B/'repair2-preparation-stage.json').read_bytes())
        refs={x['path']:x['sha256'] for x in staged['files']}
        for path in paths:
            if refs.get(REMOTE+'/'+str(path.relative_to(B))) != hashlib.sha256(path.read_bytes()).hexdigest():
                raise RuntimeError('staged_preparation_changed:'+str(path))
    result = run('BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\n'+REMOTE_CODE, 90)
    name = 'same-allocation-repair2-v129.json' if args.action == 'activate' else (
        'repair2-preview-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S')+'.json')
    save(name, result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
