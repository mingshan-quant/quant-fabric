"""Fixed offline positive/negative PR fixtures; no real secrets or business imports."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import copy
from unittest.mock import patch

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
# New layout first, then the old-layout compatibility view (#1220).
BUDGET = next(ROOT / name for name in ("tools/repository_checks/check_repository_budget.py",
                                       "tools/check_repository_budget.py") if (ROOT / name).is_file())
POLICY_FILE = next(ROOT / name for name in ("tools/repository_budget/git-file-policy.json",
                                            "ops/repository_budget/git-file-policy.json") if (ROOT / name).is_file())
spec = importlib.util.spec_from_file_location("budget_under_test", BUDGET)
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)
POLICY = json.loads(POLICY_FILE.read_bytes())
SOP = "docs/operations/SOP.md"
PIPELINE = "docs/operations/PIPELINE.md"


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

    def test_bulk_retirement_does_not_block_bounded_active_delta(self):
        old = {"runtime/worker/old%03d.py" % i: {"mode": "100644", "bytes": 1} for i in range(100)}
        names = list(old) + ["tools/current.py"]
        head = {"tools/current.py": {"mode": "100644", "bytes": 5}}
        result = budget.evaluate(old, head, names, lambda _: b"pass\n", POLICY)
        self.assertTrue(result["ok"])
        self.assertEqual(result["changed_files"], 101)
        self.assertEqual(result["budgeted_changed_files"], 1)
        self.assertEqual(result["changed_bytes"], 5)

    def test_only_exact_local01_freeze_sql_source_is_allowed(self):
        name = "deploy/r55_local01_new_writes_freeze.sql"
        self.assertTrue(self.run_case({name: b"-- fixed public migration source\nSELECT 1;\n"})["ok"])
        relocated = "deploy/hub/migrations/r55_local01_new_writes_freeze.sql"
        self.assertTrue(self.run_case({relocated: b"SELECT 1;\n"})["ok"])
        for other in ("deploy/other.sql", "deploy/hub/migrations/other.sql", "deploy/R55_local01_new_writes_freeze.sql",
                      "deploy/r55_local01_new_writes_freeze.SQL", "tools/r55_local01_new_writes_freeze.sql"):
            with self.subTest(path=other):
                self.assertIn("type_not_allowed", self.codes(self.run_case({other: b"SELECT 1;\n"})))
        altered = copy.deepcopy(POLICY)
        altered["extensions"].append(".sql")
        with self.assertRaisesRegex(ValueError, "policy_allowlist_boundary"):
            budget.validate_policy(altered)

    def test_only_exact_readme_overview_svg_is_allowed_and_static(self):
        name = "docs/overview.svg"
        head = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">'
        ok = head + b'<style>#a{fill:#333}@keyframes k{to{opacity:1}}</style><defs><marker id="m"/></defs>' \
            b'<path d="M0 0" marker-end="url( #m )"/><text y="1"><tspan x="0">a</tspan></text></svg>\n'
        self.assertTrue(self.run_case({name: ok})["ok"])
        self.assertTrue(self.run_case({name: (ROOT / name).read_bytes()})["ok"])
        for other in ("docs/other.svg", "tools/overview.svg", "docs/Overview.svg", "docs/overview.png"):
            with self.subTest(path=other):
                self.assertIn("type_not_allowed", self.codes(self.run_case({other: ok})))
        bad = (b"plain harmless text\n",  # not XML: a text-pattern matcher would pass it
               b'<html xmlns="http://www.w3.org/1999/xhtml"><p>a</p></html>',  # wrong root
               b"<svg><text>no namespace</text></svg>",
               head + b'<script>x</script></svg>', head + b'<a href="https://x">a</a></svg>',
               head + b'<foreignObject><div/></foreignObject></svg>', head[:-1] + b' onload="x()"></svg>',
               head + b'<image href="javascript:x"/></svg>', head + b'<use href="#m"/></svg>',
               head + b'<path xmlns:x="http://www.w3.org/1999/xlink" x:href="#m"/></svg>',
               head + b'<rect style="fill:url(https://x/p)"/></svg>',
               head + b'<rect style=\'background-image:image-set("https://x/p" 1x)\'/></svg>',
               head + b'<style>rect{background-image:-webkit-image-set("/p" 1x)}</style></svg>',
               head + b'<style>rect{background-image:<text>image-set("/p" 1x)</text>}</style></svg>',
               head + b'<rect style="fill:url(#m) url(https://x/p)"/></svg>',
               head + b'<rect style="fill:url(/*comment*/https://x/p)"/></svg>',
               head + b'<style>@import "https://x/c.css";</style></svg>',
               head + b'<style>#a{background:u\\72l(x)}</style></svg>',
               b'<!DOCTYPE svg [<!ENTITY e "x">]>' + head + b'<text>&e;</text></svg>',
               b'<?xml-stylesheet href="https://x/c.css"?>' + head + b'</svg>',
               head + b'<g xmlns:h="http://www.w3.org/1999/xhtml"><h:div/></g></svg>')
        for case in bad:
            with self.subTest(content=case):
                self.assertIn("svg_not_static_subset", self.codes(self.run_case({name: case})))
        altered = copy.deepcopy(POLICY)
        altered["extensions"].append(".svg")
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

    def test_retired_startup_templates_are_not_allowed_types(self):
        for name in ('adapters/windows/runner/loop_once.cmd',
                     'adapters/windows/runner/run-loop-hidden.vbs',
                     'producer/other.cmd', 'adapters/windows/runner/LOOP_ONCE.cmd'):
            self.assertIn('type_not_allowed',self.codes(self.run_case({name:b'SYNTHETIC'})))

    def test_pipeline_entry_has_no_separate_prose_cap(self):
        self.assertTrue(self.run_case({PIPELINE: b"# Stations\n"})["ok"])
        self.assertTrue(self.run_case({PIPELINE: b"#\n" * 1501})["ok"])
        self.assertIn("path_not_allowed", self.codes(self.run_case({"PIPELINE_2.md": b"second authority"})))

    def test_actual_roots_and_rejection_of_retired_executor(self):
        for name in ("qf/data/contracts/signed_wire_v1.py", "qf/execution/intake_v1.py"):
            self.assertTrue(self.run_case({name: b"# small public source\n"})["ok"])
        retired = self.run_case({"producer/contract_v1.py": b"# small public source\n"})
        self.assertFalse(retired["ok"])
        self.assertIn("path_not_allowed", self.codes(retired))
        for name in ("executor/intake_v1.py", "producer/id_ed25519", "executor/14_ledgers/state.json", "producer/package.zip"):
            self.assertFalse(self.run_case({name: b"SYNTHETIC rejected artifact"})["ok"])

    def test_both_common_entry_points_positive_and_bounded(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            data = (ROOT / name).read_bytes()
            self.assertTrue(self.run_case({name: data})["ok"])

    def test_missing_root_authority_navigation_negative(self):
        self.assertIn("shared_entry_authority", self.codes(self.run_case({"CLAUDE.md": b"not an authority"})))
        # #1164 audit: a CLAUDE.md that only links AGENTS.md does not load it.
        linked = b"# Claude\nSee [AGENTS](AGENTS.md) and ROLES_SCOREBOARD.md.\n"
        self.assertIn("shared_entry_authority", self.codes(self.run_case({"CLAUDE.md": linked})))
        self.assertTrue(self.run_case({"CLAUDE.md": b"@AGENTS.md\n"})["ok"])
        self.assertIn("shared_entry_authority", self.codes(self.run_case({"CLAUDE.md": b"@AGENTS.md\n# other\n"})))
        # Codex loads only AGENTS.md: an entry page without the rules section leaves it without the rules.
        no_rules = (ROOT / "AGENTS.md").read_text(encoding="utf-8").split("\n## 硬护栏\n")[0].encode()
        self.assertIn("shared_entry_authority", self.codes(self.run_case({"AGENTS.md": no_rules})))

    def test_handbook_byte_limit_and_each_required_guard(self):
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        data = text.encode("utf-8")
        self.assertLessEqual(len(data), 8192)
        at_limit = data.ljust(8192, b" ")
        self.assertTrue(self.run_case({"AGENTS.md": at_limit})["ok"])
        self.assertIn("manual_byte_cap", self.codes(self.run_case({"AGENTS.md": at_limit + b" "})))
        for term in ("1400728485", "Hub 原账", "实盘开关", "资金上限", "密钥", "20% 回撤熔断",
                     "新策略最小额", "逐仓单向", "单写者", "签名制品"):
            with self.subTest(term=term):
                bad = text.replace(term, "").encode()
                self.assertIn("shared_entry_authority", self.codes(self.run_case({"AGENTS.md": bad})))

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
        before, head = {}, {"AGENTS.md": {"mode": "100644", "bytes": POLICY["max_file_bytes"]+1}}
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

    def test_archive_custody_skips_only_deltas_outside_all_three_roots(self):
        with patch.object(budget,'git',side_effect=AssertionError('archive lookup reached')) as git:
            self.assertEqual(budget.exact_archived_deletions(ROOT,'base','head',
                iter(('tools/current.py','docs/history.md','archive_elsewhere/old.py'))),set())
            git.assert_not_called()
            for root in budget.ARCHIVE_RETIREMENT_ROOTS:
                with self.subTest(root=root),self.assertRaisesRegex(AssertionError,'archive lookup reached'):
                    budget.exact_archived_deletions(ROOT,'base','head',iter((root+'/old.py',)))

    def test_policy_only_ceiling_or_artifact_weakening_negative(self):
        for key, value in (("max_root_navigation", 13),
                           ("max_file_bytes", 262145), ("extensions", [".zip"]),
                           ("new_root_doc_name_pattern", "never-match")):
            altered = copy.deepcopy(POLICY); altered[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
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
            command = ["python3", "-I", "-B", "-S", str(BUDGET), "--root", d, "--base", base, "--head", good]
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 0, result.stdout)
            fake = "gh" + "p_" + "X" * 32
            (root / "tools/public.py").write_text(fake)
            git("add", "."); git("commit", "-qm", "negative")
            command[-1] = git("rev-parse", "HEAD")
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn(fake.encode(), result.stdout + result.stderr)

    def test_new_policy_preferred_and_old_commits_still_read_legacy(self):
        with tempfile.TemporaryDirectory(prefix="qf-budget-policy-") as d:
            root = Path(d)
            def git(*args):
                return subprocess.check_output(["git", "-C", d, *args], stderr=subprocess.PIPE).decode().strip()
            git("init", "-q")
            git("config", "user.name", "Budget fixture")
            git("config", "user.email", "fixture@example.invalid")
            # This historical fixture uses two roots absent from the current project.
            (root / "layout.toml").write_text(
                'root=["layout.toml"]\nretiring_root=[]\n[lanes]\ngovernance={}\nops={}\n[retiring]\n')
            (root / "governance").mkdir()
            (root / "governance/git-file-policy.json").write_text(json.dumps(POLICY))
            git("add", "."); git("commit", "-qm", "legacy")
            base = git("rev-parse", "HEAD")
            (root / "ops/repository_budget").mkdir(parents=True)
            (root / "ops/repository_budget/git-file-policy.json").write_text(json.dumps(POLICY))
            (root / "governance/git-file-policy.json").write_text("invalid legacy")
            git("add", "."); git("commit", "-qm", "new policy")
            head = git("rev-parse", "HEAD")
            cmd = ["python3", "-I", "-B", "-S", str(BUDGET),
                   "--root", d, "--base", base, "--head", head]
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 0, result.stdout)
            # Presence of the new path must not silently fall back when malformed.
            (root / "ops/repository_budget/git-file-policy.json").write_text("invalid new")
            (root / "governance/git-file-policy.json").write_text(json.dumps(POLICY))
            git("add", "."); git("commit", "-qm", "invalid new policy")
            cmd[-1] = git("rev-parse", "HEAD")
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 1, result.stdout)

    def test_document_length_uses_shared_actual_blob_scan_boundary(self):
        for name,size in (("README.md",4097),(SOP,10001),(PIPELINE,3001),("docs/note.MD",32769)):
            with self.subTest(name=name):
                self.assertTrue(self.run_case({name:b"#"*size})["ok"])

    def test_responsibility_scope_reports_growth_without_blocking_or_approval(self):
        for name in ("AGENTS.md", "docs/operations/ROLES_SCOREBOARD.md", SOP, "CLAUDE.md", PIPELINE,
                     "docs/operations/GOALS.md",
                     "docs/GPT_REVIEW.md", "docs/CLAUDE_AUDIT.md", "docs/CLAUDE_FIELD_CHECK.md"):
            with self.subTest(name=name):
                raw = (ROOT / name).read_bytes()
                result = self.run_case({name: raw + b"\n"}, {name: raw})
                self.assertTrue(result["ok"], result["issues"])
                self.assertEqual(result["responsibility_budget"]["before_bytes"], len(raw))
                self.assertEqual(result["responsibility_budget"]["after_bytes"], len(raw) + 1)
                self.assertEqual(result["responsibility_budget"]["delta_bytes"], 1)
                self.assertFalse(result["responsibility_budget"]["enforced"])
                self.assertFalse(result["semantic_review_or_deployment_accepted"])

    def test_handoff_move_counts_both_sides(self):
        old, new = "agents/OPERATIONS.md", "docs/operations/SEAT_HANDOFF.md"
        data = b"handoff"
        row = {"mode": "100644", "bytes": len(data)}
        result = budget.evaluate({old: row}, {new: row}, [old, new], {new: data}.__getitem__, POLICY)
        self.assertTrue(result["ok"], result["issues"])
        totals = result["responsibility_budget"]
        self.assertEqual((totals["before_bytes"], totals["after_bytes"], totals["delta_bytes"]),
                         (len(data), len(data), 0))

    def test_operations_moves_count_both_paths_and_reject_root_reintroduction(self):
        for old in ("GOALS.md", "PIPELINE.md", "ROLES_SCOREBOARD.md", "SOP.md"):
            with self.subTest(page=old):
                new = "docs/operations/" + old
                data = (ROOT / new).read_bytes()
                row = {"mode": "100644", "bytes": len(data)}
                result = budget.evaluate({old: row}, {new: row}, [old, new], {new: data}.__getitem__, POLICY)
                self.assertTrue(result["ok"], result["issues"])
                totals = result["responsibility_budget"]
                self.assertEqual((totals["before_bytes"], totals["after_bytes"], totals["delta_bytes"]),
                                 (len(data), len(data), 0))
                self.assertIn("path_not_allowed", self.codes(self.run_case({old: data})))

    def test_goal_and_pipeline_moves_preserve_responsibility_bytes(self):
        for old in ("GOALS.md", "PIPELINE.md"):
            with self.subTest(page=old):
                new = "docs/operations/" + old
                data = "原文".encode()
                row = {"mode": "100644", "bytes": len(data)}
                result = budget.evaluate({old: row}, {new: row}, [old, new], {new: data}.__getitem__, POLICY)
                self.assertTrue(result["ok"], result["issues"])
                totals = result["responsibility_budget"]
                self.assertEqual((totals["before_bytes"], totals["after_bytes"], totals["delta_bytes"]),
                                 (len(data), len(data), 0))

    def test_responsibility_unchanged_reduction_and_equal_transfer(self):
        base = {SOP: b"first\n", "docs/GPT_REVIEW.md": b"second\n"}
        for added in ({}, {SOP: b"\n"},
                      {SOP: b"fir\n", "docs/GPT_REVIEW.md": b"second++\n"}):
            with self.subTest(added=added):
                result = self.run_case(added, base)
                self.assertTrue(result["ok"])
                self.assertLessEqual(result["responsibility_budget"]["delta_bytes"], 0)
                self.assertFalse(result["responsibility_budget"]["enforced"])
        result = budget.evaluate({"SOP.md": {"mode": "100644", "bytes": 6}}, {},
                                 ["SOP.md"], lambda _: self.fail("deleted read"), POLICY)
        self.assertTrue(result["ok"])
        self.assertEqual(result["responsibility_budget"]["delta_bytes"], -6)
        self.assertFalse(result["semantic_review_or_deployment_accepted"])

    def test_responsibility_uses_utf8_bytes_and_casefold_names(self):
        for name in (SOP, "docs/operations/sop.MD"):
            result = self.run_case({name: "中".encode()}, {name: b"x"})
            self.assertTrue(result["ok"], result["issues"])
            self.assertEqual(result["responsibility_budget"]["delta_bytes"], 2)

    def test_responsibility_growth_keeps_existing_failures(self):
        fake = "gh" + "p_" + "X" * 32
        result = self.run_case({SOP: b"new\n", "tools/leak.py": fake.encode()})
        self.assertEqual(self.codes(result), {"possible_secret"})
        self.assertNotIn(fake, json.dumps(result))
        self.assertGreater(result["responsibility_budget"]["delta_bytes"], 0)
        result = self.run_case({SOP: b"#\n" * (POLICY["max_file_bytes"] // 2 + 1)})
        self.assertIn("file_byte_cap", self.codes(result))

    def test_responsibility_cli_binds_observation_to_distinct_commits(self):
        with tempfile.TemporaryDirectory(prefix="qf-duty-budget-") as d:
            root = Path(d)
            def git(*args):
                return subprocess.check_output(["git", "-C", d, *args], stderr=subprocess.PIPE).decode().strip()
            git("init", "-q")
            git("config", "user.name", "Budget fixture")
            git("config", "user.email", "fixture@example.invalid")
            (root / "governance").mkdir()
            (root / "governance/git-file-policy.json").write_text(json.dumps(POLICY))
            (root / SOP).parent.mkdir(parents=True)
            (root / SOP).write_bytes(b"x")
            git("add", "."); git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (root / SOP).write_bytes("中".encode())
            git("add", "."); git("commit", "-qm", "positive byte delta")
            head = git("rev-parse", "HEAD")
            cmd = ["python3", "-I", "-B", "-S", str(BUDGET),
                   "--root", d, "--base", base, "--head", head]
            observed = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertNotEqual(base, head)
            self.assertEqual(observed.returncode, 0, observed.stdout)
            report = json.loads(observed.stdout)
            self.assertEqual((report["base_commit"], report["head_commit"]), (base, head))
            self.assertEqual(report["responsibility_budget"]["before_bytes"], 1)
            self.assertEqual(report["responsibility_budget"]["after_bytes"], 3)
            self.assertEqual(report["responsibility_budget"]["delta_bytes"], 2)
            self.assertFalse(report["responsibility_budget"]["enforced"])
            self.assertFalse(report["semantic_review_or_deployment_accepted"])

    def test_cli_counts_only_identical_moves_from_the_base_map_as_relocations(self):
        with tempfile.TemporaryDirectory(prefix="qf-layout-budget-") as d:
            root = Path(d)

            def git(*args):
                return subprocess.check_output(["git", "-C", d, *args], stderr=subprocess.PIPE).decode().strip()

            def write(name, text):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)

            git("init", "-q")
            git("config", "user.name", "Budget fixture")
            git("config", "user.email", "fixture@example.invalid")
            old, new = "executor/candidate.py", "qf/risk/candidate.py"
            old_policy, new_policy = (
                "ops/repository_budget/git-file-policy.json", "tools/repository_budget/git-file-policy.json",
            )
            approved = {"schema": 1, "rules": [{"from": old, "to": new}, {"from": old_policy, "to": new_policy}]}
            original = "# Existing content\n" * 20000
            write(old, original)
            write(old_policy, json.dumps(dict(POLICY, max_changed_files=1)))
            write("deploy/layout_map.json", json.dumps(approved))
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")

            def run_case(case):
                git("checkout", "-q", "--detach", base)
                for source, target in ((old, new), (old_policy, new_policy)):
                    (root / target).parent.mkdir(parents=True, exist_ok=True)
                    git("mv", source, target)
                write("README.md", "# Current navigation\n")
                if case == "content change":
                    write(new, original + "# additional content\n")
                elif case == "mode change":
                    (root / new).chmod(0o755)
                elif case == "duplicate source":
                    write(old, original)
                elif case == "changed map":
                    write("deploy/layout_map.json", json.dumps(dict(approved, source="candidate")))
                git("add", ".")
                git("commit", "-qm", case)
                head = git("rev-parse", "HEAD")
                cli = BUDGET
                result = subprocess.run(["python3", "-I", "-B", str(cli), "--root", d, "--base", base, "--head", head],
                                        capture_output=True)
                return result.returncode, json.loads(result.stdout)

            code, result = run_case("exact rename")
            self.assertEqual(code, 0, result)
            self.assertEqual(result["exact_layout_relocations"], 2)
            self.assertEqual(result["budgeted_changed_files"], 1)
            self.assertEqual(result["changed_bytes"], len("# Current navigation\n"))
            for case in ("content change", "mode change", "duplicate source", "changed map"):
                with self.subTest(case=case):
                    code, result = run_case(case)
                    self.assertEqual(code, 1, (case, result))
                    self.assertIn("file_byte_cap", self.codes(result))
                    self.assertIn("changed_file_count", self.codes(result))

    def test_path_allowlists_cannot_expand_or_accept_malformed_tables(self):
        cases = (("allowed_roots", ["private_store"]),
                 ("allowed_root_files", ["private.json"]),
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
        self.assertTrue(self.run_case({"qf/runtime/public_data.json": b'{"public":true}'})["ok"])
        retired = self.run_case({"runtime/public_data.json": b'{"public":true}'})
        self.assertFalse(retired["ok"])
        self.assertIn("path_not_allowed", self.codes(retired))

    def test_shared_blob_boundary_applies_to_case_aliases(self):
        for name in ("agents.MD","claude.MD","docs/note.MD","sop.MD","docs/operations/sop.MD"):
            with self.subTest(name=name):
                self.assertIn("file_byte_cap",self.codes(self.run_case({name:b"#"*(POLICY['max_file_bytes']+1)})))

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


class Retirement(unittest.TestCase):
 'Synthetic boundary fixtures only; actual archive stream receipt is separate.'
 def setUp(self):
  total=155865829;count=5077;q,rem=divmod(total,count)
  self.rows={f'evidence/item-{i}.json':('100644','blob',f'{i:040x}',q+(i<rem))for i in range(count)}
  self.tag=budget.ARCHIVE_RETIREMENT_COMMIT;self.before=dict(self.rows);self.after={}
 def bytes(self,rows):return b''.join((' '.join(map(str,row))+'\t'+name+'\0').encode()for name,row in sorted(rows.items()))
 def git(self,root,*args):
  if args[0]=='rev-parse':return (self.tag+'\n').encode()
  ref=args[4];return self.bytes(self.before if ref=='b'*40 else self.after if ref=='c'*40 else self.rows)
 def eligible(self):
  with patch.object(budget,'git',side_effect=self.git):return budget.exact_archived_deletions(Path('/synthetic'),'b'*40,'c'*40,self.before)
 def test_exact5077_immutable_archived_deletions_exempt_only_count(self):
  retired=self.eligible();self.assertEqual(len(retired),5077)
  base={n:{'mode':r[0],'bytes':r[3]}for n,r in self.before.items()}
  x=budget.evaluate(base,{},list(base),lambda n:self.fail('deleted source read'),POLICY,retired_paths=retired)
  self.assertTrue(x['ok']);self.assertEqual(x['changed_files'],5077);self.assertEqual(x['budgeted_changed_files'],0)
 def test_wrong_archive_ref_rejected(self):
  self.tag='d'*40
  with self.assertRaisesRegex(ValueError,'tag_identity'):self.eligible()
 def test_mutated_blob_same_size_rejected(self):
  n=next(iter(self.before));r=self.before[n];self.before[n]=(r[0],r[1],'f'*40,r[3])
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_mutated_mode_rejected(self):
  n=next(iter(self.before));r=self.before[n];self.before[n]=('120000',*r[1:])
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_partial_withdrawal_rejected(self):
  n=next(iter(self.before));self.after[n]=self.before[n]
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_extra_new_target_under_retired_root_rejected(self):
  self.after['evidence/new.json']=('100644','blob','f'*40,1)
  with self.assertRaisesRegex(ValueError,'exact_three_tree'):self.eligible()
 def test_nonretired_delete_cannot_be_claimed(self):
  with self.assertRaisesRegex(ValueError,'retirement_delta_scope'):
   budget.evaluate({'tools/current.py':{'mode':'100644','bytes':4}}, {}, ['tools/current.py'],lambda n:b'',POLICY,retired_paths={'tools/current.py'})
 def test_current_content_cap_and_secret_checks_survive(self):
  retired=self.eligible();base={n:{'mode':r[0],'bytes':r[3]}for n,r in self.before.items()}
  blob=('-----BEGIN '+'PRIVATE KEY-----').encode();head={'tools/current.py':{'mode':'100644','bytes':len(blob)}}
  x=budget.evaluate(base,head,list(base)+list(head),lambda n:blob,POLICY,retired_paths=retired)
  self.assertIn('possible_secret',{r['code']for r in x['issues']});self.assertEqual(x['budgeted_changed_files'],1)
  edits={f'tools/p{i}.py':{'mode':'100644','bytes':5}for i in range(81)}
  x=budget.evaluate(base,edits,list(base)+list(edits),lambda n:b'pass\n',POLICY,retired_paths=retired)
  self.assertIn('changed_file_count',{r['code']for r in x['issues']})
 def test_no_deletes_does_not_require_archive_tag(self):
  self.after=dict(self.before);self.tag='bad';self.assertEqual(self.eligible(),set())


if __name__ == "__main__":
    unittest.main()
