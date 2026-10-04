"""Read-only initial/general engineering funding contract, original journal only.

This is not an issuer or finance ledger. Original Hermes must actually issue and
register a distinct financial authorization. Technical GO is insufficient.
"""
import json
from pathlib import Path
from decimal import Decimal
import engineering_adapter as A

def validate(engine,request_ref,grant,now,fresh):
    root=engine.root;ref=grant['funding_allocation'];allocation=A.read(root,ref)
    sigref=grant['funding_acceptance'];sig=A.read(root,sigref,'15_hub_acceptance');registry=engine.registry;rootsha=registry.root_sha256()
    A.need(not registry.acceptance_contract_errors(sig),'funding_real_signature')
    p=(root/ref['path']).resolve()
    A.need(sig['manifest_sha256']==ref['sha256'] and Path(sig['manifest_path'])==p and sig['active_root_sha256']==rootsha,'funding_signed_identity')
    A.need(any(r.get('canonical_accepted') is True and r.get('manifest_sha256')==ref['sha256'] and r.get('acceptance_evidence_sha256')==sigref['sha256'] and r.get('active_root_sha256')==rootsha and Path(r.get('manifest_path',''))==p for r in registry.refresh().get('canonical_accepted',[])),'funding_registry')
    p2path=Path(sig['p2_snapshot_path']);A.need(p2path.is_absolute() and p2path.is_relative_to(root/'15_hub_acceptance/review_snapshots'),'funding_p2_path')
    p2=A.read(root,{'path':str(p2path.relative_to(root)),'sha256':sig['p2_snapshot_sha256']},'15_hub_acceptance/review_snapshots')
    A.need(p2.get('engineering_financial_authorization')==allocation,'funding_signed_scope')
    A.need(allocation['schema']=='quant-fabric/engineering-financial-allocation/1' and allocation['decision_owner']=='cloud-hub-01 / Hermes'
           and allocation['verdict']=='AUTHORIZE_BOUNDED_SPENDING' and allocation['request']==request_ref and allocation['limits']==grant['limits']
           and allocation['active_root_sha256']==rootsha and allocation['economic_execution'] is False and allocation['purpose'] in ('INITIAL_GOVERNANCE_ONLY','ENGINEERING_NATIVE_ONLY'),'funding_scope')
    A.need(A.time(allocation['not_before'])<=A.time(grant['not_before']) and A.time(grant['expires_at'])<=A.time(allocation['expires_at']),'funding_window')
    if fresh:A.need(A.time(allocation['not_before'])<=now<A.time(allocation['expires_at']),'funding_expired')
    # Hash-bound originals, not a Builder authorization_ref or no-new-topup flag.
    owner=A.read(root,allocation['owner_spending_decision']);upper=A.read(root,allocation['upper_available_resource'])
    A.need(owner['schema']=='quant-fabric/owner-bounded-spending-decision/1' and owner['verdict']=='AUTHORIZE_SPENDING'
           and owner['allocation_id']==allocation['allocation_id'] and owner['currency']==grant['limits']['currency']
           and A.amount(owner['maximum_cost'])>=A.amount(grant['limits']['maximum_cost']),'owner_spending_scope')
    A.need(upper['schema']=='quant-fabric/available-engineering-resource/1' and upper['resource_id']==allocation['upper_resource_id']
           and upper['currency']==grant['limits']['currency'] and upper['available_verified'] is True
           and upper['status']=='AVAILABLE' and A.amount(upper['available_cost'])>=A.amount(grant['limits']['maximum_cost'])
           and A.time(grant['expires_at'])<=A.time(upper['expires_at']),'real_upper_available_scope')
    # Current original inventory must be registered before allocation. A signed
    # technical object or a governance run is not inventory proof.
    inventory_id=upper['inventory_command_id']
    # Signed allocation must be committed by original issuer to original kernel.
    db=root/'14_ledgers'/engine.kernel.DB_NAME
    with A.sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as c:
        stock=c.execute("SELECT payload_json,commit_seq FROM commands JOIN commits USING(command_id) WHERE command_type='engineering_resource_inventory_v1' AND command_id=?",(inventory_id,)).fetchall()
        A.need(len(stock)==1 and json.loads(stock[0][0])['metadata']=={'inventory':allocation['upper_available_resource'],'currency':upper['currency'],'available_cost':upper['available_cost'],'economic_execution':False},'funding_original_inventory')
        rows=c.execute("SELECT payload_json,commit_seq FROM commands JOIN commits USING(command_id) WHERE command_type='engineering_funding_allocation_v1' AND command_id=?",('engineering-funding:'+allocation['allocation_id'],)).fetchall()
    A.need(len(rows)==1 and stock[0][1]<rows[0][1] and json.loads(rows[0][0])['metadata']=={'allocation':ref,'acceptance':sigref,'upper_resource_id':allocation['upper_resource_id']},'funding_original_registration')
    return allocation
