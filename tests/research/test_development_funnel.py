import hashlib
import json
import unittest

import numpy as np

from core.producer import development_funnel as F
from tools import vec_panel_screen as V


def pin(name):
    return hashlib.sha256(name.encode()).hexdigest()


def receipt(family="momentum", values=(3., 2., 1.), *, null=(0., 1., 2.), suffix="", effective=()):
    rows = [dict(id=pin(family + str(i) + suffix), expr="expr_" + str(i), family=family,
                 rebalance=24, quantile=.2, status="COMPLETE", redundancy="NEW", net_usdt=v)
            for i, v in enumerate(values)]
    fam = dict(family=family, best=dict(id=rows[0]["id"]), p=.5, survives_fdr=False)
    if null is not None:
        fam["null"] = list(null)
    spec = dict(capital=100., window=["2025-01-01", "2025-04-01"], pool=["A", "B"])
    data = dict(block_id=pin(family + suffix), spec=spec, input_fingerprint=pin("input"), status="DONE",
                output=dict(rows=rows, families=[fam], draws=3), effective_ids=list(effective))
    raw = json.dumps(data, separators=(",", ":")).encode()
    line = {key: data[key] for key in ("block_id", "spec", "input_fingerprint", "status")}
    line.update(receipt_sha256=hashlib.sha256(raw).hexdigest(), p=.5, finished_utc="2026-12-03T00:00:00Z")
    return line, raw


def panel(T=97, N=4):
    ms = np.arange(T, dtype=np.int64) * V.HOUR
    opn = np.full((T, N), 100.)
    sig = np.tile(np.arange(N, dtype=float), (T, 1))
    ok = np.ones_like(opn, dtype=bool)
    funding = [(np.array([25 * V.HOUR], dtype=np.int64), np.array([.001]), np.array([100.]))
               for _ in range(N)]
    return ms, opn, opn.copy(), np.ones_like(opn), funding, sig, ok


def filters(symbol, at):
    return dict(source_sha256=pin("filters"), valid_from_ms=0, valid_until_ms=1000 * V.HOUR,
                step_size="0.000000001", min_qty="0", min_notional="0")


