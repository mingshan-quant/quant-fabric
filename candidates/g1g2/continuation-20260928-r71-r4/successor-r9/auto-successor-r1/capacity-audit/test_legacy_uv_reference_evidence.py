"""Standalone offline tests; no real probes, mutation, or temporary trees."""

import ast
import contextlib
import hashlib
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from build_legacy_uv_candidate import HERE, SOURCE, SOURCE_SHA256, build


ROOT = Path("/opt/quant-fabric")
MISSION = HERE.parents[4]
ASSETS = json.loads((HERE / "uv-reference-source-binding.json").read_text())["preserved_assets"]
TARGETS = [Path(asset["path"]) for asset in ASSETS]
INPUTS = HERE / "hub-fresh-20260929"
MANIFEST = json.loads((INPUTS / "source-manifest.json").read_text())
MAINTENANCE = MISSION / "storage/weekly-minimal/maintenance_retention_v2.py"
MAINTENANCE_SHA = "b078126b8e688c8931c1c3f94cd47f14a632266bfae874deddcf4ac6211d705c"
REGISTRY = HERE.parents[1] / "hub-versioned-source/snapshot/10_scripts/canonical_delivery_registry.py"
REGISTRY_SHA = "e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff"


def module(source, name):
    result = types.ModuleType(name)
    result.__file__ = str(HERE / (name + ".py"))
    exec(compile(source, result.__file__, "exec"), result.__dict__)
    return result


def controls():
    origins = {row["hub_path"]: row["last_known_origin"] for row in json.loads(
        (HERE / "uv-reference-source-binding.json").read_text())["missing_exact_data_bodies"]}
    return [{"path": row["path"], "sha256": row["sha256"],
             "text": (INPUTS / row["name"]).read_text(),
             "origin": origins[row["path"]]} for row in MANIFEST[:7]]


