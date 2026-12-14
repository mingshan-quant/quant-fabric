import ast
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools import wallet_evidence_shadow as shadow

ACCOUNT, PACKAGE, FUT = "c" * 64, "a" * 64, "USDⓈ-M Futures"
MID = 1797033600000  # 2026-12-12T00:00:00Z
T0, T1, DAY = MID - 3_600_000, MID + 3_600_000, 86_400_000


def receipt(at, rows, run="fixture-run"):
    body = json.dumps(rows).encode()
    source = {"endpoint": shadow.WALLET_BALANCE, "received_at": at, "bytes": len(body),
              "sha256": sha256(body).hexdigest(), "body_base64": b64encode(body).decode()}
    return (json.dumps({"schema": "qf.account-wallet-asset-detail.v1", "status": "OBSERVED", "run_id": run,
                        "selected_package_sha256": PACKAGE, "sources": [source]}, sort_keys=True) + "\n").encode()


def leg(wallet, kind, ident, amount, time, asset="USDT"):
    return {"wallet": wallet, "kind": kind, "id": ident, "asset": asset, "amount": amount, "time": time}


def job():
    def snap(at, spot, fut):
        return {"observed_ms": at, "wallets": {name: {"balance": value, "assets": [{"asset": "USDT", "value": value}]}
                                               for name, value in (("Spot", spot), (FUT, fut))}}
    span = {"from_ms": T0 - 1000, "to_ms": T1 + 1000}
    spot = [leg("Spot", "INTERNAL", "t1", "-200", MID - 300),  # one page across 00:00 UTC
            leg("Spot", "EXTERNAL", "d1", "100", MID + 600_000)]
    income = [leg(FUT, "INTERNAL", "t1", "200", MID + 200), leg(FUT, "FEE", "f1", "-1.5", MID + 900_000),
              leg(FUT, "PNL", "p1", "10", MID + 1_000_000)]
    return {"start": snap(T0, "500", "1000"), "end": snap(T1, "400", "1208.5"),
            "required": ["spot", "income", "withdrawals"],
            "streams": [dict(span, name="spot", pages=[{"page": 1, "total": 2, "rows": spot}]),
                        dict(span, name="income", pages=[{"page": 1, "rows": income}, {"page": 2, "rows": []}]),
                        dict(span, name="withdrawals", pages=[{"page": 1, "total": 0}])]}  # total 0, no rows key


