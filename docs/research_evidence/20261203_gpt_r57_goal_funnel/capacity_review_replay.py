#!/usr/bin/env python3
"""Portable replay of the unchanged 22 independent PR1063 capacity checks.

Usage: python capacity_review_replay.py --source-root /path/to/PR1063/checkout
Stdout is one JSON result. Exit 0 means all 22 checks passed; 1 means a check
failed. A source-pin failure aborts before importing production modules.

Only four pinned modules are needed. Production file bytes must match exactly.
For the two unchanged dependencies ONLY, exactly one extra trailing LF from the
original local retrieval copy may be ignored for hash verification; no other
whitespace or source normalization is accepted and no source file is rewritten.

All resources and journal records are synthetic. Manifest/registration validators
are explicit fixture seams. Actual decide/cohort/journal-scan functions run.
This is not Mini/Docker/ARM64/production/economic-effect verification. The RAM
rule is deliberately conservative and may double count charged working memory.
No network, keys, orders, production state writes or persistent fixture files.
"""
from copy import deepcopy
import argparse,hashlib,json,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.dont_write_bytecode=True
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-root',required=True,type=Path)
args=parser.parse_args()
SOURCE=args.source_root.resolve()
PINS={'core/producer/throughput.py': {'sha256': 'feb5d49391533d1eb66458abcfd68d3e5ace7a3cd0a8484ec9d55de4b493dcdc', 'mode': 'EXACT'}, 'producer/freqai_historical_run.py': {'sha256': '1a7c1c4ebf998afc4e88d30f8e4e4a9f8b75b60bdcf668ae4dcc512cf87d8a01', 'mode': 'EXACT'}, 'core/producer/supply_core.py': {'sha256': '47d02c7cdd5f9a2d64777d450a21497c79e7d0c76c93122e0a56a7f2b53f67a1', 'mode': 'EXACT_OR_ONE_ADDED_TERMINAL_LF', 'git_blob': 'd87ee454301d3442884fbf81ba74bc685cf1b452'}, 'producer/freqai_research.py': {'sha256': '10ece3ac903c7e8241dc8e8da83d72bd203bd18da841297f023d4d3b02d37baa', 'mode': 'EXACT_OR_ONE_ADDED_TERMINAL_LF', 'git_blob': '4f179ccdeb9a66a2fbe19d6990b5fdd733ac4c62'}}
verified=[]
for name,pin in PINS.items():
 path=SOURCE/name
 if path.is_symlink() or not path.is_file():raise SystemExit('source_path_missing_or_symlink:'+name)
 raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest();normalization='NONE'
 if digest!=pin['sha256'] and pin['mode']=='EXACT_OR_ONE_ADDED_TERMINAL_LF' and raw.endswith(b'\n') and hashlib.sha256(raw[:-1]).hexdigest()==pin['sha256']:
  normalization='ONE_ADDED_TERMINAL_LF_IGNORED_FOR_VERIFICATION_ONLY'
 elif digest!=pin['sha256']:raise SystemExit('source_sha256_mismatch:'+name)
 verified.append(dict(path=name,raw_sha256=digest,expected_sha256=pin['sha256'],normalization=normalization))
init=SOURCE/'producer/__init__.py'
if init.exists():
 raw=init.read_bytes();expected='f8cfd3159166740849e1fb7e7b274aa461dd05c8'
 def git_blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
 if init.is_symlink() or not any(git_blob(b)==expected for b in [raw]+([raw[:-1]]if raw.endswith(b'\n')else [])):
  raise SystemExit('producer_package_init_changed')
 package_scope='PINNED_ORIGINAL_PACKAGE_INIT'
else:
 # The reviewed local slice used this namespace layout. A full PR checkout
 # includes the separately pinned original __init__.py above.
 import types
 package=types.ModuleType('producer');package.__path__=[str(SOURCE/'producer')]
 sys.modules['producer']=package
 package_scope='NAMESPACE_SOURCE_SLICE_NO_PACKAGE_INIT'
sys.path[:0]=[str(SOURCE/'core/producer'),str(SOURCE)]
import throughput as T
from producer import freqai_historical_run as H
for module,name in [(T,'core/producer/throughput.py'),(T.S,'core/producer/supply_core.py'),(H,'producer/freqai_historical_run.py'),(H.F,'producer/freqai_research.py')]:
 if Path(module.__file__).resolve()!=(SOURCE/name).resolve():raise SystemExit('loaded_module_path_mismatch:'+name)

