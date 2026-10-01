"""Read only, identity-gated collection into this bounded report directory."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
sys.path.insert(0, str(C))
from context import run, save

CODE = r'''
from pathlib import Path
import datetime, hashlib, json, subprocess
R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'files': {}, 'inventory': {}}
names = ['research_development_supply.py', 'research_development_governance.py',
         'research_material_projection.py', 'research_program_controller.py',
         'normal_run_recovered_consumer.py', 'observer_knowledge_projection.py',
         'qf_research_cashflow.py', 'projection_publisher.py']
paths = [R/'10_scripts'/n for n in names]
paths += [D/'knowledge/delivery-checkpoint.json']
for child in ['01','02','03']:
 for dirname in [R/'11_packages/research_supply'/('economic-loop-c01-governed-r9-child-'+child),
                 R/'11_packages/research_programs'/('economic-loop-c01-governed-r9-child-'+child+'-run-01')]:
  if dirname.exists():
   out['inventory'][str(dirname)] = [str(p.relative_to(R)) for p in dirname.rglob('*') if p.is_file() and p.suffix in {'.json','.md'}]
   paths += [p for p in dirname.rglob('state.json')]
   paths += [p for p in dirname.rglob('policy.json')]
paths += [R/'03_evidence/inbox'/n for n in [
 '2026-09-20T05-26-37_local-01_053492f58d9e_freqtrade_min_backtest_local-01_20260920T052632Z.json',
 '2026-09-20T07-46-41_local-01_95ead2bad9bc_freqtrade_min_backtest_local-01_20260920T074640Z.json',
 '2026-09-20T08-07-11_local-01_26b61ad9d071_freqtrade_min_backtest_local-01_20260920T080709Z.json']]
for p in paths:
 if p.is_file():
  b=p.read_bytes(); out['files'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
out['source_search'] = subprocess.run(['grep','-nE','--include=*.py','-r',
 'gross_before_trading_fees|compact_feedback|bounded.*feedback|R48|native_profit_abs|slippage_stress_net', str(R/'10_scripts')], text=True,capture_output=True).stdout
out['knowledge_paths'] = [str(p.relative_to(R)) for p in (D/'knowledge').iterdir() if p.is_file()]
out['daily_paths'] = [str(p.relative_to(R)) for p in (R/'04_reports/operating_daily').glob('*/*') if p.is_file() and p.name in {'current.json','canonical_snapshot.json','report.md'}][-30:]
print(json.dumps(out))
'''

if __name__ == '__main__':
    obj = run(CODE, 120)
    save('r48-continuation/economic-truth/sources-fresh.json', obj)
    print(json.dumps({'at':obj['at'], 'files':{p:{k:v for k,v in f.items() if k != 'text'} for p,f in obj['files'].items()}, 'inventory':obj['inventory'], 'daily_paths':obj['daily_paths']}))