class WalletEvidenceShadowTest(TestCase):
    def test_points_are_exclusive_append_only_and_replay_free(self):
        rows = [{"walletName": FUT, "balance": "73", "activate": True}]
        first = receipt("2026-12-11T23:00:00Z", rows)
        with TemporaryDirectory() as root:
            sealed = shadow.seal(root, ACCOUNT, first)
            self.assertEqual((sealed["status"], sealed["new_entries"], sealed["observed_ms"]), ("SEALED", 1, T0))
            self.assertEqual(shadow.seal(root, ACCOUNT, first)["new_entries"], 0)
            self.assertEqual(shadow.seal(root, ACCOUNT, receipt("2026-12-12T23:00:00Z", rows))["status"], "SEALED")
            path = Path(root, ACCOUNT, PACKAGE, f"{T0:015d}.json")
            with self.assertRaisesRegex(shadow.EvidenceError, "W27_SAME_POINT_DIFFERENT_CONTENT"):
                shadow.seal(root, ACCOUNT, receipt("2026-12-11T23:00:00Z", rows, run="other-run"))
            self.assertEqual(path.read_bytes(), first)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(shadow.seal(root, "d" * 64, first)["status"], "SEALED")
            tampered = json.loads(first)
            tampered["sources"][0]["sha256"] = "0" * 64
            for account, raw, reason in ((ACCOUNT, json.dumps(tampered).encode(), "W27_SOURCE_PIN"),
                                         ("../x", first, "W27_KEY")):
                with self.assertRaisesRegex(shadow.EvidenceError, reason):
                    shadow.seal(root, account, raw)
            self.assertEqual(sorted(p.name for p in Path(root, ACCOUNT, PACKAGE).iterdir()),
                             [f"{T0:015d}.json", f"{T0 + DAY:015d}.json"])

    def test_existing_receipt_shape_never_yields_net_or_ai(self):
        rows = [{"walletName": FUT, "balance": "73", "activate": True},
                {"walletName": "Spot", "balance": "0", "activate": True,
                 "assetBalances": [{"asset": "USDT", "free": "6.238383"}]}]  # row 0 vs asset detail
        start, end = (shadow.snapshot(receipt(at, rows)) for at in ("2026-12-11T23:00:00Z", "2026-12-12T01:00:00Z"))
        self.assertEqual((start["observed_ms"], end["observed_ms"]), (T0, T1))
        self.assertEqual(start["wallets"]["Spot"], {"balance": "0", "assets": None})
        base = job()
        result = shadow.reconcile(start, end, base["streams"], base["required"])
        self.assertEqual(result["reasons"], ["W27_PER_ASSET_VALUATION_UNPROVEN"])
        self.assertEqual((result["status"], result["net_usdt"], result["attribution"]), ("UNKNOWN",) * 3)

    def test_declared_window_offsets_internal_across_days_without_fee_rededuction(self):
        base = job()
        result = shadow.reconcile(**base)
        self.assertEqual((result["status"], result["reasons"], result["net_usdt"]), ("READ", [], "8.5"))
        self.assertEqual(result["attribution"], "UNKNOWN")
        self.assertEqual(result["internal_by_day"],
                         {"2026-12-11|Spot|USDT": "-200", f"2026-12-12|{FUT}|USDT": "200"})
        self.assertEqual(result["split_not_deducted"], {"FEE|USDT": "-1.5", "PNL|USDT": "10"})
        replay = deepcopy(base)
        replay["streams"] += deepcopy(base["streams"])
        self.assertEqual(shadow.reconcile(**replay), result)
        no_fee = deepcopy(base)
        no_fee["streams"][1]["pages"][0]["rows"].pop(1)
        self.assertEqual(shadow.reconcile(**no_fee)["net_usdt"], "8.5")

    def test_every_gap_stays_unknown(self):
        def duplicate(j):  # total 2 met only by a repeated row; the external leg is gone
            rows = j["streams"][0]["pages"][0]["rows"]
            rows[1] = deepcopy(rows[0])

        def conflict(j):
            copy = deepcopy(j["streams"][0])
            copy["pages"][0]["rows"][1]["amount"] = "99"
            j["streams"].append(copy)

        def same_name(j):  # both copies declare total 2 over one span, yet three distinct legs
            copy = deepcopy(j["streams"][0])
            copy["pages"][0]["rows"][1]["id"] = "d2"
            j["streams"].append(copy)
        cases = [
            ("W27_PAGE_MISSING", lambda j: j["streams"][0]["pages"][0].update(page=2)),
            ("W27_PAGE_TOTAL_MISMATCH", lambda j: j["streams"][0]["pages"][0].update(total=3)),
            ("W27_PAGE_ROWS_MISSING", lambda j: j["streams"][0]["pages"][0].pop("rows")),
            ("W27_PAGE_TAIL_NOT_EMPTY", lambda j: j["streams"][1]["pages"].pop()),
            ("W27_TIME_GAP", lambda j: j["streams"][1].update(to_ms=T1 + 1000 - 354)),
            ("W27_STREAM_MISSING", lambda j: j["required"].append("pay")),
            ("W27_RECORD_CONFLICT", conflict),
            ("W27_INTERNAL_UNPAIRED", lambda j: j["streams"][1]["pages"][0]["rows"].pop(0)),
            ("W27_EXTERNAL_VALUE_MISSING", lambda j: j["streams"][0]["pages"][0]["rows"][1].update(asset="BTC")),
            ("W27_GUARD_BAND", lambda j: j["streams"][0]["pages"][0]["rows"][1].update(time=T1 - 500)),
            ("W27_PER_ASSET_VALUATION_UNPROVEN", lambda j: j["start"]["wallets"]["Spot"].update(assets=None)),
            ("W27_WALLET_SET_CHANGED", lambda j: j["end"]["wallets"].update(Earn={"balance": "0", "assets": []})),
            ("W27_PAGE_TOTAL_MISMATCH", duplicate),
            ("W27_ROW_DUPLICATE", lambda j: j["streams"][1]["pages"][0]["rows"].append(
                deepcopy(j["streams"][1]["pages"][0]["rows"][1]))),
            ("W27_EXTERNAL_VALUE_CONFLICT", lambda j: j["streams"][0]["pages"][0]["rows"][1].update(value="-100")),
            ("W27_PER_ASSET_VALUATION_UNPROVEN",
             lambda j: [a.pop("asset") for w in j["end"]["wallets"].values() for a in w["assets"]]),
            ("W27_PAGE_MISSING", lambda j: j["streams"][0]["pages"][0].update(page=True)),
            ("W27_LEG_WALLET_UNTRACKED", lambda j: j["streams"][0]["pages"][0]["rows"][1].update(wallet="Earn")),
            ("W27_PAGE_TOTAL_INVALID", lambda j: j["streams"][0]["pages"][0].update(total=[2])),
            ("W27_STREAM_CONFLICT", same_name),
            ("W27_STREAM_CONFLICT",
             lambda j: j["streams"].append(dict(deepcopy(j["streams"][0]), pages=[{"page": 1, "total": 0}]))),
            ("W27_EXTERNAL_VALUE_UNPROVEN",
             lambda j: j["streams"][0]["pages"][0]["rows"][1].update(asset="BTC", value="0.01")),
        ]
        for reason, mutate in cases:
            with self.subTest(reason):
                case = job()
                mutate(case)
                result = shadow.reconcile(**case)
                self.assertIn(reason, result["reasons"])
                self.assertEqual((result["status"], result["net_usdt"], result["attribution"]), ("UNKNOWN",) * 3)
                if reason == "W27_TIME_GAP":
                    self.assertEqual(result["gaps"], [["income", T1 + 647, T1 + 1000]])  # 354 ms, closed

    def test_one_shot_inputs_scope_span_replay_order_and_split_wallet(self):
        base = shadow.reconcile(**job())
        self.assertEqual((base["status"], base["net_usdt"], base["declared_streams"]),
                         ("READ", "8.5", ["income", "spot", "withdrawals"]))
        for wrap in (tuple, lambda s: s + deepcopy(s)[::-1]):  # reusable or exactly replayed in any order
            case = job()
            case["streams"] = wrap(case["streams"])
            self.assertEqual(shadow.reconcile(**case), base)
        rejects = [lambda j: j.update(streams=iter(j["streams"])),
                   lambda j: j.update(streams=(q for q in j["streams"])),
                   lambda j: j.update(required=iter(j["required"])),
                   lambda j: j.update(required=iter([]), streams=[]),
                   lambda j: j.update(required="spot"),
                   lambda j: j["required"].append(["pay"]),
                   lambda j: j["streams"].append("spot"),
                   lambda j: j["streams"][2].update(name=["withdrawals"])]
        for index, mutate in enumerate(rejects):
            with self.subTest(index), self.assertRaisesRegex(shadow.EvidenceError, "W27_STREAM_SCHEMA"):
                case = job()
                mutate(case)
                shadow.reconcile(**case)

        def page_true(first):
            def mutate(j):
                twin = deepcopy(j["streams"][0])
                twin["pages"][0]["page"] = True  # equal to 1 under ==, yet no page number
                j["streams"].append(twin)
                if first:
                    j["streams"].reverse()
            return mutate

        def undeclared(j):  # withdrawals is fed but not declared; its stray deposit may not move the net
            j["required"] = ["spot", "income"]
            j["streams"][2]["pages"][0] = {"page": 1, "total": 1,
                                           "rows": [dict(j["streams"][0]["pages"][0]["rows"][1], id="stray")]}
        cases = [
            (["W27_STREAM_MISSING"], lambda j: j.update(required=[], streams=[])),
            (["W27_ROW_OUTSIDE_COVERAGE"], lambda j: j["streams"][0]["pages"][0]["rows"][1].update(time=T1 + 1001)),
            (["W27_GUARD_BAND"], lambda j: j["streams"][0]["pages"][0]["rows"][1].update(time=T1 + 1000)),
            (["W27_PAGE_MISSING", "W27_STREAM_CONFLICT"], page_true(False)),
            (["W27_PAGE_MISSING", "W27_STREAM_CONFLICT"], page_true(True)),
            (["W27_LEG_WALLET_UNTRACKED"], lambda j: j["streams"][1]["pages"][0]["rows"][1].update(wallet="OTHER")),
            (["W27_STREAM_UNDECLARED"], undeclared),
        ]
        for index, (reasons, mutate) in enumerate(cases):
            with self.subTest(index):
                case = job()
                mutate(case)
                result = shadow.reconcile(**case)
                self.assertEqual(result["reasons"], reasons)
                self.assertEqual((result["status"], result["net_usdt"], result["attribution"]), ("UNKNOWN",) * 3)

    def test_guard_band_cannot_shrink(self):
        for guard in (0, 999, True, 1000.0):
            with self.subTest(guard), self.assertRaisesRegex(shadow.EvidenceError, "W27_GUARD"):
                shadow.reconcile(**job(), guard_ms=guard)

    def test_sidecar_imports_only_offline_standard_library(self):
        tree = ast.parse(Path(shadow.__file__).read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(names, {"base64", "datetime", "decimal", "hashlib", "json", "os", "re", "tempfile"})
