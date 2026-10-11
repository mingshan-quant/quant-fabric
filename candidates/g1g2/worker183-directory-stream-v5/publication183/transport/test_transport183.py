"""183 affected transport tests. All qualification receipts are synthetic scratch."""
import ast
import contextlib
import copy
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "transport182-r1"
ENC = lambda value: (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
SHA = lambda raw: hashlib.sha256(raw).hexdigest()
NOW = datetime(2000, 1, 1, tzinfo=timezone.utc)


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "sqlite3.connect")) or event in ("os.system", "os.fork", "os.posix_spawn"):
        raise RuntimeError("NO_EXTERNAL_EFFECT")
    if event == "import" and str(args[0]).split(".")[0] in ("openai", "hermes", "httpx", "requests", "fastapi"):
        raise RuntimeError("NO_APPLICATION_IMPORT")
    if event == "open" and isinstance(args[0], (str, bytes)):
        p = Path(os.fsdecode(args[0]))
        if str(p).startswith("/opt/quant-fabric/"):
            raise RuntimeError("NO_PRODUCTION_READ")
        mode, flags = args[1], args[2]
        if (any(c in (mode or "") for c in "wax+") or bool(flags & (os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR))) and not p.resolve().is_relative_to(HERE):
            raise RuntimeError("NO_FOREIGN_WRITE")


sys.addaudithook(audit)


def load(path):
    m = types.ModuleType("offline_" + path.stem)
    m.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), "exec"), m.__dict__)
    return m


builder = load(HERE / "prepare_transport183.py")
REAL_SOURCE = builder.p.source_closure()
ASSEMBLY = json.loads((HERE / "ASSEMBLY_REQUEST.json").read_bytes())
BUILD = json.loads(Path(ASSEMBLY["build_identity"]["path"]).read_bytes())


