import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import governance_completion as g


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.binding = {"mission": "mission", "batch": "batch", "artifacts": {}}
        for name, schema in g.SCHEMAS.items():
            value = {"schema_version": schema, "role": g.ROLE,
                     "mission": "mission", "batch": "batch",
                     "state": "RECEIVED_AND_INTAKEN__NOT_ACCEPTED" if name == "receiving"
                     else "PENDING_REGISTRATION__MATERIAL_PRECONDITION_UNMET"}
            self.put(name, value)
        self.native = {"exit_code": 1, "reason": "max_tool_iterations", "status": "partial"}

    def put(self, name, value):
        data = json.dumps(value).encode()
        path = self.root / (name + ".json")
        path.write_bytes(data)
        self.binding["artifacts"][name] = {"path": path.name, "sha256": hashlib.sha256(data).hexdigest()}

    def result(self):
        return g.reconcile(self.root, self.binding, self.native)

    def test_partial_valid_pair_keeps_exit_and_pending(self):
        r = self.result()
        self.assertEqual(r["native_execution"]["exit_code"], 1)
        self.assertFalse(r["registration_performed"])
        self.assertFalse(r["expiry_started"])
        self.assertEqual(r["model_calls"], 0)

    def test_replay_identical_no_writes(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        self.assertEqual(self.result(), self.result())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_success_without_pair_fails(self):
        self.native = {"exit_code": 0, "status": "complete"}
        (self.root / "decision.json").unlink()
        with self.assertRaises(OSError): self.result()

    def test_mutation_fails(self):
        with (self.root / "decision.json").open("ab") as f: f.write(b" ")
        with self.assertRaisesRegex(ValueError, "hash_mismatch"): self.result()

    def test_wrong_scope_even_if_hash_matches(self):
        d = json.loads((self.root / "decision.json").read_text())
        d["mission"] = "wrong"
        self.put("decision", d)
        with self.assertRaisesRegex(ValueError, "scope_mismatch"): self.result()

    def test_symlink_rejected(self):
        p = self.root / "decision.json"
        p.rename(self.root / "real.json")
        p.symlink_to("real.json")
        with self.assertRaises(OSError): self.result()

    def test_parent_symlink_rejected(self):
        (self.root / "linked").symlink_to(self.root, target_is_directory=True)
        self.binding["artifacts"]["decision"]["path"] = "linked/decision.json"
        with self.assertRaises(OSError): self.result()

    def test_traversal_rejected(self):
        self.binding["artifacts"]["decision"]["path"] = "../decision.json"
        with self.assertRaisesRegex(ValueError, "unsafe_reference"): self.result()

    def test_oversize_rejected(self):
        with patch.object(g, "MAX_BYTES", 3):
            with self.assertRaisesRegex(ValueError, "bounded_regular"): self.result()

    def test_exit_not_receipt_identity(self):
        first = self.result()
        self.native = {"exit_code": 0, "status": "complete"}
        self.assertEqual(first["identity"], self.result()["identity"])

    def test_identity_ignores_observation_metadata(self):
        first = self.result()
        self.binding["observed_at"] = "later"
        self.binding["artifacts"]["decision"]["observed_at"] = "later"
        self.assertEqual(first["identity"], self.result()["identity"])

    def test_projection_detached_from_inputs(self):
        result = self.result()
        before = copy.deepcopy(result)
        self.binding["artifacts"]["decision"]["sha256"] = "mutated"
        self.native["exit_code"] = 0
        self.assertEqual(before, result)

    def test_aux_input_bounded_regular(self):
        for name in ("binding", "native"):
            with self.subTest(name=name):
                path = self.root / name
                path.write_text("{}")
                self.assertEqual(g.read_input(path), {})
                with patch.object(g, "MAX_BYTES", 1):
                    with self.assertRaisesRegex(ValueError, "bounded_regular"):
                        g.read_input(path)
                path.unlink()
                os.mkfifo(path)
                with self.assertRaisesRegex(ValueError, "bounded_regular"):
                    g.read_input(path)
                path.unlink()
                path.symlink_to(self.root / "decision.json")
                with self.assertRaises(OSError): g.read_input(path)

    def test_role_rejected(self):
        d = json.loads((self.root / "receiving.json").read_text())
        d["role"] = "ACCEPTOR"
        self.put("receiving", d)
        with self.assertRaisesRegex(ValueError, "role_or_schema"): self.result()

    def test_complete_does_not_authorize_dispatch(self):
        self.native = {"exit_code": 0, "status": "complete"}
        self.assertEqual(self.result()["worker_dispatches"], 0)
        self.assertFalse(self.result()["independent_acceptance"])

    def test_unsafe_launcher_rejected(self):
        valid = dict(toolsets=["file"], output_format="stream-json", run_seconds=150,
                     max_tool_seconds=20, finalize_seconds=30, unit_seconds=210)
        self.assertEqual(g.validate_launch(valid), valid)
        for key, value in [("toolsets", ["file", "terminal"]), ("unit_seconds", 170),
                           ("output_format", "text"), ("run_seconds", 0)]:
            candidate = copy.deepcopy(valid); candidate[key] = value
            with self.assertRaises(ValueError): g.validate_launch(candidate)


if __name__ == "__main__":
    unittest.main()
