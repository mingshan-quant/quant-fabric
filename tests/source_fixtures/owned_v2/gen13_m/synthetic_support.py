"""Explicit synthetic CI inputs; no Root records, current state or authority."""
import ast
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
M = ROOT/'tools/root_ops/original_daemon/gen13_m'
CRON = ROOT/'tools/root_ops/original_cron/R4/Main_original_cron_budgeted_bridge_R2.Source.py'


def enc(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def literals(source):
    result = {}
    for n in ast.parse(source).body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            try:
                result[n.targets[0].id] = ast.literal_eval(n.value)
            except (ValueError, TypeError):
                pass
    return result


def budget():
    source = (M/'fixed_m_budget.fragment.Source.py').read_text()
    value = {'schema': 'Main_k_published_recovery_finite_measurement_budget_v1',
             'status': 'MEASURED_FINITE_BOUNDS_NOT_RUNTIME_ACCEPTANCE',
             'fixture_notice': 'SYNTHETIC_NOT_MEASURED_NOT_AUTHORITY',
             'no_refund': True, 'old_unknown_not_refunded': True,
             'original_T_run_deadlines_fees_unchanged': True}
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], ast.Eq) and isinstance(n.left, ast.Subscript):
            try:
                key = ast.literal_eval(n.left.slice)
                literal = ast.literal_eval(n.comparators[0])
            except (ValueError, TypeError):
                continue
            if key in {'Root_child', 'Root_preflight', 'canonical_query', 'limits'}:
                value[key] = literal
    constants = literals((M/'historical_bound/fixed_m_tick.fragment.Source.py').read_bytes())
    value['source_refs'] = constants['_R13_SOURCE_REFS']
    value['worker'] = {'per_leaf_ram_cap_bytes': 2147483648,
        'per_leaf_temporary_cap_bytes': 536870912, 'bound_runtime': '77710446d5e44de69aab8a02d17e999c'}
    value['measurement_sourcecheck'] = {'entry_sha256': value['source_refs']['observer_candidate_bridge']['sha256'],
        'Root_result': {'status': 'SOURCECHECK_RETURNED_QUALIFIED_NOT_RUNTIME_GO'}}
    return value


def constructor_inputs(b):
    """Small hand-built schema inputs; all paths/hashes are test contract values."""
    prefix = '04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r13'
    owner = {'path': prefix+'/RUN-owner-scope.json', 'sha256': 'f'*64}
    advance = ['/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11',
        '-I', '-B', '-S', '/opt/quant-fabric/'+b['RUN']+'/runtime/research_run_bootstrap.py',
        '--root', '/opt/quant-fabric', '--profile', '/opt/quant-fabric/'+b['RUN']+'/profile.json',
        '--profile-sha256', b['PROFILE_SHA'], '--owner-scope', '/opt/quant-fabric/'+owner['path'],
        '--owner-scope-sha256', owner['sha256'], '--entry', '/opt/quant-fabric/'+b['RUN']+'/runtime/research_deterministic_grant.py',
        '--entry-sha256', b['G_SHA'], '--', '--root', '/opt/quant-fabric', '--operation', 'advance']
    scope = {'schema_version': 'hermes_deterministic_RUN_role_delegation_v3',
        'revocation_generation': 13, 'max_epochs': 3, 'max_total_executions': 6,
        'consumer_load_profile': budget()['source_refs']['run_profile'],
        'issuer_entry': budget()['source_refs']['issuer_entry'], 'source_pins': {'research_deterministic_grant.py': b['G_SHA']}}
    plan = {'epochs': [dict(epoch=i, policy_id='economic-loop-c01-finite-det-r19v2-r19ft921l-e'+str(i),
        grant_id='r19v2-r19ft921l-g'+str(i), resource_id='r19v2-r19ft921l-r'+str(i)) for i in range(1, 4)]}
    build = {'schema': 'original_owned_threeleaf_scope_build_v1', 'original_RUN_owner_scope_ref': owner,
        'exact_original_RUN_advance_argv': advance, 'cost_consumed': False,
        'native_executed': False, 'new_grant': False, 'registered': False}
    return scope, plan, build


def old_binding(m):
    return {'schema': 'fixed_original_daemon_RUN_adoption_binding_v1',
        'observed_at': '2030-01-01T00:00:00Z', 'valid_until': '2030-01-01T00:01:00Z',
        'run_base': m.OLD_RUN, 'profile': m.OLD_PROFILE, 'index': m.OLD_INDEX,
        'daemon': {k: m.OLD_DAEMON[k] for k in ('bytes','sha256')},
        'owner': {k: m.OLD_OWNER[k] for k in ('bytes','sha256')},
        'services': {n: dict(pid=40001+i, start_ticks=60001+i, cmdline_sha256='a'*64,
            exe_sha256=m.EXE_SHA, unit_exec_sha256='b'*64) for i,n in enumerate((m.UNIT,*m.OTHERS))}}


def fresh_units(m):
    old = old_binding(m)
    argv = m.expected_argv(old)
    argv[10] = str(m.ROOT/m.OLD_OWNER['path']); argv[14] = str(m.ROOT/m.OLD_DAEMON['path'])
    result = {'fixture_notice': 'SYNTHETIC_NOT_ROOT_PROOF', 'units': {}}
    for i, name in enumerate((m.UNIT,*m.OTHERS)):
        args = argv if name == m.UNIT else [str(m.PYTHON), '-B', '/opt/quant-fabric/fixture.py']
        definition = '{ path='+str(m.PYTHON)+' ; argv[]='+m.shlex.join(args)+' ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }'
        p = dict(old['services'][name], unit_exec_sha256=m.sha(definition.encode()))
        if name == m.UNIT:
            p.update({k:m.OLD_PROCESS[k] for k in m.PROCESS_FIELDS})
        props = dict(ActiveState='active',SubState='running',MainPID=str(p['pid']),ExecStart=definition,
            FragmentPath=str(m.FRAGMENT),DropInPaths=str(m.DROPIN),WorkingDirectory=str(m.ROOT),
            User='root',Group='root',Type='simple',Restart='always',KillMode='control-group',NeedDaemonReload='no')
        result['units'][name] = {'properties':props, 'process':dict(p,argv=args),
            'static_sources':[{'public_raw_text':'x'*861}] if name==m.UNIT else []}
    return result


def old_result(m):
    return {'schema':'original_daemon_single_adoption_result_v1',
        'status':'SINGLE_SERVICE_STARTED_WAIT_REAL_HOOK_AND_CONSUMPTION_PROOF',
        'phase':'SINGLE_RESTART_RETURNED','new_process':copy.deepcopy(m.OLD_PROCESS),
        'dropin_sha256':m.DROPIN_SHA,'binding_sha256':m.OLD_BINDING_SHA,
        'fixture_notice':'SYNTHETIC_NOT_ROOT_PRIVATE_RECORD'}
