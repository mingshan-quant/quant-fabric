"""User LaunchAgent for the existing VM/cache/original factory; dry-run first.

No Root, passwords, new VM, Docker restart policy, identity, signing or upload.
Install/resume/pause/withdraw are explicit operations after Main's review.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,plistlib,re,shutil,subprocess,sys

LABEL='com.quant-fabric.research01'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def need(ok,reason):
    if not ok:raise ValueError(reason)
def command(args,check=True,timeout=180):return subprocess.run(args,capture_output=True,text=True,check=check,timeout=timeout)
def physical(p):
    p=Path(p);need(p.is_absolute() and p.is_file() and not p.is_symlink(),'startup_physical_file');return p
def load(path,maximum=8192):
    p=physical(path);need(p.stat().st_size<=maximum,'startup_plan_bound')
    def pairs(items):
        v={}
        for k,x in items:need(k not in v,'startup_duplicate_key');v[k]=x
        return v
    return json.loads(p.read_bytes(),object_pairs_hook=pairs)
def validate(plan):
    need(set(plan)=={'schema_version','label','uid','python','colima','docker','profile','context','proxy_container',
        'adapter','adapter_sha256','node_config','node_config_sha256','public_network','factory_container','tool_sha256',
        'proxy_contract','proxy_contract_sha256'},'startup_schema')
    need(type(plan['schema_version']) is int and plan['schema_version']==1 and plan['label']==LABEL
        and type(plan['uid']) is int and plan['uid']==os.getuid() and plan['uid']>0,'startup_user_scope')
    need(plan['profile']=='quant-fabric' and plan['context']=='colima-quant-fabric','startup_existing_vm_scope')
    need(re.fullmatch('qf-mini-public-[a-z0-9-]{1,80}',plan['public_network'])
        and re.fullmatch('qf-mini-public-[a-z0-9-]{1,100}',plan['proxy_container'])
        and re.fullmatch('qf-mini-[a-z0-9-]{1,100}',plan['factory_container']),'startup_container_scope')
    for name in ('python','colima','docker','adapter','node_config','proxy_contract'):physical(plan[name])
    need(sha(plan['adapter'])==plan['adapter_sha256'] and sha(plan['node_config'])==plan['node_config_sha256']
         and sha(__file__)==plan['tool_sha256'] and sha(plan['proxy_contract'])==plan['proxy_contract_sha256'],
         'startup_fixed_source_or_config_changed')
    node=load(plan['node_config']);need(node.get('schema_version')==2 and node.get('producer',{}).get('producer_id')=='research-01',
        'startup_local_research01_node')
    need(plan['factory_container']=='qf-mini-'+node['node_id'],'startup_node_container_identity')
    source=load(Path(node['root'])/'NODE_SOURCE_MANIFEST.json')
    need(sha(Path(node['root'])/'NODE_SOURCE_MANIFEST.json')==node['source_manifest_sha256']
         and source['source_commit']==node['source_commit'] and re.fullmatch('[0-9a-f]{40}',node['source_commit'])
         and source['files']['adapters/macos/run_local_factory.py']['sha256']==plan['adapter_sha256'],'startup_release_binding')
    node_module=Path(node['root'])/'producer/node_runtime_v1.py'
    need(sha(physical(node_module))==source['files']['producer/node_runtime_v1.py']['sha256'],'startup_node_reader_binding')
    spec=importlib.util.spec_from_file_location('fixed_startup_node',node_module)
    reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
    return reader.load_node(plan['node_config'],require_paths=True)


def proxy_plan_document(contract):
    return {k:contract[k] for k in ('schema_version','scope','source_manifest_sha256','image_id','config','host_config','mounts','network_names')}


def validate_proxy(node,plan,contract,proxy,image):
    """Exact creation contract plus volume bytes, never a label as identity."""
    need(set(contract)=={'schema_version','scope','source_manifest_sha256','image_id','config','host_config','mounts','network_names','code_files'},'startup_proxy_contract_schema')
    need(type(contract['schema_version']) is int and contract['schema_version']==1
         and contract['scope']=='PUBLIC_MARKET_GET_ONLY' and contract['source_manifest_sha256']==node['source_manifest_sha256']
         and contract['image_id']==image['Id']==proxy.get('Image'),'startup_proxy_contract_identity')
    source=load(Path(node['root'])/'NODE_SOURCE_MANIFEST.json');public=load(Path(node['root'])/'freeze/public_egress.json')
    need(type(public.get('schema_version')) is int and public['schema_version']==1
         and public.get('endpoint')=='http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1'
         and all(type(public.get(k)) is str and re.fullmatch('[0-9a-f]{64}',public[k])
             for k in ('plan_id','metadata_sha256','proxy_source_sha256')),'startup_proxy_public_configuration')
    expected_cmd=['-B','/qf/code/producer/public_market_proxy_v1.py','--state-dir','/qf/state',
        '--plan-id',public['plan_id'],'--upstream-proxy','http://host.lima.internal:1082']
    config=contract['config'];need(set(config)=={'User','Entrypoint','Cmd','Env'} and config['User']=='1000:1000'
        and config['Entrypoint']==['python'] and config['Cmd']==expected_cmd and type(config['Env']) is dict,'startup_proxy_command')
    env=config['Env'];need({k:v for k,v in env.items() if k.startswith('QF_')}=={'QF_PUBLIC_METADATA_SHA256':public['metadata_sha256']}
        and all(not env.get(k) for k in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY','http_proxy','https_proxy','all_proxy','no_proxy'))
        and not any(re.search(r'(^|_)(api_?key|secret|token|password)(_|$)',k,re.I) for k in env),'startup_proxy_environment_scope')
    actual_env=[v.split('=',1) for v in proxy['Config'].get('Env',[])];need(all(len(v)==2 for v in actual_env)
        and len(dict(actual_env))==len(actual_env) and dict(actual_env)==env,'startup_proxy_environment_changed')
    need(all(proxy['Config'].get(k)==v for k,v in config.items() if k!='Env')
        and proxy['Config'].get('Labels',{}).get('qf.source_manifest')==node['source_manifest_sha256'],'startup_proxy_config_changed')
    host=contract['host_config']
    need(host=={'NetworkMode':'bridge','ReadonlyRootfs':True,'Privileged':False,'PortBindings':{},
        'CapDrop':['ALL'],'CapAdd':None,'SecurityOpt':['no-new-privileges'],'NanoCpus':4_000_000_000,
        'Memory':8*1024**3,'PidsLimit':256,'RestartPolicy':{'Name':'on-failure','MaximumRetryCount':3},
        'PidMode':'','IpcMode':'private','PublishAllPorts':False,
        'Tmpfs':{'/tmp':'rw,nosuid,noexec,size=256m'}},'startup_proxy_host_contract')
    need(all(proxy['HostConfig'].get(k)==v for k,v in host.items()),'startup_proxy_host_changed')
    need(not proxy['HostConfig'].get('Devices') and not proxy['HostConfig'].get('DeviceRequests')
         and all(v in (None,[]) for v in proxy['NetworkSettings'].get('Ports',{}).values()),'startup_proxy_extra_device_or_port')
    mounts=contract['mounts'];need(len(mounts)==2 and {(m['Destination'],m['RW']) for m in mounts}=={('/qf/code',False),('/qf/state',True)}
        and all(set(m)=={'Type','Name','Destination','RW'} and m['Type']=='volume'
            and re.fullmatch('qf-mini-public-[a-z0-9-]+',m['Name']) for m in mounts),'startup_proxy_mount_contract')
    actual=[{k:m.get(k) for k in ('Type','Name','Destination','RW')} for m in proxy['Mounts']]
    need(sorted(actual,key=lambda m:m['Destination'])==sorted(mounts,key=lambda m:m['Destination']),'startup_proxy_mount_changed')
    need(set(contract['network_names'])=={'bridge',plan['public_network']}
         and len(contract['network_names'])==2 and set(proxy['NetworkSettings']['Networks'])==set(contract['network_names'])
         and 'qf-public-egress' in proxy['NetworkSettings']['Networks'][plan['public_network']].get('Aliases',[]),'startup_proxy_network_changed')
    files=contract['code_files'];need(set(files)=={'producer/public_market_proxy_v1.py','PUBLIC_PROXY_PLAN.json'},'startup_proxy_code_set')
    for entry in files.values():need(set(entry)=={'bytes','sha256'} and type(entry['bytes']) is int and 0<entry['bytes']<=262144
        and re.fullmatch('[0-9a-f]{64}',entry['sha256']),'startup_proxy_code_pin')
    key='producer/public_market_proxy_v1.py'
    need(files[key]=={k:source['files'][key][k] for k in ('bytes','sha256')}
        and files[key]['sha256']==public['proxy_source_sha256'],'startup_proxy_source_binding')
    raw=(json.dumps(proxy_plan_document(contract),sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
    need(files['PUBLIC_PROXY_PLAN.json']=={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()},'startup_proxy_readonly_plan_binding')
    return next(m['Name'] for m in mounts if m['Destination']=='/qf/code')


def verify_proxy_code(prefix,node,contract,volume):
    files=json.dumps(contract['code_files'],sort_keys=True)
    check="import pathlib,json,hashlib;r=pathlib.Path('/qf/code');m=json.loads("+repr(files)+");assert not any(p.is_symlink() for p in r.rglob('*'));assert {p.relative_to(r).as_posix() for p in r.rglob('*') if p.is_file()}==set(m);assert all((r/n).stat().st_size==v['bytes'] and hashlib.sha256((r/n).read_bytes()).hexdigest()==v['sha256'] for n,v in m.items());print('PUBLIC_PROXY_CODE_AND_PLAN_VERIFIED')"
    result=command(prefix+['run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL',
        '--security-opt','no-new-privileges','--user','1000:1000','--cpus','1','--memory','256m','--pids-limit','32',
        '--mount','type=volume,src='+volume+',dst=/qf/code,readonly','--entrypoint','python',node['runtime']['image'],'-I','-B','-c',check])
    need('PUBLIC_PROXY_CODE_AND_PLAN_VERIFIED' in result.stdout,'startup_proxy_code_unverified')
def draft(node_path,image_path,output,*,python,colima,docker,state_seed):
    """Write a concrete creation blueprint only. No Docker/launchctl call."""
    output=Path(output).resolve();need(not output.exists(),'startup_draft_must_be_new')
    node=load(node_path);root=Path(node['root']);source=load(root/'NODE_SOURCE_MANIFEST.json')
    public=load(root/'freeze/public_egress.json');images=load(image_path,262144)
    need(type(images) is list and len(images)==1,'startup_image_inspect_original')
    image=images[0];need(image.get('Architecture')=='arm64' and image.get('Os')=='linux'
        and re.fullmatch('sha256:[0-9a-f]{64}',image.get('Id','')),'startup_fixed_arm_image')
    need(node['runtime']['image'] in image.get('RepoDigests',[]),'startup_fixed_image_digest')
    tag='qf-mini-public-'+node['node_id'];code_name=tag+'-code';state_name=tag+'-state'
    env=dict(v.split('=',1) for v in image['Config'].get('Env',[]))
    for k in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY','http_proxy','https_proxy','all_proxy','no_proxy'):env[k]=''
    env['QF_PUBLIC_METADATA_SHA256']=public['metadata_sha256']
    contract={'schema_version':1,'scope':'PUBLIC_MARKET_GET_ONLY','source_manifest_sha256':node['source_manifest_sha256'],
        'image_id':image['Id'],'config':{'User':'1000:1000','Entrypoint':['python'],
        'Cmd':['-B','/qf/code/producer/public_market_proxy_v1.py','--state-dir','/qf/state','--plan-id',public['plan_id'],
               '--upstream-proxy','http://host.lima.internal:1082'],'Env':env},
        'host_config':{'NetworkMode':'bridge','ReadonlyRootfs':True,'Privileged':False,'PortBindings':{},'CapDrop':['ALL'],
        'CapAdd':None,'SecurityOpt':['no-new-privileges'],'NanoCpus':4_000_000_000,'Memory':8*1024**3,'PidsLimit':256,
        'RestartPolicy':{'Name':'on-failure','MaximumRetryCount':3},'PidMode':'','IpcMode':'private','PublishAllPorts':False,
        'Tmpfs':{'/tmp':'rw,nosuid,noexec,size=256m'}},
        'mounts':[{'Type':'volume','Name':code_name,'Destination':'/qf/code','RW':False},
                  {'Type':'volume','Name':state_name,'Destination':'/qf/state','RW':True}],
        'network_names':['bridge',tag],'code_files':{}}
    code_raw=physical(root/'producer/public_market_proxy_v1.py').read_bytes()
    plan_raw=(json.dumps(proxy_plan_document(contract),sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
    contract['code_files']={'producer/public_market_proxy_v1.py':{'bytes':len(code_raw),'sha256':hashlib.sha256(code_raw).hexdigest()},
        'PUBLIC_PROXY_PLAN.json':{'bytes':len(plan_raw),'sha256':hashlib.sha256(plan_raw).hexdigest()}}
    need(contract['code_files']['producer/public_market_proxy_v1.py']==source['files']['producer/public_market_proxy_v1.py'],
        'startup_draft_source_binding')
    state_seed=Path(state_seed).resolve();need(state_seed.is_dir() and not state_seed.is_symlink(),'startup_public_seed_directory')
    need({p.name for p in state_seed.iterdir()}=={'ledger.json','exchangeInfo.json'},'startup_public_seed_exact_files')
    ledger=load(state_seed/'ledger.json');metadata=physical(state_seed/'exchangeInfo.json')
    need(metadata.stat().st_size<=8_000_000 and sha(metadata)==public['metadata_sha256']
        and ledger.get('schema_version')==1 and ledger.get('plan_id')==public['plan_id']
        and ledger.get('max_new_bytes')==2_000_000_000 and type(ledger.get('charged_new_bytes')) is int
        and 0<=ledger['charged_new_bytes']<=2_000_000_000
        and ledger.get('cache')=={'bytes':metadata.stat().st_size,'sha256':public['metadata_sha256']},'startup_public_original_ledger_binding')
    seed_files={n:{'bytes':physical(state_seed/n).stat().st_size,'sha256':sha(state_seed/n)} for n in ('ledger.json','exchangeInfo.json')}
    output.mkdir(parents=True)
    for n in seed_files:exclusive(output/'public-state'/n,(state_seed/n).read_bytes(),0o600)
    exclusive(output/'proxy-code/producer/public_market_proxy_v1.py',code_raw,0o444)
    exclusive(output/'proxy-code/PUBLIC_PROXY_PLAN.json',plan_raw,0o444)
    exclusive(output/'proxy_contract.json',(json.dumps(contract,sort_keys=True,indent=2)+'\n').encode(),0o600)
    plan={'schema_version':1,'label':LABEL,'uid':os.getuid(),'python':str(Path(python).resolve()),'colima':str(Path(colima).resolve()),
        'docker':str(Path(docker).resolve()),'profile':'quant-fabric','context':'colima-quant-fabric','proxy_container':tag+'-proxy',
        'adapter':str(root/'adapters/macos/run_local_factory.py'),'adapter_sha256':sha(root/'adapters/macos/run_local_factory.py'),
        'node_config':str(Path(node_path).resolve()),'node_config_sha256':sha(node_path),'public_network':tag,
        'factory_container':'qf-mini-'+node['node_id'],'tool_sha256':sha(__file__),'proxy_contract':str(output/'proxy_contract.json'),
        'proxy_contract_sha256':sha(output/'proxy_contract.json')}
    validate(plan)
    prefix=[plan['docker'],'--context',plan['context']];seed=tag+'-seed';image_name=node['runtime']['image']
    check="import pathlib,json,hashlib,os;r=pathlib.Path('/qf/code');m=json.loads("+repr(json.dumps(contract['code_files']))+");assert {p.relative_to(r).as_posix() for p in r.rglob('*') if p.is_file()}==set(m);assert not any(p.is_symlink() for p in r.rglob('*'));assert all((r/n).stat().st_size==v['bytes'] and hashlib.sha256((r/n).read_bytes()).hexdigest()==v['sha256'] for n,v in m.items())"
    check+=";s=pathlib.Path('/qf/state');os.chown(s,0,0);[os.chown(p,0,0) for p in s.iterdir()];pins=json.loads("+repr(json.dumps(seed_files))+");assert {p.name for p in s.iterdir()}==set(pins);assert all(not (s/n).is_symlink() and (s/n).stat().st_size==v['bytes'] and hashlib.sha256((s/n).read_bytes()).hexdigest()==v['sha256'] for n,v in pins.items());os.chown(s,1000,1000);[os.chown(p,1000,1000) for p in s.iterdir()];print('PUBLIC_CACHE_SEED_VERIFIED')"
    commands=[prefix+['network','create','--internal','--label','qf.source_manifest='+node['source_manifest_sha256'],tag]]
    commands += [prefix+['volume','create','--label','qf.source_manifest='+node['source_manifest_sha256'],v] for v in (code_name,state_name)]
    commands += [prefix+['create','--name',seed,'--pull','never','--network','none','--read-only','--user','0','--cap-drop','ALL',
        '--cap-add','CHOWN','--security-opt','no-new-privileges','--cpus','1','--memory','256m','--pids-limit','32',
        '--mount','type=volume,src='+code_name+',dst=/qf/code','--mount','type=volume,src='+state_name+',dst=/qf/state',
        '--entrypoint','python',image_name,'-I','-B','-c',check],
        prefix+['cp',str(output/'proxy-code')+'/.',seed+':/qf/code'],
        prefix+['cp',str(output/'public-state')+'/.',seed+':/qf/state'],prefix+['start','-a',seed],prefix+['rm',seed]]
    args=prefix+['create','--name',plan['proxy_container'],'--pull','never','--network','bridge','--read-only','--user','1000:1000',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--cpus','4','--memory','8g','--pids-limit','256',
        '--restart','on-failure:3','--tmpfs','/tmp:rw,nosuid,noexec,size=256m','--label','qf.source_manifest='+node['source_manifest_sha256'],
        '--mount','type=volume,src='+code_name+',dst=/qf/code,readonly','--mount','type=volume,src='+state_name+',dst=/qf/state']
    for k,v in env.items():args+=['--env',k+'='+v]
    commands += [args+['--entrypoint','python',image_name]+contract['config']['Cmd'],
        prefix+['network','connect','--alias','qf-public-egress',tag,plan['proxy_container']]]
    exclusive(output/'plan.json',(json.dumps(plan,sort_keys=True,indent=2)+'\n').encode(),0o600)
    exclusive(output/'PROVISION_COMMANDS.json',(json.dumps({'state':'REVIEW_ONLY_NOT_EXECUTED','refuse_existing_names':True,
        'reconcile_unknown_before_next_write':True,'state_seed_inventory':seed_files,'charged_new_bytes_preserved':ledger['charged_new_bytes'],'commands':commands},sort_keys=True,indent=2)+'\n').encode(),0o600)
    return {'state':'DRAFT_NOT_EXECUTED','output':str(output),'commands':len(commands),'cold_boot':'UNKNOWN'}


def plist(plan,bundle):
    # launchd does not inherit the interactive shell's selected CLI directory.
    search=[str(Path(plan[name]).parent) for name in ('docker','colima')]
    search+=['/usr/bin','/bin','/usr/sbin','/sbin']
    return {'Label':LABEL,'ProgramArguments':[plan['python'],str(bundle/'mini_launchagent.py'),'--run','--bundle',str(bundle)],
        'EnvironmentVariables':{'PATH':':'.join(dict.fromkeys(search))},
        'RunAtLoad':True,'KeepAlive':{'SuccessfulExit':False},'ThrottleInterval':60,
        'StandardOutPath':str(bundle/'startup.stdout'),'StandardErrorPath':str(bundle/'startup.stderr')}
def exclusive(p,raw,mode):
    p.parent.mkdir(parents=True,exist_ok=True);need(not p.is_symlink(),'startup_symlink')
    if p.exists():need(p.read_bytes()==raw,'startup_existing_different');return
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,mode)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def prepare(plan,bundle):
    validate(plan);bundle=Path(bundle).resolve();bundle.mkdir(parents=True,exist_ok=False)
    exclusive(bundle/'proxy_contract.json',Path(plan['proxy_contract']).read_bytes(),0o600)
    plan=dict(plan,proxy_contract=str(bundle/'proxy_contract.json'))
    exclusive(bundle/'mini_launchagent.py',Path(__file__).read_bytes(),0o700)
    exclusive(bundle/'plan.json',(json.dumps(plan,sort_keys=True,indent=2)+'\n').encode(),0o600)
    exclusive(bundle/(LABEL+'.plist'),plistlib.dumps(plist(plan,bundle)),0o600)
    return {'state':'PREPARED_NOT_INSTALLED','bundle':str(bundle),'label':LABEL,'uid':plan['uid'],'cold_boot':'UNKNOWN'}
def run(plan,bundle):
    node=validate(plan)
    if (bundle/'.paused').exists():return 0
    marker=Path.home()/'.colima/quant-fabric/colima.yaml';need(marker.is_file(),'startup_existing_profile_required_no_new_vm')
    command([plan['colima'],'start','--profile','quant-fabric'])
    prefix=[plan['docker'],'--context',plan['context']]
    proxy=json.loads(command(prefix+['inspect',plan['proxy_container']]).stdout)[0]
    image=json.loads(command(prefix+['image','inspect',node['runtime']['image']]).stdout)[0]
    contract=load(plan['proxy_contract']);volume=validate_proxy(node,plan,contract,proxy,image)
    network=json.loads(command(prefix+['network','inspect',plan['public_network']]).stdout)[0]
    need(network.get('Internal') is True and network.get('Driver')=='bridge','startup_proxy_internal_network_required')
    verify_proxy_code(prefix,node,contract,volume)
    if not proxy['State']['Running']:command(prefix+['start',plan['proxy_container']])
    command([plan['python'],plan['adapter'],'--node-config',plan['node_config'],'--execute','--resume-existing',
             '--public-egress-network',plan['public_network']])
    # Launchd supervises lifecycle only; the original Loop remains the sole
    # scientific parent. Docker's competing restart policy remains disabled.
    result=command(prefix+['wait',plan['factory_container']],check=False,timeout=None)
    code=result.stdout.strip();return int(code) if result.returncode==0 and code.isdigit() else 1
def operate(action,plan,bundle):
    validate(plan);target=Path.home()/'Library/LaunchAgents'/(LABEL+'.plist');domain='gui/'+str(plan['uid'])+'/'+LABEL
    expected=plistlib.dumps(plist(plan,bundle))
    if action=='pause':
        exclusive(bundle/'.paused',b'paused\n',0o600);command(['/bin/launchctl','bootout',domain],check=False)
        return {'state':'AUTOSTART_PAUSED','business_new_claims':'Use original research_control pause command separately; in-flight process not killed'}
    if action=='withdraw':
        exclusive(bundle/'.paused',b'paused\n',0o600);command(['/bin/launchctl','bootout',domain],check=False)
        if target.exists():need(target.read_bytes()==expected,'startup_existing_different');target.unlink()
        return {'state':'USER_LAUNCHAGENT_WITHDRAWN','container_volumes_state_and_bundle_retained':True}
    need(action in ('install','resume'),'startup_action')
    exclusive(target,expected,0o600)
    if action=='resume':(bundle/'.paused').unlink(missing_ok=True)
    loaded=command(['/bin/launchctl','print',domain],check=False)
    if loaded.returncode:command(['/bin/launchctl','bootstrap','gui/'+str(plan['uid']),str(target)])
    command(['/bin/launchctl','kickstart',domain])
    return {'state':'USER_LAUNCHAGENT_REQUESTED_READBACK_REQUIRED','cold_boot':'UNKNOWN'}
def main():
    p=argparse.ArgumentParser();p.add_argument('--plan');p.add_argument('--bundle',required=True)
    p.add_argument('--node-config');p.add_argument('--image-inspect');p.add_argument('--public-state');p.add_argument('--python');p.add_argument('--colima');p.add_argument('--docker')
    g=p.add_mutually_exclusive_group(required=True)
    for name in ('draft','prepare','run','install','pause','resume','withdraw'):g.add_argument('--'+name,action='store_true')
    a=p.parse_args();bundle=Path(a.bundle).resolve()
    if a.draft:
        need(all((a.node_config,a.image_inspect,a.public_state,a.python,a.colima,a.docker)),'startup_draft_arguments')
        print(json.dumps(draft(a.node_config,a.image_inspect,bundle,python=a.python,colima=a.colima,docker=a.docker,state_seed=a.public_state),sort_keys=True));return 0
    if a.prepare:
        need(a.plan is not None,'startup_plan_required');print(json.dumps(prepare(load(a.plan),bundle),sort_keys=True));return 0
    plan=load(bundle/'plan.json')
    if a.run:return run(plan,bundle)
    action=next(x for x in ('install','pause','resume','withdraw') if getattr(a,x))
    print(json.dumps(operate(action,plan,bundle),sort_keys=True));return 0
if __name__=='__main__':raise SystemExit(main())
