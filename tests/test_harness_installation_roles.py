"""Exercise the actual non-booting Node program with immutable local fixtures."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / "runtime/worker/deepseek_harness_canary.py").read_text())
PROGRAM = next(ast.literal_eval(n.value) for n in tree.body
               if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                   t.id == "ROUTING_PROGRAM" for t in n.targets))
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node required to verify actual composition program")
class InstallationRoles(unittest.TestCase):
    def probe(self, roles, mutate=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = []
            for role in roles:
                path = Path(NODE).resolve() if role == "node" else root / role
                if role != "node":
                    path.write_text("{}" if role == "package" else "fixture\n")
                raw = path.read_bytes()
                files.append({"role": role, "path": str(path),
                              "sha256": hashlib.sha256(raw).hexdigest()})
            if mutate:
                mutate(files)
            request = {"anchor": str(root / "package"), "installation": {"files": files},
                       "cwd": str(root)}
            result = subprocess.run([NODE, "-e", PROGRAM], input=json.dumps(request),
                text=True, capture_output=True, timeout=10,
                env={"PATH": str(Path(NODE).parent)}, cwd=root)
            self.assertEqual(result.returncode, 2)
            data = json.loads(result.stdout)
            self.assertTrue(data["no_model_call"])
            self.assertTrue(data["read_only"])
            return data["failure_reason"]

    def test_legacy_four_and_relay_five_reach_actual_package_validation(self):
        for roles in (["launcher", "package", "entry", "node"],
                      ["launcher", "delegate_launcher", "package", "entry", "node"]):
            with self.subTest(roles=roles):
                self.assertEqual(self.probe(roles), "INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED")

    def test_reject_incomplete_duplicate_and_unknown_roles(self):
        for roles in (["launcher", "package", "entry"],
                      ["launcher", "package", "entry", "node", "node"],
                      ["launcher", "package", "entry", "node", "unknown"],
                      ["delegate_launcher", "package", "entry", "node"]):
            with self.subTest(roles=roles):
                self.assertEqual(self.probe(roles), "INSTALLATION_INPUT_CONTRACT_FAILED")

    def test_changed_delegate_bytes_and_node_hash_remain_guarded(self):
        roles = ["launcher", "delegate_launcher", "package", "entry", "node"]
        def change_delegate(files):
            Path(files[1]["path"]).write_text("mutated\n")
        self.assertEqual(self.probe(roles, change_delegate), "INSTALLATION_CHANGED_BEFORE_COMPOSITION")
        def invalid_node(files):
            files[-1]["sha256"] = "not_a_hash"
        self.assertEqual(self.probe(roles, invalid_node), "INSTALLATION_INPUT_CONTRACT_FAILED")


if __name__ == "__main__":
    unittest.main()
