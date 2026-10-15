"""Pure original receipt/cost tests in a removed synthetic inbox. No DB/network/SDK."""
from copy import deepcopy
from datetime import datetime,timezone
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import types

HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent
sys.path.insert(0,str(HERE/'runtime'));sys.dont_write_bytecode=True
import qf_ft9_received_cost_r1 as h
import qf_ft9_evidence_transport_r1 as t
c,legacy=h.cost();fixture=json.loads((BASE/'typed-ft9-capsule-forward-r2/verification/SYNTHETIC_REQUEST.json').read_bytes())
source,parts=c.read_capsule(base64.b64decode(fixture['capsule_b64']))
program={'program_id':'synthetic-ft9-source-receipt','trials':[{'trial_id':'t1'}],'budget':{'max_executions':1},'cost_model':{'fee_per_side':fixture['params']['fee'],'slippage_per_side':0},'review_consumer':'synthetic-no-authority'}
params=deepcopy(fixture['params']);params.update(D_ft_child_export='typed-FT9-finite-backtesting-memory-r5',runtime_profile='freqtrade-2026.9-staged-v1',
    research_only=True,live_forbidden=True,dry_run_forbidden=True,auto_download_missing_data=False,
    candidate_stage='development',slippage_assumption=0,research_program_id=program['program_id'],research_program_sha256=h.digest(program),research_program_trial_id='t1',timeout_seconds=120,execution_contract_sha256=params['deterministic_validator_metadata']['execution_contract_sha256'],
    research_input_artifact={'artifact_id':'synthetic-fixed','artifact_version':'1','bundle_sha256':'a'*64,'manifest_sha256':'b'*64,'research_identity':{'fixture':'NOT_MARKET_DATA'}},
    require_cashflow_worker_identity={'version':'193','package_hash':'c'*64,'source_hash':'d'*64,'manifest_identity_hash':'e'*64})
ctx=deepcopy(source['context']);ctx['params_sha256']=c.params_digest(params);window=fixture['window']
# Preserve the actual retained fixture time fields; never fill absent native
# facts from request defaults. The first private-loader failure is retained.
native=json.loads(parts['stats.json'])['strategy'][params['strategy_class']]
meta=json.loads(parts['export_metadata.json']);assert meta[params['strategy_class']]['backtest_start_ts']*1000==native['backtest_start_ts'] and meta[params['strategy_class']]['backtest_end_ts']*1000==native['backtest_end_ts']
raw=c.make_capsule(parts['stats.json'],json.dumps(meta).encode(),params,parts['strategy.py'],
    json.loads(parts['runtime_audit.json']),source['runtime_identity'],ctx,window)
structured,paired,bound,s=h.summary(raw,params,ctx,window)
process={'returncode':0,'timeout':False,'input_fully_sent':True,'pipe_threads_closed':True,
         'tree_exit_confirmed':True,'job_close_confirmed':True,'terminal_marker_committed':True,'schema':'typed_FT9_memory_kernel_process_r7','elapsed_seconds':1,
         'stdout_bytes':100,'stderr_bytes':0,'stdout_sha256':'0'*64,'stderr_sha256':'0'*64,'request_sha256':'1'*64,
         'raw_stderr_exported':False,'automatic_retry':False,'refund':False}
parent={'capsule_reference':{'context':ctx,'bytes':len(raw),'sha256':h.sha(raw)},
    'process':process,'verifier_process':deepcopy(process),'candidate':paired,
    'capture_identity':{'stats_sha256':s['files']['stats.json']['sha256'],
        'metadata_sha256':s['files']['export_metadata.json']['sha256'],'runtime_identity':s['runtime_identity'],
        'execution_window_seconds':window},
    'parent_preparation':{'retained_artifact':{'prepared':dict(params['research_input_artifact'],ok=True)}}}
task={'task_id':ctx['task_id'],'claim_id':ctx['claim_id'],'worker_generation':ctx['worker_generation'],
      'target_node':'local-01','params':params,'claimed_at':datetime.fromtimestamp(window[0]-1,timezone.utc).isoformat(),'_v8_commit_seq':10}
prepared=types.SimpleNamespace(task=task)
doc_raw=t.document(prepared,raw,parent);ev=json.loads(doc_raw)

