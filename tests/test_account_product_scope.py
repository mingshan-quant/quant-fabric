from io import BytesIO
import hmac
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
    def test_staking_reads_only_documented_accounts_and_does_not_sum_receipt_tokens(self):
        eth = products.ETH_STAKING_ACCOUNT
        sol = products.SOL_STAKING_ACCOUNT
        replies = {
            eth: {"holdingInETH": "1.2", "holdings": {"wbethAmount": "1.1", "bethAmount": "0"}},
            sol: {"holdingInSOL": "0", "bnsolAmount": "0"},
        }
        methods = []

        def no_network(request, timeout):
            url = urlsplit(request.full_url)
            methods.append((request.method, url.netloc, url.path))
            self.assertEqual(set(parse_qs(url.query)), {"timestamp", "recvWindow", "signature"})
            return Response(json.dumps(replies[url.path]).encode())

        with patch.object(venue, "load_protected", return_value={"key": "fixture", "secret": "fixture"}):
            reader = products.StakingReads("/fixture", opener=SimpleNamespace(open=no_network))
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                reader.read("/sapi/v1/sol-staking/sol/redeem")
            with self.assertRaisesRegex(venue.ReadError, "live_read_parameters"):
                reader.read(eth, {"asset": "ETH"})
        bound = (reader, {"run_id": "fixture"}, lambda root: (None, None, "same"), "same", "reader-pin")
        with TemporaryDirectory() as isolated, patch.object(wallet, "PRIVATE_ROOT", Path(isolated)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), \
                patch.object(wallet, "_reader_for", return_value=bound):
            result = products.collect_staking("a" * 64)
            original = json.loads(Path(result["private_original"]["path"]).read_bytes())
        self.assertEqual(methods, [("GET", "api.binance.com", route) for route in (eth, sol, eth, sol)])
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        self.assertTrue(result["reads"]["eth_before"]["receipt_tokens_nonzero"])
        self.assertFalse(result["reads"]["sol_before"]["reported_equivalent_nonzero"])
        self.assertEqual(len(original["sources"]), 4)
        self.assertNotIn("sha256", result["source_observations"][0])
        self.assertNotIn("body_base64", json.dumps(result))
        self.assertNotIn('"1.2"', json.dumps(result))

    def test_staking_rejects_incomplete_assets_and_detects_movement_with_nonzero_both_times(self):
        eth = products.ETH_STAKING_ACCOUNT
        sol = products.SOL_STAKING_ACCOUNT
        for body in ({"code": -1000}, {"holdingInETH": "0", "holdings": {}},
                     {"holdingInETH": "0", "holdings": {"bethAmount": "-0.1", "wbethAmount": "0"}}):
            self.assertEqual(products._staking_report(eth, body)["status"], "UNKNOWN")
        report = products._staking_report(sol, {"holdingInSOL": "0", "bnsolAmount": "0.02"})
        self.assertEqual(report, {"status": "PARTIAL", "reported_equivalent_nonzero": False,
                                  "receipt_tokens_nonzero": True})
        bodies = {
            "eth_before": {"holdingInETH": "1.2", "holdings": {"wbethAmount": "1.1", "bethAmount": "0"}},
            "eth_after": {"holdingInETH": "1.3", "holdings": {"wbethAmount": "1.2", "bethAmount": "0"}},
            "sol_before": {"holdingInSOL": "0", "bnsolAmount": "0"},
            "sol_after": {"holdingInSOL": "0.0", "bnsolAmount": "0.0"},
        }
        steps = tuple((key, eth if key.startswith("eth") else sol, {}) for key in bodies)
        results = {key: products._staking_report(route, bodies[key]) for key, route, _ in steps}
        self.assertEqual(results["eth_before"], results["eth_after"])
        source = {"monotonic_sent_ns": 1, "monotonic_received_ns": 1}
        reader = SimpleNamespace(sources=[source] * 4)
        self.assertEqual(products._staking_status(reader, steps, bodies, results)[0],
                         "ACCOUNT_REPORT_STAKING_HOLDINGS_MOVED")
        reader.sources.pop()
        self.assertEqual(products._staking_status(reader, steps, bodies, results)[0],
                         "ACCOUNT_REPORT_STAKING_SOURCE_INCOMPLETE")

    def test_onchain_compares_locked_and_flexible_without_wallet_valuation(self):
        summary = dict.fromkeys(products.EARN_FIELDS, "0")
        response = {
            products.ONCHAIN_ACCOUNT: summary,
            products.ONCHAIN_LOCKED: {"rows": [], "total": 0},
        }
        methods = []

        def no_network(request, timeout):
            url = urlsplit(request.full_url)
            methods.append((request.method, url.netloc, url.path))
            return Response(json.dumps(response[url.path]).encode())

        with patch.object(venue, "load_protected", return_value={"key": "fixture", "secret": "fixture"}):
            reader = products.OnchainYieldsReads("/fixture", opener=SimpleNamespace(open=no_network))
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                reader.read("/sapi/v1/onchain-yields/locked/redeem")
            with self.assertRaisesRegex(venue.ReadError, "live_read_parameters"):
                reader.read(products.ONCHAIN_LOCKED, {"asset": "BTC"})
        bound = (reader, {"run_id": "fixture"}, lambda root: (None, None, "same"), "same", "reader-pin")
        with TemporaryDirectory() as isolated, patch.object(wallet, "PRIVATE_ROOT", Path(isolated)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), \
                patch.object(wallet, "_reader_for", return_value=bound):
            result = products.collect_onchain_yields("a" * 64)
            private = Path(result["private_original"]["path"])
            original = json.loads(private.read_bytes())
            self.assertEqual(private.stat().st_mode & 0o777, 0o600)
            with self.assertRaisesRegex(ValueError, "EXISTS"):
                products.collect_onchain_yields("a" * 64)
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        self.assertEqual(methods, [("GET", "api.binance.com", route) for route in
                                  (products.ONCHAIN_ACCOUNT, products.ONCHAIN_LOCKED, products.ONCHAIN_ACCOUNT)])
        self.assertEqual(len(original["sources"]), 3)
        self.assertNotIn("body_base64", json.dumps(result))

    def test_onchain_incomplete_positions_and_unobserved_flexible_are_partial(self):
        summary = dict.fromkeys(products.EARN_FIELDS, "0")
        account = products.ONCHAIN_ACCOUNT
        locked = products.ONCHAIN_LOCKED
        before, after = "summary_before", "summary_after"
        source = {"monotonic_sent_ns": 2, "monotonic_received_ns": 2}
        reader = SimpleNamespace(sources=[source] * 3)
        calls = (account, locked, account)
        incomplete = products._onchain_report(locked, {"rows": [], "total": 1})
        self.assertEqual(incomplete["status"], "PARTIAL")
        pending = {"positionId": "private-id", "asset": "BTC", "amount": "0", "redeemingAmt": "5.91",
                   "status": "NEW_TRANSFERRING"}
        self.assertEqual(products._onchain_report(locked, {"rows": [pending], "total": 1})["locked_rows"], 1)
        self.assertEqual(products._onchain_report(locked, {"rows": [pending, pending], "total": 2})["status"],
                         "UNKNOWN")
        complete = products._onchain_report(locked, {"rows": [], "total": 0})
        both = {before: summary, after: summary}
        self.assertEqual(products._onchain_status(reader, calls, both, {"locked": incomplete})[0],
                         "ACCOUNT_REPORT_ONCHAIN_SOURCE_INCOMPLETE")
        funded = dict(summary, totalAmountInUSDT="1", totalFlexibleAmountInUSDT="1")
        both = {before: funded, after: funded}
        self.assertEqual(products._onchain_status(reader, calls, both,
                         {before: products._onchain_report(account, funded), "locked": complete})[0],
                         "ACCOUNT_REPORT_ONCHAIN_FLEXIBLE_DETAIL_UNOBSERVED")
        both[after] = summary
        self.assertEqual(products._onchain_status(reader, calls, both,
                         {before: products._onchain_report(account, funded), "locked": complete})[0],
                         "ACCOUNT_REPORT_ONCHAIN_SUMMARY_MOVED")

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

    def test_earn_signed_scope_is_get_only_and_does_not_expose_assets(self):
        result, requests, raw = self.observe(earn=True)
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        self.assertEqual(result["scope"], "CURRENT_SIMPLE_EARN_FLEXIBLE_AND_LOCKED_ONLY")
        self.assertEqual(result["signed_get_attempts"], 4)
        expected = [products.EARN_ACCOUNT, products.EARN_FLEXIBLE, products.EARN_LOCKED,
                    products.EARN_ACCOUNT]
        self.assertEqual([path for _, _, path, _ in requests], expected)
        self.assertTrue(all(method == "GET" and host == "api.binance.com" for method, host, _, _ in requests))
        self.assertEqual([args for _, _, _, args in requests],
                         [{}, {"current": ["1"], "size": ["100"]}, {"current": ["1"], "size": ["100"]}, {}])
        self.assertEqual([source["endpoint"] for source in raw["sources"]], expected)
        self.assertEqual(result["reads"]["flexible"]["exposure"], "NONZERO_REPORTED")
        self.assertEqual(result["reads"]["locked"]["exposure"], "ZERO_REPORTED")
        for private in ("123.456", "FICTIONALASSET", "body_base64", "SYNTHETIC_KEY"):
            self.assertNotIn(private, json.dumps(result))

    def test_earn_explicit_zero_and_unproven_are_distinct(self):
        empty = {"rows": [], "total": 0}
        zero = dict.fromkeys(products.EARN_FIELDS, "0")
        result, _, _ = self.observe(earn=True, overrides={products.EARN_ACCOUNT: zero,
                                                            products.EARN_FLEXIBLE: empty})
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["reads"]["summary_before"]["exposure"], "ZERO_REPORTED")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        result, _, _ = self.observe(earn=True, overrides={products.EARN_LOCKED: {"rows": [], "total": 1}})
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["reads"]["locked"]["reason"], "ACCOUNT_REPORT_EARN_PAGE_INCOMPLETE")
        result, _, _ = self.observe(earn=True, overrides={products.EARN_ACCOUNT: zero})
        self.assertEqual(result["reason"], "ACCOUNT_REPORT_EARN_SCOPE_DISAGREES")
        result, _, _ = self.observe(earn=True, move=True)
        self.assertEqual(result["reason"], "ACCOUNT_REPORT_EARN_SUMMARY_MOVED")

    def test_earn_does_not_summarize_duplicate_or_incomplete_positions(self):
        row = {"positionId": 9, "asset": "USDT", "amount": "123.456"}
        for data in ({"rows": [row, row], "total": 2}, {"rows": [dict(row, amount="-1")], "total": 1},
                     {"rows": [], "total": False}, {"rows": [{"asset": "USDT"}], "total": 1}):
            self.assertEqual(products._earn_report(products.EARN_LOCKED, data)["status"], "UNKNOWN")
        self.assertEqual(products._earn_report(products.EARN_LOCKED,
                           {"rows": [row], "total": 1})["exposure"], "NONZERO_REPORTED")
        locked = {"rows": [row], "total": 1}
        result, _, _ = self.observe(earn=True, overrides={products.EARN_LOCKED: locked})
        self.assertEqual(result["reason"], "ACCOUNT_REPORT_EARN_SCOPE_DISAGREES")

    def test_earn_auth_error_stops_later_signed_reads(self):
        result, requests, raw = self.observe(earn=True, block=True)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["reads"]["flexible"]["venue_code"], -2015)
        self.assertEqual(result["reads"]["locked"]["status"], "NOT_REQUESTED")
        self.assertEqual([item[2] for item in requests], [products.EARN_ACCOUNT, products.EARN_FLEXIBLE])
        self.assertEqual(len(raw["sources"]), 2)

    def test_funding_query_is_the_only_post_and_its_signed_form_is_exact(self):
        row = {"asset": "FICTIONALASSET", "free": "0", "locked": "0", "freeze": "0", "withdrawing": "123.456"}
        overview = [{"walletName": "Funding", "balance": "123.456", "activate": True, "assetBalances": []}]
        result, requests, raw = self.observe(funding=True, overrides={
            products.FUNDING_QUERY: [row], wallet.WALLET_BALANCE: overview})
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        self.assertEqual(result["reads"]["funding_query"]["direct_nonzero"], True)
        self.assertEqual([(method, host, path) for method, host, path, _ in requests], [
            ("GET", "api.binance.com", wallet.WALLET_BALANCE),
            ("POST", "api.binance.com", products.FUNDING_QUERY),
            ("GET", "api.binance.com", wallet.WALLET_BALANCE),
        ])
        self.assertEqual([source["http_method"] for source in raw["sources"]], ["GET", "POST", "GET"])
        for private in ("123.456", "FICTIONALASSET", "body_base64", "SYNTHETIC_KEY"):
            self.assertNotIn(private, json.dumps(result))

    def test_funding_zero_partial_and_schema_failure_remain_distinct(self):
        zero, _, _ = self.observe(funding=True)
        self.assertEqual(zero["status"], "OBSERVED")
        self.assertFalse(zero["reads"]["funding_query"]["direct_nonzero"])
        for invalid in ({"code": 0}, [{"asset": "USDT"}], [
                {"asset": "USDT", "free": "-1", "locked": "0", "freeze": "0", "withdrawing": "0"}]):
            result, _, _ = self.observe(funding=True, overrides={products.FUNDING_QUERY: invalid})
            self.assertEqual(result["status"], "PARTIAL")
            self.assertEqual(result["reads"]["funding_query"]["status"], "UNKNOWN")
        positive = [{"walletName": "Funding", "balance": "1", "activate": True, "assetBalances": []}]
        result, _, _ = self.observe(funding=True, overrides={wallet.WALLET_BALANCE: positive})
        self.assertEqual(result["reason"], "ACCOUNT_REPORT_FUNDING_SCOPE_DISAGREES")
        changed, _, _ = self.observe(funding=True, move=True)
        self.assertEqual(changed["reason"], "ACCOUNT_REPORT_FUNDING_OVERVIEW_MOVED")

    def test_funding_error_stops_and_keeps_observed_attempts(self):
        result, requests, raw = self.observe(funding=True, block=True)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["reads"]["funding_query"]["venue_code"], -2015)
        self.assertEqual(result["reads"]["overview_after"]["status"], "NOT_REQUESTED")
        self.assertEqual([item[2] for item in requests], [wallet.WALLET_BALANCE, products.FUNDING_QUERY])
        self.assertEqual(len(raw["sources"]), 2)

    def test_dual_reads_bounded_all_status_page_with_private_original(self):
        settled = dict(id="private-settled", purchaseStatus="SETTLED", subscriptionAmount="123.456")
        result, requests, raw = self.observe(dual=True, overrides={
            products.DUAL_POSITIONS: {"list": [settled], "total": 1},
        })
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["scope"], "CURRENT_DUAL_INVESTMENT_ONLY")
        self.assertEqual(result["whole_account_valuation"], "UNKNOWN")
        self.assertFalse(result["reads"]["summary_before"]["summary_nonzero"])
        self.assertEqual(result["reads"]["positions"]["ongoing_rows"], 0)
        self.assertEqual(requests, [
            ("GET", "api.binance.com", products.DUAL_ACCOUNT, {}),
            ("GET", "api.binance.com", products.DUAL_POSITIONS, {"pageIndex": ["1"], "pageSize": ["100"]}),
            ("GET", "api.binance.com", products.DUAL_ACCOUNT, {}),
        ])
        self.assertEqual(len(raw["sources"]), 3)
        for private in ("123.456", "private-settled", "body_base64", "SYNTHETIC_KEY"):
            self.assertNotIn(private, json.dumps(result))

    def test_dual_unknown_when_summary_moves_or_ongoing_rows_disagree(self):
        row = dict(id="private", purchaseStatus="REFUNDING", subscriptionAmount="123.456")
        orders = {products.DUAL_POSITIONS: {"list": [row], "total": 1}}
        blocked, _, _ = self.observe(dual=True, overrides=orders)
        self.assertEqual(blocked["reason"], "ACCOUNT_REPORT_DUAL_SCOPE_DISAGREES")
        orders[products.DUAL_ACCOUNT] = {"totalAmountInBTC": "0.001", "totalAmountInUSDT": "123.456"}
        positive, _, _ = self.observe(dual=True, overrides=orders)
        self.assertEqual(positive["status"], "OBSERVED")
        self.assertEqual(positive["reads"]["positions"]["ongoing_rows"], 1)
        moved, _, _ = self.observe(dual=True, move=True)
        self.assertEqual(moved["reason"], "ACCOUNT_REPORT_DUAL_SUMMARY_MOVED")

    def test_dual_denial_incomplete_and_invalid_pages_do_not_report_zero(self):
        denied, requests, raw = self.observe(dual=True, block=True)
        self.assertEqual(denied["status"], "PARTIAL")
        self.assertEqual(denied["reads"]["positions"]["venue_code"], -2015)
        self.assertEqual(denied["reads"]["summary_after"]["status"], "NOT_REQUESTED")
        self.assertEqual(len(requests), len(raw["sources"]))
        self.assertEqual(len(requests), 2)
        for page in ({"list": [], "total": 1}, {"list": [], "total": True},
                     {"list": [dict(id="x", purchaseStatus="UNRECOGNIZED", subscriptionAmount="1")], "total": 1}):
            with self.subTest(page=page):
                result, _, _ = self.observe(dual=True, overrides={products.DUAL_POSITIONS: page})
                self.assertEqual(result["status"], "PARTIAL")
                self.assertNotIn("ongoing_rows", result["reads"]["positions"])

    def observe(self, block=False, move=False, empty_products=False, earn=False, overrides=None, funding=False, dual=False):
        requests = []
        clean = {"assets": [{"asset": "USDT", "walletBalance": "123.456", "unrealizedProfit": "0",
                              "marginBalance": "123.456"}]}
        rows = [dict(walletName=name, balance="0", activate=True, assetBalances=[])
                for name in (*products.PRODUCTS.values(), wallet.FUTURES_WALLET, products.FUNDING_WALLET)]
        envelopes = {wallet.FUTURES_ACCOUNT: clean, wallet.WALLET_BALANCE: rows,
                     products.CROSS: margin(userAssets=[] if empty_products else [margin_row()]),
                     products.ISOLATED: margin(assets=[]),
                     products.COIN: {"assets": [] if empty_products else [coin_asset()], "positions": []}}
        earn_summary = dict.fromkeys(products.EARN_FIELDS, "0")
        earn_summary.update(totalAmountInUSDT="123.456", totalFlexibleAmountInUSDT="123.456")
        envelopes.update({
            products.EARN_ACCOUNT: earn_summary,
            products.EARN_FLEXIBLE: {"rows": [{"asset": "FICTIONALASSET", "productId": "example",
                                                "totalAmount": "123.456"}], "total": 1},
            products.EARN_LOCKED: {"rows": [], "total": 0},
            products.FUNDING_QUERY: [],
            products.DUAL_ACCOUNT: {"totalAmountInBTC": "0", "totalAmountInUSDT": "0"},
            products.DUAL_POSITIONS: {"list": [], "total": 0},
        })
        envelopes.update(overrides or {})

        def respond(request, timeout):
            url = urlsplit(request.full_url)
            query = {k: v for k, v in parse_qs(url.query).items() if k not in {"timestamp", "recvWindow", "signature"}}
            requests.append((request.method, url.netloc, url.path, query))
            if url.path == products.FUNDING_QUERY:
                self.assertEqual(url.query, "")
                self.assertEqual(request.get_header("Content-type"), "application/x-www-form-urlencoded")
                self.assertEqual(request.get_header("X-mbx-apikey"), "SYNTHETIC_KEY")
                signed, separator, signature = request.data.rpartition(b"&signature=")
                self.assertTrue(separator)
                self.assertEqual(set(parse_qs(signed)), {b"timestamp", b"recvWindow"})
                self.assertEqual(signature, hmac.new(b"fixture", signed, "sha256").hexdigest().encode())
                if block:
                    raise HTTPError(request.full_url, 403, "", {}, BytesIO(b'{"code":-2015}'))
            if funding and move and url.path == wallet.WALLET_BALANCE and len(requests) == 3:
                updated = [dict(r, balance="1") if r["walletName"] == "Funding" else r for r in rows]
                return Response(json.dumps(updated).encode())
            if block and url.path == products.CROSS:
                raise HTTPError(request.full_url, 403, "", {}, BytesIO(b'{"code":-2015}'))
            if block and url.path == products.EARN_FLEXIBLE:
                raise HTTPError(request.full_url, 400, "", {}, BytesIO(b'{"code":-2015}'))
            if block and url.path == products.DUAL_POSITIONS:
                raise HTTPError(request.full_url, 400, "", {}, BytesIO(b'{"code":-2015}'))
            if move and url.path == wallet.FUTURES_ACCOUNT and len(requests) == 6:
                return Response(b'{"assets":[{"asset":"USDT","walletBalance":"124","unrealizedProfit":"0","marginBalance":"124"}]}')
            if move and url.path == products.EARN_ACCOUNT and len(requests) == 4:
                return Response(json.dumps(dict(earn_summary, totalAmountInUSDT="99")).encode())
            if move and url.path == products.DUAL_ACCOUNT and len(requests) == 3:
                return Response(b'{"totalAmountInBTC":"0", "totalAmountInUSDT":"1"}')
            return Response(json.dumps(envelopes[url.path]).encode())

        with patch.object(venue, "load_protected", return_value={"key": "SYNTHETIC_KEY", "secret": "fixture"}):
            reader_type = (products.DualInvestmentReads if dual else products.FundingReads if funding else
                           products.EarnReads if earn else products.ProductReads)
            reader = reader_type("/fixture", opener=SimpleNamespace(open=respond))
            old = venue.BinanceReads("/fixture", opener=SimpleNamespace(open=respond))
            with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                old.read(products.DUAL_ACCOUNT if dual else products.FUNDING_QUERY if funding else
                         products.EARN_ACCOUNT if earn else products.CROSS)
            with self.assertRaisesRegex(venue.ReadError, "live_read_parameters"):
                reader.read(products.DUAL_POSITIONS if dual else products.FUNDING_QUERY if funding else
                            products.EARN_LOCKED if earn else products.ISOLATED,
                            {"symbols": "ETHUSDT"})
            if funding:
                with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                    reader.read("/sapi/v1/asset/transfer")
            if earn:
                with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                    reader.read("/sapi/v1/simple-earn/flexible/subscribe")
            if dual:
                with self.assertRaisesRegex(venue.ReadError, "live_read_endpoint"):
                    reader.read("/sapi/v1/dci/product/subscribe")
                with self.assertRaisesRegex(venue.ReadError, "live_read_parameters"):
                    reader.read(products.DUAL_POSITIONS, {"status": "PURCHASE_SUCCESS"})
        selected = "f" * 64
        bound = (reader, {"run_id": "fixture"}, lambda root: (None, None, "same"), "same", "reader-pin")
        with TemporaryDirectory() as isolated, patch.object(wallet, "PRIVATE_ROOT", Path(isolated)), \
                patch.object(wallet.os, "fstat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40700)), \
                patch.object(wallet.os, "geteuid", return_value=0), \
                patch.object(wallet, "_reader_for", return_value=bound):
            collect = (products.collect_dual_investment if dual else products.collect_funding if funding else
                       products.collect_earn if earn else products.collect)
            result = collect(selected)
            path = Path(result["private_original"]["path"])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            raw = json.loads(path.read_bytes())
            count = len(requests)
            with self.assertRaisesRegex(ValueError, "EXISTS"):
                collect(selected)
            self.assertEqual(len(requests), count)
        return result, requests, raw
