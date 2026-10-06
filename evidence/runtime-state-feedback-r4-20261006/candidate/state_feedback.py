"""Additive state return on ORIGINAL observer poll / receiver lock / Git backend.

No schedule, queue, credential reader or production reader. Original protected
readonly runner produces state; original Git instance publishes to same private
feedback branch. No arbitrary request paths/commands or executable custody.
"""
import hashlib
from pathlib import Path
import re

import runtime_visibility as v
import state_consumer as consumer
from readonly_sources import utc_now

FEEDBACK='codex/hub-receipts'
REPO_ID=1400728485
REMOTE='ssh://git@ssh.github.com:443/aba415319ming/quant-fabric.git'

def name_for(identity):
    v.require(v.pin(identity) is not None,'STATE_IDENTITY')
    return 'states/'+identity+'.json'

def feedback_blob(receiver,git,commit,name):
    v.require(re.fullmatch(r'states/[0-9a-f]{64}\.json',name) is not None,'STATE_FEEDBACK_PATH')
    receiver.pin(commit,40)
    _,meta=git.run('ls-tree','-z',commit,'--',name,limit=1024)
    if not meta:return None
    pieces=meta.rstrip(b'\x00').split(b'\t')
    v.require(len(pieces)==2 and pieces[1].decode()==name,'STATE_FEEDBACK_BLOB_BINDING')
    mode,kind,oid=pieces[0].decode().split()
    v.require(mode=='100644' and kind=='blob','STATE_FEEDBACK_BLOB_MODE')
    receiver.pin(oid,40)
    return git.run('show',commit+':'+name,limit=65536)[1]

def immutable_witness(receiver,git,tip,identity):
    if tip is None:return None
    name=name_for(identity);raw=feedback_blob(receiver,git,tip,name)
    if raw is None:return None
    _,history=git.run('log','-2','--full-history','--format=%H',tip,'--',name,limit=100)
    commits=history.decode().split();v.require(len(commits)==1,'STATE_FEEDBACK_NOT_IMMUTABLE')
    origin=receiver.pin(commits[0],40)
    v.require(git.ancestor(origin,tip) and feedback_blob(receiver,git,origin,name)==raw,'STATE_FEEDBACK_ORIGIN')
    parents=git.run('rev-list','--parents','-n','1',origin,limit=256)[1].decode().split()
    v.require(len(parents) in (1,2) and parents[0]==origin,'STATE_FEEDBACK_ORIGIN_SHAPE')
    if len(parents)==2:
        receiver.pin(parents[1],40)
        v.require(feedback_blob(receiver,git,parents[1],name) is None,'STATE_FEEDBACK_ALREADY_IN_PARENT')
    return origin,raw

