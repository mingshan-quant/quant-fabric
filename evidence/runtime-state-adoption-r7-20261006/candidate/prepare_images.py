"""Pure complete image construction/validation, never writes or imports images.
Private old config stays in integrator memory. No grant/signature construction.
"""
import hashlib
import json
import os
import types
from pathlib import Path

PREFIX='10_scripts/github_delivery_state_r5'
REPORT='04_reports/github_delivery_receiver_install'
ORDER=('runtime_visibility.py','canonical_headers.py','readonly_sources.py','state_consumer.py',
       'reader_process.py','state_feedback.py','state_gateway.py','hub_github_delivery.py')
CHILD=set(ORDER[:4])
PATHS={n:('10_scripts/hub_github_delivery.py' if n=='hub_github_delivery.py' else PREFIX+('/reader/' if n in CHILD else '/parent/')+n) for n in ORDER}
HELPERS={'trusted_parent.py','parent_launch.py','child_entry.py','os_guard.py'}
SOURCE_PATHS=set(PATHS.values())|{PREFIX+'/'+n for n in HELPERS}
FILE_TARGETS=SOURCE_PATHS|{PREFIX+'/release.json','10_scripts/hub_cognitive_observer.py','09_configs/github-delivery/receiver.json',REPORT+'/receipt.json'}
PARENT_BINDING={'schema':'quant-fabric/state-parent-interpreter/1','entry':'/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11',
    'sha256':'6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e','size_bytes':21609352}
READER_ENTRY='/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'
READER_SHA='c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
FILTER_SHA='2d54aeca439d5e534b9de08adead5270e7c26cc7f6ed12fb54737def82c14734'
LOADER_SHA='baeb9c95bae7ddc615d115bbc26e87dd2db0ed6075a540731b29680c866e4744'

# Fixed original-hook builder is byte-pinned before execution, never sys.path.
_observer_path=Path(__file__).parent/'observer_patch.py'
if _observer_path.resolve(strict=True)!=_observer_path:raise ValueError('state_images:OBSERVER_TOOL_PATH')
_observer_raw=_observer_path.read_bytes()
if len(_observer_raw)>65536 or hashlib.sha256(_observer_raw).hexdigest()!='5eda8e009005f76c043b6569c8433b6235c969ce3963de5ebb31b4d92dec1fad':raise ValueError('state_images:OBSERVER_TOOL_SOURCE_PIN')
observer_patch=types.ModuleType('_fixed_original_observer_patch');observer_patch.__file__=str(_observer_path)
exec(compile(_observer_raw,str(_observer_path),'exec'),observer_patch.__dict__)
# Exact original existing hook, from pinned adoption-r4 installer (no runtime import).
OLD_HOOK="\n\ndef run_github_delivery_consumer(root, python, *, runner=None):\n    config = Path(root)/'09_configs/github-delivery/receiver.json'\n    script = Path(root)/'10_scripts/hub_github_delivery.py'\n    if not config.exists() or not script.exists():\n        return {'status': 'NOT_CONFIGURED'}\n    try:\n        import hashlib\n        binding_path = Path(root)/'04_reports/github_delivery_receiver_install/receipt.json'\n        binding = json.loads(binding_path.read_text())\n        transaction = binding['transaction']\n        if len(transaction) != 64 or any(c not in '0123456789abcdef' for c in transaction):\n            raise ValueError('INSTALL_TRANSACTION_INVALID')\n        journal = json.loads((binding_path.parent/('transaction-'+transaction+'.json')).read_text())\n        if (journal.get('status') != 'COMMITTED' or\n                hashlib.sha256(script.read_bytes()).hexdigest() != binding['receiver_sha256'] or\n                hashlib.sha256(config.read_bytes()).hexdigest() != binding['config_sha256']):\n            raise ValueError('INSTALL_RECOVERY_REQUIRED')\n        command = [str(python), str(script), '--config', str(config)]\n        env = {**os.environ, 'QF_DELIVERY_TRIGGER': 'hub_cognitive_observer',\n               'QF_RECEIVER_SUPERVISED_GROUP': '1', 'QF_RECEIVER_SUPERVISOR_PID': str(os.getpid())}\n        if runner is None:\n            from hub_github_delivery import bounded_process\n            code, raw = bounded_process(command, env, 50, 65536)\n            result = subprocess.CompletedProcess(command, code, raw.decode())\n        else:\n            result = runner(command, capture_output=True, text=True, timeout=50, env=env)\n        if len(result.stdout) > 65536:\n            raise ValueError('OUTPUT_LIMIT')\n        payload = json.loads(result.stdout)\n        if (not isinstance(payload, dict) or payload.get('status') not in\n                ('COMPLETED', 'FAILED_CLOSED', 'POLL_INTERVAL_NOT_DUE') or\n                payload.get('production_execution') is not False or\n                payload.get('economic_evidence_created') is not False or\n                payload.get('independent_acceptance', False) is not False):\n            raise ValueError('CHILD_RECEIPT_SCOPE_INVALID')\n        if result.returncode != 0 and payload.get('status') != 'FAILED_CLOSED':\n            raise ValueError('CHILD_FAILED_WITHOUT_RECEIPT')\n    except Exception as exc:\n        payload = {'status': 'CONSUMER_FAILURE', 'error_class': type(exc).__name__}\n    print('GITHUB_DELIVERY_CONSUMER '+json.dumps(payload, sort_keys=True))\n    return payload\n"

