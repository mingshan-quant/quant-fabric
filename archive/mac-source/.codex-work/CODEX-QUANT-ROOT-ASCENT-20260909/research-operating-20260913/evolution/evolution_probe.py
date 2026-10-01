"""Read-only guarded Hub probes, with local raw evidence custody (unique module name)."""
import hashlib
import json
import sys
from pathlib import Path

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent))
from context import run


def collect(name, code):
    result = run(code, 100)
    target = B / name
    raw = (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode()
    if target.exists():
        assert target.read_bytes() == raw, target
    else:
        target.write_bytes(raw)
    print(json.dumps({"path": str(target), "sha256": hashlib.sha256(raw).hexdigest()}))
    return result


if __name__ == "__main__":
    result = collect("discovery.json", r'''
import datetime,hashlib,json,os,stat,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric'); H=R/'09_configs/hermes'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'references':[]}
paths=[H/'scripts/evolution_sentinel.sh',R/'10_scripts/evolution_sentinel.sh',R/'10_scripts/owner_attention_gate.py']
for p in paths:
 if p.is_file():
  raw=p.read_bytes();s=p.stat();out['files'][str(p)]={'text':raw.decode(),'sha256':hashlib.sha256(raw).hexdigest(),'size':s.st_size,'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid,'realpath':str(p.resolve()),'mtime_ns':s.st_mtime_ns}
 else:out['files'][str(p)]={'exists':False}
jobs=json.loads((H/'cron/jobs.json').read_bytes())['jobs'];out['jobs']=[j for j in jobs if 'evolution' in str(j).lower()]
for base in [R/'10_scripts',H/'scripts',Path('/etc/cron.d'),Path('/etc/systemd/system')]:
 for p in base.rglob('*'):
  if p.is_file() and not p.is_symlink() and p.stat().st_size<500000 and p.suffix in ('.py','.sh','.service','.timer',''):
   try:lines=p.read_text().splitlines()
   except (OSError,UnicodeError):continue
   hits=[{'line':n,'text':s[:500]} for n,s in enumerate(lines,1) if any(x in s for x in ('daily_evolution_organ','evolution_sentinel','evolution_ledger','evolution-sentinel'))]
   if hits:out['references'].append({'path':str(p),'hits':hits})
out['root_crontab']=subprocess.run(['crontab','-l'],capture_output=True,text=True).stdout
out['timezone']=subprocess.run(['timedatectl','show','-p','Timezone'],capture_output=True,text=True).stdout
print(json.dumps(out,ensure_ascii=False))
''')
    for k, v in result['files'].items():
        if 'text' in v:
            p = B / 'preimage' / k.removeprefix('/opt/quant-fabric/')
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(v['text'])
    print(json.dumps(result, ensure_ascii=False))
