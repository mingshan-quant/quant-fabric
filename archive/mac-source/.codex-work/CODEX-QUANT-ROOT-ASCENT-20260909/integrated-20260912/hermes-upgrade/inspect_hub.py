"""Read-only target, runtime, dependency and customization inventory; no secrets."""
from datetime import datetime, timezone
import hashlib
import importlib.metadata as md
import json
import os
from pathlib import Path
import subprocess
import urllib.request

R = Path('/opt/quant-fabric')
LINK = R/'06_services/hermes/hermes-agent'
HOME = R/'09_configs/hermes'

def run(*a):
    return subprocess.check_output(a, text=True, stderr=subprocess.DEVNULL, timeout=30).strip()

def identity():
    expected = {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    actual = {k:opener.open('http://100.100.100.200/latest/meta-data/'+k, timeout=5).read(256).decode().strip() for k in expected}
    assert actual == expected and run('hostname') == 'cloud-hub-01'
    return actual

def main():
    target = identity()
    service = dict(line.split('=',1) for line in run('systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','NRestarts','-p','ExecMainStartTimestamp').splitlines())
    pid = service['MainPID']
    hashes = {}
    for p in [R/'10_scripts/hermes_gateway_cloud_hub_run.sh', Path('/etc/systemd/system/hermes-gateway-cloud-hub.service'), HOME/'config.yaml', HOME/'.env', R/'00_root_seed/current_root_package.json']:
        hashes[str(p)] = dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), bytes=p.stat().st_size, mode=oct(p.stat().st_mode & 0o777))
    state = json.loads((HOME/'gateway_state.json').read_text())
    runtime = {k:state.get(k) for k in ['pid','gateway_state','active_agents','updated_at','code_sha','code_version']}
    runtime['platforms']={k:{f:v.get(f) for f in ('state','needs_attention','error_code')} for k,v in state.get('platforms',{}).items()}
    import yaml
    conf = yaml.safe_load((HOME/'config.yaml').read_text())
    approvals = conf.get('approvals')
    pkgs = sorted((d.metadata['Name'],d.version) for d in md.distributions())
    reqs = [n+'=='+v for n,v in pkgs if n.lower().replace('_','-') != 'hermes-agent']
    fs = os.statvfs(R)
    result = dict(utc=datetime.now(timezone.utc).isoformat(),identity=target,link=str(LINK.resolve()),
                  commit=run('git','-C',str(LINK),'rev-parse','HEAD'),
                  tracked_changes=run('git','-C',str(LINK),'status','--porcelain=v1','--untracked-files=no'),
                  service=service, process_cwd=os.readlink('/proc/'+pid+'/cwd'),
                  python_exe=os.readlink('/proc/'+pid+'/exe'),
                  critical_hashes=hashes, runtime=runtime, approvals=approvals,
                  installed_packages=pkgs,pinned_requirements=reqs,
                  available_bytes=fs.f_bavail*fs.f_frsize)
    print(json.dumps(result,indent=2))

if __name__ == '__main__':
    main()
