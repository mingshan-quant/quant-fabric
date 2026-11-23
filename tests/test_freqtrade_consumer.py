"""Deterministic preparation tests, NOT Freqtrade/Docker/Ed25519 runtime proof.

The existing contract tests cover real Ed25519 separately. Here verify() is
explicitly mocked so tests need no added dependency or host/container access.
"""
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("QF_SOURCE_ROOT", str(HERE)))
sys.path.insert(0, str(SOURCE))
helper_spec = importlib.util.spec_from_file_location("executor.source_frozen_parameters", HERE / "executor/source_frozen_parameters.py")
helper_mod = importlib.util.module_from_spec(helper_spec)
sys.modules[helper_spec.name] = helper_mod
helper_spec.loader.exec_module(helper_mod)
spec = importlib.util.spec_from_file_location("candidate_ft_consumer", HERE / "executor/freqtrade_consumer.py")
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
from producer.contract_v1 import ContractError, canonical, identity_hash, sha256

NOW = datetime(2026, 10, 23, 0, 0, tzinfo=timezone.utc)


class WriteModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self): self.tmp.cleanup()

    def private_write(self, path, raw, **kwargs):
        old = os.umask(0o077)
        try: return mod._write(path, raw, **kwargs)
        finally: os.umask(old)

    def test_default_mode_survives_real_umask(self):
        path = self.root / "bootstrap.py"
        self.private_write(path, b"original")
        self.assertEqual(path.stat().st_mode & 0o777, 0o444)
        self.assertEqual(path.read_bytes(), b"original")

    def test_explicit_private_mode_stays_private(self):
        path = self.root / "private.json"
        self.private_write(path, b"{}", mode=0o600)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_existing_file_is_never_replaced_or_repermissioned(self):
        path = self.root / "existing"
        path.write_bytes(b"preserve"); path.chmod(0o600)
        with self.assertRaises(FileExistsError): self.private_write(path, b"new")
        self.assertEqual(path.read_bytes(), b"preserve")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_existing_symlink_target_is_never_changed(self):
        path = self.root / "target"; path.write_bytes(b"preserve")
        link = self.root / "link"; link.symlink_to(path)
        with self.assertRaises(FileExistsError): self.private_write(link, b"new")
        self.assertTrue(link.is_symlink())
        self.assertEqual(path.read_bytes(), b"preserve")

    def test_existing_hardlink_target_is_never_changed(self):
        path = self.root / "target"; path.write_bytes(b"preserve"); path.chmod(0o600)
        link = self.root / "link"; os.link(path, link)
        with self.assertRaises(FileExistsError): self.private_write(link, b"new")
        self.assertEqual(path.read_bytes(), b"preserve")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class IntakeFixture:
    """Local synthetic ledger; no registration/authentication assertion."""
    def __init__(self, path):
        self.db = path
        with self.connect() as c:
            c.execute("CREATE TABLE packages(digest TEXT PRIMARY KEY,status TEXT,manifest BLOB,archive BLOB)")

    def connect(self):
        return sqlite3.connect(self.db, factory=mod._ClosingConnection)

    def key(self, producer):
        return "a" * 64

    def add(self, *, params=b"{}", status="VERIFIED", strategy=None, fragment=None):
        strategy = strategy or b"raise RuntimeError('MUST_NOT_IMPORT_IN_PREPARER')\n"
        if fragment is None:
            fragment = {"pairs": ["BNB/USDT:USDT"], "timeframe": "1m", "trading_mode": "futures",
                        "margin_mode": "isolated", "leverage_max": 3}
        evidence = {"data_interval": "SYNTHETIC", "data_sha256": "0" * 64,
                    "freqtrade_version": "2026.9", "fee_basis": "SYNTHETIC",
                    "funding_basis": "SYNTHETIC", "trade_count": 1, "profit": -0.1,
                    "max_drawdown": 0.1, "walk_forward": "UNKNOWN", "double_cost": "UNKNOWN",
                    "lookahead": "UNKNOWN", "recursive": "UNKNOWN", "decision": "TEST",
                    "generated_at": "2026-10-23T00:00:00Z"}
        files = {"strategy.py": strategy, "params.json": params,
                 "config_fragment.json": canonical(fragment), "evidence.json": json.dumps(evidence).encode()}
        manifest = {"schema_version": 1, "producer_id": "SYNTHETIC-only", "package_version": "test-1",
                    "strategy_class": "DiagnosticStrategy", "test": True,
                    "generated_at": "2026-10-23T00:00:00Z", "expires_at": "2026-10-23T01:00:00Z",
                    "signature": "0" * 128,
                    "files": {name: {"sha256": sha256(raw), "bytes": len(raw)} for name, raw in files.items()}}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, raw in files.items():
                z.writestr(name, raw)
            z.writestr("manifest.json", canonical(manifest))
        digest = identity_hash(manifest)
        with self.connect() as c:
            c.execute("INSERT INTO packages VALUES(?,?,?,?)", (digest, status, canonical(manifest), out.getvalue()))
        return digest, manifest, files


class ConsumerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.tmp.name).resolve()
        self.intake = IntakeFixture(self.root / "intake.sqlite3")
        self.consumer = mod.Consumer(self.intake, self.root / "consumer")
        self.verify = patch.object(mod, "verify", return_value=None)
        self.verify.start()

    def tearDown(self):
        self.verify.stop()
        self.tmp.cleanup()

    def prepare(self, **kw):
        digest, manifest, files = self.intake.add(**kw)
        return self.consumer.prepare(digest, now=NOW), manifest, files

    def test_defaults_no_sidecar_and_no_strategy_import(self):
        record, manifest, files = self.prepare()
        self.assertEqual(record["params_mode"], "DEFAULTS")
        side = self.consumer.directory / record["package_sha256"] / "input/strategies/strategy.json"
        self.assertFalse(side.exists())
        self.assertEqual(record["loaded_runtime"], "UNKNOWN")
        self.assertEqual(record["isolation"], "NOT_RUN")

    def test_exchange_leverage_needs_dynamic_execution_profile(self):
        fragment=dict(pairs=['ETH/USDT:USDT','SOL/USDT:USDT'],timeframe='1h',
                      trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE')
        with self.assertRaisesRegex(ContractError,'exchange_leverage_dynamic_profile_required'):
            mod.config_for(fragment)

    def test_official_parameters_preserve_exact_bytes(self):
        raw = b'{ "strategy_name": "DiagnosticStrategy", "params": {"buy":{"threshold": 1.25}} }\n'
        record, _, _ = self.prepare(params=raw)
        side = self.consumer.directory / record["package_sha256"] / "input/strategies/strategy.json"
        self.assertEqual(side.read_bytes(), raw)
        self.assertEqual(sha256(raw), record["params_sha256"])

    def test_prepared_config_pins_complete_keyless_order_types(self):
        record, _, _ = self.prepare()
        path = self.consumer.directory / record["package_sha256"] / "input/config.json"
        raw = path.read_bytes()
        orders = json.loads(raw)["order_types"]
        self.assertEqual(orders, {"entry": "limit", "exit": "limit", "stoploss": "limit",
                                  "stoploss_on_exchange": False,
                                  "stoploss_on_exchange_interval": 60})
        self.assertIs(orders["stoploss_on_exchange"], False)
        self.assertIs(type(orders["stoploss_on_exchange_interval"]), int)
        self.assertEqual(record["config_sha256"], sha256(raw))

    def test_producer_order_type_overrides_rejected_before_preparation(self):
        fragment = {"pairs": ["BNB/USDT:USDT"], "timeframe": "1m", "trading_mode": "futures",
                    "margin_mode": "isolated", "leverage_max": 3}
        for orders in ({"entry": "market", "exit": "market", "stoploss": "market",
                        "stoploss_on_exchange": True, "stoploss_on_exchange_interval": 1},
                       {"stoploss_on_exchange": True}, {"entry": "market"}, {}):
            with self.subTest(order_types=orders):
                digest, _, _ = self.intake.add(fragment={**fragment, "order_types": orders})
                with self.assertRaisesRegex(ContractError, "^config_allowlist$"):
                    self.consumer.prepare(digest, now=NOW)
                self.assertFalse((self.consumer.directory / digest).exists())
                with self.consumer.connect() as c:
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)

    def test_flat_or_wrong_class_parameters_rejected(self):
        for raw in (b'{"threshold":1.2}', b'{"strategy_name":"Wrong","params":{}}'):
            with self.subTest(raw=raw), self.assertRaisesRegex(ContractError, "params_official_format_required"):
                mod.parameter_mode(raw, "DiagnosticStrategy")

    def test_nonfinite_parameters_rejected(self):
        with self.assertRaises(ContractError):
            mod.parameter_mode(b'{"strategy_name":"DiagnosticStrategy","params":{"buy":{"x":1e999}}}', "DiagnosticStrategy")

    def test_same_package_same_run_and_preserved_state(self):
        record, _, _ = self.prepare()
        config = self.consumer.directory / record["package_sha256"] / "input/config.json"
        original_config = config.read_bytes()
        sentinel = self.consumer.directory / record["package_sha256"] / "state/positions.keep"
        sentinel.write_bytes(b"not_reset")
        with patch.object(mod, "config_for", side_effect=AssertionError("prepared config must not be regenerated")):
            resumed = mod.Consumer(self.intake, self.consumer.directory).prepare(record["package_sha256"], now=NOW)
        self.assertEqual(record["run_id"], resumed["run_id"])
        self.assertTrue(resumed["resumed"])
        self.assertEqual(sentinel.read_bytes(), b"not_reset")
        self.assertEqual(config.read_bytes(), original_config)

    def test_expired_new_refused_existing_exit_only(self):
        record, _, _ = self.prepare()
        expired = NOW + timedelta(hours=2)
        resumed = self.consumer.prepare(record["package_sha256"], now=expired)
        self.assertFalse(resumed["new_entries_allowed"])
        d2, _, _ = self.intake.add(strategy=b"# another fixture\n")
        with self.assertRaisesRegex(ContractError, "manifest_expired_or_future"):
            self.consumer.prepare(d2, now=expired)

    def test_nonverified_ledger_not_consumed(self):
        digest, _, _ = self.intake.add(status="REJECTED")
        with self.assertRaisesRegex(ContractError, "verified_package_required"):
            self.consumer.prepare(digest, now=NOW)

    def test_archive_stored_manifest_binding_rechecked(self):
        digest, _, _ = self.intake.add()
        with self.intake.connect() as c:
            c.execute("UPDATE packages SET manifest=? WHERE digest=?", (b"{}", digest))
        with self.assertRaisesRegex(ContractError, "stored_manifest_binding"):
            self.consumer.prepare(digest, now=NOW)

    def test_tampered_prepared_source_refused(self):
        record, _, _ = self.prepare()
        f = self.consumer.directory / record["package_sha256"] / "input/strategies/strategy.py"
        f.chmod(0o644)
        f.write_bytes(b"changed")
        with self.assertRaisesRegex(ContractError, "prepared_input_changed"):
            self.consumer.prepare(record["package_sha256"], now=NOW)

    def limits(self, **change):
        vals = dict(image="debian@sha256:" + "1" * 64, memory_bytes=600_000_000,
                    cpu_millis=700, pids=64, state_bytes=64_000_000,
                    local_preflight_sha256="2" * 64,
                    python_entry="/opt/quant-fabric/06_services/freqtrade/venv/bin/python",
                    readonly_runtime_mounts=(("/opt/quant-fabric/06_services/freqtrade/venv",
                                              "/opt/quant-fabric/06_services/freqtrade/venv"),))
        vals.update(change)
        return mod.Limits(**vals)

    def test_plan_is_bounded_keyless_not_launched_or_isolated(self):
        record, _, _ = self.prepare()
        plan = self.consumer.container_plan(record, self.limits())
        argv = plan["argv"]
        for flag in ("--read-only", "--pull=never", "--cap-drop=ALL", "--security-opt=no-new-privileges:true", "--dry-run"):
            self.assertIn(flag, argv)
        self.assertNotIn("--privileged", argv)
        self.assertNotIn("--network=host", argv)
        self.assertFalse(plan["launched"])
        self.assertEqual(plan["isolation"], "UNVERIFIED")
        self.assertEqual(argv[argv.index("--strategy") + 1], "DiagnosticStrategy")
        config = json.loads((self.consumer.directory / record["package_sha256"] / "input/config.json").read_bytes())
        self.assertTrue(config["dry_run"])
        self.assertEqual(config["exchange"]["key"], "")
        self.assertEqual(config["exchange"]["secret"], "")
        self.assertNotIn("api_server", config)
        self.assertNotIn("telegram", config)

    def test_unpinned_image_or_broad_mount_rejected(self):
        record, _, _ = self.prepare()
        for changes in ({"image": "debian:latest"},
                        {"readonly_runtime_mounts": (("/opt/quant-fabric", "/opt/quant-fabric"),)},
                        {"readonly_runtime_mounts": (("/opt/quant-fabric/09_configs", "/opt/quant-fabric/09_configs"),)}):
            with self.subTest(changes=changes), self.assertRaises(ContractError):
                self.consumer.container_plan(record, self.limits(**changes))

    def test_caller_cannot_change_class_or_pair_binding(self):
        record, _, _ = self.prepare()
        for change in ({"strategy_class": "Different"}, {"pairs": ["ETH/USDT:USDT"]}):
            with self.subTest(change=change), self.assertRaisesRegex(ContractError, "run_binding_changed"):
                self.consumer.container_plan({**record, **change}, self.limits())

    def test_collector_checks_selected_binding_before_touching_orders(self):
        from executor.freqtrade_supervisor import collect_native
        record, _, _ = self.prepare()
        state = self.consumer.directory / record['package_sha256'] / 'state'
        for field, value in (('run_id', 'wrong-run'), ('params_sha256', 'f'*64)):
            with self.subTest(field=field), self.assertRaisesRegex(ContractError, 'native_state_writer_binding'):
                collect_native(state, {**record, field:value})
        # A cold prepared package really has no trading DB yet.
        with self.assertRaisesRegex(ContractError, 'native_dryrun_database_unavailable'):
            collect_native(state, record)

    def test_order_binding_dedup_and_restart(self):
        record, _, _ = self.prepare()
        fields = dict(pair="BNB/USDT:USDT", order_id="dry_run_test_order", trade_id=1, status="closed",
                      signal_at="2026-10-23T00:01:00Z", order_at="2026-10-23T00:01:05Z", snapshot_sha256="3" * 64)
        first = self.consumer.bind_order(record, **fields)
        resumed = mod.Consumer(self.intake, self.consumer.directory)
        again = resumed.bind_order(record, **fields)
        self.assertFalse(first["duplicate"])
        self.assertTrue(again["duplicate"])
        self.assertEqual(first["event_id"], again["event_id"])
        self.assertEqual(first["package_sha256"], record["package_sha256"])
        self.assertEqual(first["run_id"], record["run_id"])
        with self.intake.connect() as c:
            self.assertEqual(c.execute("SELECT status FROM packages").fetchone()[0], "VERIFIED")

    def test_unknown_signal_time_never_manufactured(self):
        record, _, _ = self.prepare()
        result = self.consumer.bind_order(record, pair="BNB/USDT:USDT", order_id="one", trade_id=1,
                    status="open", signal_at="UNKNOWN", order_at="2026-10-23T00:01:05Z", snapshot_sha256="4" * 64)
        self.assertEqual(result["signal_binding"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
