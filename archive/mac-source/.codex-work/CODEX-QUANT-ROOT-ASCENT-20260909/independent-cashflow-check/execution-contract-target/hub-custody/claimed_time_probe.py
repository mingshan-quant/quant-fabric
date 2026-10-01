"""Confirm replay using the existing task claimed_at field, not invented lease names."""
import ast
from datetime import datetime, timezone
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
tree=ast.parse((OWN/'real_api_probe.py').read_text())
stop=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.Expr) and
          isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='run')
env={'__file__':str(OWN/'real_api_probe.py')}
exec(compile(ast.Module(body=tree.body[:stop],type_ignores=[]),'<own-real-api-definitions>','exec'),env)
s=env['state']('canonical-claimed-at-after-native-run')
claimed=datetime.fromtimestamp(env['F']['RUN']+300,timezone.utc).isoformat()
s['claim'].update(claimed_at=claimed,timestamp=claimed,
    lease_expires_at=datetime.fromtimestamp(env['F']['RUN']+900,timezone.utc).isoformat())
try:
    value=env['env']['invoke'](s,True,native_recompute=env['real_recompute'],outcome_reader=env['real_outcome'])
    result=dict(expected_reject=True,accepted=True,met=False,
        canonical_claimed_at=claimed,native_run_window=value['report']['observed']['run_window_seconds'],
        hub_recomputed=value['hub_recomputed'],conformant=value['report']['conformant'])
except Exception as exc:
    result=dict(expected_reject=True,accepted=False,met=True,error=str(exc))
with (OWN/'RESULTS-claimed-at.json').open('x') as handle:
    json.dump(result,handle,indent=2)
print(json.dumps(result,indent=2))
