"""Fixed FT export review only. No engine, native codecs, transport or task run."""
import ast
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

OUT = Path(__file__).resolve().parent
B = OUT.parent
C = B / "storage-ft-fixed-output-r1"
AUDIT = {"external_attempts": [], "outside_write_attempts": [], "local_write_events": 0}
EVENTS = {}


def audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.fork", "os.posix_spawn", "os.exec", "pty.spawn"}:
        AUDIT["external_attempts"].append(event)
        raise AssertionError("external operation forbidden")
    targets = []
    if event == "open":
        path, mode, flags = args
        if isinstance(path, int):
            return
        if (mode and any(c in mode for c in "wax+")) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            targets.append(path)
    elif event in {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.utime", "os.truncate"}:
        if not isinstance(args[0], int):
            targets.append(args[0])
    elif event in {"os.rename", "os.link", "os.symlink"}:
        targets.extend(args[:2])
    for value in targets:
        path = Path(os.fsdecode(value))
        dir_fd = args[-1] if event in {"os.remove", "os.rmdir"} else None
        if not path.is_absolute() and isinstance(dir_fd, int) and dir_fd >= 0:
            continue
        # Inspect the parent separately so unlinking a local test symlink is local.
        path = path.parent.resolve() / path.name
        if path != OUT and OUT not in path.parents:
            AUDIT["outside_write_attempts"].append({"event": event, "path": str(path)})
            raise AssertionError("write outside independent review")
        AUDIT["local_write_events"] += 1


sys.addaudithook(audit)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(name, value):
    with (OUT / name).open("x", encoding="utf-8") as stream:
        stream.write(value if isinstance(value, str) else json.dumps(value, indent=2, sort_keys=True) + "\n")


def verify_sources():
    raw = (C / "MANIFEST.json").read_bytes()
    assert sha(raw) == "01479a5313500592bcd46a00cddcd67a94e4140427840213d7bd2e9455788b83"
    manifest = json.loads(raw)
    assert manifest["file_count"] == len(manifest["files"]) == 21
    assert sum(row["bytes"] for row in manifest["files"]) == manifest["total_bytes"] == 188591
    paths = {C / "MANIFEST.json"}
    facts = json.loads((C / "FIXED_INPUT_FACTS.json").read_bytes())
    for row in manifest["files"] + facts["references_not_copies"] + facts["unchanged_predecessors"]:
        path = B / row["path"]
        raw = path.read_bytes()
        assert not path.is_symlink()
        assert len(raw) == row["bytes"] and sha(raw) == row["sha256"], str(path)
        paths.add(path)
    assert sha((C / "candidate/fixed_export.py").read_bytes()) == "778b2b7302b76d53fdf12e8fd848ad51dd75c59fc61a0c8f8e75d24e71424759"
    return paths


def snapshot(paths):
    return [{"path": str(p.relative_to(B)), "bytes": p.stat().st_size, "sha256": sha(p.read_bytes()),
             "mode": p.stat().st_mode, "mtime_ns": p.stat().st_mtime_ns} for p in sorted(paths)]


def directory_files(root):
    return {p.name: {"bytes": p.stat().st_size, "sha256": sha(p.read_bytes())}
            for p in sorted(root.iterdir()) if p.is_file()}


def load_author():
    spec = importlib.util.spec_from_file_location("original_author_fixture", C / "test_fixed_export.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    fixture_root = OUT / "author-fixtures"
    fixture_root.mkdir()
    module.HERE = fixture_root
    return module


def case(name):
    root = OUT / "cases" / name
    root.mkdir(parents=True)
    output = root / "out"
    output.mkdir()
    strategy = root / (F.STRATEGY_NAME + ".py")
    strategy.write_bytes(A.STRATEGY)
    original = A.original_body()
    cfg = dict(exportdirectory=output, export="trades", backtest_cache="none", strategy=F.STRATEGY_NAME,
               timeframe="1h", timerange="20250601-20260712", max_open_trades=1,
               exchange={"pair_whitelist": ["BTC/USDT:USDT"]}, original_config={"fixture": "public-only"}, runmode="backtest")
    stats = {"metadata": {"fixture": True}, "strategy": {F.STRATEGY_NAME: {"trades": [], "profit": -1.25}}, "strategy_comparison": []}
    kwargs = dict(strategy_files={F.STRATEGY_NAME: str(strategy)}, market_change_data=A.Frame(b"MARKET_FEATHER_SHIM"),
                  wallet_summary={F.STRATEGY_NAME: A.Frame(b"WALLET_FEATHER_SHIM")}, analysis_results={})
    boundary = F.FixedExport(A.TASK, A.MANIFEST, A.INPUT_SHA, output, strategy)
    return SimpleNamespace(root=root, out=output, strategy=strategy, original=original, config=cfg,
                           stats=stats, kw=kwargs, boundary=boundary)


def run(x, appendix="2026-10-10_06-00-00"):
    return x.boundary.run(x.original, x.config, x.stats, appendix, **x.kw)


def restart(x, task=None, appendix="2026-10-10_06-00-01"):
    task = A.TASK if task is None else task
    digest = F.sha(F.encoded({"task_type": task["task_type"], "params": task["params"]}))
    boundary = F.FixedExport(task, A.MANIFEST, digest, x.out, x.strategy)
    return boundary.run(x.original, x.config, x.stats, appendix, **x.kw)


class IndependentTests(unittest.TestCase):
    def test_01_original_members_and_numerical_semantics_are_preserved(self):
        x = case("01-original-equivalence")
        x.stats["strategy"][F.STRATEGY_NAME]["trades"] = [{"id": i, "profit_abs": -0.125, "tag": "\u4e2d\u6587"} for i in range(1001)]
        x.stats["metadata"].update(public_note="line1\nline2", count=1001)
        before = deepcopy(x.stats)
        gold = x.root / "gold"
        gold.mkdir()
        expected = x.original(dict(x.config, exportdirectory=gold), x.stats, "2026-10-10_06-00-00", **x.kw)
        actual = run(x)
        with zipfile.ZipFile(expected) as a, zipfile.ZipFile(actual) as b:
            self.assertEqual(a.namelist(), b.namelist())
            self.assertEqual(len(b.infolist()), 5)
            self.assertIsNone(b.testzip())
            members = []
            for name in a.namelist():
                self.assertEqual(a.read(name), b.read(name))
                members.append({"name": name, "bytes": len(b.read(name)), "sha256": sha(b.read(name))})
            stats_member = next(n for n in b.namelist() if n.endswith(".json") and not n.endswith("_config.json"))
            self.assertEqual(len(json.loads(b.read(stats_member))["strategy"][F.STRATEGY_NAME]["trades"]), 1001)
        for path in gold.glob("*.json"):
            self.assertEqual(path.read_bytes(), (x.out / path.name).read_bytes())
        self.assertEqual(before, x.stats)
        self.assertEqual(len(list(x.out.iterdir())), 5)
        EVENTS["member_equivalence"] = {"members": members, "files": directory_files(x.out),
            "native_codecs": False, "trades_preserved": 1001, "economic_acceptance": False}

    def test_02_exact_zip_boundary_including_final_central_directory_record(self):
        gold = case("02-gold-central-directory")
        archive = run(gold)
        raw = archive.read_bytes()
        self.assertEqual(raw[-22:-18], b"PK\x05\x06")
        limit = len(raw)
        exact = case("02-exact-zip-cap")
        with patch.object(F, "ZIP_LIMIT", limit):
            self.assertEqual(run(exact).stat().st_size, limit)
        fail = case("02-one-byte-before-EOCD")
        writes = []
        original_write = F.LimitedBytes.write
        def watch(buf, data):
            if buf.limit == limit - 1:
                writes.append({"position": buf.tell(), "bytes": len(data), "signature": bytes(data[:4]).hex()})
            return original_write(buf, data)
        with patch.object(F, "ZIP_LIMIT", limit - 1), patch.object(F.LimitedBytes, "write", watch):
            with self.assertRaisesRegex(F.Held, "^EXPORT_BYTE_LIMIT$"):
                run(fail)
        self.assertFalse(list(fail.out.glob("*.zip")))
        self.assertEqual(writes[-1]["signature"], "504b0506")
        self.assertGreater(writes[-1]["position"] + writes[-1]["bytes"], limit - 1)
        self.assertFalse(json.loads((fail.out / ".qf-fixed-export.result").read_bytes())["complete_result_preserved"])
        with self.assertRaisesRegex(F.Held, "^EXPORT_NO_AUTOMATIC_REPLAY$"):
            restart(fail)
        EVENTS["central_directory"] = {"exact_zip_bytes": limit, "failure_cap": limit - 1, "last_sink_write": writes[-1],
                                        "failed_attempt_files": directory_files(fail.out)}

    def test_03_metadata_utf8_cap_and_seek_buffer_limits(self):
        x = case("03-utf8-metadata")
        x.stats["metadata"] = {"note": "\u4e2d\u6587"}
        native_shim = x.original.__globals__["orjson"]
        dumped = json.dumps(x.stats["metadata"], ensure_ascii=False, separators=(",", ":")).encode()
        # Only this explicit JSON shim changes; the original serializer body remains.
        with patch.object(native_shim, "dumps", side_effect=lambda v, **kw: json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode()), patch.object(F, "META_LIMIT", len(dumped) - 1):
            with self.assertRaisesRegex(F.Held, "^EXPORT_BYTE_LIMIT$"):
                run(x)
        self.assertEqual(set(directory_files(x.out)), {".qf-fixed-export.intent", ".qf-fixed-export.result"})
        buf = F.LimitedBytes(16)
        buf.seek(15)
        buf.write(b"x")
        self.assertEqual(len(buf.getvalue()), 16)
        for action in [lambda: buf.write(b"y"), lambda: buf.seek(1, 2), lambda: buf.seek(-17, 2), lambda: buf.truncate(17)]:
            with self.assertRaises(F.Held):
                action()
        self.assertEqual(len(buf.getvalue()), 16)

    def test_04_recomputed_digest_does_not_expand_fixed_market_or_inputs(self):
        x = case("04-fixed-input-negatives")
        for key, value in [("timeframe", "5m"), ("timerange", "20250601-20260713"), ("pairs", ["ETH/USDT:USDT"]),
                           ("freqtrade_version", "2026.9"), ("max_open_trades", 2), ("feature_sidecars", ["other"]),
                           ("auto_download_missing_data", True), ("backtest_cache_policy", "day")]:
            task = deepcopy(A.TASK)
            task["params"][key] = value
            digest = sha(F.encoded({"task_type": task["task_type"], "params": task["params"]}))
            with self.subTest(key=key), self.assertRaisesRegex(F.Held, "^FIXED_MARKET_SCOPE$"):
                F.FixedExport(task, A.MANIFEST, digest, x.out, x.strategy)
        for mutation in ("row_count", "byte_size", "sha256", "duplicate", "extra"):
            manifest = json.loads(A.MANIFEST)
            if mutation == "duplicate":
                manifest["components"][1] = deepcopy(manifest["components"][0])
            elif mutation == "extra":
                manifest["components"].append(deepcopy(manifest["components"][0]))
            else:
                manifest["components"][0][mutation] = "0" * 64 if mutation == "sha256" else 1
            raw = F.encoded(manifest)
            task = deepcopy(A.TASK)
            task["params"]["research_input_artifact"]["manifest_sha256"] = sha(raw)
            digest = sha(F.encoded({"task_type": task["task_type"], "params": task["params"]}))
            with self.subTest(mutation=mutation), self.assertRaisesRegex(F.Held, "^FIXED_INPUT_COMPONENTS$"):
                F.FixedExport(task, raw, digest, x.out, x.strategy)
        self.assertEqual(list(x.out.iterdir()), [])

    def test_05_input_member_bytes_match_real_selected_archive(self):
        manifest = json.loads(A.MANIFEST)
        ref = next(r for r in json.loads((C / "FIXED_INPUT_FACTS.json").read_bytes())["references_not_copies"]
                   if r["path"].endswith("-trial_v1.zip"))
        with zipfile.ZipFile(B / ref["path"]) as z:
            rows = []
            for component in manifest["components"]:
                data = z.read(component["artifact_path"])
                self.assertEqual(len(data), component["byte_size"])
                self.assertEqual(sha(data), component["sha256"])
                rows.append({"component": component["component"], "bytes": len(data), "sha256": sha(data)})
        self.assertEqual(sum(row["bytes"] for row in rows), 1308801)
        EVENTS["real_selected_members"] = rows

    def test_06_strategy_root_paths_sidecars_and_extra_members_rejected(self):
        x = case("06-path-boundary")
        bad = dict(x.config, exportdirectory=x.root)
        with self.assertRaisesRegex(F.Held, "^EXPORT_ROOT_CHANGED$"):
            x.boundary.run(x.original, bad, x.stats, "2026-10-10_06-00-00", **x.kw)
        self.assertEqual(list(x.out.iterdir()), [])
        os.link(x.strategy, x.root / "strategy-hardlink")
        with self.assertRaisesRegex(ValueError, "^checkpoint_hardlink_rejected$"):
            F.FixedExport(A.TASK, A.MANIFEST, A.INPUT_SHA, x.out, x.strategy)
        y = case("06-extra-wallet")
        y.kw["wallet_summary"]["OtherStrategy"] = A.Frame()
        with self.assertRaisesRegex(F.Held, "^WALLET_SCOPE$"):
            run(y)
        self.assertEqual(list(y.out.iterdir()), [])
        z = case("06-extra-strategy-input")
        z.kw["strategy_files"]["OtherStrategy"] = str(z.strategy)
        with self.assertRaisesRegex(F.Held, "^STRATEGY_FILES_SCOPE$"):
            run(z)
        self.assertEqual(list(z.out.iterdir()), [])

    def test_07_process_style_interrupts_retain_all_existing_bytes_and_refuse_restart(self):
        records = []
        class Interrupted(BaseException):
            pass
        for stage in ("intent", "metadata", "archive_partial", "latest", "result"):
            x = case("07-interrupt-" + stage)
            create = x.boundary._create
            def interrupted(path, raw, limit):
                if stage == "archive_partial" and path.suffix == ".zip":
                    with path.open("xb") as stream:
                        stream.write(raw[:19])
                        stream.flush()
                        os.fsync(stream.fileno())
                    raise Interrupted()
                create(path, raw, limit)
                matched = ((stage == "intent" and path.name == ".qf-fixed-export.intent")
                    or (stage == "metadata" and path.name.endswith(".meta.json"))
                    or (stage == "latest" and path.name == ".last_result.json")
                    or (stage == "result" and path.name == ".qf-fixed-export.result"))
                if matched:
                    raise Interrupted()
            with patch.object(x.boundary, "_create", side_effect=interrupted):
                with self.assertRaises(Interrupted):
                    run(x)
            before = directory_files(x.out)
            self.assertIn(".qf-fixed-export.intent", before)
            with self.assertRaisesRegex(F.Held, "^EXPORT_NO_AUTOMATIC_REPLAY$"):
                restart(x)
            self.assertEqual(before, directory_files(x.out))
            if stage == "archive_partial":
                self.assertEqual(next(v["bytes"] for k, v in before.items() if k.endswith(".zip")), 19)
            records.append({"stage": stage, "files": before, "restart_refused": True})
        EVENTS["interruptions"] = records

    def test_08_preexisting_files_no_overwrite_and_same_root_dedup(self):
        for kind in ("metadata", "archive", "latest"):
            x = case("08-preexisting-" + kind)
            generate = x.original.__globals__["_generate_filename"]
            names = {"archive": generate(x.out, "2026-10-10_06-00-00", ".zip"), "latest": x.out / ".last_result.json",
                     "metadata": x.original.__globals__["get_backtest_metadata_filename"](generate(x.out, "2026-10-10_06-00-00", ".json"))}
            names[kind].write_bytes(b"RETAIN_OLD_RISK")
            with self.assertRaisesRegex(F.Held, "^EXPORT_PREEXISTING_NO_REPLAY$"):
                run(x)
            self.assertEqual(names[kind].read_bytes(), b"RETAIN_OLD_RISK")
            before = directory_files(x.out)
            changed = deepcopy(A.TASK)
            changed["task_id"] = "synthetic-other-task-id"
            with self.assertRaisesRegex(F.Held, "^EXPORT_NO_AUTOMATIC_REPLAY$"):
                restart(x, task=changed)
            self.assertEqual(before, directory_files(x.out))

    def test_09_all_five_engine_source_pins_fail_before_hook_mutation(self):
        x = case("09-source-pins")
        engine = x.root / "engine"
        for name in F.ENGINE_PINS:
            target = engine / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((A.ENGINE / name).read_bytes())
        rows = []
        for name in F.ENGINE_PINS:
            target = engine / name
            raw = target.read_bytes()
            target.write_bytes(raw + b"\n# independent pin negative\n")
            backtesting = SimpleNamespace(store_backtest_results=x.original)
            storage = SimpleNamespace(__file__=str(engine / "optimize/optimize_reports/bt_storage.py"), store_backtest_results=x.original)
            with self.assertRaisesRegex(F.Held, "^ENGINE_SOURCE_PIN_CHANGED$"):
                F.install(backtesting, storage, x.boundary)
            self.assertIs(backtesting.store_backtest_results, x.original)
            rows.append({"path": name, "rejected_sha256": sha(target.read_bytes())})
            target.write_bytes(raw)
        EVENTS["source_pin_negatives"] = rows
        bt = SimpleNamespace(store_backtest_results=lambda: None)
        st = SimpleNamespace(__file__=str(engine / "optimize/optimize_reports/bt_storage.py"), store_backtest_results=x.original)
        with self.assertRaisesRegex(F.Held, "^EXPORT_HOOK_ALREADY_CHANGED$"):
            F.install(bt, st, x.boundary)

    def test_10_persistent_limits_and_no_ntfs_or_whole_task_qualification(self):
        self.assertEqual((F.ZIP_LIMIT, F.MEMBER_LIMIT, F.META_LIMIT, F.SMALL_LIMIT), (33554432, 33554432, 1048576, 4096))
        bound = F.data_file_bound()
        self.assertEqual(bound["logical_bytes"], 34615296)
        self.assertEqual(bound["files"], 5)
        self.assertIsNone(bound["allocated_file_data_bytes"])
        self.assertIsNone(bound["directory_metadata_bytes"])
        self.assertIsNone(bound["whole_task_bound"])
        self.assertFalse(bound["admission"])
        self.assertEqual(F.data_file_bound(4096)["allocated_file_data_bytes"], 34615296)
        for bad in (0, 511, 1000, True, 2**22):
            with self.assertRaisesRegex(F.Held, "^ALLOCATION_UNIT$"):
                F.data_file_bound(bad)
        EVENTS["bound"] = bound


def run_suite(suite, name):
    with (OUT / (name + "_OUTPUT.txt")).open("x", encoding="utf-8") as stream:
        with redirect_stdout(stream), redirect_stderr(stream):
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    value = dict(tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                 skipped=len(result.skipped), passed=result.wasSuccessful())
    save(name + "_RESULT.json", value)
    return value


if __name__ == "__main__":
    with (OUT / "RUN_OUTPUT.txt").open("x", encoding="utf-8") as stream:
        try:
            paths = verify_sources()
            before = snapshot(paths)
            save("SOURCEHASH_BEFORE.json", before)
            tmp = OUT / "tmp"
            tmp.mkdir()
            tempfile.tempdir = str(tmp.resolve())
            A = load_author()
            F = A.f
            author = run_suite(unittest.defaultTestLoader.loadTestsFromTestCase(A.FixedExportTests), "AUTHOR15")
            independent = run_suite(unittest.defaultTestLoader.loadTestsFromTestCase(IndependentTests), "INDEPENDENT10")
            save("COUNTEREXAMPLES.json", EVENTS)
            after = snapshot(verify_sources())
            save("SOURCEHASH_AFTER.json", after)
            assert before == after
            assert not AUDIT["external_attempts"] and not AUDIT["outside_write_attempts"]
            result = dict(author=author, independent=independent, audit=AUDIT, sources_unchanged=True,
                python=sys.version, executable=sys.executable, native_codecs=False, engine_run=False,
                Windows_execution=False, parent_carrier_executed=False)
            save("TEST_RESULT.json", result)
            stream.write(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result, sort_keys=True))
            raise SystemExit(not (author["passed"] and independent["passed"]))
        except Exception:
            traceback.print_exc(file=stream)
            raise
