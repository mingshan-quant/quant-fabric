"""Offline AF6 source-binding generator. No CLI/network/Root execution.
Main supplies independently verified fixed-file bytes. Pins are custody, never
admission. Generated output is create-only and still requires actual phase proofs.
"""
from pathlib import Path
import ast,hashlib,json,re
HERE=Path(__file__).resolve().parent
FIXED_SOURCE_PINS={'evidence/EXECUTION62_MEMBER_PINS.json': {'bytes': 3893, 'sha256': '073d8fabdbfe61e7dd03f679fca657f3e43d3bae9942dd3966cee00cea4eadff'}, 'evidence/SDK523.json': {'bytes': 1471, 'sha256': '9eb60886f3de7825babc65c6aae83d3e293e7b5322ee83037e4cc187ccb5e851'}, 'source/driver.py': {'bytes': 2979, 'sha256': 'c31fdecbbdf484fb4c7dc52405908ffe8d0fc585ff985c8faa3f33c0f3238732'}, 'source/ordinary_context.py': {'bytes': 14528, 'sha256': 'd44bbc0aa2d5f3196a172d602226338ca779aced85f8b97a667ab81673140817'}, 'source/ordinary_stages.py': {'bytes': 22840, 'sha256': '3daeb4c2d4df010d6819c1d6d18fa4ce6a621ba3a8b5b74e3f84f8f94f793ee9'}, 'source/original_adopt.py': {'bytes': 23479, 'sha256': '5a6ff620caeec23ae30e2de9da31e206b68c658582df188dbab2d2bc7c02d20e'}, 'source/original_cold.py': {'bytes': 41450, 'sha256': 'adbab0f5a03f93b1a0beb23f1d1d650e8762d64d83c37ee59e39cd429d4a19d7'}, 'source/original_prepare_483c.py': {'bytes': 31576, 'sha256': '916fe3d5ee6e0d6223b1d4d773ac6150898386301b09e9b42c96da114c044aef'}, 'source/prepare_once.py': {'bytes': 17725, 'sha256': 'd57dc188096c63a84debaf31c3f44b1fc7888c7070c4c286f06a393d990ab9c2'}, 'source/probe_adapter.py': {'bytes': 14228, 'sha256': 'e6fc2b27f7abb9efe06b00aaaca1d45a38d16c32932a563923946877d1589530'}}
KNOWN_CONTROLLER={'head': '592e7b8497180de0d237bbecf38522992dafbe5c', 'manifest': {'bytes': 25286, 'sha256': 'a8876868ba9e8abe991d68309caf23d42f321166dc54f781df0e3c643f3041e5'}, 'custody': {'bytes': 1015, 'sha256': '12ef4f4fa5c0adbf15ce9d6ebd4a0448fa3f31b4f301a5121a1c678821c81ca7'}, 'account_root': {'bytes': 66263, 'sha256': 'b3f57fec3bf759b3943f5462635d58d36f80f30e312b2983dd7d2b4085be01b2'}}
NAMES=('ordinary_context.py','ordinary_stages.py','probe_adapter.py','original_prepare_483c.py','original_adopt.py','original_cold.py')
PROOFS={'RESULT.json','PROBE_QUIESCENCE.json','NEW_NATIVE_CONFIG.json'}|{'proof.'+n+'.json'for n in('network_effective','namespace_filesystem','quota_mount','runtime_physical_paths','uid_permissions','cgroup_limits')}
HEAD='62c387ea2bf2de7eccac211d5a42720a1af4a4c5'
PACKAGE='f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6'
RUN='dry-fa4f2ad1abc175d95d5e1c42e05223d7'
PROFILE='a1f53df7baacd524d512b74e7f235a9a08e5f4ae5dc8fa9e25823edec8fd4595'
ACCOUNT='qfthin-isolated-20261027-r2'
def need(ok,why):
 if not ok:raise ValueError(why)
def pin(b):return {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def valid(p):return type(p)is dict and set(p)=={'bytes','sha256'}and type(p['bytes'])is int and 0<p['bytes']<=2000000 and type(p['sha256'])is str and re.fullmatch('[0-9a-f]{64}',p['sha256'])
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def parse(raw):
 need(type(raw)is bytes and 0<len(raw)<=200000,'ACTUAL_BOUNDED_ORIGINAL_BYTES_REQUIRED')
 def pairs(items):
  d={}
  for k,v in items:need(k not in d,'DUPLICATE_FIELD');d[k]=v
  return d
 return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda v:(_ for _ in ()).throw(ValueError('NONFINITE')))
