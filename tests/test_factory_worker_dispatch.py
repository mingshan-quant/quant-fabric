"""Exercise only the extracted typed dispatch; never start the live Worker."""
import ast
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "runtime/worker/local_worker_client.py"


class DispatchTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.read_text())
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and
                      n.name == "_execute_worker_system_observability")
        # Other observability branches are not part of this isolated invocation.
        namespace = {"VERSION": "1.1.23.156"}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), "exec"), namespace)
        self.call = namespace[method.name]
        self.finalize = mock.Mock(side_effect=lambda task, kind, result: result)
        self.worker = SimpleNamespace(_runtime_instance_id="fixture-generation",
            _runtime_source_hash="fixture-source", _finalize_light_evidence=self.finalize)

    def test_exact_handlers_preserve_result_and_bind_runtime(self):
        cases = (("qf-factory-maintenance-snapshot-20261009-v3", "qf_factory_maintenance_snapshot", "run_snapshot"),
                 ("qf-windows-private-preflight-20261009-v3", "qf_windows_private_maintenance", "run_preflight"))
        for contract, name, entry in cases:
            with self.subTest(contract=contract):
                module = ModuleType(name)
                handler = mock.Mock(return_value={"status_ok": False, "phase": "FIXTURE_HELD"})
                setattr(module, entry, handler)
                params = {"maintenance_contract": contract, "claim_custody": "must_not_fall_through"}
                with mock.patch.dict(sys.modules, {name: module}):
                    result = self.call(self.worker, "fixture-task", params)
                handler.assert_called_once_with("fixture-task", params, worker=self.worker)
                self.assertEqual(result["phase"], "FIXTURE_HELD")
                self.assertFalse(result["status_ok"])
                self.assertFalse(result["economic_rerun"])
                self.assertFalse(result["engine_started"])
                self.assertEqual(result["runtime_instance_id"], "fixture-generation")
                self.assertEqual(result["source_sha256"], "fixture-source")

    def test_present_unknown_or_null_contract_never_uses_legacy_query(self):
        for contract in (None, "", "unknown", False, [], {},
                         "qf-factory-maintenance-snapshot-20261008-v1",
                         "qf-factory-maintenance-snapshot-20261008-v2",
                         "qf-windows-private-preflight-20261008-v1",
                         "qf-windows-private-preflight-20261008-v2"):
            with self.subTest(contract=contract):
                result = self.call(self.worker, "fixture-task", {
                    "maintenance_contract": contract, "claim_custody": "forbidden"})
                self.assertFalse(result["status_ok"])
                self.assertEqual(result["first_cause"], "unknown_maintenance_contract")
                self.assertFalse(result["legacy_fallthrough_allowed"])
                self.assertEqual(result["worker_version"], "1.1.23.156")


if __name__ == "__main__":
    unittest.main()
