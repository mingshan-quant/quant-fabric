"""Candidate replacement for existing Freqtrade startup reconciliation only.

No launcher, network adapter, credential handling, scheduler, or authority grant.
Apply inside the existing FreqtradeBot only after main review and independent
acceptance. Unknown exchange state must not manufacture a canceled order.
"""
from decimal import Decimal, InvalidOperation


def validate_order_observation(order, observed):
    """Validate the normalized CCXT response against the persisted intent."""
    if not isinstance(observed, dict):
        raise ValueError('order observation absent')
    if str(observed.get('id')) != str(order.order_id):
        raise ValueError('order identity mismatch')
    if observed.get('symbol') != order.ft_pair:
        raise ValueError('order symbol mismatch')
    if order.ft_order_side != 'stoploss' and observed.get('side') != order.ft_order_side:
        raise ValueError('order side mismatch')
    if observed.get('status') not in {'open', 'closed', 'canceled', 'expired', 'rejected'}:
        raise ValueError('order status unknown')
    try:
        amount = Decimal(str(order.amount))
        prior_fill = Decimal(str(order.filled or 0))
        reported_amount = Decimal(str(observed['amount']))
        fill = Decimal(str(observed['filled']))
        remaining = Decimal(str(observed['remaining']))
    except (KeyError, InvalidOperation, ValueError, TypeError):
        raise ValueError('order quantities unavailable') from None
    if not all(x.is_finite() for x in (amount, prior_fill, reported_amount, fill, remaining)):
        raise ValueError('non-finite quantity')
    if amount <= 0 or reported_amount != amount or not 0 <= prior_fill <= fill <= amount:
        raise ValueError('order quantity conflict')
    # Float serialization from CCXT may round the final decimal place.
    tolerance = max(Decimal('1e-12'), amount * Decimal('1e-12'))
    if remaining < 0 or abs(remaining + fill - amount) > tolerance:
        raise ValueError('remaining quantity conflict')
    if observed['status'] == 'closed' and fill != amount:
        raise ValueError('closed order is not fully filled')
    if observed['status'] == 'rejected' and fill != 0:
        raise ValueError('rejected order has fills')


def startup_update_open_orders(self):
    """Reconcile existing orders or stop startup without synthesizing effects."""
    from freqtrade.exceptions import ExchangeError, OperationalException
    from freqtrade.persistence import Order

    if self.config['dry_run']:
        return
    self._startup_reconciliation_pending = True
    if self.config['exchange'].get('skip_open_order_update', False):
        raise OperationalException('QF_RECONCILIATION_DISABLED: startup refused')
    for order in Order.get_open_orders():
        if not order.trade:
            raise OperationalException('QF_RECONCILIATION_ORPHAN: persisted trade missing')
        try:
            observed = self.exchange.fetch_order_or_stoploss_order(
                order.order_id, order.ft_pair, order.ft_order_side == 'stoploss'
            )
            validate_order_observation(order, observed)
        except (ExchangeError, ValueError):
            # Do not include raw exchange exceptions, signatures, or account data.
            raise OperationalException(
                'QF_RECONCILIATION_UNRESOLVED: retain persisted order; '
                'do not recreate or infer cancellation; reconcile before startup'
            ) from None
        self.update_trade_state(
            order.trade, order.order_id, observed,
            stoploss_order=(order.ft_order_side == 'stoploss'),
        )
    self._startup_reconciliation_pending = False
