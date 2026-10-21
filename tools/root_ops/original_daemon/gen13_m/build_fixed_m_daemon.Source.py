"""Local Source constructor for one reviewed m/gen13 hook, never Root adoption.

Only file paths plus whole hashes enter this program. Missing real binding inputs
produce a refusing template, not an executable l fallback. No network, HMAC key,
service, credential, ledger, Scope or issuer operation is implemented here.
"""
import argparse
import ast
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

D = Path(__file__).resolve().parent
O = D.parent
R = O.parent
OLD = O / 'fixed-r12-original-daemon-advance-candidate-Source-r1'
FULL_SHA = 'd92ddf6e370056018fca705c60fc8b3d59584ab4fd7af3936545b3dbc262db2a'
FRAGMENT_SHA = 'cebbf4f236f1e56f5b83495915fdc178b1406dd3c1dbf58b6340d7c7a84cdb76'
BUDGET_SHA = '5c52bf51c71da6787454da860b8b1f20cc7d1f059dfaede133f0d6f934a2c0f9'
BUDGET_LOCAL = R / 'Main-k-published-unmaterialized-recovery-decision-formal-20261021-r1/MAIN_K_PUBLISHED_RECOVERY_FINITE_MEASUREMENT_BUDGET_R3.json'
BUDGET_REF = {'path':'MAIN_K_PUBLISHED_RECOVERY_FINITE_MEASUREMENT_BUDGET_R3.json','sha256':BUDGET_SHA}
PROFILE_SHA = '728f40156de256464fc389fe731d2b9b16a78757ab2d1b040806e28d98be1200'
RUN = '11_packages/research_supply/run-source-51788370f91bd93a8aa464787e331574fe01937cf34bd19588adc999b933906d'
G_SHA = 'cde44f264dedf57605fb36b083b98636e4ee3feed09b9677ec585653b53cff2f'
PREFIX = '04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r13m-r2'
POLICY_PREFIX = 'economic-loop-c01-finite-det-r19v2-r19ft921m-e'
OLD_POLICY = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/policy.json','sha256':'8616116e3bc424573f541a7e11dbd55b9a196ee52d51763c36c8612cdfd57e17'}
OLD_GRANT = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/issued-grant.json','sha256':'8c0ab6b0b2180ff95e7c6350eeb7643e54fddc2e8b5ce1edbfae9f18a431b1f2'}
OLD_PROGRAM = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921k-e1/requests/001/active-program.json','sha256':'50d69c06db6850c164f98ae93053d7264f82bbde3aa240c5068ec7e69c585ac6'}

def need(ok, code):
    if not ok:
        raise ValueError('fixed_m_Source:' + code)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def unique(items):
    result = {}
    for key,value in items:
        need(key not in result, 'DUPLICATE_KEY')
        result[key] = value
    return result

def decode(raw):
    value = json.loads(raw, object_pairs_hook=unique,
                       parse_constant=lambda _: need(False,'NONFINITE'))
    need(type(value) is dict, 'OBJECT')
    return value

def fixed_raw(path, expected, cap=262144):
    path = Path(path)
    need(not path.is_symlink() and path.is_file(), 'LOCAL_REGULAR')
    need(0 < path.stat().st_size <= cap, 'LOCAL_BOUND')
    raw = path.read_bytes()
    need(len(raw) <= cap and sha(raw) == expected, 'WHOLE')
    return raw

def ref(value):
    need(type(value) is dict and set(value) == {'path','sha256'}, 'REF_KEYS')
    p,h = value['path'],value['sha256']
    need(type(p) is str and not p.startswith('/') and
         all(c not in ('','.','..') for c in p.split('/')), 'REF_PATH')
    need(type(h) is str and len(h) == 64 and all(c in '0123456789abcdef' for c in h) and
         h != '0'*64, 'REF_SHA')
    return value

def local_object(value, expected_path=None):
    need(type(value) is dict and set(value) == {'local_file','path','sha256','bytes'}, 'LOCAL_DESCRIPTOR')
    need(type(value['local_file']) is str and 0 < len(value['local_file']) <= 4096,
         'LOCAL_DESCRIPTOR_PATH')
    r = ref({k:value[k] for k in ('path','sha256')})
    need(expected_path is None or r['path'] == expected_path, 'FIXED_OBJECT_PATH')
    need(type(value['bytes']) is int and 0 < value['bytes'] <= 262144, 'LOCAL_SIZE')
    raw = fixed_raw(value['local_file'],r['sha256'])
    need(len(raw) == value['bytes'], 'LOCAL_SIZE_WHOLE')
    return decode(raw),raw,r

def utc(text):
    need(type(text) is str, 'TIME_STRING')
    at = datetime.fromisoformat(text.replace('Z','+00:00'))
    need(at.tzinfo is not None and at.utcoffset() == timedelta(0), 'UTC_REQUIRED')
    return at

