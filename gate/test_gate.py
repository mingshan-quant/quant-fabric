"""Isolated verdict and approval checks for the gate. No live GitHub access."""
import io
import json
from pathlib import Path
import sys
import tarfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import MAIN_ACTOR, Snapshot, assess, changes, independent, overlay_tests, platform_changes, unpack
from github import REPOSITORY
from policy import choose_tests, compare_results, parse_results, read_policy, review_reasons


POLICY = {"version": 1, "suites": ["tests/test_flow.py"],
          "test_roots": ["tests", "gate"], "passive": ["README.md", "**/README.md"],
          "protected": ["executor/**", "gate/**", "GOALS.md", ".claude/**", "governance/**"]}
BASE = "a" * 40
HEAD = "b" * 40


def snapshot(files):
    return Snapshot(files, dict.fromkeys(files, 0o444))


def classify(old, new, changed):
    return review_reasons(POLICY, old, new, changed,
                          base_modes=snapshot(old).modes, head_modes=snapshot(new).modes)


def comment(comment_id, *, decision="GO", app_id=1236702, head=HEAD, edited=False):
    return {
        "id": comment_id, "user": {"id": 265014452},
        "performed_via_github_app": {"id": app_id, "slug": "claude"},
        "issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/100",
        "created_at": "1", "updated_at": "2" if edited else "1",
        "body": (f"Fabric Gate Review v1\nPR: {REPOSITORY}#100\nBase: {BASE}\nHead: {head}\n"
                 f"Decision: {decision}\nIndependent: yes\nSession: https://claude.ai/code/session_001"),
    }


class Client:
    def __init__(self, comments, author=MAIN_ACTOR, verified=True):
        self.comments = comments
        self.author = author
        self.verified = verified

    def listing(self, endpoint):
        if endpoint.endswith("commits"):
            return iter([{"sha": HEAD, "author": {"id": self.author},
                          "commit": {"verification": {"verified": self.verified}}}])
        return iter(self.comments)


