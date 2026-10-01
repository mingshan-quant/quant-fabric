"""Local deterministic closure for read-only native-entrypoint investigation."""
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
sha=lambda raw:hashlib.sha256(raw).hexdigest()
load=lambda n:json.loads((B/n).read_bytes())
a,b,c=[load('acceptance-entrypoint-refresh.raw'+str(i)+'.json') for i in (1,2,3)]
prior=load('fresh-authority-receipts.json')
files={r['path']:r for x in [a,b,c] for r in x['files']}
checks=[]
def check(name,condition):
    assert condition,name
    checks.append(name)
for path,r in files.items():
    check('capture_hash:'+path,sha(r['text'].encode())==r['sha256'])
oldfiles={r['path']:r for r in prior['files']}
for r in c['old_authority_hash_readback']:
    check('old_authority_unchanged:'+r['path'],r['sha256']==oldfiles[r['path']]['sha256'])
check('previous_governance_freeze_unchanged',sha((B/'manifest.json').read_bytes())=='dd1983255d709b97db94835b16680f7e6828562068b8c31cab2ef3d62325ba0f')
accepted=next(r for r in a['registry']['records'] if r.get('canonical_accepted'))
check('prior_signed_receipt_readback',files[accepted['acceptance_evidence_path']]['sha256']==accepted['acceptance_evidence_sha256'])
flow={r['id']:r for r in a['prior_native_flow']}
check('prior_native_request',flow[92582]['role']=='user' and flow[92582]['content_sha256']=='9006f25930b2be896eba257c0575aa31c22f5dff1c115e62ead251e2fb6a80ee')
commands={r['message_id']:r for r in b['historical_commands'] if r['function']=='terminal'}
check('prior_terminal_verify',commands[92596]['command_source'].find('verify_paired_readiness_20260913.py')>=0)
check('prior_terminal_generator',commands[92615]['command_source'].find('generate_paired_readiness_acceptance_20260913.py')>=0)
check('prior_terminal_consumer',commands[92617]['command_source'].find('canonical_delivery_registry.py')>=0)
check('generator_return_success_metadata',flow[92616]['return_metadata']['exit_code']==0)
check('new_intake_not_observed',a['successor_intake_matches']==[])
check('socket_present',f'pid={a["current_process"]["pid"]},' in b['unix_listeners'] and '/hermes/gateway.sock' in b['unix_listeners'])
check('no_gateway_TCP_listener_observed',f'pid={a["current_process"]["pid"]},' not in a['listeners'])
native_session=load('native-intake-refs.json')['receiver_session']

