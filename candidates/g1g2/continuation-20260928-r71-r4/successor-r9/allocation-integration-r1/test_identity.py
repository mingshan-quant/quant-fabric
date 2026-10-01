"""Fresh-process version checks; only signed acceptance is a named test double."""
import atexit
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TEMP = tempfile.TemporaryDirectory(prefix="identity-not-authority-", dir=HERE)
ROOT = Path(TEMP.name)
atexit.register(TEMP.cleanup)
sys.path.insert(0, str(ROOT / "10_scripts"))
os.environ["QF_ROOT"] = str(ROOT)
DEST = ROOT / "10_scripts"
DEST.mkdir()
for source in (HERE.parent / "hub-versioned-source/snapshot/10_scripts",
               HERE.parent / "versioned-integration-r2/10_scripts", HERE / "10_scripts"):
    for path in sorted(source.glob("*.py")):
        shutil.copyfile(path, DEST / path.name)


def guard(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
        raise RuntimeError("offline_no_network_or_process")
    if event == "open":
        path, mode, flags = args
        if ((mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024)):
            if not isinstance(path, int) and not Path(path).resolve().is_relative_to(HERE):
                raise RuntimeError("write_outside_candidate")


sys.addaudithook(guard)
import research_development_finite_allocation as F
import research_proposal_interface as I
import research_material_contract as M
import research_supply_versions as V
import canonical_delivery_registry as R
from research_development_supply_contract import encoded, sha


def put(rel, value):
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded(value))
    return {"path": rel, "sha256": sha(path.read_bytes())}


class IdentityTests(unittest.TestCase):
    def setUp(self):
        root_ref = put("00_root_seed/SYNTHETIC.json", {"not_authority": True})
        put("00_root_seed/current_root_package.json",
            {"path": str(ROOT / root_ref["path"]), "sha256": root_ref["sha256"]})
        self.root_binding = put("evidence/root-pin-NOT-A-SIGNATURE.json",
            {"active_root_sha256": root_ref["sha256"], "NOT_A_SIGNATURE": True})
        self.policy = dict(policy_id=F.PREFIX + "SYNTHETIC", template=put("evidence/template.json",
            {"materializer": {"dsl_source": {"path": "10_scripts/deterministic_hypothesis_dsl.py",
                "sha256": sha((DEST / "deterministic_hypothesis_dsl.py").read_bytes())}}}),
            proposal_interface=put("evidence/interface.json", I.interface_descriptor(ROOT)),
            material_contract=put("evidence/material.json", M.descriptor(ROOT)),
            consumer_version=put("evidence/consumer.json", V.consumer_descriptor(ROOT)))
        self.native = dict(policy=self.policy, material={"not_authority": True},
            predecessor_policy={"path": V.POLICY_PATH, "sha256": V.POLICY_SHA})
        self.bindings = {"decision": put("evidence/not-decision.json", {"NOT_AUTHORITY": True}),
                         "receiving": put("evidence/not-receiving.json", {"NOT_AUTHORITY": True})}
        self.q = dict(schema_version=F.QUALIFICATION_SCHEMA, policy_id=self.policy["policy_id"],
            decision=self.bindings["decision"], receiving=self.bindings["receiving"],
            predecessor_policy=self.native["predecessor_policy"], material=self.native["material"],
            proposal_interface=self.policy["proposal_interface"],
            source_pins={name: sha((DEST / name).read_bytes()) for name in F.REQUIRED_SOURCES},
            a1_qualification=put("evidence/a1-STUB.json", {"NOT_QUALIFIED": True}),
            adapter_qualification=put("evidence/acceptance-STUB.json",
                {"NOT_ACCEPTANCE": True, "signature": self.root_binding}))
        self.refresh()
        p = patch.object(I, "verify_registration_qualification",
                         side_effect=lambda root, ref, expected: expected)
        self.auth_double = p.start()
        self.addCleanup(p.stop)

    def refresh(self):
        self.bindings["qualification"] = put("evidence/qualification-STUB.json", self.q)

    def verify(self, live=True):
        return F.qualification(ROOT, self.bindings, self.native, live=live)

    def test_real_version_and_loaded_source_checks(self):
        self.assertEqual(self.verify(), self.q["source_pins"])
        self.auth_double.assert_called_once()

    def test_source_disk_drift(self):
        path = DEST / "research_development_finite_allocation.py"
        raw = path.read_bytes()
        try:
            path.write_bytes(raw + b"\n# drift\n")
            with self.assertRaisesRegex(ValueError, "live_source_identity"):
                self.verify()
        finally:
            path.write_bytes(raw)

    def test_refreshed_disk_pins_cannot_hide_loaded_old_version(self):
        path = DEST / "research_development_finite_allocation.py"
        raw = path.read_bytes()
        try:
            path.write_bytes(raw + b"\n# pretend new version after import\n")
            self.q["source_pins"][path.name] = sha(path.read_bytes())
            self.refresh()
            with self.assertRaisesRegex(ValueError, "live_source_identity"):
                self.verify()
        finally:
            path.write_bytes(raw)

    def test_foreign_loaded_module_path(self):
        with patch.object(F, "__file__", str(HERE / "10_scripts/research_development_finite_allocation.py")):
            with self.assertRaisesRegex(ValueError, "live_source_identity"):
                self.verify()

    def test_foreign_signature_root(self):
        with patch.object(R, "ROOT", ROOT / "foreign"):
            with self.assertRaisesRegex(ValueError, "signature_root_identity"):
                self.verify()

    def test_changed_active_root(self):
        new = put("00_root_seed/SYNTHETIC-CHANGED.json", {"not_authority": "changed"})
        put("00_root_seed/current_root_package.json",
            {"path": str(ROOT / new["path"]), "sha256": new["sha256"]})
        with self.assertRaisesRegex(ValueError, "active_root_changed"):
            self.verify()
        # Historical receipt verification does not substitute current roots.
        self.verify(live=False)

    def test_missing_source_pin(self):
        self.q["source_pins"].pop("canonical_delivery_registry.py")
        self.refresh()
        with self.assertRaisesRegex(ValueError, "qualification_sources"):
            self.verify()

    def test_changed_material_version_reference(self):
        self.policy["material_contract"] = put("evidence/wrong-material.json", {})
        with self.assertRaisesRegex(ValueError, "source_or_version_drift"):
            self.verify()

    def test_signature_verifier_failure_is_not_swallowed(self):
        self.auth_double.side_effect = ValueError("independent_signature_invalid")
        with self.assertRaisesRegex(ValueError, "independent_signature_invalid"):
            self.verify()

    def test_retired07_still_cannot_enter_live_versions(self):
        with self.assertRaisesRegex(RuntimeError, "retired07_no_live_use"):
            V.require_live_policy(ROOT, {"policy_id": V.POLICY_ID})


if __name__ == "__main__":
    unittest.main(verbosity=2)
