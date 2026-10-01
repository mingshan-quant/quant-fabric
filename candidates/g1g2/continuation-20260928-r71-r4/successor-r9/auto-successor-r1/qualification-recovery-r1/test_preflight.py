"""Synthetic offline fixtures only; no Hub, authority, or production inputs."""

import ast
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import stat
import sys
import tempfile
import tracemalloc
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import preflight as P


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="preflight-offline-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = Path("/offline-Hub-namespace-never-opened")
        self.manifest_path = self.root / "04_reports/fixture/qualification/manifest.json"
        self.registry = self.root / "14_ledgers/canonical_delivery_registry.jsonl"
        self.state = self.root / "14_ledgers/registry_state.json"
        self.put(self.state, {"test_state": 1})
        self.resource_ref = self.put(self.root / "04_reports/fixture/native/resource.json", {
            "resource_id": "TEST_RESOURCE", "decision_id": "TEST_DECISION", "policy_id": "TEST_POLICY"})
        self.decision_ref = self.put(self.root / "04_reports/fixture/native/decision.json", {
            "decision_id": "TEST_DECISION", "registry_before_sha256": P.digest(self.state.read_bytes()),
            "resource_evidence": self.resource_ref,
            "policy": {"policy_id": "TEST_POLICY", "finite_allocation": {
                "decision_id": "TEST_DECISION", "resource_id": "TEST_RESOURCE"}}})
        self.data_path = self.root / "04_reports/fixture/payload.bin"
        data_ref = self.put(self.data_path, b"fixture-payload\x00\xff\n")
        self.manifest = {
            "schema_version": "qf_scoped_builder_delivery_v1", "manifest_id": "TEST_MISSION/finite/TEST_DECISION",
            "active_root_sha256": "a" * 64,
            "qualification_bindings": {key: self.decision_ref if key == "decision" else {}
                                       for key in P.BINDINGS},
            "files": [self.entry(ref) for ref in (data_ref, self.decision_ref, self.resource_ref)]}
        self.freeze_manifest()
        self.row = {"manifest_path": str(self.source / self.manifest_path.relative_to(self.root)),
                    "manifest_sha256": P.digest(self.manifest_path.read_bytes()),
                    "delivery_id": self.manifest["manifest_id"], "active_root_sha256": "a" * 64,
                    "decision_id": "TEST_DECISION", "resource_id": "TEST_RESOURCE", "policy_id": "TEST_POLICY"}
        self.put(self.registry, P.encoded(self.row))
        self.addCleanup(patch.stopall)
        patch.object(socket, "socket", side_effect=AssertionError("NO_NETWORK")).start()
        patch.object(socket, "create_connection", side_effect=AssertionError("NO_NETWORK")).start()
        patch.object(os, "system", side_effect=AssertionError("NO_COMMANDS")).start()

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = value if isinstance(value, bytes) else P.encoded(value)
        path.write_bytes(raw)
        return {"path": str(path.relative_to(self.root)), "sha256": P.digest(raw)}

    def entry(self, ref):
        path = self.root / ref["path"]
        return dict(path=str(self.source / ref["path"]), sha256=ref["sha256"], bytes=path.stat().st_size)

    def freeze_manifest(self):
        self.put(self.manifest_path, self.manifest)

    def run_preflight(self, limits=P.Limits()):
        return P.inspect(self.manifest_path, self.root, self.source, self.registry, self.state, limits)

    def cli(self, *extra):
        output = io.BytesIO()
        args = [str(self.manifest_path), "--local-root", str(self.root), "--source-root", str(self.source),
                "--state", str(self.state), *map(str, extra)]
        with patch.object(sys, "stdout", types.SimpleNamespace(buffer=output)):
            code = P.main(args)
        return code, output.getvalue()

    def snapshot(self):
        return {str(p.relative_to(self.root)): (P.digest(p.read_bytes()), p.stat().st_mode, p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file()}

    def test_complete_observations_provenance_and_no_verdict(self):
        before = self.snapshot()
        result = self.run_preflight()
        self.assertEqual(result["issue_count"], 0)
        self.assertEqual(result["files"]["byte_hash_matches"], 3)
        self.assertEqual(result["registry"]["counts"]["all_four"], 1)
        self.assertEqual(result["registry"]["root_comparisons"]["equal"], 1)
        self.assertFalse(result["root_binding"]["independent_root_review"])
        self.assertEqual(result["identities"]["policy_id"]["source"]["pointer"], "/policy/policy_id")
        self.assertEqual(result["registry"]["matches"][0]["offset"], 0)
        self.assertEqual(result["registry"]["matches"][0]["sha256"], P.digest(self.registry.read_bytes()))
        self.assertEqual(before, self.snapshot())
        self.assertFalse({"verdict", "decision", "status", "acceptance"} & result.keys())
        self.assertNotIn("ACCEPTED", P.encoded(result).decode())
        self.assertNotIn("PASS", P.encoded(result).decode())

    def test_missing_file_does_not_skip_remaining_files(self):
        self.data_path.unlink()
        result = self.run_preflight()
        self.assertEqual(result["files"]["examined"], 3)
        self.assertEqual(result["files"]["anomalies"], 1)
        self.assertEqual(result["files"]["byte_hash_matches"], 2)

    def test_late_file_anomaly_keeps_actual_hash_beyond_normal_sample_cap(self):
        self.manifest["files"][2]["sha256"] = "f" * 64
        self.freeze_manifest()
        files = self.run_preflight(replace(P.Limits(), samples=1))["files"]
        self.assertEqual(files["samples"][0]["index"], 0)
        self.assertEqual(files["problems"][0]["index"], 2)
        self.assertEqual(files["problems"][0]["sha256"], self.resource_ref["sha256"])

    def test_wrong_hash_and_bytes_and_boolean_size(self):
        for field, value in (("sha256", "f" * 64), ("bytes", 999), ("bytes", True)):
            with self.subTest(field=field, value=value):
                old = self.manifest["files"][0][field]
                self.manifest["files"][0][field] = value
                self.freeze_manifest()
                self.assertEqual(self.run_preflight()["files"]["anomalies"], 1)
                self.manifest["files"][0][field] = old

    def test_duplicate_files_and_repeated_registry_records(self):
        self.manifest["files"].append(self.manifest["files"][0].copy())
        self.freeze_manifest()
        self.row["manifest_sha256"] = P.digest(self.manifest_path.read_bytes())
        self.put(self.registry, P.encoded(self.row) * 3)
        result = self.run_preflight()
        self.assertEqual(result["files"]["duplicate_paths"], 1)
        self.assertEqual(result["registry"]["counts"]["all_four"], 3)
        self.assertIn("decision_id", result["registry"]["repeated_keys"])
        self.assertEqual(len(result["registry"]["matches"]), 3)

    def test_malformed_jsonl_continues_and_preserves_offsets(self):
        bad = b'{broken\n{"decision_id":"x","decision_id":"y"}\n[1,2]\n\xff\n'
        self.put(self.registry, bad + P.encoded(self.row))
        registry = self.run_preflight()["registry"]
        self.assertEqual(registry["invalid_rows"], 4)
        self.assertFalse(registry["lookup_complete"])
        self.assertTrue(registry["scan_complete"])
        self.assertEqual(registry["matches"][0]["offset"], len(bad))
        self.assertEqual(registry["matches"][0]["line"], 5)
        self.assertEqual(registry["counts"]["all_four"], 1)
        self.assertEqual(registry["sha256"], P.digest(self.registry.read_bytes()))

    def test_overlong_line_drained_then_next_match_found(self):
        long_line = b'{"padding":"' + b"z" * (P.CHUNK * 3) + b'"}\n'
        self.put(self.registry, long_line + P.encoded(self.row))
        registry = self.run_preflight(replace(P.Limits(), line_bytes=1024))["registry"]
        self.assertEqual(registry["overlong_rows"], 1)
        self.assertEqual(registry["problems"][0]["sha256"], P.digest(long_line))
        self.assertEqual(registry["problems"][0]["bytes"], len(long_line))
        self.assertEqual(registry["matches"][0]["offset"], len(long_line))
        self.assertEqual(registry["counts"]["all_four"], 1)

    def test_scan_limit_does_not_claim_no_duplicates_or_whole_hash(self):
        row = P.encoded(self.row)
        self.put(self.registry, row * 3)
        limit = len(row) + 17
        registry = self.run_preflight(replace(P.Limits(), registry_bytes=limit))["registry"]
        self.assertFalse(registry["lookup_complete"])
        self.assertFalse(registry["scan_complete"])
        self.assertTrue(registry["limit_reached"])
        self.assertEqual(registry["hash_scope"], "prefix")
        self.assertEqual(registry["sha256"], P.digest((row * 3)[:limit]))
        self.assertEqual(registry["counts"]["all_four"], 1)

    def test_empty_blank_crlf_and_unterminated_valid_final_line(self):
        self.put(self.registry, b"\n \r\n" + P.encoded(self.row).rstrip(b"\n"))
        registry = self.run_preflight()["registry"]
        self.assertTrue(registry["lookup_complete"])
        self.assertEqual(registry["blank_rows"], 2)
        self.assertEqual(registry["matches"][0]["offset"], 4)
        self.put(self.registry, b"")
        registry = self.run_preflight()["registry"]
        self.assertEqual(registry["rows"], 0)
        self.assertEqual(registry["sha256"], P.digest(b""))

    def test_state_change_is_not_automatic_failure_or_cli_error(self):
        self.put(self.state, {"test_state": "advanced"})
        code, raw = self.cli()
        result = json.loads(raw)
        self.assertEqual(code, 0)
        self.assertFalse(result["state_comparison"]["equal"])
        self.assertFalse(result["state_comparison"]["automatic_failure"])
        self.assertEqual(result["issue_count"], 0)
        self.assertIn("research_programs_v1.json", result["state_comparison"]["note"])

    def test_partial_keys_nested_ids_and_no_substring_matching(self):
        rows = [{"decision_id": "TEST_DECISION"}, {"resource": {"resource_id": "TEST_RESOURCE"}},
                {"policy": {"policy_id": "TEST_POLICY"}}, {"text": "TEST_DECISION TEST_RESOURCE TEST_POLICY"},
                {"decision_id": "TEST_DECISION_SUFFIX"}]
        self.put(self.registry, b"".join(P.encoded(row) for row in rows))
        registry = self.run_preflight()["registry"]
        self.assertEqual(registry["counts"]["all_four"], 0)
        self.assertEqual(registry["matched_rows"], 3)
        self.assertEqual(registry["counts"]["decision_id"], 1)
        self.assertEqual(registry["matches"][1]["matched"]["resource_id"]["locations"][0]["pointer"],
                         "/resource/resource_id")

    def test_nested_manifest_fields_do_not_establish_exact_manifest(self):
        self.put(self.registry, {"first": {"manifest_sha256": self.row["manifest_sha256"]},
                                 "second": {"manifest_path": self.row["manifest_path"]}})
        registry = self.run_preflight()["registry"]
        self.assertEqual(registry["counts"]["manifest_sha256"], 1)
        self.assertEqual(registry["counts"]["exact_manifest"], 0)

    def test_wrong_type_registry_identity_and_invalid_unicode_do_not_abort(self):
        prefix = b'{"manifest_sha256":[],"manifest_path":{},"decision_id":true}\n'
        prefix += b'{"bad\\ud800":{"decision_id":"TEST_DECISION"}}\n{"bad":1e999}\n'
        self.put(self.registry, prefix + P.encoded(self.row))
        registry = self.run_preflight()["registry"]
        self.assertEqual(registry["invalid_rows"], 2)
        self.assertEqual(registry["counts"]["all_four"], 1)
        self.assertEqual(registry["matches"][0]["offset"], len(prefix))

    def test_root_difference_only_observes_declared_bindings(self):
        self.put(self.registry, dict(self.row, active_root_sha256="b" * 64))
        result = self.run_preflight()
        self.assertEqual(result["registry"]["root_comparisons"]["different"], 1)
        self.assertFalse(result["root_binding"]["independent_root_review"])

    def test_capped_output_still_counts_every_matching_row(self):
        row = P.encoded(self.row)
        self.put(self.registry, row * 100)
        registry = self.run_preflight(replace(P.Limits(), samples=2))["registry"]
        self.assertEqual(registry["counts"]["all_four"], 100)
        self.assertEqual(len(registry["matches"]), 2)
        self.assertEqual(registry["omitted_matches"], 98)
        self.assertEqual(registry["latest"]["all_four"]["offset"], 99 * len(row))
        self.assertTrue(P.sha(registry["matched_evidence_sha256"]))

    def test_unverified_decision_not_used_as_identity(self):
        self.put(self.root / self.decision_ref["path"], {"decision_id": "POISON"})
        result = self.run_preflight()
        self.assertIsNone(result["identities"]["decision_id"]["value"])
        self.assertIn("decision_id", result["registry"]["unavailable_targets"])

    def test_identity_inconsistency_is_reported(self):
        path = self.root / self.resource_ref["path"]
        ref = self.put(path, {"resource_id": "TEST_RESOURCE", "decision_id": "OTHER", "policy_id": "TEST_POLICY"})
        decision = json.loads((self.root / self.decision_ref["path"]).read_bytes())
        decision["resource_evidence"] = ref
        new_decision = self.put(self.root / self.decision_ref["path"], decision)
        self.manifest["qualification_bindings"]["decision"] = new_decision
        self.manifest["files"][1:] = [self.entry(new_decision), self.entry(ref)]
        self.freeze_manifest()
        result = self.run_preflight()
        self.assertFalse(result["identity_consistency"]["decision_resource_decision"])

    def test_symlink_traversal_external_paths_and_fifo_not_followed(self):
        original = self.manifest["files"][0].copy()
        for bad in ("../outside", "/outside/file", "https://example.invalid/a"):
            with self.subTest(path=bad):
                self.manifest["files"][0]["path"] = bad
                self.freeze_manifest()
                self.assertEqual(self.run_preflight()["files"]["anomalies"], 1)
        self.manifest["files"][0] = original
        self.freeze_manifest()
        self.data_path.unlink()
        self.data_path.symlink_to(self.state)
        self.assertEqual(self.run_preflight()["files"]["anomalies"], 1)
        self.data_path.unlink()
        os.mkfifo(self.data_path)
        self.assertEqual(self.run_preflight()["files"]["anomalies"], 1)

    def test_symlink_parent_rejected(self):
        alias = self.root / "alias"
        alias.symlink_to(self.data_path.parent, target_is_directory=True)
        self.manifest["files"][0]["path"] = "alias/payload.bin"
        self.freeze_manifest()
        self.assertEqual(self.run_preflight()["files"]["anomalies"], 1)

    def test_manifest_json_size_depth_duplicates_and_files_limit(self):
        result = self.run_preflight(replace(P.Limits(), json_bytes=16))
        self.assertEqual(result["issues"][0]["code"], "manifest_json_size_limit_or_incomplete")
        result = self.run_preflight(replace(P.Limits(), file_entries=2))
        self.assertEqual(result["issues"][0]["code"], "files_list_missing_or_entry_limit")
        for body in (b'{"files":[],"files":[]}', b'{"n":NaN}', b"[" * 80 + b"0" + b"]" * 80):
            self.put(self.manifest_path, body)
            self.assertEqual(self.run_preflight()["issues"][0]["code"], "invalid_manifest_json")

    def test_missing_state_and_registry_not_silent(self):
        self.state.unlink()
        self.registry.unlink()
        result = self.run_preflight()
        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("state_unreadable_or_unsafe", codes)
        self.assertIn("registry_unreadable_or_unsafe", codes)

    def test_state_and_registry_mutation_observation(self):
        original = P.unchanged

        def unstable(stream, path, before):
            return False if path in (self.state, self.registry) else original(stream, path, before)

        with patch.object(P, "unchanged", side_effect=unstable):
            result = self.run_preflight()
        self.assertFalse(result["state_comparison"]["current"]["stable"])
        self.assertFalse(result["registry"]["lookup_complete"])
        self.assertTrue(result["registry"]["scan_complete"])

    def test_real_append_is_detected_and_snapshot_is_finite(self):
        original = P.unchanged

        def append_before_check(stream, path, before):
            if path == self.registry:
                with path.open("ab") as out:
                    out.write(b"{}\n")
            return original(stream, path, before)

        with patch.object(P, "unchanged", side_effect=append_before_check):
            registry = self.run_preflight()["registry"]
        self.assertFalse(registry["stable"])
        self.assertFalse(registry["lookup_complete"])
        self.assertEqual(registry["rows"], 1)

    def test_default_cli_compact_json_deterministic_no_writes(self):
        before = self.snapshot()
        code, raw = self.cli()
        self.assertEqual(code, 0)
        self.assertEqual(raw.count(b"\n"), 1)
        self.assertEqual(raw, self.cli()[1])
        self.assertEqual(before, self.snapshot())
        self.assertLess(len(raw), 24000)

    def test_output_is_atomic_readonly_and_never_overwritten(self):
        output = self.root / "report.json"
        original_link = os.link

        def observe_link(source, destination, **kwargs):
            self.assertFalse(output.exists())
            self.assertTrue((self.root / source).read_bytes().endswith(b"\n"))
            self.assertEqual(stat.S_IMODE((self.root / source).stat().st_mode), 0o444)
            return original_link(source, destination, **kwargs)

        with patch.object(os, "link", side_effect=observe_link):
            code, raw = self.cli("--output", output)
        self.assertEqual(code, 0)
        self.assertEqual(output.read_bytes(), raw)
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o444)
        self.assertEqual(self.cli("--output", output)[0], 3)
        self.assertEqual(output.read_bytes(), raw)
        self.assertFalse(list(self.root.glob(".preflight-*.tmp")))

    def test_output_parent_missing_symlink_and_input_path_rejected(self):
        before = self.snapshot()
        self.assertEqual(self.cli("--output", self.root / "missing/report.json")[0], 3)
        self.assertFalse((self.root / "missing").exists())
        self.assertEqual(self.cli("--output", self.manifest_path)[0], 3)
        alias = self.root / "output-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(self.cli("--output", alias / "report.json")[0], 3)
        alias.unlink()
        self.assertEqual(before, self.snapshot())

    def test_failed_publication_cleans_temporary_file(self):
        output = self.root / "no-report.json"
        with patch.object(os, "link", side_effect=OSError("injected_link_error")):
            self.assertEqual(self.cli("--output", output)[0], 3)
        self.assertFalse(output.exists())
        self.assertFalse(list(self.root.glob(".preflight-*.tmp")))

    def test_existing_output_symlink_and_hardlink_never_replace_input(self):
        before = self.manifest_path.read_bytes()
        alias = self.root / "existing-output"
        alias.symlink_to(self.manifest_path)
        self.assertEqual(self.cli("--output", alias)[0], 3)
        alias.unlink()
        os.link(self.manifest_path, alias)
        self.assertEqual(self.cli("--output", alias)[0], 3)
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_cli_mechanical_error_is_not_adjudication(self):
        self.data_path.unlink()
        code, raw = self.cli()
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(raw)["adjudication_performed"])

    def test_concurrent_output_has_one_complete_winner(self):
        path = self.root / "raced.json"
        values = [P.encoded({"writer": n}) for n in range(8)]

        def attempt(raw):
            try:
                P.publish(path, raw)
                return raw
            except FileExistsError:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            winners = [raw for raw in pool.map(attempt, values) if raw is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual(path.read_bytes(), winners[0])
        self.assertFalse(list(self.root.glob(".preflight-*.tmp")))

    def test_file_and_jsonl_memory_are_bounded(self):
        block = b"q" * P.CHUNK
        with self.data_path.open("wb") as stream:
            for _ in range(320):
                stream.write(block)
        ref, _ = P.read_file(self.data_path)
        self.manifest["files"][0].update(sha256=ref["sha256"], bytes=ref["bytes"])
        self.freeze_manifest()
        self.row["manifest_sha256"] = P.digest(self.manifest_path.read_bytes())
        with self.registry.open("wb") as stream:
            stream.write(b'{"too_long":"')
            for _ in range(320):
                stream.write(block)
            stream.write(b'"}\n')
            for _ in range(1000):
                stream.write(P.encoded(self.row))
        tracemalloc.start()
        try:
            result = self.run_preflight(replace(P.Limits(), line_bytes=4096, samples=2))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 4 * 1024 * 1024)
        self.assertEqual(result["files"]["byte_hash_matches"], 3)
        self.assertEqual(result["registry"]["counts"]["all_four"], 1000)
        self.assertLess(len(P.encoded(result)), 16000)

    def test_program_has_no_runtime_or_network_imports(self):
        tree = ast.parse(Path(P.__file__).read_text())
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.add(node.module.split(".")[0])
        self.assertEqual(modules, {"argparse", "contextlib", "dataclasses", "hashlib", "json", "math", "os", "pathlib",
                                   "secrets", "stat", "sys"})


if __name__ == "__main__":
    unittest.main()
