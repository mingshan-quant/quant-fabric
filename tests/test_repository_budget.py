"""Fixed offline positive/negative PR fixtures; no real secrets or business imports."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import copy
from datetime import datetime, timezone
from unittest.mock import patch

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

    def test_only_exact_local01_freeze_sql_source_is_allowed(self):
        name = "deploy/r55_local01_new_writes_freeze.sql"
        self.assertTrue(self.run_case({name: b"-- fixed public migration source\nSELECT 1;\n"})["ok"])
        for other in ("deploy/other.sql", "deploy/R55_local01_new_writes_freeze.sql",
                      "deploy/r55_local01_new_writes_freeze.SQL", "tools/r55_local01_new_writes_freeze.sql"):
            with self.subTest(path=other):
                self.assertIn("type_not_allowed", self.codes(self.run_case({other: b"SELECT 1;\n"})))
        altered = copy.deepcopy(POLICY)
        altered["extensions"].append(".sql")
        with self.assertRaisesRegex(ValueError, "policy_allowlist_boundary"):
            budget.validate_policy(altered)

    def test_fixed_freeze_sql_keeps_size_secret_binary_and_mode_checks(self):
        name = "deploy/r55_local01_new_writes_freeze.sql"
        cases = ((b"x" * (POLICY["max_file_bytes"] + 1), "file_byte_cap"),
                 (("-----BEGIN " + "PRIVATE KEY-----").encode(), "possible_secret"),
                 (b"SELECT 1;\0", "bom_or_binary"), (b"\xff", "non_utf8_artifact"))
        for raw, code in cases:
            with self.subTest(code=code):
                self.assertIn(code, self.codes(self.run_case({name: raw})))
        self.assertIn("non_regular_git_entry", self.codes(
            self.run_case({name: b"target"}, modes={name: "120000"})))

    def test_two_exact_startup_templates_only_and_expiry(self):
        stamp=datetime(2026,10,24,tzinfo=timezone.utc)
        original=budget.startup_type_allowed
        with patch.object(budget,'startup_type_allowed',side_effect=lambda n,p:original(n,p,stamp)):
            for name in budget.FIXED_STARTUP_TYPES:
                self.assertTrue(self.run_case({name:b'rem SYNTHETIC\n'})['ok'])
                self.assertIn('file_byte_cap',self.codes(self.run_case({name:b'x'*1025})))
            for name in ('producer/other.cmd','adapters/windows/runner/other.vbs',
                         'adapters/windows/runner/LOOP_ONCE.cmd'):
                self.assertIn('type_not_allowed',self.codes(self.run_case({name:b'SYNTHETIC'})))
        for name in budget.FIXED_STARTUP_TYPES:
            self.assertFalse(original(name,POLICY,datetime(2026,11,7,tzinfo=timezone.utc)))
        changed=copy.deepcopy(POLICY);changed['fixed_startup_types']['files']['producer/other.cmd']=1024
        with self.assertRaisesRegex(ValueError,'fixed_startup_type_boundary'):
            budget.validate_policy(changed)

    def test_startup_templates_still_reject_secrets_binary_and_symlinks(self):
        name=next(iter(budget.FIXED_STARTUP_TYPES))
        self.assertIn('bom_or_binary',self.codes(self.run_case({name:b'\0SYNTHETIC'})))
        secret=('-----BEGIN '+'PRIVATE KEY-----').encode()
        self.assertIn('possible_secret',self.codes(self.run_case({name:secret})))
        self.assertIn('non_regular_git_entry',self.codes(self.run_case({name:b'target'},modes={name:'120000'})))

    def test_owner_pipeline_definition_is_narrow_and_capped(self):
        self.assertTrue(self.run_case({"PIPELINE.md": b"# Stations\n"})["ok"])
        self.assertIn("file_byte_cap", self.codes(self.run_case({"PIPELINE.md": b"#\n" * 1501})))
        self.assertIn("path_not_allowed", self.codes(self.run_case({"PIPELINE_2.md": b"second authority"})))
        altered = copy.deepcopy(POLICY)
        altered["entry_caps"]["PIPELINE.md"] = 3001
        with self.assertRaises(ValueError):
            budget.evaluate({}, {}, [], lambda _: b"", altered)

    def test_explicit_producer_executor_roots_keep_all_other_boundaries(self):
        for name in ("producer/contract_v1.py", "executor/intake_v1.py"):
            self.assertTrue(self.run_case({name: b"# small public source\n"})["ok"])
        for name in ("producer/id_ed25519", "executor/14_ledgers/state.json", "producer/package.zip"):
            self.assertFalse(self.run_case({name: b"SYNTHETIC rejected artifact"})["ok"])

    def test_both_common_entry_points_positive_and_bounded(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            data = (ROOT / name).read_bytes()
            self.assertLessEqual(len(data), 2048)
            self.assertTrue(self.run_case({name: data})["ok"])

    def test_missing_root_authority_navigation_negative(self):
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

    def test_extra_entry_caps_cannot_raise_global_document_or_core_limits(self):
        for name, cap in (("tools/large.py", 300000), ("docs/note.MD", 32769),
                          ("SOP.md", 16385)):
            altered = copy.deepcopy(POLICY)
            altered["entry_caps"][name] = cap
            with self.subTest(name=name), self.assertRaises(ValueError):
                budget.evaluate({}, {"tools/large.py": {"mode": "100644", "bytes": 270000}},
                                ["tools/large.py"], lambda _: b"#\n" * 135000, altered)
        altered = copy.deepcopy(POLICY)
        del altered["entry_caps"]["SOP.md"]
        with self.assertRaises(ValueError):
            budget.evaluate({}, {}, [], lambda _: b"", altered)

    def test_extra_entry_caps_can_tighten_without_reading_oversize(self):
        altered = copy.deepcopy(POLICY)
        altered["entry_caps"]["tools/public.py"] = 32
        for size, expected in ((32, True), (33, False)):
            calls = []
            result = budget.evaluate({}, {"tools/public.py": {"mode": "100644", "bytes": size}},
                                     ["tools/public.py"], lambda n: calls.append(n) or b"#" * size, altered)
            self.assertEqual(result["ok"], expected)
            self.assertEqual(bool(calls), expected)

    def test_path_allowlists_cannot_expand_or_accept_malformed_tables(self):
        cases = (("allowed_roots", POLICY["allowed_roots"] + ["private_store"]),
                 ("allowed_root_files", POLICY["allowed_root_files"] + ["private.json"]),
                 ("allowed_roots", "runtime"), ("allowed_roots", ["runtime", 1]),
                 ("allowed_roots", ["runtime", "runtime"]))
        for field, value in cases:
            altered = copy.deepcopy(POLICY); altered[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                budget.evaluate({}, {"private_store/value.json": {"mode": "100644", "bytes": 2}},
                                ["private_store/value.json"], lambda _: b"{}", altered)

    def test_casefold_docs_root_counts_uppercase_md_and_retains_22_old_debt(self):
        old = {"docs/old%02d.md" % i: b"historical" for i in range(22)}
        unchanged = self.run_case({"tools/public.py": b"pass\n"}, old)
        self.assertTrue(unchanged["ok"])
        self.assertEqual(unchanged["docs_root_navigation_after"], 22)
        self.assertEqual(unchanged["legacy_root_navigation_debt"], 10)
        for name in ("docs/new.MD", "docs/new.Md", "Docs/new.md"):
            with self.subTest(name=name):
                result = self.run_case({name: b"new"}, old)
                self.assertFalse(result["ok"])
                self.assertEqual(result["docs_root_navigation_before"], 22)
                self.assertEqual(result["docs_root_navigation_after"], 23)
                self.assertEqual(result["legacy_root_navigation_debt"], 11)
                self.assertIn("new_root_navigation_over_budget", self.codes(result))

    def test_casefold_rejects_windows_live_ledger_and_state_aliases(self):
        for name in ("runtime/OUTBOX/a.json", "runtime/ACTIVE_TASK_STATE.JSON",
                     "runtime/14_LEDGERS/a.json", "runtime/Worker_Node_Credentials.JSON",
                     "runtime/.ENV", "runtime/ID_ED25519"):
            with self.subTest(name=name):
                result = self.run_case({name: b"{}"})
                self.assertFalse(result["ok"])
                self.assertIn("sensitive_or_live_state_path", self.codes(result))

    def test_case_alias_collisions_cover_files_and_parent_directories(self):
        old = {"tools/public.py": b"pass\n"}
        for name in ("tools/PUBLIC.py", "Tools/other.py"):
            with self.subTest(name=name):
                self.assertIn("case_alias_collision", self.codes(self.run_case({name: b"pass\n"}, old)))
        self.assertTrue(self.run_case({"tools/public.py": b"# revised public source\n"}, old)["ok"])

    def test_portable_ascii_posix_contract_rejects_noncanonical_aliases(self):
        for name in ("runtime\\OUTBOX\\a.json", "runtime/ＯＵＴＢＯＸ/a.json",
                     "runtime/OUTBO\u0301X/a.json", "runtime/OUTBOX./a.json"):
            with self.subTest(name=name):
                self.assertIn("unsafe_path", self.codes(self.run_case({name: b"{}"})))
        self.assertTrue(self.run_case({"runtime/public_data.json": b'{"public":true}'})["ok"])

    def test_core_caps_apply_to_case_aliases_without_existing_collision(self):
        for name, size in (("agents.MD", 2049), ("claude.MD", 2049),
                           ("DOCS/current_STATE.MD", 1025),
                           ("sop.MD", 16385)):
            with self.subTest(name=name):
                self.assertIn("file_byte_cap", self.codes(self.run_case({name: b"#" * size})))

    def test_unquoted_env_and_quoted_json_sensitive_values_are_redacted(self):
        fake = "q" * 32
        samples = ("WORKER_API_TOKEN=" + fake + "\n", "export WORKER_API_TOKEN=" + fake + " # local\n",
                   'worker_api_token="' + fake + '"\n', '{"worker_api_token":"' + fake + '"}')
        for text in samples:
            with self.subTest(format=text[:20]):
                result = self.run_case({".env.example": text.encode()})
                self.assertIn("possible_secret", self.codes(result))
                self.assertNotIn(fake, json.dumps(result))
        for text in ("WORKER_API_TOKEN=${WORKER_API_TOKEN}\n", "WORKER_API_TOKEN=<local-only>\n",
                     "WORKER_API_TOKEN=\n", "WORKER_API_TOKEN=UNKNOWN\n"):
            self.assertTrue(self.run_case({".env.example": text.encode()})["ok"])

    def test_existing_audit_fields_keep_unproven_drive_and_required_checks(self):
        result = self.run_case({"tools/public.py": b"pass\n"})
        for name in ("untouched_history_secret_scanned", "drive_gate_enforced",
                     "github_required_check_setting_verified", "semantic_review_or_deployment_accepted"):
            self.assertIs(result[name], False)
        self.assertEqual(result["drive_02_view_count"], "UNKNOWN")
        self.assertTrue(result["current_sop_counted_separately"])


if __name__ == "__main__":
    unittest.main()
