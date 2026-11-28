import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from datetime import datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import account_report_source as source
from tools import account_wallet_source as wallet_source
from tools import r55_current_report_assemble as assembly


START = "2026-11-17T22:00:00Z"
END = "2026-11-18T22:00:00Z"
LEFT = source._millisecond(source._stamp(START))


def income(kind, txn, amount, *, asset="USDT", time=LEFT):
    return dict(incomeType=kind, tranId=txn, asset=asset, time=time, income=amount)


def clock(timestamp_ms, received_at):
    raw = json.dumps({"serverTime": timestamp_ms})
    return dict(response=raw, received_at=received_at, sha256=hashlib.sha256(raw.encode()).hexdigest())


class Reader:
    def __init__(self, pages):
        self.calls = []
        self.pages = iter(pages)

    def read(self, endpoint, params=None):
        self.calls.append((endpoint, params))
        return next(self.pages)


class WalletObservationTest(unittest.TestCase):
    def observe(self, rows, *, binding_value="selected"):
        reader = Reader([rows])
        reader.sources = [{
            "endpoint": wallet_source.WALLET_BALANCE, "received_at": END, "bytes": 123,
            "sha256": "a" * 64, "body_base64": "not-exported",
        }]
        scope = {"run_id": "run"}
        with patch.object(wallet_source, "_reader_for", return_value=(
                reader, scope, lambda root: (None, None, binding_value), "selected", "b" * 64)):
            value = wallet_source.collect("digest")
        self.assertEqual(reader.calls, [(wallet_source.WALLET_BALANCE, {"quoteAsset": "USDT"})])
        self.assertNotIn("body_base64", value["source_pin"])
        return value

    def test_fixture_wallet_rows_are_summed_without_discarding_individual_rows(self):
        before = [
            {"walletName": "Spot", "balance": "120.00", "activate": True},
            {"walletName": "USDⓈ-M Futures", "balance": "200", "activate": True},
        ]
        after = [dict(before[0], balance="50.00"), dict(before[1], balance="270")]
        first, second = self.observe(before), self.observe(after)
        self.assertEqual(first["coverage"], "VENUE_RETURNED_WALLETS")
        self.assertEqual(first["reported_wallet_rows_sum"], "320.00")
        self.assertEqual(second["reported_wallet_rows_sum"], first["reported_wallet_rows_sum"])
        self.assertNotEqual(second["wallets"], first["wallets"])

    def test_duplicate_wallet_and_changed_selection_are_refused(self):
        wallet = {"walletName": "Spot", "balance": "1", "activate": True}
        with self.assertRaisesRegex(ValueError, "WALLET_DUPLICATE"):
            self.observe([wallet, dict(wallet, walletName="spot")])
        with self.assertRaisesRegex(ValueError, "SELECTED_CHANGED"):
            self.observe([wallet], binding_value="new")

    def test_missing_rows_and_malformed_activation_are_refused(self):
        with self.assertRaisesRegex(ValueError, "WALLET_RESPONSE"):
            self.observe([])
        with self.assertRaisesRegex(ValueError, "WALLET_ROW"):
            self.observe([{"walletName": "Spot", "balance": "1", "activate": "true"}])

    def test_paired_wallet_observation_distinguishes_account_bases(self):
        endpoint = wallet_source.FUTURES_ACCOUNT

        def account(wallet, unrealized, margin):
            return {"assets": [dict(asset="USDT", walletBalance=wallet, unrealizedProfit=unrealized,
                                    marginBalance=margin)]}

        stable = account("200", "-3", "197")
        additional_asset = {"assets": stable["assets"] + [
            dict(asset="USDC", walletBalance="1", unrealizedProfit="0", marginBalance="1")]}
        cases = (
            ("200", stable, stable, "22:00:04", "WALLET_COLLATERAL_MATCH"),
            ("197", stable, stable, "22:00:04", "MARKED_MARGIN_MATCH"),
            ("200", stable, account("200", "-4", "196"), "22:00:04", "ACCOUNT_REPORT_WALLET_SAMPLE_MOVED"),
            ("200", stable, stable, "22:00:07", "ACCOUNT_REPORT_WALLET_SAMPLE_WINDOW"),
            ("200", additional_asset, additional_asset, "22:00:04", "ACCOUNT_REPORT_WALLET_USDT_SCOPE_UNPROVEN"),
            ("200", account("200", "0", "200"), account("200", "0", "200"), "22:00:04",
             "ACCOUNT_REPORT_WALLET_BASIS_INDETERMINATE"),
            ("199", stable, stable, "22:00:04", "ACCOUNT_REPORT_WALLET_BASIS_NO_MATCH"),
        )
        for balance, first, last, final_time, expected in cases:
            with self.subTest(expected=expected):
                wallet = dict(walletName=wallet_source.FUTURES_WALLET, balance=balance, activate=True)
                reader = Reader([first, [wallet], last])
                reader.sources = [
                    dict(endpoint=path, received_at=f"2026-11-18T{time}Z", bytes=100,
                         sha256="a" * 64, body_base64="not-exported")
                    for path, time in ((endpoint, "22:00:01"), (wallet_source.WALLET_BALANCE, "22:00:02"),
                                       (endpoint, final_time))
                ]
                scope = {"run_id": "run"}
                with patch.object(wallet_source, "_reader_for", return_value=(
                        reader, scope, lambda root: (None, None, "selected"), "selected", "b" * 64)):
                    value = wallet_source.collect("digest", compare_usdm=True)
                self.assertEqual(reader.calls, [(endpoint, None), (wallet_source.WALLET_BALANCE,
                    {"quoteAsset": "USDT"}), (endpoint, None)])
                self.assertEqual(value["source_pin"]["endpoint"], wallet_source.WALLET_BALANCE)
                self.assertNotIn("not-exported", json.dumps(value))
                observed = value["usdm_basis_observation"]
                if expected.endswith("_MATCH") and not expected.endswith("_NO_MATCH"):
                    self.assertEqual(observed["status"], "READ")
                    self.assertEqual(observed["basis"], expected)
                    self.assertEqual(observed["usdm_usdt_samples"][0]["unrealized"], "-3")
                else:
                    self.assertEqual(observed["status"], "UNKNOWN")
                    self.assertEqual(observed["reason"], expected)

    def test_wallet_cli_unknown_has_nonzero_status_without_raw_error_text(self):
        from contextlib import redirect_stdout
        from io import StringIO
        output = StringIO()
        with patch.object(wallet_source.sys, "argv", ["wallet", "selected"]), \
                patch.object(wallet_source, "collect", side_effect=ValueError("synthetic sensitive text")), \
                redirect_stdout(output):
            self.assertEqual(wallet_source.main(), 2)
        self.assertEqual(json.loads(output.getvalue()), {"status": "UNKNOWN", "reason": "ValueError"})

    def test_bound_wallet_get_uses_bundle_reader_even_with_a_legacy_live_release(self):
        from executor import live_venue_v1 as venue
        from io import BytesIO
        from urllib.parse import urlsplit

        class Response(BytesIO):
            status = 200

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            service = root / "06_services/research-executor-v1"
            release = service / "releases/legacy"
            local_executor = release / "executor"
            local_executor.mkdir(parents=True)
            (local_executor / "__init__.py").write_text("")
            (local_executor / "live_venue_v1.py").write_text("ALLOWED = {'/fapi/v3/account': None}\n")
            helper = service / "readonly-tools/claude_field_exchange_counts.py"
            helper.parent.mkdir()
            helper.write_bytes(Path(source.__file__).with_name(helper.name).read_bytes())
            config = root / "09_configs/research_executor_v1/native_live_runtime.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps(dict(selected_package_sha256="selected",
                                              limits=dict(release_root=str(release)))))
            db = root / "14_ledgers/research_live_consumer_v1/consumer.sqlite3"
            db.parent.mkdir(parents=True)
            scope = dict(environment="LIVE", exchange="binance", package_sha256="selected",
                         run_id="run", credentials_identity={"mode": "test"}, credentials_file="/never-real")
            record = dict(mode="LIVE", run_id="run", package_sha256="selected", account_gate_scope=scope)
            with sqlite3.connect(db) as connection:
                connection.execute("CREATE TABLE runs (digest TEXT, record TEXT)")
                connection.execute("INSERT INTO runs VALUES (?, ?)", ("selected", json.dumps(record)))
            requests = []

            def response(request, timeout):
                requests.append(request)
                if urlsplit(request.full_url).path == wallet_source.FUTURES_ACCOUNT:
                    return Response(b'{"assets":[{"asset":"USDT","walletBalance":"200","unrealizedProfit":"-3","marginBalance":"197"}]}')
                return Response(json.dumps([
                    {"walletName": "Spot", "balance": "10", "activate": True},
                    {"walletName": wallet_source.FUTURES_WALLET, "balance": "197", "activate": True},
                ]).encode())

            original_path = list(sys.path)
            with patch.object(wallet_source, "ROOT", root), \
                    patch.object(venue, "load_protected", return_value={
                        "key": "SYNTHETIC_KEY", "secret": "SYNTHETIC_SECRET"}) as credentials, \
                    patch.object(venue.urllib.request, "build_opener", return_value=SimpleNamespace(open=response)):
                with self.assertRaisesRegex(ValueError, "SELECTED_CHANGED"):
                    wallet_source.collect("other-selection")
                credentials.assert_not_called()
                value = wallet_source.collect("selected")
                credentials.assert_called_once_with("/never-real", scope["credentials_identity"])
                paired = wallet_source.collect("selected", compare_usdm=True)
                self.assertEqual(credentials.call_count, 2)
            self.assertEqual(sys.path, original_path)
            self.assertEqual([request.method for request in requests], ["GET"] * 4)
            self.assertEqual([urlsplit(request.full_url).path for request in requests], [
                wallet_source.WALLET_BALANCE, wallet_source.FUTURES_ACCOUNT,
                wallet_source.WALLET_BALANCE, wallet_source.FUTURES_ACCOUNT,
            ])
            self.assertTrue(requests[0].full_url.startswith(
                "https://api.binance.com/sapi/v1/asset/wallet/balance?quoteAsset=USDT&"))
            self.assertEqual(value["reader_module_sha256"], hashlib.sha256(Path(venue.__file__).read_bytes()).hexdigest())
            self.assertIn("binding_record_sha256", value)
            self.assertEqual(paired["usdm_basis_observation"]["basis"], "MARKED_MARGIN_MATCH")
            self.assertNotIn("SYNTHETIC", json.dumps([value, paired]))


