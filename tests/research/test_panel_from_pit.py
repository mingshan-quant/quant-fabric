"""PIT acquisition root -> panel arrays. Synthetic archives are engineering inputs, never alpha evidence."""

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from decimal import Decimal
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from qf.research import pit_history as P  # noqa: E402
import panel_from_pit as L  # noqa: E402
import vec_panel_screen as V  # noqa: E402

H = L.HOUR


class Fixture:
    """Three perpetuals; LATE lists on Jan 2 and its Jan-1 hours have no candle; mark archive of B is absent."""

    def __init__(self, cut_funding_from=None):
        self.symbols = ("AAAUSDT", "BBBUSDT", "LATEUSDT")
        self.cut = cut_funding_from          # published funding archive missing its tail from this time

    def read(self, url):
        if url.startswith(P.INDEX):
            prefix = parse_qs(urlsplit(url).query)["prefix"][0]
            body = "".join("<CommonPrefixes><Prefix>" + escape(prefix + s + "/") + "</Prefix></CommonPrefixes>"
                           for s in self.symbols)
            return ('<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Prefix>' + escape(prefix)
                    + "</Prefix><IsTruncated>false</IsTruncated>" + body + "</ListBucketResult>").encode()
        key = unquote(url.removeprefix(P.ARCHIVE)).removesuffix(".CHECKSUM")
        raw = self.archive(key)
        return (P.digest(raw) + "  " + Path(key).name + "\n").encode() if url.endswith(".CHECKSUM") else raw

    def archive(self, key):
        parts = key.split("/")
        period, kind, sym = parts[3], parts[4], parts[5]
        monthly = period == "monthly"
        day = datetime.strptime(Path(key).stem[-(7 if monthly else 10):], "%Y-%m" if monthly else "%Y-%m-%d")
        day = day.replace(tzinfo=timezone.utc)
        stop = (day.replace(day=28) + timedelta(days=4)).replace(day=1) if monthly else day + timedelta(days=1)
        rows, at = [], day
        price, g, fr = {"AAAUSDT": (10.0, .001, "0.0002"), "BBBUSDT": (20.0, .003, "0.0001"),
                        "LATEUSDT": (5.0, -.002, "0.0004")}[sym]
        while at < stop:
            t = int(at.timestamp() * 1000)
            listed = not (sym == "LATEUSDT" and at < datetime(2025, 1, 2, tzinfo=timezone.utc))
            if kind == "fundingRate":
                if listed and at.hour % 8 == 0 and not (self.cut and at >= self.cut):
                    rows.append(f"{t + 1},8,{fr}")
            elif listed and not (sym == "BBBUSDT" and kind == "markPriceKlines"):
                p = price * (1 + g * at.hour) * (1.0005 if kind == "markPriceKlines" else 1)
                rows.append(f"{t},{p},{p * 1.01},{p * 0.99},{p},7,{t + 3599999},0,1,0,0,0")
            at += timedelta(hours=1)
        head = ("calc_time,funding_interval_hours,last_funding_rate" if kind == "fundingRate" else
                "open_time,open,high,low,close,volume,close_time,quote_volume,count,"
                "taker_buy_volume,taker_buy_quote_volume,ignore")
        s = io.BytesIO()
        with zipfile.ZipFile(s, "w", zipfile.ZIP_DEFLATED) as z:
            # a fixed member time: the reader fetches the checksum and the body separately, and the zip clock
            # ticks every two seconds, so "now" made the two builds differ in 2 of 26,501 (pit_checksum_mismatch)
            member = zipfile.ZipInfo(Path(key).name.removesuffix(".zip") + ".csv", date_time=(2025, 1, 1, 0, 0, 0))
            z.writestr(member, head + "\n" + "\n".join(rows) + ("\n" if rows else ""), zipfile.ZIP_DEFLATED)
        return s.getvalue()


def flow(symbol, stamp):
    """(quote volume, trades, taker-buy quote volume) FlowFixture writes for one bar; exact as decimal text."""
    hour, k = stamp // H, ("AAAUSDT", "BBBUSDT", "LATEUSDT").index(symbol)
    quote = 1000 + 10 * (hour % 11) + 100 * k
    return float(quote), float(3 + hour % 7 + k), quote * (1 + (hour + k) % 5) / 8


class FlowFixture(Fixture):
    """Fixture whose kline columns 7, 8 and 10 move with the hour and the symbol (`taker` overrides column 10)."""

    def __init__(self, taker=None, edit=None):
        super().__init__()
        self.taker, self.edit = taker, edit          # edit(symbol, open_ms, columns): rewrite one row's text

    def archive(self, key):
        raw, parts = super().archive(key), key.split("/")
        if parts[4] != "klines":
            return raw
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            (name,) = z.namelist()
            head, *lines = z.read(name).decode().splitlines()
        for i, line in enumerate(lines):
            c = line.split(",")
            quote, count, taker = flow(parts[5], int(c[0]))
            c[7], c[8], c[10] = repr(quote), str(int(count)), self.taker or repr(taker)
            if self.edit:
                self.edit(parts[5], int(c[0]), c)
            lines[i] = ",".join(c)
        s = io.BytesIO()
        with zipfile.ZipFile(s, "w", zipfile.ZIP_DEFLATED) as z:
            member = zipfile.ZipInfo(name, date_time=(2025, 1, 1, 0, 0, 0))
            z.writestr(member, "".join(x + "\n" for x in [head] + lines), zipfile.ZIP_DEFLATED)
        return s.getvalue()


