"""Current-object-only policy for source-pinned Hermes f97608f.

Hermes _api_max_retries is TOTAL attempts:1, not0. OpenAI SDK max_retries=0.
No approval/configuration, credential, resource, database or machine mutation.
"""
import hashlib
import math
import os
from pathlib import Path

PINS = {
    'agent/turn_api_call.py':'a2b2c0232b1d37d5ebfefff2d06ce1bd3b69cfe93ab3a8c9f382d62f2a6deb8b',
    'run_agent.py':'244da863d3c21591a3b5326dc14c2962d4e31131dda52df628502cd9fcbfea33',
    'agent/agent_init.py':'ce93f1d5acd4727d0005b46d7054d8892a55c820be40ebc7f594695f576b4d81',
    'agent/agent_runtime_helpers.py':'b6454ff58e70702a45cd50e67f1ccc542d134c8cf4fa74d65dec9463c3c029f6',
    'agent/client_lifecycle.py':'0eb16cba17558274183ac3c47c67583baa1cd495842f96d20c671446725e0ece',
    'agent/conversation_loop.py':'c93ee86e1da583abc7cc57417380cd71241ae028c04a4cb8456580b52ffbf3d8',
    'agent/turn_recovery_autorecover.py':'24704820e3feec9cfafbba4c9c8aefeb52213d30bbdc49a182e4b79cef12f74c',
    'agent/chat_completion_helpers.py':'5231a0e674806db6ad7be60e2d40a19a4157f7d2baa238aaa9af66f61e0eea4c',
    'hermes_cli/timeouts.py':'5181b1dad8c0fdf670da01365f9a5dff4692665e5564177bf66fb956a59d559e'}

TIMEOUT_CEILING = 420
TIMEOUT_ENV = ('HERMES_API_TIMEOUT', 'HERMES_STREAM_READ_TIMEOUT')
TIMEOUT_KEYS = ('connect', 'read', 'write', 'pool')


def timeout_profile(config):
    """Validate only the two source-supported non-secret DeepSeek settings.

    Both explicit fields must be finite/positive/<=420, even when a smaller
    model setting masks a bad provider setting. Do not edit the config/cache.
    Null and missing are the SDK's unset semantics; numeric strings are supported.
    """
    need(isinstance(config, dict), 'timeout_config_shape')
    providers=config.get('providers', {})
    need(isinstance(providers, dict), 'timeout_providers_shape')
    provider=providers.get('deepseek', {})
    need(isinstance(provider, dict), 'timeout_provider_shape')
    models=provider.get('models', {})
    need(isinstance(models, dict), 'timeout_models_shape')
    model=models.get('deepseek-flash', {})
    need(isinstance(model, dict), 'timeout_model_shape')
    values=[]
    for raw in (provider.get('request_timeout_seconds'),model.get('timeout_seconds')):
        if raw is None:
            values.append(None);continue
        need(type(raw) in (int,float,str), 'timeout_config_value')
        try:value=float(raw)
        except (TypeError,ValueError,OverflowError):
            raise ValueError('sdk_once_policy:timeout_config_value') from None
        need(math.isfinite(value) and 0<value<=TIMEOUT_CEILING, 'timeout_config_bound')
        values.append(value)
    return tuple(values)


class RequestTimeoutBinding:
    """One runner-process binding; no disk config write or SDK helper monkeypatch.

    Set source-supported environment AFTER dotenv and BEFORE AIAgent construction.
    Keep it narrowed for this process; do not restore unsafe defaults while SDK
    teardown threads may still exist. This is not a server-cancel or billing cap.
    """
    def __init__(self, config_reader, *, ceiling=TIMEOUT_CEILING):
        need(callable(config_reader), 'timeout_config_reader')
        need(type(ceiling) is int and 0<ceiling<=TIMEOUT_CEILING,'timeout_stage_ceiling')
        self.ceiling=ceiling
        self.reader=config_reader
        self.profile=timeout_profile(config_reader())
        need(all(v is None or v<=ceiling for v in self.profile),'timeout_stage_config_conflict')
        provider,model=self.profile
        self.bound=model if model is not None else provider if provider is not None else ceiling
        # Validate before changing process environment. No retry/session/send.
        for key in TIMEOUT_ENV:os.environ[key]=str(ceiling)

    def check_sources_of_timeout(self):
        need(timeout_profile(self.reader())==self.profile, 'timeout_config_drift')
        need(all(os.environ.get(k)==str(self.ceiling) for k in TIMEOUT_ENV),
             'timeout_environment_drift')
        return True

    def narrow_client(self, agent):
        import httpx
        self.check_sources_of_timeout()
        current=getattr(agent.client,'timeout',None)
        need(isinstance(current,httpx.Timeout) or type(current) in (int,float), 'timeout_client_shape')
        if type(current) in (int,float):
            need(math.isfinite(current) and current>0, 'timeout_client_value')
        values={}
        for key in TIMEOUT_KEYS:
            value=current if type(current) in (int,float) else getattr(current,key)
            if value is None:value=self.bound
            need(type(value) in (int,float) and math.isfinite(value) and value>0,
                 'timeout_client_value')
            values[key]=min(value,self.bound)
        narrowed=httpx.Timeout(**values)
        agent.client.timeout=narrowed
        agent._client_kwargs['timeout']=narrowed
        return self.validate(agent)

    def validate(self, agent):
        import httpx
        self.check_sources_of_timeout()
        for value in (getattr(agent.client,'timeout',None),agent._client_kwargs.get('timeout')):
            need(isinstance(value,httpx.Timeout) or type(value) in (int,float), 'timeout_rebuild_shape')
            dimensions=[value]*4 if type(value) in (int,float) else [getattr(value,k) for k in TIMEOUT_KEYS]
            need(all(type(v) in (int,float) and math.isfinite(v) and 0<v<=self.bound
                     for v in dimensions), 'timeout_client_drift')
        return {'socket_timeout_ceiling_seconds':self.ceiling,
                'effective_config_bound_seconds':self.bound,
                'scope':'THIS_RUNNER_PROCESS_ONLY', 'production_config_modified':False,
                'server_cancellation_or_cost_proof':False}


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


def apply_nonstream(agent):
    """Fixed0.21.5 _should_stream reads this supported per-session field.

    Do not touch display config, replace dispatcher or silently fallback.
    The final physical wire independently rejects streaming and drift.
    """
    need(type(getattr(agent,'_disable_streaming',None)) is bool,'nonstream_native_shape')
    agent._disable_streaming=True
    return validate_nonstream(agent)


def validate_nonstream(agent):
    need(getattr(agent,'_disable_streaming',None) is True,'nonstream_session_drift')
    return {'request_mode':'NONSTREAM','production_config_modified':False,
            'provider_terminal_or_billing_proof':False}
