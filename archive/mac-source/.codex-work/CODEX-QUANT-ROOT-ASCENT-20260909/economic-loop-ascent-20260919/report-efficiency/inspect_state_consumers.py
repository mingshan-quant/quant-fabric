"""Inventory direct state and controller readers in installed script surfaces."""
import json
import sys
from capture import context, save

CODE = r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'roots':['10_scripts','09_configs/hermes/scripts'],'source_matches':[],'scanned_files':0}
for relative in out['roots']:
 for p in sorted((R/relative).iterdir()):
  if not p.is_file() or p.suffix not in {'.py','.sh'}:continue
  if p.stat().st_size>2*1024*1024:continue
  b=p.read_bytes();out['scanned_files']+=1
  text=b.decode(errors='replace')
  matches=[{'line':i,'text':line} for i,line in enumerate(text.splitlines(),1)
    if any(term in line for term in TERMS)]
  if matches:out['source_matches'].append({'path':str(p.relative_to(R)),
    'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'matches':matches})
print(json.dumps(out))
'''

if __name__ == '__main__':
    terms = sys.argv[2:] or ['research_program_state', 'research_program_controller']
    result = context.run('TERMS=' + repr(terms) + '\n' + CODE, 90)
    save(sys.argv[1] if len(sys.argv) > 1 else 'state-consumer-inventory.json', result)
    print(json.dumps(result, indent=2))
