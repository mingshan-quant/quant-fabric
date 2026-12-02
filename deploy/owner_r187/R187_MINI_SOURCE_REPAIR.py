"""Fixed mount repair for the inspected, partially completed Owner R187 action.

Import and precheck are read-only. repair() is called only by Owner continuation:
one task boundary, same data/execution policy, aligned analysis reader and the
correct read-only inference source mount. Historical model sources stay intact.
"""
from pathlib import Path
import base64,hashlib,json,os,plistlib,re,runpy,subprocess,sys,time

OUT=Path('/Users/macmini/.local/state/quant-fabric/R51-20261029/working/owner-live-20261106/OWNER_DIRECT_P0_20261108/R106_BOOT_RECOVERY_READBACK')
OLD=Path('/Users/macmini/.local/state/quant-fabric/releases/r55-mini-frozen-checkpoint-20261112-r187')
NEW=Path('/Users/macmini/.local/state/quant-fabric/releases/r55-mini-execution-probe-20261113-r257')
OLD_ID='f2ffda2c87fda49afcf325d69ce75f98d530e0bca564c31cbfff676ac47f2300'
NEW_ID='80c52fe2eee4b17d3e8b2edcf9d872bba08d57c8ca9f873dbab76a9ce906358c'
OLD_CONFIG='f2c99f9eeb2156fbe92d7296fa14f8bb3a018eb77c5ffbbeaa47ca83b226d4ce'
NEW_CONFIG='97314f2bba38f6bee85269e65f152c9a7010642b8a649d80056698785c58dd76'
NEW_SOURCE='d0cbeccdb6bf1b8efd47dd039c4c6dcf530a787d'
MODEL_SOURCE='qf-r231-paper-code-542428f4'
MODEL_CONFIG='0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71'
FAILED_START_INTENT='e3740f3f569edac0ce353c4d1316a64f92e25cc1c03ffd7592ea52e4f0a48033'
FAILED_HOST_STATE='13d44f84b587ee9f403ab02d1fcb6f83045996d46b7ab3e800d9e50f14f793e2'
TARGET=NEW.parent/'r55-mini-resident-load-20261113-r258'
TARGET_ID='8c8c1bc3c64d4cab5aa37fb8e5968a013f79ca5c038ad7b3207d92a7ec978f3a'
TARGET_CONFIG='5b795e970ea1a7a050dfb3f816f5f6104cf6b134829f62deb80e42b5c6b014ff'
TARGET_SOURCE='8326901647634a2e8e0ff9b5197802d9ad5dc168'
sha=lambda b:hashlib.sha256(b).hexdigest()
SWITCH_COMPARISON_SHA256='6f3e337a055b0297d3754ab1826f3fd3b97fa3f145dfd7dceff14182182f8707'


def base():
    p=OUT/'R187_MINI_OWNER_SWITCH_DRAFT.py'
    if sha(p.read_bytes())!='3a20ea8eda2a5b54f2da1028d1776bc61fdd8792c565f42a8a1ea52e7a6c96d0':
        raise RuntimeError('ORIGINAL_MINI_OPERATOR_CHANGED')
    return runpy.run_path(str(p),run_name='r187_source_repair_import')


def container_comparison():
    p=Path(__file__).with_name('R187_MINI_OWNER_SWITCH_DRAFT.py')
    if sha(p.read_bytes())!=SWITCH_COMPARISON_SHA256:raise RuntimeError('CONTAINER_COMPARISON_SOURCE_CHANGED')
    return runpy.run_path(str(p),run_name='r187_container_comparison')


def source_assets(root,cfg,tmpfs_targets):
    """Read the code volume itself: an OCI descriptor does not create its mountpoints."""
    from pathlib import Path
    import hashlib,json
    root=Path(root)
    def need(ok,reason):
        if not ok:raise RuntimeError(reason)
    def read(name):
        path=root/name
        need(path.resolve()==path and path.is_file()and not path.is_symlink(),'SOURCE_ASSET_MISSING_OR_ALIAS:'+name)
        return path.read_bytes()
    targets=set(cfg['mount_contract'])|set(tmpfs_targets)
    directories=sorted(t.removeprefix('/qf/runtime/')for t in targets if t.startswith('/qf/runtime/'))
    for name in directories+['public-cache','public-data/public_metadata']:
        path=root/name
        need(path.resolve()==path and path.is_dir()and not path.is_symlink(),'SOURCE_MOUNTPOINT_MISSING:'+name)
    raw=read('NODE_SOURCE_MANIFEST.json')
    need(hashlib.sha256(raw).hexdigest()==cfg['source_manifest_sha256'],'SOURCE_MANIFEST_CHANGED')
    manifest=json.loads(raw)
    need(manifest['source_commit']==cfg['source_commit'],'SOURCE_COMMIT_CHANGED')
    for name,pin in manifest['files'].items():
        raw=read(name)
        need(len(raw)==pin['bytes']and hashlib.sha256(raw).hexdigest()==pin['sha256'],'SOURCE_FILE_CHANGED:'+name)
    actual={p.relative_to(root).as_posix()for d in('producer','runner','dashboard','executor')
        for p in(root/d).rglob('*')if p.is_file()or p.is_symlink()}
    need(actual==set(manifest['files']),'SOURCE_FILE_SET_CHANGED')
    public={'public-cache/ledger.json':cfg['guest_env']['QF_PUBLIC_CACHE_LEDGER_SHA256'],
        'public-cache/exchangeInfo.json':cfg['guest_env']['QF_PUBLIC_METADATA_SHA256'],
        'public-data/public_metadata/exchangeInfo.json':cfg['guest_env']['QF_PUBLIC_METADATA_SHA256']}
    for name,pin in public.items():
        need(hashlib.sha256(read(name)).hexdigest()==pin,'SOURCE_PUBLIC_ASSET_CHANGED:'+name)
    return {'state':'SOURCE_VOLUME_READONLY_READY','mountpoint_directories':directories,
        'source_files':len(manifest['files']),'manifest_sha256':cfg['source_manifest_sha256'],'public_assets':public}


def fixed_probe_source(function):
    """Extract from one read and match the exact function loaded by the operator."""
    import ast, types
    raw = Path(__file__).read_bytes()
    compiled = compile(raw, function.__code__.co_filename, 'exec', dont_inherit=True)
    if not any(isinstance(value,types.CodeType) and value == function.__code__ for value in compiled.co_consts):
        raise RuntimeError('FIXED_PROBE_FUNCTION_CHANGED')
    text = raw.decode('utf-8')
    node = next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name == function.__name__)
    return ast.get_source_segment(text,node)


