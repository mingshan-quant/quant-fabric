"""Transport only explicitly named sidecar files after exact remote target gating."""
import json
from pathlib import Path
import subprocess
import sys

BASE=Path(__file__).resolve().parent
REMOTE='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912/hermes-upgrade'
SSH=['ssh','-F','/dev/null','-i','/Users/dengmingshan/.ssh/aliyun_cloud_hub_01','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','LogLevel=ERROR','root@47.239.19.85']
PY='/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python'
def gate():
    script=(BASE/'inspect_hub.py').read_text().split("if __name__ == '__main__':")[0]
    script+='\nidentity()\np=Path('+repr(REMOTE)+')\nassert not p.is_symlink()\np.mkdir(parents=True,exist_ok=True,mode=0o700)\n'
    subprocess.run(SSH+[PY+' -B -'],input=script,text=True,check=True)
if __name__=='__main__':
    gate()
    for name in sys.argv[1:]:
        assert Path(name).name==name
        data=(BASE/name).read_bytes()
        script='import sys,hashlib; from pathlib import Path; p=Path('+repr(REMOTE+'/'+name)+'); assert not p.is_symlink(); p.write_bytes(sys.stdin.buffer.read())'
        import shlex
        subprocess.run(SSH+[PY+' -B -c '+shlex.quote(script)],input=data,check=True)
        print(name,len(data))
