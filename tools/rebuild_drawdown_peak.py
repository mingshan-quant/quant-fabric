"""Rebuild the drawdown peak from Binance's own history (read only, #1181).

The live gate cannot say whether its latch came from the owner's transfers or a
real loss: its flow records do not cover them. Given the gate's own peak at a
start point (or the wallet then, if start is before the account ever traded),
Binance keeps the rest:

- wallet at any past moment, exactly: the wallet now minus every income row after it;
- every transfer with its exact time;
- positions over time from the account's own fills, and mark prices per minute.

Floating PnL at a past minute is bounded by that minute's mark-price high and
low, so equity has an upper and a lower bound. On the gate's unit-NAV basis
(each transfer rescales the shares, never the NAV), the peak takes the upper
bound and every later moment the lower one. Only if the largest drawdown so
bounded stays under the line did the latch come from transfers; the rebuilt
peak is then rounded up, so a lock lifted with it can only lift later than it
should, never earlier.

Input is one JSON file of raw responses (see `load`); `capture` writes it on
the Hub with the existing read-only binding. This tool writes no ledger and
clears nothing: putting the result into the live gate is a separate step.

Exit 0: the latch came from transfers. 1: a real loss is possible, keep it.
2: refused (the reason is printed); nothing can be concluded.
"""
import argparse
from decimal import ROUND_CEILING, Decimal
import json
from pathlib import Path
import sys

from executor.account_gate_v1 import EXTERNAL_FLOW_TYPES

PAGE_LIMIT = 1000
MINUTE = 60_000
PNL_TOLERANCE = Decimal('0.0001')   # per fill: Binance rounds realizedPnl to 8 places
PNL_LAG_MS = 1000
EQUITY_TOLERANCE = Decimal('0.01')


class Refused(Exception):
    pass


def need(ok, reason):
    if not ok:
        raise Refused(reason)


def dec(x):
    need(isinstance(x, (str, int)) and not isinstance(x, bool), 'number_field')
    return Decimal(str(x))


def covered(pages, start, end, key, label):
    """Rows of time-bounded pages that together cover [start, end] with no full page."""
    spans = sorted((int(p['startTime']), int(p['endTime']), p['rows']) for p in pages)
    need(spans and spans[0][0] <= start, f'{label}_starts_late')
    reach, rows = spans[0][0] - 1, {}
    for a, b, page in spans:
        need(a <= reach + 1, f'{label}_gap')
        need(len(page) < PAGE_LIMIT, f'{label}_page_full')
        for r in page:
            need(a <= int(r['time']) <= b, f'{label}_row_outside_page')
            rows[key(r)] = r
        reach = max(reach, b)
    need(reach >= end, f'{label}_ends_early')
    return [r for r in rows.values() if start < int(r['time']) <= end]


def load(doc):
    """doc: {start_ms, end_ms, start_peak, account, income_pages, trades, mark_klines, observations?}

    account: /fapi/v3/account read at end_ms. income_pages: /fapi/v1/income
    pages as {startTime, endTime, rows}. trades: {symbol: every /fapi/v1/userTrades
    row from a flat point before start_ms on}; each fill's realised PnL must match
    Binance's, which fails if the list starts inside a position. mark_klines: {symbol: 1m /fapi/v1/markPriceKlines rows}.
    observations: [{time_ms, equity}] balances the gate itself read, to check against.
    start_peak: the gate's own peak at start_ms, required. Nothing in the window can
    show what was lost before it, so equity at start is never taken as the peak.
    """
    start, end = int(doc['start_ms']), int(doc['end_ms'])
    need(0 < start < end, 'window')
    need(doc.get('multi_assets') is False, 'multi_assets_mode')
    account = doc['account']
    assets = {a['asset']: a for a in account['assets']}
    need(all(a == 'USDT' or dec(x['walletBalance']) == 0 for a, x in assets.items()), 'non_usdt_assets')
    wallet_now = dec(assets['USDT']['walletBalance'])
    income = covered(doc['income_pages'], start, end, lambda r: (str(r['tranId']), r['incomeType'], r.get('symbol', '')), 'income')
    need(all(r['asset'] == 'USDT' for r in income), 'non_usdt_income')
    now_qty = {}
    for p in account['positions']:
        need(p.get('positionSide', 'BOTH') == 'BOTH', 'hedge_mode')
        if dec(p['positionAmt']):
            now_qty[p['symbol']] = dec(p['positionAmt'])
    # Every fill pays a fee, so every symbol traded in the window has a COMMISSION row
    # (a fill with no fee is refused below); positions open now are in the account.
    symbols = set(now_qty) | set(doc['trades']) | {r['symbol'] for r in income
                                                    if r['incomeType'] not in EXTERNAL_FLOW_TYPES and r.get('symbol')}
    trades = {}
    for s in symbols:
        need(s in doc['trades'], 'trades_missing')
        rows = {int(t['id']): t for t in doc['trades'][s]}
        need(all(t.get('positionSide', 'BOTH') == 'BOTH' for t in rows.values()), 'hedge_mode')
        need(all(t['commissionAsset'] == 'USDT' for t in rows.values()), 'non_usdt_commission')
        need(all(dec(t['commission']) != 0 for t in rows.values() if int(t['time']) > start), 'fill_without_fee')
        trades[s] = sorted((t for t in rows.values() if int(t['time']) <= end), key=lambda t: (int(t['time']), int(t['id'])))
    marks = {s: {int(k[0]): (dec(k[2]), dec(k[3])) for k in rows} for s, rows in doc.get('mark_klines', {}).items()}
    obs = [(int(o['time_ms']), dec(o['equity'])) for o in doc.get('observations', [])]
    need(doc.get('start_peak') is not None, 'start_peak_required')
    start_peak = dec(doc['start_peak'])
    return start, end, wallet_now, income, now_qty, trades, marks, obs, start_peak


