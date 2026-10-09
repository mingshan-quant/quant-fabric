"""Frozen168 affected-surface review. All execution uses isolated local fixtures."""
import ast
import base64
import contextlib
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

OUT = Path(__file__).resolve().parent
B = OUT.parent
C = B / "worker168-readonly-diagnostic"
FROZEN_SHA = "c70a3902f95071683d0b60a385a64b518774aa816365f18c089d07f3f0c4d6f1"
FIXTURE = OUT / "frozen168-fixture"
EVENTS = {}
AUDIT = {"external_attempts": [], "outside_write_attempts": []}


def audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.posix_spawn", "os.fork", "os.exec"}:
        AUDIT["external_attempts"].append(event)
        raise AssertionError("no network or child")
    paths = []
    if event == "open" and not isinstance(args[0], int):
        mode, flags = args[1:]
        if (mode and any(c in mode for c in "wax+")) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            paths.append(args[0])
    elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime", "os.truncate"} and not isinstance(args[0], int):
        paths.append(args[0])
    elif event in {"os.rename", "os.link", "os.symlink"}:
        paths.extend(args[:2])
    for value in paths:
        path = Path(os.fsdecode(value))
        if not path.is_absolute() and event in {"os.remove", "os.rmdir"} and isinstance(args[-1], int) and args[-1] >= 0:
            continue
        path = path.parent.resolve() / path.name
        if path != OUT and OUT not in path.parents:
            AUDIT["outside_write_attempts"].append({"event": event, "path": str(path)})
            raise AssertionError("outside independent directory")


sys.addaudithook(audit)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def save(name, value):
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("xb") as stream:
        stream.write(value if isinstance(value, bytes) else encode(value))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def verify():
    assert sha((C / "MANIFEST.json").read_bytes()) == FROZEN_SHA
    manifest = json.loads((C / "MANIFEST.json").read_bytes())
    assert len(manifest["files"]) == 39 and sum(r["bytes"] for r in manifest["files"]) == 2757028
    paths = {C / "MANIFEST.json"}
    for row in manifest["files"]:
        p = C / row["path"]
        assert len(p.read_bytes()) == row["bytes"] and sha(p.read_bytes()) == row["sha256"]
        paths.add(p)
    for name in ("stage_worker168.py", "test_stage_worker168.py", "collect_worker168.py",
                 "worker167-publisher/bound-canary-r2/publish_worker167.py",
                 "worker167-canary-r2-publisher-independent-review/review/results.json",
                 "worker-d-sampler-r2-independent-review-r2/RESULT.json",
                 "worker167-d-once-bound/d_once.py", "worker167-d-once-bound/collect.py",
                 "worker166-activation-binding-preparation/build_binding.py"):
        paths.add(B / name)
    expected = {
        "worker167-publisher/bound-canary-r2/publish_worker167.py": "12d596510837853dd32fe644283c655ee03c21e0123c713ab8e8c539e1143bea",
        "worker167-canary-r2-publisher-independent-review/review/results.json": "f133d99e0f2eaeabc8184703a34d4f959d1ee7d0526b97c07b28479ab85cfa9e",
        "worker-d-sampler-r2-independent-review-r2/RESULT.json": "2f6996062c870a223b5b49d3032dfa9fa31238b409935ea9418d12bf89fe409f",
    }
    for name, digest in expected.items():
        assert sha((B / name).read_bytes()) == digest
    return paths


def snapshot(paths):
    return [{"path": str(p.relative_to(B)), "sha256": sha(p.read_bytes()), "bytes": p.stat().st_size,
             "mtime_ns": p.stat().st_mtime_ns, "mode": p.stat().st_mode} for p in sorted(paths)]


