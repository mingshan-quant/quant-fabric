"""Resident block runner: identity, resume, waits, receipts, ordering, lock and budget. Synthetic inputs only."""

from collections import Counter
import base64
import contextlib
from datetime import datetime, timezone
import fcntl
import io
import itertools
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests"), str(ROOT / "core" / "producer")]
from qf.research import pit_history as P  # noqa: E402
import continuing_plan as C  # noqa: E402
import research_allocation as RA  # noqa: E402
import run_research_block as R  # noqa: E402
from test_panel_from_pit import Fixture, FlowFixture  # noqa: E402

GRID = [("mom", 2, 0, 4, 1 / 3), ("rev", 2, 0, 4, 1 / 3)]
P2, P3, PX = ["AAAUSDT", "BBBUSDT"], ["AAAUSDT", "BBBUSDT", "LATEUSDT"], ["AAAUSDT", "NOPEUSDT"]
START, END = "2024-12-30T07:00:00Z", "2025-01-03T12:00:00Z"      # two windows: the quarter turns on Jan 1
KW = dict(fee_bps=5.0, capital=600.0, min_n=2, draws=9, warmup=31)


def synthetic(generator, i, p, status="DONE", clusters=3, wall=2.0, reason=None):
    """A blocks.jsonl line as the runner writes it, without running anything."""
    spec = dict(generator=generator, window=["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"], pool=["S%d" % i])
    return dict(block_id=R._sha(spec), spec=spec, status=status, wait_reason=reason, error=None,
                input_fingerprint="0" * 64, verdict="NOT", p=p, p_exact=True, receipt_sha256="1" * 64,
                best=dict(cell=["mom", 24, 0, 24, 0.2], question_id=R._sha(spec), net_usdt=1.0),
                counts=dict(coordinates=4, effective_tests=4, net_new_effective=4, independent_clusters=clusters,
                            survivors_fdr=0), wall_seconds=wall, cpu_seconds=wall,
                finished_utc="2026-01-01T00:00:%02dZ" % i)


