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


def due_reduction(stock, closes, holding, now):
    """Compute a lower bound on due stock still present in the native trade.

    An otherwise unattributed reduction could have consumed due stock already.
    Charge it against the due stock present at that reduction, first. Entries
    created after that original exit are independent of what it could consume.
    """
    due = []
    for receipt in stock:
        opened = utc(receipt['opened_at'])
        expires = utc(receipt['due_at'])
        quantity = Fraction(*receipt['quantity'])
        if opened >= expires or quantity <= 0:
            raise ContractError('live_timed_original_entry')
        if expires <= now:
            due.append((opened, quantity, receipt['source_sha256'], expires))
    if not due:
        return None
    available = Fraction(0)
    due.sort()
    index = 0
    for occurred, amount in sorted(closes):
        if not occurred <= now or amount <= 0:
            raise ContractError('live_timed_original_exit')
        while index < len(due) and due[index][0] <= occurred:
            available += due[index][1]
            index += 1
        available = max(Fraction(0), available-amount)
    available += sum((quantity for _,quantity,_,_ in due[index:]), Fraction(0))
    position = Fraction(number(holding))
    available = min(position, available)
    if available <= 0:
        return None
    # The SDK applies the actual exchange lot precision. This boundary only
    # expresses a possibly fractional share as a quantity without rounding up.
    units = available.numerator*10**18//available.denominator
    amount = Decimal(units).scaleb(-18).normalize()
    if not amount:
        return None
    return {'quantity': format(amount,'f'), 'target_quantity': format(number(holding)-amount,'f'),
            'entry_proofs_sha256': digest(sorted(pin for _,_,pin,_ in due)),
            'due_at': stamp(max(expires for _,_,_,expires in due))}


def timed_stock(offer, proof, package, member_hours):
    """Bind one signed holding duration to its original entry-fill proof."""
    opened = utc(proof['order_created_at'])
    return {'opened_at': stamp(opened), 'due_at': stamp(opened+timedelta(hours=member_hours)),
            'package': package, 'signal_at': offer['signal_at'],
            'quantity': proof['rules'][package]['quantity'],
            'source_sha256': digest([offer['client_order_id'], digest(proof), package, member_hours])}
