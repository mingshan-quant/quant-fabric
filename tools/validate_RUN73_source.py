"""Validate the additive frozen RUN73 public Source layer without deploying it."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
path = ROOT / 'tools/source_build/owned_v2/rebuild_RUN73.py'
spec = importlib.util.spec_from_file_location('_RUN73_Source_only', path)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

if __name__ == '__main__':
    print(json.dumps(builder.make_plan(ROOT)['summary'], sort_keys=True))