class Gate(unittest.TestCase):
    def test_protected_base_mandates_real_suite_and_dynamic_new_suite(self):
        raw = json.dumps(POLICY).encode()
        read_policy(raw)
        previous = {"tests/test_flow.py": b"fixture"}
        current = {**previous, "tests/test_new.py": b"new"}
        self.assertEqual(choose_tests(POLICY, previous, current, {"tests/test_new.py"}),
                         (["tests/test_flow.py"], ["tests/test_flow.py", "tests/test_new.py"]))
        self.assertTrue(classify(previous, current, {"tests/test_new.py"}))

    def test_plain_python_dependency_closure_handles_relative_and_flat_imports(self):
        old = {"executor/main.py": b"from .router import route",
               "executor/router.py": b"import accounting",
               "components/accounting.py": b"from components.pay import capital",
               "components/pay.py": b"capital = 1"}
        new = {**old, "components/pay.py": b"capital = 0"}
        choices = classify(old, new, {"components/pay.py"})
        self.assertEqual(choices, ["protected Python dependencies: components/pay.py"])

    def test_literal_late_import_is_classified_as_a_protected_dependency(self):
        old = {"executor/main.py": b'load_module("components/token.py")',
               "components/token.py": b"version = 1"}
        new = {**old, "components/token.py": b"version = 2"}
        self.assertTrue(classify(old, new, {"components/token.py"}))

    def test_code_extensions_build_files_and_unrecognized_paths_need_review(self):
        for path in ("flow.py", "flow.pyc", "flow.pyo", "flow.so", "flow.pyd", "initial.pth",
                     "__pycache__/flow.cpython-39.pyc", "Makefile", "entry.sh", "package.json",
                     "research/input.unknown", "docs/other.md", ".gitattributes"):
            with self.subTest(path=path):
                self.assertTrue(classify({path: b"old"}, {path: b"new"}, {path}))

    def test_only_existing_non_executable_passive_markdown_edits_are_ordinary(self):
        path = "component/README.md"
        previous, current = {path: b"old text"}, {path: b"new text"}
        self.assertFalse(classify(previous, current, {path}))
        self.assertTrue(classify({}, current, {path}))
        self.assertTrue(classify(previous, {}, {path}))
        self.assertTrue(review_reasons(POLICY, previous, current, {path},
                                       base_modes={path: 0o444}, head_modes={path: 0o555}))

    def test_protected_approval_and_rules_paths_override_markdown_scope(self):
        for path in (".claude/README.md", "governance/README.md", "gate/README.md", "executor/README.md"):
            with self.subTest(path=path):
                self.assertTrue(classify({path: b"old"}, {path: b"new"}, {path}))

    def test_github_file_list_must_be_complete_and_match_archive_diff(self):
        readme = "README.md"
        previous = snapshot({"gate/policy.json": json.dumps(POLICY).encode(), readme: b"old"})
        current = snapshot({**previous.files, readme: b"new"})
        with self.assertRaisesRegex(ValueError, "isolated archive changes disagree"):
            assess(None, {}, BASE, HEAD, previous, current, expected_paths={readme, ".gitattributes"})

        class FilesClient:
            def listing(self, _):
                return iter([{"filename": "new/README.md", "previous_filename": "old/README.md",
                              "status": "renamed"}])

        with self.assertRaisesRegex(ValueError, "complete PR file list"):
            platform_changes(FilesClient(), {"number": 1, "changed_files": 2})
        self.assertEqual(platform_changes(FilesClient(), {"number": 1, "changed_files": 1}),
                         {"old/README.md", "new/README.md"})

    def test_deleting_or_weakening_old_fixture_keeps_old_case_in_primary_job(self):
        unit = "tests/test_flow.py"
        base, head = snapshot({unit: b"original", "fixture.py": b"base"}), snapshot({"fixture.py": b"head"})
        frozen = overlay_tests(POLICY, base, head)
        self.assertEqual(frozen.files, {unit: b"original", "fixture.py": b"head"})
        self.assertEqual(changes(base, head), {unit, "fixture.py"})
        self.assertTrue(classify(base.files, head.files, {unit}))

    def test_review_cannot_make_regressed_protected_case_pass(self):
        failures, removed = compare_results({"test:case": "passed"}, {"test:case": "failed"},
                                            {"test:case": "passed"}, set(), True)
        self.assertTrue(failures)
        self.assertFalse(removed)

    def test_added_test_must_pass_and_removed_requires_independent_review(self):
        failures, removed = compare_results({"test:case": "passed"}, {"test:case": "passed"},
                                            {"new:case": "skipped"}, set(), False)
        self.assertEqual(removed, ["test:case"])
        self.assertEqual(len(failures), 2)

    def test_existing_failing_case_is_not_held_to_a_new_unrelated_standard(self):
        failures, removed = compare_results({"test:known": "failed"}, {"test:known": "failed"},
                                            {"test:known": "failed"}, set(), False)
        self.assertEqual((failures, removed), ([], []))

    def test_required_suite_cannot_report_zero_cases(self):
        with self.assertRaisesRegex(ValueError, "zero cases"):
            parse_results({"cases": {"tests/test_flow.py": {}}}, ["tests/test_flow.py"])

    def test_wrong_app_stale_head_and_modified_review_are_rejected(self):
        pull = {"number": 100, "user": {"id": MAIN_ACTOR}, "commits": 1}
        witnesses = [comment(1, app_id=1144995), comment(2, head="c" * 40), comment(3, edited=True)]
        self.assertIsNone(independent(Client(witnesses), pull, BASE, HEAD))

    def test_same_platform_user_cannot_review_its_own_pr_or_commits(self):
        pull = {"number": 100, "user": {"id": 265014452}, "commits": 1}
        self.assertIsNone(independent(Client([comment(1)]), pull, BASE, HEAD))
        pull["user"]["id"] = MAIN_ACTOR
        self.assertIsNone(independent(Client([comment(1)], author=265014452), pull, BASE, HEAD))
        self.assertIsNone(independent(Client([comment(1)], verified=False), pull, BASE, HEAD))

    def test_latest_exact_application_receipt_controls(self):
        pull = {"number": 100, "user": {"id": MAIN_ACTOR}, "commits": 1}
        self.assertEqual(independent(Client([comment(19), comment(20, head="c" * 40)]),
                                     pull, BASE, HEAD), 19)
        self.assertIsNone(independent(Client([comment(19), comment(20, decision="NO_GO")]),
                                      pull, BASE, HEAD))

    def test_archive_rejects_an_unexpected_member_type(self):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            entry = tarfile.TarInfo("source/link")
            entry.type = tarfile.SYMTYPE
            entry.linkname = "/somewhere"
            tar.addfile(entry)
        with self.assertRaisesRegex(ValueError, "regular archived files"):
            unpack(archive.getvalue())
