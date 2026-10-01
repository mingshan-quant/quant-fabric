"""One frozen technical successor via existing native publication and updater."""
import io
import json
import sys
import unittest
from context import B, REMOTE, run, save, stage_files

P = B/'publication118-final'
assert json.loads((P/'packaged-preflight-tests.json').read_bytes())['pass'] is True
sys.path.insert(0, str(P))
import test_publication118
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromModule(test_publication118))
receipt = save('publication118-final/publication-tests.json', {
    'tests': result.testsRun, 'pass': result.wasSuccessful(), 'output': stream.getvalue(),
    'real_updater_methods': True, 'production_effects': False})
assert result.wasSuccessful(), stream.getvalue()
files = [P/'publish_worker_v118.py', P/'test_publication118.py', P/'build-receipt.json',
         P/'packaged-preflight-tests.json', receipt, B/'publish118.py', B/'build_worker118_final.py',
         B/'test_worker118_final.py']
files += [p for p in (P/'worker-v118').iterdir() if p.is_file()]
save('publication118-final/staging-receipt.json', stage_files(files))
CODE = 'BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);P=B/'publication118-final'
sys.path.insert(0,str(P));import publish_worker_v118 as pub
assert hashlib.sha256((R/'06_services/cloud-hub-api/main.py').read_bytes()).hexdigest()=='33952aa0463871b77777109a8055c32a35f264c60113b5743dc038848665cf10'
stage=P/'worker-v118';state=P/'live-publication'
expected='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
gate=pub.native_gate(R)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'gate':gate,'new_economic_attempts':0,'independent_acceptance':False}
if not gate.get('dispatch_eligible'):
 out['status']='PUBLICATION_NOT_ATTEMPTED_GATE_BLOCKED'
else:
 out['dry_run']=pub.operate(R,stage,state,expected,'dry-run')
 out['publication']=pub.operate(R,stage,state,expected,'publish')
 out['status']='PUBLISHED_WAITING_NATIVE_WORKER_UPDATE'
print(json.dumps(out))
'''
out = run(CODE, 120)
p = save('publication118-final/live-publication-transport.json', out)
stage_files([p])
print(json.dumps(out))
