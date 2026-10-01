"""Mock-only successor fields; actual-wire behavior is tested separately."""
import hashlib
import json

def complete(proof, prompt_tokens, output_tokens):
    policy = {'contract':'qf_structured_completion_v130','reasoning_effort':'none','response_format':'json_object','thinking':'disabled'}
    return {**proof, 'completion_policy':policy,
            'completion_policy_sha256':hashlib.sha256(json.dumps(policy,separators=(',',':')).encode()).hexdigest(),
            'request_reasoning_effort':'none','adapter_reasoning_effort':'off','wire_requests':1,'wire_effort_fields':1,'selected_model':'deepseek-flash',
            'wire_policy':{'model':'deepseek-flash','max_tokens':8192,'thinking':'disabled','reasoning_effort':'none','response_format':'json_object'},
            'finish_kind':'stop','turn_end_kind':'completed','structured_output_valid':True,
            'usage':{'inputTokens':prompt_tokens,'outputTokens':output_tokens,
                     'cacheReadTokens':0,'reasoningTokens':0,'totalTokens':prompt_tokens+output_tokens}}
