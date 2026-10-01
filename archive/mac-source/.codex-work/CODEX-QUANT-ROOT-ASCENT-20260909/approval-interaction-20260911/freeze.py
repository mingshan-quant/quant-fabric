"""Freeze same-Mission supporting repair and original-scope references, not Acceptance."""
import datetime
import hashlib
import json
from pathlib import Path

B = Path(__file__).resolve().parent
D = B.parent
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
names = ['received-contract.txt','source-receipt.json','fresh-p0.json','scanner-repair-receipt.json',
         'scanner-candidate/release-receipt.json','INDEPENDENT_PACKAGE.md','REVIEW_REQUEST.md',
         'repair_scanner.py','launch_review.py','Open_Hub_Hermes.command','outcome.py',
         'test_outcome.py','test_launcher.py','test_native_pty_v2.py','test_native_pty.before.py',
         'verify_bundle.py','builder-test-results.json','preimage/tirith','freeze.py']
scope_paths = ['closure_R2_manifest.json','r3/operating_delivery_manifest.json',
              'research/claim-no-result-20260911/supporting_manifest.json',
              'monitor-daily-20260911/manifest.json','offline-collaboration-20260911/frozen/manifest.json']
manifest = {'mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'artifact_kind':'SUPPORTING_MISSION_EVIDENCE_NOT_NEW_ACCEPTANCE_TARGET',
 'revision':'approval-interaction-20260911', 'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'builder_only':True,'canonical_acceptance':False,'supersedes_claims_not_history':
 ['scanner exit1 proves a dangerous command','process0 proves acceptance finished'],
 'files':[{'path':n,'bytes':(B/n).stat().st_size,'sha256':sha(B/n),
           'role':'RECOVERY_PREIMAGE' if n.startswith('preimage/') else 'BUILDER_SOURCE_OR_PROOF'} for n in names],
 'deployed_runtime':{'path':'/opt/quant-fabric/09_configs/hermes/bin/tirith',
    'sha256':sha(Path('/opt/quant-fabric/09_configs/hermes/bin/tirith')),'role':'NATIVE_SCANNER_BINARY'},
 'unchanged_mature_scopes':[{'path':p,'sha256':sha(D/p)} for p in scope_paths],
 'no_new_economic_execution':True,'native_policy_changed':False,
 'independent_acceptance_package':'INDEPENDENT_PACKAGE.md'}
with (B/'supporting_manifest.json').open('x') as f:
 json.dump(manifest,f,indent=2)
print(json.dumps({'path':str(B/'supporting_manifest.json'),'sha256':sha(B/'supporting_manifest.json')}))
