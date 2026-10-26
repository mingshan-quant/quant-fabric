"""Offline fake runtime/SQLite controls only; never launches Docker/Freqtrade."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from types import SimpleNamespace
import copy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_freqtrade_consumer import HERE, mod as consumer_mod, NOW

sys.modules["executor.freqtrade_consumer"] = consumer_mod


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


boot = load("candidate_ft_bootstrap", HERE / "executor/freqtrade_bootstrap.py")
sup = load("candidate_ft_supervisor", HERE / "executor/freqtrade_supervisor.py")


class RevisionCommitStateTests(unittest.TestCase):
    def test_durable_state_wins_over_a_lost_commit_ack(self):
        import ast
        path = HERE / "tools/root_ops/research_executor/disabled_service_config_revision.Source.py"
        tree = ast.parse(path.read_bytes())
        function = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == "commit_state")
        namespace = {}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "commit-state-only", "exec"), namespace)
        c = sqlite3.connect(":memory:")
        try:
            c.execute("CREATE TABLE runs(digest TEXT,record BLOB,status TEXT,prepared_at TEXT)")
            c.execute("INSERT INTO runs VALUES(?,?,?,?)", ("p", b"old", "UNVERIFIED", "at")); c.commit()
            observe = lambda: namespace["commit_state"](c, b"old", b"new", "at", "p")
            self.assertEqual(observe(), "OLD")
            c.execute("UPDATE runs SET record=?", (b"new",)); c.commit()
            self.assertEqual(observe(), "NEW")
            c.execute("UPDATE runs SET record=?", (b"foreign",)); c.commit()
            self.assertEqual(observe(), "UNKNOWN")
            c.execute("UPDATE runs SET record=?,prepared_at=?", (b"new", "changed")); c.commit()
            self.assertEqual(observe(), "UNKNOWN")
            c.execute("DELETE FROM runs"); c.commit()
            self.assertEqual(observe(), "UNKNOWN")
        finally: c.close()


class LoadedSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.path = self.root / "strategies/strategy.py"
        self.path.parent.mkdir()
        self.path.write_text("class Fresh:\n    def populate_indicators(self, frame, metadata):\n        return frame\n")
        spec = importlib.util.spec_from_file_location("unregistered_strategy_fixture", self.path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.kind = module.Fresh
        self.kind.__file__ = str(self.path)
        self.binding = {"strategy_class": "Fresh", "strategy_sha256": boot.hashlib.sha256(self.path.read_bytes()).hexdigest()}

    def tearDown(self): self.tmp.cleanup()

    def test_real_dynamic_module_without_sys_modules_is_bound(self):
        self.assertNotIn(self.kind.__module__, sys.modules)
        with self.assertRaises(TypeError): boot.inspect.getfile(self.kind)
        self.assertEqual(boot.loaded_strategy_source(self.binding, self.kind(), input_root=self.root), self.path)

    def test_resolver_location_cannot_select_another_file(self):
        self.kind.__file__ = str(self.root / "other.py")
        with self.assertRaises(RuntimeError): boot.loaded_strategy_source(self.binding, self.kind(), input_root=self.root)

    def test_method_from_another_file_is_rejected(self):
        self.kind.populate_indicators = lambda *args: None
        with self.assertRaises(RuntimeError): boot.loaded_strategy_source(self.binding, self.kind(), input_root=self.root)

    def test_source_hash_and_class_name_remain_mandatory(self):
        for change in ({"strategy_sha256": "0"*64}, {"strategy_class": "Other"}):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                boot.loaded_strategy_source(dict(self.binding, **change), self.kind(), input_root=self.root)

    def test_source_symlink_is_rejected(self):
        outside = self.root / "outside.py"
        self.path.rename(outside); self.path.symlink_to(outside)
        with self.assertRaises(RuntimeError): boot.loaded_strategy_source(self.binding, self.kind(), input_root=self.root)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.path = Path(self.tmp.name).resolve()
        self.binding = {"package_sha256": "1" * 64, "run_id": "one", "expires_at": "2026-10-23T01:00:00Z",
                        "leverage_max": 3, "pairs": ["BNB/USDT:USDT"]}
        self.control = self.path / "control.json"
        self.good = {"package_sha256": "1" * 64, "run_id": "one", "observed_at": "2026-10-23T00:00:00Z",
                     "valid_until": "2026-10-23T00:00:15Z", "reconciliation": "PASS", "new_entries_allowed": True,
                     "equity": "500", "day_start_equity": "500", "peak_equity": "500"}
        self.control.write_text(json.dumps(self.good))
        self.guard = boot.EntryGuard(self.binding, self.control, self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fresh_control_allows_without_fabricating_live(self):
        self.assertEqual(self.guard.allow(now=NOW), (True, "PASS"))

    def test_expired_mismatched_or_failed_reconciliation_stops_new(self):
        for changes in ({"run_id": "another"}, {"reconciliation": "FAILED"},
                        {"new_entries_allowed": False}, {"valid_until": "2026-10-22T23:59:59Z"}):
            self.control.write_text(json.dumps({**self.good, **changes}))
            self.assertFalse(self.guard.allow(now=NOW)[0])

    def test_loss_limits_and_utc_expiry(self):
        for equity in ("475", "399"):
            self.control.write_text(json.dumps({**self.good, "equity": equity}))
            self.assertFalse(self.guard.allow(now=NOW)[0])
        self.control.write_text(json.dumps(self.good))
        self.binding["expires_at"] = "2026-10-22T23:59:59Z"
        self.assertFalse(self.guard.allow(now=NOW)[0])

    def test_fault_keeps_reducing_orders_possible(self):
        self.control.write_text(json.dumps({**self.good, "reconciliation": "FAILED"}))
        self.assertEqual(self.guard.validate_order({"reduceOnly": True}, now=NOW),
                         (False, "exit_context_required"))
        # Synthetic ORM fields: a proven reduction stays available under an entry fault.
        self.binding["strategy_class"] = "SyntheticGuardStrategy"
        pair = self.binding["pairs"][0]
        trade = SimpleNamespace(id=1, pair=pair, strategy=self.binding["strategy_class"],
            is_open=True, amount="0.02", leverage=3, entry_side="buy", exit_side="sell",
            orders=[SimpleNamespace(ft_trade_id=1, ft_pair=pair, ft_is_open=False,
                                    status="closed", ft_order_side="buy", filled="0.02")])
        exchange = object()
        token = self.guard.context.set({"kind": "EXIT", "trade": trade, "trade_id": 1,
                                        "pair": pair, "exchange": exchange})
        try:
            order = dict(pair=pair, side="sell", amount="0.02", rate="700", leverage=3,
                         reduceOnly=True, initial_order=False)
            self.assertEqual(self.guard.validate_order(order, now=NOW, exchange=exchange),
                             (True, "REDUCING_ORDER"))
        finally:
            self.guard.context.reset(token)
        self.assertFalse(self.guard.validate_order({"reduceOnly": False}, now=NOW)[0])

    def test_leverage_notional_and_nonfinite_final_gate(self):
        good = dict(pair="BNB/USDT:USDT", amount="0.02", rate="700", leverage="3", reduceOnly=False)
        self.assertTrue(self.guard.validate_order(good, now=NOW)[0])
        for change in ({"leverage": "4"}, {"amount": "1"}, {"rate": "NaN"}):
            self.assertFalse(self.guard.validate_order({**good, **change}, now=NOW)[0])

    def test_duplicate_signal_survives_guard_restart(self):
        args = ("BNB/USDT:USDT", "2026-10-22T23:59:00Z", "long")
        self.assertTrue(self.guard.reserve_signal(*args, now=NOW)[0])
        resumed = boot.EntryGuard(self.binding, self.control, self.path)
        self.assertEqual(resumed.reserve_signal(*args, now=NOW), (False, "signal_already_attempted"))

    def test_native_order_id_and_signal_binding(self):
        token = self.guard.context.set({"signal_at": "2026-10-22T23:59:00Z", "kind": "ENTRY"})
        self.guard.note_order({"pair": "BNB/USDT:USDT"}, {"id": "dry_run_buy_test"})
        self.guard.context.reset(token)
        c = sqlite3.connect(self.guard.db)
        try:
            self.assertEqual(c.execute("SELECT signal_at,kind FROM order_bindings").fetchone(),
                             ("2026-10-22T23:59:00Z", "ENTRY"))
        finally:
            c.close()
        with self.assertRaisesRegex(RuntimeError, "non_dryrun_order_id"):
            self.guard.note_order({"pair": "BNB/USDT:USDT"}, {"id": "real_or_unknown"})


class NativeCollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.path = Path(self.tmp.name).resolve()
        self.binding = {"package_sha256": "1" * 64, "run_id": "one", "strategy_class": "DiagnosticStrategy",
                        "expires_at": "2026-10-23T01:00:00Z", "leverage_max": 3, "pairs": ["BNB/USDT:USDT"]}
        self.db = self.path / "trades.dryrun.sqlite"
        c = sqlite3.connect(self.db)
        try:
            with c:
                c.executescript('''
                    CREATE TABLE trades(id INTEGER,strategy TEXT,pair TEXT,is_open INT,amount REAL,
                        open_rate REAL,is_short INT,leverage REAL,fee_open REAL,fee_close REAL,
                        funding_fees REAL,realized_profit REAL,close_profit_abs REAL);
                    CREATE TABLE orders(ft_trade_id INTEGER,ft_pair TEXT,order_id TEXT,status TEXT,
                        filled REAL,order_date TEXT,ft_order_side TEXT);
                ''')
                c.execute("INSERT INTO trades VALUES(1,'DiagnosticStrategy','BNB/USDT:USDT',1,0.01,700,0,3,0.001,0.001,-0.02,0,0)")
                c.execute("INSERT INTO orders VALUES(1,'BNB/USDT:USDT','dry_run_buy_test','closed',0.01,'2026-10-23 00:00:01','buy')")
        finally:
            c.close()

    def tearDown(self):
        self.tmp.cleanup()

    def quotes(self, mark="710"):
        return {"BNB/USDT:USDT": {"mark": Decimal(mark), "source": "SYNTHETIC_ONLY",
                                 "observed_at": "2026-10-23T00:00:00Z", "raw_sha256": "4" * 64}}

    def test_real_sqlite_readonly_rows_bound_unknown_signal_not_invented(self):
        before = self.db.read_bytes()
        result = sup.collect_native(self.path, self.binding)
        self.assertEqual(result["events"][0]["signal_at"], "UNKNOWN")
        self.assertEqual(result["events"][0]["run_id"], "one")
        self.assertEqual(self.db.read_bytes(), before)

    def test_native_position_mismatch_refused(self):
        c = sqlite3.connect(self.db)
        try:
            with c:
                c.execute("UPDATE trades SET amount=10")
        finally:
            c.close()
        with self.assertRaisesRegex(ValueError, "native_filled_position_mismatch"):
            sup.collect_native(self.path, self.binding)

    def test_fees_funding_and_unrealized_in_risk_equity(self):
        snapshot = sup.collect_native(self.path, self.binding)
        value = sup.risk_control(snapshot, self.quotes(), self.binding, now=NOW)
        self.assertEqual(Decimal(value["equity"]), Decimal("500.0659"))
        self.assertTrue(value["new_entries_allowed"])

    def test_cross_day_does_not_reset_drawdown_halt(self):
        snapshot = sup.collect_native(self.path, self.binding)
        previous = {"risk_date": "2026-10-22", "day_start_equity": "500", "peak_equity": "700",
                    "day_halt": True, "drawdown_halt": True}
        value = sup.risk_control(snapshot, self.quotes(), self.binding, previous, now=NOW)
        self.assertFalse(value["day_halt"])
        self.assertTrue(value["drawdown_halt"])
        self.assertFalse(value["new_entries_allowed"])

    def test_collection_limit_not_silently_truncated(self):
        with self.assertRaisesRegex(ValueError, "native_collection_capacity_no_truncation"):
            sup.collect_native(self.path, self.binding, limit=0)


class DockerInspectionTests(unittest.TestCase):
    def setUp(self):
        self.record = {"package_sha256": "1" * 64, "run_id": "one"}
        self.base = Path("/SYNTHETIC-NO-ACCESS")
        self.limits = consumer_mod.Limits(image="debian@sha256:" + "2" * 64, memory_bytes=600_000_000,
            cpu_millis=700, pids=64, state_bytes=64_000_000, local_preflight_sha256="3" * 64,
            python_entry="/opt/quant-fabric/06_services/freqtrade/venv/bin/python",
            readonly_runtime_mounts=(("/opt/quant-fabric/06_services/freqtrade/venv", "/opt/quant-fabric/06_services/freqtrade/venv"),))
        self.supervisor = sup.DockerSupervisor(SimpleNamespace(directory=self.base), self.limits)
        run = self.base / self.record["package_sha256"]
        self.row = {"Id": "SYNTHETIC_CONTAINER", "State": {"Running": True},
            "Config": {"Image": self.limits.image, "User": "65532:65532", "Entrypoint": [self.limits.python_entry],
                       "Cmd": ["-B", "/input/qf_runtime_bootstrap.py"], "Labels": {"qf.package": "1" * 64, "qf.run": "one"},
                       "Env": ["PATH=/usr/bin:/bin", "HOME=/state/home"]},
            "HostConfig": {"Privileged": False, "ReadonlyRootfs": True, "CapDrop": ["ALL"], "CapAdd": [],
                           "SecurityOpt": ["no-new-privileges:true"], "NetworkMode": consumer_mod.NETWORK,
                           "PidMode": "", "Memory": self.limits.memory_bytes, "MemorySwap": self.limits.memory_bytes,
                           "PidsLimit": self.limits.pids, "NanoCpus": self.limits.cpu_millis * 1_000_000},
            "Mounts": [{"Type": "bind", "Source": str(run / name), "Destination": "/" + name, "RW": rw}
                       for name, rw in (("input", False), ("state", True), ("control", False))] +
                      [{"Type": "bind", "Source": src, "Destination": dst, "RW": False} for src, dst in self.limits.readonly_runtime_mounts]}

    def test_expected_inspect_controls_only_not_network_quota_claim(self):
        value = self.supervisor._verify_container(self.row, self.record, {"plan_sha256": "4" * 64})
        self.assertTrue(value["running"])
        self.assertEqual(value["network_and_quota"], "REQUIRE_INDEPENDENT_PREFLIGHT")

    def test_secret_environment_additional_volume_or_privilege_rejected(self):
        changes = []
        r = copy.deepcopy(self.row); r["Config"]["Env"].append("SECRET_TOKEN=FAKE_ONLY"); changes.append(r)
        r = copy.deepcopy(self.row); r["Mounts"].append({"Type": "volume", "Destination": "/extra"}); changes.append(r)
        r = copy.deepcopy(self.row); r["HostConfig"]["Privileged"] = True; changes.append(r)
        for r in changes:
            with self.assertRaises(ValueError):
                self.supervisor._verify_container(r, self.record, {"plan_sha256": "4" * 64})


if __name__ == "__main__":
    unittest.main()
