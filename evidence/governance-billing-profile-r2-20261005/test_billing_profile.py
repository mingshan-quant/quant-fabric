"""Only new profile/release/ABI boundaries. All package/tokenizer data synthetic."""
import copy
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import billing_profile as B

R1=Path(os.environ.get('QF_COST_R1_DIRECTORY','/workspace/governance-cost-preparation-r1'))
C=B.load_r1(R1/'cost_preparation.py')
spec=__import__('importlib.util',fromlist=['spec_from_file_location']).spec_from_file_location(
    '_fixture_only_r1',R1/'test_cost_preparation.py')
T=__import__('importlib.util',fromlist=['module_from_spec']).module_from_spec(spec)
# Fixture module imports its local helpers only; no test discovery/execution.
sys.path.insert(0,str(R1))
try:spec.loader.exec_module(T)
finally:sys.path.pop(0)

NATIVE='''# Explicit SYNTHETIC ABI double; never a DeepSeek tokenizer/runtime.
from types import SimpleNamespace
SPECIAL=VALUES
globals().update(SPECIAL)
__version__='0.1.0'
class ConversionOptions: pass
class ChatCompletionRequest:
 def __init__(self,value): self.value=value
 def convert(self,options): return SimpleNamespace(conversation=self.value)
class Tokenizer:
 @staticmethod
 def from_str(text): return Tokenizer()
 @staticmethod
 def from_pretrained(*a): raise AssertionError('NO_NETWORK_ALLOWED')
 def encode(self,text):
  ids=[];i=0;special=list(SPECIAL.values())
  while i<len(text):
   found=next((s for s in special if text.startswith(s,i)),None)
   if found: ids.append(1000+special.index(found));i+=len(found)
   else: ids.append(ord(text[i]));i+=1
  return ids
class DeepseekV41Encoding:
 def render_conversation(self,v):
  p=BOS_TOKEN+SYSTEM_SP_TOKEN+'Reasoning Effort: '+v['reasoning_effort']+'\\n'
  for m in v['messages']: p+=m['role']+':'+m['content']+'\\n'
  return SimpleNamespace(prompt=p+ASSISTANT_SP_TOKEN+THINKING_START_TOKEN,image_sources=[])
 def with_tokenizer(self,t): self.t=t;return self
 def encode(self,v): return self.t.encode(self.render_conversation(v).prompt)
'''.replace('VALUES',repr(B.SPECIAL))

