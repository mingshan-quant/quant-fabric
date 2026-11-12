"""Independent immutable as-of paper boundaries; no SDK, DB or venue access."""
import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from producer.paper_forward_comparison import ARMS, compare

START="2026-11-12T00:15:00+00:00"
END="2026-11-12T01:15:00+00:00"


def snapshot(at,*,closed=(0.,0.),open_=None,wallets=(1000.,1000.)):
    arms={}
    for i,arm in enumerate(ARMS):
        arms[arm]=dict(initial_wallet=wallets[i],closed_profit_abs=closed[i],
            open_positions=copy.deepcopy((open_ or {}).get(arm,[])),source_ref=f"TEST_CAPTURE/{at}/{arm}",
            cost_source=dict(complete=True,as_of=at,fee_source_ref="TEST_NATIVE_SIMULATION_FEES_AND_COMMISSION",
                funding_source_ref=f"TEST_NATIVE_FUNDING_ASOF/{at}"))
    return dict(as_of=at,price_at=at,price_timeframe="1m",prices={"ETH/USDT:USDT":2400.,"SOL/USDT:USDT":100.},
        price_source_ref=f"TEST_OBSERVED_COMMON_1M/{at}",arms=arms)


def position(total,*,rate=2400.):
    return dict(trade_id=6,pair="ETH/USDT:USDT",rate=rate,native_total_profit_abs=total)


class PaperComparison(unittest.TestCase):
    def test_normalizes_actual_start_equity_not_seed_or_closed_count(self):
        start=snapshot(START,closed=(100.,0.));end=snapshot(END,closed=(111.,10.))
        end["arms"][ARMS[0]]["closed_count"]=7;end["arms"][ARMS[1]]["closed_count"]=2
        original=copy.deepcopy((start,end));result=compare(start,end,registered_start=START)
        self.assertEqual(result["status"],"KNOWN")
        self.assertAlmostEqual(result["arms"][ARMS[0]]["relative_return"],.01)
        self.assertAlmostEqual(result["arms"][ARMS[1]]["relative_return"],.01)
        self.assertAlmostEqual(result["relative_return_difference"],0.)
        self.assertEqual(result["arms"][ARMS[0]]["start"]["net_equity"],1100.)
        self.assertEqual((start,end),original)
        self.assertEqual(result["promotion"],"NOT_EVALUATED")
        self.assertIn("SIMULATION",result["scope"]);self.assertIn("NOT_FROZEN",result["model_scope"])

    def test_partial_realized_is_in_native_total_once_not_added_or_omitted(self):
        first=position(12.);first.update(native_profit_abs=7.,native_realized_profit_abs=5.)
        last=position(15.);last.update(native_profit_abs=7.,native_realized_profit_abs=8.)
        start=snapshot(START,closed=(20.,0.),open_={ARMS[0]:[first]})
        end=snapshot(END,closed=(20.,0.),open_={ARMS[0]:[last]})
        result=compare(start,end)["arms"][ARMS[0]]
        self.assertEqual(result["start"]["net_equity"],1032.)
        self.assertEqual(result["end"]["net_equity"],1035.)
        self.assertEqual(result["net_change"],3.)
        self.assertEqual(result["start"]["open_positions"][0]["native_realized_profit_abs"],5.)

    def test_boundary_open_loss_and_closed_gain_are_both_accounted_without_second_fee(self):
        start=snapshot(START,open_={ARMS[0]:[position(-10.)]})
        end=snapshot(END,closed=(5.,0.),open_={ARMS[0]:[position(-3.)]})
        result=compare(start,end)["arms"][ARMS[0]]
        self.assertEqual((result["start"]["net_equity"],result["end"]["net_equity"]),(990.,1002.))
        self.assertAlmostEqual(result["relative_return"],12/990)

    def test_future_cost_snapshot_cannot_be_reused_for_initial_boundary(self):
        start,end=snapshot(START),snapshot(END)
        start["arms"][ARMS[0]]["cost_source"]=end["arms"][ARMS[0]]["cost_source"]
        result=compare(start,end)
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertIn("independent_asof_cost",result["arms"][ARMS[0]]["reason"])
        self.assertEqual(result["relative_return_difference"],"UNKNOWN")
        self.assertEqual(result["arms"][ARMS[1]]["status"],"KNOWN")

    def test_missing_cost_value_position_price_or_source_is_unknown_not_zero(self):
        for defect in ("cost","funding","value","price","source","empty_positions_missing"):
            with self.subTest(defect=defect):
                start=snapshot(START,open_={ARMS[0]:[position(1.)]});end=snapshot(END)
                arm=start["arms"][ARMS[0]]
                if defect=="cost":arm["cost_source"]["complete"]=False
                elif defect=="funding":arm["cost_source"]["funding_source_ref"]="UNKNOWN"
                elif defect=="value":del arm["open_positions"][0]["native_total_profit_abs"]
                elif defect=="price":arm["open_positions"][0]["rate"]=2401.
                elif defect=="source":arm["source_ref"]=""
                else:del arm["open_positions"]
                self.assertEqual(compare(start,end)["status"],"UNKNOWN")

    def test_delayed_actual_capture_is_reported_never_relabelled_as_registered_start(self):
        at="2026-11-12T00:15:08+00:00";start=snapshot(at);start["price_at"]=START
        result=compare(start,snapshot(END),registered_start=START)
        self.assertEqual(result["start_capture_delay_seconds"],8.)
        self.assertEqual(result["boundaries"]["start"]["as_of"],at)
        self.assertEqual(result["boundaries"]["start"]["mark_lag_seconds"],8.)

    def test_earlier_boundary_cannot_stand_in_for_registered_window(self):
        result=compare(snapshot("2026-11-12T00:14:59Z"),snapshot(END),registered_start=START)
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertEqual(result["reason"],"boundary_before_registered_window")

    def test_invalid_time_nonfinite_duplicate_or_wallet_change_not_comparable(self):
        for defect in ("clock","price_time","timeframe","nan","wallet","duplicate","overflow"):
            start,end=snapshot(START),snapshot(END)
            if defect=="clock":end["as_of"]=START
            elif defect=="price_time":start["price_at"]=END
            elif defect=="timeframe":start["price_timeframe"]="1h"
            elif defect=="nan":start["arms"][ARMS[0]]["closed_profit_abs"]=float("nan")
            elif defect=="wallet":end["arms"][ARMS[0]]["initial_wallet"]=2000.
            elif defect=="duplicate":start["arms"][ARMS[0]]["open_positions"]=[position(1.),position(1.)]
            else:
                for value in (start,end):value["arms"][ARMS[0]]["initial_wallet"]=1e308
                end["arms"][ARMS[0]].update(closed_profit_abs=-1e308,open_positions=[position(-1e308)])
            with self.subTest(defect=defect):self.assertEqual(compare(start,end)["status"],"UNKNOWN")


if __name__=="__main__":unittest.main()
