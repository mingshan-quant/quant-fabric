"""Append an unadmitted input correction; preserve prior frozen bytes and budget."""
import json
from pathlib import Path
from context import B, REMOTE, run, save, stage_files
from program_activation import encoded, sha

source = B / 'research-input/correction-r1'
old_plan = json.loads((B / 'research-activation-plan.json').read_bytes())
old_program_path = old_plan['program']['path']
program = json.loads((B / 'integrated-package' / old_program_path).read_bytes())
fragment = json.loads((source / 'program.fragment.json').read_bytes())
old_rel = Path(old_program_path).parent
new_rel = old_rel.with_name(old_rel.name + '-r1')
out = B / 'integrated-package-r1'
refs = []

def add(relative, raw):
    target = out / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        assert target.read_bytes() == raw
    else:
        target.write_bytes(raw)
    refs.append({'path': str(relative), 'sha256': sha(raw), 'bytes': len(raw)})

for trial in fragment['trials']:
    old_task_path = Path(trial['task_payload_path'])
    raw = (source / 'package' / old_task_path).read_bytes()
    assert sha(raw) == trial['task_payload_sha256']
    new_path = new_rel / old_task_path.name
    add(new_path, raw)
    trial['task_payload_path'] = str(new_path)

program['trials'] = fragment['trials']
program['engineering_input_correction'] = {
    'supersedes_unadmitted_program': old_plan['program'],
    'reason': 'Complete semantic lineage encoding before admission; no parameter, data or budget change.',
    'old_program_dispatched': False,
    'correction_sha256': sha((source / 'correction.json').read_bytes()),
}
add(new_rel / 'program.json', encoded(program))
plan = dict(old_plan)
plan['program'] = {k: refs[-1][k] for k in ('path', 'sha256')}
plan['frozen_inputs'] = old_plan['frozen_inputs'] + [{k: r[k] for k in ('path', 'sha256')} for r in refs]
save('research-activation-plan-r1.json', plan)
save('research-publication-inventory-r1.json', refs)
staged = stage_files([out / r['path'] for r in refs] + [B / 'research-activation-plan-r1.json',
    B / 'research-publication-inventory-r1.json', B / 'research_registration_r1.py',
    source / 'correction.json', source / 'test-results.json'])
save('research-stage-receipt-r1.json', staged)
code = 'BASE=' + repr(REMOTE) + r'''
import datetime,json,sys
from pathlib import Path
BASE=Path(BASE);sys.path.insert(0,str(BASE))
from program_activation import frozen,encoded,sha,ROOT
rows=json.loads((BASE/'research-publication-inventory-r1.json').read_bytes())
for row in rows:
 p=Path(row['path']);assert p.parent==Path('11_packages/research_programs/economic-loop-btc-turnover-20260919-r1')
 raw=(BASE/'integrated-package-r1'/p).read_bytes();assert sha(raw)==row['sha256']
 frozen(ROOT/p,raw);assert sha((ROOT/p).read_bytes())==row['sha256']
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':rows,'status':'APPEND_ONLY_UNADMITTED_CORRECTION','old_frozen_inputs_preserved':True,'tasks_created':False,'registry_changed':False}
frozen(BASE/'research-input-publication-r1.json',encoded(receipt))
print(json.dumps(receipt))
'''
result = run(code)
save('research-input-publication-receipt-r1.json', result)
print(json.dumps(result))
