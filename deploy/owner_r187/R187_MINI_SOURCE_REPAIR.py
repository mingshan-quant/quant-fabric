"""Fixed mount repair for the inspected, partially completed Owner R187 action.

Import and precheck are read-only. repair() is called only by Owner continuation:
one task boundary, same data/execution policy, aligned analysis reader and the
correct read-only inference source mount. Historical model sources stay intact.
"""
from pathlib import Path
import base64,hashlib,json,os,plistlib,runpy,time

OUT=Path(__file__).resolve().parent
OLD=Path('/Users/macmini/.local/state/quant-fabric/releases/r55-mini-frozen-checkpoint-20261112-r187')
NEW=Path('/Users/macmini/.local/state/quant-fabric/releases/r55-mini-source-binding-20261113-r246')
OLD_ID='f2ffda2c87fda49afcf325d69ce75f98d530e0bca564c31cbfff676ac47f2300'
NEW_ID='da7bb48f04aaa162b8e9b939322ee038f1b6faad16443ed89834a99bd4dc3e82'
OLD_CONFIG='f2c99f9eeb2156fbe92d7296fa14f8bb3a018eb77c5ffbbeaa47ca83b226d4ce'
NEW_CONFIG='8bc705a5a6289f67d9424baa2afdd63f20d0fe6f0ee80b3749670f03ad9a5321'
NEW_SOURCE='623f5ca8606ee8bd943581096b5f993ec9906255'
MODEL_SOURCE='qf-r231-paper-code-542428f4'
MODEL_CONFIG='0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71'
FAILED_START_INTENT='e3740f3f569edac0ce353c4d1316a64f92e25cc1c03ffd7592ea52e4f0a48033'
FAILED_HOST_STATE='6ebc3640ed3ae58b4b13c8132702bf62f1b979fb4936151130e34e8420541270'
sha=lambda b:hashlib.sha256(b).hexdigest()


def base():
    p=OUT/'R187_MINI_OWNER_SWITCH_DRAFT.py'
    if sha(p.read_bytes())!='3a20ea8eda2a5b54f2da1028d1776bc61fdd8792c565f42a8a1ea52e7a6c96d0':
        raise RuntimeError('ORIGINAL_MINI_OPERATOR_CHANGED')
    return runpy.run_path(str(p),run_name='r187_source_repair_import')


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