def baseline():
    full = fixed_raw(OLD/'self_operating_daemon.fixed-r12.Source.py',FULL_SHA)
    fragment = fixed_raw(OLD/'fixed_r12_tick.fragment.Source.py',FRAGMENT_SHA)
    need(full.count(fragment) == 1, 'ONE_ORIGINAL_FRAGMENT')
    budget = decode(fixed_raw(BUDGET_LOCAL,BUDGET_SHA))
    return full,fragment,budget

def validate_binding(binding, budget, *, now):
    need(type(binding) is dict and set(binding) == {'schema','revision','scope_build','scope','epoch_plan',
         'native_acceptance','prepare_result','registry_after'}, 'BINDING_KEYS')
    need(binding['schema'] == 'fixed_m_gen13_original_daemon_binding_v1' and
         binding['revision'] == 'r19ft921m', 'FIXED_M_GENERATION')
    build,_,buildref = local_object(binding['scope_build'],PREFIX+'/SCOPE_BUILD.json')
    scope,_,scoperef = local_object(binding['scope'],PREFIX+'/scope.json')
    plan,_,planref = local_object(binding['epoch_plan'],PREFIX+'/epoch-plan.json')
    acceptance,_,_ = local_object(binding['native_acceptance'])
    prepare,_,_ = local_object(binding['prepare_result'])
    registry,registryraw,_ = local_object(binding['registry_after'],'09_configs/research_programs_v1.json')
    need(build['schema'] == 'original_owned_threeleaf_scope_build_v1' and
         {k:build['scope_ref'][k] for k in ('path','sha256')} == scoperef and
         build['scope_sha256'] == scoperef['sha256'] and
         {k:build['epoch_plan_ref'][k] for k in ('path','sha256')} == planref and
         all(build[k] is False for k in ('cost_consumed','native_executed','new_grant','registered')), 'ACTUAL_BUILD_JOIN')
    need(scope['schema_version'] == 'hermes_deterministic_RUN_role_delegation_v3' and
         type(scope['revocation_generation']) is int and scope['revocation_generation'] == 13 and
         type(scope['max_epochs']) is int and scope['max_epochs'] == 3 and
         type(scope['max_total_executions']) is int and scope['max_total_executions'] == 6 and
         scope['consumer_load_profile'] == budget['source_refs']['run_profile'] and
         scope['issuer_entry'] == budget['source_refs']['issuer_entry'] and
         scope['epoch_plan'] == planref and scope['source_pins']['research_deterministic_grant.py'] == G_SHA,
         'SCOPE_FIXED_SOURCE_AND_BOUNDS')
    need(type(plan['epochs']) is list and len(plan['epochs']) == 3, 'THREE_FIXED_EPOCHS')
    first = utc(plan['epochs'][0]['not_before'])
    need(now.tzinfo is not None and first > now + timedelta(seconds=300), 'FUTURE_PRESIGN_MARGIN_REQUIRED')
    for i,row in enumerate(plan['epochs'],1):
        need(type(row['epoch']) is int and row['epoch'] == i and
             row['policy_id'] == POLICY_PREFIX+str(i) and
             row['grant_id'] == 'r19v2-r19ft921m-g'+str(i) and
             row['resource_id'] == 'r19v2-r19ft921m-r'+str(i) and
             utc(row['not_before']) == first+timedelta(seconds=1800*(i-1)) and
             utc(row['expires_at']) == first+timedelta(seconds=1800*i), 'FIXED_M_PLAN')
    end = utc(plan['epochs'][-1]['expires_at'])
    need(utc(scope['expires_at']) == end and utc(scope['not_before']) <= first, 'SCOPE_PLAN_TIME')
    owner = ref({k:build['original_RUN_owner_scope_ref'][k] for k in ('path','sha256')})
    need(owner['path'] == PREFIX+'/RUN-owner-scope.json', 'FIXED_M_OWNER_SCOPE')
    argv = ['/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11',
        '-I','-B','-S','/opt/quant-fabric/'+RUN+'/runtime/research_run_bootstrap.py',
        '--root','/opt/quant-fabric','--profile','/opt/quant-fabric/'+RUN+'/profile.json',
        '--profile-sha256',PROFILE_SHA,'--owner-scope','/opt/quant-fabric/'+owner['path'],
        '--owner-scope-sha256',owner['sha256'],'--entry','/opt/quant-fabric/'+RUN+'/runtime/research_deterministic_grant.py',
        '--entry-sha256',G_SHA,'--','--root','/opt/quant-fabric','--operation','advance']
    need(build['exact_original_RUN_advance_argv'] == argv, 'EXACT_ORIGINAL24ARGV')
    # This is the actual public RO report shape, not directory/link existence.
    native = ref(acceptance['pointer']['public'])
    need(acceptance['receipt']['path'] == native['path'] and
         acceptance['receipt']['sha256'] == native['sha256'] and
         native['path'].startswith('11_packages/research_supply/intake-') and
         native['path'].endswith('/delegation-receipt.json') and
         acceptance['no_grant_no_retry'] is True and utc(acceptance['utc']) <= now,
         'ACTUAL_NATIVE_RECONCILIATION')
    need(native['sha256'] != '25d2a57928c92c9050f30e29d00015a8c5a49841841c51149f23374089c1a766',
         'OLD_L_NATIVE_RECEIPT_NOT_M')
    # Original prepare-k report may be wrapped by the bounded Root child receipt.
    p = prepare.get('output',prepare)
    if p is not prepare:
        need(prepare.get('returncode') == 0 and prepare.get('status') == 'ORIGINAL_RO_RETURNED_BUSINESS_STATUS_SEPARATE',
             'PREPARE_WRAPPER_JOIN')
    need(p['status'] == 'EXPIRED_K_PROGRAM_RETIRED_NO_REFUND_NOT_ACCEPTANCE' and
         p['old_reserved_executions'] == 3 and p['old_reserved_worker_seconds'] == 900 and
         p['actual_worker_seconds'] is None and p['new_reserved_executions'] == 0 and
         p['new_grant'] is False and p['task_write'] is False and p['claim_write'] is False and
         p['lease_write'] is False and p['outbox_write'] is False and p['no_refund'] is True and
         p['local_Windows_outbox_file_read'] is False, 'ACTUAL_PREPARE_K_NOT_GRANT')
    retirement = ref({'path':'11_packages/research_supply/'+POLICY_PREFIX+'1/published-k-retirement.json',
                      'sha256':p['retirement_sha256']})
    cut = ref({'path':'11_packages/research_supply/'+POLICY_PREFIX+'1/published-unmaterialized-recovery-cut.json',
               'sha256':p['cut_sha256']})
    pointer = registry['development_supply']
    need(pointer['enabled'] is False and {k:pointer[k] for k in ('path','sha256')} == OLD_POLICY,
         'ACTUAL_RETIRED_K_POINTER')
    return {'scope_ref':scoperef,'build_ref':buildref,'native_ref':native,'registry_sha256':sha(registryraw),
            'retirement_ref':retirement,'cut_ref':cut,'first':first.isoformat(),'end':end.isoformat()}

