"""One fixed authenticated program read and derived durable receipt; no dispatch.

Receipt bytes are observations, never a resource, grant, signature or acceptance.
The original R1 verifier and all original canonical recomputation remain required.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

ROOT = Path('/opt/quant-fabric')
DEST = ROOT/'04_reports/freqtrade-upgrade-capacity-20261007/cost-program-seam-r1'
ENTRY = ROOT/'04_reports/freqtrade-upgrade-capacity-20261007/cost-consumer-entry-r2/cost_entry.py'
ENTRY_SHA = 'a0dce500769c1de7c137a6b41a89b492332ec72d7185c93cac15f2cd342e0d6c'
STORE = ROOT/'14_ledgers/cost_program_received_v1'
MAX_REPORT = 16*1024**2
MAX_STORE = 64*1024**2


def need(ok, why):
    if not ok: raise ValueError('cost_program_receiving:'+why)


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()+b'\n'


def sha(raw): return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(items):
        result={}
        for k,v in items:
            need(k not in result,'duplicate_json_key');result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'nonfinite_json'))


def read(path,limit=MAX_REPORT):
    path=Path(path);need(path.is_absolute() and path.resolve(strict=True)==path,'physical_path')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        a=os.fstat(fd);need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and a.st_size<=limit,'plain_file')
        raw=b''
        while len(raw)<=limit:
            chunk=os.read(fd,min(65536,limit+1-len(raw)))
            if not chunk:break
            raw+=chunk
        b=os.fstat(fd);c=path.stat()
        state=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode)
        need(len(raw)<=limit and state(a)==state(b)==state(c),'read_drift')
        return raw
    finally:os.close(fd)


def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)


def write_new(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'wb',closefd=False) as out:out.write(raw);out.flush();os.fsync(fd)
    finally:os.close(fd)
    fsync_dir(path.parent)


def inspect(directory,expected=None):
    directory=Path(directory)
    need(directory.resolve(strict=True)==directory and directory.is_dir(),'receipt_directory')
    # Uncertainty dominates any positive record, including post-publication exceptions.
    if os.path.lexists(directory/'UNKNOWN.json'):
        decode(read(directory/'UNKNOWN.json',65536))
        return {'state':'UNKNOWN'}
    if not os.path.lexists(directory/'COMMITTED.json'):return {'state':'HELD_INCOMPLETE'}
    commit=decode(read(directory/'COMMITTED.json',65536));raw=read(directory/'report.json')
    need(set(commit)=={'schema','state','report_sha256','report_size_bytes'}
        and commit['schema']=='qf_cost_program_commit_v1' and commit['state']=='COMMITTED'
        and type(commit['report_size_bytes']) is int and commit['report_size_bytes']==len(raw)
        and commit['report_sha256']==sha(raw),'commit_binding')
    need(expected is None or raw==expected,'receipt_conflict')
    return {'state':'COMMITTED','report':decode(raw),'sha256':sha(raw),'size_bytes':len(raw)}


def store_budget(store):
    need(store.resolve(strict=True)==store and store.is_dir(),'store_directory')
    state=store.stat();need(state.st_uid==os.geteuid() and state.st_mode&0o077==0,'store_owner_mode')
    members=list(store.iterdir());need(len(members)<64,'receipt_count_bound')
    total=0
    for d in members:
        need(re.fullmatch('[0-9a-f]{64}',d.name) and d.resolve(strict=True)==d and d.is_dir(),'store_member')
        children=list(d.iterdir());need(len(children)<=4,'receipt_members')
        for p in children:
            need(p.name in {'INTENT.json','report.json','COMMITTED.json','UNKNOWN.json'},'receipt_member_name')
            total+=len(read(p))
    return total


def persist(report,recheck,store=STORE):
    """Create only; no deletion, rollback, automatic retry or cached authority."""
    raw=encoded(report);need(len(raw)<=MAX_REPORT,'report_bound')
    need(store.parent.resolve(strict=True)==store.parent,'store_parent')
    try:store.mkdir(mode=0o700);fsync_dir(store.parent)
    except FileExistsError:pass
    directory=store/sha(raw)
    if os.path.lexists(directory):
        recheck();found=inspect(directory,raw);need(found['state']=='COMMITTED','existing_receipt_held')
        recheck();return directory,found
    need(store_budget(store)+len(raw)+131072<=MAX_STORE,'store_byte_bound')
    created=False;commit_armed=False
    try:
        directory.mkdir(mode=0o700);created=True;fsync_dir(store)
        write_new(directory/'INTENT.json',encoded({'schema':'qf_cost_program_intent_v1',
            'report_sha256':sha(raw),'automatic_retry':False,'authority':'NONE_DERIVED_RECEIPT_ONLY'}))
        write_new(directory/'report.json',raw)
        recheck()
        # Arm BEFORE fallible publication; a post-write exception cannot become HELD.
        commit_armed=True
        write_new(directory/'COMMITTED.json',encoded({'schema':'qf_cost_program_commit_v1','state':'COMMITTED',
            'report_sha256':sha(raw),'report_size_bytes':len(raw)}))
        recheck();found=inspect(directory,raw);need(found['state']=='COMMITTED','post_commit_state')
        return directory,found
    except BaseException as first:
        if created:
            try:write_new(directory/'UNKNOWN.json',encoded({'schema':'qf_cost_program_unknown_v1',
                'state':'UNKNOWN','first_exception_type':type(first).__name__,
                'commit_publication_armed':commit_armed,'automatic_retry':False}))
            except BaseException:pass
        raise


def requested(params):
    cash=params.get('cashflow_evidence_contract') or {};native=params.get('native_execution_contract') or {}
    return (params.get('freqtrade_version')=='2026.9' or
        isinstance(cash,dict) and cash.get('schema')=='cashflow_evidence_v2' or
        isinstance(native,dict) and native.get('schema')=='qf_native_execution_contract_v3')


def validate_result(program,tasks,profile,outcomes,references):
    need(type(outcomes) is dict and type(references) is dict and set(outcomes)==set(references)
        and len(outcomes)<=8,'outcome_set')
    eligible={t['task_id']:t.get('params') or {} for t in tasks
        if (t.get('params') or {}).get('research_program_id')==program['program_id'] and requested(t.get('params') or {})}
    for trial,ref in references.items():
        need(type(ref) is dict and ref.get('schema')=='hub_native_cost_custody_v2'
            and ref.get('hub_recomputed') is True and ref.get('financial_status')=='HELD'
            and all(ref.get(k) is False for k in ('formal_acceptance','economic_promotion','runtime_authorization')),
            'original_recomputed_reference')
        params=eligible.get(ref.get('task_id'));need(params is not None,'original_task_selector')
        need(params.get('research_program_trial_id')==trial
            and ref.get('params_sha256')==sha(encoded(params).rstrip(b'\n')),'task_params_binding')
        # The original provider validates full historical Worker/cost/runtime identity.
        need(params.get('freqtrade_version')==profile['freqtrade_version']=='2026.9','profile_version')
        need(type(ref.get('kernel_commit_seq')) is int and ref['kernel_commit_seq']>0
            and type(ref.get('result_id')) is str and ref['result_id'],'original_result_identity')
        need(type(ref.get('sources')) is list and 0<len(ref['sources'])<=8,'original_source_references')
        need(ref.get('report',{}).get('cashflow')==outcomes[trial]
            and outcomes[trial].get('schema')=='cashflow_evidence_v2'
            and outcomes[trial].get('valid') is True and outcomes[trial].get('complete') is True,
            'cashflow_projection')
    return True


def contract(entry,binding):
    files={name:{'path':str((DEST/name).relative_to(ROOT)),
        'sha256':sha(entry.read(DEST/name))} for name in ('cost_program_child.py','cost_program_bridge.py')}
    controller=Path(binding['source_root'])/'research_program_controller.py'
    owner_raw=entry.read(DEST/'program_owner_scope.json')
    need(entry.decode(owner_raw)=={'schema_version':'research_consumer_owner_scope_v1',
        'entrypoints':{str(DEST/'cost_program_child.py'):files['cost_program_child.py']['sha256']},
        'import_modules':{}},'program_owner_scope')
    return {'schema':'qf_cost_program_receiving_contract_v1','files':files,
        'controller':{'path':str(controller.relative_to(ROOT)),'sha256':sha(entry.read(controller))},
        'existing_entry':{'path':str(ENTRY.relative_to(ROOT)),'sha256':ENTRY_SHA},
        'owner_scope':{'path':str((DEST/'program_owner_scope.json').relative_to(ROOT)),'sha256':sha(owner_raw)},
        'store':str(STORE.relative_to(ROOT)),'runtime_profile':binding['runtime_profile'],
        'operations':['native_cost_result_custody.program_results','DERIVED_CREATE_ONLY_RECEIPT'],
        'authority':'NO_DISPATCH_GRANT_ALLOCATION_ACCEPTANCE_OR_LEGACY_MUTATION'}


def load_entry():
    raw=read(ENTRY,524288);need(sha(raw)==ENTRY_SHA,'original_entry_pin')
    spec=importlib.util.spec_from_file_location('fixed_original_cost_entry',ENTRY)
    entry=importlib.util.module_from_spec(spec);exec(compile(raw,str(ENTRY),'exec'),entry.__dict__)
    return entry


def run(program_id):
    need(type(program_id) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,160}',program_id),'program_selector')
    need(Path(__file__).resolve(strict=True)==DEST/'cost_program_child.py','actual_child_path')
    entry=load_entry()
    # R1 context is one-call/fresh-process. This child is launched once per program read.
    with entry.authenticated() as context:
        constructor,finder,policy,base,binding,_,manifest,pointer_raw=context
        actual_contract=contract(entry,binding)
        need(manifest.get('cost_program_receiving_contract')==actual_contract,'program_receiving_not_signed')
        need(constructor.source_namespace(ROOT,policy,base['scope'],recheck_base=True)==binding['scope'],'signed_scope')
        import research_supply_migration as mapped
        need(mapped.resolve(ROOT,policy)==base['scope'],'migration_resolution')
        mapped.namespace_loaded(ROOT,binding['scope'])
        import qf_freqtrade_cost_consumer as provider
        need(provider.PROFILE==binding['runtime_profile'],'runtime_profile')
        import research_program_controller as controller
        import native_cost_result_custody as cost
        pointer=entry.decode(pointer_raw)
        refs=[x for x in pointer['programs'] if x.get('enabled')]
        need(len(refs)==1,'one_active_program')
        program=entry.ref({k:refs[0][k] for k in ('path','sha256')});need(program['program_id']==program_id,'active_program_selector')
        controller.validate_program_contract(program)
        need(program.get('execution_task_type')!='research_paired_calibration','paired_scope_unchanged')
        deadline=time.monotonic()+12
        tasks,_=controller.canonical_program_rows(program,ROOT,deadline_monotonic=deadline)
        program_sha=sha(encoded(program).rstrip(b'\n'))
        registered={trial['trial_id'] for trial in program['trials']}
        for task in tasks:
            params=task.get('params') or {}
            if params.get('research_program_id')==program_id:
                need(params.get('research_program_sha256')==program_sha
                    and params.get('research_program_trial_id') in registered,'immutable_program_task')
        # Actual original ABI; no native engine, research execution or task construction.
        outcomes,references=cost.program_results(program,tasks,ROOT,deadline_monotonic=deadline)
        validate_result(program,tasks,provider.PROFILE,outcomes,references)
        mapped.namespace_loaded(ROOT,binding['scope'])
        report={'schema':'qf_cost_program_received_v1','program_id':program_id,
            'program_sha256':sha(encoded(program).rstrip(b'\n')),'task_rows_sha256':sha(encoded(tasks).rstrip(b'\n')),
            'pointer_sha256':sha(pointer_raw),'contract':actual_contract,'runtime_profile':provider.PROFILE,
            'outcomes':outcomes,'references':references,'financial_status':'HELD','formal_acceptance':False,
            'economic_promotion':False,'runtime_authorization':False,'dispatch':False}
        # Context exit performs the existing closure/Root/acceptance/pointer late checks BEFORE publication.
    def recheck():
        entry.close_reads()
        need(entry.read(ROOT/'09_configs/research_programs_v1.json')==pointer_raw,'pointer_changed')
        supply=pointer['development_supply']['consumer_cost_entry']
        journal=ROOT/supply['activation_journal']
        need(not any(os.path.lexists(journal/name) for name in ('UNKNOWN.json','ROLLBACK_INTENT.json')),'activation_unknown')
    directory,found=persist(report,recheck,store=STORE)
    return {'schema':'qf_cost_program_child_return_v1','state':'DURABLY_RECEIVED_NOT_ACCEPTED',
        'program_id':program_id,'report_path':str((directory/'report.json').relative_to(ROOT)),
        'report_sha256':found['sha256'],'report_size_bytes':found['size_bytes'],
        'financial_status':'HELD','dispatch':False,'formal_acceptance':False}


def main():
    try:
        need(len(sys.argv)==3 and sys.argv[1]=='--program-results','fixed_cli')
        result=run(sys.argv[2]);raw=encoded(result);need(len(raw)<=16384,'return_bound')
        sys.stdout.buffer.write(raw);sys.stdout.buffer.flush();return 0
    except BaseException as exc:
        # No messages/stacks/environment/key or original report in public output.
        sys.stdout.buffer.write(encoded({'schema':'qf_cost_program_child_failure_v1',
            'state':'HELD_OR_UNKNOWN','exception_type':type(exc).__name__,'dispatch':False}));return 2


if __name__=='__main__':raise SystemExit(main())
