"""Freeze a scoped appendix; use the existing registry, never create acceptance."""
import json
from context import B, REMOTE, run, save, stage_files

names = ['KNOWLEDGE-CLOSEOUT.md', 'freeze_knowledge_closeout.py',
 'knowledge-adapter/projection-fix/repair-manifest.json',
 'knowledge-adapter/projection-fix/live-correction-transport.json',
 'knowledge-adapter/readbacks/final-publication-result.json',
 'knowledge-adapter/readbacks/mac-readback.json',
 'knowledge-adapter/readbacks/hub-publication.json',
 'knowledge-adapter/readbacks/machine-summary.md',
 'cloud-delivery/machine-readback-receipt.json',
 'cloud-delivery/machine-readback-connector.json',
 'cloud-delivery/machine-preimage-connector.json',
 'verification/runtime-2026-09-13T154322780051+0000.json']
stage_files([B / n for n in names])
code = 'BASE=' + repr(REMOTE) + '\nNAMES=' + repr(names) + r'''
import sys;sys.dont_write_bytecode=True
import datetime,fcntl,importlib.util,json
from pathlib import Path
B=Path(BASE);R=Path('/opt/quant-fabric');D=B.parent;F=B/'knowledge-final-closeout'
p=B/'freeze_delivery.py'
spec=importlib.util.spec_from_file_location('existing_frozen_custody',p)
k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
assert k.sha(p)=='b521676ccf80934a6bebefb95db952e628abe351fc2cfde6a3bb6ae44bc47822'
primary=B/'frozen/delivery-manifest.json'
assert k.sha(primary)=='d148d520c9c9300247abbb2898133df0332d2bff262a750bb055a7dba074766b'
primary_obj=json.loads(k.read(primary))
for row in primary_obj['deployed_runtime']:k.checked_reference(row)
observer=R/'10_scripts/observer_knowledge_projection.py'
assert k.sha(observer)=='6cd0f4f3569ec57ca30236d8da2dfa1eb3b5becbcbb9cb999682d4aa80dee5d1'
delta=B/'knowledge-adapter/projection-fix/repair-manifest.json'
assert k.sha(delta)=='00856d90346c6c2ad54641e5ed1b915150bcce7cf9d2258bd6d289c7e3faf466'
for row in json.loads(k.read(delta))['files']:
 assert k.sha(delta.parent/row['path'])==row['sha256']
final=D/'knowledge-closure-20260913-live-preflight/final-publication-receipt.json'
assert k.sha(final)=='41be164e0d872ccb70ddf1949cef282585ddd40af18b0ba60e2a552f6618101e'
assert k.sha(R/'00_root_seed/current_root_package.json')==k.ROOT_SHA
F.mkdir(exist_ok=True)
manifest_path=F/'delivery-manifest.json'
if not manifest_path.exists():
 manifest={'manifest_id':'QF-20260913-LIVE-PREFLIGHT-KNOWLEDGE-APPENDIX',
  'task_id':D.name,'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY',
  'immutable_delivery_manifest':True,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
  'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,
  'whole_mission_complete':False,'active_root_sha256':k.ROOT_SHA,
  'scope':'Post-freeze knowledge observer identity correction and separate destination readbacks only',
  'relation':'APPENDIX_TO_PRIMARY_NOT_REPLACEMENT_OR_NEW_MISSION',
  'primary_delivery':k.ref(primary,'PRESERVED_PRIMARY_FROZEN_DELIVERY'),
  'deployed_runtime':[k.ref(observer,'DEPLOYED_RUNTIME_SHA256')],
  'files':[k.ref(B/n,'APPENDIX_EVIDENCE') for n in NAMES]+[k.ref(final,'EXISTING_CONSUMER_FINAL_RECEIPT')],
  'repair_manifest':k.ref(delta,'EXPLICIT_SAME_REQUEST_REPAIR_BINDING'),
  'independent_acceptance_procedure':k.ref(B/'KNOWLEDGE-CLOSEOUT.md','ACCEPTOR_PROCEDURE'),
  'economic_attempts':0,'economic_results':0,'new_scheduler':False,'original_request_mutated':False,
  'current_index_rewritten':False,'google_unattended_verified':False}
 k.put_once(manifest_path,k.encoded(manifest));manifest_path.chmod(0o444)
manifest=json.loads(k.read(manifest_path))
for row in manifest['files']:k.checked_reference(row)
sys.path.insert(0,str(R/'10_scripts'))
import canonical_delivery_registry as registry
with registry.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 rows=registry.read_jsonl(registry.LEDGER)
 changes=registry.discover_new({str(r.get('event_id') or '') for r in rows},rows)
 state=registry.project(registry.read_jsonl(registry.LEDGER),changes)
 registry.atomic_json(registry.STATE,state);registry.atomic_json(registry.REPORT,state)
matches=[r for r in state['deliveries'] if r.get('manifest_path') in (str(manifest_path),str(primary))]
assert len(matches)==2 and all(r.get('canonical_accepted') is False for r in matches)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'manifest':k.ref(manifest_path,'FROZEN_KNOWLEDGE_APPENDIX'),'primary':k.ref(primary,'FROZEN_PRIMARY'),
 'deliveries':matches,'qualified_Hermes_received':False,'formal_acceptance':False,
 'scope':'Existing registry discovery, not qualified actor claim or independent verdict'}
receipt=F/'registry-receipt.json'
k.put_once(receipt,k.encoded(out))
print(json.dumps({'receipt':k.ref(receipt,'REGISTRY_DISCOVERY_ONLY'),'result':out,'manifest_body':manifest}))
'''
result = run(code, 120)
path = save('knowledge-final-closeout/local-freeze-transport.json', result)
stage_files([path])
print(json.dumps(result))
