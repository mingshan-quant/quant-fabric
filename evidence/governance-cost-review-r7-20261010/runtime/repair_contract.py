"""One manual repair of the fixed observed R1 capture failure, same task/state.

Main supplies actual independent candidate qualification; this module does not
manufacture permission, acceptance, billing or remote cancellation evidence.
"""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import task_authority as a

ATTEMPT='governance-repair-02'
OUTPUT_CAP=16384
UPPER_MICRO_CNY=2*1048576+8*OUTPUT_CAP
RECEIPT_SHA='61f2ead9f8189368826a5917f856c32aae7ead13be85d9e0dde505518cddb2dd'
SESSION_SHA='ac2cd937d838780abdc992a9533445cf93bf9ab9009f0c28cb865b5597eca1f7'
PHYSICAL_SHA='024ce8c9799b99e05119f3d7f0dced441179772e341e0e447683b2495d40bcc4'


def load(directory, registration):
    directory=Path(directory)
    raw=a.read(directory/'attempt1-evidence.json')
    a.need(hashlib.sha256(raw).hexdigest()==RECEIPT_SHA,'actual_attempt1_receipt')
    receipt=a.strict(raw)
    a.need(receipt['schema']=='qf_native_governance_attempt1_nonsecret_receipt_v1','attempt1_schema')
    # Check actual private originals, not just a copied summary claiming exit.
    for original in receipt['originals']:
        path=Path(original['path'])
        a.need(path.parent==a.STATE and path.name not in ('.','..'),'attempt1_source_path')
        body=a.read(directory/path.name)
        a.need(len(body)==original['bytes'] and hashlib.sha256(body).hexdigest()==original['sha256'],
               'attempt1_original_drift')
    records=receipt['records']; start=records['execution-start.json']
    identity=records['execution-native-identity.json']; exit_record=records['native-launch-exit.json']
    a.need(start['registration_sha256']==registration['raw_sha256'] and
           start['owner_sha256']==a.OWNER_SHA and start['receiver_task_id']==a.RECEIVER,'attempt1_authority')
    request=a.read(directory/'HERMES_GOVERNANCE_REQUEST.md',65536)
    request_sha=hashlib.sha256(request).hexdigest()
    a.need(start['request_sha256']==request_sha==identity['request_sha256'],'attempt1_request')
    result_raw=a.read(directory/'execution-native-result.private.json',2097152)
    a.need(hashlib.sha256(result_raw).hexdigest()==receipt['sdk']['native_result_sha256'],
           'attempt1_sdk_original_drift')
    result=a.strict(result_raw)
    a.need(result.get('completed') is False and result.get('failed') is True and
           result.get('error')=='peak_once:response_bound' and type(result.get('api_calls')) is int and
           result['api_calls']==1,'attempt1_failure_not_qualified')
    a.need(exit_record['schema']=='qf_native_once_launch_exit_v1' and
           type(exit_record['returncode']) is int and exit_record['returncode']==2 and
           type(exit_record['pid']) is int and exit_record['pid']>0 and
           a.stamp(exit_record['finished_utc'])<=datetime.now(timezone.utc) and
           exit_record['provider_cancellation_proven'] is False,'local_exit_evidence')
    prior_request_sha=request_sha
    request_sha=hashlib.sha256(a.read(directory/'HERMES_GOVERNANCE_REPAIR_REQUEST.md',65536)).hexdigest()
    qraw=a.read(directory/'qualification-repair-02.json'); q=a.strict(qraw)
    expected={'schema':'qf_governance_repair02_qualification_v1','complete_task_id':a.COMPLETE_TASK,
        'receiver_task_id':a.RECEIVER,'owner_source_sha256':a.OWNER_SHA,
        'registration_sha256':registration['raw_sha256'],'request_sha256':request_sha,
        'attempt_key':ATTEMPT,'prior_session_sha256':SESSION_SHA,'prior_physical_sha256':PHYSICAL_SHA,
        'request_mode':'NONSTREAM','max_new_physical_requests':1,'native_sessions':1,
        'max_potential_provider_requests':2,'output_cap':OUTPUT_CAP,'reserved_upper_micro_cny':UPPER_MICRO_CNY,'local_concurrency':1,'automatic_retry':False,
        'manual_repair':True,'previous_remote_state':'UNKNOWN'}
    a.need(type(q) is dict and set(q)==set(expected)|{'source_qualification'},'repair_qualification_shape')
    for key,value in expected.items():
        a.need(type(q[key]) is type(value) and q[key]==value,'repair_qualification:'+key)
    a.ref(directory,q['source_qualification'])
    return dict(expected,qualification_sha256=hashlib.sha256(qraw).hexdigest(),
        source_qualification=q['source_qualification'],receipt_sha256=RECEIPT_SHA,
        local_exit_proven=True,previous_charge_status='UNKNOWN',prior_request_sha256=prior_request_sha)
