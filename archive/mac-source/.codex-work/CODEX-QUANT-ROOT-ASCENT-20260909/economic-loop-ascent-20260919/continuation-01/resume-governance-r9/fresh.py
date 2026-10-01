"""Bounded read-only source and authority inventory using the existing guarded SSH."""
import base64
import datetime
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import context

B = Path(__file__).resolve().parent

CODE = r'''
import base64,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';C=D/'economic-loop-ascent-20260919/continuation-01'
names=['research_development_supply.py','research_development_supply_contract.py','research_development_material_reopen.py','research_material_projection.py','research_program_controller.py','research_development_publication.py','research_development_materializer.py','build_research_supply.py','deterministic_hypothesis_dsl.py','observer_candidate_bridge.py','research_proposal_feasibility.py']
paths=[R/'10_scripts'/n for n in names]
paths += [C/'STAGE_RETURN.md',C/'MISSION.received.md',C/'SOP.received.md',C/'r7-acceptance-consumed-readback.json',C/'r8-acceptance-consumed-readback.json',D/'MISSION.md',R/'14_ledgers/research_program_registry.json',R/'14_ledgers/research_development_supply_state.json',R/'14_ledgers/research_program_state.json',R/'00_root_seed/current_root_package.json']
paths += [R/'09_configs/research_programs_v1.json',C/'supply-inputs/template.json']
for name in ['e231e6209f148dfcbe3e1ce7a352ecee9e40274fdd6193fb87ec2f8161fb4745.e67056f5be694b89bb72aa4c916c1e70.json','0ca4cd6b4e5eaf57ac34052cdb35f47dc83ed8ab6ca76915cf026f6158004d94.eac403469208426c939efd5bc3b2784f.json']:
 paths.append(R/'15_hub_acceptance'/name)
for p in (R/'11_packages/research_supply').glob('economic-loop-supply-c01-20260919*/policy.json'):paths.append(p)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'files':{},'source_candidates':[]}
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['job_index']=[{k:j.get(k) for k in ('id','name','enabled','schedule','no_agent','script','status')} for j in jobs]
for p in paths:
 if not p.is_file():out['files'][str(p)]={'status':'MISSING'};continue
 raw=p.read_bytes();assert len(raw)<1500000,str(p)
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
for p in (R/'10_scripts').iterdir():
 if p.is_file() and p.suffix=='.py' and any(s in p.name for s in ['research','governance','allocation','hermes','budget']):out['source_candidates'].append(p.name)
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['task_tail']=[{'commit':seq,'record':json.loads(raw)} for seq,raw in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>4350 AND ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),))]
c.close()
print(json.dumps(out))
'''


def main():
    out = context.run(CODE, 90)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    target = B / 'fresh' / stamp
    target.mkdir(parents=True)
    for name, record in out['files'].items():
        if 'base64' not in record:
            continue
        raw = base64.b64decode(record.pop('base64'), validate=True)
        assert hashlib.sha256(raw).hexdigest() == record['sha256']
        p = target / name.removeprefix('/opt/quant-fabric/')
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open('xb') as stream:
            stream.write(raw)
        record['local_path'] = str(p)
    current_session = Path('/Users/dengmingshan/.codex/sessions/2026/05/20/rollout-2026-05-20T00-09-26-019e40ff-ce83-7791-9a83-5768cfa08586.jsonl')
    last = None
    with current_session.open() as stream:
        for line in stream:
            if '"turn_context"' not in line:
                continue
            item = json.loads(line)
            if item.get('type') == 'turn_context':
                p = item['payload']
                last = {'at': item.get('timestamp'), 'model': p.get('model'), 'effort': p.get('effort',p.get('reasoning_effort')), 'source':str(current_session)}
    out['observed_model'] = last
    raw = (json.dumps(out, ensure_ascii=False, indent=2)+'\n').encode()
    with (target/'inventory.json').open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'inventory':str(target/'inventory.json'),'at':out['at'],'model':last,'head':out['head'],'task_tail_rows':len(out['task_tail']),'candidates':out['source_candidates']},ensure_ascii=False))


if __name__ == '__main__':
    main()
