"""Affected v5 consumer checks only. No Worker/native process or original failed task."""
import ast
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
COMPONENT = HERE / "collector-component-r1"
BASE = HERE.parent / "transport182-r1"
WORK = next(p for p in HERE.parents if p.name == "r10-r2-business-continuation-20261010")
CLOUD = WORK / "deterministic-grant-intake-20261011/cloud-d-native-directory-eof-v5-r1"
SECRET = "SYNTHETIC_PRIVATE_NOT_REAL"
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "sqlite3.connect")) or event in ("os.system", "os.fork", "os.posix_spawn"):
        raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event == "import" and str(args[0]).split(".")[0] in ("requests", "httpx", "hermes", "openai", "fastapi"):
        raise RuntimeError("NO_APPLICATION_IMPORT")
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0]))
        if str(path).startswith("/opt/quant-fabric/"):
            raise RuntimeError("NO_PRODUCTION_READ")
        mode, flags = args[1], args[2]
        writing = any(c in (mode or "") for c in "wax+") or bool(flags & (os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR))
        if writing and not path.resolve().is_relative_to(HERE):
            raise RuntimeError("WRITE_OUTSIDE_CANDIDATE")


sys.addaudithook(audit)


def load(path):
    module = types.ModuleType("local_" + path.stem)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


m = load(COMPONENT / "collect_preflight183.py")
old = load(BASE / "caller-template-r1/collect_preflight182.py")
prep = load(HERE / "prepare183.py")
contract = m.fixed_diagnostic_contract()
old_contract = old.fixed_diagnostic_contract()
install = json.loads((COMPONENT / "source/INSTALL_DELTA.json").read_bytes())
NATIVE_SHA = next(row["sha256"] for row in contract["producer_source_pins"] if "native_pages" in row["install_path"])


def child(**changes):
    return {"schema": contract["child_schema"], "stage": "CHILD_NATIVE", "operation": "directory",
            "source_sha256": NATIVE_SHA, "predicate": "readonly_native_directory_stream_ACCESS_DENIED",
            "exception_class": "ValueError", "raw_error_exported": False, **changes}


def process(child_value=None, **changes):
    return {"schema": contract["process_schema"], "operation": "directory", "root_ordinal": 4,
            "source_sha256": NATIVE_SHA, "returncode": 1, "timeout": False, "tree_exit_confirmed": True,
            "process_outcome": "TERMINAL_UNPROVEN", "child": child_value, "source_recheck": "MATCH",
            "raw_error_exported": False, **changes}


def parent(native=None, **changes):
    return {"schema": contract["parent_schema"], "stage": "NATIVE_PAGES", "predicate": "UNMAPPED",
            "exception_class": "ValueError", "first_failure_preserved": True, "raw_error_exported": False,
            "admission_issued": False, "engine_started": False, "native_child": native, **changes}


def details(value):
    return {"D_preflight_failure": value, "exception_class": value.get("exception_class", "ValueError") if isinstance(value, dict) else "ValueError",
            "error_text_exported": False, "admission_issued": False, "engine_started": False, "automatic_retry": False}


