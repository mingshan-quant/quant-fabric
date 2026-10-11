"""Independent bounded package review; no application or runtime import."""
import ast
import builtins
import copy
import hashlib
import inspect
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import textwrap
import traceback
import types
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2]
PACKAGE = WORK / "windows-adoption/host177-handoff/release182-preflight-diagnostic-v4-r1"
BASE = PACKAGE.parent / "release181-preflight-preparation-r3"
SOURCE = WORK / "deterministic-grant-intake-20261011/cloud-d-claimed-preflight-diagnostic-v4-r1"
SHA = lambda b: hashlib.sha256(b).hexdigest()
PINS = {
    "zip": "0b0638db08eabb58e27b099c1aab472a6d4dff88a8d2991db7452e805d2fbfb4",
    "worker": "041365df7a1ccb38ca2491cd965e89e597d9f7b538f5b8d136b4ae721a9cc2ed",
    "raw": "950dd8fde3466f2bcaff860eb6ff9dbaa57a7bde33097bec0b5036f53a669c69",
    "semantic": "496e0032a199a19ecbd9f9c9ce287ce7565fdc44172cd9509f7e9efbf88c00df",
    "oldzip": "b4a4af459252a17a7e77f0631370e9f4324ec431d4968e818b8d3d810b4d9b82",
    "oldraw": "0c5e46a96f8879e93c0a35a3c0b7d7708b9fab5bb1fb3db0eaea362ee800666b",
    "oldworker": "ea7ef0f21e065c41fc1c29f6f3f1be8b546b3d7197df78ef3f36e67d7ca848f7",
    "source_manifest": "d9c5f1ae99c369194c7417ae3681a94d984c7a0b83672dfbd17acda3d8104295",
    "source_go": "4d2c2278ae5e09092e09b4cd356826b48dfd1a53ffbdcdb6317db6b703e7acf6",
    "contract": "e0c0a932bbbe5da1f6923b4497c1b870308717c977bf71a7018556e2430e81c2",
    "insertion": "926faf1a2a822d0391266b487b539df84611aba5eca8eee5306d2de08046eaf6",
}
MODE = "original_ft2026_8_claimed_source_preflight_v4_shared180"
NEW = {
    "qf_d_ft2026_8_unadopted_preflight_v4.py": "0536e55dd83cd104fff848a3351258d70e5033d010547f085fc87b7f6c6479dd",
    "qf_d_project_native_pages_diagnostic_v4.py": "4afd0fb047a7ce03772bce7dab3d424b9f652673fa702959d883e5ac5440d0ed",
    "qf_d_project_readonly_diagnostic_v4.py": "eac1e34a2f33869e27e76dc3648627550ce4ec9200fc0db5039421b5f6af0448",
}
SHARED = {
    "qf_freqtrade_candidate_health.py": "3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f",
    "qf_process_scope.py": "25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326",
    "qf_freqtrade_cost_consumer.py": "1f0d19d841fcc7f22732d1ddd5623a69824f288099f7403c91deb3a43d99da4d",
    "qf_freqtrade_core_maintenance.py": "340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98",
}
DENIALS = []
DETAILS = {}
READS = {}


def audit(event, args):
    if event.startswith("socket.") or event in (
        "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn",
        "os.fork", "sqlite3.connect", "ctypes.dlopen"
    ):
        DENIALS.append(event)
        raise RuntimeError("review_effect_denied:" + event)
    if event == "open":
        name, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        )
        if writing and not isinstance(name, int) and not Path(name).absolute().is_relative_to(HERE):
            DENIALS.append("write_outside_review")
            raise RuntimeError("review_write_denied")


sys.dont_write_bytecode = True
sys.addaudithook(audit)


def read(path, sha=None):
    s = path.lstat()
    assert stat.S_ISREG(s.st_mode) and not path.is_symlink(), str(path)
    b = path.read_bytes()
    t = path.stat()
    assert (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) == (
        t.st_dev, t.st_ino, t.st_size, t.st_mtime_ns, t.st_ctime_ns)
    h = SHA(b)
    assert sha is None or h == sha, str(path)
    READS[str(path)] = {"bytes": len(b), "sha256": h}
    return b


