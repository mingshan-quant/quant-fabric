"""AST-extracted original API branch checks, NOT an API/DB qualification.

Function bodies are unmodified. Decorators/default DI expressions are removed;
authentication context and canonical storage reads are explicit memory fixtures.
Real IO/writes and missing producer attestation stop at named boundaries.
"""
import ast
import copy
import hashlib
import io
import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
API = BASE / "hub-versioned-source/api-main.py"
KERNEL = BASE / "hub-versioned-source/snapshot/10_scripts/v8_canonical_kernel.py"
INGESTION = BASE / "hub-versioned-source/snapshot/10_scripts/safe_task_ingestion.py"
CANDIDATE = BASE / "versioned-integration/10_scripts/research_development_supply.py"
API_SHA = "a97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167"
COUNTERS = {"writes": 0, "network": 0, "subprocess": 0}


def guard(event, args):
    if event.startswith("socket.") and event not in {"socket.__new__"}:
        COUNTERS["network"] += 1
        raise RuntimeError("network forbidden")
    if event in {"subprocess.Popen", "os.system"}:
        COUNTERS["subprocess"] += 1
        raise RuntimeError("subprocess forbidden")
    if event == "open":
        _, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            COUNTERS["writes"] += 1
            raise RuntimeError("write forbidden")
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink"}:
        COUNTERS["writes"] += 1
        raise RuntimeError("mutation forbidden")


