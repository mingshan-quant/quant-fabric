"""Research-only fail-closed callbacks for an explicitly bound expression run.

A runner must install these inside Freqtrade's strategy_safe_wrapper; merely
importing this module changes nothing. It does not grant authority or trade.
"""
from functools import wraps
import math
import numbers


def _report(on_error, kind, error):
    if on_error is not None:
        try:
            on_error(kind, type(error).__name__)
        except Exception:
            pass  # An evidence-sink failure must never become an allow decision.


def fail_closed_confirmation(callback, *, on_error=None):
    if not callable(callback) or (on_error is not None and not callable(on_error)):
        raise ValueError('expression_confirmation_guard_arguments')
    @wraps(callback)
    def guarded(*args, **kwargs):
        try:
            side = kwargs.get('side', args[7] if len(args) > 7 else None)
            if side not in ('long', 'short'):
                return False
            return callback(*args, **kwargs) is True
        except Exception as error:
            _report(on_error, 'confirm', error)
            return False
    return guarded


def fail_closed_stake(callback, *, on_error=None):
    if not callable(callback) or (on_error is not None and not callable(on_error)):
        raise ValueError('expression_stake_guard_arguments')
    @wraps(callback)
    def guarded(*args, **kwargs):
        try:
            value=callback(*args, **kwargs)
            if isinstance(value,bool) or not isinstance(value,numbers.Real) or not math.isfinite(value) or value < 0:
                return 0.0
            return value
        except Exception as error:
            _report(on_error, 'stake', error)
            return 0.0
    return guarded
