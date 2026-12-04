"""Read a signed fixed-duration exit and project its original filled stock."""

import ast
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

from executor.account_gate_v1 import digest, number, stamp
from executor.live_first_entry_v1 import signed_return_contract
from producer.contract_v1 import ContractError, utc


_DURATION_EXIT = ast.dump(ast.parse('''
def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
    if current_time >= trade.open_date_utc + timedelta(hours=self.hold_hours):
        return 'historical_return_duration'
    return None
''').body[0])


def signed_duration_hours(source, strategy_class):
    """Recognize the signed renderer's original clock, without running its Python."""
    try:
        _, settings = signed_return_contract(source, strategy_class)
        if (settings['signal_kind'] != 'past_return' or settings['can_short'] is not False
                or type(settings['hold_hours']) is not int
                or not 0 < settings['hold_hours'] < settings['lookback_hours']):
            return None
        nodes = ast.parse(source).body
        definitions = [node for node in nodes if isinstance(node, ast.ClassDef)]
        classes = {node.name: node for node in definitions}
        if len(classes) != len(definitions):
            return None
        cls = classes[strategy_class]
        for expected in ('_ForwardClock', '_DelayedReturn', 'IStrategy'):
            if (cls.decorator_list or cls.keywords or len(cls.bases) != 1
                    or not isinstance(cls.bases[0], ast.Name) or cls.bases[0].id != expected):
                return None
            overrides = [node for node in cls.body if getattr(node, 'name', None) == 'custom_exit']
            if expected == 'IStrategy':
                return settings['hold_hours'] if list(map(ast.dump, overrides)) == [_DURATION_EXIT] else None
            if overrides:
                return None
            cls = classes[expected]
    except (ContractError, KeyError, TypeError, SyntaxError):
        return None
    return None


def due_reduction(stock, holding, now):
    """Offer only the remaining lots with an authenticated, elapsed duration."""
    due = [lot for lot in stock.values() if lot['due_at'] is not None and utc(lot['due_at']) <= now]
    available = sum((Fraction(*lot['quantity']) for lot in due), Fraction(0))
    if not 0 < available <= Fraction(number(holding)):
        return None
    # The SDK applies the actual exchange lot precision. This boundary only
    # expresses a possibly fractional share as a quantity without rounding up.
    units = available.numerator*10**18//available.denominator
    amount = Decimal(units).scaleb(-18).normalize()
    if not amount:
        return None
    lots = {lot['source_sha256']: lot['quantity'] for lot in due}
    return {'quantity': format(amount,'f'), 'target_quantity': format(number(holding)-amount,'f'),
            'entry_proofs_sha256': digest(lots),
            'due_at': max(lot['due_at'] for lot in due)}, lots


def timed_stock(offer, proof, package, member_hours):
    """Bind a rule lot and its optional holding duration to the original fill."""
    opened = utc(proof['order_created_at'])
    return {'opened_at': stamp(opened), 'due_at': None if member_hours is None else stamp(opened+timedelta(hours=member_hours)),
            'package': package, 'signal_at': offer['signal_at'],
            'quantity': proof['rules'][package]['quantity'],
            'source_sha256': digest([offer['client_order_id'], digest(proof), package, member_hours])}


def _exact(amount):
    return [amount.numerator, amount.denominator]


def subtract_sale(stock, sale_basis, filled):
    """Debit a terminal fill only from the lots frozen in its original offer."""
    allowed = {pin: Fraction(*quantity) for pin, quantity in sale_basis.items()}
    total = sum(allowed.values(), Fraction(0))
    if not 0 < filled <= total:
        raise ContractError('live_timed_original_exit_quantity')
    for pin, maximum in allowed.items():
        lot = stock.get(pin)
        if lot is None or not 0 < maximum <= Fraction(*lot['quantity']):
            raise ContractError('live_timed_original_exit_lot')
        remainder = Fraction(*lot['quantity']) - filled*maximum/total
        if remainder:
            stock[pin] = dict(lot, quantity=_exact(remainder))
        else:
            del stock[pin]


def ordinary_sale_lots(stock, contributions, offer):
    """Derive a regular sale from the decreasing owned contributions only."""
    if offer['side'] != 'sell':
        return None
    target, held, requested = (Fraction(number(offer[key])) for key in ('target_quantity','position_quantity','amount'))
    desired = {package: Fraction(number(amount)) for package, amount in contributions.items()}
    if not 0 <= target < held or sum(desired.values()) != target or any(q < 0 for q in desired.values()):
        return None
    owned = {}
    for lot in stock.values():
        member = lot['package']
        owned[member] = owned.get(member, Fraction(0)) + Fraction(*lot['quantity'])
    unassigned = held-sum(owned.values())
    if unassigned < 0 or (unassigned and unassigned != sum(q for p,q in desired.items() if p not in owned)):
        return None
    cuts = {p: max(Fraction(0), quantity-desired.get(p,0)) for p,quantity in owned.items()}
    lots = {}
    for pin, lot in sorted(stock.items(), key=lambda item: (item[1]['opened_at'], item[0])):
        member = lot['package']
        amount = min(Fraction(*lot['quantity']), cuts[member])
        if amount:
            lots[pin] = _exact(amount)
            cuts[member] -= amount
    return lots if 0 < requested <= sum((Fraction(*q) for q in lots.values()),Fraction(0)) else None