def bind(mode,actual):
 need(mode in('prepare','cold','install','start','loaded','parent'),'FIXED_PHASE')
 need(type(actual)is dict and set(actual)=={'controller_head','controller_manifest','controller_custody','record','committed'},'ACTUAL_BINDINGS_REQUIRED_DEFAULT_OFF')
 head=actual['controller_head'];need(type(head)is str and re.fullmatch('[0-9a-f]{40}',head)and head!=HEAD,'EXACT_CONTROLLER_HEAD')
 manifest=parse(actual['controller_manifest']);parse(actual['controller_custody'])
 files=manifest['files'];need(type(files)is dict and len(files)==27,'ACTUAL_CONTROLLER27')
 raw=(HERE/'evidence/EXECUTION62_MEMBER_PINS.json').read_bytes()
 need(pin(raw)==FIXED_SOURCE_PINS['evidence/EXECUTION62_MEMBER_PINS.json'],'FIXED_EXECUTION_MEMBER_MAP')
 expected=json.loads(raw)
 field=lambda v:{k:v[k]for k in('bytes','sha256')};name='executor/account_native_root.py'
 need(set(files)==set(expected)and all(valid(field(v))for v in files.values()),'EXACT_CONTROLLER27_MEMBERS')
 need(all(field(files[n])==expected[n]for n in expected if n!=name)and field(files[name])!=expected[name],'EXACT_OTHER26_EXECUTION_BYTES')
 need(head==KNOWN_CONTROLLER['head']and pin(actual['controller_manifest'])==KNOWN_CONTROLLER['manifest']
   and pin(actual['controller_custody'])==KNOWN_CONTROLLER['custody']and field(files[name])==KNOWN_CONTROLLER['account_root'],'ACTUAL_ROOT713_CONTROLLER_ONLY')
 # The physical runtime checks both complete manifests/custodies and all 54 reads.
 values={'CONTROLLER_HEAD':head,'CONTROLLER_MANIFEST_PIN':pin(actual['controller_manifest']),
   'CONTROLLER_CUSTODY_PIN':pin(actual['controller_custody']),'CONTROLLER_ACCOUNT_ROOT_PIN':field(files[name])}
 if mode=='prepare':
  need(actual['record']is None and actual['committed']is None,'NO_PRETEND_PREPARED_RECORD')
 else:
  r=parse(actual['record']);c=parse(actual['committed']);scope=r['account_gate_scope']
  need(canonical(r)==actual['record']and r['package_sha256']==PACKAGE and r['run_id']==RUN
    and r['mode']=='DRYRUN'and r['native_profile_sha256']==PROFILE and scope['source_commit']==HEAD
    and scope['account_id']==ACCOUNT and scope['environment']=='TEST'and scope['exchange']=='binance'
    and scope['legacy_run_ids']==[]and r['account_execution_role']=='ORIGINAL_STRATEGY','ACTUAL_AF6_RECORD')
  row=c['row'];need(c['kind']=='CONSUMER_PREPARED_INPUTS_ONLY_QUOTA_NOT_YET_MOUNTED'
    and c['record']==r and c['source_commit']==HEAD and c['controller_source_commit']==head
    and c['controller_manifest']==values['CONTROLLER_MANIFEST_PIN']and c['controller_custody']==values['CONTROLLER_CUSTODY_PIN']
    and c['old_ledger_unchanged']is True and all(c[k]is False for k in('filesystem_quota_ready','stop','start','financial_admission','LIVE'))
    and row['digest']==PACKAGE and row['run_id']==RUN and row['status']=='PREPARED'
    and row['record']=={'sqlite_blob_hex':actual['record'].hex()}and type(row['prepared_at'])is str and row['prepared_at'].endswith('Z'),'ACTUAL_ORIGINAL_PREPARE_COMMIT')
  values.update(RECORD_PIN=pin(actual['record']),COMMITTED_PIN=pin(actual['committed']))
 return values

