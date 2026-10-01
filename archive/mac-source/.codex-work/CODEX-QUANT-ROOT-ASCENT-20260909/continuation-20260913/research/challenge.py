"""Fresh Builder-only serialized challenges. All process/network I/O is inert."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
from unittest.mock import patch
import uuid

B=Path(__file__).resolve().parent
MODE='candidate' if '--candidate' in sys.argv else 'current'
RUN=B/('behavior-'+MODE)
RUN.mkdir(exist_ok=False)
ROOT=RUN/'isolated-root'
(ROOT/'14_ledgers').mkdir(parents=True)
TEMP=RUN/'temp';TEMP.mkdir()
tempfile.tempdir=str(TEMP)
os.environ['QF_ROOT']=str(ROOT)
sys.dont_write_bytecode=True
START=time.monotonic()
DENIED=[]

def fence(event,args):
    if event in ('subprocess.Popen','os.system','socket.connect','socket.connect_ex'):
        DENIED.append(event);raise RuntimeError('test_external_io_forbidden:'+event)
    if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
        path=Path(args[0]).resolve();mode=args[1] or '';flags=args[2] or 0
        writing=any(x in str(mode) for x in 'wax+') or flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)
        if writing and not path.is_relative_to(RUN):
            DENIED.append(str(path));raise RuntimeError('test_write_outside_sink')
        if not path.is_relative_to(B) and ('/03_evidence/inbox/' in str(path) or 'validation_escrow' in str(path) or '/.ssh/' in str(path) or 'hermes/config' in str(path)):
            DENIED.append(str(path));raise RuntimeError('test_protected_read_forbidden')
    if event=='sqlite3.connect' and not Path(args[0]).resolve().is_relative_to(ROOT):
        DENIED.append(str(args[0]));raise RuntimeError('test_production_sqlite_forbidden')
    if event in ('os.mkdir','os.remove','os.rmdir','os.chmod','os.rename'):
        targets=args[:2] if event=='os.rename' else args[:1]
        for index,target in enumerate(targets):
            if not isinstance(target,(str,bytes,os.PathLike)):continue
            path=Path(target)
            fd=args[index+2] if event=='os.rename' else args[-1]
            if not path.is_absolute() and isinstance(fd,int) and fd>=0:
                path=Path(os.readlink('/proc/self/fd/'+str(fd)))/path
            if not path.resolve().is_relative_to(RUN):
                DENIED.append(str(target));raise RuntimeError('test_mutation_outside_sink')

sys.addaudithook(fence)
sys.path[:0]=[str(B/'snapshot/10_scripts'),'/opt/quant-fabric/10_scripts']
import blind_hypothesis_admission as contract
import v81_information_gain_controller as producer
import safe_task_ingestion as ingestion
import observer_candidate_bridge as observer
import capacity_guard

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(name,data):
    path=RUN/name
    with path.open('x') as f:json.dump(data,f,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)
    return {'path':str(path.relative_to(B)),'sha256':sha(path)}

PINS={}
for module in (contract,producer,ingestion,observer):
    p=Path(module.__file__);live=Path('/opt/quant-fabric/10_scripts')/p.name
    assert sha(p)==sha(live),('live_source_changed',p.name)
    PINS[p.name]=sha(p)
for name in ('deepseek_harness_canary.py','local_worker_client.py'):
    path=B/'snapshot/11_packages/local-worker-client_windows_v1'/name
    live=Path('/opt/quant-fabric/11_packages/local-worker-client_windows_v1')/name
    assert sha(path)==sha(live),('worker_source_changed',name)
    PINS[name]=sha(path)

public=json.loads((B/'public-data-authority.json').read_bytes())
old=json.loads((B/'readback-initial.json').read_bytes())['public_precommit']['projection']
artifact=copy.deepcopy(old['pending_candidate']['task_params']['input_artifact'])
artifact.update(observed_at_utc=datetime.fromtimestamp(public['last_panel_ms']/1000,timezone.utc).isoformat(),
                validation_cutoff_timestamp_ms=public['last_panel_ms'],
                visible_summary=producer.compact_visible_summary(public['feature_rows']),
                visible_prompt_event_counts={k:v['event_count'] for k,v in public['visible_summary']['operators'].items()},
                data_quality_provenance_sha256=contract.digest(public['diagnostics']))
artifact['source_artifact_sha256']=contract.digest({k:v for k,v in artifact.items() if k!='source_artifact_sha256'})
# Public features are real; authority and hidden sink are explicitly synthetic.
escrow={'schema_version':'TEST_ONLY_EMPTY_ESCROW_NO_OUTCOMES','records':[],
        'source_artifact_sha256':artifact['source_artifact_sha256'],
        'cost_contract':{'round_trip_fee_rate':0.0008,'round_trip_slippage_rate':0.0006,
                         'funding_rate_per_8h_proxy':0.0001,'stress_extra_slippage_rate':0.0016}}
metadata={'sample_count_basis':{'schema_version':producer.COUNT_BASIS_SCHEMA,
          'effective_observed_counts':public['all_feature_operator_counts'],
          'count_source':'feature_only_current_public_readback_not_trial_eligibility',
          'visible_prompt_event_counts':artifact['visible_prompt_event_counts']}}
for key,path in {'ROOT':ROOT,'LEDGERS':ROOT/'14_ledgers','REPORTS':ROOT/'04_reports',
                 'INBOX':ROOT/'03_evidence/inbox','STATE':ROOT/'14_ledgers/v81_information_gain_state.json',
                 'EVENTS':ROOT/'14_ledgers/v81_information_gain_events.jsonl',
                 'ESCROW_DIR':ROOT/'14_ledgers/v81_validation_escrow',
                 'LATEST_REPORT':ROOT/'04_reports/v81_information_gain_latest.json'}.items():setattr(producer,key,path)
producer.write_json(producer.STATE,{'phase':'ORTHOGONAL_REFORMULATION',
    'family_id':'TEST-ONLY-QF-20260913-PUBLIC-FLOW-CHALLENGE','family_trials':[],
    'test_only':True,'authority':'synthetic_isolated_precommit_not_owner_grant'})
with patch.object(producer,'worker_ready',return_value=(True,{'node':'local-01','test_only':True})), \
     patch.object(producer,'build_precommit',return_value=(artifact,escrow,metadata)):
    report=producer._refresh_locked()
assert report['status']=='CANDIDATE_READY',report
candidate=report['candidate']
task=observer.build_task('v81_blind_hypothesis',observer.HANDLER_MAP['v81_blind_hypothesis'],'20260913',candidate=candidate)
task=json.loads(json.dumps(task,ensure_ascii=True,allow_nan=False))
assert task['task_id']!=old['pending_candidate']['task_id'] and '003' not in task['task_id']
TASK_REF=save('serialized-task.json',{'test_only':True,'owner_authority':False,'task':task})
PRECOMMIT_REF=save('precommit.json',json.loads(producer.STATE.read_text()))
GATE={'dispatch_eligible':True,'decision':'ALLOW','blockers':[],'test_only':True}

def ingest(payload):
    with patch.object(ingestion,'evaluate_worker_dispatch',return_value=GATE), \
         patch.object(capacity_guard,'current_policy',return_value={'admission_allowed':True,'test_only':True,'blockers':[]}):
        return ingestion.ingest_tasks([payload],source='TEST_ONLY_BUILDER_CHALLENGER',dry_run=False,write_evidence=True)

CASES=[]
accepted=ingest(task)
assert accepted['manifest']['ingested'] and not accepted['manifest']['errors'],accepted
assert accepted['manifest']['canonical_transaction'] and all(x['ok'] for x in accepted['manifest']['post_write_confirmations'])
CASES.append({'case':'fresh_public_producer_observer_real_isolated_ingestion','expected':'admit_to_isolated_ledger',
              'pass':True,'raw':save('admission-positive.json',accepted)})
replay=ingest(task)
assert replay['manifest']['skipped'][0]['reason']=='task_id_seen' and not replay['manifest']['canonical_transaction']
CASES.append({'case':'same_serialized_identity_replay_no_second_admission','pass':True,'raw':save('admission-replay.json',replay)})
for name,mutate,expect in [
    ('operator_record_missing_trigger',lambda p:p['allowed_operators'][0].pop('trigger'),'allowed_operator_contract_invalid'),
    ('rehashed_blacklist_conflict',lambda p:p['input_artifact'].update(observed_lineage_blacklist_mechanism_level=[p['allowed_operators'][0]['operator_id']]),'observed_operator_requires_governed_reopen'),
    ('nested_hyphenated_leakage',lambda p:p['input_artifact'].update(extra=[{'nested':{'future-return':0}}]),'outcome_leakage')]:
    bad=copy.deepcopy(task);mutate(bad['params'])
    a=bad['params']['input_artifact'];a['source_artifact_sha256']=contract.digest({k:v for k,v in a.items() if k!='source_artifact_sha256'})
    result=ingest(json.loads(json.dumps(bad)))
    assert not result['manifest']['ingested'] and expect in str(result['manifest']['errors']),result
    CASES.append({'case':name,'pass':True,'stub_calls':0,'raw':save(name+'.json',{'task':bad,'result':result})})

worker_path=B/'snapshot/11_packages/local-worker-client_windows_v1/local_worker_client.py'
method=next(n for n in ast.walk(ast.parse(worker_path.read_text())) if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_blind_hypothesis')
ns={'json':json,'hashlib':hashlib,'uuid':uuid}
exec(compile(ast.Module(body=[method],type_ignores=[]),str(worker_path),'exec'),ns)
invoke=ns[method.name]
helper_path=(B/'candidate/deepseek_harness_canary.py') if MODE=='candidate' else worker_path.with_name('deepseek_harness_canary.py')
spec=importlib.util.spec_from_file_location('tested_helper',helper_path)
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
PINS['tested_helper']=sha(helper_path)
CALLS=[]

def consume(name,change=None):
    sink=RUN/name;sink.mkdir()
    class Worker:
        work_dir=sink
        def _safe_write_json(self,path,value):path.write_text(json.dumps(value,ensure_ascii=True,sort_keys=True))
        def _finalize_light_evidence(self,tid,kind,value,evtype):return value
        def _deepseek_harness_probe(self,mode,timeout,extra_args):
            request=json.loads(Path(extra_args[1]).read_bytes())
            response={'mechanism_class':'TEST_ONLY_relative_aggressive_flow_with_positioning',
                'economic_rationale':'TEST_ONLY deterministic response; no economic inference',
                'operator_id':'cross_asset_flow_crowding','response':'reversal','horizon_hours':4,
                'direction':-1,'hypothesis':'TEST_ONLY bounded reversal hypothesis',
                'falsifiers':['TEST_ONLY full cost null'],'independent_test_requirements':['new lawful preregistration'],
                'data_requirements':['actual costs missing'],'minimum_events':60,'abstain':False,
                'evidence_used':['visible_summary.operators.cross_asset_flow_crowding'],
                'uncertainty':'TEST_ONLY','challenge_nonce':request['challenge_nonce'],
                'non_fixture_guard':True,'outcome_blind_guard':True}
            if change:change(response)
            def process(command,**kwargs):
                CALLS.append({'case':name,'argv_sha256':contract.digest(command),'actual_external_call':False})
                assert command[:4]==['cmd.exe','/d','/c','call']
                assert not any(c in command[-1] for c in '<>&|^%!')
                (sink/'stub-response.json').write_text(json.dumps(response,sort_keys=True))
                return types.SimpleNamespace(returncode=0,stdout=json.dumps(response),stderr='deterministic test progress')
            def overlay(root,sessions):
                p=root/'TEST_ONLY_overlay.json';p.write_text('{}');return p
            with patch.object(helper,'resolve_dsh',return_value=Path('C:/Program Files/TEST_ONLY/dsh.cmd')), \
                 patch.object(helper,'write_session_overlay',side_effect=overlay), \
                 patch.object(helper,'session_inventory',return_value={}), \
                 patch.object(helper,'usage_from_sessions',return_value={'usage_records':1,'input_tokens':0,'output_tokens':0,'test_only':True}), \
                 patch.object(helper.subprocess,'run',side_effect=process):
                result=helper.blind_hypothesis(extra_args[1])
            (sink/'helper-envelope.json').write_text(json.dumps(result,sort_keys=True))
            return {'returncode':0,'timeout':False,'stderr':'','_stdout_full':json.dumps(result,ensure_ascii=True,sort_keys=True)}
    evidence=invoke(Worker(),task['task_id'],copy.deepcopy(task['params']))
    ref=save(name+'-worker.json',{'test_only':True,'economic_evidence':False,'evidence':evidence})
    return evidence,ref

positive,ref=consume('positive_flow_reversal_4h_cmd_transport')
assert positive['status_ok'] is True
CASES.append({'case':'positive_flow_reversal_4h_cmd_transport','pass':True,'raw':ref})
abstain,ref=consume('positive_abstention',lambda r:r.update(abstain=True,operator_id='',response='',horizon_hours=0,direction=0,minimum_events=0))
assert abstain['status_ok'] is True
CASES.append({'case':'positive_abstention_with_no_selected_operator','pass':True,'raw':ref})
for name,change in [
    ('negative_nonnumeric_minimum_events',lambda r:r.update(minimum_events='sixty')),
    ('negative_boolean_horizon',lambda r:r.update(horizon_hours=True)),
    ('negative_scalar_requirements',lambda r:r.update(independent_test_requirements='not-a-list'))]:
    result,ref=consume(name,change)
    error=None
    if name=='negative_nonnumeric_minimum_events' and result['status_ok']:
        try:producer.fast_screen(result['model_response'],escrow)
        except (TypeError,ValueError) as exc:error=type(exc).__name__+':'+str(exc)
        assert error,'malformed response unexpectedly consumable'
    CASES.append({'case':name,'expected':'fail_closed_worker_result','pass':result['status_ok'] is False,
                  'actual_worker_status_ok':result['status_ok'],'empty_synthetic_escrow_consumer_error':error,'raw':ref})

summary={'kind':'BUILDER_CHALLENGE_NOT_FORMAL_ACCEPTANCE','at':datetime.now(timezone.utc).isoformat(),
 'mode':MODE,'pins':PINS,'task':TASK_REF,'precommit':PRECOMMIT_REF,'cases':CASES,'stub_calls':CALLS,
 'runtime_seconds':round(time.monotonic()-START,6),'actual_model_calls':0,'economic_dispatches':0,
 'economic_results':0,'protected_outcomes_read':False,'test_authority_is_not_owner_grant':True,
 'substitutions':['public feature-only build_precommit return with empty TEST escrow','synthetic initial family authority',
 'worker_ready and admission worker dispatch gate','capacity policy input','DSH process and usage I/O','final evidence sink'],
 'worker_handler':'complete unmodified AST method from current published source; not Windows SYSTEM execution',
 'producer_and_observer':'whole pinned modules; real candidate constructor, JSON roundtrip, ingest_tasks, isolated canonical kernel',
 'formal_acceptance':False,'denied_io':DENIED,'passed':sum(c['pass'] for c in CASES),'total':len(CASES)}
assert not DENIED,DENIED
save('RESULTS.json',summary)
print(json.dumps({'mode':MODE,'passed':summary['passed'],'total':summary['total'],'cases':[{k:c[k] for k in ('case','pass','actual_worker_status_ok','empty_synthetic_escrow_consumer_error') if k in c} for c in CASES]},indent=2))