def setup():
    FIXTURE.mkdir()
    for name in ["MANIFEST.json"] + [r["path"] for r in json.loads((C / "MANIFEST.json").read_bytes())["files"]]:
        p = FIXTURE / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((C / name).read_bytes())
    load("prepare", C / "prepare.py")
    # Our audit is stricter and remains active. Avoid the author's candidate-only
    # audit restricting independent reports to its copied fixture subtree.
    with patch.object(sys, "addaudithook", return_value=None):
        author = load("author168", FIXTURE / "test_integration.py")
    stage = load("stage_worker168", B / "stage_worker168.py")
    stage_tests = load("stage168_tests", B / "test_stage_worker168.py")
    return author, stage, stage_tests


@contextlib.contextmanager
def publication_fixture():
    value = A.Publisher()
    value.setUp()
    try:
        yield value
    finally:
        value.tearDown()


def remote_body(path):
    tree = ast.parse(path.read_bytes())
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    node = next(n for n in main.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "remote")
    return node.value.value


def activation_fixture(bind):
    now = datetime.now(timezone.utc).isoformat()
    generation = "b" * 32
    task = "worker-self-update-local-01-001-999"
    node = dict(bind.PINS, runtime_instance_id=generation, worker_generation=generation, runtime_pid=123,
        process_started_at=now, startup_owner="task_scheduler_worker_host", canonical_authoritative=True,
        identity_conflict=False, activation_nonce="SYNTHETIC_NONSECRET", timestamp=now,
        current_task="", current_claim_id="", package_identity_status="MATCHED")
    activation = dict(task_id=task, activation_state="ACTIVE_VERIFIED", target_node="local-01", status="completed",
        activation_target_package_hash=bind.PINS["package_hash"], activated_runtime_instance_id=generation,
        activated_runtime_pid=123, activated_process_started_at=now,
        activation_target_source_hash=bind.PINS["runtime_source_hash"], activation_target_version=bind.PINS["worker_version"],
        activation_nonce=node["activation_nonce"], activation_checks={key: True for key in (
            "activation_nonce", "new_generation", "package_hash", "source_hash", "version")})
    result = dict(task_id=task, status="success", details={"worker_version": bind.PINS["worker_version"],
        "package_hash": bind.PINS["package_hash"], "supervisor_contract": {"parsed_result": {"principal": "SYSTEM"}}})
    rows = []
    for seq, ledger, payload in ((10, bind.TASKS_LEDGER, activation), (11, bind.RESULTS_LEDGER, result)):
        raw = json.dumps(payload)
        rows.append(dict(commit_seq=seq, ordinal=0, ledger_path=ledger, payload_sha256=sha(raw.encode()), payload_json=raw, payload=payload))
    pub = dict(package_sha256=bind.PINS["package_hash"], source_hash=bind.PINS["runtime_source_hash"],
        manifest_identity_hash=bind.PINS["manifest_identity_hash"], manifest_sha256=bind.RAW_MANIFEST,
        phase="PUBLISHED_PENDING_NATIVE_ACTIVATION")
    raw = json.dumps(pub)
    return dict(readonly=True, new_tasks=0, worker=node, observed_utc=now, rows=rows,
                publication_raw_utf8=raw, publication_sha256=sha(raw.encode()), floor=10, ceiling=11)


