"""Pure same-contract successor calculation; no budget refund or writes."""
import copy

def successor(old, rounds, worker, repair_proof):
    assert old['policy_id']=='economic-loop-supply-c01-20260919'
    assert old['budget']['max_proposals']==6 and old['budget']['max_economic_executions']==4
    assert old['resource_bound']['maximum_reserved_worker_seconds']==9000
    assert len(rounds)==1 and rounds[0]['sequence']==1
    assert rounds[0]['decision']['status']=='EXECUTION_FAILURE'
    assert rounds[0]['decision'].get('program') is None
    assert worker['version']=='1.1.23.124'
    assert set(worker)=={'version','source_hash','package_hash','manifest_identity_hash'}
    assert all(len(worker[k])==64 and set(worker[k])<=set('0123456789abcdef') for k in worker if k!='version')
    assert repair_proof['no_model_call'] is True and repair_proof['status_ok'] is True
    assert repair_proof['scope']=='research_profile_v1' and repair_proof['worker_identity']==worker
    assert repair_proof['task_id']=='economic-loop-supply-c01-preflight-v124-001'
    assert repair_proof['evidence']['sha256'] and repair_proof['evidence']['path']
    new=copy.deepcopy(old)
    new['policy_id']=old['policy_id']+'-repair1'
    new['worker_version']=worker['version'];new['worker_identity']=copy.deepcopy(worker)
    new['budget']['max_proposals']-=1
    new['resource_bound']['maximum_reserved_worker_seconds']-=old['budget']['max_model_seconds']
    new['same_contract_repair']={
      'predecessor_policy_id':old['policy_id'],
      'predecessor_reserved_proposals':1,'predecessor_economic_executions':0,
      'consumed_reservation_retained_even_when_model_not_started':True,
      'authority':'CONTINUATION-01 existing bounded allocation; no refill or expiry extension',
      'proof':copy.deepcopy(repair_proof),
      'prior_task':rounds[0]['request']['task']['task_id'],
      'prior_request_sha256':rounds[0]['request_reference']['sha256'],
      'prior_decision':copy.deepcopy(rounds[0]['decision'])}
    assert new['expires_at']==old['expires_at'] and new['not_before']==old['not_before']
    assert new['budget']['max_economic_executions']==old['budget']['max_economic_executions']
    assert new['budget']['max_proposals']+1==old['budget']['max_proposals']
    return new
