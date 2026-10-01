"""Fresh identity-gated code hash checks only; never reads live result/state bodies."""
import hashlib
import json
from capture import BASE, context, save

paths = [
    '10_scripts/research_program_controller.py', '10_scripts/paired_program_runtime.py',
    '10_scripts/observer_knowledge_projection.py', '10_scripts/mission_live_facts.py',
    '10_scripts/reporting_snapshot.py', '10_scripts/operating_report.py',
    '10_scripts/evolution_sentinel.py', '10_scripts/results_watchdog.py',
    '10_scripts/self_operating_watchdog.py', '10_scripts/qf_knowledge_publication/contract.py',
]
result = context.run('PATHS=' + repr(paths) + r'''
import datetime, hashlib, json
from pathlib import Path
root = Path('/opt/quant-fabric')
files = {}
for rel in PATHS:
    raw = (root / rel).read_bytes()
    files[rel] = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
print(json.dumps({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'guarded_readonly': True, 'files': files,
                  'program_state_bytes_stat_only': (root/'14_ledgers/research_program_state.json').stat().st_size}))
''', 60)
result['drift'] = [rel for rel, meta in result['files'].items()
    if hashlib.sha256((BASE/'preimage'/rel).read_bytes()).hexdigest() != meta['sha256']]
save('controller-recheck.json', result)
print(json.dumps(result, indent=2))