class Clock:
    now = staticmethod(lambda tz: NOW)
    fromisoformat = datetime.fromisoformat


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE, prefix="SYNTHETIC-NEVER-STAGE-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.request = {"assembly": ASSEMBLY}
        contract, install, _, _ = REAL_SOURCE
        corrected = copy.deepcopy(contract)
        corrected["caller_contract"]["params"]["D_source_preflight"] = install["selector"]
        corrected["caller_contract"]["D_project_observer_mode_source_sha256"] = install["new_members"][0]["sha256"]
        corrected["worker_insertion_sha256"] = install["worker_insertion"]["sha256"]
        package = {"schema": "worker183_independent_package_review_v1", "synthetic_test_only": True,
                   "verdict": "LIMITED_PACKAGE_GO", "must_fix": [],
                   "reviewer": {"thread_id": "01a12469-ab95-7950-b017-861ed7189976"},
                   "package_identity": {"worker_version": BUILD["worker_version"],
                        "package": {"sha256": BUILD["package_sha256"]},
                        "raw_manifest": {"sha256": BUILD["manifest_sha256"]},
                        "worker_source": {"sha256": BUILD["source_hash"]},
                        "manifest_identity_hash": BUILD["manifest_identity_hash"]}}
        for key, value in (("corrected_contract", corrected), ("correction_receipt", {"synthetic_test_only": True}), ("package_review", package)):
            path = self.root / (key + ".json")
            raw = ENC(value)
            path.write_bytes(raw)
            self.request[key] = {"path": str(path), "sha256": SHA(raw)}
        # Actual received correction/package originals replace preliminary fixtures.
        actual_request = json.loads((HERE / "PUBLICATION_REQUEST.json").read_bytes())
        for key in ("corrected_contract", "correction_receipt", "package_review"):
            self.request[key] = actual_request[key]
        self.out = self.root / "material"
        with mock.patch.object(builder.p, "source_closure", return_value=REAL_SOURCE):
            builder.publication(self.request, self.out)
        self.base = self.out / "publication"
        self.static = self.out / "caller-static"
        self.pub = load(self.base / "publish_worker183.py")
        self.ident = self.pub.identity(self.base)
        self.sup = load(self.base / "orchestration/run_publication183.py")

    def review(self):
        self.review_value = json.loads((self.base / "PUBLICATION_REVIEW_CONTRACT.json").read_bytes())["required_fields"]
        self.review_value.update(reviewer_thread_id=self.pub.REVIEWER, synthetic_test_only=True,
            orchestration_support=self.sup.support_contract(SHA((self.base / "orchestration/run_publication183.py").read_bytes())))
        return self.save_review()

    def save_review(self):
        raw = ENC(self.review_value)
        (self.base / "review/results.json").write_bytes(raw)
        return SHA(raw)

    def engine(self):
        self.review_sha = self.review()
        e = self.e = self.pub.load_engine(self.base)
        e.PACKAGES = self.root / "packages"
        e.PACKAGES.mkdir()
        old = BASE / "publication-final"
        for suffix in (".zip", "_manifest.json"):
            shutil.copyfile(old / ("local-worker-client_windows_v1.1.23.182" + suffix),
                            e.PACKAGES / ("local-worker-client_windows_v1" + suffix))
        e.CONTROL_LOCK, e.PUBLICATION_LOCK = self.root / "control.lock", self.root / "publication.lock"
        e.STATE = self.root / "state.json"
        e.datetime = Clock
        self.worker = {"worker_version": "1.1.23.182", "runtime_source_hash": self.pub.OLD["source_hash"],
            "package_hash": self.pub.OLD["package_sha256"], "manifest_identity_hash": self.pub.OLD["manifest_identity_hash"],
            "runtime_instance_id": "a"*32, "worker_generation": "a"*32, "timestamp": NOW.isoformat(),
            "canonical_authoritative": True, "startup_owner": "task_scheduler_worker_host", "current_task": None, "current_claim_id": None}
        self.state()
        return e

    def state(self):
        self.e.STATE.write_bytes(ENC({"workers": {"local-01": self.worker}}))

    def run_engine(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.e.main(["--review-sha256", self.review_sha])

    def actual_bind_fixture(self):
        review_sha = self.review()
        receipt = {k: self.review_value[k] for k in ("package_sha256", "manifest_sha256", "source_hash", "manifest_identity_hash", "binding_delta_manifest_sha256", "source_review_sha256", "publisher_sha256")}
        receipt.update(phase="PUBLISHED_PENDING_NATIVE_ACTIVATION", review_sha256=review_sha,
            preimage_package_sha256=self.pub.OLD["package_sha256"], preimage_manifest_sha256=self.pub.OLD["manifest_sha256"])
        activation = {"manifest_sha256": self.ident["manifest_sha256"], "worker": {
            "worker_version": "1.1.23.183", "runtime_source_hash": self.ident["source_hash"],
            "package_hash": self.ident["package_sha256"], "manifest_identity_hash": self.ident["manifest_identity_hash"],
            "runtime_instance_id": "b"*32, "worker_generation": "b"*32, "startup_owner": "task_scheduler_worker_host",
            "canonical_authoritative": True, "identity_conflict": False}}
        req = {"static_directory": str(self.static), "task_id": "synthetic183-never-dispatch", "source": "synthetic183-test-only"}
        for name, value in (("publication_review", self.review_value), ("publication_receipt", receipt), ("activation", activation)):
            path = self.root / ("fixture-" + name + ".json")
            raw = ENC(value)
            path.write_bytes(raw)
            req[name] = {"path": str(path), "sha256": SHA(raw)}
        return req, activation


# Reuse only affected original transaction cases, not the182 test module side effects.
tree = ast.parse((BASE / "test_publication182.py").read_bytes())
klass = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Affected")
selected = []
for node in klass.body:
    if isinstance(node, ast.FunctionDef) and node.name.startswith(tuple("test_%02d_" % i for i in range(7, 17))):
        node = copy.deepcopy(node)
        for part in ast.walk(node):
            if isinstance(part, ast.Constant) and type(part.value) is str:
                part.value = part.value.replace("182", "__NEW__").replace("181", "182").replace("__NEW__", "183")
        selected.append(node)
for node in selected:
    if node.name.startswith("test_07_"):
        # Original source path remains the immutable182 copy, not the new namespace.
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and part.id == "HERE":
                part.id = "ORIGINAL_ENGINE_ROOT"
original_class = ast.ClassDef(name="OriginalTransactionCases", bases=[ast.Name(id="Fixture", ctx=ast.Load())], keywords=[], body=selected, decorator_list=[])
ORIGINAL_ENGINE_ROOT = BASE / "publication-final"
exec(compile(ast.fix_missing_locations(ast.Module(body=[original_class], type_ignores=[])), "selected_original182_transaction_tests", "exec"), globals())


class ForwardCases(Fixture):
    def test_01_actual183_package_source_and_shared182_preserved(self):
        self.assertEqual(self.ident["package_sha256"], BUILD["package_sha256"])
        self.assertEqual(len(json.loads((self.base / "local-worker-client_windows_v1.1.23.183_manifest.json").read_bytes())["files"]), 129)
        self.assertEqual(self.pub.OLD, {k: BUILD["base_identity"][k] for k in self.pub.OLD})
        self.assertFalse((self.static / "preflight").exists())
        self.assertFalse((self.base / "publication.json").exists())

    def test_02_missing_actual_qualifications_create_nothing(self):
        request = copy.deepcopy(self.request)
        for key in ("corrected_contract", "correction_receipt", "package_review"):
            request[key] = None
            dest = self.root / ("refused-" + key)
            with self.assertRaisesRegex(ValueError, "actual_reference_not_received"):
                builder.publication(request, dest)
            self.assertFalse(dest.exists())
            request[key] = self.request[key]

    def test_03_only_three_corrected_fields_allowed(self):
        path = self.base / "source/DIAGNOSTIC_CONTRACT_FINAL.json"
        original = path.read_bytes()
        value = json.loads(original)
        value["native"]["NATIVE_FAILURE_CODES"].append("UNBOUNDED_ARBITRARY")
        raw = ENC(value)
        path.write_bytes(raw)
        self.pub.CONTRACT_SHA = SHA(raw)
        with self.assertRaisesRegex(ValueError, "exact_three_field_v5_correction_only"):
            self.pub.source_binding(self.base)

    def test_04_source_and_review_wrong_pins_refused(self):
        e = self.engine()
        baseline = copy.deepcopy(self.review_value)
        for key, value in (("reviewer_thread_id", self.pub.AUTHOR), ("corrected_contract_sha256", "0"*64),
                           ("contract_correction_receipt_sha256", "0"*64), ("contract_correction_source_only_qualified", False),
                           ("shared182_consumers_preserved_qualified", False), ("shared180_consumers_preserved_qualified", False),
                           ("source_review_sha256", "0"*64), ("package_review_sha256", "0"*64), ("new_budget_authorized", True)):
            self.review_value = {**baseline, key: value}
            with self.subTest(key=key), self.assertRaises(ValueError):
                e.review_binding(self.save_review())

    def test_05_unreceived_183_caller_templates_cannot_load_as_runtime(self):
        with self.assertRaisesRegex(ValueError, "fixed183_publisher_identity"):
            load(HERE / "templates/preflight183_once.py")
        self.assertIsNone(load(HERE / "templates/run_publication183.py").PUBLISHER_SHA)

    def test_06_supervisor_same_review_support_and_source_binding(self):
        digest = self.review()
        self.sup.reviewed_launch(digest, self.base / "orchestration", self.base)
        baseline = copy.deepcopy(self.review_value)
        for key, value in (("stream_limit_bytes", 1), ("main_deadline_seconds", 0), ("publication_subset_manifest_sha256", "0"*64),
                           ("automatic_retry", True), ("script_sha256", "0"*64)):
            self.review_value = copy.deepcopy(baseline)
            self.review_value["orchestration_support"][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "exact_independent_supervisor_extension_required"):
                self.sup.reviewed_launch(self.save_review(), self.base / "orchestration", self.base)
        self.assertFalse((self.base / "orchestration/runlogs").exists())

    def test_07_bounding_AST_identical_and_API_command(self):
        a = ast.parse((BASE / "supervisor-r1/run_publication182.py").read_bytes())
        b = ast.parse((self.base / "orchestration/run_publication183.py").read_bytes())
        for name in ("DigestStream", "exclusive", "run", "stable"):
            self.assertEqual(ast.dump(next(n for n in a.body if getattr(n, "name", "") == name)),
                             ast.dump(next(n for n in b.body if getattr(n, "name", "") == name)))
        self.assertEqual(self.sup.command("a"*64)[0], "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python")
        self.assertIn("publish_worker183.py", self.sup.command("a"*64)[4])
        self.assertEqual((self.sup.DEADLINE, self.sup.LIMIT), (180, 2097152))

    def test_08_late_binder_old182_generation_no_input(self):
        request, activation = self.actual_bind_fixture()
        activation["worker"]["runtime_instance_id"] = activation["worker"]["worker_generation"] = "4de80c3fb0264eaf8ce6652b947ffca9"
        path = Path(request["activation"]["path"])
        raw = ENC(activation)
        path.write_bytes(raw)
        request["activation"]["sha256"] = SHA(raw)
        output = self.static / "actual-refused"
        with self.assertRaisesRegex(ValueError, "actual_new183_generation_required"):
            builder.exact_caller(request, output)
        self.assertFalse(output.exists())

    def test_09_end_to_end_local_binder_exact_fullpayload_no_claim(self):
        request, _ = self.actual_bind_fixture()
        output = self.static / "actual-synthetic"
        result = builder.exact_caller(request, output)
        caller = load(output / "preflight183_once.py")
        original, cfg, _ = caller.load_caller(output)
        payload = json.loads((output / "preflight/INPUT.json").read_bytes())
        self.assertEqual(payload["params"], json.loads((self.base / "source/FIXED_CONFIG.json").read_bytes())["params_template"])
        self.assertEqual(payload["params"]["D_source_preflight"], "original_ft2026_8_claimed_source_preflight_v5_shared180")
        self.assertNotIn("claim_id", payload)
        self.assertFalse(result["claim_created"])
        self.assertFalse((output / "preflight/REVIEW.json").exists())
        self.assertFalse((output / "preflight/ingest.intent.json").exists())
        with self.assertRaises(FileExistsError):
            builder.exact_caller(request, output)
        self.assertEqual(original.GENERATION, "b"*32)
        self.assertEqual(cfg["task_id"], "synthetic183-never-dispatch")

    def test_10_wrong_actual_publication_or_self_review_no_input(self):
        request, _ = self.actual_bind_fixture()
        value = copy.deepcopy(self.review_value)
        value["reviewer_thread_id"] = self.pub.AUTHOR
        path = Path(request["publication_review"]["path"])
        path.write_bytes(ENC(value))
        request["publication_review"]["sha256"] = SHA(ENC(value))
        receipt_path = Path(request["publication_receipt"]["path"])
        receipt = json.loads(receipt_path.read_bytes())
        receipt["review_sha256"] = request["publication_review"]["sha256"]
        receipt_path.write_bytes(ENC(receipt))
        request["publication_receipt"]["sha256"] = SHA(ENC(receipt))
        output = self.static / "self-refused"
        with self.assertRaisesRegex(ValueError, "actual_non_author"):
            builder.exact_caller(request, output)
        self.assertFalse((output / "preflight/INPUT.json").exists())

    def test_11_claim_injection_rejected_before_creation(self):
        request, _ = self.actual_bind_fixture()
        request["claim_id"] = "SYNTHETIC_NOT_A_CLAIM"
        with self.assertRaisesRegex(ValueError, "actual_caller_request_fields"):
            builder.exact_caller(request, self.static / "bad-claim")

    def test_12_original_once_unknown_and_ingest_guards_unchanged(self):
        request, _ = self.actual_bind_fixture()
        output = self.static / "actual-synthetic"
        builder.exact_caller(request, output)
        caller = load(output / "preflight183_once.py")
        original, _, _ = caller.load_caller(output)
        old = load(BASE / "caller-template-r1/reuse/d_once.py")
        for name in ("invoke", "no_prior", "existing_task", "fresh"):
            self.assertEqual(getattr(original, name).__code__.co_code, getattr(old, name).__code__.co_code)
        path = output / "preflight/dryrun.intent.json"
        path.write_bytes(b'{"synthetic_unknown":true}')
        with self.assertRaisesRegex(ValueError, "prior_attempt_reconcile_no_retry"):
            original.no_prior(output / "preflight", "dryrun")

    def test_13_legacy_modules_are_byte_identical(self):
        for name in builder.CALLER_EXTRA:
            self.assertEqual((self.static / name).read_bytes(), (BASE / "caller-template-r1" / name).read_bytes())

    def test_14_source_config_review_material_tamper_refused(self):
        e = self.engine()
        for name in ("source/CONTRACT_CORRECTION_RECEIPT.json", "source/DIAGNOSTIC_CONTRACT_FINAL.json",
                     "source/DIAGNOSTIC_CONTRACT_ORIGINAL.json", "source/SOURCE_QUALIFICATION_FINAL.json",
                     "source/FIXED_CONFIG.json", "review/source-results.json", "review/package-results.json"):
            path = self.base / name
            raw = path.read_bytes()
            path.write_bytes(raw+b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                e.review_binding(self.review_sha)
            path.write_bytes(raw)

    def test_15_materializer_createonly_and_escape_refusal(self):
        with self.assertRaisesRegex(ValueError, "create_only_output"):
            builder.publication(self.request, self.out)
        with self.assertRaisesRegex(ValueError, "new_own_output_only"):
            builder.publication(self.request, HERE.parent / "outside")


# Run eight unchanged bounded-child tests with explicit fake process/pipe objects.
sup_tree = ast.parse((BASE / "supervisor-r1/test_supervisor182.py").read_bytes())
support = [n for n in sup_tree.body if isinstance(n, ast.ClassDef) and n.name in ("Pipe", "Process", "Selector")]
klass = next(n for n in sup_tree.body if isinstance(n, ast.ClassDef) and n.name == "Tests")
methods = [n for n in klass.body if isinstance(n, ast.FunctionDef) and
           (n.name in ("setUp", "run_fake") or n.name.startswith(tuple("test_%02d_" % i for i in range(3, 11))))]
klass = ast.ClassDef(name="ReusedBoundedRunnerCases", bases=[ast.Attribute(value=ast.Name(id="unittest", ctx=ast.Load()), attr="TestCase", ctx=ast.Load())], keywords=[], body=methods, decorator_list=[])
r = load(HERE / "templates/run_publication183.py")
exec(compile(ast.fix_missing_locations(ast.Module(body=support+[klass], type_ignores=[])), "selected_bounded_runner_tests", "exec"), globals())


if __name__ == "__main__":
    parser = __import__("argparse").ArgumentParser()
    parser.add_argument("--attempt", type=int, required=True)
    args = parser.parse_args()
    directory = HERE / ("test-attempt-" + str(args.attempt))
    directory.mkdir(exist_ok=False)
    stream = io.StringIO()
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(cls)
                               for cls in (OriginalTransactionCases, ForwardCases, ReusedBoundedRunnerCases))
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    log = stream.getvalue()
    (directory / "unittest.txt").write_text(log)
    report = {"schema": "author183_transport_affected_results_v1", "tests_run": result.testsRun,
              "passed": result.testsRun-len(result.failures)-len(result.errors), "failures": len(result.failures), "errors": len(result.errors),
              "reused_original_transaction_cases": 10, "new_forward_cases": 15, "reused_bounded_fake_child_cases": 8,
              "receipts": "SYNTHETIC_SCRATCH_ONLY_NEVER_AUTHORITY", "real_children": 0,
              "Hub": 0, "Windows": 0, "Provider": 0, "dispatch": 0,
              "python": sys.version, "executable": sys.executable, "machine": list(os.uname()),
              "source_suite_rerun": False, "old182_task_rerun": False, "unittest_sha256": SHA(log.encode())}
    (directory / "RESULTS.json").write_bytes(ENC(report))
    print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)

