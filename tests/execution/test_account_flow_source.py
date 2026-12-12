from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import time
from urllib.parse import parse_qs, urlsplit
from unittest import TestCase
from unittest.mock import patch

from executor import live_venue_v1 as venue
from tools import account_flow_source as flow


class Response(BytesIO):
    status = 200


class FlowSourceTest(TestCase):
    def test_fixed_read_only_routes_preserve_page_identity(self):
        seen = []

        def respond(request, timeout):
            location = urlsplit(request.full_url)
            self.assertEqual((request.method, location.scheme, location.netloc), ("GET", "https", "api.binance.com"))
            values = parse_qs(location.query)
            self.assertEqual(set(values), flow.FlowReads._routes[location.path][1] | {
                "timestamp", "recvWindow", "signature"})
            self.assertEqual(timeout, 15)
            seen.append((location.path, {k: v[0] for k, v in values.items()
                                        if k not in {"timestamp", "recvWindow", "signature"}}))
            if location.path in (flow.DEPOSITS, flow.WITHDRAWALS):
                return Response(b"[]")
            if location.path == flow.WALLET_TRANSFER:
                return Response(b'{"total":0}')
            if location.path == flow.FIAT_PAYMENTS:
                return Response(b'{"code":"000000","message":"success","total":0,"success":true}')
            if location.path == flow.P2P:
                return Response(b'{"code":"000000","total":1,"data":[{"fixture":"p2p"}]}')
            return Response(b'{"code":"000000","total":0,"data":[]}')

        class Opener:
            open = staticmethod(respond)

        now = int(time.time() * 1000)
        start, end = now - 3600_000, now - 1000
        with patch.object(venue, "load_protected", return_value={"key": "fixture-key", "secret": "fixture-secret"}):
            base = venue.BinanceReads("/fixture", opener=Opener())
            reader = flow.FlowReads("/fixture", opener=Opener())
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                base.read(flow.WITHDRAWALS)
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                reader.read("/sapi/v1/capital/withdraw/apply")

        binding = (reader, {"run_id": "fixture-run"}, lambda root: (None, None, "sealed"), "sealed", "reader-sha")
        with patch.object(flow.wallet, "_reader_for", return_value=binding) as select:
            result = flow.collect("selected", start, end)
        select.assert_called_once_with("selected", reader_type=flow.FlowReads)
        expected = [(endpoint, {k: str(v) for k, v in keys.items()})
                    for _, endpoint, keys, _, _ in flow.queries(start, end)]
        self.assertEqual(seen, expected)
        self.assertEqual(result["collector_source_sha256"], sha256(Path(flow.__file__).read_bytes()).hexdigest())
        self.assertEqual(result["query_time_scope"], "REQUEST_FILTER_ONLY")
        for name, endpoint, params, _, _ in flow.queries(start, end):
            self.assertEqual(result["channels"][name]["request"], {"endpoint": endpoint, "parameters": params})
        self.assertEqual(result["whole_account_external_flow"], "UNKNOWN")
        self.assertEqual(result["channels"]["p2p"]["rows"], 1)
        self.assertEqual(result["channels"]["capital_deposits"]["rows"], 0)
        for name in ("fiat_buys", "fiat_sells", "spot_to_usdm", "usdm_to_spot"):
            self.assertEqual(
                {k: result["channels"][name][k] for k in ("status", "rows", "reported_total")},
                {"status": "PAGE_RETURNED", "rows": 0, "reported_total": 0},
            )
        self.assertIn("private_response_base64", result["channels"]["capital_deposits"])
        self.assertNotIn("fixture-secret", json.dumps(result))

    def test_partial_and_failed_pages_never_supply_zero_evidence(self):
        self.assertEqual(flow.page_result([], None, False)["status"], "PAGE_RETURNED")
        self.assertEqual(flow.page_result([{}] * flow.PAGE_SIZE, None, False)["status"], "PARTIAL_PAGE")
        self.assertEqual(flow.page_result({"total": 9, "rows": [{}]}, "rows", True)["status"], "PARTIAL_PAGE")
        for defective in ({"code": "000001", "data": [], "total": 0},
                          {"code": "000000", "success": False, "data": [], "total": 0},
                          {"code": "000000", "data": None, "total": 0},
                          {"code": "000000", "data": [{}], "total": 0}):
            self.assertEqual(flow.page_result(defective, "data", True)["status"], "UNKNOWN")
        for defective in ({"total": False}, {"total": 1}, {"total": 0, "rows": None},
                          {"total": 0, "code": -1}):
            self.assertEqual(flow.page_result(defective, "rows", True, endpoint=flow.WALLET_TRANSFER)["status"],
                             "UNKNOWN")
        self.assertEqual(flow.page_result(
            {"code": "000000", "message": "success", "total": 0, "success": True},
            "data", True, endpoint=flow.FIAT,
        )["status"], "UNKNOWN")

    def test_throttle_stops_other_calls_and_midflight_account_change_hides_results(self):
        class Throttled:
            sources = []
            calls = 0

            def read(self, path, params):
                self.calls += 1
                raise venue.ReadError("live_read_http_429")

        now = int(time.time() * 1000)
        reader = Throttled()
        binding = (reader, {"run_id": "fixture-run"}, lambda root: (None, None, "sealed"), "sealed", "reader-sha")
        with patch.object(flow.wallet, "_reader_for", return_value=binding):
            result = flow.collect("selected", now - 2000, now - 1000)
        self.assertEqual(reader.calls, 1)
        self.assertEqual(result["channels"]["capital_deposits"]["status"], "UNKNOWN")
        self.assertEqual(result["channels"]["capital_deposits"]["request"]["endpoint"], flow.DEPOSITS)
        self.assertEqual(result["channels"]["pay"]["status"], "NOT_REQUESTED")
        self.assertNotIn("request", result["channels"]["pay"])
        changed = (reader, binding[1], lambda root: (None, None, "changed"), *binding[3:])
        with patch.object(flow.wallet, "_reader_for", return_value=changed):
            with self.assertRaisesRegex(ValueError, "ACCOUNT_REPORT_SELECTED_CHANGED"):
                flow.collect("selected", now - 2000, now - 1000)

