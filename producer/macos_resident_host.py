"""Fixed user LaunchAgent monitor for prepared TEST research/light-upload only."""
from pathlib import Path
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
import argparse,base64,errno,fcntl,hashlib,io,json,math,os,re,shutil,signal,stat,subprocess,sys,tarfile,tempfile,time
HERE=Path(__file__).resolve().parent
CONFIG=HERE/'RESIDENT_FIXED.json'
IMAGE='sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c'
FT11_IMAGE='sha256:0aca0d03bcddab1a767b3e1afb859f8ea27be6b588bdad614997b6dbc99b0f4a'
MANIFEST='acdd684a8fbdbe4691e5b5f6f95aa6224573b3f75433e14bf0e7c78d130cc0c0'
NODE_ARGV=['-I','-B','-X','pycache_prefix=/qf/runtime/tmp/fresh-pycache','/qf/runtime/producer/node_runtime_v1.py','--inside-native-resident','--root','/qf/runtime','--ca-file','/qf/engineering/public/worker-ca.pem']
def need(ok,msg):
 if not ok:raise ValueError(msg)
def strict_json(raw):
 """Pinned JSON is refused when a key repeats; plain loads keeps the last value silently."""
 def pairs(rows):
  value={}
  for k,v in rows:need(k not in value,'fixed_json_duplicate_key');value[k]=v
  return value
 return json.loads(raw,object_pairs_hook=pairs)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def wire(x):return(json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def sync_directory(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)
def atomic(p,x):
 p=Path(p);t=p.with_suffix('.tmp');created=False
 try:
  fd=os.open(t,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);created=True
  with os.fdopen(fd,'wb')as f:
   os.fchmod(f.fileno(),0o600);f.write(wire(x));f.flush();os.fsync(f.fileno())
  os.replace(t,p);sync_directory(p.parent)
 finally:
  if created and t.exists():t.unlink()
# Real CPU count of the research VM (Colima profile quant-fabric, 14 CPUs). Was 2 (hard-coded).
RESEARCH_CONTAINER_NANO_CPUS=14_000_000_000

def container_resources(c):
 raw=c.get('guest_env',{}).get('QF_RESEARCH_RESOURCES')
 need(raw is None or type(raw)is str,'fixed_container_resources')
 def pairs(rows):
  value={}
  for k,v in rows:need(k not in value,'fixed_container_resources_duplicate');value[k]=v
  return value
 value=dict(memory_bytes=4*1024**3,nano_cpus=RESEARCH_CONTAINER_NANO_CPUS)if raw is None else json.loads(raw,object_pairs_hook=pairs)
 need(type(value)is dict and set(value)=={'memory_bytes','nano_cpus'}
  and type(value['memory_bytes'])is int and 6*1024**2<=value['memory_bytes']<2**63
  and type(value['nano_cpus'])is int and 0<value['nano_cpus']<2**63,'fixed_container_resources')
 return value

def vm_is_known_stopped(c):
 try:status=subprocess.run([c['colima'],'status','--profile','quant-fabric'],capture_output=True,timeout=20)
 except (OSError,subprocess.TimeoutExpired):return False
 return status.returncode!=0 and b'colima [profile=quant-fabric] is not running'in status.stderr

def signed_ft11(c):
 return IMAGE==FT11_IMAGE and c.get('research_only') is False

def fixed_engine(c):
 need(IMAGE=='sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c'
      or IMAGE==FT11_IMAGE,'fixed_release_engine')
 reference='freqtradeorg/freqtrade@'+IMAGE
 declared=c.get('guest_env',{}).get('QF_NATIVE_ENGINE_IMAGE')
 need(declared==reference or IMAGE!=FT11_IMAGE and declared is None,'fixed_guest_engine_profile')
 if IMAGE==FT11_IMAGE:
  need(type(c.get('research_only')) is bool,'fixed_ft11_launch_mode')

def check_container_engine(c,value,call):
 need(value['Image']==IMAGE,'fixed_container_identity')
 if IMAGE!=FT11_IMAGE:return
 reference=c['guest_env']['QF_NATIVE_ENGINE_IMAGE']
 need(value['Config']['Image'] in (reference,IMAGE),'fixed_ft11_container_image_reference')
 result=call(['image','inspect',IMAGE],timeout=20)
 need(result.returncode==0,'fixed_ft11_image_inspect')
 rows=strict_json(result.stdout)
 need(type(rows)is list and len(rows)==1,'fixed_ft11_image_inspect')
 image=rows[0];descriptor=image.get('Descriptor',{})
 need(image['Id']==IMAGE and image['Architecture']=='arm64'and image['Os']=='linux'
      and descriptor.get('digest')==IMAGE and reference in image['RepoDigests'],
      'fixed_ft11_official_arm64_manifest')

def ft11_paper_volume(c,value):
 """One independent read-only parent mount, never the legacy /papers root."""
 if not signed_ft11(c):return None
 mounts=value['Mounts']
 matches=[m for m in mounts if m['Destination']=='/paper-trials']
 need(len(matches)==1,'fixed_ft11_paper_mount')
 mount=matches[0];name=mount.get('Name')
 need(mount.get('Type')=='volume'and mount.get('RW') is False
      and type(name)is str and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}',name)
      and all(m is mount or m.get('Name')!=name for m in mounts),'fixed_ft11_paper_mount')
 declared=[m for m in value['HostConfig']['Mounts']if m['Target']=='/paper-trials']
 need(len(declared)==1 and declared[0]['Type']=='volume'and declared[0]['Source']==name
      and declared[0].get('ReadOnly') is True
      and not declared[0].get('VolumeOptions',{}).get('Subpath'),'fixed_ft11_paper_mount')
 return name

def cfg(pin):
 raw=CONFIG.read_bytes();need(sha(raw)==pin,'fixed_config_changed');c=strict_json(raw)
 need(c['mode']=='TEST'and c['live']is False and c['source_commit']=='088c3fbae6d3d76c9fdcec5fde1c5a77cbdaffd8'and c['source_manifest_sha256']==MANIFEST,'fixed_TEST_source')
 need(c['container_name']=='qf-r55-native-mr1-088c3fba-r1'and c['label']=='com.quant-fabric.research01','single_original_label')
 need(sha(Path(__file__).read_bytes())==c['host_tool_sha256'],'fixed_Host_tool')
 fixed_engine(c)
 if IMAGE==FT11_IMAGE:
  need(c['guest_env'].get('QF_NATIVE_SOURCE_COMMIT')==c['source_commit']
       and c['guest_env'].get('QF_NODE_SOURCE_MANIFEST_SHA256')==MANIFEST,'fixed_ft11_guest_source')
 return c

def configuration_probe(c):
 dependency=c['config_dependency']
 need(type(dependency)is dict and set(dependency)=={'volume','filename','bytes','sha256'}
  and re.fullmatch(r'qf-r55-[a-z0-9-]{1,100}',dependency['volume'])
  and dependency['filename']=='qfthin_bt.json'and dependency['bytes']==1097
  and dependency['sha256']=='4ea51873fb0939932db83742b01611d197317d85d8448506aa0547debe1b36c7','fixed_public_config_dependency')
 expected={dependency['filename']:{k:dependency[k]for k in('bytes','sha256')}}
 for key,filename in(('research_configuration','node_research.json'),('forward_prepare','forward_prepare.json')):
  declared=c.get(key)
  if declared is not None:
   need(type(declared)is dict and set(declared)=={'filename','bytes','sha256'}
    and declared['filename']==filename and type(declared['bytes'])is int
    and 0<declared['bytes']<=32768 and type(declared['sha256'])is str and re.fullmatch('[0-9a-f]{64}',declared['sha256']),'fixed_'+key)
   expected[filename]={k:declared[k]for k in('bytes','sha256')}
 retirement=c.get('live_retirement_request')
 if 'live_retirement_request' in c:
  need(signed_ft11(c) and type(retirement)is dict and set(retirement)=={'filename','bytes','sha256'}
   and retirement['filename']=='live_retirement_request.json' and type(retirement['bytes'])is int
   and 0<retirement['bytes']<=8192 and type(retirement['sha256'])is str
   and re.fullmatch(r'[a-f0-9]{64}',retirement['sha256']),'fixed_live_retirement_request')
  mount='/qf/runtime/config'
  need(c['mount_contract'].get(mount)==[dependency['volume'],False]
   and c['mount_subpaths'].get(mount)=='','fixed_live_retirement_config_mount')
  expected[retirement['filename']]={k:retirement[k]for k in ('bytes','sha256')}
 probe="from pathlib import Path;import hashlib,json;d=Path('/qf/config');expected="+repr(expected)+";ok=set(x.name for x in d.iterdir())==set(expected) and all(not(d/n).is_symlink() and (d/n).stat().st_nlink==1 and (d/n).stat().st_size==v['bytes'] and hashlib.sha256((d/n).read_bytes()).hexdigest()==v['sha256'] for n,v in expected.items());c=json.loads((d/'qfthin_bt.json').read_bytes());ok=ok and c['stake_amount']==200 and c['dry_run']is True;print('FIXED_PUBLIC_CONFIG_VERIFIED'if ok else'REJECTED');raise SystemExit(0 if ok else 1)"
 if signed_ft11(c):
  need('forward_prepare.json' in expected,'fixed_ft11_forward_prepare')
  digest=c.get('native_paper',{}).get('policy_sha256')
  need(type(digest)is str and re.fullmatch(r'[0-9a-f]{64}',digest),'fixed_ft11_paper_policy')
  marker=";print('FIXED_PUBLIC_CONFIG_VERIFIED'"
  paper=("\np=Path('/qf/paper-policy/policy.json');raw=p.read_bytes()"
         "\nok=ok and hashlib.sha256(raw).hexdigest()=="+repr(digest)+" and json.loads(raw).get('paper_engine')=='2026.11'"
         "\nif ok:"
         "\n import sys"
         "\n runtime=Path('/qf/runtime')"
         "\n sys.path[:0]=[str(runtime),str(runtime/'producer'),str(runtime/'runner')]"
         "\n sys.path.extend(['/freqtrade','/home/ftuser/.local/lib/python3.14/site-packages'])"
         "\n from producer import node_runtime_v1"
         "\n node_runtime_v1._local_source_contract(runtime)"
         "\n forward=json.loads((d/'forward_prepare.json').read_bytes())"
         "\n node_runtime_v1.native_signer_profile(runtime,forward=forward)\n")
  if retirement is not None:
   paper+=("\n import os"
           "\n from producer import live_retirement_signer_v1 as retirement"
           "\n info=d.stat()"
           "\n ok=(info.st_uid==0 and not info.st_mode&0o022 and bool(os.statvfs(d).f_flag&os.ST_RDONLY))"
           "\n if ok:"
           "\n  retirement._check_payload(retirement._document(d/retirement.REQUEST_NAME,0))\n")
  probe=probe.replace(marker,paper+marker[1:],1)
 return dependency,probe

def history_monitor(c,parent,call,inspect,state,persist):
 """Optional frozen child custody in this same Host; never loads a key."""
 policy=c.get('native_history')
 enabled=c.get('guest_env',{}).get('QF_NATIVE_HISTORY_HOST')=='1'
 need(enabled==(policy is not None),'history_Host_guest_binding')
 if policy is None:return None
 need(type(policy)is dict and set(policy)=={'module','descriptor'},'history_Host_policy')
 values={}
 for key,filename,maximum in(('module','native_history_host.py',65536),('descriptor','NATIVE_HISTORY_CHILD_DESCRIPTOR.json',65536)):
  pin=policy[key];need(type(pin)is dict and set(pin)=={'filename','bytes','sha256'}and pin['filename']==filename and type(pin['bytes'])is int and 0<pin['bytes']<=maximum and re.fullmatch('[a-f0-9]{64}',str(pin['sha256'])),'history_Host_'+key+'_pin')
  path=HERE/filename;need(not path.is_symlink()and path.is_file()and path.stat().st_size==pin['bytes'],'history_Host_'+key+'_path')
  raw=path.read_bytes();need(sha(raw)==pin['sha256'],'history_Host_'+key+'_changed');values[key]=raw
 import types
 module=types.ModuleType('_qf_fixed_native_history_host');module.__file__=str(HERE/'native_history_host.py')
 exec(compile(values['module'],module.__file__,'exec'),module.__dict__)
 descriptor=strict_json(values['descriptor'])
 if signed_ft11(c):
  child=descriptor['Config'];env=module.environment(child['Env'])
  need(child['Image']==IMAGE and {k:v for k,v in env.items() if k.startswith('QF_')}==module.child_environment(parent),
       'fixed_ft11_history_descriptor')
 return module.Monitor(parent=parent,contract=descriptor,image=IMAGE,
  call=call,inspect=inspect,state=state,persist=persist)

def paper_monitor(c,parent,call,inspect,state,persist):
 policy=c.get('native_paper')
 if policy is None:return None
 need(type(policy)is dict,'paper_Host_policy')
 pin=policy['module'];path=HERE/'native_paper_host.py'
 need(set(pin)=={'bytes','filename','sha256'} and pin['filename']==path.name and not path.is_symlink()
      and path.is_file() and 0<path.stat().st_size==pin['bytes']<=65536,'paper_Host_module')
 raw=path.read_bytes();need(sha(raw)==pin['sha256'],'paper_Host_source_changed')
 import types
 module=types.ModuleType('_qf_fixed_native_paper_host');module.__file__=str(path)
 exec(compile(raw,str(path),'exec'),module.__dict__)
 return module.Monitor(config={k:v for k,v in policy.items() if k not in ('module','development_spec')},
     forward_sha=c['forward_prepare']['sha256'],parent=parent,image=IMAGE,call=call,
     inspect=inspect,state=state,persist=persist,module_bytes=raw,development_spec=policy.get('development_spec'))