sys.addaudithook(guard)
assert hashlib.sha256(API.read_bytes()).hexdigest() == API_SHA
TREE = ast.parse(API.read_text())
FUNCTIONS = {n.name: n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
SELECTED = ("task_result", "evidence_upload", "require_node_auth", "require_secure_bootstrap_transport",
            "result_details_hash", "result_envelope_hash", "find_existing_result", "find_existing_evidence",
            "result_fence_state", "latest_result_for_task_light", "result_from_task_lifecycle",
            "latest_task_states", "task_ledger_records")


class HTTPError(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail


class UnverifiedBoundary(BaseException):
    pass


def halt(name):
    def stop(*args, **kwargs):
        raise UnverifiedBoundary(name)
    return stop


class Upload:
    filename = "synthetic-original-filename.json"
    def __init__(self, content=b'{"fixture":true}'):
        self.content, self.reads = content, 0
    async def read(self):
        self.reads += 1
        return self.content


def immediate(coroutine):
    # No event loop/socketpair: these branches await only the in-memory upload.
    try:
        coroutine.send(None)
    except StopIteration as completed:
        return completed.value
    finally:
        coroutine.close()
    raise AssertionError("unexpected asynchronous external work")


def api_fixture():
    request_path = BASE / "handoff-r9-settlement-20260929/sources/11_packages/research_supply/economic-loop-c01-governed-successor-07/requests/001/request.json"
    task = copy.deepcopy(json.loads(request_path.read_bytes())["task"])
    task.update(status="completed", result_status="success", completed_by="local-01", claimed_by="local-01",
                lease_fencing_required=True, claim_id="fixture-claim", worker_generation="fixture-generation",
                lease_token_sha256=hashlib.sha256(b"fixture-token").hexdigest())
    events, evidence, results = [], [], []
    root = Path("/UNEXECUTED-IO-FIXTURE")
    body = SimpleNamespace(node_id="local-01", task_id=task["task_id"], status="success", summary="original execution",
                           details={"fixture": True}, claim_id="fixture-claim", worker_generation="fixture-generation",
                           lease_token="fixture-token")
    auth = {"authenticated": True, "scope": "node_bound", "node_id": "local-01"}
    env = {"__name__": "isolated_original_api_bodies", "json": json, "hashlib": hashlib, "time": time,
           "HTTPException": HTTPError, "WORKER_NODE_IDS": ("local-01", "local-02"),
           "PROJECT_ROOT": root, "EVIDENCE_INBOX": root / "inbox", "TASKS_LEDGER": root / "tasks.jsonl",
           "LEGACY_TASKS_LEDGER": root / "legacy.jsonl", "RESULTS_LEDGER": root / "results.jsonl",
           "EVIDENCE_INDEX": root / "evidence_index.jsonl", "FAILURE_PATTERNS_LEDGER": root / "failures.jsonl",
           "READ_LEGACY_TASKS": False, "RESULT_LOOKUP_TAIL_BYTES": 16777216, "_RESULT_TASK_CACHE": {},
           "stat_key": lambda _: (1, 1), "read_jsonl_tail": lambda *a, **kw: results,
           "read_jsonl": lambda path, **kw: [task] if path.name == "tasks.jsonl" else evidence,
           "v8_project_pending": lambda **kw: events.append("projection_flush_intercepted"),
           "append_jsonl": lambda path, row: events.append(("failure_projection_intercepted", row)),
           "v8_submit_command": halt("unexecuted_canonical_write"),
           "atomic_write_bytes": halt("unexecuted_evidence_file_write"),
           "build_producer_attestation": halt("missing_producer_attestation.py"),
           "latest_node_record": lambda _: {}, "now_iso": lambda: "2026-09-29T03:00:00Z",
           "validate_request": halt("unexpected_new_admission"),
           "record_api_error": halt("unexpected_api_error")}
    selected = []
    for name in SELECTED:
        fn = copy.deepcopy(FUNCTIONS[name])
        fn.decorator_list = []
        fn.args.defaults = [ast.Constant(None) for _ in fn.args.defaults]
        fn.args.kw_defaults = [ast.Constant(None) if x is not None else None for x in fn.args.kw_defaults]
        selected.append(fn)
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)] + selected, type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(API), "exec"), env)
    return env, task, body, auth, events, evidence, results


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.env, self.task, self.body, self.auth, self.events, self.evidence, self.results = api_fixture()
        self.request = SimpleNamespace(url=SimpleNamespace(scheme="https"))

    def result(self):
        return self.env["task_result"](self.body, self.request, self.auth)

    def upload(self, file, **changes):
        args = dict(request=self.request, node_id="local-01", task_id=self.task["task_id"],
                    evidence_type="deepseek_harness_real_research", claim_id="fixture-claim",
                    lease_token="fixture-token", worker_generation="fixture-generation", file=file, auth=self.auth)
        args.update(changes)
        return immediate(self.env["evidence_upload"](**args))

    def retained_evidence(self, file):
        self.evidence.append(dict(node_id="local-01", task_id=self.task["task_id"], filename=file.filename,
            content_sha256=hashlib.sha256(file.content).hexdigest(), stored_as="retained-original.json"))

    def test_result_duplicate_before_inactive_or_changed_generation_fence(self):
        self.results.append(dict(node_id="local-01", task_id=self.task["task_id"], status="success"))
        self.body.worker_generation = "old-generation"
        self.body.details = {"changed_retry_diagnostics": True}
        result = self.result()
        self.assertTrue(result["idempotent"])
        self.assertEqual(self.events, ["projection_flush_intercepted"])

    def test_result_tail_miss_uses_completed_lifecycle_without_new_admission(self):
        self.assertEqual(self.results, [])
        self.assertTrue(self.result()["idempotent"])

    def test_changed_status_on_completed_task_is_existing_409_not_new_admission(self):
        self.body.status = "failed"
        with self.assertRaises(HTTPError) as caught:
            self.result()
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(caught.exception.detail["reason"], "task_not_active:completed")

    def test_unknown_result_with_active_matching_claim_stops_at_missing_attestation(self):
        self.task.update(status="running", result_status="")
        with self.assertRaisesRegex(UnverifiedBoundary, "missing_producer_attestation.py"):
            self.result()

    def test_evidence_completed_matching_original_lease_deduplicates(self):
        file = Upload()
        self.retained_evidence(file)
        result = self.upload(file)
        self.assertTrue(result["idempotent"])
        self.assertEqual(result["file_id"], "retained-original.json")
        self.assertEqual(self.events, ["projection_flush_intercepted"])

    def test_duplicate_evidence_stale_generation_rejected_before_content_read(self):
        file = Upload()
        self.retained_evidence(file)
        with self.assertRaises(HTTPError) as caught:
            self.upload(file, worker_generation="different-generation")
        self.assertEqual(caught.exception.status_code, 409)
        self.assertFalse(caught.exception.detail["fence_checks"]["worker_generation"])
        self.assertEqual(file.reads, 0)

    def test_changed_filename_is_not_evidence_idempotence_or_admission(self):
        file = Upload()
        self.retained_evidence(file)
        file.filename = "different-retry-name.json"
        with self.assertRaisesRegex(UnverifiedBoundary, "unexecuted_evidence_file_write"):
            self.upload(file)

    def test_wrong_authenticated_node_still_rejected(self):
        self.auth["node_id"] = "local-02"
        with self.assertRaises(HTTPError) as caught:
            self.result()
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(self.events, [])

    def test_ast_no_supply_admission_or_v8_precommit_callback_in_ingress(self):
        forbidden = {"validate_request", "require_live_policy", "reject_retired_task", "observer_candidate", "policy_from_registry"}
        for name in SELECTED:
            self.assertFalse({n.id for n in ast.walk(FUNCTIONS[name]) if isinstance(n, ast.Name)} & forbidden, name)
        for name in ("task_result", "evidence_upload"):
            calls = [n for n in ast.walk(FUNCTIONS[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "v8_submit_command"]
            self.assertEqual(len(calls), 1)
            self.assertNotIn("precommit_check", [k.arg for k in calls[0].keywords])
        kernel = ast.parse(KERNEL.read_text())
        self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom)) and "research_development_supply" in ast.unparse(n) for n in ast.walk(kernel)))
        self.assertFalse((KERNEL.parent / "producer_attestation.py").exists())

    def test_new_admission_is_in_safe_ingestion_not_api_result_or_evidence(self):
        ingestion = ast.parse(INGESTION.read_text())
        semantics = next(n for n in ingestion.body if isinstance(n, ast.FunctionDef) and n.name == "validate_task_semantics")
        call = next(n for n in ast.walk(semantics) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "validate_request")
        self.assertEqual(call.lineno, 580)
        self.assertEqual(call.keywords, [])  # Original admission=True default.
        self.assertNotIn("validate_task_semantics", {n.id for n in ast.walk(TREE) if isinstance(n, ast.Name)})
        candidate = ast.parse(CANDIDATE.read_text())
        validate = next(n for n in candidate.body if isinstance(n, ast.FunctionDef) and n.name == "validate_request")
        self.assertEqual(ast.unparse(validate.body[1].test), "for_admission")
        self.assertIn("reject_retired_task", ast.unparse(validate.body[1]))


if __name__ == "__main__":
    protected = [API, KERNEL, INGESTION, CANDIDATE, BASE / "versioned-integration/frozen-files.json"]
    pins = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(IngressTests))
    unchanged = all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == pin for p, pin in pins.items())
    report = {"status": "ISOLATED_BRANCH_CHECKS_NOT_API_QUALIFICATION", "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors), "counters": COUNTERS,
              "protected_unchanged": unchanged, "sources": pins,
              "function_locations": {name: {"start": FUNCTIONS[name].lineno, "end": FUNCTIONS[name].end_lineno} for name in SELECTED},
              "missing_source": "producer_attestation.py:build_producer_attestation",
              "unverified": ["FastAPI/Pydantic/auth dependency injection", "actual canonical DB/projection IO",
                             "uncached producer-attested writes", "HTTP retries/concurrency/crash recovery"],
              "fixture_scope": "actual original07 task envelope; synthetic canonical lifecycle/claim/auth/ledger state; no HTTP server import"}
    print(stream.getvalue())
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() and unchanged and not any(COUNTERS.values()) else 1)
