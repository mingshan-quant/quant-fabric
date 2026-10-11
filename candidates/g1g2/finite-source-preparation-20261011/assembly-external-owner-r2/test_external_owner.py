"""Exact external-owner transport tests; no native or economic authority."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


m = load("external_owner_assembly", HERE / "assemble.py")
SCOPE = HERE / "SCOPE_SOURCES_RUN_AD4A_EXTERNAL.json"
RAW = SCOPE.read_bytes()
PIN = hashlib.sha256(RAW).hexdigest()
ORIGINAL = json.loads(RAW)


class ExternalOwnerTests(unittest.TestCase):
    def check_value(self, value):
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            path = Path(directory) / "scope.json"
            raw = json.dumps(value).encode()
            path.write_bytes(raw)
            return m.scope_binding(path, hashlib.sha256(raw).hexdigest())

    def test_actual_ad4a_external_scope(self):
        result = m.scope_binding(SCOPE, PIN)
        self.assertEqual(result["source_count"], 84)
        self.assertEqual(len(result["source_pins"]), 31)
        self.assertEqual(result["consumer_owners"]["observer_candidate_bridge"]["path"],
                         ORIGINAL["consumer_owners"]["observer_candidate_bridge"]["target"])
        self.assertEqual(result["profile"]["sha256"],
                         "ad4a7a704069cc26a64e42019edeb0d8e14956109bef5fbe31f1934f1b7459e2")
        self.assertEqual(result["native_installation"], "NOT_INFERRED_FROM_SOURCE_REFS")

    def test_old_internal_mapping_still_supported(self):
        old = HERE.parent / "assembly-parameterized-r1/SCOPE_SOURCES_RUN610.json"
        result = m.scope_binding(old, hashlib.sha256(old.read_bytes()).hexdigest())
        self.assertEqual(result["consumer_owners"]["observer_candidate_bridge"]["path"],
                         result["runtime_source_directory"] + "/observer_candidate_bridge.py")

    def test_external_not_silently_accepted_as_v1(self):
        value = copy.deepcopy(ORIGINAL)
        value["schema_version"] = "main_finite_assembly_scope_sources_v1"
        del value["external_entrypoint_scope"]
        with self.assertRaisesRegex(ValueError, "observer_profile_binding"):
            self.check_value(value)

    def test_missing_scope_reference(self):
        value = copy.deepcopy(ORIGINAL)
        del value["external_entrypoint_scope"]
        with self.assertRaisesRegex(ValueError, "scope_sources_fields"):
            self.check_value(value)

    def test_extra_fields_not_authority(self):
        value = copy.deepcopy(ORIGINAL)
        value["grant"] = "invented"
        with self.assertRaisesRegex(ValueError, "scope_sources_fields"):
            self.check_value(value)

    def test_unlisted_external_target(self):
        value = copy.deepcopy(ORIGINAL)
        value["consumer_owners"]["observer_candidate_bridge"]["target"] = "10_scripts/other.py"
        with self.assertRaisesRegex(ValueError, "observer_external_entry_binding"):
            self.check_value(value)

    def test_target_traversal(self):
        value = copy.deepcopy(ORIGINAL)
        value["consumer_owners"]["observer_candidate_bridge"]["target"] = "04_reports/../other.py"
        with self.assertRaisesRegex(ValueError, "root_relative_path"):
            self.check_value(value)

    def test_owner_scope_pin_drift(self):
        value = copy.deepcopy(ORIGINAL)
        value["external_entrypoint_scope"]["source"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source_pin"):
            self.check_value(value)

    def test_owner_code_pin_drift(self):
        value = copy.deepcopy(ORIGINAL)
        value["consumer_owners"]["observer_candidate_bridge"]["source"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source_pin"):
            self.check_value(value)

    def test_same_bad_scope_hash_refuses(self):
        with self.assertRaisesRegex(ValueError, "source_pin"):
            m.scope_binding(SCOPE, "0" * 64)

    def test_scope_payload_schema_and_pin_are_both_checked(self):
        for operation, reason in [
            (lambda x: x.update(schema_version="anything"), "external_scope_fields"),
            (lambda x: x.update(import_modules=[]), "external_scope_fields"),
            (lambda x: x["entrypoints"].update({"/tmp/foreign.py": "0" * 64}),
             "external_scope_target"),
            (lambda x: x["entrypoints"].update({"/opt/quant-fabric/foreign.py": "bad"}),
             "external_scope_digest"),
        ]:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory(dir=HERE) as d:
                value = copy.deepcopy(ORIGINAL)
                body = json.loads(Path(value["external_entrypoint_scope"]["source"]["path"]).read_bytes())
                operation(body)
                raw = json.dumps(body).encode()
                path = Path(d) / "owner.json"
                path.write_bytes(raw)
                value["external_entrypoint_scope"]["source"] = {
                    "path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                with self.assertRaisesRegex(ValueError, reason):
                    self.check_value(value)

    def test_local_symlink_does_not_supply_source(self):
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            value = copy.deepcopy(ORIGINAL)
            ref = value["external_entrypoint_scope"]["source"]
            link = Path(d) / "alias.json"
            link.symlink_to(ref["path"])
            ref["path"] = str(link)
            with self.assertRaises(ValueError):
                self.check_value(value)


if __name__ == "__main__":
    m.sys.addaudithook(m.audit)
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(ExternalOwnerTests))
    print(json.dumps({"tests": result.testsRun, "failures": len(result.failures),
                      "errors": len(result.errors), "authority": False, "dispatch": False}))
    raise SystemExit(not result.wasSuccessful())
