"""Prepare, but never apply, the official skill delta; retain installed setup variant."""
import hashlib
import json
import subprocess
from collect import HERE, context, save

if __name__=='__main__':
    data=context.run(r'''
import hashlib,json
from pathlib import Path
p=Path('/opt/quant-fabric/09_configs/hermes/skills/productivity/google-workspace/scripts/setup.py')
raw=p.read_text()
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(raw.encode()).hexdigest(),'text':raw}))
''',60)
    p=HERE/'hub-source/opt/quant-fabric/09_configs/hermes/skills/productivity/google-workspace/scripts/setup.py'
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data['text'])
    before=HERE/'baseline/skills/productivity/google-workspace/scripts/setup.py'
    diff=subprocess.run(['diff','-u',str(before),str(p)],capture_output=True,text=True)
    (HERE/'google-setup-retained.diff').write_text(diff.stdout)
    deps=json.loads((HERE/'hub-dependencies.json').read_text())
    rows=[]
    for rel in ('SKILL.md','scripts/google_api.py'):
        src=HERE/'candidate/skills/productivity/google-workspace'/rel
        dst=HERE/'home-overlay/skills/productivity/google-workspace'/rel
        dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(src.read_bytes())
        target='/opt/quant-fabric/09_configs/hermes/skills/productivity/google-workspace/'+rel
        rows.append({'target':target,'expected_preimage_sha256':deps['google_skill'][target]['sha256'],'candidate_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'source':'official tag v2026.9.14','staged':str(dst.relative_to(HERE))})
    save('home-overlay.json',{'applied':False,'files':rows,'retain_setup':{'path':data['path'],'sha256':data['sha256']},
          'credential_action':'none; do not run setup/auth/refresh during staging','reason':'native Google Docs multi-tab contract update; existing setup variant retained'})
    print(json.dumps({'overlay_files':len(rows),'setup_variant_retained':True,'credentials_read':False}))
