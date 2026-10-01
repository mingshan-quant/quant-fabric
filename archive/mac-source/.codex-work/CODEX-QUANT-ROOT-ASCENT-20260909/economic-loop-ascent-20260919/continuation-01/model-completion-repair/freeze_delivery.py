"""Freeze scoped helper delivery, preserving all former targets."""
from datetime import datetime, timezone
import json
from pathlib import Path
from build_candidate import HERE, sha, enc, freeze

C=HERE.parent
PUB=C/'worker-publication/targets/v129'
def ref(path,base=C):
    raw=path.read_bytes()
    return {'path':str(path.relative_to(base)),'sha256':sha(raw),'bytes':len(raw)}

def main():
    raw=(C/'chain-evidence/20260919T231725725420Z.json').read_bytes()
    if sha(raw)!='d74d380cb0b705117bd5082f50a53523992b4a2bbc192eb5001d60d82c075dd7':raise ValueError('raw inspection changed')
    record=json.loads(raw)['evidence'][47]
    if record['reference']['sha256']!='e743e4f2d13c41331b9e930ecc4deaecb66705a3cb9412ccb26eb6fd468c9807':raise ValueError('failure specimen')
    value=record['value'];run=value['research_artifact']['run'];guard=run['profile_proof'];usage=value['usage']
    fact={'schema':'completion_failure_scoped_observation_v1',
          'source_capture':ref(C/'chain-evidence/20260919T231725725420Z.json'),
          'original_raw_reference':record['reference'],'raw_reference_is_not_reconstructed_raw_bytes':True,
          'task_id':value['task_id'],'created_at':value['created_at'],
          'run':{k:run[k] for k in ['duration_ms','returncode','timeout','stdout_chars','stdout_sha256','structured_output_complete']},
          'guard':{k:guard.get(k) for k in ['completed','failure','request_attempts','model_requests','output_tokens','output_bytes','request_max_tokens','tool_schemas','prompt_sha256','input_sha256']},
          'reported_usage':{k:usage.get(k) for k in ['usage_records','prompt_tokens','completion_tokens','reasoning_tokens','total_tokens']},
          'historical_reasoning_effort':'NOT_DIRECTLY_OBSERVED',
          'historical_usage_event_mapping':'ORIGINAL_WINDOWS_SESSION_JSONL_UNAVAILABLE',
          'actual_model_reasoning_content_copied':False,'budget_refund_or_history_rewrite':False}
    freeze(HERE/'failure-observation.json',enc(fact)+b'\n')
    closure=json.loads((HERE/'closure-proof.json').read_bytes())
    proof_paths=[HERE/'closure-proof.json',HERE/'current-sse-proof.json',HERE/'failure-observation.json']
    for run in closure['runs']:
        if 'result' in run:proof_paths.extend(p for p in (HERE/run['result']['path']).parent.rglob('*') if p.is_file())
    extra=json.loads((HERE/'current-sse-proof.json').read_bytes())
    proof_paths.extend(p for p in (HERE/extra['result']['path']).parent.rglob('*') if p.is_file())
    proof_paths.extend(p for p in (HERE/closure['raw_test_directory']).iterdir() if p.is_file())
    proof_paths.extend(p for d in ['candidate','fixture','regression','release129'] for p in (HERE/d).rglob('*') if p.is_file())
    proof_paths.extend(HERE/n for n in ['README.md','build_candidate.py','test_accounting.py','run_qualification.py','qualify_current_sse.py','freeze_delivery.py','current-sse.stdout.txt','current-sse.stderr.txt'])
    files=[ref(p) for p in sorted(set(proof_paths))]
    registry={'schema':'worker129_completion_helper_delivery_v1','status':'QUALIFIED_LOCAL_CANDIDATE_STAGED_FOR_MAIN',
      'at':datetime.now(timezone.utc).isoformat(),'scope':'CONTINUATION-01 model completion/accounting repair only',
      'evidence':files,'publisher_delivery':ref(PUB/'delivery-staged-v129.json'),
      'publisher':ref(PUB/'publish_worker_v129.py'),'formal_preparation':json.loads((PUB/'preparation-receipt.json').read_bytes()),
      'baseline_readonly':ref(PUB/'base-readonly.json'),
      'tests':{'distinct_behavior':106,'optimized_repeat':17,'current_SSE_layout_matrix_repeat':11,'isolated_publication_recovery':34},
      'new_completion_policy':{'contract':'qf_structured_completion_v129','reasoning_effort':'low','response_format':'json_object'},
      'unchanged':{'max_tokens':8192,'model_requests':1,'timeout_seconds':240,'tools':[],'retries':0,
                   'provider_model_credentials':True,'economic_prompt_inputs_DSL_cost_evaluation':True,'official_dependency_pins':True},
      'official_sources':['https://api-docs.deepseek.com/api/create-chat-completion/',
                          'https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/',
                          'https://api-docs.deepseek.com/guides/json_mode/'],
      'source_proof':closure['official_source_inputs'],
      'gaps':['Real Windows129 native preflight not run by helper','Real model completion and research quality unproved',
              'Historical exact reasoning effort and per-event usage duplication unproved without original session JSONL',
              'Windows reverse activation not proved by Hub recovery tests'],
      'production_writes':0,'model_calls':0,'dispatch':False,'budget_changes':False,'historical_evidence_changed':False,
      'independent_acceptance':False,'economic_evidence_delta':0,'completion_guaranteed':False,
      'next_receiver':'Main: exact idle CAS publication, native model-free qualification, existing authorized governance only; no helper retry'}
    out=enc(registry)+b'\n';freeze(HERE/'DELIVERY.json',out)
    print(json.dumps({'delivery':str(HERE/'DELIVERY.json'),'sha256':sha(out),'publisher':registry['publisher'],'stage':registry['formal_preparation']['target']}))

if __name__=='__main__':main()