def require(ok,why):
    if not ok:raise ValueError('state_images:'+why)

def sha(b):return hashlib.sha256(b).hexdigest()
def encoded(doc):return (json.dumps(doc,sort_keys=True,indent=2)+'\n').encode()
def unique(pairs):
    result={}
    for k,v in pairs:require(k not in result,'DUPLICATE_KEY');result[k]=v
    return result

def parse(raw):return json.loads(raw,object_pairs_hook=unique)

def validate(root,images):
    root=Path(root);require(root.is_absolute() and os.path.normpath(str(root))==str(root),'ABSOLUTE_ROOT')
    require(set(images)==FILE_TARGETS and all(type(b) is bytes and len(b)<=65536 for b in images.values()),'COMPLETE_FIXED_IMAGE_SET')
    release=parse(images[PREFIX+'/release.json']);cfg=parse(images['09_configs/github-delivery/receiver.json'])
    require(type(release) is dict and set(release)=={'schema','root','parent_modules','child_modules','launch_contract'} and
        release['schema']=='quant-fabric/state-parent-release/1' and release['root']==str(root),'RELEASE_SHAPE')
    require(type(release['parent_modules']) is dict and set(release['parent_modules'])==set(ORDER),'EXACT_PARENT_ROLES')
    for n in ORDER:
        require(release['parent_modules'][n]=={'path':PATHS[n],'sha256':sha(images[PATHS[n]])},'REAL_PARENT_IMAGE_MAPPING')
    child={n:sha(images[PATHS[n]]) for n in CHILD}
    require(release['child_modules']==child,'ONE_PHYSICAL_CHILD_SOURCE_IDENTITY')
    binding=cfg.get('readonly_state');require(type(binding) is dict and set(binding)=={'schema','root','source_dir','python','python_sha256','modules'} and
        binding['schema']=='quant-fabric/runtime-state-reader-binding/1' and binding['root']==str(root) and
        binding['source_dir']==str(root/PREFIX/'reader') and binding['modules']==child,'REAL_CHILD_IMAGE_MAPPING')
    require(cfg.get('readonly_parent')==PARENT_BINDING,'ACTUAL_DISTINCT_PARENT_IDENTITY')
    require(type(binding['python']) is str and Path(binding['python']).is_absolute() and os.path.normpath(binding['python'])==binding['python'] and
        type(binding['python_sha256']) is str and len(binding['python_sha256'])==64,'READER_ENTRY_PIN')
    if root==Path('/opt/quant-fabric'):
        require(binding['python']==READER_ENTRY and binding['python_sha256']==READER_SHA,'ACTUAL_READER_IDENTITY')
    launch={'schema':'quant-fabric/protected-state-launch/1','child_entry_sha256':sha(images[PREFIX+'/child_entry.py']),
        'os_guard_sha256':sha(images[PREFIX+'/os_guard.py']),'filter_sha256':FILTER_SHA}
    require(cfg.get('readonly_launch')==launch and release['launch_contract']==launch,'REAL_PROTECTED_LAUNCH_MAPPING')
    require(sha(images[PREFIX+'/trusted_parent.py'])==LOADER_SHA,'ORIGINAL_BOUND_LOADER_SOURCE')
    for name in SOURCE_PATHS|{'10_scripts/hub_cognitive_observer.py'}:compile(images[name],name,'exec')
    # Validate all observer bytes, including embedded startup pins and the
    # unchanged original body. Compile alone cannot prove this launch graph.
    release_pin=sha(images[PREFIX+'/release.json']);parent_pin=sha(images[PREFIX+'/parent_launch.py'])
    hook=observer_patch.TEMPLATE.replace('__LOADER_SHA__',LOADER_SHA).replace('__RELEASE_SHA__',release_pin).replace('__PARENT_LAUNCH_SHA__',parent_pin)
    observer=images['10_scripts/hub_cognitive_observer.py'].decode()
    require(observer.count(hook)==1,'EXACT_OBSERVER_LAUNCH_GRAPH')
    original=observer.replace(hook,OLD_HOOK,1).encode()
    require(len(original)==39226 and sha(original)==observer_patch.BASE_SHA,'EXACT_ORIGINAL_OBSERVER_BODY')
    require(observer_patch.patch(original,OLD_HOOK,release_pin,parent_pin)==images['10_scripts/hub_cognitive_observer.py'],'EXACT_OBSERVER_PATCH')
    return release

