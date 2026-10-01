"""Correct one harness-only failure, preserving the first 27-case output."""
import ast
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
tree=ast.parse((OWN/'probe.py').read_text())
stop=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.Expr) and
          isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='run')
env={'__file__':str(OWN/'probe.py')}
exec(compile(ast.Module(body=tree.body[:stop],type_ignores=[]),'<own-successor-definitions>','exec'),env)
s=env['successor_state']('optional-fields-corrected')
def remove_optional(row):
    att=row['producer_attestation']
    att.pop('node_id');att.pop('artifact_binding')
    att['lineage'].pop('node_id');att['lineage'].pop('evidence_id')
remove_optional(s['sources'][0])
value=env['invoke'](s,True,native_recompute=env['real_recompute'],outcome_reader=env['real_outcome'])
assert value['hub_recomputed'] is True and value['report']['conformant'] is True
# The old fixture writer requires a result artifact_binding merely to update its
# hash. After that writer has finished, test absence with the same real Main API.
remove_optional(s['result'])
direct=env['custody'].recompute_received(s['ev'],s['result'],s['sources'],s['params'],s['claim'],s['root'])
assert direct==value
result=dict(source_optional_fields_absent_through_controller=True,
    result_and_source_optional_fields_absent_through_actual_custody=True,
    exact_replay_equal=True,actual_sealed_API=True,met=2,total=2,
    original_failure='old independent invoke() fixture writer indexed missing result artifact_binding before Main call',
    original_RESULTS_json_preserved=True)
with (OWN/'RESULTS-optional-retest.json').open('x') as handle:json.dump(result,handle,indent=2)
print(json.dumps(result,indent=2))
