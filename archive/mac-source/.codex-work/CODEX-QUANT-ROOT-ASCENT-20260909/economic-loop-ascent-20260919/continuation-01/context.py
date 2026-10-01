"""Continuation scope using the original identity-gated transport."""
import importlib.util
from pathlib import Path
B = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('prior_guarded', B.parent.parent/'research-operating-20260913/context.py')
p = importlib.util.module_from_spec(s)
s.loader.exec_module(p)
p.B = B
p.REMOTE = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01'
REMOTE = p.REMOTE
run, save, stage_files, SSH, PY = p.run, p.save, p.stage_files, p.SSH, p.PY
