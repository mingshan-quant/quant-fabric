import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
sys.path.insert(0, str(ROOT / "tools"))
import engine_upgrade_inventory as E  # noqa: E402


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def kinds(result, path):
    return {g["line"]: g["kind"] for g in result["gates"] if g["file"] == path}


class RepositoryGates(unittest.TestCase):
    def test_official_image_and_matching_digest_only_host_are_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            digest = "sha256:" + "a" * 64
            image = "freqtradeorg/freqtrade@" + digest
            tag = "docker.io/freqtradeorg/freqtrade:2026.11_freqai"
            write(root / "executor/profiles.py", f"ARM = {image!r}\n"
                  + "'freqtradeorg/freqtrade:example'\n"
                  + "dynamic = f'{registry}/unused:{tag}'\n"
                  + "dynamic2 = f'{prefix}freqtradeorg/freqtrade:private'\n")
            write(root / "producer/host.py", f"# old {image}\nIMAGE = {digest!r}\n"
                  + "OTHER = 'sha256:" + "b" * 64 + "'\n")
            write(root / "producer/tests/example.py", f"IMAGE = {image!r}\n")
            write(root / "deploy/compose.yaml", f"image: {tag} # {image}\n"
                  + "image: registry.local/freqtradeorg/freqtrade:private\n")
            write(root / "deploy/extra.ini", f"; {image}\n")
            r = E.repository_gates(root, "2026.11")
            self.assertEqual(r["image_candidates"], [
                dict(file="deploy/compose.yaml", line=1, image=tag),
                dict(file="executor/profiles.py", line=1, image=image),
                dict(file="producer/host.py", line=2, image=digest),
            ])
            self.assertEqual(r["branch_lines"], 0)

    def test_counts_branches_not_comments_tests_or_plain_mentions(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write(root / "executor/a.py", "\n".join([
                "if v == '2026.10':",
                "    need(v in ('2026.9', '2026.10'), 'x')",
                "ok = '2026.11' != v",
                "# if v == '2026.10': comment only",
                "doc = 'Freqtrade 2026.10 returns early'",
                "MAP = {'2026.10': A, '2026.11': B}",
            ]))
            write(root / "tests/test_a.py", "assert v == '2026.10'\n")
            write(root / "producer/b.py",
                  "accepted = ('2026.9', '2026.10', '2026.11') if m else ('2026.9',)\n"
                  "if version not in accepted:\n    raise E\n")
            r = E.repository_gates(root, "2026.11")
            self.assertEqual(kinds(r, "executor/a.py"),
                             {1: "compare", 2: "compare", 3: "compare", 6: "collection"})
            self.assertEqual(kinds(r, "producer/b.py"), {1: "collection", 2: "membership_indirect"})
            self.assertFalse(any(g["file"].startswith("tests/") for g in r["gates"]))
            self.assertEqual(r["files"], 2)
            # Lines 1 and 2 never name the target; line 3 names it and still rejects it,
            # so mentions_target is not acceptance.
            self.assertEqual(r["candidates_without_target_literal"], 2)
            line3 = next(g for g in r["gates"] if g["file"] == "executor/a.py" and g["line"] == 3)
            self.assertTrue(line3["mentions_target"])

    def test_future_year_multiline_collection_and_indirect_membership(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write(root / "executor/c.py", "\n".join([
                "if v == '2027.1':",
                "    pass",
                "ACCEPTED = (",
                "    '2026.10',",
                "    '2026.11',",
                ")",
                "if v not in ACCEPTED:",
                "    raise E",
                "def f(r):",
                "    return r.get('freqtrade_version_required', '2026.9')",
            ]))
            r = E.repository_gates(root, "2027.1")
            self.assertEqual(kinds(r, "executor/c.py"),
                             {1: "compare", 3: "collection", 7: "membership_indirect",
                              10: "unclassified"})
            self.assertEqual(r["branch_lines"], 3)
            self.assertEqual(r["candidates_without_target_literal"], 2)

    def test_config_candidates_and_unparsed_reported(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write(root / "deploy/x.json", r'{"freqtrade_version": "2026.10", "certifi": "2026.10.19",'
                  r' "nested": "{\"version\":\"2026.9\"}"}' + "\n")
            write(root / "tools/broken.py", "if v == '2026.10'\n")
            r = E.repository_gates(root, "2026.11")
            self.assertEqual([c["versions"] for c in r["config_candidates"]], [["2026.10", "2026.9"]])
            self.assertEqual([u["file"] for u in r["scope"]["unparsed"]], ["tools/broken.py"])
            self.assertTrue(r["scope"]["not_covered"])

    def test_main_repository_inventory_runs_and_is_nonempty(self):
        r = E.repository_gates(ROOT, "2026.11")
        self.assertGreater(r["branch_lines"], 0)
        self.assertEqual(r["scope"]["unparsed"], [])
        self.assertTrue(any(g["file"] == "executor/intake_v1.py" for g in r["gates"]))
        # Which kinds the live tree holds changes as gates are removed; the indirect-membership
        # detector is pinned by the synthetic case above, not by today's main.
        self.assertIn("compare", r["by_kind"])


class UpstreamSurface(unittest.TestCase):
    def _trees(self, d, extra_old=None):
        old, new = Path(d, "old"), Path(d, "new")
        for tree, body, util, req in (
                (old, "x = 1\n", "def p(): return round(v, 14)\n",
                 "ccxt==4.5.90\npython-dateutil==2.9.0.post0\nnumpy==2.5.4\n"),
                (new, "x = 2\n", "def p(): return v\n",
                 "ccxt==4.5.94\npython-dateutil==4.0.0\nnumpy==2.5.4\n")):
            write(tree / "freqtrade/freqtradebot.py", "same\n")
            write(tree / "freqtrade/persistence/trade_model.py", body)
            write(tree / "freqtrade/exchange/exchange_utils.py", util)
            write(tree / "requirements.txt", req)
        write(old / "requirements-freqai.txt", "-r requirements.txt\nlightgbm==4.6.0\n")
        write(new / "requirements-freqai.txt", "-r requirements.txt\nlightgbm==5.0.0\n")
        if extra_old:
            write(old / extra_old, "scikit-learn==1.8.0\n")
        return old, new

    def test_reports_changed_pins_unpinned_callee_all_requirement_files_and_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            old, new = self._trees(d, extra_old="requirements-hyperopt.txt")
            u = E.upstream_surface(old, new, ["freqtradebot.py", "persistence/trade_model.py",
                                              "wallets.py"])
            self.assertEqual(u["pinned_sdk"], {"freqtradebot.py": "same",
                                               "persistence/trade_model.py": "CHANGED",
                                               "wallets.py": "UNKNOWN"})
            self.assertEqual(u["unpinned_callees"]["exchange/exchange_utils.py"]["status"], "CHANGED")
            self.assertEqual(u["requirements_files"], {"requirements-freqai.txt": "CHANGED",
                                                       "requirements-hyperopt.txt": "UNKNOWN",
                                                       "requirements.txt": "CHANGED"})
            self.assertEqual(u["major_moves"], ["lightgbm", "python-dateutil"])
            self.assertEqual(u["unknown"], ["requirements-hyperopt.txt", "wallets.py"])

    def test_range_constraint_comment_and_include_changes_are_never_same(self):
        # Main counterexample 7300627536: numpy>=2.0,<3 -> numpy>=2.4,<3 was reported "same".
        with tempfile.TemporaryDirectory() as d:
            old, new = Path(d, "old"), Path(d, "new")
            for tree, req, ai in (
                    (old, "numpy>=2.0,<3\nccxt==4.5.90\n", "-r requirements.txt\n# a\nlightgbm==4.6.0\n"),
                    (new, "numpy>=2.4,<3\nccxt==4.5.90\n", "-r requirements-base.txt\n# a\nlightgbm==4.6.0\n")):
                write(tree / "freqtrade/freqtradebot.py", "same\n")
                write(tree / "requirements.txt", req)
                write(tree / "requirements-freqai.txt", ai)
                write(tree / "requirements-plot.txt", "plotly==6.0.0\n# old note\n" if tree is old
                      else "plotly==6.0.0\n# new note\n")
            u = E.upstream_surface(old, new, ["freqtradebot.py"])
            self.assertEqual(u["requirements_files"], {"requirements-freqai.txt": "CHANGED",
                                                       "requirements-plot.txt": "CHANGED",
                                                       "requirements.txt": "CHANGED"})
            self.assertEqual(u["dependencies"], [dict(
                file="requirements.txt", name="numpy", old=">=2.0,<3", new=">=2.4,<3",
                exact_pins=False, major_moved=None)])
            self.assertEqual(u["major_moves"], [])
            gaps = {g["file"]: g for g in u["requirements_unparsed_changes"]}
            self.assertEqual(gaps["requirements-freqai.txt"]["lines"],
                             ["-r requirements-base.txt", "-r requirements.txt"])
            self.assertEqual(gaps["requirements-plot.txt"]["lines"], [])
            self.assertNotIn("requirements.txt", gaps)

    def test_tree_without_package_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                E.upstream_surface(Path(d, "nope"), Path(d, "nope2"), [])

    def test_pinned_set_read_from_account_native_client_without_import(self):
        pins = E._pinned_sdk_files(ROOT)
        self.assertIn("freqtradebot.py", pins)
        self.assertIn("persistence/trade_model.py", pins)
        self.assertEqual(len(pins), 9)

    def test_cli_emits_json_and_refuses_one_sided_source(self):
        tool = str(ROOT / "tools/engine_upgrade_inventory.py")
        out = subprocess.run([sys.executable, "-I", tool, "--new", "2026.11"],
                             capture_output=True, text=True, check=True)
        data = json.loads(out.stdout)
        self.assertEqual(data["schema"], "QF_ENGINE_UPGRADE_INVENTORY_V2")
        self.assertEqual(data["upstream"], "NOT_REQUESTED")
        one = subprocess.run([sys.executable, "-I", tool, "--old-src", "/tmp"],
                             capture_output=True, text=True)
        self.assertEqual(one.returncode, 2)
        self.assertIn("must be given together", one.stderr)


if __name__ == "__main__":
    unittest.main()