def pit_control_allows_read(result):
 """Read a tar returned by docker cp, without starting code in the signer."""
 if result.returncode or not 0<len(result.stdout)<=16384:return False
 try:
  with tarfile.open(fileobj=io.BytesIO(result.stdout),mode='r:')as archive:
   item=archive.next()
   if item is None or item.name!='research_control.json' or not item.isfile() or not 0<item.size<=4096:return False
   with archive.extractfile(item)as stream:control=strict_json(stream.read())
   if archive.next()is not None:return False
 except (ValueError,OSError,RecursionError,tarfile.TarError):
  return False
 return (type(control)is dict and set(control)=={'schema_version','pause_new','pause_upload'}
         and type(control['schema_version'])is int and control['schema_version']==1
         and type(control['pause_upload'])is bool and control['pause_new']is False)


def active_research_config(call,volume,*,with_writer=False):
 rows=call(['ps','--filter','volume='+volume,'--no-trunc','--format','{{.ID}}'],timeout=5)
 if rows.returncode:return None
 ids=rows.stdout.decode().splitlines()
 if not ids or len(set(ids))!=len(ids) or any(not re.fullmatch('[a-f0-9]{64}',i) for i in ids):return None
 mounts=call(['inspect','--format','{{json .Mounts}}',*ids],timeout=5)
 if mounts.returncode:return None
 mapped=[json.loads(row) for row in mounts.stdout.splitlines()]
 if len(mapped)!=len(ids) or any(type(links)is not list or any(type(m)is not dict for m in links)
                                 for links in mapped):return None
 # Paper processes also mount the native volume to read published fees.
 # Only a writable mount can compete with the journal's active writer.
 writers=[(cid,links) for cid,links in zip(ids,mapped)
          if any(m.get('Name')==volume and m.get('RW') is not False for m in links)]
 if len(writers)!=1:return None
 writer,links=writers[0]
 for target in ('state','records','config'):
  matching=[m for m in links if m['Destination']=='/qf/runtime/'+target]
  if len(matching)!=1 or matching[0].get('Type')!='volume':return None
  mount=matching[0]
  if target=='config':
   if mount['RW'] is not False:return None
  elif mount.get('Name')!=volume or mount['RW'] is not True:return None
 # The persistent journal identifies the writer across research-config mounts.
 read=call(['exec',writer,'python','-I','-B','-c',
            'import sys; from pathlib import Path; '
            'p=Path("/qf/runtime/config/node_research.json"); '
            'assert p.resolve()==p and p.is_file(); '
            'sys.stdout.buffer.write(p.open("rb").read(32769))'],timeout=5)
 if read.returncode!=0 or not 0<len(read.stdout)<=32768:return None
 return (writer,read.stdout) if with_writer else read.stdout


def read_research_fee_quote(call,volume,config_sha256,request):
 """Read the original quote in the uniquely identified guest; never write it."""
 try:
  active=active_research_config(call,volume,with_writer=True)
  if active is None or sha(active[1])!=config_sha256:return {'state':'UNKNOWN'}
  writer,_=active
  script=('import hashlib,json,sys; from datetime import datetime; from pathlib import Path; '
          'sys.path[:0]=["/qf/runtime","/qf/runtime/producer"]; '
          'v=json.load(sys.stdin); manifest_pin=v.pop("manifest_sha256"); '
          'manifest=Path("/qf/runtime/NODE_SOURCE_MANIFEST.json").read_bytes(); '
          'assert hashlib.sha256(manifest).hexdigest()==manifest_pin; '
          'expected=json.loads(manifest)["files"]["producer/research_fee_snapshot.py"]["sha256"]; '
          'p=Path("/qf/runtime/producer/research_fee_snapshot.py"); raw=p.read_bytes(); '
          'assert hashlib.sha256(raw).hexdigest()==expected; '
          'scope={"__name__":"qf_fee_bridge","__file__":str(p)}; exec(compile(raw,str(p),"exec"),scope); '
          'v["at"]=datetime.fromisoformat(v["at"]); '
          'print(json.dumps(scope["bridge_current"]("/qf/runtime",**v),sort_keys=True))')
  if not re.fullmatch('[a-f0-9]{64}',MANIFEST):return {'state':'UNKNOWN'}
  guest_request=dict(request,manifest_sha256=MANIFEST)
  result=call(['exec','-i',writer,'python','-I','-B','-c',script],timeout=5,input=wire(guest_request))
  if result.returncode or not 0<len(result.stdout)<=100000:return {'state':'UNKNOWN'}
  value=strict_json(result.stdout)
  if type(value)is not dict or value.get('state') not in ('UNKNOWN','QUOTE_BRIDGE'):return {'state':'UNKNOWN'}
  if value['state']=='QUOTE_BRIDGE':
   raw=base64.b64decode(value['source_base64'],validate=True)
   if (len(raw)!=value['source_bytes'] or sha(raw)!=value['source_sha256']
       or value['pairs']!=request['pairs'] or value['authorized_pairs']!=request['authorized_pairs']
       or value['candidate_fee_stage']!=request.get('candidate_fee_stage',True)
       or value['as_of']!=request['at'] or value['actual_costs']!='UNKNOWN'):
    return {'state':'UNKNOWN'}
   document=strict_json(raw)
   if (document['producer_id']!=request['producer'] or
       any(document[k]!=request['scope'][k] for k in ('account_scope','reader_source_commit'))):
    return {'state':'UNKNOWN'}
   at=datetime.fromisoformat(request['at']);valid_until=datetime.fromisoformat(document['valid_until'].replace('Z','+00:00'))
   if at.tzinfo is None or valid_until.tzinfo is None or at>=valid_until:return {'state':'UNKNOWN'}
   rows={}
   for source in document['original_sources']:
    body=base64.b64decode(source['body_base64'],validate=True)
    received=datetime.fromisoformat(source['received_at'].replace('Z','+00:00'))
    if (len(body)!=source['bytes'] or sha(body)!=source['sha256'] or received.tzinfo is None or received>at
        or source['endpoint']!='/fapi/v1/commissionRate' or source.get('http_status',200)!=200):return {'state':'UNKNOWN'}
    row=strict_json(body);symbol=row['symbol']
    if symbol in rows:return {'state':'UNKNOWN'}
    rows[symbol]=Decimal(row['takerCommissionRate'])
   rates=[rows[pair.replace('/USDT:USDT','USDT')] for pair in request['pairs']]
   if (not rates or any(not rate.is_finite() or rate<0 for rate in rates)
       or Decimal(value['base_fee_bps'])!=max(rates)*Decimal(10000)):
    return {'state':'UNKNOWN'}
  return value
 except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation,OSError,subprocess.TimeoutExpired):
  return {'state':'UNKNOWN'}