def replace_once(text, before, after):
    need(text.count(before) == 1, 'EXACT_TRANSFORM_PREIMAGE')
    return text.replace(before,after,1)

def construct(binding=None, *, now=None):
    full,raw,budget = baseline()
    actual = validate_binding(binding,budget,now=now or datetime.now(timezone.utc)) if binding is not None else None
    fragment = raw.decode()
    fragment = replace_once(fragment,'Source-only fixed r12 hook, appended to the existing daemon; no generic CLI.',
        'Source-only fixed m/gen13 hook; real binding required; no generic CLI.')
    # Change finite constants by AST source segments; all other old statements stay byte exact.
    replacements = {'_R9_SCOPE_SHA':actual['scope_ref']['sha256'] if actual else None,
        '_R9_BUILD':PREFIX+'/SCOPE_BUILD.json','_R9_BUILD_SHA':actual['build_ref']['sha256'] if actual else None,
        '_R9_FIRST':actual['first'] if actual else None,'_R9_SCOPE_END':actual['end'] if actual else None,
        '_R9_POLICY_PREFIX':POLICY_PREFIX,'_R9_KEY':'fixed_gen13_m_original_advance',
        '_R9_PREDECESSOR_REF':OLD_POLICY,'_R9_PREDECESSOR_REGISTRY_SHA':actual['registry_sha256'] if actual else None,
        '_R9_RECEIPT_REF':actual['native_ref'] if actual else None,
        '_R9_BUDGET_REF':BUDGET_REF,'_R9_BUDGET_SHA':BUDGET_SHA,
        '_R9_SCOPE_REF':actual['scope_ref'] if actual else None}
    tree = ast.parse(fragment)
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            key = node.targets[0].id
            if key in replacements:
                fragment = replace_once(fragment,ast.get_source_segment(raw.decode(),node),key+' = '+repr(replacements[key]))
    extra = '\n_R13_BOUND = '+repr(actual is not None)+'\n_R13_SOURCE_REFS = '+repr(budget['source_refs'])+'\n'
    extra += '_R13_RETIREMENT_REF = '+repr(actual['retirement_ref'] if actual else None)+'\n'
    extra += '_R13_CUT_REF = '+repr(actual['cut_ref'] if actual else None)+'\n'
    extra += '_R13_OLD_GRANT = '+repr(OLD_GRANT)+'\n_R13_OLD_PROGRAM = '+repr(OLD_PROGRAM)+'\n\n'
    fragment = replace_once(fragment,'\n\ndef _r9_need(ok, code):',extra+'\ndef _r9_need(ok, code):')
    fragment = replace_once(fragment,"'r19v2-r19ft921k-g'", "'r19v2-r19ft921m-g'")
    fragment = replace_once(fragment,"'r19v2-r19ft921k-r'", "'r19v2-r19ft921m-r'")
    fragment = replace_once(fragment,"policy['revocation_generation'] == 12", "policy['revocation_generation'] == 13")
    fragment = replace_once(fragment,"args[10] == '1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6'",'args[10] == '+repr(PROFILE_SHA))
    fragment = replace_once(fragment,'    if bootstrap:\n        issued=[]', '''    if bootstrap:
        # This exact original prepare-k record was whole-bound after retirement.
        # HMAC remains checked by original g on prepare and on every new issue.
        retired,_ = _r9_read_json(_R13_RETIREMENT_REF['path'],131072,_R13_RETIREMENT_REF['sha256'])
        _r9_need(retired['schema_version']=='hermes_deterministic_k_published_retirement_v1' and
                 retired['new_delegation']==current and retired['old_grant']==_R13_OLD_GRANT and
                 retired['old_program']==_R13_OLD_PROGRAM and retired['no_refund'] is True and
                 retired['actual_worker_seconds'] is None and retired['cut']==_R13_CUT_REF and
                 hashlib.sha256(retired['registry_after'].encode()).hexdigest()==registry_sha,
                 'EXACT_ORIGINAL_PREPARE_K_RETIREMENT')
        issued=[]''')
    start = fragment.index("        _r9_need(budget['schema'] == 'Main_original_R10_")
    end = fragment.index('        # Fixed fresh metadata/capacity reads',start)
    fragment = fragment[:start]+'        _r13_exact_budget(budget)\n'+fragment[end:]
    fragment = replace_once(fragment,"disk.f_bavail * disk.f_frsize >= 67108864", "disk.f_bavail * disk.f_frsize >= 138412032 and disk.f_favail >= 256")
    fragment = replace_once(fragment,"memory['MemAvailable'] - 928 * 1024 * 1024", "memory['MemAvailable'] - 1073741824")
    fragment = replace_once(fragment,'    import resource, signal, stat\n    if datetime.now', '''    import resource, signal, stat
    if _R13_BOUND is not True:
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='HOLD_UNBOUND_M_SOURCE_NOT_RUNTIME')
        return
    if datetime.now''')
    fragment += '\n\n'+fixed_raw(D/'fixed_m_budget.fragment.Source.py','524d4013b08829060a0dd52a9ee07f9e4ddd355fb04aa69ef30b6f8ea04d7ee0',16384).decode()
    result = full.replace(raw,fragment.encode(),1)
    ast.parse(result)
    return result,fragment.encode(),{'status':'BOUND_SOURCE_NOT_RUNTIME_ACCEPTANCE' if actual else 'UNBOUND_SOURCE_REFUSES_RUNTIME',
        'binding':actual,'original_full_sha256':FULL_SHA,'original_fragment_sha256':FRAGMENT_SHA,
        'profile_sha256':PROFILE_SHA,'budget_sha256':BUDGET_SHA,'original_HMAC_check_not_reimplemented':True}

