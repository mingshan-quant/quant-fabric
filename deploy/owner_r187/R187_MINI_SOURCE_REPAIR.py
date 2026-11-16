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
SWITCH_COMPARISON_SHA256='8b386b0eb9d12388bf21a91e59e1f6c9aa030ba651e43efa7c45e081b9a1963e'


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
    actual={p.relative_to(root).as_posix()for d in('producer','runner','dashboard')
        for p in(root/d).rglob('*')if p.is_file()or p.is_symlink()}
    need(actual==set(manifest['files']),'SOURCE_FILE_SET_CHANGED')
    public={'public-cache/ledger.json':cfg['guest_env']['QF_PUBLIC_CACHE_LEDGER_SHA256'],
        'public-cache/exchangeInfo.json':cfg['guest_env']['QF_PUBLIC_METADATA_SHA256'],
        'public-data/public_metadata/exchangeInfo.json':cfg['guest_env']['QF_PUBLIC_METADATA_SHA256']}
    for name,pin in public.items():
        need(hashlib.sha256(read(name)).hexdigest()==pin,'SOURCE_PUBLIC_ASSET_CHANGED:'+name)
    return {'state':'SOURCE_VOLUME_READONLY_READY','mountpoint_directories':directories,
        'source_files':len(manifest['files']),'manifest_sha256':cfg['source_manifest_sha256'],'public_assets':public}


def source_volume_precheck(b,cfg,actual):
    """Mount only the existing source read-only; no resident entrypoint or signer."""
    import inspect
    volume=cfg['mount_contract']['/qf/runtime'][0]
    b['call'](b['DOCKER']+['volume','inspect',volume])
    public_cfg={k:cfg[k]for k in('mount_contract','source_commit','source_manifest_sha256')}
    public_cfg['guest_env']={k:cfg['guest_env'][k]for k in('QF_PUBLIC_CACHE_LEDGER_SHA256','QF_PUBLIC_METADATA_SHA256')}
    script=inspect.getsource(source_assets)+'\nprint(__import__("json").dumps(source_assets("/code",'+repr(public_cfg)+','+repr(list(actual['HostConfig']['Tmpfs']))+')))'
    return json.loads(b['call'](b['DOCKER']+['run','--rm','--pull','never','--platform','linux/arm64',
        '--network','none','--read-only','--user','1000:1000','--cap-drop','ALL',
        '--memory','128m','--pids-limit','16','--mount','type=volume,src='+volume+',dst=/code,volume-subpath=runtime,readonly',
        '--entrypoint',b['PYTHON'],cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'],'-I','-B','-c',script]))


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
    for key,value in cfg['guest_env'].items():args+=['--env',key+'='+value]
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
    assets=source_volume_precheck(b,cfg,actual)
    host=runpy.run_path(str(target/'resident_host.py'),run_name='r187_refresh_host_readonly')
    dependency,script=host['configuration_probe'](cfg)
    b['call'](b['DOCKER']+['volume','inspect',dependency['volume']])
    # The original Host probe verifies all public configuration bytes first.
    # Expose only the existing current-fee scope and pair names to the caller.
    script=('try:\n exec(compile('+repr(script)+',"fixed_Host_public_probe","exec"))\n'
        'except SystemExit as stop:\n if stop.code not in (None,0):raise\n'
        'import json\nfrom pathlib import Path\np=json.loads((Path("/qf/config")/'
        +repr(cfg['forward_prepare']['filename'])+').read_bytes())\n'
        'print(json.dumps({"scope":p.get("execution_commission_read"),'
        '"pairs":sorted(p["commission_observations"])}))')
    raw=b['call'](b['DOCKER']+['run','--rm','--pull','never','--network','none','--read-only',
        '--user','1000:1000','--cap-drop','ALL','--mount',
        'type=volume,src='+dependency['volume']+',dst=/qf/config,readonly',
        '--entrypoint',b['PYTHON'],b['IMAGE'],'-I','-B','-c',script])
    lines=raw.splitlines()
    b['need'](len(lines)==2 and lines[0]==b'FIXED_PUBLIC_CONFIG_VERIFIED',
        'HEALTHY_REFRESH_PUBLIC_CONFIG_CHANGED')
    public=json.loads(lines[1]);scope=public['scope']
    b['need'](type(scope)is dict and set(scope)=={'account_scope','reader_source_commit'}
        and type(scope['account_scope'])is list and len(scope['account_scope'])==3
        and scope['account_scope'][:2]==['LIVE','binance']
        and all(type(v)is str and v for v in scope['account_scope'])
        and type(scope['reader_source_commit'])is str
        and re.fullmatch('[0-9a-f]{40}',scope['reader_source_commit']),
        'HEALTHY_REFRESH_CURRENT_FEE_SCOPE_REQUIRED')
    declaration=json.loads(policy)
    entry=resident_entry_precheck(b,cfg,actual,policy)
    return {'state':'HEALTHY_PUBLISHER_COLD_REFRESH_READONLY_READY','profile':profile,
        'preflight':check,'new_container_id':profile['new_container_id'],
        'config_sha256':profile['new_config_sha256'],'source_commit':cfg['source_commit'],
        'producer_id':declaration['producer_id'],'commission_read':scope,'pairs':public['pairs'],
        'trade_horizon':json.loads(model)['qf_freqai']['trade_horizon'],
        'source_assets':assets,'resident_entry':entry,'financial_write':False,'host_started':False}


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
