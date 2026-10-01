"""Mock-only successor fields; actual-wire behavior is tested separately."""
import hashlib
import json

def complete(proof, prompt_tokens, output_tokens):
    policy = {'contract':'qf_structured_completion_v129','reasoning_effort':'low','response_format':'json_object'}
    return {**proof, 'completion_policy':policy,
            'completion_policy_sha256':hashlib.sha256(json.dumps(policy,separators=(',',':')).encode()).hexdigest(),
            'request_reasoning_effort':'low','wire_requests':1,'selected_model':'deepseek-flash',
            'wire_policy':{'model':'deepseek-flash','max_tokens':8192,'thinking':'enabled','reasoning_effort':'low','response_format':'json_object'},
            'finish_kind':'stop','turn_end_kind':'completed','structured_output_valid':True,
            'usage':{'inputTokens':prompt_tokens,'outputTokens':output_tokens,
                     'cacheReadTokens':0,'reasoningTokens':0,'totalTokens':prompt_tokens+output_tokens}}
