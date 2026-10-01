"""Scanner subprocess identity and output only, never execute submitted commands."""
import hashlib,json,os,pathlib,subprocess,sys
H=pathlib.Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
sys.path.insert(0,str(H));os.environ['HERMES_HOME']='/opt/quant-fabric/09_configs/hermes'
from tools import tirith_security as t
cfg=t._load_security_config();p=t._resolve_tirith_path(cfg['tirith_path'])
out={'scope':'SCANNER_ONLY_NO_COMMAND_EXECUTION','configuration':cfg,'path':p,
 'realpath':str(pathlib.Path(p).resolve()),'sha256':hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest(),
 'bytes':pathlib.Path(p).stat().st_size,'runs':[]}
for argv in [[p,'--version'],[p,'check','--json','--non-interactive','--shell','posix','--','printf isolated-scanner-input']]:
 r=subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=5)
 out['runs'].append({'argv':argv,'exit':r.returncode,'stdout':r.stdout[:3000],'stderr':r.stderr[:3000]})
print(json.dumps(out,indent=2))
