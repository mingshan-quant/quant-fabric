"""Read-only, bounded raw-reference capture for this continuation's handoff."""
import datetime
import json
from context import REMOTE, run, save

stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
value = run('BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json,sqlite3,sys,time
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
import research_program_controller as c
def ref(p):
    raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'floor':3991,
     'registry':ref(R/'09_configs/research_programs_v1.json'),'rounds':[],
     'canonical_rows':{},'evidence':[],'integrity_gaps':[],'programs':[],'economic_acceptance':False}
registry=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
for entry in registry['programs']:
    if 'economic-loop-supply-c01-' not in entry['path']:continue
    p=c.resolve(entry['path']);program=c.load(p)
    selection,evidence=c.program_runtime(program,R)
    out['programs'].append({'reference':ref(p),'enabled':entry.get('enabled'),
      'program':program,'selection':selection,'economic_evidence':evidence})
base_paths={R/'11_packages/research_supply'/name/'requests' for name in (
    'economic-loop-supply-c01-20260919','economic-loop-supply-c01-20260919-repair1')}
current=registry.get('development_supply',{}).get('path','')
if current:
    p=c.resolve(current)
    assert p.is_relative_to(R/'11_packages/research_supply')
    base_paths.add(p.parent/'requests')
for base in sorted(base_paths):
  if base.exists():
    for p in sorted(base.glob('*/request.json')):
        row={'request_reference':ref(p),'request':json.loads(p.read_bytes())}
        for name in ('decision.json','publication.json','allocation.json','prepublication-validation.json'):
            x=p.parent/name
            if x.exists():row[name]={'reference':ref(x),'value':json.loads(x.read_bytes())}
        out['rounds'].append(row)
con=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
until=time.monotonic()+20;con.set_progress_handler(lambda:int(time.monotonic()>until),10000)
con.execute('BEGIN')
out['head']=con.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
for name in ('tasks','results','evidence_index'):
    rows=[]
    for seq,ordinal,raw in con.execute('SELECT commit_seq,ordinal,payload_json FROM outbox WHERE commit_seq>=? AND ledger_path=? ORDER BY commit_seq,ordinal',(3991,str(R/'14_ledgers'/f'{name}.jsonl'))):
        row=json.loads(raw)
        if not str(row.get('task_id','')).startswith(('economic-loop-supply-c01-','worker-self-update-local-01-001-1','durable-autonomy-')):continue
        rows.append({'commit_seq':seq,'ordinal':ordinal,'payload':row})
        if name=='evidence_index':
            filename=row.get('stored_as','');assert Path(filename).name==filename
            p=R/'03_evidence/inbox'/filename;r=ref(p)
            if r['sha256']!=row['content_sha256']:
                out['integrity_gaps'].append({'commit_seq':seq,'task_id':row['task_id'],
                    'declared_sha256':row['content_sha256'],'observed':r,
                    'status':'CONTENT_DOES_NOT_MATCH_HISTORICAL_INDEX; NOT_VERIFIED'})
                continue
            out['evidence'].append({'reference':r,'value':json.loads(p.read_bytes())})
    out['canonical_rows'][name]=rows
con.close()
out['supply']=json.loads((R/'14_ledgers/research_development_supply_state.json').read_bytes())
print(json.dumps(out))
''',60)
name='chain-evidence/'+stamp+'.json'
save(name,value)
print(json.dumps({'saved':name,'at':value['at'],'head':value['head'],
 'supply':value['supply'],'rounds':len(value['rounds']),'integrity_gaps':value['integrity_gaps'],
 'programs':[{k:p[k] for k in ('reference','enabled','selection','economic_evidence')} for p in value['programs']],
 'tasks':[{k:r['payload'].get(k) for k in ('task_id','status','timestamp','summary')} for r in value['canonical_rows']['results']]},ensure_ascii=False))
