"""Environment layout adapter for synthetic tests, not a production override."""
import hashlib
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'runner-fresh-process-r36'))
import test_side_effect36 as boundary

boundary.CAPTURE = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
    'g1g2-ascent-20260926/r71-integration/native-capture-r4/native_run.py')
boundary.REGISTRY = Path('/opt/quant-fabric/10_scripts/canonical_delivery_registry.py')
for path, pin in ((boundary.CAPTURE, '7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'),
                  (boundary.REGISTRY, 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff')):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != pin:
        raise ValueError('actual_original_test_dependency_drift')
    print('ENVIRONMENT_LAYOUT_ONLY', path, digest, flush=True)
import test_inline36 as inline

result = unittest.TextTestRunner(verbosity=2).run(unittest.TestLoader().loadTestsFromModule(inline))
sys.exit(not result.wasSuccessful())
