import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import engine_upgrade_inventory as E  # noqa: E402


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class RepositoryGates(unittest.TestCase):
    def test_counts_branches_not_comments_tests_or_plain_mentions(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write(root / "executor/a.py", "\n".join([
                "if v == '2026.10':",
                "need(v in ('2026.9', '2026.10'), 'x')",
                "ok = '2026.11' != v",
                "# if v == '2026.10': comment only",
                "doc = 'Freqtrade 2026.10 returns early'",
                "MAP = {'2026.10': A, '2026.11': B}",
            ]))
            write(root / "tests/test_a.py", "assert v == '2026.10'\n")
            write(root / "producer/b.py", "accepted = ('2026.9', '2026.10', '2026.11') if m else ()\n")
            r = E.repository_gates(root, "2026.11")
            lines = [(g["file"], g["line"]) for g in r["gates"]]
            # Line 6 is an acceptance map; the acceptance tuple in b.py gates via `in accepted`.
            self.assertEqual(lines, [("executor/a.py", 1), ("executor/a.py", 2),
                                     ("executor/a.py", 3), ("executor/a.py", 6),
                                     ("producer/b.py", 1)])
            self.assertEqual(r["files"], 2)
            self.assertEqual(r["open_for_new"], 2)  # lines 1 and 2 never name 2026.11

    def test_main_repository_inventory_runs_and_is_nonempty(self):
        r = E.repository_gates(ROOT, "2026.11")
        self.assertGreater(r["branch_lines"], 0)
        self.assertTrue(any(g["file"] == "executor/intake_v1.py" for g in r["gates"]))


class UpstreamSurface(unittest.TestCase):
    def test_reports_changed_pins_unpinned_callee_and_major_moves(self):
        with tempfile.TemporaryDirectory() as d:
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
            u = E.upstream_surface(old, new, ["freqtradebot.py", "persistence/trade_model.py",
                                              "wallets.py"])
            self.assertEqual(u["pinned_sdk"], {"freqtradebot.py": "same",
                                               "persistence/trade_model.py": "CHANGED",
                                               "wallets.py": "MISSING"})
            self.assertEqual(u["unpinned_callees"]["exchange/exchange_utils.py"]["status"], "CHANGED")
            self.assertEqual(u["major_moves"], ["python-dateutil"])
            self.assertEqual([x["name"] for x in u["dependencies"]], ["ccxt", "python-dateutil"])

    def test_pinned_set_read_from_account_native_client_without_import(self):
        pins = E._pinned_sdk_files(ROOT)
        self.assertIn("freqtradebot.py", pins)
        self.assertIn("persistence/trade_model.py", pins)
        self.assertEqual(len(pins), 9)

    def test_cli_emits_json(self):
        out = subprocess.run([sys.executable, "-I", str(ROOT / "tools/engine_upgrade_inventory.py"),
                              "--new", "2026.11"], capture_output=True, text=True, check=True)
        data = json.loads(out.stdout)
        self.assertEqual(data["schema"], "QF_ENGINE_UPGRADE_INVENTORY_V1")
        self.assertNotIn("upstream", data)


if __name__ == "__main__":
    unittest.main()