class Runner(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name).resolve()
        self.root, self.state, self.src, self.reserved = self.tmp / "inputs", self.tmp / "state", Fixture(), {}
        P.initialize(self.root, "2024-12-29T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
        P.discover(self.root, requests=100, read=self.src.read)
        for target, name, kw in ((C, "node_research", dict(return_value={"declared": "fixture"})),
                                 (C, "research_reserved_windows", dict(side_effect=lambda runtime: self.reserved)),
                                 (R.V, "default_grid", dict(return_value=GRID))):
            patch = mock.patch.object(target, name, **kw)
            patch.start()
            self.addCleanup(patch.stop)

    def collect(self, **kw):
        P.collect(self.root, files=1000, read=self.src.read, **kw)

    def call(self, *extra, pools=(P2,), generators=("xs_grid", "alpha:reversal"), code=0, whole=False):
        argv = ["--root", str(self.root), "--runtime", str(self.tmp), "--state", str(self.state), "--start", START,
                "--end", END, "--generators", *generators, "--draws", "9", "--min-n", "2", "--warmup-hours", "31",
                *(() if whole else ("--partial-quarters",)), *extra]      # the fixture is five days long
        for pool in pools:
            argv += ["--pool", *pool]
        return self.main(argv, code)

    def main(self, argv, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(R.main(argv), code)
        return json.loads(out.getvalue())

    def verify(self, code=0):
        return self.main(["--state", str(self.state), "--verify"], code)

    def lines(self):
        return R.read_jsonl(self.state / "blocks.jsonl")

    def stub(self, p_of):
        """A decided block without the tools: p by generator, one effective id, two clusters."""
        def run_block(root, spec, index, reserved, workers=1):
            qid = R._sha(spec)
            res = dict(tool=dict(schema=spec["schemas"]["tool"], status="SCREENED"), tool_status="SCREENED",
                       verdict="BEATS", p=p_of.get(spec["generator"], 0.9), p_exact=True, coordinates=4,
                       effective_ids=[qid], clusters=2,
                       best=dict(cell=["mom", 2, 0, 4, 0.2], question_id=qid, net_usdt=12.5))
            return "f" * 64, "DONE", None, None, res
        return mock.patch.object(R, "run_block", run_block)

    # (a) ------------------------------------------------------------------------------------------
    def test_expired_or_missing_fee_quote_keeps_fixed_research(self):
        self.collect()
        with self.stub({'xs_grid':0.04}):
            result=self.call('--fee-bps','5','--fee-binding-sha256','a'*64,'--fee-fallback-bps','35',
                             '--max-blocks','1',generators=('xs_grid',))
        self.assertEqual(result['fee_quote_state'],'UNKNOWN_FIXED_FEE_CONTINUES')
        line,=self.lines()
        self.assertEqual(line['spec']['fee_bps'],35)
        self.assertNotIn('fee_binding_sha256',line['attempt_start'])

    def test_original_quote_binding_reaches_real_completed_receipt(self):
        self.collect();now=datetime.now(timezone.utc)
        from datetime import timedelta
        rows=[]
        for symbol in P2:
            body=json.dumps({'symbol':symbol,'takerCommissionRate':'0.0005'}).encode()
            rows.append({'body_base64':base64.b64encode(body).decode(),'bytes':len(body),'sha256':P.digest(body),
                         'endpoint':'/fapi/v1/commissionRate','http_status':200})
        source=json.dumps({'valid_until':(now+timedelta(hours=1)).isoformat(),'original_sources':rows}).encode()
        quote={'state':'QUOTE_BRIDGE','source_base64':base64.b64encode(source).decode(),
               'source_sha256':P.digest(source),'source_bytes':len(source),'base_fee_bps':'5',
               'as_of':(now-timedelta(seconds=1)).isoformat(),'pairs':['AAA/USDT:USDT','BBB/USDT:USDT'],
               'actual_costs':'UNKNOWN','transport_sha256':'b'*64}
        raw=P.canonical({'schema':'QF_RESEARCH_FEE_BINDING_V1','quote':quote});pin=P.digest(raw)
        (self.state/'fee-bindings').mkdir(parents=True);(self.state/'fee-bindings'/f'{pin}.json').write_bytes(raw)
        child='qf-coarse-'+'1'*32;host_path=self.tmp/'HOST_STATE.json'
        host_path.write_bytes(P.canonical({'pit_archive':{'coarse_blocks':{'status':'RUNNING','pid':__import__('os').getpid(),
          'child_identity':child,'research_fee_binding_sha256':pin}}}))
        with self.stub({'xs_grid':0.04}):
            result=self.call('--fee-bps','5','--fee-binding-sha256',pin,'--fee-fallback-bps','35',
                             '--fee-host-state',str(host_path),'--fee-host-lane','coarse_blocks','--fee-host-child',child,
                             '--max-blocks','1',generators=('xs_grid',))
        self.assertEqual(result['fee_quote_state'],'VALIDATED_FOR_NEW_ATTEMPT')
        line,=self.lines();self.assertEqual(line['spec']['fee_bps'],5)
        self.assertEqual(line['attempt_start']['fee_binding_sha256'],pin)
        receipt=json.loads((self.state/'receipts'/R.receipt_name(line)).read_bytes())
        self.assertEqual(receipt['attempt_start']['fee_binding_sha256'],pin)

    def test_fee_expiring_after_planning_requests_original_fixed_retry(self):
        self.collect()
        with self.stub({'xs_grid':0.04}),mock.patch.object(R,'fee_binding',return_value={}), \
             mock.patch.object(R,'fee_host_state',return_value='b'*64), \
             mock.patch.object(R,'start_attempt',side_effect=ValueError('block_fee_binding_invalid:expired')):
            result=self.call('--fee-bps','5','--fee-binding-sha256','a'*64,'--fee-fallback-bps','35',
                             '--max-blocks','1',generators=('xs_grid',))
        self.assertEqual(result['stop'],'QUOTE_EXPIRED_RETRY_FIXED')
        self.assertEqual(result['fee_quote_state'],'UNKNOWN_FIXED_FEE_RETRY')
        self.assertEqual(self.lines(),[])

    def test_alpha_rebalances_keep_legacy_identity_and_execute_frozen_periods(self):
        self.collect()

        def blocks(periods=None):
            return R.enumerate_blocks(("xs_grid", "alpha:reversal"), P.clock(START), P.clock(END),
                                      [P2], **KW, partial_quarters=True, alpha_rebalances=periods)

        legacy = blocks()
        self.assertEqual(blocks([168, 24]), legacy)
        short = blocks([4, 1])
        self.assertEqual([b for b in short if b["spec"]["generator"] == "xs_grid"],
                         [b for b in legacy if b["spec"]["generator"] == "xs_grid"])
        old_alpha, new_alpha = [next(b for b in sample if b["spec"]["generator"] == "alpha:reversal")
                                for sample in (legacy, short)]
        self.assertNotEqual(new_alpha["block_id"], old_alpha["block_id"])
        self.assertNotEqual(R.family_test_id(new_alpha["spec"]), R.family_test_id(old_alpha["spec"]))
        for invalid in ([], [0], [True], [1, 1]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "block_alpha_rebalances"):
                blocks(invalid)
        with mock.patch.object(R, "FACTORY", dict(R.FACTORY, rebalances=[3, 6])):
            for block, expected in ((old_alpha, [24, 168]), (new_alpha, [1, 4])):
                result = R.run_alpha(self.root, block["spec"], self.reserved)
                self.assertEqual(result["tool"]["rebalances"], expected)
                self.assertEqual({row["rebalance"] for row in result["tool"]["rows"]}, set(expected))

        self.call("--alpha-rebalances", "4", "1", "--max-blocks", "1", generators=("alpha:reversal",))
        self.assertEqual(self.lines()[0]["spec"]["params"]["rebalances"], [1, 4])

    def test_enumeration_is_deterministic_and_identity_ignores_pool_order_and_second_offsets(self):
        gens = R.all_generators()
        s, e = P.clock("2024-10-15T00:00:00Z"), P.clock("2025-04-01T00:00:00Z")
        KW = dict(globals()["KW"], partial_quarters=True)
        one = R.enumerate_blocks(gens, s, e, [P3, P2], **KW)
        # research_batch.canonical_jobs refuses the one-second sliver after a quarter edge; the runner floors first
        two = R.enumerate_blocks(gens, s + 1000, e + 1000, [P2[::-1], P3[::-1], P2], **KW)
        self.assertEqual(one, two)
        ids = [b["block_id"] for b in one]
        self.assertEqual((len(ids), len(set(ids))), (len(gens) * 2 * 2, len(gens) * 2 * 2))
        self.assertEqual(gens, ["xs_grid"] + ["alpha:" + f for f in R.A.FAMILIES])
        self.assertEqual([(b["spec"]["generator"], b["spec"]["window"][0], b["spec"]["pool"]) for b in one[:5]],
                         [("xs_grid", "2025-01-01T00:00:00Z", P2), ("xs_grid", "2025-01-01T00:00:00Z", P3),
                          ("xs_grid", "2024-10-15T00:00:00Z", P2), ("xs_grid", "2024-10-15T00:00:00Z", P3),
                          ("alpha:momentum", "2025-01-01T00:00:00Z", P2)])
        self.assertEqual(one[0]["block_id"], R._sha(one[0]["spec"]))
        for change in (dict(fee_bps=7.0), dict(capital=500.0), dict(min_n=3), dict(draws=19), dict(warmup=48),
                       dict(confirm=99)):
            other = R.enumerate_blocks(gens, s, e, [P3, P2], **dict(KW, **change))
            self.assertFalse(set(ids) & {b["block_id"] for b in other}, change)
        with mock.patch.object(R.V, "EXECUTION_MODEL", dict(R.V.EXECUTION_MODEL, version="another")):
            remodel = R.enumerate_blocks(gens, s, e, [P3, P2], **KW)      # another fill model, another answer
        self.assertFalse(set(ids) & {b["block_id"] for b in remodel})
        with mock.patch.object(R.V, "default_grid", return_value=GRID[:1]):       # another grid is another block
            regrid = R.enumerate_blocks(gens, s, e, [P3, P2], **KW)
        self.assertEqual([a["block_id"] == b["block_id"] for a, b in zip(one, regrid)], [False] * 4 + [True] * 24)
        with self.assertRaisesRegex(ValueError, "block_generator_unknown"):
            R.enumerate_blocks(["alpha:nope"], s, e, [P2], **KW)
        with self.assertRaisesRegex(ValueError, "batch_duplicate_symbols_in_pool"):
            R.enumerate_blocks(gens, s, e, [P2 + P2[:1]], **KW)
        with self.assertRaisesRegex(ValueError, "block_window_empty_after_hour_floor"):
            R.enumerate_blocks(gens, s, s + 1000, [P2], **KW)

    def test_grammar_shards_are_bounded_and_bound_to_actual_expressions(self):
        import alpha_grammar as grammar
        count = grammar.count("volume_price")
        last = (count - 1) // R.GRAMMAR_SHARD_SIZE
        page = "grammar:volume_price:0"
        exprs = R.expressions(page)
        self.assertEqual(len(exprs), 100)
        self.assertEqual(len(R.expressions(f"grammar:volume_price:{last}")), (count - 1) % 100 + 1)
        for bad in ("grammar:nope:0", "grammar:volume_price:00", "grammar:volume_price:-1",
                    f"grammar:volume_price:{last + 1}", "grammar:volume_price:" + "9" * 5000):
            with self.subTest(generator=bad[:45]), self.assertRaisesRegex(ValueError, "block_(generator_unknown|grammar_shard_exhausted)"):
                R.expressions(bad)
        options = dict(KW, partial_quarters=True)
        enum = lambda gs: R.enumerate_blocks(gs, P.clock(START), P.clock(END), [P2], **options)
        old = enum(R.all_generators())
        mixed = enum([*R.all_generators(), page])
        self.assertEqual(mixed[:len(old)], old)
        frozen = mixed[len(old)]["spec"]
        self.assertEqual(frozen["params"]["coordinates_sha256"], R._sha([a.expr for a in exprs]))
        with mock.patch.object(grammar, "shard", return_value=exprs[::-1]):
            self.assertNotEqual(enum([page])[0]["block_id"], mixed[len(old)]["block_id"])
            with self.assertRaisesRegex(ValueError, "block_grammar_shard_coordinates_changed"):
                R.run_alpha(self.root, frozen, self.reserved)

    def test_extended_series_partition_without_moving_old_pages_or_ids(self):
        import alpha_grammar as grammar

        base, wide = grammar.grammar(), grammar.grammar(fields=grammar.EXTENDED_FIELDS)
        expected = dict(order_flow=1847600, activity=2968587, hl_volatility=730121,
                        hl_funding=210800, hl_liquidity=200736)
        self.assertEqual(base.count() + sum(expected.values()), wide.count())
        for family in R.A.FAMILIES:
            for depth in range(4):
                old = base.count(family, depth)
                extra = wide.count(family, depth, required_field="hl_range")
                self.assertEqual(old + extra, wide.count(family, depth))
                self.assertEqual(extra > 0, "hl_" + family in expected and
                                 wide.count(family, depth) > old)
        for series, count in expected.items():
            family, options = R.grammar_options(series)
            self.assertEqual(grammar.count(family, **options), count)
            last = (count - 1) // R.GRAMMAR_SHARD_SIZE
            declaration = f"grammar:{series}:0..{last}"
            self.assertEqual(R.grammar_ranges([declaration]), ([], {declaration: (series, 0, last)}))
            for name in (f"grammar:{series}:{last + 1}", f"grammar:{series}:0..{last + 1}"):
                with self.assertRaisesRegex(ValueError, "block_grammar"):
                    R.grammar_ranges([name]) if ".." in name else R.expressions(name)
            seen = set()
            for idx in (0, last // 2, last):
                page = R.expressions(f"grammar:{series}:{idx}")
                self.assertEqual(len(page), min(100, count - 100 * idx))
                for item in page:
                    fields = R.A.fields_of(R.A.parse(item.expr))
                    self.assertEqual(item.family, family)
                    self.assertTrue(fields.difference(R.A.BASE_FIELDS))
                    if series.startswith("hl_"):
                        self.assertEqual(fields.difference(R.A.BASE_FIELDS), {"hl_range"})
                    self.assertNotIn(item.expr, seen)
                    seen.add(item.expr)
            self.assertEqual(R.allocation_arm(declaration), "grammar:" + family)
        with self.assertRaisesRegex(ValueError, "block_generator_unknown"):
            R.expressions("grammar:hl_momentum:0")

        # Captured on 0e3df32a: page 0, 3 and the tail of all six old families. This includes
        # block, canonical expression sequence and per-expression IDs on the original contract.
        window = ["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"]
        snapshots = []
        for family in R.A.FAMILIES:
            pages = [f"grammar:{family}:{i}" for i in (0, 3, (base.count(family) - 1) // 100)]
            blocks = R.enumerate_blocks(pages, *map(P.clock, window), [P2], fee_bps=15, capital=600,
                                        min_n=2, draws=19, warmup=744)
            for block in blocks:
                spec = block["spec"]
                ids = [R.A.alpha_id(a.expr, 24, .2, window, P2, 15, 600, 2) for a in R.expressions(spec["generator"])]
                snapshots.append([block["block_id"], spec["params"]["coordinates_sha256"], R._sha(ids)])
        self.assertEqual(R._sha(snapshots), "fcf82bcef586726444802fd71166d32003b3dabbe09d4ecb255c30e5e305ff73")

    def test_extended_pages_use_the_archive_and_original_journal_once(self):
        self.src = FlowFixture()
        self.collect()
        args = ("--end", "2025-01-01T00:00:00Z")
        scopes = [f"grammar:{s}:0..0" for s in R.EXTRA_SERIES]
        out = self.call(*args, generators=scopes)
        self.assertEqual((out["done"], out["fdr"]["m"]), (5, 5))
        rows = self.lines()
        seen = set()
        for row in rows:
            res = json.loads(R.bound_receipt_bytes(self.state, row))
            tool = res["output"]
            qids = set(res["net_new_ids"])
            self.assertTrue(qids and qids.isdisjoint(seen))
            self.assertEqual(row["status"], "DONE")
            self.assertEqual(tool["families"][0]["family"], R.allocation_arm(row["spec"]["generator"]).split(":")[1])
            self.assertEqual(tool["counts"].get("wait_fields", 0), 0)
            seen.update(qids)
        # An explicit page and a range denote exactly the same test, also after losing the cursor.
        (self.state / "grammar_pages.json").unlink()
        replay = self.call(*args, generators=scopes + [s.split("..")[0] for s in scopes])
        self.assertEqual((replay["run_this_call"], replay["fdr"]["m"]), (0, 5))
        self.assertEqual((self.verify()["net_new_credited"], len(self.lines())), (len(seen), 5))

    def test_extended_range_parks_bad_archives_and_retries_a_corrected_original(self):
        self.src = FlowFixture(taker="-1")
        self.collect()
        scope = ["grammar:order_flow:0..18475"]
        args = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        first = self.call(*args, generators=scope)
        bad, = self.lines()
        self.assertEqual((first["grammar_supply"]["parked_ranges"], first["exhausted"], first["fdr"]["m"]), (1, True, 0))
        self.assertEqual((bad["wait_reason"], bad["counts"]["net_new_effective"]), ("KLINE_EXTRAS", 0))
        self.assertIn("panel_extras_values", json.loads(R.bound_receipt_bytes(self.state, bad))["output"]["detail"])
        self.assertEqual(self.call(*args, generators=scope)["run_this_call"], 0)
        legacy = dict(bad["spec"], generator="grammar:funding:0")
        before = R.inputs_of(R.manifest_index(self.root), legacy, {})[0]
        # Neither activity nor hl_range reads taker volume. A broken unrelated column
        # must not withhold their otherwise evaluable hypotheses.
        hl, activity = R.enumerate_blocks(["grammar:hl_volatility:0", "grammar:activity:0"],
                                          *map(P.clock, bad["spec"]["window"]), [P2], **KW, partial_quarters=True)
        index = R.manifest_index(self.root)
        for block in (hl, activity):
            result = R.run_block(self.root, block["spec"], index, {})
            self.assertEqual(result[1], "DONE")
            self.assertTrue(result[4]["effective_ids"])
        hl_fp = R.inputs_of(index, hl["spec"], {})[0]
        activity_fp = R.inputs_of(index, activity["spec"], {})[0]

        # Repair only the extra columns in the original archive. The selected OHLCV records
        # are unchanged. Keep the same state, including the failed input and its CPU cost.
        self.root, self.src = self.tmp / "corrected", FlowFixture()
        P.initialize(self.root, "2024-12-29T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
        P.discover(self.root, requests=100, read=self.src.read)
        self.collect()
        index = R.manifest_index(self.root)
        self.assertEqual(before, R.inputs_of(index, legacy, {})[0])
        self.assertEqual(hl_fp, R.inputs_of(index, hl["spec"], {})[0])
        self.assertNotEqual(activity_fp, R.inputs_of(index, activity["spec"], {})[0])
        self.assertNotEqual(bad["input_fingerprint"], R.inputs_of(index, bad["spec"], {})[0])
        repaired = self.call(*args, generators=scope)
        good = self.lines()[-1]
        self.assertEqual((repaired["run_this_call"], repaired["fdr"]["m"], good["status"]), (1, 1, "DONE"))
        self.assertEqual(good["block_id"], bad["block_id"])
        self.assertEqual(self.verify()["attempts"], 2)

    def test_selected_high_low_and_activity_are_checked_before_float_rounding_in_window(self):
        target = P.clock("2025-01-02T12:00:00Z")
        def edit(symbol, stamp, row):
            if symbol == "AAAUSDT" and stamp == target:
                row[2], row[3] = "10.00000000000000000", "10.00000000000000001"
            if symbol == "AAAUSDT" and stamp == target - R.HOUR:
                row[8] = "1.00000000000000001"
        self.src = FlowFixture(edit=edit)
        self.collect()
        # A bad row just outside the window has no effect. Activity checks the raw count,
        # price-only does not. Reading the inverted price bar fails both contracts.
        load = lambda end, cols: R.L.load(self.root, start="2025-01-02T00:00:00Z",
                                          end=end, symbols=P2, extra_columns=cols)[-1]
        prices = load("2025-01-02T12:00:00Z", R.L.RANGE_COLUMNS)
        self.assertEqual(tuple(prices), R.L.RANGE_COLUMNS)
        with self.assertRaisesRegex(ValueError, "panel_extras_contract:count_not_integer:AAAUSDT"):
            load("2025-01-02T12:00:00Z", R.L.ACTIVITY_COLUMNS)
        with self.assertRaisesRegex(ValueError, "panel_extras_contract:low_above_high:AAAUSDT"):
            load("2025-01-02T13:00:00Z", R.L.RANGE_COLUMNS)
        args = ("--start", "2025-01-02T00:00:00Z", "--end", "2025-01-04T00:00:00Z", "--max-blocks", "1")
        refused = self.call(*args, generators=["grammar:hl_volatility:0..400"])
        self.assertEqual((refused["grammar_supply"]["parked_ranges"], refused["fdr"]["m"]), (1, 0))
        row, = self.lines()
        self.assertEqual((row["wait_reason"], row["counts"]["net_new_effective"]), ("KLINE_EXTRAS", 0))

    def test_grammar_pages_use_original_journal_and_one_family_budget(self):
        self.collect()
        names = ("grammar:volume_price:0", "grammar:volume_price:1")
        # Two distinct pages of the same window. Only measured time is controlled.
        elapsed = [0.0]
        evaluate = R.run_block

        def measured(*args, **kw):
            result = evaluate(*args, **kw)
            elapsed[0] += 4
            return result

        with mock.patch.object(R, "_clock", lambda: elapsed[0]), mock.patch.object(R, "run_block", measured):
            first = self.call("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1", generators=names)
            self.assertEqual((first["run_this_call"], first["remaining"], first["family_order"]),
                             (1, 1, ["grammar:volume_price"]))
            actual = self.lines()[0]
            self.assertEqual(actual["status"], "DONE", actual)
            receipt = json.loads((self.state / "receipts" / (actual["block_id"] + ".json")).read_text())
            self.assertEqual((receipt["output"]["expressions_planned"], actual["counts"]["net_new_effective"]),
                             (100, len(set(receipt["net_new_ids"]))))
            self.assertGreater(actual["counts"]["effective_tests"], 0)
            self.assertLessEqual(actual["counts"]["net_new_effective"], actual["counts"]["coordinates"])
            self.assertEqual(self.call("--end", "2025-01-01T00:00:00Z", "--budget-seconds", "2", generators=names)["run_this_call"], 0)
            second = self.call("--end", "2025-01-01T00:00:00Z", "--budget-seconds", "8", generators=names)
            self.assertEqual((second["run_this_call"], second["remaining"]), (1, 0))
            self.assertNotEqual(first["order"][0]["block_id"], second["order"][0]["block_id"])
            retry = self.call("--end", "2025-01-01T00:00:00Z", generators=names)
        self.assertEqual((retry["run_this_call"], retry["net_new_effective_this_call"]), (0, 0))
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_grammar_planning_counts_against_budget_and_committed_page_survives_restart(self):
        self.collect()
        page = ("grammar:volume_price:0",)
        args = ("--end", "2025-01-01T00:00:00Z")
        elapsed = [0.0]
        enumerate_original = R.enumerate_blocks

        def plan(*a, **kw):
            result = enumerate_original(*a, **kw)
            elapsed[0] += 3
            return result

        with mock.patch.object(R, "_clock", lambda: elapsed[0]), mock.patch.object(R, "enumerate_blocks", plan):
            run = self.call(*args, "--budget-seconds", "2", generators=page)
        self.assertEqual((run["stop"], run["run_this_call"], run["remaining"]), ("BUDGET", 0, 1))
        with mock.patch.object(R, "finish_attempt", side_effect=OSError("after append")), self.assertRaisesRegex(OSError, "after append"):
            self.call(*args, generators=page)
        line, = self.lines()
        pending = json.loads((self.state / R.PENDING_ATTEMPT).read_bytes())
        self.assertEqual((line["block_id"], line["spec"]["generator"], line["status"]), (pending["block_id"], page[0], "DONE"))
        before = (self.state / "blocks.jsonl").read_bytes()
        result = self.call(*args, generators=page)
        self.assertEqual((result["run_this_call"], result["net_new_effective_this_call"]), (0, 0))
        self.assertFalse((self.state / R.PENDING_ATTEMPT).exists())
        self.assertEqual(before, (self.state / "blocks.jsonl").read_bytes())
        verified = self.verify()
        self.assertEqual((verified["status"], verified["attempts"], verified["net_new_credited"]),
                         ("VERIFIED", 1, line["counts"]["net_new_effective"]))

    def test_range_real_three_pages_crash_recovery_missing_cursor_and_fine_handoff(self):
        self.collect()
        scope = ("grammar:volume_price:0..2",)
        args = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        cache = self.state / "grammar_pages.json"
        with mock.patch.object(R, "finish_ranges", side_effect=OSError("after original commit")):
            with self.assertRaisesRegex(OSError, "after original commit"):
                self.call(*args, generators=scope)
        first = (self.state / "blocks.jsonl").read_bytes()
        self.assertFalse(cache.exists())
        replay = self.call(*args, generators=scope)
        self.assertEqual((replay["run_this_call"], replay["remaining"], replay["exhausted"]), (0, 0, False))
        self.assertEqual(first, (self.state / "blocks.jsonl").read_bytes())
        second = self.call(*args, generators=scope)
        self.assertEqual((second["run_this_call"], second["remaining"], second["exhausted"]), (1, 0, False))
        # A verified frontier before the last page is also safe to discard.
        cache.unlink()
        for _ in range(2):
            self.assertEqual(self.call(*args, generators=scope)["run_this_call"], 0)
        third = self.call(*args, generators=scope)
        self.assertEqual((third["run_this_call"], third["exhausted"]), (1, True))
        other = self.call(*args, generators=scope)
        self.assertEqual((other["run_this_call"], other["exhausted"]), (0, True))
        rows = self.lines()
        originals = R.enumerate_blocks([f"grammar:volume_price:{i}" for i in range(3)],
            P.clock(START), P.clock(args[1]), [P2], confirm=9999, partial_quarters=True, **KW)
        self.assertEqual([row["block_id"] for row in rows], [b["block_id"] for b in originals])
        self.assertEqual(self.verify()["status"], "VERIFIED")
        self.assertEqual(json.loads((self.state / "handoff.json").read_bytes()), R.handoff_of(self.state))
        self.assertEqual(other["rolling_24h"]["net_new_effective"],
                         sum(row["counts"]["net_new_effective"] for row in rows))

    def test_range_budget_3000_pages_bounds_and_dryrun(self):
        import alpha_grammar as grammar
        self.collect()
        scope = ("grammar:volume_price:0..2999",)
        opts = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        cache = self.state / "grammar_pages.json"
        with mock.patch.object(R, "expressions", wraps=R.expressions) as decoded:
            dry = self.call(*opts, "--dry-run", generators=scope)
            self.assertFalse(cache.exists())
            self.assertEqual((dry["order_planned"], dry["remaining"], dry["exhausted"]), (1, 1, False))
            self.assertEqual([c.args[0] for c in decoded.call_args_list], ["grammar:volume_price:0"])
        with mock.patch.object(R, "expressions", wraps=R.expressions) as decoded:
            dry = self.call(*opts, "--dry-run", generators=[f"grammar:volume_price:0..{k}" for k in range(1, 20)])
            self.assertEqual((dry["order_planned"], dry["grammar_supply"]["materialized_pages"], decoded.call_count),
                             (1, 1, 1))
        tight = self.call(*opts, "--budget-seconds", "0.000001", generators=scope)
        self.assertEqual((tight["run_this_call"], tight["stop"], tight["exhausted"]), (0, "BUDGET", False))
        self.assertFalse(cache.exists())
        for page in range(3):
            with mock.patch.object(R, "expressions", wraps=R.expressions) as decoded:
                run = self.call(*opts, generators=scope)
                self.assertEqual(run["order"][0]["generator"], f"grammar:volume_price:{page}")
                self.assertLessEqual(len(decoded.call_args_list), 3)
        last = (grammar.count("volume_price") - 1) // R.GRAMMAR_SHARD_SIZE
        final = self.call(*opts, generators=(f"grammar:volume_price:{last}..{last}",))
        self.assertTrue(final["exhausted"])
        for bad in ["0..01", "1..0", f"{last}..{last+1}", "0.." + "9" * 5000]:
            with self.subTest(bad=bad[:15]), self.assertRaises(SystemExit):
                self.call(*opts, generators=("grammar:volume_price:" + bad,))

    def test_alternating_declarations_keep_advancing_shared_state(self):
        self.collect()
        args = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        scopes = ["grammar:volume_price:0..2", "grammar:momentum:0..2"]
        for i in range(3):
            for scope in scopes:
                result = self.call(*args, generators=[scope])
                self.assertEqual(result["order"][0]["generator"], scope.rsplit(":", 1)[0] + ":" + str(i))
        for scope in scopes:
            result = self.call(*args, generators=[scope])
            self.assertEqual((result["exhausted"], result["run_this_call"], result["blocks_total"]), (True, 0, 3))

    def test_shared_precondition_parks_unopened_range_and_exposes_original_waits(self):
        args = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        scope = ["grammar:volume_price:0..2999"]
        first = self.call(*args, generators=scope)
        self.assertEqual((first["run_this_call"], first["wait"], first["exhausted"]), (1, {"UNCOVERED": 1}, True))
        self.assertTrue(first["grammar_supply"]["unopened_pages_remain"])
        self.assertEqual(first["grammar_supply"]["parked_ranges"], 1)
        for _ in range(3):
            self.assertEqual(self.call(*args, generators=scope)["run_this_call"], 0)
        # Older explicit plans on the same scope retain their own observed WAITs.
        self.call(*args, generators=["grammar:volume_price:1"])
        parked = self.call(*args, generators=scope)
        self.assertEqual((parked["run_this_call"], parked["wait"], parked["blocks_total"], parked["windows"]["total"]),
                         (0, {"UNCOVERED": 2}, 2, 1))
        self.collect()
        for i in range(2):
            done = self.call(*args, generators=scope)
            self.assertEqual((done["run_this_call"],done["order"][0]["generator"]), (1, f"grammar:volume_price:{i}"))
        self.assertEqual((done["done"],done["wait"],self.verify()["attempts"]), (2,{},4))

    def test_range_wait_does_not_starve_another_family_or_lose_failed_attempts(self):
        self.collect()
        opts = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        gs = ("grammar:momentum:0..12", "grammar:volume_price:0..12")
        first = self.call(*opts, "--dry-run", generators=gs)["order"][0]["generator"]
        held = R.allocation_arm(first)
        with self.stub({}):
            decided = R.run_block
        def waiting(root, spec, index, reserved, workers):
            if spec["generator"] == first:
                fp = R.inputs_of(index, spec, reserved)[0]
                return fp, "WAIT", "WARMUP", None, dict(tool=dict(status="WAIT_WARMUP"))
            return decided(root, spec, index, reserved, workers)
        with mock.patch.object(R, "run_block", waiting):
            self.call(*opts, generators=gs)
            self.call(*opts, generators=gs)
            # The WAIT gives up one slot; the next newly eligible page must regain a turn.
            for _ in range(2):
                self.call(*opts, "--explore-floor", "0.45", generators=gs)
        one, two, *later = self.lines()
        self.assertIn((held, "DONE"), [(R.allocation_arm(x["spec"]["generator"]), x["status"]) for x in later])
        self.assertEqual((one["status"], R.allocation_arm(one["spec"]["generator"])), ("WAIT", held))
        self.assertNotEqual(R.allocation_arm(two["spec"]["generator"]), held)
        self.assertEqual(two["status"], "DONE")
        self.assertEqual(self.verify()["attempts"], 4)

    def test_wait_deferral_preserves_cumulative_attempt_floor(self):
        self.collect()
        held = "grammar:funding:12..14"
        other = "grammar:volume_price:24..28"
        def warmup(root, spec, index, reserved, workers):
            return R.inputs_of(index, spec, reserved)[0], "WAIT", "WARMUP", None, dict(tool=dict(status="WAIT_WARMUP"))
        with mock.patch.object(R, "run_block", warmup):
            self.call("--max-blocks", "2", generators=[held])
        self.assertEqual([r["wait_reason"] for r in self.lines()], ["WARMUP", "WARMUP"])
        result = self.call("--max-blocks", "2", "--explore-floor", "0.4", generators=[held, other])
        # The funding family already received two actual opportunities. A new call
        # does not reset those grants, although neither WAIT counts as a success.
        self.assertEqual({R.allocation_arm(r["generator"]) for r in result["order"]}, {"grammar:volume_price"})
        self.assertEqual(Counter(R.allocation_arm(x["spec"]["generator"]) for x in self.lines()),
                         {"grammar:funding": 2, "grammar:volume_price": 2})
        self.assertEqual(result["net_new_effective_this_call"],
                         sum(x["counts"]["net_new_effective"] for x in self.lines() if x["status"] == "DONE"))

    def test_single_block_calls_rebuild_exploration_from_actual_attempts(self):
        self.collect()
        arms = ["grammar:momentum", "grammar:funding"]
        scope = [g + ":0..100" for g in arms]
        opts = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        with self.stub({}), mock.patch.object(R, "rank_families", return_value=(arms, {}, [])):
            for _ in range(100):
                result = self.call(*opts, generators=scope)
                self.assertEqual(result["run_this_call"], 1)
            rows = self.lines()
            actual = Counter(R.allocation_arm(x["spec"]["generator"]) for x in rows)
            self.assertEqual(actual, {arms[0]: 92, arms[1]: 8})
            self.assertEqual(self.verify()["status"], "VERIFIED")
            original = (self.state / "blocks.jsonl").read_bytes()
            for extra in (("--dry-run",), ("--budget-seconds", "0.000001")):
                result = self.call(*opts, *extra, generators=scope)
                self.assertEqual(result["run_this_call"], 0)
                self.assertEqual(result["exploration_actual_attempts"], actual)
                self.assertEqual((self.state / "blocks.jsonl").read_bytes(), original)

    def test_exploration_scope_and_wait_recovery_do_not_invent_success(self):
        self.collect()
        arms = ["grammar:momentum", "grammar:funding"]
        scope = [g + ":0..100" for g in arms]
        opts = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1", "--explore-floor", "0.4")
        with self.stub({}):
            decided = R.run_block
        ready = False
        def waiting(root, spec, index, reserved, workers):
            if not ready and R.allocation_arm(spec["generator"]) == arms[1]:
                return R.inputs_of(index, spec, reserved)[0], "WAIT", "WARMUP", None, dict(tool=dict(status="WAIT_WARMUP"))
            return decided(root, spec, index, reserved, workers)
        with mock.patch.object(R, "run_block", waiting), mock.patch.object(R, "rank_families", return_value=(arms, {}, [])):
            for _ in range(10):
                self.call(*opts, generators=scope)
            before = self.lines()
            self.assertEqual(Counter(R.allocation_arm(x["spec"]["generator"]) for x in before),
                             {arms[0]: 6, arms[1]: 4})
            self.assertEqual(Counter(x["status"] for x in before), {"DONE": 6, "WAIT": 4})
            ready = True
            for _ in range(10):
                self.call(*opts, generators=scope)
        rows = self.lines()
        self.assertEqual(Counter(R.allocation_arm(x["spec"]["generator"]) for x in rows),
                         {arms[0]: 12, arms[1]: 8})
        self.assertEqual(Counter(x["status"] for x in rows), {"DONE": 16, "WAIT": 4})
        chosen = next(x for x in rows if R.allocation_arm(x["spec"]["generator"]) == arms[1])
        block = {k: chosen[k] for k in ("block_id", "spec")}
        counts = R.attempted_families(rows, [block])
        self.assertEqual(sum(counts.values()), 8)
        for key, value in (("fee_bps", 50), ("pool", ["ANOTHERUSDT"]),
                           ("window", ["2025-04-01T00:00:00Z", "2025-07-01T00:00:00Z"])):
            changed = dict(block, spec=dict(block["spec"], **{key: value}))
            self.assertEqual(R.attempted_families(rows, [changed]), {})
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_old_scope_wait_does_not_defer_a_new_ready_window(self):
        self.collect()
        arms = ["grammar:momentum", "grammar:funding"]
        scope = [g + ":0..100" for g in arms]
        def waiting(root, spec, index, reserved, workers):
            return R.inputs_of(index, spec, reserved)[0], "WAIT", "WARMUP", None, dict(tool=dict(status="WAIT_WARMUP"))
        with mock.patch.object(R, "rank_families", return_value=(arms, {}, [])):
            for i in range(20):
                with mock.patch.object(R, "run_block", waiting):
                    self.call("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1", generators=scope[:1])
                with self.stub({}):
                    fresh = self.call("--start", "2025-01-01T00:00:00Z", "--max-blocks", "1",
                                      "--explore-floor", "0.4", generators=scope)
                self.assertNotIn("one_turn_wait_deferral", fresh)
                if i == 0:
                    self.assertEqual(fresh["order"][0]["generator"], "grammar:momentum:0")
                    self.assertEqual(fresh["exploration_actual_attempts"], {})
        rows = self.lines()
        self.assertEqual(Counter(x["status"] for x in rows), {"WAIT": 20, "DONE": 20})
        self.assertEqual(Counter(R.allocation_arm(x["spec"]["generator"]) for x in rows if x["status"] == "DONE"),
                         {arms[0]: 12, arms[1]: 8})
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_range_reopens_wait_on_pit_change_and_rebinds_version_under_same_page_number(self):
        import alpha_grammar as grammar
        opts = ("--end", "2025-01-01T00:00:00Z", "--max-blocks", "1")
        gs = ("grammar:volume_price:0..0",)
        wait = self.call(*opts, generators=gs)
        self.assertTrue(wait["exhausted"])
        self.assertEqual(self.lines()[0]["status"], "WAIT")
        self.collect()
        self.call(*opts, generators=gs)
        first, second = self.lines()
        self.assertEqual((first["block_id"], second["status"]), (second["block_id"], "DONE"))
        before = (self.state / "blocks.jsonl").read_bytes()
        # A pinned grammar release may change page contents without changing the name.
        file = self.tmp / "alpha_grammar.py"
        file.write_text("changed grammar version")
        original = grammar.shard
        with mock.patch.object(grammar, "__file__", str(file)), mock.patch.object(
                grammar, "shard", side_effect=lambda *a, **kw: original(*a, **kw)[::-1]):
            changed = self.call(*opts, generators=gs)
        self.assertEqual((changed["run_this_call"], changed["exhausted"]), (1, True))
        third = self.lines()[2]
        self.assertEqual(third["spec"]["generator"], second["spec"]["generator"])
        self.assertNotEqual(third["block_id"], second["block_id"])
        self.assertTrue((self.state / "blocks.jsonl").read_bytes().startswith(before))
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_only_whole_quarters_by_default_so_a_sliding_end_mints_no_block(self):
        gens, kw = ["xs_grid"], globals()["KW"]
        s, day = P.clock("2024-10-15T00:00:00Z"), 86_400_000
        ends = [P.clock("2025-04-01T00:00:00Z") + k * day for k in (0, 1, 45, 90)]     # an hourly caller, later on
        runs = [R.enumerate_blocks(gens, s, e, [P2], **kw) for e in ends]
        self.assertEqual([[b["spec"]["window"] for b in run] for run in runs],
                         [[["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"]]] * 4)
        self.assertEqual(len({b["block_id"] for run in runs for b in run}), 1)
        closed = R.enumerate_blocks(gens, s, P.clock("2025-07-01T00:00:00Z"), [P2], **kw)   # the quarter closes
        self.assertEqual([b["spec"]["window"][0] for b in closed], ["2025-04-01T00:00:00Z", "2025-01-01T00:00:00Z"])
        self.assertEqual(closed[1], runs[0][0])
        clipped = [R.enumerate_blocks(gens, s, e, [P2], partial_quarters=True, **kw) for e in ends[1:3]]
        self.assertEqual([len(run) for run in clipped], [3, 3])
        self.assertEqual(len({b["block_id"] for run in clipped for b in run}), 4)       # the moving one, twice
        self.assertEqual([R.block_windows(s, e)[1] for e in ends], [1, 2, 2, 2])
        with self.assertRaisesRegex(ValueError, "block_no_whole_quarter_in_range"):
            R.enumerate_blocks(gens, s, P.clock("2024-12-31T00:00:00Z"), [P2], **kw)
        with self.assertRaisesRegex(SystemExit, "block_no_whole_quarter_in_range"):
            self.call(whole=True)                                # the five-day fixture holds no whole quarter

    # (b) ------------------------------------------------------------------------------------------
    def test_second_call_runs_only_the_rest_and_net_new_is_counted_once(self):
        self.collect()
        ran, real = [], R.run_block

        def spy(root, spec, *args, **kw):
            ran.append(R._sha(spec))
            return real(root, spec, *args, **kw)
        with mock.patch.object(R, "run_block", spy):
            first = self.call("--max-blocks", "2")
            second = self.call()
            third = self.call()
        self.assertEqual((first["schema"], first["scope"], first["qualification"]),
                         ("QF_RESEARCH_BLOCK_RUN_V1", "COARSE_RESEARCH_ONLY", "NOT_GRANTED"))
        self.assertEqual((first["blocks_total"], first["run_this_call"], first["stop"], first["remaining"],
                          first["exhausted"]), (4, 2, "MAX_BLOCKS", 2, False))
        self.assertEqual((second["run_this_call"], second["remaining"], second["exhausted"]), (2, 0, True))
        self.assertEqual((third["run_this_call"], third["done"], third["wait"], third["error"]), (0, 4, {}, 0))
        self.assertEqual((len(ran), len(set(ran))), (4, 4))                     # a DONE block is never rerun
        lines = self.lines()
        self.assertEqual([x["status"] for x in lines], ["DONE"] * 4)
        self.assertEqual([x["block_id"] for x in lines][:2], [o["block_id"] for o in first["order"]])
        ids = (self.state / "ids.txt").read_text().split()
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sum(x["counts"]["net_new_effective"] for x in lines), len(ids))
        self.assertGreater(len(ids), 0)
        self.assertEqual(first["net_new_effective_this_call"] + second["net_new_effective_this_call"], len(ids))
        self.assertEqual((third["totals"]["net_new_effective"], third["totals"]["ids_recorded"]), (len(ids),) * 2)
        self.assertEqual(third["rolling_24h"], dict(attempts=4, net_new_effective=len(ids), survivors=0,
                                                    independent_clusters=third["totals"]["independent_clusters"]))
        for x in lines:
            self.assertLessEqual(x["counts"]["independent_clusters"], x["counts"]["effective_tests"])
            self.assertEqual((x["verdict"], x["p_exact"]), ("NOT", False))        # nine draws: an early NOT,
            self.assertGreater(x["p"], R.ALPHA)                                   # reported by its lower bound
        # Another draw count cannot repeat a screened question.
        again = self.call("--draws", "7")
        self.assertEqual((again["run_this_call"], again["net_new_effective_this_call"]), (0, 0))
        self.assertEqual(self.lines(), lines)
        self.assertEqual((self.state / "ids.txt").read_text().split(), ids)
        with mock.patch.object(R.time, "time", return_value=time.time() + 2 * 86_400):
            later = self.call()
        self.assertEqual(later["rolling_24h"],
                         dict(attempts=0, net_new_effective=0, independent_clusters=0, survivors=0))
        self.assertEqual(later["totals"]["net_new_effective"], len(ids))

    # (c) ------------------------------------------------------------------------------------------
    def test_wait_is_retried_only_when_its_fingerprint_changes(self):
        self.collect(symbols=["AAAUSDT"])                        # BBB is still PENDING, NOPE is unknown
        first = self.call(pools=(P2, PX), generators=("xs_grid",))
        self.assertEqual((first["run_this_call"], first["wait"], first["done"]),
                         (4, {"UNCOVERED": 2, "SYMBOLS": 2}, 0))
        self.assertTrue(first["exhausted"])                      # (h) nothing runnable: all WAIT, inputs unchanged
        before = self.lines()
        second = self.call(pools=(P2, PX), generators=("xs_grid",))
        self.assertEqual((second["run_this_call"], second["exhausted"]), (0, True))
        self.assertEqual(self.lines(), before)
        self.assertEqual(second["supply_exhausted_at_utc"], first["supply_exhausted_at_utc"])
        self.collect()                                           # BBB arrives: only the blocks that read it move
        third = self.call(pools=(P2, PX), generators=("xs_grid",))
        self.assertEqual((third["run_this_call"], third["done"], third["wait"]), (2, 2, {"SYMBOLS": 2}))
        lines = self.lines()
        self.assertEqual(lines[:4], before)                      # earlier lines are never rewritten
        self.assertEqual([x["spec"]["pool"] for x in lines[4:]], [P2, P2])
        waited = {x["block_id"]: x["input_fingerprint"] for x in before}
        self.assertTrue(all(x["input_fingerprint"] != waited[x["block_id"]] for x in lines[4:]))
        # the missing symbol is part of the fingerprint: once the manifest knows it, the block is due again
        spec, index = before[-1]["spec"], R.manifest_index(self.root)
        same = R.inputs_of(index, spec, {})
        self.assertEqual((same[0], same[1]), (before[-1]["input_fingerprint"], "SYMBOLS"))
        index["symbols"].add("NOPEUSDT")
        self.assertNotEqual(R.inputs_of(index, spec, {})[0], same[0])
        self.assertNotEqual(R.inputs_of(R.manifest_index(self.root), spec, {"20250301-20250315": None})[0], same[0])
        self.assertEqual(self.verify()["status"], "VERIFIED")

    # (d) ------------------------------------------------------------------------------------------
    def test_receipts_bind_lines_and_verify_detects_tampering(self):
        self.collect()
        self.call(pools=(P2, P3))
        lines = self.lines()
        self.assertEqual(len(lines), 8)
        for x in lines:
            raw = (self.state / "receipts" / (x["block_id"] + ".json")).read_bytes()
            self.assertEqual(P.digest(raw), x["receipt_sha256"])
            receipt = json.loads(raw)
            self.assertEqual((receipt["block_id"], receipt["spec"], receipt["status"], receipt["qualification"]),
                             (x["block_id"], x["spec"], x["status"], "NOT_GRANTED"))
            self.assertNotIn("trace", raw.decode())              # bulky per-period paths are not kept
            if x["status"] == "DONE":
                self.assertEqual(len(receipt["effective_ids"]), x["counts"]["effective_tests"])
                self.assertEqual(receipt["output"]["schema"], x["spec"]["schemas"]["tool"])
        self.assertEqual(sorted(p.name for p in (self.state / "receipts").iterdir()),
                         sorted(x["block_id"] + ".json" for x in lines))
        ok = self.verify()
        self.assertEqual((ok["status"], ok["blocks"], ok["problems"]), ("VERIFIED", 8, []))
        victim = self.state / "receipts" / (lines[3]["block_id"] + ".json")
        victim.write_bytes(victim.read_bytes().replace(b"NOT_GRANTED", b"GRANTED"))
        bad = self.verify(code=1)
        self.assertEqual((bad["status"], bad["problems"]),
                         ("VERIFY_FAILED", [dict(block_id=lines[3]["block_id"], problem="RECEIPT_SHA256_MISMATCH")]))
        victim.unlink()
        self.assertEqual(self.verify(code=1)["problems"][0]["problem"], "RECEIPT_MISSING")
        ids = self.state / "ids.txt"
        ids.write_text("".join(ids.read_text().splitlines(keepends=True)[1:]))     # a credited id disappears
        R.append(self.state / "survivors.jsonl", [dict(block_id="0" * 64)])         # a survivor nobody screened
        self.assertEqual([x["problem"] for x in self.verify(code=1)["problems"]],
                         ["RECEIPT_MISSING", "NET_NEW_COUNTER_MISMATCH", "SURVIVOR_WITHOUT_DONE_BLOCK"])

    # (e) ------------------------------------------------------------------------------------------
    def test_family_with_survivors_leads_in_most_seeds_and_the_floor_schedules_every_family(self):
        gens, lucky = R.all_generators(), "alpha:funding"
        lines = [synthetic(g, i, 0.0005 if g == lucky else 0.8) for g in gens for i in range(5)]
        inside, m = R.by_survivors(R.family_results(lines))
        self.assertEqual((m, len(inside)), (35, 5))
        leaders = Counter(R.rank_families(lines, gens, seed)[0][0] for seed in range(200))
        self.assertGreater(leaders[lucky], 180)
        order, posterior, decisions = R.rank_families(lines, gens)             # seed = number of finished lines
        self.assertEqual((order, decisions), R.rank_families(list(lines), gens)[::2])   # reproducible
        self.assertEqual((decisions[0]["seed"], decisions[0]["policy"], len(decisions)), (35, "cost_thompson", 1))
        self.assertEqual(posterior[lucky], dict(successes=5, failures=0, mean=6 / 7, cpu_seconds_per_unit=2.0))
        self.assertEqual({posterior[g]["mean"] for g in gens if g != lucky}, {1 / 7})
        queues = {g: [(g, k) for k in range(100)] for g in gens}
        queue = R.interleave(queues, order, 0.15 / len(gens))
        self.assertEqual(sorted(queue), sorted(x for q in queues.values() for x in q))
        self.assertEqual([g for g, _ in queue[:7]], order)                     # the floor: every family at once
        head = Counter(g for g, _ in queue[:100])
        self.assertGreaterEqual(min(head[g] for g in gens), 2)                 # 0.15 / 7 of 100, per family
        self.assertGreaterEqual(head[order[0]], 80)                            # the rest follows the ranking
        for g in gens:                                                         # inside a family the order is kept
            self.assertEqual([k for f, k in queue if f == g], list(range(100)))
        self.assertEqual([g for g, _ in R.interleave(queues, order, 0.0)[:100]], [order[0]] * 100)

    def test_family_order_is_rank_pool_on_a_hand_built_pool(self):
        gens = ["alpha:funding", "alpha:momentum", "xs_grid"]
        lines = ([synthetic(gens[0], i, 0.0005, wall=4.0) for i in range(3)]
                 + [synthetic(gens[1], i, 0.9, wall=1.0) for i in range(3)]
                 + [synthetic(gens[1], 3, None, status="WAIT", reason="UNCOVERED", wall=0.5, clusters=0)]
                 + [synthetic(gens[2], i, 0.7, wall=2.0) for i in range(2)]
                 + [synthetic(gens[2], 2, None, status="ERROR", wall=1.0, clusters=0),
                    synthetic(gens[2], 3, 0.6, wall=3.0, clusters=0)])
        costs = {gens[0]: 12.0 / 3, gens[1]: 3.5 / 3, gens[2]: 8.0 / 3}        # all attempts / DONE blocks
        state = {"DONE": "COMPLETE", "WAIT": "PENDING", "ERROR": "INFRA_FAILED"}
        pool = {"schema": "research_allocation_pool/v1", "as_of": "2026-01-01T00:00:03Z", "seed": len(lines),
                "criterion_id": "same", "work_unit": "block", "policy": "cost_thompson",
                "arms": [{"arm_id": g, "cpu_seconds_per_unit": costs[g], "cost_evidence_ref": "hand"} for g in gens],
                "observations": [{"unit_id": x["block_id"], "arm_id": x["spec"]["generator"], "criterion_id": "same",
                                  "state": state[x["status"]], "survived": x["spec"]["generator"] == gens[0],
                                  "opportunity_count": x["counts"]["independent_clusters"],
                                  "completed_at": x["finished_utc"], "evidence_ref": "hand"} for x in lines]}
        want = RA.rank_pool(pool)
        order, posterior, decisions = R.rank_families(lines, gens)
        keys = ("arm_id", "score", "sampled_survival_probability", "cpu_seconds_per_unit", "successes", "failures",
                "excluded_observations")
        self.assertEqual([[row[k] for k in keys] for row in decisions[0]["rankings"]],
                         [[row[k] for k in keys] for row in want["rankings"]])
        self.assertEqual(order, [row["arm_id"] for row in want["rankings"]])
        by = {row["arm_id"]: row for row in want["rankings"]}
        self.assertEqual([(by[g]["successes"], by[g]["failures"]) for g in gens], [(3, 0), (0, 3), (0, 2)])
        self.assertEqual(by[gens[2]]["excluded_observations"], {"INFRA_FAILED": 1, "NO_OPPORTUNITY": 1})
        self.assertEqual({g: posterior[g]["mean"] for g in gens}, {gens[0]: 4 / 5, gens[1]: 1 / 5, gens[2]: 1 / 4})
        # cold start: no arm has a measured cost, so rank_pool's pilot policy orders them
        order, posterior, decisions = R.rank_families([], gens)
        self.assertEqual([d["policy"] for d in decisions], ["pilot", "cost_thompson"])
        self.assertEqual(order, [row["arm_id"] for row in decisions[0]["rankings"]])
        self.assertEqual((sorted(order), decisions[1]["status"]), (gens, "WAIT_EVIDENCE"))
        self.assertEqual({row["reason"] for row in decisions[1]["blocked_arms"]}, {"COMPLETE_UNIT_CPU_COST_UNKNOWN"})
        self.assertEqual({posterior[g]["mean"] for g in gens}, {0.5})
        # mixed: the unmeasured arms are piloted first, the measured ones keep their cost_thompson order
        order, _, decisions = R.rank_families(lines[:7], gens)
        self.assertEqual((order[0], sorted(order[1:])), ("xs_grid", gens[:2]))
        self.assertEqual(order[1:], [row["arm_id"] for row in decisions[1]["rankings"]])

    def test_results_steer_the_next_call_and_survivors_are_never_deleted(self):
        self.collect()
        gens = ("xs_grid", "alpha:reversal", "alpha:funding")
        with self.stub({"xs_grid": 0.004}):
            first = self.call(generators=gens)
        self.assertEqual((first["run_this_call"], first["survivors_this_call"], first["fdr"]["m"]), (6, 2, 6))
        self.assertEqual((first["totals"]["survivors_listed"], first["totals"]["survivors_current_level"]), (2, 2))
        self.assertEqual(first["rolling_24h"]["survivors"], 2)
        self.assertTrue(first["fdr"]["power"]["any_can_survive"])        # the confirm stage: 1 / 10,000
        with self.stub({}):
            bare = self.call("--dry-run", "--confirm-draws", "0", generators=gens)
        self.assertEqual((bare["fdr"]["m"], bare["fdr"]["power"]["any_can_survive"], bare["done"]),
                         (6, False, 6))                                  # Changing the plan does not reopen completed tests.
        listed = R.read_jsonl(self.state / "survivors.jsonl")
        done = {x["block_id"]: x for x in self.lines()}
        self.assertEqual({x["block_id"] for x in listed},
                         {b for b, x in done.items() if x["spec"]["generator"] == "xs_grid"})
        for row in listed:
            line = done[row["block_id"]]
            self.assertEqual((row["family"], row["p"], row["net_usdt"], row["cell"], row["question_id"]),
                             ("xs_grid", 0.004, 12.5, ["mom", 2, 0, 4, 0.2], line["best"]["question_id"]))
            self.assertEqual((row["window"], row["pool"]), (line["spec"]["window"], P2))
            self.assertEqual(line["counts"]["survivors_fdr"], 1)
        self.assertEqual((first["steer_on"], first["allocation"]["decisions"][-1]["criterion_id"]),
                         ("family_beats", R.CRITERION["family_beats"]))      # the default, for ordering only
        with self.stub({}):
            plan = self.call("--dry-run", "--steer-on", "by_survivor", pools=(P2, P3), generators=gens)
            post = plan["family_posteriors"]
            self.assertEqual([(post[g]["successes"], post[g]["failures"]) for g in gens], [(2, 0), (0, 2), (0, 2)])
            ranked = plan["allocation"]["decisions"][-1]
            self.assertEqual((ranked["schema"], ranked["policy"], ranked["seed"]),
                             ("research_allocation_decision/v1", "cost_thompson", 6))
            self.assertEqual(plan["family_order"], [row["arm_id"] for row in ranked["rankings"]])
            self.assertEqual([o["generator"] for o in plan["order"][:3]], plan["family_order"])
            self.assertEqual((plan["status"], plan["run_this_call"], len(plan["order"])), ("DRY_RUN", 0, 6))
            self.assertEqual(len(self.lines()), 6)                        # a dry run writes nothing
            second = self.call("--steer-on", "by_survivor", pools=(P2, P3), generators=gens)   # six more, p 0.9
        self.assertEqual([o["block_id"] for o in second["order"]], [o["block_id"] for o in plan["order"]])
        self.assertEqual((second["run_this_call"], second["survivors_this_call"], second["fdr"]["m"]), (6, 0, 12))
        self.assertEqual((second["totals"]["survivors_listed"], second["totals"]["survivors_current_level"]), (2, 0))
        self.assertEqual(R.read_jsonl(self.state / "survivors.jsonl"), listed)   # a stricter level deletes nothing
        # the stricter level also took every success away from the BY criterion; the block's own family null,
        # the default, still tells families apart (ordering only: the hand-off list is the same file)
        after = [self.call("--dry-run", "--steer-on", how, pools=(P2, P3), generators=gens)
                 for how in ("by_survivor", "family_beats")]
        self.assertEqual([[x["family_posteriors"][g]["successes"] for g in gens] for x in after],
                         [[0, 0, 0], [4, 4, 4]])                          # the stub decides BEATS everywhere
        self.assertEqual([x["allocation"]["decisions"][-1]["criterion_id"] for x in after],
                         [R.CRITERION["by_survivor"], R.CRITERION["family_beats"]])
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_handoff_is_the_current_by_set_and_a_pushed_out_block_is_not_handed_on(self):
        # Main 7270139360 #1: A p=0.04 at m=1 is handed on; B p=0.9 makes m=2 and the BY set empty
        self.collect()
        with self.stub({"xs_grid": 0.04}):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        a = self.lines()[0]["block_id"]
        first = R.current_handoff(self.state)
        self.assertEqual(([x["block_id"] for x in first["current"]], first["m"]), ([a], 1))
        with self.stub({"alpha:reversal": 0.9}):
            self.call("--max-blocks", "1", generators=("alpha:reversal",))
        now = R.current_handoff(self.state)
        self.assertEqual((now["current"], now["m"]), ([], 2))
        self.assertEqual([x["block_id"] for x in R.read_jsonl(self.state / "survivors.jsonl")], [a])   # history
        self.assertEqual(self.verify()["status"], "VERIFIED")
        with self.stub({}):                                   # restart and reread: still not handed on
            self.call("--dry-run", generators=("alpha:reversal",))
        self.assertEqual(R.current_handoff(self.state)["current"], [])
        R.P.atomic(self.state / "handoff.json", first)        # a stale file left by a crash, or a replay
        with self.assertRaisesRegex(ValueError, "block_handoff_stale"):
            R.current_handoff(self.state)
        self.assertEqual([x["problem"] for x in self.verify(code=1)["problems"]], ["HANDOFF_STALE"])
        with self.stub({"alpha:reversal": 0.9}):              # the next call rewrites it before any block
            self.call("--max-blocks", "0", generators=("alpha:reversal",))
        self.assertEqual(R.current_handoff(self.state)["current"], [])

    def test_a_crash_between_the_id_record_and_the_receipt_is_credited_once_on_the_rerun(self):
        # Main 7270139360 #2: ids.txt written, receipt write fails once
        self.collect()
        real, fail = R.P.atomic, [True]

        def atomic(path, value):
            if fail and Path(path).parent.name == "receipts":
                fail.pop()
                raise OSError("disk")
            return real(path, value)
        argv = ["--max-blocks", "1"]
        with self.stub({}), mock.patch.object(R.P, "atomic", atomic), self.assertRaises(OSError):
            R.main(["--root", str(self.root), "--runtime", str(self.tmp), "--state", str(self.state), "--start",
                    START, "--end", END, "--generators", "xs_grid", "--draws", "9", "--min-n", "2",
                    "--warmup-hours", "31", "--partial-quarters", "--pool", *P2, *argv])
        self.assertEqual(((self.state / "ids.txt").read_text().split().__len__(), self.lines()), (1, []))
        bad = self.verify(code=1)
        pending = json.loads((self.state / R.PENDING_ATTEMPT).read_bytes())
        self.assertEqual((bad["status"], bad["problems"]),
                         ("VERIFY_FAILED", [dict(problem="PENDING_ATTEMPT_UNRECOVERED", attempt_id=pending["attempt_id"]),
                                            dict(problem="NET_NEW_UNCREDITED_IDS", count=1)]))
        with self.stub({}):
            again = self.call(*argv, generators=("xs_grid",))
        self.assertEqual((again["run_this_call"], again["net_new_effective_this_call"]), (1, 1))
        ok = self.verify()
        self.assertEqual((ok["status"], ok["net_new_credited"], ok["ids_recorded"]), ("VERIFIED", 1, 1))
        with self.stub({}):                                   # the rest: each id credited exactly once
            self.call(generators=("xs_grid",))
        ids = (self.state / "ids.txt").read_text().split()
        self.assertEqual((len(ids), len(set(ids)), sum(x["counts"]["net_new_effective"] for x in self.lines())),
                         (2, 2, 2))
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_resident_observes_frozen_grammar_prefix_across_withdrawal_reentry_and_restart(self):
        from types import SimpleNamespace
        from producer import macos_resident_host as host

        self.collect()
        def observed(result):
            monitor = object.__new__(host.CoarseBlocks)
            monitor.child = SimpleNamespace(poll=lambda: 0)
            monitor.output, monitor.errors = io.BytesIO(P.canonical(result)), io.BytesIO()
            monitor.started, monitor.interval = {}, 120
            return monitor.tick({}, 1)

        def screen(family, probability):
            def fixed(root, spec, index, reserved, workers=1):
                expr = R.expressions(spec["generator"])[0].expr
                rebalance, q = R.FACTORY["rebalances"][0], R.FACTORY["quantile"]
                qid = R.A.alpha_id(expr, rebalance, q, spec["window"], spec["pool"],
                                   spec["fee_bps"], spec["capital"], spec["min_n"])
                result = dict(tool={"fixture": "probability for membership only"}, verdict="FIXTURE",
                              p=probability, p_exact=True, coordinates=1, effective_ids=[qid], clusters=1,
                              best=dict(question_id=qid, expr=expr, rebalance=rebalance, quantile=q))
                return "f"*64, "DONE", None, None, result
            with mock.patch.object(R, "run_block", side_effect=fixed):
                output = self.call("--max-blocks", "1", generators=(family,))
            src = observed(output)["fine_screen_source"]
            self.assertEqual(src["blocks_sha256"], P.digest((self.state/"blocks.jsonl").read_bytes()))
            self.assertEqual(src["handoff_sha256"], P.digest((self.state/"handoff.json").read_bytes()))
            return src, output

        a, raw_a = screen("grammar:volume_price:0", .017)
        self.assertEqual((a["m"], a["survivors"]), (1, 1))
        original, = R.read_jsonl(self.state/"survivors.jsonl")
        source = original["listed_prefix"]
        self.assertEqual(source["sha256"], a["blocks_sha256"])
        self.assertEqual(a["first"]["first_listed"], dict(source, m=1))
        for key in ("question_id", "block_id", "receipt_sha256"):
            self.assertEqual(original[key], a["first"][key])
        b, raw_b = screen("grammar:momentum:0", .9)
        self.assertEqual((b["m"], b["survivors"], b["first"]), (2, 0, None))
        # No writer action from an unchanged restart. An older Host result
        # remains bound to its own prefix; it cannot be compared as B's state.
        restored = self.call("--max-blocks", "0", generators=("grammar:momentum:0",))
        self.assertEqual(observed(restored)["fine_screen_source"], b)
        self.assertEqual(observed(raw_a)["fine_screen_source"], a)
        raw = (self.state/"blocks.jsonl").read_bytes()
        self.assertEqual(P.digest(raw[:source["bytes"]]), a["blocks_sha256"])
        c, _ = screen("grammar:funding:0", .001)
        self.assertEqual((c["m"], c["survivors"]), (3, 2))
        self.assertIn(a["first"]["question_id"], [row["question_id"] for row in R.current_handoff(self.state)["current"]])
        self.assertEqual([row for row in R.read_jsonl(self.state/"survivors.jsonl")
                          if row["question_id"] == a["first"]["question_id"]], [original])
        verified = self.verify()
        self.assertEqual(verified["status"], "VERIFIED")
        self.assertEqual((verified["rolling_24h"]["first_by_listings"], verified["rolling_24h"]["current_by_survivors"]),
                         (2, 2))  # withdrawal and re-entry do not mint another first listing
        # Old children do not fabricate a source. A bad optional source leaves
        # ordinary coarse progress usable with an explicit observation gap.
        legacy = dict(raw_b)
        del legacy["fine_screen_source"]
        self.assertNotIn("fine_screen_source", observed(legacy))
        wrong = dict(raw_b, fine_screen_source=dict(b, m=1))
        self.assertEqual(observed(wrong)["fine_screen_source"]["status"], "UNKNOWN")
        self.assertEqual(observed(wrong)["status"], "RAN")

    def test_survivor_prefix_must_match_replayed_historical_membership(self):
        self.collect()
        with self.stub({"xs_grid": .017}):
            result = self.call("--max-blocks", "1", generators=("xs_grid",))
        location = self.state / "survivors.jsonl"
        row, = R.read_jsonl(location)
        self.assertEqual(result["fine_screen_source"]["first"]["first_listed"]["sha256"],
                         row["listed_prefix"]["sha256"])
        for changes in ({"listed_prefix": dict(row["listed_prefix"], sha256="0"*64)},
                        {"by": dict(row["by"], m=2)}, {"by": dict(row["by"], m=True)}):
            with self.subTest(changes=changes):
                location.write_bytes(P.canonical(dict(row, **changes)) + b"\n")
                resumed = self.call("--max-blocks", "0", generators=("xs_grid",))
                self.assertIsNone(resumed["fine_screen_source"]["first"]["first_listed"])
                self.assertTrue(any(x["problem"] == "SURVIVOR_LISTED_PREFIX_MISMATCH"
                                    for x in R.verify(self.state)["problems"]))

    def test_a_later_real_prefix_cannot_replace_the_first_by_acceptance(self):
        self.collect()
        with self.stub({"xs_grid": .017}):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        history = self.state / "survivors.jsonl"
        first, = R.read_jsonl(history)

        def waiting(root, spec, index, reserved, workers):
            fingerprint = R.inputs_of(index, spec, reserved)[0]
            return fingerprint, "WAIT", "WARMUP", None, dict(tool=dict(status="WAIT_WARMUP"))

        with mock.patch.object(R, "run_block", waiting):
            self.call("--max-blocks", "1", generators=("alpha:reversal",))
        raw = (self.state / "blocks.jsonl").read_bytes()
        current = R.current_handoff(self.state)
        self.assertEqual(current["m"], first["by"]["m"])
        self.assertEqual(current["current"][0]["receipt_sha256"], first["receipt_sha256"])
        self.assertGreater(len(raw), first["listed_prefix"]["bytes"])
        later = dict(first, listed_prefix=dict(bytes=len(raw), sha256=P.digest(raw)))
        history.write_bytes(P.canonical(later) + b"\n")

        restarted = self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertIsNone(restarted["fine_screen_source"]["first"]["first_listed"])
        self.assertEqual(self.verify(code=1)["problems"][0]["problem"], "SURVIVOR_LISTED_PREFIX_MISMATCH")

    def test_first_by_acceptance_can_be_caused_by_a_later_screened_family(self):
        self.collect()
        with self.stub({"alpha:reversal": .9, "xs_grid": .017, "alpha:funding": .001}):
            self.call("--max-blocks", "1", generators=("alpha:reversal",))
            old = self.call("--max-blocks", "1", generators=("xs_grid",))
            self.assertEqual((old["fine_screen_source"]["m"], old["fine_screen_source"]["survivors"]), (2, 0))
            accepted = self.call("--max-blocks", "1", generators=("alpha:funding",))
        rows = R.read_jsonl(self.state / "survivors.jsonl")
        self.assertEqual({row["family"] for row in rows}, {"xs_grid", "alpha:funding"})
        self.assertEqual([row["listed_prefix"]["sha256"] for row in rows],
                         [accepted["fine_screen_source"]["blocks_sha256"]]*2)
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_verified_day_counts_first_by_at_admitting_prefix_only_once(self):
        self.collect()
        old = "2025-01-01T12:00:00Z"
        end = "2025-01-02T12:00:00Z"
        with self.stub({"alpha:reversal": .9, "xs_grid": .018, "alpha:funding": .001}):
            with mock.patch.object(R, "_utc", return_value=old):
                self.call("--max-blocks", "1", generators=("alpha:reversal",))
                self.call("--max-blocks", "1", generators=("xs_grid",))
            with mock.patch.object(R, "_utc", return_value=end):
                self.call("--max-blocks", "1", generators=("alpha:funding",))
                flags = [row["counts"]["survivors_fdr"] for row in self.lines()]
                self.assertEqual(flags, [0, 0, 1])
                window = self.verify()["rolling_24h"]
                self.assertEqual((window["start_exclusive_utc"], window["end_inclusive_utc"]), (old, end))
                self.assertEqual((window["net_new_effective"], window["first_by_listings"],
                                  window["current_by_survivors"], window["fine_worker_claims"]), (1, 2, 2, None))
                self.call("--max-blocks", "0", generators=("alpha:funding",))
                self.assertEqual(self.verify()["rolling_24h"], window)
        with mock.patch.object(R, "_utc", return_value="2025-01-03T12:00:00Z"):
            later = self.verify()["rolling_24h"]
            self.assertEqual((later["net_new_effective"], later["first_by_listings"], later["current_by_survivors"]),
                             (0, 0, 2))

        history = self.state / "survivors.jsonl"
        a, b = R.read_jsonl(history)
        del a["listed_prefix"]
        a["listed_utc"] = end          # observation time cannot stand in for first membership
        history.write_bytes(P.canonical(a) + b"\n" + P.canonical(b) + b"\n")
        with mock.patch.object(R, "_utc", return_value=end):
            legacy = self.verify()["rolling_24h"]
            self.assertEqual((legacy["first_by_listings"], legacy["first_by_listings_observed"],
                              legacy["listings_without_bound_time"], legacy["net_new_effective"]), (None, 1, 1, 1))
            history.write_bytes(P.canonical(b) + b"\n")
            bad = self.verify(code=1)
            self.assertIn("SURVIVOR_FIRST_LISTING_MISSING", [row["problem"] for row in bad["problems"]])
            self.assertIsNone(bad["rolling_24h"]["first_by_listings"])

    def test_verified_day_rejects_shifted_block_credits_with_unchanged_total(self):
        self.collect()
        end = "2025-01-02T12:00:00Z"
        with self.stub({}):
            with mock.patch.object(R, "_utc", return_value="2025-01-01T12:00:00Z"):
                self.call("--max-blocks", "1", generators=("xs_grid",))
            with mock.patch.object(R, "_utc", return_value=end):
                self.call("--max-blocks", "1", generators=("alpha:reversal",))
        with mock.patch.object(R, "_utc", return_value=end):
            before = self.verify()
            self.assertEqual((before["net_new_credited"], before["rolling_24h"]["net_new_effective"]), (2, 1))
            rows = self.lines()
            self.assertEqual([len(json.loads(R.bound_receipt_bytes(self.state, r))["net_new_ids"]) for r in rows], [1, 1])
            for row, shifted in zip(rows, (0, 2)):
                row["counts"]["net_new_effective"] = shifted
            (self.state / "blocks.jsonl").write_bytes(b"".join(P.canonical(row) + b"\n" for row in rows))
            R.write_handoff(self.state)
            bad = self.verify(code=1)
            self.assertEqual((bad["ids_recorded"], bad["net_new_credited"], bad["rolling_24h"]["net_new_effective"]),
                             (2, 2, None))
            self.assertEqual([r["problem"] for r in bad["problems"]], ["NET_NEW_BLOCK_COUNTER_MISMATCH"] * 2)

    def test_legacy_credits_are_bound_to_the_receipts_own_terminal(self):
        blocks = R.enumerate_blocks(["xs_grid"], P.clock(START), P.clock(END), [P2], partial_quarters=True, **KW)
        (self.state / "receipts").mkdir(parents=True)
        end = "2025-01-02T12:00:00Z"
        rows = []
        for block, stamp, labels in zip(blocks, ("2025-01-01T12:00:00Z", end), (("A",), ("B", "C"))):
            ids = [R._sha(label) for label in labels]
            output = dict(tool={"status": "SCREENED"}, effective_ids=ids, coordinates=len(ids), clusters=1,
                          verdict="NOT", p=.9, p_exact=True, best={"question_id": ids[0]})
            with mock.patch.object(R, "_utc", return_value=stamp):
                row, _ = R.commit(self.state, block, ("f" * 64, "DONE", None, None, output), .1, rows)
            self.assertNotIn("attempt_start", row)
            rows.append(row)
        with mock.patch.object(R, "_utc", return_value=end):
            valid = self.verify()
            self.assertEqual((valid["net_new_credited"], valid["rolling_24h"]["net_new_effective"]), (3, 2))
            log = self.state / "blocks.jsonl"
            original = log.read_bytes()
            ghost = dict(rows[0], counts=dict(rows[0]["counts"]), finished_utc=end)
            rows[0]["counts"]["net_new_effective"] = 0
            log.write_bytes(b"".join(P.canonical(row) + b"\n" for row in [*rows, ghost]))
            R.write_handoff(self.state)
            repeated = self.verify(code=1)
            self.assertEqual((repeated["net_new_credited"], repeated["rolling_24h"]["net_new_effective"]), (3, None))
            self.assertIn("ATTEMPT_AFTER_DONE", [r["problem"] for r in repeated["problems"]])
            rows[0]["counts"]["net_new_effective"] = "1"
            log.write_bytes(b"".join(P.canonical(row) + b"\n" for row in rows))
            R.write_handoff(self.state)
            invalid = self.verify(code=1)
            self.assertIsNone(invalid["net_new_credited"])
            self.assertIn("NET_NEW_BLOCK_COUNTER_INVALID", [r["problem"] for r in invalid["problems"]])
            rows[0]["counts"]["net_new_effective"] = 1
            log.write_bytes(original)
            R.write_handoff(self.state)
            paths = [self.state / "receipts" / R.receipt_name(row) for row in rows]
            originals = [path.read_bytes() for path in paths]
            for row, path, swapped in zip(rows, paths, reversed(originals)):
                path.write_bytes(swapped)
                row["receipt_sha256"] = P.digest(swapped)
                row["counts"]["net_new_effective"] = len(json.loads(swapped)["net_new_ids"])
            (self.state / "blocks.jsonl").write_bytes(b"".join(P.canonical(row) + b"\n" for row in rows))
            R.write_handoff(self.state)
            failed = self.verify(code=1)
            self.assertEqual((failed["net_new_credited"], failed["rolling_24h"]["net_new_effective"]), (3, None))
            self.assertEqual([r["problem"] for r in failed["problems"]], ["RECEIPT_TERMINAL_IDENTITY_MISMATCH"] * 2)

    def test_handoff_only_returns_the_snapshot_checked_against_the_same_log_bytes(self):
        self.collect()
        with self.stub({"xs_grid": 0.04}):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        published = R.current_handoff(self.state)
        handoff = self.state / "handoff.json"
        log = self.state / "blocks.jsonl"
        opened = []
        real_open = Path.open

        def open_replacement(path, *args, **kwargs):
            if path in (handoff, log):
                opened.append(path)
                if path == handoff and opened.count(handoff) == 2:
                    R.P.atomic(handoff, dict(published, blocks_sha256="0" * 64, current=[]))
            return real_open(path, *args, **kwargs)

        with mock.patch.object(Path, "open", open_replacement):
            actual = R.current_handoff(self.state)
        self.assertEqual(actual, published)
        self.assertEqual(opened, [handoff, log])

        prefix = R.read_log_bytes(log)
        opened.clear()
        with mock.patch.object(Path, "open", open_replacement):
            self.assertEqual(R.current_handoff(self.state, raw=prefix), published)
        self.assertEqual(opened, [handoff])
        R.P.atomic(handoff, dict(published, current=[]))
        with self.assertRaisesRegex(ValueError, "block_handoff_stale"):
            R.current_handoff(self.state, raw=prefix)

    def test_tampered_done_receipt_can_neither_be_handed_on_nor_recredited(self):
        self.collect()
        with self.stub({"xs_grid": 0.04}):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        line = self.lines()[0]
        path = self.state / "receipts" / (line["block_id"] + ".json")
        raw = path.read_bytes()
        before_ids = (self.state / "ids.txt").read_bytes()
        path.write_bytes(raw + b"\n")
        with self.assertRaisesRegex(ValueError, "RECEIPT_SHA256_MISMATCH"):
            R.current_handoff(self.state)
        with self.stub({}), self.assertRaisesRegex(ValueError, "RECEIPT_SHA256_MISMATCH"):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        self.assertEqual(self.lines(), [line])
        self.assertEqual((self.state / "ids.txt").read_bytes(), before_ids)
        path.write_bytes(raw)
        self.assertEqual(R.current_handoff(self.state)["current"][0]["block_id"], line["block_id"])

    def test_runner_freezes_exact_pages_for_both_generators_and_keeps_one_funding_basis(self):
        self.collect()
        bounds = dict(start="2024-12-29T00:00:00Z", end=END, symbols=P2)
        baseline = R.L.load(self.root, **bounds)
        pins = {}
        for asset, (times, rates, _) in zip(P2, baseline[4]):
            path = self.tmp / (asset + "-funding.json")
            raw = json.dumps([dict(symbol=asset, fundingTime=int(t), fundingRate=str(r), markPrice="21.5")
                              for t, r in zip(times, rates)]).encode()
            path.write_bytes(raw)
            pins[asset] = [dict(path=str(path), bytes=len(raw), sha256=P.digest(raw))]
        index = self.tmp / "funding-index.json"
        R.P.atomic(index, pins)
        digest = P.digest(index.read_bytes())
        real = Path.read_bytes
        reads = []

        def replace_index_after_read(path):
            raw = real(path)
            if path == index:
                reads.append(path)
                path.write_bytes(b"{}")
            return raw

        with mock.patch.object(Path, "read_bytes", replace_index_after_read):
            self.call("--exact-settlements", str(index))
        rows = self.lines()
        self.assertEqual(reads, [index])
        self.assertEqual({x["spec"]["generator"] for x in rows}, {"xs_grid", "alpha:reversal"})
        for row in rows:
            self.assertEqual(row["spec"]["funding_mark_source"], R.EXACT_FUNDING_MARKS)
            output = json.loads((self.state / "receipts" / (row["block_id"] + ".json")).read_bytes())["output"]
            loaded = output["families"][0] if row["spec"]["generator"] == "xs_grid" else output["load"]
            self.assertEqual(loaded["exact_settlement_index_sha256"], digest)
            self.assertGreater(loaded["settlement_mark"]["exact"], 0)
            self.assertEqual(loaded["settlement_mark"]["mark_candle"], 0)
            self.assertEqual(loaded["settlement_mark"]["contract_candle"], 0)
        with self.assertRaisesRegex(ValueError, "block_state_funding_basis_changed"):
            self.call()
        self.assertEqual(self.lines(), rows)
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_incomplete_null_exclusion_ends_block_without_a_p_value_or_trial_credit(self):
        self.collect()

        def batch(_root, **_kw):
            evidence = R.V.incomplete_null_evidence(39, 19, exceedances, R.ALPHA)
            family = dict(status="SCREENED", verdict="UNKNOWN", p=None, p_exact=False, incomplete_null=evidence)
            return dict(schema=R.TOOL_SCHEMA["xs_grid"], families=[family], net_new_ids=[],
                        counts=dict(coordinates=14, batch_window_clusters=0))

        for exceedances, status in ((1, "WAIT"), (11, "DONE")):
            with self.subTest(exceedances=exceedances), mock.patch.object(R.B, "batch", batch):
                self.state = self.tmp / f"state-{exceedances}"
                self.call("--max-blocks", "1", generators=("xs_grid",))
                line = self.lines()[0]
                self.assertEqual((line["status"], line["verdict"], line["p"]), (status, "UNKNOWN", None))
                self.assertEqual(line["counts"]["net_new_effective"], 0)
                self.assertEqual(R.current_handoff(self.state)["current"], [])
                self.assertEqual(R.by_survivors(R.family_results(self.lines())), (set(), 1))
                self.assertEqual(self.verify()["status"], "VERIFIED")
                if status == "WAIT":
                    self.assertEqual(line["wait_reason"], "VERDICT_UNKNOWN")
                    self.assertNotIn("decision_reason", line)
                else:
                    self.assertEqual(line["decision_reason"], "NULL_LOWER_BOUND_EXCLUDES_PROMOTION")
                    arm = R.allocation_pool(self.lines(), ["xs_grid"])["arms"][0]
                    self.assertIsNone(arm["cpu_seconds_per_unit"])

    def test_a_first_stage_beats_is_drawn_again_and_only_the_second_p_stands(self):
        self.collect()
        seen = []

        def batch(root, *, windows, draws, seed, **kw):
            seen.append((draws, seed))
            new = P.clock("2025-01-01T00:00:00Z") == windows[0][0]
            p = 0.04 if draws == 9 else 0.01 if new else 0.5      # both pass the first stage, one the second
            fam = dict(status="SCREENED", verdict="BEATS" if p <= R.ALPHA else "NOT", p=p, p_exact=True,
                       best=dict(kind="mom", lookback=2, skip=0, rebalance=4, quantile=1 / 3,
                                 question_id="%064d" % new, net_usdt=3.0))
            return dict(schema="QF_RESEARCH_BATCH_V2", families=[fam], net_new_ids=["%064d" % new],
                        counts=dict(coordinates=2, batch_window_clusters=1))
        with mock.patch.object(R.B, "batch", batch):
            out = self.call("--confirm-draws", "99", generators=("xs_grid",))
            self.assertEqual(seen, [(9, R.SEED), (99, R.SEED + 1)] * 2)
            cheap = self.call("--confirm-draws", "0", generators=("xs_grid",))       # no second stage declared
        self.assertEqual(seen[4:], [])
        self.assertEqual((out["run_this_call"], out["confirmed_this_call"], out["survivors_this_call"]), (2, 2, 1))
        self.assertTrue(out["fdr"]["power"]["any_can_survive"])   # 1/100 against 0.05 / (2 * 1.5)
        self.assertEqual((cheap["confirmed_this_call"], cheap["survivors_this_call"]), (0, 0))
        self.assertFalse(cheap["fdr"]["power"]["any_can_survive"])
        new, old = self.lines()[:2]
        self.assertEqual([(x["verdict"], x["p"], x["confirmed"], x["counts"]["survivors_fdr"]) for x in (new, old)],
                         [("BEATS", 0.01, True, 1), ("NOT", 0.5, True, 0)])
        self.assertEqual((cheap["run_this_call"], cheap["done"], len(self.lines())), (0, 2, 2))
        receipt = json.loads((self.state / "receipts" / (new["block_id"] + ".json")).read_bytes())
        self.assertEqual(receipt["first_stage"], dict(draws=9, seed=R.SEED, verdict="BEATS", p=0.04))
        self.assertEqual(receipt["spec"]["draws"]["confirm"], 99)
        self.assertEqual([row["p"] for row in R.read_jsonl(self.state / "survivors.jsonl")], [0.01])
        once = lambda verdict: lambda draws, seed: dict(families=[dict(status="SCREENED", verdict=verdict, p=0.5)])
        for spec, verdict in ((dict(draws=9, confirm=99), "NOT"), (dict(draws=9, confirm=9), "BEATS")):
            self.assertIsNone(R.two_stage(dict(draws=spec), once(verdict))[2])
        self.assertEqual(self.verify()["status"], "VERIFIED")

    # (f) ------------------------------------------------------------------------------------------
    def test_second_invocation_while_a_block_runs_is_busy_and_runs_nothing(self):
        self.collect()
        real, busy = R.run_block, []

        def during(*args, **kw):
            if not busy:
                busy.append(self.call(code=R.BUSY))              # a second invocation in the middle of a block
            return real(*args, **kw)
        with mock.patch.object(R, "run_block", during):
            out = self.call()
        self.assertEqual((busy[0]["status"], busy[0]["run_this_call"], busy[0]["qualification"]),
                         ("BUSY", 0, "NOT_GRANTED"))
        ids = [x["block_id"] for x in self.lines()]
        self.assertEqual((out["run_this_call"], len(ids), len(set(ids))), (4, 4, 4))
        with open(self.state / ".lock", "a") as held:            # the lock is the kernel's, not this process's
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(self.call("--draws", "7", code=R.BUSY)["status"], "BUSY")
        self.assertEqual(len(self.lines()), 4)
        self.assertEqual(self.call("--draws", "7")["run_this_call"], 0)

    def test_sampling_only_variants_cannot_change_handoff_or_posterior(self):
        spec = dict(KW, partial_quarters=True)
        lo, hi = (P.clock(s) for s in (START, END))
        a, b = R.enumerate_blocks(("xs_grid",), lo, hi, [P2], **spec)
        changed, _ = R.enumerate_blocks(("xs_grid",), lo, hi, [P2], **spec, confirm=99)
        lines = [dict(synthetic("xs_grid", i, p), **block)
                 for i, (p, block) in enumerate(((0.9, a), (0.015, b), (0.001, changed)))]
        self.assertNotEqual(a["block_id"], changed["block_id"])
        self.assertEqual(R.family_test_id(a["spec"]), R.family_test_id(changed["spec"]))
        for history in (lines[:2], lines):
            self.assertEqual(R.by_survivors(R.family_results(history)), ({b["block_id"]}, 2))
            pool = R.allocation_pool(history, ["xs_grid"])
            self.assertEqual((pool["seed"], len(pool["observations"])), (2, 2))
            self.assertEqual([obs["survived"] for obs in pool["observations"]], [False, True])
        self.assertEqual(R.runnable([changed], lines[:2], {}, [], 0), [])

    def test_incomplete_family_resumes_its_original_plan_when_inputs_change(self):
        lo, hi = (P.clock(s) for s in (START, END))
        kw = dict(KW, partial_quarters=True)
        original, _ = R.enumerate_blocks(("xs_grid",), lo, hi, [P2], **kw)
        changed, _ = R.enumerate_blocks(("xs_grid",), lo, hi, [P2], **kw, confirm=99)
        selected = dict(synthetic("xs_grid", 1, None, status="WAIT", reason="VERDICT_UNKNOWN"), **original)
        later = dict(synthetic("xs_grid", 2, .001), **changed)
        self.assertEqual(R.by_survivors(R.family_results([selected, later])), (set(), 1))
        index = dict(symbols=set(P2), tasks={})
        self.assertEqual(R.runnable([changed], [selected, later], index, [], 0), [original])

    def test_allocation_uses_measured_cpu_including_failed_attempts(self):
        old = synthetic("xs_grid", 0, 0.9, wall=100)
        del old["cpu_seconds"]
        measured = dict(synthetic("xs_grid", 1, 0.9, wall=2), cpu_seconds=8)
        failed = dict(synthetic("xs_grid", 2, None, status="ERROR", wall=5), cpu_seconds=3)
        self.assertIsNone(R.allocation_pool([old], ["xs_grid"])["arms"][0]["cpu_seconds_per_unit"])
        arm, = R.allocation_pool([old, measured, failed], ["xs_grid"])["arms"]
        self.assertEqual(arm["cpu_seconds_per_unit"], 11)
        self.assertIn("attempts=2/completed_family_tests=1", arm["cost_evidence_ref"])

    def test_sigterm_during_real_evaluation_preserves_attempt_and_unknown_cost_on_retry(self):
        self.collect()
        blocks = R.enumerate_blocks(["xs_grid"], P.clock(START), P.clock(END), [P2],
                                    **dict(KW, partial_quarters=True, confirm=9999))
        args = dict(root=str(self.root), dry_run=False, max_blocks=1, budget_seconds=3000.0,
                    max_error_retries=1, workers=1, steer_on="family_beats", explore_floor=None,
                    start=START, end=END, partial_quarters=True, draws=9, confirm_draws=9999)
        script = '''
import fcntl,json,os,signal,sys
from pathlib import Path
from types import SimpleNamespace
sys.path[:0] = json.loads(sys.argv[1])
sys.path.insert(0, str(Path(sys.argv[5]).parent))
import run_research_block as R
assert Path(R.__file__).resolve() == Path(sys.argv[5]).resolve()
a, blocks, state = SimpleNamespace(**json.loads(sys.argv[2])), json.loads(sys.argv[3]), Path(sys.argv[4])
(state / "receipts").mkdir(parents=True, exist_ok=True)
entered = 0
def observe(frame, event, arg):
    global entered
    if event == "call" and frame.f_code is R.V.book.__code__:
        entered += 1
        if entered == 3:
            os.kill(os.getpid(), signal.SIGTERM)
with open(state / ".lock", "a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    sys.setprofile(observe)
    R.run_call(a, state, blocks, {})
'''
        child = subprocess.run([sys.executable, "-B", "-c", script, json.dumps(sys.path), json.dumps(args),
                                json.dumps(blocks), str(self.state), R.__file__], capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, -signal.SIGTERM, child.stderr)
        self.assertEqual(self.lines(), [])
        pending = json.loads((self.state / R.PENDING_ATTEMPT).read_bytes())
        self.assertEqual(self.verify(code=1)["problems"],
                         [dict(problem="PENDING_ATTEMPT_UNRECOVERED", attempt_id=pending["attempt_id"])])
        recovered = self.call("--max-blocks", "1", generators=("xs_grid",))
        failed, done = self.lines()
        self.assertEqual((failed["status"], failed["error"], failed["attempt_outcome"]),
                         ("ERROR", "INTERRUPTED", "INTERRUPTED"))
        self.assertEqual((failed["cpu_seconds"], failed["wall_seconds"], failed["p"]), (None, None, None))
        self.assertEqual(sum(failed["counts"].values()), 0)
        self.assertEqual(failed["block_id"], done["block_id"])
        self.assertEqual((done["status"], recovered["totals"]["attempts"]), ("DONE", 2))
        self.assertEqual(R.by_survivors(R.family_results(self.lines()))[1], 1)
        pool = R.allocation_pool(self.lines(), ["xs_grid"])
        self.assertEqual((pool["arms"][0]["cpu_seconds_per_unit"], pool["arms"][0]["cost_status"]),
                         (None, "UNKNOWN_INTERRUPTED"))
        self.assertEqual(R.rank_families(self.lines(), ["xs_grid"])[2][0]["policy"], "pilot")
        self.assertFalse((self.state / R.PENDING_ATTEMPT).exists())
        before = (self.state / "blocks.jsonl").read_bytes()
        self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertEqual((self.state / "blocks.jsonl").read_bytes(), before)
        self.assertEqual(self.verify()["status"], "VERIFIED")
        # The interruption's original receipt remains verifiable after retry.
        receipt = self.state / "receipts" / R.receipt_name(failed)
        receipt.write_bytes(receipt.read_bytes() + b"\n")
        self.assertIn("RECEIPT_SHA256_MISMATCH", [p["problem"] for p in self.verify(code=1)["problems"]])

    def test_uncommitted_result_survives_recovery_interrupted_twice_and_retry(self):
        self.collect()
        append = R.append

        def stop_before_terminal(path, rows):
            if path.name == "blocks.jsonl":
                raise OSError("before terminal")
            return append(path, rows)

        with self.stub({"xs_grid": 0.04}), mock.patch.object(R, "append", stop_before_terminal), \
                self.assertRaisesRegex(OSError, "before terminal"):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        pending = json.loads((self.state / R.PENDING_ATTEMPT).read_bytes())
        block_id = pending["block_id"]
        rolling = self.state / "receipts" / f"{block_id}.json"
        original = rolling.read_bytes()
        preserved = R.uncommitted_receipt_path(self.state, block_id, pending)
        self.assertFalse(preserved.exists())
        self.assertEqual((self.lines(), self.verify(code=1)["net_new_credited"]), ([], 0))

        changed = json.loads(original)
        changed["attempt_start"]["pid"] += 1
        P.atomic(rolling, changed)
        before = {p: p.read_bytes() for p in self.state.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "RECEIPT_UNCOMMITTED_IDENTITY"):
            self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertEqual({p: p.read_bytes() for p in self.state.rglob("*") if p.is_file()}, before)
        self.assertFalse(preserved.exists())
        rolling.write_bytes(original)

        with mock.patch.object(R, "append", stop_before_terminal), self.assertRaisesRegex(OSError, "before terminal"):
            self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertEqual(preserved.read_bytes(), original)
        self.assertEqual(self.lines(), [])
        preserved.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "RECEIPT_UNCOMMITTED_CHANGED"):
            self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertEqual(preserved.read_bytes(), original + b"\n")
        preserved.write_bytes(original)

        with self.stub({"xs_grid": 0.04}):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        interrupted, done = self.lines()
        self.assertEqual((interrupted["attempt_outcome"], done["status"]), ("INTERRUPTED", "DONE"))
        self.assertEqual(interrupted["uncommitted_receipt_sha256"], P.digest(original))
        self.assertEqual(preserved.read_bytes(), original)
        self.assertNotEqual(rolling.read_bytes(), original)
        self.assertEqual(len(R.current_handoff(self.state)["current"]), 1)
        self.call("--max-blocks", "0", generators=("xs_grid",))
        verdict = self.verify()
        self.assertEqual((verdict["status"], verdict["attempts"], verdict["net_new_credited"]), ("VERIFIED", 2, 1))
        preserved.unlink()
        self.assertIn("RECEIPT_UNCOMMITTED_MISSING", [p["problem"] for p in self.verify(code=1)["problems"]])

    def test_earlier_attempt_receipt_is_not_attributed_to_next_interruption(self):
        self.collect()
        prior_attempt = ("f" * 64, "ERROR", None, "CONTROLLED_ERROR", dict(tool={}))
        with mock.patch.object(R, "run_block", return_value=prior_attempt):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        first, = self.lines()
        path = self.state / "receipts" / R.receipt_name(first)
        previous = path.read_bytes()
        with mock.patch.object(R, "run_block", side_effect=OSError("after next start")), \
                self.assertRaisesRegex(OSError, "after next start"):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        pending = json.loads((self.state / R.PENDING_ATTEMPT).read_bytes())
        self.assertNotEqual(pending["attempt_id"], first["attempt_start"]["attempt_id"])
        self.call("--max-blocks", "0", generators=("xs_grid",))
        interrupted = self.lines()[-1]
        self.assertEqual(interrupted["attempt_outcome"], "INTERRUPTED")
        self.assertNotIn("uncommitted_receipt_sha256", interrupted)
        self.assertEqual(path.read_bytes(), previous)
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_commit_before_pending_cleanup_recovers_without_false_interruption_or_double_credit(self):
        self.collect()
        with self.stub({}), mock.patch.object(R, "finish_attempt", side_effect=OSError("cleanup")), \
                self.assertRaisesRegex(OSError, "cleanup"):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        lines = self.lines()
        self.assertEqual(len(lines), 1)
        self.assertTrue((self.state / R.PENDING_ATTEMPT).exists())
        self.assertEqual(self.verify()["status"], "VERIFIED")
        before = (self.state / "blocks.jsonl").read_bytes()
        self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertFalse((self.state / R.PENDING_ATTEMPT).exists())
        self.assertEqual((self.state / "blocks.jsonl").read_bytes(), before)
        self.assertEqual((self.verify()["attempts"], self.verify()["net_new_credited"]), (1, 1))

    def test_committed_log_before_survivor_publication_recovers_both_outputs_once(self):
        self.collect()
        with self.stub({"xs_grid": 0.04}), mock.patch.object(R, "list_survivors", side_effect=OSError("publish")), \
                self.assertRaisesRegex(OSError, "publish"):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        line, = self.lines()
        before = (self.state / "blocks.jsonl").read_bytes()
        self.assertEqual((line["status"], line["counts"]["survivors_fdr"]), ("DONE", 1))
        self.assertEqual(R.read_jsonl(self.state / "survivors.jsonl"), [])
        self.assertTrue((self.state / R.PENDING_ATTEMPT).exists())
        self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertEqual((self.state / "blocks.jsonl").read_bytes(), before)
        self.assertEqual(len(R.current_handoff(self.state)["current"]), 1)
        self.assertEqual([row["block_id"] for row in R.read_jsonl(self.state / "survivors.jsonl")], [line["block_id"]])
        self.call("--max-blocks", "0", generators=("xs_grid",))
        self.assertEqual(len(R.read_jsonl(self.state / "survivors.jsonl")), 1)
        self.assertEqual((self.verify()["status"], self.verify()["attempts"], self.verify()["net_new_credited"]),
                         ("VERIFIED", 1, 1))

    def test_bad_pending_refuses_writes_and_legacy_complete_state_remains_readable(self):
        self.collect()
        blocks = R.enumerate_blocks(["xs_grid"], P.clock(START), P.clock(END), [P2],
                                    **dict(KW, partial_quarters=True, confirm=9999))
        (self.state / "receipts").mkdir(parents=True)
        index = R.manifest_index(self.root)
        outcome = R.run_block(self.root, blocks[0]["spec"], index, {})
        legacy, _ = R.commit(self.state, blocks[0], outcome, 1.0, [])
        self.assertNotIn("attempt_start", legacy)
        prefix = (self.state / "blocks.jsonl").read_bytes()
        pending = R.start_attempt(self.state, blocks[1], index, {})
        path = self.state / R.PENDING_ATTEMPT
        bad = dict(pending, log_prefix_sha256="0" * 64)
        bad["attempt_id"] = R._sha({k: v for k, v in bad.items() if k != "attempt_id"})
        R.P.atomic(path, bad)
        before = {p: p.read_bytes() for p in self.state.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "block_pending_invalid:prefix"):
            self.call("--max-blocks", "1", generators=("xs_grid",))
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertEqual(self.verify(code=1)["problems"][0]["problem"], "PENDING_ATTEMPT_INVALID")
        path.unlink()                         # isolate the legacy reader from the deliberately corrupt marker
        self.call("--max-blocks", "1", generators=("xs_grid",))
        self.assertTrue((self.state / "blocks.jsonl").read_bytes().startswith(prefix))
        self.assertEqual((self.verify()["status"], len(self.lines())), ("VERIFIED", 2))

    # (g) ------------------------------------------------------------------------------------------
    def test_budget_defers_only_the_unaffordable_generator(self):
        self.collect()
        slow, fast = "xs_grid", "alpha:reversal"
        wall = {slow: 120.0, fast: 1.0}
        cpu = {slow: 0.001, fast: 1.0}
        elapsed = {"wall": 0.0, "cpu": 0.0}
        evaluate = R.run_block

        def measured(root, spec, *args):
            outcome = evaluate(root, spec, *args)
            elapsed["wall"] += wall[spec["generator"]]
            elapsed["cpu"] += cpu[spec["generator"]]
            return outcome

        with mock.patch.object(R, "_clock", lambda: elapsed["wall"]), \
             mock.patch.object(R.time, "process_time", lambda: elapsed["cpu"]), \
             mock.patch.object(R, "run_block", measured):
            for generator in (slow, fast):
                self.call("--max-blocks", "1", generators=(generator,))
            planned = self.call("--dry-run", "--budget-seconds", "20")
            self.assertEqual([r["generator"] for r in planned["order"]], [slow, fast])
            run = self.call("--budget-seconds", "20")
            self.assertEqual((run["run_this_call"], run["stop"], run["remaining"]), (1, "BUDGET", 1))
            self.assertEqual(run["order"], planned["order"][1:])
            self.assertEqual(self.lines()[-1]["block_id"], run["order"][0]["block_id"])
            retry = self.call("--budget-seconds", "20")
            self.assertEqual((retry["run_this_call"], retry["stop"], retry["remaining"]), (0, "BUDGET", 1))
            resumed = self.call("--budget-seconds", "150")
            self.assertEqual(resumed["order"], planned["order"][:1])
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_history_estimation_can_exhaust_the_budget_before_admission(self):
        self.collect()
        elapsed = [0.0]
        median = R.statistics.median

        def slow_estimate(values):
            elapsed[0] += 8.0
            return median(values)

        with mock.patch.object(R, "_clock", lambda: elapsed[0]):
            self.call("--max-blocks", "1", generators=("xs_grid",))
            with mock.patch.object(R.statistics, "median", slow_estimate):
                run = self.call("--budget-seconds", "6", generators=("xs_grid",))
        self.assertEqual((run["run_this_call"], run["remaining"], run["stop"]), (0, 1, "BUDGET"))
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_budget_stop_leaves_a_consistent_state(self):
        self.collect()
        ticks = itertools.count(0, 10)                           # every clock read is ten seconds later
        with mock.patch.object(R, "_clock", lambda: next(ticks)):
            first = self.call("--budget-seconds", "15", pools=(P2, P3))
        # an unmeasured generator is started once; the next block would begin after the budget
        self.assertEqual((first["stop"], first["run_this_call"], first["remaining"], first["exhausted"]),
                         ("BUDGET", 1, 7, False))
        lines = self.lines()
        self.assertEqual((len(lines), lines[0]["wall_seconds"]), (1, 10.0))
        self.assertEqual([p.name for p in (self.state / "receipts").iterdir()], [lines[0]["block_id"] + ".json"])
        self.assertEqual(self.verify()["status"], "VERIFIED")
        # with a measured median the runner does not start a block it cannot finish inside the budget
        generator = lines[0]["spec"]["generator"]
        ticks = itertools.count(0, 4)
        with mock.patch.object(R, "_clock", lambda: next(ticks)):
            tight = self.call("--budget-seconds", "13", pools=(P2, P3), generators=(generator,))
        self.assertEqual((tight["stop"], tight["run_this_call"], len(self.lines())), ("BUDGET", 0, 1))
        rest = self.call(pools=(P2, P3))
        self.assertEqual((rest["stop"], rest["run_this_call"], rest["remaining"], rest["exhausted"]),
                         ("QUEUE_EMPTY", 7, 0, True))
        ids = [x["block_id"] for x in self.lines()]
        self.assertEqual((len(ids), len(set(ids))), (8, 8))
        self.assertEqual(self.verify()["status"], "VERIFIED")

    # (h) ------------------------------------------------------------------------------------------
    def test_exhausted_when_every_block_is_done_or_waits_on_unchanged_inputs(self):
        self.collect()
        first = self.call(pools=(P2, P3))
        # LATE has no candle before Jan 2: the tools report it missing for the December window
        self.assertEqual((first["blocks_total"], first["done"], first["wait"], first["error"]),
                         (8, 6, {"SYMBOLS": 2}, 0))
        self.assertEqual((first["remaining"], first["exhausted"], first["stop"]), (0, True, "QUEUE_EMPTY"))
        self.assertEqual(first["windows"], dict(total=2, whole_quarters=0, clipped_left_out=0))
        self.assertEqual(first["independent_clusters_basis"]["additive_across_blocks"], False)
        waits = [x for x in self.lines() if x["status"] == "WAIT"]
        self.assertEqual({(x["spec"]["generator"], x["spec"]["window"][0], tuple(x["spec"]["pool"])) for x in waits},
                         {(g, "2024-12-30T07:00:00Z", tuple(P3)) for g in ("xs_grid", "alpha:reversal")})
        self.assertTrue(all(sum(x["counts"].values()) == 0 for x in waits))
        again = self.call(pools=(P2, P3))
        self.assertEqual((again["run_this_call"], again["exhausted"]), (0, True))
        self.assertEqual(again["supply_exhausted_at_utc"], first["supply_exhausted_at_utc"])
        self.assertEqual(again["supply_exhausted_at_utc"], self.lines()[-1]["finished_utc"])
        more = self.call("--dry-run", pools=(P2, P3), generators=("xs_grid", "alpha:reversal", "alpha:funding"))
        self.assertEqual((more["exhausted"], more["remaining"], more["supply_exhausted_at_utc"]), (False, 4, None))

    def test_verdict_unknown_waits_and_stays_in_the_denominator(self):
        self.collect()
        # a window that runs to the edge of the acquired funding clock cannot prove its last cost hours
        out = self.call("--end", "2025-01-04T00:00:00Z", generators=("xs_grid",))
        self.assertEqual((out["done"], out["wait"], out["fdr"]["m"], out["exhausted"]),
                         (1, {"VERDICT_UNKNOWN": 1}, 2, True))
        unknown = next(x for x in self.lines() if x["status"] == "WAIT")
        self.assertEqual((unknown["verdict"], unknown["p"], sum(unknown["counts"].values())), ("UNKNOWN", None, 0))
        self.assertEqual(self.call("--end", "2025-01-04T00:00:00Z", generators=("xs_grid",))["run_this_call"], 0)

    def test_error_is_retried_at_most_once_and_keeps_its_text(self):
        self.collect()
        with mock.patch.object(R, "run_xs", side_effect=RuntimeError("boom")):
            first = self.call(generators=("xs_grid",))
            self.assertEqual((first["error"], first["remaining"], first["exhausted"]), (2, 2, False))
            second = self.call(generators=("xs_grid",))
            self.assertEqual((second["run_this_call"], second["error"], second["exhausted"]), (2, 2, True))
            self.assertEqual(self.call(generators=("xs_grid",))["run_this_call"], 0)
        self.assertEqual([(x["status"], x["error"]) for x in self.lines()], [("ERROR", "RuntimeError:boom")] * 4)
        self.assertEqual(self.call(generators=("xs_grid",))["run_this_call"], 0)      # still spent
        healed = self.call("--max-error-retries", "2", generators=("xs_grid",))
        self.assertEqual((healed["run_this_call"], healed["done"], healed["error"]), (2, 2, 0))
        self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_reserved_window_waits_through_the_tool_until_the_reservation_changes(self):
        self.collect()
        day = lambda d: datetime(2025, 1, d, tzinfo=timezone.utc)
        self.reserved = {"20250102-20250103": (day(2), day(3))}
        first = self.call()
        self.assertEqual((first["done"], first["wait"], first["exhausted"]), (2, {"RESERVED_WINDOW": 2}, True))
        self.assertEqual({x["spec"]["window"][0] for x in self.lines() if x["status"] == "DONE"},
                         {"2024-12-30T07:00:00Z"})
        self.assertEqual(self.call()["run_this_call"], 0)
        self.reserved = {}
        self.assertEqual(self.call()["done"], 4)

    def test_cli_refuses_a_runtime_without_research_configuration_and_missing_inputs(self):
        with mock.patch.object(C, "node_research", return_value=None), \
                self.assertRaisesRegex(SystemExit, "panel_runtime_without_research_configuration"):
            self.call()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            R.main(["--state", str(self.state)])
        self.assertEqual(e.exception.code, 2)
        pools = self.tmp / "pools.json"
        pools.write_text(json.dumps([P2, P3]))
        self.collect()
        out = self.call("--dry-run", "--pools-file", str(pools), pools=())
        self.assertEqual((out["blocks_total"], out["order_planned"], self.state.exists()), (8, 8, False))


if __name__ == "__main__":
    unittest.main()
