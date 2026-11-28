from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest import TestCase
from unittest.mock import patch

from executor import live_venue_v1 as venue
from tools import account_wallet_source as wallet


class Response(BytesIO):
    status = 200


class WalletDetailTest(TestCase):
    def test_observation_pins_fixed_gets_and_keeps_amounts_in_original(self):
        now = 1800000000
        selected = "a" * 64
        account = {"assets": [{"asset": "USDT", "walletBalance": "70",
                               "unrealizedProfit": "3", "marginBalance": "73"}]}
        wallets = [
            {"walletName": wallet.FUTURES_WALLET, "balance": "73", "activate": True,
             "assetBalances": [{"asset": "USDT", "free": "61.2345"}]},
            {"walletName": "Spot", "balance": "0", "activate": True,
             "assetBalances": [{"asset": "USDT", "free": "6.238383", "btcValuation": "6.238383"}]},
            {"walletName": "Funding", "balance": "0", "activate": True},
            {"walletName": "Earn", "balance": "0", "activate": True, "assetBalances": []},
        ]
        requests = []

        def respond(request, timeout):
            location = urlsplit(request.full_url)
            query = parse_qs(location.query)
            fields = {k: v for k, v in query.items() if k not in {"timestamp", "recvWindow", "signature"}}
            requests.append((request.method, location.netloc, location.path, fields))
            result = wallets if location.path == wallet.WALLET_BALANCE else account
            return Response(json.dumps(result).encode())

        with patch.object(venue, "load_protected", return_value={"key": "fixture", "secret": "synthetic"}):
            reader = wallet._asset_detail_reader(venue.BinanceReads)("/fixture", opener=SimpleNamespace(open=respond), clock=lambda: now)
            with self.assertRaisesRegex(venue.ReadError, "live_read_parameters"):
                venue.BinanceReads("/fixture").read(wallet.WALLET_BALANCE, {"needBalanceDetail": "true"})
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                reader.read("/sapi/v1/asset/transfer")
        scope = {"run_id": "fixture-run"}
        bound = (reader, scope, lambda root: (None, None, "bound"), "bound", "reader-sha")
        with TemporaryDirectory() as folder, patch.object(wallet, "PRIVATE_ROOT", Path(folder)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), \
                patch.object(wallet.time, "time", return_value=now), \
                patch.object(wallet, "_reader_for", return_value=bound) as binder:
            result = wallet.collect_detail(selected)
            binder.assert_called_once_with(selected, asset_detail=True)
            path = Path(result["private_original"]["path"])
            payload = path.read_bytes()
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(sha256(payload).hexdigest(), result["private_original"]["sha256"])
            receipt = json.loads(payload)
            self.assertEqual(json.loads(b64decode(receipt["sources"][1]["body_base64"])), wallets)
            with patch.object(wallet.time, "time", return_value=now + 61), \
                    self.assertRaisesRegex(ValueError, "ACCOUNT_REPORT_WALLET_DETAIL_EXISTS"):
                wallet.collect_detail(selected)
            self.assertEqual(path.read_bytes(), payload)
        self.assertEqual(requests, [
            ("GET", "fapi.binance.com", wallet.FUTURES_ACCOUNT, {}),
            ("GET", "api.binance.com", wallet.WALLET_BALANCE,
             {"quoteAsset": ["USDT"], "needBalanceDetail": ["true"]}),
            ("GET", "fapi.binance.com", wallet.FUTURES_ACCOUNT, {}),
        ])
        self.assertEqual(result["usdm_basis"], {"status": "READ", "basis": "MARKED_MARGIN_MATCH"})
        self.assertEqual(result["asset_rows_by_wallet"],
                         {wallet.FUTURES_WALLET: 1, "Spot": 1, "Funding": None, "Earn": 0})
        self.assertEqual(result["source_pins"][1]["request_parameters"],
                         {"quoteAsset": "USDT", "needBalanceDetail": "true"})
        self.assertTrue(all("bytes" not in item and "sha256" not in item for item in result["source_pins"]))
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        for private in ("61.2345", "6.238383", "usdm_usdt_samples", "body_base64"):
            self.assertNotIn(private, json.dumps(result))

    def test_detail_clock_spans_first_send_through_last_receipt(self):
        rows = {wallet.FUTURES_WALLET: {"active": True, "balance": "73"}}
        state = {"assets": [{"asset": "USDT", "walletBalance": "70",
                             "unrealizedProfit": "3", "marginBalance": "73"}]}
        pins = [{"endpoint": wallet.FUTURES_ACCOUNT, "received_at": f"2026-11-29T02:50:0{i}Z",
                 "bytes": 100, "sha256": "f" * 64, "monotonic_sent_ns": start,
                 "monotonic_received_ns": end}
                for i, (start, end) in enumerate(((0, 3_000_000_000), (3_000_000_000, 4_000_000_000),
                                                  (4_000_000_000, 5_000_000_000)))]
        self.assertEqual(wallet._detail_basis(rows, state, state, pins)["basis"], "MARKED_MARGIN_MATCH")
        for end in (5_000_000_001, 14_000_000_000):
            pins[-1]["monotonic_received_ns"] = end
            self.assertEqual(wallet._detail_basis(rows, state, state, pins)["reason"],
                             "ACCOUNT_REPORT_WALLET_DETAIL_SAMPLE_WINDOW")
        pins[-1]["monotonic_received_ns"] = 5_000_000_000
        pins[0]["received_at"] = "2026-11-29T02:50:00"
        self.assertEqual(wallet._detail_basis(rows, state, state, pins)["reason"],
                         "ACCOUNT_REPORT_WALLET_SAMPLE_WINDOW")

    def test_asset_detail_missing_invalid_and_duplicate_rows_stay_unknown(self):
        variants = [None, {}, [{}], [{"asset": ""}], [{"asset": "USDT"}] * 2, []]
        rows = [{"walletName": str(n), "assetBalances": data} for n, data in enumerate(variants)]
        self.assertEqual(list(wallet._asset_row_counts(rows).values()), [None, None, None, None, None, 0])

    def test_failed_capture_keeps_partial_source_and_refuses_repeat(self):
        now = 1800000000
        selected = "b" * 64
        reader = SimpleNamespace(sources=[])
        requests = []

        def read(path, params=None):
            requests.append(path)
            if path == wallet.WALLET_BALANCE:
                raise venue.ReadError("live_read_http_429")
            reader.sources.append({"endpoint": path, "body_base64": "e30="})
            return {}

        reader.read = read
        bound = (reader, {"run_id": "fixture-run"}, lambda root: (None, None, "bound"), "bound", "reader-sha")
        with TemporaryDirectory() as folder, patch.object(wallet, "PRIVATE_ROOT", Path(folder)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), \
                patch.object(wallet.time, "time", return_value=now), \
                patch.object(wallet, "_reader_for", return_value=bound):
            with self.assertRaisesRegex(venue.ReadError, "live_read_http_429"):
                wallet.collect_detail(selected)
            payload = json.loads(next(Path(folder).iterdir()).read_bytes())
            self.assertEqual(payload["status"], "UNKNOWN")
            self.assertEqual(payload["sources"], reader.sources)
            with patch.object(wallet.time, "time", return_value=now + 61), \
                    self.assertRaisesRegex(ValueError, "ACCOUNT_REPORT_WALLET_DETAIL_EXISTS"):
                wallet.collect_detail(selected)
        self.assertEqual(requests, [wallet.FUTURES_ACCOUNT, wallet.WALLET_BALANCE])
