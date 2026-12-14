"""Synthetic positive and negative cases for the read-only trial ledger shadow (#1315 W7)."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import trial_ledger_shadow as T

DAY = "2026-12-11"


def row(attempt, block, status="DONE", when=DAY + "T03:00:00Z", gen="grammar:activity:277", **extra):
    counts = dict(coordinates=4, effective_tests=3, net_new_effective=2, independent_clusters=2, survivors_fdr=0)
    value = dict(block_id=block, spec=dict(generator=gen), status=status, wait_reason=None, error=None,
                 counts=counts if status == "DONE" else dict.fromkeys(counts, 0), finished_utc=when)
    if status == "DONE":
        value["confirmed"] = True
    if attempt is not None:
        value["attempt_start"] = dict(attempt_id=attempt, block_id=block, schema="QF_RESEARCH_BLOCK_RUN_V1_ATTEMPT")
    value.update(extra)
    return value


def enc(*rows):
    return [json.dumps(r).encode() + b"\n" for r in rows]


class TestTrialLedgerShadow(unittest.TestCase):
    def test_history_shape_keeps_missing_stage_detail_visible(self):
        lines = enc(row("a1", "b1"), row("a2", "b2", gen="xs_grid", confirmed=False),
                    row("a3", "b3", when="2026-12-12T00:00:01Z"))
        out = T.replay(lines, DAY)
        json.dumps(out)
        totals = out["totals"]
        self.assertEqual((totals["rows"], totals["blocks"]), (2, 2))
        self.assertEqual(totals["by_channel"], {"grammar": {"DONE": 1}, "xs_grid": {"DONE": 1}})
        self.assertEqual(totals["by_generator"]["grammar:activity:277"], {"DONE": 1})
        self.assertEqual(totals["counts_sum"],
                         dict(coordinates=8, effective_tests=6, net_new_effective=4, survivors_fdr=0))
        self.assertEqual(totals["independent_clusters"], dict(additive_across_blocks=False, reported=2, max=2))
        self.assertEqual(totals["appearances"]["terminal"]["coverage"], {"MISSING": 2})
        self.assertEqual(totals["appearances"]["first_stage"]["by_family"], {})
        self.assertEqual(totals["first_stage_gaps"], {"confirmed_without_detail": 1})
        self.assertEqual(out["observed"]["day_coverage"], "UNKNOWN")
        self.assertTrue(out["gaps"]["failures_observed_only"])
        self.assertFalse(out["gaps"]["claims_complete"])

    def test_new_fields_errors_waits_retries_and_stage_appearances(self):
        app = dict(coverage="COMPLETE", by_family={"mom": {"COMPLETE": 4}}, unscored_by_family={},
                   scored_negative_by_family={"mom": 1}, redundant_by_family={})
        empty = dict(app, coverage="UNKNOWN", by_family={}, scored_negative_by_family={})
        out = T.replay(enc(
            row("n1", "b1", coordinate_appearances=app, first_stage_coordinate_appearances=app),
            row("n2", "b2", status="ERROR", error="INTERRUPTED", attempt_outcome="INTERRUPTED"),
            row("n3", "b3", status="WAIT", wait_reason="SYMBOLS", gen="alpha:funding",
                coordinate_appearances={"by_family": {"mom": {"X": -1}}}),
            row("n4", "b1", status="ERROR", error="ValueError:x", when=DAY + "T05:00:00Z",
                coordinate_appearances=empty)), DAY)
        totals = out["totals"]
        self.assertEqual(totals["by_status"], {"DONE": 1, "ERROR": 2, "WAIT": 1})
        self.assertEqual(totals["by_channel"], {"grammar": {"DONE": 1, "ERROR": 2}, "alpha": {"WAIT": 1}})
        self.assertEqual(totals["failures_and_unfinished"],
                         dict(error=2, error_interrupted=1, wait_by_reason={"SYMBOLS": 1}))
        self.assertEqual(out["attempts"], dict(accepted=4, first=3, retry=1, retry_order_unknown=0))
        terminal, first = totals["appearances"]["terminal"], totals["appearances"]["first_stage"]
        self.assertEqual(terminal["coverage"], {"COMPLETE": 1, "MISSING": 1, "MALFORMED": 1, "UNKNOWN": 1})
        self.assertEqual(terminal["by_family"], {"mom": {"COMPLETE": 4}})
        self.assertEqual(terminal["scored_negative_by_family"], {"mom": 1})
        self.assertEqual((first["coverage"], first["by_family"]), ({"COMPLETE": 1, "MISSING": 3}, {"mom": {"COMPLETE": 4}}))
        self.assertEqual(totals["first_stage_gaps"], {"unknown_whether_run": 3})
        self.assertEqual(totals["counts_sum"],
                         dict(coordinates=4, effective_tests=3, net_new_effective=2, survivors_fdr=0))
        self.assertEqual(totals["counts_unknown_rows"], {})

    def test_repeats_conflicts_unkeyed_undated_and_malformed_stay_separate(self):
        good = enc(row("a1", "b1"), row("a2", "b2"))
        once = T.replay(good, DAY)
        twice = T.replay(iter(good + good + [json.dumps(row("a1", "b1"), indent=1).encode()]), DAY)
        self.assertEqual(twice["totals"], once["totals"])
        self.assertEqual(twice["input"]["repeated_deliveries"], 3)
        self.assertEqual(once["attempts"], dict(accepted=2, first=2, retry=0, retry_order_unknown=0))
        bad = [b"{bad\n", b'{"a":1,"a":2}\n', b'{"p": NaN}\n', b"[1]\n", b"\xff\n", "not bytes"]
        out = T.replay(good + enc(row("a1", "b1", status="ERROR", error="x"), row(None, "b2"),
                                  row("a5", "b5", when=DAY + " 03:00:00"), row("a6", "b6", when=None)) + bad, DAY)
        self.assertEqual(out["totals"]["by_status"], {"DONE": 1})
        self.assertEqual(out["attempts"], dict(accepted=1, first=0, retry=0, retry_order_unknown=1))
        conflict, = out["conflicts"]["on_day_or_undated"]
        self.assertEqual((conflict["attempt_id"], len(conflict["versions"])), ("a1", 2))
        self.assertEqual(out["unverified"]["rows"], 1)
        self.assertEqual(out["unverified"]["reasons"], {"NO_ATTEMPT_ID": 1})
        self.assertEqual(out["unverified"]["ledger"]["by_status"], {"DONE": 1})
        self.assertEqual(sorted(r["attempt_id"] for r in out["undated"]["rows"]), ["a5", "a6"])
        self.assertEqual(len(out["input"]["malformed"]), 6)
        reasons = " ".join(m["reason"] for m in out["input"]["malformed"])
        for needle in ("duplicate_key", "non_finite_number", "line_not_object", "UnicodeDecodeError", "line_not_bytes"):
            self.assertIn(needle, reasons)
        self.assertIsNone(out["input"]["malformed"][-1]["sha256"])

    def test_strict_day_utc_basis_and_unsealed_days(self):
        for bad in ("2026-12-1", "20261211", "2026-02-30", None):
            with self.assertRaises(ValueError):
                T.replay([], bad)
        forward = enc(row("a1", "b1"), row("a3", "b3", when="2026-12-12T00:00:01Z"))
        self.assertEqual(T.replay(forward, DAY)["observed"]["day_coverage"], "UNKNOWN")
        backward = T.replay(forward[::-1], DAY)["observed"]
        self.assertEqual((backward["delivery_order_monotone"], backward["day_coverage"]), (False, "UNKNOWN"))
        open_day = T.replay(forward[:1], DAY)["observed"]
        self.assertEqual((open_day["day_position"], open_day["day_coverage"]), ("WITHIN", "UNKNOWN"))
        after = T.replay(forward[:1], "2026-12-12")
        self.assertEqual((after["observed"]["day_position"], after["totals"]["rows"]), ("AFTER_LAST", 0))
        self.assertEqual(T.replay([], DAY)["observed"]["day_position"], "NO_DATED_ROWS")
        tokyo = enc(row("a7", "b7", when="2026-12-12T08:00:00+09:00"))
        self.assertEqual(T.replay(tokyo, DAY)["totals"]["rows"], 1)
        self.assertEqual(T.replay(tokyo, "2026-12-12")["totals"]["rows"], 0)

    def test_later_rows_bound_the_input_range_but_never_seal_a_day(self):
        tenth, twelfth = row("a0", "b0", when="2026-12-10T03:00:00Z"), row("a2", "b2", when="2026-12-12T03:00:00Z")
        gap = T.replay(enc(tenth, twelfth), DAY)
        observed = gap["observed"]
        self.assertEqual((observed["first_day"], observed["last_day"], observed["day_position"]),
                         ("2026-12-10", "2026-12-12", "WITHIN"))
        self.assertEqual((observed["day_coverage"], gap["totals"]["rows"]), ("UNKNOWN", 0))
        between = dict(malformed=[b"{bad\n"], undated=enc(row("u1", "bu", when=None)),
                       conflict=enc(row("c1", "bc"), row("c1", "bc", status="ERROR", error="x")),
                       unkeyed=enc(row(None, "bk")))
        for name, middle in between.items():
            with self.subTest(name):
                out = T.replay(enc(row("a1", "b1")) + middle + enc(twelfth), DAY)
                self.assertTrue(out["observed"]["delivery_order_monotone"])
                self.assertEqual(out["observed"]["day_coverage"], "UNKNOWN")
                self.assertEqual(T.replay(enc(row("a1", "b1")) + middle + enc(twelfth), DAY), out)

    def test_unrepresentable_utc_instant_stays_undated(self):
        edge = ("0001-01-01T00:00:00+09:00", "9999-12-31T23:59:59-09:00")
        out = T.replay(enc(row("o1", "bo1", when=edge[0]), row("o2", "bo2", when=edge[1]),
                           row(None, "bo3", when=edge[0]), row("a1", "b1")), DAY)
        self.assertEqual([(r["attempt_id"], r["reason"]) for r in out["undated"]["rows"]],
                         [("o1", "FINISHED_UTC_MISSING_OR_INVALID"), ("o2", "FINISHED_UTC_MISSING_OR_INVALID"),
                          (None, "NO_ATTEMPT_ID")])
        self.assertEqual((out["totals"]["rows"], out["observed"]["first_day"], out["observed"]["last_day"]),
                         (1, DAY, DAY))
        self.assertEqual(out["attempts"], dict(accepted=1, first=1, retry=0, retry_order_unknown=0))

    def test_done_terminal_complete_must_match_counted_coordinates(self):
        two = dict(coverage="COMPLETE", by_family={"mom": {"COMPLETE": 2}}, unscored_by_family={},
                   scored_negative_by_family={"mom": 1}, redundant_by_family={})
        one = dict(coordinates=1, effective_tests=1, net_new_effective=0, independent_clusters=1, survivors_fdr=0)
        out = T.replay(enc(
            row("k1", "b1", counts=one, coordinate_appearances=two, first_stage_coordinate_appearances=two),
            row("k2", "b2", status="WAIT", wait_reason="SYMBOLS", coordinate_appearances=two),
            row("k3", "b3", status="ERROR", error="x", coordinate_appearances=two),
            row("k4", "b4", counts=dict(one, coordinates=2), coordinate_appearances=two)), DAY)
        terminal, first = out["totals"]["appearances"]["terminal"], out["totals"]["appearances"]["first_stage"]
        self.assertEqual(terminal["coverage"], {"CONTRADICTS_COUNTS": 1, "COMPLETE": 3})
        self.assertEqual(terminal["by_family"], {"mom": {"COMPLETE": 6}})
        self.assertEqual(terminal["scored_negative_by_family"], {"mom": 3})
        self.assertEqual(first["coverage"], {"COMPLETE": 1, "MISSING": 3})
        self.assertEqual(first["by_family"], {"mom": {"COMPLETE": 2}})
        self.assertEqual(out["totals"]["counts_sum"]["coordinates"], 3)


class TestReconcileDay(unittest.TestCase):
    """Synthetic blocks.jsonl -> receipts -> ids.txt chains for reconcile_day (#1315 W7 second slice)."""
    names = {}  # real attempt_id -> short test label

    @staticmethod
    def g(n, family, net, redundancy="NEW", status="COMPLETE"):
        return dict(id=format(n, "064x"), expr="e%d" % n, rebalance="1h", family=family, status=status,
                    net_usdt=net, redundancy=redundancy)

    @staticmethod
    def factory(rows):
        """alpha_factory's QF_ALPHA_FACTORY_V1 output for one rebalance; every family screened, none surviving."""
        families = [dict(family=f, status="SCREENED", verdict="NOT", survives_fdr=False)
                    for f in dict.fromkeys(r["family"] for r in rows)]
        effective = [r["id"] for r in rows if r["redundancy"] == "NEW" and r["status"] == "COMPLETE"]
        status = [r["status"] for r in rows]
        counts = dict(expressions=len(rows), coordinates=len(rows), complete=status.count("COMPLETE"),
                      redundant=sum(r["redundancy"] == "REDUNDANT" for r in rows),
                      incomplete=status.count("INCOMPLETE"), no_rebalance=status.count("NO_REBALANCE"),
                      families=len(families), screened=len(families), survivors_fdr=0, effective_tests=len(effective))
        return dict(schema="QF_ALPHA_FACTORY_V1", scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED",
                    rebalances=["1h"], rows=list(rows), families=families, counts=counts, effective_ids=effective)

    @staticmethod
    def ids(*numbers):
        return b"".join(format(n, "064x").encode() + b"\n" for n in numbers)

    @classmethod
    def chain(cls, attempt, block, status="DONE", eff=(), new=(), rows=None, first=None, gen="grammar:activity:277",
              when=DAY + "T03:00:00Z"):
        import hashlib
        rows = [cls.g(n, "mom", 1.0) for n in eff] if rows is None else list(rows)
        line = row(attempt, block, status=status, when=when, gen=gen, input_fingerprint="fp:" + attempt,
                   error="ValueError:x" if status == "ERROR" else None)
        start = dict(block_id=block, schema="QF_RESEARCH_BLOCK_RUN_V1_ATTEMPT", started_utc=attempt)
        key = hashlib.sha256(json.dumps(dict(start, spec=line["spec"]), sort_keys=True,
                                        separators=(",", ":")).encode()).hexdigest()
        line["attempt_start"] = dict(start, attempt_id=key)
        cls.names[key] = attempt
        if status == "DONE":
            line.update(confirmed=first is not None, counts=dict(coordinates=len(rows), effective_tests=len(eff),
                        net_new_effective=len(new), survivors_fdr=0,
                        independent_clusters=len({r["expr"] for r in rows if int(r["id"], 16) in eff})))
        rec = dict(schema="QF_RESEARCH_BLOCK_RUN_V1_RECEIPT", scope="COARSE_RESEARCH_ONLY", qualification="NOT_GRANTED",
                   first_stage=first, output=cls.factory(rows) if status == "DONE" else {},
                   **{k: line[k] for k in ("block_id", "spec", "status", "wait_reason", "error",
                                            "input_fingerprint", "attempt_start")})
        if status == "DONE":
            rec.update(effective_ids=[format(n, "064x") for n in eff], net_new_ids=[format(n, "064x") for n in new])
        raw = json.dumps(rec).encode()
        line["receipt_sha256"] = hashlib.sha256(raw).hexdigest()
        return line, raw

    def test_retry_after_failure_repeats_and_extra_ids_verify_without_overclaiming(self):
        fail, f_raw = self.chain("a1", "b1", status="ERROR")
        retry, r_raw = self.chain("a2", "b1", eff=(1, 2), new=(1, 2), when=DAY + "T04:00:00Z",
                                  rows=(self.g(1, "mom", 1.0), self.g(2, "mom", 1.0), self.g(4, "mom", -2.0, "REDUNDANT")))
        other, o_raw = self.chain("a3", "b2", eff=(2, 2, 3), new=(3,), first=dict(screened=9),
                                  rows=(self.g(2, "vol", 1.0), self.g(2, "vol", 1.0), self.g(3, "vol", 1.0),
                                        self.g(5, "vol", None, status="INCOMPLETE")))
        later, _ = self.chain("a9", "b9", when="2026-12-12T01:00:00Z")
        lines = enc(fail, retry, other, later)
        receipts = {r["receipt_sha256"]: raw for r, raw in ((fail, f_raw), (retry, r_raw), (other, o_raw))}
        out = T.reconcile_day(iter(lines + lines), DAY, receipts, self.ids(1, 2, 3, 9))
        json.dumps(out)
        self.assertEqual([(self.names[a["attempt_id"]], a["order"], a["status"], a["check"]) for a in out["attempts"]],
                         [("a1", "first", "ERROR", "VERIFIED"), ("a2", "retry", "DONE", "VERIFIED"),
                          ("a3", "first", "DONE", "VERIFIED")])
        self.assertEqual((out["summary"]["total"], out["summary"]["verified"]), (3, 3))
        ids = out["ids"]
        self.assertEqual((ids["unique"], ids["in_several_attempts"], ids["intra_attempt_duplicates"],
                          ids["net_new_credits"], ids["effective_without_credit_today"]), (3, 1, 1, 3, 0))
        self.assertEqual((out["ids_file"]["lines"], out["ids_file"]["lines_not_matching_day_receipts"]), (4, 1))
        coords = out["coordinates"]
        self.assertEqual(coords["by_family"], {"mom": {"COMPLETE": 3}, "vol": {"COMPLETE": 3, "INCOMPLETE": 1}})
        self.assertEqual((coords["rows"], ids["verified"]),
                         (dict(observed=7, verified=7), dict(attempts=2, effective=5, net_new_credits=3)))
        self.assertEqual((coords["scored_negative_by_family"], coords["redundant_by_family"],
                          coords["unscored_by_family"]), ({"mom": 1}, {"mom": 1}, {"vol": 1}))
        self.assertEqual(coords["first_stage"], {"NOT_RECORDED": 2, "UNKNOWN_SUMMARY_ONLY": 1})
        self.assertEqual(out["replay"]["input"]["repeated_deliveries"], 4)
        self.assertFalse(out["gaps"]["claims_complete"])

    def test_missing_swapped_recounted_double_credit_and_absent_ids_never_verify(self):
        lost, _ = self.chain("c1", "b1", eff=(1,), new=(1,))
        tampered, t_raw = self.chain("c2", "b2", eff=(2,), new=(2,))
        owner, w_raw = self.chain("c3", "b3", eff=(7, 8), new=(7, 8))
        borrow, _ = self.chain("c4", "b4", eff=(7, 8), new=(7, 8))
        recount, c_raw = self.chain("c5", "b5", eff=(7,), new=(7,))
        borrow["receipt_sha256"] = owner["receipt_sha256"]
        recount["counts"]["net_new_effective"] = 5
        receipts = {tampered["receipt_sha256"]: t_raw + b" ", owner["receipt_sha256"]: w_raw,
                    recount["receipt_sha256"]: c_raw}
        out = T.reconcile_day(enc(lost, tampered, owner, borrow, recount), DAY, receipts, self.ids(1, 2, 7))
        json.dumps(out)
        issues = {self.names[a["attempt_id"]]: set(a["issues"]) for a in out["attempts"]}
        self.assertEqual(issues["c1"], {"RECEIPT_MISSING"})
        self.assertEqual(issues["c2"], {"RECEIPT_SHA256_MISMATCH"})
        self.assertEqual(issues["c3"], {"RECEIPT_SHARED_BY_ATTEMPTS", "NET_NEW_ALSO_CREDITED_BY_ANOTHER_ATTEMPT",
                                        "EFFECTIVE_IDS_MISSING_FROM_IDS_FILE"})
        self.assertTrue({"RECEIPT_SHARED_BY_ATTEMPTS", "RECEIPT_BINDING:block_id"} <= issues["c4"])
        self.assertEqual(issues["c5"], {"COUNT_MISMATCH:net_new_effective", "NET_NEW_ALSO_CREDITED_BY_ANOTHER_ATTEMPT"})
        self.assertEqual((out["summary"]["total"], out["summary"]["verified"]), (5, 0))
        self.assertNotIn("ids", out["attempts"][3])
        self.assertEqual((out["ids"]["credited_more_than_once"], out["ids_file"]["credited_missing"]), (1, 1))
        self.assertEqual(out["ids_file"]["lines_not_matching_day_receipts"], 2)

    def test_bad_ids_file_unsupported_output_and_cross_day_conflict_stay_unknown(self):
        done, raw = self.chain("d1", "b1", eff=(0xabc,), new=(0xabc,), gen="xs_grid", rows=(self.g(0xabc, "mom", 1.0),))
        clash, _ = self.chain("d2", "b2", when="2026-12-12T01:00:00Z")
        lines = enc(done, clash, dict(clash, status="WAIT", finished_utc=DAY + "T05:00:00Z"))
        receipts, good = {done["receipt_sha256"]: raw}, self.ids(0xabc)
        ok = T.reconcile_day(lines, DAY, receipts, good)
        self.assertEqual([(self.names[a["attempt_id"]], a["check"]) for a in ok["attempts"]], [("d1", "VERIFIED")])
        self.assertEqual((ok["attempts"][0]["coordinates"]["coverage"], ok["coordinates"]["by_family"]),
                         ("UNKNOWN_UNSUPPORTED", {}))
        self.assertEqual(self.names[ok["replay"]["conflicts"]["on_day_or_undated"][0]["attempt_id"]], "d2")
        for bad in (good[:-1], good.upper(), good + b"zz\n", good + b"\n", good[:-1] + good, "text", b"\r\n"):
            with self.subTest(bad=bad[:8]):
                out = T.reconcile_day(lines, DAY, receipts, bad)
                self.assertEqual(out["ids_file"]["status"], "MALFORMED")
                attempt, = out["attempts"]
                self.assertEqual((attempt["check"], attempt["unknown"]), ("UNKNOWN", ["IDS_FILE_UNUSABLE"]))
                self.assertEqual(out["summary"]["verified"], 0)
        empty = T.reconcile_day(lines, DAY, receipts, b"")
        self.assertEqual(empty["attempts"][0]["issues"], ["EFFECTIVE_IDS_MISSING_FROM_IDS_FILE"])

    def test_exact_protocol_rebuilt_ids_counts_and_ids_file_lines_or_no_verify(self):
        import copy
        import hashlib
        rows = (self.g(1, "mom", 1.0), self.g(2, "mom", -1.0), self.g(3, "mom", 1.0, "REDUNDANT"),
                self.g(4, "mom", 0.0, status="NO_REBALANCE"))
        base, raw = self.chain("e1", "b1", eff=(1, 2), new=(2,), rows=rows)

        def run(mutate=lambda x, r: None, ids=self.ids(1, 2, 0x99)):
            line, rec = copy.deepcopy(base), json.loads(raw)
            mutate(line, rec)
            data = json.dumps(rec).encode()
            line["receipt_sha256"] = hashlib.sha256(data).hexdigest()
            out = T.reconcile_day(enc(line), DAY, {line["receipt_sha256"]: data}, ids)
            return out, out["attempts"][0]

        def swap(line, rec):
            for ids in (rec["effective_ids"], rec["net_new_ids"], rec["output"]["effective_ids"]):
                ids[-1] = format(0x99, "064x")

        out, ok = run()
        self.assertEqual((ok["check"], ok["coordinates"], out["coordinates"]["rows"]),
                         ("VERIFIED", dict(coverage="COMPLETE", rows=4), dict(observed=4, verified=4)))
        self.assertEqual(out["coordinates"]["by_family"], {"mom": {"COMPLETE": 3, "NO_REBALANCE": 1}})
        cases = dict(
            other_receipt=(lambda x, r: r.update(schema="OTHER_RECEIPT"), "RECEIPT_SCHEMA"),
            wrong_scope=(lambda x, r: r.update(scope="OTHER"), "RECEIPT_SCOPE"),
            wrong_qualification=(lambda x, r: r.update(qualification="OTHER"), "RECEIPT_SCOPE"),
            output_scope=(lambda x, r: r["output"].update(qualification="GRANTED"), "OUTPUT_SCOPE"),
            missing_status=(lambda x, r: (x.pop("status"), r.pop("status")), "STATUS_MISSING"),
            unfinished_success=(lambda x, r: (x.update(status="ERROR"), r.update(status="ERROR")),
                                "IDS_ON_UNFINISHED_ATTEMPT"),
            bool_count=(lambda x, r: x["counts"].update(coordinates=True), "COUNT_INVALID:coordinates"),
            negative_count=(lambda x, r: x["counts"].update(independent_clusters=-1),
                            "COUNT_INVALID:independent_clusters"),
            replaced_id=(swap, "EFFECTIVE_IDS_NOT_REBUILT"),
            bad_row=(lambda x, r: r["output"]["rows"].insert(1, None), "COORDINATE_ROWS_MALFORMED"),
            source_count=(lambda x, r: r["output"]["counts"].update(effective_tests=0), "OUTPUT_COUNTS_NOT_REBUILT"),
            attempt_id=(lambda x, r: [a["attempt_start"].update(attempt_id="0" * 64) for a in (x, r)],
                        "ATTEMPT_ID_NOT_REBUILT"),
            done_wait=(lambda x, r: [a.update(wait_reason="VERDICT_UNKNOWN") for a in (x, r)], "DONE_WITH_ERROR_OR_WAIT"),
            done_error=(lambda x, r: [a.update(error="INTERRUPTED") for a in (x, r)], "DONE_WITH_ERROR_OR_WAIT"),
            survivors=(lambda x, r: x["counts"].update(survivors_fdr=2), "COUNT_INVALID:survivors_fdr"),
            clusters=(lambda x, r: x["counts"].update(independent_clusters=1), "COUNT_MISMATCH:independent_clusters"))
        for n, (part, key, value) in enumerate((("families", "verdict", None), ("families", "status", "INVALID"),
                ("rows", "net_usdt", True), ("rows", "net_usdt", None), ("rows", "expr", None),
                ("rows", "redundancy", "new"), ("rows", "status", "DONE"))):
            cases["shape%d" % n] = (lambda x, r, p=part, k=key, v=value: r["output"][p][0].update({k: v}),
                                    "COORDINATE_ROWS_MALFORMED")
        for name, (mutate, issue) in cases.items():
            with self.subTest(name):
                out, bad = run(mutate)
                self.assertIn(issue, bad["issues"])
                self.assertEqual((bad["check"], out["summary"]["verified"], out["ids"]["verified"]["attempts"],
                                  out["coordinates"]["rows"]["verified"], out["coordinates"]["by_family"]),
                                 ("CONTRADICTED_OR_MISSING", 0, 0, 0, {}))
        out, unsure = run(lambda x, r: r["output"].pop("schema"))
        self.assertEqual((unsure["check"], unsure["unknown"], unsure["coordinates"]["coverage"]),
                         ("UNKNOWN", ["GRAMMAR_OUTPUT_NOT_REBUILDABLE"], "UNKNOWN_FORMAT"))
        out, twice = run(ids=self.ids(1, 2, 2))
        self.assertEqual((twice["check"], twice["issues"], twice["ids"]["repeated_in_ids_file"]),
                         ("CONTRADICTED_OR_MISSING", ["EFFECTIVE_IDS_REPEATED_IN_IDS_FILE"], 1))
        self.assertEqual((out["ids_file"]["duplicate_lines_of_day_ids"], out["ids"]["credited_more_than_once"]), (1, 0))
        early, e_raw = self.chain("e2", "b2", eff=(5,), when=DAY + "T02:00:00Z")
        late, l_raw = self.chain("e3", "b3", eff=(5,), new=(5,))
        out = T.reconcile_day(enc(early, late), DAY, {early["receipt_sha256"]: e_raw, late["receipt_sha256"]: l_raw},
                              self.ids(5))
        self.assertEqual([(self.names[a["attempt_id"]], a["check"], a["issues"]) for a in out["attempts"]],
                         [("e2", "VERIFIED", []),
                          ("e3", "CONTRADICTED_OR_MISSING", ["NET_NEW_ALREADY_EFFECTIVE_EARLIER_TODAY"])])
        self.assertEqual((out["ids"]["net_new_credits"], out["ids"]["verified"], out["coordinates"]["rows"]),
                         (1, dict(attempts=1, effective=1, net_new_credits=0), dict(observed=2, verified=1)))


if __name__ == "__main__":
    unittest.main()
