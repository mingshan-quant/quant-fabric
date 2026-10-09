"""Current-object-only policy for source-pinned Hermes f97608f.

Hermes _api_max_retries is TOTAL attempts:1, not0. OpenAI SDK max_retries=0.
No approval/configuration, credential, resource, database or machine mutation.
"""
import hashlib
from pathlib import Path

PINS = {
    'run_agent.py':'244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33',
    'agent/agent_init.py':'ce93f1d5acd4727d0005b46d7054d8892a55c820be40ebc7f594695f576b4d81',
    'agent/agent_runtime_helpers.py':'b6454ff58e70702a45cd50e67f1ccc542d134c8cf4fa74d65dec9463c3c029f6',
    'agent/client_lifecycle.py':'0eb16cba17558274183ac3c47c67583baa1cd495842f96d20c671446725e0ece',
    'agent/conversation_loop.py':'c93ee86e1da583abc7cc57417380cd71241ae028c04a4cb8456580b52ffbf3d8',
    'agent/turn_recovery_autorecover.py':'24704820e3feec9cfafbba4c9c8aefeb52213d30bbdc49a182e4b79cef12f74c'}


def need(value, why):
    if not value: raise ValueError('sdk_once_policy:' + why)


def sources(installation):
    root=Path(installation)
    need(root.is_absolute() and root.resolve()==root, 'actual_installation')
    for relative,digest in PINS.items():
        path=root/relative
        need(path.resolve()==path and not path.is_symlink(), 'source_path')
        need(hashlib.sha256(path.read_bytes()).hexdigest()==digest, 'source_pin:'+relative)
    return True


def apply(agent):
    """Use only after actual installation pins and Main native source qualification.

    This does not create a new SDK client or send anything; if initialized source
    shape/client retry policy differs it fails before changing object controls.
    Physical send guard remains separately required for summary/auxiliary paths.
    """
    need(all(hasattr(agent,k) for k in ('_api_max_retries','_auto_recovery_cycles',
        '_fallback_chain','_fallback_model','_credential_pool','_client_kwargs','client','tools')),
        'native_shape')
    need(not agent.tools, 'tools')
    need(agent._credential_pool is None, 'credential_rotation_enabled')
    need(agent.client is not None and type(getattr(agent.client,'max_retries',None)) is int and
        agent.client.max_retries==0, 'sdk_retry_zero')
    need(isinstance(agent._client_kwargs,dict) and agent._client_kwargs.get('max_retries',0)==0,
        'rebuild_retry_zero')
    # These exact fields are read by the fixed loop/recovery source. This is a
    # per-invocation narrowing, not a live configuration or grant edit.
    agent._api_max_retries=1
    agent._auto_recovery_cycles=0
    agent._fallback_chain=[]
    agent._fallback_model=None
    return validate(agent)


def validate(agent):
    need(type(agent._api_max_retries) is int and agent._api_max_retries==1,
        'one_attempt_is_zero_retries')
    need(type(agent._auto_recovery_cycles) is int and agent._auto_recovery_cycles==0,
        'auto_recovery')
    need(agent._fallback_chain==[] and agent._fallback_model is None and
        agent._credential_pool is None and not agent.tools, 'fallback_rotation_tools')
    need(type(agent.client.max_retries) is int and agent.client.max_retries==0 and
        agent._client_kwargs.get('max_retries',0)==0, 'sdk_retry_drift')
    return {'hermes_total_attempts':1,'hermes_retries':0,'openai_sdk_retries':0,
        'auto_recovery_cycles':0,'fallback_count':0,'provider_calls':0,
        'native_runtime_qualification':'NOT_RUN','provider_send_permitted':False}