class Independent(unittest.TestCase):
    def test_01_manifest_identity_preservation_and_exact_publisher_migration(self):
        result = json.loads((C / "built/BUILD_RESULT.json").read_bytes())
        manifest = json.loads((C / "built/prepared/local-worker-client_windows_v1.1.23.168_manifest.json").read_bytes())
        self.assertEqual(A.p.identity(manifest), result["manifest_identity_hash"])
        self.assertEqual(manifest["source_hash"], result["source_hash"])
        old = json.loads((A.p.OLD / "prepared/local-worker-client_windows_v1.1.23.167_manifest.json").read_bytes())
        changed = {k for k in set(old) | set(manifest) if old.get(k) != manifest.get(k)}
        self.assertEqual(changed, {"current_worker_version", "d_temp_initialization", "download_url", "files", "generated_at",
            "manifest_id", "package_hash", "package_size_bytes", "source_hash", "worker_version", "zip_sha256"})
        script = (B / "worker167-publisher/bound-canary-r2/publish_worker167.py").read_text()
        migrated = script.replace("167", "__NEW__").replace("166", "167").replace("__NEW__", "168")
        new = (C / "publisher/publish_worker168.py").read_text()
        def funcs(raw):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)}
        before, after = funcs(migrated), funcs(new)
        self.assertEqual([n for n in before if before[n] != after[n]], ["review_binding"])
        previous_pub = load("old_pub168_review", B / "worker167-publisher/bound-canary-r2/publish_worker167.py")
        current_pub = load("new_pub168_review", C / "publisher/publish_worker168.py")
        self.assertEqual((previous_pub.PUBLICATION_LOCK, previous_pub.CONTROL_LOCK), (current_pub.PUBLICATION_LOCK, current_pub.CONTROL_LOCK))
        EVENTS["source_closure"] = dict(changed_manifest_keys=sorted(changed), publisher_changed_functions_after_version_migration=["review_binding"],
            original_two_lock_paths_retained=True, maintenance_intent_present=False, actual_generation=None)

    def test_02_both_original_publication_locks_exclude_competitors(self):
        for name in ("PUBLICATION_LOCK", "CONTROL_LOCK"):
            with publication_fixture() as x:
                with getattr(x.pub, name).open("a") as held:
                    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with self.assertRaises(BlockingIOError):
                        x.run_pub()
                self.assertFalse((x.pub.BASE / "publication.json").exists())
                self.assertEqual(sha(x.current_zip.read_bytes()), x.pub.OLD_ZIP)

    def test_03_persisted_phase_changed_generation_and_foreign_CAS_refuse(self):
        records = []
        for condition in ("generation", "unknown_phase", "foreign_pair"):
            with publication_fixture() as x:
                original_save = x.pub.save
                def stop(path, value):
                    original_save(path, value)
                    if value["phase"] == "PREPARED":
                        raise RuntimeError("REVIEW_STOP_AFTER_PERSISTED_PHASE")
                with patch.object(x.pub, "save", side_effect=stop), self.assertRaises(RuntimeError):
                    x.run_pub()
                receipt = x.pub.BASE / "publication.json"
                initial = json.loads(receipt.read_bytes())
                if condition == "generation":
                    x.state.update(runtime_instance_id="new-generation", worker_generation="new-generation")
                    x.pub.STATE.write_bytes(encode({"workers": {"local-01": x.state}}))
                    reason = "generation_changed"
                elif condition == "unknown_phase":
                    altered = dict(initial, phase="UNKNOWN")
                    receipt.write_bytes(encode(altered))
                    reason = "unknown_transaction_phase"
                else:
                    x.current_meta.write_bytes(b"foreign-canonical-preimage")
                    reason = "canonical_foreign_or_reversed_pair"
                before = receipt.read_bytes()
                with self.assertRaisesRegex(ValueError, reason):
                    x.run_pub()
                self.assertEqual(receipt.read_bytes(), before)
                self.assertEqual(sha(x.current_zip.read_bytes()), x.pub.OLD_ZIP)
                records.append({"condition": condition, "rejection": reason, "receipt_preserved": True})
        EVENTS["publisher_phase_negatives"] = records

    def test_04_original_bootstrap_real_custody_lease_and_body_negatives(self):
        root = OUT / "custody-fixture"
        root.mkdir()
        with zipfile.ZipFile(C / "built/prepared/local-worker-client_windows_v1.1.23.168.zip") as z:
            path = root / "qf_d_readonly_bootstrap.py"
            path.write_bytes(z.read(path.name))
        bootstrap = load("custody_bootstrap168", path)
        task = json.loads((C / "caller-unbound/INPUT.json").read_bytes())
        task.update(claim_id="fixture-claim", worker_generation="b"*32, lease_token="SYNTHETIC_ONLY",
                    lease_expires_at=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat())
        context = {k: task[k] for k in ("claim_id", "worker_generation", "lease_token")}
        worker = SimpleNamespace(_active_task_state_path=root/"active.json", _instance_lock_handle=SimpleNamespace(closed=False),
            config={"current_task": task["task_id"]}, _claim_context_for_task=lambda _: context)
        worker._active_task_state_path.write_bytes(encode({"phase": "RUNNING", "task": task}))
        self.assertEqual(bootstrap.original_custody(worker, task)["claim_id"], "fixture-claim")
        outcomes = []
        for key in ("claim", "lease", "generation", "body", "expired", "closed_lock"):
            supplied = deepcopy(task)
            original = deepcopy(task)
            worker._instance_lock_handle.closed = key == "closed_lock"
            if key in ("claim", "lease", "generation"):
                supplied[{"claim": "claim_id", "lease": "lease_token", "generation": "worker_generation"}[key]] = "changed"
            elif key == "body":
                supplied["params"]["unexpected_path"] = "C:\\not-allowed"
            elif key == "expired":
                original["lease_expires_at"] = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
            worker._active_task_state_path.write_bytes(encode({"phase": "RUNNING", "task": original}))
            with self.assertRaises(ValueError) as caught:
                bootstrap.original_custody(worker, supplied)
            outcomes.append({"case": key, "reason": str(caught.exception)})
        EVENTS["original_custody"] = outcomes

    def test_05_activation_exact_identity_SYSTEM_and_private_nonexport_binding(self):
        bind = load("activation168_independent", C / "bind_activation.py")
        value = activation_fixture(bind)
        observation = bind.verify_activation(value)
        self.assertEqual(observation["generation"], "b"*32)
        files, _ = bind.plan_binding(encode(value), "SYNTHETIC_NOT_ACTUAL.private.json")
        self.assertNotIn("ACTIVATION_ORIGINAL.json", files)
        self.assertNotIn(b"SYNTHETIC_NONSECRET", b"".join(files.values()))
        self.assertIn(b"GENERATION = '"+b"b"*32+b"'", files["d_once.py"])
        self.assertEqual(files["INPUT.json"], (C/"caller-unbound/INPUT.json").read_bytes())
        self.assertEqual(files["collect.py"], (C/"caller-unbound/collect.py").read_bytes())
        for key in ("runtime_source_hash", "manifest_identity_hash", "package_hash", "worker_version"):
            bad = deepcopy(value)
            bad["worker"][key] = "incorrect"
            with self.assertRaisesRegex(ValueError, "activation_four_identity"):
                bind.verify_activation(bad)
        for kind in ("SYSTEM", "nonce", "pid", "duplicate_active", "old_generation"):
            bad = deepcopy(value)
            if kind == "SYSTEM":
                bad["rows"] = bad["rows"][:1]
            elif kind == "nonce":
                bad["worker"]["activation_nonce"] = "other"
            elif kind == "pid":
                bad["worker"]["runtime_pid"] += 1
            elif kind == "duplicate_active":
                bad["rows"].append(deepcopy(bad["rows"][0]))
            else:
                bad["worker"].update(runtime_instance_id=bind.PRIOR_GENERATIONS[-1], worker_generation=bind.PRIOR_GENERATIONS[-1])
            with self.assertRaises(ValueError):
                bind.verify_activation(bad)
        EVENTS["activation_source_logic"] = dict(fixture_generation_only=True, real_generation_bound=False,
            private_raw_exported=False, positive_and_identity_process_principal_negatives=True)

    def test_06_main_activation_collector_full_remote_body_local_readonly_fixture(self):
        bind = load("activation_collector_bind168", C / "bind_activation.py")
        fixture = activation_fixture(bind)
        root = OUT / "activation-reader-fixture"
        ledgers = root / "14_ledgers"
        ledgers.mkdir(parents=True)
        publication = root / "04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-publication"
        publication.mkdir(parents=True)
        (publication / "publication.json").write_text(fixture["publication_raw_utf8"])
        (ledgers / "latest_node_state.json").write_bytes(encode({"workers": {"local-01": fixture["worker"]}}))
        dbpath = ledgers / "v8_canonical_core.sqlite3"
        db = sqlite3.connect(dbpath)
        db.execute("CREATE TABLE commits(commit_seq INTEGER)")
        db.execute("INSERT INTO commits VALUES (11)")
        db.execute("CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT)")
        for row in fixture["rows"]:
            ledger = str(ledgers / Path(row["ledger_path"]).name)
            db.execute("INSERT INTO outbox VALUES (?,?,?,?,?)", (row["commit_seq"], row["ordinal"], ledger, row["payload_sha256"], row["payload_json"]))
        db.commit()
        db.close()
        before = sha(dbpath.read_bytes())
        tree = ast.parse(remote_body(B / "collect_worker168.py"))
        assignment = next(n for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "R")
        assignment.value = ast.Call(func=ast.Name(id="Path", ctx=ast.Load()), args=[ast.Constant(str(root))], keywords=[])
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            exec(compile(ast.fix_missing_locations(tree), "original_main_collector_remote_local_root", "exec"), {"FLOOR": 10})
        actual = json.loads(stream.getvalue())
        self.assertEqual(len(actual["rows"]), 2)
        self.assertEqual(actual["publication_raw_utf8"], fixture["publication_raw_utf8"])
        for row, original in zip(actual["rows"], fixture["rows"]):
            self.assertEqual(row["payload_json"], original["payload_json"])
            self.assertEqual(row["payload"], original["payload"])
        self.assertEqual(before, sha(dbpath.read_bytes()))
        with patch.object(bind, "TASKS_LEDGER", str(ledgers / "tasks.jsonl")), patch.object(bind, "RESULTS_LEDGER", str(ledgers / "results.jsonl")):
            self.assertEqual(bind.verify_activation(actual)["generation"], "b"*32)
        EVENTS["main_collector"] = dict(remote_body_executed_locally=True, path_root_only_remapped=True,
            sqlite_mode="ro", rows=2, raw_payloads_preserved=True, writes_to_database=False,
            live_or_real_activation=False)

    def test_07_stager_preflight_counterexamples_closed_and_remote_create_only(self):
        manifest = json.loads((C/"built/prepared/local-worker-client_windows_v1.1.23.168_manifest.json").read_bytes())
        review = dict(source_hash=manifest["source_hash"], manifest_identity_hash=A.p.identity(manifest))
        S.validate_manifest_bindings(review, manifest)
        for key in review:
            for missing in (True, False):
                value = dict(review)
                if missing:
                    value.pop(key)
                else:
                    value[key] = "wrong"
                with self.assertRaisesRegex(ValueError, key):
                    S.validate_manifest_bindings(value, manifest)
        root = OUT / "stager-remote-fixture"
        names = ["publish_worker168.py", "binding-delta-MANIFEST.json", "local-worker-client_windows_v1.1.23.168.zip",
                 "local-worker-client_windows_v1.1.23.168_manifest.json", "review/source-results.json", "review/results.json"]
        rows = [{"path": name, "sha256": sha(("SYNTHETIC_ONLY:"+name).encode()),
                 "data": base64.b64encode(("SYNTHETIC_ONLY:"+name).encode()).decode()} for name in names]
        remote = remote_body(B / "stage_worker168.py")
        def execute(items):
            stream = io.StringIO()
            oldmask = os.umask(0o077)
            try:
                with patch.object(sys, "argv", ["fixture", str(root)]), patch.object(sys, "stdin", io.StringIO(json.dumps(items))), contextlib.redirect_stdout(stream):
                    exec(compile(remote, "original_stager_remote_fixture", "exec"), {})
            finally:
                os.umask(oldmask)
            return json.loads(stream.getvalue())
        first = execute(rows)
        self.assertFalse(first["publication_run"])
        self.assertFalse(first["canonical_changed"])
        self.assertEqual(first, execute(rows))
        before = (root / names[0]).read_bytes()
        changed = deepcopy(rows)
        changed[0].update(sha256=sha(b"different"), data=base64.b64encode(b"different").decode())
        with self.assertRaises(AssertionError):
            execute(changed)
        self.assertEqual((root / names[0]).read_bytes(), before)
        EVENTS["stager"] = dict(previous_two_field_gap_closed=True, exact_file_count=6, create_only_and_readback=True,
                                  existing_different_bytes_refused=True, transport_calls=0)

    def test_08_caller_source_delta_and_fresh_idle_no_generation_shortcut(self):
        d = load("caller168_independent", C / "caller-unbound/d_once.py")
        with self.assertRaisesRegex(ValueError, "NOT_READY_GENERATION"):
            d.require_generation()
        now = datetime.now(timezone.utc)
        node = dict(timestamp=now.isoformat(), worker_version=d.VERSION, package_hash=d.PACKAGE,
            runtime_source_hash=d.WORKER_SOURCE, manifest_identity_hash=d.MANIFEST_ID,
            runtime_instance_id="b"*32, worker_generation="b"*32, canonical_authoritative=True,
            current_task="", current_claim_id="")
        with patch.object(d, "GENERATION", "b"*32):
            self.assertEqual(d.fresh(node)["generation"], "b"*32)
            for key, value in (("timestamp", (now-timedelta(seconds=121)).isoformat()), ("current_claim_id", "occupied"),
                ("current_task", "other"), ("runtime_instance_id", "c"*32), ("manifest_identity_hash", "0"*64),
                ("canonical_authoritative", False)):
                with self.assertRaises(ValueError):
                    d.fresh(dict(node, **{key: value}))
        def functions(path):
            return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(path.read_bytes()).body if isinstance(n, ast.FunctionDef)}
        old, new = functions(B/"worker167-d-once-bound/d_once.py"), functions(C/"caller-unbound/d_once.py")
        for name in ("no_prior", "existing_task", "invoke", "exact_payload", "main", "original_response"):
            self.assertEqual(old[name], new[name], name)
        EVENTS["caller"] = dict(unbound_refuses=True, affected_fresh_identity_negatives=True,
            original_intent_unknown_and_ingestion_algorithms_unchanged=True, final_bound_caller_review_issued=False)


