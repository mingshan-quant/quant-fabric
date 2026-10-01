"""Read existing destinations and bind their distinct receipts."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from context import B, REMOTE, run, save, stage_files

M=B.parent
TARGET='knowledge-closure-20260913-paired-readiness'


def raw_save(name,raw):
    p=B/name;p.parent.mkdir(exist_ok=True,parents=True)
    with p.open('xb') as out:out.write(raw)
    return p


def ref(name):
    p=B/name
    return {'path':REMOTE+'/'+name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}


def pull_documents():
    code='D='+repr(REMOTE.rsplit('/',1)[0])+'\nTARGET='+repr(TARGET)+r'''
from pathlib import Path
import json,hashlib
D=Path(D);names=[TARGET+'/index-publication-receipt.json','knowledge/latest_handoff.md']
print(json.dumps({name:{'text':(D/name).read_text(),'sha256':hashlib.sha256((D/name).read_bytes()).hexdigest()} for name in names}))
'''
    data=run(code,40)
    for remote,name in [(TARGET+'/index-publication-receipt.json','hub-publication.json'),('knowledge/latest_handoff.md','machine-summary.md')]:
        row=data[remote];p=raw_save('knowledge-readbacks/'+name,row['text'].encode())
        assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
    print(json.dumps({'files':list(data)}))


def mac():
    p=M/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py'
    assert hashlib.sha256(p.read_bytes()).hexdigest()=='b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485'
    spec=importlib.util.spec_from_file_location('existing_finalizer',p);k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
    sys.path.insert(0,str(M/'knowledge'))
    import mac_handoff_pull as receiver
    import offline_reconcile as reconcile
    state=json.loads((M/'knowledge/runtime/pull-state.json').read_bytes())
    last=json.loads((M/'knowledge/runtime/last-run.json').read_bytes())
    summary=json.loads((M/'knowledge/runtime/return-summary.json').read_bytes());reconcile.validate(summary)
    publication=json.loads((B/'knowledge-readbacks/hub-publication.json').read_bytes())
    result=k.verify_mac(publication,(B/'knowledge-readbacks/machine-summary.md').read_bytes(),receiver.ENTRY.read_bytes(),state,last,reconcile.render(summary))
    result['existing_receiver_path']=str(M/'knowledge/mac_handoff_pull.py')
    result['existing_receiver_sha256']=hashlib.sha256((M/'knowledge/mac_handoff_pull.py').read_bytes()).hexdigest()
    result['existing_receiver_invoked_once_by_Main']=True
    save('knowledge-readbacks/mac-readback.json',result)
    print(json.dumps(result))


def final():
    names={'hub_publication':'knowledge-readbacks/hub-publication.json',
        'mac_readback':'knowledge-readbacks/mac-readback.json',
        'google_summary_receipt':'cloud-delivery/machine-readback-receipt.json',
        'google_summary_content':'knowledge-readbacks/machine-summary.md'}
    files=[B/n for n in names.values()]+[p for p in (B/'cloud-delivery').iterdir() if p.is_file()]+[B/'publish_knowledge.py',B/'finish_publication.py',B/'build_cloud_entry.py']
    stage_files(list(set(files)))
    code='D='+repr(REMOTE.rsplit('/',1)[0])+'\nREFS='+repr({k:ref(v) for k,v in names.items()})+'\nTARGET='+repr(TARGET)+r'''
from pathlib import Path
import importlib.util,hashlib,json,datetime
D=Path(D);p=D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485'
spec=importlib.util.spec_from_file_location('existing_finalizer',p);k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k);k.TARGET=TARGET
result=k.finalize_receipts(D,REFS,datetime.datetime.now(datetime.timezone.utc).isoformat())
p=D/TARGET/'final-publication-receipt.json'
print(json.dumps({'result':result,'receipt':{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}}))
'''
    result=run(code,60);save('knowledge-readbacks/final-publication-result.json',result)
    print(json.dumps(result))


if __name__=='__main__':
    {'pull':pull_documents,'mac':mac,'final':final}[sys.argv[1]]()
