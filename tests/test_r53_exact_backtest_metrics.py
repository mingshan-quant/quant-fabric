"""Real FT2026.9 ZIP fixture plus bounded corruptions; no business execution."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parents[1]
SOURCE = HERE / "core/runner/research_item.py"
spec = importlib.util.spec_from_file_location("metrics_runner", SOURCE)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
FIXTURE = Path(__file__).resolve().parent / "fixtures/r53_ft2026_9"


class ExactBacktestMetrics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        shutil.copytree(FIXTURE / "futures", self.data / "futures")
        self.cfg = self.root / "config.json"
        self.config = json.loads((FIXTURE / "config.json").read_bytes())
        self.config["datadir"] = str(self.data)
        self.cfg.write_text(json.dumps(self.config))
        self.base = patch.object(R, "BASE_CFG", str(self.cfg))
        self.base.start()
        self.addCleanup(self.base.stop)
        self.directory = self.root / "artifacts"
        self.directory.mkdir()
        self.original = json.loads((FIXTURE / "main.execution.json").read_bytes())
        self.invocation = copy.deepcopy(self.original["invocation"])
        self.invocation["input_binding"]["config_sha256"] = R.sha256_file(self.cfg)
        self.args = self.invocation["argv"]
        for key, value in (("--config", self.cfg), ("--datadir", self.data), ("--backtest-directory", self.directory)):
            self.args[self.args.index(key) + 1] = str(value)
        origin = json.loads((FIXTURE / "ORIGIN.json").read_bytes())
        for name, pin in origin["files"].items():
            raw = (FIXTURE / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pin["sha256"])
            self.assertEqual(len(raw), pin["bytes"])
        self.zip = self.directory / "backtest-result-fixture.zip"
        with zipfile.ZipFile(self.zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for member in FIXTURE.glob("backtest-result-*"):
                archive.writestr(member.name, member.read_bytes())
        self.refresh()

    def refresh(self):
        self.artifacts = [{"path": str(self.zip), "bytes": self.zip.stat().st_size,
                           "sha256": R.sha256_file(self.zip)}]

    def metrics(self):
        return R.exact_backtest_metrics(self.artifacts, self.invocation)

    def rewrite(self, change):
        with zipfile.ZipFile(self.zip) as archive:
            contents = {n: archive.read(n) for n in archive.namelist()}
        change(contents)
        with zipfile.ZipFile(self.zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, raw in contents.items():
                archive.writestr(name, raw)
        self.refresh()

    def report_change(self, change):
        def edit(contents):
            n = next(n for n in contents if n.endswith(".json") and not n.endswith("_config.json"))
            value = json.loads(contents[n])
            change(value)
            contents[n] = json.dumps(value).encode()
        self.rewrite(edit)

    def test_actual_rich_stdout_empty_but_exact_fresh_zip_has_real_metrics(self):
        self.assertEqual(R.parse_metrics((FIXTURE / "main.stdout.txt").read_text()), {})
        values, proof = self.metrics()
        self.assertEqual(values["trades"], 1)
        self.assertEqual(values["Absolute profit"], 1.20598558)
        self.assertEqual(values["Profit factor"], 0.0)
        self.assertAlmostEqual(values["Total profit %"], 0.120598558)
        self.assertEqual(proof["strategy_sha256"], self.invocation["input_binding"]["strategy_sha256"])
        self.assertEqual(proof["invocation_binding"], R.S.digest(self.invocation))

    def test_no_new_zip_cannot_import_old_result(self):
        self.artifacts = []
        with self.assertRaisesRegex(ValueError, "unique_fresh_zip"):
            self.metrics()

    def test_multiple_new_zips_fail_even_identical(self):
        other = self.directory / "second.zip"
        shutil.copyfile(self.zip, other)
        self.artifacts.append({"path": str(other), "bytes": other.stat().st_size, "sha256": R.sha256_file(other)})
        with self.assertRaisesRegex(ValueError, "unique_fresh_zip"):
            self.metrics()

    def test_wrong_class_rejected(self):
        self.report_change(lambda d: d["strategy"].update({"Wrong": d["strategy"].pop("QFThinR40Td8d2ea05ee96")}))
        with self.assertRaisesRegex(ValueError, "strategy_class"):
            self.metrics()

    def test_wrong_input_window_rejected(self):
        self.report_change(lambda d: d["strategy"]["QFThinR40Td8d2ea05ee96"].update(timerange="20261028-20261029"))
        with self.assertRaisesRegex(ValueError, "report_input_binding"):
            self.metrics()

    def test_embedded_strategy_changed_rejected(self):
        self.rewrite(lambda d: d.update({next(n for n in d if n.endswith(".py")): b"# wrong source\n"}))
        with self.assertRaisesRegex(ValueError, "strategy_bytes"):
            self.metrics()

    def test_artifact_hash_changed_rejected(self):
        self.artifacts[0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "artifact_binding"):
            self.metrics()

    def test_data_changed_rejected(self):
        (self.data / "futures/BTC_USDT_USDT-1h-mark.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "data_changed"):
            self.metrics()

    def test_cache_enabled_rejected(self):
        self.args[self.args.index("--cache") + 1] = "day"
        with self.assertRaisesRegex(ValueError, "requires_fresh_backtesting"):
            self.metrics()

    def test_export_fee_changed_rejected(self):
        def edit(contents):
            n = next(n for n in contents if n.endswith("_config.json"))
            doc = json.loads(contents[n]); doc["fee"] = 0
            contents[n] = json.dumps(doc).encode()
        self.rewrite(edit)
        with self.assertRaisesRegex(ValueError, "export_config_binding"):
            self.metrics()

    def test_nonfinite_metric_rejected(self):
        self.report_change(lambda d: d["strategy"]["QFThinR40Td8d2ea05ee96"].update(profit_factor=float("nan")))
        with self.assertRaisesRegex(ValueError, "nonfinite_json"):
            self.metrics()

    def test_orphan_artifact_refuses_actual_spawn(self):
        item = self.root / "item"
        target = item / "stages/main/artifacts"
        target.mkdir(parents=True)
        (target / "stale.zip").write_bytes(self.zip.read_bytes())
        with patch.object(R, "INPUT_BINDING", self.invocation["input_binding"], create=True), \
             patch.object(R.subprocess, "Popen", side_effect=AssertionError("must not spawn")):
            with self.assertRaisesRegex(ValueError, "orphan_artifacts_no_recompute"):
                R.run_freqtrade(self.args[:-2], "main", str(item))


if __name__ == "__main__":
    unittest.main(verbosity=2)
