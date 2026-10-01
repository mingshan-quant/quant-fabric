"""Candidate in memory only: existing read-only collect/render, no publication."""
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import publish_knowledge as p


def main():
    raw = p.k.read(HERE / "candidate/observer_knowledge_projection.py")
    candidate_sha = p.k.sha(raw)
    code = "SOURCE=" + repr(raw.decode()) + "\nCANDIDATE_SHA=" + repr(candidate_sha) + "\nD=" + repr(p.PARENT) + "\nTARGET=" + repr(p.TARGET) + r'''
from pathlib import Path
import datetime,hashlib,importlib.util,json,signal,sys,types
D=Path(D);R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
paths=[R/'10_scripts/observer_knowledge_projection.py',D/'knowledge/delivery-checkpoint.json',D/'knowledge/latest_handoff.md',D/'knowledge/publication.json',D/TARGET/'request.json',R/'09_configs/research_programs_v1.json',R/'11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w116/program.json']
def ids():return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
out['before']=ids()
assert out['before'][str(paths[0])]=='7517449a9d7ff94fc2888600bb69cc519fe38a796a168953fda1797861aa2825'
assert hashlib.sha256(SOURCE.encode()).hexdigest()==CANDIDATE_SHA
sys.path.insert(0,str(R/'10_scripts'))
m=types.ModuleType('isolated_candidate_observer')
exec(compile(SOURCE,'<candidate-observer-memory-only>','exec'),m.__dict__)
def deadline(*_):raise TimeoutError('BOUNDED_READONLY_PROBE')
signal.signal(signal.SIGALRM,deadline);signal.alarm(10)
try:
 result=m.run(R,D/'knowledge',apply=False)
 _,manifest,_,_=m.current_publication(D/'knowledge')
 rendered=m.render(result['projection'],manifest['revision']+1)
 fpath=D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py'
 assert hashlib.sha256(fpath.read_bytes()).hexdigest()=='b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485'
 spec=importlib.util.spec_from_file_location('existing_readonly_finalizer',fpath)
 k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
 section=k.owned_section(rendered)
 index=json.loads((D/'knowledge/delivery-checkpoint.json').read_bytes())
 counts=[{'role':e['role'],'path':e['path'],'sha256':e['sha256'],'path_count':section.count(e['path'].encode()),'hash_count':section.count(e['sha256'].encode())} for e in index['entries'] if e['role'] in ('source_record','coordination','google_upload')]
 out.update(status=result['status'],candidate_sha256=CANDIDATE_SHA,
  selector={k:v for k,v in result['projection']['payload'].items() if k!='runtime_facts'},
  proposed_document={'sha256':hashlib.sha256(rendered).hexdigest(),'bytes':len(rendered),'text':rendered.decode()},
  owned_section_sha256=hashlib.sha256(section).hexdigest(),owned_role_checks=counts,
  finalizer_owned_reference_predicate_pass=len(counts)==3 and all(e['path_count']==e['hash_count']==1 for e in counts))
except Exception as exc:
 out.update(status='READONLY_CANDIDATE_FAILED',error_type=type(exc).__name__,error=str(exc))
finally:
 signal.alarm(0)
out['after']=ids();out['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
out['Hub_writes']=0;out['apply_invocations']=0;out['index_rewrites']=0;out['published']=False;out['economic_execution']=False
print(json.dumps(out))
'''
    result = p.transport().run(code, 35)
    name = "live-readonly-" + p.k.sha(p.k.encode(result)) + ".json"
    path = HERE / name
    p.k.immutable(path, p.k.encode(result))
    print(json.dumps({key:value for key,value in dict(result, receipt=str(path)).items()
                      if key not in ('proposed_document','before','after')}))


if __name__ == "__main__":
    main()
