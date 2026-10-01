"""Reuse the established bounded native reviewer launcher for this narrow delta."""
import importlib.util
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('same_mission_reviewer', here.parent/'acceptance_runner.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.N = here
module.OUT = here/'independent-review'
module.main()