def source_record(text, name="/opt/quant-fabric/10_scripts/fixture_worker.py"):
    return {"path": name, "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "text": text, "origin": "hermes_job:fixture"}


@contextlib.contextmanager
def probes(guard, files=None, unknowns=None, processes=None, opened=None,
           symlinks=None, protected=None, generation="fixture-generation"):
    with contextlib.ExitStack() as stack:
        values = {
            "snapshot": {"path": str(TARGETS[0]), "exists": True, "tree_sha256": "fixture"},
            "_control_surface": {"files": controls() if files is None else files,
                                 "unknowns": unknowns or [], "generation": generation},
            "_symlink_references": (symlinks or [], []),
            "_process_references": (processes or [], []),
            "_open_references": (opened or [], []),
            "_protected_reasons": protected or [],
        }
        for name, value in values.items():
            stack.enter_context(patch.object(guard, name, return_value=value))
        stack.enter_context(patch.object(Path, "is_file", return_value=False))
        yield


class LegacyEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = module(SOURCE.read_text(), "original_guard")
        cls.guard = module(build()[0], "candidate_guard")

    def prove(self, guard=None, target=None, **kwargs):
        guard = guard or self.guard
        with probes(guard, **kwargs):
            return guard.prove_before_mutate(target or TARGETS[0], "remove_tree", classification="CACHE")

    def test_fresh_source_and_all_document_pins(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), SOURCE_SHA256)
        for row in MANIFEST:
            raw = (INPUTS / row["name"]).read_bytes()
            self.assertEqual(len(raw), row["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row["sha256"])
        self.assertEqual(hashlib.sha256(MAINTENANCE.read_bytes()).hexdigest(), MAINTENANCE_SHA)

    def test_reproducible_candidate_and_patch_without_d73(self):
        candidate, delta = build()
        self.assertEqual(candidate, (HERE / "legacy_pre_mutation_consumer_proof_candidate.py").read_text())
        self.assertEqual(delta, (HERE / "legacy-uv-reference-evidence.patch").read_text())
        self.assertNotIn("semantic_edges", candidate)
        self.assertNotIn("semantic_trust", candidate)

    def test_original_safety_probes_revalidation_and_decision_are_unchanged(self):
        original = {n.name: n for n in ast.parse(SOURCE.read_text()).body if isinstance(n, ast.FunctionDef)}
        candidate = {n.name: n for n in ast.parse(build()[0]).body if isinstance(n, ast.FunctionDef)}
        for name in ("snapshot", "_tree_snapshot", "_process_references", "_open_references",
                     "_symlink_references", "_protected_reasons", "revalidate_before_mutate"):
            self.assertEqual(ast.dump(original[name]), ast.dump(candidate[name]), name)
        def safe_assignment(function):
            return next(ast.dump(n) for n in ast.walk(function) if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "safe" for t in n.targets))
        self.assertEqual(safe_assignment(original["prove_before_mutate"]),
                         safe_assignment(candidate["prove_before_mutate"]))

    def test_exact_documents_have_580_values_plus_one_member_name(self):
        total = 0
        member_names = 0
        counts = []
        for record in controls():
            pointers = set()
            count = 0
            for target in TARGETS:
                if self.guard._path_mentions(target, record["text"]):
                    result = self.guard._old_uv_reference_evidence(target, record, ROOT)
                    self.assertNotEqual(result["kind"], "UNCLASSIFIED_TEXT_REFERENCE")
                    self.assertFalse(result["retirement_qualified"])
                    self.assertTrue(result["blocks_mutation"])
                    self.assertLessEqual(len(result["pointer_samples"]), 2)
                    self.assertNotIn(result["pointers_sha256"], pointers)
                    pointers.add(result["pointers_sha256"])
                    count += result["literal_count"]
                    member_names += result["member_name_count"]
            counts.append(count)
            total += count
        self.assertEqual(counts, [2, 1, 1, 1, 112, 1, 463])
        self.assertEqual(total, 581)
        self.assertEqual(member_names, 1)

    def test_seven_and_two_consumer_sets_are_not_overridden(self):
        for target, expected in zip(TARGETS, [7, 2]):
            before = self.prove(self.original, target)
            after = self.prove(target=target)
            for field in ("safe", "status", "consumers", "unknowns", "protected_reasons", "reasons"):
                self.assertEqual(after[field], before[field], field)
            self.assertEqual(len(after["consumers"]["text"]), expected)
            self.assertEqual(len(after["reference_evidence"]), expected)
            self.assertFalse(after["safe"])

    def test_historical_109_names_are_not_requalified_as_new_capacity(self):
        phase = json.loads((INPUTS / "3-phase-b-result.json").read_bytes())
        transaction = next(g for g in phase["groups"] if g["id"] == "cache-old-upgrade-simple-v21")
        self.assertEqual(transaction["removed_file_or_link_count"], 109)
        self.assertEqual(transaction["manifest_sha256"], MANIFEST[4]["sha256"])
        result = self.guard._old_uv_reference_evidence(TARGETS[0], controls()[4], ROOT)
        self.assertEqual(result["kind"], "RECOVERY_MANIFEST_LITERAL")
        self.assertEqual(result["dependency_status"], "UNKNOWN_READER_AND_RESTORE_OBLIGATION")
        self.assertFalse(result["retirement_qualified"])
        self.assertNotIn("reclaimed_bytes", result)

    def test_content_drift_cannot_reuse_a_pin(self):
        record = controls()[0]
        record["text"] += "\n"
        result = self.guard._old_uv_reference_evidence(TARGETS[0], record, ROOT)
        self.assertEqual(result["kind"], "UNCLASSIFIED_TEXT_REFERENCE")
        self.assertFalse(self.prove(files=[record])["safe"])

    def test_unknown_json_and_malformed_input_cannot_use_field_names_as_authority(self):
        for text in (json.dumps({"items": [{"original_cache": str(TARGETS[0])}]}),
                     '{"path":"' + str(TARGETS[0]),
                     json.dumps({"restore": str(TARGETS[0])})):
            record = source_record(text, "/opt/quant-fabric/04_reports/fixture.json")
            result = self.guard._old_uv_reference_evidence(TARGETS[0], record, ROOT)
            self.assertEqual(result["kind"], "UNCLASSIFIED_TEXT_REFERENCE")
            self.assertFalse(self.prove(files=[record])["safe"])

    def test_only_two_exact_cache_roots_are_in_scope(self):
        for target in (TARGETS[0] / "simple-v21", TARGETS[0].parent,
                       Path(str(TARGETS[0]) + "-other"), ROOT / "memory"):
            self.assertIsNone(self.guard._old_uv_reference_evidence(target, controls()[0], ROOT))

    def test_direct_open_import_restore_sources_stay_vetoes(self):
        for text in ("open(%r + '/file')" % str(TARGETS[0]),
                     "import sys\nsys.path.insert(0, %r)\nimport package" % str(TARGETS[0]),
                     "restore_tree(%r)" % str(TARGETS[0])):
            record = source_record(text)
            proof = self.prove(files=[record])
            self.assertFalse(proof["safe"])
            self.assertEqual(proof["consumers"]["text"], [record["path"]])
            self.assertEqual(proof["reference_evidence"][0]["kind"], "UNCLASSIFIED_TEXT_REFERENCE")

    def test_dynamic_restore_reader_does_not_receive_literal_exemption(self):
        manifest = controls()[4]
        reader = source_record("m = read_json(%r)\nfor item in m['items']:\n    restore(item['path'])\n" % manifest["path"])
        proof = self.prove(files=[manifest, reader])
        self.assertFalse(proof["safe"])
        self.assertIn(manifest["path"], proof["consumers"]["text"])

    def test_existing_module_import_detection_stays_active(self):
        target = ROOT / "10_scripts/runtime.py"
        proof = self.prove(target=target, files=[source_record("import runtime")])
        self.assertFalse(proof["safe"])
        self.assertTrue(proof["consumers"]["imports"])

    def test_live_open_inflight_symlink_and_protected_positives_stay_blocked(self):
        for kwargs in ({"processes": [{"pid": "fixture", "cmdline": "uv sync"}]},
                       {"opened": [str(TARGETS[0] / "archive-v0/library.so")]},
                       {"symlinks": ["/opt/quant-fabric/06_services/current"]},
                       {"protected": ["minimum_rollback"]}):
            self.assertFalse(self.prove(files=[], **kwargs)["safe"])

    def test_unknowns_are_not_masked_by_historical_documents(self):
        unknowns = [{"origin": "fixture", "reason": "unreadable_or_missing_consumer"}]
        proof = self.prove(unknowns=unknowns)
        self.assertFalse(proof["safe"])
        self.assertEqual(proof["status"], "ABSTAIN_UNKNOWN")
        self.assertEqual(proof["unknowns"], unknowns)

    def test_no_new_permissive_decision_for_no_consumer_fixture(self):
        before = self.prove(self.original, files=[])
        after = self.prove(files=[])
        self.assertTrue(before["safe"])
        self.assertEqual(after["safe"], before["safe"])
        self.assertEqual(after["reference_evidence"], [])

    def test_add_file_keeps_late_strong_origins_and_reads_once(self):
        path = ROOT / "10_scripts/fixture.py"
        records, unknowns = {}, []
        with patch.object(Path, "is_file", return_value=True), \
             patch.object(Path, "is_symlink", return_value=False), \
             patch.object(self.guard, "_read_text", return_value=("fixture", None)) as reader, \
             patch.object(self.guard, "_sha256_file", return_value="fixture-hash"):
            for origin in ("referenced_by:inventory.json", "imported_by:runtime.py", "sourced_by:restore.sh", "imported_by:runtime.py"):
                self.guard._add_file(records, path, unknowns, origin)
        self.assertEqual(reader.call_count, 1)
        self.assertEqual(unknowns, [])
        self.assertEqual(records[str(path)]["origins"],
                         ["referenced_by:inventory.json", "imported_by:runtime.py", "sourced_by:restore.sh"])

    def test_surface_generation_binds_all_origins(self):
        def surface(origins):
            def seed(records, unknowns):
                records["fixture"] = {"path": Path("fixture"), "text": "", "sha256": "same",
                                      "origin": "referenced_by:inventory", "origins": origins}
            with patch.object(self.guard, "_system_control_files", side_effect=seed), \
                 patch.object(self.guard, "_hermes_job_files"), \
                 patch.object(self.guard, "_expand_control_graph"):
                return self.guard._control_surface(ROOT)
        one = surface(["referenced_by:inventory"])
        two = surface(["referenced_by:inventory", "imported_by:runtime"])
        reverse = surface(["imported_by:runtime", "referenced_by:inventory"])
        self.assertNotEqual(one["generation"], two["generation"])
        self.assertEqual(two["generation"], reverse["generation"])

    def test_revalidation_rejects_graph_drift_and_new_live_open(self):
        proof = self.prove(files=[])
        for kwargs in ({"generation": "changed-origins"}, {"opened": ["fixture-open"]}):
            with probes(self.guard, files=[], **kwargs):
                checked = self.guard.revalidate_before_mutate(proof)
            self.assertFalse(checked["safe"])

    def test_original_maintenance_carries_typed_evidence_without_patch(self):
        with patch.dict(sys.modules, {"pre_mutation_consumer_proof": self.guard}), \
             patch.object(sys, "path", list(sys.path)):
            maintenance = module(MAINTENANCE.read_text(), "original_maintenance")
        with probes(self.guard), patch.object(maintenance, "record_path", return_value={"exists": True, "bytes": 512}):
            prepared = maintenance.prepare_target({"key": "old_upgrade_uv_fixture", "path": str(TARGETS[0]),
                                                   "kind": "remove_tree", "classification": "CACHE"})
        self.assertFalse(prepared["consumer_proof"]["safe"])
        self.assertNotEqual(prepared["decision"], "READY")
        self.assertEqual(len(prepared["consumer_proof"]["reference_evidence"]), 7)
        with patch.object(maintenance.shutil, "rmtree", side_effect=AssertionError("deletion forbidden")), \
             patch.object(Path, "unlink", side_effect=AssertionError("deletion forbidden")):
            self.assertIs(maintenance.execute_prepared(prepared), prepared)

    def registry_fixture(self):
        raw = REGISTRY.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), REGISTRY_SHA)
        tree = ast.parse(raw)
        functions = {"stable_hash", "manifest_id", "declared_root_sha256", "valid_sha256",
                     "prior_root_binding", "manifest_identity", "manifest_role", "role_policy",
                     "delivery_key", "mutable_snapshot_manifest", "discover_new"}
        constants = {"CURRENT_DELIVERY_TASK_ID", "PACKAGE_MANIFEST_SCHEMA", "HISTORICAL_ATTACHMENT_MARKERS"}
        nodes = [node for node in tree.body if
                 isinstance(node, ast.FunctionDef) and node.name in functions or
                 isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in constants for t in node.targets)]
        self.assertEqual({n.name for n in nodes if isinstance(n, ast.FunctionDef)}, functions)
        namespace = {"Path": Path, "json": json, "hashlib": hashlib}
        import __future__
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(REGISTRY), "exec",
                     flags=__future__.annotations.compiler_flag), namespace)
        bodies = {Path(row["path"]): (INPUTS / row["name"]).read_bytes() for row in (MANIFEST[2], MANIFEST[4])}
        calls, events = [], []

        def read_json(path):
            calls.append(("json", str(path)))
            return json.loads(bodies[path])

        def sha256_file(path):
            calls.append(("hash", str(path)))
            return hashlib.sha256(bodies[path]).hexdigest()

        def append_event(row, known_ids):
            events.append(row)
            return True

        namespace.update(read_json=read_json, sha256_file=sha256_file,
                         manifest_paths=lambda: list(bodies), root_sha256=lambda: "a" * 64,
                         append_event=append_event)
        return namespace, calls, events, bodies

    def test_real_registry_discovery_reads_two_actual_manifests_not_cache_items(self):
        namespace, calls, events, bodies = self.registry_fixture()
        self.assertEqual(namespace["discover_new"](set(), []), 2)
        self.assertEqual(len(calls), 6)
        self.assertEqual({path for _, path in calls}, {str(p) for p in bodies})
        self.assertEqual({row["event_type"] for row in events}, {"HISTORICAL_MANIFEST_DISCOVERED"})
        self.assertTrue(all(not row["canonical_accepted"] for row in events))
        self.assertEqual(namespace["discover_new"](set(), list(events)), 0)
        self.assertTrue(all(not any(str(t) in path for t in TARGETS) for _, path in calls))

    def test_real_registry_reclassification_does_not_prove_restore_or_all_modes(self):
        namespace, calls, events, bodies = self.registry_fixture()
        namespace["discover_new"](set(), [])
        previous = [dict(row, status="NEW_UNREVIEWED", registry_role="CURRENT_FROZEN_DELIVERY") for row in events]
        events.clear()
        self.assertEqual(namespace["discover_new"](set(), previous), 2)
        self.assertEqual({row["event_type"] for row in events}, {"DELIVERY_ROLE_RECLASSIFIED"})
        self.assertEqual({path for _, path in calls}, {str(p) for p in bodies})
        self.assertFalse(self.prove()["safe"])


if __name__ == "__main__":
    unittest.main()
