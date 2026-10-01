"""Publish a frozen overlay using the retained native CAS and update path."""
import hashlib,importlib.util,io,json,sys,unittest
from context import B,REMOTE,run,save,stage_files

P=B/'publication117'
sys.path.insert(0,str(P))
import test_publication117

def main():
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test_publication117))
    receipt=save('publication117/test-receipt.json',{'tests':result.testsRun,'pass':result.wasSuccessful(),
        'output':stream.getvalue(),'production_effects':False})
    assert result.wasSuccessful(),stream.getvalue()
    files=[P/'publish_worker_v117.py',P/'test_publication117.py',P/'build-receipt.json',receipt,B/'build_worker117.py',B/'publish117.py']
    files+=list((P/'worker-v117').glob('*.zip'))+list((P/'worker-v117').glob('*manifest.json'))+[P/'worker-v117/CAS_RECEIPT.json']
    save('publication117/staging-receipt.json',stage_files(files))
    code='BASE='+repr(REMOTE)+r'''
from pathlib import Path
import datetime,hashlib,json,sys
R=Path('/opt/quant-fabric');B=Path(BASE)
sys.path.insert(0,str(B/'publication117'))
import publish_worker_v117 as pub
expected='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
stage=B/'publication117/worker-v117';state=B/'publication117/live-publication'
gate=pub.native_gate(R)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'gate':gate,
     'new_economic_attempts':0,'independent_acceptance':False}
if not gate.get('dispatch_eligible'):
 out['status']='PUBLICATION_NOT_ATTEMPTED_GATE_BLOCKED'
else:
 out['dry_run']=pub.operate(R,stage,state,expected,'dry-run')
 out['publication']=pub.operate(R,stage,state,expected,'publish')
 out['status']='PUBLISHED_WAITING_NATIVE_WORKER_UPDATE'
print(json.dumps(out))
'''
    result=run(code,120)
    path=save('publication117/live-publication-transport.json',result)
    stage_files([path]);print(json.dumps(result))

if __name__=='__main__':main()
