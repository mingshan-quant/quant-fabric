"""Freeze reviewed, public npm code only; no runtime home or credentials."""
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
M = B.parents[3]
CACHE = M / 'continuation-20260913/worker/test-runtime/node_modules/@deepseek-ai'
names = ['cordis','cordis-plugin-loader','cordis-plugin-include','cordis-plugin-group',
         'dsh-agent','dsh-agent-loop','dsh-llm','dsh-tools','dsh-system-prompt',
         'dsh-app-boot','dsh-headless','dsh-session','dsh-session-persistence-jsonl',
         'dsh-agent-default-model','dsh-settings-file','dsh-llm-deepseek']
packages = []
for name in names:
    root = CACHE / name
    files = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(root.rglob('*')) if p.is_file() and p.suffix in ('.js','.json','.yml')}
    packages.append({'name':'@deepseek-ai/'+name,'files':files})
value = {'schema':'qf_reviewed_public_runtime_pins_v1','packages':packages,
         'basis':'existing cached official npm runtime; exact bytes, not version string',
         'no_credentials':True}
dest = B / 'candidate/qf_research_profile_pins.json'
raw = (json.dumps(value,indent=2,sort_keys=True)+'\n').encode()
if dest.exists():
    assert dest.read_bytes() == raw
else:
    dest.write_bytes(raw)
print(json.dumps({'packages':len(packages),'files':sum(len(x['files']) for x in packages),
                  'sha256':hashlib.sha256(raw).hexdigest()}))
