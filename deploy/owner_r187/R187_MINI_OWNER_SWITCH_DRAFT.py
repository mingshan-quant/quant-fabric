"""OFFLINE DRAFT, NOT EXECUTED. Main must integrate/check in the real environment.

R178/R151 original control -> boundary -> Host bootout -> Core TERM -> public
freeze CAS -> plist -> bootstrap. No SSH, account action, key-value read, data
copy, new service or blind rollback. Hub pause semantics belong to the coordinator:
pass its exact already-validated output and a separately fixed expected SHA.
Running this file ONLY calls readonly mini_preflight; switching is an imported
function for the single Owner coordinator, never an automatic import side effect.
"""
from pathlib import Path
import base64,hashlib,json,os,plistlib,re,subprocess,time

OUT=Path(__file__).resolve().parent
OLD=Path('/Users/macmini/.local/state/quant-fabric/releases/r55-mini-forward-prepare-20261112-r178')
NEW=Path('/Users/macmini/.local/state/quant-fabric/releases/r55-mini-frozen-checkpoint-20261112-r187')
PLIST=Path('/Users/macmini/Library/LaunchAgents/com.quant-fabric.research01.plist')
DOCKER=['/Users/macmini/.local/bin/docker','--context','colima-quant-fabric']
LABEL='com.quant-fabric.research01'
OLD_ID='84bdcbc3d552b3c1bed81285b40a5cd40522048ab7f224a3374dcf798c6d7217'
NEW_ID='f2ffda2c87fda49afcf325d69ce75f98d530e0bca564c31cbfff676ac47f2300'
OLD_POLICY_SHA='b5bc2cdcc485ac83db7fe33dd073e052d116db6c8daa95689189ac11293ddd94'
NEW_CONFIG_SHA='f2c99f9eeb2156fbe92d7296fa14f8bb3a018eb77c5ffbbeaa47ca83b226d4ce'
DATA_VOLUME='qf-r55-dc1057d530bad276a572-data'
ORIGINALS=Path('/Users/macmini/.local/state/quant-fabric/R51-20261029/working/owner-live-20261106/OWNER_DIRECT_P0_20261108/R106_BOOT_RECOVERY_READBACK')
IMAGE='freqtradeorg/freqtrade@sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c'
PYTHON='/usr/local/bin/python3.14'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def wire(value):return(json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def need(ok,reason):
    if not ok:raise RuntimeError(reason)
def call(argv,data=None,timeout=30):
    try:r=subprocess.run(argv,input=data,capture_output=True,timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(json.dumps({'argv':argv,'timeout':timeout,'result':'UNKNOWN_INSPECT','stdout':(exc.stdout or b'').decode('utf-8','replace'),'stderr':(exc.stderr or b'').decode('utf-8','replace')},ensure_ascii=False))from None
    if r.returncode:raise RuntimeError(json.dumps({'argv':argv,'rc':r.returncode,'stdout':r.stdout.decode('utf-8','replace'),'stderr':r.stderr.decode('utf-8','replace')},ensure_ascii=False))
    return r.stdout

def inspect(cid):
    rows=json.loads(call(DOCKER+['inspect',cid]));need(len(rows)==1 and rows[0]['Id']==cid,'container_identity_unknown')
    return rows[0]

# Pure read of original state under the existing write-lock inode (never creates
# it), plus real pid/born/process checks; S.jobs is intentionally NOT called,
# because it may finish a saved intent. S.control/state_locked only read here.
READ_CORE=r'''from pathlib import Path
import base64,fcntl,hashlib,json,os,signal,sys
signal.signal(signal.SIGALRM,lambda *_:sys.exit('CORE_READ_TIMEOUT'))
signal.alarm(15)
r=Path('/qf/runtime');sys.path[:0]=[str(r),str(r/'producer')]
import supply_core as S
import psutil
with(r/'state/.core-write.lock').open('rb')as lock:
 fcntl.flock(lock,fcntl.LOCK_SH)
 state=S.state_locked(r);jobs=state['supply']['jobs'];assert type(jobs)is list,'logical_plain_jobs_required';control=(r/'state/research_control.json').read_bytes()
 active=[{'item':j['item'],'status':j['status'],'pid':j.get('pid'),'born':j.get('born')}for j in jobs if j['status']in{'STARTING','RESEARCHING','RECONCILE_REQUIRED'}]
 for j in active:
  j['alive']=S.process_alive(j['pid'],j['born'])if j['pid']is not None and j['born']is not None else None
 identities=[[j['item'],j['candidate_hash'],j.get('attempt_id'),j.get('result_sha256')]for j in jobs]
 txn=state.get('input_update',{});input_active=txn.get('state')in{'DOWNLOAD_STARTING','DOWNLOAD_RUNNING','DOWNLOAD_RECONCILE_REQUIRED'}
 pointer=state.get('native_test',{}).get('active_plan')or{}
 local_intent=pointer.get('reservation_intent')
 locks={}
 for name in('.core-research.lock','.core-input.lock','.core-pack.lock'):
  p=r/'state'/name
  if not p.exists():locks[name]='ABSENT';continue
  with p.open('rb')as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);locks[name]='FREE'
   except BlockingIOError:locks[name]='BUSY'
 children=[]
 for p in psutil.process_iter(['pid','cmdline']):
  if p.pid==os.getpid():continue
  argv=p.info['cmdline']or[];cmd=' '.join(argv)
  if ('--inside-worker'in argv or '/runner/research_item.py'in cmd or
      any(x in argv for x in('backtesting','lookahead-analysis','recursive-analysis','download-data'))):children.append({'pid':p.pid,'argv':argv})
 print(json.dumps({'action':state.get('action'),'control':base64.b64encode(control).decode(),'active':active,'input_active':input_active,
  'input_state':txn.get('state'),'reservation_intent':local_intent,'locks':locks,'research_children':children,
  'job_count':len(jobs),'identity_sha256':hashlib.sha256(S.canonical(identities)).hexdigest(),
  'input_version':state.get('input_version_current'),'source_commit':json.loads((r/'NODE_SOURCE_MANIFEST.json').read_bytes())['source_commit']}))
'''
CONTROL_CAS=r'''from pathlib import Path
import base64,json,sys
r=Path('/qf/runtime');sys.path[:0]=[str(r),str(r/'producer')]
import supply_core as S
expected,desired=[base64.b64decode(x)for x in json.load(sys.stdin)]
with S.lock(r/'state/.core-write.lock'):
 p=r/'state/research_control.json';assert p.read_bytes()==expected,'research_control_CAS'
 S.atomic_bytes(p,desired);assert p.read_bytes()==desired
print('RESEARCH_CONTROL_CAS_OK')
'''
PUBLIC_READ=r'''from pathlib import Path
import hashlib,json
p=Path('/code/NODE_SOURCE_MANIFEST.json');raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==MANIFEST_SHA,'actual_manifest_pin';m=json.loads(raw)
for name,row in m['files'].items():
 f=Path('/code')/name;assert f.is_file()and not f.is_symlink();b=f.read_bytes()
 assert len(b)==row['bytes']and hashlib.sha256(b).hexdigest()==row['sha256'],'actual_source:'+name
expected=set(m['files']);actual={f.relative_to('/code').as_posix()for folder in('producer','runner','dashboard','executor')for f in(Path('/code')/folder).rglob('*')if f.is_file()or f.is_symlink()};assert actual==expected,'actual_source_set'
p=Path('/freeze/native_test_adoption.json');assert p.is_file()and not p.is_symlink();assert hashlib.sha256(p.read_bytes()).hexdigest()==OLD_POLICY_SHA,'actual_policy_preimage'
f=Path('/freeze/forward-model-public-config.json');exists=f.exists();assert not f.is_symlink()
if exists:assert f.is_file()and f.stat().st_size<=32768
print(json.dumps({'source_files':len(m['files']),'manifest_sha256':MANIFEST_SHA,'policy_sha256':OLD_POLICY_SHA,
 'model_previous_sha256':hashlib.sha256(f.read_bytes()).hexdigest()if exists else None}))
'''
# Existing state/loop/research locks also guard the two-file CAS after Core exit.
# Both preimages checked BEFORE either rename; each file+directory fsynced. A
# partial failure is INSPECT, never an automatic rollback/retry of unknown writes.
FREEZE_CAS=r'''from pathlib import Path
import base64,fcntl,hashlib,json,os,sys
v=json.load(sys.stdin);files=v['files'];assert set(files)=={'forward-model-public-config.json','native_test_adoption.json'}
handles=[]
try:
 # Reuse Loop.snapshot_writes' existing SH gate/snapshot protocol, so the
 # normal backup cannot take its exclusive snapshot across these renames.
 for name in('.core-snapshot-gate.lock','.core-snapshot.lock'):
  f=(Path('/state')/name).open('rb');fcntl.flock(f,fcntl.LOCK_SH|fcntl.LOCK_NB);handles.append(f)
 for name in('.core-loop.lock','.core-write.lock','.core-research.lock','.core-input.lock'):
  p=Path('/state')/name
  if not p.exists():continue
  f=p.open('rb');fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);handles.append(f)
 assert hashlib.sha256(Path('/state/research_control.json').read_bytes()).hexdigest()==v['paused_control_sha256'],'paused_control_CAS'
 for name,row in files.items():
  p=Path('/freeze')/name;assert not p.is_symlink()
  before=hashlib.sha256(p.read_bytes()).hexdigest()if p.exists()else None
  assert before==row['expected_sha256'],'freeze_CAS:'+name
 for name in('forward-model-public-config.json','native_test_adoption.json'):
  row=files[name];p=Path('/freeze')/name;raw=base64.b64decode(row['after']);assert hashlib.sha256(raw).hexdigest()==row['after_sha256']
  t=p.with_name('.'+name+'.r187.tmp')
  with t.open('xb')as f:os.fchmod(f.fileno(),row['mode']);f.write(raw);f.flush();os.fsync(f.fileno())
  os.replace(t,p);fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY);os.fsync(fd);os.close(fd)
  assert hashlib.sha256(p.read_bytes()).hexdigest()==row['after_sha256']
 print(json.dumps({'state':'TWO_PUBLIC_FREEZE_FILES_CAS_REPLACED','sha256':{name:row['after_sha256']for name,row in files.items()}}))
finally:
 for f in handles:f.close()
'''

def probe(cid):return json.loads(call(DOCKER+['exec','-i',cid,PYTHON,'-B','-c',READ_CORE],timeout=15))
def control(cid,before,after):return call(DOCKER+['exec','-i',cid,PYTHON,'-B','-c',CONTROL_CAS],wire([base64.b64encode(v).decode()for v in(before,after)]),15)
def boundary(v):
    c=json.loads(base64.b64decode(v['control']))
    return(c.get('pause_new')is True and v['action']=='WAIT_PAUSE'and not v['active']and not v['input_active']
        and v['reservation_intent']is None and not v['research_children']and all(x!='BUSY'for x in v['locks'].values()))
def readonly_code_mount(cfg):
    volume, writable = cfg['mount_contract']['/qf/runtime']
    subpath = cfg['mount_subpaths']['/qf/runtime']
    need(writable is False and isinstance(volume, str)
         and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]+', volume)
         and subpath in ('', 'runtime'), 'readonly_code_volume_binding')
    return 'type=volume,src='+volume+',dst=/code,readonly,volume-nocopy'+(',volume-subpath='+subpath if subpath else '')


def mounted_probe(cfg,script,data=None,write=False):
    codevol=cfg['mount_contract']['/qf/runtime'][0]
    wanted=[DATA_VOLUME]if write else[DATA_VOLUME,codevol]
    rows=json.loads(call(DOCKER+['volume','inspect',*wanted]));need({r['Name']for r in rows}==set(wanted),'named_volume_missing_no_auto_create')
    argv=DOCKER+['run','--rm','-i','--pull','never','--platform','linux/arm64','--network','none','--read-only','--user','1000:1000','--cap-drop','ALL','--memory','128m','--pids-limit','16']
    argv+=['--mount','type=volume,src='+DATA_VOLUME+',dst=/freeze,volume-subpath=runtime/freeze'+(''if write else',readonly')]
    if write:argv+=['--mount','type=volume,src='+DATA_VOLUME+',dst=/state,volume-subpath=runtime/state']
    else:argv+=['--mount',readonly_code_mount(cfg)]
    return call(argv+['--entrypoint',PYTHON,cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'],'-I','-B','-c',script],data,20)

def _switch_bindings(refresh=None):
    if refresh is None:return OLD,NEW,OLD_ID,NEW_ID,NEW_CONFIG_SHA,OLD_POLICY_SHA,None
    keys={'old_release','new_release','old_container_id','new_container_id',
          'old_config_sha256','new_config_sha256','old_policy_sha256'}
    need(type(refresh)is dict and set(refresh)==keys,'refresh_fixed_profile_required')
    need(all(type(v)is str for v in refresh.values()),'refresh_profile_types')
    old,new=(Path(refresh[k])for k in ('old_release','new_release'))
    need(old.parent==new.parent==OLD.parent
         and all(re.fullmatch(r'r55-mini-[a-z0-9][a-z0-9.-]{0,90}',p.name)for p in(old,new))and old!=new,
         'refresh_project_release_binding')
    need(old.resolve()==old and new.resolve()==new and old.is_dir()and new.is_dir(),
         'refresh_physical_releases')
    for key in keys-{'old_release','new_release'}:
        need(re.fullmatch('[0-9a-f]{64}',refresh[key]),'refresh_profile_hash_or_container')
    need(refresh['old_container_id']!=refresh['new_container_id'],'refresh_distinct_container')
    return old,new,refresh['old_container_id'],refresh['new_container_id'],refresh['new_config_sha256'],\
        refresh['old_policy_sha256'],refresh['old_config_sha256']


def target_freeze(cfg, *, refresh=None):
    original=OUT if refresh is None else ORIGINALS
    model=(original/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
    policy_path=OUT/'R187_NEXT_NATIVE_TEST_ADOPTION.json'if refresh is None else _switch_bindings(refresh)[1]/'NATIVE_TEST_ADOPTION.json'
    policy=policy_path.read_bytes()
    need(sha(model)=='0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71','fixed_model_public_config_changed')
    need(sha(policy)==cfg['guest_env']['QF_NATIVE_TEST_POLICY_SHA256'],'next_policy_pin')
    return model,policy


def refresh_mounts(old,cfg):
    changed={'/qf/runtime','/qf/runtime/config'}
    prior, current = old['mount_contract'], cfg['mount_contract']
    prior_paths, paths = old['mount_subpaths'], cfg['mount_subpaths']
    extra = set(current) - set(prior)
    if extra:
        need(extra == {'/registered-return'} and registered_volume_name(cfg) is not None,
             'refresh_existing_data_mounts_changed')
    need(set(prior) == set(current)-extra and set(paths) == set(prior_paths)|extra
         and all(prior[k][1] is False and current[k][1] is False for k in changed)
         and all(paths[k] == prior_paths[k] and (k in changed or prior[k] == current[k])
                 for k in prior), 'refresh_existing_data_mounts_changed')


def registered_volume_name(cfg):
    mount = cfg['mount_contract'].get('/registered-return')
    if (not isinstance(mount,(list,tuple)) or len(mount)!=2 or mount[1] is not False
            or not isinstance(mount[0], str) or not re.fullmatch(r'qf-r55-mini-ft11-registered-[0-9a-f]{12}', mount[0])
            or cfg['mount_subpaths'].get('/registered-return') != ''):
        return None
    return mount[0]


def compare_container_configs(before,after,allowed):
    """Compare every Config/HostConfig field; Env order alone has no meaning.

    Allowed leaf changes bind exact before/after values and a written reason.
    Future Docker fields are compared without extending a selected-field list.
    """
    import copy
    def normalized(value):
        result=copy.deepcopy({name:value[name]for name in ('Config','HostConfig')})
        need(all(type(v)is dict for v in result.values()),'CONTAINER_CONFIG_SHAPE')
        env=result['Config'].get('Env')
        if env is not None:
            need(type(env)is list and all(type(s)is str and '='in s for s in env),'CONTAINER_ENV_SHAPE')
            pairs=[s.split('=',1)for s in env]
            need(len({k for k,_ in pairs})==len(pairs),'CONTAINER_ENV_DUPLICATE')
            result['Config']['Env']=dict(pairs)
        return result
    missing=object();changes=[];compared=0
    def walk(a,b,path):
        nonlocal compared
        if type(a)is dict and type(b)is dict:
            for key in sorted(a.keys()|b.keys()):walk(a.get(key,missing),b.get(key,missing),path+(key,))
        elif type(a)is list and type(b)is list and len(a)==len(b):
            for index,(x,y)in enumerate(zip(a,b)):walk(x,y,path+(str(index),))
        else:
            compared+=1
            if type(a)is not type(b)or a!=b:changes.append((path,a,b))
    walk(normalized(before),normalized(after),())
    accepted=[];rejected=[]
    for path,a,b in changes:
        rule=allowed.get(path)
        if (rule is None or not rule.get('reason')or a is missing or b is missing
            or wire(a)!=wire(rule['before'])or wire(b)!=wire(rule['after'])):
            rejected.append('/'.join(path));continue
        accepted.append({'path':'/'.join(path),'reason':rule['reason'],
            'before_sha256':sha(wire(a)),'after_sha256':sha(wire(b))})
    need(not rejected,'UNDECLARED_CONTAINER_DIFFERENCES:'+','.join(rejected))
    return {'scope':'FULL_CONFIG_AND_HOSTCONFIG','compared_leaves':compared,
        'env_alignment':'unique-key map, duplicate keys rejected','allowed_differences':accepted,
        'unlisted_differences':[]}


def refresh_container_differences(before,after,old,cfg,*,repair_alias=False):
    """One explicit policy for the same-image, same-data source/config refresh."""
    allowed={}
    def permit(path,a,b,reason):allowed[path]={'before':a,'after':b,'reason':reason}
    permit(('Config','Hostname'),before.get('Id','')[:12],after.get('Id','')[:12],
        'Docker generated hostname follows the exact old/new container IDs')
    for key in ('QF_NATIVE_SOURCE_COMMIT','QF_NATIVE_SOURCE_TAG',
                'QF_NATIVE_TEST_POLICY_SHA256','QF_NODE_SOURCE_MANIFEST_SHA256'):
        if key in old['guest_env']and key in cfg['guest_env']:
            permit(('Config','Env',key),old['guest_env'][key],cfg['guest_env'][key],
                'Pinned source/config refresh declaration: '+key)
    a=before['HostConfig'].get('Mounts',[]);b=after['HostConfig'].get('Mounts',[])
    for index,(x,y)in enumerate(zip(a,b)):
        target=x.get('Target')
        if target in ('/qf/runtime','/qf/runtime/config')and y.get('Target')==target:
            permit(('HostConfig','Mounts',str(index),'Source'),old['mount_contract'][target][0],
                cfg['mount_contract'][target][0],'Pinned readonly code/config volume; all other mount fields still compared')
    if '/registered-return' not in old['mount_contract'] and '/registered-return' in cfg['mount_contract']:
        source = registered_volume_name(cfg)
        indexes = [i for i, mount in enumerate(b) if mount.get('Target') == '/registered-return']
        need(source and len(indexes) == 1 and len(b) == len(a)+1,
             'registered_readonly_mount_shape')
        expected = []
        for mount in a:
            item = mount.copy()
            target = item.get('Target')
            if target in ('/qf/runtime','/qf/runtime/config'):
                need(item.get('Source') == old['mount_contract'][target][0], 'previous_readonly_source_binding')
                item['Source'] = cfg['mount_contract'][target][0]
            expected.append(item)
        expected.insert(indexes[0], {'Type':'volume','Source':source,'Target':'/registered-return',
                                     'ReadOnly':True,'VolumeOptions':{'NoCopy':True}})
        permit(('HostConfig','Mounts'),a,expected,
               'Existing mount order and options plus the pinned read-only registered public volume')
    # Explicitly permit this daemon representation change, not general null/false normalization.
    # https://docs.docker.com/engine/containers/run/ : --oom-kill-disable=false.
    permit(('HostConfig','OomKillDisable'),None,False,'No --oom-kill-disable in either creation descriptor; explicit default false')
    if repair_alias:
        permit(('HostConfig','ExtraHosts'),None,['qf-public-egress:127.0.0.1'],
            'Known R412 failed-create repair restores original loopback alias; native guard remains')
    return allowed


def creation_image(descriptor, actual, cfg):
    """Tie Docker's Config.Image to the pinned create record and the inspected command tail."""
    image = actual['Config']['Image']
    commands = descriptor.get('commands')
    if commands is not None:
        need(isinstance(commands,list) and commands and isinstance(commands[0],list), 'actual_create_command_shape')
        create = commands[0]
        cmd = actual['Config']['Cmd'] or []
        at = len(create) - len(cmd) - 1
        need(at > 0 and 'create' in create[:at] and '--entrypoint' in create[:at]
             and create[at] == image and create[at+1:] == cmd, 'actual_Config_Image_declaration_changed')
    if 'candidate' in descriptor or commands is None:
        need(descriptor.get('candidate') == actual['Id'] and descriptor.get('name') == cfg['container_name']
             and descriptor.get('image') == actual['Image'] and descriptor.get('started') is False
             and image in (actual['Image'], cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'])
             and all(re.fullmatch(r'[a-f0-9]{64}', descriptor.get(k) or '')
                     for k in ('launch_args_sha256','environment_sha256')), 'actual_creation_receipt_binding')
    return image


def mini_preflight(*, refresh=None):
    """Readonly business/volume operations; no file/control/key mutation."""
    OLD,NEW,OLD_ID,NEW_ID,NEW_CONFIG_SHA,OLD_POLICY_SHA,old_pin=_switch_bindings(refresh)
    raw=PLIST.read_bytes();v=plistlib.loads(raw);old_raw=(OLD/'RESIDENT_FIXED.json').read_bytes();old=json.loads(old_raw)
    if refresh is not None:need(sha(old_raw)==old_pin,'refresh_current_config_changed')
    need(v['Label']==LABEL and v['ProgramArguments'][1:]==['-I','-B',str(OLD/'resident_host.py'),'run','--config-sha256',sha(old_raw)],'actual_current_plist_changed')
    new_raw=(NEW/'RESIDENT_FIXED.json').read_bytes();need(sha(new_raw)==NEW_CONFIG_SHA,'staged_config_pin');cfg=json.loads(new_raw)
    model,policy=target_freeze(cfg)if refresh is None else target_freeze(cfg,refresh=refresh)
    if refresh is not None:
        refresh_mounts(old,cfg)
        need(old['guest_env']['QF_NATIVE_TEST_POLICY_SHA256']==OLD_POLICY_SHA,'refresh_current_policy_changed')
    for release,c in((OLD,old),(NEW,cfg)):
        need(sha((release/'resident_host.py').read_bytes())==c['host_tool_sha256'],'actual_Host_source_changed')
        need(sha((release/'NODE_SOURCE_MANIFEST.json').read_bytes())==c['source_manifest_sha256'],'actual_release_source_changed')
        call([v['ProgramArguments'][0],'-I','-B',str(release/'resident_host.py'),'verify','--config-sha256',sha((release/'RESIDENT_FIXED.json').read_bytes())])
    old_actual=inspect(OLD_ID);new_actual=inspect(NEW_ID)
    need(old_actual['State']['Running']and old_actual['Name']=='/'+old['container_name'],'old_Core_not_original_running')
    need(new_actual['State']['Status']=='created'and not new_actual['State']['Running']and new_actual['Name']=='/'+cfg['container_name'],'staged_Core_not_stopped_created')
    if refresh is not None:
        comparison=compare_container_configs(old_actual,new_actual,
            refresh_container_differences(old_actual,new_actual,old,cfg))
    commands_raw=(NEW/'PREPARE_COMMANDS.json').read_bytes();need(sha(commands_raw)==cfg['creation_commands_sha256'],'actual_create_descriptor_changed')
    creation_image(json.loads(commands_raw),new_actual,cfg)
    images=json.loads(call(DOCKER+['image','inspect',new_actual['Image']]))
    need(len(images)==1 and images[0]['Id']==new_actual['Image']and images[0]['Architecture']=='arm64'
        and images[0]['Os']=='linux'and cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE']in(images[0].get('RepoDigests')or[]),'actual_official_ARM_image_identity_unknown')
    # Do not equate manifest/repo digest with Docker config-image ID. Expose the
    # existing Host's separate literal guard, because it must also accept this ID.
    host_image=re.search(r"(?m)^IMAGE='([^']+)'$",(NEW/'resident_host.py').read_text()).group(1)
    image_readback=dict(actual_Image=new_actual['Image'],actual_Config_Image=new_actual['Config']['Image'],
        image_inspect_Id=images[0]['Id'],RepoDigests=images[0].get('RepoDigests'),Architecture=images[0]['Architecture'],Os=images[0]['Os'],
        existing_Host_IMAGE_literal=host_image,existing_Host_accepts_actual_Image=new_actual['Image']==host_image)
    env=dict(x.split('=',1)for x in new_actual['Config']['Env'])
    need({k:x for k,x in env.items()if k.startswith('QF_')}=={k:x for k,x in cfg['guest_env'].items()if k.startswith('QF_')},'staged_env_changed')
    need({x['Destination']:(x.get('Name'),x['RW'])for x in new_actual['Mounts']}=={k:tuple(x)for k,x in cfg['mount_contract'].items()},'staged_mounts_changed')
    need({x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in new_actual['HostConfig']['Mounts']}==cfg['mount_subpaths'],'staged_subpaths_changed')
    adopted=json.loads((NEW/'ADOPTED_CONTAINER.json').read_bytes());need(adopted['container_id']==NEW_ID and adopted['creation_commands_sha256']==cfg['creation_commands_sha256'],'Main_adoption_record_changed')
    public=json.loads(mounted_probe(cfg,PUBLIC_READ.replace('MANIFEST_SHA',repr(cfg['source_manifest_sha256'])).replace('OLD_POLICY_SHA',repr(OLD_POLICY_SHA))))
    current=probe(OLD_ID)
    return dict(state=('READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED'if image_readback['existing_Host_accepts_actual_Image']else'READONLY_MINI_PREFLIGHT_BLOCKED_EXISTING_HOST_IMAGE_GUARD'),image=image_readback,container_comparison=(comparison if refresh is not None else None),plist_sha256=sha(raw),old_started_at=old_actual['State']['StartedAt'],
        public=public,current=current,old_container_id=OLD_ID,new_container_id=NEW_ID,new_config_sha256=NEW_CONFIG_SHA,
        target_model_sha256=sha(model),target_policy_sha256=sha(policy))

def mini_switch(preflight,*,hub_paused_original,confirmed_hub_pause_sha256,emit=print,refresh=None):
    """Call ONLY after coordinator validates Hub's exact paused-selection output.

    confirmed_hub_pause_sha256 is a Main-fixed binding to that verified output,
    not a SHA invented from arbitrary input by this function. Unknown -> inspect.
    """
    phase='PRECHECK'
    def report(name,**fields):emit(json.dumps(dict(phase=name,**fields),ensure_ascii=False))
    try:
        OLD,NEW,OLD_ID,NEW_ID,NEW_CONFIG_SHA,OLD_POLICY_SHA,_old_pin=_switch_bindings(refresh)
        need(type(hub_paused_original)is bytes and type(confirmed_hub_pause_sha256)is str and len(confirmed_hub_pause_sha256)==64
            and sha(hub_paused_original)==confirmed_hub_pause_sha256,'Main_verified_Hub_pause_original_required')
        now=mini_preflight()if refresh is None else mini_preflight(refresh=refresh)
        need(now['state']=='READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED','existing_Host_would_refuse_actual_image_inspect')
        need(now['plist_sha256']==preflight['plist_sha256']and now['old_started_at']==preflight['old_started_at']
            and now['public']==preflight['public'],'preflight_preimage_changed_inspect')
        if refresh is not None:
            fields=('old_container_id','new_container_id','new_config_sha256','target_model_sha256','target_policy_sha256')
            need(all(now[k]==preflight[k]for k in fields),'refresh_profile_changed_after_precheck')
        raw=PLIST.read_bytes();value=plistlib.loads(raw);cfg=json.loads((NEW/'RESIDENT_FIXED.json').read_bytes())
        original_control=base64.b64decode(now['current']['control']);paused=json.loads(original_control)
        need(set(paused)=={'schema_version','pause_new','pause_upload'}and type(paused['schema_version'])is int and paused['schema_version']==1 and type(paused['pause_new'])is bool and type(paused['pause_upload'])is bool,'original_control_unknown')
        paused['pause_new']=True;paused_raw=wire(paused)
        phase='PAUSE_REQUESTED';report(phase,original_control=base64.b64encode(original_control).decode())
        control(OLD_ID,original_control,paused_raw);phase='PAUSED_NEW_RESEARCH';report(phase)
        deadline=time.monotonic()+135
        while True:
            stable=probe(OLD_ID)
            if boundary(stable):break
            if time.monotonic()>deadline:raise RuntimeError('task_boundary_not_reached_leave_paused_inspect')
            time.sleep(2)
        need(PLIST.read_bytes()==raw,'plist_CAS_before_bootout')
        call(['/bin/launchctl','bootout','gui/'+str(os.getuid()),str(PLIST)]);phase='OLD_HOST_DETACHED';report(phase,boundary=stable)
        call(DOCKER+['kill','--signal=TERM',OLD_ID]);phase='OLD_CORE_TERM_SENT';report(phase)
        deadline=time.monotonic()+70
        while inspect(OLD_ID)['State']['Running']:
            if time.monotonic()>deadline:raise RuntimeError('Core_TERM_unknown_do_not_SIGKILL_or_rollback')
            time.sleep(2)
        stopped=inspect(OLD_ID)['State'];need(stopped['Status']=='exited'and stopped['ExitCode']==0,'old_Core_exit_not_clean_inspect')
        need(inspect(NEW_ID)['State']['Status']=='created','new_Core_started_outside_coordinator')
        phase='OLD_CORE_STOPPED';report(phase,old_state=stopped)
        model,policy=target_freeze(cfg)if refresh is None else target_freeze(cfg,refresh=refresh)
        need(sha(model)==preflight['target_model_sha256'],'target_model_changed_after_precheck')
        need(sha(policy)==preflight['target_policy_sha256'],'target_policy_changed_after_precheck')
        data=wire({'paused_control_sha256':sha(paused_raw),'files':{
            'forward-model-public-config.json':{'expected_sha256':now['public']['model_previous_sha256'],'after':base64.b64encode(model).decode(),'after_sha256':sha(model),'mode':0o644},
            'native_test_adoption.json':{'expected_sha256':OLD_POLICY_SHA,'after':base64.b64encode(policy).decode(),'after_sha256':sha(policy),'mode':0o600}}})
        phase='FREEZE_CAS_REQUESTED';report(phase)
        changed=json.loads(mounted_probe(cfg,FREEZE_CAS,data,write=True));phase='FREEZE_REPLACED';report(phase,public=changed)
        need(PLIST.read_bytes()==raw,'plist_CAS_before_replace')
        value['ProgramArguments']=[value['ProgramArguments'][0],'-I','-B',str(NEW/'resident_host.py'),'run','--config-sha256',NEW_CONFIG_SHA]
        value['StandardOutPath']=str(NEW/'launchagent.stdout');value['StandardErrorPath']=str(NEW/'launchagent.stderr')
        target=plistlib.dumps(value,sort_keys=True);tmp=PLIST.with_name('.'+PLIST.name+'.r187.tmp')
        with tmp.open('xb')as f:os.fchmod(f.fileno(),PLIST.stat().st_mode&0o777);f.write(target);f.flush();os.fsync(f.fileno())
        os.replace(tmp,PLIST);fd=os.open(PLIST.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
        phase='NEW_PLIST';report(phase,plist_sha256=sha(target))
        call(['/bin/launchctl','bootstrap','gui/'+str(os.getuid()),str(PLIST)]);phase='NEW_HOST_BOOTSTRAP_REQUESTED';report(phase)
        deadline=time.monotonic()+40
        while True:
            if inspect(NEW_ID)['State']['Running']:
                loaded=probe(NEW_ID)
                if boundary(loaded):break
            if time.monotonic()>deadline:raise RuntimeError('new_Core_readback_unknown_leave_paused_inspect')
            time.sleep(2)
        need(not inspect(OLD_ID)['State']['Running']and loaded['source_commit']==cfg['source_commit'],'single_new_Core_source_unknown')
        need((loaded['job_count'],loaded['identity_sha256'],loaded['input_version'])==(stable['job_count'],stable['identity_sha256'],stable['input_version']),'job_identity_changed_inspect')
        control(NEW_ID,paused_raw,original_control);phase='MINI_SWITCHED';report(phase,loaded=loaded)
        return dict(state='MINI_SWITCHED_HOST_ONLY_KEY_ENTRY_REUSED',old_container_id=OLD_ID,new_container_id=NEW_ID,
            config_sha256=NEW_CONFIG_SHA,Hub_resume_required_by_coordinator=True)
    except Exception as exc:
        report('UNKNOWN_INSPECT_NO_ROLLBACK',last_confirmed=phase,error=str(exc))
        raise

if __name__=='__main__':
    print(json.dumps(mini_preflight(),ensure_ascii=False,indent=2))