def validate(mode,seal):
 need(mode in('cold','install','start','loaded','parent'),'FIXED_PHASE')
 need(type(seal)is dict and set(seal)=={'reference_pin','proof_pins','install_pin','start_pin','loaded_pin'}and valid(seal['reference_pin']),'ACTUAL_STOP_REFERENCE_REQUIRED')
 required={'cold':(),'install':(),'start':('install_pin',),'loaded':('install_pin','start_pin'),'parent':('install_pin','start_pin','loaded_pin')}[mode]
 for n in('install_pin','start_pin','loaded_pin'):
  need(valid(seal[n])if n in required else seal[n]is None,'ACTUAL_REQUIRED_RECEIPT_OR_NO_FUTURE_RECEIPT')
 if mode=='cold':need(seal['proof_pins']is None,'NO_OLD_PROOF_FOR_COLD')
 else:need(type(seal['proof_pins'])is dict and set(seal['proof_pins'])==PROOFS and all(valid(p)for p in seal['proof_pins'].values()),'ACTUAL_NINE_PROOFS_REQUIRED')

def replace(raw,values):
 tree=ast.parse(raw);lines=raw.decode().splitlines(keepends=True);seen=set()
 for n in reversed(tree.body):
  if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id in values:
   k=n.targets[0].id;seen.add(k);lines[n.lineno-1:n.end_lineno]=[k+'='+repr(values[k])+'\n']
 need(seen==set(values),'FIXED_SOURCE_ASSIGNMENTS');out=''.join(lines).encode();compile(out,'<AF6 fixed source>','exec');return out

def generate(mode,actual=None,seal=None):
 need(mode in('install','start','loaded','parent'),'R2_POST_COLD_PHASES_ONLY_NO_PREPARE_OR_COLD')
 values=bind(mode,actual)
 if mode=='prepare':need(seal is None,'PREPARE_HAS_NO_RUNTIME_PROOF')
 else:validate(mode,seal)
 fixed=FIXED_SOURCE_PINS
 need(json.loads((HERE/'SOURCE_TEMPLATE_PINS.json').read_bytes())==fixed,'FROZEN_TEMPLATE_MANIFEST')
 for name,want in fixed.items():need(pin((HERE/name).read_bytes())==want,'FIXED_TEMPLATE_BYTES:'+name)
 out=HERE/'generated'/mode;need(not out.exists(),'GENERATED_PHASE_EXISTS_QUERY_ONLY');out.mkdir(parents=True)
 files={}
 if mode=='prepare':
  src=(HERE/'source/prepare_once.py').read_bytes()
  # RECEIVED references fixed PACKAGE; read the literal structure without executing.
  received={'package_sha256':PACKAGE,'manifest':{'bytes':803,'sha256':'48e430e7f7ad00156c9749dc6c397b24abb02ad077e0d1cb4b50f8a8c448f9f5'},'archive':{'bytes':2580,'sha256':'b8ef50044fcf9ea28d91b25803974a57bc56d15195687ce7e86f834b612a5927'},'strategy':{'bytes':2612,'sha256':'33b00927c6255872395be813d40c29f7a5b6dfab187f198b1254013f8786101f'}}
  files['AF6_PREPARE.py']=replace(src,dict(values,SEAL=received))
 else:
  files={'source/'+n:(HERE/'source'/n).read_bytes()for n in NAMES}
  files['source/ordinary_context.py']=replace(files['source/ordinary_context.py'],values)
  files['evidence/SDK523.json']=(HERE/'evidence/SDK523.json').read_bytes()
  files['AF6_'+mode.upper()+'_DRIVER.py']=replace((HERE/'source/driver.py').read_bytes(),
    {'MODE':mode,'SEAL':seal,'SOURCE_PINS':{n:pin(files['source/'+n])for n in NAMES},'SDK_PIN':pin(files['evidence/SDK523.json'])})
 for name,raw in files.items():
  p=out/name;p.parent.mkdir(exist_ok=True,parents=True)
  with p.open('xb')as f:f.write(raw)
 info={'kind':'FIXED_AF6_OFFLINE_CANDIDATE_NOT_EXECUTED','phase':mode,'execution_source':HEAD,'controller_source':values['CONTROLLER_HEAD'],
   'files':{n:pin(b)for n,b in files.items()},'bindings':values,'seal':seal,'Root_executed':False,'actual_model':'UNKNOWN','actual_raw':'UNKNOWN','fees':'UNKNOWN'}
 with (out/'MANIFEST.json').open('x')as f:json.dump(info,f,sort_keys=True,indent=2);f.write('\n')
 return out,info
