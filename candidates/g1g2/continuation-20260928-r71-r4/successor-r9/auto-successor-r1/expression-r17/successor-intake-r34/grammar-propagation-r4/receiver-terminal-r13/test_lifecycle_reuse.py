"""Reuse unchanged lifecycle scenarios against R13, isolated temp files only."""
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

old = load('_retained_r12_tests', HERE.parent/'receiver-terminal-r12/test_retire_epoch_r12.py')
new = load('_current_r13_lifecycle', HERE/'retire_epoch_r13.py')
old.r = new
old.SOURCE = HERE/'retire_epoch_r13.py'

def load_tests(loader, suite, pattern):
    # These three old identity fixtures explicitly describe the superseded R12
    # resource; current R13 identity has its own tests and independent review.
    excluded = {'test_actual_driver_resource_and_unit_integration_countercase',
        'test_scoped_acceptance_is_required_not_r11_observation',
        'test_exact_native_63_plus_qualified_64_and_scoped_runtime_65'}
    return unittest.TestSuite(old.Lifecycle(name)
        for name in loader.getTestCaseNames(old.Lifecycle) if name not in excluded)


if __name__ == '__main__':
    unittest.main()