def jsonread(path, sha=None):
    return json.loads(read(path, sha))


def methods(raw):
    cls = next(n for n in ast.parse(raw).body if isinstance(n, ast.ClassDef) and n.name == "LocalWorker")
    return {n.name: n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def literal(raw, name):
    for n in ast.parse(raw).body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            return ast.literal_eval(n.value)
    raise AssertionError(name)


class Dummy:
    def __init__(self):
        self.config = {}
        self.events = []
        self.load_valve = types.SimpleNamespace(current_mode=types.SimpleNamespace(value="OFFLINE"))
        self.logger = types.SimpleNamespace(info=lambda *a: None)
        self._research_d_io = None

    def _write_active_task_state(self, task, phase):
        self.events.append(("active", task["task_id"], phase))

    def _write_runtime_identity(self, phase):
        self.events.append(("identity", phase))

    def __getattr__(self, name):
        if name.startswith("_execute_"):
            return lambda *a, **kw: {"offline_handler": name}
        raise AttributeError(name)


def extracted(raw, imports):
    node = copy.deepcopy(methods(raw)["execute_task"])
    safe_builtins = dict(vars(builtins))
    def importer(name, globals=None, locals=None, fromlist=(), level=0):
        if name not in imports:
            raise AssertionError("unapproved_import:" + name)
        return imports[name]
    safe_builtins["__import__"] = importer
    ns = {"__builtins__": safe_builtins}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "ZIP::execute_task", "exec"), ns)
    return ns["execute_task"]


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.zraw = read(PACKAGE / "local-worker-client_windows_v1.1.23.182.zip", PINS["zip"])
        cls.zold = read(BASE / "local-worker-client_windows_v1.1.23.181.zip", PINS["oldzip"])
        cls.meta = jsonread(PACKAGE / "local-worker-client_windows_v1.1.23.182_manifest.json", PINS["raw"])
        cls.oldmeta = jsonread(BASE / "local-worker-client_windows_v1.1.23.181_manifest.json", PINS["oldraw"])
        cls.z = zipfile.ZipFile(io.BytesIO(cls.zraw))
        cls.oldz = zipfile.ZipFile(io.BytesIO(cls.zold))
        cls.files = {n: cls.z.read(n) for n in cls.z.namelist()}
        cls.before = {n: cls.oldz.read(n) for n in cls.oldz.namelist()}
        cls.worker = cls.files["local_worker_client.py"]
        cls.oldworker = cls.before["local_worker_client.py"]
        cls.branch = read(SOURCE / "integration/qf_d_ft2026_8_preflight_diagnostic_insert_v4.py", PINS["insertion"])
        cls.contract = jsonread(SOURCE / "metadata/diagnostic-v4/DIAGNOSTIC_CONTRACT_FINAL.json", PINS["contract"])
        cls.config = jsonread(PACKAGE / "FIXED_CONFIG_RELEASE_BOUND.json")

    def test_01_frozen_sources_and_review(self):
        freeze = jsonread(PACKAGE / "FREEZE.json")
        names = [r["path"] for r in freeze["members"]]
        self.assertEqual(len(names), len(set(names)))
        for row in freeze["members"]:
            raw = read(PACKAGE / row["path"], row["sha256"])
            self.assertEqual(len(raw), row["size_bytes"])
        read(SOURCE / "MANIFEST.json", PINS["source_manifest"])
        go = jsonread(SOURCE / "review/SOURCE_REVIEW_CLAIMED_DIAGNOSTIC_V4_R1.json", PINS["source_go"])
        self.assertEqual(go["verdict"], "LIMITED_SOURCE_GO")
        self.assertEqual(go["must_fix"], [])
        for name, pin in NEW.items():
            self.assertEqual(self.files[name], read(SOURCE / "runtime" / name, pin))
            self.assertEqual(self.files[name], read(PACKAGE / "delta" / name, pin))
        read(PACKAGE / "BUILD_FAILURE_01.json")
        DETAILS["freeze_members"] = len(names)

    def test_02_archive_and_manifest_integrity(self):
        self.assertEqual(len(self.z.infolist()), 126)
        self.assertEqual(len(self.files), 126)
        self.assertEqual(len({n.casefold() for n in self.files}), 126)
        self.assertIsNone(self.z.testzip())
        pins = {r["path"]: r for r in self.meta["files"]}
        self.assertEqual(len(pins), len(self.meta["files"]))
        self.assertEqual(set(self.files), set(pins))
        for info in self.z.infolist():
            name = info.filename
            self.assertEqual(str(PurePosixPath(name)), name)
            self.assertFalse(PurePosixPath(name).is_absolute())
            self.assertNotIn("..", PurePosixPath(name).parts)
            self.assertFalse(any(c in name for c in ("\\", ":")))
            self.assertFalse(info.is_dir() or stat.S_ISLNK(info.external_attr >> 16))
            self.assertFalse(info.flag_bits & 1)
            self.assertEqual((len(self.files[name]), SHA(self.files[name])),
                             (pins[name]["size_bytes"], pins[name]["sha256"]))
        self.assertEqual(SHA(self.worker), PINS["worker"])
        self.assertEqual(self.worker, read(PACKAGE / "delta/local_worker_client.py", PINS["worker"]))
        for name in set(NEW) | {"local_worker_client.py"}:
            compile(self.files[name], name, "exec", dont_inherit=True)

    def test_03_original_members_shared_guards(self):
        self.assertEqual(len(self.before), 123)
        self.assertEqual(set(self.files) - set(self.before), set(NEW))
        self.assertEqual(set(self.before) - set(self.files), set())
        changed = [n for n in self.before if self.before[n] != self.files[n]]
        self.assertEqual(changed, ["local_worker_client.py"])
        attrs = ("date_time", "compress_type", "create_system", "external_attr", "comment", "extra")
        for name in self.before:
            for attr in attrs:
                self.assertEqual(getattr(self.z.getinfo(name), attr), getattr(self.oldz.getinfo(name), attr))
        for name, pin in SHARED.items():
            self.assertEqual(SHA(self.files[name]), pin)
        guards = []
        for consumer, assignment in (("qf_freqtrade_cost_consumer.py", "TREE_PINS"),
                                     ("qf_freqtrade_core_maintenance.py", "TREE_PROVIDER_PINS")):
            pins = literal(self.files[consumer], assignment)
            for name, pin in pins.items():
                self.assertEqual(SHA(self.files[name]), pin)
                self.assertNotEqual(SHA(self.files[name] + b"\n# SYNTHETIC DRIFT\n"), pin)
            guards.append({"consumer": consumer, "assignment": assignment, "pins": pins,
                           "negative": "synthetic changed bytes mismatch original pins"})
        DETAILS["preservation"] = {"before": 123, "after": 126, "unchanged": 122,
                                   "changed": changed, "added": sorted(NEW)}
        DETAILS["shared_guard_assignments"] = guards

    def test_04_whole_worker_reversal_and_all_methods(self):
        self.assertEqual(SHA(self.oldworker), PINS["oldworker"])
        addition = textwrap.indent(self.branch.decode(), " " * 12).encode()
        self.assertEqual(self.worker.count(addition), 1)
        self.assertEqual(self.worker.count(b'VERSION = "1.1.23.182"'), 1)
        reversed_worker = self.worker.replace(addition, b"", 1).replace(
            b'VERSION = "1.1.23.182"', b'VERSION = "1.1.23.181"', 1)
        self.assertEqual(reversed_worker, self.oldworker)
        old, new = methods(self.oldworker), methods(self.worker)
        self.assertEqual(set(old), set(new))
        body = next(n for n in new["execute_task"].body if isinstance(n, ast.Try)).body
        original_branch = ast.parse(self.branch).body
        self.assertEqual(ast.dump(body[2]), ast.dump(original_branch[1]))
        self.assertEqual(inspect.cleandoc(body[1].value.value),
                         inspect.cleandoc(original_branch[0].value.value))
        self.assertIn("qf_d_ft2026_8_unadopted_preflight_v3", ast.unparse(body[3]))
        del body[1:3]
        for name in old:
            self.assertEqual(ast.dump(old[name]), ast.dump(new[name]), name)
        DETAILS["worker_AST"] = {"method_count": len(old), "unchanged_methods": len(old)-1,
                                 "execute_task_after_exact_removal": "IDENTICAL",
                                 "whole_source_reverse": "EXACT_BYTES"}

    def test_05_metadata_identity_no_permission_expansion(self):
        semantic = json.dumps(self.meta, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertEqual(SHA(semantic), PINS["semantic"])
        self.assertEqual(semantic, read(PACKAGE / "SEMANTIC_MANIFEST.json", PINS["semantic"]))
        changed = {k for k in set(self.oldmeta) | set(self.meta) if self.oldmeta.get(k) != self.meta.get(k)}
        allowed = {"worker_version", "current_worker_version", "manifest_id", "generated_at",
                   "package_hash", "zip_sha256", "package_size_bytes", "source_hash",
                   "download_url", "files", "worker182_claimed_preflight_diagnostic"}
        self.assertEqual(changed, allowed)
        self.assertEqual(self.meta["worker_version"], "V1.1.23.182")
        self.assertEqual(self.meta["source_hash"], PINS["worker"])
        self.assertEqual(self.meta["package_hash"], PINS["zip"])
        self.assertEqual(self.meta["zip_sha256"], PINS["zip"])
        self.assertEqual(self.meta["package_size_bytes"], len(self.zraw))
        diagnostic = self.meta["worker182_claimed_preflight_diagnostic"]
        self.assertEqual(diagnostic["source_review_sha256"], PINS["source_go"])
        self.assertEqual(diagnostic["source_manifest_sha256"], PINS["source_manifest"])
        self.assertEqual(diagnostic["branch_sha256"], PINS["insertion"])
        for key in ("adopt", "grant", "engine", "FT_switch", "Host_changes", "config_changes", "native_Windows_observed"):
            self.assertIs(diagnostic[key], False)
        DETAILS["manifest_changed_keys"] = sorted(changed)

    def test_06_install_map_and_available_preimages(self):
        mapping = jsonread(PACKAGE / "INSTALL_MAP.json")
        self.assertEqual(len(mapping), 126)
        self.assertEqual({r["member"] for r in mapping}, set(self.files))
        for row in mapping:
            name = row["member"]
            expected = "ADD" if name in NEW else "REPLACE" if name == "local_worker_client.py" else "PRESERVE"
            self.assertEqual(row["action"], expected)
            self.assertEqual(row["sha256"], SHA(self.files[name]))
            self.assertEqual(row["size_bytes"], len(self.files[name]))
            self.assertEqual(row["before_sha256"], SHA(self.before[name]) if name in self.before else None)
        pre = jsonread(PACKAGE / "PREIMAGE_INDEX.json")
        self.assertEqual(read(Path(pre["base_zip"]), PINS["oldzip"]), self.zold)
        self.assertEqual(read(PACKAGE / pre["raw_manifest"], PINS["oldraw"]),
                         read(BASE / "local-worker-client_windows_v1.1.23.181_manifest.json"))
        self.assertIs(pre["no_native_state_migration"], True)
        DETAILS["restoration_assets"] = "EXACT_181_ZIP_AND_RAW_MANIFEST_AVAILABLE_NOT_ROLLBACK_EXECUTION"

    def test_07_fixed_params_are_template_not_new_authority(self):
        p = self.config["params_template"]
        self.assertEqual(p["D_source_preflight"], MODE)
        contract = self.contract["caller_contract"]
        for key, expected in contract["params"].items():
            if isinstance(expected, list):
                self.assertIn(p[key], expected)
            else:
                self.assertEqual(p[key], expected)
                self.assertEqual(type(p[key]), type(expected))
        for key in ("D_first_adopt", "D_forward_maintenance", "D_owned_control", "D_owned_control_writer",
                    "task_id", "nonce", "claim_id", "worker_generation", "lease_token"):
            self.assertNotIn(key, p)
        binding = p["D_readonly_bundle_ref"]
        self.assertEqual(binding["source_hash"], PINS["worker"])
        self.assertEqual(binding["package_hash"], PINS["zip"])
        self.assertEqual(binding["manifest_identity_hash"], PINS["semantic"])
        self.assertEqual(binding["worker_version"], "1.1.23.182")
        for key in ("descriptor", "policy", "scope_extension"):
            self.assertEqual(SHA(self.files[binding[key]["member"]]), binding[key]["sha256"])
        self.assertIn("NO_TASK_CLAIM_ACTIVATION_OR_AUTHORITY", self.config["qualification"])

    def test_08_actual_dispatch_legacy_and_new_route_isolated(self):
        def marker(name):
            return types.SimpleNamespace(run=lambda *a: {"offline_import": name},
                failure_projection=lambda *a: None, PROJECTED_PREDICATES=frozenset(),
                SAFE_EXCEPTION_CLASSES=frozenset({"ValueError"}))
        names = ("qf_d_ft2026_8_unadopted_preflight_v4", "qf_d_ft2026_8_unadopted_preflight_v3",
                 "qf_d_readonly_bootstrap", "qf_d_first_adopt", "qf_d_forward_maintenance")
        imports = {n: marker(n) for n in names}
        imports["qf_d_first_adopt"].held_result = lambda *a: {"offline": "held"}
        old, new = extracted(self.oldworker, imports), extracted(self.worker, imports)
        cases = [(k,{}) for k in ("smoke_test", "system_observability", "worker_system_observability",
            "verify_freqtrade_install", "worker_self_update", "worker_lease_continuity_canary",
            "freqtrade_structured_backtest", "freqtrade_fee_sensitivity", "freqtrade_bias_analysis",
            "deepseek_harness_attestation", "environment_check", "unknown_synthetic")]
        cases += [("system_observability", p) for p in (
            {"D_source_preflight": "original_ft2026_8_claimed_source_preflight_v3_shared180"},
            {"D_source_preflight": "UNKNOWN_SELECTOR"},
            {"D_source_preflight": None},
            {"D_source_preflight": ""},
            {"D_storage_readonly": "worker_D_local_facts_r2"},
            {"D_first_adopt": False},
            {"D_forward_maintenance": False},
        )]
        cases += [("smoke_test", {"D_source_preflight": MODE})]
        for kind, params in cases:
            task = {"task_id": "SYNTHETIC_NOT_ISSUED", "task_type": kind, "params": params}
            a, b = Dummy(), Dummy()
            self.assertEqual(old(a, copy.deepcopy(task)), new(b, copy.deepcopy(task)), (kind, params))
            self.assertEqual(a.events, b.events)
        for kind in ("system_observability", "worker_system_observability", "WORKER-SYSTEM-OBSERVABILITY"):
            task = {"task_id": "SYNTHETIC_NOT_ISSUED", "task_type": kind,
                    "params": {"D_source_preflight": MODE}}
            worker = Dummy()
            self.assertEqual(new(worker, task), {"offline_import": names[0]})
            self.assertEqual(worker.events, [("active", task["task_id"], "RUNNING"), ("identity", "task_running")])
        DETAILS["dispatch_cases"] = {"legacy_equal": len(cases), "v4_route": 3,
                                    "execution": "EXTRACTED_METHOD_WITH_INERT_IMPORTS_AND_HANDLERS"}

    def test_09_actual_inserted_failure_boundary_unknown_and_privacy(self):
        secret = "SYNTHETIC_PRIVATE_EXCEPTION_NOT_FOR_OUTPUT"
        original_error = ValueError(secret)
        def fail(*a):
            raise original_error
        module = types.SimpleNamespace(run=fail, failure_projection=lambda *a: None,
            PROJECTED_PREDICATES=frozenset({"installed_manifest_identity_mismatch"}),
            SAFE_EXCEPTION_CLASSES=frozenset({"ValueError"}))
        fn = extracted(self.worker, {"qf_d_ft2026_8_unadopted_preflight_v4": module})
        task = {"task_id": "SYNTHETIC_NOT_ISSUED", "task_type": "system_observability",
                "params": {"D_source_preflight": MODE}}
        result = fn(Dummy(), task)
        self.assertEqual(result["status"], "failed")
        self.assertNotIn(secret, json.dumps(result))
        self.assertIs(result["details"]["automatic_retry"], False)
        diag = result["details"]["D_preflight_failure"]
        self.assertEqual(diag["predicate"], "UNAVAILABLE")
        self.assertIsNone(diag["native_child"])
        projected = copy.deepcopy(diag)
        projected.update(stage="PACKAGE", predicate="installed_manifest_identity_mismatch",
                         first_failure_preserved=True)
        observed_error = []
        def project(worker, actual_task, error):
            observed_error.append(error)
            return copy.deepcopy(projected)
        module.failure_projection = project
        self.assertEqual(fn(Dummy(), task)["details"]["D_preflight_failure"], projected)
        self.assertIs(observed_error[-1], original_error)
        native = {"schema":"bounded_native_page_process_failure_v4","operation":"directory",
            "root_ordinal":0,"source_sha256":"a"*64,"returncode":None,"timeout":None,
            "tree_exit_confirmed":None,"process_outcome":"UNAVAILABLE","child":None,
            "source_recheck":"UNOBSERVED","raw_error_exported":False}
        projected["native_child"] = native
        self.assertEqual(fn(Dummy(), task)["details"]["D_preflight_failure"]["native_child"], native)
        for key, bad in (("returncode", False), ("root_ordinal", False), ("timeout", 0)):
            old = native[key]
            native[key] = bad
            self.assertEqual(fn(Dummy(), task)["details"]["D_preflight_failure"]["predicate"], "UNAVAILABLE")
            native[key] = old
        projected["raw_argv"] = secret
        final = fn(Dummy(), task)
        self.assertEqual(final["details"]["D_preflight_failure"]["predicate"], "UNAVAILABLE")
        self.assertNotIn(secret, json.dumps(final))
        def bad_projection(*a):
            raise RuntimeError(secret)
        module.failure_projection = bad_projection
        final = fn(Dummy(), task)
        self.assertEqual(final["details"]["exception_class"], "ValueError")
        self.assertEqual(final["details"]["D_preflight_failure"]["predicate"], "UNAVAILABLE")
        self.assertNotIn(secret, json.dumps(final))
        DETAILS["failure_tests"] = ["original error identity", "safe unavailable",
            "typed rc/timeout/root negatives", "null unknown preserved", "ordinal zero preserved",
            "extra private field refused", "projection failure does not replace original failure"]


class Record(unittest.TextTestResult):
    records = []
    def addSuccess(self, test):
        super().addSuccess(test)
        self.records.append({"test": test.id(), "status": "PASS"})
    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.records.append({"test": test.id(), "status": "FAIL"})
    def addError(self, test, err):
        super().addError(test, err)
        self.records.append({"test": test.id(), "status": "ERROR"})


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2, resultclass=Record).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Review))
    payload = {"schema":"independent_package182_checks_v1", "tests_run":result.testsRun,
        "failures":len(result.failures), "errors":len(result.errors), "success":result.wasSuccessful(),
        "records":result.records, "details":DETAILS, "input_read_hashes":READS,
        "audit_denials":DENIALS, "source_tests_rerun":0, "author_suite_rerun":False,
        "actual_source_executed":"Only AST-extracted execute_task with inert imports/handlers",
        "runtime_modules_imported":False, "Hub":False, "Windows":False, "Provider":False,
        "native_processes":False, "production_write":False,
        "not_covered":["publisher", "caller/INPUT", "native execution", "new resource authority"]}
    raw = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(HERE/"RESULTS.json", os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o644)
    with os.fdopen(fd,"wb") as f:
        f.write(raw)
    print(json.dumps({"success":result.wasSuccessful(),"tests":result.testsRun,
                      "failures":len(result.failures),"errors":len(result.errors),
                      "results_sha256":SHA(raw)}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
