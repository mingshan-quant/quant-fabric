from base64 import b64encode
from contextlib import contextmanager
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from executor import live_venue_v1 as venue
from tools import account_spot_attribution as spot


START, STOP = 1000, 2000
SELL = dict(symbol="TESTUSDT", id=11, time=1500, isBuyer=False, qty="5",
            quoteQty="51", commission="1", commissionAsset="USDT")
CONVERSION = dict(orderId=22, orderStatus="SUCCESS", createTime=1500, fromAsset="TEST",
                  toAsset="USDT", fromAmount="5", toAmount="50")
EMPTY = dict(startTime=START, endTime=STOP, limit=spot.PAGE, moreData=False, list=[])
EXPECTED = {"TEST": Decimal(-5), "USDT": Decimal(50)}


class Response(BytesIO):
    status = 200


class SpotAttributionTest(TestCase):
    def test_exact_candidates_never_claim_total_account_returns(self):
        for rows, conversions, label in [([SELL], EMPTY, "SPOT"),
                                          ([], dict(EMPTY, list=[CONVERSION]), "CONVERT")]:
            with self.subTest(label=label):
                self.assertEqual(spot._fit("TEST", START, STOP, spot=rows, convert=conversions, expected=EXPECTED),
                                 f"{label}_QUANTITY_MATCH_CANDIDATE_ONLY")

    def test_missing_and_conflicting_records_stay_unresolved(self):
        cases = (
            ([SELL] * spot.PAGE, EMPTY, "SPOT_PAGE_INCOMPLETE"),
            ([SELL], dict(EMPTY, moreData=True), "CONVERT_PAGE_INCOMPLETE"),
            ([SELL], dict(EMPTY, startTime=START - 1), "CONVERT_PAGE_INCOMPLETE"),
            ([SELL], dict(EMPTY, list=[CONVERSION]), "CROSS_ROUTE_IDENTITY_UNPROVEN"),
            ([SELL, SELL], EMPTY, "RECORD_IDENTITY_UNPROVEN"),
            ([dict(SELL, time=START)], EMPTY, "SPOT_RECORD_UNBOUND"),
            ([dict(SELL, commissionAsset="THIRD")], EMPTY, "SPOT_RECORD_UNBOUND"),
            ([], dict(EMPTY, list=[dict(CONVERSION, orderStatus="PROCESS")]), "CONVERT_RECORD_UNBOUND"),
            ([dict(SELL, commission="0")], EMPTY, "ASSET_QUANTITY_RESIDUAL"),
            ([], EMPTY, "NO_EXPLANATORY_RECORDS"),
        )
        for rows, conversions, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(spot._fit("TEST", START, STOP, spot=rows, convert=conversions, expected=EXPECTED),
                                 expected)

    def test_original_snapshot_route_lists_are_distinct(self):
        def wire(endpoint, value, *, wallet_view=False):
            raw = json.dumps(value).encode()
            parameters = {"needBalanceDetail": "true", "quoteAsset": "USDT"} if wallet_view else {}
            return dict(endpoint=endpoint, bytes=len(raw), sha256=sha256(raw).hexdigest(),
                        body_base64=b64encode(raw).decode(), request_parameters=parameters,
                        received_at="2026-11-28T18:34:19.984882Z")

        selected = "d"*64
        account = dict(positions=[], assets=[dict(asset="USDT", walletBalance="500",
                                                   unrealizedProfit="0", marginBalance="500")])
        detail = [dict(walletName="Spot", activate=True,
                       assetBalances=[dict(asset="USDT", free="50", locked="0", freeze="0", withdrawing="0")])]
        futures = wire(spot.wallet.FUTURES_ACCOUNT, account)
        wallet_view = wire(spot.wallet.WALLET_BALANCE, detail, wallet_view=True)
        products = [wire(endpoint, {}) for endpoint in ("/sapi/v1/margin/account",
                    "/sapi/v1/margin/isolated/account", "/dapi/v1/account")]
        with TemporaryDirectory() as home, patch.object(spot.wallet, "PRIVATE_ROOT", Path(home)):
            for product_scope, prefix, schema, sources in (
                (False, "account-wallet-detail", "qf.account-wallet-asset-detail.v1", [futures, wallet_view, futures]),
                (True, "account-product-scope", "qf.account-product-scope.v1", [futures, wallet_view, *products, futures]),
            ):
                path = Path(home) / f"{prefix}-{selected}.json"
                raw = json.dumps(dict(schema=schema, status="OBSERVED", selected_package_sha256=selected,
                                      sources=sources, run_id="history")).encode()
                path.write_bytes(raw)
                meta = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=0, st_nlink=1, st_size=len(raw))
                with patch.object(spot.os, "fstat", return_value=meta):
                    result = spot._wallet_point(selected, sha256(raw).hexdigest(), product_scope=product_scope)
                    self.assertEqual((result["asset"], result["quantity"]), ("USDT", Decimal(50)))
                    self.assertEqual(result["at"], 1795890859984)
                    with self.assertRaisesRegex(ValueError, "ACCOUNT_SPOT_POINT_DIGEST"):
                        spot._wallet_point(selected, "0"*64, product_scope=product_scope)

    def run_collection(self, *, changed=False, scope_mismatch=False, prior_capture=False):
        calls = []
        retained = BytesIO()

        def respond(request, timeout):
            url = urlsplit(request.full_url)
            self.assertEqual((request.method, url.scheme, url.netloc, timeout), ("GET", "https", "api.binance.com", 15))
            args = parse_qs(url.query)
            self.assertEqual(set(args), spot.SpotHistoryReads._routes[url.path][1] | {
                "timestamp", "recvWindow", "signature"})
            self.assertEqual(args["startTime"], [str(START)])
            self.assertEqual(args["endTime"], [str(STOP)])
            calls.append(url.path)
            if url.path == spot.SPOT:
                self.assertEqual(args["symbol"], ["TESTUSDT"])
                return Response(json.dumps([SELL]).encode())
            return Response(json.dumps(EMPTY).encode())

        class Opener:
            open = staticmethod(respond)

        @contextmanager
        def capture(name):
            self.assertEqual(name, f"account-spot-history-{'c'*64}-{'e'*64}.json")
            if prior_capture:
                raise ValueError("ACCOUNT_REPORT_WALLET_DETAIL_EXISTS")
            yield retained

        past = dict(environment="LIVE", exchange="binance", credentials_file="/protected",
                    credentials_identity={"bound": True})
        current = dict(past, run_id="current")
        if scope_mismatch:
            past["credentials_identity"] = {"bound": False}
        guard = Mock(side_effect=[(None, None, "changed" if changed else "original"), (None, None, "original")])
        with patch.object(venue, "load_protected", return_value={"key": "fixture-key", "secret": "fixture-secret"}):
            reader = spot.SpotHistoryReads("/fixture", opener=Opener())
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                reader.read("/api/v3/order")
        points = [dict(at=START, asset="TEST", quantity=Decimal(5)), dict(at=STOP, asset="USDT", quantity=Decimal(50))]
        with patch.object(spot, "_wallet_point", side_effect=points), patch.object(spot, "_original_scope", return_value=past), \
                patch.object(spot.flow, "_validate_window"), patch.object(spot.wallet, "_private_capture", side_effect=capture), \
                patch.object(spot.wallet, "_reader_for", return_value=(reader, current, guard, "original", "pin")), \
                patch.object(spot.os, "fsync"), patch.object(retained, "fileno", return_value=0):
            args = ("a"*64, "b"*64, "c"*64, "d"*64, "e"*64)
            if scope_mismatch or prior_capture or changed:
                reason = "ACCOUNT_SPOT_ACCOUNT_CHANGED" if scope_mismatch else (
                    "ACCOUNT_REPORT_WALLET_DETAIL_EXISTS" if prior_capture else "ACCOUNT_SPOT_SELECTED_CHANGED")
                with self.assertRaisesRegex(ValueError, reason):
                    spot.collect(*args)
                if changed:
                    self.assertEqual(calls, [spot.SPOT])
                    evidence = json.loads(retained.getvalue())
                    self.assertEqual(evidence["status"], "UNKNOWN")
                    self.assertEqual([row["endpoint"] for row in evidence["sources"]], [spot.SPOT])
                else:
                    self.assertEqual(calls, [])
                return
            result = spot.collect(*args)
        self.assertEqual(calls, [spot.SPOT, spot.CONVERT])
        self.assertEqual(result["status"], "SPOT_QUANTITY_MATCH_CANDIDATE_ONLY")
        self.assertEqual(result["whole_account_return"], "UNKNOWN")
        rendered = json.dumps(result)
        for private in ("TEST", "fixture-secret", "qty", "body_base64"):
            self.assertNotIn(private, rendered)
        self.assertTrue(all("body_base64" in row for row in json.loads(retained.getvalue())["sources"]))

    def test_signed_history_is_fixed_get_and_private(self):
        self.run_collection()

    def test_account_switch_ends_collection_after_first_read(self):
        self.run_collection(changed=True)

    def test_scope_mismatch_never_reads_history(self):
        self.run_collection(scope_mismatch=True)

    def test_unknown_prior_capture_never_reissues(self):
        self.run_collection(prior_capture=True)
