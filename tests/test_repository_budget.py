"""Fixed offline positive/negative PR fixtures; no real secrets or business imports."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import copy

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("budget_under_test", ROOT / "tools/check_repository_budget.py")
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)
POLICY = json.loads((ROOT / "governance/git-file-policy.json").read_bytes())


class RepositoryBudget(unittest.TestCase):
    def run_case(self, added, base=None, modes=None):
        original = base or {}
        blobs = dict(original)
        blobs.update(added)
        before = {p: {"mode": "100644", "bytes": len(v)} for p, v in original.items()}
        head = {p: {"mode": (modes or {}).get(p, "100644"), "bytes": len(v)} for p, v in blobs.items()}
        return budget.evaluate(before, head, added, blobs.__getitem__, POLICY)

    def codes(self, result):
        return {x["code"] for x in result["issues"]}

    def test_small_source_positive(self):
        self.assertTrue(self.run_case({"tools/example.py": b"print('public source')\n"})["ok"])

    def test_both_common_entry_points_positive_and_bounded(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            data = (ROOT / name).read_bytes()
            self.assertLessEqual(len(data), 2048)
            self.assertTrue(self.run_case({name: data})["ok"])

    def test_missing_fixed_authority_negative(self):
        self.assertIn("shared_entry_authority", self.codes(self.run_case({"CLAUDE.md": b"not an authority"})))

    def test_new_root_numbered_or_letter_status_names_negative(self):
        for name in ("WORKER214.md", "ROOT342.md", "K_status.md", "M_source.md"):
            with self.subTest(name=name):
                self.assertIn("new_root_status_name", self.codes(self.run_case({"docs/" + name: b"status"})))

    def test_unchanged_legacy_overage_is_reported_without_false_pass(self):
        old = {"docs/old%02d.md" % i: b"historical" for i in range(13)}
        result = self.run_case({"tools/example.py": b"pass\n"}, old)
        self.assertTrue(result["ok"])
        self.assertEqual(result["legacy_root_navigation_debt"], 1)
        self.assertFalse(result["untouched_history_secret_scanned"])

    def test_new_root_navigation_cannot_increase_legacy_overage(self):
        old = {"docs/old%02d.md" % i: b"historical" for i in range(13)}
        self.assertIn("new_root_navigation_over_budget", self.codes(self.run_case({"docs/new.md": b"new"}, old)))

    def test_supplement_below_root_positive(self):
        self.assertTrue(self.run_case({"docs/ops/source-note.md": b"public source reference"})["ok"])

    def test_binary_archive_negative(self):
        self.assertIn("type_not_allowed", self.codes(self.run_case({"evidence/package.zip": b"PK\x00\x01"})))

    def test_inline_bulk_negative(self):
        self.assertIn("bulk_inline_payload", self.codes(self.run_case({"evidence/package.json": b'A' * 2050})))

    def test_fake_secret_formats_are_detected_without_values_in_report(self):
        fake = "gh" + "p_" + "X" * 32
        result = self.run_case({"tools/leak.py": ("credential = '" + fake + "'\n").encode()})
        self.assertIn("possible_secret", self.codes(result))
        self.assertNotIn(fake, json.dumps(result))
        for fake2 in ("-----BEGIN " + "PRIVATE KEY-----", "Bearer " + "a" * 30,
                      'worker_api_token = "' + "b" * 32 + '"'):
            self.assertIn("possible_secret", self.codes(self.run_case({"tools/leak.py": fake2.encode()})))

    def test_live_ledger_and_secret_paths_negative(self):
        for p in ("runtime/14_ledgers/day.json", "runtime/outbox/a.json", "runtime/active_task_state.json", "deploy/.env"):
            self.assertIn("sensitive_or_live_state_path", self.codes(self.run_case({p: b"{}"})))

    def test_path_traversal_and_unknown_root_negative(self):
        self.assertIn("unsafe_path", self.codes(self.run_case({"../outside.py": b"pass"})))
        self.assertIn("path_not_allowed", self.codes(self.run_case({"unknown/new.py": b"pass"})))

    def test_symlink_entry_not_read(self):
        result = self.run_case({"tools/link.py": b"target"}, modes={"tools/link.py": "120000"})
        self.assertIn("non_regular_git_entry", self.codes(result))
        self.assertEqual(result["checked"], [])

    def test_oversize_entry_not_read(self):
        before, head = {}, {"AGENTS.md": {"mode": "100644", "bytes": 2049}}
        def fail_reader(_):
            raise AssertionError("oversize read")
        result = budget.evaluate(before, head, ["AGENTS.md"], fail_reader, POLICY)
        self.assertIn("file_byte_cap", self.codes(result))

    def test_non_utf8_bom_negative(self):
        self.assertIn("non_utf8_artifact", self.codes(self.run_case({"tools/bad.py": b"\xff"})))
        self.assertIn("bom_or_binary", self.codes(self.run_case({"tools/bad.py": b"\xef\xbb\xbfpass"})))

    def test_changed_file_count_and_total_bytes_negative(self):
        added = {"tools/x%d.py" % i: b"pass" for i in range(81)}
        self.assertIn("changed_file_count", self.codes(self.run_case(added)))
        added = {"tools/x%d.py" % i: b"#" + b"x\n" * 120000 for i in range(9)}
        self.assertIn("changed_byte_cap", self.codes(self.run_case(added)))

    def test_deletion_does_not_read_original(self):
        base = {"docs/old.md": {"mode": "100644", "bytes": 10}}
        result = budget.evaluate(base, {}, ["docs/old.md"], lambda _: self.fail("deleted read"), POLICY)
        self.assertTrue(result["ok"])

    def test_policy_only_ceiling_or_artifact_weakening_negative(self):
        for key, value in (("max_root_navigation", 13), ("max_runtime_views", 5),
                           ("max_file_bytes", 262145), ("extensions", [".zip"]),
                           ("new_root_doc_name_pattern", "never-match")):
            altered = copy.deepcopy(POLICY); altered[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                budget.evaluate({}, {}, [], lambda _: b"", altered)

    def test_policy_only_entry_cap_weakening_negative(self):
        altered = copy.deepcopy(POLICY)
        altered["entry_caps"]["CLAUDE.md"] = 2049
        with self.assertRaises(ValueError):
            budget.evaluate({}, {}, [], lambda _: b"", altered)

    def test_git_cli_exit_status_and_redacted_failure(self):
        with tempfile.TemporaryDirectory(prefix="qf-budget-fixture-") as d:
            root = Path(d)
            def git(*args):
                return subprocess.run(["git", "-C", d, *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()
            git("init", "-q")
            git("config", "user.name", "Budget fixture")
            git("config", "user.email", "fixture@example.invalid")
            (root / "governance").mkdir()
            (root / "governance/git-file-policy.json").write_text(json.dumps(POLICY))
            git("add", "."); git("commit", "-qm", "fixture base")
            base = git("rev-parse", "HEAD")
            (root / "tools").mkdir(); (root / "tools/public.py").write_text("pass\n")
            git("add", "."); git("commit", "-qm", "positive")
            good = git("rev-parse", "HEAD")
            command = ["python3", "-I", "-B", "-S", str(ROOT / "tools/check_repository_budget.py"), "--root", d, "--base", base, "--head", good]
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 0, result.stdout)
            fake = "gh" + "p_" + "X" * 32
            (root / "tools/public.py").write_text(fake)
            git("add", "."); git("commit", "-qm", "negative")
            command[-1] = git("rev-parse", "HEAD")
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn(fake.encode(), result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