class ClosedDayPanel:
 """Consume complete collector days; this worker never touches the signing container."""

 def __init__(self,policy,root,call,permitted):
  need(type(policy)is dict and set(policy)=={'research_volume','files'},'pit_panel_host_policy')
  self.bundle=HERE/'pit-panel'
  self.policy=self.bundle/'PANEL.json'
  self.runtime_config=self.bundle/'config/node_research.json'
  self.files={
      'PANEL.json','config/node_research.json','tools/run_closed_day_panel.py',
      'tools/panel_from_pit.py','tools/vec_panel_screen.py','producer/__init__.py',
      'producer/pit_history.py','core/producer/continuing_plan.py',
      'core/producer/historical_research_v1.py','core/producer/supply_core.py',
      'core/producer/semantic_ast_v1.py'}
  need(type(policy['files'])is dict and set(policy['files'])==self.files and all(
      type(pin)is str and re.fullmatch('[a-f0-9]{64}',pin) for pin in policy['files'].values()),
      'pit_panel_frozen_files')
  self.pins=policy['files']
  self.volume=policy['research_volume']
  need(type(self.volume)is str and re.fullmatch(r'qf-r[a-z0-9-]{1,100}',self.volume),'pit_panel_research_volume')
  self.identity=sha(wire(policy))
  self.root=root
  self.call=call
  self.permitted=permitted

 def verify(self):
  for name,pin in self.pins.items():
   path=self.bundle/name
   need(path.resolve()==path and path.is_file() and 0<path.stat().st_size<=131072
        and sha(path.read_bytes())==pin,'pit_panel_bundle_changed:'+name)
  config=strict_json(self.policy.read_bytes())
  required={'window_days','warmup_hours','min_symbols','capital','fee_bps'}
  need(type(config)is dict and set(config)-{'history_start_utc','null_draws'}==required
      and all(type(config[k])is int and config[k]>0 for k in required),'pit_panel_run_policy')
  if 'history_start_utc' in config:
   start=config['history_start_utc']
   need(type(start)is str and re.fullmatch(r'\d{4}-\d{2}-\d{2}',start)
        and date.fromisoformat(start).isoformat()==start,'pit_panel_history_start_utc')
  draws=config.get('null_draws',0)
  need(type(draws)is int and draws>=0,'pit_panel_null_draws')

 def active_config(self):
  return active_research_config(self.call,self.volume)

 def observe(self,daily,feed):
  day=daily['day']
  need(re.fullmatch(r'\d{4}-\d{2}-\d{2}',day)and date.fromisoformat(day)>=date.fromisoformat(feed['start_utc']),
       'pit_panel_published_day')
  intent=dict(day=day,scope_sha256=self.identity,feed_sha256=sha(wire(feed)))
  output=self.root/'closed-day-screens'/(sha(wire(intent))+'.json')
  need(output.resolve()==output,'pit_panel_output_boundary')
  if output.exists():
   raw=output.read_bytes()
   receipt=strict_json(raw)
   need(receipt['intent']==intent and receipt['result']['load']['qualification']=='NOT_GRANTED',
        'pit_panel_original_result_changed')
  else:
   if not self.permitted():return dict(intent,status='WAIT_CONTROL')
   self.verify()
   active=self.active_config()
   if active is None:return dict(intent,status='WAIT_RESEARCH_CONFIGURATION',reason='ACTIVE_RESEARCH_CONFIG_UNAVAILABLE')
   result=subprocess.run([sys.executable,'-I','-B','-c',
       'import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module("run_closed_day_panel",run_name="__main__")',
       str(self.bundle/'tools'),'--policy',str(self.policy),'--root',str(self.root),
       '--day',day,'--start',feed['start_utc'],'--bind-active-reservations','--symbols',*feed['symbols']],
       cwd=self.bundle,env={'PATH':os.defpath,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'},
       input=active,capture_output=True,timeout=20)
   need(result.returncode==0 and 0<len(result.stdout)<=262144,'pit_panel_child_failed')
   value=strict_json(result.stdout)
   if value.get('status')=='WAIT_RESEARCH_CONFIGURATION':
    return dict(intent,status=value['status'],reason=value['reason'])
   need(value['load']['source']=='PUBLISHED_CLOSED_UTC_DAYS' and value['load']['qualification']=='NOT_GRANTED'
        and value['load']['reserved_checked'] is True,'pit_panel_result_scope')
   if value['status']=='WAIT_CLOSED_DAY_COHORT':
    return dict(intent,status=value['status'],uncovered=value['load']['uncovered'])
   receipt=dict(intent=intent,result=value,active_research_config_sha256=sha(active))
   output.parent.mkdir(parents=True,exist_ok=True)
   atomic(output,receipt)
   raw=output.read_bytes()
  return dict(intent,status=receipt['result']['status'],receipt=str(output),receipt_sha256=sha(raw))


def drain_coarse_child(pit, now):
 """Finish owned PIT children without dispatching their successors."""
 if pit is None:return 'DRAINED'
 waiting=False
 for coarse,state_key,fine_key in ((pit.coarse,'coarse_blocks','fine_delivery'),
                                    (getattr(pit,'coarse_closed',None),'coarse_closed_blocks','fine_closed_delivery')):
  if coarse is None:
   prior=pit.state.get('pit_archive',{})
   if prior.get(state_key,{}).get('status')=='RUNNING' or prior.get(fine_key,{}).get('state') in ('FINE_EXPORT_RUNNING','FINE_DEVELOPMENT_PLANNING'):return 'UNKNOWN'
   continue
  prior=pit.state.get('pit_archive',{}).get(state_key,{})
  if coarse.child is None:
   if prior.get('status')=='RUNNING':return 'UNKNOWN'
  else:
   result=coarse.tick(prior,now)
   if result is None:waiting=True
   else:
    pit.save(**{state_key:result})
    if result.get('status')=='RUNNING':waiting=True
    elif result.get('status') not in ('RAN','FAILED','START_NOT_RELEASED'):return 'UNKNOWN'
  if coarse.fine_child is not None:
   if coarse.fine_child.poll() is None:waiting=True
   else:
    pit.tick_fine_delivery(now,coarse=coarse,state_key=fine_key)
    if coarse.fine_child is not None:return 'UNKNOWN'
  if coarse.fine_child is None and pit.state.get('pit_archive',{}).get(fine_key,{}).get('state') in ('FINE_EXPORT_RUNNING','FINE_DEVELOPMENT_PLANNING'):
   return 'UNKNOWN'
 if pit.child is not None:
  if pit.child.poll() is None:waiting=True
  else:
   pit.finish_collector_child(now)
   if pit.child is not None:return 'UNKNOWN'
 prior=pit.state.get('pit_archive',{})
 if prior.get('phase')=='UNKNOWN_ORPHANED' or (prior.get('phase')=='STARTING' and pit.child is None):return 'UNKNOWN'
 if pit.venue_child is not None:
  if not prior.get('venue_pending'):return 'UNKNOWN'
  if pit.venue_child.poll() is None:waiting=True
  else:
   pit.venue_step(prior,now)
   if pit.venue_child is not None:return 'UNKNOWN'
 elif prior.get('venue_pending'):return 'UNKNOWN'
 return 'WAIT' if waiting else 'DRAINED'


class CoarseBlocks:
 """Run bounded attempts on the original research journal outside the Host loop."""

 files={
     'COARSE.json','config/node_research.json','tools/run_research_block.py',
     'tools/research_batch.py','tools/alpha_factory.py','tools/panel_from_pit.py',
     'tools/vec_panel_screen.py','producer/__init__.py','producer/pit_history.py',
     'core/producer/research_allocation.py','core/producer/continuing_plan.py',
     'core/producer/research_generator.py',
     'core/producer/historical_research_v1.py','core/producer/supply_core.py',
     'core/producer/semantic_ast_v1.py'}
 numeric=('capital','fee_bps','budget_seconds')
 integers=('min_n','draws','confirm_draws','warmup_hours','workers')
 # Snapshot the manifest and, when selected, the frozen research configuration.
 # Archive objects keep their original paths; evaluation holds no acquisition lock.
 evaluate="""import hashlib,os,runpy,shutil,signal,stat,sys,tempfile
from pathlib import Path
def terminate(signum,frame):
    raise SystemExit(128+signum)
signal.signal(signal.SIGTERM,terminate)
identity,fd,config_pin,program,*args=sys.argv[1:]
if os.read(0,1)!=b'1':
    raise SystemExit(76)
with tempfile.TemporaryDirectory(prefix='qf-coarse-input-') as snapshot:
    with os.fdopen(int(fd),'rb') as original, (Path(snapshot)/'manifest.json').open('xb') as copy:
        shutil.copyfileobj(original,copy)
    if config_pin!='-':
        runtime=args.index('--runtime')+1
        config=Path(args[runtime])/'config/node_research.json'
        with os.fdopen(os.open(config,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as original:
            if config.resolve()!=config or not stat.S_ISREG(os.fstat(original.fileno()).st_mode):
                raise ValueError('coarse_research_configuration_changed')
            raw=original.read(32769)
        if not 0<len(raw)<=32768 or hashlib.sha256(raw).hexdigest()!=config_pin:
            raise ValueError('coarse_research_configuration_changed')
        # Both profile and reserved-window reads consume these same verified bytes.
        (Path(snapshot)/'config').mkdir()
        (Path(snapshot)/'config/node_research.json').write_bytes(raw)
        args[runtime]=snapshot
    source_root=snapshot
    if '--closed-day-source' in args or '--closed-day-auto-policy' in args:
        import json
        option='--closed-day-auto-policy' if '--closed-day-auto-policy' in args else '--closed-day-source'
        source=Path(args[args.index(option)+1])
        expected=args[args.index(option+'-sha256')+1]
        raw=source.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError('coarse_closed_day_source_changed')
        source_root=json.loads(raw)['source_root']
    sys.argv=[program,'--root',source_root,*args]
    runpy.run_path(program,run_name='__main__')
"""

 def __init__(self,policy,root,call,permitted,interval,record_started,publish=None,*,closed_lane=False,record_fine_started=None):
  need(type(policy)is dict and set(policy)-{'fine_panel','fee_quote'} in ({'research_volume','files'},{'research_config_source','files'})
       and type(policy.get('fine_panel',False)) is bool,'coarse_host_policy')
  self.fee_quote=policy.get('fee_quote')
  if self.fee_quote is not None:
   need(type(self.fee_quote)is dict and set(self.fee_quote)=={'scope','producer','authorized_pairs','candidate_fee_stage'}
        and type(self.fee_quote['scope']) is dict and type(self.fee_quote['producer']) is str
        and type(self.fee_quote['authorized_pairs']) is list and type(self.fee_quote['candidate_fee_stage']) is bool,
        'coarse_fee_quote_policy')
  self.fine_enabled=policy.get('fine_panel',False)
  self.fine_publish=publish
  self.record_fine_started=record_fine_started
  self.fine_child=None
  self.volume=policy.get('research_volume')
  if 'research_volume' in policy:
   need(type(self.volume)is str and re.fullmatch(r'qf-r[a-z0-9-]{1,100}',self.volume),'coarse_research_volume')
  else:
   need(policy['research_config_source']=='PINNED_BUNDLE','coarse_research_config_source')
  self.pins=policy['files']
  need(type(self.pins)is dict and set(self.pins)-{'FUNDING.json','tools/alpha_grammar.py','core/producer/development_funnel.py','CLOSED_DAY.json','CLOSED_DAY_AUTO.json','tools/closed_day_source.py'}==self.files and all(
      type(pin)is str and re.fullmatch('[a-f0-9]{64}',pin) for pin in self.pins.values()),'coarse_frozen_files')
  self.closed_auto='CLOSED_DAY_AUTO.json' in self.pins
  need(not (self.closed_auto and 'CLOSED_DAY.json' in self.pins)
       and (('CLOSED_DAY.json' in self.pins or self.closed_auto)==('tools/closed_day_source.py' in self.pins))
       and ('CLOSED_DAY.json' not in self.pins or 'FUNDING.json' in self.pins),'coarse_closed_day_files')
  self.development_fine='core/producer/development_funnel.py' in self.pins
  self.bundle=HERE/('pit-coarse-closed' if closed_lane else 'pit-coarse')
  self.closed_lane=closed_lane
  self.state_root=root/('coarse-closed-blocks' if closed_lane else 'coarse-blocks')
  self.identity=sha(wire(policy))
  self.root,self.call,self.permitted,self.interval=root,call,permitted,interval
  self.child=None
  self.observe_after=0
  self.record_started=record_started

 def maybe_bind_fee(self,args,scope):
  """The existing Host is the sole creator; UNKNOWN leaves original arguments intact."""
  if self.fee_quote is None or self.volume is None:return args
  try:
   spec=strict_json((self.bundle/'COARSE.json').read_bytes());pools=spec['pools']
   if (type(pools)is not list or len(pools)!=1 or type(pools[0])is not list or not pools[0]
       or any(type(s)is not str or not s.endswith('USDT') for s in pools[0])):raise ValueError('pool')
   pairs=[s[:-4]+'/USDT:USDT' for s in pools[0]]
   request=dict(self.fee_quote,pairs=pairs,at=datetime.now(timezone.utc).isoformat())
   quote=read_research_fee_quote(self.call,self.volume,self.pins['config/node_research.json'],request)
   if quote.get('state')!='QUOTE_BRIDGE':raise ValueError('quote')
   directory=self.state_root/'fee-bindings';directory.mkdir(mode=0o700,parents=True,exist_ok=True)
   if directory.is_symlink() or directory.resolve()!=directory:raise ValueError('directory')
   raw=wire({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':quote});pin=sha(raw);path=directory/(pin+'.json')
   try:
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
   except FileExistsError:
    if path.is_symlink() or path.resolve()!=path or path.read_bytes()!=raw:raise ValueError('binding_conflict')
   else:
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    sync_directory(directory)
   result=list(args);i=result.index('--fee-bps')+1;old=result[i];result[i]=quote['base_fee_bps']
   result+=['--fee-binding-sha256',pin,'--fee-fallback-bps',old]
   scope.update(research_fee_quote_state='QUOTE_BOUND_FOR_LAUNCH',research_fee_binding_sha256=pin)
   return result
  except (ValueError,KeyError,TypeError,AttributeError,OSError,subprocess.TimeoutExpired):
   scope['research_fee_quote_state']='UNKNOWN'
   return args

 def arguments(self,now=None):
  for name,pin in self.pins.items():
   path=self.bundle/name
   need(path.resolve()==path and path.is_file() and path.stat().st_size<=(16_000_000 if name in ('CLOSED_DAY.json','CLOSED_DAY_AUTO.json','FUNDING.json') else 262144)
        and sha(path.read_bytes())==pin,'coarse_bundle_changed:'+name)
  spec=strict_json((self.bundle/'COARSE.json').read_bytes())
  fields={'start','end','pools','generators',*self.numeric,*self.integers}
  need(type(spec)is dict and set(spec)-{'partial_quarters','alpha_rebalances','start_hour','end_hour'}==fields
       and type(spec.get('partial_quarters',False))is bool
       and all(type(spec[k])is int and spec[k]>0 for k in self.integers)
       and all(type(spec[k])in (int,float) and math.isfinite(spec[k]) and spec[k]>0 for k in self.numeric),
       'coarse_run_policy')
  need(all(type(spec[k])is str for k in ('start','end')),'coarse_run_window')
  start,end=(date.fromisoformat(spec[k]) for k in ('start','end'))
  need(start.isoformat()==spec['start'] and end.isoformat()==spec['end'] and start<end,'coarse_run_window')
  partial=spec.get('partial_quarters',False)
  if partial:
   # The pinned half-open window may end on a quarter boundary.
   last=end-timedelta(days=1)
   need(start.year==last.year and (start.month-1)//3==(last.month-1)//3,'coarse_partial_quarter_window')
  pools=spec['pools']
  need(type(pools)is list and pools and all(type(pool)is list and pool and all(
       type(symbol)is str and re.fullmatch(r'[^\x00-\x20/\\.]{1,128}',symbol) and not symbol.startswith('-')
       for symbol in pool) for pool in pools),'coarse_run_pools')
  gen=spec['generators']
  need(type(gen)is list and gen and all(type(g)is str and re.fullmatch(r'xs_grid|alpha:[a-z_]+|grammar:[a-z_]+:(?:0|[1-9][0-9]*)(?:\.\.(?:0|[1-9][0-9]*))?',g)
       for g in gen),'coarse_run_generators')
  if any(g.startswith('grammar:') for g in gen):
   need('tools/alpha_grammar.py' in self.pins,'coarse_grammar_source_unpinned')
  need(self.state_root.resolve()==self.state_root,'coarse_state_boundary')
  start_hour,end_hour=spec.get('start_hour',0),spec.get('end_hour',0)
  need(all(type(v)is int and 0<=v<24 for v in (start_hour,end_hour)),'coarse_hour_window')
  need(('CLOSED_DAY.json' in self.pins or self.closed_auto) or (start_hour==0 and end_hour==0),'coarse_hour_source')
  args=[str(self.bundle/'tools/run_research_block.py'),
        '--runtime',str(self.bundle),'--state',str(self.state_root),
        '--start',spec['start']+f'T{start_hour:02d}:00:00Z','--end',spec['end']+f'T{end_hour:02d}:00:00Z','--generators',*gen]
  if 'CLOSED_DAY.json' in self.pins:
   args+=['--closed-day-source',str(self.bundle/'CLOSED_DAY.json'),
          '--closed-day-source-sha256',self.pins['CLOSED_DAY.json']]
  if self.closed_auto:
   as_of=datetime.fromtimestamp(time.time() if now is None else now,timezone.utc).date().isoformat()
   args+=['--closed-day-auto-policy',str(self.bundle/'CLOSED_DAY_AUTO.json'),
          '--closed-day-auto-policy-sha256',self.pins['CLOSED_DAY_AUTO.json'],'--closed-day-as-of',as_of]
  for pool in pools:args+=['--pool',*pool]
  for key in (*self.numeric,*self.integers):args+=['--'+key.replace('_','-'),str(spec[key])]
  if 'alpha_rebalances' in spec:
   periods=spec['alpha_rebalances']
   need(type(periods)is list and periods and all(type(n)is int and n>0 for n in periods)
        and len(periods)==len(set(periods)),'coarse_alpha_rebalances')
   args+=['--alpha-rebalances',*(str(n) for n in periods)]
  # Each child owns at most one block. Continuations return through the
  # original Host loop and recheck the research control before claiming.
  args+=['--max-blocks','1']
  if partial:args.append('--partial-quarters')
  if 'FUNDING.json' in self.pins:args+=['--exact-settlements',str(self.bundle/'FUNDING.json')]
  return args,spec['budget_seconds']

 @staticmethod
 def observe_fine_child(prior):
  pid,identity=prior.get('pid'),prior.get('child_identity')
  if type(pid)is not int or pid<=1 or type(identity)is not str or not re.fullmatch(r'qf-fine-(?:plan|[a-f0-9]{64})',identity):
   return 'IDENTITY_UNKNOWN'
  if sys.platform=='linux':
   try:
    with Path('/proc',str(pid),'cmdline').open('rb') as f:argv=f.read(4096)
   except FileNotFoundError:return 'EXITED'
   except OSError:return 'IDENTITY_UNKNOWN'
   return 'PRESENT' if identity.encode() in argv.split(b'\0') else 'EXITED'
  try:result=subprocess.run(['/bin/ps','-ww','-p',str(pid),'-o','command='],stdin=subprocess.DEVNULL,capture_output=True,timeout=2)
  except (OSError,subprocess.TimeoutExpired):return 'IDENTITY_UNKNOWN'
  if result.returncode==1 and not result.stdout and not result.stderr:return 'EXITED'
  if result.returncode!=0 or not result.stdout:return 'IDENTITY_UNKNOWN'
  return 'PRESENT' if identity.encode() in result.stdout.split() else 'EXITED'

 @staticmethod
 def observe_child(prior):
  pid,identity=prior.get('pid'),prior.get('child_identity')
  if type(pid)is not int or pid<=1 or type(identity)is not str or not re.fullmatch(r'qf-coarse-[a-f0-9]{32}',identity):
   return 'IDENTITY_UNKNOWN'
  if sys.platform=='linux':
   # The ARM64 isolation image need not install a separate ps binary.
   try:
    with Path('/proc',str(pid),'cmdline').open('rb') as f:argv=f.read(4096)
   except FileNotFoundError:return 'EXITED'
   except OSError:return 'IDENTITY_UNKNOWN'
   return 'PRESENT' if identity.encode() in argv.split(b'\0') else 'EXITED'
  try:
   result=subprocess.run(['/bin/ps','-ww','-p',str(pid),'-o','command='],
                         stdin=subprocess.DEVNULL,capture_output=True,timeout=2)
  except (OSError,subprocess.TimeoutExpired):
   return 'IDENTITY_UNKNOWN'
  if result.returncode==1 and not result.stdout and not result.stderr:return 'EXITED'
  if result.returncode!=0 or not result.stdout:return 'IDENTITY_UNKNOWN'
  return 'PRESENT' if identity.encode() in result.stdout.split() else 'EXITED'

 def tick(self,prior,now):
  if self.child is not None:
   code=self.child.poll()
   if code is None:
    if (not prior.get('over_budget') and
        time.monotonic()-self.started_monotonic>self.budget_seconds):
     return dict(self.started,over_budget=True)
    return None
   self.child=None
   try:
    self.output.seek(0);raw=self.output.read(262145)
    self.errors.seek(0);error=self.errors.read(2048)
   finally:
    self.output.close();self.errors.close()
   finished=dict(self.started,next_at=now+self.interval,over_budget=prior.get('over_budget',False))
   if code==76:return dict(finished,status='START_NOT_RELEASED')
   if code not in (0,75):
    return dict(finished,status='FAILED',exit_code=code,reason=error.decode(errors='replace').strip())
   need(0<len(raw)<=262144,'coarse_result_bound')
   value=strict_json(raw)
   need(type(value)is dict and value.get('schema')=='QF_RESEARCH_BLOCK_RUN_V1'
        and value.get('scope')=='COARSE_RESEARCH_ONLY'
        and value.get('qualification')=='NOT_GRANTED','coarse_result_scope')
   if code==75:
    need(value.get('status')=='BUSY','coarse_busy_result')
    return dict(finished,status='WAIT_RUNNING',result_sha256=sha(raw))
   need(value.get('status')=='RAN' and type(value.get('exhausted'))is bool
        and all(type(value.get(key))is int and value[key]>=0 for key in
                ('run_this_call','net_new_effective_this_call','remaining'))
        and value['run_this_call']<=1,'coarse_result_counters')
   if 'fine_screen_source' in value:
    # Earlier children have no prefix observation. Their absence is unknown.
    source=value['fine_screen_source']
    fields={'blocks_sha256','handoff_sha256','m','survivors','first'}
    def pin(v):return type(v)is str and re.fullmatch('[0-9a-f]{64}',v)is not None
    first=source.get('first') if type(source)is dict else None
    totals=value.get('totals',{})
    origin=first.get('first_listed') if type(first)is dict else None
    valid_origin=(origin is None or type(origin)is dict and set(origin)=={'sha256','bytes','m'}
                  and pin(origin['sha256'])and type(origin['bytes'])is int and origin['bytes']>0
                  and type(origin['m'])is int and origin['m']>0)
    valid=(type(source)is dict and set(source)==fields and pin(source['blocks_sha256'])and pin(source['handoff_sha256'])
           and type(source['m'])is int and type(source['survivors'])is int and 0<=source['survivors']<=source['m']
           and type(totals)is dict and (source['m'],source['survivors'])==(totals.get('blocks_screened'),totals.get('survivors_current_level'))
           and (first is None if not source['survivors'] else type(first)is dict and valid_origin
                and set(first)=={'question_id','block_id','receipt_sha256','first_listed'}
                and all(pin(first[k])for k in ('question_id','block_id','receipt_sha256'))))
    finished['fine_screen_source']=source if valid else {'status':'UNKNOWN','reason':'coarse_handoff_source'}
   supply=value.get('grammar_supply',{})
   need(type(supply)is dict and all(type(supply[k])is bool for k in
        ('unopened_pages_remain','frontier_advanced') if k in supply),'coarse_supply_counters')
   if ((value['run_this_call']==1 and value['remaining']>0)
       or value.get('stop')=='QUOTE_EXPIRED_RETRY_FIXED'
       or not value['exhausted'] and supply.get('unopened_pages_remain') and supply.get('frontier_advanced')):
    finished['next_at']=now
   return dict(finished,status=value['status'],result_sha256=sha(raw),exhausted=value['exhausted'],
               **({'grammar_supply':supply} if supply else {}),**{key:value[key] for key in ('run_this_call','net_new_effective_this_call','remaining','wait','stop')})
  if prior.get('status')=='RUNNING':
   check_at=time.monotonic()
   if check_at<self.observe_after:return None
   self.observe_after=check_at+5
   observed=self.observe_child(prior)
   if observed=='EXITED':
    return dict(prior,status='RECONCILE_ORIGINAL',observation=observed,next_at=now)
   overdue=now>prior.get('budget_until',now)
   if prior.get('observation')!=observed or overdue!=prior.get('over_budget',False):
    return dict(prior,observation=observed,over_budget=overdue)
   return None
  if prior.get('scope_sha256')==self.identity and now<prior.get('next_at',0):return None
  manifest=(self.root/'manifest.json').stat()
  scope=dict(scope_sha256=self.identity,manifest_revision=[manifest.st_ino,manifest.st_size,manifest.st_mtime_ns],
             next_at=now+self.interval)
  if (prior.get('exhausted') is True and prior.get('scope_sha256')==self.identity
      and prior.get('manifest_revision')==scope['manifest_revision']
      and (self.state_root/'blocks.jsonl').is_file()
      and not (self.state_root/'pending_attempt.json').exists() and not self.closed_auto):return None
  if not self.permitted():return dict(scope,status='WAIT_CONTROL')
  args,budget=self.arguments(now)
  args=self.maybe_bind_fee(args,scope)
  config_pin=self.pins['config/node_research.json']
  if self.volume is not None:
   active=active_research_config(self.call,self.volume)
   if active is None or sha(active)!=config_pin:
    return dict(scope,status='WAIT_RESEARCH_CONFIGURATION')
  else:
   scope['research_config_source']='PINNED_BUNDLE'
  # Acquisition replaces this file atomically. Open it once so a publish
  # during calculation cannot change the evaluator's input fingerprint.
  with os.fdopen(os.open(self.root/'manifest.json',os.O_RDONLY|os.O_NOFOLLOW),'rb') as manifest:
   info=os.fstat(manifest.fileno())
   need(stat.S_ISREG(info.st_mode),'coarse_manifest_file')
   scope['manifest_revision']=[info.st_ino,info.st_size,info.st_mtime_ns]
   if not self.permitted():return dict(scope,status='WAIT_CONTROL')
   return self.start(args,scope,config_pin,manifest.fileno(),now,budget)

 def start(self,args,scope,config_pin,archive_fd,now,budget):
  identity='qf-coarse-'+os.urandom(16).hex()
  if scope.get('research_fee_binding_sha256'):
   args=list(args)+['--fee-host-state',str(HERE/'runtime-state/HOST_STATE.json'),
                    '--fee-host-lane','coarse_closed_blocks' if self.closed_lane else 'coarse_blocks',
                    '--fee-host-child',identity]
  self.output=tempfile.TemporaryFile()
  try:
   self.errors=tempfile.TemporaryFile()
   try:
    command=[sys.executable,'-I','-B','-c',self.evaluate,identity,str(archive_fd),
             config_pin if self.volume is None else '-',*args]
    self.child=subprocess.Popen(command,cwd=self.bundle,stdin=subprocess.PIPE,stdout=self.output,
       stderr=self.errors,pass_fds=(archive_fd,),
       env={'PATH':os.defpath,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})
   except OSError:
    self.errors.close()
    raise
  except OSError:
   self.output.close()
   raise
  self.started_monotonic=time.monotonic()
  self.budget_seconds=budget
  self.started=dict(scope,status='RUNNING',pid=self.child.pid,child_identity=identity,budget_until=now+budget,
                    active_research_config_sha256=config_pin,journal=str(self.state_root/'blocks.jsonl'))
  # A death before the existing state write closes the pipe without a byte.
  # A death after release leaves the original child identity on disk.
  with self.child.stdin as release:
   self.record_started(self.started)
   try:os.write(release.fileno(),b'1')
   except BrokenPipeError:pass

 @staticmethod
 def fine_handoff(handoff):
  if not handoff.is_file():return []
  with handoff.open('rb')as stream:raw=stream.read(1_000_001)
  need(0<len(raw)<=1_000_000,'fine_host_handoff_bound')
  return strict_json(raw)['current']

 @staticmethod
 def fine_failure(work,question,receipt,*,development=False):
  scope='.development' if development else ''
  marker=work/(question+scope+'.retry.json')
  if not marker.exists():return {}
  need(marker.resolve()==marker and marker.is_file() and marker.stat().st_size<=8192,
       'fine_host_retry_marker')
  prior=strict_json(marker.read_bytes())
  return prior if prior.get('receipt_sha256')==receipt else {}

 def defer_fine(self,work,question,receipt,reason,now,*,development=False):
  old=self.fine_failure(work,question,receipt,development=development)
  failures=min(old.get('failures',0)+1,4)
  evidence=dict(question=question,receipt_sha256=receipt,reason=reason,failures=failures,
                retry_at=now+self.interval*2**failures)
  scope='.development' if development else ''
  atomic(work/(question+scope+'.retry.json'),evidence)
  return dict(state='FINE_CANDIDATE_DEFERRED',**evidence)

 @staticmethod
 def fine_directory(work,question,receipt,*,development=False):
  if development:return work/sha((question+receipt+'DEVELOPMENT_FINE_ONLY').encode('ascii'))
  legacy=work/(question+'-'+receipt)
  try:
   legacy.lstat()
  except OSError as error:
   if error.errno not in (errno.ENOENT,errno.ENAMETOOLONG):raise
   # Both identities still bind a stable retry directory. Keep the suffix
   # short enough for futures members under the existing Mac archive.
   return work/sha((question+receipt).encode('ascii'))
  return legacy

 def tick_fine(self,prior,now,history_exits=()):
  """Use the same frozen evaluator; publish only a complete, current public book."""
  if not self.fine_enabled:return None
  if self.fine_publish is None:return dict(state='WAIT_FINE_RESIDENT')
  work=self.state_root/'fine-books'
  need(work.resolve()==work,'fine_host_output_boundary')
  if self.fine_child is not None:
   code=self.fine_child.poll()
   if code is None:
    if not self.fine_cancelled and time.monotonic()>=self.fine_deadline:
     self.fine_child.terminate()
     self.fine_cancelled=True
    return None
   self.fine_child=None
   try:
    self.fine_output.seek(0);raw=self.fine_output.read(8193)
    self.fine_errors.seek(0);error=self.fine_errors.read(2048)
   finally:
    self.fine_output.close();self.fine_errors.close()
   if code!=0 or self.fine_cancelled:
    reason=error.decode(errors='replace').strip().splitlines()
    if self.fine_question is None:
     return dict(state='WAIT_FINE_DEVELOPMENT_PLAN',next_at=now+self.interval,
                 reason=(reason or [str(code)])[-1][:160])
    return self.defer_fine(work,self.fine_question,self.fine_receipt,
                           'fine_export_budget' if self.fine_cancelled else (reason or [str(code)])[-1][:160],now,
                           development=self.fine_development_export)
   try:
    exported=strict_json(raw)
    if self.fine_question is None:
     plan=exported.get('current')
     need(0<len(raw)<=8192 and exported.get('state')=='FINE_DEVELOPMENT_PLANNED'
          and type(plan)is list and len(plan)<=16 and re.fullmatch('[a-f0-9]{64}',exported.get('blocks_sha256',''))
          and type(exported.get('unavailable_receipts'))is int and exported['unavailable_receipts']>=0,
          'fine_host_development_plan')
     return dict(exported,next_at=now if plan else now+self.interval)
    need(0<len(raw)<=8192 and exported.get('state')=='FINE_BOOK_EXPORTED'
         and exported['question']==self.fine_question and exported['receipt_sha256']==self.fine_receipt
         and (exported.get('selection_scope')=='DEVELOPMENT_FINE_ONLY')==self.fine_development_export,
         'fine_host_export_identity')
   except (ValueError,KeyError,TypeError) as error:
    if self.fine_question is None:
     return dict(state='WAIT_FINE_DEVELOPMENT_PLAN',reason=str(error)[:160],next_at=now+self.interval)
    return self.defer_fine(work,self.fine_question,self.fine_receipt,str(error)[:160],now,
                           development=self.fine_development_export)
   return dict(state='FINE_BOOK_READY',question=self.fine_question,exported=exported)
  previous_exits=prior.get('observed_history_exits',history_exits)
  completed_since_wait=(prior.get('state')=='FINE_BOOK_READY'
     and prior.get('last_wait')=='WAIT_EXISTING_FINE_CAMPAIGN'
     and not prior.get('last_error')
     and any(identity not in previous_exits for identity in history_exits))
  if now<prior.get('next_at',0) and not completed_since_wait:return None
  if not self.permitted():return None
  if prior.get('state')=='FINE_BOOK_READY':
   question=prior['question']
   exported=prior['exported']
   receipt_sha=exported['receipt_sha256']
   need(all(type(x)is str and re.fullmatch('[a-f0-9]{64}',x) for x in (question,receipt_sha)),
        'fine_host_question_or_receipt')
   development=exported.get('selection_scope')=='DEVELOPMENT_FINE_ONLY'
   scope='.development' if development else ''
   directory=self.fine_directory(work,question,receipt_sha,development=development)
   marker=work/(question+scope+'.json')
   if marker.exists():
    need(marker.resolve()==marker and marker.is_file() and marker.stat().st_size<=8192,'fine_host_marker')
    receipt=strict_json(marker.read_bytes())
    need(receipt['question']==question and receipt['packet_sha256']==exported['packet_sha256']
         and receipt['state']=='FINE_COARSE_BOOK_DELIVERED','fine_host_marker_identity')
   else:
    handoff=self.fine_handoff(self.state_root/'handoff.json')
    if development:
     need(self.development_fine,'fine_host_development_source_not_pinned')
     if self.child is not None:return None
     if any(row.get('question_id')==question for row in handoff):
      return dict(state='FINE_DEVELOPMENT_PROMOTED_TO_BY',question=question,next_at=now)
     packet=directory/'PACKET.json'
     need(packet.resolve()==packet and packet.is_file() and packet.stat().st_size<=500_000,
          'fine_host_development_packet')
     raw=packet.read_bytes()
     body=strict_json(raw)
     need(sha(raw)==exported['packet_sha256'] and body.get('selection_scope')=='DEVELOPMENT_FINE_ONLY'
          and body.get('question_id')==question and body.get('coarse_original_receipt')==receipt_sha,
          'fine_host_development_packet_identity')
    elif not any(row.get('question_id')==question and row.get('receipt_sha256')==receipt_sha
                 for row in handoff):
     return self.defer_fine(work,question,receipt_sha,'fine_host_candidate_left_handoff',now)
    try:reply=self.fine_publish(directory,exported)
    except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as error:
     # The receiver may already hold this request. Retain the same bytes;
     # its campaign lock and terminal check still gate any later book.
     return self.defer_fine(work,question,receipt_sha,str(error)[:160],now,development=development)
    if reply['state']!='FINE_COARSE_BOOK_DELIVERED':
     lock_busy=reply['state']=='WAIT_FINE_PUBLICATION_CONTROL' and reply.get('retry_cause')=='LOCK_BUSY'
     retry_interval=min(self.interval,60) if lock_busy else self.interval
     return dict(prior,last_wait=reply['state'],next_at=now+retry_interval,
                 observed_history_exits=list(history_exits),last_error=None)
    receipt=dict(question=question,block_id=exported['block_id'],**reply)
    atomic(marker,receipt)
   if directory.exists():shutil.rmtree(directory)
   return receipt
  if self.child is not None:return None
  questions=[]
  handoff=self.fine_handoff(self.state_root/'handoff.json')
  by={row.get('question_id') for row in handoff}
  planned=prior.get('current',[]) if self.development_fine and prior.get('state')=='FINE_DEVELOPMENT_PLANNED' else []
  for rows,development in ((handoff,False),(planned,True)):
   scope='.development' if development else ''
   for row in rows:
    question,receipt=row.get('question_id'),row.get('receipt_sha256')
    need(all(type(x)is str and re.fullmatch('[a-f0-9]{64}',x) for x in (question,receipt)),
         'fine_host_question_or_receipt')
    if development and question in by:continue
    deferred=self.fine_failure(work,question,receipt,development=development)
    if (development or row.get('expr')) and now>=deferred.get('retry_at',0) and not (work/(question+scope+'.json')).exists():
     questions.append((row['fine_priority'] if development else row['p'],question,receipt))
   if questions:break
  if not questions and not self.development_fine:return None
  args,budget=self.arguments(now)
  need('FUNDING.json' in self.pins or self.closed_auto,'fine_host_exact_funding_missing')
  work.mkdir(exist_ok=True)
  question=receipt=None
  if questions:
   _,question,receipt=min(questions)
   directory=self.fine_directory(work,question,receipt,development=development)
   args+=['--fine-export',question,'--fine-destination',str(directory)]
   if development:
    args+=['--fine-development-receipt',receipt]
  else:
   args+=['--fine-development-list']
  config_pin=self.pins['config/node_research.json']
  if self.volume is not None:
   active=active_research_config(self.call,self.volume)
   if active is None or sha(active)!=config_pin:return dict(state='WAIT_RESEARCH_CONFIGURATION',next_at=now+self.interval)
  with os.fdopen(os.open(self.root/'manifest.json',os.O_RDONLY|os.O_NOFOLLOW),'rb')as manifest:
   need(stat.S_ISREG(os.fstat(manifest.fileno()).st_mode),'fine_host_manifest')
   self.fine_question,self.fine_receipt=question,receipt
   self.fine_development_export=development and question is not None
   self.fine_cancelled=False
   self.fine_deadline=time.monotonic()+budget
   self.fine_output=tempfile.TemporaryFile()
   self.fine_errors=tempfile.TemporaryFile()
   try:
    self.fine_child=subprocess.Popen([sys.executable,'-I','-B','-c',self.evaluate,
      'qf-fine-'+(question or 'plan'),str(manifest.fileno()),config_pin if self.volume is None else '-',*args],
      cwd=self.bundle,stdin=subprocess.PIPE,stdout=self.fine_output,stderr=self.fine_errors,
      pass_fds=(manifest.fileno(),),env={'PATH':os.defpath,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})
   except OSError:
    self.fine_output.close();self.fine_errors.close()
    raise
   started=dict(state='FINE_EXPORT_RUNNING',question=question) if question else dict(state='FINE_DEVELOPMENT_PLANNING')
   if self.record_fine_started is not None:
    started.update(pid=self.fine_child.pid,child_identity='qf-fine-'+(question or 'plan'))
   with self.fine_child.stdin as release:
    if self.record_fine_started is not None:self.record_fine_started(started)
    try:os.write(release.fileno(),b'1')
    except BrokenPipeError:pass
  return started


BOOK_QUOTE_LEAD_SECONDS=3
# Four observed native exits took up to 34.6 s to reach a durable DECIDED.
# An exit only advances the retry hint. The receiver still checks the entire
# previous campaign under its original write locks.
FINE_EXIT_SETTLE_SECONDS=45

class PublicPIT:
 """Bound public archive work inside the existing Host lifetime."""

 def __init__(self,policy,state,persist,permitted,call=None,fine_publish=None):
  need(type(policy)is dict and set(policy)-{'closed_day_feed','closed_day_screen','closed_day_screen_feed','coarse_blocks','coarse_closed_blocks','weekly_replay_inputs','weekly_venue_sha256','weekly_quote_schedule'}=={'root','source_sha256','files','workers','batches','interval_seconds'},
       'pit_host_policy')
  need(all(type(policy[k])is int and policy[k]>0 for k in ('files','workers','batches','interval_seconds'))
       and policy['batches']>=2,'pit_host_bounded_batches')
  self.root=Path(policy['root'])
  area=(Path.home()/'.local/state/quant-fabric').resolve()
  need(self.root.is_relative_to(area) and self.root.resolve(strict=True)==self.root,'pit_host_original_root')
  self.source=HERE/'pit_history.py'
  self.receipt=HERE/'runtime-state/PIT_LAST_COLLECT.json'
  self.pin=policy['source_sha256']
  need(type(self.pin)is str and re.fullmatch('[a-f0-9]{64}',self.pin),'pit_host_source_pin')
  self.policy=policy
  self.daily=policy.get('closed_day_feed')
  if self.daily is not None:
   need(type(self.daily)is dict and set(self.daily)=={'start_utc','symbols'},'pit_host_day_policy')
   start=self.daily['start_utc']
   symbols=self.daily['symbols']
   need(type(start)is str and re.fullmatch(r'\d{4}-\d{2}-\d{2}',start)
        and type(symbols)is list and 0<len(symbols)<=policy['files']
        and all(type(s)is str and re.fullmatch(r'[^\x00-\x20/\\.\-][^\x00-\x20/\\.]{0,127}',s) for s in symbols)
        and len(set(symbols))==len(symbols),'pit_host_day_policy')
   self.daily_start=date.fromisoformat(start)
   self.daily_sha=sha(wire(self.daily))
  self.screen_feed=self.daily
  self.screen_feed_sha=self.daily_sha if self.daily is not None else None
  self.state=state
  self.persist=persist
  self.permitted=permitted
  self.child=None
  self.screen=None
  self.coarse=None
  self.coarse_closed=None
  self.weekly={}
  self.weekly_errors={}
  self.next_weekly_check=0
  if 'weekly_replay_inputs' in policy:
   try:
    pins=policy['weekly_replay_inputs']
    need(type(pins)is list and pins and all(type(p)is str and re.fullmatch('[a-f0-9]{64}',p) for p in pins)
         and len(set(pins))==len(pins),'pit_weekly_freeze_pins')
    need(self.source.resolve()==self.source and 0<self.source.stat().st_size<=65536,'pit_host_source_file')
    source=self.source.read_bytes()
    need(sha(source)==self.pin,'pit_host_source_changed')
    # The release already pins this standalone public collector. Never fall back
    # to a module on the operator's Python path.
    functions={'__name__':'_qf_pinned_pit','__file__':str(self.source)}
    exec(compile(source,str(self.source),'exec'),functions)
    for pin in pins:
     try:self.weekly[pin]=functions['WeeklyReplayInputs'](HERE/'pit-weekly'/(pin+'.json'),pin)
     except (KeyError,ValueError,OSError,TypeError) as error:
      self.weekly_errors[pin]=dict(status='CONFIGURATION_ERROR',reason=str(error)[:180])
    if self.weekly_errors:self.save(weekly_replay_inputs=self.weekly_errors)
   except (KeyError,ValueError,OSError,TypeError) as error:
    self.save(weekly_replay_error=str(error)[:180])
  self.venue_child=None
  self.venue_after=0
  self.venue_pin=policy.get('weekly_venue_sha256')
  self.venue_targets=[]
  self.venue_quote_targets=[]
  schedule=policy.get('weekly_quote_schedule')
  if schedule is not None:
   try:
    need(type(schedule)is dict and set(schedule)=={'freeze_sha256','targets_utc'}
         and type(schedule['freeze_sha256'])is str and re.fullmatch('[a-f0-9]{64}',schedule['freeze_sha256'])
         and type(schedule['targets_utc'])is list and 0<len(schedule['targets_utc'])<=32,
         'weekly_quote_schedule')
    dates=[datetime.fromisoformat(at) for at in schedule['targets_utc']]
    need(all(t.utcoffset()==timedelta(0) and t==t.replace(minute=0,second=0,microsecond=0)
             for t in dates) and dates==sorted(set(dates)),'weekly_quote_decision_clock')
    self.venue_quote_targets=[t.timestamp() for t in dates]
   except (ValueError,TypeError,KeyError) as error:
    self.save(weekly_quote=dict(status='CONFIGURATION_ERROR',reason=str(error)[:160]))
  if self.venue_pin is not None:
   if ((not self.weekly and not self.venue_quote_targets) or type(self.venue_pin)is not str
       or not re.fullmatch('[a-f0-9]{64}',self.venue_pin)):
    self.save(weekly_venue=dict(status='CONFIGURATION_ERROR',reason='weekly_inputs_and_observer_pin_required'))
    self.venue_quote_targets=[]
   else:
    # Earliest entry/roll, the frozen one-hour delayed entry, and terminal
    # management share one public observation when the two cohorts coincide.
    self.venue_targets=sorted({(plan.start+timedelta(weeks=i,hours=delay)).timestamp()
      for plan in self.weekly.values() for i in range(8) for delay in ((0,1) if i<7 else (0,))}
      | set(self.venue_quote_targets))
  elif self.venue_quote_targets:
   self.save(weekly_quote=dict(status='CONFIGURATION_ERROR',reason='weekly_quote_observer_pin_required'))
   self.venue_quote_targets=[]
  if 'closed_day_screen' in policy:
   need(self.daily is not None and call is not None,'pit_panel_needs_daily_feed')
   try:
    if 'closed_day_screen_feed' in policy:
     feed=policy['closed_day_screen_feed']
     need(type(feed)is dict and set(feed)=={'start_utc','symbols'}
          and type(feed['start_utc'])is str and date.fromisoformat(feed['start_utc']).isoformat()==feed['start_utc']
          and feed['start_utc']>=self.daily['start_utc'] and type(feed['symbols'])is list and bool(feed['symbols'])
          and self.daily['symbols'][:len(feed['symbols'])]==feed['symbols'],'pit_panel_feed_prefix')
     self.screen_feed,self.screen_feed_sha=feed,sha(wire(feed))
    self.screen=ClosedDayPanel(policy['closed_day_screen'],self.root,call,permitted)
   except (ValueError,KeyError,TypeError,OSError) as error:
    self.save(closed_day_screen={'status':'CONFIGURATION_ERROR','reason':type(error).__name__})
  if 'coarse_blocks' in policy:
   try:self.coarse=CoarseBlocks(policy['coarse_blocks'],self.root,call,permitted,policy['interval_seconds'],
                                lambda started:self.save(coarse_blocks=started),publish=fine_publish,
                                record_fine_started=(lambda started:self.save(fine_delivery=started)) if 'coarse_closed_blocks' in policy else None)
   except (ValueError,KeyError,TypeError,OSError) as error:
    self.save(coarse_blocks={'status':'CONFIGURATION_ERROR','reason':str(error)[:160]})
  if 'coarse_closed_blocks' in policy:
   try:
    need(self.coarse is not None and call is not None,'closed_coarse_requires_original_host')
    closed=CoarseBlocks(policy['coarse_closed_blocks'],self.root,call,permitted,policy['interval_seconds'],
                        lambda started:self.save(coarse_closed_blocks=started),publish=fine_publish,closed_lane=True,
                        record_fine_started=lambda started:self.save(fine_closed_delivery=started))
    need(closed.closed_auto and closed.volume is not None,'closed_coarse_requires_active_config')
    self.coarse_closed=closed
   except (ValueError,KeyError,TypeError,OSError) as error:
    self.save(coarse_closed_blocks={'status':'CONFIGURATION_ERROR','reason':str(error)[:160]})

 def screen_members_complete(self,statuses):
  return all(statuses.get(s,{}).get('state')=='ACQUIRED' for s in self.screen_feed['symbols'])

 def settled_exit_hints(self,now):
  hints=[]
  for name,slot in self.state.items():
   if (not re.fullmatch('native_history(?:_[1-9][0-9]*)?',name) or not isinstance(slot,dict)
       or slot.get('phase')!='EXITED_PUBLISHED'):continue
   completion=slot.get('completion',{})
   if not isinstance(completion,dict):continue
   identity=completion.get('request_sha256')
   finished=completion.get('finished_at')
   if (not isinstance(identity,str) or not re.fullmatch('[a-f0-9]{64}',identity)
       or identity!=slot.get('request_sha256') or not isinstance(finished,str)):continue
   # Docker timestamps may have nine fractional digits, even with a Python 3.9 host.
   stamp_text=re.sub(r'(\.\d{6})\d+(?=Z|[+-])',r'\1',finished)
   try:stamp=datetime.fromisoformat(stamp_text.replace('Z','+00:00'))
   except ValueError:continue
   if stamp.tzinfo is None:continue
   if 'terminal_record_id' in slot:
    terminal=slot['terminal_record_id']
    if type(terminal)is str and re.fullmatch('[a-f0-9]{64}',terminal):hints.append(terminal)
   elif now-stamp.timestamp()>=FINE_EXIT_SETTLE_SECONDS:hints.append(identity)
  return tuple(sorted(set(hints)))

 def next_subset_screen(self,prior,old,now):
  # The acquisition frontier advances consecutively. A date at/below it is
  # complete only if it cleared the collector's gap list or the collector
  # separately verified all the screen symbols on that specific gap date.
  cursor=self.closed_day_cursor(prior)
  if cursor.get('screen_feed_sha256')!=self.screen_feed_sha:return None
  first=date.fromisoformat(self.screen_feed['start_utc'])-timedelta(days=1)
  progress=old.get('progress') or {}
  if 'through' in progress:through=date.fromisoformat(progress['through'])
  elif old.get('day'):
   through=date.fromisoformat(old['day'])-timedelta(days=0 if old.get('receipt') else 1)
  else:through=first
  ahead=set(progress.get('published_ahead',()))
  retry=dict(progress.get('retry_at',{}))
  gaps=set(cursor['gaps'])-set(cursor.get('screen_ready_gaps',()))
  day=through+timedelta(days=1)
  while day.isoformat()<=cursor['frontier']:
   key=day.isoformat()
   if key not in gaps and key not in ahead and now>=retry.get(key,0):
    return key,through,ahead,retry
   day+=timedelta(days=1)
  return None

 def screen_completed_day(self,prior,now):
  if self.screen is None:return
  old=prior.get('closed_day_screen') or {}
  same_screen=old.get('scope_sha256')==self.screen.identity and old.get('feed_sha256')==self.screen_feed_sha
  if self.screen_feed_sha==self.daily_sha:
   daily=prior.get('closed_day_complete') or prior.get('closed_day') or {}
   if daily.get('policy_sha256')!=self.daily_sha or daily.get('complete') is not True:return
  else:
   item=self.next_subset_screen(prior,old if same_screen else {},now)
   if item is None:return
   day,through,ahead,retry=item
   daily=dict(day=day,complete=True,policy_sha256=self.screen_feed_sha,
              symbols={s:{'state':'ACQUIRED'} for s in self.screen_feed['symbols']})
  if (same_screen and old.get('day')==daily['day']
      and (old.get('receipt') or now<old.get('next_at',0))):return
  try:observed=self.screen.observe(daily,self.screen_feed)
  except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as error:
   observed=dict(day=daily['day'],scope_sha256=self.screen.identity,feed_sha256=self.screen_feed_sha,
                 status='SCREEN_UNAVAILABLE',reason=str(error)[:160])
  if 'receipt' not in observed:observed['next_at']=now+self.policy['interval_seconds']
  if self.screen_feed_sha!=self.daily_sha:
   if 'receipt' in observed:
    retry.pop(day,None);ahead.add(day)
    while (through+timedelta(days=1)).isoformat() in ahead:
     through+=timedelta(days=1);ahead.remove(through.isoformat())
   else:retry[day]=observed['next_at']
   if same_screen and old.get('day','')>day:observed=dict(old)
   observed['progress']=dict(through=through.isoformat(),published_ahead=sorted(ahead),retry_at=retry)
  self.save(closed_day_screen=observed)

 def manifest(self):
  path=self.root/'manifest.json'
  with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb')as stream:
   info=os.fstat(stream.fileno())
   need(stat.S_ISREG(info.st_mode),'pit_host_manifest_file')
   checksum=hashlib.sha256()
   while block:=stream.read(1024*1024):
    checksum.update(block)
   return {'bytes':info.st_size,'mtime_ns':info.st_mtime_ns,'sha256':checksum.hexdigest()}

 def save(self,**fields):
  self.state['pit_archive']=dict(self.state.get('pit_archive',{}),**fields)
  self.persist(self.state)

 def closed_day_cursor(self,prior):
  cursor=prior.get('closed_day_cursor') or {}
  if cursor.get('policy_sha256')==self.daily_sha:return cursor
  saved=prior.get('closed_day') or {}
  frontier=(self.daily_start-timedelta(days=1)).isoformat()
  gaps=[]
  if saved.get('policy_sha256')==self.daily_sha:
   frontier=saved['day']
   if not saved['complete']:gaps.append(frontier)
  return dict(policy_sha256=self.daily_sha,frontier=frontier,gaps=gaps,last_retry=False)

 def next_closed_day(self,prior,now):
  if self.daily is None:return None
  latest=(datetime.fromtimestamp(now,timezone.utc).date()-timedelta(days=1)).isoformat()
  cursor=self.closed_day_cursor(prior)
  following=(date.fromisoformat(cursor['frontier'])+timedelta(days=1)).isoformat()
  gap=next((day for day in cursor['gaps'] if day<=latest),None)
  # Use the same bounded child slot, alternating when both lanes have work.
  if gap and (following>latest or not cursor['last_retry']):return gap
  return following if following<=latest else None

 def result(self,prior):
  try:
   with os.fdopen(os.open(self.receipt,os.O_RDONLY|os.O_NOFOLLOW),'rb')as source:
    stat_result=os.fstat(source.fileno())
    need(stat.S_ISREG(stat_result.st_mode) and 0<stat_result.st_size<=16384,'pit_host_receipt_file')
    value=strict_json(source.read(16385))
  except FileNotFoundError:return None
  attempt=prior.get('attempt')
  if type(attempt)is not str or not re.fullmatch('[a-f0-9]{64}',attempt):return None
  if type(value)is not dict or value.get('attempt')!=attempt:return None
  need(type(value['exit_code'])is int and value['exit_code']in (0,75),'pit_host_receipt_code')
  return value

 def finish(self,prior,receipt,now):
  code=receipt['exit_code']
  if code==75:
   self.save(phase='WAIT_LOCK',exit_code=code,next_at=now+self.policy['interval_seconds'],blocked_on=None)
   return
  result=receipt['result']
  tasks=result['tasks']
  batches=result['batches']
  before=result['manifest_before_sha256']
  after=result['manifest_after_sha256']
  need(type(tasks)is dict and type(batches)is list and 0<len(batches)<=self.policy['batches']
       and all(type(batch)is dict for batch in batches)
       and all(type(value)is str and re.fullmatch('[a-f0-9]{64}',value)for value in (before,after)),
       'pit_host_batch_result')
  postimage=self.manifest()
  aligned=postimage['sha256']==after
  last=prior.get('last')or {}
  contiguous=(last.get('after',{}).get('sha256')==before and not last.get('after_observed_differs')
              and not prior.get('unobserved_child'))
  observed=dict(attempt=prior['attempt'],started_at=prior['started_at'],finished_at=now,
                before={'sha256':before},after={'sha256':after},after_observed_differs=not aligned,
                contiguous_with_previous=bool(contiguous),batches=batches,tasks=tasks)
  drained=aligned and not tasks.get('PENDING')
  failed=any(batch.get('RETRYABLE_ERROR')for batch in batches)
  daily=result.get('closed_day')
  advance={}
  venue_wait=0
  requested=prior.get('requested_closed_day')
  if requested is not None:
   need(type(daily)is dict and daily.get('day')==requested['day'] and type(daily.get('complete'))is bool
        and type(daily.get('symbols'))is dict and bool(daily['symbols'])
        and set(daily['symbols'])<=set(requested['symbols'])
        and all(type(v)is dict for v in daily['symbols'].values()),'pit_host_day_result')
   complete=set(daily['symbols'])==set(requested['symbols']) and all(
      v.get('state')=='ACQUIRED' for v in daily['symbols'].values())
   need(daily['complete']==complete,'pit_host_day_result')
   observed_day=dict(daily,policy_sha256=requested['policy_sha256'])
   advance['closed_day']=observed_day
   throttled=next((v for v in daily['symbols'].values() if v.get('http_status')in (418,429)),None)
   if throttled is not None:
    venue_wait=throttled.get('retry_after_seconds',0)
    need(type(venue_wait)is int and venue_wait>=0 and not complete,'pit_host_day_throttle')
   if self.daily is not None and requested['policy_sha256']==self.daily_sha:
    cursor=self.closed_day_cursor(prior)
    # A venue throttle still sets next_at for the whole collector. Once it
    # expires, a hole restricted to extra symbols must not pin the core cohort
    # to an old day. Keep the hole for the very same bounded retry lane.
    extra_gap=(not complete and self.screen_feed_sha!=self.daily_sha
               and self.screen_members_complete(daily['symbols']))
    if throttled is None or extra_gap:
     day=daily['day']
     retry=day in cursor['gaps']
     gaps=[old for old in cursor['gaps'] if old!=day]
     if not complete:gaps.append(day)
     cursor=dict(cursor,frontier=max(day,cursor['frontier']),gaps=gaps,last_retry=retry or extra_gap)
    if self.screen_feed_sha!=self.daily_sha:
     ready_gaps=(set(cursor.get('screen_ready_gaps',())) if
                 cursor.get('screen_feed_sha256')==self.screen_feed_sha else set())
     ready_gaps.intersection_update(cursor['gaps'])
     if extra_gap:ready_gaps.add(daily['day'])
     else:ready_gaps.discard(daily['day'])
     cursor=dict(cursor,screen_feed_sha256=self.screen_feed_sha,screen_ready_gaps=sorted(ready_gaps))
    advance['closed_day_cursor']=cursor
    latest=prior.get('closed_day_complete') or prior.get('closed_day') or {}
    if latest.get('policy_sha256')!=self.daily_sha or not latest.get('complete'):latest={}
    if complete and daily['day']>=latest.get('day',''):latest=observed_day
    if latest:advance['closed_day_complete']=latest
   if not complete:drained=False;failed=True
  if drained:phase='DRAINED_WITH_RETRYABLE'if tasks.get('RETRYABLE_ERROR')else'DRAINED'
  else:phase='WAIT_NEXT_AFTER_ERROR'if failed else'WAIT_NEXT'
  self.save(phase=phase,last=observed,previous=prior.get('last'),exit_code=0,last_error=None,
            next_at=now+max(self.policy['interval_seconds'],venue_wait) if failed else prior['next_at'],
            blocked_on=postimage if drained else None,unobserved_child=False,**advance)

 def finish_venue(self,prior,now,code=None):
  pending=prior['venue_pending']
  target=datetime.fromisoformat(pending['target'])
  interval=pending['interval']
  book=pending.get('source')=='bookTicker'
  status_key='weekly_quote' if book else 'weekly_venue'
  directory='book-ticker-observations' if book else 'exchange-info-observations'
  url='https://fapi.binance.com/fapi/v1/'+('ticker/bookTicker' if book else 'exchangeInfo')
  path=self.root/directory/(target.strftime('%Y%m%dT%H%M%SZ')+'.json')
  limit_end=target.timestamp()+interval
  receipt=None;status='UNKNOWN_CHILD_OUTCOME'
  if path.exists():
   try:
    need(path.resolve()==path and 0<path.stat().st_size<=4096,'weekly_venue_receipt_path')
    raw=path.read_bytes();reply=strict_json(raw);original=self.root/'objects'/(sha(raw)+'.json')
    need(original.resolve()==original and original.read_bytes()==raw,'weekly_venue_receipt_original')
    need(type(reply)is dict and reply.get('target')==pending['target'] and reply.get('interval_seconds')==interval
         and reply.get('attempt')==sha(wire(pending)) and reply.get('url')==url
         and reply.get('status')in('OBSERVED_BEFORE_BOUNDARY','LATE_OR_CLOCK_INVALID','SOURCE_UNAVAILABLE'),
         'weekly_venue_receipt_identity')
    received=datetime.fromisoformat(reply['received_utc']);request=datetime.fromisoformat(reply['request_utc'])
    need(received.utcoffset()==timedelta(0) and request.utcoffset()==timedelta(0),'weekly_venue_receipt_clock')
    if reply.get('http_status')in(418,429):
     delay=reply.get('retry_after_seconds',0)
     need(type(delay)is int and delay>=0 and request<=received,'weekly_venue_throttle')
     # Count from the response itself, including if the parent restarted much later.
     limit_end=received.timestamp()+max(self.policy['interval_seconds'] if book else interval,delay)
    else:limit_end=0
    receipt={k:v for k,v in reply.items()if k!='original'}
   except (OSError,ValueError,TypeError,KeyError) as exc:
    status='UNKNOWN_CHILD_RECEIPT:'+str(exc)[:100]
  elif code==75:
   # The collector proved it never acquired the source lease or issued a GET.
   self.venue_after=now+min(5,interval);self.save(venue_pending=None);return False
  elif code is None and now<limit_end:
   # The detached read may still finish; continue local work, hold only public HTTP.
   if prior.get(status_key,{}).get('status')!=status:
    self.save(**{status_key:dict(status=status,target=pending['target'])})
   return True
  if receipt is None:receipt=dict(status=status,target=pending['target'],exit_code=code)
  # A finished target already has a durable receipt. The next distinct target
  # may be due immediately after a long parent outage.
  self.venue_after=0
  if book:receipt['freeze_sha256']=pending['freeze_sha256']
  self.save(venue_pending=None,venue_not_before=max(prior.get('venue_not_before',0),limit_end),
            next_at=max(prior.get('next_at',0),limit_end),**{status_key:receipt})
  return False

 def venue_step(self,prior,now,*,allow_rules=True):
  if prior.get('venue_pending'):
   if self.venue_child is None:return self.finish_venue(prior,now)
   code=self.venue_child.poll()
   if code is None:return True
   self.venue_child.communicate();self.venue_child=None
   return self.finish_venue(prior,now,code)
  if now<max(self.venue_after,prior.get('venue_not_before',0)):return False
  if prior.get('phase')=='WAIT_NEXT_AFTER_ERROR' and now<prior.get('next_at',0):return False
  jobs=[(epoch,'bookTicker','book-ticker-observations',5) for epoch in self.venue_quote_targets]
  if allow_rules:
   jobs.extend((epoch,'exchangeInfo','exchange-info-observations',self.policy['interval_seconds'])
               for epoch in self.venue_targets)
  for epoch,source,directory,interval in jobs:
   lead=BOOK_QUOTE_LEAD_SECONDS if source=='bookTicker' else interval
   if 0<epoch-now<=lead:
    target=datetime.fromtimestamp(epoch,timezone.utc)
    path=self.root/directory/(target.strftime('%Y%m%dT%H%M%SZ')+'.json')
    if path.exists():continue
    self.venue_after=now+min(5,interval)
    if not self.permitted():return False
    program=HERE/'weekly_venue_observation.py'
    need(program.resolve()==program and 0<program.stat().st_size<=32768,'weekly_venue_observer_path')
    raw=program.read_bytes();need(sha(raw)==self.venue_pin,'weekly_venue_observer_pin')
    pending=dict(target=target.isoformat(),interval=interval,collector_sha256=self.pin,observer_sha256=self.venue_pin)
    extra=[]
    if source=='bookTicker':
     pending.update(source=source,freeze_sha256=self.policy['weekly_quote_schedule']['freeze_sha256'])
     extra=[source]
    self.save(venue_pending=pending)
    self.venue_child=subprocess.Popen([sys.executable,'-I','-B','-c',raw.decode(),str(self.root),
         str(self.source),self.pin,target.isoformat(),str(interval),sha(wire(pending)),*extra],cwd=self.root,
         env={'PATH':os.defpath},stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    return True
  return False

 def tick_venue(self,prior,now,*,allow_rules=True):
  try:
   return self.venue_step(prior,now,allow_rules=allow_rules)
  except (OSError,ValueError,TypeError,KeyError,subprocess.TimeoutExpired) as error:
   self.venue_after=now+self.policy['interval_seconds']
   key='weekly_venue' if allow_rules else 'weekly_quote'
   self.save(**{key:dict(status='OBSERVATION_UNAVAILABLE',reason=str(error)[:180])})
   return False

 def tick_fine_delivery(self,now,*,coarse=None,state_key='fine_delivery',delivery_next=None):
  coarse=self.coarse if coarse is None else coarse
  waiting=self.state.get('pit_archive',{}).get(state_key,{})
  try:
   hints=self.settled_exit_hints(now) if waiting.get('state')=='FINE_BOOK_READY' else ()
   fine=coarse.tick_fine(waiting,now,hints)
  except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as error:
   fine=dict(waiting,last_error=str(error)[:160],next_at=now+self.policy['interval_seconds'])
  if fine is not None:
   update={state_key:fine}
   if delivery_next is not None and fine.get('state')=='FINE_COARSE_BOOK_DELIVERED':
    update['shared_fine_delivery_turn']=delivery_next
   self.save(**update)

 def tick_shared_coarse(self,now):
  """Two source-bound queues share one Host child/fine slot, without replacing either ledger."""
  lanes=((self.coarse,'coarse_blocks','fine_delivery'),
         (self.coarse_closed,'coarse_closed_blocks','fine_closed_delivery'))
  state=self.state.get('pit_archive',{})
  live=[(lane,key,fine) for lane,key,fine in lanes if lane.child is not None or lane.fine_child is not None]
  need(sum((lane.child is not None)+(lane.fine_child is not None) for lane,_,_ in lanes)<=1,
       'shared_coarse_multiple_children')
  if live:
   lane,key,fine=live[0]
   if lane.fine_child is not None:
    self.tick_fine_delivery(now,coarse=lane,state_key=fine)
   else:
    result=lane.tick(state.get(key,{}),now)
    if result is not None:self.save(**{key:result})
   return
  for lane,key,fine in lanes:
   prior=state.get(key,{})
   if prior.get('status')=='RUNNING':
    result=lane.tick(prior,now)
    if result is not None:self.save(**{key:result})
    return
   if state.get(fine,{}).get('state') in ('FINE_EXPORT_RUNNING','FINE_DEVELOPMENT_PLANNING'):
    observed=lane.observe_fine_child(state.get(fine,{}))
    self.save(shared_coarse_status={'state':'UNKNOWN_FINE_CHILD','lane':fine,'observation':observed})
    return
  # Deliver an already exported book before claiming another coarse child.
  delivery_turn=state.get('shared_fine_delivery_turn',0)
  if type(delivery_turn)is not int or delivery_turn not in (0,1):delivery_turn=0
  for index in (delivery_turn,1-delivery_turn):
   lane,key,fine=lanes[index]
   ready=state.get(fine,{})
   if ready.get('state')=='FINE_BOOK_READY' and now>=ready.get('next_at',0):
    self.tick_fine_delivery(now,coarse=lane,state_key=fine,delivery_next=1-index)
    state=self.state.get('pit_archive',{})
    if lane.fine_child is not None:return
    if state.get(fine,{}).get('state')=='FINE_COARSE_BOOK_DELIVERED':
     return
    if state.get(fine,{}).get('state')!='FINE_BOOK_READY':return
  turn=state.get('shared_coarse_turn',0)
  if type(turn)is not int or not 0<=turn<4:turn=0
  # Include both fine planners in the same round robin so an always-ready
  # coarse backlog cannot indefinitely starve delivery of either source.
  for offset in range(4):
   slot=(turn+offset)%4;lane,key,fine=lanes[slot//2]
   state=self.state.get('pit_archive',{})
   if slot%2:
    self.tick_fine_delivery(now,coarse=lane,state_key=fine)
    started=lane.fine_child is not None
   else:
    try:result=lane.tick(state.get(key,{}),now)
    except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as error:
     result=dict(scope_sha256=lane.identity,status='COARSE_UNAVAILABLE',
                 reason=str(error)[:160],next_at=now+self.policy['interval_seconds'])
    if result is not None:self.save(**{key:result})
    started=lane.child is not None
   if started:
    self.save(shared_coarse_turn=(slot+1)%4)
    return

 def finish_collector_child(self,now):
  prior=self.state.get('pit_archive',{})
  code=self.child.poll()
  if code is None:return False
  _,stderr=self.child.communicate()
  self.child=None
  if code in (0,75):
   receipt=self.result(prior)
   if receipt is None:
    self.save(phase='UNKNOWN_ORPHANED',unobserved_child=True)
   else:
    need(receipt['exit_code']==code,'pit_host_child_exit_receipt')
    self.finish(prior,receipt,now)
  else:
   observed=self.manifest()
   stable=observed['sha256']==prior.get('launch_hint',{}).get('sha256')
   self.save(phase='FAILED',exit_code=code,blocked_on=observed if stable else None,
             last_error=stderr[-2048:].decode(errors='replace'))
  return True

 def tick(self):
  prior=self.state.get('pit_archive',{})
  now=time.time()
  if ((prior.get('venue_pending')or{}).get('source')=='bookTicker'
      or any(0<epoch-now<=BOOK_QUOTE_LEAD_SECONDS for epoch in self.venue_quote_targets)):
   # The short quote window takes precedence over local review of a long
   # archive task. An immutable quote does not use its manifest lease.
   self.tick_venue(prior,now,allow_rules=False)
   prior=self.state.get('pit_archive',{})
  if self.weekly and now>=self.next_weekly_check:
   self.next_weekly_check=now+self.policy['interval_seconds']
   if self.permitted():
    seen=dict(self.weekly_errors)
    for pin,reader in self.weekly.items():
     try:seen[pin]=reader.observe(self.root,datetime.fromtimestamp(now,timezone.utc))
     except (KeyError,ValueError,OSError,TypeError) as error:
      seen[pin]=dict(status='INPUT_INDEX_UNAVAILABLE',reason=str(error)[:180])
    deadlines=[]
    for item in seen.values():
     if item['status']=='WAIT_CLOSED_UTC_DAY':
      deadlines.append(datetime.fromisoformat(item['available_utc']).timestamp())
     elif item['status'] not in ('CONFIGURATION_ERROR','TERMINAL_INPUTS_INDEXED'):
      deadlines.append(now+self.policy['interval_seconds'])
    self.next_weekly_check=min(deadlines,default=math.inf)
    if seen!=prior.get('weekly_replay_inputs'):self.save(weekly_replay_inputs=seen)
  if self.coarse is not None and getattr(self,'coarse_closed',None) is not None:
   try:self.tick_shared_coarse(now)
   except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as error:
    self.save(shared_coarse_status={'state':'SHARED_UNAVAILABLE','reason':str(error)[:160]})
   prior=self.state.get('pit_archive',{})
  elif self.coarse is not None:
   coarse_prior=prior.get('coarse_blocks',{})
   publish_first=(prior.get('fine_delivery',{}).get('state')=='FINE_BOOK_READY'
                  and coarse_prior.get('status')!='RUNNING')
   # Publish an exported book during the gap between coarse children.
   if publish_first:self.tick_fine_delivery(now)
   try:
    exporting=self.coarse.fine_child is not None and not self.coarse.fine_cancelled
    coarse=None if exporting else self.coarse.tick(coarse_prior,now)
   except (ValueError,KeyError,TypeError,OSError,subprocess.TimeoutExpired) as error:
    coarse=dict(scope_sha256=self.coarse.identity,status='COARSE_UNAVAILABLE',
                reason=str(error)[:160],next_at=now+self.policy['interval_seconds'])
   if coarse is not None:self.save(coarse_blocks=coarse)
   if not publish_first:self.tick_fine_delivery(now)
   prior=self.state.get('pit_archive',{})
  if self.child is not None:
   self.finish_collector_child(now)
   return
  if prior.get('phase')in ('STARTING','UNKNOWN_ORPHANED'):
   receipt=self.result(prior)
   if receipt is not None:self.finish(prior,receipt,now)
   elif prior['phase']=='STARTING':self.save(phase='UNKNOWN_ORPHANED',unobserved_child=True)
   return
  self.screen_completed_day(prior,now)
  if self.venue_targets or prior.get('venue_pending'):
   if self.tick_venue(prior,now):return
   prior=self.state.get('pit_archive',{})
  if now<max(prior.get('next_at',0),prior.get('venue_not_before',0)):return
  closed_day=self.next_closed_day(prior,now)
  blocked=prior.get('blocked_on')
  if blocked and closed_day is None:
   if (self.root/'manifest.json').stat().st_mtime_ns==blocked['mtime_ns']:return
   observed=self.manifest()
   if observed['sha256']==blocked['sha256']:
    self.save(blocked_on=observed)
    return
  # A detached child and concurrent operators use the original collector lock.
  with (self.root/'.acquire.lock').open('a')as lease:
   try:fcntl.flock(lease.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:
    self.save(phase='WAIT_LOCK',next_at=now+self.policy['interval_seconds'])
    return
   if not self.permitted():
    self.save(phase='WAIT_CONTROL',next_at=now+self.policy['interval_seconds'])
    return
   need(not self.source.is_symlink() and self.source.is_file()
        and 0<self.source.stat().st_size<=65536,'pit_host_source_file')
   raw=self.source.read_bytes()
   need(sha(raw)==self.pin,'pit_host_source_changed')
   args=[sys.executable,'-I','-B','-c',raw.decode(),'--root',str(self.root),'collect']
   for key in ('files','workers','batches'):
    args.extend(('--'+key,str(self.policy[key])))
   hint=self.manifest()
   request=None
   if closed_day is not None:
    request=dict(day=closed_day,policy_sha256=self.daily_sha,symbols=self.daily['symbols'])
    args.extend(('--closed-day',closed_day,'--closed-day-symbols',*request['symbols']))
   attempt=sha(wire({'root':str(self.root),'source':self.pin,'started_at':now,'manifest':hint,'closed_day':request}))
   args.extend(('--host-receipt',str(self.receipt),'--host-attempt',attempt))
   self.save(phase='STARTING',started_at=now,next_at=now+self.policy['interval_seconds'],
             launch_hint=hint,attempt=attempt,blocked_on=None,requested_closed_day=request)
  # Only the frozen public reader is inherited. No host key, process environment or shell.
  try:
   self.child=subprocess.Popen(args,cwd=self.root,env={'PATH':os.defpath},stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
  except OSError as error:
   # An interpreter or cwd rejection reports a failed exec, so no receipt can exist.
   if (error.errno not in (errno.ENOENT,errno.EACCES,errno.ENOTDIR)
       or error.filename not in (args[0],str(self.root))):
    raise
   now=time.time()
   self.save(phase='WAIT_SPAWN',next_at=now+self.policy['interval_seconds'],
             spawn_failure={'attempt':attempt,'at':now,'errno':error.errno,
                            'target':'interpreter'if error.filename==args[0]else'workdir'})


def run(pin):
 c=cfg(pin);state_dir=HERE/'runtime-state';state_dir.mkdir(mode=0o700,exist_ok=True);sync_directory(HERE);statefile=state_dir/'HOST_STATE.json'
 with(state_dir/'HOST.lock').open('a+b')as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  state=json.loads(statefile.read_bytes())if statefile.exists()else{'failures':0,'state':'NOT_STARTED'}
  def hold(reason):state.update(state='HOLD_INSPECT_NO_RESTART',reason=reason,at_epoch=time.time());atomic(statefile,state);return 0
  def retry(reason):
   count=state.get('failures',0)+1;state.update(failures=count,reason=reason,at_epoch=time.time())
   if count>len(c['restart_backoff_seconds']):return hold(reason+':restart_budget_exhausted')
   state.update(state='BOUNDED_RESTART_PENDING',next_start_epoch=time.time()+c['restart_backoff_seconds'][count-1]);atomic(statefile,state);return 1
  if state.get('state')=='HOLD_INSPECT_NO_RESTART':print('HOST_HOLD_INSPECT_REQUIRED');return 0
  stop=[False]
  for sig in(signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:stop.__setitem__(0,True))
  # This is finite lifecycle backoff, never an engineering/LLM polling task.
  while time.time()<state.get('next_start_epoch',0):
   if stop[0]:return 0
   time.sleep(min(1,max(0,state['next_start_epoch']-time.time())))
  docker=[c['docker'],'--context','colima-quant-fabric']
  def call(args,timeout=30,*,input=None,combined=False):
   return subprocess.run([*docker,*args],input=input,stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT if combined else subprocess.PIPE,timeout=timeout)
  def inspect(cid):
   r=call(['inspect',cid]);need(r.returncode==0,'Docker_inspect_unknown');value=json.loads(r.stdout);need(len(value)==1,'Docker_inspect_shape');return value[0]
  # Reuse only the existing VM. A missing profile/disk is HOLD, never VM creation.
  profile=Path(c['colima_profile_path']);disk=Path(c['existing_lima_disk'])
  if not(profile.is_file()and not profile.is_symlink()and sha(profile.read_bytes())==c['colima_profile_sha256']and disk.is_file()and disk.stat().st_size>0):return hold('existing_Colima_profile_or_disk_changed')
  try:
   healthy=call(['info','--format','{{.ServerVersion}}'],timeout=20)
   if healthy.returncode:
    status=subprocess.run([c['colima'],'status','--profile','quant-fabric'],capture_output=True,timeout=20)
    if status.returncode==0:return retry('VM_running_but_Docker_unavailable_no_second_start')
    if b'is not running'not in status.stderr:return hold('Colima_state_unknown_no_start')
    state.update(state='EXISTING_COLIMA_START_REQUESTED',at_epoch=time.time());atomic(statefile,state)
    r=subprocess.run([c['colima'],'start','--profile','quant-fabric','--activate=false','--save-config=false'],capture_output=True,timeout=180)
    (state_dir/'colima-last.stdout').write_bytes(r.stdout);(state_dir/'colima-last.stderr').write_bytes(r.stderr)
    if call(['info','--format','{{.ServerVersion}}'],timeout=20).returncode:return retry('known_Colima_CLI_exited_Docker_not_ready')
  except subprocess.TimeoutExpired:return hold('Colima_or_Docker_timeout_unknown_inspect_no_restart')
  try:
   adopted=json.loads((HERE/'ADOPTED_CONTAINER.json').read_bytes());cid=adopted['container_id'];need(re.fullmatch('[0-9a-f]{64}',cid)and adopted['creation_commands_sha256']==c['creation_commands_sha256'],'Main_adopted_container_required')
   value=inspect(cid);need(value['Name']=='/'+c['container_name'],'fixed_container_identity')
   check_container_engine(c,value,call)
   expected_argv=list(NODE_ARGV)
   if c.get('research_only')is True:
    expected_argv[expected_argv.index('--inside-native-resident')]='--inside-native-research'
   resources=container_resources(c)
   h=value['HostConfig'];need(value['Config']['User']=='1000:1000'and value['Config']['Entrypoint']==['/usr/local/bin/python3.14']and value['Config']['Cmd']==expected_argv,'fixed_container_command')
   need(h['NetworkMode']=='bridge'and h['ReadonlyRootfs']is True and h['Privileged']is False and h['CapDrop']==['ALL']and not h['CapAdd']and h['RestartPolicy']=={'Name':'no','MaximumRetryCount':0}and h['Memory']==resources['memory_bytes'] and h['NanoCpus']==resources['nano_cpus'] and h['PidsLimit']==128,'fixed_container_limits')
   actual={x['Destination']:(x.get('Name'),x['RW'])for x in value['Mounts']};need(actual=={k:tuple(v)for k,v in c['mount_contract'].items()},'fixed_named_mounts')
   expected_sub=c['mount_subpaths'];actual_sub={x['Target']:x.get('VolumeOptions',{}).get('Subpath','')for x in h['Mounts']};need(actual_sub==expected_sub,'fixed_volume_subpaths')
   env=dict(x.split('=',1)for x in value['Config']['Env']);need({k:v for k,v in env.items()if k.startswith('QF_')}=={k:v for k,v in c['guest_env'].items()if k.startswith('QF_')},'fixed_guest_env')
   trial_volume=ft11_paper_volume(c,value)
  except (ValueError,KeyError,OSError,subprocess.TimeoutExpired):return hold('container_or_Main_adoption_unknown')
  try:dependency,probe=configuration_probe(c)
  except (ValueError,KeyError,TypeError):return hold('public_config_declaration_changed_no_key_read')
  name=c['container_name']+'-cfg-'+str(state.get('generation',0)+1)
  policy_mount=[]
  try:
   if trial_volume is not None:
    policy_volume=c['native_paper']['policy_volume']
    need(type(policy_volume)is str and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}',policy_volume)
         and policy_volume not in {m.get('Name')for m in value['Mounts']},'fixed_ft11_paper_policy_volume')
    volume=call(['volume','inspect','--format','{{.Name}}',policy_volume],timeout=10)
    if volume.returncode!=0 or volume.stdout.strip()!=policy_volume.encode():
     return hold('fixed_ft11_paper_policy_volume')
    policy_mount=['--mount','type=volume,src='+policy_volume+',dst=/qf/paper-policy,readonly']
    code_volume,writable=c['mount_contract']['/qf/runtime']
    need(writable is False and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{1,127}',code_volume),
         'fixed_ft11_public_source_mount')
    code_mount='type=volume,src='+code_volume+',dst=/qf/runtime,readonly'
    subpath=c['mount_subpaths'].get('/qf/runtime','')
    if subpath:code_mount+=',volume-subpath='+subpath
    policy_mount+=['--mount',code_mount]
    for key in ('QF_NATIVE_ENGINE_IMAGE','QF_NATIVE_SOURCE_TAG','QF_NATIVE_SOURCE_COMMIT',
                'QF_NODE_SOURCE_MANIFEST_SHA256','QF_NATIVE_TEST_RESIDENT'):
     policy_mount+=['--env',key+'='+c['guest_env'][key]]
   check=call(['run','--rm','--name',name,'--pull','never','--platform','linux/arm64','--network','none','--read-only','--user','1000:1000','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','64m','--cpus','0.25','--pids-limit','16','--mount','type=volume,src='+dependency['volume']+',dst=/qf/config,readonly',*policy_mount,'--entrypoint','/usr/local/bin/python3.14',IMAGE,'-I','-B','-c',probe],timeout=20)
  except subprocess.TimeoutExpired:return hold('public_config_probe_unknown_no_restart')
  (state_dir/'CONFIG_DEPENDENCY_LAST.stdout').write_bytes(check.stdout);(state_dir/'CONFIG_DEPENDENCY_LAST.stderr').write_bytes(check.stderr)
  if check.returncode!=0 or check.stdout.strip()!=b'FIXED_PUBLIC_CONFIG_VERIFIED':return hold('public_config_dependency_changed_no_key_read')
  history=history_monitor(c,value,call,inspect,state,lambda s:atomic(statefile,s))
  try:paper=paper_monitor(c,value,call,inspect,state,lambda s:atomic(statefile,s))
  except (ValueError,KeyError,TypeError,OSError) as error:
   paper=None;state['native_paper_observation']='PAPER_FIXED_CONFIG_UNAVAILABLE:'+type(error).__name__;atomic(statefile,state)
  if trial_volume is not None and getattr(paper,'paper_trials',None)!=trial_volume:
   return hold('fixed_ft11_paper_monitor_unavailable')
  pit=None
  if c.get('pit_archive')is not None:
   def pit_permitted():
    try:r=call(['cp',cid+':/qf/runtime/state/research_control.json','-'],timeout=5)
    except subprocess.TimeoutExpired:return False
    return pit_control_allows_read(r)
   try:pit=PublicPIT(c['pit_archive'],state,lambda s:atomic(statefile,s),pit_permitted,call=call,
      fine_publish=history.publish_coarse_panel if history is not None else None)
   except (ValueError,KeyError,TypeError,OSError) as error:
    state['pit_archive_observation']='PIT_FIXED_POLICY_UNAVAILABLE:'+type(error).__name__;atomic(statefile,state)
  (state_dir/'LAST_CONTAINER_STATE.json').write_bytes(wire(value['State']))
  if value['State'].get('Paused')or value['State'].get('Restarting')or value['State'].get('Dead'):return hold('container_transition_inspect_required')
  if stop[0]:return 0
  generation=state.get('generation',0)+1;state.update(generation=generation,container_id=cid,state='ATTACH_EXISTING'if value['State']['Running']else'START_SAME_PREPARED_CONTAINER',at_epoch=time.time());atomic(statefile,state)
  outpath=state_dir/('generation-%04d.stdout'%generation);errpath=state_dir/('generation-%04d.stderr'%generation)
  with outpath.open('xb')as out,errpath.open('xb')as err:
   outpath.chmod(0o600);errpath.chmod(0o600)
   if value['State']['Running']:
    # The original RAM signer/process is still alive. Never start or refeed it.
    proc=subprocess.Popen([*docker,'wait',cid],stdin=subprocess.DEVNULL,stdout=out,stderr=err,start_new_session=True)
   elif c.get('research_only')is True:
    if value['State']['Status']not in('created','exited'):return hold('container_state_not_restartable')
    proc=subprocess.Popen([*docker,'start','--attach',cid],stdin=subprocess.DEVNULL,stdout=out,stderr=err,start_new_session=True)
   else:
    if value['State']['Status']not in('created','exited'):return hold('container_state_not_restartable')
    key=Path(c['host_key_path'])
    try:
     fd=os.open(str(key),os.O_RDONLY|os.O_NOFOLLOW)
     try:
      info=os.fstat(fd);need(stat.S_ISREG(info.st_mode)and info.st_uid==os.getuid()and stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1 and 0<info.st_size<=8192,'Host_private_key_scope')
      pem=bytearray(os.read(fd,8193));need(0<len(pem)<=8192,'Host_private_key_bound')
     finally:os.close(fd)
     try:
      proc=subprocess.Popen([*docker,'start','--attach','--interactive',cid],stdin=subprocess.PIPE,stdout=out,stderr=err,start_new_session=True)
      proc.stdin.write(pem);proc.stdin.flush();proc.stdin.close()
     finally:
      for number in range(len(pem)):pem[number]=0
    except (OSError,ValueError):return hold('Host_RAM_key_or_start_unknown_inspect')
   while proc.poll()is None:
    if stop[0]:
     # Keep an owned coarse child until its original terminal result is saved;
     # calling only its tick cannot dispatch a successor.
     try:drain=drain_coarse_child(pit,time.time())
     except (ValueError,KeyError,TypeError,OSError) as error:
      return hold('coarse_drain_exception:'+type(error).__name__)
     if drain=='WAIT':
      time.sleep(1);continue
     if drain!='DRAINED':return hold('coarse_drain_original_state_unknown')
     # Only stop this Host monitor. The existing business container is not killed.
     state.update(state='HOST_MONITOR_DETACHED_BUSINESS_STATE_UNKNOWN',at_epoch=time.time());atomic(statefile,state);return 0
    if max(outpath.stat().st_size,errpath.stat().st_size)>16_000_000:return hold('Host_log_bound_inspect_business_still_may_run')
    if history is not None:history.tick()
    if paper is not None:paper.tick()
    if pit is not None:
     try:pit.tick()
     except (ValueError,KeyError,TypeError,OSError) as error:
      state['pit_archive_observation']='PIT_HOST_INSPECT:'+type(error).__name__;atomic(statefile,state)
      pit=None
    time.sleep(1)
  try:observed=inspect(cid)['State']
  except (ValueError,OSError,subprocess.TimeoutExpired):
   # A stopped, previously verified VM is recoverable through the existing
   # finite launchd backoff. Uncertain Docker/VM states still require inspect.
   if vm_is_known_stopped(c):return retry('known_Colima_stopped_existing_disk_recovery')
   return hold('post_client_exit_container_unknown')
  (state_dir/'LAST_CONTAINER_STATE.json').write_bytes(wire(observed))
  if observed['Running']:return retry('Docker_client_detached_existing_business_running')
  if observed['Status']!='exited':return hold('post_client_exit_transition_unknown')
  if observed['ExitCode']==0:
   state.update(state='CONTAINER_EXITED_ZERO_BUSINESS_READBACK_REQUIRED',at_epoch=time.time());atomic(statefile,state);return 0
  return retry('known_container_exit_'+str(observed['ExitCode'])+'_original_loop_recovery_required')

def main():
 a=argparse.ArgumentParser();a.add_argument('action',choices=('verify','run'));a.add_argument('--config-sha256',required=True);v=a.parse_args()
 if v.action=='verify':
  c=cfg(v.config_sha256);print(json.dumps({'state':'FIXED_HOST_CANDIDATE_VERIFIED_NO_DOCKER_WRITE','source_manifest':MANIFEST,'container_name':c['container_name'],'full_feedback_ACK':False}));return 0
 try:return run(v.config_sha256)
 except (ValueError,KeyError,OSError,subprocess.TimeoutExpired):
  # Refusal/unknown is a successful supervisor exit so launchd cannot loop it.
  print('HOST_REFUSAL_OR_UNKNOWN_INSPECT_REQUIRED');return 0
if __name__=='__main__':raise SystemExit(main())