class Affected(unittest.TestCase):
    def accepted(self, value):
        out = m.facts(details(value))
        self.assertEqual(out["D_preflight_failure"], value)
        self.assertTrue(out["collector_projection"]["D_preflight_failure"]["wire_validated"])
        self.assertFalse(out["collector_projection"]["D_preflight_failure"]["native_execution_proven"])
        self.assertNotIn(SECRET, json.dumps(out))
        return out

    def refused(self, value, code):
        out = m.facts(details(value))
        self.assertNotIn("D_preflight_failure", out)
        self.assertEqual(out["collector_projection"]["D_preflight_failure"]["failure_code"], code)
        self.assertNotIn(SECRET, json.dumps(out))
        return out

    def test_01_original_wire_fields_and_schemas_unchanged(self):
        for key in ("parent_schema", "process_schema", "child_schema", "parent_fields", "process_fields", "child_fields"):
            self.assertEqual(contract[key], old_contract[key])
        self.assertEqual(contract["producer_source_pins"], install["new_members"])
        self.assertEqual(sha((COMPONENT / "source/DIAGNOSTIC_CONTRACT_FINAL.json").read_bytes()), prep.CONTRACT_SHA)

    def test_02_new_finite_native_predicates_match_exact_source(self):
        tree = ast.parse((CLOUD / "runtime/qf_d_project_native_pages_diagnostic_v5.py").read_bytes())
        node = next(n for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "NATIVE_FAILURE_CODES")
        codes = set(ast.literal_eval(node.value.args[0]))
        self.assertEqual(codes, set(contract["native"]["NATIVE_FAILURE_CODES"]))
        for code in codes:
            self.accepted(parent(process(child(predicate=code))))
        added = codes - set(old_contract["native"]["NATIVE_FAILURE_CODES"])
        self.assertEqual(len(added), 14)
        self.assertIn("readonly_native_directory_stream_OTHER_NATIVE_ERROR", added)

    def test_03_unknown_numeric_or_error_text_never_zero(self):
        for value in (38, 0, False, None, "38", SECRET, "readonly_native_directory_stream_" + SECRET):
            self.refused(parent(process(child(predicate=value))), "CHILD_PREDICATE")
        self.accepted(parent(process(child(predicate="D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION"))))

    def test_04_process_nulls_preserved(self):
        value = parent(process(returncode=None, timeout=None, tree_exit_confirmed=None, root_ordinal=None,
                               source_recheck="UNOBSERVED", process_outcome="RUNNER_EXCEPTION"))
        out = self.accepted(value)["D_preflight_failure"]["native_child"]
        for key in ("returncode", "timeout", "tree_exit_confirmed", "root_ordinal"):
            self.assertIsNone(out[key])

    def test_05_missing_null_empty_semantics_preserved(self):
        self.assertNotIn("D_preflight_failure", m.facts({}))
        self.assertNotIn("source_predicates", m.facts({}))
        for value in (None, {}):
            out = m.facts(details(value))
            self.assertEqual(out["D_preflight_failure"], value)
            self.assertFalse(out["collector_projection"]["D_preflight_failure"]["wire_validated"])
        for value in ({}, None, {"external_pending_complete": None}):
            self.assertEqual(m.facts({"source_predicates": value}), old.facts({"source_predicates": value}))

    def test_06_parent_process_child_extra_fields_private(self):
        self.refused(parent(stderr=SECRET), "PARENT_FIELDS")
        self.refused(parent(process(argv=SECRET)), "PROCESS_FIELDS")
        self.refused(parent(process(child(lease_token=SECRET))), "CHILD_FIELDS")
        self.refused(parent(predicate=SECRET), "PARENT_PREDICATE")

    def test_07_old_or_mixed_v4_source_not_labeled_v5(self):
        prior = next(row["sha256"] for row in old_contract["producer_source_pins"] if "native_pages" in row["install_path"])
        self.refused(parent(process(child(), source_sha256=prior)), "PROCESS_FIXED_SOURCE")
        self.refused(parent(process(child(source_sha256=prior))), "CHILD_OPERATION_SOURCE_BINDING")
        value = parent(process(child(source_sha256=prior, predicate="readonly_native_directory_stream_UNSUPPORTED"), source_sha256=prior))
        self.assertTrue(old.facts(details(value))["collector_projection"]["D_preflight_failure"]["wire_validated"])

    def test_08_terminal_conjunction_retained(self):
        for key, values in (("returncode", (None, 0, 2)), ("timeout", (None, True)),
                            ("tree_exit_confirmed", (None, False)), ("source_recheck", ("UNOBSERVED", "CHANGED")),
                            ("process_outcome", ("RUNNER_EXCEPTION", "RESULT_SHAPE_UNKNOWN"))):
            for value in values:
                self.refused(parent(process(child(), **{key: value})), "CHILD_TERMINAL_BINDING")
        self.refused(parent(process(child()), first_failure_preserved=False), "PROCESS_FIRST_FAILURE_BINDING")

    def test_09_strict_types_bounds_and_no_truncation(self):
        self.refused(parent(predicate="X"*8193), "PARENT_SIZE")
        self.refused(parent(process(child(predicate="X"*4097))), "CHILD_SIZE")
        self.refused(parent(process(returncode=False)), "PROCESS_RETURNCODE")
        self.refused(parent(process(root_ordinal=True)), "PROCESS_ROOT_ORDINAL")
        self.refused(parent(process(timeout=0)), "PROCESS_BOOLEAN_OR_NULL")

    def test_10_contract_tamper_refused(self):
        raw = (COMPONENT / "source/DIAGNOSTIC_CONTRACT_FINAL.json").read_bytes()
        with mock.patch.object(m, "read_small", return_value=raw+b" "):
            with self.assertRaisesRegex(ValueError, "^fixed_v5_diagnostic_contract_identity$"):
                m.facts(details(parent()))

    def test_11_pure_parent_projection_retains_first_error_identity(self):
        path = CLOUD / "runtime/qf_d_ft2026_8_unadopted_preflight_v5.py"
        self.assertEqual(sha(path.read_bytes()), contract["producer_source_pins"][0]["sha256"])
        names = {"FailureReceipt", "diagnostic_key", "failure_projection"}
        nodes = [n for n in ast.parse(path.read_bytes()).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
        ns = {"DIAGNOSTIC_FIELD": "fixture_receipt", "DIAGNOSTIC_SEAL": object(),
              "DIAGNOSTIC_STAGES": frozenset(contract["parent"]["DIAGNOSTIC_STAGES"]),
              "PROJECTED_PREDICATES": frozenset(contract["parent"]["LOCAL_PREDICATES"] + contract["bootstrap"]["FAILURE_CODES"]),
              "SAFE_EXCEPTION_CLASSES": frozenset(contract["parent"]["SAFE_EXCEPTION_CLASSES"])}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "pinned_v5_parent_pure_projection", "exec"), ns)
        worker = types.SimpleNamespace(node_id="SYNTHETIC", _runtime_instance_id="SYNTHETIC", _runtime_source_hash="SYNTHETIC")
        task = {"task_id": "SYNTHETIC", "claim_id": "NOT_A_CLAIM", "worker_generation": "SYNTHETIC"}
        receipt = ns["FailureReceipt"](worker, task)
        first = ValueError(SECRET)
        receipt.stage, receipt.first_error, receipt.native_child = "NATIVE_PAGES", first, process(child())
        worker.fixture_receipt = receipt
        self.accepted(ns["failure_projection"](worker, task, first))
        self.assertIs(receipt.first_error, first)
        fallback = ns["failure_projection"](worker, task, ValueError(SECRET))
        self.assertEqual(fallback, parent(stage="UNAVAILABLE", predicate="UNMAPPED", first_failure_preserved=False))
        self.accepted(fallback)
        self.assertIs(receipt.first_error, first)

    def test_12_pure_native_projection_finite_code_and_private_errors(self):
        boot_tree = ast.parse((CLOUD / "install/qf_d_readonly_bootstrap.py").read_bytes())
        nodes = [n for n in boot_tree.body if
                 isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ("STAGES", "CLASSES")
                 or isinstance(n, ast.FunctionDef) and n.name == "diagnostic_failure"]
        boot = types.ModuleType("qf_d_readonly_bootstrap")
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "fixed_bootstrap_projection", "exec"), boot.__dict__)
        tree = ast.parse((CLOUD / "runtime/qf_d_project_native_pages_diagnostic_v5.py").read_bytes())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "safe_child_failure")
        ns = {name: frozenset(contract["native"][name]) for name in ("NATIVE_FAILURE_CODES", "OPERATIONS", "CHILD_STAGES")}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "fixed_v5_child_projection", "exec"), ns)
        with mock.patch.dict(sys.modules, {"qf_d_readonly_bootstrap": boot}):
            for error in (ValueError("readonly_native_directory_stream_ACCESS_DENIED"), ValueError(SECRET), PermissionError(SECRET)):
                self.accepted(parent(process(ns["safe_child_failure"]("CHILD_NATIVE", "directory", NATIVE_SHA, error))))

    def test_13_archive_presence_helpers_and_bounds_unchanged_ast(self):
        functions = lambda path: {n.name: ast.dump(n) for n in ast.parse(path.read_bytes()).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        before, after = functions(Path(old.__file__)), functions(Path(m.__file__))
        for name in ("ResultArchive", "read_small", "scalar", "diagnostic", "present_object", "facts", "diagnostic_size", "fixed_enum", "wire_need"):
            self.assertEqual(before[name], after[name], name)
        self.assertEqual(m.PARENT_DIAGNOSTIC_BYTES, 8192)
        self.assertEqual(m.CHILD_DIAGNOSTIC_BYTES, 4096)
        self.assertEqual(m.READER_SHA, old.READER_SHA)

    def test_14_exact_three_dispatch_metadata_discrepancies_refuse(self):
        mismatches = prep.dispatch_discrepancies(contract, install)
        self.assertEqual([row["field"] for row in mismatches], [
            "caller_contract.params.D_source_preflight",
            "caller_contract.D_project_observer_mode_source_sha256", "worker_insertion_sha256"])
        with self.assertRaisesRegex(ValueError, "^v5_dispatch_metadata_inconsistent_no_INPUT$"):
            prep.require_dispatch_contract(contract, install)
        literals = {n.value for n in ast.walk(ast.parse((CLOUD / install["worker_insertion"]["source"]).read_bytes())) if isinstance(n, ast.Constant) and type(n.value) is str}
        self.assertIn(install["selector"], literals)
        self.assertNotIn(contract["caller_contract"]["params"]["D_source_preflight"], literals)

    def test_15_correction_is_fixture_only_not_source_override(self):
        fixture = copy.deepcopy(contract)
        fixture["caller_contract"]["params"]["D_source_preflight"] = install["selector"]
        fixture["caller_contract"]["D_project_observer_mode_source_sha256"] = install["new_members"][0]["sha256"]
        fixture["worker_insertion_sha256"] = install["worker_insertion"]["sha256"]
        prep.require_dispatch_contract(fixture, install)
        self.assertEqual(len(prep.dispatch_discrepancies(contract, install)), 3)
        self.assertEqual(sha((CLOUD / "metadata/diagnostic-v5/DIAGNOSTIC_CONTRACT_FINAL.json").read_bytes()), prep.CONTRACT_SHA)

    def test_16_final_qualification_resolves_install_pending_not_dispatch(self):
        q = json.loads((COMPONENT / "source/SOURCE_QUALIFICATION_FINAL.json").read_bytes())
        r = json.loads((COMPONENT / "source/SOURCE_REVIEW.json").read_bytes())
        self.assertEqual(q["verdict"], "LIMITED_SOURCE_GO")
        self.assertEqual(q["non_author_review"]["sha256"], sha((COMPONENT / "source/SOURCE_REVIEW.json").read_bytes()))
        self.assertEqual(r["must_fix"], [])
        self.assertEqual(install["source_qualification"], "PENDING_APPLICABLE_NONAUTHOR_REVIEW")
        self.assertFalse(q["dispatch_authorized"])

    def test_17_deterministic_component_rebuild_and_baseline_immutable(self):
        generated, _ = prep.collector_source()
        self.assertEqual(generated, Path(m.__file__).read_bytes())
        self.assertEqual(sha(Path(old.__file__).read_bytes()), prep.COLLECTOR182_SHA)
        self.assertEqual(sha((BASE / "PUBLICATION_SUBSET_MANIFEST.json").read_bytes()), "02f52583f80262876f3dc347ffc80fd392d433686ad46a4eb1941c9bc0e70c7b")

    def test_18_no_claim_input_or_deployment_artifacts(self):
        names = {p.name for p in COMPONENT.rglob("*") if p.is_file()}
        for forbidden in ("INPUT.json", "REVIEW.json", "ACTIVATION.json", "publication.json", "ingest.intent.json", "preflight183_once.py", "publish_worker183.py"):
            self.assertNotIn(forbidden, names)


if __name__ == "__main__":
    parser = __import__("argparse").ArgumentParser()
    parser.add_argument("--attempt", type=int, required=True)
    args = parser.parse_args()
    directory = HERE / ("test-attempt-" + str(args.attempt))
    directory.mkdir(exist_ok=False)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Affected))
    log = stream.getvalue()
    (directory / "unittest.txt").write_text(log)
    report = {"scope": "AUTHOR_V5_CONSUMER_AFFECTED_ONLY", "tests_run": result.testsRun,
              "passed": result.testsRun-len(result.failures)-len(result.errors),
              "failures": len(result.failures), "errors": len(result.errors),
              "results_are_not_independent_review": True,
              "source_suite_rerun": False, "actual_native_child": False, "Hub": 0, "Windows": 0, "Provider": 0, "dispatch": 0,
              "python": sys.version, "executable": sys.executable, "machine": list(os.uname()),
              "producer_execution": "Pinned AST pure diagnostic projection only, synthetic objects; no run/native call",
              "unittest_sha256": sha(log.encode()), "blocking_dispatch_metadata_fields": 3}
    (directory / "RESULTS.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)

