"""Zero-model delegation intake called by the qualified actual Hermes process.

This is a finite authority adapter, not a scheduler. A protected deployment
qualification pins this entry, interpreter, genuine Hermes parent and one exact
request. Root alone, CLI actor strings and possession of a key are insufficient.
No existing research grant or paid SDK is consulted to enroll the delegation.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys

import research_deterministic_grant as g

ACTIVATION = '09_configs/deterministic_issuer_intake.json'
ENTRY = '10_scripts/hermes_deterministic_intake.py'
SIGNER_SHA = 'b11ad4802e98a58cfb30af747884af9207dca6773a0a8374e28203ed21663170'
SELF_SHA = g.sha(Path(__file__).read_bytes())

# Engineering reviews can use subscription inference. This versioned input
# records that activity separately from the bounded native authority invocation.
REVIEW_STAGE = 'engineering_source_review'
_NATIVE_EXECUTION = None
_NATIVE_AUDIT_INSTALLED = False
_PROHIBITED_IMPORTS = frozenset({'run_agent','openai','httpx','httpcore','anthropic','litellm'})

def review_activity(root, result, layer, subject):
    activity=result.get('engineering_activity')
    fields={'schema_version','stage','layer','execution_id','reviewer_identity',
            'subject_manifest_sha256','requested_model','observed_model','usage',
            'unknown_reasons','evidence_refs'}
    g.require(type(activity) is dict and set(activity)==fields and
              activity['schema_version']=='engineering_review_activity_v1' and
              activity['stage']==REVIEW_STAGE and activity['layer']==layer and
              activity['reviewer_identity']==result['reviewer_identity'] and
              activity['subject_manifest_sha256']==subject,
              'intake_review_activity_subject:'+layer)
    def text(value):return type(value) is str and 0<len(value)<=256
    g.require(text(activity['execution_id']), 'intake_review_execution_id:'+layer)
    unknown=activity['unknown_reasons'];expected_unknown=set()
    g.require(type(unknown) is dict and all(text(k) and text(v) for k,v in unknown.items()),
              'intake_review_unknown_reasons:'+layer)
    for key in ('requested_model','observed_model'):
        model=activity[key]
        g.require(type(model) is dict and set(model)=={'name','effort'},
                  'intake_review_model_shape:'+layer)
        for name,value in model.items():
            field=key+'.'+name
            if value is None:expected_unknown.add(field)
            else:g.require(text(value),'intake_review_model_identity:'+layer)
    usage=activity['usage']
    g.require(type(usage) is dict and set(usage)=={'model_calls','provider_calls','external_provider_cost_cny_micros'},
              'intake_review_usage_shape:'+layer)
    for name,value in usage.items():
        if value is None:expected_unknown.add('usage.'+name)
        else:g.require(type(value) is int and 0<=value<=10**15,'intake_review_usage_type:'+layer)
        # Optional old meter fields must agree exactly, including their type;
        # bool/float/bare zeros cannot override UNKNOWN activity.
        if name in result:
            g.require(type(result[name]) is type(value) and result[name]==value,
                      'intake_review_usage_conflict:'+layer)
    g.require(set(unknown)==expected_unknown,'intake_review_unknown_scope:'+layer)
    g.require(activity['observed_model']['name'] is None or usage['model_calls'] is None
              or usage['model_calls']>0,'intake_review_observed_model_zero_conflict:'+layer)
    evidence=activity['evidence_refs']
    g.require(type(evidence) is list and 1<=len(evidence)<=8,'intake_review_evidence_bound:'+layer)
    body={k:v for k,v in activity.items() if k!='evidence_refs'}
    seen=set()
    for ref in evidence:
        g.require(type(ref) is dict and type(ref.get('path')) is str and
                  Path(ref['path']).parts[0]=='04_reports' and ref['path'] not in seen,
                  'intake_review_evidence_path:'+layer)
        seen.add(ref['path']);proof=g.decode(g.ref(root,ref,131072))
        g.require(type(proof) is dict and set(proof)=={'schema_version','activity_sha256','raw_run_refs'} and
                  proof['schema_version']=='engineering_review_activity_evidence_v1' and
                  proof['activity_sha256']==g.sha(g.encoded(body)),
                  'intake_review_evidence_subject:'+layer)
        raws=proof['raw_run_refs']
        g.require(type(raws) is list and 1<=len(raws)<=8,'intake_review_raw_run_bound:'+layer)
        for rawref in raws:
            g.require(type(rawref) is dict and type(rawref.get('path')) is str and
                      Path(rawref['path']).parts[0]=='04_reports', 'intake_review_raw_run_path:'+layer)
            g.ref(root,rawref,131072)
    # These records attest engineering activity; they do not manufacture native
    # role, model backend observation, OS isolation, a grant or issuer authority.
    return activity

def native_execution_check(root=None,request_ref=None):
    state=_NATIVE_EXECUTION
    g.require(state is not None and state['pid']==os.getpid(), 'intake_execution_not_active')
    g.require(not state['denied_attempts'], 'intake_execution_outbound_attempt')
    if root is not None:
        g.require(state['root']==str(root) and state['request']==request_ref,
                  'intake_execution_request_drift')
    return state

@contextlib.contextmanager
def native_execution(root,request_ref):
    """Deny Python outbound/process/SDK operations for this actual invocation.

    This is not an OS sandbox or a historical fee meter. Hooks cannot be removed;
    this module's hook is inactive outside the explicit bounded invocation.
    Denials stay sticky even if a dependency swallows the immediate exception.
    """
    global _NATIVE_EXECUTION,_NATIVE_AUDIT_INSTALLED
    g.require(_NATIVE_EXECUTION is None,'intake_execution_already_active')
    g.require(globals().get('_QF_VERIFIED_SOURCE_SHA')==SELF_SHA,'intake_execution_validator_identity')
    g.require(not any(n.split('.')[0] in _PROHIBITED_IMPORTS for n in sys.modules),
              'intake_execution_cached_provider_module')
    if not _NATIVE_AUDIT_INSTALLED:
        def audit(event,args):
            state=_NATIVE_EXECUTION
            if state is None:return
            prohibited=(event.startswith('socket.') or event in
                {'subprocess.Popen','os.system','os.posix_spawn','os.fork','os.exec'} or
                event=='import' and str(args[0]).split('.')[0] in _PROHIBITED_IMPORTS)
            if prohibited:
                state['denied_attempts'][event]=state['denied_attempts'].get(event,0)+1
                raise RuntimeError('intake_execution_outbound_forbidden')
        sys.addaudithook(audit);_NATIVE_AUDIT_INSTALLED=True
    state={'execution_id':os.urandom(16).hex(),'pid':os.getpid(),
           'started_at':datetime.now(timezone.utc).isoformat(),'root':str(root),
           'request':dict(request_ref),'validator_sha256':SELF_SHA,'denied_attempts':{}}
    _NATIVE_EXECUTION=state
    try:
        state['process']=process_facts(os.getpid())
        yield state
    finally:
        state['ended_at']=datetime.now(timezone.utc).isoformat()
        _NATIVE_EXECUTION=None

def native_execution_record(state,*,completed):
    return {'schema_version':'native_intake_execution_evidence_v1',
            'execution_id':state['execution_id'],'request':state['request'],
            'validator_sha256':state['validator_sha256'],'process':state.get('process'),
            'started_at':state['started_at'],'ended_at':state.get('ended_at'),
            'completed':completed,'denied_attempts':dict(state['denied_attempts']),
            'python_provider_dispatch_completed':0,'python_model_dispatch_completed':0,
            'counter_scope':'this invocation; Python audited outbound/process/SDK paths',
            'OS_sandbox_qualification':False,'native_syscall_coverage':'UNKNOWN',
            'historical_or_subscription_usage_included':False,
            'external_provider_cost_cny_micros':None,'fee_status':'UNKNOWN_NOT_A_FINANCIAL_RECEIPT'}

def protected(path):
    path = Path(path)
    for p in (path,*path.parents):
        st = p.lstat()
        g.require(not stat.S_ISLNK(st.st_mode) and st.st_uid == 0
                  and st.st_mode & 0o022 == 0, 'intake_protected_publication')
    return g.decode(g.raw_file(path,131072))

def process_facts(pid):
    """Read one native Linux process twice; no projected actor name."""
    base = Path('/proc')/str(pid)
    first = g.raw_file(base/'stat',16384)
    fields = first.decode().rsplit(')',1)[1].split()
    executable = Path(os.readlink(base/'exe')).resolve(strict=True)
    status = g.raw_file(base/'status',65536).decode().splitlines()
    uid = next(int(row.split()[1]) for row in status if row.startswith('Uid:'))
    value = {'pid':pid,'start_ticks':int(fields[19]),'uid':uid,
             'executable':str(executable),
             'executable_sha256':g.executable_hash(executable),
             'cmdline_sha256':g.sha(g.raw_file(base/'cmdline',65536)),
             'cgroup_sha256':g.sha(g.raw_file(base/'cgroup',65536))}
    second = g.raw_file(base/'stat',16384).decode().rsplit(')',1)[1].split()
    g.require(fields[1] == second[1] and fields[19] == second[19]
              and Path(os.readlink(base/'exe')).resolve(strict=True) == executable
              and g.sha(g.raw_file(base/'cmdline',65536)) == value['cmdline_sha256']
              and g.sha(g.raw_file(base/'cgroup',65536)) == value['cgroup_sha256'], 'intake_parent_changed')
    return value

def parent_facts():
    """Read actual parent facts; the caller cannot supply its PID."""
    pid=os.getppid();value=process_facts(pid)
    g.require(os.getppid()==pid,'intake_parent_changed')
    return value

def source_file(root, name, activation):
    if activation.get('schema_version')in {'hermes_zero_model_intake_activation_v2_isolated_sources','hermes_zero_model_intake_activation_v3_fixed_D_probe_sources','hermes_zero_model_intake_activation_v4_daily_sources'}:
        import deterministic_intake_sources as sources
        return sources.checked_sources(root,activation)/name
    return g.physical(root,'10_scripts/'+name)

def authority(root, request_ref, *, signer_phase=False):
    activation_path = g.physical(root,ACTIVATION)
    activation = protected(activation_path)
    isolated=activation.get('schema_version')in {'hermes_zero_model_intake_activation_v2_isolated_sources','hermes_zero_model_intake_activation_v3_fixed_D_probe_sources','hermes_zero_model_intake_activation_v4_daily_sources'}
    fields={'schema_version','mission','owner_source','active_root_sha256',
              'entry','python','source_pins','hermes_parent','request','not_before','expires_at'}
    if isolated: fields.add('source_directory')
    g.require(set(activation) == fields,
              'intake_activation_fields')
    g.require(activation['schema_version'] in {'hermes_zero_model_intake_activation_v1',
              'hermes_zero_model_intake_activation_v2_isolated_sources','hermes_zero_model_intake_activation_v3_fixed_D_probe_sources','hermes_zero_model_intake_activation_v4_daily_sources'}
              and activation['mission'] == g.MISSION and activation['request'] == request_ref
              and activation['owner_source']['sha256'] == (__import__('research_daily_envelope_v1').OWNER_SHA if activation['schema_version']=='hermes_zero_model_intake_activation_v4_daily_sources' else g.OWNER_SHA)
              and len(g.ref(root,activation['owner_source'])) == (7491 if activation['schema_version']=='hermes_zero_model_intake_activation_v4_daily_sources' else 14122)
              and activation['active_root_sha256'] == g.root_identity(root), 'intake_owner_root_request')
    g.require(os.geteuid() == 0 and activation['hermes_parent']['uid'] == 0,
              'intake_original_signer_privilege')
    entry=source_file(root,'hermes_deterministic_intake.py',activation)
    signer_entry=source_file(root,'hub_canonical_accept.py',activation)
    g.require(globals().get('_QF_VERIFIED_SOURCE_SHA') == SELF_SHA
              and activation['entry'] == {'path':str(entry.relative_to(root)),'sha256':SELF_SHA}
              and Path(__file__).resolve() == entry
              and Path(sys.argv[0]).resolve() == (signer_entry if signer_phase else entry)
              and Path(sys.executable).resolve() == g.physical(root,activation['python']['path']),
              'intake_loaded_entry_interpreter')
    g.ref(root,activation['entry'],524288);g.executable_ref(root,activation['python'])
    g.require(activation['source_pins'].get('hermes_deterministic_intake.py') == SELF_SHA
              and activation['source_pins'].get('hub_canonical_accept.py') == SIGNER_SHA
              and 'deterministic_delegation_review.py' in activation['source_pins'],
              'intake_authority_source_pins')
    if not isolated: g.installed_sources(root,activation['source_pins'])
    g.require(parent_facts() == activation['hermes_parent'], 'intake_not_actual_hermes_parent')
    now = datetime.now(timezone.utc)
    g.require(g.timestamp(activation['not_before']) <= now < g.timestamp(activation['expires_at'])
              and 0 < (g.timestamp(activation['expires_at'])-g.timestamp(activation['not_before'])).total_seconds() <= 3600,
              'intake_activation_expired')
    return activation, g.reference(root,activation_path)

def original_modules(root, activation):
    import hub_canonical_accept as signer
    import canonical_delivery_registry as registry
    for module in (signer,registry):
        name = module.__name__+'.py';pin=activation['source_pins'][name]
        g.require(Path(module.__file__) == source_file(root,name,activation)
                  and getattr(module,'_QF_VERIFIED_SOURCE_SHA',None) == pin
                  and g.sha(g.raw_file(Path(module.__file__),524288)) == pin,
                  'intake_original_module_identity')
    g.require(signer.ROOT == registry.ROOT == root, 'intake_original_authority_root')
    return signer,registry

def inputs(root, request_ref):
    request = g.obj(root,request_ref)
    if request.get('schema_version')=='hermes_zero_model_daily_delegation_request_v1':
        import research_daily_envelope_v1 as daily
        return daily.native_inputs(root,request)
    if request.get('schema_version')=='hermes_zero_model_fixed_D_probe_request_v1':
        g.require(protected(g.physical(root,ACTIVATION)).get('schema_version')=='hermes_zero_model_intake_activation_v3_fixed_D_probe_sources','intake_fixed_case_activation_version')
        import owned_D_interpreter_review_v1 as probe
        return probe.inputs(root,request)
    g.require(set(request) == {'schema_version','manifest','p0','p1','p2','criteria',
              'judge_runtime_attestation','scope_before_sha256'}, 'intake_request_fields')
    g.require(request['schema_version'] == 'hermes_zero_model_delegation_request_v2', 'intake_request_schema')
    manifest = g.obj(root,request['manifest'])
    g.require(Path(request['manifest']['path']).parts[0] == '04_reports'
              and manifest.get('frozen_review_criteria_required') is True
              and manifest.get('engineering_value_gate_required') is not True,
              'intake_original_frozen_criteria_required')
    scope = manifest.get('deterministic_issuer_delegation')
    g.validate_intake_delegation(root,scope)
    # These are the actual applicable decision inputs. Source qualification and
    # resource review precede intake; no future grant/acceptance is requested.
    reviewers = []
    for layer in ('p0','p1','p2'):
        result = g.obj(root,request[layer])
        g.require(result.get('status') == 'PASS'
                  and result.get('subject_manifest_sha256') == request['manifest']['sha256']
                  and type(result.get('reviewer_identity')) is str
                  and 0<len(result['reviewer_identity'])<=256,
                  'intake_scoped_decision:'+layer)
        review_activity(root,result,layer,request['manifest']['sha256'])
        reviewers.append(result['reviewer_identity'])
    g.require(type(manifest.get('constructed_by')) is str and bool(manifest['constructed_by'])
              and len(set(reviewers)) >= 2 and manifest['constructed_by'] != reviewers[-1],
              'intake_review_independence')
    for name in ('criteria','judge_runtime_attestation'): g.obj(root,request[name])
    return request,scope

def invoke_signer(root, signer, request, *, validate_only=False, commit_check=None):
    # original_modules already verified this physical compiled writer. The
    # isolated control publication retains the actual Root/key/Registry paths.
    argv = [str(Path(signer.__file__))]
    for name in ('manifest','p0','p1','p2','criteria','judge_runtime_attestation'):
        argv += ['--'+name.replace('_','-'),str(g.physical(root,request[name]['path']))]
    argv += ['--decision','ACCEPTED']
    if validate_only: argv.append('--validate-only')
    saved = sys.argv;output=io.StringIO()
    try:
        sys.argv=argv
        with contextlib.redirect_stdout(output):
            code=signer.main(commit_check=commit_check)
    finally: sys.argv=saved
    g.require(code == 0,'intake_original_signer_failure')
    result = g.decode(output.getvalue())
    g.require(result.get('status') == ('ACCEPTANCE_VALIDATION_PASSED' if validate_only else 'HUB_ACCEPTANCE_RECORDED'),
              'intake_original_signer_result')
    return result

def final_window(activation,scope):
    # Pure clock checks follow all fallible identity/authority reads.
    if _NATIVE_EXECUTION is not None:native_execution_check()
    now=datetime.now(timezone.utc)
    g.require(g.timestamp(activation['not_before']) <= now < g.timestamp(activation['expires_at']),
              'intake_activation_expired')
    g.require(g.timestamp(scope['not_before']) <= now < g.timestamp(scope['expires_at']),
              'issuer_delegation_expired')

def enroll(root, request_ref):
    """Actual entry -> original signer -> targeted Registry -> CAS scope pointer.

