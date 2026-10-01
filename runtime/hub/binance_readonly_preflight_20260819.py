#!/usr/bin/env python3
import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

import ccxt


ENV_FILE = Path('/opt/quant-fabric/09_configs/freqtrade/.env.freqtrade')
OUT = Path('/opt/quant-fabric/04_reports/binance_signed_readonly_preflight_20260819.json')


def load_env(path):
    values = {}
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        value = value.strip().strip('"').strip("'")
        values[key.strip()] = value
    return values


def fingerprint(value):
    return hashlib.sha256(str(value).encode('utf-8')).hexdigest()[:16] if value else None


def safe_error(exc):
    text = re.sub(r'(api[_-]?key|secret|signature|password|token)=?[^, ]*', r'\1=[REDACTED]', str(exc), flags=re.I)
    return text[:240]


def call(result, name, fn):
    try:
        result[name] = {'ok': True, 'value': fn()}
    except Exception as exc:
        result[name] = {'ok': False, 'error': safe_error(exc)}


def main():
    env = load_env(ENV_FILE)
    key = env.get('BINANCE_API_KEY') or env.get('FREQTRADE__EXCHANGE__KEY')
    secret = env.get('BINANCE_API_SECRET') or env.get('FREQTRADE__EXCHANGE__SECRET')
    report = {
        'schema_version': 'binance_signed_readonly_preflight_v1',
        'exchange': 'binanceusdm',
        'product': 'Binance USDⓈ-M Futures perpetual',
        'pair': 'BNB/USDT:USDT',
        'credential_source': 'protected_freqtrade_environment',
        'credential_fingerprint': fingerprint(key),
        'secret_fingerprint': fingerprint(secret),
        'credential_present': bool(key and secret),
        'side_effect_policy': 'GET/read-only only; no order test, order, leverage mutation, listen-key creation, or algo-order mutation',
        'checks': {},
    }
    if not key or not secret:
        report['status'] = 'BLOCKED_CREDENTIAL_MISSING'
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return
    exchange = ccxt.binanceusdm({
        'apiKey': key,
        'secret': secret,
        'enableRateLimit': True,
        'options': {'defaultType': 'swap', 'recvWindow': 5000},
    })
    checks = report['checks']
    call(checks, 'public_time', exchange.fetch_time)
    call(checks, 'load_markets', exchange.load_markets)
    market = exchange.market('BNB/USDT:USDT')
    checks['bnBusdt_market'] = {
        'ok': True,
        'symbol': market.get('symbol'),
        'type': market.get('type'),
        'contract': market.get('contract'),
        'linear': market.get('linear'),
        'settle': market.get('settle'),
        'margin_modes_declared': market.get('marginModes'),
        'precision': market.get('precision'),
        'limits': market.get('limits'),
    }
    call(checks, 'signed_account', exchange.fetch_balance)
    call(checks, 'signed_positions', lambda: exchange.fetch_positions())
    call(checks, 'signed_bnb_open_orders', lambda: exchange.fetch_open_orders('BNB/USDT:USDT'))
    call(checks, 'signed_position_mode', lambda: exchange.fapiPrivateGetPositionSideDual())
    call(checks, 'signed_leverage_bracket', lambda: exchange.fapiPrivateGetLeverageBracket({'symbol': 'BNBUSDT'}))
    call(checks, 'signed_account_config', lambda: exchange.fapiPrivateGetAccountConfig())
    call(checks, 'api_restrictions', lambda: exchange.sapiGetAccountApiRestrictions())
    call(checks, 'api_restrictions_ip', lambda: exchange.sapiGetAccountApiRestrictionsIpRestriction())
    call(checks, 'api_trading_status', lambda: exchange.sapiGetAccountApiTradingStatus())
    call(checks, 'futures_algo_open_orders_capability', lambda: exchange.sapiGetAlgoFuturesOpenOrders({'algoType': 'CONDITIONAL'}))

    raw_balance = checks.get('signed_account', {}).get('value') or {}
    balances = raw_balance.get('total') or {}
    free = raw_balance.get('free') or {}
    used = raw_balance.get('used') or {}
    checks['account_summary'] = {
        'ok': checks.get('signed_account', {}).get('ok') is True,
        'usdt_total': balances.get('USDT'),
        'usdt_free': free.get('USDT'),
        'usdt_used': used.get('USDT'),
    }
    positions = checks.get('signed_positions', {}).get('value') or []
    nonzero = []
    for row in positions:
        try:
            contracts = float(row.get('contracts') or 0)
        except (TypeError, ValueError):
            contracts = 0
        if contracts:
            nonzero.append({
                'symbol': row.get('symbol'),
                'contracts': contracts,
                'side': row.get('side'),
                'marginMode': row.get('marginMode'),
                'leverage': row.get('leverage'),
            })
    orders = checks.get('signed_bnb_open_orders', {}).get('value') or []
    checks['position_order_summary'] = {
        'ok': checks.get('signed_positions', {}).get('ok') is True,
        'nonzero_position_count': len(nonzero),
        'nonzero_positions': nonzero,
        'bnb_open_order_count': len(orders) if isinstance(orders, list) else None,
        'unknown_bot_not_observed': len(nonzero) == 0 and isinstance(orders, list) and len(orders) == 0,
    }
    restriction = checks.get('api_restrictions', {}).get('value') or {}
    checks['permission_summary'] = {
        'ok': checks.get('api_restrictions', {}).get('ok') is True,
        'reading_enabled': restriction.get('enableReading'),
        'withdrawals_enabled': restriction.get('enableWithdrawals'),
        'futures_enabled': restriction.get('enableFutures'),
        'ip_restricted': restriction.get('ipRestrict'),
        'ip_list_count': len((checks.get('api_restrictions_ip', {}).get('value') or {}).get('ipList') or []) if isinstance((checks.get('api_restrictions_ip', {}).get('value') or {}).get('ipList'), list) else None,
        'raw_fields': sorted(str(k) for k in restriction.keys()),
    }
    position_mode = checks.get('signed_position_mode', {}).get('value') or {}
    checks['position_mode_summary'] = {
        'ok': checks.get('signed_position_mode', {}).get('ok') is True,
        'dual_side_position': position_mode.get('dualSidePosition'),
    }
    bracket = checks.get('signed_leverage_bracket', {}).get('value') or []
    checks['leverage_summary'] = {
        'ok': checks.get('signed_leverage_bracket', {}).get('ok') is True,
        'bracket_count': len(bracket) if isinstance(bracket, list) else None,
        'raw_shape': type(bracket).__name__,
    }
    checks['load_markets']['value'] = {
        'symbol_count': len(getattr(exchange, 'markets', {}) or {}),
        'selected_symbol': market.get('symbol'),
        'selected_market_type': market.get('type'),
    }
    checks['signed_account']['value'] = {
        'asset_count': len((raw_balance.get('info') or {}).get('assets') or []),
        'usdt_total': balances.get('USDT'),
        'usdt_free': free.get('USDT'),
    }
    checks['signed_positions']['value'] = {'position_count': len(positions)}
    checks['signed_bnb_open_orders']['value'] = {'open_order_count': len(orders) if isinstance(orders, list) else None}
    checks['signed_leverage_bracket']['value'] = {
        'symbol_count': len(bracket) if isinstance(bracket, list) else None,
        'symbols': [row.get('symbol') for row in bracket if isinstance(row, dict)],
        'maximum_initial_leverage': max(
            (float(item.get('initialLeverage') or 0)
             for row in bracket if isinstance(row, dict)
             for item in (row.get('brackets') or []) if isinstance(item, dict)),
            default=None,
        ),
    }
    checks['signed_account_config']['value'] = {
        key: (checks['signed_account_config'].get('value') or {}).get(key)
        for key in ('canTrade', 'canDeposit', 'canWithdraw', 'dualSidePosition', 'feeTier')
    }
    checks['api_restrictions']['value'] = {
        key: (checks['api_restrictions'].get('value') or {}).get(key)
        for key in ('enableReading', 'enableWithdrawals', 'enableFutures', 'ipRestrict')
    }
    checks['api_restrictions_ip']['value'] = {
        'ip_restrict': (checks.get('api_restrictions_ip', {}).get('value') or {}).get('ipRestrict'),
        'ip_list_count': len((checks.get('api_restrictions_ip', {}).get('value') or {}).get('ipList') or []) if isinstance((checks.get('api_restrictions_ip', {}).get('value') or {}).get('ipList'), list) else None,
    }
    checks['api_trading_status']['value'] = {
        'isLocked': ((checks.get('api_trading_status', {}).get('value') or {}).get('data') or {}).get('isLocked'),
    }
    report['egress_ip_fingerprint'] = None
    try:
        with urllib.request.urlopen('https://api.ipify.org', timeout=5) as response:
            egress_ip = response.read().decode('ascii').strip()
        report['egress_ip_fingerprint'] = fingerprint(egress_ip)
        report['egress_ip_observed'] = bool(egress_ip)
    except Exception as exc:
        report['egress_ip_observed'] = False
        report['egress_ip_error'] = safe_error(exc)
    try:
        public_ms = checks['public_time']['value']
        local_ms = int(__import__('time').time() * 1000)
        report['clock_offset_ms'] = int(public_ms) - local_ms
        report['clock_ok_recv_window_5000ms'] = abs(report['clock_offset_ms']) <= 5000
    except Exception:
        report['clock_offset_ms'] = None
        report['clock_ok_recv_window_5000ms'] = False
    report['non_mutating_capabilities'] = {
        'ordinary_order_test': {'available_in_exchange_client': bool(getattr(exchange, 'fapiPrivatePostOrderTest', None)), 'called': False, 'reason': 'gates_not_ready'},
        'user_data_stream': {'available_in_exchange_client': bool(getattr(exchange, 'fapiPrivatePostListenKey', None)), 'called': False, 'reason': 'no_session_needed_before_live_gate'},
        'algo_order_query': {'called': checks.get('futures_algo_open_orders_capability', {}).get('ok') is True, 'mutation': False},
        'stoploss_on_exchange': {'config_only': True, 'verified': False, 'reason': 'requires_live_order_path; not activated'},
        'emergency_exit': {'config_only': True, 'verified': False, 'reason': 'requires_live_order path; not activated'},
    }
    report['status'] = 'PASS_READ_ONLY' if all(
        checks.get(name, {}).get('ok') is True
        for name in ('public_time', 'load_markets', 'signed_account', 'signed_positions', 'signed_bnb_open_orders', 'signed_position_mode', 'signed_leverage_bracket', 'api_restrictions')
    ) else 'PARTIAL_READ_ONLY'
    report['validated_at'] = __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