def suite_run(suite, name):
    with (OUT / (name+"_OUTPUT.txt")).open("x") as stream:
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    data = dict(tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors), skipped=len(result.skipped), passed=result.wasSuccessful())
    save(name+"_RESULT.json", data)
    return data


if __name__ == "__main__":
    before = snapshot(verify())
    save("SOURCEHASH_FINAL_REVIEW_BEFORE.json", before)
    tmp = OUT / "tmp-final"
    tmp.mkdir()
    tempfile.tempdir = str(tmp.resolve())
    A, S, T = setup()
    author = suite_run(unittest.defaultTestLoader.loadTestsFromModule(A), "AUTHOR18")
    stager = suite_run(unittest.defaultTestLoader.loadTestsFromModule(T), "MAIN_STAGER6")
    independent = suite_run(unittest.defaultTestLoader.loadTestsFromTestCase(Independent), "INDEPENDENT8")
    save("AFFECTED_EVIDENCE.json", EVENTS)
    after = snapshot(verify())
    save("SOURCEHASH_FINAL_REVIEW_AFTER.json", after)
    assert before == after
    assert not AUDIT["external_attempts"] and not AUDIT["outside_write_attempts"]
    result = dict(author=author, main_stager=stager, independent=independent, audit=AUDIT, sources_unchanged=True,
                  real_publication=False, actual_generation_bound=False, python=sys.version)
    save("FINAL_TEST_RESULT.json", result)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(not all(r["passed"] for r in (author, stager, independent)))