class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  pkg=self.root/'deepseek_recipe';pkg.mkdir()
  (pkg/'__init__.py').write_text('from ._native import *\nfrom ._native import __version__\n')
  (pkg/'_native.py').write_text(NATIVE)
  (self.root/'tokenizer.json').write_text('{"truncation":null,"padding":null}')
  def ref(path):
   b=(self.root/path).read_bytes();return {'path':path,'size_bytes':len(b),'sha256':B.sha(b)}
  self.r=dict(schema='quant-fabric/deepseek-release-binding/1',model=B.MODEL,served_version=B.VERSION,
   recipe_source_commit=B.RECIPE_COMMIT,recipe_version='0.1.0',synthetic_test_only=True,
   package_directory='deepseek_recipe',
   not_before=T.NOW.isoformat(),expires_at=(T.NOW+timedelta(seconds=150)).isoformat(),
   tokenizer=ref('tokenizer.json'),runtime_files=[ref('deepseek_recipe/__init__.py'),ref('deepseek_recipe/_native.py')])
  self.m,self.b,self.i,self.t=T.fixture();self.i['quote_constraints']={'maximum_tariff_age_seconds':3600}
  self.r['tariff_identity']={'size_bytes':len(self.t),'sha256':B.sha(self.t)}
  self.release=self.bind()
 def tearDown(self):
  for k in list(sys.modules):
   if k=='deepseek_recipe' or k.startswith('deepseek_recipe.'):sys.modules.pop(k,None)
  self.tmp.cleanup()
 def bind(self):
  b=B.encoded(self.r);path=self.root/'index.json';path.write_bytes(b)
  return B.Release(path,B.sha(b),self.root,T.NOW)
 def quote(self,**kwargs):return B.quote(C,self.m,self.b,self.i,self.t,self.release,T.NOW,**kwargs)
 def test_complete_request_conversion_counts_roles_reasoning_and_special_tokens(self):
  p=self.quote();B.verify_quote(C,p,self.m,self.b,self.i,self.t,self.release,T.NOW)
  self.assertEqual(p['status'],'SYNTHETIC_ABI_TEST_ONLY');self.assertIsNone(p['reliable_total_cny_ceiling'])
  seen=p['billing_profile']['measurement']
  v=B.full_request(self.b);module=self.release.module(T.NOW)
  rendered=module.DeepseekV41Encoding().render_conversation(v)
  self.assertEqual(seen['prompt_tokens'],len(module.Tokenizer().encode(rendered.prompt)))
  content_only=len(module.Tokenizer().encode(v['messages'][0]['content']))
  self.assertGreater(seen['prompt_tokens'],content_only)
  self.assertEqual(p['billable_output_tokens_upper'],8192)
  self.assertEqual(p['financial_admission'],'HELD');self.assertFalse(p['provider_permission'])
 def test_future_real_quote_path_is_executable_with_explicit_measurement_double(self):
  # Structural quotation test only. It does not prove a real tokenizer/profile.
  observed=B.measure(self.b,self.release,T.NOW);observed['synthetic_test_only']=False
  with patch.object(B,'measure',return_value=observed):p=self.quote()
  self.assertIsNotNone(p['reliable_total_cny_ceiling']);self.assertEqual(p['financial_admission'],'HELD')
  self.assertFalse(p['provider_permission']);self.assertIsNone(p['actual_cost'])
  self.assertEqual(p['actual_cost_status'],'UNKNOWN')
  self.assertIn('KEEP_WHOLE_REQUEST_CEILING',p['on_failure_or_timeout'])
 def test_supplied_profile_integers_cannot_skip_recomputation(self):
  p=self.quote()['billing_profile'];p['measurement']['prompt_tokens']=1
  p['sha256']=B.sha(B.encoded({k:v for k,v in p.items() if k!='sha256'}))
  with self.assertRaisesRegex(ValueError,'billing_profile_drift'):self.quote(profile=p)
 def test_changed_body_marker_reuse_or_quote_checksum_is_rejected(self):
  p=self.quote();self.b+=b' '
  with self.assertRaises(ValueError):B.verify_quote(C,p,self.m,self.b,self.i,self.t,self.release,T.NOW)
  self.b=self.b[:-1];p['provider_permission']=True
  p['packet_sha256']=B.sha(B.encoded({k:v for k,v in p.items() if k!='packet_sha256'}))
  with self.assertRaisesRegex(ValueError,'quote_drift'):B.verify_quote(C,p,self.m,self.b,self.i,self.t,self.release,T.NOW)
 def test_undocumented_completion_alias_cannot_inherit_max_tokens_contract(self):
  v=B.obj(self.b);v['max_completion_tokens']=v.pop('max_tokens');self.b=B.encoded(v)
  with self.assertRaisesRegex(ValueError,'documented_max_tokens_only'):self.quote()
 def test_unknown_wire_and_message_fields_are_not_silently_dropped(self):
  for where in ('wire','message'):
   v=B.obj(self.b)
   if where=='wire':v['response_format']={'type':'json_object'}
   else:v['messages'][0]['name']='uncovered_name'
   with self.subTest(where=where),self.assertRaisesRegex(ValueError,'uncovered_'):
    B.quote(C,self.m,B.encoded(v),self.i,self.t,self.release,T.NOW)
 def test_disabled_thinking_cannot_be_quoted_as_high(self):
  v=B.obj(self.b);v['thinking']={'type':'disabled'};self.b=B.encoded(v)
  with self.assertRaisesRegex(ValueError,'thinking_mismatch'):self.quote()
 def test_tokenizer_hash_drift_and_truncation_are_rejected(self):
  (self.root/'tokenizer.json').write_text('{"truncation":{}}')
  with self.assertRaisesRegex(ValueError,'file_pin'):self.quote()
  b=(self.root/'tokenizer.json').read_bytes();self.r['tokenizer'].update(size_bytes=len(b),sha256=B.sha(b));self.release=self.bind()
  with self.assertRaisesRegex(ValueError,'truncation_or_padding'):self.quote()
 def test_package_source_drift_is_checked_before_import(self):
  (self.root/'deepseek_recipe/_native.py').write_text('raise AssertionError("MUST_NOT_LOAD")')
  with self.assertRaisesRegex(ValueError,'file_pin'):self.quote()
 def test_already_loaded_wrong_origin_is_rejected(self):
  self.release.module(T.NOW)
  sys.modules['deepseek_recipe'].__file__=str(self.root/'other.py')
  with self.assertRaisesRegex(ValueError,'already_loaded_source_mismatch'):self.quote()
 def test_release_pin_is_external_to_profile(self):
  path=self.root/'index.json'
  with self.assertRaisesRegex(ValueError,'independent_release_index_pin'):
   B.Release(path,'0'*64,self.root,T.NOW)
 def test_old_vision_tokenizer_provenance_is_not_current_v41(self):
  self.r.update(synthetic_test_only=False,tokenizer_revision='6821d6ad3681a4b137b066b76094fa82ebd0a380',
   tokenizer_source_url='https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash-Vision-Exp/resolve/6821d6ad3681a4b137b066b76094fa82ebd0a380/tokenizer.json')
  with self.assertRaisesRegex(ValueError,'current_model_tokenizer_provenance'):self.bind()
 def test_expired_release_and_old_tariff_do_not_quote(self):
  self.r['expires_at']=T.NOW.isoformat()
  with self.assertRaisesRegex(ValueError,'release_window'):self.bind()
  self.r['expires_at']=(T.NOW+timedelta(seconds=150)).isoformat();self.release=self.bind()
  old=B.obj(self.t);old['observed_at']='2000-01-01T00:00:00+00:00';self.t=B.encoded(old)
  with self.assertRaisesRegex(ValueError,'tariff_observation_expired'):self.quote()
 def test_tariff_policy_bool_and_absence_are_rejected(self):
  self.i['quote_constraints']['maximum_tariff_age_seconds']=True
  with self.assertRaisesRegex(ValueError,'explicit_tariff_age_policy'):self.quote()
  self.i.pop('quote_constraints')
  with self.assertRaises(KeyError):self.quote()
 def test_caller_tariff_redating_cannot_replace_independently_pinned_observation(self):
  changed=B.obj(self.t);changed['observed_at']=T.NOW.isoformat();self.t=B.encoded(changed)
  with self.assertRaisesRegex(ValueError,'independently_bound_tariff_identity'):self.quote()
 def test_synthetic_release_never_qualifies_actual_intent(self):
  self.i['task_id']='ACTUAL_INTENT';self.i['synthetic_test_only']=False
  with self.assertRaisesRegex(ValueError,'synthetic_release_cannot_qualify_real_intent'):self.quote()
 def test_absent_real_runtime_returns_no_quote(self):
  (self.root/'deepseek_recipe/_native.py').unlink()
  with self.assertRaises(FileNotFoundError):self.quote()

if __name__=='__main__':unittest.main(verbosity=2)