G=1024**3;source='c'*64
limits={'maximum':2,'memory_bytes':6*G,'nano_cpus':6_000_000_000}
sample={'cpu_pct':0,'memory_available_fraction':.75,'disk_free_bytes':100*G,'disk_total_bytes':200*G,
 'paging_bytes_per_second':0,'cpu_capacity':6,'sample_started_epoch':1000,'sample_ended_epoch':1001,
 'resource_sources':{'os_domain':'linux_psutil','system_boot_id':'11111111-1111-1111-1111-111111111111',
 'cpu':{'visible_cores':18},'system_cpu_pct':0,'system_memory_available_bytes':48*G,'system_memory_total_bytes':64*G,
 'container':{'state':'OBSERVED','cpu_pct':0,'memory_max_bytes':6*G,
 'memory_working_set_estimate_bytes':0,'memory_headroom_bytes':6*G}}}
cases=[]
def check(name,wanted,actual):cases.append({'case':name,'pass':wanted==actual,'expected':wanted,'actual':actual})
def decide(current=sample,peer=None,maximum=2,level='满'):
 if peer is None:peer={'state':'BOUND','active':0,'source_manifest_sha256':source}
 return T.decide(current,level=level,max_history_children=maximum,child_resources=limits,peer_commitments=peer)
first=decide();envelope=first['history_cohort_budget']
check('first_locked_claim_budget_two',2,first['safe_concurrency'])
peer={'state':'BOUND','active':1,'source_manifest_sha256':source,'envelope':envelope}
busy=deepcopy(sample);busy['resource_sources']['system_cpu_pct']=100/3
second=decide(busy,peer)
check('original_cpu_false_refusal_fixed',(1,1,2),(second['history_active_children'],second['history_additional_children'],second['safe_concurrency']))
check('same_envelope_reused_once',envelope,second['history_cohort_budget'])
ram=deepcopy(sample);ram['resource_sources']['system_memory_available_bytes']=17*G;ram['memory_available_fraction']=.4
blocked=decide(ram,peer)
check('current_external_ram_blocks_new_not_old',(0,1),(blocked['history_additional_children'],blocked['safe_concurrency']))
check('downgrade_keeps_original',(0,1),(decide(sample,peer,level='低')['history_additional_children'],decide(sample,peer,level='低')['safe_concurrency']))
active_two=dict(peer,active=2)
check('lower_max_keeps_two_old',(0,2),(decide(sample,active_two,maximum=1)['history_additional_children'],decide(sample,active_two,maximum=1)['safe_concurrency']))
for label in ('boot','parent_memory','parent_cpu','child_limits','source','legacy'):
 s=deepcopy(sample);p=deepcopy(peer)
 if label=='boot':s['resource_sources']['system_boot_id']='22222222-2222-2222-2222-222222222222'
 elif label=='parent_memory':s['resource_sources']['container']['memory_max_bytes']=7*G
 elif label=='parent_cpu':s['cpu_capacity']=7
 elif label=='child_limits':p['envelope']['identity']['child_cpu']=5_000_000_000
 elif label=='source':p['source_manifest_sha256']='e'*64
 else:p={'state':'UNKNOWN','active':1,'source_manifest_sha256':source}
 result=decide(s,p)
 check(label+'_preserves_old_blocks_new',(False,0,1),(result['ok'],result['history_additional_children'],result['safe_concurrency']))

