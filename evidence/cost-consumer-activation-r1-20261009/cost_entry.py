"""Fixed real canonical cost recomputation entry. No engine or dispatch.

No project import before closure preparation and real acceptance verification.
No dispatch, installation, signature, queue or economic permission interface.
Run in a fresh, externally protected process; Python checks are not an OS sandbox.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time
from contextlib import contextmanager

ROOT = Path('/opt/quant-fabric')
DEST = ROOT / '04_reports/freqtrade-upgrade-capacity-20261007/cost-consumer-entry-r1'
BINDING_SHA = '57e51d32782da575f91dc8df07f6d9a3c3a0cfb0305aac9ccae14143f2d57aa0'
MIGRATION_SHA = '92e730c5e987ed7067de3154c818f4ba92419ce7738b5c90e34dd1083965fa00'
READ_SNAPSHOTS = None


def require(ok, message):
    if not ok:
        raise ValueError('cost_recompute_entry:' + message)


def decode(raw):
    def pairs(items):
        out = {}
        for key, val in items:
            require(key not in out, 'duplicate_json_key')
            out[key] = val
        return out
    def nonfinite(_):
        raise ValueError('cost_recompute_entry:nonfinite_json')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)


def state(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode)


def read(path, limit=524288, expected=None):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path, 'physical_path')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit, 'plain_file_bound')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(limit + 1)
        require(len(raw) <= limit and state(before) == state(os.fstat(fd)) == state(path.stat()), 'file_changed')
        require(expected is None or hashlib.sha256(raw).hexdigest() == expected, 'file_pin')
        if READ_SNAPSHOTS is not None:
            observed = (state(before), hashlib.sha256(raw).hexdigest(), limit)
            require(path not in READ_SNAPSHOTS or READ_SNAPSHOTS[path] == observed, 'earlier_read_changed')
            READ_SNAPSHOTS[path] = observed
        return raw
    finally:
        os.close(fd)


def close_reads():
    for path, (before, digest, limit) in tuple(READ_SNAPSHOTS.items()):
        read(path, limit=limit, expected=digest)
        require(state(path.stat()) == before, 'earlier_read_changed')


def ref(value):
    require(type(value) is dict and set(value) <= {'path', 'sha256', 'bytes'}
            and {'path', 'sha256'} <= set(value), 'reference_shape')
    p = PurePosixPath(value['path'])
    require(not p.is_absolute() and str(p) == value['path'] and p.parts
            and all(x not in {'.', '..'} for x in p.parts) and '\\' not in value['path'], 'reference_path')
    require(type(value['sha256']) is str and re.fullmatch('[0-9a-f]{64}', value['sha256']), 'reference_pin')
    raw = read(ROOT / p, expected=value['sha256'])
    require('bytes' not in value or type(value['bytes']) is int and len(raw) == value['bytes'], 'reference_bytes')
    return decode(raw)


def entry_contract(binding):
    entry_path=DEST/'cost_entry.py'
    owner_path=DEST/'owner_scope.json'
    entry_ref={'path':str(entry_path.relative_to(ROOT)),
               'sha256':hashlib.sha256(read(entry_path)).hexdigest()}
    owner_raw=read(owner_path)
    require(decode(owner_raw)=={'schema_version':'research_consumer_owner_scope_v1',
        'entrypoints':{str(entry_path):entry_ref['sha256']},'import_modules':{}},'owner_scope')
    return {'schema':'qf_cost_recompute_entry_contract_v1','entry':entry_ref,
        'binding':{'path':str((DEST/'cost_binding.json').relative_to(ROOT)),'sha256':BINDING_SHA},
        'owner_scope':{'path':str(owner_path.relative_to(ROOT)),
                       'sha256':hashlib.sha256(owner_raw).hexdigest()},
        'operations':binding['operations'],'runtime_profile':binding['runtime_profile'],
        'effects':'READONLY_CANONICAL_RECOMPUTE_NO_DISPATCH_OR_ALLOCATION'}


def activation_contract(binding,contract):
    adapter=DEST/'cost_activation.py'
    plan=read(DEST/'activation_plan.json')
    return {'schema':'qf_cost_pointer_activation_contract_v1',
        'pointer_path':'09_configs/research_programs_v1.json',
        'pointer_before_sha256':binding['pointer_before_sha256'],
        'changed_development_supply_keys':['consumer_source_namespace','consumer_cost_entry'],
        'entry_contract':contract,
        'adapter':{'path':str(adapter.relative_to(ROOT)),
                   'sha256':hashlib.sha256(read(adapter)).hexdigest()},
        'plan':{'path':str((DEST/'activation_plan.json').relative_to(ROOT)),
                'sha256':hashlib.sha256(plan).hexdigest()},
        'effects':'POINTER_ONLY_NO_ROOT_POLICY_ALLOCATION_OR_RESEARCH_DISPATCH'}


@contextmanager
def authenticated(wrapper_ref=None, *, active=True):
    """Real existing verifier before actor imports. Preflight is not activation.

    Construction has no receipt dependency. Runtime consumes original v4 plus
    genuine new namespace acceptance whose manifest also binds this new entry.
    """
    global READ_SNAPSHOTS
    require(READ_SNAPSHOTS is None,'fresh_process_one_call_only')
    READ_SNAPSHOTS={}
    require(ROOT.resolve(strict=True)==ROOT and Path(__file__)==DEST/'cost_entry.py','actual_entry_path')
    binding=decode(read(DEST/'cost_binding.json',expected=BINDING_SHA))
    require(set(binding)=={'schema','root','source_root','scope','base_migration','policy','active_root',
        'runtime_profile','pointer_before_sha256','operations'}
        and binding['schema']=='qf_cost_recompute_binding_v1' and binding['root']==str(ROOT)
        and binding['operations']==['native_cost_result_custody.recompute_result']
        and binding['runtime_profile']['freqtrade_version']=='2026.9','binding_shape')
    scope=binding['scope']
    require(scope['source_root']==binding['source_root']
        and scope['loader']['sha256']==MIGRATION_SHA,'scope_binding')
    for item in binding['active_root']:
        require(len(read(ROOT/item['path'],expected=item['sha256']))==item['bytes'],'active_root_bytes')
    base=ref(binding['base_migration']);policy=ref(binding['policy'])
    pointer_raw=read(ROOT/'09_configs/research_programs_v1.json')
    pointer=decode(pointer_raw).get('development_supply')
    require(type(pointer) is dict and pointer.get('enabled') is True
        and pointer.get('consumer_migration')==binding['base_migration'],'active_base')
    if active:
        require(wrapper_ref is None and 'consumer_source_namespace' in pointer
            and 'consumer_cost_entry' in pointer,'cost_entry_not_activated')
        wrapper_ref=pointer['consumer_source_namespace']
    else:
        require(hashlib.sha256(pointer_raw).hexdigest()==binding['pointer_before_sha256'],'pointer_before')
    wrapper=ref(wrapper_ref)
    require(wrapper=={'schema_version':scope['schema_version'],'scope':scope,
                     'acceptance':wrapper.get('acceptance')},'wrapper_scope')
    source=ROOT/scope['loader']['path'];raw=read(source,expected=MIGRATION_SHA)
    spec=importlib.util.spec_from_file_location('fixed_cost_constructor',source)
    constructor=importlib.util.module_from_spec(spec)
    exec(compile(raw,str(source),'exec',dont_inherit=True),constructor.__dict__)
    original_modules=set(sys.modules)
    finder=constructor.prepare_namespace_loader(ROOT,policy,base['scope'],binding['base_migration'],scope)
    active_journal=None
    try:
        constructor.signed_receipt(ROOT,base['acceptance'],base['scope'])
        signature=constructor.signed_receipt(ROOT,wrapper['acceptance'],scope)
        manifest=ref({'path':str(Path(signature['manifest_path']).relative_to(ROOT)),
                      'sha256':signature['manifest_sha256']})
        contract=entry_contract(binding)
        require(manifest.get('cost_consumer_entry_contract')==contract,'entry_not_signed')
        if not active:
            require(manifest.get('cost_consumer_activation_contract')==activation_contract(binding,contract),
                    'activation_not_signed')
        else:
            descriptor=pointer['consumer_cost_entry']
            require(type(descriptor) is dict and set(descriptor)=={'contract','activation_journal'}
                and descriptor['contract']==contract,'activated_entry_contract')
            journal=PurePosixPath(descriptor['activation_journal'])
            parent=DEST.parent.relative_to(ROOT)
            require(journal.parent==parent and journal.name.startswith('.cost-entry-activation-')
                and re.fullmatch(r'\.cost-entry-activation-[a-z0-9_]{1,32}',journal.name), 'activation_journal_path')
            active_journal=ROOT/journal
            # No UNKNOWN record or in-progress rollback can qualify a reader.
            for name in ('UNKNOWN.json','ROLLBACK_INTENT.json'):
                require(not os.path.lexists(ROOT/journal/name),'activation_uncertain_or_rolled_back')
            committed=decode(read(ROOT/journal/'COMMITTED.json'))
            require(committed.get('state')=='COMMITTED' and committed.get('after_sha256')==
                hashlib.sha256(pointer_raw).hexdigest() and committed.get('wrapper')==wrapper_ref
                and committed.get('entry_contract')==contract,'activation_commit_binding')
        close_reads()
        require(read(ROOT/'09_configs/research_programs_v1.json')==pointer_raw,'pointer_changed')
        yield constructor,finder,policy,base,binding,contract,manifest,pointer_raw
        close_reads()
        require(read(ROOT/'09_configs/research_programs_v1.json')==pointer_raw,'pointer_changed')
        if active_journal is not None:
            require(not any(os.path.lexists(active_journal/name) for name in ('UNKNOWN.json','ROLLBACK_INTENT.json')),
                    'activation_changed_after_consume')
    finally:
        if finder in sys.meta_path:sys.meta_path.remove(finder)
        for name in list(sys.modules):
            if name not in original_modules and (name+'.py' in finder.pins
                or name in {'qf_native_cashflow_v2','qf_main_native_cost_v3'}):
                del sys.modules[name]


def preflight(wrapper_ref):
    with authenticated(wrapper_ref,active=False) as context:
        constructor,finder,policy,base,binding,contract,manifest,pointer_raw=context
        return {'entry_contract':contract,'activation_contract':activation_contract(binding,contract),
            'wrapper':wrapper_ref,'pointer_before_sha256':hashlib.sha256(pointer_raw).hexdigest(),
            'runtime_profile':binding['runtime_profile'],'status':'SIGNED_PREFLIGHT_NOT_ACTIVATED'}


def consume(cost,profile,task_id,result_id):
    # These original IDs are selectors. The real consumer derives authority and
    # immutable historical task/profile/cost fields from canonical rows itself.
    for value in (task_id,result_id):
        require(type(value) is str and re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}',value),'selector')
    result=cost.recompute_result(ROOT,task_id,result_id,deadline_monotonic=time.monotonic()+12)
    require(type(result) is dict and result.get('schema')=='hub_native_cost_custody_v2'
        and result.get('hub_recomputed') is True and result.get('task_id')==task_id
        and result.get('result_id')==result_id and result.get('financial_status')=='HELD'
        and all(result.get(k) is False for k in ('formal_acceptance','economic_promotion','runtime_authorization')),
        'recompute_result_contract')
    return {'schema':'qf_cost_entry_result_v1','task_id':task_id,'result_id':result_id,
        'runtime_profile':profile,'cost_result':result,'dispatch':False,'economic_acceptance':False}


def run(task_id,result_id):
    with authenticated() as context:
        constructor,finder,policy,base,binding,contract,manifest,pointer_raw=context
        require(constructor.source_namespace(ROOT,policy,base['scope'],recheck_base=True)==binding['scope'],
            'signed_scope_binding')
        import research_supply_migration as mapped
        require(mapped.resolve(ROOT,policy)==base['scope'],'migration_resolution')
        mapped.namespace_loaded(ROOT,binding['scope'])
        import qf_freqtrade_cost_consumer as provider
        require(provider.PROFILE==binding['runtime_profile'],'runtime_profile_drift')
        import native_cost_result_custody as cost
        result=consume(cost,provider.PROFILE,task_id,result_id)
        mapped.namespace_loaded(ROOT,binding['scope'])
        raw=json.dumps(result,sort_keys=True,allow_nan=False)
        require(len(raw.encode())<=16*1024**2,'output_bound')
        return raw


def main():
    require(len(sys.argv)==4 and sys.argv[1]=='--recompute','fixed_cli')
    print(run(sys.argv[2],sys.argv[3]))


if __name__=='__main__':main()

