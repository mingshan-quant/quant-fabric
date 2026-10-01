"""Local window boundary review; services/probe/outer parent are test doubles.

Real pinned file primitives, inode checks, renames/fsync and inner flocks run
only in temporary fixture directories below this file. Never runs systemctl.
"""
from contextlib import contextmanager, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R5 = HERE.parent
D74 = R5.parent
BASE = D74.parent
PINS = {
    R5 / "window.py": "c8b729f4e4c570d1107de52c84932354c346346ce5bc603313b4ed33806e0f4b",
    R5 / "probe_history.py": "eda0e169eab5fe4daf5cb63d7e5cebafee18afd0e166f2c7438b367f6eaabf3e",
    R5 / "candidate/research_program_controller.py": "5e9b36b249921a035a105cd59f5691b041876cb1e26fd4eb65a98c490d5d663b",
    R5 / "candidate/research_development_supply.py": "2f3d49381175608017265cdea7eb302de0b1faf73abc097ba61bc9fc1b946043",
    D74 / "site_window.py": "1868337d0c662c6df5f7120d5a84b080213e87c571e41a9a631f056ef60282dd",
    D74 / "material-deployment/deploy_material.py": "a44355da1b4e573d9d09beadff3b195288e1bd2b9692b7c1438215b7ca26cb96",
    D74 / "governance-window/governance_window.py": "9b403f818ffacc013e175a4f9d5ed47a58fddbd935329c0573b0c8b32166d563",
}
OBSERVATIONS = []


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pincheck():
    for path, expected in PINS.items():
        assert sha(path) == expected, str(path)


def module(path, name):
    result = types.ModuleType(name)
    result.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), result.__dict__)
    return result


