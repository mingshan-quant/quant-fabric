"""Scoped no-dispatch hold for a proven impossible proposed entry; no refund."""
import json
from context import B, REMOTE, run, save

result=run('BASE='+repr(REMOTE)+'\n'+r'''
import datetime,fcntl,hashlib,json,sys
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'proposal-feasibility-hold'
sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as supply
if D.exists():raise ValueError('existing_hold_reconcile')
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 path=R/supply.REGISTRY;before=path.read_bytes();registry=json.loads(before)
 ref=registry['development_supply']
 if ref.get('enabled') is not True or not ref['path'].endswith('economic-loop-supply-c01-20260919-repair4/policy.json'):raise ValueError('supply_owner_changed')
 policy=supply.load(supply.checked(R,ref))
 directory=R/'11_packages/research_supply'/policy['policy_id']/'requests/002'
 if (directory/'decision.json').exists() or (directory/'publication.json').exists() or (directory/'publication-intent.json').exists():raise ValueError('already_consumed_do_not_overwrite')
 request=supply.load(directory/'request.json')
 history=supply.canonical_request(R,request['task']['task_id'],policy['canonical_floor'])
 received=supply.received_proposal(R,request,history)
 if received['status']!='RECEIVED' or received['reference']['sha256']!='b2f0d38477af5a73579b10aeeb8b1ecc572ace5d99a8ac2005f2d8c40d2ec7bc':raise ValueError('actual_proposal_changed')
 contract=received['model']['freqtrade_followup']['execution_contract']
 std=next(x for x in contract['features'] if x['name']=='vol120')
 if std['transforms']!=[{'baseline_lag':1,'min_periods':120,'op':'rolling_std','window':120}]:raise ValueError('different_math')
 if contract['signals']['enter_long'] is not None or contract['signals']['enter_short']['op']!='all' or {'feature':'vol120','op':'lt','value':0.0} not in contract['signals']['enter_short']['args']:raise ValueError('different_signal')
 D.mkdir()
 supply.frozen(D/'registry.preimage.json',before)
 registry['development_supply']['enabled']=False
 after=supply.encoded(registry)
 intent={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'only new supply publication/admission; Hub other work unchanged',
 'reason':'PROVEN_IMPOSSIBLE_STD_LT_ZERO_ENTRY','source_reference':received['reference'],
 'before_sha256':supply.sha(before),'after_sha256':supply.sha(after),'policy_unchanged':True,'refund':False,
 'raw_response_unchanged':True,'economic_dispatch_performed':False}
 supply.frozen(D/'intent.json',supply.encoded(intent));supply.replace_checked(path,before,after)
 supply.frozen(D/'receipt.json',supply.encoded({**intent,'status':'SCOPED_SUPPLY_HOLD_APPLIED'}))
 print(json.dumps({**intent,'status':'SCOPED_SUPPLY_HOLD_APPLIED','receipt_sha256':supply.sha((D/'receipt.json').read_bytes())}))
''',60)
save('proposal-feasibility-hold-receipt.json',result)
print(json.dumps(result,indent=2))
