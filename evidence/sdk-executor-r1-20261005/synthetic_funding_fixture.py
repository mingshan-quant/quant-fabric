"""Explicit offline issuer/signature/available-funds double; actual kernel only."""
import json
from pathlib import Path

def fund(f,initial=False):
    A=f.engine.__class__.__module__
    if 'unchanged_adapter193f503' in A:return  # Original counterexample has original v1 semantics.
    if initial:
        f.request['purpose']='INITIAL_GOVERNANCE_ONLY';f.request_ref=f.ref('04_reports/request.json',f.request);f.grant['request']=f.request_ref
    upper=f.ref('04_reports/upper.json',{'schema':'quant-fabric/available-engineering-resource/1','resource_id':'SYNTHETIC-UPPER','currency':'CNY','available_verified':True,'status':'AVAILABLE','inventory_command_id':'SYNTHETIC-INVENTORY','available_cost':'2.07','expires_at':f.grant['expires_at']})
    f.engine.kernel.submit_command('SYNTHETIC-INVENTORY','engineering_resource_inventory_v1',[(f.root/'14_ledgers/results.jsonl',{'SYNTHETIC_INVENTORY':True})],root=f.root,metadata={'inventory':upper,'currency':'CNY','available_cost':'2.07','economic_execution':False})
    owner=f.ref('04_reports/owner.json',{'schema':'quant-fabric/owner-bounded-spending-decision/1','allocation_id':'SYNTHETIC-ALLOCATION','currency':'CNY','maximum_cost':'2.07','verdict':'AUTHORIZE_SPENDING','SYNTHETIC_NOT_ACTUAL_PERMISSION':True})
    allocation={'schema':'quant-fabric/engineering-financial-allocation/1','decision_owner':'cloud-hub-01 / Hermes','verdict':'AUTHORIZE_BOUNDED_SPENDING','request':f.request_ref,'limits':f.cap,'active_root_sha256':f.rootsha,'economic_execution':False,'not_before':f.grant['not_before'],'expires_at':f.grant['expires_at'],'allocation_id':'SYNTHETIC-ALLOCATION','upper_resource_id':'SYNTHETIC-UPPER','owner_spending_decision':owner,'upper_available_resource':upper,'purpose':'INITIAL_GOVERNANCE_ONLY' if initial else 'ENGINEERING_NATIVE_ONLY'}
    ref=f.ref('04_reports/allocation.json',allocation);p2=f.ref('15_hub_acceptance/review_snapshots/funding.json',{'engineering_financial_authorization':allocation})
    sig=f.ref('15_hub_acceptance/funding-sig.json',{'SYNTHETIC_NOT_SIGNATURE':True,'manifest_sha256':ref['sha256'],'manifest_path':str(f.root/ref['path']),'active_root_sha256':f.rootsha,'p2_snapshot_path':str(f.root/p2['path']),'p2_snapshot_sha256':p2['sha256']})
    oldrefresh=f.refresh
    f.refresh=lambda:{'canonical_accepted':oldrefresh()['canonical_accepted']+[{'canonical_accepted':True,'manifest_sha256':ref['sha256'],'manifest_path':str(f.root/ref['path']),'acceptance_evidence_sha256':sig['sha256'],'active_root_sha256':f.rootsha}]}
    f.engine.kernel.submit_command('engineering-funding:SYNTHETIC-ALLOCATION','engineering_funding_allocation_v1',[(f.root/'14_ledgers/results.jsonl',{'SYNTHETIC_ALLOCATION':True})],root=f.root,metadata={'allocation':ref,'acceptance':sig,'upper_resource_id':'SYNTHETIC-UPPER'})
    f.grant.update(schema='quant-fabric/engineering-native-resource/2',funding_allocation=ref,funding_acceptance=sig)
    f.persist_grant();return allocation