def precheck():
    b=base();need=b['need'];call=b['call'];p=b['PLIST'];raw=p.read_bytes();v=plistlib.loads(raw)
    need(v['ProgramArguments'][1:]==['-I','-B',str(OLD/'resident_host.py'),'run','--config-sha256',OLD_CONFIG],
         'ACTUAL_R187_HOST_CHANGED')
    configs=[]
    for release,pin in((OLD,OLD_CONFIG),(NEW,NEW_CONFIG)):
        cr=(release/'RESIDENT_FIXED.json').read_bytes();need(sha(cr)==pin,'FIXED_REPAIR_CONFIG_CHANGED');c=json.loads(cr)
        need(sha((release/'resident_host.py').read_bytes())==c['host_tool_sha256'],'HOST_SOURCE_CHANGED')
        need(sha((release/'NODE_SOURCE_MANIFEST.json').read_bytes())==c['source_manifest_sha256'],'CORE_SOURCE_CHANGED')
        call([v['ProgramArguments'][0],'-I','-B',str(release/'resident_host.py'),'verify','--config-sha256',pin])
        configs.append(c)
    old,new=configs
    ignored={'container_name','creation_commands_sha256','host_tool_sha256','host_render_bindings','mount_contract',
             'guest_env','source_commit','source_manifest_sha256','host_source_commit','host_source_tag'}
    need({k:x for k,x in old.items()if k not in ignored}=={k:x for k,x in new.items()if k not in ignored},'UNRELATED_REPAIR_CONFIG_CHANGE')
    wanted=dict(old['mount_contract']);wanted['/opt/qf']=[MODEL_SOURCE,False]
    wanted['/qf/runtime']=['qf-r55-mini-source-623f5ca8-r246',False]
    need(new['mount_contract']==wanted,'ONLY_MODEL_SOURCE_MOUNT_MAY_CHANGE')
    expected_host=(OLD/'resident_host.py').read_bytes()
    for k in ('container_name','source_commit','source_manifest_sha256'):
        expected_host=expected_host.replace(old[k].encode(),new[k].encode())
    need((NEW/'resident_host.py').read_bytes()==expected_host,'UNRELATED_HOST_CHANGE')
    need(new['source_commit']==new['host_source_commit']==NEW_SOURCE,'REPAIR_SOURCE_BINDING')
    actual=[]
    for cid,c,expected in((OLD_ID,old,'running'),(NEW_ID,new,'created')):
        a=b['inspect'](cid)
        need(a['State']['Status']==expected and a['Name']=='/'+c['container_name'],'REPAIR_CONTAINER_STATE_CHANGED')
        need({x['Destination']:[x.get('Name'),x['RW']]for x in a['Mounts']}==c['mount_contract'],'ACTUAL_REPAIR_MOUNTS_CHANGED')
        need({x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in a['HostConfig']['Mounts']}==c['mount_subpaths'],
             'ACTUAL_REPAIR_SUBPATHS_CHANGED')
        env=dict(x.split('=',1)for x in a['Config']['Env'])
        need({k:x for k,x in env.items()if k.startswith('QF_')}=={k:x for k,x in c['guest_env'].items()if k.startswith('QF_')},
             'ACTUAL_REPAIR_ENV_CHANGED')
        cmd=(Path(OLD if cid==OLD_ID else NEW)/'PREPARE_COMMANDS.json').read_bytes()
        need(sha(cmd)==c['creation_commands_sha256'],'REPAIR_CREATE_DESCRIPTOR_CHANGED')
        adopted=json.loads((Path(OLD if cid==OLD_ID else NEW)/'ADOPTED_CONTAINER.json').read_bytes())
        need(adopted['container_id']==cid and adopted['creation_commands_sha256']==c['creation_commands_sha256'],
             'REPAIR_CONTAINER_RECORD_CHANGED')
        actual.append(a)
    left,right=actual
    need(left['Image']==right['Image'],'REPAIR_IMAGE_CHANGED')
    for k in ('Image','Cmd','Entrypoint','User','OpenStdin','Tty'):
        need(left['Config'].get(k)==right['Config'].get(k),'REPAIR_COMMAND_CHANGED')
    for k in ('NetworkMode','ReadonlyRootfs','Privileged','CapDrop','CapAdd','RestartPolicy','Memory','NanoCpus','PidsLimit'):
        need(left['HostConfig'].get(k)==right['HostConfig'].get(k),'REPAIR_ISOLATION_CHANGED')
    assets=source_volume_precheck(b,new,right)
    public="from pathlib import Path;import hashlib,json;print(json.dumps({n:hashlib.sha256((Path('/qf/runtime')/n).read_bytes()).hexdigest()for n in ['config/forward_prepare.json','freeze/forward-model-public-config.json','freeze/native_test_adoption.json']}))"
    observed=json.loads(call(b['DOCKER']+['exec',OLD_ID,b['PYTHON'],'-I','-B','-c',public]))
    need(observed=={'config/forward_prepare.json':old['forward_prepare']['sha256'],
        'freeze/forward-model-public-config.json':'0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71',
        'freeze/native_test_adoption.json':old['guest_env']['QF_NATIVE_TEST_POLICY_SHA256']},'REPAIR_PUBLIC_INPUTS_CHANGED')
    policy=(OUT/'R246_R187_OWNER_RESUME/NATIVE_TEST_BINDING_R246.json').read_bytes()
    original=(OUT/'R187_NEXT_NATIVE_TEST_ADOPTION.json').read_bytes()
    before=json.loads(original);after=json.loads(policy)
    need(sha(original)==old['guest_env']['QF_NATIVE_TEST_POLICY_SHA256']and
         sha(policy)==new['guest_env']['QF_NATIVE_TEST_POLICY_SHA256']and
         after==dict(before,source_manifest_sha256=new['source_manifest_sha256']),'ONLY_CORE_MANIFEST_BINDING_MAY_CHANGE')
    current=b['probe'](OLD_ID)
    return {'state':'MINI_SOURCE_MOUNT_REPAIR_READONLY_READY','plist_sha256':sha(raw),
            'old_container_id':OLD_ID,'new_container_id':NEW_ID,'new_config_sha256':NEW_CONFIG,'current':current,
            'source_assets':assets}


