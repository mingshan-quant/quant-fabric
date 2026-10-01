"""Quiesce only new supply requests while repairing proven grammar guidance."""
import json
from context import B, REMOTE, run, save

result=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as supply
s=importlib.util.spec_from_file_location('io',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
root=R/'00_root_seed/current_root_package.json'
assert io.sha(root.read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'),io.lock(R/'14_ledgers/.research_development_supply.lock'):
 p=R/'09_configs/research_programs_v1.json';before=p.read_bytes();registry=json.loads(before)
 ref=registry['development_supply'];assert ref['enabled'] is True
 policy_path=R/ref['path'];raw=policy_path.read_bytes();assert io.sha(raw)==ref['sha256']
 policy=json.loads(raw);assert policy['policy_id']=='economic-loop-supply-c01-20260919-repair3'
 rounds=supply.rounds_at(R,policy)
 assert len(rounds)==1 and rounds[0]['decision']['status']=='PROPOSAL_REJECTED'
 assert rounds[0]['decision']['reason']=='signals_missing'
 assert io.sha((rounds[0]['directory']/'decision.json').read_bytes())=='ca609963ab8393cad7c429c47823e7ed8a1e435b43b345a48c80c1a7270ecb88'
 assert not (rounds[0]['directory']/'publication.json').exists()
 history=supply.canonical_request(R,rounds[0]['request']['task']['task_id'],policy['canonical_floor'])
 assert history['tasks'][-1]['status'] in supply.TERMINAL
 dest=B/'supply-grammar-hold';assert not dest.exists(),'existing_hold_must_be_reconciled'
 now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 intent={'at':now,'reason':'typed DSL guidance generated prose signals; preserve remaining reservations until versioned repair',
  'scope':'development_supply only; existing research, reporting and evidence consumers remain enabled',
  'policy_reference':ref.copy(),'registry_before_sha256':io.sha(before),'next_consumer':'same-Mission Codex grammar correction publication',
  'resume_condition':'tested explicit grammar revision and same-allocation transaction; never timer-based re-enable',
  'old_requests_preserved':True,'budget_refund':False,'economic_task_changed':False}
 io.frozen(dest/'registry.preimage.json',before);io.frozen(dest/'intent.json',io.encoded(intent))
 registry['development_supply']={**ref,'enabled':False,'engineering_hold_reference':str((dest/'intent.json').relative_to(R))}
 after=io.encoded(registry);io.replace_checked(p,before,after)
 supply.publish_state(R,policy,'WAIT_SAME_CONTRACT_GRAMMAR_REPAIR',reason='signals_missing',
   hold_reference=str(dest/'intent.json'),proposals_remaining=2,economic_executions_remaining=4)
 result={**intent,'status':'SCOPED_SUPPLY_HOLD_APPLIED','registry_after_sha256':io.sha(after),
  'no_new_scheduler':True,'other_registry_fields_unchanged':all(registry[k]==json.loads(before)[k] for k in registry if k!='development_supply')}
 io.frozen(dest/'receipt.json',io.encoded(result))
print(json.dumps(result))
''',60)
save('supply-grammar-hold-receipt.json',result)
print(json.dumps(result,ensure_ascii=False,indent=2))
