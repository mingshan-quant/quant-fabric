"""Main-owned repair3 qualification/preview/CAS adapter; no implicit activation.

Adapted from activate_repaired_supply129.py. Main supplies trusted130 bytes and
out-of-band hashes. Recovery consumes its durable plan before idle/budget checks.
This file has no import-time SSH, writes, model calls or dispatch.
"""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PREP_SHA = '20b1d38b6491c3954ea74c50872f9f539fcd5774e52e02586e29ec32192e864f'
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
RECEIVER_SHA = 'b9bed58bd9f0e81a0ac0d2def1ec7aa5958e0841b5a87b49745370aac78d04bb'
RECEIVER_MANIFEST_SHA = '8bed9a6fff4cc288b0775d86525c89d432581b4f6b8a3b85f247b85fcbebe270'
PREP_HELPER_SHA = 'b9faead8ce9bd403c5657ad1e72986f4ed0dee3b4dcb0dd9e3f7da9726a5b2f5'
TX_SHA = '57d1de82e685a146779519f3d8d4ab5530521d5939b15abbe8e9c73d5c456e95'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def plain(path, expected=None):
    path = Path(path).absolute()
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16777216,
            'plain_bounded_file_required')
    raw = path.read_bytes()
    require(expected is None or sha(raw) == expected, 'frozen_file_hash_mismatch:' + path.name)
    return raw


def prep_files():
    directory = HERE / 'repair3-preparation'
    manifest = directory / 'MANIFEST.json'
    rows = json.loads(plain(manifest, PREP_SHA))['files']
    paths, seen = [manifest], set()
    for row in rows:
        relative = Path(row['path'])
        require(not relative.is_absolute() and '..' not in relative.parts and str(relative) not in seen,
                'prep_manifest_path')
        seen.add(str(relative))
        path = directory / relative
        raw = plain(path, row['sha256'])
        require(len(raw) == row['bytes'], 'prep_manifest_size')
        paths.append(path)
    return paths


def publisher_pins(raw):
    assignments = [node for node in ast.parse(raw).body if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == 'PINS' for t in node.targets)]
    require(len(assignments) == 1, 'publisher_pins_assignment')
    return ast.literal_eval(assignments[0].value)[130]


def trusted_inputs(path, expected_trusted, expected_publisher):
    for value in (expected_trusted, expected_publisher):
        require(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value), 'explicit_expected_hash_required')
    path = Path(path).absolute()
    require(path.is_relative_to(HERE) and path.resolve() == path, 'main_trust_file_scope')
    trusted = json.loads(plain(path, expected_trusted))
    require(trusted.get('schema_version') == 'repair3_main_frozen_inputs_v1'
            and trusted.get('issuer') == 'MAIN_REVIEWED_RELEASE', 'trusted_input_scope')
    publisher = HERE / 'worker-publication/targets/v130/publish_worker_v130.py'
    target = publisher_pins(plain(publisher, expected_publisher))
    worker = trusted['worker_identity']
    require(worker['version'] == '1.1.23.130' and target == {
        'manifest': trusted['formal_manifest_sha256'], 'source': worker['source_hash'],
        'archive': worker['package_hash']}, 'publisher_trusted_release_disagreement')
    return path


