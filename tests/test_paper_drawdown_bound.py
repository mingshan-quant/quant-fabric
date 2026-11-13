"""Full-round synthetic bounds; actual native SDK/source proof is separate."""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest

from producer.paper_account_snapshot import drawdown_bound


class PaperDrawdownBound(unittest.TestCase):
    def fixture(self):
        first="2026-11-12T00:00:00+00:00";last="2026-11-12T00:01:00+00:00"
        millis=lambda s:int(datetime.fromisoformat(s).timestamp()*1000)
        trade=dict(id=1,pair="ETH/USDT:USDT",open_date="2026-11-12 00:00:05",
            close_date="2026-11-12 00:00:55",is_open=0,is_short=0,trading_mode="FUTURES",
            amount=1,open_rate=100,close_rate=105,close_profit_abs=5,realized_profit=5,
            funding_fees=0,interest_rate=0)
        orders=[dict(ft_trade_id=1,ft_order_side=s,filled=1,remaining=0,
            status="closed",ft_is_open=0)for s in ("buy","sell")]
        bars={trade["pair"]:[dict(date=first,low=90,high=110)]}
        funding={trade["pair"]:dict(query=dict(symbol="ETHUSDT",startTime=millis(first),
            endTime=millis(last),limit=1000),result=[])}
        def native_replacement(row,rate):
            value=(row["open_rate"]-rate)if row["is_short"]else(rate-row["open_rate"])
            # Closed native realized_profit must NOT be added a second time.
            return SimpleNamespace(profit_abs=value,total_profit=value+row["realized_profit"])
        return dict(trades=[trade],orders=orders,candles=bars,funding_history=funding,
            wallet=100,start=first,end=last,profit_for=native_replacement)

    def test_intrabar_loss_is_not_zero_endpoint_drawdown_or_double_realized(self):
        args=self.fixture();out=drawdown_bound(**args)
        self.assertEqual(out["status"],"KNOWN")
        self.assertEqual((out["equity_lower_bound"],out["equity_upper_bound"]),(90,110))
        self.assertAlmostEqual(out["drawdown_upper_bound"],20/110)
        self.assertNotIn("measured_drawdown",out)

    def test_nonoverlapping_rounds_keep_realized_profit_and_chronological_peak(self):
        args=self.fixture();second=deepcopy(args["trades"][0]);second["id"]=2
        second.update(open_date="2026-11-12 00:01:05",close_date="2026-11-12 00:01:55")
        args["trades"].append(second)
        args["orders"].extend(dict(o,ft_trade_id=2)for o in list(args["orders"]))
        args["candles"]["ETH/USDT:USDT"].append(dict(date="2026-11-12T00:01:00+00:00",low=90,high=110))
        args["end"]="2026-11-12T00:02:00+00:00"
        args["funding_history"]["ETH/USDT:USDT"]["query"]["endTime"]+=60000
        out=drawdown_bound(**args)
        self.assertEqual(out["status"],"KNOWN")
        self.assertEqual((out["equity_lower_bound"],out["equity_upper_bound"]),(90,115))
        self.assertAlmostEqual(out["drawdown_upper_bound"],20/110)

    def test_closed_profit_survives_idle_minutes_without_double_counting(self):
        args=self.fixture();second=deepcopy(args["trades"][0]);second["id"]=2
        second.update(open_date="2026-11-12 00:05:05",close_date="2026-11-12 00:05:55")
        args["trades"].append(second)
        args["orders"].extend(dict(o,ft_trade_id=2)for o in list(args["orders"]))
        args["candles"]["ETH/USDT:USDT"].append(dict(date="2026-11-12T00:05:00+00:00",low=90,high=110))
        args["end"]="2026-11-12T00:06:00+00:00"
        args["funding_history"]["ETH/USDT:USDT"]["query"]["endTime"]+=300000
        out=drawdown_bound(**args)
        self.assertEqual(out["status"],"KNOWN")
        self.assertEqual((out["equity_lower_bound"],out["equity_upper_bound"]),(90,115))
        self.assertAlmostEqual(out["drawdown_upper_bound"],20/110)

    def test_exact_minute_close_is_in_last_active_interval(self):
        args=self.fixture();row=args["trades"][0]
        row.update(close_date="2026-11-12 00:01:00",close_rate=80,close_profit_abs=-20,realized_profit=-20)
        args["candles"][row["pair"]][0].update(low=100,high=100)
        out=drawdown_bound(**args)
        self.assertEqual(out["status"],"KNOWN")
        self.assertEqual((out["equity_lower_bound"],out["equity_upper_bound"]),(80,100))
        self.assertAlmostEqual(out["drawdown_upper_bound"],.2)

    def test_short_round_uses_both_native_extrema(self):
        args=self.fixture();args["trades"][0].update(is_short=1,close_rate=95)
        out=drawdown_bound(**args)
        self.assertEqual(out["status"],"KNOWN")
        self.assertAlmostEqual(out["drawdown_upper_bound"],20/110)

    def test_partial_pending_or_changed_closed_profit_cannot_certify(self):
        for mutate in (lambda a:a["orders"][0].update(filled=.5),
                       lambda a:a["orders"].append(dict(a["orders"][0],filled=None)),
                       lambda a:a["orders"][0].update(ft_is_open=1),
                       lambda a:a["trades"][0].update(close_profit_abs=99)):
            args=self.fixture();mutate(args)
            self.assertEqual(drawdown_bound(**args)["status"],"UNKNOWN")

    def test_funding_crossing_or_truncated_history_is_not_assumed_zero(self):
        args=self.fixture();h=args["funding_history"]["ETH/USDT:USDT"]
        h["result"]=[dict(symbol="ETHUSDT",fundingTime=h["query"]["startTime"]+30000)]
        self.assertEqual(drawdown_bound(**args)["status"],"UNKNOWN")
        h["result"]=[];h["query"]["endTime"]-=1
        self.assertEqual(drawdown_bound(**args)["status"],"UNKNOWN")

    def test_missing_or_not_yet_complete_candles_never_certify(self):
        for bars in ([],[dict(date="2026-11-12T00:01:00+00:00",low=90,high=110)]):
            args=self.fixture();args["candles"]["ETH/USDT:USDT"]=bars
            self.assertEqual(drawdown_bound(**args)["status"],"UNKNOWN")

    def test_negative_equity_cannot_use_positive_equity_ratio_bound(self):
        args=self.fixture();args["wallet"]=5
        out=drawdown_bound(**args)
        self.assertEqual(out["status"],"UNKNOWN")
        self.assertEqual(out["reason"],"negative_equity_lower_bound_not_sufficient")


if __name__=="__main__":unittest.main()
