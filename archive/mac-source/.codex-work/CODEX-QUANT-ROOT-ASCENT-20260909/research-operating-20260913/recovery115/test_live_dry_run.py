"""Only new launcher wiring tests. Never invoke Hub or real recovery."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import live_dry_run as live


class DryRunLauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.state.mkdir()
        root_file = self.root / "00_root_seed/current_root_package.json"
        root_file.parent.mkdir()
        root_file.write_bytes(b'{"isolated":true}')
        self.root_sha = live.digest(root_file.read_bytes())
        self.inventory = {"member.py": {"sha256": "a" * 64, "mode": 416}}
        raw = live.canonical({"root": str(self.root), "root_sha256": self.root_sha, "preimage": self.inventory})
        (self.state / "transaction.json").write_bytes(raw)
        self.fake = Mock()
        self.fake.recover.return_value = {"status": "DRY_RUN_ELIGIBLE", "task_created": False}
        for name, value in {"ROOT": self.root, "STATE": self.state, "ROOT_SHA256": self.root_sha,
                            "TRANSACTION_SHA256": live.digest(raw),
                            "INVENTORY_SHA256": live.digest(live.canonical(self.inventory))}.items():
            p = patch.object(live, name, value); p.start(); self.addCleanup(p.stop)
        self.loader = patch.object(live, "load_helper", return_value=self.fake)
        self.spy = self.loader.start(); self.addCleanup(self.loader.stop)

    def test_exact_pins_fixed_pair_and_apply_false(self):
        before = {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = live.run("fresh-instance")
        self.fake.recover.assert_called_once_with(self.root, self.state, 115, live.ROOT_SHA256,
            live.TRANSACTION_SHA256, "fresh-instance", apply=False, publisher_path=live.PUBLISHER)
        self.assertEqual(result["preimage_inventory_sha256"], live.INVENTORY_SHA256)
        self.assertFalse(result["production_apply"])
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_changed_transaction_prevents_helper(self):
        with (self.state / "transaction.json").open("ab") as f: f.write(b" ")
        with self.assertRaisesRegex(live.Refused, "TRANSACTION_HASH"):
            live.run("fresh")
        self.spy.assert_not_called()

    def test_inventory_pin_is_not_inferred_from_current_bytes(self):
        with patch.object(live, "INVENTORY_SHA256", "0" * 64):
            with self.assertRaisesRegex(live.Refused, "INVENTORY_MISMATCH"):
                live.run("fresh")
        self.spy.assert_not_called()

    def test_root_drift_prevents_helper(self):
        (self.root / "00_root_seed/current_root_package.json").write_bytes(b"foreign")
        with self.assertRaisesRegex(live.Refused, "CURRENT_ROOT_CHANGED"):
            live.run("fresh")
        self.spy.assert_not_called()

    def test_missing_runtime_refused(self):
        for value in ("", "bad\ninstance", None):
            with self.assertRaisesRegex(live.Refused, "RUNTIME_INSTANCE"):
                live.run(value)
        self.spy.assert_not_called()

    def test_cli_has_no_apply_or_path_override(self):
        for extra in (["--action", "apply"], ["--from-version", "114"], ["--root", "/tmp"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                live.main(["--expected-runtime-instance-id", "fresh"] + extra)
            self.assertEqual(exc.exception.code, 2)
        self.spy.assert_not_called()

    def test_gate_refusal_not_success_and_no_sensitive_exception_echo(self):
        self.fake.recover.side_effect = RuntimeError("SECRET_SENTINEL")
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(live.main(["--expected-runtime-instance-id", "fresh"]), 1)
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "REFUSED_OR_FAILED")
        self.assertNotIn("SECRET_SENTINEL", output.getvalue())
        self.assertFalse(report["production_apply"])

    def test_wrong_success_shape_refused(self):
        self.fake.recover.return_value = {"status": "HUB_REVERSED_WORKER_NOT_VERIFIED", "task_created": False}
        with self.assertRaisesRegex(live.Refused, "UNEXPECTED_DRY_RUN_RESULT"):
            live.run("fresh")


if __name__ == "__main__":
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(DryRunLauncherTests))
    report = {"scope": "LOCAL_LAUNCHER_WIRING_ONLY_NO_RECOVERY_EXECUTION",
              "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "live_executed": False, "output": output.getvalue(),
              "launcher_sha256": live.digest(Path(live.__file__).read_bytes())}
    with Path(__file__).with_name("LIVE_LAUNCHER_TESTS.json").open("x") as f:
        json.dump(report, f, indent=2); f.write("\n")
    print(output.getvalue())
    raise SystemExit(not result.wasSuccessful())
