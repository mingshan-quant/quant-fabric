"""Sealed actual producer for ONE original Worker-mediated maintenance realm.

This source does not declare all external D writers absent. Current accepted
claim authority, occupied canonical promises, actual declared execution-family
actors and the four original callback/C windows are produced here. Old storage
is UNKNOWN and must be covered conservatively by actual all11/day accounting.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import sys
from types import CodeType,FunctionType

import qf_d_finite_effect_protocol_v2 as p
import qf_d_finite_effect_worker_v2 as producer
import qf_d_finite_effect_actor_window_v3 as actor
import qf_d_positive_control_stage_actual186_v4 as original

SCHEMA='original_D_finite_mediated_effect_cut_v2'
SEAL=object()
MAX_READS=64
AUTHORITY_REALM='ORIGINAL_CURRENT_WORKER_MEDIATED_FT_PARENT_CALLBACKS'
HUB_SOURCE_PINS={'qf_d_finite_effect_protocol_v2': '92f845f599c3ac79d8984f413bd5e34c6748a4fee4fbcf8fd1b27fcb2a7d41c5', 'qf_d_finite_effect_hub_v2': '13ee303920ceb6c560345da42fa91e643c5939c634503f26c9c0e6f573ad1217', 'qf_d_finite_effect_mediated_hub_v2': '5fa4cf077f8d2e169c760f0e1019b804e9b5b4fddb6a333925340a3f7912c9d8'}
CODES=frozenset(('ACTUAL_CURRENT_WINDOW','CURRENT_MEDIATED_SOURCE_UNPROVEN',
    'CURRENT_MEDIATED_SOURCE_CHANGED','OTHER_FAMILY_ACTOR_UNPROVEN','CURRENT_MEDIATED_BINDING',
    'CURRENT_REGISTERED_COMPONENT_CHANGED','CURRENT_MEDIATED_QUERY_BOUND',
    'CURRENT_MEDIATED_RESPONSE_BOUND','CUT_BODY_CHANGED','CUT_CLOSED','CUT_INPUT_CHANGED',
    'QUERY_SOURCE_PROFILE_UNFIXED'))


def need(ok,code):
    if not ok:raise ValueError('D_mediated:'+code)


def source():
    own=sys.modules[__name__];raw,_=producer.original.read(Path(__file__).absolute(),131072)
    compiled=compile(raw,str(Path(__file__).absolute()),'exec',dont_inherit=True)
    def member(code,name):
        values=[c for c in code.co_consts if type(c) is CodeType and c.co_name==name]
        need(len(values)==1,'CUT_BODY_CHANGED');return values[0]
    for name in ('need','source','bounded_reply_failure'):
        fn=vars(own)[name]
        need(type(fn) is FunctionType and fn.__globals__ is vars(own)
            and fn.__code__==member(compiled,name),'CUT_BODY_CHANGED')
    proof_class=member(compiled,'ReplyFailure')
    fn=vars(ReplyFailure)['__init__']
    need(type(fn) is FunctionType and fn.__globals__ is vars(own)
        and fn.__code__==member(proof_class,'__init__'),'CUT_BODY_CHANGED')
    klass=member(compiled,'Cut')
    for name in ('__init__','check','clock','close','__enter__','__exit__'):
        fn=vars(Cut)[name]
        need(type(fn) is FunctionType and fn.__globals__ is vars(own)
            and fn.__code__==member(klass,name),'CUT_BODY_CHANGED')
    return hashlib.sha256(raw).hexdigest()


class ReplyFailure:
    """Only a bounded scalar projection of the existing reply; no request retained."""
    def __init__(self, error, guard, reply, receiver):
        self.seal = SEAL; self.error = error
        r = reply if type(reply) is dict else {}
        sources = r.get('producer_sources_sha256')
        sources = sources if type(sources) is dict else {}
        current = r.get('current'); current = current if type(current) is dict else {}
        hub_codes = frozenset(('UNMAPPED', 'MEDIATED_VIEW_BOUND', 'MEDIATED_STATE_BOUND', 'CURRENT_ACTIVE_ROW_UNPROVEN',
            'OTHER_CURRENT_CLAIM_UNPROVEN', 'REGISTERED_CURRENT_EFFECT_UNPROVEN',
            'CURRENT_CANONICAL_FENCE_CHANGED', 'CURRENT_MEDIATED_PROJECTION_PENDING', 'MEDIATED_LOADED_SOURCE_CHANGED'))
        status = r.get('status'); stage = r.get('stage'); code = r.get('predicate')
        count = current.get('current_executable_claim_count')
        complete = current.get('current_claim_source_complete')
        self.value = {
            'schema': 'bounded_existing_mediated_reply_failure_v1', 'guard': guard,
            'reply_object': type(reply) is dict,
            'status': status if type(status) is str and status in ('CURRENT_MEDIATED_SOURCE_ONLY', 'UNKNOWN_NO_WRITE_NO_RETRY') else 'UNKNOWN',
            'stage': stage if type(stage) is str and stage in ('SOURCE', 'CURRENT_ORIGINAL_VIEW', 'ACCEPTED_CANONICAL_CLAIM') else 'UNKNOWN',
            'predicate': code if type(code) is str and code in (p.CODES | hub_codes) else 'UNKNOWN',
            'schema_matches': r.get('schema') == 'original_D_current_mediated_commitments_v2',
            'canonical_write_false': r.get('canonical_write') is False,
            'full_external_pending_coverage_false': r.get('full_external_pending_coverage') is False,
            'historical_charge_released_false': r.get('historical_charge_released') is False,
            'producer_source_keys_exact': set(sources) == set(HUB_SOURCE_PINS),
            'protocol_pin_matches': sources.get('qf_d_finite_effect_protocol_v2') == HUB_SOURCE_PINS['qf_d_finite_effect_protocol_v2'],
            'hub_pin_matches': sources.get('qf_d_finite_effect_hub_v2') == HUB_SOURCE_PINS['qf_d_finite_effect_hub_v2'],
            'mediated_hub_pin_matches': sources.get('qf_d_finite_effect_mediated_hub_v2') == HUB_SOURCE_PINS['qf_d_finite_effect_mediated_hub_v2'],
            'receiver_pin_matches': r.get('receiver_source_sha256') == receiver,
            'current_claim_source_complete': complete if type(complete) is bool else None,
            'current_executable_claim_count': count if type(count) is int and 0 <= count <= 1024 else None}


def bounded_reply_failure(error):
    source()
    proof = getattr(error, '_d_existing_mediated_reply_failure_v1', None)
    if not (type(proof) is ReplyFailure and proof.seal is SEAL and proof.error is error):
        return None
    value = proof.value
    flags = ('reply_object', 'schema_matches', 'canonical_write_false',
        'full_external_pending_coverage_false', 'historical_charge_released_false',
        'producer_source_keys_exact', 'protocol_pin_matches', 'hub_pin_matches',
        'mediated_hub_pin_matches', 'receiver_pin_matches')
    fields = {'schema', 'guard', 'status', 'stage', 'predicate',
        'current_claim_source_complete', 'current_executable_claim_count'} | set(flags)
    if not (type(value) is dict and set(value) == fields
            and value['schema'] == 'bounded_existing_mediated_reply_failure_v1'
            and type(value['guard']) is str and value['guard'] in ('REPLY_SOURCE_CONTRACT', 'CURRENT_CLAIM_CONTRACT')
            and type(value['status']) is str and value['status'] in ('CURRENT_MEDIATED_SOURCE_ONLY', 'UNKNOWN_NO_WRITE_NO_RETRY', 'UNKNOWN')
            and type(value['stage']) is str and value['stage'] in ('SOURCE', 'CURRENT_ORIGINAL_VIEW', 'ACCEPTED_CANONICAL_CLAIM', 'UNKNOWN')
            and all(type(value[k]) is bool for k in flags)
            and (value['current_claim_source_complete'] is None or type(value['current_claim_source_complete']) is bool)
            and (value['current_executable_claim_count'] is None or type(value['current_executable_claim_count']) is int and 0 <= value['current_executable_claim_count'] <= 1024)):
        return None
    code = value['predicate']
    allowed = p.CODES | frozenset(('UNKNOWN', 'UNMAPPED', 'MEDIATED_VIEW_BOUND', 'MEDIATED_STATE_BOUND', 'CURRENT_ACTIVE_ROW_UNPROVEN',
        'OTHER_CURRENT_CLAIM_UNPROVEN', 'REGISTERED_CURRENT_EFFECT_UNPROVEN',
        'CURRENT_CANONICAL_FENCE_CHANGED', 'CURRENT_MEDIATED_PROJECTION_PENDING', 'MEDIATED_LOADED_SOURCE_CHANGED'))
    if type(code) is not str or code not in allowed:
        return None
    return dict(value)


class Cut:
    def __init__(self,window,host):
        need(type(window) is producer.Window and window.seal is producer.SEAL
            and window.reply is not None and window.cut is not None
            and window.reply['record']['effect_kind']==p.BOOTSTRAP_MODE,'ACTUAL_CURRENT_WINDOW')
        need(type(host) is original.origin.HostProcessChain and host.held,'ACTUAL_CURRENT_WINDOW')
        need(len(HUB_SOURCE_PINS)==3 and all(p.sha(v) for v in HUB_SOURCE_PINS.values()),
             'QUERY_SOURCE_PROFILE_UNFIXED')
        self.seal=SEAL;self.window=window;self.host=host;self.closed=False
        self.started=datetime.now(timezone.utc);self.own_sha=source()
        self.identity=deepcopy(window.identity);self.task=deepcopy(window.task)
        self.reads=0;self.first_error=None;self.actor=None;self.latest=None;self.reply_at=None;self.cleanup_complete=False
        try:
            # Produce Host script/task/config qualification, rather than
            # treating a process-chain shape as source/writer authority.
            plan,host_sha=original.package(window.worker,window.task)
            proof=original.origin.host_metadata(window.worker,host)
            original.origin.verify_host(proof,str(window.worker.config_path),host_sha)
            window.check()
            self.actor=actor.ActorWindow.__new__(actor.ActorWindow)
            actor.ActorWindow.__init__(self.actor,window,host)
            self.check(window.worker,window.task,window.owner,window.claim_window,window.C_window,host)
        except BaseException as error:
            self.first_error=error
            self.close()
            raise

    def clock(self):
        self.window.clock()
        if self.actor is not None:self.actor.bound()
        if self.latest is not None:
            now=datetime.now(timezone.utc)
            need(self.reply_at is not None and 0<=(now-self.reply_at).total_seconds()<=12,
                 'CURRENT_MEDIATED_RESPONSE_BOUND')
            need(self.started<=now<p.instant(self.latest['window_end'])
                and now<p.instant(self.latest['lease_expires_at']),'CURRENT_MEDIATED_QUERY_BOUND')

    def check(self,worker,task,owner,claim_window,C_window,host):
        if self.first_error is not None:raise self.first_error
        try:
            need(not self.closed and self.seal is SEAL,'CUT_CLOSED')
            w=self.window
            need(worker is w.worker and task==self.task==w.task and owner is w.owner
                and claim_window is w.claim_window and C_window is w.C_window and host is self.host
                and w.identity==self.identity,'CUT_INPUT_CHANGED')
            w.check();self.host.recheck()
            observed=self.actor.observation()
            need(observed['no_other_declared_family_actor_observed'] is True
                and observed['unproven_actor_count']==0,'OTHER_FAMILY_ACTOR_UNPROVEN')
            need(self.reads<MAX_READS,'CURRENT_MEDIATED_QUERY_BOUND')
            request=w.request();self.reads+=1;w.clock()
            reply=worker.client.post('/api/task/D-finite-effect-current-mediated-cut',request)
            try:
                need(type(reply) is dict and reply.get('schema')=='original_D_current_mediated_commitments_v2'
                    and reply.get('status')=='CURRENT_MEDIATED_SOURCE_ONLY'
                    and reply.get('canonical_write') is False
                    and reply.get('full_external_pending_coverage') is False
                    and reply.get('historical_charge_released') is False
                    and reply.get('producer_sources_sha256')==HUB_SOURCE_PINS
                    and reply.get('receiver_source_sha256')==w.reply['receiver_source_sha256'],
                    'CURRENT_MEDIATED_SOURCE_UNPROVEN')
            except ValueError as error:
                try:
                    if type(error) is ValueError and error.args == ('D_mediated:CURRENT_MEDIATED_SOURCE_UNPROVEN',):
                        setattr(error, '_d_existing_mediated_reply_failure_v1',
                            ReplyFailure(error, 'REPLY_SOURCE_CONTRACT', reply, w.reply['receiver_source_sha256']))
                except BaseException:
                    pass
                raise
            need(reply.get('binding')==p.binding(request)
                and reply.get('registered_effect')==w.reply['record'],'CURRENT_MEDIATED_BINDING')
            current=reply.get('current')
            try:
                need(type(current) is dict and current.get('current_claim_source_complete') is True
                    and current.get('current_executable_claim_count')==1,
                    'CURRENT_MEDIATED_SOURCE_UNPROVEN')
            except ValueError as error:
                try:
                    if type(error) is ValueError and error.args == ('D_mediated:CURRENT_MEDIATED_SOURCE_UNPROVEN',):
                        setattr(error, '_d_existing_mediated_reply_failure_v1',
                            ReplyFailure(error, 'CURRENT_CLAIM_CONTRACT', reply, w.reply['receiver_source_sha256']))
                except BaseException:
                    pass
                raise
            component=reply.get('registered_component')
            need(type(component) is dict and component.get('registered_records_complete') is True
                and component.get('excluding_effect_id')==w.reply['record']['effect_id']
                and all(type(component.get(k)) is int and component[k]>=0 for k in
                    ('registered_project_growth_bytes','registered_shared_volume_peak_bytes')),
                'CURRENT_REGISTERED_COMPONENT_CHANGED')
            need(p.digest(component)==p.digest(w.cut),'CURRENT_REGISTERED_COMPONENT_CHANGED')
            now=datetime.now(timezone.utc);at=p.instant(reply['observed_at'])
            need(0<=(now-at).total_seconds()<=12,'CURRENT_MEDIATED_RESPONSE_BOUND')
            self.reply_at=at
            end=min(p.instant(reply['lease_expires_at']),p.instant(w.task['lease_expires_at']),
                    w.started+timedelta(seconds=p.WINDOW_SECONDS))
            value=dict(schema=SCHEMA,scope_sha256=owner.scope_hash,volume_id=C_window.D_volume,
                project_id=owner.scope['project_id'],node_id=worker.node_id,
                worker_generation=worker._runtime_instance_id,runtime_source_sha256=worker._runtime_source_hash,
                task_id=task['task_id'],claim_id=task['claim_id'],started_at=self.started.isoformat(),
                observed_at=now.isoformat(),window_end=end.isoformat(),lease_expires_at=reply['lease_expires_at'],
                pending=dict(persistent_growth_bytes=component['registered_project_growth_bytes'],
                             peak_bytes=component['registered_shared_volume_peak_bytes']),
                registered_component_sha256=p.digest(component),source_identity_sha256=self.own_sha,
                authority_realm=AUTHORITY_REALM,full_external_pending_coverage=False,
                legacy_storage_obligations='UNKNOWN_RETAINED',historical_charge_released=False,
                execution_eligible=False,new_grant=False)
            p.encoded(value)
            # Recheck the native/source/custody interval after the real API read.
            self.actor.check();w.check();self.host.recheck()
            need(source()==self.own_sha,'CURRENT_MEDIATED_SOURCE_CHANGED')
            self.latest=value;self.clock()
            return deepcopy(value)
        except BaseException as error:
            if self.first_error is None:self.first_error=error
            raise self.first_error

    def close(self):
        if self.closed:return
        first=self.first_error
        try:
            if self.actor is not None:self.actor.close()
        except BaseException as error:
            if first is None:first=error
        self.closed=True
        self.cleanup_complete=(self.actor is None or
            (type(self.actor) is actor.ActorWindow and getattr(self.actor,'closed',None) is True
             and getattr(self.actor,'cleanup_complete',None) is True
             and getattr(self.actor,'handles',None)=={}))
        if first is not None:raise first
        self.clock()

    def __enter__(self):return self

    def __exit__(self,kind,value,tb):
        if value is not None and self.first_error is None:self.first_error=value
        try:self.close()
        except BaseException:
            if value is None:raise
        return False
