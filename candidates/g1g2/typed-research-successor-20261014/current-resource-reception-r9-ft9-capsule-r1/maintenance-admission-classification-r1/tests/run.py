"""Isolated AST tests: no original app imports, SDK, network, Windows or DB."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone, timedelta
HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('qf_maintenance_admission_r1', HERE/'runtime/qf_maintenance_admission_r1.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
source=(HERE/'runtime/safe_task_ingestion.maintenance-r1.py').read_text()
original=(HERE/'inputs/safe_task_ingestion.e9.py').read_text()
tree=ast.parse(source); old=ast.parse(original)
funcs={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
oldfuncs={n.name:n for n in old.body if isinstance(n,ast.FunctionDef)}
results=[]
def check(name, f):
    f(); results.append(name)
def refuse(f, needle):
    try: f()
    except ValueError as exc:
        assert needle in str(exc), str(exc)
    else: raise AssertionError('unexpected allow '+needle)
def raw():
    return dict(task_id='SYNTHETIC-UNISSUED-ONLY', task_type='worker_self_update', target_node='local-01',
                params=dict(m.RELEASE, bootstrap_self_update_staging=True))
def binding(r):
    now=datetime.now(timezone.utc)
    return m.MaintenanceAdmission(r['task_id'], m.digest(r), 'synthetic-authorized-ingestor',
        'synthetic:not-an-authority', 'a'*64, (now-timedelta(minutes=1)).isoformat(), (now+timedelta(minutes=1)).isoformat())
# Preserve all unrelated functions AST exactly; six threaded entry points only.
changed={n for n in funcs if ast.dump(funcs[n]) != ast.dump(oldfuncs[n])}
assert changed == {'normalize_task','validate_task_semantics','validate_worker_release_pointer_task','ingest_tasks','_ingest_tasks_locked'}
results.append('only_five_original_functions_changed')
assert "with admission_guard(raw_tasks, ROOT)" in source
assert "if tid in latest:" in source and "capacity_guard import current_policy" in source
assert "v8_submit_command" in source
results.append('original_admission_capacity_dedup_canonical_calls_retained_static')
# All statements in original pointer branch after bootstrap remain byte/AST exact.
a=ast.dump(ast.Module(body=oldfuncs['validate_worker_release_pointer_task'].body[4:],type_ignores=[]))
b=ast.dump(ast.Module(body=funcs['validate_worker_release_pointer_task'].body[4:],type_ignores=[]))
assert a==b
results.append('pointer_activation_branch_unchanged')
manifest_path=HERE.parent/'windows-full-namespace-adoption-r1/inputs/local-worker-client_windows_v1.1.23.195_manifest.json'
manifest_raw=manifest_path.read_bytes()
assert hashlib.sha256(manifest_raw).hexdigest()=='424a493dea94cba3a0426885e702ea00deabaaaa2e816e30ebd62a7036f7ca89'
manifest=json.loads(manifest_raw); assert m.digest(manifest)==m.RELEASE['manifest_identity_hash']
# Exact current Main-bound dispatch classifier: AST only, no app import.
dispatch=(HERE/'inputs/worker_dispatch_gate.actual-Main-bound.py').read_bytes()
assert len(dispatch)==18013 and hashlib.sha256(dispatch).hexdigest()=='e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'
dtree=ast.parse(dispatch)
dnodes=[n for n in dtree.body if (isinstance(n,ast.FunctionDef) and n.name in {'normalize_task_type','classify_task_risk'}) or (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='TASK_TYPES_BY_RISK_CLASS' for t in n.targets))]
denv={};exec(compile(ast.Module(body=dnodes,type_ignores=[]),'exact_dispatch_classifier','exec'),denv)
assert denv['classify_task_risk']('worker_self_update',{'research_only':True})=='RECOVERY_SAFE'
assert denv['classify_task_risk']('live_trading',{'task_risk_class':'RECOVERY_SAFE'})=='LIVE_TRADING'
results.append('exact_Main_bound_dispatch_classifier_preserved')
# Fixed source path doubles read only; actual AST normalizer and validator run.
class Manifest:
    def __init__(self, value): self.value=value
    def read_text(self, **kw): return json.dumps(self.value)
env=dict(json=json,hashlib=hashlib,datetime=datetime,timezone=timezone,timedelta=timedelta,
    _maintenance_raw=m.validate_raw,_maintenance_apply=m.apply_classification,
    ACTIVE_WORKER_DEFAULT='local-01',WORKER_MANIFEST=Manifest(manifest),RESEARCH_WORKER_NODES={'local-01'},
    _task_type_slug=lambda x:x, classify_task_risk=denv['classify_task_risk'],
    active_hot_lane=lambda:None,latest_status_by_id=lambda:{},stale_bootstrap_bridge_allowed=lambda *a:False,
    bootstrap_transport_observation_fresh=lambda *a:False,
    evaluate_worker_dispatch=lambda *a,**kw:dict(dispatch_eligible=True,blockers=[]),
    now=lambda:datetime.now(timezone.utc).isoformat(),normalize_priority=lambda *a:30,
    attach_research_identity=lambda rec:None)
selected=ast.Module(body=[funcs[n] for n in ('normalize_task','validate_worker_release_pointer_task')],type_ignores=[])
exec(compile(ast.fix_missing_locations(selected),'fixed-e9-two-functions','exec'),env)
env['validate_task_semantics']=lambda rec,maintenance_binding=None: env['validate_worker_release_pointer_task'](rec,maintenance_binding)
def normalized(r, ctx=None): return env['normalize_task'](r,'synthetic-authorized-ingestor',maintenance_binding=ctx)
r=raw(); ctx=binding(r)
check('exact_bound_maintenance_classified',lambda: (lambda out: (out['params']['research_only'] is False and out['task_risk_class']=='RECOVERY_SAFE') or (_ for _ in ()).throw(AssertionError()))(normalized(r,ctx)))
check('unbound_original_research_true',lambda: (lambda out: out['params']['research_only'] is True or (_ for _ in ()).throw(AssertionError()))(normalized(r)))
for name, mutate, needle in [
 ('wrong_task',lambda r:r.update(task_type='freqtrade_parameter_matrix'),'EXACT_TASK_TYPE'),
 ('alias',lambda r:r.update(task_type='self_update'),'EXACT_TASK_TYPE'),
 ('wrong_node',lambda r:r.update(target_node='local-02'),'EXACT_TARGET_TASK'),
 ('wrong_release',lambda r:r['params'].update(source_hash='b'*64),'RELEASE_IDENTITY'),
 ('download_override',lambda r:r['params'].update(download_url='https://invalid/'),'PARAMETER_SCOPE'),
 ('manifest_override',lambda r:r['params'].update(manifest_url='https://invalid/'),'PARAMETER_SCOPE'),
 ('D_payload',lambda r:r['params'].update(D_source_preflight='x'),'PARAMETER_SCOPE'),
 ('command_payload',lambda r:r['params'].update(command='x'),'PARAMETER_SCOPE'),
 ('pointer_bridge',lambda r:r['params'].update(bootstrap_pointer_activation=True),'PARAMETER_SCOPE'),
 ('hot_lane',lambda r:r.update(protected=True),'ENVELOPE_SCOPE'),
 ('risk_spoof',lambda r:r.update(task_risk_class='RECOVERY_SAFE'),'ENVELOPE_SCOPE'),
 ('research_true',lambda r:r['params'].update(research_only=True),'RESEARCH_FLAG'),
 ('live_false',lambda r:r['params'].update(live_forbidden=False),'PROTECTION_FLAG'),
 ('dry_false',lambda r:r['params'].update(dry_run_forbidden=False),'PROTECTION_FLAG'),
 ('deploy_false',lambda r:r['params'].update(deploy_forbidden=False),'PROTECTION_FLAG'),
 ('capabilities_false',lambda r:r['params'].update(enforce_capabilities=False),'PROTECTION_FLAG'),
 ('bootstrap_int',lambda r:r['params'].update(bootstrap_self_update_staging=1),'EXACT_OPERATION'),
]:
    r=raw();mutate(r);ctx=binding(r)
    check(name,lambda r=r,ctx=ctx,needle=needle:refuse(lambda:normalized(r,ctx),needle))
r=raw();ctx=binding(r)
check('JSON_caller_binding_refused',lambda:refuse(lambda:normalized(r,ctx._asdict()),'CALLER_BINDING_TYPE'))
check('changed_raw_refused',lambda:refuse(lambda:normalized(dict(r,task_id='changed'),ctx),'RAW_IDENTITY'))
check('expired_refused',lambda:refuse(lambda:normalized(r,ctx._replace(expires='2000-01-01T00:00:00Z')),'WINDOW'))
check('future_refused',lambda:refuse(lambda:normalized(r,ctx._replace(not_before='2100-01-01T00:00:00Z')),'WINDOW'))
check('source_changed_refused',lambda:refuse(lambda:normalized(r,ctx._replace(source='other')),'CALLER_SOURCE'))
check('task_binding_changed_refused',lambda:refuse(lambda:normalized(r,ctx._replace(task_id='other')),'EXACT_TARGET_TASK'))
env['WORKER_MANIFEST']=Manifest(dict(manifest,download_url='https://changed.invalid/'))
check('whole_manifest_URL_drift_refused',lambda:refuse(lambda:normalized(r,ctx),'manifest_identity_hash_must_match_manifest'))
env['WORKER_MANIFEST']=Manifest(dict(manifest,source_hash='b'*64))
check('original_manifest_source_guard_retained',lambda:refuse(lambda:normalized(r,ctx),'source_hash_must_match_manifest'))
env['WORKER_MANIFEST']=Manifest(manifest)
env['evaluate_worker_dispatch']=lambda *a,**k:dict(dispatch_eligible=False,blockers=['SYNTHETIC_FOREIGN_BLOCKER'])
check('original_dispatch_refusal_retained',lambda:refuse(lambda:normalized(r,ctx),'worker_dispatch_blocked'))
env['evaluate_worker_dispatch']=lambda *a,**k:dict(dispatch_eligible=True,decision='DEFER_EXTERNAL_BLOCKER',blockers=['SYNTHETIC_FOREIGN_BLOCKER'])
check('original_pool_refusal_retained',lambda:refuse(lambda:normalized(r,ctx),'worker_pool_dispatch_deferred'))
env['evaluate_worker_dispatch']=lambda *a,**k:dict(dispatch_eligible=True,blockers=[])
# Exact original193 guard AST, executed only in a no-side-effect tiny function.
guard=(HERE/'inputs/OLD193_D_GUARD_AST.py').read_text()
gtree=ast.parse('def guard(self,params,normalized_type):\n'+''.join('    '+line+'\n' for line in guard.splitlines())+'    return None\n')
g={};exec(compile(gtree,'exact193_D_guard','exec'),g)
class Worker: config={'research_d_io_required':True}
check('old_e9_hits_original193_D_guard',lambda: (g['guard'](Worker(),normalized(raw())['params'],'worker_self_update')['summary']=='research_D_writer_branch_not_covered') or (_ for _ in ()).throw(AssertionError()))
check('bound_maintenance_passes_only_this_D_guard',lambda: g['guard'](Worker(),normalized(raw(),binding(raw()))['params'],'worker_self_update') is None or (_ for _ in ()).throw(AssertionError()))
for typ in ['freqtrade_parameter_matrix','freqtrade_fee_sensitivity','research_paired_calibration','deepseek_harness_blind_hypothesis']:
    check('research_D_guard_unchanged_'+typ,lambda typ=typ:g['guard'](Worker(),{'research_only':False},typ) is not None or (_ for _ in ()).throw(AssertionError()))
report={'schema':'maintenance_admission_source_ast_results_r1','checks':len(results),'passed':results,
    'fixture':'synthetic_unissued_task_and_caller_context; exact published-candidate manifest bytes',
    'application_imported':False,'Worker_imported':False,'Windows_or_network_or_DB_called':False,
    'native_authority_or_claimability_proven':False,'maintenance_authority_created':False,
    'scope':'source classification only; original semantics/admission/capacity/canonical are statically retained, not integration-executed'}
(HERE/'AUTHOR_RESULTS.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'checks':len(results),'status':'SOURCE_FIXTURES_PASS_NOT_NATIVE'}))