def flow_root(test, **options):
    t = tempfile.TemporaryDirectory()
    test.addCleanup(t.cleanup)
    root, src = Path(t.name).resolve() / "inputs", FlowFixture(**options)
    P.initialize(root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
    P.discover(root, requests=100, read=src.read)
    P.collect(root, files=1000, read=src.read)
    return root


def panel_digest(out):
    """sha256 over the seven values load returns: arrays with shape and dtype, then the report."""
    ms, opn, close, qvol, funding, known, report = out
    h = hashlib.sha256()
    for a in (ms, opn, close, qvol, known) + tuple(a for row in funding for a in row):
        h.update(str((a.shape, a.dtype.str)).encode() + np.ascontiguousarray(a).tobytes())
    h.update(json.dumps(report, sort_keys=True, separators=(",", ":")).encode())
    return h.hexdigest()


class Load(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve() / "inputs"
        self.src = Fixture()
        P.initialize(self.root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
        P.discover(self.root, requests=100, read=self.src.read)

    def collect_all(self):
        P.collect(self.root, files=1000, read=self.src.read)

    def test_opt_in_price_feature_archives_keep_signed_values_and_lag_exactly_one_hour(self):
        start, end = "2025-01-01T00:00:00Z", "2025-01-02T00:00:00Z"
        stamp = P.clock(start)
        kind = "premiumIndexKlines"
        fixture = Fixture()
        public_read = fixture.read

        def read(url):
            if kind not in url or not url.startswith(P.ARCHIVE):
                return public_read(url)
            key = unquote(url.removeprefix(P.ARCHIVE)).removesuffix(".CHECKSUM")
            name = Path(key).name
            raw = io.BytesIO()
            values = ["-0.002", "0", "0.003"]
            rows = [f"{stamp+i*H},{price},{price},{price},{price},0,{stamp+(i+1)*H-1},0,0,0,0,0"
                    for i, price in enumerate(values)]
            with zipfile.ZipFile(raw, "w") as target:
                target.writestr(name.removesuffix(".zip") + ".csv", "\n".join(rows))
            zip_body = raw.getvalue()
            return (P.digest(zip_body) + "  " + name + "\n").encode() if url.endswith(".CHECKSUM") else zip_body

        with tempfile.TemporaryDirectory() as root:
            original = P.load_manifest(self.root)
            self.assertNotIn("price_features", original["config"])
            P.initialize(root, start, end, candle_archive="daily", price_features=[kind, "indexPriceKlines"])
            P.discover(root, read=read)
            P.collect(root, files=5, symbols=["AAAUSDT"], read=read)
            grid, values = L.load_price_feature_closes(root, start=start, end=end, symbols=["AAAUSDT"])
            self.assertEqual(grid[0], stamp)
            self.assertTrue(np.isnan(values[kind][0, 0]))
            self.assertEqual(values[kind][1:4, 0].tolist(), [-0.002, 0, 0.003])
            self.assertTrue(np.isnan(values[kind][4:, 0]).all())
            self.assertGreater(values["indexPriceKlines"][1, 0], 0)
            start_second = datetime.fromtimestamp((stamp + H) / 1000, timezone.utc)
            with self.assertRaisesRegex(ValueError, "panel_reserved_window"):
                L.load_price_feature_closes(root, start=start_second.isoformat(), end=end,
                    symbols=["AAAUSDT"], reserved={"previous": (start_second - timedelta(hours=1), start_second)})

    def test_full_root_projects_every_symbol_with_listing_gap_and_disclosed_marks(self):
        self.collect_all()
        ms, opn, close, qvol, funding, known, rep = L.load(self.root, end="2025-01-03T12:00:00Z")
        self.assertEqual(rep["kept"], ["AAAUSDT", "BBBUSDT", "LATEUSDT"])
        self.assertEqual((opn.shape, rep["uncovered"], rep["no_candles"]), ((60, 3), [], []))
        # proof runs between observed settlements only; the clock beyond the window end proves its edge
        self.assertFalse(known[0].any())                       # first settlement is 1 ms into hour 0
        self.assertTrue(known[1:, :2].all())
        self.assertFalse(known[:25, 2].any())                  # LATE: nothing before its first settlement
        self.assertTrue(known[25:, 2].all())
        self.assertTrue(np.isnan(opn[:24, 2]).all() and np.isfinite(opn[24:, 2]).all())
        self.assertTrue(np.isfinite(opn[:, :2]).all())
        self.assertAlmostEqual(qvol[5, 0], 7 * close[5, 0])
        self.assertEqual([f[0].size for f in funding], [8, 8, 5])
        self.assertEqual(int(funding[0][0][0]), P.clock("2025-01-01T00:00:00Z") + 1)  # raw ms clock kept
        self.assertAlmostEqual(funding[0][2][0], 10.0 * 1.0005)                        # mark candle open
        self.assertAlmostEqual(funding[1][2][0], 20.0)                                  # contract fallback
        self.assertEqual(rep["settlement_mark"], dict(mark_candle=13, contract_candle=8, missing_cost_unknown=0))
        rows = V.screen(ms, opn, close, qvol, funding, [("mom", 2, 0, 4, 1 / 3), ("carry", 8, 0, 8, 1 / 3)],
                        start=48, end=59, capital=600, fee_bps=15, min_n=3, cost_known=known)
        self.assertTrue(all(r["status"] == "COMPLETE" and r["periods"] > 0 for r in rows), rows)

    def test_exact_settlements_preserve_clock_and_refuse_mismatched_originals(self):
        self.collect_all()
        end = "2025-01-03T12:00:00Z"
        args = dict(end=end, symbols=["BBBUSDT"])
        baseline = L.load(self.root, **args)
        stamps, rates, approximate = baseline[4][0]
        self.assertEqual(baseline[-1]["settlement_mark"]["contract_candle"], len(stamps))
        events = [dict(symbol="BBBUSDT", fundingTime=int(stamp), fundingRate=str(rate), markPrice="21.5")
                  for stamp, rate in zip(stamps, rates)]
        source = self.root / "settlement.json"
        index = self.root / "settlement-index.json"

        def publish(rows):
            raw = json.dumps(rows).encode()
            source.write_bytes(raw)
            index.write_text(json.dumps({"BBBUSDT": [dict(path=str(source), bytes=len(raw), sha256=P.digest(raw))]}))

        publish(events)
        exact = L.load(self.root, **args, exact_settlements=index)
        for old, new in zip((*baseline[:4], *baseline[4][0][:2], baseline[5]),
                            (*exact[:4], *exact[4][0][:2], exact[5])):
            np.testing.assert_array_equal(old, new)
        self.assertTrue((approximate != exact[4][0][2]).all())
        np.testing.assert_array_equal(exact[4][0][2], np.full(len(stamps), 21.5))
        self.assertEqual(exact[-1]["settlement_mark"],
                         dict(mark_candle=0, contract_candle=0, missing_cost_unknown=0, exact=len(stamps)))
        self.assertEqual(exact[-1]["exact_settlement_index_sha256"], P.digest(index.read_bytes()))
        bad_pages = [
            (events[:-1], "panel_exact_archive_mismatch"),
            (events + [dict(events[0], fundingTime=int(stamps[0]) + 1)], "panel_exact_archive_mismatch"),
            ([dict(events[0], fundingRate="0.00010000000000000000001"), *events[1:]], "panel_exact_archive_mismatch"),
            ([dict(events[0], rateType="Special"), *events[1:]], "panel_exact_event_identity"),
            (events + events[:1], "panel_exact_event_identity"),
        ]
        for rows, message in bad_pages:
            with self.subTest(message=message):
                publish(rows)
                with self.assertRaisesRegex(ValueError, message):
                    L.load(self.root, **args, exact_settlements=index)
        publish(events)
        source.write_bytes(source.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "pit_pin_changed"):
            L.load(self.root, **args, exact_settlements=index)

    def test_duplicate_symbols_are_rejected_before_projection(self):
        self.collect_all()
        with self.assertRaisesRegex(ValueError, "panel_duplicate_symbols"):
            L.load(self.root, symbols=["AAAUSDT", "AAAUSDT"])

    def test_proof_needs_two_observed_settlements_within_the_shorter_interval(self):
        h = H
        proven = lambda clock: [tuple(x) for x in L._proven([], {k * h: v * h for k, v in clock.items()})]
        self.assertEqual(proven({0: 8, 8: 8, 16: 8}), [(0, 16 * h)])
        # GPT 6101399556: 8h->4h clock change; a missed 4h settlement leaves the same visible input
        self.assertEqual(proven({0: 8, 8: 4, 12: 4}), [(8 * h, 12 * h)])
        # Main 7250549024: month edge, first settlement of the new month missing (16 h apart)
        self.assertEqual(proven({-8: 8, 8: 8, 16: 8}), [(8 * h, 16 * h)])
        self.assertEqual(proven({0: 8}), [])

    def test_half_downloaded_window_keeps_every_symbol_and_lists_the_uncovered_ranges(self):
        P.collect(self.root, files=4, read=self.src.read)
        _, opn, *_, rep = L.load(self.root)
        self.assertTrue(rep["uncovered"])
        self.assertEqual(rep["discovered"], 3)
        self.assertEqual(set(rep["kept"]) | set(rep["no_candles"]), {"AAAUSDT", "BBBUSDT", "LATEUSDT"})

    def patched(self, edit):
        """Load with an edited copy of the manifest state (the root itself is never touched)."""
        real = P.load_manifest
        def fake(root, **kw):
            state = real(root, **kw)
            for key, task in state["tasks"].items():
                edit(key, task)
            return state
        L.P.load_manifest = fake
        self.addCleanup(setattr, L.P, "load_manifest", real)

    def test_per_month_coverage_keeps_coins_with_a_missing_or_pending_month(self):
        # GPT 6101232750: A=ACQ/ACQ/ACQ, B=MISSING first day, C=PENDING last day; all three stay
        self.collect_all()
        day = lambda d: P.clock(f"2025-01-0{d}T00:00:00Z")
        def edit(key, task):
            if task["kind"] == "klines" and task["symbol"] == "BBBUSDT" and task["start_ms"] == day(1):
                task["state"] = "MISSING"
            if task["kind"] == "klines" and task["symbol"] == "AAAUSDT" and task["start_ms"] == day(3):
                task["state"] = "PENDING"
        self.patched(edit)
        _, opn, *_, rep = L.load(self.root)
        self.assertEqual(rep["kept"], ["AAAUSDT", "BBBUSDT", "LATEUSDT"])
        self.assertEqual(sorted((u["symbol"], u["state"], u["start_ms"]) for u in rep["uncovered"]),
                         [("AAAUSDT", "PENDING", day(3)), ("BBBUSDT", "MISSING", day(1))])
        self.assertTrue(np.isnan(opn[48:, 0]).all() and np.isfinite(opn[:48, 0]).all())
        self.assertTrue(np.isnan(opn[:24, 1]).all() and np.isfinite(opn[24:, 1]).all())

    def test_unproven_funding_is_unknown_cost_not_zero(self):
        # Main 7249909715 case 1: full candles, every funding task PENDING
        self.collect_all()
        *_, full = L.load(self.root)
        self.patched(lambda key, task: task.update(state="PENDING") if task["kind"] == "fundingRate" else None)
        ms, opn, close, qvol, funding, known, rep = L.load(self.root)
        self.assertEqual(rep["kept"], full["kept"])
        self.assertEqual([f[0].size for f in funding], [0, 0, 0])
        self.assertFalse(known.any())
        self.assertEqual({u["kind"] for u in rep["uncovered"]}, {"fundingRate"})
        rows = V.screen(ms, opn, close, qvol, funding, [("mom", 2, 0, 4, 1 / 3), ("carry", 24, 0, 8, 1 / 3)],
                        start=30, end=71, capital=600, fee_bps=15, min_n=3, cost_known=known)
        self.assertEqual(rows[0]["status"], "INCOMPLETE")      # a held leg crosses unproven funding
        self.assertIsNone(rows[0]["net_usdt"])
        self.assertEqual(rows[1]["periods"], 0)                 # carry has no proven lookback to rank on

    def test_acquired_but_truncated_funding_archive_is_unknown_cost(self):
        # Main 7250262473 case 1: every funding task ACQUIRED, checksum good, tail day absent
        self.collect_all()
        ms, opn, close, qvol, funding, known, full = L.load(self.root, end="2025-01-03T12:00:00Z")
        grid = [("mom", 2, 0, 4, 1 / 3)]
        kw = dict(start=30, end=59, capital=600, fee_bps=15, min_n=3)
        self.assertEqual(V.screen(ms, opn, close, qvol, funding, grid, cost_known=known, **kw)[0]["status"],
                         "COMPLETE")
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name).resolve() / "inputs"
        P.initialize(root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
        src = Fixture(cut_funding_from=datetime(2025, 1, 3, tzinfo=timezone.utc))
        P.discover(root, requests=100, read=src.read)
        P.collect(root, files=1000, read=src.read)
        self.assertTrue(all(t["state"] == "ACQUIRED" for t in P.load_manifest(root)["tasks"].values()))
        ms, opn, close, qvol, funding, known, rep = L.load(root, end="2025-01-03T12:00:00Z")
        self.assertEqual([f[0].size for f in funding], [6, 6, 3])
        # proof ends at the last observed settlement (Jan 2 16:00:00.001); a fixed clock is not assumed
        self.assertTrue(known[1:40, :2].all())
        self.assertFalse(known[40:].any())
        row = V.screen(ms, opn, close, qvol, funding, grid, cost_known=known, **kw)[0]
        self.assertEqual(row["status"], "INCOMPLETE")
        self.assertIsNone(row["net_usdt"])

    def test_settlement_without_any_price_is_unknown_cost(self):
        self.collect_all()
        def edit(key, task):                                    # drop LATE's day-2 candles and marks
            if task["symbol"] == "LATEUSDT" and task["kind"] != "fundingRate" and task["start_ms"] == P.clock("2025-01-02T00:00:00Z"):
                task["state"] = "PENDING"
        self.patched(edit)
        *_, known, rep = L.load(self.root)
        self.assertEqual(rep["settlement_mark"]["missing_cost_unknown"], 3)
        self.assertEqual(int((~known[24:48, 2]).sum()), 3)

    def test_reserved_window_is_refused(self):
        from datetime import datetime as D
        self.collect_all()
        hold = {"20250102-20250103": (D(2025, 1, 2, tzinfo=timezone.utc), D(2025, 1, 3, tzinfo=timezone.utc))}
        with self.assertRaisesRegex(ValueError, "panel_reserved_window"):
            L.load(self.root, reserved=hold)
        *_, rep = L.load(self.root, start="2025-01-03T00:00:00Z", reserved=hold)
        self.assertTrue(rep["reserved_checked"])

    def test_reads_while_a_collector_holds_the_lock_and_leaves_the_root_unchanged(self):
        self.collect_all()
        before = sorted((p.relative_to(self.root), p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file())
        with P.locked(self.root):
            *_, rep = L.load(self.root, start="2025-01-02T00:00:00Z")
        self.assertEqual(rep["hours"], 48)
        after = sorted((p.relative_to(self.root), p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(before, after)

    def declared_runtime(self, windows=None):
        """A research runtime with a declared configuration and the given (default: no) reservations."""
        from unittest import mock
        import continuing_plan as C
        for name, value in (("node_research", {"declared": "fixture"}), ("research_reserved_windows", windows or {})):
            patcher = mock.patch.object(C, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return str(self.root.parent)

    def publish_day(self, day, symbols):
        def response(url):
            parsed = urlsplit(url)
            q = parse_qs(parsed.query)
            left, symbol = int(q["startTime"][0]), q["symbol"][0]
            if parsed.path.endswith("/fundingRate"):
                return P.canonical([dict(symbol=symbol, fundingTime=left + 1,
                                         fundingRate=rate, markPrice=mark, rateType=kind)
                                    for rate, mark, kind in [("0.001", "117", "Regular"),
                                                            ("0.002", "119", "Special")]])
            return P.canonical([[t, "10", "12", "8", "11", "5", t + H - 1, "71", 1, "0", "0", "0"]
                                for t in range(left, left + 24 * H, H)])
        self.assertTrue(P.collect_closed_day(self.root, day, symbols, read=response)["complete"])

    def test_published_closed_day_uses_exact_settlement_marks_and_both_event_types(self):
        self.publish_day("2025-01-01", ["AAAUSDT", "BBBUSDT"])
        ms, opn, close, volume, funding, known, report = L.load_closed_days(
            self.root, start="2025-01-01T00:00:00Z", end="2025-01-02T00:00:00Z", symbols=["BBBUSDT", "AAAUSDT"])
        self.assertEqual(opn.shape, (24, 2))
        self.assertTrue(known.all() and (opn == 10).all() and (close == 11).all() and (volume == 71).all())
        self.assertEqual(report["settlement_mark"]["exact"], 4)
        self.assertEqual(report["kept"], ["AAAUSDT", "BBBUSDT"])
        self.assertEqual(report["uncovered"], [])
        self.assertEqual(funding[0][0].tolist(), [ms[0] + 1, ms[0] + 1])
        self.assertEqual(funding[0][2].tolist(), [117.0, 119.0])
        self.assertAlmostEqual(V._cum(funding, "fpu")[0][1][-1], 0.355)
        receipt = self.root / "closed-days/2025-01-01/AAAUSDT.json"
        value = json.loads(receipt.read_bytes())
        pin = Path(value["originals"]["fundingRate"]["path"])
        pin.write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "pit_pin_changed"):
            L.load_closed_days(self.root, start="2025-01-01T00:00:00Z", end="2025-01-02T00:00:00Z",
                               symbols=["AAAUSDT"])

    def test_closed_day_unpublished_symbol_preserves_the_cohort_and_suppresses_ranking(self):
        self.publish_day("2025-01-01", ["AAAUSDT"])
        result = io.StringIO()
        with redirect_stdout(result):
            L.main(["--root", str(self.root), "--runtime", self.declared_runtime(), "--closed-days",
                    "--start", "2025-01-01T00:00:00Z", "--end", "2025-01-02T00:00:00Z",
                    "--symbols", "AAAUSDT", "BBBUSDT", "--warmup-hours", "1"])
        report = json.loads(result.getvalue())
        self.assertEqual((report["status"], report["best"], report["load"]["discovered"]),
                         ("WAIT_CLOSED_DAY_COHORT", None, 2))
        self.assertEqual(report["load"]["uncovered"][0]["symbol"], "BBBUSDT")
        self.assertNotIn("rows", report)

    def test_closed_day_reader_respects_existing_training_seal(self):
        left = datetime(2025, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "panel_reserved_window:reserved"):
            L.load_closed_days(self.root, start=left.isoformat(), end=(left+timedelta(days=2)).isoformat(),
                               symbols=["AAAUSDT"], reserved={"reserved": (left, left+timedelta(hours=1))})

    def test_full_grid_waits_for_last_exit_and_aligns_longest_signal(self):
        from unittest import mock

        self.assertEqual(L.full_grid_geometry(V.default_grid(), 744), (745, 914))
        args = ["--root", str(self.root), "--runtime", self.declared_runtime(),
                "--closed-days", "--full-grid", "--start", "2025-01-01T00:00:00Z",
                "--end", "2025-02-09T00:00:00Z", "--symbols", "AAAUSDT"]
        for hours in (912, 914):
            out = io.StringIO()
            prices = np.ones((hours, 1))
            panel = (np.arange(hours), prices, prices, prices, [], np.ones(prices.shape, bool), {"uncovered": []})
            sample_row = {"status": "COMPLETE", "net_usdt": 1.0}
            with mock.patch.object(L, "load_closed_days", return_value=panel), \
                    mock.patch.object(V, "screen", return_value=[sample_row]) as screen, redirect_stdout(out):
                L.main(args)
            report = json.loads(out.getvalue())
            self.assertEqual(report["evaluation_window"],
                             {"warmup_hours": 745, "required_hours": 914, "available_hours": hours})
            if hours == 912:
                screen.assert_not_called()
                self.assertEqual(report["status"], "WAIT_COMMON_EVALUATION_WINDOW")
                self.assertIsNone(report["best"])
            else:
                screen.assert_called_once()
                self.assertEqual((screen.call_args.kwargs["start"], screen.call_args.kwargs["end"]), (745, 913))

    def test_runner_uses_post_seal_history_and_frozen_draws(self):
        from unittest import mock
        import run_closed_day_panel as runner

        settings = self.root.parent / "PANEL.json"
        cfg = {"window_days": 39, "warmup_hours": 744, "min_symbols": 4, "fee_bps": 15,
               "capital": 600, "history_start_utc": "2025-01-01", "null_draws": 199}
        settings.write_text(json.dumps(cfg))
        cli = ["run_closed_day_panel", "--policy", str(settings), "--root", str(self.root),
               "--day", "2025-01-15", "--start", "2025-01-10", "--symbols", "AAAUSDT"]
        def waiting(argv):
            self.assertIn("--full-grid", argv)
            self.assertEqual(argv[argv.index("--start") + 1], "2025-01-01T00:00:00Z")
            self.assertEqual(argv[argv.index("--draws") + 1], "199")
            print(json.dumps({"status": "WAIT_WARMUP"}))
        out = io.StringIO()
        with mock.patch.object(sys, "argv", cli), mock.patch.object(L, "main", side_effect=waiting), redirect_stdout(out):
            runner.main()
        result = json.loads(out.getvalue())
        self.assertEqual(result["family_null"], {"state": "NOT_SCORED", "planned_draws": 199})

    def test_runner_refuses_an_active_reservation_change_before_reading_history(self):
        from unittest import mock
        import continuing_plan as plans
        import run_closed_day_panel as runner

        cli = ["run_closed_day_panel", "--policy", str(self.root.parent / "PANEL.json"),
               "--root", str(self.root), "--day", "2025-01-15", "--start", "2025-01-10",
               "--bind-active-reservations", "--symbols", "AAAUSDT"]
        active = mock.Mock(buffer=io.BytesIO(b'{}'))
        out = io.StringIO()
        with (mock.patch.object(sys, "argv", cli), mock.patch.object(sys, "stdin", active),
              mock.patch.object(plans, "node_research", return_value={"value": "bound"}),
              mock.patch.object(plans, "research_reserved_windows", side_effect=[{"old": (1, 2)}, {"new": (1, 3)}]),
              mock.patch.object(L, "main") as reader, redirect_stdout(out)):
            runner.main()
        reader.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()), {
            "status": "WAIT_RESEARCH_CONFIGURATION",
            "reason": "ACTIVE_RESEARCH_RESERVATIONS_CHANGED",
        })

    def test_settlement_marker_rejects_placeholder_pins(self):
        counts = dict(exact=1, mark_candle=0, contract_candle=0, missing_cost_unknown=0)
        self.assertFalse(L.settlement_marks_verified(dict(settlement_mark=counts, exact_settlement_index_sha256="UNKNOWN")))
        self.assertFalse(L.settlement_marks_verified(dict(settlement_mark=counts, source="PUBLISHED_CLOSED_UTC_DAYS",
                                                        closed_day_receipts=[dict(sha256="UNKNOWN")])))
        self.assertFalse(L.settlement_marks_verified(dict(settlement_mark=None, exact_settlement_index_sha256="a" * 64)))

    def test_same_mark_numbers_only_allow_bounds_when_original_settlement_page_is_verified(self):
        chosen_hour = P.clock("2025-01-01T08:00:00Z")

        class SpikedHour(Fixture):
            def archive(self, key):
                raw = super().archive(key)
                if "/AAAUSDT/" not in key or "/markPriceKlines/" not in key:
                    return raw
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    member = archive.infolist()[0]
                    rows = archive.read(member).decode().splitlines()
                for i, line in enumerate(rows):
                    row = line.split(",")
                    if row[0] == str(chosen_hour):
                        row[1:5] = ["25"] * 4
                        rows[i] = ",".join(row)
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr(member, "\n".join(rows) + "\n")
                return buffer.getvalue()

        self.src = SpikedHour()
        self.collect_all()
        kwargs = dict(end="2025-01-03T12:00:00Z", symbols=["AAAUSDT"])
        approximate = L.load(self.root, **kwargs)
        ts, rates, marks = approximate[4][0]
        original_fixture = [{"symbol": "AAAUSDT", "fundingTime": int(t), "fundingRate": str(r), "markPrice": str(m)}
                            for t, r, m in zip(ts, rates, marks)]
        raw = json.dumps(original_fixture, sort_keys=True).encode()
        page = self.root / "exact.json"
        page.write_bytes(raw)
        index = json.dumps({"AAAUSDT": [{"path": str(page), "bytes": len(raw), "sha256": P.digest(raw)}]}).encode()
        verified = L.load(self.root, exact_settlements=index, **kwargs)
        cache = {}
        for data, proven in ((approximate, False), (verified, True)):
            for a, b in zip(data[4][0], approximate[4][0]):
                np.testing.assert_array_equal(a, b)
            trustworthy = L.settlement_marks_verified(data[-1])
            self.assertEqual(trustworthy, proven)
            risk = V._execution_risk(cache, data[0], data[1], data[4], 2, 7, 9, 7., trustworthy)
            self.assertTrue(risk.short_bad[0, 0])
            self.assertEqual(bool(risk.short_liq[0, 0]), proven)
            if proven:
                self.assertEqual(risk.liq_until[0, 0], chosen_hour + 1)

    def test_cli_screens_the_root_and_reports_the_denominator(self):
        import contextlib, json
        self.collect_all()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            L.main(["--root", str(self.root), "--runtime", self.declared_runtime(), "--warmup-hours", "30",
                    "--min-n", "3", "--draws", "3"])
        res = json.loads(out.getvalue())
        self.assertEqual(res["load"]["discovered"], 3)
        self.assertTrue(res["load"]["reserved_checked"])
        self.assertEqual(res["coordinates"], len(V.default_grid()))
        self.assertIn(res["verdict"], ("BEATS", "NOT", "UNKNOWN"))

    def test_cli_labels_bounded_p_for_both_null_paths(self):
        from unittest import mock
        self.collect_all()
        rows = [dict(status="COMPLETE", net_usdt=10.)]
        maxima = [0.] * 97 + [None, None]
        fast_result = V.bounded_verdict(99, (10., 10.), [(0., 0.)] * 97 + [None, None], .05)
        for mode in ([], ["--null-early-not"]):
            with self.subTest(mode=mode):
                out = io.StringIO()
                with (mock.patch.object(V, "screen", return_value=rows),
                      mock.patch.object(V, "family_max_null", return_value=maxima),
                      mock.patch.object(V, "family_verdict_early_not", return_value=fast_result),
                      redirect_stdout(out)):
                    L.main(["--root", str(self.root), "--runtime", self.declared_runtime(),
                            "--warmup-hours", "30", "--min-n", "3", "--draws", "99", *mode])
                result = json.loads(out.getvalue())
                self.assertEqual(result["verdict"], "BEATS")
                self.assertEqual(result["null_rank_p"], .03)
                self.assertEqual(result["null_rank_p_bounds"], [.01, .03])
                self.assertEqual(result["null_rank_p_kind"], "UPPER_BOUND")

    def test_cli_zero_rebalance_has_no_best_and_an_unknown_family(self):
        # Main 7249909715 case 2: three coins, default min_n=30 -> nothing ever rebalances
        import contextlib, json
        self.collect_all()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            L.main(["--root", str(self.root), "--runtime", self.declared_runtime(), "--warmup-hours", "30",
                    "--draws", "3"])
        res = json.loads(out.getvalue())
        self.assertEqual(res["no_rebalance"], res["coordinates"])
        self.assertIsNone(res["best"])
        self.assertEqual((res["verdict"], res["null_rank_p"]), ("UNKNOWN", None))

    def test_cli_refuses_a_runtime_without_research_configuration(self):
        # Main 7250262473 case 2: a missing or empty runtime must not report reserved_checked=true
        self.collect_all()
        for runtime in (self.root.parent / "absent", self.root.parent):
            with self.assertRaisesRegex(SystemExit, "panel_runtime_without_research_configuration"):
                L.main(["--root", str(self.root), "--runtime", str(runtime), "--warmup-hours", "30"])

    # ---- opt-in extras: high, low, the bar's quote volume, trades, taker-buy quote volume

    def test_default_call_returns_what_origin_main_returns_and_extras_only_append(self):
        self.collect_all()
        args = dict(end="2025-01-03T12:00:00Z")
        plain = L.load(self.root, **args)
        # the digest of this call under origin/main's tools/panel_from_pit.py (a72c08b6), same fixture
        self.assertEqual(len(plain), 7)
        self.assertEqual(panel_digest(plain), "992d41c9562e3aab2e00007eb902c92a3969e7ec64e4e27fc531c69fe0a561ac")
        *same, more = L.load(self.root, **args, extras=True)
        self.assertEqual(panel_digest(same), panel_digest(plain))
        ms, opn, close, qvol, funding, known, rep = plain
        self.assertEqual((tuple(more), L.EXTRAS), (L.EXTRAS, ("high", "low", "quote_volume", "count", "taker_quote")))
        listed = np.isfinite(close)
        self.assertTrue(listed[:, :2].all() and not listed[:24, 2].any() and listed[24:, 2].all())
        for name in L.EXTRAS:
            self.assertEqual((more[name].shape, more[name].dtype), (close.shape, np.dtype(float)))
            np.testing.assert_array_equal(np.isfinite(more[name]), listed)       # no candle: NaN in every column
        # Fixture's row: open p, high p * 1.01, low p * 0.99, close p, volume 7, quote volume 0, 1 trade, taker 0
        np.testing.assert_array_equal(more["high"][listed], (opn * 1.01)[listed])
        np.testing.assert_array_equal(more["low"][listed], (opn * 0.99)[listed])
        self.assertEqual((more["high"][5, 0], more["low"][5, 0]), (10.0 * 1.005 * 1.01, 10.0 * 1.005 * 0.99))
        for name, value in (("quote_volume", 0.0), ("count", 1.0), ("taker_quote", 0.0)):
            self.assertTrue((more[name][listed] == value).all(), name)
        self.assertAlmostEqual(qvol[5, 0], 7 * close[5, 0])    # the panel's qvol is volume x close, not column 7

    def test_flow_columns_sit_on_their_own_bar_and_a_missing_bar_stays_nan(self):
        root = flow_root(self)
        ms, opn, close, qvol, funding, known, rep, more = L.load(root, extras=True)
        self.assertEqual(panel_digest(L.load(root)), panel_digest((ms, opn, close, qvol, funding, known, rep)))
        names = ("quote_volume", "count", "taker_quote")
        for j, sym in enumerate(rep["kept"]):
            for i, stamp in enumerate(ms.tolist()):
                want = flow(sym, stamp) if not (sym == "LATEUSDT" and i < 24) else (np.nan,) * 3
                np.testing.assert_array_equal([more[k][i, j] for k in names], want, err_msg="%s %d" % (sym, i))
        self.assertEqual([more[k][30, 1] for k in names], [1130.0, 10.0, 423.75])        # hour 482166, BBB
        self.assertTrue(all(len(np.unique(more[k][24:])) > 6 for k in names))            # no constant column
        self.assertTrue((more["taker_quote"][24:] <= more["quote_volume"][24:]).all())
        np.testing.assert_array_equal(more["high"], opn * 1.01)
        later = L.load(root, start="2025-01-01T05:00:00Z", symbols=["LATEUSDT", "BBBUSDT"], extras=True)
        for name in L.EXTRAS:                                  # another window and pool: the same bars
            np.testing.assert_array_equal(later[7][name], more[name][5:, 1:])
        day = P.clock("2025-01-02T00:00:00Z")
        self.patched(lambda key, task: task.update(state="PENDING") if (task["symbol"], task["kind"], task["start_ms"])
                     == ("AAAUSDT", "klines", day) else None)
        *_, rep, gap = L.load(root, extras=True)
        self.assertEqual([(u["symbol"], u["state"]) for u in rep["uncovered"]], [("AAAUSDT", "PENDING")])
        for name in L.EXTRAS:                                  # the uncovered day is unknown, never filled
            self.assertTrue(np.isnan(gap[name][24:48, 0]).all(), name)
            np.testing.assert_array_equal(gap[name][:24], more[name][:24])
            np.testing.assert_array_equal(gap[name][48:], more[name][48:])
            np.testing.assert_array_equal(gap[name][:, 1:], more[name][:, 1:])

    def test_an_invalid_flow_column_stops_the_extras_and_not_the_default_load(self):
        root = flow_root(self, taker="-1")
        self.assertEqual(len(L.load(root)), 7)
        with self.assertRaisesRegex(ValueError, "panel_extras_values:AAAUSDT"):
            L.load(root, extras=True)

    def test_impossible_flow_columns_are_refused_by_load_not_clipped(self):
        # GPT 6116213906: taker 2000 with quote volume 1000-1300 passed load and gave taker_imb up to 3.0
        root = flow_root(self, taker="2000")
        self.assertEqual(len(L.load(root)), 7)                 # the default load reads none of it
        with self.assertRaisesRegex(ValueError, "^panel_extras_contract:taker_above_quote_volume:AAAUSDT$"):
            L.load(root, extras=True)

    def test_a_bad_row_after_the_requested_window_does_not_change_the_window(self):
        # Main 6118828762: rows after 12:00 of a day archive set to NaN turned the morning's extras into an error
        cut = P.clock("2025-01-02T12:00:00Z")

        def after(sym, stamp, c):
            if sym == "AAAUSDT" and stamp >= cut and stamp < cut + 12 * 3_600_000:
                c[7] = c[8] = c[10] = "NaN"
        clean, bent = flow_root(self), flow_root(self, edit=after)
        args = dict(start="2025-01-02T00:00:00Z", end="2025-01-02T12:00:00Z", extras=True)
        *same, more = L.load(clean, **args)
        *same_bent, more_bent = L.load(bent, **args)
        self.assertEqual(panel_digest(same_bent), panel_digest(same))
        for name in L.EXTRAS:
            np.testing.assert_array_equal(more_bent[name], more[name])
        with self.assertRaisesRegex(ValueError, "^panel_extras_values:AAAUSDT$"):   # the window that reads it
            L.load(bent, start="2025-01-02T00:00:00Z", end="2025-01-02T13:00:00Z", extras=True)

    def test_the_contract_is_checked_on_the_original_text_before_float(self):
        # Main 6118828762: float reads 1.00000000000000001 trades as 1 and a taker-buy volume above its bar's
        # quote volume in the 17th digit as equal to it
        hour = P.clock("2025-01-02T05:00:00Z")

        def row(quote, count, taker):
            def edit(sym, stamp, c):
                if sym == "AAAUSDT" and stamp == hour:
                    c[7], c[8], c[10] = quote, count, taker
            return edit
        for text, rule in ((("1000000000.00000000", "3", "1000000000.00000001"), "taker_above_quote_volume"),
                           (("1000.5", "1.00000000000000001", "10"), "count_not_integer")):
            root = flow_root(self, edit=row(*text))
            with self.assertRaisesRegex(ValueError, "^panel_extras_contract:%s:AAAUSDT$" % rule):
                L.load(root, extras=True)
        root = flow_root(self, edit=row("1000000000.00000001", "3.000", "1000000000.00000001"))   # a true tie
        *_, rep, more = L.load(root, extras=True)
        i, j = (hour - P.clock("2025-01-01T00:00:00Z")) // 3_600_000, rep["kept"].index("AAAUSDT")
        self.assertEqual((more["count"][i, j], more["taker_quote"][i, j]), (3.0, 1e9))
        for args, rule in ((("2", "1", "5", "1.00000000000000001", "0"), "count_not_integer"),
                           (("2", "1", "5.0000000000000000", "1", "5.00000000000000001"), "taker_above_quote_volume")):
            with self.assertRaisesRegex(ValueError, "^panel_extras_contract:%s:X$" % rule):
                L.exact_extras("X", *args)
        self.assertEqual(L.exact_extras("X", "2", "1", "5", 3, "5"), (2.0, 1.0, 5.0, 3.0, 5.0))
        # GPT 6118869886: (quote, taker, trades) = (4, 4, 0) read as all-out buying on no trade at all
        for quote, taker, count, rule in (("4", "4", "0", "volume_without_trades"), ("4", "12", "1", "taker_above_quote_volume"),
                                          ("0", "1", "1", "taker_above_quote_volume"), ("4", "0", "0", "volume_without_trades")):
            with self.assertRaisesRegex(ValueError, "^panel_extras_contract:%s:X$" % rule):
                L.exact_extras("X", "2", "1", quote, count, taker)
        self.assertEqual(L.exact_extras("X", "2", "1", "0", "0", "0")[2:], (0.0, 0.0, 0.0))     # a true idle hour
        root = flow_root(self, edit=row("4", "0", "4"))
        with self.assertRaisesRegex(ValueError, "^panel_extras_contract:volume_without_trades:AAAUSDT$"):
            L.load(root, extras=True)

    def test_the_extras_contract_rules(self):
        ok = dict(high=[[2.0, np.nan]], low=[[1.0, np.nan]], quote_volume=[[5.0, 0.0]], count=[[3.0, 0.0]],
                  taker_quote=[[5.0, 0.0]])
        self.assertIsNone(L.extras_problem(**ok))             # boundaries: taker == quote volume, 0 trades, NaN
        for name, value, rule in (("taker_quote", 5.000001, "taker_above_quote_volume"),
                                  ("count", 2.5, "count_not_integer"), ("low", 3.0, "low_above_high"),
                                  ("high", 0.0, "nonpositive_price:high"),
                                  ("quote_volume", np.inf, "negative_or_infinite:quote_volume")):
            bad = dict(ok, **{name: [[value, np.nan]]})
            self.assertEqual(L.extras_problem(**bad), rule, name)

    def test_closed_day_extras_refuse_a_page_whose_taker_exceeds_its_quote_volume(self):
        self.publish_day("2025-01-01", ["AAAUSDT"])
        args = dict(start="2025-01-01T00:00:00Z", end="2025-01-02T00:00:00Z", symbols=["AAAUSDT"])
        real = P.read_closed_day

        def bent(root, day, sym, now=None):
            got = real(root, day, sym, now=now)
            if got is None:
                return got
            pages, sha = got
            rows = [list(r) for r in pages["klines"]]
            rows[3][10] = self.taker_text(rows[3][7])
            if getattr(self, "no_trades", False):
                rows[3][8] = 0
            return dict(pages, klines=rows), sha
        P.read_closed_day = bent
        self.addCleanup(setattr, P, "read_closed_day", real)
        for self.taker_text in (lambda q: str(float(q) * 2),                           # twice the quote volume
                                lambda q: str(Decimal(str(q)) + Decimal("1e-17"))):    # above it past float
            self.assertEqual(len(L.load_closed_days(self.root, **args)), 7)
            with self.assertRaisesRegex(ValueError, "^panel_extras_contract:taker_above_quote_volume:AAAUSDT$"):
                L.load_closed_days(self.root, **args, extras=True)
        self.taker_text = str                                                        # an exact tie passes
        self.assertEqual(L.load_closed_days(self.root, **args, extras=True)[7]["taker_quote"][3, 0], 71.0)
        self.no_trades = True                                                        # 71 quote volume on 0 trades
        with self.assertRaisesRegex(ValueError, "^panel_extras_contract:volume_without_trades:AAAUSDT$"):
            L.load_closed_days(self.root, **args, extras=True)

    def test_closed_day_extras_carry_the_page_columns_and_an_unpublished_day_stays_nan(self):
        self.publish_day("2025-01-01", ["AAAUSDT"])
        args = dict(start="2025-01-01T00:00:00Z", end="2025-01-02T00:00:00Z", symbols=["BBBUSDT", "AAAUSDT"])
        plain = L.load_closed_days(self.root, **args)
        *same, more = L.load_closed_days(self.root, **args, extras=True)
        self.assertEqual((len(plain), panel_digest(same)), (7, panel_digest(plain)))
        self.assertEqual(plain[6]["uncovered"][0]["symbol"], "BBBUSDT")
        # the published row: open 10, high 12, low 8, close 11, volume 5, quote volume 71, 1 trade, taker 0
        for name, value in zip(L.EXTRAS, (12.0, 8.0, 71.0, 1.0, 0.0)):
            self.assertEqual(more[name].shape, (24, 2))
            self.assertTrue((more[name][:, 0] == value).all() and np.isnan(more[name][:, 1]).all(), name)
        np.testing.assert_array_equal(more["quote_volume"], plain[3])

    def test_changed_original_is_refused_not_read(self):
        self.collect_all()
        task = next(t for t in P.load_manifest(self.root)["tasks"].values() if t["kind"] == "klines")
        path = Path(task["selected"]["path"])
        path.chmod(0o644)
        path.write_bytes(path.read_bytes()[:-1] + b" ")
        with self.assertRaisesRegex(ValueError, "pit_pin_changed"):
            L.load(self.root)


if __name__ == "__main__":
    unittest.main()
