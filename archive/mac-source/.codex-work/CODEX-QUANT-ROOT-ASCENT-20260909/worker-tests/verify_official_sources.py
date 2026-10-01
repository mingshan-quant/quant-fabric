"""Optional online Builder cross-check against pinned primary Freqtrade source."""

import ast
import copy
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "worker-candidate"))
import qf_research_cashflow as cf


FILES = {
    "freqtrade/persistence/trade_model.py": "trade_model_sha256",
    "freqtrade/exchange/exchange.py": "exchange_sha256",
    "freqtrade/optimize/optimize_reports/optimize_reports.py": "optimize_reports_sha256",
    "freqtrade/data/btanalysis/bt_fileutils.py": "bt_fileutils_sha256",
}


class StripAnnotations(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        node.returns = None
        for arg in node.args.args + node.args.kwonlyargs:
            arg.annotation = None
        return self.generic_visit(node)


def verify():
    base = "https://raw.githubusercontent.com/freqtrade/freqtrade/" + cf.SOURCE_COMMIT + "/"
    verified, trees = [], {}
    for path, key in FILES.items():
        with urlopen(base + path, timeout=20) as response:
            raw = response.read(1024 * 1024 + 1)
        assert len(raw) <= 1024 * 1024, "official_source_size_bound"
        digest = hashlib.sha256(raw).hexdigest()
        assert digest == cf.SOURCES[key], "official_source_hash_mismatch"
        trees[path] = ast.parse(raw)
        verified.append({"path": path, "url": base + path, "sha256": digest})
    tree = trees["freqtrade/persistence/trade_model.py"]
    native_class = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LocalTrade")
    names = {"_calc_open_trade_value", "_calc_base_close", "calc_close_trade_value", "calculate_profit"}
    methods = [StripAnnotations().visit(copy.deepcopy(node)) for node in native_class.body
               if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(methods) == len(names)
    namespace = {
        "FtPrecise": lambda value: Decimal(str(value)),
        "TradingMode": SimpleNamespace(SPOT="spot", FUTURES="futures", MARGIN="margin"),
        "ProfitStruct": SimpleNamespace, "OperationalException": RuntimeError,
    }
    module = ast.Module(body=[ast.ClassDef(name="VerifiedNative", bases=[], keywords=[],
                                         body=methods, decorator_list=[])], type_ignores=[])
    # Only four hash-verified arithmetic methods, no upstream imports or startup.
    exec(compile(ast.fix_missing_locations(module), "<pinned-freqtrade-native-profit>", "exec"), namespace)
    from test_cashflow import exported, params, trade
    controls = []
    for short in (False, True):
        for funding in ("3", "-3"):
            exported_trade = trade(short, funding)
            native = namespace["VerifiedNative"]()
            for key in ("amount", "open_rate", "close_rate", "fee_open", "fee_close",
                        "leverage", "stake_amount", "funding_fees"):
                setattr(native, key, float(exported_trade[key]))
            native.is_short, native.trading_mode = short, "futures"
            native.realized_profit, native.max_stake_amount = 0.0, native.stake_amount
            native.open_trade_value = native._calc_open_trade_value(native.amount, native.open_rate)
            primary = native.calculate_profit(native.close_rate).profit_abs
            report = cf.build_cashflow_evidence(exported([exported_trade]), "Control", params())
            assert report["valid"], report["errors"]
            assert Decimal(str(primary)) == Decimal(report["totals"]["native_profit_abs"])
            assert Decimal(str(primary)) == Decimal(report["totals"]["reconstructed_net_profit"])
            controls.append({"is_short": short, "funding_fees": funding, "primary_profit_abs": str(primary),
                             "cashflow_profit_abs": report["totals"]["reconstructed_net_profit"]})
    columns_tree = trees["freqtrade/data/btanalysis/bt_fileutils.py"]
    columns = next(ast.literal_eval(node.value) for node in columns_tree.body
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "BT_DATA_COLUMNS"
                                                         for t in node.targets))
    assert all(key in columns for key in ("fee_open", "fee_close", "funding_fees", "orders", "amount"))
    assert all(key not in columns for key in ("contract_size", "trading_mode", "has_open_orders"))
    return {"status": "PASS", "builder_side": True, "independent_acceptance": False,
            "source_commit": cf.SOURCE_COMMIT, "sources": verified,
            "native_profit_controls": controls, "native_export_columns": columns}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True))