def source_volume_precheck(b,cfg,actual):
    """Mount only the existing source read-only; no resident entrypoint or signer."""
    volume=cfg['mount_contract']['/qf/runtime'][0]
    b['call'](b['DOCKER']+['volume','inspect',volume])
    public_cfg={k:cfg[k]for k in('mount_contract','source_commit','source_manifest_sha256')}
    public_cfg['guest_env']={k:cfg['guest_env'][k]for k in('QF_PUBLIC_CACHE_LEDGER_SHA256','QF_PUBLIC_METADATA_SHA256')}
    script=fixed_probe_source(source_assets)+'\nprint(__import__("json").dumps(source_assets("/code",'+repr(public_cfg)+','+repr(list(actual['HostConfig']['Tmpfs']))+')))'
    return json.loads(b['call'](b['DOCKER']+['run','--rm','--pull','never','--platform','linux/arm64',
        '--network','none','--read-only','--user','1000:1000','--cap-drop','ALL',
        '--memory','128m','--pids-limit','16','--mount',container_comparison()['readonly_code_mount'](cfg),
        '--entrypoint',b['PYTHON'],cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'],'-I','-B','-c',script]))


PARTIAL_PROFILE={'old_release': '/Users/macmini/.local/state/quant-fabric/releases/r55-mini-native-research-20261116-r392-fee-r412', 'new_release': '/Users/macmini/.local/state/quant-fabric/releases/r55-mini-native-research-20261116-r417-dns', 'old_container_id': 'b3b7377ce6aafd0f7cdba5663963a95f53a8d82904486cd45688771a98e7be2a', 'new_container_id': '841286ae9daf9cbce0b14cd90f0ff0c04e01ee15ec0b002a69ed5fee2479b718', 'old_config_sha256': '93241adbd3c53af896dd366d7af15930c0d0928cd9706ff122ccc8e4bd89754c', 'new_config_sha256': '1eb798e6bf25821f6db70995d6a557a32c9ab46225451eb0eb536903c02d9f39', 'old_policy_sha256': '8c8abd2a00791445f64855b55ec609d9914bc031b1fc19742be6e36a1e954c00'}
PARTIAL_BINDING={'intent_sha256': '2f5eb0174987dc62ee053cb79aa0dce4b3ca9a7c0fc663d23635d4d96268d41e', 'phase_prefix_bytes': 3359, 'phase_prefix_sha256': '507b0f17adc53d797f3e8e9b635599d875c63aef958d153ffa21bd1800498fa1', 'host_state_sha256': '67ee1c137a4860db2c7bd3872ffda4cb04a76c4fad7a7eb5689612e1ead2600e', 'plist_sha256': 'bc5bd24d19aec945e89b5cb05beb84c042475e20e162ad84bf70cbd6d9fd9935', 'source_commit': 'f0ea32a4d6c74ccf10fa1bd4e4b89bed456f5130'}

PARTIAL_EVIDENCE_DIR=Path('/Users/macmini/.local/state/quant-fabric/R51-20261029/working/owner-live-20261106/OWNER_DIRECT_P0_20261108/R106_BOOT_RECOVERY_READBACK/R263_OWNER_CONTINUOUS/R268_LIGHT_HUB/R411_PORTABLE_COMMISSION_READER/CURRENT_R412_OWNER_ATTEMPT_0924/R418_PARTIAL_RECOVERY')
PARTIAL_EVIDENCE_PINS={'FULL_ACTUAL_COMPARISON_RESULT.json': '14ba24f2cc5dd24de757811f628eaf1a0835c8a0f9f20767a21b6e0f332e059b', 'POSTKEY_ACTUAL_COVERAGE.json': '5a1d4601b64f694b55f75f8d881d32dba84e7957a8971d906d7cb3f62cb62d5c', 'POSTKEY_T4_PLAN.json': '274a113a0f231e875e306c7c8cc3523790cb50ed1a737f6cbd0d904143fd2682'}

def runtime_readonly(b,cfg,script,data=None,*,isolated=True):
    volumes=sorted({v[0]for v in cfg['mount_contract'].values()})
    rows=json.loads(b['call'](b['DOCKER']+['volume','inspect',*volumes]))
    b['need']({v['Name']for v in rows}==set(volumes),'ORIGINAL_VOLUMES_REQUIRED')
    argv=b['DOCKER']+['run','--rm','--pull','never','--platform','linux/arm64','--network','none',
        '--read-only','--user','1000:1000','--cap-drop','ALL','--memory','256m','--pids-limit','16','-i']
    for target,(volume,_)in cfg['mount_contract'].items():
        mount='type=volume,src='+volume+',dst='+target+',readonly,volume-nocopy'
        sub=cfg['mount_subpaths'][target]
        if sub:mount+=',volume-subpath='+sub
        argv+=['--mount',mount]
    for key,value in cfg['guest_env'].items():argv+=['--env',key+'='+value]
    flags=['-I','-B']if isolated else['-B']
    return b['call'](argv+['--entrypoint',b['PYTHON'],cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'],
        *flags,'-c',script],data,30)


def native_loopback_host_args(actual):
    aliases=actual.get('HostConfig',{}).get('ExtraHosts')
    if aliases!=['qf-public-egress:127.0.0.1']:
        raise RuntimeError('NATIVE_CACHE_LOOPBACK_ALIAS_REQUIRED')
    return ['--add-host',aliases[0]]


def resident_entry_precheck(b,cfg,actual,policy):
    """Run the actual resident up to its empty-key boundary, on read-only data.

    No Host/key loader is invoked. Only the prospective public policy is placed
    in tmpfs; existing volumes are read-only. The unchanged native entry uses
    its existing network, but stops before key loading or any network request.
    """
    host_args=native_loopback_host_args(actual)
    b['need'](sha(policy)==cfg['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'],'ENTRY_POLICY_CHANGED')
    command=actual['Config']['Entrypoint']+actual['Config']['Cmd']
    b['need']('--inside-native-resident'in command,'ENTRY_NOT_RESIDENT')
    args=b['DOCKER']+['run','--rm','--pull','never','--platform','linux/arm64',
        '--network',actual['HostConfig']['NetworkMode'],'--read-only','--user','1000:1000','--cap-drop','ALL',
        '--memory','1g','--cpus','0.75','--pids-limit','32','-i',*host_args]
    for target,(volume,_)in cfg['mount_contract'].items():
        destination='/original-freeze'if target=='/qf/runtime/freeze'else target
        mount='type=volume,src='+volume+',dst='+destination+',readonly'
        subpath=cfg['mount_subpaths'][target]
        if subpath:mount+=',volume-subpath='+subpath
        args+=['--mount',mount]
    for target,options in actual['HostConfig']['Tmpfs'].items():args+=['--tmpfs',target+':'+options]
    args+=['--tmpfs','/qf/runtime/freeze:rw,nosuid,nodev,size=8m,mode=0700,uid=1000,gid=1000']
    # On a fractional CPU, the two OpenBLAS runtimes and pandas otherwise size pools from the VM.
    probe_env=dict(cfg['guest_env'],OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
    for key,value in probe_env.items():args+=['--env',key+'='+value]
    script='''from pathlib import Path
import base64,json,subprocess,sys
v=json.load(sys.stdin)
root=Path('/qf/runtime')
state=json.loads((root/'state/continuation.json').read_bytes())
active=state.get('native_test',{}).get('active_plan')or{}
if active.get('manifest','').startswith('freeze/'):
 relative=Path(active['manifest']).relative_to('freeze')
 if '..'in relative.parts:raise ValueError('ACTIVE_MANIFEST_PATH')
 path=root/'freeze'/relative;path.parent.mkdir(parents=True,exist_ok=True)
 path.write_bytes((Path('/original-freeze')/relative).read_bytes())
Path('/qf/runtime/freeze/native_test_adoption.json').write_bytes(base64.b64decode(v['policy']))
r=subprocess.run(v['command'],input=b'',capture_output=True,timeout=30)
expected=b'ValueError: native_stdin_key_bound'
if r.returncode!=1 or r.stdout or not r.stderr.rstrip().endswith(expected):
 raise RuntimeError('ACTUAL_RESIDENT_PREKEY_FAILED:'+r.stdout.decode(errors='replace')+r.stderr.decode(errors='replace'))
print(json.dumps({'state':'ACTUAL_RESIDENT_REACHED_EMPTY_SIGNER_BOUNDARY',
 'volumes':'readonly','signer_loaded':False,'returncode':r.returncode,'stderr':r.stderr.decode()}))
'''
    args+=['--entrypoint',b['PYTHON'],cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'],'-I','-B','-c',script]
    return json.loads(b['call'](args,b['wire']({'command':command,'policy':base64.b64encode(policy).decode()}),timeout=60))


def repair(check,*,emit):
    if not check.get('resume_existing'):raise RuntimeError('ORIGINAL_RESUME_INTENT_REQUIRED_INSPECT')
    return finish_failed_start(check,emit=emit)


def failed_start_precheck():
    """Inspect the failed pre-key entry, after its bounded Host was detached."""
    b=base();need=b['need'];raw=(OUT/'OWNER_R187_RESUME_INTENT.json').read_bytes()
    need(sha(raw)==FAILED_START_INTENT,'ORIGINAL_RESUME_INTENT_CHANGED')
    original=json.loads(raw);cfg_raw=(NEW/'RESIDENT_FIXED.json').read_bytes();cfg=json.loads(cfg_raw)
    need(sha(cfg_raw)==NEW_CONFIG,'FIXED_REPAIR_CONFIG_CHANGED')
    p=b['PLIST'];plist_raw=p.read_bytes();v=plistlib.loads(plist_raw)
    need(v['ProgramArguments'][1:]==['-I','-B',str(NEW/'resident_host.py'),'run','--config-sha256',NEW_CONFIG],
         'PARTIAL_SWITCH_PLIST_CHANGED')
    unloaded=subprocess.run(['/bin/launchctl','print','gui/'+str(os.getuid())+'/com.quant-fabric.research01'],capture_output=True,timeout=5)
    need(unloaded.returncode!=0 and b'Could not find service'in unloaded.stderr,'FAILED_HOST_STILL_LOADED_INSPECT')
    need(sha((NEW/'resident_host.py').read_bytes())==cfg['host_tool_sha256'],'HOST_SOURCE_CHANGED')
    old,new=b['inspect'](OLD_ID),b['inspect'](NEW_ID)
    need(old['State']['Status']=='exited'and old['State']['ExitCode']==0 and
         new['State']['Status']=='exited'and new['State']['ExitCode']==1 and not new['State']['Running'],'PARTIAL_SWITCH_STATE_CHANGED')
    need(new['Name']=='/'+cfg['container_name'] and
         {x['Destination']:[x.get('Name'),x['RW']]for x in new['Mounts']}==cfg['mount_contract'],
         'PARTIAL_SWITCH_MOUNTS_CHANGED')
    need({x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in new['HostConfig']['Mounts']}==cfg['mount_subpaths'],
         'PARTIAL_SWITCH_SUBPATH_CHANGED')
    assets=source_volume_precheck(b,cfg,new)
    host=NEW/'runtime-state/HOST_STATE.json';host_raw=host.read_bytes();state=json.loads(host_raw)
    need(sha(host_raw)==FAILED_HOST_STATE,'ORIGINAL_HOST_FAILURE_CHANGED')
    need(state['state']=='BOUNDED_RESTART_PENDING'and state['reason']=='known_container_exit_1_original_loop_recovery_required'
         and state['container_id']==NEW_ID,'PARTIAL_SWITCH_HOST_STATE_CHANGED')
    paused=json.loads(base64.b64decode(original['mini']['current']['control']));paused['pause_new']=True
    probe="from pathlib import Path;import hashlib,json; r=Path('/data/runtime');print(json.dumps({'control':json.loads((r/'state/research_control.json').read_bytes()),'policy':hashlib.sha256((r/'freeze/native_test_adoption.json').read_bytes()).hexdigest(),'model':hashlib.sha256((r/'freeze/forward-model-public-config.json').read_bytes()).hexdigest(),'forward_outbox':sorted(p.name for p in (r/'outbox').glob('research-01-forward-*.queued'))}))"
    need(original['forward_outbox_before']['rows']==[],'ORIGINAL_FORWARD_PREIMAGE_CHANGED')
    b['call'](b['DOCKER']+['volume','inspect',b['DATA_VOLUME']])
    observed=json.loads(b['call'](b['DOCKER']+['run','--rm','--pull','never','--network','none','--read-only',
        '--user','1000:1000','--cap-drop','ALL','--mount','type=volume,src='+b['DATA_VOLUME']+',dst=/data,readonly',
        '--entrypoint',b['PYTHON'],b['IMAGE'],'-I','-B','-c',probe]))
    need(observed=={'control':paused,'policy':cfg['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'],'model':MODEL_CONFIG,'forward_outbox':[]},
         'PARTIAL_SWITCH_DATA_CHANGED')
    target=probe_target_precheck(b,cfg,new)
    return {'state':'FAILED_START_RECOVERED_READONLY','resume_existing':True,'new_container_id':TARGET_ID,
            'old_container_id':OLD_ID,'plist_sha256':sha(plist_raw),'host_state_sha256':sha(host_raw),
            'current':original['mini']['current'],'source_assets':assets,'target':target}

def probe_target_precheck(b,prior,prior_container):
    """Read the fixed replacement; this does not load a signer or start a resident."""
    need=b['need'];call=b['call'];raw=(TARGET/'RESIDENT_FIXED.json').read_bytes();c=json.loads(raw)
    need(sha(raw)==TARGET_CONFIG and c['source_commit']==c['host_source_commit']==TARGET_SOURCE,'PROBE_TARGET_CONFIG_CHANGED')
    host=(TARGET/'resident_host.py').read_bytes()
    need(sha(host)==c['host_tool_sha256'],'PROBE_TARGET_HOST_CHANGED')
    call([__import__('sys').executable,'-I','-B',str(TARGET/'resident_host.py'),'verify','--config-sha256',TARGET_CONFIG])
    # Only code/config identity and the explicit execution-probe declaration change.
    ignored={'container_name','creation_commands_sha256','host_tool_sha256','host_render_bindings','mount_contract',
        'guest_env','source_commit','source_manifest_sha256','host_source_commit','host_source_tag','config_dependency','forward_prepare'}
    need({k:v for k,v in c.items()if k not in ignored}=={k:v for k,v in prior.items()if k not in ignored},'PROBE_UNRELATED_CONFIG_CHANGE')
    expected=dict(prior['mount_contract']);expected['/qf/runtime']=['qf-r55-mini-source-r258',False]
    need(c['mount_contract']==expected and c['config_dependency']==prior['config_dependency'],
        'PROBE_MOUNT_CHANGE')
    env=dict(prior['guest_env']);env.update(QF_NATIVE_SOURCE_COMMIT=TARGET_SOURCE,QF_NATIVE_SOURCE_TAG=TARGET.name,
        QF_NODE_SOURCE_MANIFEST_SHA256=c['source_manifest_sha256'],QF_NATIVE_TEST_POLICY_SHA256=c['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'])
    need(c['guest_env']==env,'PROBE_UNRELATED_ENV_CHANGE')
    policy=(OUT/'R258_ENTRYPOINT_REPAIR/NATIVE_TEST_BINDING_R258.json').read_bytes()
    before=(OUT/'R257_EXECUTION_PROBE/NATIVE_TEST_BINDING_R257.json').read_bytes()
    need(sha(before)==prior['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'] and sha(policy)==env['QF_NATIVE_TEST_POLICY_SHA256']
        and json.loads(policy)==dict(json.loads(before),source_manifest_sha256=c['source_manifest_sha256']),'PROBE_POLICY_CHANGE')
    a=b['inspect'](TARGET_ID)
    need(a['State']['Status']=='created'and not a['State']['Running']and a['Name']=='/'+c['container_name'],'PROBE_ALREADY_STARTED_INSPECT')
    need(a['Image']==prior_container['Image'] and {x['Destination']:[x.get('Name'),x['RW']]for x in a['Mounts']}==c['mount_contract'],
        'PROBE_ACTUAL_IMAGE_OR_MOUNTS')
    need({x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in a['HostConfig']['Mounts']}==c['mount_subpaths'],'PROBE_ACTUAL_SUBPATHS')
    compare=container_comparison()
    comparison=compare['compare_container_configs'](prior_container,a,
        compare['refresh_container_differences'](prior_container,a,prior,c))
    actual_env=dict(x.split('=',1)for x in a['Config']['Env'])
    need({k:v for k,v in actual_env.items()if k.startswith('QF_')}=={k:v for k,v in env.items()if k.startswith('QF_')},'PROBE_ACTUAL_ENV')
    descriptor=(TARGET/'PREPARE_COMMANDS.json').read_bytes();record=json.loads((TARGET/'ADOPTED_CONTAINER.json').read_bytes())
    need(sha(descriptor)==c['creation_commands_sha256'] and record['container_id']==TARGET_ID
        and record['creation_commands_sha256']==sha(descriptor),'PROBE_CONTAINER_RECORD')
    assets=source_volume_precheck(b,c,a)
    helper=runpy.run_path(str(TARGET/'resident_host.py'),run_name='r257_host_readonly')
    dependency,script=helper['configuration_probe'](c)
    call(b['DOCKER']+['volume','inspect',dependency['volume']])
    observed=call(b['DOCKER']+['run','--rm','--pull','never','--network','none','--read-only','--user','1000:1000',
        '--cap-drop','ALL','--mount','type=volume,src='+dependency['volume']+',dst=/qf/config,readonly',
        '--entrypoint',b['PYTHON'],b['IMAGE'],'-I','-B','-c',script])
    need(observed.strip()==b'FIXED_PUBLIC_CONFIG_VERIFIED','PROBE_PUBLIC_CONFIG_CHANGED')
    entry=resident_entry_precheck(b,c,a,policy)
    return {'container_id':TARGET_ID,'source':TARGET_SOURCE,'config_sha256':TARGET_CONFIG,'source_assets':assets,
        'policy_sha256':sha(policy),'config_volume':dependency['volume'],'resident_entry':entry,
        'container_comparison':comparison}

def running_precheck():
    """Observe the already repaired publisher; never pause, repair or sign again."""
    b=base();need=b['need'];raw=(TARGET/'RESIDENT_FIXED.json').read_bytes();cfg=json.loads(raw)
    need(sha(raw)==TARGET_CONFIG and cfg['source_commit']==cfg['host_source_commit']==TARGET_SOURCE,
         'RUNNING_TARGET_CONFIG_CHANGED')
    host=TARGET/'resident_host.py'
    need(sha(host.read_bytes())==cfg['host_tool_sha256'],'RUNNING_TARGET_HOST_CHANGED')
    b['call']([sys.executable,'-I','-B',str(host),'verify','--config-sha256',TARGET_CONFIG])
    actual=b['inspect'](TARGET_ID)
    need(actual['State']['Running']is True,'EXISTING_PUBLISHER_NOT_RUNNING')
    need(not b['inspect'](OLD_ID)['State']['Running']and not b['inspect'](NEW_ID)['State']['Running'],
         'OTHER_PRODUCER_STILL_RUNNING')
    current=b['probe'](TARGET_ID)
    need(current['source_commit']==TARGET_SOURCE,'EXISTING_PUBLISHER_SOURCE_CHANGED')
    model=(OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
    need(sha(model)==MODEL_CONFIG,'EXISTING_MODEL_CONFIG_CHANGED')
    return {'state':'EXISTING_PUBLISHER_READONLY_VERIFIED','new_container_id':TARGET_ID,
        'source_commit':TARGET_SOURCE,'config_sha256':TARGET_CONFIG,'current':current,
        'model_config_sha256':MODEL_CONFIG,'financial_write':False,'host_started':False}


def healthy_refresh_precheck(b,profile):
    """Read the cold replacement through the same switch and Host contracts.

    b is the coordinator's hash-checked switch source, not the historical
    failed-start operator loaded by base(). No key/Host run is invoked here.
    """
    check=b['mini_preflight'](refresh=profile)
    b['need'](check['state']=='READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED',
        'HEALTHY_REFRESH_PREFLIGHT_BLOCKED')
    target=b['_switch_bindings'](profile)[1]
    cfg=json.loads((target/'RESIDENT_FIXED.json').read_bytes())
    model,policy=b['target_freeze'](cfg,refresh=profile)
    actual=b['inspect'](profile['new_container_id'])
    details=cold_refresh_details(b,target,cfg,model,policy,actual)
    return dict(details,state='HEALTHY_PUBLISHER_COLD_REFRESH_READONLY_READY',profile=profile,
        preflight=check,new_container_id=profile['new_container_id'],
        config_sha256=profile['new_config_sha256'],source_commit=cfg['source_commit'],
        financial_write=False,host_started=False)


def registered_refresh_inputs(forward, paper_policy, producer, registered_volume=None):
    """Runs in the existing isolated Host probe with its pinned public volumes."""
    from pathlib import Path
    import json
    from producer import generated_return_probe as rule
    from producer import forward_paper_eligibility as eligibility

    def original(path, limit):
        path = Path(path)
        if path.resolve() != path or not path.is_file() or not 0 < path.stat().st_size <= limit:
            raise ValueError('HEALTHY_REFRESH_REGISTERED_ORIGINAL_PATH')
        with path.open('rb') as stream:
            value = stream.read(limit + 1)
        if not 0 < len(value) <= limit:
            raise ValueError('HEALTHY_REFRESH_REGISTERED_ORIGINAL_SIZE')
        return value

    if registered_volume is not None:
        import hashlib, re
        match = re.fullmatch(r'qf-r55-mini-ft11-registered-([0-9a-f]{12})', registered_volume)
        if not match:
            raise ValueError('HEALTHY_REFRESH_REGISTERED_VOLUME_NAME')
        entries = {}
        for path in Path('/registered-return').iterdir():
            digest = hashlib.sha256(original(path,1000000)).hexdigest()
            if path.name != digest+'.json':
                raise ValueError('HEALTHY_REFRESH_REGISTERED_VOLUME_MEMBER')
            entries[path.name] = digest
        if not entries or hashlib.sha256(rule.canonical(entries)+b'\n').hexdigest()[:12] != match.group(1):
            raise ValueError('HEALTHY_REFRESH_REGISTERED_VOLUME_IDENTITY')

    selected = forward['generated_return_selection']
    reference = forward['eligibility_inputs']['registered_probe_plan_ref']
    if (forward['paper_engine'] != '2026.11' or forward['strategy_class'] != rule.STRATEGY_CLASS
            or selected['family'] != 'GENERATED_PAST_RETURN_1H' or set(reference) != {'path','sha256'}
            or paper_policy['paper_engine'] != '2026.11' or paper_policy['entry_sizing'] != 'VENUE_MINIMUM'):
        raise ValueError('HEALTHY_REFRESH_REGISTERED_RULE_REQUIRED')
    prereg = original(selected['prereg_path'], 50000)
    plan_raw = original(reference['path'], 50000)
    row = json.loads(prereg)
    trial = row['result']
    probe = eligibility.trial_probe_scope(forward['execution_probe'], row['experiment_id'], row['record_id'])
    originals = {name: original(Path(selected['paper_root']) / name, 1000000) for name in rule.ORIGINAL_PINS}
    strategy = rule.render(prereg, originals, expected_prereg_sha256=selected['prereg_sha256'],
                           authorization_source=probe['source'])
    pairs = trial['pairs']
    fragment = dict(pairs=pairs,timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE')
    import hashlib
    def digest(value):
        return hashlib.sha256(value).hexdigest()
    members = {'strategy.py':digest(strategy.encode()),'params.json':digest(b'{}\n'),
               'config_fragment.json':digest(rule.canonical(fragment))}
    fee = rule.registered_fee_policy(plan_raw, reference['sha256'], prereg, members,
                                     forward['execution_commission_read'], producer)
    plan = json.loads(plan_raw)
    policy = paper_policy['account_policy']
    if (plan['engine'] != '2026.11' or plan['entry_sizing'] != 'VENUE_MINIMUM'
            or plan['purpose'] != 'OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC' or len(pairs) != 4
            or policy['algorithm'] != 'REGISTERED_RETURN_RULE_MINIMUM_V1'
            or policy['rule_probe'] != {'plan_sha256':fee['plan_sha256'],'strategy_sha256':members['strategy.py']}):
        raise ValueError('HEALTHY_REFRESH_REGISTERED_RULE_BINDING')
    return dict(pairs=pairs,policy=policy,start=plan['start'],end=plan['end'],prereg_sha256=digest(prereg))


def cold_refresh_details(b,target,cfg,model,policy,actual):
    """Read verified cold source/config/entry; caller owns state-specific guards."""
    assets=source_volume_precheck(b,cfg,actual)
    host=runpy.run_path(str(target/'resident_host.py'),run_name='r187_refresh_host_readonly')
    dependency,script=host['configuration_probe'](cfg)
    b['call'](b['DOCKER']+['volume','inspect',dependency['volume']])
    # The original Host probe verifies all public configuration bytes first.
    # Expose only the current-fee scope, pair names and configured paper selection.
    signed_ft11 = host.get('signed_ft11', lambda _: False)(cfg)
    mounts = []
    if signed_ft11:
        # Same public dependencies as the resident Host, plus the already declared
        # read-only portfolio/registration roots. No orders, signing inputs or keys.
        policy_volume = cfg['native_paper']['policy_volume']
        b['need'](isinstance(policy_volume,str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}',policy_volume)
                  and policy_volume not in {m.get('Name') for m in actual['Mounts']},'HEALTHY_REFRESH_PAPER_POLICY_VOLUME')
        b['call'](b['DOCKER']+['volume','inspect',policy_volume])
        mounts += ['--mount','type=volume,src='+policy_volume+',dst=/qf/paper-policy,readonly,volume-nocopy']
        for dest in ('/qf/runtime','/papers','/registered-return','/qf/runtime/config'):
            if dest not in cfg['mount_contract']:continue
            volume,writable=cfg['mount_contract'][dest]
            sub=cfg['mount_subpaths'][dest]
            b['need'](writable is False and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}',volume)
                      and (not sub or all(re.fullmatch(r'[a-zA-Z0-9_-]+',part) for part in sub.split('/'))),
                      'HEALTHY_REFRESH_PUBLIC_READONLY_VOLUME')
            mount='type=volume,src='+volume+',dst='+dest+',readonly,volume-nocopy'
            mounts+=['--mount',mount+(',volume-subpath='+sub if sub else '')]
        for key in ('QF_NATIVE_ENGINE_IMAGE','QF_NATIVE_SOURCE_TAG','QF_NATIVE_SOURCE_COMMIT',
                    'QF_NODE_SOURCE_MANIFEST_SHA256','QF_NATIVE_TEST_RESIDENT'):
            mounts+=['--env',key+'='+cfg['guest_env'][key]]
    registered_mount=cfg['mount_contract'].get('/registered-return') if signed_ft11 else None
    registered_volume=registered_mount[0] if registered_mount else None
    script=('try:\n exec(compile('+repr(script)+',"fixed_Host_public_probe","exec"))\n'
        'except SystemExit as stop:\n if stop.code not in (None,0):raise\n'
        'import json\nfrom pathlib import Path\np=json.loads((Path("/qf/config")/'
        +repr(cfg['forward_prepare']['filename'])+').read_bytes())\n'
        +fixed_probe_source(registered_refresh_inputs)+'\n'
        'out={"scope":p.get("execution_commission_read"),"paper_shadow":p.get("paper_shadow"),'
        '"candidate_fee_stage":p.get("candidate_fee_stage",False)}\n'
        'if "generated_return_selection" in p:\n'
        ' if not '+repr(bool(signed_ft11 and registered_volume))+':raise ValueError("HEALTHY_REFRESH_REGISTERED_FT11_REQUIRED")\n'
        ' out["registered_rule"]=registered_refresh_inputs(p,json.loads(Path("/qf/paper-policy/policy.json").read_bytes()),'
        +repr(json.loads(policy)['producer_id'])+','+repr(registered_volume)+')\n out["pairs"]=out["registered_rule"]["pairs"]\n'
        'else:out["pairs"]=sorted(p["commission_observations"])\nprint(json.dumps(out))')
    image=cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'] if signed_ft11 else b['IMAGE']
    raw=b['call'](b['DOCKER']+['run','--rm','--pull','never','--network','none','--read-only',
        '--user','1000:1000','--cap-drop','ALL','--mount',
        'type=volume,src='+dependency['volume']+',dst=/qf/config,readonly,volume-nocopy',*mounts,
        '--entrypoint',b['PYTHON'],image,'-I','-B','-c',script])
    lines=raw.splitlines()
    b['need'](len(lines)==2 and lines[0]==b'FIXED_PUBLIC_CONFIG_VERIFIED',
        'HEALTHY_REFRESH_PUBLIC_CONFIG_CHANGED')
    public=json.loads(lines[1]);scope=public['scope']
    b['need'](type(public['candidate_fee_stage']) is bool,
        'HEALTHY_REFRESH_CANDIDATE_FEE_STAGE_INVALID')
    b['need'](type(scope)is dict and set(scope)=={'account_scope','reader_source_commit'}
        and type(scope['account_scope'])is list and len(scope['account_scope'])==3
        and scope['account_scope'][:2]==['LIVE','binance']
        and all(type(v)is str and v for v in scope['account_scope'])
        and type(scope['reader_source_commit'])is str
        and re.fullmatch('[0-9a-f]{40}',scope['reader_source_commit']),
        'HEALTHY_REFRESH_CURRENT_FEE_SCOPE_REQUIRED')
    declaration=json.loads(policy)
    entry=resident_entry_precheck(b,cfg,actual,policy)
    details = {'producer_id': declaration['producer_id'], 'commission_read': scope, 'pairs': public['pairs'],
        'source_assets': assets, 'resident_entry': entry,
        'candidate_fee_stage': public['candidate_fee_stage']}
    if 'registered_rule' in public:
        details['registered_rule'] = public['registered_rule']
        details['paper_forward_config_sha256'] = cfg['forward_prepare']['sha256']
    else:
        details['trade_horizon'] = json.loads(model)['qf_freqai']['trade_horizon']
    selection = public.get('paper_shadow')
    if isinstance(selection, dict) and 'selection_id' in selection:
        forward = cfg['forward_prepare']
        b['need'](set(selection) == {'selection_id'}
            and isinstance(selection['selection_id'], str)
            and re.fullmatch('[a-f0-9]{64}', selection['selection_id'])
            and forward['filename'] == 'forward_prepare.json', 'HEALTHY_REFRESH_PAPER_SELECTION_CHANGED')
        details['paper_forward_config_sha256'] = forward['sha256']
    return details




def partial_originals():
    """The completed attempt is immutable; later phases are never its preimage."""
    folder=OUT/'R187_FAILED_SELECTED_SUCCESSOR'
    def fixed(path,pin,limit=100000):
        if path.is_symlink()or path.resolve()!=path:raise RuntimeError('PARTIAL_ORIGINAL_ALIAS')
        raw=path.read_bytes()
        if not 0<len(raw)<=limit or sha(raw)!=pin:raise RuntimeError('PARTIAL_ORIGINAL_CHANGED:'+path.name)
        return raw
    raw=fixed(folder/'OWNER_R187_RESUME_INTENT.json',PARTIAL_BINDING['intent_sha256'])
    phasepath=folder/'OWNER_R187_COORDINATED_PHASES.jsonl'
    if phasepath.is_symlink()or phasepath.resolve()!=phasepath:raise RuntimeError('PARTIAL_PHASE_ALIAS')
    with phasepath.open('rb')as source:prefix=source.read(PARTIAL_BINDING['phase_prefix_bytes'])
    if sha(prefix)!=PARTIAL_BINDING['phase_prefix_sha256']:raise RuntimeError('PARTIAL_COMPLETED_PHASES_CHANGED')
    rows=[json.loads(line)for line in prefix.splitlines()]
    required=['OLD_HOST_DETACHED','OLD_CORE_STOPPED','FREEZE_REPLACED','NEW_PLIST','MINI_SWITCHED']
    names=[r['phase']for r in rows if 'phase'in r]
    if any(names.count(n)!=1 for n in required)or [names.index(n)for n in required]!=sorted(names.index(n)for n in required):
        raise RuntimeError('PARTIAL_COMPLETED_PHASES_AMBIGUOUS')
    intent=json.loads(raw);switched=next(r['loaded']for r in rows if r.get('phase')=='MINI_SWITCHED')
    return intent,switched


def partial_evidence_precheck(cfgraw,commands,actual):
    values={}
    for name,pin in PARTIAL_EVIDENCE_PINS.items():
        path=PARTIAL_EVIDENCE_DIR/name
        if path.resolve()!=path or path.is_symlink():raise RuntimeError('PARTIAL_EVIDENCE_ALIAS')
        raw=path.read_bytes()
        if not 0<len(raw)<=100000 or sha(raw)!=pin:raise RuntimeError('PARTIAL_EVIDENCE_CHANGED:'+name)
        values[name]=json.loads(raw)
    config=values['FULL_ACTUAL_COMPARISON_RESULT.json']['pins']['cold841']
    snapshot=json.dumps({k:actual[k]for k in ('Id','Config','HostConfig')},sort_keys=True,indent=2).encode()
    if (sha(snapshot)!=config['inspect_sha256']or sha(cfgraw)!=config['config_sha256']
            or sha(commands)!=config['create_descriptor_sha256']):
        raise RuntimeError('PARTIAL_ACTUAL_CREATION_CHANGED_AFTER_TEST')
    public=values['POSTKEY_T4_PLAN.json']['original_public_pins']
    if public!={'RESIDENT_FIXED.json':sha(cfgraw),'PREPARE_COMMANDS.json':sha(commands)}:
        raise RuntimeError('PARTIAL_POSTKEY_CREATION_SCOPE_CHANGED')
    coverage=values['POSTKEY_ACTUAL_COVERAGE.json']
    required=('cache_http_and_alias','dependencies_and_loop_preflight','key_identity_CA_returned',
        'loaded_execution','research_body_blocked','sidework_entered','source_check','test_stdin_key_installed')
    if (coverage['state']!='POSTKEY_FIRST_EXTERNAL_HTTP_BLOCKED'or coverage['exit']!=0
            or coverage['sent_http']is not False or not all(coverage['stages'].get(k)is True for k in required)):
        raise RuntimeError('PARTIAL_POSTKEY_REQUIRED_BOUNDARY_NOT_PROVED')
    return dict(PARTIAL_EVIDENCE_PINS)


def partial_refresh_precheck(b,pub,consumed_digests):
    """Inspect the observed failed publisher and cold repair; no signer or writes."""
    need=b['need'];profile=PARTIAL_PROFILE;oldrel,newrel=(Path(profile[k])for k in ('old_release','new_release'))
    intent,switched=partial_originals();prior=intent['healthy_refresh']['profile']
    need(all(prior['new_'+k]==profile['old_'+k]for k in ('release','container_id','config_sha256')),
         'PARTIAL_ORIGINAL_SUCCESSOR_CHANGED')
    oldraw,newraw=((p/'RESIDENT_FIXED.json').read_bytes()for p in (oldrel,newrel))
    need(sha(oldraw)==profile['old_config_sha256']and sha(newraw)==profile['new_config_sha256'],'PARTIAL_CONFIG_PINS')
    old,cfg=json.loads(oldraw),json.loads(newraw)
    for p,c in ((oldrel,old),(newrel,cfg)):
        need(p.resolve()==p and sha((p/'resident_host.py').read_bytes())==c['host_tool_sha256']
             and sha((p/'NODE_SOURCE_MANIFEST.json').read_bytes())==c['source_manifest_sha256'],'PARTIAL_HOST_OR_SOURCE_CHANGED')
    allowed={'container_name','creation_commands_sha256','host_tool_sha256','host_render_bindings'}
    need({k:v for k,v in old.items()if k not in allowed}=={k:v for k,v in cfg.items()if k not in allowed},'PARTIAL_UNRELATED_CONFIG_CHANGE')
    need(cfg['source_commit']==PARTIAL_BINDING['source_commit']and cfg['guest_env']==old['guest_env']
         and cfg['mount_contract']==old['mount_contract']and cfg['mount_subpaths']==old['mount_subpaths']
         and len(cfg['mount_contract'])==15,'PARTIAL_SAME_SOURCE_DATA_REQUIRED')
    failed,target,prior8c=(b['inspect'](cid)for cid in (profile['old_container_id'],profile['new_container_id'],prior['old_container_id']))
    need(failed['State']['Status']=='exited'and failed['State']['ExitCode']==1 and not failed['State']['Running']and failed['State']['Pid']==0,'PARTIAL_FAILED_CONTAINER_CHANGED')
    need(prior8c['State']['Status']=='exited'and prior8c['State']['ExitCode']==0 and not prior8c['State']['Running'],'PARTIAL_OLD_PUBLISHER_NOT_QUIET')
    need(target['State']['Status']=='created'and not target['State']['Running']and target['State']['Pid']==0,'PARTIAL_COLD_ALREADY_USED_INSPECT')
    hostraw=(oldrel/'runtime-state/HOST_STATE.json').read_bytes();hold=json.loads(hostraw)
    need(sha(hostraw)==PARTIAL_BINDING['host_state_sha256']and hold['state']=='HOLD_INSPECT_NO_RESTART'
         and type(hold['failures'])is int and hold['failures']==4 and hold['container_id']==profile['old_container_id'],
         'PARTIAL_FAILED_HOST_PREIMAGE_CHANGED')
    plist=b['PLIST'].read_bytes();value=plistlib.loads(plist)
    need(sha(plist)==PARTIAL_BINDING['plist_sha256']and value['ProgramArguments'][1:]==['-I','-B',str(oldrel/'resident_host.py'),'run','--config-sha256',profile['old_config_sha256']],
         'PARTIAL_ORIGINAL_PLIST_CHANGED')
    for actual,c in ((failed,old),(target,cfg)):
        need(actual['Name']=='/'+c['container_name']and {x['Destination']:[x.get('Name'),x['RW']]for x in actual['Mounts']}==c['mount_contract'],'PARTIAL_ACTUAL_NAME_OR_MOUNTS')
        need({x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in actual['HostConfig']['Mounts']}==c['mount_subpaths'],'PARTIAL_ACTUAL_SUBPATHS')
    need(failed['Image']==target['Image'],'PARTIAL_IMAGE_CHANGED')
    comparison=b['compare_container_configs'](failed,target,b['refresh_container_differences'](failed,target,old,cfg,repair_alias=True))
    native_loopback_host_args(target)
    commands=(newrel/'PREPARE_COMMANDS.json').read_bytes();adopted=json.loads((newrel/'ADOPTED_CONTAINER.json').read_bytes())
    need(sha(commands)==cfg['creation_commands_sha256']and adopted=={'container_id':profile['new_container_id'],'creation_commands_sha256':sha(commands)},'PARTIAL_COLD_RECORD_CHANGED')
    evidence=partial_evidence_precheck(newraw,commands,target)
    b['call']([sys.executable,'-I','-B',str(newrel/'resident_host.py'),'verify','--config-sha256',sha(newraw)])
    model=(OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
    policy=(newrel/'NATIVE_TEST_ADOPTION.json').read_bytes()
    need(sha(model)==MODEL_CONFIG and sha(policy)==profile['old_policy_sha256'],'PARTIAL_MODEL_POLICY_CHANGED')
    public=json.loads(b['mounted_probe'](cfg,b['PUBLIC_READ'].replace('MANIFEST_SHA',repr(cfg['source_manifest_sha256'])).replace('OLD_POLICY_SHA',repr(profile['old_policy_sha256']))))
    need(public['model_previous_sha256']==MODEL_CONFIG,'PARTIAL_LOADED_MODEL_CHANGED')
    details=cold_refresh_details(b,newrel,cfg,model,policy,target)
    current=json.loads(runtime_readonly(b,cfg,b['READ_CORE'],isolated=False))
    need(all(current[k]==switched[k]for k in ('job_count','identity_sha256','input_version'))
         and current['source_commit']==PARTIAL_BINDING['source_commit'],'PARTIAL_RESEARCH_IDENTITY_CHANGED')
    # MINI_SWITCHED emits the paused readback after restoring the original bytes.
    need(current['control']==intent['mini']['current']['control'],'PARTIAL_RESTORED_CONTROL_CHANGED')
    need(not current['active']and not current['input_active']and current['reservation_intent']is None
         and not current['research_children']and all(v!='BUSY'for v in current['locks'].values()),'PARTIAL_INFLIGHT_OR_LOCK_BUSY')
    forward=json.loads(runtime_readonly(b,cfg,pub['READ'],json.dumps(consumed_digests).encode()))
    need(type(forward.get('rows'))is list,'PARTIAL_FORWARD_READ_UNKNOWN')
    need(all(r.get('status')=='VERIFIED'and r.get('expired')is True for r in forward['rows']),
         'PARTIAL_CURRENT_OR_UNKNOWN_PUBLICATION_INSPECT')
    return dict(details,state='PARTIAL_PUBLISHER_READONLY_PRECHECKED_NOT_STARTED',profile=profile,
        preflight={'plist_sha256':sha(plist),'host_state_sha256':sha(hostraw),'core':current,'public':public},
        container_comparison=comparison,validation_proofs=evidence,new_container_id=profile['new_container_id'],
        config_sha256=profile['new_config_sha256'],source_commit=cfg['source_commit'],
        original_intent_sha256=PARTIAL_BINDING['intent_sha256'],forward_rows=forward['rows'],
        financial_write=False,host_started=False)


def partial_refresh_switch(check,*,b,pub,consumed_digests,hub_paused_original,confirmed_hub_pause_sha256,emit):
    """Original explicit Owner coordinator only; never repeat hold/freeze/control."""
    need=b['need'];now=partial_refresh_precheck(b,pub,consumed_digests)
    fields=('profile','preflight','new_container_id','config_sha256','source_commit','forward_rows','original_intent_sha256')
    need(all(now[k]==check[k]for k in fields),'PARTIAL_CHANGED_AFTER_PREFLIGHT')
    need(type(hub_paused_original)is bytes and sha(hub_paused_original)==confirmed_hub_pause_sha256,
         'PARTIAL_ORIGINAL_COORDINATOR_HELD_FRAME_REQUIRED')
    frame=json.loads(hub_paused_original)
    need(frame['state']=='HUB_HELD_READY_FOR_EXISTING_MINI'and all(frame[k]is True for k in
         ('parent_stopped','child_quiet','entries_closed','start_fence_armed','intake_ready'))
         and frame.get('child_managing')is False,'PARTIAL_ROOT_HOLD_NOT_CONFIRMED')
    profile=now['profile'];oldrel=Path(profile['old_release']);newrel=Path(profile['new_release'])
    # Only detach the known exhausted Host. Its failure file is left untouched.
    label='gui/'+str(os.getuid())+'/com.quant-fabric.research01'
    loaded=subprocess.run(['/bin/launchctl','print',label],capture_output=True,timeout=5)
    if loaded.returncode==0:
        need(str(oldrel/'resident_host.py').encode()in loaded.stdout and profile['old_config_sha256'].encode()in loaded.stdout,
             'PARTIAL_LOADED_HOST_CHANGED')
        b['call'](['/bin/launchctl','bootout','gui/'+str(os.getuid()),str(b['PLIST'])])
    else:need(b'Could not find service'in loaded.stderr,'PARTIAL_HOST_LOAD_STATE_UNKNOWN')
    detached=subprocess.run(['/bin/launchctl','print',label],capture_output=True,timeout=5)
    need(detached.returncode!=0 and b'Could not find service'in detached.stderr,'PARTIAL_FAILED_HOST_NOT_DETACHED')
    emit(json.dumps({'phase':'PARTIAL_OLD_FAILED_HOST_DETACHED'}))
    path=b['PLIST'];before=path.read_bytes();need(sha(before)==now['preflight']['plist_sha256'],'PARTIAL_PLIST_CAS')
    value=plistlib.loads(before);value['ProgramArguments'][3]=str(newrel/'resident_host.py')
    value['ProgramArguments'][-1]=profile['new_config_sha256']
    value['StandardOutPath']=str(newrel/'launchagent.stdout');value['StandardErrorPath']=str(newrel/'launchagent.stderr')
    raw=plistlib.dumps(value,sort_keys=True);tmp=path.with_name('.'+path.name+'.r418.tmp')
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,path.stat().st_mode&0o777)
    with os.fdopen(fd,'wb')as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    os.replace(tmp,path);fd=os.open(path.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
    emit(json.dumps({'phase':'PARTIAL_NEW_PLIST','plist_sha256':sha(raw)}))
    b['call'](['/bin/launchctl','bootstrap','gui/'+str(os.getuid()),str(path)])
    emit(json.dumps({'phase':'PARTIAL_NEW_HOST_BOOTSTRAP_REQUESTED'}))
    until=time.monotonic()+60
    while True:
        if b['inspect'](profile['new_container_id'])['State']['Running']:
            current=b['probe'](profile['new_container_id'])
            if all(current[k]==now['preflight']['core'][k]for k in ('job_count','identity_sha256','input_version','control','source_commit')):break
        need(time.monotonic()<until,'PARTIAL_START_UNKNOWN_INSPECT_NO_REPLAY');time.sleep(2)
    intent,_=partial_originals();old8c=intent['healthy_refresh']['profile']['old_container_id']
    need(not b['inspect'](old8c)['State']['Running']and not b['inspect'](profile['old_container_id'])['State']['Running'],'PARTIAL_SINGLE_PUBLISHER_REQUIRED')
    need(sha((oldrel/'runtime-state/HOST_STATE.json').read_bytes())==now['preflight']['host_state_sha256'],
         'PARTIAL_FAILURE_ORIGINAL_CHANGED')
    result={'state':'PARTIAL_MINI_STARTED_ORIGINAL_RECEIPT_CONTINUATION_REQUIRED',
        'new_container_id':profile['new_container_id'],'config_sha256':profile['new_config_sha256']}
    emit(json.dumps({'phase':'PARTIAL_MINI_SWITCHED','loaded':current}));return result


def finish_failed_start(check,*,emit):
    """Owner continuation: replace the failed pre-key release, preserving its failure."""
    b=base();need=b['need'];now=failed_start_precheck()
    need(now==check,'PARTIAL_SWITCH_CHANGED_AFTER_PREFLIGHT')
    p=b['PLIST'];raw=p.read_bytes();v=plistlib.loads(raw)
    need(sha(raw)==check['plist_sha256'],'PROBE_PLIST_CAS')
    cfg=json.loads((TARGET/'RESIDENT_FIXED.json').read_bytes())
    original=base64.b64decode(check['current']['control']);paused=json.loads(original);paused['pause_new']=True;paused_raw=b['wire'](paused)
    model=(OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
    policy=(OUT/'R258_ENTRYPOINT_REPAIR/NATIVE_TEST_BINDING_R258.json').read_bytes()
    need(sha(model)==MODEL_CONFIG and sha(policy)==check['target']['policy_sha256'],'PROBE_FREEZE_INPUT_CHANGED')
    gone=subprocess.run(['/bin/launchctl','print','gui/'+str(os.getuid())+'/com.quant-fabric.research01'],capture_output=True,timeout=5)
    need(gone.returncode!=0 and b'Could not find service'in gone.stderr,'FAILED_HOST_STILL_LOADED_INSPECT')
    need(sha((NEW/'runtime-state/HOST_STATE.json').read_bytes())==check['host_state_sha256'],'ORIGINAL_FAILURE_CHANGED')
    emit(json.dumps({'phase':'FAILED_PREKEY_HOST_ALREADY_DETACHED_ORIGINAL_HOLD_PRESERVED'}))
    need(b['inspect'](NEW_ID)['State']['Status']=='exited'and not b['inspect'](OLD_ID)['State']['Running'],
        'PROBE_ORIGINAL_STATE_CHANGED')
    old_cfg=json.loads((NEW/'RESIDENT_FIXED.json').read_bytes())
    data=b['wire']({'paused_control_sha256':sha(paused_raw),'files':{
        'forward-model-public-config.json':{'expected_sha256':sha(model),'after':base64.b64encode(model).decode(),'after_sha256':sha(model),'mode':0o644},
        'native_test_adoption.json':{'expected_sha256':old_cfg['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'],
            'after':base64.b64encode(policy).decode(),'after_sha256':sha(policy),'mode':0o600}}})
    changed=json.loads(b['mounted_probe'](cfg,b['FREEZE_CAS'],data,write=True))
    need(changed=={'state':'TWO_PUBLIC_FREEZE_FILES_CAS_REPLACED','sha256':{
        'forward-model-public-config.json':sha(model),'native_test_adoption.json':sha(policy)}},'PROBE_FREEZE_READBACK_UNKNOWN')
    need(p.read_bytes()==raw,'PROBE_PLIST_CHANGED_BEFORE_PUBLISH')
    v['ProgramArguments']=[v['ProgramArguments'][0],'-I','-B',str(TARGET/'resident_host.py'),'run','--config-sha256',TARGET_CONFIG]
    v['StandardOutPath']=str(TARGET/'launchagent.stdout');v['StandardErrorPath']=str(TARGET/'launchagent.stderr')
    tmp=p.with_name('.'+p.name+'.r258.tmp')
    with tmp.open('xb')as f:os.fchmod(f.fileno(),p.stat().st_mode&0o777);f.write(plistlib.dumps(v,sort_keys=True));f.flush();os.fsync(f.fileno())
    os.replace(tmp,p);fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
    b['call'](['/bin/launchctl','bootstrap','gui/'+str(os.getuid()),str(p)])
    emit(json.dumps({'phase':'RESIDENT_LOADER_REPAIR_BOOTSTRAPPED'}));until=time.monotonic()+60
    while True:
        if b['inspect'](TARGET_ID)['State']['Running']:
            loaded=b['probe'](TARGET_ID)
            if b['boundary'](loaded):break
        need(time.monotonic()<until,'PARTIAL_SWITCH_RESTART_UNKNOWN_INSPECT');time.sleep(2)
    need(not b['inspect'](OLD_ID)['State']['Running']and not b['inspect'](NEW_ID)['State']['Running']and loaded['source_commit']==TARGET_SOURCE and
         all(loaded[k]==check['current'][k]for k in('job_count','identity_sha256','input_version')),
         'PARTIAL_SWITCH_TASK_IDENTITY_CHANGED')
    need(base64.b64decode(loaded['control'])==paused_raw,'PARTIAL_SWITCH_CONTROL_CHANGED')
    need(sha((NEW/'runtime-state/HOST_STATE.json').read_bytes())==check['host_state_sha256'],'ORIGINAL_FAILURE_CHANGED')
    b['control'](TARGET_ID,paused_raw,original)
    result={'state':'R187_MODEL_SOURCE_MOUNT_REPAIRED','new_container_id':TARGET_ID,
            'old_container_id':OLD_ID,'completed_stages_not_repeated':True}
    emit(json.dumps(result));return result
