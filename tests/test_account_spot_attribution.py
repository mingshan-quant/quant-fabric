from contextlib import contextmanager
from decimal import Decimal
from io import BytesIO
import json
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