class Selection(unittest.TestCase):
    def test_non_by_nonbest_coordinates_reach_fine_without_qualification(self):
        out = F.select_for_fine([receipt()], per_family_k=3)
        self.assertEqual(len(out["current"]), 3)
        self.assertTrue(all(not r["original_family_survives_fdr"] for r in out["current"]))
        self.assertTrue(all(not r["original_statistically_effective"] for r in out["current"]))
        self.assertTrue(all(r["qualification"] == "NOT_GRANTED" for r in out["current"]))

    def test_per_family_k_drains_after_real_consumption_not_lifetime_cap(self):
        source = [receipt(), receipt("reversal")]
        first = F.select_for_fine(source, per_family_k=1)
        self.assertEqual({r["family"] for r in first["current"]}, {"momentum", "reversal"})
        ids = [r["question_id"] for r in first["current"]]
        second = F.select_for_fine(source, per_family_k=1, delivered=ids)
        self.assertEqual(len(second["current"]), 2)
        self.assertFalse(set(ids) & {r["question_id"] for r in second["current"]})
        third = F.select_for_fine(source, per_family_k=3, delivered=ids,
                                 running=[r["question_id"] for r in second["current"]])
        self.assertEqual(len(third["current"]), 2)

    def test_missing_null_does_not_invent_score_or_block_fine(self):
        out = F.select_for_fine([receipt(null=None)], per_family_k=3)
        self.assertEqual(len(out["current"]), 3)
        unknown = [r for r in out["current"] if r["allocation_score"]["status"] == "UNKNOWN"]
        self.assertEqual(len(unknown), 2)
        self.assertTrue(all("score" not in r["allocation_score"] for r in unknown))

    def test_unknown_draws_not_treated_as_nonexceedances(self):
        score = F.family_tail_score(dict(net_usdt=4., id="x"), dict(null=[0., None]), 9)
        self.assertEqual(score["p_lower"], .1)
        self.assertEqual(score["p_upper"], .9)

    def test_bounded_liquidation_outcomes_are_conservative(self):
        score = F.family_tail_score(dict(net_usdt=2., net_usdt_high=5., id="x"),
                                    dict(null=[[1., 4.], [6., 7.], None]), 3)
        self.assertEqual(score["p_lower"], .5)
        self.assertEqual(score["p_upper"], 1.)

    def test_original_upper_bound_does_not_become_exact_p(self):
        score = F.family_tail_score(dict(net_usdt=4., id="x"),
             dict(best=dict(id="x"), p=.1, p_upper_bound=True, p_low=.01, p_high=.1), 99)
        self.assertEqual((score["p_lower"], score["p_upper"]), (.01, .1))

    def test_statistical_unknown_family_does_not_block_complete_coordinates(self):
        line, raw = receipt()
        data = json.loads(raw)
        line.update(status="WAIT", wait_reason="VERDICT_UNKNOWN")
        data.update(status="WAIT", wait_reason="VERDICT_UNKNOWN")
        data["output"].update(schema="QF_ALPHA_FACTORY_V1")
        data["output"]["families"][0].update(status="SCREENED", verdict="UNKNOWN", p=None, null=[None] * 3)
        raw = json.dumps(data, separators=(",", ":")).encode()
        line["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
        out = F.select_for_fine([(line, raw)], per_family_k=3)
        self.assertEqual(len(out["current"]), 3)
        self.assertTrue(all(r["coarse_status"] == "WAIT" for r in out["current"]))
        line["wait_reason"] = data["wait_reason"] = "UNCOVERED"
        raw = json.dumps(data, separators=(",", ":")).encode()
        line["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
        self.assertEqual(F.select_for_fine([(line, raw)], per_family_k=3)["current"], [])

    def test_bad_receipt_does_not_invalidate_unrelated_family(self):
        line, raw = receipt()
        out = F.select_for_fine([(line, raw + b" "), receipt("reversal")], per_family_k=1)
        self.assertEqual(len(out["receipt_errors"]), 1)
        self.assertEqual([r["family"] for r in out["current"]], ["reversal"])

    def test_changed_line_input_binding_rejected(self):
        line, raw = receipt()
        line["input_fingerprint"] = pin("changed")
        out = F.select_for_fine([(line, raw)], per_family_k=1)
        self.assertEqual(out["current"], [])
        self.assertEqual(out["receipt_errors"][0]["reason"], "receipt_binding:input_fingerprint")

    def test_same_question_not_resubmitted_under_duplicate_receipt(self):
        out = F.select_for_fine([receipt(), receipt()], per_family_k=10)
        self.assertEqual(len(out["current"]), 3)
        self.assertEqual(out["counts"]["duplicate_scientific_question"], 3)

    def test_different_scientific_identity_not_capped_with_old_family(self):
        out = F.select_for_fine([receipt(), receipt(suffix="changed-window")], per_family_k=10)
        self.assertEqual(len(out["current"]), 6)

    def test_coarse_negative_not_false_rejected_before_turnover_recheck(self):
        out = F.select_for_fine([receipt(values=(-1., -2.))], per_family_k=2)
        self.assertEqual(len(out["current"]), 2)


class Middle(unittest.TestCase):
    def run_model(self, *, tracing=False, fee=10., funding=None, changes=False):
        ms, opn, close, qvol, source, sig, ok = panel()
        if changes:
            opn[:, 0] = np.linspace(100., 103., len(ms))
            opn[:, -1] = np.linspace(100., 106., len(ms))
            sig[48:] *= -1
        stats, orders = {}, []
        out = V.run(ms, opn, close, qvol, source if funding is None else funding,
                    kind="mom", L=1, skip=0, R=24, q=.25, start=0, end=96,
                    capital=1000., fee_bps=fee, min_n=2, sig=sig, ok=ok,
                    cost_known=np.ones_like(ok), verified_settlement_marks=True,
                    fees=V.TURNOVER, stats=stats, order_trace=orders if tracing else None)
        return out, stats, orders

    def test_trace_does_not_change_original_result_or_old_stats(self):
        for changes in (False, True):
            for fee in (0., 10., 30.):
                old, a, _ = self.run_model(fee=fee, changes=changes)
                traced, b, _ = self.run_model(tracing=True, fee=fee, changes=changes)
                self.assertEqual(old, traced)
                self.assertEqual(a, {k: b[k] for k in a})

    def test_trace_cost_and_funding_conserve_original_net(self):
        out, stats, orders = self.run_model(tracing=True, changes=True)
        traced_fees = sum(abs(o["quantity"]) * o["price"] * .001 for o in orders)
        self.assertAlmostEqual(traced_fees, stats["fees_usdt"], places=10)
        self.assertAlmostEqual(out[0], stats["gross_usdt"] - stats["fees_usdt"] - stats["funding_paid_usdt"], places=10)

    def test_unchanged_quantity_not_charged_new_entry_every_period(self):
        _, stats, orders = self.run_model(tracing=True, fee=0.)
        self.assertEqual(len(orders), 4)  # two initial and two final, no rebalance orders
        self.assertEqual(stats["continued_legs"], 6)

    def test_minimum_applies_net_order_and_does_not_round_up(self):
        order = dict(time_ms=1, column=0, price=100., quantity=.1)
        zero = F.audit_order_filters([dict(order, quantity=0)], ["A"], lambda *_: None)
        self.assertEqual(zero["status"], "PASS_MODEL_AMOUNTS")
        self.assertEqual(zero["checked_orders"], 0)
        self.assertEqual(zero["zero_quantity_orders"], 1)
        tiny = F.audit_order_filters([dict(order, quantity=.01)], ["A"],
                    lambda *args: dict(filters(*args), min_notional="5"))
        self.assertEqual(tiny["status"], "UNKNOWN")
        self.assertIn("below_minimum", tiny["problems"][0]["reason"])

    def test_same_clock_close_reopen_cannot_disappear_under_minimum(self):
        order = dict(time_ms=1, column=0, price=100., quantity=.01, kind="EXIT")
        reopened = dict(order, quantity=-.01, kind="ENTRY")
        out = F.audit_order_filters([order, reopened], ["A"],
                    lambda *args: dict(filters(*args), min_notional="5"))
        self.assertEqual(out["status"], "UNKNOWN")
        self.assertEqual(len(out["problems"]), 2)

    def test_current_filters_do_not_rewrite_historical_metadata(self):
        result = F.audit_order_filters([dict(time_ms=1, column=0, price=100., quantity=1.)], ["A"],
                                      lambda *args: dict(filters(*args), valid_from_ms=2))
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["problems"][0]["reason"], "filter_point_in_time")

    def test_missing_funding_not_zero(self):
        ms, opn, close, qvol, funding, sig, ok = panel()
        out = F.middle_screen(ms, opn, close, qvol, funding, symbols=list("ABCD"), signal=sig,
            available=ok, start=0, end=96, rebalance=24, quantile=.25, capital=1000., fee_bps=1., min_n=2,
            cost_known=None, verified_settlement_marks=True, filters_at=filters, fee_source=dict(sha256=pin("fee")))
        self.assertEqual(out["status"], "UNKNOWN")
        self.assertEqual(out["reason"], "funding_coverage_or_settlement_marks")

    def test_middle_doubles_quote_once_and_never_claims_real_net(self):
        ms, opn, close, qvol, funding, sig, ok = panel()
        out = F.middle_screen(ms, opn, close, qvol, funding, symbols=list("ABCD"), signal=sig,
            available=ok, start=0, end=96, rebalance=24, quantile=.25, capital=1000., fee_bps=10., min_n=2,
            cost_known=ok, verified_settlement_marks=True, filters_at=filters, fee_source=dict(sha256=pin("fee")))
        original, _, _ = self.run_model(fee=20.)
        self.assertEqual(out["model_net_usdt"], original[0])
        self.assertIsNone(out["executable_net_usdt"])
        self.assertEqual(out["qualification"], "NOT_GRANTED")
        self.assertEqual(out["fee_kind"], "QUOTED_SCHEDULE_ESTIMATE_NOT_FILL")

    def test_funding_long_and_short_signs_exact_event_not_ffill(self):
        ms, opn, close, qvol, funding, sig, ok = panel()
        # long D pays one 1% event, short A receives nothing; no artificial hourly copies.
        zero = (np.array([], dtype=np.int64), np.array([]), np.array([]))
        funding = [zero, zero, zero, (np.array([25 * V.HOUR]), np.array([.01]), np.array([100.]))]
        out, stats, _ = self.run_model(tracing=True, fee=0., funding=funding)
        self.assertGreater(stats["funding_paid_usdt"], 0)
        self.assertAlmostEqual(out[0], -stats["funding_paid_usdt"], places=10)
        reversed_funding = [funding[3], zero, zero, zero]
        out2, stats2, _ = self.run_model(tracing=True, fee=0., funding=reversed_funding)
        self.assertLess(stats2["funding_paid_usdt"], 0)
        self.assertGreater(out2[0], 0)


if __name__ == "__main__":
    unittest.main()
