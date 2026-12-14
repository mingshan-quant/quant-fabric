"""Collect tools/validation_health/test_counts.py, which no test run picked up (#1220 first screen).

The ten cases live beside the counters they test and import them by bare name.
The two native cases read the block writer from the checkout; give them this one
when it has that writer and the caller set no other.
"""
import importlib.util
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_ROOT = next(p for p in _HERE.parents if (p / "tools" / "validation_health" / "test_counts.py").is_file())
_DIR = _ROOT / "tools" / "validation_health"
if (_ROOT / "tools" / "run_research_block.py").is_file():
    os.environ.setdefault("QF_COUNTER_SOURCE_ROOT", str(_ROOT))
if str(_DIR) not in sys.path:
    sys.path.insert(0, str(_DIR))
_spec = importlib.util.spec_from_file_location("validation_health_test_counts", _DIR / "test_counts.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

Operations = _mod.Operations
FeedbackAndCoverage = _mod.FeedbackAndCoverage
Native = _mod.Native