def publish(receiver,git,envelope,state,identity):
    # Same bounded Git backend, remote, feedback branch, fsync atomic and original
    # parent-lock ownership. Namespace states/ is distinct from custody receipts/.
    v.require(receiver.REPO_ID==REPO_ID and receiver.FEEDBACK==FEEDBACK and receiver.REMOTE==REMOTE,'ORIGINAL_FEEDBACK_BACKEND')
    raw=v.encoded(envelope);v.require(len(raw)<=65536,'STATE_FEEDBACK_BYTE_LIMIT')
    tip=receiver.feedback_tip(git)
    prior=immutable_witness(receiver,git,tip,identity)
    if prior is not None:
        origin,remote=prior;v.require(remote==raw,'STATE_FEEDBACK_IDENTITY_CONFLICT')
        receiver.atomic(state/'published'/(identity+'.json'),v.encoded({'feedback_commit':origin}))
        return origin
    index=state/'feedback.index'
    receiver.no_links(index)
    if index.exists():index.unlink()
    env={'GIT_INDEX_FILE':str(index),'GIT_AUTHOR_NAME':'cloud-hub-01 readonly state',
         'GIT_AUTHOR_EMAIL':'state@quant-fabric.invalid','GIT_COMMITTER_NAME':'cloud-hub-01 readonly state',
         'GIT_COMMITTER_EMAIL':'state@quant-fabric.invalid'}
    git.run('read-tree',tip if tip else '--empty',extra_env=env)
    blob=git.run('hash-object','-w','--stdin',data=raw,limit=100)[1].decode().strip();receiver.pin(blob,40)
    git.run('update-index','--add','--cacheinfo','100644,'+blob+','+name_for(identity),extra_env=env)
    tree=git.run('write-tree',extra_env=env,limit=100)[1].decode().strip();receiver.pin(tree,40)
    args=['commit-tree',tree]+(['-p',tip] if tip else [])
    commit=git.run(*args,data=b'Hub deterministic readonly state response\n',extra_env=env,limit=100)[1].decode().strip()
    receiver.pin(commit,40)
    # No force: concurrent advance/timeout remains UNKNOWN; next original poll
    # checks immutable branch witness before any new observation or push.
    git.run('push',receiver.REMOTE,commit+':refs/heads/'+FEEDBACK,limit=1024)
    observed=receiver.feedback_tip(git);witness=immutable_witness(receiver,git,observed,identity)
    v.require(witness is not None and witness==(commit,raw),'STATE_PUSH_NOT_CONFIRMED')
    receiver.atomic(state/'published'/(identity+'.json'),v.encoded({'feedback_commit':commit}))
    return commit

def bound_envelope(receiver,git,cfg,doc,envelope,current_control,now):
    v.require(type(envelope) is dict and set(envelope)=={'schema','repository_id','business_identity','control_source',
        'response','response_sha256','feedback_prepared_at','authority'},'STATE_RETURN_SHAPE')
    v.require(envelope['schema']=='quant-fabric/hub-runtime-state-return/1' and envelope['repository_id']==REPO_ID and
        envelope['business_identity']==consumer.validate_query(doc,now) and
        envelope['authority']=='READ_ONLY_STATE_NOT_CUSTODY_OR_GOVERNANCE_ACCEPTANCE','STATE_RETURN_IDENTITY')
    response=envelope['response'];consumer.validate_response(doc,response,now)
    v.require(envelope['response_sha256']==v.digest(response) and
              v.stamp(response['collected_at'])<=v.stamp(envelope['feedback_prepared_at'])<=v.stamp(now),'STATE_RETURN_HASH_OR_CLOCK')
    source=envelope['control_source']
    v.require(type(source) is dict and set(source)=={'branch','commit','path','request_field_sha256','control_blob_sha256'} and
              source['branch']==cfg['request_branch'] and source['path']==cfg['request_path'],'STATE_CONTROL_SOURCE_BINDING')
    origin=receiver.pin(source['commit'],40)
    v.require(git.ancestor(origin,current_control),'STATE_CONTROL_ORIGIN_OUTSIDE_LINEAGE')
    original_raw=git.blob(origin,cfg['request_path']);original=receiver.parse(original_raw)
    v.require(original.get('state_request')==doc and source['request_field_sha256']==v.digest(doc) and
              source['control_blob_sha256']==hashlib.sha256(original_raw).hexdigest(),'STATE_CONTROL_ORIGINAL_MISMATCH')
    v.require(len(v.encoded(envelope))<=65536,'STATE_RETURN_BYTE_LIMIT')
    return response

