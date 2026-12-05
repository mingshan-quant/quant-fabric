"""Isolated verdict and approval checks for the gate. No live GitHub access."""
import io
import json
from pathlib import Path
import sys
import tarfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import MAIN_ACTOR, Snapshot, changes, independent, overlay_tests, unpack
from github import REPOSITORY
from policy import choose_tests, compare_results, parse_results, read_policy, review_reasons


POLICY = {"version": 1, "suites": ["tests/test_flow.py"],
          "test_roots": ["tests", "gate"], "protected": ["executor/**", "gate/**", "GOALS.md"]}
BASE = "a" * 40
HEAD = "b" * 40


def snapshot(files):
    return Snapshot(files, dict.fromkeys(files, 0o444))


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
        self.assertEqual(review_reasons(POLICY, previous, current, {"tests/test_new.py"}), [])

    def test_plain_python_dependency_closure_handles_relative_and_flat_imports(self):
        old = {"executor/main.py": b"from .router import route",
               "executor/router.py": b"import accounting",
               "components/accounting.py": b"from components.pay import capital",
               "components/pay.py": b"capital = 1"}
        new = {**old, "components/pay.py": b"capital = 0"}
        choices = review_reasons(POLICY, old, new, {"components/pay.py"})
        self.assertEqual(choices, ["protected Python dependencies: components/pay.py"])

    def test_literal_late_import_is_classified_as_a_protected_dependency(self):
        old = {"executor/main.py": b'load_module("components/token.py")',
               "components/token.py": b"version = 1"}
        new = {**old, "components/token.py": b"version = 2"}
        self.assertTrue(review_reasons(POLICY, old, new, {"components/token.py"}))

    def test_test_control_is_in_neither_ordinary_nor_unreviewed_scope(self):
        path = "research/results.py"
        old = {path: b"records = 0"}
        new = {path: b"import inspect\nrecords = 1"}
        self.assertEqual(review_reasons(POLICY, old, new, {path}),
                         ["test process controls touched: research/results.py"])

    def test_deleting_or_weakening_old_fixture_keeps_old_case_in_primary_job(self):
        unit = "tests/test_flow.py"
        base, head = snapshot({unit: b"original", "fixture.py": b"base"}), snapshot({"fixture.py": b"head"})
        frozen = overlay_tests(POLICY, base, head)
        self.assertEqual(frozen.files, {unit: b"original", "fixture.py": b"head"})
        self.assertEqual(changes(base, head), {unit, "fixture.py"})
        self.assertTrue(review_reasons(POLICY, base.files, head.files, {unit}))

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
