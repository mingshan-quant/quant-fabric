"""Invoke the existing observer's verified default read-only CLI once."""
import json
import sys

sys.dont_write_bytecode = True
import publish_knowledge as p


def main():
    code = "D=" + repr(p.PARENT) + "\nTARGET=" + repr(p.TARGET) + r'''
from pathlib import Path
import datetime,hashlib,json,subprocess,sys
D=Path(D);R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
paths=[D/'knowledge/delivery-checkpoint.json',D/'knowledge/latest_handoff.md',D/'knowledge/publication.json',D/TARGET/'request.json']
def ids():return {str(p):{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in paths}
observer=R/'10_scripts/observer_knowledge_projection.py'
assert hashlib.sha256(observer.read_bytes()).hexdigest()=='7517449a9d7ff94fc2888600bb69cc519fe38a796a168953fda1797861aa2825'
source=R/'10_scripts/mission_live_facts.py'
assert source.resolve()==source and source.is_file() and source.stat().st_size<=262144
raw=source.read_bytes();out['dependency']={'path':str(source),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
out['before']=ids()
argv=[sys.executable,'-B',str(observer)]
proc=subprocess.run(argv,capture_output=True,text=True,timeout=12)
assert len(proc.stdout.encode())+len(proc.stderr.encode())<=262144
out['observer']={'argv':argv,'exit_code':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr,'apply':False}
out['after']=ids();out['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
out['Hub_writes']=0;out['credential_reads']=0;out['apply_invocations']=0
print(json.dumps(out))
'''
    result = p.transport().run(code, 35)
    name = "projection-native-readonly-" + p.k.sha(p.k.encode(result)) + ".json"
    dest = p.save(name, result)
    print(json.dumps({"receipt": str(dest), "at": result["at"], "observer": result["observer"],
                      "before": result["before"], "after": result["after"],
                      "dependency": {k:v for k,v in result["dependency"].items() if k != "text"}}))


if __name__ == "__main__":
    main()
