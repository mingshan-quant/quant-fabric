"""Single optional call inside ORIGINAL receiver poll/lock; no new scheduler."""
import runtime_visibility as v
import reader_process
import state_feedback
from readonly_sources import utc_now

def service_observation(receiver,clock=utc_now):
    states={}
    for unit in v.SERVICES:
        try:
            code,raw=receiver.bounded_process(['/usr/bin/systemctl','is-active',unit],
                {'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},2,128)
            label=raw.decode().strip()
            states[unit]=label if label in ('active','inactive','failed','activating','deactivating') else 'UNKNOWN'
        except Exception:states[unit]='UNKNOWN'
    now=clock()
    return v.observation(states,source_version='original_is_active_adapter_r3',source_hash=v.digest(states),
        source_hash_kind='OBSERVATION',observed_at=now,collected_at=now,event_at=now)

def handle(receiver,git,cfg,queue,control_commit,clock=utc_now):
    if 'state_request' not in queue:return {'status':'NOT_REQUESTED'}
    binding=cfg.get('readonly_state')
    if binding is None:return {'status':'HELD','reason':'READONLY_STATE_BINDING_NOT_INSTALLED'}
    try:
        # Validate target/operation first; malformed requests cannot cause probes.
        state_feedback.consumer.validate_query(queue['state_request'],clock())
        reader_process.source_binding(binding)
        def read(doc):
            pre={'services':service_observation(receiver,clock)}
            return reader_process.run(binding,doc,bounded_runner=receiver.bounded_process,preobservations=pre,clock=clock)
        return state_feedback.on_control_snapshot(receiver,git,cfg,queue,control_commit,readonly_runner=read,clock=clock)
    except Exception as exc:
        # No retry/resnapshot here. UNKNOWN includes push/transport outcome, never
        # claim, engine execution, acceptance or automatically successful delivery.
        return {'status':'FAILED_CLOSED_OR_UNKNOWN','reason':v.code(str(exc)) if isinstance(exc,ValueError) else 'STATE_IO_OR_TRANSPORT_UNKNOWN',
                'error_class':type(exc).__name__,'production_source_writes':0,'model_or_provider_or_worker_calls':0}