class AccountIncomeTest(unittest.TestCase):
    def test_signed_costs_transfer_other_asset_and_duplicate(self):
        fee = income("COMMISSION", 7, "-0.30")
        reader = Reader([[income("REALIZED_PNL", 7, "1.00"), fee, income("FUNDING_FEE", 8, "-0.25"),
                          dict(fee, tranId="007"), income("TRANSFER", 9, "10"),
                          income("COMMISSION", 10, "-0.02", asset="BNB"), income("NEW_TYPE", 11, "3")]])
        report = source.read_window(reader, START, END)
        self.assertEqual(report["usdt_realized_trade_cashflow"], "0.45")
        self.assertEqual(report["usdt_transfer"], "10")
        self.assertEqual(len(report["rows"]), 6)
        self.assertIn(dict(asset="BNB", type="COMMISSION", amount="-0.02", count=1), report["totals"])
        self.assertIn(dict(asset="USDT", type="NEW_TYPE", amount="3", count=1), report["totals"])
        self.assertEqual(report["non_usdt_trade_groups"], 1)
        self.assertEqual(reader.calls, [(source.INCOME, dict(startTime=LEFT, endTime=LEFT+86_400_000-1,
                                                             limit=source.INCOME_LIMIT))])
        json.dumps(report)

    def test_saturated_range_is_requeried_as_disjoint_leaves(self):
        middle = LEFT + 43_200_000
        right = LEFT + 86_400_000
        early, boundary, last = [income("TRANSFER", i, "1", time=at) for i, at in
                                 enumerate((middle-1, middle, right-1), start=1)]
        reader = Reader([[early, boundary, last],
                         [income("TRANSFER", 9, "2"), early], [boundary, last]])
        with patch.object(source, "INCOME_LIMIT", 3):
            report = source.read_window(reader, START, END)
        self.assertEqual(report["usdt_transfer"], "5")
        self.assertEqual(len(report["rows"]), 4)
        self.assertEqual(reader.calls, [(source.INCOME, dict(startTime=start, endTime=end, limit=3))
                         for start, end in ((LEFT, right-1), (LEFT, middle-1), (middle, right-1))])

    def test_duplicate_identity_with_different_amount_fails(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_CONFLICT"):
            source.read_window(Reader([[income("COMMISSION", 1, "-0.5"),
                                        income("COMMISSION", 1, "-0.6")]]), START, END)

    def test_exact_right_edge_fails_instead_of_counting_on_both_days(self):
        with self.assertRaisesRegex(ValueError, "INCOME_ROW"):
            row = income("FUNDING_FEE", 11, "1", time=LEFT+86_400_000)
            source.read_window(Reader([[row]]), START, END)

    def test_saturated_response_cannot_be_reported_as_complete_at_bound(self):
        with patch.multiple(source, INCOME_LIMIT=1, MAX_WINDOW_REQUESTS=1):
            with self.assertRaisesRegex(ValueError, "WINDOW_AT_CAPACITY"):
                source.read_window(Reader([[income("COMMISSION", 1, "-0.1")]]), START, END)
        with patch.object(source, "INCOME_LIMIT", 1):
            with self.assertRaisesRegex(ValueError, "WINDOW_AT_CAPACITY"):
                source.read_window(Reader([[income("COMMISSION", 1, "-0.1")]]),
                                   START, "2026-11-17T22:00:00.001Z")

    def test_zero_account_sample_is_a_valid_observation(self):
        reader = Reader([dict(totalMarginBalance="0", totalWalletBalance="0", totalUnrealizedProfit="0")])
        reader.sources = [{"received_at": END}]
        self.assertEqual(source._account_sample(reader),
                         dict(status="READ", at=END, equity="0", wallet="0", unrealized="0"))

    def test_wall_time_pin_uses_public_time_and_refuses_a_malformed_reply(self):
        from subprocess import CompletedProcess, TimeoutExpired
        raw = json.dumps({"serverTime": LEFT}).encode()
        with patch.object(source.subprocess, "run", return_value=CompletedProcess([], 0, raw)) as command:
            result = source._venue_clock_pin()
            self.assertEqual(result["response"], raw.decode())
            self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(command.call_args.args[0][-1], source.VENUE_TIME)
            self.assertEqual(command.call_args.kwargs["timeout"], 2)
        for bad in (b'{"serverTime":true}', b'{"serverTime":1.5}', b"x" * 257):
            with patch.object(source.subprocess, "run", return_value=CompletedProcess([], 0, bad)):
                self.assertIsNone(source._venue_clock_pin())
        with patch.object(source.subprocess, "run", side_effect=TimeoutExpired([], 2)):
            self.assertIsNone(source._venue_clock_pin())

    def test_unknown_equity_scope_preserves_verified_income(self):
        selected = "a" * 64
        scope = dict(package_sha256=selected, credentials_file="unused", credentials_identity="unused",
                     run_id="live-example", account_id="configured-label")
        binding = {"_binding": lambda _: (Path("."), scope, "same-selection")}
        reader = Reader([[income("TRANSFER", 1, "15")], {"multiAssetsMargin": True}])
        reader.sources = []
        with (patch("runpy.run_path", return_value=binding),
              patch.object(source.sys, "path", list(source.sys.path)),
              patch("executor.live_venue_v1.BinanceReads", return_value=reader)):
            result = source.collect(START, END, selected)
        self.assertEqual(result["status"], "READ")
        self.assertEqual(result["cashflow"]["usdt_transfer"], "15")
        self.assertEqual(result["sample"], {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_USDT_SCOPE_UNPROVEN"})
        self.assertEqual(len(reader.calls), 2)


class AccountEquityTests(unittest.TestCase):
    def test_optional_stdin_does_not_misreport_bad_input_or_changed_binding(self):
        from io import BytesIO
        cases = ((b"{", "Expecting"), (b"{}", "ACCOUNT_REPORT_COMPARISON_INPUT"),
                 (b"x" * (source.MAX_COMPARISON_INPUT + 1), "ACCOUNT_REPORT_COMPARISON_INPUT_BOUND"))
        for raw, expected in cases:
            with patch.object(source.sys, "stdin", SimpleNamespace(buffer=BytesIO(raw))):
                with self.assertRaisesRegex(ValueError, expected):
                    source._compare_input()
        record = {"selected_package_sha256": "a" * 64, "binding_sha256": "b" * 64}
        valid = json.dumps({"anchor": {}, "readout": record}).encode()
        with (patch.object(source.sys, "stdin", SimpleNamespace(buffer=BytesIO(valid))),
              patch.object(source, "_reader_for", return_value=(None, {}, None, "changed"))):
            with self.assertRaisesRegex(ValueError, "ACCOUNT_REPORT_SELECTED_CHANGED"):
                source._compare_input()

    def test_same_bound_account_intersects_income_with_sample_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "14_ledgers/research_live_consumer_v1/consumer.sqlite3"
            db.parent.mkdir(parents=True)
            selected = "b" * 64
            scope = {"environment": "LIVE", "exchange": "binance", "account_id": "paper-fixture",
                     "credentials_file": "/unused", "credentials_identity": {"ino": 2}}
            old = dict(scope, package_sha256=selected, run_id="old")
            record = dict(mode="LIVE", run_id="old", package_sha256=selected, account_gate_scope=old)
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE runs(digest TEXT PRIMARY KEY, record TEXT)")
                conn.execute("INSERT INTO runs VALUES (?, ?)", (selected, json.dumps(record)))
            opening_at = "2026-11-17T22:00:13.508822Z"
            closing_at = "2026-11-18T22:00:18.403665Z"
            end = LEFT + 86_400_000
            pin = lambda endpoint, stamp: dict(endpoint=endpoint, received_at=stamp)
            opening_clock = dict(before=clock(LEFT+13_450, "2026-11-17T22:00:13.485Z"),
                                 after=clock(LEFT+13_560, "2026-11-17T22:00:13.600Z"))
            closing_clock = dict(before=clock(end+18_250, "2026-11-18T22:00:18.260Z"),
                                 after=clock(end+18_450, "2026-11-18T22:00:18.480Z"))
            anchor = {"sample": dict(status="READ", equity="100", at=opening_at, venue_clock=opening_clock),
                      "run_id": "old",
                      "selected_package_sha256": selected,
                      "account_scope_label_sha256": hashlib.sha256(b"paper-fixture").hexdigest(),
                      "seal": {"report_id": "original", "revision": 1},
                      "source_pins": [pin(source.ASSET_MODE, "2026-11-17T22:00:13.400Z"),
                                      pin(source.ACCOUNT, opening_at)]}
            sample = dict(status="READ", equity="110.0734", at=closing_at, venue_clock=closing_clock)
            day = source.read_window(Reader([[income("TRANSFER", 1, "30", time=LEFT+9),
                                              income("TRANSFER", 2, "10", time=LEFT+20_000)]]), START, END)
            current_pins = [pin(source.ASSET_MODE, "2026-11-18T22:00:18.200Z"), pin(source.ACCOUNT, closing_at)]
            def calculate(page, *, current=None, cashflow=day, prior=anchor, sample_value=sample, pins=current_pins):
                read = Reader([page])
                with patch.object(source, "ROOT", root):
                    result = source.compare_equity(read, prior, current or scope,
                                                   dict(sample=sample_value, cashflow=cashflow, source_pins=pins))
                return result, read.calls

            known, calls = calculate([income("TRANSFER", 3, "1", time=end+1)])
            self.assertEqual(known["status"], "READ")
            self.assertEqual(known["equity_change_excluding_transfer_usdt"], "-0.9266")
            self.assertEqual(known["usdt_transfer"], "11")
            self.assertEqual(known["start"], opening_at)
            self.assertEqual(known["end"], closing_at)
            self.assertEqual(day["usdt_transfer"], "40")
            self.assertEqual(known["opening_venue_bounds_ms"], [LEFT+12_450, LEFT+14_560])
            self.assertEqual(known["closing_venue_bounds_ms"], [end+17_250, end+19_450])
            self.assertEqual(calls, [(source.INCOME, dict(startTime=end-1_000, endTime=end+19_450,
                                                        limit=source.INCOME_LIMIT))])

            # With a venue clock 50ms ahead, this transfer can already be in
            # opening equity. A 13.508822 local receipt is no proof otherwise.
            conflicted = source.read_window(Reader([[income("TRANSFER", 4, "5", time=LEFT+13_520)]]), START, END)
            edge, _ = calculate([], cashflow=conflicted)
            self.assertEqual(edge["reason"], "ACCOUNT_REPORT_TRANSFER_AT_SAMPLE_EDGE")
            self.assertEqual(conflicted["usdt_transfer"], "5")
            for at in (LEFT+12_450, LEFT+13_400, LEFT+13_600, LEFT+14_560):
                shifted = source.read_window(Reader([[income("TRANSFER", 4, "5", time=at)]]), START, END)
                with self.subTest(opening_edge_ms=at):
                    self.assertEqual(calculate([], cashflow=shifted)[0]["reason"],
                                     "ACCOUNT_REPORT_TRANSFER_AT_SAMPLE_EDGE")
            early = source.read_window(Reader([[income("TRANSFER", 4, "5", time=LEFT+12_449)]]), START, END)
            self.assertEqual(calculate([], cashflow=early)[0]["usdt_transfer"], "0")
            for at in (end+17_250, end+19_450):
                with self.subTest(closing_edge_ms=at):
                    self.assertEqual(calculate([income("TRANSFER", 4, "5", time=at)])[0]["reason"],
                                     "ACCOUNT_REPORT_TRANSFER_AT_SAMPLE_EDGE")
            self.assertEqual(calculate([income("TRANSFER", 4, "5", time=end+19_451)])[0]["reason"],
                             "ACCOUNT_REPORT_INCOME_ROW")
            overlap = income("TRANSFER", 5, "1", time=end-500)
            self.assertEqual(calculate([overlap])[0]["reason"], "ACCOUNT_REPORT_INCOME_OVERLAP_CHANGED")
            recorded = source.read_window(Reader([[overlap]]), START, END)
            preserved, _ = calculate([overlap], cashflow=recorded)
            self.assertEqual(preserved["usdt_transfer"], "1")
            self.assertEqual(len(preserved["income_tail"]["rows"]), 1)

            class FixtureClock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return datetime.fromisoformat("2026-11-18T22:00:18.680+00:00")
            with patch.object(source, "datetime", FixtureClock), patch.object(source.time, "sleep") as sleeper:
                self.assertEqual(calculate([])[0]["status"], "READ")
            sleeper.assert_called_once_with(0.8)

            no_tail_clock = dict(before=clock(end-1_500, closing_clock["before"]["received_at"]),
                                 after=clock(end-1_400, closing_clock["after"]["received_at"]))
            no_tail, reads = calculate([], sample_value=dict(sample, venue_clock=no_tail_clock))
            self.assertEqual(no_tail, dict(status="UNKNOWN", reason="ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN"))
            self.assertEqual(reads, [])
            delayed_clock = dict(before=clock(end+17_200, closing_clock["before"]["received_at"]),
                                 after=clock(end+17_480, closing_clock["after"]["received_at"]))
            boundary, reads = calculate([], sample_value=dict(sample, venue_clock=delayed_clock))
            self.assertEqual(boundary["status"], "READ")
            self.assertEqual(len(reads), 1)
            delayed_clock["after"] = clock(end+17_479, closing_clock["after"]["received_at"])
            boundary, reads = calculate([], sample_value=dict(sample, venue_clock=delayed_clock))
            self.assertEqual(boundary, dict(status="UNKNOWN", reason="ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN"))
            self.assertEqual(reads, [])
            bad_order = dict(opening_clock, after=clock(LEFT+13_400, opening_clock["after"]["received_at"]))
            self.assertEqual(calculate([], prior=dict(anchor, sample=dict(anchor["sample"], venue_clock=bad_order)))[0]["reason"],
                             "ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
            early_reply = dict(closing_clock, after=dict(closing_clock["after"],
                                                       received_at="2026-11-18T22:00:18.000Z"))
            self.assertEqual(calculate([], sample_value=dict(sample, venue_clock=early_reply))[0]["reason"],
                             "ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
            self.assertEqual(calculate([], pins=[])[0]["reason"], "ACCOUNT_REPORT_SAMPLE_SCOPE_UNPROVEN")
            legacy, legacy_reads = calculate([], prior=dict(anchor, sample=dict(status="READ", at=opening_at,
                                                                                  equity="100")))
            self.assertEqual(legacy["reason"], "ACCOUNT_REPORT_SAMPLE_CLOCK_UNPROVEN")
            self.assertEqual(legacy_reads, [])
            bad_clock = dict(opening_clock, before=dict(opening_clock["before"], sha256="0" * 64))
            bad_anchor = dict(anchor, sample=dict(anchor["sample"], venue_clock=bad_clock))
            self.assertEqual(calculate([], prior=bad_anchor)[0]["reason"], "ACCOUNT_REPORT_VENUE_CLOCK_PIN")

            for row, reason in (
                (income("TRANSFER", 3, "1", time=end+18_300), "ACCOUNT_REPORT_TRANSFER_AT_SAMPLE_EDGE"),
                (income("OTHER_FLOW", 3, "1", time=end+1), "ACCOUNT_REPORT_SAMPLE_FLOW_UNCLASSIFIED"),
                (income("TRANSFER", 2, "10", time=end+2), "ACCOUNT_REPORT_INCOME_DUPLICATE_CONFLICT"),
            ):
                with self.subTest(reason=reason):
                    self.assertEqual(calculate([row])[0], dict(status="UNKNOWN", reason=reason))
            changed, reads = calculate([], current=dict(scope, credentials_identity={"ino": 3}))
            self.assertEqual(changed, dict(status="UNKNOWN", reason="ACCOUNT_REPORT_ACCOUNT_BINDING_CHANGED"))
            self.assertEqual(reads, [])


class AccountReportCompositionTest(unittest.TestCase):
    def test_current_capture_uses_old_report_and_same_window_only(self):
        from hashlib import sha256
        from subprocess import CompletedProcess, TimeoutExpired

        selected = "a" * 64
        window = {"start": START, "end": END}
        original = br"""def collect_research_operating_v1(root, **kwargs):
    return {'current_mini_hub_v1': {}, 'window': window, 'observed_at': kwargs['observed_at']}
def _owner_scale_markdown(report, current, view, test_draft):
    return report.get('message', 'header\nold report\n')
"""
        source_bytes = assembly.ACCOUNT_SOURCE.read_bytes()
        compiled = assembly.compose_account_readout(original, assembly.ACCOUNT_READOUT.read_bytes(), source_bytes)
        self.assertTrue(compiled.startswith(original))
        ns = {
            "Path": Path, "re": re, "hashlib": __import__("hashlib"), "window": window,
            "_ri_time": source._stamp, "_ri_json": lambda data, **_: json.loads(data),
            "_ri_dump": lambda obj: json.dumps(obj, sort_keys=True).encode(),
            "_current_document": lambda path, bound: ({"selected_package_sha256": selected}, {}),
        }
        ns["digest"] = lambda value: sha256(ns["_ri_dump"](value)).hexdigest()
        exec(compile(compiled, "actual-composer-fixture", "exec"), ns)
        observed = source._stamp(END) + timedelta(seconds=8)
        payload = {"schema": "qf.report-account-source.v1", "status": "READ",
                   "selected_package_sha256": selected,
                   "sample": {"status": "READ", "at": observed.isoformat(), "equity": "10"},
                   "cashflow": {"start": START, "end_exclusive": END,
                                "usdt_realized_trade_cashflow": "-0.30", "usdt_transfer": "1",
                                "non_usdt_trade_groups": 1},
                   "sample_comparison": {"status": "UNKNOWN", "reason": "ACCOUNT_REPORT_MISSING_SAMPLE_PAIR"}}
        with patch("subprocess.run", return_value=CompletedProcess([], 0, json.dumps(payload).encode())) as command:
            view = ns["collect_research_operating_v1"](source.ROOT, observed_at=observed.isoformat())
            current = view["current_mini_hub_v1"]
            self.assertEqual(current["owner_account_v1"], payload)
            self.assertEqual(command.call_args.args[0][-3:], [START, END, selected])
            body = {k: v for k, v in view.items() if k != "projection_sha256"}
            self.assertEqual(view["projection_sha256"], sha256(ns["_ri_dump"](body)).hexdigest())
            report = ns["_owner_scale_markdown"]({}, current, view, False)
            self.assertIn("手续费及资金费小计 -0.30", report)
            self.assertIn("USDT划转小计 1", report)
            self.assertIn("另有非USDT交易入账，完整净额待折算", report)
            current["owner_account_v1"] = dict(payload, sample_comparison={
                "status": "READ", "start": START, "end": observed.isoformat(),
                "equity_change_excluding_transfer_usdt": "-0.22",
            })
            measured = ns["_owner_scale_markdown"]({}, current, view, False)
            self.assertIn("两次采样扣除划转后权益变动 -0.22 USDT（含盯市）", measured)
            legacy = assembly.compose_account_readout(compiled, assembly.ACCOUNT_READOUT.read_bytes(),
                                                     source_bytes, replace_existing=True)
            self.assertEqual(legacy, compiled)
            capture = dict(payload["sample"], venue_clock={"before": {"response": "sample-before"},
                                                         "after": {"response": "sample-after"}})
            previous_account = dict(payload, sample=capture, run_id="old-bound-run", account_scope_label_sha256="b" * 64,
                                    source_pins=[dict(endpoint=source.ACCOUNT, received_at=observed.isoformat())])
            previous = {"current_mini_hub_v1": {"owner_account_v1": previous_account},
                        "window": window}
            previous["projection_sha256"] = ns["digest"](previous)
            sealed = {"report_id": "prior", "revision": 1, "research_operating_v1": previous,
                      "window": dict(start=source._stamp(START).isoformat(), end=source._stamp(END).isoformat())}
            pointer = {"json": {"sha256": "c" * 64}}
            reader = SimpleNamespace(directory=lambda root, _: root,
                                     read_ready=lambda *_: (sealed, b"bound", pointer))
            with patch.dict(sys.modules, {"operating_report": reader}):
                anchor = ns["_previous_account_anchor"](source.ROOT, END)
                self.assertEqual(anchor["seal"]["report_sha256"], "c" * 64)
                self.assertEqual(anchor["run_id"], "old-bound-run")
                self.assertEqual(anchor["sample"]["venue_clock"], capture["venue_clock"])
                previous["projection_sha256"] = "tampered"
                self.assertIsNone(ns["_previous_account_anchor"](source.ROOT, END))
            current["owner_account_v1"] = dict(payload, sample={"status": "UNKNOWN", "reason": "TimeoutError"})
            partial = ns["_owner_scale_markdown"]({}, current, view, False)
            self.assertIn("权益缺源 TimeoutError", partial)
            self.assertIn("手续费及资金费小计 -0.30", partial)
            current["owner_account_v1"] = payload
            self.assertIn("old report\n", report)
            self.assertEqual(ns["_owner_scale_markdown"]({}, {}, view, False), "header\nold report\n")
            for size, shows_reference in ((3978, True), (4000, False)):
                old_body = "header\n" + "x" * (size - 8) + "\n"
                guarded = ns["_owner_scale_markdown"]({"message": old_body}, current, view, False)
                self.assertLessEqual(len(guarded), 4000)
                self.assertEqual("G1账户明细" in guarded, shows_reference)
                if not shows_reference:
                    self.assertEqual(guarded, old_body)
            missed = ns["_account_window_readout"](source.ROOT, window, observed + timedelta(minutes=5))
            self.assertEqual(missed["reason"], "ACCOUNT_SAMPLE_MISSED_NATURAL_WINDOW")
            new = ns["collect_research_operating_v1"](
                source.ROOT, observed_at=(observed + timedelta(days=1)).isoformat())
            command.assert_called_once()
        unknown = new["current_mini_hub_v1"]["owner_account_v1"]
        carry = ns["preserve_sealed_account_readout"]
        current = new["current_mini_hub_v1"]
        marks = {"current_mini_hub_v1": {"sha256": ns["digest"](current)}}
        snapshot = {"research_operating_v1": new, "current_state": {"current_mini_hub_v1": current},
                    "source_watermarks": marks, "source_identity": ns["digest"](marks)}
        previous = {"research_operating_v1": view, "report_id": "prior", "revision": 1,
                    "source_identity": "a" * 64}
        carry(snapshot, dict(previous, research_operating_v1=dict(view, projection_sha256="invalid")))
        self.assertEqual(new["current_mini_hub_v1"]["owner_account_v1"], unknown)
        other = dict(new, window=dict(window, start="2026-11-17T21:00:00Z"))
        carry(dict(snapshot, research_operating_v1=other), previous)
        self.assertEqual(other["current_mini_hub_v1"]["owner_account_v1"], unknown)
        carry(snapshot, previous)
        self.assertEqual(new["current_mini_hub_v1"]["owner_account_v1"], payload)
        self.assertEqual(current["owner_account_v1"], unknown)
        self.assertEqual(ns["digest"](current), marks["current_mini_hub_v1"]["sha256"])
        self.assertEqual(marks["sealed_account_readout"]["account_sha256"], ns["digest"](payload))
        self.assertEqual(ns["digest"](marks), snapshot["source_identity"])
        body = {k: v for k, v in new.items() if k != "projection_sha256"}
        self.assertEqual(new["projection_sha256"], sha256(ns["_ri_dump"](body)).hexdigest())
        # Even an explicit same-window revision can see a timeout right after seal.
        current = {"owner_account_v1": {"status": "UNKNOWN", "reason": "ACCOUNT_SOURCE_TIMEOUT"}}
        new["current_mini_hub_v1"] = current
        carry(snapshot, previous)
        self.assertEqual(new["current_mini_hub_v1"]["owner_account_v1"], payload)
        self.assertEqual(current["owner_account_v1"]["reason"], "ACCOUNT_SOURCE_TIMEOUT")

        # A timed-out optional comparison leaves the existing verified fields.
        base_sample = dict(payload["sample"], venue_clock={"before": "fixture", "after": "fixture"})
        base = dict(payload, sample=base_sample)
        opening = {"sample": {"venue_clock": {"before": "previous", "after": "previous"}}}
        reply = CompletedProcess([], 0, json.dumps(base).encode())
        with (patch.dict(ns, {"_previous_account_anchor": lambda *args: opening}),
              patch("subprocess.run", side_effect=[reply, TimeoutExpired([], 5)]) as command):
            observed_base = ns["_account_window_readout"](source.ROOT, window, observed)
        self.assertEqual(observed_base["status"], "READ")
        self.assertEqual(observed_base["sample"], base_sample)
        self.assertEqual(observed_base["cashflow"], payload["cashflow"])
        self.assertEqual(observed_base["sample_comparison"]["reason"], "ACCOUNT_REPORT_SAMPLE_COMPARISON_TIMEOUT")
        optional = command.call_args_list[1]
        self.assertEqual(optional.args[0][1:], ["-I", "-B", "-c", ns["_account_report_source"], "--compare-samples"])
        self.assertEqual(json.loads(optional.kwargs["input"])["anchor"], opening)
        with patch.dict(ns, {"_previous_account_anchor": lambda *args: {"sample": None}}):
            with patch("subprocess.run", return_value=reply):
                invalid = ns["_account_window_readout"](source.ROOT, window, observed)
        self.assertEqual(invalid["sample"], base_sample)
        self.assertEqual(invalid["cashflow"], payload["cashflow"])
        self.assertEqual(invalid["sample_comparison"]["status"], "UNKNOWN")
        with (patch.dict(ns, {"_previous_account_anchor": lambda *args: (_ for _ in ()).throw(RuntimeError())}),
              patch("subprocess.run", return_value=reply)):
            optional_bug = ns["_account_window_readout"](source.ROOT, window, observed)
        self.assertEqual(optional_bug["cashflow"], payload["cashflow"])
        self.assertEqual(optional_bug["sample_comparison"]["reason"], "RuntimeError")
        oversized = dict(base, sample_comparison={"status": "READ", "padding": "x" * 1_999_900})
        target = {"current_mini_hub_v1": {}}
        ns["_attach_account_readout"](target, oversized)
        compact = target["current_mini_hub_v1"]["owner_account_v1"]
        self.assertEqual(compact["cashflow"], base["cashflow"])
        self.assertEqual(compact["sample_comparison"]["reason"], "ACCOUNT_REPORT_COMPARISON_VIEW_BOUND")

        # A valid sealed result fits by itself, but a revision with more
        # unrelated data may only fit after dropping its optional comparison.
        prior_account = dict(base, sample_comparison={"status": "READ", "padding": "x" * 400_000})
        prior_view = dict(view, current_mini_hub_v1={"owner_account_v1": prior_account})
        prior_view.pop("projection_sha256", None)
        prior_view["projection_sha256"] = ns["digest"](prior_view)
        new["current_mini_hub_v1"]["other"] = "x" * 1_650_000
        carry(snapshot, dict(previous, research_operating_v1=prior_view))
        carried = new["current_mini_hub_v1"]["owner_account_v1"]
        self.assertEqual(carried["cashflow"], base["cashflow"])
        self.assertEqual(carried["sample_comparison"]["reason"], "ACCOUNT_REPORT_COMPARISON_VIEW_BOUND")
        self.assertEqual(marks["sealed_account_readout"]["account_sha256"], ns["digest"](prior_account))
        self.assertEqual(marks["sealed_account_readout"]["carried_account_sha256"], ns["digest"](carried))


if __name__ == "__main__":
    unittest.main()
