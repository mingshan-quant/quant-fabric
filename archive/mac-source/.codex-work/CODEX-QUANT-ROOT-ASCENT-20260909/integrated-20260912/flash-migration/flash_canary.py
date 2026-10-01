"""Two-request, once-only synthetic tool + JSON compatibility canary.

No economic inputs, shell tools, fallback, automatic retry, or approval action.
The integrator must run it with the existing authorized secret scope.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import time

TARGET = 'deepseek-flash'
FIXTURE = 'qf_flash_non_economic_tool_json_v1'


def dump(path, value):
    raw = json.dumps(value, sort_keys=True, indent=2).encode()
    with open(path, 'xb') as stream:
        os.chmod(path, 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return hashlib.sha256(raw).hexdigest()


def metadata(response):
    model = response.model or ''
    if not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,180}', model):
        model = 'UNOBSERVABLE'
    usage = response.usage.model_dump() if response.usage else {}
    return {'requested_model': TARGET, 'returned_model': model,
            'returned_identity_matches': model == TARGET,
            'actual_weights': 'NOT_EXPOSED_BY_API', 'usage': usage,
            'finish_reason': response.choices[0].finish_reason}


def run(client, output):
    # Exclusive creation is the durable no-retry fence, including uncertain calls.
    output.mkdir(mode=0o700, parents=False)
    nonce = hashlib.sha256((FIXTURE + ':' + output.name).encode()).hexdigest()[:20]
    start = time.monotonic()
    request_count = 0
    receipt = {'fixture': FIXTURE, 'economic_evidence': False, 'model_calls_limit': 2,
               'automatic_retry': 0, 'fallback': False, 'requested_model': TARGET,
               'status': 'STARTED', 'responses': []}
    dump(output / 'started.json', receipt)
    messages = [{'role': 'system', 'content': 'Synthetic compatibility test. Use only the echo_nonce tool, then emit json. No external action.'},
                {'role': 'user', 'content': f'Call echo_nonce with nonce {nonce}. Then return json exactly {{"nonce":"{nonce}","sum":5}}.'}]
    tool = {'type': 'function', 'function': {'name': 'echo_nonce', 'description': 'Echo an inert fixture nonce.',
            'parameters': {'type': 'object', 'properties': {'nonce': {'type': 'string'}},
                           'required': ['nonce'], 'additionalProperties': False}}}
    try:
        kwargs = {'model': TARGET, 'messages': messages, 'tools': [tool],
                  'tool_choice': {'type': 'function', 'function': {'name': 'echo_nonce'}},
                  'max_tokens': 512, 'extra_body': {'thinking': {'type': 'disabled'}}}
        dump(output / 'request-1.json', kwargs)
        request_count += 1
        first = client.chat.completions.create(**kwargs)
        receipt['responses'].append(metadata(first))
        message = first.choices[0].message
        calls = message.tool_calls or []
        if len(calls) != 1 or calls[0].function.name != 'echo_nonce':
            raise ValueError('tool shape mismatch')
        if json.loads(calls[0].function.arguments) != {'nonce': nonce}:
            raise ValueError('tool arguments mismatch')
        dump(output / 'tool-result.json', {'nonce': nonce, 'sum': 5})
        messages.append(message.model_dump(exclude_none=True))
        messages.append({'role': 'tool', 'tool_call_id': calls[0].id,
                         'content': json.dumps({'nonce': nonce, 'sum': 5})})
        kwargs = {'model': TARGET, 'messages': messages, 'response_format': {'type': 'json_object'},
                  'max_tokens': 256, 'extra_body': {'thinking': {'type': 'disabled'}}}
        # A request digest binds the synthetic continuation without logging a model-supplied body.
        dump(output / 'request-2.json', {'sha256': hashlib.sha256(json.dumps(kwargs, sort_keys=True).encode()).hexdigest(),
                                       'model': TARGET, 'max_tokens': 256, 'response_format': 'json_object'})
        request_count += 1
        second = client.chat.completions.create(**kwargs)
        receipt['responses'].append(metadata(second))
        content = second.choices[0].message.content or ''
        if second.choices[0].finish_reason != 'stop' or json.loads(content) != {'nonce': nonce, 'sum': 5}:
            raise ValueError('JSON contract mismatch or truncation')
        receipt['validated_output'] = {'nonce': nonce, 'sum': 5}
        receipt['output_sha256'] = hashlib.sha256(content.encode()).hexdigest()
        receipt['status'] = ('PASS_COMPATIBILITY' if all(r['returned_identity_matches'] for r in receipt['responses'])
                             else 'COMPATIBLE_RETURNED_IDENTITY_REQUIRES_RECONCILIATION')
    except Exception as exc:
        receipt['status'] = 'FAILED_OR_UNCERTAIN_NO_RETRY'
        receipt['error_class'] = type(exc).__name__
        receipt['http_status'] = getattr(exc, 'status_code', None)
    receipt['model_requests_attempted'] = request_count
    receipt['elapsed_ms'] = int((time.monotonic() - start) * 1000)
    dump(output / 'receipt.json', receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--execute-authorized-non-economic', action='store_true')
    args = parser.parse_args()
    if not args.execute_authorized_non_economic:
        raise SystemExit('No provider call: explicit integrator execution flag required')
    if args.output.exists():
        raise SystemExit('Attempt already exists; reconcile it, do not repeat')
    key = os.environ.get('DEEPSEEK_API_KEY')
    if not key:
        raise SystemExit('Existing authorized DEEPSEEK_API_KEY scope not present')
    from openai import OpenAI
    import httpx
    with httpx.Client(timeout=45, follow_redirects=False, trust_env=False) as http:
        client = OpenAI(api_key=key, base_url='https://api.deepseek.com',
                        max_retries=0, timeout=45, http_client=http)
        receipt = run(client, args.output)
    print(json.dumps(receipt, indent=2))
    raise SystemExit(0 if receipt['status'] == 'PASS_COMPATIBILITY' else 1)


if __name__ == '__main__':
    main()
