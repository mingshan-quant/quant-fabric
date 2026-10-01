"""Identity-gated public report/code reads; no runtime or shared-index writes."""
import json
import sys
from pathlib import Path
H = Path(__file__).resolve().parent
C = H.parents[2]
sys.path.insert(0, str(C))
from context import run, save

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');P=R/'04_reports/knowledge_publication_20260916'
paths=[R/'11_packages/research_supply/economic-loop-c01-governed-r9-child-03/policy.json',
 P/'qf-research-recovery-20260915.md',P/'qf-publication-manifest-20260915.json',
 P/'publication-state.json',P/'publication-last-verified.json',
 R/'10_scripts/research_material_projection.py']
matches=[]
for p in (R/'10_scripts').glob('*.py'):
 if p.stat().st_size>200000:continue
 text=p.read_text(errors='replace')
 if 'publication-writer.lock' in text or 'qf-research-recovery-20260915.md' in text or 'publication-last-verified' in text:
  paths.append(p);matches.append(str(p))
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'publisher_matches':matches}
for p in paths:
 if p.is_file():
  raw=p.read_bytes();out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
print(json.dumps(out))
'''
if __name__ == '__main__':
    value = run(CODE, 90)
    save(str(H.relative_to(C))+'/fresh-integration-context.json', value)
    print(json.dumps({'at':value['at'],'paths':list(value['files']),'publisher_matches':value['publisher_matches']}))
