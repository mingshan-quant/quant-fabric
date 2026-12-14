"""Offline maker/taker split of realised futures fills (#1265 fee drag).

The W28 batch on #1265 lost 7.81 USDT over 194 round trips, of which 7.29 USDT
were exchange fees. This reads the account's own fill records (Binance USDT-M
userTrades rows: id, orderId, symbol, price, qty, quoteQty, commission,
commissionAsset, maker, time) and reports how much of the traded notional paid
the maker rate and how much paid the taker rate, the fee actually paid, and two
bounds: the fee had every fill paid the maker rate, and had every fill paid the
taker rate.

The all-maker figure is an UPPER BOUND on saving, never an achievable estimate:
a passive order may not fill, and the fills it gets are adversely selected.
Commission in another asset than USDT is not converted: its USDT figures are
UNKNOWN, not 0. It reads frozen records only and changes no order, receipt,
verdict or engine fee.
"""
import argparse
import json
from decimal import Decimal, InvalidOperation

SCHEMA = 'qf.fee-maker-share.v1'
QUOTE = 'USDT'
FIELDS = ('id', 'orderId', 'symbol', 'price', 'qty', 'quoteQty', 'commission',
          'commissionAsset', 'maker', 'time')


class FillError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise FillError(reason)


def _dec(value, reason):
    _need(type(value) in (str, int) and type(value) is not bool, reason)
    try:
        out = Decimal(str(value))
    except InvalidOperation:
        raise FillError(reason) from None
    _need(out.is_finite(), reason)
    return out


def _rate(value, name):
    rate = _dec(value, 'rate_' + name)
    _need(0 <= rate < 1, 'rate_' + name)
    return rate


def _fill(row):
    _need(type(row) is dict and set(FIELDS) <= set(row), 'fill_fields')
    _need(type(row['maker']) is bool, 'fill_maker')
    _need(type(row['id']) is int and type(row['orderId']) is int and type(row['time']) is int,
          'fill_ids')
    _need(type(row['symbol']) is str and row['symbol'] and type(row['commissionAsset']) is str
          and row['commissionAsset'], 'fill_names')
    price, qty, quote = (_dec(row[k], 'fill_' + k) for k in ('price', 'qty', 'quoteQty'))
    commission = _dec(row['commission'], 'fill_commission')
    _need(price > 0 and qty > 0 and quote > 0 and commission >= 0, 'fill_sign')
    # quoteQty is price * qty as the exchange rounded it; a gap beyond one unit of
    # the price's last digit times qty means the row was edited or mis-joined.
    tolerance = qty * Decimal(1).scaleb(price.as_tuple().exponent)
    _need(abs(price * qty - quote) <= tolerance, 'fill_quote_mismatch')
    return dict(id=row['id'], order=row['orderId'], symbol=row['symbol'], quote=quote,
                commission=commission, asset=row['commissionAsset'], maker=row['maker'])


def split(rows, maker_rate, taker_rate):
    maker_rate, taker_rate = _rate(maker_rate, 'maker'), _rate(taker_rate, 'taker')
    _need(maker_rate <= taker_rate, 'rate_order')
    _need(type(rows) is list and rows, 'fills_empty')
    fills = [_fill(row) for row in rows]
    seen = {}
    for f in fills:
        key = (f['symbol'], f['id'])
        _need(key not in seen, 'fill_duplicate')
        seen[key] = f
    notional = sum(f['quote'] for f in fills)
    maker_notional = sum(f['quote'] for f in fills if f['maker'])
    other_assets = sorted({f['asset'] for f in fills if f['asset'] != QUOTE})
    known = not other_assets
    paid = sum(f['commission'] for f in fills) if known else None
    # A fill whose commission is not its own side's rate on quoteQty (to the
    # commission's precision) is counted, not rejected: fee tiers and discounts
    # move. A large count means the rates given here are not the account's.
    off_rate = 0
    if known:
        for f in fills:
            expected = f['quote'] * (maker_rate if f['maker'] else taker_rate)
            step = Decimal(1).scaleb(f['commission'].as_tuple().exponent)
            if abs(expected - f['commission']) > step:
                off_rate += 1
    orders = {}
    for f in fills:
        o = orders.setdefault((f['symbol'], f['order']), [Decimal(0), Decimal(0)])
        o[0] += f['quote']
        o[1] += f['quote'] if f['maker'] else 0
    mixed = sum(1 for total, maker in orders.values() if 0 < maker < total)
    out = dict(
        schema=SCHEMA, quote=QUOTE, maker_rate=str(maker_rate), taker_rate=str(taker_rate),
        fills=len(fills), orders=len(orders), maker_fills=sum(f['maker'] for f in fills),
        orders_all_maker=sum(1 for total, maker in orders.values() if maker == total),
        orders_mixed=mixed,
        notional=str(notional), maker_notional=str(maker_notional),
        maker_notional_share=str((maker_notional / notional).quantize(Decimal('0.0001'))),
        fee_paid=str(paid) if known else 'UNKNOWN',
        fee_if_all_maker=str(notional * maker_rate),
        fee_if_all_taker=str(notional * taker_rate),
        saving_upper_bound=str(paid - notional * maker_rate) if known else 'UNKNOWN',
        saving_kind='UPPER_BOUND_IGNORES_NON_FILL_AND_ADVERSE_SELECTION',
        fills_off_rate=off_rate if known else 'UNKNOWN',
        commission_assets_not_converted=other_assets,
    )
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('fills', help='JSON list of USDT-M userTrades rows')
    parser.add_argument('--maker-rate', required=True)
    parser.add_argument('--taker-rate', required=True)
    args = parser.parse_args(argv)
    with open(args.fills, encoding='utf-8') as handle:
        rows = json.load(handle, parse_float=str, parse_int=int)
    print(json.dumps(split(rows, args.maker_rate, args.taker_rate), ensure_ascii=False,
                     sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
