"""Offline integration coverage for attributable reviews and isolated job batches."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))
import check


BASE = "a" * 40
HEAD = "b" * 40
EARLIER = "c" * 40
NUMBER = 7
RUNTIME = ("runtime", {})


def bot(actor):
    return {"id": actor, "login": check.PUBLISHERS[actor][1], "type": "Bot"}


def user(actor):
    return {"databaseId": actor, "login": check.PUBLISHERS[actor][1]}


def receipt(family, number=1, *, base=BASE, head=HEAD, decision="GO", session=None):
    app_id, slug, _ = check.REVIEW_APPS[family]
    if session is None:
        session = ("https://claude.ai/code/session_001" if family == "claude"
                   else "https://chatgpt.com/codex/tasks/task_abc123")
    issued_at = "2026-12-05T14:30:00Z"
    return {
        "id": number, "node_id": f"platform-node-{number}", "user": {"id": check.SHARED_REVIEW_ACTOR},
        "performed_via_github_app": {"id": app_id, "slug": slug},
        "issue_url": f"https://api.github.com/repos/{check.REPOSITORY}/issues/{NUMBER}",
        "created_at": issued_at, "updated_at": issued_at,
        "body": (f"Fabric Gate Review v1\nPR: {check.REPOSITORY}#{NUMBER}\nBase: {base}\nHead: {head}\n"
                 f"Decision: {decision}\nIndependent: yes\nSession: {session}"),
    }


class Platform:
    def __init__(self, actor=check.MAIN_ACTOR):
        self.pull = {"number": NUMBER, "state": "open", "head": {"sha": HEAD},
                     "commits": 2, "user": bot(actor)}
        self.commits = [
            {"sha": sha, "author": bot(actor),
             "commit": {"verification": {"verified": True, "reason": "valid"}}}
            for sha in (EARLIER, HEAD)
        ]
        self.signed = {
            sha: {"oid": sha, "author": {"user": user(actor)},
                  "signature": {"isValid": True, "state": "VALID", "wasSignedByGitHub": True,
                                "signer": {"databaseId": 19864447, "login": "web-flow"}},
                  "authors": {"totalCount": 1, "pageInfo": {"hasNextPage": False},
                              "nodes": [{"user": user(actor)}]}}
            for sha in (EARLIER, HEAD)
        }
        self.comments = []
        self.comment_edits = {}
        self.posted = []
        self.previous = []

    def listing(self, endpoint):
        if endpoint == f"/pulls/{NUMBER}/commits":
            return iter(self.commits)
        if endpoint == f"/issues/{NUMBER}/comments":
            return iter(self.comments)
        raise AssertionError(endpoint)

    def api(self, method, endpoint, payload):
        assert (method, endpoint) == ("POST", "/graphql")
        node_id = payload["variables"].get("id")
        if node_id:
            source = next(row for row in self.comments if row["node_id"] == node_id)
            node = {"id": node_id, "fullDatabaseId": str(source["id"]), "body": source["body"],
                    "lastEditedAt": None, "includesCreatedEdit": False, "isMinimized": False,
                    "userContentEdits": {"totalCount": 0},
                    "issue": {"number": NUMBER, "repository": {"databaseId": check.REPOSITORY_ID}},
                    **self.comment_edits.get(node_id, {})}
            return {"data": {"node": node}}
        aliases = {f"c{key[3:]}": self.signed[sha]
                   for key, sha in payload["variables"].items() if key.startswith("oid")}
        return {"data": {"repository": {"databaseId": check.REPOSITORY_ID,
                                        "nameWithOwner": check.REPOSITORY, **aliases}}}

    def repo(self, method, endpoint, payload=None):
        if (method, endpoint) == ("GET", "/branches/main"):
            return {"protected": True, "commit": {"sha": BASE}}
        if (method, endpoint) == ("GET", f"/pulls/{NUMBER}"):
            return self.pull
        if method == "GET" and endpoint.startswith(f"/commits/{HEAD}/check-runs?"):
            return {"check_runs": self.previous}
        if (method, endpoint) == ("POST", "/check-runs"):
            self.posted.append(payload)
            return {"id": 17, "app": {"id": check.APP}, **payload}
        raise AssertionError((method, endpoint))

    def archive(self, head):
        assert head == HEAD
        return b"frozen archive"


def snapshots():
    policy = {"version": 1, "suites": ["tests/test_flow.py"],
              "test_roots": ["tests", "gate"], "passive": ["README.md"], "protected": ["gate/**"]}
    files = {"gate/policy.json": json.dumps(policy).encode(),
             "tests/test_flow.py": b"fixture", "gate/protected": b"old"}
    modes = dict.fromkeys(files, 0o444)
    return check.Snapshot(files, modes), check.Snapshot({**files, "gate/protected": b"new"}, modes)


def run_cases(tree, suites):
    return {f"{suite}:case": "passed" for suite in suites}, {}


class Identity(unittest.TestCase):
    def test_both_directions_require_opposite_performed_via_app(self):
        for actor, construction, reviewer in ((check.MAIN_ACTOR, "codex", "claude"),
                                               (check.CLAUDE_BOT, "claude", "codex")):
            with self.subTest(construction=construction):
                platform = Platform(actor)
                platform.comments = [receipt(construction, 2)]
                proof = check.review_evidence(platform, platform.pull, BASE, HEAD)
                self.assertEqual(proof["construction"], {"family": construction, "actors": [actor],
                                                         "commits": [EARLIER, HEAD]})
                self.assertIsNone(check.approval_id(proof))
                platform.comments.append(receipt(reviewer))
                proof = check.review_evidence(platform, platform.pull, BASE, HEAD)
                self.assertEqual(check.approval_id(proof), 1)
                self.assertEqual(proof["receipt"]["family"], reviewer)

    def test_latest_valid_exact_receipt_controls_with_platform_labels(self):
        platform = Platform()
        edited = receipt("claude", 3, decision="NO_GO")
        edited["updated_at"] = "2026-12-05T14:31:00Z"
        impersonation = receipt("claude", 4, decision="NO_GO")
        impersonation["performed_via_github_app"]["id"] = check.CODEX_APP
        platform.comments = [receipt("claude"), receipt("claude", 2, base=EARLIER), edited,
                             impersonation, receipt("claude", 5, head=EARLIER)]
        self.assertEqual(check.approval_id(check.review_evidence(platform, platform.pull, BASE, HEAD)), 1)
        platform.comments.append(receipt("claude", 6, decision="NO_GO"))
        proof = check.review_evidence(platform, platform.pull, BASE, HEAD)
        self.assertEqual(proof["receipt"]["decision"], "NO_GO")
        self.assertIsNone(check.approval_id(proof))

    def test_same_second_edit_or_graphql_body_mismatch_cannot_authorize(self):
        platform = Platform()
        platform.comments = [receipt("claude")]
        node_id = platform.comments[0]["node_id"]
        proof = check.review_evidence(platform, platform.pull, BASE, HEAD)
        self.assertEqual(check.approval_id(proof), 1)
        for alternate in (
                {"lastEditedAt": platform.comments[0]["created_at"], "userContentEdits": {"totalCount": 1}},
                {"body": "changed after REST read"},
                {"issue": {"number": NUMBER + 1, "repository": {"databaseId": check.REPOSITORY_ID}}}):
            platform.comment_edits[node_id] = alternate
            self.assertIsNone(check.approval_id(check.review_evidence(platform, platform.pull, BASE, HEAD)))

    def test_session_is_bounded_context_not_an_app_or_url_requirement(self):
        platform = Platform(check.CLAUDE_BOT)
        for session in ("Codex desktop 会话 2355", "ref-" + "x" * (check.MAX_SESSION_LENGTH - 4)):
            with self.subTest(session=session):
                platform.comments = [receipt("codex", session=session)]
                proof = check.review_evidence(platform, platform.pull, BASE, HEAD)
                self.assertEqual(check.approval_id(proof), 1)
        for session in ("", "  ", "x" * (check.MAX_SESSION_LENGTH + 1), "one\ntwo", "one\ttwo"):
            with self.subTest(invalid=session):
                platform.comments = [receipt("codex", session=session)]
                self.assertIsNone(check.approval_id(check.review_evidence(platform, platform.pull, BASE, HEAD)))
        platform.comments = [receipt("claude", session="Codex desktop 会话 2355")]
        self.assertIsNone(check.approval_id(check.review_evidence(platform, platform.pull, BASE, HEAD)))

    def test_each_construction_input_must_be_dedicated_signed_and_complete(self):
        failures = (
            lambda p: p.pull.update(user={"id": check.SHARED_REVIEW_ACTOR, "login": "owner", "type": "User"}),
            lambda p: p.pull.update(commits=3),
            lambda p: p.commits.reverse(),
            lambda p: p.commits[0].update(author=bot(check.CLAUDE_BOT)),
            lambda p: p.commits[0]["commit"]["verification"].update(verified=False),
            lambda p: p.signed[EARLIER].update(author={"user": user(check.CLAUDE_BOT)}),
            lambda p: p.signed[EARLIER]["signature"].update(wasSignedByGitHub=False),
            lambda p: p.signed[EARLIER]["authors"]["nodes"].append({"user": user(check.CLAUDE_BOT)}),
            lambda p: p.signed[EARLIER]["authors"].update(
                totalCount=2, nodes=[{"user": user(check.MAIN_ACTOR)}, {"user": user(check.CLAUDE_BOT)}]),
            lambda p: p.signed[EARLIER]["authors"]["pageInfo"].update(hasNextPage=True),
        )
        for alter in failures:
            with self.subTest(mutation=alter.__code__.co_firstlineno):
                platform = Platform()
                platform.comments = [receipt("claude")]
                alter(platform)
                self.assertEqual(check.review_evidence(platform, platform.pull, BASE, HEAD),
                                 {"construction": None, "receipt": None})

    def test_legacy_go_cannot_authorize_assessment_signing_or_cache(self):
        platform = Platform()
        platform.comments = [receipt("claude")]
        platform.signed[EARLIER]["signature"]["wasSignedByGitHub"] = False
        baseline, candidate = snapshots()
        self.assertEqual(check.independent(platform, platform.pull, BASE, HEAD), 1)
        with patch.object(check, "independent", side_effect=AssertionError("legacy lookup used")):
            evidence = check.assess(platform, platform.pull, BASE, HEAD, baseline, candidate, run_cases)
            self.assertIn(check.CONSTRUCTION_UNKNOWN, evidence["failure_reasons"])
            self.assertIsNone(evidence["claude_receipt"])
            forged = {"failure_reasons": [], "claude_receipt": 1}
            self.assertEqual(check.status_record(platform, platform.pull, BASE, HEAD, RUNTIME, forged)
                             ["conclusion"], "failure")

            old_cache = {"deployment_sha256": RUNTIME[0], "repo_id": check.REPOSITORY_ID,
                         "review_reasons": ["protected path"], "claude_receipt": 1}
            platform.previous = [{"app": {"id": check.APP}, "name": check.CHECK_NAME,
                                  "external_id": f"{check.REPOSITORY}#{NUMBER}@{HEAD}:{BASE}",
                                  "conclusion": "success", "output": {"summary": json.dumps(old_cache)}}]
            with (patch.object(check, "strict_pr"), patch.object(check, "unpack", return_value=candidate),
                  patch.object(check, "platform_changes", return_value={"gate/protected"}),
                  contextlib.redirect_stdout(io.StringIO())):
                check.evaluate_pr(platform, platform.pull, BASE, baseline, RUNTIME, run_cases, False)
            self.assertEqual([row["conclusion"] for row in platform.posted], ["failure", "failure"])
            summary = json.loads(platform.posted[-1]["output"]["summary"])
            self.assertIn(check.CONSTRUCTION_UNKNOWN, summary["failure_reasons"])

    def test_signing_rechecks_exact_proof_and_revocation(self):
        platform = Platform(check.CLAUDE_BOT)
        platform.comments = [receipt("codex")]
        baseline, candidate = snapshots()
        evidence = check.assess(platform, platform.pull, BASE, HEAD, baseline, candidate, run_cases)
        self.assertEqual(check.status_record(platform, platform.pull, BASE, HEAD, RUNTIME, evidence)
                         ["conclusion"], "success")
        recorded = json.loads(platform.posted[-1]["output"]["summary"])
        self.assertEqual(recorded["independent_review"]["receipt"]["family"], "codex")
        self.assertEqual(recorded["independent_review"]["construction"]["commit_count"], 2)
        platform.comments.append(receipt("codex", 2, decision="NO_GO"))
        self.assertEqual(check.status_record(platform, platform.pull, BASE, HEAD, RUNTIME, evidence)
                         ["conclusion"], "failure")


class Batches(unittest.TestCase):
    def test_one_worker_request_per_batch_preserves_every_case_and_resource(self):
        jobs = [f"tests/test_flow_{i}.py" for i in range(83)]
        seen = []

        def isolated(argv, *, input, **kwargs):
            with tarfile.open(fileobj=io.BytesIO(input)) as bundle:
                suites = json.load(bundle.extractfile("trusted/request.json"))["suites"]
            seen.append(suites)
            reply = {"cases": {suite: {"one": "passed"} for suite in suites},
                     "resources": {"elapsed_seconds": 1.5, "cpu_seconds": 0.5,
                                   "max_rss_kib": len(seen) * 100}}
            return SimpleNamespace(returncode=0, stdout=json.dumps(reply).encode())

        with patch.object(check.subprocess, "run", side_effect=isolated):
            cases, usage = check.execute(check.Snapshot({}, {}), jobs)
        self.assertEqual([len(batch) for batch in seen], [40, 40, 3])
        self.assertEqual([suite for batch in seen for suite in batch], jobs)
        self.assertEqual(cases, {f"{job}:one": "passed" for job in jobs})
        self.assertEqual(usage, {"elapsed_seconds": 4.5, "cpu_seconds": 1.5, "max_rss_kib": 300})

    def test_lost_or_duplicate_isolated_results_fail(self):
        tree = check.Snapshot({}, {})
        job = "tests/test_flow.py"
        for report, errors in ((b'{"cases":{},"resources":{}}', "cover the required suites"),
                               (b'{"cases":{},"cases":{},"resources":{}}', "duplicate")):
            with self.subTest(errors=errors):
                reply = SimpleNamespace(returncode=0, stdout=report)
                with patch.object(check.subprocess, "run", return_value=reply):
                    with self.assertRaisesRegex(ValueError, errors):
                        check.execute(tree, [job])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check.execute(tree, [job, job])

        other = job + ":other/test_flow.py"
        cases = {job: {"other/test_flow.py:case": "failed"}, other: {"case": "passed"}}
        reply = SimpleNamespace(returncode=0, stdout=json.dumps({"cases": cases, "resources": {}}).encode())
        with patch.object(check.subprocess, "run", return_value=reply):
            with self.assertRaisesRegex(ValueError, "duplicate isolated case inside batch"):
                check.execute(tree, [job, other])


if __name__ == "__main__":
    unittest.main()
