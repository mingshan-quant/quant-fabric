"""One fixed independent review using existing SDK, cap journal and acceptors.

Preparation is readonly source custody. Main's original governing consumer must
qualify the actual independent Hermes actor/resource before execution/consumption.
This module does not mint a grant, sign HMAC itself, create a scheduler or retry.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

SOURCES = {
    'research_development_supply.py':'534c984cfeb860401c3187ef25305f52ab7fc2c3e338ddaa52e6a13c83089046',
    'research_development_publication.py':'f573014b51191dfa38efcee85433a5b8cf604b0a9f0505df287e7757a356f08f',
    'qf_research_cashflow.py':'50fa8bb871dfa718e59c94245714e7e0b6392b4a0b276eff3b7d871ff98154e6',
    'qf_native_execution_contract.py':'e7fa0d4f0558d92aacc8bc3ec9adf51e058c6c9f965646d9b17f88f29a936dac',
}
CONSUMERS = {
    'hub_canonical_accept.py':'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d',
    'canonical_delivery_registry.py':'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
    'active_root_contract.py':'d6ec83c00de2e072b4b185a974f7a92222e83847d9934627354f61df6a0eef68',
}
ROOT=Path('/opt/quant-fabric')
REQUEST_LIMIT=262144
MAX_REVIEW_RISK=15000000
SCOPE_NAME='cost-review-scope-reference.json'


def h(raw):return hashlib.sha256(raw).hexdigest()


def load_scope(directory,ref):
    import task_authority as a
    registration=a.registration(directory,require_fresh=False)
    raw=a.ref(directory,ref);scope=a.strict(raw)
    keys={'schema','complete_task_id','owner_sha256','registration_sha256','actor',
          'independent_of_implementation','modules','evidence','acceptance_manifest',
          'criteria','judge_runtime_attestation','active_root_sha256','reviewer_permission'}
    a.need(type(scope) is dict and set(scope)==keys and
        scope['schema']=='qf_cost_four_source_independent_review_scope_v1','review_scope_schema')
    a.need(scope['complete_task_id']==a.COMPLETE_TASK and scope['owner_sha256']==a.OWNER_SHA and
        scope['registration_sha256']==registration['raw_sha256'],'review_same_task')
    a.need(scope['actor']=='Hermes' and scope['independent_of_implementation'] is True,
        'review_actor_independence')
    a.need(type(scope['active_root_sha256']) is str and len(scope['active_root_sha256'])==64 and
        all(c in '0123456789abcdef' for c in scope['active_root_sha256']),'review_root_hash')
    a.need(type(scope['modules']) is dict and set(scope['modules'])==set(SOURCES),'review_exact_four_sources')
    bodies={}
    for name,pin in SOURCES.items():
        body=a.ref(directory,scope['modules'][name])
        a.need(h(body)==pin,'review_source_pin')
        bodies[name]=body
    a.need(type(scope['evidence']) is list and 1<=len(scope['evidence'])<=8,'review_evidence_bound')
    for i,e in enumerate(scope['evidence']):bodies['evidence-'+str(i)]=a.ref(directory,e)
    for key in ('acceptance_manifest','criteria','judge_runtime_attestation'):
        bodies[key]=a.ref(directory,scope[key]);a.strict(bodies[key])
    permission=a.strict(a.ref(directory,scope['reviewer_permission']))
    # This is the original consumer's qualification carrier, not a new
    # cryptographic authority. Main must source it from the existing lawful
    # actor/Root/resource consumer, never from a Builder boolean or this code.
    a.need(type(permission) is dict and set(permission)=={
        'schema','actor','purpose','owner_sha256','registration_sha256','root_sha256',
        'target_manifest_sha256','independent_of_implementation','not_before','expires_at',
        'original_authority_record','original_consumer_verification'},'review_permission_schema')
    a.need(permission['schema']=='qf_existing_hermes_acceptor_qualification_v1' and
        permission['actor']=='Hermes' and permission['purpose']=='INDEPENDENT_SOURCE_QUALIFICATION' and
        permission['owner_sha256']==a.OWNER_SHA and
        permission['registration_sha256']==registration['raw_sha256'] and
        permission['root_sha256']==scope['active_root_sha256'] and
        permission['target_manifest_sha256']==h(bodies['acceptance_manifest']) and
        permission['independent_of_implementation'] is True,'review_permission_binding')
    now=datetime.now(timezone.utc)
    a.need(a.stamp(permission['not_before'])<=now<a.stamp(permission['expires_at'])<=
        a.stamp(registration['deadline_utc']),'review_original_expiry')
    for key in ('original_authority_record','original_consumer_verification'):
        a.ref(directory,permission[key])
    a.need(a.ref(directory,ref)==raw,'review_scope_late_drift')
    return scope,bodies,raw


def build_request(scope,bodies,raw):
    # Full fixed source bytes are read into this private prompt. No general
    # terminal/filesystem tool is enabled. Formal writes use only existing
    # pinned consumers after the actual native decision, not arbitrary argv.
    instruction=(
        'You are the independently qualified original Hermes reviewer, not the Builder. '
        'Review ONLY these four pinned sources and the supplied exact evidence. '
        'Do not dispatch research, change costs/expiry, invoke tools, sign new resource grants or retry. '
        'A technical test is not formal acceptance. Return one JSON object with exact keys '
        'schema,scope_sha256,active_root_sha256,source_hashes,decision,p0,p1,p2. '
        'schema=qf_cost_independent_review_decision_v1. decision=ACCEPTED or HELD. '
        'Each p0/p1/p2 has exact keys status,findings; status=PASS or HOLD; findings is an array '
        'of bounded factual strings. ACCEPTED requires all PASS and no unresolved findings. '
        'Check source authenticity, complete arithmetic/custody, historical-readonly versus '
        'current dispatch, disabled history, canonical claim/terminal and latest CAS, qualification '
        'boundaries and rejection counterexamples. If evidence is insufficient, HOLD. '
        'Original signing/Registry is a separate bounded consumer phase; do not claim it occurred.\n')
    binding={'scope_sha256':h(raw),'active_root_sha256':scope['active_root_sha256'],'source_hashes':SOURCES}
    chunks=[instruction,json.dumps(binding,sort_keys=True)]
    for name,body in sorted(bodies.items()):
        text=body.decode('utf-8')
        chunks.append('\nFIXED_SOURCE '+name+' SHA256='+h(body)+'\n'+text+'\nEND_FIXED_SOURCE\n')
    request='\n'.join(chunks).encode('utf-8')
    import task_authority as a
    a.need(len(request)<=REQUEST_LIMIT,'review_full_material_request_bound')
    return request


def prepared_request(directory):
    import task_authority as a
    ref=a.strict(a.read(directory/SCOPE_NAME))
    scope,bodies,raw=load_scope(directory,ref)
    request=build_request(scope,bodies,raw)
    a.need(a.read(directory/(a.REVIEW_STAGE+'.request.md'),REQUEST_LIMIT)==request,
        'review_prepared_request_drift')
    return request


def prepare(directory,ref):
    import shared_peak_send as g
    scope,bodies,raw=load_scope(directory,ref)
    request=build_request(scope,bodies,raw)
    g.exclusive(directory,SCOPE_NAME,ref)
    import task_authority as a
    g.exclusive_bytes(directory,a.REVIEW_STAGE+'.request.md',request,REQUEST_LIMIT)
    return {'status':'FIXED_REVIEW_MATERIAL_PREPARED_NOT_AUTHORIZATION','request_sha256':h(request),
        'scope_sha256':h(raw),'source_hashes':SOURCES,'request_bytes':len(request),
        'physical_sends_max':1,'per_request_upper_micro_cny':a.REVIEW_SEND,
        'maximum_stage_risk_micro_cny':a.REVIEW_SEND,'unused_six_call_capacity_not_granted':5,
        'provider_called':False,'acceptance_signed':False}


def validate_decision(raw,scope,scope_raw):
    import task_authority as a
    value=a.strict(raw)
    a.need(type(value) is dict and set(value)=={'schema','scope_sha256','active_root_sha256',
        'source_hashes','decision','p0','p1','p2'},'review_decision_schema')
    a.need(value['schema']=='qf_cost_independent_review_decision_v1' and
        value['scope_sha256']==h(scope_raw) and value['active_root_sha256']==scope['active_root_sha256']
        and value['source_hashes']==SOURCES,'review_decision_identity')
    a.need(value['decision'] in ('ACCEPTED','HELD'),'review_decision_type')
    for layer in ('p0','p1','p2'):
        x=value[layer]
        a.need(type(x) is dict and set(x)=={'status','findings'} and x['status'] in ('PASS','HOLD') and
            type(x['findings']) is list and len(x['findings'])<=32 and
            all(type(t) is str and len(t.encode())<=2048 for t in x['findings']),'review_layer_shape')
    if value['decision']=='ACCEPTED':
        a.need(all(value[k]['status']=='PASS' and value[k]['findings']==[] for k in ('p0','p1','p2')),
            'review_acceptance_with_unresolved_findings')
    return value


def consumer_paths():
    import task_authority as a
    paths={}
    for name,pin in CONSUMERS.items():
        path=ROOT/'10_scripts'/name
        a.need(path.resolve()==path and not any(p.is_symlink() for p in [path,*path.parents]) and
            path.is_file() and h(path.read_bytes())==pin,'review_original_consumer_pin')
        paths[name]=path
    return paths


def run_original(argv,directory,name):
    """Bounded subprocess of fixed original consumers, no shell/alternate route."""
    import shared_peak_send as g
    intent={'argv':argv,'automatic_retry':False,'status':'STARTING'}
    g.exclusive(directory,name+'.intent.json',intent)
    out=directory/(name+'.stdout.private');err=directory/(name+'.stderr.private')
    primary=None;process=None;rc=None
    try:
        with out.open('xb') as o,err.open('xb') as e:
            os.chmod(out,0o600);os.chmod(err,0o600)
            process=subprocess.Popen(argv,shell=False,cwd=ROOT,stdout=o,stderr=e,
                start_new_session=True,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
            rc=process.wait(timeout=120)
    except BaseException as exc:
        primary=exc
        if process is not None and process.poll() is None:
            try:
                import signal
                os.killpg(process.pid,signal.SIGTERM);process.wait(timeout=5)
            except BaseException:
                pass
    finally:
        g.exclusive(directory,name+'.terminal.json',{'status':'EXITED' if rc is not None else 'UNKNOWN',
            'exit_code':rc,'exception_type':type(primary).__name__ if primary else None,
            'tree_exit_confirmed':None,'automatic_retry':False})
    if primary is not None:raise primary
    g.check(rc==0,'review_original_consumer_failed')
    return g.strict(g.read_private(out,1048576))


def verify_registry_consumption(registry,accepted,scope):
    import task_authority as a
    a.need(type(registry) is dict and registry.get('active_root_sha256')==scope['active_root_sha256'],
        'review_registry_root')
    rows=registry.get('canonical_accepted')
    a.need(type(rows) is list,'review_registry_accepted_rows')
    matches=[r for r in rows if type(r) is dict and
        r.get('delivery_identity')==accepted.get('delivery_identity') and
        r.get('acceptance_evidence_path')==accepted.get('acceptance_path') and
        r.get('acceptance_evidence_sha256')==accepted.get('acceptance_sha256') and
        r.get('manifest_sha256')==scope['acceptance_manifest']['sha256'] and
        r.get('active_root_sha256')==scope['active_root_sha256'] and
        r.get('canonical_decision')=='ACCEPTED' and
        r.get('canonical_accepted') is True and r.get('status')=='CANONICAL_ACCEPTED' and
        r.get('source')=='signed_hub_acceptance_v3']
    a.need(len(matches)==1,'review_signature_not_consumed_by_original_registry')
    return matches[0]


def original_record(path,parent,limit=2097152):
    """Bounded public authority record; never key/config/environment access."""
    import stat
    import task_authority as a
    a.need(path.is_absolute() and path.resolve()==path and path.is_relative_to(parent) and
        not any(p.is_symlink() for p in [path,*path.parents]),'review_authority_record_path')
    before=path.stat()
    a.need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==os.geteuid()
        and before.st_size<=limit,'review_authority_record_identity')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        opened=os.fstat(fd)
        with os.fdopen(fd,'rb',closefd=False) as stream:raw=stream.read(limit+1)
    finally:os.close(fd)
    after=path.stat()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    a.need(key(before)==key(opened)==key(after) and len(raw)==before.st_size,'review_authority_record_drift')
    return raw


def _consume(directory):
    import task_authority as a
    import shared_peak_send as g
    from task_ledger import Ledger
    registration=a.registration(directory,require_fresh=False)
    ledger=Ledger(directory,registration)
    a.need(not ledger.status()['busy_stages'],'review_local_concurrency')
    scope_ref=a.strict(a.read(directory/SCOPE_NAME))
    scope,bodies,scope_raw=load_scope(directory,scope_ref)
    prepared_request(directory)
    attempt=directory/a.REVIEW_STAGE
    terminal=a.strict(a.read(attempt/'execution-terminal-cap100.json'))
    native=a.strict(a.read(attempt/'execution-native-result.private.json',2097152))
    observation=g.read_provider_observation(attempt)
    a.need(terminal['status']=='GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE' and
        terminal.get('local_sdk_closed') is True and g.terminal_qualified(native,observation),
        'review_complete_native_provider_result')
    rows=ledger.rows()
    sessions=[r for r in rows if r['kind']=='SESSION' and r['stage']==a.REVIEW_STAGE]
    sends=[r for r in rows if r['kind']=='PHYSICAL' and r['stage']==a.REVIEW_STAGE]
    a.need(len(sessions)==len(sends)==1 and
        sessions[0]['reserved_upper_micro_cny']==a.REVIEW_SEND,'review_same_cap_real_send')
    a.need(terminal.get('native_result_sha256')==h(a.read(attempt/'execution-native-result.private.json',2097152)),
        'review_native_terminal_hash')
    decision=validate_decision(native['final_response'].encode(),scope,scope_raw)
    if decision['decision']=='HELD':
        return {'status':'HELD_BY_INDEPENDENT_REVIEW','acceptance_signed':False}
    a.need(os.geteuid()==0,'original_acceptor_root_authority_required')
    paths=consumer_paths()
    sys.path.insert(0,str(ROOT/'10_scripts'))
    import active_root_contract as root_module
    a.need(Path(root_module.__file__)==paths['active_root_contract.py'] and
        h(Path(root_module.__file__).read_bytes())==CONSUMERS['active_root_contract.py'],
        'review_loaded_original_root_source')
    a.need(root_module.load_active_root(ROOT)['sha256']==scope['active_root_sha256'],'review_current_root_drift')
    python=(ROOT/'06_services/hermes/hermes-agent/venv/bin/python')
    # Existing supported venv entrance: retain invocation semantics, not resolved
    # base interpreter. The actual native qualification binds its binary/source.
    a.need(python.is_absolute() and python.is_file(),'review_existing_venv')
    prepared_request(directory)
    g.exclusive(attempt,'formal-consumption-start.json',{'scope_sha256':h(scope_raw),
        'native_final_sha256':h(native['final_response'].encode()),'automatic_retry':False})
    snapshots={}
    for layer in ('p0','p1','p2'):
        path=attempt/(layer+'.json')
        g.exclusive(attempt,path.name,dict(decision[layer],schema='qf_native_independent_review_layer_v1',
            scope_sha256=h(scope_raw),native_final_sha256=h(native['final_response'].encode()),
            source_hashes=SOURCES))
        snapshots[layer]=path
    args=[str(python),'-B',str(paths['hub_canonical_accept.py']),
        '--manifest',str(directory/scope['acceptance_manifest']['file']),
        '--criteria',str(directory/scope['criteria']['file']),
        '--judge-runtime-attestation',str(directory/scope['judge_runtime_attestation']['file']),
        '--decision','ACCEPTED']
    for layer,path in snapshots.items():args.extend(['--'+layer,str(path)])
    # These are the real pre-existing consumer interfaces; no in-module HMAC.
    accepted=run_original(args,attempt,'original-acceptor')
    a.need(accepted.get('status')=='HUB_ACCEPTANCE_RECORDED','review_acceptor_not_recorded')
    consumer_paths();prepared_request(directory)
    registry=run_original([str(python),'-B',str(paths['canonical_delivery_registry.py']),
        '--refresh'],attempt,'original-registry')
    consumer_paths();prepared_request(directory)
    stored_registry=g.strict(original_record(ROOT/'14_ledgers/canonical_delivery_registry_state.json',
        ROOT/'14_ledgers'))
    a.need(stored_registry==registry,'review_registry_stdout_not_stored_state')
    acceptance=Path(str(accepted.get('acceptance_path','')))
    raw_acceptance=original_record(acceptance,ROOT/'15_hub_acceptance')
    a.need(h(raw_acceptance)==accepted.get('acceptance_sha256'),'review_original_acceptance_readback')
    row=verify_registry_consumption(registry,accepted,scope)
    return {'status':'ORIGINAL_HERMES_SIGNATURE_AND_REGISTRY_CONSUMED',
        'acceptor_result':accepted,'registry_output_sha256':h(json.dumps(registry,sort_keys=True).encode()),
        'registry_matching_acceptance_verified':True,'accepted_source_scope_only':True,
        'research_or_economic_gate_granted':False,'automatic_retry':False}


def consume(directory):
    """Durable local consumer outcome is distinct from partial signature writes."""
    import task_authority as a
    import shared_peak_send as g
    attempt=directory/a.REVIEW_STAGE
    # Exclusive intent precedes every consumer invocation. No implicit replay.
    a.private(attempt, True)
    g.exclusive(attempt,'review-consumption-intent.json',{'status':'STARTING','automatic_retry':False})
    primary=None;result=None;secondary=None
    try:
        result=_consume(directory)
    except BaseException as exc:
        primary=exc
    try:
        g.exclusive(attempt,'review-consumption-terminal.json',{
            'status':result.get('status') if result is not None else 'HELD_OR_UNKNOWN',
            'exception_type':type(primary).__name__ if primary else None,
            'automatic_retry':False,'partial_original_consumer_artifacts_preserved':True,
            'acceptance_claimed':bool(result and result.get('registry_matching_acceptance_verified') is True)})
    except BaseException as exc:
        secondary=exc
    if primary is not None:raise primary
    if secondary is not None:raise secondary
    return result