def index(name,raw,kind,seq):
    value={'task_id':task['task_id'],'node_id':'local-01','evidence_id':'evidence:'+str(seq),'stored_as':name,
        'size_bytes':len(raw),'content_sha256':h.sha(raw),'evidence_type':kind,'kernel_commit_seq':seq,
        'timestamp':datetime.fromtimestamp(window[1]+1,timezone.utc).isoformat()}
    value['producer_attestation']={'attestation_status':'VERIFIED','runtime_identity_match':True,
        'authenticated_scope':'node_bound','node_id':'local-01','conflicts':[],
        'lineage':{'task_id':task['task_id'],'claim_id':task['claim_id'],'evidence_id':value['evidence_id']},
        'runtime_identity':dict(params['require_cashflow_worker_identity'],worker_version='193',
            runtime_instance_id=task['worker_generation'],worker_generation=task['worker_generation']),
        'artifact_binding':{'bound':True,'hub_computed':True,'artifact_id':name,'artifact_sha256':h.sha(raw)}}
    return value

cases=[]
def check(name,ok):
    assert ok,name;cases.append({'name':name,'status':'PASS'})
def reject(name,fn,code):
    try:fn()
    except (ValueError,KeyError,TypeError,OSError) as error:
        assert code in str(error),(name,str(error));cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':str(error)})
    else:raise AssertionError(name)
