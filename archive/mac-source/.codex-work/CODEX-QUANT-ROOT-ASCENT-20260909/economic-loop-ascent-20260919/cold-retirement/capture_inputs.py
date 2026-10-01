"""Named readonly Hub metadata only; output stays in this sidecar directory."""
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("batch_context", BASE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
result = context.run(r'''
import datetime,hashlib,json,os,subprocess,tomllib
from pathlib import Path
R=Path('/opt/quant-fabric'); B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919'
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def head(p):
 return subprocess.check_output(['git','-C',str(p),'rev-parse','HEAD'],text=True,env=dict(os.environ,GIT_OPTIONAL_LOCKS='0'),timeout=20).strip()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
link=R/'06_services/hermes/hermes-agent'; active=link.resolve()
out['active']={'link':str(link),'link_text':os.readlink(link),'target':str(active),'head':head(active),
 'version':tomllib.loads((active/'pyproject.toml').read_text())['project']['version']}
old=R/'06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912'
out['rollback']={'path':str(old),'head':head(old),'version':tomllib.loads((old/'pyproject.toml').read_text())['project']['version'],
 'python':str((old/'venv/bin/python').resolve()),'python_executable':os.access(old/'venv/bin/python',os.X_OK)}
for rel in ['00_root_seed/current_root_package.json']:
 p=R/rel;out['files'][str(p)]={'sha256':digest(p),'bytes':p.stat().st_size}
 pointer=json.loads(p.read_text());package=Path(pointer['path'])
 out['root_package']={'path':str(package),'sha256':digest(package),'pointer_declared_sha256':pointer['sha256']}
for rel in ['hermes-upgrade/main-cutover-attempt1/receipt.json','hermes-upgrade/main-upgrade-attempt1/state.json','hermes-upgrade/main-cutover-attempt1/exit']:
 p=B/rel
 if not p.is_file():out['files'][str(p)]={'missing':True};continue
 out['files'][str(p)]={'sha256':digest(p),'bytes':p.stat().st_size}
 if p.suffix=='.json':
  value=json.loads(p.read_text());out['files'][str(p)]['fields']={k:value.get(k) for k in ('phase','old','new','preimage_sha256') if k in value}
pre=B/'hermes-upgrade/main-upgrade-attempt1/preimage'
out['current_private_preimage']={'path':str(pre),'exists':pre.is_dir(),'symlink':pre.is_symlink()}
if (pre/'manifest.private.json').is_file():out['current_private_preimage']['manifest_sha256']=digest(pre/'manifest.private.json')
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts'],text=True,timeout=20)
print(json.dumps(out))
''', 90)
with (BASE / "readonly-inputs-corrected.json").open("x") as handle:
    json.dump(result, handle, indent=2)
    handle.write("\n")
print(json.dumps(result, indent=2))