REMOTE_CODE = r'''
import ast,datetime,fcntl,hashlib,importlib.util,json,os,re,sqlite3,subprocess,sys,time
from contextlib import contextmanager
from pathlib import Path
sys.dont_write_bytecode=True
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'repair3-preparation'
def require(ok,reason):
 if not ok:raise ValueError(reason)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(path,expected=None):
 require(path.resolve()==path and path.is_file() and path.stat().st_size<=16777216,'PLAIN_FILE_REQUIRED')
 raw=path.read_bytes();require(expected is None or sha(raw)==expected,'FILE_HASH_'+path.name);return raw
def load_module(name,path,expected):
 read(path,expected)
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
 sys.modules[name]=module;spec.loader.exec_module(module);return module
def verify_prep():
 m=json.loads(read(P/'MANIFEST.json',PREP_SHA))
 seen=set()
 for row in m['files']:
  rel=Path(row['path'])
  require(not rel.is_absolute() and '..' not in rel.parts and str(rel) not in seen,'PREP_PATH')
  seen.add(str(rel));require(len(read(P/rel,row['sha256']))==row['bytes'],'PREP_SIZE')
 return m
prep_manifest=verify_prep();require(sha(read(R/'00_root_seed/current_root_package.json'))==ROOT_SHA,'ROOT_CHANGED')
if ACTION=='qualify':
 results=[]
 for flags in (['-B'],['-B','-O']):
  command=[sys.executable,*flags,'-m','unittest','-v','test_repair3.py','test_transaction.py']
  proc=subprocess.run(command,cwd=P,capture_output=True,text=True,timeout=90)
  count=re.search(r'Ran (\d+) tests? in ',proc.stderr)
  results.append({'command':command,'returncode':proc.returncode,'tests':int(count.group(1)) if count else None,
   'stdout':proc.stdout,'stderr':proc.stderr})
 verify_prep()
 out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'NATIVE_QUALIFIED'
   if all(x['returncode']==0 and x['tests']==42 for x in results) else 'NATIVE_FAILURE',
   'prep_manifest_sha256':PREP_SHA,'root_sha256':ROOT_SHA,'results':results,
   'source_unchanged':True,'model_calls':0,'activation_performed':False,'production_writes':0}
 print(json.dumps(out));sys.exit(0)

r=load_module('repair3',P/'repair3.py',PREP_HELPER_SHA)
tx=load_module('repair3_transaction',P/'transaction.py',TX_SHA)
def settlement_and_projection(manifest,current_raw):
 # Settlement is immutable history; the current projection may legitimately wait.
 rows=[x for x in manifest['files'] if x['path']=='fixtures/settlement.json']
 require(len(rows)==1,'HISTORICAL_SETTLEMENT_MANIFEST_ENTRY')
 row=rows[0];historical=read(P/'fixtures/settlement.json',row['sha256'])
 require(len(historical)==row['bytes'],'HISTORICAL_SETTLEMENT_SIZE')
 current=r.load(current_raw)
 require(isinstance(current,dict) and current.get('policy_id')==r.OLD_ID
  and current.get('policy_sha256')==r.OLD_IDENTITY,'CURRENT_PROJECTION_POLICY_IDENTITY')
 status=current.get('status');task=current.get('task_id')
 require(status in ('WAIT_SAME_CONTRACT_REPAIR','EXECUTION_FAILURE'),'CURRENT_PROJECTION_STATE')
 require(task==r.FAILED_TASK if status=='EXECUTION_FAILURE' else task in (None,'',r.FAILED_TASK),
  'CURRENT_PROJECTION_TASK_IDENTITY')
 return historical,{'status':status,'policy_id':current['policy_id'],
  'policy_sha256':current['policy_sha256'],'task_id':task,'sha256':sha(current_raw)}
trusted_raw=read(B/TRUST_REL,TRUST_SHA);trusted=r.exact(trusted_raw,TRUST_SHA,'main_trusted_input')
receiver_path=R/'10_scripts/research_development_supply.py'
reg=R/'09_configs/research_programs_v1.json';path=R/'11_packages/research_supply'/r.NEW_ID/'policy.json'
outdir=B/'same-allocation-repair3-v130'
@contextmanager
def existing_lock(path):
 # The project already owns these locks. Do not create a parallel lock surface.
 fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW)
 try:
  fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
 finally:os.close(fd)
def receiver_guard():
 require(sha(read(R/'00_root_seed/current_root_package.json'))==ROOT_SHA,'ROOT_CHANGED')
 receipt=json.loads(read(B/'supply-r5-install.json'))
 require(receipt.get('status')=='SCOPED_COMPLETION_RECEIVER_R5_INSTALLED'
  and receipt.get('candidate_sha256')==RECEIVER_SHA
  and receipt.get('manifest_sha256')==RECEIVER_MANIFEST_SHA
  and receipt.get('cold_runtime',{}).get('source_sha256')==RECEIVER_SHA,'R5_INSTALL_RECEIPT')
 manifest=json.loads(read(B/'receiver-r5/MANIFEST.json',RECEIVER_MANIFEST_SHA))
 require(manifest.get('candidate_sha256')==RECEIVER_SHA,'R5_MANIFEST_IDENTITY')
 read(receiver_path,RECEIVER_SHA)
 return receipt
with existing_lock(Path('/run/lock/quant-fabric-research-observer.lock')),existing_lock(R/'14_ledgers/.research_program_admission.lock'):
 receiver=receiver_guard()
 sys.path.insert(0,str(R/'10_scripts'))
 # Pin before importing the mutable runtime, then recheck inside the same locks.
 supply=load_module('research_development_supply',receiver_path,RECEIVER_SHA)
 receiver_guard()
 pins={'active_root_sha256':ROOT_SHA,'receiver_sha256':RECEIVER_SHA,
       'trusted_input_sha256':TRUST_SHA,'publisher_sha256':PUBLISHER_SHA,
       'preparation_manifest_sha256':PREP_SHA}
 common=dict(registry_path=reg,policy_path=path,transaction_dir=outdir,pins=pins,
             frozen=supply.frozen,replace_checked=supply.replace_checked)
 if (outdir/'transaction-plan.json').exists():
  require(ACTION=='activate','EXISTING_TRANSACTION_USE_RECOVERY_NOT_PREVIEW')
  recovered=tx.apply_or_recover(**common)
  receipt=r.load(read(outdir/'receipt.json'))
  print(json.dumps({**receipt,'transaction_observation':recovered}));sys.exit(0)

 # All fresh eligibility and release checks are below durable-plan recovery.
 require(isinstance(QUALIFICATION_SHA,str) and re.fullmatch('[0-9a-f]{64}',QUALIFICATION_SHA),
  'EXPLICIT_NATIVE_QUALIFICATION_HASH_REQUIRED')
 qualification=r.load(read(B/'repair3-native-tests.json',QUALIFICATION_SHA))
 require(qualification.get('status')=='NATIVE_QUALIFIED'
  and qualification.get('prep_manifest_sha256')==PREP_SHA
  and qualification.get('source_unchanged') is True
  and len(qualification.get('results',[]))==2
  and all(x.get('returncode')==0 and x.get('tests')==42 for x in qualification['results']),
  'NATIVE_QUALIFICATION_REQUIRED')
 from research_development_supply_contract import validate_policy,QUIESCENT
 from research_program_controller import program_runtime
 from worker_dispatch_gate import evaluate_worker_dispatch
 before=read(reg);registry=r.load(before)
 gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,
  task_risk_class='PACKAGE_ATTESTATION',task_type='worker_package_attestation')
 require(gate.get('dispatch_eligible') is True,'WORKER_NOT_IDLE_ELIGIBLE')
 node=json.loads(read(R/'14_ledgers/latest_node_state.json'))['workers']['local-01']
 worker={'version':str(node.get('worker_version','')).lstrip('Vv'),
  'source_hash':node.get('runtime_source_hash'),'package_hash':node.get('package_hash'),
  'manifest_identity_hash':node.get('manifest_identity_hash')}
 pubdir=B/'worker-publication/targets/v130'
 pub=load_module('repair3_verified_publisher',pubdir/'publish_worker_v130.py',PUBLISHER_SHA)
 expected={'manifest':trusted['formal_manifest_sha256'],'archive':trusted['worker_identity']['package_hash'],
           'source':trusted['worker_identity']['source_hash']}
 require(pub.PINS.get(130)==expected,'FROZEN_PUBLISHER_RELEASE_PINS')
 staged=pub.staged_release(pubdir/'stage-v130')
 live=pub.current_release(R/'11_packages',130)
 require(staged.manifest==live.manifest and staged.archive==live.archive,'STAGE_LIVE_RELEASE_DIFFERENCE')
 manifest_raw=live.manifest
 reviewed={key:live.members[name] for key,name in (
  ('reviewed_helper_raw','deepseek_harness_canary.py'),('reviewed_guard_raw','qf_research_profile_guard.mjs'),
  ('reviewed_pins_raw','qf_research_profile_pins.json'))}
 old_path=R/'11_packages/research_supply'/r.OLD_ID/'policy.json'
 oldraw=read(old_path,r.OLD_SHA);old=r.load(oldraw)
 original_path=R/'11_packages/research_supply'/r.ORIGINAL_ID/'policy.json'
 c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
 c.execute('PRAGMA query_only=ON');deadline=time.monotonic()+15
 c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000);c.execute('BEGIN')
 head=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
 def history(tid):
  result={}
  for name in ('tasks','results','evidence_index'):
   rows=c.execute("SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",
    (old['canonical_floor'],str(R/'14_ledgers'/f'{name}.jsonl'),tid)).fetchall()
   require(len(rows)<=100,'HISTORY_BOUND')
   result[name]=[dict(json.loads(raw),_v8_commit_seq=seq) for seq,raw in rows]
  return result
 failure_history=history(r.FAILED_TASK);preflight_history=history(trusted['preflight_task_id'])
 rows=c.execute('SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? ORDER BY commit_seq,ordinal LIMIT 20001',
  (old['canonical_floor'],str(R/'14_ledgers/tasks.jsonl'))).fetchall()
 require(len(rows)<=20000,'TASK_INVENTORY_BOUND');latest={}
 for seq,raw in rows:
  obj=json.loads(raw);tid=obj.get('task_id','')
  if tid.startswith(r.ORIGINAL_ID):latest[tid]=dict(obj,_v8_commit_seq=seq)
 active=[{'task_id':tid,'status':obj.get('status')} for tid,obj in latest.items()
  if obj.get('status') not in ('completed','failed','rejected','cancelled','expired','superseded')]
 c.close()
 def raw_evidence(hist,kind):
  rows=[x for x in hist['evidence_index'] if x.get('evidence_type')==kind]
  require(bool(rows) and len({x.get('content_sha256') for x in rows})==1,'RAW_EVIDENCE_CONFLICT')
  item=rows[-1];name=item['stored_as'];require(Path(name).name==name,'RAW_EVIDENCE_PATH')
  return read(R/'03_evidence/inbox'/name,item['content_sha256'])
 publications=[];inventory={};counts={}
 for identifier in (r.ORIGINAL_ID,r.ORIGINAL_ID+'-repair1',r.OLD_ID):
  requests=R/'11_packages/research_supply'/identifier/'requests'
  dirs=sorted(p for p in requests.iterdir() if not p.name.startswith('.'))
  require(all(p.is_dir() and not p.is_symlink() and p.name.isdigit() for p in dirs),'ROUND_DIRECTORY')
  require(len(dirs)==1 and dirs[0].name=='001','EXTRA_RESERVED_ROUND')
  inventory[identifier]=[str(p.relative_to(R)) for p in dirs];counts[identifier]=len(dirs)
  for directory in dirs:
   for p in directory.iterdir():
    if p.name not in ('request.json','decision.json'):publications.append(str(p.relative_to(R)))
 publications.extend(str(p.relative_to(R)) for p in (R/'11_packages/research_programs').glob(r.ORIGINAL_ID+'*'))
 publications.extend(v['path'] for v in registry['programs'] if r.ORIGINAL_ID in v['path'])
 enabled=[v for v in registry['programs'] if v.get('enabled')]
 require(len(enabled)==1,'PROGRAM_OWNER_CARDINALITY')
 previous=r.load(supply.checked(R,enabled[0]).read_bytes())
 choice,_=program_runtime(previous,R);require(choice['status'] in QUIESCENT,'PROGRAM_NOT_QUIESCENT')
 request_raw=read(old_path.parent/'requests/001/request.json',r.REQUEST_SHA)
 decision_raw=read(old_path.parent/'requests/001/decision.json',r.DECISION_SHA)
 state_raw=read(R/'14_ledgers/research_development_supply_state.json')
 settlement,projection=settlement_and_projection(prep_manifest,state_raw)
 now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 fresh={'observed_at':now,'canonical_head':head,'active_root_sha256':ROOT_SHA,
  'worker_idle':True,'worker_identity':worker,'active_policy':registry['development_supply'],
  'repair3_exists':path.parent.exists(),'repair2_request_count':counts[r.OLD_ID],
  'repair2_round_files':sorted(p.name for p in (old_path.parent/'requests/001').iterdir()),
  'allocation_round_counts':counts,'allocation_publications':publications,'active_research_tasks':active,
  'round_inventory':inventory,'predecessor_program':enabled[0],'predecessor_selection':choice,
  'current_projection':projection,'historical_settlement_sha256':r.sha(settlement),
  'active_task_inventory_scope':'Allocation tasks since immutable canonical floor; global idle checked separately'}
 facts={'original_raw':read(original_path),'predecessor_raw':oldraw,
  'repair1_policy_raw':read(R/'11_packages/research_supply'/(r.ORIGINAL_ID+'-repair1')/'policy.json'),
  'repair1_receipt_raw':read(B/'same-allocation-repair1-v128/receipt.json'),
  'repair2_receipt_raw':read(B/'same-allocation-repair2-v129/receipt.json'),
  'settlement_raw':settlement,'request_raw':request_raw,'decision_raw':decision_raw,
  'failure_raw':raw_evidence(failure_history,'deepseek_harness_real_research'),
  'preflight_raw':raw_evidence(preflight_history,'deepseek_harness_attestation'),
  'failure_history':failure_history,'preflight_history':preflight_history,
  'fresh_state':fresh,'manifest_raw':manifest_raw,**reviewed}
 prepared=r.prepare(facts,trusted_raw,TRUST_SHA,now);new=prepared['policy']
 require(new['research_profile'].get('route_selection_basis')==old['research_profile'].get('route_selection_basis'),
  'ROUTE_BASIS_CHANGED')
 validate_policy(new,datetime.datetime.now(datetime.timezone.utc))
 newraw=r.json_bytes(new);after_registry=r.load(before)
 after_registry['development_supply']={'enabled':True,'path':str(path.relative_to(R)),'sha256':r.sha(newraw)}
 after=supply.encoded(after_registry)
 receipt={'at':now,'status':'SAME_ALLOCATION_REPAIR3_PREVIEW_VALID' if ACTION=='preview' else 'SAME_ALLOCATION_REPAIR3_ACTIVE',
  'old_policy':registry['development_supply'],'new_policy':after_registry['development_supply'],
  'policy_identity':prepared['policy_identity_sha256'],'remaining_budget':prepared['budget_remaining'],
  'expiry_unchanged':prepared['expires_at'],'reservation_refunded':False,'total_failed_reservations_retained':3,
  'registry_before_sha256':r.sha(before),'registry_after_sha256':r.sha(after),
  'fresh_state':fresh,'preflight':new['same_contract_repair']['proof'],
  'receiver_sha256':RECEIVER_SHA,'trusted_input_sha256':TRUST_SHA,'publisher_sha256':PUBLISHER_SHA,
  'qualification_sha256':QUALIFICATION_SHA,'fresh_projection_sha256':r.sha(state_raw),
  'historical_settlement_sha256':r.sha(settlement),
  'facts_hashes':{key:r.sha(v) if isinstance(v,bytes) else r.digest(v) for key,v in facts.items()},
  'task_writer':'existing observer_candidate_bridge and safe_task_ingestion',
  'direct_dispatch':False,'economic_acceptance':False}
 if ACTION=='activate':
  plan=tx.build_plan(registry_path=reg,policy_path=path,transaction_dir=outdir,pins=pins,
   before=before,after=after,prepared=r.json_bytes(prepared),receipt=supply.encoded(receipt),policy=newraw)
  receiver_guard()
  require(read(reg)==before,'REGISTRY_CHANGED_BEFORE_CAS')
  require(read(R/'14_ledgers/research_development_supply_state.json')==state_raw,'CURRENT_PROJECTION_CHANGED_BEFORE_CAS')
  pub.current_release(R/'11_packages',130)
  final_gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,
   task_risk_class='PACKAGE_ATTESTATION',task_type='worker_package_attestation')
  require(final_gate.get('dispatch_eligible') is True,'WORKER_CHANGED_BEFORE_CAS')
  transaction=tx.apply_or_recover(**common,plan_raw=plan)
  receipt={**receipt,'transaction_observation':transaction}
 print(json.dumps(receipt))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=('qualify', 'preview', 'activate'), required=True)
    parser.add_argument('--trusted', type=Path, default=HERE/'main-trusted130.json')
    parser.add_argument('--expected-trusted-sha256')
    parser.add_argument('--expected-publisher-sha256')
    parser.add_argument('--execute', action='store_true', help='Required with activate; never a qualification option')
    args = parser.parse_args()
    require(args.execute == (args.action == 'activate'), 'activate_requires_execute_other_actions_forbid_it')
    files = prep_files()
    trust_rel = None
    if args.action != 'qualify':
        path = trusted_inputs(args.trusted, args.expected_trusted_sha256, args.expected_publisher_sha256)
        trust_rel = str(path.relative_to(HERE));files.append(path)
    qualification_path = HERE/'repair3-native-tests.json'
    qualification_sha = None
    if args.action != 'qualify' and qualification_path.exists():
        qualification_sha = sha(plain(qualification_path));files.append(qualification_path)
    # Missing qualification is deferred until after the durable recovery branch.
    from context import REMOTE, run, stage_files
    root_check = run("\nimport hashlib,json\nfrom pathlib import Path\np=Path('/opt/quant-fabric/00_root_seed/current_root_package.json')\nprint(json.dumps({'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))\n", 15)
    require(root_check['sha256'] == ROOT_SHA, 'ROOT_CHANGED_BEFORE_STAGING')
    stage = stage_files(files)
    prefix = ''.join(key+'='+repr(value)+'\n' for key,value in {
        'BASE':REMOTE, 'ACTION':args.action, 'PREP_SHA':PREP_SHA, 'ROOT_SHA':ROOT_SHA,
        'RECEIVER_SHA':RECEIVER_SHA, 'RECEIVER_MANIFEST_SHA':RECEIVER_MANIFEST_SHA,
        'PREP_HELPER_SHA':PREP_HELPER_SHA, 'TX_SHA':TX_SHA, 'TRUST_REL':trust_rel,
        'TRUST_SHA':args.expected_trusted_sha256, 'PUBLISHER_SHA':args.expected_publisher_sha256,
        'QUALIFICATION_SHA':qualification_sha}.items())
    result = run(prefix+REMOTE_CODE, 210 if args.action == 'qualify' else 100)
    if args.action == 'qualify':
        raw = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()
        if qualification_path.exists():
            # Do not replace prior qualification; retain this observation below.
            require(json.loads(plain(qualification_path)).get('prep_manifest_sha256') == PREP_SHA,
                    'EXISTING_QUALIFICATION_CONFLICT')
        elif result['status'] == 'NATIVE_QUALIFIED':
            with qualification_path.open('xb') as stream:stream.write(raw)
    output = HERE/'repair3-adapter-receipts';output.mkdir(exist_ok=True)
    path = output/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+args.action+'.json')
    raw = (json.dumps({'result':result,'stage':stage,'adapter_sha256':sha(Path(__file__).read_bytes())},
                      ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()
    with path.open('xb') as stream:stream.write(raw)
    print(json.dumps({'receipt':str(path),'receipt_sha256':sha(raw),'result':result}))
    return 1 if result['status']=='NATIVE_FAILURE' else 0


if __name__ == '__main__':
    raise SystemExit(main())
