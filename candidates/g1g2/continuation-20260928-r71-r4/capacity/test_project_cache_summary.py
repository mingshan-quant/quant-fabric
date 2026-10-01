"""Local fixtures only; no Hub, guard invocation, policy, or canonical writes."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("projection", HERE / "project_cache_summary.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
D73 = HERE.parents[1] / "continuation-20260928-r71-r3" / "consumer-proof"
ENGINE = (D73 / "semantic_edges.py").read_bytes()
GUARD = (D73 / "legacy_guard.py").read_bytes()


def fixture():
    root = "/opt/quant-fabric/04_reports/fixture"
    leaves = [root + s if i != 2 else "/opt/quant-fabric" + s for i, s in enumerate(m.LEAF_SUFFIXES)]
    parents = [root + "/" + name + ".json" for name in
               ("registry_state", "registrylatest", "v61a", "v61b", "fixture-compaction-result")]
    pairs = [(p, c) for c in leaves[:2] for p in parents[:2]] + [(p, leaves[2]) for p in parents[2:4]] + [(parents[4], leaves[3])]
    unknowns = [{"path": c, "origin": "referenced_by:" + p, "reason": "historical_unknown"} for p, c in pairs]
    reader = root + "/reader.py"
    reader_raw = ("import json\ndef audit():\n    return json.loads(open(" + repr(parents[0]) + ").read())\n").encode()
    payloads = {p: json.dumps({"status": "historical", "refs": [c for parent, c in pairs if parent == p]}).encode() for p in parents}
    payloads.update({p: b'{"status":"archived"}' for p in leaves})
    payloads[leaves[2]] = b'{"bad":"\xff"}'
    payloads[reader] = reader_raw
    controls = [{"path": p, "sha256": m.sha(payloads[p]), "origin": "referenced_by:" + reader} for p in parents]
    controls += [{"path": reader, "sha256": m.sha(reader_raw), "origin": "hermes_job:fixture"}]
    proofs = [{"target": c, "safe": False, "status": "ABSTAIN_UNKNOWN", "classification": "CACHE",
               "unknowns": copy.deepcopy(unknowns), "consumers": {"text": [parents[0]], "imports": []},
               "control_files": copy.deepcopy(controls)} for c in m.CACHES]
    document = {"source_path": m.PROOF_PATH, "source_sha256": m.PROOF_SHA, "source_bytes": 14882859,
                "top_level": {}, "proofs": proofs}
    projection = m.project(document, {"sha256": m.SUMMARY_SHA, "path": "/fixture/summary.json"})
    return document, projection, payloads, leaves, parents, reader


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.engine = m.audit_functions(ENGINE)

    def test_real_engine_and_guard_pins(self):
        self.assertEqual(m.sha(ENGINE), m.ENGINE_SHA)
        self.assertEqual(m.sha(GUARD), m.GUARD_SHA)

    def test_no_engine_pin_bypass(self):
        with self.assertRaisesRegex(ValueError, "pin_mismatch"):
            m.audit_functions(ENGINE + b"\n")

    def test_real_guard_callsites_without_import_or_execution(self):
        calls = m.reader_callsites(GUARD, [], True)["callsites"]
        self.assertTrue(any(c["function"] == "_read_text" and c["api"] == "read_text" for c in calls))
        self.assertTrue(any(c["function"] == "_expand_control_graph" and c["api"] == "_add_file" for c in calls))
        self.assertTrue(any(c["function"] == "prove_before_mutate" and c["api"] == "_path_mentions" for c in calls))

    def test_seven_edges_four_paths_and_five_parents(self):
        _, p, _, _, _, _ = fixture()
        e, leaves, parents = m.direct_edges(p)
        self.assertEqual((len(e), len(leaves), len(parents)), (7, 4, 5))
        self.assertTrue(all(len(pointers) == 2 for pointers in e.values()))

    def test_extra_unknown_is_blocked(self):
        _, p, _, _, _, _ = fixture()
        p["proofs"][0]["unknowns"].append({"path": "/opt/quant-fabric/other"})
        with self.assertRaises(ValueError):
            m.direct_edges(p)

    def test_wrong_leaf_or_origin_is_blocked(self):
        for key, value in (("path", "/opt/quant-fabric/other.json"), ("origin", "imported_by:/opt/quant-fabric/x.py")):
            with self.subTest(key=key):
                _, p, _, _, _, _ = fixture()
                p["proofs"][0]["unknowns"][0][key] = value
                with self.assertRaises(ValueError):
                    m.direct_edges(p)

    def inspect_json(self, raw):
        return m.closure_json(raw, {"utf8_valid": True}, [], self.engine)

    def test_tiny_content_role_not_full_payload(self):
        r = self.inspect_json(b'{"status":"historical","schema":"audit_v1","secret":"not-emitted"}')
        self.assertTrue(r["valid_json"])
        self.assertEqual(r["tiny_content_role_sample"], {"status": "historical", "schema": "audit_v1"})
        self.assertNotIn("not-emitted", json.dumps(r))
        self.assertFalse(r["audit_only_qualified"])

    def test_invalid_utf8_does_not_become_ignored(self):
        r = m.closure_json(b"\xff", {"utf8_valid": False}, [], self.engine)
        self.assertFalse(r["valid_json"])
        self.assertEqual(r["status"], "INVALID_UTF8")

    def test_duplicate_nonfinite_syntax_rejected(self):
        for raw in (b'{"a":1,"a":2}', b'{"x":NaN}', b'{'):
            with self.subTest(raw=raw):
                self.assertFalse(self.inspect_json(raw)["valid_json"])

    def test_mixed_control_and_value_veto_matches_actual_engine(self):
        for raw in (b'{"restore":[]}', b'{"note":"run next job"}', b'{"source":"/x/script.py"}'):
            with self.subTest(raw=raw):
                r = self.inspect_json(raw)
                self.assertTrue(r["valid_json"])
                self.assertEqual(r["candidate_engine_veto"]["status"], "PURE_VETO_REJECTED")

    def test_over_parser_cap_is_unknown_not_invalid_or_valid(self):
        r = m.closure_json(None, {"utf8_valid": True}, [], self.engine)
        self.assertIsNone(r["valid_json"])
        self.assertIn("OVER_PARSER", r["status"])

    def test_parser_node_and_depth_limit_not_clean(self):
        self.assertIn("LIMIT", self.inspect_json(json.dumps([0] * 200001).encode())["status"])
        self.assertIn("LIMIT", self.inspect_json(("[" * 130 + "0" + "]" * 130).encode())["status"])

    def test_origin_metadata_only_never_directory_search(self):
        doc, p, _, _, parents, reader = fixture()
        readers, records, gaps = m.retained_reader_bindings(doc, p, set(parents))
        self.assertEqual(list(readers), [reader])
        self.assertEqual(len(records), 6)
        self.assertEqual(gaps, [])

    def test_original_proof_mismatch_blocks(self):
        doc, p, _, _, parents, _ = fixture()
        doc = copy.deepcopy(doc)
        doc["proofs"][0]["unknowns"][0]["reason"] = "changed"
        with self.assertRaisesRegex(ValueError, "disagree"):
            m.retained_reader_bindings(doc, p, set(parents))

    def test_above_old_eight_mib_bound_still_gets_actual_json_verdict(self):
        raw = json.dumps({"note": "a" * (9 * 1024 * 1024)}).encode()
        r = self.inspect_json(raw)
        self.assertTrue(r["valid_json"])
        self.assertEqual(r["status"], "JSON_PARSED")
        self.assertEqual(r["tiny_content_role_sample"], {})
        self.assertLess(len(json.dumps(r)), 4096)

    def test_closure_rejects_different_summary_or_upstream_before_read(self):
        for field in ("summary", "proof"):
            _, p, _, _, _, _ = fixture()
            if field == "summary":
                p["source"]["sha256"] = "0" * 64
            else:
                p["upstream_reported_source"]["source_sha256"] = "0" * 64
            with patch.object(m, "read_bounded") as read:
                with self.assertRaises(ValueError):
                    m.collect_closure(p, "/fixture/proof.json", "/fixture/engine.py")
                read.assert_not_called()

    def test_missing_reader_origin_is_explicit(self):
        doc, p, _, _, parents, _ = fixture()
        for proof in doc["proofs"]:
            proof["control_files"][0]["origin"] = "unknown_seed"
        _, _, gaps = m.retained_reader_bindings(doc, p, {parents[0]})
        self.assertIn("NO_RETAINED_PYTHON_READER", gaps[0]["reason"])

    def test_complete_closure_exact_inputs_no_trust_no_graph(self):
        doc, p, payloads, leaves, parents, reader = fixture()
        reads = []
        proof_raw = json.dumps(doc).encode()
        def pinned(path, expected, limit, deadline, budget):
            raw = GUARD if path == m.GUARD_PATH else ENGINE if path == "/fixture/engine.py" else proof_raw
            reads.append(path)
            return raw, {"path": path, "sha256": expected, "bytes": len(raw)}
        def read(path, *args):
            reads.append(path)
            raw = payloads[path]
            return raw, {"path": path, "sha256": m.sha(raw), "bytes": len(raw), "utf8_valid": path != leaves[2]}
        with patch.object(m, "pinned_read", side_effect=pinned), patch.object(m, "read_bounded", side_effect=read):
            r = m.collect_closure(p, "/fixture/proof.json", "/fixture/engine.py")
        self.assertEqual(set(reads), set(leaves + parents + [reader, m.GUARD_PATH, "/fixture/proof.json", "/fixture/engine.py"]))
        self.assertEqual(len(reads), 13)
        self.assertEqual(len(r["objects"]), 9)
        self.assertFalse(r["semantic_trust_created"])
        self.assertFalse(r["guard_executed"])
        self.assertTrue(r["owner_existing_authorization_unchanged"])
        self.assertIn("INVALID_UTF8", json.dumps(r))
        self.assertLess(len(m.encoded(r)), m.MAX_OUTPUT)

    def test_source_drift_and_partial_output_blocked(self):
        with self.assertRaisesRegex(ValueError, "mismatch"):
            m.read_source(str(HERE / "project_cache_summary.py"), "0" * 64)
        with self.assertRaisesRegex(ValueError, "no_partial"):
            m.encoded({"huge": "x" * m.MAX_OUTPUT})

    def test_real_files_streaming_utf8_symlinks_size_and_budgets(self):
        with tempfile.TemporaryDirectory(prefix=".collector-test-", dir=HERE) as directory:
            root = Path(directory)
            data = root / "data.json"
            raw = b'"' + b'a' * 65534 + '\u00e9'.encode() + b'"'
            data.write_bytes(raw)
            budget = {"remaining": len(raw)}
            content, evidence = m.read_bounded(str(data), len(raw), budget=budget, retain_limit=1)
            self.assertIsNone(content)
            self.assertEqual(evidence["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(evidence["bytes"], len(raw))
            self.assertTrue(evidence["utf8_valid"])
            self.assertEqual(budget["remaining"], 0)
            for kwargs in ({"limit": 1}, {"limit": len(raw), "budget": {"remaining": 1}},
                           {"limit": len(raw), "deadline": time.monotonic() - 1}):
                with self.assertRaises(ValueError):
                    m.read_bounded(str(data), **kwargs)
            link = root / "symlink"
            link.symlink_to(data)
            with self.assertRaises(OSError):
                m.read_bounded(str(link), len(raw))
            data.write_bytes(b'"\xc3')
            self.assertFalse(m.read_bounded(str(data), 100)[1]["utf8_valid"])

    def test_cli_help_and_fail_closed_actual_process(self):
        command = [sys.executable, "-B", str(HERE / "project_cache_summary.py")]
        help_result = subprocess.run(command + ["--help"], capture_output=True, text=True)
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("--closure-evidence", help_result.stdout)
        source = HERE / "candidate-inputs.json"
        result = subprocess.run(command + ["--source", str(source), "--expected-sha256", m.sha(source.read_bytes())],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "PROJECTION_BLOCKED")


if __name__ == "__main__":
    unittest.main()
