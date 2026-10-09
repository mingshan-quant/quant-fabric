"""Fixed read-only diagnosis. No imports of SDK, configuration loaders, or model calls."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

S = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009')
STAGE = S / 'cost-parent-review-r7'
SDK = Path('/opt/quant-fabric/06_services/hermes/hermes-agent')
sha = lambda b: hashlib.sha256(b).hexdigest()


def read(path, limit):
    assert path.resolve() == path and path.is_file() and not path.is_symlink()
    with path.open('rb') as stream: raw = stream.read(limit + 1)
    assert len(raw) <= limit
    return raw


def safe_line(text):
    if re.search(r'(?i)(api.?key|secret|password|bearer|token\s*[=:]|BEGIN .*KEY|sk-[A-Za-z0-9])', text):
        return '[REDACTED_SECRET_LIKE_LINE]'
    return text[:350]


def main():
    wr = read(STAGE / 'execution-wire.raw.json', 1048576)
    assert sha(wr) == '5453ce5761d1fe2aa8355bf580d37ebfd30d72e0c692109a4c67ccfeeeeb2640'
    wire = json.loads(wr)
    nr = read(STAGE / 'execution-native-result.private.json', 1048576)
    assert sha(nr) == 'a4d40848089b5f304ca445331ed7226d36ea6dd0e0454ce55f67c70adda631fa'
    native = json.loads(nr)
    final = native['final_response']
    request = read(S / 'cost-parent-review-r7.request.md', 614400)
    assert sha(request) == 'c8f81e8cca6cc334604c790be0f24551c0ec8c0d24915472fa82c2db19409a36'
    messages = []
    for message in wire['messages']:
        content = message['content']
        matches = []
        if message['role'] == 'system':
            for no, line in enumerate(content.splitlines(), 1):
                if re.search(r'(?i)tool|execute|must|code|json|review|verify|inspect|soul|agent|instruction', line):
                    matches.append({'line': no, 'text': safe_line(line)})
            matches = matches[:65]
        messages.append({'role': message['role'], 'bytes': len(content.encode()), 'sha256': sha(content.encode()),
            'mentions_execute_code': 'execute_code' in content, 'mentions_DSML': 'DSML' in content,
            'contains_exact_request_prefix': content.startswith(request.decode()),
            'system_behavior_lines_only': matches})
    names = ['run_agent.py', 'agent/agent_init.py', 'agent/system_prompt.py', 'agent/prompt_builder.py',
             'agent/chat_completion_helpers.py', 'agent/conversation_loop.py']
    sources = []
    for name in names:
        raw = read(SDK / name, 524288)
        text = raw.decode()
        lines = text.splitlines()
        # Exact installed code slices, not configuration contents or all SDK files.
        hits = [i for i, line in enumerate(lines) if re.search(
            r'ephemeral_system_prompt|system_message:|load_soul_identity|skip_context_files|response_format|'
            r'tool_choice|request_overrides|TOOL_USE_ENFORCEMENT|EXECUTION_GUIDANCE|execute_code|def _identity|'
            r'def _guidance|def build_system_prompt|def run_conversation|def _build_chat_completions_kwargs', line)]
        selected = sorted({j for i in hits[:55] for j in range(max(0, i-2), min(len(lines), i+6))})
        sources.append({'file': name, 'path': str(SDK/name), 'bytes': len(raw), 'sha256': sha(raw),
                        'lines': [{'line': j+1, 'text': lines[j]} for j in selected]})
    try: json.loads(final); json_valid = True
    except ValueError: json_valid = False
    result = {'observed_utc': datetime.now(timezone.utc).isoformat(), 'wire_sha256': sha(wr),
        'wire_bytes': len(wr), 'wire_keys': sorted(wire),
        'wire_controls': {k: wire.get(k) for k in ('model','max_tokens','stream','tool_choice','response_format','thinking','reasoning_effort')},
        'wire_key_presence': {k: k in wire for k in ('tools','tool_choice','response_format','stream','reasoning_effort')},
        'tool_count': len(wire.get('tools') or []), 'messages': messages,
        'final_structure': {'bytes': len(final.encode()), 'sha256': sha(final.encode()), 'json_valid': json_valid,
            'mentions_DSML': 'DSML' in final, 'execute_code_invoke': bool(re.search(r'<invoke\s+name=["\x27]execute_code', final)),
            'native_result_sha256': sha(nr), 'final_text_exported': False},
        'installed_source_slices': sources,
        'sdk_imported': False, 'Provider_calls': 0, 'remote_writes': 0, 'reasoning_read_or_exported': False}
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__': main()