def repair(check,*,emit):
    if check.get('resume_existing'):return finish_failed_start(check,emit=emit)
    b=base();need=b['need'];call=b['call'];now=precheck()

    need(now['plist_sha256']==check['plist_sha256'],'PLIST_CHANGED_AFTER_PREFLIGHT')
    p=b['PLIST'];raw=p.read_bytes();v=plistlib.loads(raw)
    config_raw=(NEW/'RESIDENT_FIXED.json').read_bytes();cfg=json.loads(config_raw)
    model=(OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
    policy=(OUT/'R246_R187_OWNER_RESUME/NATIVE_TEST_BINDING_R246.json').read_bytes()
    old_policy=(OUT/'R187_NEXT_NATIVE_TEST_ADOPTION.json').read_bytes()
    need(sha(config_raw)==NEW_CONFIG and sha(model)==MODEL_CONFIG and
         sha(policy)==cfg['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'] and
         json.loads(policy)==dict(json.loads(old_policy),source_manifest_sha256=cfg['source_manifest_sha256']),
         'REPAIR_PUBLIC_INPUTS_CHANGED_BEFORE_PAUSE')
    original=base64.b64decode(now['current']['control']);paused=json.loads(original)
    need(set(paused)=={'schema_version','pause_new','pause_upload'}and paused['schema_version']==1,'ORIGINAL_RESEARCH_CONTROL')
    need(paused['pause_upload']is False,'UPLOAD_PAUSED_INSPECT_BEFORE_REPAIR')
    paused['pause_new']=True;paused_raw=b['wire'](paused)
    b['control'](OLD_ID,original,paused_raw)
    emit(json.dumps({'phase':'R187_SOURCE_REPAIR_PAUSE','original_control':base64.b64encode(original).decode()}))
    until=time.monotonic()+135
    while True:
        stable=b['probe'](OLD_ID)
        if b['boundary'](stable):break
        need(time.monotonic()<until,'SOURCE_REPAIR_BOUNDARY_NOT_READY_INSPECT');time.sleep(2)
    need(p.read_bytes()==raw,'PLIST_CAS_BEFORE_REPAIR')
    call(['/bin/launchctl','bootout','gui/'+str(os.getuid()),str(p)])
    emit(json.dumps({'phase':'SOURCE_REPAIR_OLD_HOST_DETACHED'}))
    call(b['DOCKER']+['kill','--signal=TERM',OLD_ID]);emit(json.dumps({'phase':'SOURCE_REPAIR_TERM_SENT'}));until=time.monotonic()+70
    while b['inspect'](OLD_ID)['State']['Running']:
        need(time.monotonic()<until,'SOURCE_REPAIR_OLD_CORE_EXIT_UNKNOWN');time.sleep(2)
    stopped=b['inspect'](OLD_ID)['State']
    need(stopped['Status']=='exited'and stopped['ExitCode']==0,'SOURCE_REPAIR_OLD_CORE_NOT_CLEAN')
    need(b['inspect'](NEW_ID)['State']['Status']=='created','SOURCE_REPAIR_NEW_ALREADY_STARTED')
    emit(json.dumps({'phase':'SOURCE_REPAIR_OLD_CORE_STOPPED'}))
    need((NEW/'RESIDENT_FIXED.json').read_bytes()==config_raw and
         (OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()==model and
         (OUT/'R246_R187_OWNER_RESUME/NATIVE_TEST_BINDING_R246.json').read_bytes()==policy,
         'REPAIR_PUBLIC_INPUTS_CHANGED_AFTER_BOUNDARY')
    data=b['wire']({'paused_control_sha256':sha(paused_raw),'files':{
        'forward-model-public-config.json':{'expected_sha256':sha(model),'after':base64.b64encode(model).decode(),
            'after_sha256':sha(model),'mode':0o644},
        'native_test_adoption.json':{'expected_sha256':sha(old_policy),
            'after':base64.b64encode(policy).decode(),'after_sha256':sha(policy),'mode':0o600}}})
    changed=json.loads(b['mounted_probe'](cfg,b['FREEZE_CAS'],data,write=True))
    need(changed=={'state':'TWO_PUBLIC_FREEZE_FILES_CAS_REPLACED','sha256':{
        'forward-model-public-config.json':sha(model),'native_test_adoption.json':sha(policy)}},'PUBLIC_FREEZE_CAS_READBACK_UNKNOWN')
    emit(json.dumps({'phase':'CORE_MANIFEST_BINDING_UPDATED','public':changed}))
    need(p.read_bytes()==raw,'PLIST_CAS_BEFORE_REPLACE')
    v['ProgramArguments']=[v['ProgramArguments'][0],'-I','-B',str(NEW/'resident_host.py'),'run','--config-sha256',NEW_CONFIG]
    v['StandardOutPath']=str(NEW/'launchagent.stdout');v['StandardErrorPath']=str(NEW/'launchagent.stderr')
    target=plistlib.dumps(v,sort_keys=True);tmp=p.with_name('.'+p.name+'.r246.tmp')
    with tmp.open('xb')as f:os.fchmod(f.fileno(),p.stat().st_mode&0o777);f.write(target);f.flush();os.fsync(f.fileno())
    os.replace(tmp,p);fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
    emit(json.dumps({'phase':'SOURCE_REPAIR_NEW_PLIST_PUBLISHED'}))
    call(['/bin/launchctl','bootstrap','gui/'+str(os.getuid()),str(p)]);emit(json.dumps({'phase':'SOURCE_REPAIR_BOOTSTRAPPED'}));until=time.monotonic()+40
    while True:
        if b['inspect'](NEW_ID)['State']['Running']:
            loaded=b['probe'](NEW_ID)
            if b['boundary'](loaded):break
        need(time.monotonic()<until,'SOURCE_REPAIR_NEW_CORE_READBACK_UNKNOWN');time.sleep(2)
    need(not b['inspect'](OLD_ID)['State']['Running'],'SOURCE_REPAIR_SINGLE_CORE')
    need(loaded['source_commit']==NEW_SOURCE and all(loaded[k]==stable[k]for k in('job_count','identity_sha256','input_version')),
         'SOURCE_REPAIR_TASK_IDENTITY_CHANGED')
    b['control'](NEW_ID,paused_raw,original)
    result={'state':'R187_MODEL_SOURCE_MOUNT_REPAIRED','old_container_id':OLD_ID,'new_container_id':NEW_ID,
            'config_sha256':NEW_CONFIG,'job_count':loaded['job_count'],'identity_sha256':loaded['identity_sha256']}
    emit(json.dumps(result));return result

def failed_start_precheck():
    """Inspect the exact Owner attempt that failed before the container entrypoint."""
    b=base();need=b['need'];raw=(OUT/'OWNER_R187_RESUME_INTENT.json').read_bytes()
    need(sha(raw)==FAILED_START_INTENT,'ORIGINAL_RESUME_INTENT_CHANGED')
    original=json.loads(raw);cfg_raw=(NEW/'RESIDENT_FIXED.json').read_bytes();cfg=json.loads(cfg_raw)
    need(sha(cfg_raw)==NEW_CONFIG,'FIXED_REPAIR_CONFIG_CHANGED')
    p=b['PLIST'];plist_raw=p.read_bytes();v=plistlib.loads(plist_raw)
    need(v['ProgramArguments'][1:]==['-I','-B',str(NEW/'resident_host.py'),'run','--config-sha256',NEW_CONFIG],
         'PARTIAL_SWITCH_PLIST_CHANGED')
    need(sha((NEW/'resident_host.py').read_bytes())==cfg['host_tool_sha256'],'HOST_SOURCE_CHANGED')
    old,new=b['inspect'](OLD_ID),b['inspect'](NEW_ID)
    need(old['State']['Status']=='exited'and old['State']['ExitCode']==0 and
         new['State']['Status']=='created'and not new['State']['Running'],'PARTIAL_SWITCH_STATE_CHANGED')
    need(new['Name']=='/'+cfg['container_name'] and
         {x['Destination']:[x.get('Name'),x['RW']]for x in new['Mounts']}==cfg['mount_contract'],
         'PARTIAL_SWITCH_MOUNTS_CHANGED')
    need({x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in new['HostConfig']['Mounts']}==cfg['mount_subpaths'],
         'PARTIAL_SWITCH_SUBPATH_CHANGED')
    assets=source_volume_precheck(b,cfg,new)
    host=NEW/'runtime-state/HOST_STATE.json';host_raw=host.read_bytes();state=json.loads(host_raw)
    need(sha(host_raw)==FAILED_HOST_STATE,'ORIGINAL_HOST_FAILURE_CHANGED')
    need(state['state']=='HOLD_INSPECT_NO_RESTART'and state['reason']=='post_client_exit_transition_unknown'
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
    return {'state':'FAILED_START_RECOVERED_READONLY','resume_existing':True,'new_container_id':NEW_ID,
            'old_container_id':OLD_ID,'plist_sha256':sha(plist_raw),'host_state_sha256':sha(host_raw),
            'current':original['mini']['current'],'source_assets':assets}

def finish_failed_start(check,*,emit):
    """Owner continuation only: restart the inspected Host, never repeat the switch."""
    b=base();need=b['need'];now=failed_start_precheck()
    need(now==check,'PARTIAL_SWITCH_CHANGED_AFTER_PREFLIGHT')
    host=NEW/'runtime-state/HOST_STATE.json';raw=host.read_bytes();state=json.loads(raw)
    need(sha(raw)==check['host_state_sha256'],'HOST_HOLD_CAS')
    # Preserve generation/log history. Clear only the inspected supervisor hold;
    # no business ledger, original intent, freeze, or transaction state is reset.
    emit(json.dumps({'phase':'FAILED_START_HOST_HOLD_ORIGINAL','original':state}))
    state.update(state='INSPECTED_MOUNT_REPAIR_READY',reason='source_skeleton_verified')
    helper=runpy.run_path(str(NEW/'resident_host.py'),run_name='r254_host_import')
    helper['atomic'](host, state)
    b['call'](['/bin/launchctl','kickstart','gui/'+str(os.getuid())+'/com.quant-fabric.research01'])
    emit(json.dumps({'phase':'FAILED_START_SAME_HOST_RESTART_REQUESTED'}));until=time.monotonic()+60
    while True:
        if b['inspect'](NEW_ID)['State']['Running']:
            loaded=b['probe'](NEW_ID)
            if b['boundary'](loaded):break
        need(time.monotonic()<until,'PARTIAL_SWITCH_RESTART_UNKNOWN_INSPECT');time.sleep(2)
    need(not b['inspect'](OLD_ID)['State']['Running'] and loaded['source_commit']==NEW_SOURCE and
         all(loaded[k]==check['current'][k]for k in('job_count','identity_sha256','input_version')),
         'PARTIAL_SWITCH_TASK_IDENTITY_CHANGED')
    original=base64.b64decode(check['current']['control'])
    paused=json.loads(original);paused['pause_new']=True;paused_raw=b['wire'](paused)
    need(base64.b64decode(loaded['control'])==paused_raw,'PARTIAL_SWITCH_CONTROL_CHANGED')
    b['control'](NEW_ID,paused_raw,original)
    result={'state':'R187_MODEL_SOURCE_MOUNT_REPAIRED','new_container_id':NEW_ID,
            'old_container_id':OLD_ID,'completed_stages_not_repeated':True}
    emit(json.dumps(result));return result