pincheck()
W = module(R5 / "window.py", "window_under_test")
D = module(D74 / "material-deployment/deploy_material.py", "real_primitives")
G = module(D74 / "governance-window/governance_window.py", "real_fence")
SITE = module(D74 / "site_window.py", "real_site")
REAL_SUBPROCESS_RUN = SITE.subprocess.run


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="independent-window-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        self.here = self.base / "r5"
        self.proc = self.base / "proc"
        self.site = self.base / "site"
        for path in (self.root / "10_scripts", self.root / "14_ledgers", self.here / "candidate", self.proc, self.site):
            path.mkdir(parents=True)
        self.out = self.here / "receipt"
        for name in W.BEFORE:
            source = (BASE / "fresh-source/10_scripts" if "controller" in name else D74 / "governance/candidate/10_scripts") / name
            shutil.copyfile(source, self.root / "10_scripts" / name)
            self.assertEqual(sha(source), W.BEFORE[name])
            shutil.copyfile(R5 / "candidate" / name, self.here / "candidate" / name)
            if sys.platform == "darwin":
                for fixture in (self.root / "10_scripts" / name, self.here / "candidate" / name):
                    assert fixture.is_relative_to(self.base)
                    REAL_SUBPROCESS_RUN(["/usr/bin/xattr", "-c", str(fixture)], check=True, timeout=5)
        shutil.copyfile(R5 / "probe_history.py", self.here / "probe_history.py")
        self.shadow = {"expectation_met": True, "status": "qualified", "keys_sha256": "keys",
                       "behavior_sha256": "behaviors", "sources": {
                           name.removesuffix(".py"): {"sha256": digest} for name, digest in W.AFTER.items()}}
        self.write_shadow()
        (self.site / "consumer-source-trace.json").write_text(json.dumps({"parse_errors": [], "records": {}}))
        self.outer = [self.root / "outer-1.lock", self.root / "outer-2.lock"]
        for path in self.outer + [self.root / "14_ledgers/.research_development_supply.lock",
                                  self.root / "14_ledgers/.research_program_admission.lock"]:
            path.touch()
        with sqlite3.connect(self.root / "14_ledgers/v8_canonical_core.sqlite3") as db:
            db.execute("CREATE TABLE fixture(id INTEGER)")
        self.state = {unit: {"ActiveState": "active", "MainPID": str(101 + i)} for i, unit in enumerate(SITE.UNITS)}
        for entry in self.state.values():
            path = self.proc / entry["MainPID"]
            path.mkdir()
            (path / "environ").write_bytes(b"TEST_ONLY=1\0")
        self.events = []
        self.fail_start = False

        def systemctl(action, *units, timeout):
            self.events.append(action)
            if action == "stop":
                for row in self.state.values():
                    shutil.rmtree(self.proc / row["MainPID"], ignore_errors=True)
                    row.update(ActiveState="inactive", MainPID="0")
            else:
                for i, unit in enumerate(units):
                    self.state[unit].update(ActiveState="active", MainPID=str(201 + i))
                    if self.fail_start:
                        raise RuntimeError("injected_partial_start_failure")

        @contextmanager
        def outer(paths, supplied):
            with G.existing_locks(paths) as check:
                yield check

        def probe(command, **kwargs):
            if command[0] == "/usr/bin/xattr":
                response = REAL_SUBPROCESS_RUN(command, **kwargs)
                assert Path(command[-1]).is_relative_to(self.base)
                # Darwin reattaches this one attribute even after xattr -c.
                # Model only its absence on Hub; all other attributes still veto.
                provenance = "com.apple.provenance" if isinstance(response.stdout, str) else b"com.apple.provenance"
                delimiter = "\n" if isinstance(response.stdout, str) else b"\n"
                response.stdout = delimiter.join(line for line in response.stdout.splitlines() if line != provenance)
                return response
            self.events.append("probe:" + command[-1])
            return types.SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
                "expectation_met": True, "keys_sha256": "keys", "behavior_sha256": "behaviors"}))

        self.H = types.SimpleNamespace(SITE=self.site, UNITS=SITE.UNITS, LOCKS=self.outer,
            PYTHON=sys.executable, services=lambda: {k: dict(v) for k, v in self.state.items()},
            active_tasks=lambda: [], consumers=lambda names: [], save=SITE.save, systemctl=systemctl)
        self.F = types.SimpleNamespace(main_owned_locks=outer, existing_locks=G.existing_locks,
                                       canonical_read_anchor=G.canonical_read_anchor)
        self.patchers = [
            patch.object(W, "ROOT", self.root), patch.object(W, "__file__", str(self.here / "window.py")),
            patch.object(W, "Path", lambda path: self.proc if str(path) == "/proc" else Path(path)),
            patch.object(W.socket, "gethostname", return_value="cloud-hub-01"),
            patch.object(W, "load_module", side_effect=lambda path, digest, name: {"site": self.H, "primitives": D, "fence": self.F}[name]),
            patch.object(W.subprocess, "run", side_effect=probe),
            patch.object(sys, "argv", ["window.py", "--site-helper", "site", "--primitives", "primitives",
                                      "--fence-helper", "fence", "--output", str(self.out), "--apply"]),
        ]
        for item in self.patchers:
            item.start()
            self.addCleanup(item.stop)

    def write_shadow(self):
        (self.here / "shadow.stdout.json").write_text(json.dumps(self.shadow))

    def run_window(self):
        with redirect_stdout(io.StringIO()):
            return W.main()

    def test_01_success_real_primitives_roundtrip(self):
        self.assertEqual(self.run_window(), 0)
        self.assertEqual(self.events, ["stop", "probe:program_expired", "probe:qualified", "probe:program_expired", "probe:qualified", "start"])
        for name, expected in W.AFTER.items():
            self.assertEqual(sha(self.root / "10_scripts" / name), expected)
        self.assertTrue((self.out / "resumed.json").exists())

    def test_02_candidate_pin_rejected_before_stop(self):
        path = self.here / "candidate/research_program_controller.py"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.run_window()
        self.assertEqual(self.events, [])

    def test_03_shadow_wrong_source_must_not_authorize_stop(self):
        self.shadow["sources"]["research_program_controller"]["sha256"] = "0" * 64
        self.write_shadow()
        error = None
        try:
            self.run_window()
        except ValueError as exc:
            error = str(exc)
        OBSERVATIONS.append({"case": "unbound_shadow", "error": error, "events": self.events})
        self.assertNotIn("stop", self.events, "wrong-source shadow must fail before service stop")

    def test_04_postrename_fsync_failure_requires_durable_after_identity(self):
        original = D.fsync_dir

        def fail_target(path):
            if path == self.root / "10_scripts":
                raise OSError("injected_persistent_directory_fsync_failure")
            return original(path)

        with patch.object(D, "fsync_dir", side_effect=fail_target):
            with self.assertRaisesRegex(OSError, "injected_persistent_directory_fsync_failure"):
                self.run_window()
        target = self.root / "10_scripts/research_program_controller.py"
        after_inode = target.stat().st_ino
        def contains_identity(value):
            if isinstance(value, dict):
                if value.get("ino") == after_inode and value.get("sha256") == W.AFTER[target.name]:
                    return True
                return any(contains_identity(v) for v in value.values())
            return isinstance(value, list) and any(contains_identity(v) for v in value)
        records = [json.loads(path.read_bytes()) for path in self.out.glob("*.json")]
        recorded = any(contains_identity(value) for value in records)
        self.assertEqual(sha(target), W.AFTER[target.name])
        self.assertEqual(sha(self.root / "10_scripts/research_development_supply.py"), W.BEFORE["research_development_supply.py"])
        OBSERVATIONS.append({"case": "rename_then_fsync_failure", "mixed_set": True,
                             "durable_after_inode_found": recorded, "files": sorted(p.name for p in self.out.iterdir()),
                             "events": self.events})
        self.assertTrue(recorded, "interrupted switch needs recorded after inode for foreign-state-safe recovery")

    def test_05_partial_restart_is_explicit_manual_handoff_not_restoration(self):
        self.fail_start = True
        with self.assertRaisesRegex(RuntimeError, "injected_partial_start_failure"):
            self.run_window()
        receipt = json.loads((self.out / "failure.json").read_bytes())
        self.assertFalse(receipt["automatic_release"])
        self.assertFalse((self.out / "resumed.json").exists())
        self.assertEqual(self.events.count("stop"), 1)
        self.assertEqual(sum(row["ActiveState"] == "active" for row in self.state.values()), 1)
        OBSERVATIONS.append({"case": "partial_restart", "services": self.state,
                             "failure_receipt": receipt, "events": self.events,
                             "classification": "manual handoff; no automatic refence or restoration"})


if __name__ == "__main__":
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(WindowTests))
    pincheck()
    report = {"scope": "local window boundary tests, not Hub acceptance", "pins": {str(p): h for p, h in PINS.items()},
              "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "raw_unittest_output": stream.getvalue(), "observations": OBSERVATIONS,
              "real": ["window function", "pinned file primitives", "inner flock", "SQLite read anchor"],
              "doubles": ["services", "proc", "probe", "outer parent ownership", "temporary fixture xattr query excludes only Darwin com.apple.provenance; all other attributes retain real veto"], "Hub": False, "candidate_edited": False}
    report["prior_receipts"] = "r1 retained: harness intercepted Darwin xattr; r2 retained: real com.apple.provenance persists after temporary-fixture xattr -c; neither reached switch"
    with (HERE / "independent-window-receipt-r3.json").open("x") as output:
        json.dump(report, output, indent=2)
    print(stream.getvalue(), end="")
    print(json.dumps({k: v for k, v in report.items() if k not in ("pins", "raw_unittest_output")}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
