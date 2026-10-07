if order.ft_order_side != "stoploss" and order.funding_fee is None:
            order.funding_fee = (
                self.funding_fee_running if self.funding_fee_running is not None else 0.0
            )
            # Reset running funding fees
            self.funding_fee_running = 0.0
