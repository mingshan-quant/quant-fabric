"""Synthetic native receipts; reverse patches run only in isolated temporary Git."""
import copy,importlib.util,json,os,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('fixtures',ROOT/'tests/test_r53_review_receipt_gate.py')
fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures);g=fixtures.g
CONTROL='9dc8de33b7e277fdf49ec00366102054e0084387'
class Transport(unittest.TestCase):
 setUp=fixtures.Gate.setUp;run_git=fixtures.Gate.run_git;commit=fixtures.Gate.commit
 inputs=fixtures.Gate.inputs;extract=fixtures.Gate.extract;verify=fixtures.Gate.verify
 @classmethod
 def setUpClass(cls):
  cls.control=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.control.cleanup)
  raw=g.git(ROOT,'show','--no-textconv',CONTROL+':tools/r53_review_receipt_gate.py')
  if g.sha(raw)!=g.LEGACY_V1_EXTRACTOR:raise ValueError('LEGACY_CONTROL_SOURCE_PIN')
  path=Path(cls.control.name)/'old_gate.py';path.write_bytes(raw)
  s=importlib.util.spec_from_file_location('old_gate',path);cls.old=importlib.util.module_from_spec(s);s.loader.exec_module(cls.old)
 def v2(self):
  self.m=g.snapshot(self.repo,self.base,self.reviewed,self.directory,'ordinary',['config.json'],render_format='v2');return self.m
 def legacy(self,pad=0):
  self.inputs()
  if pad:
   pb=(self.root/'prompt.txt').read_bytes()+b'x'*pad;(self.root/'prompt.txt').write_bytes(pb)
   p=g.decode((self.root/'process.json').read_bytes());p['stdin_sha256']=g.sha(pb);(self.root/'process.json').write_bytes(g.canon(p))
  self.old.extract(self.repo,self.root/'subject.json',self.root/'process.json',self.root/'prompt.txt',self.root/'stream.jsonl',self.repo/self.directory,g.LEGACY_V1_EXTRACTOR,auth_status=self.root/'auth.json');self.commit()
 def private_verify(self,verifier=g,pin=None):
  return verifier.verify(self.repo,self.directory,pin or self.pin,expected_base=self.base,private_prompt=self.root/'prompt.txt',private_stream=self.root/'stream.jsonl',private_auth_status=self.root/'auth.json')
 def edit_proof(self,name,value):
  d=self.repo/self.directory;(d/name).write_bytes(g.canon(value))
  receipt=g.decode((d/'review-receipt.json').read_bytes());receipt['files'][name]=g.sha((d/name).read_bytes());(d/'review-receipt.json').write_bytes(g.canon(receipt));self.commit()
 def test_v1_default_exact_old_packet_and_unmodified_legacy_private_receipt(self):
  self.assertEqual(self.m,self.old.snapshot(self.repo,self.base,self.reviewed,self.directory,'ordinary',['config.json']))
  self.assertEqual(g.rendered_input(self.repo,self.m),self.old.rendered_input(self.repo,self.m));self.legacy()
  d=self.repo/self.directory;before={p.name:p.read_bytes()for p in d.iterdir()}
  self.private_verify(self.old,g.LEGACY_V1_EXTRACTOR);self.private_verify()
  self.assertEqual(before,{p.name:p.read_bytes()for p in d.iterdir()})
  self.assertEqual((self.root/'prompt.txt').read_bytes(),b'SYNTHETIC INPUT\n'+self.old.rendered_input(self.repo,self.m))
 def test_v2_explicit_schema_binds_format_and_extracts_current_pin_only(self):
  v1=copy.deepcopy(self.m);self.v2();self.assertNotEqual(g.sha(g.canon(v1)),g.sha(g.canon(self.m)))
  self.assertEqual(self.m['schema'],g.SCHEMA_V2);self.assertEqual(self.m['render_format'],g.FORMAT_V2)
  self.extract();self.commit();self.private_verify()
  receipt=g.decode((self.repo/self.directory/'review-receipt.json').read_bytes());self.assertEqual(receipt['extractor_sha256'],self.pin)
  self.assertEqual({p.name for p in(self.repo/self.directory).iterdir()},set(g.NAMES))
 def test_historical_large_v1_private_prompt_stays_valid_but_new_extract_is_capped(self):
  self.legacy(200000);pb=(self.root/'prompt.txt').read_bytes();self.assertGreater(len(pb),200000)
  self.private_verify(self.old,g.LEGACY_V1_EXTRACTOR);self.private_verify();self.assertEqual(pb,(self.root/'prompt.txt').read_bytes())
  with self.assertRaisesRegex(g.Refused,'OWNER_PROMPT_BYTE_LIMIT'):g.extract(self.repo,self.root/'subject.json',self.root/'process.json',self.root/'prompt.txt',self.root/'stream.jsonl',self.repo/self.directory,self.pin,auth_status=self.root/'auth.json')
 def test_unknown_schema_format_and_cross_version_claims_refused(self):
  self.v2()
  for key,value in [('schema',g.SCHEMA),('schema','unknown'),('render_format','unknown')]:
   m=copy.deepcopy(self.m);m[key]=value
   with self.subTest(key=key,value=value),self.assertRaisesRegex(g.Refused,'MANIFEST_SCHEMA'):g.rendered_input(self.repo,m)
  m=copy.deepcopy(self.m);del m['render_format']
  with self.assertRaisesRegex(g.Refused,'MANIFEST_SCHEMA'):g.check_source(self.repo,m,'HEAD')
 def test_v2_after_and_complete_diff_reverse_content_presence_modes_and_eof(self):
  old={'edit.txt':b'a\r\nb\r\nc\r\n','no-eof':b'one\nlast','newline-add':b'x','newline-remove':b'x\n','delete':b'old\nall\n','empty-delete':b'','rename-old':b'same\n','mode.sh':b'echo fixture\n'}
  for name,raw in old.items():(self.repo/name).write_bytes(raw)
  (self.repo/'link').symlink_to('app.py');self.base=self.commit()
  for name,raw in {'edit.txt':b'a\r\nB\r\nc\r\n','no-eof':b'first\nlast2','newline-add':b'x\n','newline-remove':b'x','add':b'\xe4\xb8\xad\n','empty-add':b'',':(exclude)app.py':b'literal\n','tab\tname':b'tab\n'}.items():(self.repo/name).write_bytes(raw)
  for name in ('delete','empty-delete'):(self.repo/name).unlink()
  (self.repo/'rename-old').rename(self.repo/'rename-new');(self.repo/'mode.sh').chmod(0o755)
  (self.repo/'link').unlink();(self.repo/'link').symlink_to('config.json');self.reviewed=self.commit();self.v2()
  packet=g.rendered_input(self.repo,self.m);self.assertNotIn(b'<<<SOURCE before ',packet)
  patches=[]
  for name,row in self.m['changes'].items():
   diff=g.full_unified_diff(self.repo,self.m,name);self.assertIn(diff,packet);patches.append(diff)
   if row['after']is not None:
    body=g.git(self.repo,'show',self.reviewed+':'+name);self.assertIn(body+b'\n<<<END SOURCE>>>',packet)
  self.assertEqual(packet.count(b'<<<GIT_DIFF '),len(self.m['changes']))
  subprocess.run(['git','-C',str(self.repo),'apply','--reverse','--index','-'],input=b''.join(patches),check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  self.run_git('diff','--cached','--exit-code',self.base,'--');self.run_git('diff','--exit-code','--')
  self.assertFalse((self.repo/'empty-add').exists());self.assertTrue((self.repo/'empty-delete').exists())
 def test_diff_ignores_external_drivers_options_and_optional_hunk_labels(self):
  (self.repo/'.gitattributes').write_text('*.txt diff=trap\n');(self.repo/'x.txt').write_text('def first():\n a\n b\n c\n d\n e\n f\n')
  self.base=self.commit();(self.repo/'x.txt').write_text('def first():\n a\n b\n c\n D\n e\n f\n');self.reviewed=self.commit();self.v2()
  clean=g.full_unified_diff(self.repo,self.m,'x.txt')
  for key,value in [('diff.trap.command','false'),('diff.trap.textconv','false'),('diff.trap.binary','true'),('diff.trap.xfuncname','^def'),('diff.algorithm','histogram'),('diff.context','0'),('diff.noprefix','true'),('diff.suppressBlankEmpty','true')]:self.run_git('config',key,value)
  with patch.dict(os.environ,{'GIT_EXTERNAL_DIFF':'false','GIT_DIFF_OPTS':'--unified=0'}):self.assertEqual(clean,g.full_unified_diff(self.repo,self.m,'x.txt'))
 def test_binary_before_after_and_dependency_never_silently_summarized(self):
  for raw in (b'\x00valid-utf8',b'\xffinvalid-utf8'):
   for side in ('before','after','dependency'):
    with self.subTest(raw=raw,side=side):
     (self.repo/'app.py').write_bytes(raw if side=='before'else b'v=10\n');(self.repo/'config.json').write_bytes(raw if side=='dependency'else b'{"n":1}\n');self.base=self.commit()
     if side=='before':(self.repo/'app.py').unlink()
     else:(self.repo/'app.py').write_bytes(raw if side=='after'else b'v=11\n')
     self.reviewed=self.commit();self.v2()
     with self.assertRaisesRegex(g.Refused,'BINARY_CHANGED_SOURCE'):g.rendered_input(self.repo,self.m)
 def test_missing_changed_after_or_diff_and_wrong_source_pin_refused(self):
  self.v2();self.inputs();original=(self.root/'prompt.txt').read_bytes()
  for marker in (b'<<<SOURCE after ',b'<<<GIT_DIFF '):
   with self.subTest(marker=marker):
    bad=original.replace(marker,b'<<<OMITTED ',1);(self.root/'prompt.txt').write_bytes(bad)
    p=g.decode((self.root/'process.json').read_bytes());p['stdin_sha256']=g.sha(bad);(self.root/'process.json').write_bytes(g.canon(p))
    with self.assertRaisesRegex(g.Refused,'PROMPT_MANIFEST_BINDING'):g.extract(self.repo,self.root/'subject.json',self.root/'process.json',self.root/'prompt.txt',self.root/'stream.jsonl',self.repo/self.directory,self.pin,auth_status=self.root/'auth.json')
  m=copy.deepcopy(self.m);m['changes']['app.py']['before']['sha256']='0'*64
  with self.assertRaisesRegex(g.Refused,'SOURCE_BYTES'):g.rendered_input(self.repo,m)
 def test_v2_full_prompt_byte_limit_at_extract_and_release(self):
  self.v2();self.inputs();pb=(self.root/'prompt.txt').read_bytes();large=pb+b'x'*(200001-len(pb));p=g.decode((self.root/'process.json').read_bytes());p['stdin_sha256']=g.sha(large)
  exact=large[:-1];g.private_prompt_check(self.repo,self.m,dict(p,stdin_sha256=g.sha(exact)),exact,'binding')
  with self.assertRaisesRegex(g.Refused,'OWNER_PROMPT_BYTE_LIMIT'):g.private_prompt_check(self.repo,self.m,p,large,'binding')
  (self.root/'prompt.txt').write_bytes(large);(self.root/'process.json').write_bytes(g.canon(p))
  with self.assertRaisesRegex(g.Refused,'OWNER_PROMPT_BYTE_LIMIT'):g.extract(self.repo,self.root/'subject.json',self.root/'process.json',self.root/'prompt.txt',self.root/'stream.jsonl',self.repo/self.directory,self.pin,auth_status=self.root/'auth.json')
  self.extract();self.commit();(self.root/'prompt.txt').write_bytes(large);p=g.decode((self.repo/self.directory/'process.json').read_bytes());p['stdin_sha256']=g.sha(large);self.edit_proof('process.json',p)
  with self.assertRaisesRegex(g.Refused,'OWNER_PROMPT_BYTE_LIMIT'):self.private_verify()
 def test_fixed_legacy_never_allows_v2_unknown_pin_or_wrong_current_self_pin(self):
  self.v2();self.extract();self.commit();d=self.repo/self.directory
  for pin in (g.LEGACY_V1_EXTRACTOR,'0'*64):
   receipt=g.decode((d/'review-receipt.json').read_bytes());receipt['extractor_sha256']=pin;(d/'review-receipt.json').write_bytes(g.canon(receipt));self.commit()
   with self.assertRaisesRegex(g.Refused,'EXTRACTOR_PIN'):self.verify()
  with self.assertRaisesRegex(g.Refused,'EXTERNAL_FROZEN_CHECKER_PIN'):g.verify(self.repo,self.directory,g.LEGACY_V1_EXTRACTOR,expected_base=self.base)
 def test_legacy_does_not_rescue_false_argv_api_model_or_effort(self):
  self.legacy();d=self.repo/self.directory;original=g.decode((d/'process.json').read_bytes())
  for kind,reason in [('false','PROCESS_SOURCE_CHANGED'),('argv','CLI_ARGUMENT_BYTES'),('api','SUBSCRIPTION_FIRSTPARTY'),('model','MODEL_OR_EFFORT'),('effort','MODEL_OR_EFFORT')]:
   p=copy.deepcopy(original)
   if kind=='false':p['source_unchanged']=False
   elif kind=='argv':p['argv'][0]='x'*133
   elif kind=='api':p['auth_status_snapshot']['apiProvider']='thirdParty'
   else:p['argv'][p['argv'].index('--'+kind)+1]='wrong'
   self.edit_proof('process.json',p)
   with self.subTest(kind=kind),self.assertRaisesRegex(g.Refused,reason):self.verify()
 def test_legacy_still_requires_clean_current_tree_and_exact_proof_bytes(self):
  self.legacy();(self.repo/'config.json').write_text('dirty\n')
  with self.assertRaisesRegex(g.Refused,'DIRTY_TRACKED_SOURCE'):self.verify()
  (self.repo/'config.json').write_text('{"n":1}\n');(self.repo/self.directory/'final.md').write_text('forged\n')
  with self.assertRaisesRegex(g.Refused,'PROOF_DIFFERS_FROM_HEAD'):self.verify()
 def test_entry_workflow_actually_triggers_and_runs_new_suite_once(self):
  text=(ROOT/'.github/workflows/entry-contract.yml').read_text();name='tests/test_r53_review_render_v2.py'
  self.assertIn("      - '"+name+"'",text)
  commands=[line.strip() for line in text.splitlines() if line.strip().startswith('python3 ') and name in line]
  self.assertEqual(commands,['python3 -I -B -S '+name+' -v'])
if __name__=='__main__':unittest.main()
