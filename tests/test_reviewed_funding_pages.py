"""A reviewed funding snapshot needs the original page chain for its whole series."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core/producer"))
import input_versions as I
import supply_core as S


class ReviewedFundingPages(unittest.TestCase):
    def test_incomplete_or_disagreeing_pages_cannot_seed_the_next_arm(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(I, "FUNDING_PAGE_LIMIT", 2):
            stage = Path(directory)
            left = int(I.day("20250101").timestamp() * 1000)
            name = "BTC_USDT_USDT-1h-funding_rate.json"
            stamps = [left + hour * 3600000 for hour in range(4)]
            rows = [[stamp, 0.001] for stamp in stamps]
            body = S.canonical(rows) + b"\n"
            raw = stage / "raw/futures" / name
            S.exclusive(raw, body)
            pages = []
            cursor = left
            for window in (stamps[:2], stamps[2:], []):
                path = f"public-funding/BTCUSDT/{cursor}.json"
                original = [{"symbol": "BTCUSDT", "fundingTime": t, "fundingRate": "0.001"} for t in window]
                data = S.canonical(original)
                S.exclusive(stage / path, data)
                pages.append({"path": path, "rows": len(original), "bytes": len(data)})
                if window:
                    cursor = window[-1] + 1
            source = {"rows": len(rows), "sha256": S.digest(body), "pages": pages}
            def complete(value):
                return I._complete_reviewed_funding(stage, {name: value}, "20250101-20250102")

            self.assertTrue(complete(source))
            for index in (0, 1, 2):
                with self.subTest(missing=index):
                    incomplete = copy.deepcopy(source)
                    incomplete["pages"].pop(index)
                    self.assertFalse(complete(incomplete))
            rows[1][1] = 0.002
            raw.write_bytes(S.canonical(rows) + b"\n")
            self.assertFalse(complete(source))
