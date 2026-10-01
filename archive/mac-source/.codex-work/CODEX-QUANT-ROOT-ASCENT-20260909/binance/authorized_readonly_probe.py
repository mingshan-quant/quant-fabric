"""One-shot, main-coordinated USD-M time and accountConfig reads. Never CLI bulk preflight."""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import logging
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlsplit
import urllib.request

from guarded_clock_probe import clock_bounds
from read_only_audit import verify_identity

ROOT = Path('/opt/quant-fabric')
HOST = 'https://fapi.binance.com'
TIME_PATH = '/fapi/v1/time'
ACCOUNT_PATH = '/fapi/v1/accountConfig'
PRODUCER = 'root_ascent_20260909_authorized_readonly_once'
GUARD_SHA = '003647623763590c3728090e905bd51f1b54a2463923e47bdab19d8d5a0ad497'
LOADER_SHA = '7355e8801d1661ac3e9cc29e2741827458e8e9bf05662509c8b4ae64f6695da8'


def load_module(name, path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('reviewed source identity changed')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def safe_headers(headers):
    result = {}
    for key, value in headers.items():
        key, value = key.lower(), str(value)
        if re.fullmatch(r'x-mbx-(used-weight|order-count)(-\d+[smhd])?', key) and value.isdigit():
            result[key] = value
        elif key == 'retry-after' and value.isdigit():
            result[key] = value
        elif key in ('date', 'content-type') and len(value) < 100 and '\n' not in value:
            result[key] = value
    return result


def safe_account(value):
    if not isinstance(value, dict):
        return {}
    return {key: value[key] for key in ('canTrade', 'canDeposit', 'canWithdraw',
                                       'dualSidePosition', 'multiAssetsMargin')
            if isinstance(value.get(key), bool)}


def check_closed(state, now_ms, path):
    host = state.get('hosts', {}).get('fapi.binance.com', {})
    circuit = host.get('circuit', {})
    route = host.get('routes', {}).get(path, {})
    if circuit.get('state') != 'closed' or circuit.get('probe_in_flight'):
        raise RuntimeError('GUARD_NOT_CLOSED_NO_RECOVERY')
    if any(int(value or 0) > now_ms for value in (
        circuit.get('ban_until_ms'), circuit.get('next_safe_probe_at_ms'), host.get('throttle_until_ms'),
        route.get('transient_until_ms'), route.get('rate_limit_until_ms'), route.get('rate_limit_grace_until_ms'))):
        raise RuntimeError('GUARD_ACTIVE_DEFER')


class SafeRequestBoundary:
    def __init__(self, guard, request):
        self.guard, self.request = guard, request
        self.counts = {TIME_PATH: 0, ACCOUNT_PATH: 0}
        self.records = []

    def __call__(self, method, url, **kwargs):
        parsed = urlsplit(url)
        path = parsed.path
        if method != 'GET' or parsed.scheme != 'https' or parsed.netloc != 'fapi.binance.com':
            raise RuntimeError('NON_APPROVED_REQUEST_BLOCKED')
        if path not in self.counts or self.counts[path] >= 1 or kwargs.get('data') or kwargs.get('files'):
            raise RuntimeError('REQUEST_SCOPE_OR_BUDGET_BLOCKED')
        query = parse_qs(parsed.query, keep_blank_values=True)
        if path == TIME_PATH and query:
            raise RuntimeError('PUBLIC_QUERY_BLOCKED')
        if path == ACCOUNT_PATH:
            if set(query) != {'timestamp', 'recvWindow', 'signature'} or any(len(v) != 1 for v in query.values()):
                raise RuntimeError('SIGNED_QUERY_SCOPE_BLOCKED')
            if query['recvWindow'] != ['5000'] or not query['timestamp'][0].isdigit():
                raise RuntimeError('SIGNED_TIMING_SCOPE_BLOCKED')
        canonical = HOST + path
        guard = self.guard
        original_locked = guard._locked_state
        @contextmanager
        def closed_only(now_ms=None):
            with original_locked(now_ms) as state:
                check_closed(state, now_ms or round(time.time() * 1000), path)
                yield state
        guard._locked_state = closed_only
        try:
            decision = guard.reserve_request(canonical, producer=PRODUCER,
                weight=1 if path == TIME_PATH else 5, min_interval_seconds=3600,
                dedupe_key=PRODUCER + ':' + path)
        finally:
            guard._locked_state = original_locked
        if not decision.get('allowed'):
            self.records.append({'path': path, 'sent': False, 'category': decision.get('category'),
                                 'retry_at_ms': decision.get('retry_at_ms')})
            raise RuntimeError('SHARED_GUARD_DEFERRED')
        self.counts[path] += 1
        record = {'path': path, 'method': 'GET', 'sent': True, 'weight_reserved': decision['weight'],
                  'signed': path == ACCOUNT_PATH, 'redirects_allowed': False,
                  'started_epoch_ms': time.time_ns() / 1e6}
        monotonic = time.monotonic_ns() / 1e6
        try:
            kwargs['allow_redirects'] = False
            response = self.request(method, url, **kwargs)
        except Exception as exc:
            guard.observe_exception(canonical, producer=PRODUCER,
                reservation_id=decision['reservation_id'], category='HTTP_TRANSPORT_FAILURE', detail='')
            record['error_type'] = type(exc).__name__
            self.records.append(record)
            raise RuntimeError('TRANSPORT_FAILED_NO_RETRY') from None
        record['ended_epoch_ms'] = time.time_ns() / 1e6
        record['rtt_ms'] = time.monotonic_ns() / 1e6 - monotonic
        record['http_status'] = response.status_code
        headers = safe_headers(response.headers)
        try:
            value = response.json()
        except Exception:
            value = None
        code = value.get('code') if isinstance(value, dict) else None
        if isinstance(code, int):
            record['binance_error_code'] = code
        if response.status_code == 418:
            # Preserve the numeric ban deadline, never the raw message or a body hash.
            until = guard._banned_until_ms(response.text)
            if until:
                headers['retry-after'] = str(max(int(headers.get('retry-after', '0')),
                    max(1, (until - round(time.time() * 1000) + 999) // 1000)))
        guard.observe_response(canonical, producer=PRODUCER,
            reservation_id=decision['reservation_id'], status=response.status_code, headers=headers, body='')
        record['headers'] = headers
        if path == TIME_PATH and response.status_code == 200 and isinstance(value, dict):
            server = value.get('serverTime')
            if isinstance(server, int):
                record['clock'] = clock_bounds(server, record['started_epoch_ms'],
                    record['ended_epoch_ms'], record['rtt_ms'])
        if path == ACCOUNT_PATH and response.status_code == 200:
            record['account_metadata'] = safe_account(value)
            record['authenticated_account_request_proven'] = bool(record['account_metadata'])
        self.records.append(record)
        return response


def run():
    logging.disable(logging.CRITICAL)
    identity = verify_identity()
    if urllib.request.getproxies():
        raise RuntimeError('PROXY_CONFIGURATION_PRESENT_NO_BYPASS')
    guard = load_module('existing_guard', ROOT / '10_scripts/binance_rate_limit_guard.py', GUARD_SHA)
    if guard.ROOT != ROOT or guard.STATE_PATH != ROOT / '14_ledgers/binance_futures_rate_limit_state.json':
        raise RuntimeError('GUARD_STATE_IDENTITY_CONFLICT')
    state_path = guard.STATE_PATH
    before = json.loads(state_path.read_text())
    check_closed(before, round(time.time() * 1000), TIME_PATH)
    prior = [event for event in before.get('events', []) if event.get('producer') == PRODUCER]
    if prior or any(key.startswith(PRODUCER + ':') for key in before.get('recent_requests', {})):
        raise RuntimeError('PRIOR_ATTEMPT_FOUND_NO_REPEAT')
    loader = load_module('existing_loader', ROOT / '10_scripts/binance_readonly_preflight_20260819.py', LOADER_SHA)
    import ccxt
    client = ccxt.binanceusdm({'enableRateLimit': True, 'verbose': False, 'timeout': 5000,
        'fetchHistoryCacheSize': 0, 'options': {'defaultType': 'swap', 'recvWindow': 5000,
        'adjustForTimeDifference': False, 'timeDifference': 0, 'maxRetriesOnFailure': 0}})
    if client.urls['api'].get('fapiPrivate') != HOST + '/fapi/v1':
        raise RuntimeError('PRODUCTION_SDK_ROUTE_IDENTITY_CONFLICT')
    client.set_last_request = lambda request: None
    for adapter in client.session.adapters.values():
        adapter.max_retries = 0
    boundary = SafeRequestBoundary(guard, client.session.request)
    client.session.request = boundary
    report = {'schema': 'binance_current_readonly_probe_v2', 'identity': identity,
        'guard_sha256': GUARD_SHA, 'loader_sha256': LOADER_SHA, 'product': 'usdm_production',
        'credential_source': str(loader.ENV_FILE), 'no_balance_endpoint_called': True,
        'no_orders_or_account_settings': True, 'guard_query_or_raw_body_disclosed': False,
        'guard_only_bookkeeping_authorized': True, 'actual_testnet_fills': 0,
        'whitelist_enumeration_proven': False, 'api_key_trade_or_withdraw_permission_proven': False}
    try:
        client.fapiPublicGetTime()
        clock = boundary.records[-1].get('clock', {})
        if not clock.get('sample_valid') or not clock.get('clock_only_recv_window_candidate'):
            raise RuntimeError('CLOCK_NOT_READY_NO_SIGNED_REQUEST')
        check_closed(json.loads(state_path.read_text()), round(time.time() * 1000), ACCOUNT_PATH)
        values = loader.load_env(loader.ENV_FILE)
        client.apiKey = values.get('BINANCE_API_KEY') or values.get('FREQTRADE__EXCHANGE__KEY')
        client.secret = values.get('BINANCE_API_SECRET') or values.get('FREQTRADE__EXCHANGE__SECRET')
        del values
        if not client.apiKey or not client.secret:
            raise RuntimeError('EXISTING_CREDENTIAL_MISSING')
        client.fapiPrivateGetAccountConfig({'recvWindow': 5000})
        if not boundary.records[-1].get('authenticated_account_request_proven'):
            raise RuntimeError('ACCOUNT_METADATA_NOT_CONFIRMED')
        report['status'] = 'CURRENT_USDM_READONLY_ACCOUNT_REQUEST_PROVEN'
    except Exception as exc:
        report['status'] = 'BOUNDED_REQUEST_GAP_NO_RETRY'
        report['error_type'] = type(exc).__name__
    finally:
        client.apiKey = client.secret = None
        for attr in ('last_request_headers', 'last_request_body', 'last_request_url',
                     'last_http_response', 'last_json_response', 'last_response_headers'):
            setattr(client, attr, None)
        client.session.close()
    after = json.loads(state_path.read_text())
    events = [event for event in after.get('events', []) if event.get('producer') == PRODUCER]
    report.update({'requests': boundary.records, 'counts': boundary.counts,
                   'guard_events': events, 'guard_event_count': len(events),
                   'observed_epoch_ms': round(time.time() * 1000),
                   'guard_reservations_remaining': sum(row.get('producer') == PRODUCER
                       for row in after.get('reservations', {}).values()),
                   'guard_source_unchanged': hashlib.sha256((ROOT / '10_scripts/binance_rate_limit_guard.py').read_bytes()).hexdigest() == GUARD_SHA})
    return report
