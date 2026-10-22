"""Read frozen R25 Source identity without importing business code or deploying."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_R25_Source',
    ROOT / 'tools/source_build/owned_v2/rebuild_RUN102_R25.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

if __name__ == '__main__':
    print(json.dumps(b.make_plan(ROOT)['summary'], sort_keys=True))
