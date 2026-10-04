"""Source-pinned bridge to the actual BudgetGuard; no SDK initializer/dispatch.

A qualified executor installs this in its single process before Hermes init.
Original guard reservations are never a bill or an authorization decision.
"""
import hashlib
import importlib.util
import json
from decimal import Decimal
from pathlib import Path

WRAPPER_SHA = '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'


def make_guard(source, directory, marker, limits, authorize):
    if not (limits['provider']=='deepseek' and limits['model']=='deepseek-flash'
            and limits['currency']=='CNY' and type(limits['maximum_calls']) is int
            and limits['maximum_calls']==1
            and type(limits['output_tokens']) is int
            and 1 <= limits['output_tokens'] <=8192
            and Decimal(limits['maximum_cost']) >= Decimal('2.07')):
        raise ValueError('guard_bridge:incompatible_actual_wrapper_caps')
    source=Path(source)
    if hashlib.sha256(source.read_bytes()).hexdigest()!=WRAPPER_SHA:
        raise ValueError('guard_bridge:wrapper_source_pin')
    spec=importlib.util.spec_from_file_location('_original_outbound_budget',source)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

    class GovernedGuard(module.BudgetGuard):
        def reserve(self, request):
            value=json.loads(request.read())
            tokens=value.get('max_tokens',value.get('max_completion_tokens'))
            if type(tokens) is not int or not 1<=tokens<=limits['output_tokens']:
                raise ValueError('guard_bridge:resource_output_ceiling')
            super().reserve(request)  # Actual final body/route/model; conservative local count.
            # Existing kernel CAS must commit before HTTPX may send. A rejected
            # CAS leaves the guard spent and no send; never reset or refund it.
            authorize('deepseek','deepseek-flash','CNY','2.07')
    return GovernedGuard(directory,marker,maximum=1)