Same-intent reconciliation finds an existing signature before any signing retry.
After an uncertain signer/Registry call the immutable intent remains occupied.
This does not issue/register a research grant, dispatch or refund anything.
"""
    from research_development_supply import lock, frozen, replace_checked
    if _NATIVE_EXECUTION is not None:native_execution_check(root,request_ref)
    activation,activation_ref = authority(root,request_ref)
    signer,registry = original_modules(root,activation)
    request,scope = inputs(root,request_ref)
    engineering=request['schema_version']=='hermes_zero_model_fixed_D_probe_request_v1'
    daily_request=request['schema_version']=='hermes_zero_model_daily_delegation_request_v1'
    daily_manifest=g.obj(root,request['manifest'])if daily_request else None
    if daily_request:import research_daily_envelope_v1 as daily
    g.require((activation['schema_version']=='hermes_zero_model_intake_activation_v3_fixed_D_probe_sources')==engineering,'intake_fixed_case_activation_version')
    if engineering:import owned_D_interpreter_review_v1 as probe
    scope_field=daily.native_kind(daily_manifest)[1]if daily_request else ('owned_interpreter_probe_grant'if engineering else 'deterministic_issuer_delegation')
    receipt_name=('daily-'+daily.native_kind(daily_manifest)[0]+'-receipt.json')if daily_request else ('engineering-receipt.json'if engineering else 'delegation-receipt.json')
    invoke_signer(root,signer,request,validate_only=True)
    def revalidate(*, signer_phase=False):
        # invoke_signer temporarily binds argv[0] to the exact loaded signer.
        # Only its commit callback uses that stage; the physical intake module,
        # interpreter, protected activation and native parent stay mandatory.
        fresh,ref=authority(root,request_ref,signer_phase=signer_phase)
        req,delegated=inputs(root,request_ref)
        modules=original_modules(root,fresh)
        g.require(fresh == activation and ref == activation_ref and req == request and delegated == scope
                  and modules == (signer,registry),'intake_inputs_changed')
        final_window(fresh,delegated)
    with lock(g.physical(root,'14_ledgers/.research_development_supply.lock')), \
         lock(g.physical(root,'14_ledgers/.research_program_admission.lock')):
        revalidate()
        pointer=g.physical(root,daily.native_pointer(daily_manifest)if daily_request else (probe.POINTER if engineering else g.SCOPE_FILE))
        initial=g.raw_file(pointer) if pointer.exists() else None
        if initial is not None:
            existing=g.decode(initial)
            # A completed same-intent replay is allowed; unrelated pointers
            # must match the exact preimage before any new authority write.
            expected_receipt=g.physical(root,'11_packages/research_supply/intake-'+request_ref['sha256']+'/'+receipt_name)
            same_intent = (expected_receipt.is_file()
                           and existing == (probe.pointer_value(g.reference(root,expected_receipt))if engineering else g.reference(root,expected_receipt)))
            if same_intent:
                g.require(g.authenticated_scope(root,existing['receipt']if engineering else existing,scope_field) == scope,
                          'intake_completed_scope_identity')
                final_window(activation,scope)
        else:same_intent=False
        g.require(same_intent or (g.sha(initial) if initial is not None else None)
                  == request['scope_before_sha256'], 'intake_scope_CAS')
        folder = g.physical(root,'11_packages/research_supply/intake-'+request_ref['sha256'])
        folder.mkdir(mode=0o750,parents=True,exist_ok=True)
        intent = folder/'delegation-intent.json'
        value = {'request':request_ref,'activation':activation_ref,
                 'scope_before_sha256':request['scope_before_sha256'],'no_new_grant':not engineering}
        if intent.exists():
            prior=g.decode(g.raw_file(intent))
            g.require(all(prior.get(k) == value[k] for k in ('request','scope_before_sha256','no_new_grant')),
                      'intake_intent_changed')
        else:frozen(intent,g.encoded(value))
        # Bounded same-manifest reconciliation only; never re-sign an unknown old
        # attempt just because its response or subsequent Registry call was lost.
        matches=[]
        authority_dir=g.physical(root,'15_hub_acceptance')
        for count,path in enumerate(authority_dir.glob('*.json')):
            g.require(count < 512,'intake_signature_lookup_bound')
            signature=g.decode(g.raw_file(path))
            if (signature.get('manifest_sha256') == request['manifest']['sha256']
                and signature.get('manifest_path') == str(g.physical(root,request['manifest']['path']))
                and signature.get('active_root_sha256') == activation['active_root_sha256']):
                matches.append(path)
        g.require(len(matches) <= 1,'intake_signature_ambiguity')
        if not matches:
            attempted=folder/'signing-attempt.json'
            g.require(not attempted.exists(),'intake_signing_UNKNOWN_no_retry')
            authority(root,request_ref);inputs(root,request_ref)
            frozen(attempted,g.encoded({'request':request_ref,'activation':activation_ref,
                'manifest':request['manifest'],'state':'ARMED_UNKNOWN_UNTIL_EXACT_SIGNATURE',
                'automatic_retry':False}))
            revalidate()
            result=invoke_signer(root,signer,request,
                commit_check=lambda:revalidate(signer_phase=True))
            matches=[Path(result['acceptance_path'])]
        signature_path=matches[0]
        sigref=g.reference(root,signature_path);signature=g.obj(root,sigref)
        g.require(signature.get('decision') == 'ACCEPTED'
                  and not registry.acceptance_contract_errors(signature),'intake_signature_invalid')
        for field in ('p0','p1','p2','criteria','judge_runtime_attestation'):
            signed_name=field+'_snapshot' if field in ('p0','p1','p2') else field
            g.require(signature[signed_name+'_sha256'] == request[field]['sha256'],
                      'intake_signature_request_drift:'+field)
            if field not in ('p0','p1','p2'):
                g.require(signature[signed_name+'_path'] == str(g.physical(root,request[field]['path'])),
                          'intake_signature_request_path:'+field)
        # Original Registry remains the writer; its existing lock protects the
        # targeted consume. No unrelated delivery discovery is triggered here.
        with lock(registry.LOCK):
            if registry.LEDGER.exists():
                g.require(registry.LEDGER.stat().st_size <= 268435456,'intake_registry_bound')
            rows=registry.read_jsonl(registry.LEDGER)
            revalidate()
            registry.consume_acceptances({str(r.get('event_id') or '') for r in rows},
                only_paths=matches,commit_check=revalidate)
            rows=registry.read_jsonl(registry.LEDGER)
        found=[r for r in rows if r.get('acceptance_evidence_sha256') == sigref['sha256']
               and r.get('event_type') == 'CANONICAL_ACCEPTED']
        g.require(len(found) == 1,'intake_exact_registry_readback')
        revalidate()
        readback=folder/'registry-readback.json';frozen(readback,g.encoded(found[0]))
        receipt=folder/receipt_name
        frozen(receipt,g.encoded({'signature':sigref,'registry_readback':g.reference(root,readback)}))
        receipt_ref=g.reference(root,receipt)
        g.require(g.authenticated_scope(root,receipt_ref,scope_field) == scope,
                  'intake_consumed_scope_identity')
        after=g.encoded(probe.pointer_value(receipt_ref)if engineering else receipt_ref)
        before=g.raw_file(pointer) if pointer.exists() else None
        if before != after:
            g.require((g.sha(before) if before is not None else None) == request['scope_before_sha256'],
                      'intake_scope_CAS')
            revalidate()
            if before is None:frozen(pointer,after)
            else:replace_checked(pointer,before,after)
        g.require(g.raw_file(pointer) == after,'intake_scope_readback')
        return {'schema_version':'hermes_zero_model_intake_result_v2','scope':receipt_ref,
                'original_registry_event_id':found[0]['event_id'],
                'review_activity_refs':{n:request[n] for n in ('p0','p1','p2')},
                'provider_calls':None,'model_calls':None,
                'meter_status':'UNSCOPED_INTERNAL_FUNCTION_NOT_AN_EXECUTION_RECEIPT',
                'new_research_grant':False,'task_dispatch':False,'paid_history_changed':False,
                **({'new_engineering_grant':True,'fixed_engineering_activation':g.reference(root,pointer)}if engineering else {})}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',required=True,type=Path)
    p.add_argument('--request-path',required=True);p.add_argument('--request-sha256',required=True)
    p.add_argument('--validate-only',action='store_true')
    args=p.parse_args(argv)
    request_ref={'path':args.request_path,'sha256':args.request_sha256}
    state=None
    try:
        with native_execution(args.root,request_ref) as state:
            if args.validate_only:
                activation,activation_ref=authority(args.root,request_ref)
                signer,registry=original_modules(args.root,activation)
                request,scope=inputs(args.root,request_ref)
                g.require((request['schema_version']=='hermes_zero_model_fixed_D_probe_request_v1' and activation['schema_version']=='hermes_zero_model_intake_activation_v3_fixed_D_probe_sources')or(request['schema_version']=='hermes_zero_model_daily_delegation_request_v1' and activation['schema_version']=='hermes_zero_model_intake_activation_v4_daily_sources'),'intake_readonly_exact_typed_scope_only')
                result=invoke_signer(args.root,signer,request,validate_only=True)
                fresh,fresh_ref=authority(args.root,request_ref)
                req,scoped=inputs(args.root,request_ref)
                g.require(fresh==activation and fresh_ref==activation_ref and req==request and scoped==scope,'intake_readonly_inputs_drift')
                final_window(fresh,scoped)
                result.update(status='FIXED_ENGINEERING_INTAKE_VALIDATION_PASSED',new_engineering_grant=False,canonical_write=False,task_dispatch=False)
            else:
                result=enroll(args.root,request_ref)
            native_execution_check()
    except Exception:
        if state is not None:
            print(json.dumps({'status':'HELD_NATIVE_INTAKE',
                'native_execution_evidence':native_execution_record(state,completed=False)},sort_keys=True))
        raise
    result['native_execution_evidence']=native_execution_record(state,completed=True)
    result['meter_status']='SCOPED_NATIVE_EXECUTION_SEPARATE_FROM_ENGINEERING_REVIEWS'
    print(json.dumps(result,sort_keys=True))
    return 0

if __name__ == '__main__':raise SystemExit(main())