with tempfile.TemporaryDirectory() as directory:
    root=Path(directory);inbox=root/'03_evidence/inbox';inbox.mkdir(parents=True)
    (inbox/'capsule.zip').write_bytes(raw);(inbox/'result.json').write_bytes(doc_raw)
    src=index('capsule.zip',raw,h.TYPE,11);res=index('result.json',doc_raw,'freqtrade_min_backtest',12)
    consume=lambda docs=None,row=None,value=None,q=None,cl=None:h.recompute_received(value or ev,row or res,[src] if docs is None else docs,q or params,cl or task,root)
    actual=consume();check('canonical_claim_bound_received_bytes_native_v3_recomputed',actual['hub_recomputed'] and actual['structured']==structured)
    check('actual_positive_funding_once_and_both_fee_legs',actual['structured']['trade_cashflow_evidence']['totals']['funding_pnl']=='1' and actual['structured']['trade_cashflow_evidence']['totals']['fees']=='0.21')
    check('no_authority_or_economic_promotion',not actual['execution_eligible'] and not actual['formal_acceptance'] and not actual['economic_promotion'])
    optional=deepcopy(src);optional['producer_attestation']['runtime_identity'].pop('worker_generation');check('original_e9_generation_field_runtime_instance_id_required_duplicate_optional',consume([optional])['hub_recomputed'] is True)
    check('byte_identical_same_claim_replay_idempotent',consume([src,deepcopy(src)])['structured']==actual['structured'])
    reject('missing_capsule_index',lambda:consume([]),'SOURCE_RECEIPT_MISSING')
    bad=deepcopy(src);bad['content_sha256']='0'*64;reject('conflicting_same_claim_digest',lambda:consume([src,bad]),'HUB_COMPUTED_BYTES')
    bad=deepcopy(src);bad['producer_attestation']['lineage']['claim_id']='different';reject('different_claim_source_not_rebound',lambda:consume([bad]),'SOURCE_RECEIPT_MISSING')
    for label,mutate,code in [
        ('unverified',lambda x:x['producer_attestation'].update(attestation_status='OBSERVED'),'AUTHENTICATED_RECEIPT'),
        ('bootstrap_shared',lambda x:x['producer_attestation'].update(authenticated_scope='bootstrap_shared'),'AUTHENTICATED_RECEIPT'),
        ('wrong_generation',lambda x:x['producer_attestation']['runtime_identity'].update(runtime_instance_id='other'),'RECEIPT_RUNTIME'),
        ('wrong_worker_source',lambda x:x['producer_attestation']['runtime_identity'].update(source_hash='0'*64),'RECEIPT_RUNTIME'),
        ('forged_artifact_binding',lambda x:x['producer_attestation']['artifact_binding'].update(hub_computed=False),'HUB_COMPUTED_BYTES'),
        ('before_claim',lambda x:x.update(kernel_commit_seq=10),'CANONICAL_RECEIPT_ORDER'),
        ('size_mismatch',lambda x:x.update(size_bytes=len(raw)+1),'CONFLICTING_CLAIM_CAPSULE'),
        ('traversal',lambda x:(x.update(stored_as='../capsule.zip'),x['producer_attestation']['artifact_binding'].update(artifact_id='../capsule.zip')),'INBOX_BASENAME')]:
        bad=deepcopy(src);mutate(bad);reject(label,lambda bad=bad:consume([bad]),code)
    bad=deepcopy(src);bad['kernel_commit_seq']=13;reject('receipt_after_result_not_backfilled',lambda:consume([bad]),'SOURCE_RECEIPT_MISSING')
    reject('bounded_replays',lambda:consume([src]*5),'REPLAY_BOUND')
    reject('canonical_index_cut_bound',lambda:consume([src]*1001),'INDEX_CUT_BOUND')
    bad=deepcopy(ev);bad['D_FT9_kernel']['process']['tree_exit_confirmed']=False
    reject('unproven_job_terminal',lambda:consume(value=bad),'OWNED_PROCESS_TERMINAL')
    bad=deepcopy(ev);bad['D_FT9_kernel']['source_context']['params_sha256']='0'*64
    reject('canonical_params_hash',lambda:consume(value=bad),'CANONICAL_CONTEXT')
    bad=deepcopy(ev);bad['D_FT9_kernel']['capture_identity']['execution_window_seconds']=[window[0]-10,window[1]]
    reject('execution_before_claim',lambda:consume(value=bad),'CLAIM_EXECUTION_WINDOW')
    bad=deepcopy(ev);bad['structured_backtest_result']['profit_total_abs']=0
    reject('received_object_substitution',lambda:consume(value=bad),'RESULT_OBJECT_BYTES')
    (inbox/'capsule.zip').write_bytes(raw+b'x');reject('mutated_received_file',lambda:consume(),'RECEIVED_BYTES');(inbox/'capsule.zip').write_bytes(raw)
    (inbox/'capsule.zip').unlink();(inbox/'capsule.zip').symlink_to(inbox/'result.json')
    reject('source_symlink',lambda:consume(),'PLAIN_PATH');(inbox/'capsule.zip').unlink();(inbox/'capsule.zip').write_bytes(raw)
    q=deepcopy(params);q['oos_timerange']='20260101-20260103';reject('OOS_rejected',lambda:consume(q=q),'DEVELOPMENT_ONLY')
    q=deepcopy(params);q['require_native_execution_contract_v1']=True;reject('v2_not_relabelled_as_v1',lambda:consume(q=q),'NO_V1_RELABELLING')
    reject('queued_ack_not_success',lambda:t.ack(raw,{'status':'queued_outbox'}),'STORED_ACK_BYTES')
    reject('duplicate_local_not_success',lambda:t.ack(raw,{'status':'stored','file_id':'duplicate_local','size_bytes':len(raw),'content_sha256':h.sha(raw)}),'STORED_ACK_BYTES')
    reject('ACK_wrong_size',lambda:t.ack(raw,{'status':'stored','file_id':'stored.zip','size_bytes':len(raw)+1,'content_sha256':h.sha(raw)}),'STORED_ACK_BYTES')
    check('strict_original_stored_ACK',t.ack(raw,{'status':'stored','file_id':'stored.zip','size_bytes':len(raw),'content_sha256':h.sha(raw)})['status']=='stored')
    check('no_capsule_base64_or_raw_source_in_document','capsule_b64' not in doc_raw.decode() and 'strategy_file_content' not in doc_raw.decode())
    check('small_document',len(doc_raw)<=h.MAX_DOCUMENT)
    # Explicit candidate hashes use real paired report while no cashflow is
    # duplicated under D_FT9_kernel. Result/active reference has a separate8KiB cap.
    check('no_cashflow_array_in_transported_document','"trades":' not in doc_raw.decode() and '"transactions":' not in doc_raw.decode())
    check('parent_candidate_digest_only','candidate' not in ev['D_FT9_kernel'] and ev['D_FT9_kernel']['candidate_sha256']==h.digest(paired))
print(json.dumps({'schema':'FT9_received_capsule_source_tests_r1','tests':len(cases),'cases':cases,'capsule_bytes':len(raw),'document_bytes':len(doc_raw),'synthetic_only':True,'production_calls':0,'economic_acceptance':False},sort_keys=True))