# Actual journal scan; only unchanged manifest/registration validation seams are synthetic.
with tempfile.TemporaryDirectory(prefix='journal-fixture-')as folder:
 root=Path(folder);(root/'records').mkdir();journal=root/'records/qfthin_research.jsonl'
 def append(name,state):
  body={'kind':H.F.OFFLINE_BATCH_KIND,'state':state}
  if state=='READY':body['spec']={'backend':'NATIVE_RULE_BACKTEST'}
  with journal.open('a')as f:f.write(json.dumps({'experiment_id':name,'result':body})+'\n')
 rows={}
 def set_row(name,budget):
  result={'state':'RUNNING','resource_admission':{}}
  if budget is not None:result['resource_admission']['history_cohort_budget']=budget
  rows[name]={'origin':{'result':{'spec':{}}},'running':{'result':result}}
 def records(root,names):return ({n:rows[n]for n in names},[])
 def running(root,name,spec):return rows[name]['origin'],rows[name]['running']
 with patch.object(H,'_source_manifest',return_value=source),patch.object(H.F,'_offline_records',side_effect=records),patch.object(H,'_running',side_effect=running):
  append('a','READY');append('a','RUNNING');set_row('a',envelope)
  before=journal.read_bytes();unpublished=H.cohort_commitments(root)
  check('unpublished_RUNNING_keeps_commitment',(1,'BOUND'),(unpublished['active'],unpublished['state']))
  check('reader_does_not_rewrite_journal',before,journal.read_bytes())
  set_row('a',None);legacy=H.cohort_commitments(root)
  check('legacy_RUNNING_not_minted_to_budget',('UNKNOWN',1),(legacy['state'],legacy['active']))
  set_row('a',envelope);append('b','READY');append('b','RUNNING');other=deepcopy(envelope);other['created_at']=1002;set_row('b',other)
  mixed=H.cohort_commitments(root);check('mixed_budget_rejected',('UNKNOWN',2),(mixed['state'],mixed['active']))
  append('a','FAILED');append('b','DECIDED');released=H.cohort_commitments(root)
  check('all_terminal_release_original_budget',{'state':'BOUND','active':0,'source_manifest_sha256':source},released)
  next_round=decide(sample,released)
  check('new_round_can_freeze_two',2,next_round['safe_concurrency'])

# Uniform v3 conservative RAM rule: check the initial-claim branch.
initial=deepcopy(sample);initial.update(memory_available_fraction=15/32,cpu_pct=10)
initial['resource_sources'].update(system_memory_total_bytes=32*G,system_memory_available_bytes=15*G,system_cpu_pct=10)
initial['resource_sources']['cpu']['visible_cores']=32
initial['resource_sources']['container'].update(cpu_pct=50,memory_working_set_estimate_bytes=3*G,memory_headroom_bytes=3*G)
initial_decision=decide(initial)
initial_full=6+6*initial_decision['history_additional_children']
check('initial_full_ram_commitment_within_current_available',True,initial_full<=15)

# The same three extra checks from the frozen v3 independent review.
for name in ('unknown_boot','non_linux'):
 s=deepcopy(sample)
 if name=='unknown_boot':s['resource_sources']['system_boot_id']='UNKNOWN'
 else:s['resource_sources']['os_domain']='darwin_psutil'
 r=decide(s,peer)
 check(name,(False,0,1),(r['ok'],r['history_additional_children'],r['safe_concurrency']))
with tempfile.TemporaryDirectory(prefix='inspect-fixture-')as d:
 root=Path(d);(root/'records').mkdir()
 with (root/'records/qfthin_research.jsonl').open('w')as f:
  for state in ('READY','RUNNING'):
   value={'kind':H.F.OFFLINE_BATCH_KIND,'state':state}
   if state=='READY':value['spec']={'backend':'NATIVE_RULE_BACKTEST'}
   f.write(json.dumps({'experiment_id':'a','result':value})+'\n')
 with patch.object(H,'_source_manifest',return_value=source),patch.object(H.F,'_offline_records',return_value=({'a':{'origin':{'result':{'spec':{}}}}},[])),patch.object(H,'_running',side_effect=H.InspectRunning('synthetic_original_uncertain')):
  r=H.cohort_commitments(root)
 check('InspectRunning',{'state':'UNKNOWN','active':1,'source_manifest_sha256':source},r)
if len(cases)!=22:raise SystemExit('independent_check_count_changed')
out={'schema':'r57_capacity_independent_replay/v1','reviewed_pr':1063,
 'reviewed_code_head':'704abb603300df373109e754b56782b190a22d1b',
 'scope':'SYNTHETIC_NOT_MINI_FIELD_NO_PRODUCTION_GO','source_root':str(SOURCE),
 'source_verification':verified,'package_scope':package_scope,
 'fixture_seams':['_source_manifest','F._offline_records','_running'],
 'production_files_written':False,'passed':sum(c['pass']for c in cases),'total':len(cases),
 'first':first,'second':second,'external_ram_block':blocked,
 'initial_ram_case':{'available_gib':15,'full_commitments_gib':initial_full,'decision':initial_decision},'cases':cases}
print(json.dumps(out,indent=2,default=lambda v:v.decode()if isinstance(v,bytes)else str(v)))
if out['passed']!=22:raise SystemExit(1)
