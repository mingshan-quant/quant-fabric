"""Offline quote/boundary adapter around the unchanged fixed actual guard.

No provider install/entry, no second counter/ledger. Tests exercise reserve only;
the durable callback is the original Adapter.outbound/CAS interface. All actual
installation remains HELD, even a synthetic arithmetic packet is not permission.
"""
from datetime import datetime, timezone
import hashlib
import importlib.util
from pathlib import Path
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit
from cost_preparation import need, verify_packet, instant, encoded, object_from

WRAPPER_SHA = '952ae70615e4021923846d95048a981fa2ef81308c69bab121e4f1b37e3d6903'

def make_offline_guard(source, directory, packet, intent, tariff_raw, authorize, *, material, clock=None):
    # Keep the preparation snapshot independent of mutable caller dictionaries.
    packet, intent = object_from(encoded(packet)), object_from(encoded(intent))
    need(type(material) is bytes and type(tariff_raw) is bytes, 'original_bytes_required')
    source = Path(source).resolve(strict=True)
    need(hashlib.sha256(source.read_bytes()).hexdigest() == WRAPPER_SHA, 'actual_wrapper_source_pin')
    spec = importlib.util.spec_from_file_location('_quote_pinned_actual_budget_guard', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    now = clock or (lambda: datetime.now(timezone.utc))
    marker = 'GOVERNANCE_REQUEST_SHA256:' + intent['material_identity']['sha256']

    class QuoteGuard(module.BudgetGuard):
        def __init__(self):
            super().__init__(directory, marker, maximum=1)
            self.quote_lock = threading.Lock()
        def reserve(self, request):
            with self.quote_lock:
                body = request.read()
                verify_packet(packet, body, intent, tariff_raw, now(), material)
                route = urlsplit(intent['request_endpoint'])
                need(request.method == 'POST' and str(request.url) == intent['request_endpoint'],
                     'final_route_drift')
                need(packet['status'] == 'SYNTHETIC_QUOTE_NOT_VALID_FOR_PROVIDER',
                     'FINANCIAL_HELD_NO_REAL_BILLABLE_TOKEN_BOUND')
                # Actual wrapper checks route/model/body/output and consumes its
                # count before the original durable CAS callback. No refund.
                # A frozen reserve-only view prevents a second read changing the
                # exact bytes checked above. This never enters a live transport.
                frozen = SimpleNamespace(method='POST', url=SimpleNamespace(
                    scheme=route.scheme, host=route.hostname, path=route.path), read=lambda: body)
                super().reserve(frozen)
                quote = packet['synthetic_arithmetic']['rounded_cny']
                authorize('deepseek', 'deepseek-flash', 'CNY', quote)
                # Expiry while waiting for CAS is a spent-but-no-send failure.
                need(now() < instant(packet['expires_at']), 'deadline_after_durable_reservation')
                return {'scope': 'SYNTHETIC_RESERVATION_TEST_ONLY', 'quoted_cny': quote,
                        'actual_cost': None, 'actual_cost_status': 'UNKNOWN',
                        'wrapper_logged_2_07': 'HISTORICAL_CONSTANT_NOT_USED_AS_QUOTE',
                        'provider_permission': False}
        def install(self):
            # Do not install live transport/socket hooks or create a new entry.
            raise ValueError('cost_preparation:FINANCIAL_HELD_OFFLINE_ONLY_NO_PROVIDER_INSTALL')
    return QuoteGuard()
