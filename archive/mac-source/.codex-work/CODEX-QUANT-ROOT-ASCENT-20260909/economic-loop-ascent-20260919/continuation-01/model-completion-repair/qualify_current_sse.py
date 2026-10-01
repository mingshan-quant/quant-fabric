"""Additional replay using official current final-choice-plus-usage SSE layout."""
import json
import subprocess
from build_candidate import HERE, sha, enc, freeze

source=(HERE/'fixture/test_completion.mjs').read_bytes()
old="""   if(mode!=='missing_usage')events.push({choices:[],usage:{prompt_tokens:1854,completion_tokens:out,total_tokens:1854+out,
    prompt_cache_hit_tokens:100,completion_tokens_details:{reasoning_tokens:mode==='length'?8192:0}}});"""
new="""   if(mode!=='missing_usage')events.at(-1).usage={prompt_tokens:1854,completion_tokens:out,total_tokens:1854+out,
    prompt_cache_hit_tokens:100,completion_tokens_details:{reasoning_tokens:mode==='length'?8192:0}};"""
text=source.decode()
if text.count(old)!=1:raise ValueError('exact fixture transformation boundary')
target=HERE/'fixture/test_current_sse.mjs';raw=text.replace(old,new).encode();freeze(target,raw)
p=subprocess.run(['node','--import','./fixture/deny_network.mjs',str(target)],cwd=HERE,capture_output=True,timeout=90)
freeze(HERE/'current-sse.stdout.txt',p.stdout);freeze(HERE/'current-sse.stderr.txt',p.stderr)
if p.returncode:raise RuntimeError(p.stderr.decode()[-3000:])
paths=[line.split(' ',1)[1] for line in p.stderr.decode().splitlines() if line.startswith('RESULT ')]
if len(paths)!=1:raise ValueError('result count')
from pathlib import Path
path=Path(paths[0]);result=json.loads(path.read_bytes())
if result['status']!='PASS' or len(result['results'])!=11:raise ValueError('case count')
proof={'status':'PASS','matrix_cases':11,'additional_unique_logic_cases':0,'paid_model_calls':0,
       'official_reference':'https://api-docs.deepseek.com/api/create-chat-completion/',
       'scope':'usage on final content chunk with finish_reason; offline HTTP stub only',
       'base_fixture_sha256':sha(source),'derived_fixture_sha256':sha(raw),
       'guard_sha256':sha((HERE/'candidate/qf_research_profile_guard.mjs').read_bytes()),
       'result':{'path':str(path.relative_to(HERE)),'sha256':sha(path.read_bytes())}}
freeze(HERE/'current-sse-proof.json',enc(proof)+b'\n')
print(json.dumps(proof))