INCOME = '/fapi/v1/income'
TRADES = '/fapi/v1/userTrades'
ACCOUNT = '/fapi/v3/account'
ASSET_MODE = '/fapi/v1/multiAssetsMargin'
MARKS = 'https://fapi.binance.com/fapi/v1/markPriceKlines'
DAY = 86_400_000


def capture(reader, fetch, start, start_peak, clock):
    """Read everything `load` needs, up to the account read. reader: the existing
    read-only binding (BinanceReads); fetch(url) -> parsed JSON for the public mark prices.
    start_peak: the gate's own peak at start (see load)."""
    mode = reader.read(ASSET_MODE)
    before = int(clock() * 1000)
    account = reader.read(ACCOUNT)
    after = int(clock() * 1000)
    # The wallet is the balance at the account read, so the window ends there. Income
    # stamped while the read was in flight may or may not be in it: refuse that.
    end = before
    need(not reader.read(INCOME, {'startTime': before + 1, 'endTime': max(after, before + 1), 'limit': PAGE_LIMIT}),
         'income_during_account_read')
    pages, windows = [], [(a, min(a + 7 * DAY, end)) for a in range(start - 1, end, 7 * DAY)]
    while windows:
        a, b = windows.pop()
        rows = reader.read(INCOME, {'startTime': a, 'endTime': b, 'limit': PAGE_LIMIT})
        need(type(rows) is list, 'income_response')
        if len(rows) >= PAGE_LIMIT:
            need(b > a, 'income_page_full')
            mid = (a + b) // 2
            windows += [(mid + 1, b), (a, mid)]
            continue
        pages.append({'startTime': a, 'endTime': b, 'rows': rows})
    symbols = {r['symbol'] for p in pages for r in p['rows'] if r.get('symbol')}
    symbols |= {p['symbol'] for p in account['positions'] if Decimal(p['positionAmt'])}
    trades = {}
    for sym in sorted(symbols):
        rows, after = [], 0
        while True:
            page = reader.read(TRADES, {'symbol': sym, 'fromId': after, 'limit': PAGE_LIMIT})
            need(type(page) is list, 'trades_response')
            rows += page
            if len(page) < PAGE_LIMIT:
                break
            after = max(int(t['id']) for t in page) + 1
        trades[sym] = rows
    doc = {'start_ms': start, 'end_ms': end, 'start_peak': str(start_peak), 'multi_assets': mode.get('multiAssetsMargin'), 'account': account,
           'income_pages': pages, 'trades': trades, 'mark_klines': {}}
    # Mark prices only where a position was open.
    for sym, rows in trades.items():
        pos, opened, spans = (Decimal(0), Decimal(0)), None, []
        for t in sorted(rows, key=lambda t: (int(t['time']), int(t['id']))):
            was = pos[0]
            pos, _ = fill(pos, t)
            if was == 0 and pos[0] != 0:
                opened = int(t['time'])
            elif was != 0 and pos[0] == 0:
                spans.append((opened, int(t['time'])))
        if pos[0] != 0:
            spans.append((opened, end))
        bars = {}
        for a, b in spans:
            a, b = max(a, start) - max(a, start) % MINUTE, min(b, end)
            while a <= b:
                for k in fetch(f'{MARKS}?symbol={sym}&interval=1m&startTime={a}&endTime={b}&limit=1500'):
                    bars[int(k[0])] = k
                a += 1500 * MINUTE
        doc['mark_klines'][sym] = sorted(bars.values())
    return doc


