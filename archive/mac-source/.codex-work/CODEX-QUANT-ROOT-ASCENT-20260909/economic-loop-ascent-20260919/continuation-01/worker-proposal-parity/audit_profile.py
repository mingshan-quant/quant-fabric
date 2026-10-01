"""Read-only post-freeze activation-gate audit; no Worker candidate edits."""
import hashlib
import json
from pathlib import Path
import sys

B=Path(__file__).resolve().parent
M=B.parents[2]
sys.path.insert(0,str(B.parent))
from context import run
fresh=run(r'''
from pathlib import Path
import datetime,hashlib,json
root=Path('/opt/quant-fabric/03_evidence/inbox')
paths=sorted(p for p in root.glob('2026-09-*local-01*deepseek_harness_attestation*.json') if p.stat().st_size<500000)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'latest_attestations':[]}
def shape(value,path='$',result=None):
 result=result if result is not None else []
 if isinstance(value,dict):
  for k,v in value.items():
   if k in ('probe','dsh_help','npm_global','command','dsh_command','dsh_resolution'):continue
   result.append({'key':path+'.'+k,'type':type(v).__name__})
   if isinstance(v,dict):shape(v,path+'.'+k,result)
 return result
for p in paths[-3:]:
 raw=p.read_bytes();d=json.loads(raw);a=d.get('attestation',{})
 out['latest_attestations'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),
  'worker_version':d.get('worker_version'),'created_at':d.get('created_at'),'status_ok':d.get('status_ok'),
  'attestation_scope':d.get('attestation_scope'),'attestation_shape':shape(a)})
print(json.dumps(out))
''')
package_root=M/'continuation-20260913/worker/test-runtime/node_modules/@deepseek-ai'
inputs={}
for name in ('dsh-headless','dsh-base'):
 p=package_root/name/'cordis.patch.yml';raw=p.read_bytes()
 meta=json.loads((p.parent/'package.json').read_text())
 inputs[name]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'version':meta['version'],
               'source_class':'local retained official package, not current Windows resolved configuration',
               'tool_related_lines':[{'line':i+1,'text':s} for i,s in enumerate(raw.decode().splitlines()) if any(k in s for k in ('id: tools','name: \'@deepseek-ai/dsh-tool','name: \'@deepseek-ai/dsh-code-runtime'))]}
out={'finding':'ACTIVATION_BLOCKED_NO_TOOLS_AND_MAX_STEPS_NOT_PROVEN',
     'frozen_worker_files_unchanged':True,'new_candidate_change':False,'no_model_invocation':True,
     'current_remote_profile_enforcement':'UNKNOWN_NOT_COVERED_BY_AVAILABLE_ATTESTATION',
     'default_headless_is_not_no_tools':True,'local_official_bundle_evidence':inputs,'fresh_attestation_inventory':fresh,
     'model_activation_allowed_by_this_audit':False,
     'required_before_activation':['Resolve current target composed profile including home/settings/task overlay under actual Worker identity without booting model or emitting credentials.',
       'Prove effective tool registry has no callable tools and a bounded model/step loop; empty prompt instruction is not proof.',
       'If absent, prepare a reviewed per-invocation overlay or runtime gate; do not change provider or credentials. Run composition and rejected-tool tests before creating a new frozen target.',
       'Main owns any additional Worker diff/freeze/publication and must coordinate Banach against final target hashes.'],
     'timeouts':{'inner_model_process_seconds':240,'worker_helper_seconds':300,
                 'minimum_model_budget_policy_seconds':240,'main_proposed_seconds':300,
                 'note':'Budget eligibility >=240; outer helper timeout 300 includes startup/session I/O. This does not increase paid model calls, retries or total program budget.'},
     'publication_owner':'main','independent_acceptance':False}
p=B/'POST_FREEZE_PROFILE_GATE.json'
with p.open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'finding':out['finding']}))
