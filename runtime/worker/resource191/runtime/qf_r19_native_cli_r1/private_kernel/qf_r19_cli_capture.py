"""Run the real Freqtrade CLI; retain its complete in-memory native results.

Only the child-local Backtesting.start binding is wrapped, once, then restored.
The native start body, native funding/fees/orders and original result projection
are unchanged. This module neither authenticates its caller nor launches a Job.
The production entry must construct its Source-qualified gate itself.
"""
import os
from pathlib import Path
import runpy
import sys
import types

import qf_r19_cli_contract as contract


def write_event_allowed(event, args):
    """Fail closed for Python-level writes/spawn/network in the isolated child.

    This is an engineering guard, not an OS filesystem or network sandbox.
    The fixed Source/dependencies and original physical pre/post reconciliation
    are still required; native extension side effects are not magically covered.
    """
    if event == 'open':
        _, mode, flags = args
        if not(type(flags) is int and (mode is None or type(mode) is str)):
            return False
        write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        return not ((type(mode) is str and any(c in mode for c in 'wax+'))
                    or (type(flags) is int and flags & write_flags))
    if event == 'os.mkdir':
        # Native CLI may request exist_ok creation of a parent-created path.
        # Resolve/shape is checked by the parent Source-bound layout gate.
        path = Path(args[0])
        return path.is_dir() and not path.is_symlink()
    return event not in {
        'os.remove', 'os.rename', 'os.rmdir', 'os.link', 'os.symlink', 'os.truncate',
        'os.chmod', 'os.chown', 'os.utime', 'os.startfile', 'os.system', 'os.exec',
        'os.spawn', 'subprocess.Popen', 'socket.connect', 'socket.bind',
        'socket.getaddrinfo', 'ctypes.dlopen', 'winreg.CreateKey', 'winreg.SetValue',
        'winreg.DeleteKey', 'winreg.DeleteValue',
    }


def audit(event, args):
    contract.need(write_event_allowed(event, args), 'UNDECLARED_CHILD_EFFECT')


def _capture_checked_cli(params, config_path, *, module, check_source, project_results):
    """Internal computation primitive. Arguments are not admission authority.

    The adopted child Source, not a task, supplies module/check/project. Tests
    exercise this primitive with synthetic modules; that never signs real data.
    """
    contract.need(type(module) is types.ModuleType, 'NATIVE_MODULE')
    klass = vars(module).get('Backtesting')
    contract.need(type(klass) is type, 'NATIVE_CLASS')
    original = vars(klass).get('start')
    contract.need(type(original) is types.FunctionType and original.__globals__ is vars(module),
                  'NATIVE_START_BINDING')
    check_source(module, original)
    result = []
    attempted = False

    def capture(instance):
        nonlocal attempted
        contract.need(type(instance) is klass and not attempted, 'ONE_ACTUAL_BACKTEST')
        attempted = True  # A failed/partial attempt cannot be retried in one CLI.
        cfg = instance.config
        contract.need(cfg.get('export') == 'none' and cfg.get('backtest_cache') == 'none'
                      and cfg.get('strategy') == params['strategy_class']
                      and cfg.get('timeframe') == params['timeframe']
                      and cfg.get('timerange') == params['timerange']
                      and cfg.get('exchange', {}).get('pair_whitelist') == params['pairs'],
                      'NATIVE_EFFECT_OR_DIMENSIONS_CHANGED')
        contract.need(all(type(cfg.get(key)) in (int,float) and cfg[key] == params[source]
                          for key,source in (('fee','fee'),('stake_amount','stake_amount'),
                              ('max_open_trades','max_open_trades'),('dry_run_wallet','initial_balance'))),
                      'NATIVE_COST_OR_SIZE_CHANGED')
        original(instance)
        contract.need(vars(klass).get('start') is capture, 'CAPTURE_BINDING_CHANGED')
        check_source(module, original)
        contract.need(cfg.get('export') == 'none' and cfg.get('backtest_cache') == 'none',
                      'NATIVE_EFFECT_MODE_CHANGED')
        # Original raw_results validates full trade count and exact supported
        # scalar projection. It does not truncate or default unknown values.
        stats, metadata = project_results(instance.results, params['strategy_class'])
        contract.need(type(stats) is bytes and type(metadata) is bytes, 'COMPLETE_BYTE_PAYLOADS')
        result.append((stats, metadata))

    old_argv = sys.argv
    first = None
    klass.start = capture
    try:
        sys.argv = ['freqtrade', *contract.cli_arguments(params, config_path)]
        try:
            runpy.run_module('freqtrade', run_name='__main__')
        except SystemExit as error:
            contract.need(error.code is None or type(error.code) is int and error.code == 0,
                          'NATIVE_CLI_NONZERO_EXIT')
        contract.need(len(result) == 1, 'ONE_COMPLETE_NATIVE_RESULT_REQUIRED')
        return result[0]
    except BaseException as error:
        first = error
        raise
    finally:
        sys.argv = old_argv
        if vars(klass).get('start') is capture:
            klass.start = original
        elif first is None:
            raise ValueError('r19_native_cli:CAPTURE_BINDING_CHANGED')


def capture(params, config_path):
    # No task or caller can inject a replacement verification callback here.
    # This gate is a fixed release leaf. A missing/old compiler manifest refuses.
    import qf_r19_cli_loaded_manifest as gate
    from qf_ft9_capture_r5 import raw_results
    from freqtrade.optimize import backtesting
    gate.verify(backtesting)
    sys.addaudithook(audit)
    return _capture_checked_cli(params, config_path, module=backtesting,
        check_source=gate.verify_start, project_results=raw_results)
