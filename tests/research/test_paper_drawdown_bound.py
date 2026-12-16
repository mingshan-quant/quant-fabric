"""Full-round synthetic bounds; actual native SDK/source proof is separate."""
import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from types import SimpleNamespace
import unittest
from urllib.parse import urlencode

from qf.research.paper_account_snapshot import drawdown_bound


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

    def funding_page(self, query, rows):
        raw = json.dumps(rows, separators=(",", ":")).encode()
        return dict(query=query, status=200, body_base64=base64.b64encode(raw).decode(),
                    sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw),
                    url="https://fapi.binance.com/fapi/v1/fundingRate?" + urlencode(sorted(query.items())))

    def funded_fixture(self, *, short=False, two_settlements=False):
        args = self.fixture()
        trade = args["trades"][0]
        history = args["funding_history"][trade["pair"]]
        query = history["query"]
        rows = [dict(symbol=query["symbol"], fundingTime=query["startTime"],
                     markPrice="100", fundingRate="0.01")]
        if two_settlements:
            rows.append(dict(rows[0], fundingTime=query["startTime"] + 30000))
        history.update(result=rows, pages=[self.funding_page(query, rows)])
        funding = 1 if short else -1
        trade.update(exchange="binance", is_short=int(short), funding_fees=funding,
                     close_profit_abs=-4 if short else 4)
        for order in args["orders"]:
            order["order_filled_date"] = (trade["open_date"] if order["ft_order_side"] ==
                                          ("sell" if short else "buy") else trade["close_date"])
        unfunded_profit = args["profit_for"]
        args.update(binance_paper_2026_10=True, profit_for=lambda row, rate: SimpleNamespace(
            profit_abs=unfunded_profit(row, rate).profit_abs + row["funding_fees"]))
        return args

    def test_single_verified_settlement_bounds_both_cash_states(self):
        for short, expected in ((False, (89, 110)), (True, (90, 111))):
            with self.subTest(short=short):
                out = drawdown_bound(**self.funded_fixture(short=short))
                self.assertEqual(out["status"], "KNOWN")
                self.assertEqual((out["equity_lower_bound"], out["equity_upper_bound"]), expected)
                self.assertAlmostEqual(out["drawdown_upper_bound"], 1 - expected[0] / expected[1])
                self.assertEqual(out["funding_scope"], "VERIFIED_SINGLE_SETTLEMENT_CLOSED_ROUND_ENVELOPE")
                self.assertEqual(out["funded_rounds"], 1)

    def test_funded_round_requires_bound_full_fill_and_one_original(self):
        for mutate in (
            lambda a: a.update(binance_paper_2026_10=False),
            lambda a: a["trades"][0].update(exchange="other"),
            lambda a: a["trades"][0].update(open_date="2026-11-12 00:00:15"),
            lambda a: a["orders"][0].update(order_filled_date="2026-11-12 00:00:15"),
            lambda a: a["orders"][0].update(filled=.5),
            lambda a: a["trades"][0].update(funding_fees=-2, close_profit_abs=3),
            lambda a: a["funding_history"]["ETH/USDT:USDT"]["result"][0].update(markPrice="101"),
            lambda a: a["funding_history"]["ETH/USDT:USDT"].pop("pages"),
        ):
            args = self.funded_fixture()
            mutate(args)
            self.assertEqual(drawdown_bound(**args)["status"], "UNKNOWN")
        self.assertEqual(drawdown_bound(**self.funded_fixture(two_settlements=True))["status"], "UNKNOWN")
        args = self.funded_fixture()
        args["trades"][0]["is_open"] = 1
        args["orders"].pop()
        self.assertEqual(drawdown_bound(**args)["status"], "UNKNOWN")

    def test_projected_zero_cannot_hide_the_original_settlement(self):
        args = self.funded_fixture()
        args["trades"][0].update(funding_fees=0, close_profit_abs=5)
        args["funding_history"]["ETH/USDT:USDT"]["result"] = []
        self.assertEqual(drawdown_bound(**args)["reason"], "paper_funding_original_changed")

    def test_funded_callback_must_account_for_the_pre_settlement_state(self):
        args = self.funded_fixture(short=True)
        old_profit = args["profit_for"]
        args["profit_for"] = lambda row, rate: old_profit(dict(row, funding_fees=1), rate)
        self.assertEqual(drawdown_bound(**args)["reason"], "paper_funding_profit_callback_mismatch")

    def test_split_funding_pages_keep_exact_contiguous_coverage(self):
        args = self.funded_fixture()
        history = args["funding_history"]["ETH/USDT:USDT"]
        query = history["query"]
        middle = query["startTime"] + 20_000
        first = self.funding_page(dict(query, endTime=middle), history["result"])
        history["pages"] = [first, self.funding_page(dict(query, startTime=middle + 1), [])]
        self.assertEqual(drawdown_bound(**args)["status"], "KNOWN")
        for start in (middle, middle + 2):
            history["pages"] = [first, self.funding_page(dict(query, startTime=start), [])]
            self.assertEqual(drawdown_bound(**args)["status"], "UNKNOWN")

    def test_settlement_exactly_at_close_is_covered(self):
        args = self.funded_fixture()
        history = args["funding_history"]["ETH/USDT:USDT"]
        query = history["query"]
        trade = args["trades"][0]
        trade["close_date"] = "2026-11-12 00:01:00"
        args["orders"][1]["order_filled_date"] = trade["close_date"]
        history["result"][0]["fundingTime"] = query["endTime"]
        history["pages"] = [self.funding_page(query, history["result"])]
        self.assertEqual(drawdown_bound(**args)["funded_rounds"], 1)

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
