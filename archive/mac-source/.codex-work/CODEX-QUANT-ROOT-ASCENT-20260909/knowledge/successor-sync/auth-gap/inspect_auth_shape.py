#!/usr/bin/env python3
"""Read-only shape audit. No credential values/hashes, resolver calls or models."""
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
KNOWLEDGE = HERE.parents[1]
sys.path.insert(0,str(KNOWLEDGE))
from publication_contract import bounded_read,write_json

SSH=['/usr/bin/ssh','-F','/dev/null','-i','/Users/dengmingshan/.ssh/aliyun_cloud_hub_01',
     '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
     '-o','StrictHostKeyChecking=yes','-o','ClearAllForwardings=yes',
     '-o','ConnectTimeout=8','-o','LogLevel=ERROR','root@47.239.19.85',
     '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -']

PROBE=r'''
import datetime,os,re,shlex,signal,subprocess,stat,yaml
signal.alarm(25)
identity()
root=Path('/opt/quant-fabric');home=root/'09_configs/hermes';runtime=root/'06_services/hermes/hermes-agent'
unit='hermes-gateway-cloud-hub.service'
def show(prop):
    p=subprocess.run(['systemctl','show',unit,'--property='+prop,'--value'],capture_output=True,text=True,timeout=5)
    if p.returncode: raise ValueError('SERVICE_METADATA_FAILED')
    return p.stdout.strip()
def env_names(raw,separator='\x00'):
    return sorted({item.split('=',1)[0] for item in raw.split(separator)
        if '=' in item and re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',item.split('=',1)[0])})
def dot_names(path):
    if not path.is_file(): return []
    if path.stat().st_size>131072: raise ValueError('ENV_FILE_BOUND')
    names=set()
    with path.open(errors='replace') as stream:
        for line in stream:
            match=re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=',line)
            if match: names.add(match[1])
    return sorted(names)
def shape(value):
    if isinstance(value,dict):
        return {k:{'present':k in value,'nonempty':bool(value.get(k)),
            'env_reference_names':sorted(set(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}',str(value.get(k,'')))))}
            for k in ['default','model','provider','base_url','api_key','api_mode','default_model','name']}
    return {'mapping':False,'present':value is not None,'nonempty':bool(value)}
pid=int(show('MainPID'));service={k:show(k) for k in ['ActiveState','SubState','FragmentPath','DropInPaths','WorkingDirectory','User']}
service['pid']=pid
service['environment_file_paths']=re.findall(r'(/[^\s;()]+)',show('EnvironmentFiles'))
# Values are reduced on Hub immediately; they never enter the emitted object.
service['inline_environment_key_names']=env_names('\x00'.join(shlex.split(show('Environment'))))
with open('/proc/'+str(pid)+'/environ','rb') as stream:
    process_bytes=stream.read(262145)
if len(process_bytes)>262144: raise ValueError('PROCESS_ENV_BOUND')
service['process_environment_key_names']=env_names(process_bytes.decode(errors='replace'))
del process_bytes
files=[]
envpaths=set(service['environment_file_paths'])|{str(home/'.env'),str(runtime.resolve()/'.env')}
for name in sorted(envpaths):
    path=Path(name)
    if not (str(path).startswith(str(root)+'/') or str(path).startswith('/etc/')): raise ValueError('UNEXPECTED_ENV_PATH')
    item={'path':str(path),'exists':path.is_file(),'key_names':dot_names(path)}
    if path.exists(): item.update(mode=oct(stat.S_IMODE(path.stat().st_mode)),uid=path.stat().st_uid)
    files.append(item)
config_path=home/'config.yaml'
if config_path.stat().st_size>262144: raise ValueError('CONFIG_BOUND')
with config_path.open() as f: cfg=yaml.safe_load(f)
config={'path':str(config_path),'top_level_presence':{k:k in cfg for k in ['model','providers','custom_providers','fallback_model','compression','auxiliary','secrets','platforms']},
        'model':shape(cfg.get('model')),'nested_model_default':shape((cfg.get('model') or {}).get('default')) if isinstance(cfg.get('model'),dict) else None,
        'provider_entries':[], 'custom_provider_entries':[]}
for key,out in [('providers','provider_entries'),('custom_providers','custom_provider_entries')]:
    entries=cfg.get(key) or []
    if isinstance(entries,dict): entries=list(entries.values())
    if isinstance(entries,list): config[out]=[shape(v) for v in entries[:16]]
receipt_path=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/hermes-component-review-904e55b5c15a872e/execution_receipt.json'
raw=bounded_read(receipt_path);r=json.loads(raw)
if digest(raw)!='4dcedb3133bb06b400c57d9770bf2996e413ac9219b2d507bafbd021233aa9ef': raise ValueError('FAILURE_RECEIPT_CHANGED')
response=bounded_read(receipt_path.parent/'native_stdout.txt')
failure={'path':str(receipt_path),'sha256':digest(raw),
    **{k:r.get(k) for k in ['status','started_at','finished_at','returncode','request_sha256','response_sha256','response_bytes','canonical_acceptance']},
    'response_hash_matches':digest(response)==r['response_sha256'],
    'exact_known_401':response.strip()==b'HTTP 401: Missing Authentication header'}
pins={}
for rel in ['hermes_cli/main.py','hermes_cli/_parser.py','hermes_cli/env_loader.py','hermes_cli/config.py',
    'hermes_cli/runtime_provider.py','hermes_cli/model_switch.py','hermes_cli/cli_agent_setup_mixin.py',
    'hermes_cli/oneshot.py','hermes_cli/auth.py','cli.py','gateway/run.py','run_agent.py']:
    path=runtime.resolve()/rel;pins[rel]=digest(bounded_read(path,2097152))
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'host_identity_verified':True,'service':service,'env_files':files,'config_field_presence':config,
    'bare_probe_environment_key_names':sorted(os.environ), 'failure':failure,'runtime_pins':pins,
    'gateway_pid_unchanged':int(show('MainPID'))==pid,'hub_writes':0,'model_calls':0,
    'credential_values_or_hashes_retained':False,'resolver_invoked':False}))
'''

def code():
    contract=bounded_read(KNOWLEDGE/'publication_contract.py').decode()
    reader=bounded_read(KNOWLEDGE/'remote_handoff_reader.py').decode()
    result="import sys,types,json\nsys.dont_write_bytecode=True\nm=types.ModuleType('publication_contract');sys.modules[m.__name__]=m\n"
    result+='exec('+repr(contract)+',m.__dict__)\nfrom publication_contract import *\n'
    result+='r={"__name__":"shape_probe"}\nexec('+repr(reader)+',r)\nidentity=r["identity"]\n'
    return result+PROBE

if __name__=='__main__':
    result=subprocess.run(SSH,input=code(),text=True,capture_output=True,timeout=40)
    if result.returncode or len(result.stdout)>100000:
        print(json.dumps({'status':'BOUNDED_AUTH_SHAPE_PROBE_FAILED','hub_writes':0,'model_calls':0}))
        raise SystemExit(3)
    obj=json.loads(result.stdout)
    write_json(HERE/'auth_shape.json',obj)
    print(json.dumps(obj,indent=2))