def write_new(path,raw):
    fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'wb',closefd=False) as stream:
            stream.write(raw);stream.flush();os.fsync(fd)
    finally:
        os.close(fd)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binding-file',type=Path)
    parser.add_argument('--binding-sha256')
    parser.add_argument('--output-directory',type=Path,required=True)
    args = parser.parse_args()
    need((args.binding_file is None) == (args.binding_sha256 is None),'BINDING_WHOLE_PAIR')
    binding = decode(fixed_raw(args.binding_file,args.binding_sha256,32768)) if args.binding_file else None
    source,fragment,metadata = construct(binding)
    args.output_directory.mkdir(mode=0o700,parents=False,exist_ok=False)
    for name,raw in [('self_operating_daemon.fixed-m.Source.py',source),
                     ('fixed_m_tick.fragment.Source.py',fragment)]:
        write_new(args.output_directory/name,raw)
    metadata.update({'source_bytes':len(source),'source_sha256':sha(source),'fragment_bytes':len(fragment),
                     'fragment_sha256':sha(fragment),'Root_action':False,'business_call':False})
    write_new(args.output_directory/'SOURCE_BUILD_METADATA.json',(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n').encode())
    print(json.dumps(metadata,ensure_ascii=False))

if __name__ == '__main__':
    main()
