"""Author Source fixtures only. No Root/Native/issuer/service/network action."""
import ast
import copy
import hashlib
import json
import runpy
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

D=Path(__file__).resolve().parents[1]
_ci_values=__import__('runpy').run_path(str(Path(__file__).resolve().parents[1]/'tests/source_fixtures/owned_v2/gen13_m/synthetic_support.py'))
class _Support:
 def __getattr__(self,k):return _ci_values[k]
_ci=_Support()
B=runpy.run_path(str(D/'tools/root_ops/original_daemon/gen13_m/build_fixed_m_daemon.Source.py'),run_name='Source_constructor_not_main')
_ci_temp=tempfile.TemporaryDirectory(prefix='EXPLICIT_CI_SOURCE_ONLY_')
_ci_folder=Path(_ci_temp.name);_ci_old=_ci_folder/'old';_ci_old.mkdir()
for _name in ('full_module_test_loader.Source.py','test_complete_namespace_67.Source.py','test_complete_namespace_real19.Source.py','fixed_r12_tick.fragment.Source.py'):
 (_ci_old/_name).write_bytes((D/'tests/source_fixtures/owned_v2/R12/hook'/_name).read_bytes())
(_ci_old/'self_operating_daemon.fixed-r12.Source.py').write_bytes((D/'runtime/hub/self_operating_daemon.py').read_bytes())
B['construct'].__globals__['OLD']=_ci_old
B['construct'].__globals__['baseline']=lambda:((D/'runtime/hub/self_operating_daemon.py').read_bytes(),(_ci_old/'fixed_r12_tick.fragment.Source.py').read_bytes(),_ci.budget())
OLD=_ci_old;R=D

checks = []
def ok(value,label):
    assert value,label
    checks.append(label)
def refuses(fn,label):
    try:
        fn()
    except (ValueError,KeyError,TypeError):
        checks.append(label)
    else:
        raise AssertionError(label)
def raw(value):
    return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def descriptor(folder,name,value,rootpath):
    data = raw(value)
    target = folder/name
    target.write_bytes(data)
    return {'local_file':str(target),'path':rootpath,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
def functions(source):
    return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(source).body
            if isinstance(n,(ast.FunctionDef,ast.ClassDef))}

