"""Second targeted read: installed pure contract paths and actual final structure."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import re

S=Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009')
SDK=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
sha=lambda raw:hashlib.sha256(raw).hexdigest()


def read(p,n=524288):
    assert p.resolve()==p and p.is_file()
    with p.open('rb') as stream:raw=stream.read(n+1)
    assert len(raw)<=n
    return raw


def main():
    sources=[]
    wanted={
        'agent/system_prompt.py': {'_guidance_parts','_identity_parts','_memory_parts','build_system_prompt_parts'},
        'agent/transports/chat_completions.py': {'_base_kwargs','build_kwargs','_build_kwargs_from_profile','normalize_response'},
        'agent/fast_mode.py': {'effective_request_overrides'},
        'agent/conversation_loop.py': {'_refresh_system_prompt'},
    }
    for name,functions in wanted.items():
        raw=read(SDK/name);text=raw.decode();lines=text.splitlines();pieces=[]
        for node in ast.walk(ast.parse(text)):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in functions:
                assert node.end_lineno-node.lineno<=300
                pieces.append({'function':node.name,'first_line':node.lineno,'last_line':node.end_lineno,
                    'source':'\n'.join(lines[node.lineno-1:node.end_lineno])+'\n'})
        sources.append({'path':str(SDK/name),'file':name,'bytes':len(raw),'sha256':sha(raw),'functions':pieces})
    stage=S/'cost-parent-review-r7'
    nr=read(stage/'execution-native-result.private.json',1048576)
    assert sha(nr)=='a4d40848089b5f304ca445331ed7226d36ea6dd0e0454ce55f67c70adda631fa'
    native=json.loads(nr);final=native['final_response']
    metadata=json.loads(read(stage/'provider-response-metadata.json'))
    raw=read(stage/'provider-response.private')
    assert sha(raw)==metadata['raw_sha256']
    decoder=S/'cost-r7-installed/closure/runtime/decoded_protocol.py'
    assert sha(read(decoder))=='f19f083ba8ab394b0e46c71dbfd9f4164e91c6d1d2ce94bf81c313560cc1e4b8'
    spec=importlib.util.spec_from_file_location('readonly_decoder',decoder)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    body,frame=module.decode(raw,metadata['headers']);provider=json.loads(body)
    message=provider['choices'][0]['message']
    output={'sources':sources,'native_final':{
        'content_equals_provider':final==message.get('content'),
        'content_sha256':sha(final.encode()),'content_bytes':len(final.encode()),
        'provider_message_keys':sorted(message),
        'provider_structured_tool_calls_count':len(message.get('tool_calls') or []),
        'finish_reason':provider['choices'][0]['finish_reason'],
        'tag_names_only':re.findall(r'<([^>\s]{1,50})',final)[:16],
        'invoke_names_only':re.findall(r'name=["\x27]([A-Za-z0-9_]{1,64})["\x27]',final)[:8],
        'SDK_completed':native.get('completed'),'SDK_failed':native.get('failed'),'SDK_api_calls':native.get('api_calls'),
        'decoder_frame_complete':frame['frame_complete'],
        'final_or_reasoning_text_exported':False},
        'Provider_calls':0,'remote_writes':0,'SDK_constructs':0}
    print(json.dumps(output,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
