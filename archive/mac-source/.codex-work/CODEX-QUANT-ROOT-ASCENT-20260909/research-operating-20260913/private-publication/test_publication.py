"""Only local synthetic filesystem/fault fixtures; production probes remain uncalled."""
import copy
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import publish_private as p


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=p.HERE, prefix="publication-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / p.STORE).mkdir(parents=True)
        self.body = b'{"SYNTHETIC_PUBLICATION_ONLY":"NO_PNL_NO_GRANT"}\n'
        h = p.digest(self.body)
        for name, value in {"BUNDLE_SHA": h, "BUNDLE_BYTES": len(self.body),
                            "BUNDLE_NAME": "qf_research_artifact_" + h + ".json"}.items():
            patcher = patch.object(p, name, value); patcher.start(); self.addCleanup(patcher.stop)
        self.pins = {"bundle_sha256": h, "consumer_node": "local-01", "research_id": "SYNTHETIC",
            **{k: "a" * 64 for k in ("spec_sha256", "schedule_sha256", "cost_spec_sha256", "semantic_sha256", "lineage_sha256")}}
        self.plan = p.make_plan(self.body, self.pins)
        self.helper = p.load_module("fixture_private", p.N / "private-artifact/successor-r1/candidate/10_scripts/private_paired_artifact.py", p.HELPER_SHA)
        self.target = self.root / self.plan["directory"]

    def apply(self, **kwargs):
        return p.apply_plan(self.root, self.helper, self.plan, self.body, **kwargs)

    def test_dry_run_has_zero_filesystem_mutation(self):
        before = sorted(str(x) for x in self.root.rglob("*"))
        self.assertEqual(self.apply()["status"], "WOULD_PUBLISH")
        self.assertEqual(before, sorted(str(x) for x in self.root.rglob("*")))

    def test_publish_atomic_replay_no_second_revision(self):
        self.assertEqual(self.apply(publish=True)["status"], "PUBLISHED_EXACT_REVISION")
        before = {x.name: (x.stat().st_mtime_ns, p.digest(x.read_bytes())) for x in self.target.iterdir()}
        self.assertEqual(self.apply(publish=True)["status"], "ALREADY_EXACT_REVISION")
        self.assertEqual(before, {x.name: (x.stat().st_mtime_ns, p.digest(x.read_bytes())) for x in self.target.iterdir()})
        self.assertEqual(set(before), {"manifest.json", p.BUNDLE_NAME})
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o700)
        self.assertTrue(all(x.stat().st_mode & 0o777 == 0o400 for x in self.target.iterdir()))

    def test_failure_before_activation_exposes_nothing_then_retry(self):
        for stage in ("after_artifact", "before_activate"):
            def fail(point, *_):
                if point == stage: raise RuntimeError("synthetic_injected_failure")
            with self.subTest(stage=stage), self.assertRaises(RuntimeError): self.apply(publish=True, hook=fail)
            self.assertFalse(self.target.exists())
            self.assertEqual(list((self.root / self.plan["staging_parent"]).iterdir()), [])
        self.assertEqual(self.apply(publish=True)["status"], "PUBLISHED_EXACT_REVISION")

    def test_lost_postcommit_receipt_recovers_exact_without_rewrite(self):
        def fail(point, *_):
            if point == "after_activate": raise RuntimeError("synthetic_receipt_lost")
        with self.assertRaises(RuntimeError): self.apply(publish=True, hook=fail)
        self.assertEqual(self.apply(publish=True)["status"], "ALREADY_EXACT_REVISION")

    def test_existing_empty_or_corrupt_revision_never_overwritten(self):
        self.target.mkdir(parents=True)
        with self.assertRaises(ValueError): self.apply(publish=True)
        self.assertEqual(list(self.target.iterdir()), [])
        self.target.rmdir()
        self.apply(publish=True)
        body = self.target / p.BUNDLE_NAME
        body.chmod(0o600); body.write_bytes(b"invalid historical object")
        with self.assertRaises(ValueError): self.apply(publish=True)
        self.assertEqual(body.read_bytes(), b"invalid historical object")

    def test_atomic_rename_does_not_replace_racing_empty_directory(self):
        def race(point, *_):
            if point == "before_activate": self.target.mkdir()
        with self.assertRaises(ValueError): self.apply(publish=True, hook=race)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_simultaneous_same_revision_one_activation(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda _: self.apply(publish=True), range(2)))
        self.assertEqual(sorted(row["status"] for row in rows), ["ALREADY_EXACT_REVISION", "PUBLISHED_EXACT_REVISION"])

    def test_restore_absent_revision_from_frozen_input_preserves_archive(self):
        self.apply(publish=True)
        archive = self.root / "audit-archive"
        self.target.rename(archive)
        archive_hashes = {x.name: p.digest(x.read_bytes()) for x in archive.iterdir()}
        self.assertEqual(self.apply(publish=True)["status"], "PUBLISHED_EXACT_REVISION")
        self.assertEqual(archive_hashes, {x.name: p.digest(x.read_bytes()) for x in self.target.iterdir()})
        self.assertEqual(archive_hashes, {x.name: p.digest(x.read_bytes()) for x in archive.iterdir()})

    def test_wrong_pin_source_and_control_path_fail_closed(self):
        changed = copy.deepcopy(self.plan); changed["manifest"]["pins"]["consumer_node"] = "local-02"
        with self.assertRaises(ValueError): p.apply_plan(self.root, self.helper, changed, self.body, publish=True)
        with self.assertRaises(ValueError): p.apply_plan(self.root, self.helper, self.plan, self.body + b"X", publish=True)
        self.assertFalse(self.target.exists())
        store = self.root / p.STORE
        store.rename(store.with_name("saved")); store.symlink_to(store.with_name("saved"))
        with self.assertRaises(ValueError): self.apply(publish=True)

    def test_public_alias_is_conflict_even_after_previous_publish(self):
        self.apply(publish=True)
        (self.root / p.STORE / p.BUNDLE_NAME).write_bytes(self.body)
        with self.assertRaisesRegex(ValueError, "public_surface"): self.apply(publish=True)

    def test_unauthenticated_probe_prepared_no_token_or_body_read(self):
        opener = Mock()
        opener.open.side_effect = [HTTPError("synthetic", 401, "denied", {}, None),
                                    HTTPError("synthetic", 404, "absent", {}, None)]
        with patch.object(p.ssl, "create_default_context"), patch.object(p, "build_opener", return_value=opener):
            rows = p.probe_unauthenticated(self.plan, "https://47.239.19.85:18443", "fixture-ca")
        self.assertTrue(all(row["pass"] for row in rows))
        for call in opener.open.call_args_list:
            self.assertFalse(call.args[0].has_header("Authorization"))
            self.assertEqual(call.kwargs["timeout"], 8)
        response = Mock(status=200)
        with patch.object(p.ssl, "create_default_context"), patch.object(p, "build_opener") as build:
            build.return_value.open.return_value = response
            with self.assertRaises(ValueError): p.probe_unauthenticated(self.plan, "https://47.239.19.85", "fixture")
        response.read.assert_not_called()
        response.close.assert_called_once()

    def test_unauthenticated_probe_redirect_or_wrong_origin_never_success(self):
        self.assertIsNone(p.NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere.invalid"))
        with self.assertRaises(ValueError): p.probe_unauthenticated(self.plan, "https://elsewhere.invalid", "unused")
        with patch.object(p.ssl, "create_default_context"), patch.object(p, "build_opener") as build:
            build.return_value.open.side_effect = HTTPError("synthetic", 302, "redirect", {}, None)
            with self.assertRaises(ValueError): p.probe_unauthenticated(self.plan, "https://47.239.19.85", "fixture")
            self.assertEqual(build.return_value.open.call_count, 1)


if __name__ == "__main__":
    import datetime
    import time
    start = time.monotonic()
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PublicationTests))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = p.HERE / "tests" / stamp
    out.mkdir(parents=True)
    (out / "raw-tests.txt").write_text(stream.getvalue())
    receipt = {"tests": result.testsRun, "pass": result.wasSuccessful(), "errors": len(result.errors),
        "failures": len(result.failures), "elapsed_seconds": round(time.monotonic()-start, 3),
        "script_sha256": p.digest(Path(p.__file__).read_bytes()), "test_source_sha256": p.digest(Path(__file__).read_bytes()),
        "helper_sha256": p.HELPER_SHA, "atomic_rename_platform_tested": os.uname().sysname,
        "Linux_renameat2_runtime": "NOT_RUN_LOCAL_MAC_ONLY", "production_calls": 0,
        "real_pnl": False, "authenticated_worker_positive": "NOT_RUN_PENDING_BUDGET",
        "raw_tests_sha256": p.digest(stream.getvalue().encode())}
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(stream.getvalue())
    print(json.dumps({"receipt": str(out / "receipt.json"), **receipt}, indent=2))
    raise SystemExit(not result.wasSuccessful())
