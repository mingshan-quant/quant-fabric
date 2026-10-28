"""Offline exact-byte generator only. Returns files; no Root paths are writable here."""
from pathlib import Path
import ast,hashlib,json
HERE=Path(__file__).resolve().parent
HEAD='184a726b72d5c19c281a5752d5112e5a9f84c5b8'
CM={'bytes':25310,'sha256':'8ce44b915ecf1fb358e2a786b4e55748bbb43b00585f71d8bc2cb8ff9f68704a'}
CC={'bytes':1016,'sha256':'2c74da908a7440dcf1373a28b67ca3c6a421acf1e31852aaed59e8497afcd291'}
A={'bytes':67278,'sha256':'b80fc02b7d405fe632f9938e600afa86aa556f2627ea919deaf25e7e6d65b1d1'}
REFERENCE={'bytes':74429,'sha256':'f6dd68132b10b0a2d0e35c147db03677c1c846e5334adbb37d7e93c089ca6e43'}
RECORD={'bytes':3279,'sha256':'f865ba5e78dfa6213451a582d769a2e31048b9fc8ade3c9b6dab4005fc1d04f4'}
COMMITTED={'bytes':11336,'sha256':'6a520c88a3812d1e2028ab6e98d3d5e4cd8f308503b67407dde74a3e37768b57'}
def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def replace_constants(raw,values):
 text=raw.decode();lines=text.splitlines(keepends=True);tree=ast.parse(raw);found={}
 for node in tree.body:
  if isinstance(node,ast.Assign)and len(node.targets)==1 and isinstance(node.targets[0],ast.Name)and node.targets[0].id in values:
   name=node.targets[0].id
   if name in found or node.lineno!=node.end_lineno:raise ValueError('CONSTANT_SHAPE')
   found[name]=node.lineno-1
 if set(found)!=set(values):raise ValueError('CONSTANT_SET')
 for name,line in found.items():lines[line]=name+'='+repr(values[name])+'\n'
 result=''.join(lines).encode();compile(result,'fixed_generated_source','exec');return result
TEMPLATE_PINS={'source/ordinary_context.py': {'bytes': 14528, 'sha256': 'd44bbc0aa2d5f3196a172d602226338ca779aced85f8b97a667ab81673140817'}, 'source/ordinary_stages.py': {'bytes': 22840, 'sha256': '3daeb4c2d4df010d6819c1d6d18fa4ce6a621ba3a8b5b74e3f84f8f94f793ee9'}, 'source/original_adopt.py': {'bytes': 23479, 'sha256': '5a6ff620caeec23ae30e2de9da31e206b68c658582df188dbab2d2bc7c02d20e'}, 'source/original_prepare_483c.py': {'bytes': 31576, 'sha256': '916fe3d5ee6e0d6223b1d4d773ac6150898386301b09e9b42c96da114c044aef'}, 'source/parent_handoff.py': {'bytes': 14591, 'sha256': '10f6f3fb85140dc0cb2029140a49380eb8b568f5b5e8d10ca67e4e9178366922'}, 'driver.py': {'bytes': 2914, 'sha256': '62a825520243cc99ee3e028004b97cf37a646baf0654776e19d4a1917faa728a'}, 'original/SDK523.json': {'bytes': 1471, 'sha256': '9eb60886f3de7825babc65c6aae83d3e293e7b5322ee83037e4cc187ccb5e851'}}

def generate(inputs=None):
 for name,want in TEMPLATE_PINS.items():
  if pin((HERE/name).read_bytes())!=want:raise ValueError('FIXED_REVIEWED_TEMPLATE_CHANGED')
 if type(inputs)is not dict or set(inputs)!={'controller_manifest','controller_custody','action'}:
  raise ValueError('DEFAULT_OFF_EXACT_ACTUAL_INPUTS_REQUIRED')
 if inputs['action']!='EXACT_AF6_PARENT_HANDOFF_ONCE':raise ValueError('FIXED_ACTION_ONLY')
 for key,want in(('controller_manifest',CM),('controller_custody',CC)):
  if type(inputs[key])is not bytes or pin(inputs[key])!=want:raise ValueError('ACTUAL_CONTROLLER_INPUT_PIN')
 manifest=json.loads(inputs['controller_manifest']);custody=json.loads(inputs['controller_custody'])
 if (manifest['target_source_commit_label']!=HEAD or manifest['execution_source_commit_label']!='62c387ea2bf2de7eccac211d5a42720a1af4a4c5'
  or manifest['files']['executor/account_native_root.py']!=A or len(manifest['files'])!=27
  or custody['controller_manifest']!=CM or custody['controller_source_commit_label']!=HEAD):raise ValueError('ACTUAL_CONTROLLER_FIELDS')
 files={'source/'+p.name:p.read_bytes()for p in sorted((HERE/'source').glob('*.py'))}
 files['source/ordinary_context.py']=replace_constants(files['source/ordinary_context.py'],{
  'CONTROLLER_HEAD':HEAD,'CONTROLLER_MANIFEST_PIN':CM,'CONTROLLER_CUSTODY_PIN':CC,'CONTROLLER_ACCOUNT_ROOT_PIN':A,
  'RECORD_PIN':RECORD,'COMMITTED_PIN':COMMITTED})
 namespace={};exec(compile(files['source/ordinary_context.py'],'ordinary_context','exec'),namespace)
 identity=namespace['source_identity']()
 seal={'action':inputs['action'],'source_identity':identity,'reference_pin':REFERENCE}
 files['evidence/SDK523.json']=(HERE/'original/SDK523.json').read_bytes()
 files['driver.py']=replace_constants((HERE/'driver.py').read_bytes(),{
  'SOURCE_PINS':{Path(n).name:pin(b)for n,b in files.items()if n.startswith('source/')},
  'SDK_PIN':pin(files['evidence/SDK523.json']),'MAIN_SEAL':seal})
 files['GENERATED_MANIFEST.json']=(json.dumps({'kind':'GENERATED_ONLY_NOT_EXECUTED','controller':HEAD,
  'files':{n:pin(b)for n,b in files.items()},'actual_Root_handoff':False},sort_keys=True,indent=2)+'\n').encode()
 return files