full,fragment,budget = B['construct'].__globals__['baseline']()
unbound,unbound_fragment,meta = B['construct']()
ok(meta['status']=='UNBOUND_SOURCE_REFUSES_RUNTIME','no_actual_binding_means_unbound')
loader = runpy.run_path(str(OLD/'full_module_test_loader.Source.py'))['load_complete']
with tempfile.TemporaryDirectory(prefix='EXPLICIT_SOURCE_FIXTURE_NOT_AUTHORITY_') as temp:
    folder = Path(temp)
    unboundpath = folder/'unbound.py';unboundpath.write_bytes(unbound)
    ns = loader(unboundpath)
    ok(ns['re'].__name__=='re' and ns['hashlib'].__name__=='hashlib','actual_complete_module_imports_no_stdlib_injection')
    state = {'fixed_r12_original_advance':{'outcome':'UNKNOWN','attempts':2},'other':{'retained':True}}
    oldstate = copy.deepcopy(state)
    ns['run_fixed_r9_advance_tick'](state)
    ok(state['fixed_r12_original_advance']==oldstate['fixed_r12_original_advance'] and
       state['other']==oldstate['other'] and
       state[ns['_R9_KEY']]['observed_status']=='HOLD_UNBOUND_M_SOURCE_NOT_RUNTIME',
       'unbound_tick_refuses_before_UID_clock_IO_and_preserves_old_unknown_state')
    oldfunctions = functions(full);newfunctions = functions(unbound)
    changed = {name for name in oldfunctions if oldfunctions[name]!=newfunctions[name]}
    ok(changed=={'_r9_target_cut','_r9_status_snapshot','run_fixed_r9_advance_tick'},'only_three_original_hook_function_AST_changes')
    for name in ('_r9_next_action','_r9_choose_action','_r9_sample_phase','_r9_acquire_native_phase',
                 '_r9_bounded_child','_r9_spawn_bounded','_r9_private_outputs','run_cycle','main'):
        ok(oldfunctions[name]==newfunctions[name],'original_mechanism_AST_same_'+name)
    ok("'fixed-r12-original-advance.lock'" in unbound.decode(),'same_original_exclusion_lock')
    ok("'fixed_gen13_m_original_advance'" in unbound.decode(),'new_fixed_m_state_does_not_clear_old_state')
    ok('memory[\'MemAvailable\'] - 1073741824' in unbound.decode() and
       'disk.f_bavail * disk.f_frsize >= 138412032 and disk.f_favail >= 256' in unbound.decode(),
       'new_fulltree_RAM25_and_disk_inode_source_guards')
    ns['_r13_exact_budget'](budget);ok(True,'actual_whole_5c52_budget_strict_mapping')
    for group in ('Root_child','Root_preflight','canonical_query','limits'):
        for key,value in budget[group].items():
            changedbudget = copy.deepcopy(budget)
            changedbudget[group][key] = (False if value is True else True if value is False or value is None
                                         else value+1 if isinstance(value,(int,float)) else 'drift')
            refuses(lambda x=changedbudget:ns['_r13_exact_budget'](x),'budget_field_drift_'+group+'.'+key)
    for group,key in [('Root_child','concurrency'),('limits','parallel'),('canonical_query','CPU_seconds')]:
        altered = copy.deepcopy(budget);altered[group][key]=True
        refuses(lambda x=altered:ns['_r13_exact_budget'](x),'budget_bool_not_integer_'+group+'.'+key)
    altered = copy.deepcopy(budget);altered['schema']='Main_original_R10_finite_issuer_measurement_budget_v1'
    refuses(lambda:ns['_r13_exact_budget'](altered),'old_budget_schema_refuses')
    altered = copy.deepcopy(budget);altered['source_refs']['run_profile']['sha256']='0'*64
    refuses(lambda:ns['_r13_exact_budget'](altered),'budget_Sourcepin_drift_refuses')

    # Build only synthetic future m descriptors from the preserved l layout.
    # The synthetic public Native/prepare/Registry objects are not Root evidence.
    actual = R/'actual-Root-threeleaf-k-published-recovery-r13-construction-20261021-r1'
    oldprefix='04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r13'
    newprefix=B['PREFIX']
    def forward(value):
        return json.loads(json.dumps(value).replace(oldprefix,newprefix).replace('r19ft921l','r19ft921m'))
    scope,plan,build=map(forward,_ci.constructor_inputs(B))
    first=datetime(2030,1,1,18,tzinfo=timezone.utc)
    for i,row in enumerate(plan['epochs']):
        row['not_before']=(first+timedelta(seconds=i*1800)).isoformat()
        row['expires_at']=(first+timedelta(seconds=(i+1)*1800)).isoformat()
    scope['not_before']=(first-timedelta(minutes=30)).isoformat()
    scope['expires_at']=(first+timedelta(seconds=5400)).isoformat()
    plan_desc=descriptor(folder,'synthetic-plan.json',plan,newprefix+'/epoch-plan.json')
    scope['epoch_plan']={k:plan_desc[k] for k in ('path','sha256')}
    scope_desc=descriptor(folder,'synthetic-scope.json',scope,newprefix+'/scope.json')
    build['scope_ref']={k:scope_desc[k] for k in ('path','sha256','bytes')}
    build['scope_sha256']=scope_desc['sha256'];build['epoch_plan_ref']={k:plan_desc[k] for k in ('path','sha256','bytes')}
    native={'path':'11_packages/research_supply/intake-'+'a'*64+'/delegation-receipt.json','sha256':'b'*64}
    acceptance={'pointer':{'public':native},'receipt':dict(native),'no_grant_no_retry':True,
                'utc':(first-timedelta(minutes=25)).isoformat()}
    prepare={'status':'EXPIRED_K_PROGRAM_RETIRED_NO_REFUND_NOT_ACCEPTANCE','old_reserved_executions':3,
        'old_reserved_worker_seconds':900,'actual_worker_seconds':None,'new_reserved_executions':0,
        'new_grant':False,'task_write':False,'claim_write':False,'lease_write':False,'outbox_write':False,
        'no_refund':True,'local_Windows_outbox_file_read':False,'replay':False,
        'retirement_sha256':'c'*64,'cut_sha256':'d'*64}
    registry={'development_supply':dict(B['OLD_POLICY'],enabled=False),
              'EXPLICIT_SYNTHETIC_SOURCE_FIXTURE':True,'unknown_account':'HELD'}
    binding={'schema':'fixed_m_gen13_original_daemon_binding_v1','revision':'r19ft921m',
        'scope_build':descriptor(folder,'synthetic-build.json',build,newprefix+'/SCOPE_BUILD.json'),
        'scope':scope_desc,'epoch_plan':plan_desc,
        'native_acceptance':descriptor(folder,'synthetic-native-report.json',acceptance,'synthetic/source-test-native-public-report.json'),
        'prepare_result':descriptor(folder,'synthetic-prepare-report.json',prepare,'synthetic/source-test-prepare-public-report.json'),
        'registry_after':descriptor(folder,'synthetic-registry.json',registry,'09_configs/research_programs_v1.json')}
    fixture_now=first-timedelta(minutes=20)
    bound,boundfragment,bmeta=B['construct'](binding,now=fixture_now)
    ok(bmeta['status']=='BOUND_SOURCE_NOT_RUNTIME_ACCEPTANCE' and
       bmeta['binding']['first']==first.isoformat(),'synthetic_whole_bound_constructor_positive_NOT_authority')
    boundpath=folder/'fixture-bound.py';boundpath.write_bytes(bound)
    boundns=loader(boundpath)
    ok(boundns['_R13_BOUND'] is True and boundns['_R9_FIRST']==first.isoformat() and
       boundns['_R9_PREDECESSOR_REF']==B['OLD_POLICY'] and
       boundns['_R9_PREDECESSOR_REGISTRY_SHA']==binding['registry_after']['sha256'],
       'synthetic_new_m_kretired_bootstrap_not_old_h')
    boundns['ROOT']=folder/'explicit_status_fixture';boundns['ROOT'].mkdir()
    retirement={'schema_version':'hermes_deterministic_k_published_retirement_v1',
        'new_delegation':native,'old_grant':B['OLD_GRANT'],'old_program':B['OLD_PROGRAM'],
        'no_refund':True,'actual_worker_seconds':None,'cut':bmeta['binding']['cut_ref'],
        'registry_after':raw(registry).decode()}
    objects={'09_configs/deterministic_research_issuer.json':native,
        boundns['_R9_BUILD']:build,'09_configs/research_programs_v1.json':registry,
        boundns['_R13_RETIREMENT_REF']['path']:retirement}
    def fixture_status_read(path,cap,expected=None):
        if path==boundns['_R9_BUILD']:
            digest=binding['scope_build']['sha256']
        elif path==boundns['_R13_RETIREMENT_REF']['path']:
            digest=boundns['_R13_RETIREMENT_REF']['sha256']
        elif path=='09_configs/research_programs_v1.json':
            digest=boundns['_R9_PREDECESSOR_REGISTRY_SHA']
        else:
            digest='f'*64
        if expected is not None:
            assert digest==expected
        return objects[path],digest
    boundns['_r9_read_json']=fixture_status_read
    snap,args=boundns['_r9_status_snapshot']()
    ok(snap['registered_epoch']==0 and args==build['exact_original_RUN_advance_argv'],
       'exact_retired_k_and_original_prepare_record_bootstrap_fixture')
    for key,value in [('new_delegation',{'path':'old-l','sha256':'e'*64}),('no_refund',False),
                      ('actual_worker_seconds',0),('registry_after','{}'),('cut',{'path':'wrong','sha256':'e'*64})]:
        before=copy.deepcopy(retirement);retirement[key]=value
        refuses(boundns['_r9_status_snapshot'],'retirement_join_refuses_'+key)
        retirement.clear();retirement.update(before)
    pointer=registry['development_supply'];pointer['enabled']=True
    refuses(boundns['_r9_status_snapshot'],'enabled_k_not_initial_zero')
    pointer['enabled']=False
    objects['09_configs/deterministic_research_issuer.json']=dict(B['OLD_POLICY'])
    refuses(boundns['_r9_status_snapshot'],'Scope_or_policy_not_Native_receipt')
    objects['09_configs/deterministic_research_issuer.json']=native
    for field in binding:
        altered=copy.deepcopy(binding);del altered[field]
        refuses(lambda x=altered:B['construct'](x,now=fixture_now),'missing_binding_field_'+field)
    for field in ('scope_build','scope','epoch_plan','native_acceptance','prepare_result','registry_after'):
        altered=copy.deepcopy(binding);altered[field]['sha256']='0'*64
        refuses(lambda x=altered:B['construct'](x,now=fixture_now),'whole_binding_drift_'+field)
    altered=copy.deepcopy(binding);altered['revision']='r19ft921l'
    refuses(lambda:B['construct'](altered,now=fixture_now),'old_l_revision_refuses')
    refuses(lambda:B['construct'](binding,now=first),'no_late_or_current_first_sign_Source')
    # Reuse the original pure/phase tests mechanically; their Source mechanisms
    # are identical, with times re-bound only inside this test namespace.
    adapted=(OLD/'test_complete_namespace_67.Source.py').read_text().split('# Actual h ScopeBuild/receipt')[0]
    adapted=adapted.replace("D=Path(__file__).resolve().parent;R=D.parent.parent",'D=Path('+repr(str(OLD))+');R=D.parent.parent')
    adapted=adapted.replace("raw=(D/'fixed_r12_tick.fragment.Source.py').read_bytes()",'raw='+repr(boundfragment))
    adapted=adapted.replace("(D/'self_operating_daemon.fixed-r12.Source.py')",'('+repr(str(boundpath))+')')
    insert="ns['_R9_FIRST']='2026-10-21T18:00:00+00:00';ns['_R9_SCOPE_END']='2026-10-21T19:30:00+00:00'\n"
    adapted=adapted.replace('checks=[]',insert+'checks=[]',1)
    reuse={'__file__':str(OLD/'test_complete_namespace_67.Source.py'),'__name__':'source_pure_fixture_not_main'}
    exec(compile(adapted,'declared_original_pure_phase_fixture_adapter','exec'),reuse)
    ok(len(reuse['checks'])>=50,'original_pure_phase_checks_'+str(len(reuse['checks'])))
    for name in reuse['checks']:
        checks.append('reused_original_'+str(name))
    # Execute the frozen real-child tests with exactly one Source path binding.
    realtest=(OLD/'test_complete_namespace_real19.Source.py').read_text()
    realtest=realtest.replace("D=Path(__file__).resolve().parent",'D=Path('+repr(str(OLD))+')',1)
    realtest=realtest.replace("(D/'self_operating_daemon.fixed-r12.Source.py')",'('+repr(str(boundpath))+')',1)
    realtest=realtest.replace('class RealBoundedChild(unittest.TestCase):',insert+'class RealBoundedChild(unittest.TestCase):',1)
    testpath=folder/'declared_real19_fixture_adapter.py';testpath.write_text(realtest)
    result=subprocess.run([sys.executable,'-I','-B','-S',str(testpath)],capture_output=True,timeout=30)
    ok(result.returncode==0,('original_real19_exit',result.stderr.decode()[-1500:]))
    (folder/'AUTHOR_REAL19.stdout.txt').write_bytes(result.stdout)
    (folder/'AUTHOR_REAL19.stderr.txt').write_bytes(result.stderr)
    (folder/'DECLARED_TEST_ADAPTERS.json').write_text(json.dumps({'pure_tests':'unchanged prefix before actual R12 build/status; explicit synthetic Source path plus test-only original clock',
        'pure_count':len(reuse['checks']),'real19':'only D, complete Source path and test-only original clock bound; all test methods unmodified',
        'real19_original_sha256':hashlib.sha256((OLD/'test_complete_namespace_real19.Source.py').read_bytes()).hexdigest(),
        'fixture_bound_Source_sha256':hashlib.sha256(bound).hexdigest(),
        'all_fixture_artifacts_live_only_in_TemporaryDirectory':True,'not_Root_or_Native_evidence':True},indent=2)+'\n')

_ci_temp.cleanup()
print(json.dumps({'schema':'fixed_m_original_daemon_author_Source_tests_v1','checks':checks,'count':len(checks),
    'real_child_methods':19,'Root_network_IMDS_service_business_or_Native_executed':False,
    'actual_m_scope_or_receipt_or_retirement_claimed':False,'synthetic_bound_source_retained':False},ensure_ascii=False))
