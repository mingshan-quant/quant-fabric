"""PIT acquisition root -> panel arrays. Synthetic archives are engineering inputs, never alpha evidence."""

from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from producer import pit_history as P  # noqa: E402
import panel_from_pit as L  # noqa: E402
import vec_panel_screen as V  # noqa: E402

H = L.HOUR


class Fixture:
    """Three perpetuals; LATE lists on Jan 2 and its Jan-1 hours have no candle; mark archive of B is absent."""

    def __init__(self):
        self.symbols = ("AAAUSDT", "BBBUSDT", "LATEUSDT")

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
                if listed and at.hour % 8 == 0:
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
            z.writestr(Path(key).name.removesuffix(".zip") + ".csv", head + "\n" + "\n".join(rows) + ("\n" if rows else ""))
        return s.getvalue()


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

    def test_full_root_projects_every_symbol_with_listing_gap_and_disclosed_marks(self):
        self.collect_all()
        ms, opn, close, qvol, funding, rep = L.load(self.root)
        self.assertEqual(rep["kept"], ["AAAUSDT", "BBBUSDT", "LATEUSDT"])
        self.assertEqual((opn.shape, rep["pending"], rep["no_candles"]), ((72, 3), [], []))
        self.assertTrue(np.isnan(opn[:24, 2]).all() and np.isfinite(opn[24:, 2]).all())
        self.assertTrue(np.isfinite(opn[:, :2]).all())
        self.assertAlmostEqual(qvol[5, 0], 7 * close[5, 0])
        self.assertEqual([f[0].size for f in funding], [9, 9, 6])
        self.assertEqual(int(funding[0][0][0]), P.clock("2025-01-01T00:00:00Z") + 1)  # raw ms clock kept
        self.assertAlmostEqual(funding[0][2][0], 10.0 * 1.0005)                        # mark candle open
        self.assertAlmostEqual(funding[1][2][0], 20.0)                                  # contract fallback
        self.assertEqual(rep["settlement_mark"], dict(mark_candle=15, contract_candle=9, missing_dropped=0))
        rows = V.screen(ms, opn, close, qvol, funding, [("mom", 2, 0, 4, 1 / 3), ("carry", 24, 0, 8, 1 / 3)],
                        start=30, end=71, capital=600, fee_bps=15, min_n=3)
        self.assertTrue(all(r["status"] == "COMPLETE" and r["periods"] > 0 for r in rows))

    def test_half_downloaded_window_is_pending_not_a_listing_gap(self):
        P.collect(self.root, files=4, read=self.src.read)
        *_, rep = L.load(self.root)
        self.assertTrue(rep["pending"])
        self.assertEqual(rep["discovered"], 3)
        self.assertFalse(set(rep["pending"]) & set(rep["kept"]))
        *_, opened = L.load(self.root, allow_pending=True)
        self.assertEqual(set(opened["kept"]) | set(opened["no_candles"]), {"AAAUSDT", "BBBUSDT", "LATEUSDT"})

    def test_reads_while_a_collector_holds_the_lock_and_leaves_the_root_unchanged(self):
        self.collect_all()
        before = sorted((p.relative_to(self.root), p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file())
        with P.locked(self.root):
            *_, rep = L.load(self.root, start="2025-01-02T00:00:00Z")
        self.assertEqual(rep["hours"], 48)
        after = sorted((p.relative_to(self.root), p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(before, after)

    def test_cli_screens_the_root_and_reports_the_denominator(self):
        import contextlib, json
        self.collect_all()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            L.main(["--root", str(self.root), "--warmup-hours", "30", "--min-n", "3", "--draws", "3"])
        res = json.loads(out.getvalue())
        self.assertEqual(res["load"]["discovered"], 3)
        self.assertEqual(res["coordinates"], len(V.default_grid()))
        self.assertIn(res["verdict"], ("BEATS", "NOT", "UNKNOWN"))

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
