"""Counterexamples from exact helper function ASTs, with no helper main calls."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock

HERE = Path(__file__).resolve().parents[1]


def function(path, name, namespace):
    tree = ast.parse(path.read_bytes(), str(path))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
    if len(nodes) != 1:
        raise AssertionError("ambiguous function: " + name)
    exec(compile(ast.Module(body=[nodes[0]], type_ignores=[]), str(path), "exec"), namespace)
    return namespace[name]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class FixedTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 9, 30, 14, 40, tzinfo=timezone.utc)


class HelperCounterexamples(unittest.TestCase):
    def test_rollback_accepts_not_yet_created_new_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            registry = root / "registry.json"; registry.write_bytes(b"before")
            target = root / "new-helper.py"
            original_restore = Mock()
            namespace = {"U": types.SimpleNamespace(require=require, raw=lambda p: p.read_bytes()),
                         "changed": {target: b"candidate"}, "original_restore": original_restore}
            restore = function(HERE / "deploy_accepted.py", "restore", namespace)
            # Atomic write failed before creating a new source. Original state
            # is still absent and must be an allowed rollback CAS identity.
            restore({target: None}, registry, b"before", b"after")
            original_restore.assert_called_once()

    def test_rollback_rejects_foreign_existing_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            registry = root / "registry.json"; registry.write_bytes(b"before")
            target = root / "new-helper.py"; target.write_bytes(b"foreign")
            original_restore = Mock()
            namespace = {"U": types.SimpleNamespace(require=require, raw=lambda p: p.read_bytes()),
                         "changed": {target: b"candidate"}, "original_restore": original_restore}
            restore = function(HERE / "deploy_accepted.py", "restore", namespace)
            with self.assertRaisesRegex(ValueError, "rollback_owned_file_CAS"):
                restore({target: None}, registry, b"before", b"after")
            original_restore.assert_not_called()

    def resource_fixture(self):
        tree = ast.parse((HERE / "resource_runtime.py").read_bytes())
        constants = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in {"LIMITS", "PHASES"}:
                    constants[node.targets[0].id] = ast.literal_eval(node.value)
        root = Path("/isolated-does-not-exist")
        resource_path = root / "resource.json"
        resource_ref = {"path": "resource.json", "sha256": "r"}
        runtime_ref = {"path": "resource_runtime.py", "sha256": "code"}
        rows = [{"intent": {"path": "old/" + str(i), "sha256": "i"},
                 "receipt": {"path": "receipt/" + str(i), "sha256": "c"}} for i in range(23)]
        inventory = {r["intent"]["path"]: {} for r in rows}
        value = {"limits": constants["LIMITS"], "runtime": runtime_ref,
                 "expires_at": "2026-09-30T14:45:00+00:00",
                 "parent": {"path": "parent", "sha256": "p"},
                 "source": {"path": "source", "sha256": "s"},
                 "original_config": {"path": "config", "sha256": "c"},
                 "history": {"path": "history", "sha256": "h"}}
        guard = types.SimpleNamespace(inventory=Mock(side_effect=lambda root: inventory))
        def checked(ref):
            if ref["path"] == "history":
                return json.dumps(rows).encode()
            return json.dumps({"expires_at": "2026-09-30T14:45:00+00:00"}).encode()
        R = types.SimpleNamespace(retained=lambda: (object(), guard), require=require,
            raw=lambda path: json.dumps(value).encode(), checked=checked,
            ref=lambda path: resource_ref if path == resource_path else runtime_ref)
        C = types.SimpleNamespace(verify_capture=Mock())
        namespace = dict(constants, R=R, C=C, ROOT=root, RESOURCE=resource_path,
                         datetime=FixedTime, timezone=timezone, Path=Path, json=json,
                         __file__=str(HERE / "resource_runtime.py"),
                         intent=lambda p: root / ("extra/" + p))
        validate = function(HERE / "resource_runtime.py", "validate", namespace)
        return validate, value, rows, inventory, C

    def test_valid_resource_keeps_23_and_only_two_extra_calls(self):
        validate, value, rows, inventory, C = self.resource_fixture()
        self.assertEqual(len(validate()[3]), 23)
        self.assertEqual(C.verify_capture.call_count, 23)
        for phase in ("qualification", "runtime"):
            inventory["extra/" + phase] = {"resource_revision": {"path": "resource.json", "sha256": "r"}}
        self.assertEqual(len(validate()[3]), 25)
        inventory["extra/unauthorized"] = {}
        with self.assertRaisesRegex(ValueError, "monotonic_inventory"):
            validate()

    def test_expiry_14_45_rejects_after_original_window(self):
        validate, value, _, _, _ = self.resource_fixture()
        value["expires_at"] = "2026-09-30T14:39:00+00:00"
        with self.assertRaisesRegex(ValueError, "original_review_window"):
            validate()

    def test_resource_cannot_extend_parent_14_45_deadline(self):
        validate, value, _, _, _ = self.resource_fixture()
        value["expires_at"] = "2026-09-30T15:45:00+00:00"
        with self.assertRaises(ValueError):
            validate()

    def test_history23_cannot_be_one_capture_duplicated_23_times(self):
        validate, _, rows, inventory, _ = self.resource_fixture()
        rows[:] = [copy.deepcopy(rows[0]) for _ in range(23)]
        inventory.clear(); inventory[rows[0]["intent"]["path"]] = {}
        with self.assertRaises(ValueError):
            validate()

    def test_historical_request_context_selects_current_renderer_only(self):
        source = HERE / "candidate/10_scripts/research_supply_migration.py"
        old = {"schema_version": "expression", "expression_capability": {"operators": ["add"]},
               "renderer_revision": {"current_renderer": {"path": "current.py", "sha256": "old-pin"}}}
        current = copy.deepcopy(old)
        current["renderer_revision"]["current_renderer"]["sha256"] = "new-pin"
        current["historical_expression_migration"] = {"path": "old-signed.json", "sha256": "old"}
        enc = lambda v: json.dumps(v, sort_keys=True).encode()
        namespace = {"sha": lambda b: hashlib.sha256(b).hexdigest(), "encoded": enc,
                     "require": require, "EXPRESSION_SCHEMA": "expression",
                     "resolve": Mock(return_value=current),
                     "reference": Mock(return_value={"scope": old})}
        expression_context = function(source, "expression_context", namespace)
        renderer = function(source, "renderer_reference", namespace)
        context = {"expression_capability": expression_context(old)}
        saved = copy.deepcopy(context)
        self.assertEqual(renderer(None, {}, context), current["renderer_revision"]["current_renderer"])
        self.assertEqual(context, saved)
        context["expression_capability"]["migration_scope_sha256"] = "forged"
        with self.assertRaisesRegex(ValueError, "expression_context_identity"):
            renderer(None, {}, context)


if __name__ == "__main__":
    unittest.main()
