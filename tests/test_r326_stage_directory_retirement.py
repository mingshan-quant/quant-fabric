"""Final stage cleanup preserves original artifacts and stays inside the stage."""
from contextlib import redirect_stderr
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_r55_native_h9_node_analysis as h9


class FinishedStageDirectories(unittest.TestCase):
    def test_empty_leaves_removed_and_other_content_survives_repeated_calls(self):
        with TemporaryDirectory() as base:
            stage = Path(base) / "stage"
            user = stage / "user_data"
            empty = [stage / "tmp"] + [
                user / name for name in ("data", "freqaimodels", "hyperopt_results",
                                         "hyperopts", "notebooks", "plot")
            ]
            for leaf in empty:
                leaf.mkdir(parents=True)
            originals = {
                user / "strategies/policy.py": b"frozen strategy",
                user / "logs": b"regular file with a directory name",
                stage / "main.execution.json": b'{"status":"EXITED"}',
                stage / "main.stderr.txt": b"original stderr",
            }
            for path, raw in originals.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            results = user / "backtest_results"
            results.mkdir()
            archive = results / "signal.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("result.json", b"{}")
            originals[archive] = archive.read_bytes()
            other = user / "unlisted"
            other.mkdir()
            for _ in range(2):
                with redirect_stderr(io.StringIO()):
                    h9.Node._prune_finished_stage_dirs(stage)
                self.assertTrue(all(not path.exists() for path in empty))
                self.assertTrue(other.is_dir())
                for path, raw in originals.items():
                    self.assertEqual(path.read_bytes(), raw)

    def test_directory_symlinks_never_remove_external_empty_targets(self):
        with TemporaryDirectory() as base:
            root = Path(base)
            external = root / "external"
            targets = [external / "tmp", external / "user_data/logs", external / "logs"]
            for path in targets:
                path.mkdir(parents=True)
            linked_stage = root / "stage_link"
            linked_stage.symlink_to(external, target_is_directory=True)
            stage = root / "stage"
            stage.mkdir()
            (stage / "user_data").symlink_to(external, target_is_directory=True)
            (stage / "tmp").symlink_to(external / "tmp", target_is_directory=True)
            for candidate in (linked_stage, stage):
                with redirect_stderr(io.StringIO()):
                    h9.Node._prune_finished_stage_dirs(candidate)
            self.assertTrue(all(path.is_dir() for path in targets))
            self.assertTrue(all(path.is_symlink() for path in (linked_stage, stage/"user_data", stage/"tmp")))

    def test_normal_entry_requires_success_and_verified_metrics_before_cleanup(self):
        for scenario in ("success", "failed", "invalid_metrics"):
            with self.subTest(scenario=scenario):
                fixture = h9.NativeH9Originals()
                fixture.setUp()
                try:
                    # A direct stage call starts after the worker publishes this config.
                    h9.S.exclusive(fixture.item/"execution/config.json", h9.S.canonical(fixture.config)+b"\n")
                    if scenario == "failed":
                        fixture.fail_tag = "main"
                    with fixture.scope(), patch.object(h9.Node, "_prune_finished_stage_dirs") as clean:
                        def stage():
                            return h9.Node._original_api_stage(fixture.root, fixture.job, fixture.execution,
                                                               h9.Core, "main", fixture.job["timerange"])
                        if scenario == "invalid_metrics":
                            with patch.object(h9.Node, "exact_backtest_metrics", side_effect=ValueError("invalid metrics")):
                                with self.assertRaisesRegex(ValueError, "invalid metrics"):
                                    stage()
                        else:
                            row = stage()
                            self.assertEqual(row["core_result"]["exit_code"], int(scenario == "failed"))
                        if scenario == "success":
                            clean.assert_called_once_with(fixture.item / "stages/main")
                        else:
                            clean.assert_not_called()
                finally:
                    fixture.doCleanups()
