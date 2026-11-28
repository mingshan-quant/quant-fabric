from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from urllib.error import HTTPError
from unittest import TestCase
from unittest.mock import patch

from executor import live_venue_v1 as venue
from tools import account_product_scope as products
from tools import account_wallet_source as wallet


class Response(BytesIO):
    status = 200


def margin_row(**change):
    return dict({"asset": "USDT", "borrowed": "0", "interest": "0", "free": "0",
                 "locked": "0", "netAsset": "0", "totalAsset": "0"}, **change)


def margin(**change):
    return dict({"totalLiabilityOfBtc": "0", "totalAssetOfBtc": "0", "totalNetAssetOfBtc": "0"}, **change)


def coin_asset():
    return dict(asset="BTC", walletBalance="0", unrealizedProfit="0", marginBalance="0",
                initialMargin="0", openOrderInitialMargin="0", positionInitialMargin="0", maintMargin="0")


class ProductScopeTest(TestCase):
    def test_margin_debt_and_zero_are_distinct_from_missing_or_malformed(self):
        zero = products._product_report(products.CROSS, margin(userAssets=[margin_row()]))
        self.assertEqual((zero["liability"], zero["exposure"]), ("ZERO_REPORTED", "ZERO_REPORTED"))
        tiny = products._product_report(products.CROSS, margin(userAssets=[margin_row(interest="0.00000017")]))
        self.assertEqual(tiny["liability"], "NONZERO_REPORTED")
        iso = margin(assets=[dict(symbol="ETHUSDT", baseAsset=margin_row(asset="ETH", free="1"),
                                  quoteAsset=margin_row())])
        self.assertEqual(products._product_report(products.ISOLATED, iso)["exposure"], "NONZERO_REPORTED")
        for wrong in ({"code": -3003}, {"userAssets": []}, margin(userAssets=[margin_row(interest="NaN")]),
                      margin(userAssets=[margin_row(), margin_row()])):
            self.assertEqual(products._product_report(products.CROSS, wrong)["status"], "UNKNOWN")
        self.assertEqual(products._product_report(products.CROSS, margin(userAssets=[]))["reason"],
                         "ACCOUNT_REPORT_PRODUCT_NO_ROWS")
        no_pairs = products._product_report(products.ISOLATED, margin(assets=[]))
        self.assertEqual((no_pairs["liability"], no_pairs["basis"]),
                         ("ZERO_REPORTED", "NO_ISOLATED_PAIRS_REPORTED"))

    def test_coin_m_retains_positions_and_rejects_missing_sizes(self):
        zero = products._product_report(products.COIN, {"assets": [coin_asset()], "positions": []})
        self.assertEqual((zero["liability"], zero["exposure"]),
                         ("DERIVATIVE_ACCOUNT_EXPOSURE_ONLY", "ZERO_REPORTED"))
        self.assertEqual(products._product_report(products.COIN, {"assets": [], "positions": []})["reason"],
                         "ACCOUNT_REPORT_PRODUCT_NO_ROWS")
        row = dict(symbol="ETHUSD", positionSide="BOTH", positionAmt="-1", notionalValue="0", isolatedWallet="0",
                   unrealizedProfit="0", initialMargin="0", openOrderInitialMargin="0",
                   positionInitialMargin="0", maintMargin="0")
        self.assertEqual(products._product_report(products.COIN,
                         {"assets": [coin_asset()], "positions": [row]})["exposure"], "NONZERO_REPORTED")
        row.pop("positionAmt")
        self.assertEqual(products._product_report(products.COIN,
                         {"assets": [coin_asset()], "positions": [row]})["status"], "UNKNOWN")

    def test_fixed_get_scope_private_receipt_and_no_replay(self):
        result, requests, raw = self.observe()
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        self.assertEqual(result["signed_get_attempts"], 6)
        self.assertEqual([path for _, _, path, _ in requests],
                         [wallet.FUTURES_ACCOUNT, wallet.WALLET_BALANCE, products.CROSS,
                          products.ISOLATED, products.COIN, wallet.FUTURES_ACCOUNT])
        self.assertEqual({origin for verb, origin, _, _ in requests if verb == "GET"},
                         {"fapi.binance.com", "api.binance.com", "dapi.binance.com"})
        self.assertEqual(requests[1][3], {"quoteAsset": ["USDT"], "needBalanceDetail": ["true"]})
        self.assertTrue(all(not item[3] for item in requests[2:]))
        self.assertIsNotNone(result["monotonic_span_ns"])
        self.assertEqual(len(raw["sources"]), 6)
        for private in ("123.456", "body_base64", "SYNTHETIC_KEY"):
            self.assertNotIn(private, json.dumps(result))

    def test_unauthorized_product_stops_later_calls_and_is_never_zero(self):
        result, requests, raw = self.observe(block=True)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["products"]["Cross Margin"]["status"], "UNKNOWN")
        self.assertEqual(result["products"]["Cross Margin"]["venue_code"], -2015)
        self.assertEqual(result["products"]["Isolated Margin"]["status"], "NOT_REQUESTED")
        self.assertEqual(result["products"]["COIN-M Futures"]["status"], "NOT_REQUESTED")
        self.assertEqual(result["signed_get_attempts"], 3)
        self.assertEqual(len(raw["sources"]), len(requests))

    def test_moved_usdm_snapshot_and_missing_product_rows_are_partial(self):
        moved, _, _ = self.observe(move=True)
        self.assertEqual(moved["status"], "PARTIAL")
        self.assertEqual(moved["usdm_basis"]["reason"], "ACCOUNT_REPORT_WALLET_SAMPLE_MOVED")
        empty, _, raw = self.observe(empty_products=True)
        self.assertEqual(empty["status"], "PARTIAL")
        self.assertEqual(empty["products"]["Cross Margin"]["reason"], "ACCOUNT_REPORT_PRODUCT_NO_ROWS")
        self.assertEqual(empty["products"]["COIN-M Futures"]["reason"], "ACCOUNT_REPORT_PRODUCT_NO_ROWS")
        self.assertEqual(len(raw["sources"]), 6)

    def observe(self, block=False, move=False, empty_products=False):
        requests = []
        clean = {"assets": [{"asset": "USDT", "walletBalance": "123.456", "unrealizedProfit": "0",
                              "marginBalance": "123.456"}]}
        rows = [dict(walletName=name, balance="0", activate=True, assetBalances=[])
                for name in (*products.PRODUCTS.values(), wallet.FUTURES_WALLET)]
        envelopes = {wallet.FUTURES_ACCOUNT: clean, wallet.WALLET_BALANCE: rows,
                     products.CROSS: margin(userAssets=[] if empty_products else [margin_row()]),
                     products.ISOLATED: margin(assets=[]),
                     products.COIN: {"assets": [] if empty_products else [coin_asset()], "positions": []}}

        def respond(request, timeout):
            url = urlsplit(request.full_url)
            query = {k: v for k, v in parse_qs(url.query).items() if k not in {"timestamp", "recvWindow", "signature"}}
            requests.append((request.method, url.netloc, url.path, query))
            if block and url.path == products.CROSS:
                raise HTTPError(request.full_url, 403, "", {}, BytesIO(b'{"code":-2015}'))
            if move and url.path == wallet.FUTURES_ACCOUNT and len(requests) == 6:
                return Response(b'{"assets":[{"asset":"USDT","walletBalance":"124","unrealizedProfit":"0","marginBalance":"124"}]}')
            return Response(json.dumps(envelopes[url.path]).encode())

        with patch.object(venue, "load_protected", return_value={"key": "SYNTHETIC_KEY", "secret": "fixture"}):
            reader = products.ProductReads("/fixture", opener=SimpleNamespace(open=respond))
            old = venue.BinanceReads("/fixture", opener=SimpleNamespace(open=respond))
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                old.read(products.CROSS)
            with self.assertRaisesRegex(venue.ReadError, "live_read_parameters"):
                reader.read(products.ISOLATED, {"symbols": "ETHUSDT"})
        selected = "f" * 64
        bound = (reader, {"run_id": "fixture"}, lambda root: (None, None, "same"), "same", "reader-pin")
        with TemporaryDirectory() as isolated, patch.object(wallet, "PRIVATE_ROOT", Path(isolated)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), \
                patch.object(wallet, "_reader_for", return_value=bound):
            result = products.collect(selected)
            path = Path(result["private_original"]["path"])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            raw = json.loads(path.read_bytes())
            count = len(requests)
            with self.assertRaisesRegex(ValueError, "EXISTS"):
                products.collect(selected)
            self.assertEqual(len(requests), count)
        return result, requests, raw