def on_control_snapshot(receiver,git,cfg,queue,control_commit,*,readonly_runner,clock=utc_now):
    """Call once from original run's already-fetched control snapshot, while
    original receiver lock is held. Optional state_request is a FIXED typed
    business operation, not a custody member or another control queue.

    readonly_runner(doc) is the already-qualified installed child interface;
    never obtained from request/Git payload. It must enforce the original OS
    readonly boundary and return the pinned consumer's response. Missing actual
    binding fails closed; this constructor does not fabricate qualification.
    """
    if 'state_request' not in queue:return {'status':'NOT_REQUESTED'}
    v.require(receiver.REPO_ID==REPO_ID and receiver.FEEDBACK==FEEDBACK and receiver.REMOTE==REMOTE,'ORIGINAL_FEEDBACK_BACKEND')
    v.require(type(cfg) is dict and cfg.get('enabled') is True and cfg.get('production_execution') is False,'ORIGINAL_RECEIVER_SCOPE')
    v.require(queue.get('schema')=='quant-fabric/github-delivery-queue/1' and type(queue.get('requests')) is list and
              len(queue['requests'])<=8,'ORIGINAL_CONTROL_QUEUE')
    receiver.pin(control_commit,40);receiver.branch(cfg['request_branch'])
    control_raw=git.blob(control_commit,cfg['request_path'])
    v.require(receiver.parse(control_raw)==queue,'STATE_CONTROL_SNAPSHOT_MISMATCH')
    doc=queue['state_request'];identity=consumer.validate_query(doc,clock())
    if not callable(readonly_runner):return {'status':'HELD','reason':'QUALIFIED_READONLY_RUNNER_NOT_CONNECTED','business_identity':identity}
    state=Path(cfg['state_dir'])/'readonly-status'
    receiver.no_links(state);state.mkdir(parents=True,exist_ok=True,mode=0o700)
    bind_key=hashlib.sha256(doc['request']['request_id'].encode()).hexdigest()
    binding=state/'bindings'/(bind_key+'.json')
    if binding.exists():v.require(receiver.parse(receiver.read_file(binding,4096))=={'business_identity':identity},'STATE_REQUEST_IDENTITY_CONFLICT')
    else:receiver.atomic(binding,v.encoded({'business_identity':identity}))
    tip=receiver.feedback_tip(git);witness=immutable_witness(receiver,git,tip,identity)
    pending=state/'pending'/(identity+'.json')
    if witness is not None:
        origin,raw=witness;envelope=receiver.parse(raw)
        response=bound_envelope(receiver,git,cfg,doc,envelope,control_commit,clock())
        if pending.exists():v.require(receiver.read_file(pending,65536)==raw,'STATE_PENDING_REMOTE_CONFLICT')
        else:receiver.atomic(pending,raw)
        receiver.atomic(state/'published'/(identity+'.json'),v.encoded({'feedback_commit':origin}))
        return {'status':'ALREADY_RETURNED','business_identity':identity,'feedback_commit':origin,
                'collected_at':response['collected_at'],'no_resnapshot':True}
    if pending.exists():envelope=receiver.parse(receiver.read_file(pending,65536))
    else:
        response=readonly_runner(doc);consumer.validate_response(doc,response,clock())
        envelope={'schema':'quant-fabric/hub-runtime-state-return/1','repository_id':REPO_ID,
            'business_identity':identity,'control_source':{'branch':cfg['request_branch'],'commit':control_commit,
            'path':cfg['request_path'],'request_field_sha256':v.digest(doc),
            'control_blob_sha256':hashlib.sha256(control_raw).hexdigest()},'response':response,
            'response_sha256':v.digest(response),'feedback_prepared_at':clock(),
            'authority':'READ_ONLY_STATE_NOT_CUSTODY_OR_GOVERNANCE_ACCEPTANCE'}
        # Freeze before any remote mutation; unknown push cannot cause a new
        # snapshot, invent later collection time or masquerade as new execution.
        receiver.atomic(pending,v.encoded(envelope))
    response=bound_envelope(receiver,git,cfg,doc,envelope,control_commit,clock())
    commit=publish(receiver,git,envelope,state,identity)
    return {'status':'STATE_RETURNED','business_identity':identity,'feedback_commit':commit,
            'control_source_commit':control_commit,'request_branch':cfg['request_branch'],
            'collected_at':response['collected_at'],'read_status':response['status'],
            'custody_acceptance_or_claim':False,'model_or_provider_or_worker_calls':0}