result={
 'schema':'acceptance_entrypoint_readonly_refresh_v1',
 'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'live-preflight-20260913',
 'status':'NO_ALREADY_AUTHORIZED_CODEX_CALLABLE_ACCEPTANCE_INGRESS_PROVED',
 'cutoffs':{'process_and_history':a['ended_at'],'commands_and_unix_sockets':b['at'],'source_and_grant':c['at']},
 'decisive_answer':{'prior_real_ingress':'Authorized QQ platform inbound, not filesystem registry notification.',
  'current_codex_callable_submission':None,'ready_to_execute_command':None,
  'do_not_infer':'An existing helper that writes a signed acceptance is a post-review artifact producer, not an independent reviewer ingress.',
  'needed_edge':'An already authorized sender/request path into the qualified native Hermes agent, bound to the NEW exact freeze, with receive/claim and resulting verdict. No such Codex-callable ingress was established by this bounded read-only inspection.'},
 'prior_1241_flow':{
  'session':native_session['id'],'platform':'qqbot','profile':'default',
  'intake':{'message_id':92582,'request_sha256':flow[92582]['content_sha256'],'timestamp':flow[92582]['timestamp'],'request_scope':'Exact previous paired-readiness frozen identity; independent engineering acceptance only'},
  'native_agent_gate':{'source':'gateway/run_inbound.py','sequence':['112:_hm_admit_event','186:_is_user_authorized_for_source','1242:_claim_active_session_slot','1259:_handle_message_with_agent'],'claim_scope':'Native agent-session lease, not an automatic registry review claim'},
  'actual_tools':['search_files','read_file','write_file','terminal','patch'],
  'verify_command':commands[92596],
  'acceptance_producer_command':commands[92615],
  'consumer_command':commands[92617],
  'actual_producer':'09_configs/hermes/scripts/generate_paired_readiness_acceptance_20260913.py; Hermes authored this target-specific artifact script. It is not hub_canonical_accept.py invocation in the recorded lane.',
  'history_preserved':'The first artifact was rejected for unexpected scope, then generator was corrected and a separate accepted artifact consumed. Terminal timeouts at messages92608/92614 remain failures; later actual registry receipt, not outer exit0, establishes consumption.',
  'accepted_artifact':accepted['acceptance_evidence_path'],'accepted_sha256':accepted['acceptance_evidence_sha256'],
  'registry_event':accepted['event_id'],'registry_recorded_at':accepted['recorded_at'],
  'manifest_sha256':accepted['manifest_sha256'],'delivery_identity':accepted['delivery_identity'],
  'acceptance_reusable_for117':False,'signer_executable_not_builder_permission':True},
 'freeze_to_native_request':{
  'proven_edges':['Frozen manifest exists and registry discovers identity','Outbound observer can notify/ACK','Prior authorized QQ user message bound exact manifest','Native Hermes invoked tools and generated acceptance','Registry consumed that acceptance'],
  'unproven_edge':'Freeze registration -> automatic authorized native Hermes review request. Historical QQ user ingress bridged that edge; registry did not.',
  'successor_native_intake_matches':a['successor_intake_matches'],'query_scope':a['message_scope'],
  'limitation':'No matches in the stated bounded state.db window is not proof of absence in every possible store. No speculative ingress request made.'},
 'existing_surfaces':[
  {'surface':'QQ native Gateway','state':'Historically received and consumed exact previous scope; current service running; qqbot connected is an older timestamped self-report, not fresh request ACK','codex_ingress':'No authenticated sender tool/API from Codex proved; no bot-to-self send or spoofed event'},
  {'surface':'--accept-hooks','state':'Allows declared shell hooks and outbound webhooks at startup','proof':'gateway/run_startup.py:896-909','not':'HTTP inbound authorization or review request endpoint'},
  {'surface':'/opt/quant-fabric/09_configs/hermes/gateway.sock','state':'Current Hermes PID716796 owns listening Unix socket','verbs':['identify','status','pause-for-update'],'proof':['gateway/control_socket.py:136-137,200-213','gateway/run.py:5022-5064'],'not':'No request payload/agent-submit verb; no socket request sent'},
  {'surface':'Hermes native HTTP API source','implemented_routes':['POST /v1/runs','POST /api/sessions/{session_id}/chat','POST /api/sessions/{session_id}/chat/stream'],'state':'Source capability exists, but no TCP listener owned by current Gateway PID observed; no api_server platform in captured runtime state; actual configuration/authorized client not established','proof':'gateway/platforms/api_server.py:81-95,940-947,1125-1133,3826-3854','auth':'Dedicated scoped API authorization required; no credentials inspected, no endpoint tried, no listener enabled','not':'Do not mistake Quant Fabric18080/18081/18443 listeners for Hermes native request receiver'},
  {'surface':'canonical_delivery_notification_dispatch.py','state':'Outbound no-agent notification and registry ACK','not':'Independent execution, receive/claim or approval'},
  {'surface':'generate_paired_readiness_acceptance_20260913.py','state':'Hardcoded previous delivery/manifest/snapshots','not':'Generic acceptance receiver; do not invoke, modify or copy to self-sign117'},
  {'surface':'Old CLI launcher/session','state':'Previous ended/stopped records remain stopped','not':'No resume/retry/new launch or approval inferred from prior success'}],
 'approval':{'fresh_nonsecret_config':c['approval_stanza'],'successor_request_scoped_approval':'NOT_ESTABLISHED','new_approval_requested':False,'prior_native_tool_success':'Does not confer blanket future native approval','in_memory_pending_request':'Not inspected or inferred from stale gateway state'},
 'grant':{'old_116_pins':'UNCHANGED','readback':c['old_authority_hash_readback'],'carryforward':'Only after exact repaired target independent acceptance and applicable governance disposition; no editing original hashes, new grant, revocation or direct retry.'},
 'gaps':['No proved Codex-callable already-authorized native intake for new successor','No current successor receive/claim/approval/verdict at capture','HTTP implementation presence is not runtime enablement/client authorization','Single-file qqbot.py probe was absent; this is layout uncertainty, not platform absence; actual qqbot session/flow is proven'],
 'stop_rule':'No additional broad audit, model dispatch, test invocation, credential lookup, old-session resume or new approval is justified by this result. Main can freeze/publish already-authorized work; use a genuinely authorized native ingress if separately established.',
 'side_effects':{'production_writes':0,'model_invocations':0,'native_approvals':0,'signatures':0,'allocation_changes':0,'dispatches':0,'control_socket_requests':0,'HTTP_probes':0,'credential_files_opened':0},
 'sources':[{'path':p,'sha256':r['sha256'],'bytes':r['bytes']} for p,r in sorted(files.items())],
 'checks':{'passed':len(checks),'names':checks,'scope':'Deterministic source/metadata/reference checks; not an independent acceptance rerun'},
 'next_receiver':'Main, via this shared local sidecar. Hermes receives only through an actual authorized native request; delivery-to-Hermes not asserted.'}

def write_once(name,obj):
    raw=(json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode();p=B/name
    if p.exists():assert p.read_bytes()==raw
    else:
        with p.open('xb') as f:f.write(raw)
write_once('acceptance-entrypoint-refresh.json',result)
print(json.dumps({'checks':len(checks),'path':str(B/'acceptance-entrypoint-refresh.json'),'sha256':sha((B/'acceptance-entrypoint-refresh.json').read_bytes())}))