def signed(t):
    q = dec(t['qty'])
    return q if t['side'] == 'BUY' else -q


def fill(pos, t):
    """Apply one fill to (qty, entry); return the new position and the PnL it realises."""
    qty, entry = pos
    q, price = signed(t), dec(t['price'])
    if qty == 0 or (qty > 0) == (q > 0):
        new = qty + q
        return (new, (abs(qty) * entry + abs(q) * price) / abs(new)), Decimal(0)
    closed = min(abs(q), abs(qty))
    pnl = closed * (price - entry) * (1 if qty > 0 else -1)
    new = qty + q
    if new == 0:
        return (Decimal(0), Decimal(0)), pnl
    return (new, entry if (new > 0) == (qty > 0) else price), pnl


def rebuild(doc, fraction=Decimal('0.2')):
    start, end, wallet_now, income, now_qty, trades, marks, obs, start_peak = load(doc)
    # Positions: every fill from before start, checked against Binance's own realised PnL.
    pos = {}
    events = []   # (time, order, kind, payload)
    for s, rows in trades.items():
        state = (Decimal(0), Decimal(0))
        for t in rows:
            state, pnl = fill(state, t)
            need(abs(pnl - dec(t['realizedPnl'])) <= PNL_TOLERANCE, 'entry_unproven')
            if int(t['time']) <= start:
                pos[s] = state
            else:
                events.append((int(t['time']), 0, 'fill', (s, t)))
        need(state[0] == now_qty.get(s, Decimal(0)), 'position_mismatch')
        in_window = [t for t in rows if int(t['time']) > start]
        for kind, total in (('REALIZED_PNL', sum((dec(t['realizedPnl']) for t in in_window), Decimal(0))),
                            ('COMMISSION', -sum((dec(t['commission']) for t in in_window), Decimal(0)))):
            booked = sum((dec(r['income']) for r in income if r['incomeType'] == kind and r.get('symbol') == s), Decimal(0))
            need(abs(booked - total) <= PNL_TOLERANCE * max(1, len(in_window)), 'trades_incomplete')
        # Each realised PnL lands in the wallet with its fill. If a row were booked later,
        # the minute walk would hold a closed position at the old wallet: refuse instead.
        # One row per fill: its own trade id where Binance gives one, else the same amount.
        free = [r for r in income if r['incomeType'] == 'REALIZED_PNL' and r.get('symbol') == s]
        for t in in_window:
            if dec(t['realizedPnl']):
                at, pnl = int(t['time']), dec(t['realizedPnl'])
                own = [r for r in free if abs(int(r['time']) - at) <= PNL_LAG_MS
                       and abs(dec(r['income']) - pnl) <= PNL_TOLERANCE
                       and (r.get('tradeId') in (None, '') or str(r['tradeId']) == str(t['id']))]
                need(own, 'realized_pnl_not_at_fill')
                own.sort(key=lambda r: r.get('tradeId') in (None, ''))   # a row naming this fill first
                free.remove(own[0])
    for r in income:
        events.append((int(r['time']), 1, 'flow' if r['incomeType'] in EXTERNAL_FLOW_TYPES else 'income', r))
    events.sort(key=lambda e: (e[0], e[1]))
    wallet = wallet_now - sum((dec(r['income']) for r in income), Decimal(0))

    def bounds(at, states, wallets):
        """Equity bounds over one minute in which these positions and wallets were held in turn.

        Each state is bounded with its own wallet: a wallet from a flat moment
        never takes floating PnL from a later position (Main on ae2ccd5e).
        """
        his, los = [], []
        for st, w in zip(states, wallets):
            hi = lo = w
            for s, (q, e) in st.items():
                if q == 0:
                    continue
                bar = marks.get(s, {}).get(at - at % MINUTE)
                need(bar is not None, 'mark_missing')
                pnl = [q * (p - e) for p in bar]
                hi, lo = hi + max(pnl), lo + min(pnl)
            his.append(hi)
            los.append(lo)
        return max(his), min(los)

    flat = lambda: all(q == 0 for q, _ in pos.values())
    need(flat(), 'not_flat_at_start')
    units = wallet
    peak_nav = start_peak / wallet
    need(peak_nav >= 1, 'start_peak_below_equity')
    worst, trough_at, peak_at = Decimal(0), None, start
    checks = sorted((t, e) for t, e in obs if start <= t <= end)

    def judge(minute, states, wallets):
        nonlocal peak_nav, peak_at, worst, trough_at
        hi, lo = bounds(minute, states, wallets)
        if hi / units > peak_nav:
            peak_nav, peak_at = hi / units, minute
        dd = 1 - (lo / units) / peak_nav
        if dd > worst:
            worst, trough_at = dd, minute
        return hi, lo

    minute = start - start % MINUTE
    i = 0
    while minute <= end:
        nxt = minute + MINUTE
        states, wallets, seen = [dict(pos)], [wallet], []
        while i < len(events) and events[i][0] < nxt:
            t, _, kind, payload = events[i]
            i += 1
            if kind == 'fill':
                s, tr = payload
                pos[s], _ = fill(pos.get(s, (Decimal(0), Decimal(0))), tr)
            elif kind == 'income':
                wallet += dec(payload['income'])
            else:
                # Flat, so equity before is the wallet exactly. Judge what came
                # before on the old share count, then rescale the shares.
                need(flat(), 'position_open_at_transfer')
                amount = dec(payload['income'])
                need(wallet > 0 and wallet + amount > 0, 'transfer_equity')
                seen.append(judge(minute, states, wallets))
                units += amount * units / wallet
                wallet += amount
                states, wallets = [dict(pos)], [wallet]
                continue
            states.append(dict(pos))
            wallets.append(wallet)
        seen.append(judge(minute, states, wallets))
        for t, e in checks:
            if minute <= t < nxt:
                need(min(lo for _, lo in seen) - EQUITY_TOLERANCE <= e <= max(hi for hi, _ in seen) + EQUITY_TOLERANCE,
                     'observation_outside_bounds')
        if flat():
            # Flat until the next event: equity is the wallet, which nothing moves.
            until = events[i][0] - events[i][0] % MINUTE if i < len(events) else end + 1
            for t, e in checks:
                if nxt <= t < until:
                    need(abs(e - wallet) <= EQUITY_TOLERANCE, 'observation_outside_bounds')
            minute = max(nxt, until)
        else:
            minute = nxt
    real = worst >= fraction
    peak = (peak_nav * units).quantize(Decimal('0.01'), rounding=ROUND_CEILING)
    return {
        'verdict': 'real_loss' if real else 'transfers',
        'start_ms': start,
        'start_peak': str(start_peak),
        'end_ms': end,
        'max_drawdown': str(worst.quantize(Decimal('0.000001'))),
        'line': str(fraction),
        'peak_at_ms': peak_at,
        'trough_at_ms': trough_at,
        'rebuilt_peak_equity': str(peak),
        'wallet_now': str(wallet_now),
        'transfers': sum(1 for e in events if e[2] == 'flow'),
        'fills': sum(1 for e in events if e[2] == 'fill'),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('capture', help='JSON file of raw Binance responses (see load)')
    p.add_argument('--fraction', default='0.2')
    p.add_argument('--read', nargs=3, metavar=('SELECTED', 'START_MS', 'START_PEAK'),
                   help='on the Hub: read the capture with the existing binding for package SELECTED, '
                        'from START_MS with the gate\'s own peak there, up to now, then rebuild')
    a = p.parse_args(argv)
    if a.read:
        import time
        import urllib.request
        from tools.account_report_source import _reader_for
        reader = _reader_for(a.read[0])[0]
        fetch = lambda url: json.loads(urllib.request.urlopen(url, timeout=15).read(8_000_001))
        doc = capture(reader, fetch, int(a.read[1]), a.read[2], time.time)
        Path(a.capture).write_text(json.dumps(doc), encoding='utf-8')
    try:
        out = rebuild(json.loads(Path(a.capture).read_text(encoding='utf-8')), Decimal(a.fraction))
    except (Refused, KeyError, TypeError, ValueError) as e:
        print(json.dumps({'refused': str(e) if isinstance(e, Refused) else f'malformed:{type(e).__name__}:{e}'}))
        return 2
    print(json.dumps(out, indent=1))
    return 0 if out['verdict'] == 'transfers' else 1


if __name__ == '__main__':
    sys.exit(main())