def build(root,old_config,old_observer,sources,source_pins,*,observer_patcher,old_function,reader_entry=READER_ENTRY,reader_sha=READER_SHA):
    require(set(sources)==SOURCE_PATHS and set(source_pins)==SOURCE_PATHS,'EXACT_SOURCE_CLOSURE')
    require(all(type(b) is bytes and len(b)<=65536 and sha(b)==source_pins[n] for n,b in sources.items()),'CONSTRUCTION_SOURCE_PIN')
    root=Path(root);config=parse(old_config);require(not ({'readonly_state','readonly_parent','readonly_launch'}&set(config)),'CURRENT_CONFIG_HAS_NO_STATE_BINDING')
    require(config.get('schema')=='quant-fabric/hub-github-receiver-config/1' and config.get('production_execution') is False and config.get('enabled') is True,'CONFIG_SCOPE')
    launch={'schema':'quant-fabric/protected-state-launch/1','child_entry_sha256':sha(sources[PREFIX+'/child_entry.py']),
        'os_guard_sha256':sha(sources[PREFIX+'/os_guard.py']),'filter_sha256':FILTER_SHA}
    release={'schema':'quant-fabric/state-parent-release/1','root':str(root),
        'parent_modules':{n:{'path':PATHS[n],'sha256':sha(sources[PATHS[n]])} for n in ORDER},
        'child_modules':{n:sha(sources[PATHS[n]]) for n in CHILD},'launch_contract':launch}
    images=dict(sources);images[PREFIX+'/release.json']=encoded(release)
    # Additive, same private fields. This object is never included in delivery.
    config.update(readonly_state={'schema':'quant-fabric/runtime-state-reader-binding/1','root':str(root),
        'source_dir':str(root/PREFIX/'reader'),'python':reader_entry,'python_sha256':reader_sha,'modules':release['child_modules']},
        readonly_parent=PARENT_BINDING,readonly_launch=launch)
    images['09_configs/github-delivery/receiver.json']=encoded(config)
    images['10_scripts/hub_cognitive_observer.py']=observer_patcher.patch(old_observer,old_function,
        sha(images[PREFIX+'/release.json']),sha(sources[PREFIX+'/parent_launch.py']))
    images[REPORT+'/receipt.json']=b'{}\n' # Original CAS transaction constructs its own new binding LAST.
    validate(root,images)
    return images,{n:sha(b) for n,b in images.items() if n!=REPORT+'/receipt.json'}
