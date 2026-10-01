"""Same-Mission successor, reusing guarded and immutable transfer helpers."""
import importlib.util
from pathlib import Path

B=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('guarded_transport',B.parent/'research-operating-20260913/context.py')
prior=importlib.util.module_from_spec(spec);spec.loader.exec_module(prior)
prior.B=B
prior.REMOTE='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/live-preflight-20260913'
REMOTE=prior.REMOTE
run,save,stage_files,SSH,PY=prior.run,prior.save,prior.stage_files,prior.SSH,prior.PY
