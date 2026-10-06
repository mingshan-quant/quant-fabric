"""New complete construction/joint-CAS cases; synthetic private config only.
Original observer bytes reconstructed and matched, never execute observer.main.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
HERE=Path(__file__).parent

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
I=load('r6_image_tools',HERE/'candidate/prepare_images.py');O=load('r6_patch_tools',HERE/'candidate/observer_patch.py')
T=load('r6_transaction_tools',HERE/'candidate/state_transaction.py')
sha=lambda b:hashlib.sha256(b).hexdigest()
class Stop(BaseException):pass
class CompleteImagesTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.io,self.locks=T.modules('/workspace/github-delivery-adoption-r4-20261006/candidate/installer.py','/workspace/github-delivery-adoption-r4-20261006/candidate/adopt_r2.py')
  original=Path('/workspace/quant-fabric/runtime/hub/hub_cognitive_observer.py').read_bytes();self.old_observer=self.io.patch(original)
  self.assertEqual(len(self.old_observer),39226);self.assertEqual(sha(self.old_observer),O.BASE_SHA)
  self.old_cfg=I.encoded({'schema':'quant-fabric/hub-github-receiver-config/1','enabled':True,'production_execution':False,'synthetic_private':'NOT_A_CREDENTIAL'})
  r3=Path('/workspace/runtime-state-consumer-r3-20261006/candidate');r4=Path('/workspace/runtime-state-feedback-r4-20261006/candidate')
  src={}
  for n in I.ORDER:
   p=HERE/'candidate'/n if n in ('hub_github_delivery.py','reader_process.py','state_gateway.py') else r4/n if n in ('state_feedback.py','readonly_sources.py') else Path('/workspace/runtime-visibility-r2-20261006/candidate')/n if n=='runtime_visibility.py' else r3/n
   src[I.PATHS[n]]=p.read_bytes()
  for n in I.HELPERS:src[I.PREFIX+'/'+n]=(HERE/'candidate'/n).read_bytes()
  self.images,self.pins=I.build(self.root,self.old_cfg,self.old_observer,src,{n:sha(b) for n,b in src.items()},
      observer_patcher=O,old_function=self.io.FUNCTION,reader_entry=sys.executable,reader_sha=sha(Path(sys.executable).resolve().read_bytes()))
  before={'10_scripts/hub_github_delivery.py':b'# synthetic old receiver\n','10_scripts/hub_cognitive_observer.py':self.old_observer,
      '09_configs/github-delivery/receiver.json':self.old_cfg}
  before[T.REPORT+'/receipt.json']=T.encoded({'transaction':T.PRIOR,'receiver_sha256':sha(before['10_scripts/hub_github_delivery.py']),
      'observer_sha256':sha(self.old_observer),'config_sha256':sha(self.old_cfg)})
  self.before=before;base={n:(len(b),sha(b),0o755 if 'observer.py' in n else 0o600) for n,b in before.items()}
  for n,b in before.items():self.io.atomic(self.root/n,b,base[n][2])
  j=T.encoded({'schema':'quant-fabric/github-receiver-install-transaction/3','transaction':T.PRIOR,'status':'COMMITTED'})
  self.io.atomic(self.root/T.REPORT/('transaction-'+T.PRIOR+'.json'),j);self.io.atomic(self.root/T.MARKER,T.MARKER_BYTES)
  self.outer=self.root/'existing-outer.lock';self.io.atomic(self.outer,b'');self.io.atomic(self.root/'11_packages/github-delivery/receiver.lock',b'')
  self.patcher=patch.multiple(T,BASE=base,PRIOR_JOURNAL_SHA=sha(j));self.patcher.start();self.addCleanup(self.patcher.stop)
 def test_complete_16_images_joint_config_cas_and_original_hook_only(self):
  self.assertEqual(len(self.images),16)
  old=self.old_observer.decode();new=self.images['10_scripts/hub_cognitive_observer.py'].decode()
  left=old.split(self.io.FUNCTION);self.assertEqual(len(left),2);self.assertTrue(new.startswith(left[0]) and new.endswith(left[1]))
  cfg=json.loads(self.images['09_configs/github-delivery/receiver.json']);self.assertEqual(cfg['synthetic_private'],'NOT_A_CREDENTIAL')
  result=T.install(self.root,self.images,self.pins,self.io,self.locks,outer=self.outer)
  self.assertEqual(result['status'],'COMMITTED');self.assertEqual(T.recover(self.root,Path(result['transaction_path']),self.io,self.locks,outer=self.outer)['verified_state'],'COMMITTED')
 def test_incomplete_helper_image_refuses_before_target_writes(self):
  images=dict(self.images);del images[I.PREFIX+'/os_guard.py']
  with self.assertRaisesRegex(ValueError,'CLOSED_NEW_IMAGE_SET'):T.install(self.root,images,self.pins,self.io,self.locks,outer=self.outer)
  self.assertFalse((self.root/I.PREFIX).exists())
 def test_selfconsistent_pin_but_wrong_source_mapping_rejected(self):
  images=dict(self.images);release=json.loads(images[I.PREFIX+'/release.json']);release['parent_modules']['reader_process.py']['path']=I.PREFIX+'/wrong.py';images[I.PREFIX+'/release.json']=I.encoded(release)
  pins=dict(self.pins);pins[I.PREFIX+'/release.json']=sha(images[I.PREFIX+'/release.json'])
  with self.assertRaisesRegex(ValueError,'REAL_PARENT_IMAGE_MAPPING'):T.install(self.root,images,pins,self.io,self.locks,outer=self.outer)
  self.assertFalse((self.root/I.PREFIX).exists())
 def test_reader_binary_cannot_be_bound_as_parent(self):
  images=dict(self.images);cfg=json.loads(images['09_configs/github-delivery/receiver.json']);cfg['readonly_parent']['sha256']=I.READER_SHA;images['09_configs/github-delivery/receiver.json']=I.encoded(cfg)
  with self.assertRaisesRegex(ValueError,'ACTUAL_DISTINCT_PARENT_IDENTITY'):I.validate(self.root,images)
 def test_complete_image_interruption_recovery_preserves_d86_marker(self):
  shield=T.history_shield(self.root);original=self.io.atomic
  def atomic(p,raw,mode=0o600):
   if p.name=='state_gateway.py':raise Stop('bounded synthetic interruption')
   return original(p,raw,mode)
  with self.assertRaises(Stop):T.install(self.root,self.images,self.pins,types.SimpleNamespace(atomic=atomic),self.locks,outer=self.outer)
  journal=next(p for p in (self.root/T.REPORT).glob('transaction-*.json') if p.name!='transaction-'+T.PRIOR+'.json')
  T.recover(self.root,journal,self.io,self.locks,outer=self.outer)
  self.assertFalse((self.root/I.PREFIX).exists());self.assertEqual(T.history_shield(self.root),shield)
  for n,b in self.before.items():self.assertEqual((self.root/n).read_bytes(),b)
 def test_complete_image_inverse_is_new_transaction(self):
  result=T.install(self.root,self.images,self.pins,self.io,self.locks,outer=self.outer);forward=Path(result['transaction_path']);raw=forward.read_bytes()
  result=T.inverse(self.root,forward,self.io,self.locks,outer=self.outer)
  self.assertNotEqual(result['transaction_path'],str(forward));self.assertEqual(forward.read_bytes(),raw)
  self.assertFalse((self.root/I.PREFIX).exists())
 def test_production_reader_binding_is_distinct_fixed_venv_entry(self):
  images=dict(self.images);release=json.loads(images[I.PREFIX+'/release.json']);release['root']='/opt/quant-fabric';images[I.PREFIX+'/release.json']=I.encoded(release)
  cfg=json.loads(images['09_configs/github-delivery/receiver.json']);cfg['readonly_state'].update(root='/opt/quant-fabric',source_dir='/opt/quant-fabric/'+I.PREFIX+'/reader');images['09_configs/github-delivery/receiver.json']=I.encoded(cfg)
  with self.assertRaisesRegex(ValueError,'ACTUAL_READER_IDENTITY'):I.validate(Path('/opt/quant-fabric'),images)

class StartupAndHookTests(unittest.TestCase):
 setUp=CompleteImagesTests.setUp
 def test_positive_parent_preflight_uses_same_verified_config_without_dispatch(self):
  # Synthetic Cloud interpreter identity only. Actual onsite identity remains
  # fixed in candidate source and must be independently qualified by Mac.
  pl=load('r6_test_parent_start',HERE/'candidate/parent_launch.py')
  cfg=json.loads(self.images['09_configs/github-delivery/receiver.json'])
  entry=str(Path(sys.executable).resolve(strict=True));pin=sha(Path(entry).read_bytes());size=Path(entry).stat().st_size
  parent={'schema':'quant-fabric/state-parent-interpreter/1','entry':entry,'sha256':pin,'size_bytes':size}
  # Construct private config fixture then bind its actual bytes in installed receipt.
  cfg['readonly_parent']=parent;cfgpath=self.root/'09_configs/github-delivery/receiver.json';raw=I.encoded(cfg)
  for n,b in self.images.items():
   if n in ('09_configs/github-delivery/receiver.json',T.REPORT+'/receipt.json'):continue
   p=self.root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
  cfgpath.write_bytes(raw);receipt={'config_sha256':sha(raw)};(self.root/T.REPORT/'receipt.json').write_bytes(I.encoded(receipt))
  release_pin=sha(self.images[I.PREFIX+'/release.json'])
  with patch.multiple(pl,PARENT_ENTRY=entry,PARENT_SHA=pin,PARENT_SIZE=size,PARENT_BINDING=parent),patch.object(sys,'executable',entry):
   bound,receiver,loaded=pl.prepare(self.root,release_pin,__import__('time').monotonic()+50)
   try:
    self.assertEqual(loaded,cfg);self.assertIs(receiver._bound_parent_guard,bound);bound.assert_intact()
   finally:bound.close()
 def test_parent_deadline_nan_or_expired_refused_without_dispatch(self):
  pl=load('r6_test_parent_time',HERE/'candidate/parent_launch.py')
  for value in (float('nan'),float('inf'),0.0):
   with self.assertRaisesRegex(ValueError,'ORIGINAL_OUTER_DEADLINE_REQUIRED'):pl.prepare(self.root,'0'*64,value)
 def test_observer_hook_no_unbound_receiver_import_or_second_schedule(self):
  import ast
  text=self.images['10_scripts/hub_cognitive_observer.py'].decode();tree=ast.parse(text)
  hook=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run_github_delivery_consumer')
  imports=[n for n in ast.walk(hook) if isinstance(n,(ast.Import,ast.ImportFrom))]
  self.assertFalse(any(isinstance(n,ast.ImportFrom) and n.module=='hub_github_delivery' for n in imports))
  self.assertIn('bound.load()',ast.unparse(hook));self.assertIn("'-I'",ast.unparse(hook))
  self.assertIn('outer_deadline - time.monotonic() - 2',ast.unparse(hook))
  self.assertEqual(text.count('    run_github_delivery_consumer(ROOT, PYTHON)\n'),1)

if __name__=='__main__':unittest.main()
