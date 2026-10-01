"""Run exact snapshot boundary functions with local transport fixtures only."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch
from urllib.parse import urlparse
import uuid
import zipfile

from build_candidates import HERE, OUT, REL, SNAP, TRIALS, write
from artifact_rebind import sha
from finalize_inputs import finalize


def load(path):
    return json.loads(path.read_text())


def task(tid="throttle12"):
    return load(OUT / REL / (tid + ".task.json"))


def extract_functions(path, names, namespace):
    tree = ast.parse(path.read_text())
    body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(body) == len(names)
    exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


class Boundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        finalize()
        cls.tmp = tempfile.TemporaryDirectory(prefix=".boundary-", dir=HERE)
        cls.root = Path(cls.tmp.name)
        registry = cls.root / "registry.json"
        registry.write_bytes((HERE / "metadata-registry-entries.json").read_bytes())
        ns = dict(globals(), ROOT=OUT, VALIDATOR_METADATA_REGISTRY=registry,
            VALIDATOR_METADATA_BUNDLE=OUT / "11_packages/validator_metadata_bundle_v1.json",
            VALIDATOR_METADATA_REGISTRY_SCHEMA="deterministic_validator_metadata_contract_registry_v1",
            VALIDATOR_METADATA_CONTRACT_SCHEMA="deterministic_validator_execution_contract_v1",
            VALIDATOR_METADATA_CONTRACT_HASH_ALGORITHM="sha256_canonical_json_utf8_sort_keys_compact_v1",
            VALIDATOR_METADATA_CONTENT_ADDRESSED_NAME=re.compile(r"validator_metadata_bundle_v1_([0-9a-f]{64})\.json"))
        cls.gate = extract_functions(SNAP / "10_scripts/safe_task_ingestion.py", {
            "_is_sha256", "canonical_contract_sha256", "lookup_deterministic_validator_metadata_contract",
            "deterministic_validator_metadata_bundle_path", "validate_deterministic_validator_metadata_contract",
            "validate_research_input_artifact_task"}, ns)
        path = SNAP / "11_packages/local-worker-client_windows_v1/local_worker_client.py"
        tree = ast.parse(path.read_text())
        names = {"_timerange_bounds_ms", "_prepare_research_input_artifact"}
        methods = [n for c in tree.body if isinstance(c, ast.ClassDef) for n in c.body
                   if isinstance(n, ast.FunctionDef) and (n.name.startswith("_research_artifact_") or n.name in names)]
        newclass = ast.ClassDef(name="WorkerBoundary", bases=[], keywords=[], body=methods, decorator_list=[])
        ns = dict(globals(), VERSION="1.1.23.120", now_iso=lambda: datetime.now(timezone.utc).isoformat(),
                  file_hash=lambda p: sha(Path(p).read_bytes()))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[newclass], type_ignores=[])), str(path), "exec"), ns)
        cls.workerclass = ns["WorkerBoundary"]
        cls.worker = cls.workerclass()
        cls.worker.work_dir = cls.root
        cls.worker.node_id = "local-01"
        cls.worker.client = types.SimpleNamespace(ca_file=None)
        spec = task()["params"]["research_input_artifact"]
        parsed = urlparse(spec["bundle_url"])
        cls.worker.api_url = parsed.scheme + "://" + parsed.netloc
        sys.path.insert(0, str(path.parent))
        import qf_research_artifact_transport
        cls.transport = qf_research_artifact_transport

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_metadata_and_artifact_admission_shapes(self):
        for tid, _, _, _ in TRIALS:
            rec = task(tid)
            self.assertEqual(self.gate["validate_deterministic_validator_metadata_contract"](rec), [])
            self.gate["validate_research_input_artifact_task"](rec)

    def test_missing_registry_remains_fail_closed(self):
        old = self.gate["VALIDATOR_METADATA_REGISTRY"]
        self.gate["VALIDATOR_METADATA_REGISTRY"] = self.root / "missing.json"
        try:
            self.assertIn("metadata_contract_registry_missing_or_invalid",
                self.gate["validate_deterministic_validator_metadata_contract"](task()))
        finally:
            self.gate["VALIDATOR_METADATA_REGISTRY"] = old

    def test_wrong_artifact_task_identity_fails(self):
        rec = task()
        rec["params"]["research_input_artifact"]["research_identity"]["candidate_id"] = "wrong"
        with self.assertRaisesRegex(ValueError, "identity_must_match_task"):
            self.gate["validate_research_input_artifact_task"](rec)
        result = self.worker._prepare_research_input_artifact("fixture", rec["params"])
        self.assertEqual(result["errors"], ["task_artifact_research_identity_mismatch"])

    def test_cross_host_url_fails_before_transport(self):
        rec = task()
        rec["params"]["research_input_artifact"]["bundle_url"] = "https://invalid.example/api/research-artifact/qf_research_artifact_fixture_v1.zip"
        self.assertEqual(self.worker._prepare_research_input_artifact("fixture", rec["params"])["errors"],
            ["artifact_bundle_url_not_hub_artifact_endpoint"])

    def test_windows_member_and_absolute_path_rejection(self):
        for member in ("../a", "data/CON.json", "data/a ", "data/a:b", "/root/data"):
            self.assertEqual(self.worker._research_artifact_member_name(member), "")
        with self.assertRaisesRegex(RuntimeError, "path_budget_exceeded"):
            self.worker._research_artifact_path_budget("a" * 250)

    def test_all_three_worker_materializations_and_cache(self):
        downloaded = []

        def local_fixture_download(url, target, expected_sha, **kwargs):
            body = (OUT / "11_packages/research_artifacts" / Path(urlparse(url).path).name).read_bytes()
            self.assertEqual(sha(body), expected_sha)
            target.write_bytes(body)
            downloaded.append(url)

        # Only the Mac fixture prefix exceeds the Windows deployment path budget.
        # No claim about the actual Worker path, HTTPS transport or native engine.
        with patch.object(self.transport, "download_atomic", local_fixture_download), patch.object(
                self.workerclass, "_research_artifact_path_budget", staticmethod(lambda path: None)):
            for tid, _, _, _ in TRIALS:
                params = task(tid)["params"]
                result = self.worker._prepare_research_input_artifact(tid, params)
                self.assertTrue(result["ok"], result)
                self.assertEqual(set(result["components"]), {"ohlcv", "mark", "funding"})
                self.assertEqual(result["components"]["ohlcv"]["row_count"], 9984)
                cached = self.worker._prepare_research_input_artifact(tid, params)
                self.assertTrue(cached["ok"], cached)
                self.assertTrue(cached["cache_hit"])
        self.assertEqual(len(downloaded), 6)


if __name__ == "__main__":
    start = time.monotonic()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Boundary)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    write(HERE / "execution-boundary-test-results.json", {
        "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "wall_seconds": round(time.monotonic() - start, 3),
        "scope": "EXACT_SNAPSHOT_BOUNDARY_FUNCTIONS_WITH_LOCAL_FIXTURES_NOT_NATIVE_EXECUTION",
        "transport": "local artifact bytes substituted for HTTPS; no network",
        "path_budget": "disabled for long Mac fixture prefix in materialization test; separately rejection-tested",
        "production_admission": False, "worker_execution": False})
    sys.exit(not result.wasSuccessful())
