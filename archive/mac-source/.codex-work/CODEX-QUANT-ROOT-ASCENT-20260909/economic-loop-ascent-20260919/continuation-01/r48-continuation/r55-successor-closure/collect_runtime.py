"""Capture the one R55 result and active runtime without mutation or model use."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from context import run, save, SSH

if '-C' not in SSH:
    SSH.insert(1, '-C')
value = run(r'''
import json,sys,hashlib,datetime
from pathlib import Path
R=Path('/opt/quant-fabric')
sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as S
from research_program_controller import program_runtime
registry=S.load(R/S.REGISTRY)
active=next(x for x in registry['programs'] if x['enabled'])
program=S.load(S.checked(R,active))
selection,evidence=program_runtime(program,R)
policy=S.load(S.checked(R,registry['development_supply']))
request=S.rounds_at(R,policy)[0]['request']
history=S.canonical_request(R,request['task']['task_id'],0)
received=S.received_proposal(R,request,history)
files={}
paths=[active['path'],'14_ledgers/research_program_review_dispositions/'+program['program_id']+'.json']
paths += ['03_evidence/inbox/'+x['stored_as'] for x in history['evidence_index']]
paths += ['10_scripts/deterministic_hypothesis_dsl.py','10_scripts/research_proposal_feasibility.py',
          '10_scripts/fresh_behavior_identity.py']
for name in paths:
 p=R/name;b=p.read_bytes()
 assert len(b)<3000000
 files[name]={'text':b.decode(),'sha256':hashlib.sha256(b).hexdigest()}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'registry':registry,'program':program,'selection':selection,'history':history,
 'received':received,'files':files,
 'context':S.compact_context(program,selection,evidence,[],R)}))
''',120)
save('r48-continuation/r55-successor-closure/runtime-fixture.json', value)
for name, record in value['files'].items():
    if name.startswith('10_scripts/'):
        for folder in ('source', 'candidate'):
            dest = HERE/folder/Path(name).name
            if not dest.exists():
                dest.write_text(record['text'])
print(json.dumps({'at':value['at'],'selection':value['selection'],
 'received':value['received'],'context':value['context']},ensure_ascii=False))
