"""Original dynamic subset checks with build-produced facts in this child only.

The new private index must bind the migrated subset Source and its fixed whole
manifest pin. A task cannot point this consumer at a manifest of its choosing.
"""
from pathlib import Path
import types
import qf_ft9_source_subset_r5 as subset


def root(module):
    subset.need(type(module) is types.ModuleType and
                module.__name__ == 'freqtrade.optimize.backtesting', 'actual_loaded_module')
    return Path(module.__file__).parent.parent


def verify(module):
    return subset.loaded_subset(root(module))


def verify_start(module, original):
    # During the child-local capture, Backtesting.start is deliberately our
    # Source-owned wrapper. Check the previously qualified original body with
    # identical defaults/globals/builtins. Full dispatch checks run again only
    # after our wrapper has been restored, before any capsule can be emitted.
    sources = subset.read_sources(root(module))
    owner = types.SimpleNamespace(start=original)
    return subset.function(sources['optimize/backtesting.py'],
                           ['Backtesting', 'start'], owner, module)
