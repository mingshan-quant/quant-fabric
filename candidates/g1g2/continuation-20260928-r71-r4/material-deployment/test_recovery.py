#!/usr/bin/env python3
"""Focused F1/F2 evidence, not material-contract or live-consumer acceptance.

python3 -I -B test_recovery.py --output-dir /absolute/NEW-child-of-this-directory
The suite and real tool children inherit one macOS sandbox: no networking and
writes only inside the new output directory. No nested sandbox or Linux shim.
Tools are copied exactly; only in-memory fault hooks and an empty-xattr fixture
are installed. Real CLI, SiteGate (synthetic receipts), flock, file identities,
rename, link, fsync, and os._exit are exercised. No material module is executed.
"""
import argparse
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import traceback

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BUNDLE = HERE.parents[1]
R3 = BUNDLE / "continuation-20260928-r71-r3/material-deployment"
TOOL_NAMES = ("deploy_material.py", "rollback_material.py", "probe_material.py")
R3_PINS = dict(zip(TOOL_NAMES, (
    "7f8bba726ddbfb9ca53953eeffc4aba8ba1edfa51b23f41c171a6ce3b3e7e724",
    "266affaaf9a1a021baa5ecda0a9cd3ce1f374b153fa7c44b3fcd9d74cf130bb4",
    "a8a42287a26a69e956ac63d539d5c5ef4b1980c593ce960055aca590693d7459",
)))
PROFILE = '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath (param "OUTPUT")))'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {str(p.relative_to(root)): {"sha256": digest(p), "bytes": p.stat().st_size}
            for p in sorted(root.rglob("*")) if p.is_file()}


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def tool_child(args, cli):
    sys.path.insert(0, str(Path(args.tools)))
    import deploy_material as D
    import rollback_material as R

    def audit(event, values):
        if event.startswith(("socket.", "subprocess.", "ctypes.")) or event in {
                "os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "os.spawn"}:
            raise PermissionError("test_external_operation_denied:" + event)
    sys.addaudithook(audit)
    D.os.listxattr = lambda path: []  # Explicit Mac fixture; production unchanged.
    trace = Path(args.trace)
    root = Path(cli[cli.index("--root") + 1])
    txn = Path(cli[cli.index("--transaction-dir") + 1])
    target_dir = root / "10_scripts"
    marker = "rolled-back.json" if args.operation == "rollback" else "installed.json"
    active_dir, switches = None, 0

    def event(kind, **values):
        with trace.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(event=kind, pid=os.getpid(), **values), sort_keys=True) + "\n")

    real_dir, real_fsync = D.fsync_dir, D.os.fsync
    def fsync(fd):
        if not stat.S_ISDIR(os.fstat(fd).st_mode):
            return real_fsync(fd)
        assert active_dir is not None
        event("fsync_attempt", path=str(active_dir))
        selected = (active_dir == target_dir if args.fault.endswith("target")
                    else active_dir.parent == txn and active_dir.name.startswith(("stage", "restore")))
        if args.fault.startswith("fail-") and selected and (
                not args.fault.startswith("fail-last-") or switches == len(D.NAMES)):
            event("fsync_error", path=str(active_dir), errno=errno.EIO, injected=True)
            raise OSError(errno.EIO, "injected_directory_fsync_failure", str(active_dir))
        real_fsync(fd)
        event("fsync_ok", path=str(active_dir))

    def fsync_dir(path):
        nonlocal active_dir
        previous, active_dir = active_dir, Path(path)
        try:
            return real_dir(path)
        finally:
            active_dir = previous
    D.os.fsync, D.fsync_dir = fsync, fsync_dir

    real_replace, real_rename, real_link = D.os.replace, D.os.rename, D.os.link
    def replace(source, target, *extra, **options):
        nonlocal switches
        real_replace(source, target, *extra, **options)
        if Path(target).parent == target_dir and Path(target).name in D.NAMES:
            switches += 1
            event("source_rename", source=str(source), target=str(target), count=switches)
            if args.fault == "rename-" + str(switches):
                event("process_exit", code=91, boundary="immediately_after_real_source_replace")
                os._exit(91)

    def rename(source, target, *extra, **options):
        name = Path(target).name
        if args.fault == "publish-before:" + name:
            event("process_exit", code=92, boundary="before_real_intent_rename", temporary=str(source))
            os._exit(92)
        real_rename(source, target, *extra, **options)
        event("publication_rename", source=str(source), target=str(target))
        if args.fault == "publish-after:" + name:
            event("process_exit", code=94, boundary="immediately_after_real_publication_rename")
            os._exit(94)

    def link(source, target, *extra, **options):
        real_link(source, target, *extra, **options)
        event("hardlink", source=str(source), target=str(target))
        if args.fault == "link-after:" + Path(target).name:
            event("process_exit", code=93, boundary="after_real_link_before_temporary_unlink")
            os._exit(93)
    D.os.replace, D.os.rename, D.os.link = replace, rename, link

    real_write, real_freeze = D.write_new, D.freeze_json
    def write_new(path, raw, metadata=None):
        result = real_write(path, raw, metadata)
        if path.name.startswith(".rollback-intent.json."):
            saved = path.parent / "rollback-intent.json"
            if args.fault == "temporary-foreign-link":
                real_link(path, path.parent / "foreign-temporary-link")
                event("foreign_injected", injection="temporary_hardlink", temporary=str(path))
            elif args.fault.startswith("appear-"):
                other = path.parent / "foreign-publication-target"
                if args.fault == "appear-file":
                    saved.write_bytes(b"foreign intent must not be replaced\n")
                elif args.fault == "appear-symlink":
                    saved.symlink_to(other)
                elif args.fault == "appear-link":
                    other.write_bytes(b"foreign hardlink must not be replaced\n")
                    real_link(other, saved)
                else:
                    raise AssertionError("unknown appearance injection")
                event("foreign_injected", injection=args.fault, target=str(saved))
        return result

    def freeze(path, value):
        event("freeze_begin", path=str(path), completion=path.name == marker)
        result = real_freeze(path, value)
        event("freeze_done", path=str(path))
        return result
    D.write_new, D.freeze_json = write_new, freeze
    event("tool_start", fault=args.fault, operation=args.operation,
          deploy_sha256=digest(Path(args.tools) / "deploy_material.py"))
    sys.argv = [str(Path(args.tools) / (args.operation + "_material.py")), *cli]
    D.cli(R.rollback if args.operation == "rollback" else D.deploy, rollback=args.operation == "rollback")


def run_suite(output):
    sys.path.insert(0, str(HERE))
    import deploy_material as D

    original = inventory(R3)
    for name, expected in R3_PINS.items():
        assert digest(R3 / name) == expected, "r3 tool identity changed"
    assert original["manifest.json"]["sha256"] == "e06569dc826f28d40f5902bdd6baebc9e2af0edf2b3218211edf4328eb64a170"
    r3_manifest = json.loads((R3 / "manifest.json").read_bytes())
    assert all(original[name] == identity for name, identity in r3_manifest["artifacts"].items())
    tools = {version: output / "scratch" / version for version in ("r3", "r4")}
    for version, dest in tools.items():
        dest.mkdir(parents=True)
        for name in TOOL_NAMES:
            shutil.copyfile((R3 if version == "r3" else HERE) / name, dest / name)
    assert digest(tools["r4"] / "probe_material.py") == R3_PINS["probe_material.py"]
    inputs = {n: BUNDLE / ("fresh-source" if n in D.BASE else "fresh-dependencies") / "10_scripts" / n
              for n in D.BASE | D.DEPS}
    pins = {str(inputs[n]): h for n, h in (D.BASE | D.DEPS).items()}
    pins.update({str(BUNDLE / "research/candidate" / n): h for n, h in D.SOURCE.items()})
    pins[str(BUNDLE / "upgrade/research-review-successor-02.md")] = D.REVIEW_SHA
    pins[str(BUNDLE / "continuation-20260927-r71/hub-readback/governance/decision.json")] = D.GOVERNANCE_SHA
    assert all(digest(Path(p)) == h for p, h in pins.items())
    cases, commands, observations = [], [], {}

    def state(path):
        info = path.lstat()
        return dict(dev=info.st_dev, ino=info.st_ino, nlink=info.st_nlink, mode=stat.S_IMODE(info.st_mode),
                    uid=info.st_uid, gid=info.st_gid, size=info.st_size, mtime_ns=info.st_mtime_ns,
                    sha256=None if path.is_symlink() else digest(path),
                    symlink=os.readlink(path) if path.is_symlink() else None)

    def sources(fixture):
        return {n: state(fixture["root"] / "10_scripts" / n) for n in D.BASE | D.DEPS}

    def protected(fixture):
        root = fixture["root"]
        return {str(p.relative_to(root)): state(p) for p in [root / D.LOCK,
                root / "14_ledgers/business-sentinel", *[root / "10_scripts" / n for n in D.DEPS]]}

    def fixture(label, version="r4"):
        root = output / "scratch" / label
        (root / "10_scripts").mkdir(parents=True)
        (root / "14_ledgers").mkdir()
        (root / D.LOCK).write_bytes(b"fixture original supply lock\n")
        (root / "14_ledgers/business-sentinel").write_bytes(b"never rewind business state\n")
        for name, path in inputs.items():
            shutil.copyfile(path, root / "10_scripts" / name)
        value = dict(root=root, txn=tools[version] / ("txn-" + label), version=version)
        value["protected"] = protected(value)
        observations[label] = {"before": sources(value)}
        return value

    def operation(f, label, rollback=False, fault="none", expected=0):
        root, txn = f["root"], f["txn"]
        evidence = {}
        for name in D.EVIDENCE:
            path = root / (name + ".json")
            if not path.exists():
                write_json(path, dict(fixture_only=True, not_live_site_evidence=name))
            evidence[name] = dict(path=str(path), sha256=digest(path))
        lock, now = (root / D.LOCK).stat(), time.time_ns()
        proof = dict(schema_version="g1g2_material_drain_receipt_v1", root=str(root),
            maintenance_id="F1_F2_LOCAL_FIXTURE_" + root.name, observed_at_ns=now,
            valid_until_ns=now + 120_000_000_000,
            lock=dict(path=str(root / D.LOCK), dev=lock.st_dev, ino=lock.st_ino),
            source_paths={n: str(root / "10_scripts" / n) for n in D.BASE | D.DEPS},
            source_hashes={n: row["sha256"] for n, row in sources(f).items()},
            consumer_scope=["synthetic-bounded-consumer-fixture"], entrypoints_paused=True,
            cached_consumers_drained=True, pause_release="EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE",
            inflight=[], exited_pids=[], evidence=evidence)
        proof_path = output / (label + ".drain.json")
        write_json(proof_path, proof)
        trace = output / (label + ".trace.jsonl")
        cli = ["--root", str(root), "--transaction-dir", str(txn),
               "--maintenance-id", proof["maintenance_id"], "--quiescence-proof", str(proof_path),
               "--proof-sha256", digest(proof_path)]
        if not rollback:
            cli += ["--bundle-root", str(BUNDLE)]
        argv = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--tool-child",
                "--tools", str(tools[f["version"]]), "--operation", "rollback" if rollback else "deploy",
                "--fault", fault, "--trace", str(trace), "--", *cli]
        result = subprocess.run(argv, capture_output=True, timeout=45, check=False)
        (output / (label + ".stdout")).write_bytes(result.stdout)
        (output / (label + ".stderr")).write_bytes(result.stderr)
        commands.append(dict(label=label, argv=argv, exit_code=result.returncode, expected_exit_code=expected,
                             stdout=label + ".stdout", stderr=label + ".stderr", trace=trace.name,
                             drain_receipt=proof_path.name))
        assert result.returncode == expected, label + ": unexpected exit " + str(result.returncode)
        assert protected(f) == f["protected"], label + ": lock/dependency/business mutation"
        rows = [json.loads(line) for line in trace.read_text().splitlines()]
        value = json.loads(result.stdout) if result.stdout else None
        if expected == 0:
            assert value["status"] == ("CODE_ROLLED_BACK_ONLY" if rollback else "INSTALLED_NOT_ACCEPTED")
            assert value["keep_entrypoint_fence"] is True
        if expected == 2:
            assert value["status"] == "BLOCKED_OR_RECOVERY_REQUIRED" and value["keep_entrypoint_fence"] is True
        return value, rows

    def dirs(rows):
        return {r["path"] for r in rows if r["event"] == "fsync_ok"}

    def renames(rows):
        return [r for r in rows if r["event"] == "source_rename"]

    def expected_barriers(f, rollback):
        stage = (json.loads((f["txn"] / "rollback-intent.json").read_bytes())["stage_dir"]
                 if rollback else "stage")
        return {str(f["root"] / "10_scripts"), str(f["txn"] / stage)}

    def completion_barriers(f, rollback, rows):
        marker = f["txn"] / ("rolled-back.json" if rollback else "installed.json")
        index = next(i for i, r in enumerate(rows) if r["event"] == "freeze_begin" and r["path"] == str(marker))
        assert expected_barriers(f, rollback) <= dirs(rows[:index]), "missing pre-completion directory barriers"
        assert str(f["txn"]) in dirs(rows[index:]), "completion publication barrier missing"

    def final_hashes(f, rollback):
        assert {n: row["sha256"] for n, row in sources(f).items()} == (D.BASE if rollback else D.SOURCE) | D.DEPS

    def make_started(label, rollback, version="r4"):
        f = fixture(label, version)
        if rollback:
            operation(f, label + "-install")
        return f

    def last_rename(label, rollback, version="r4"):
        f = make_started(label, rollback, version)
        _, crash = operation(f, label + "-exit", rollback, "rename-3", 91)
        assert len(renames(crash)) == 3 and crash[-1]["code"] == 91
        final_hashes(f, rollback)
        before = sources(f)
        _, rows = operation(f, label + "-retry", rollback)
        assert not renames(rows) and sources(f) == before
        if version == "r3":
            assert not (expected_barriers(f, rollback) & dirs(rows))
        else:
            completion_barriers(f, rollback, rows)
            _, repeated = operation(f, label + "-repeat", rollback)
            completion_barriers(f, rollback, repeated)
            assert not renames(repeated) and sources(f) == before
        observations[label]["final"] = sources(f)
        return dict(exit_code=91, recovery_barriers_present=version == "r4", source_repeated_mutations=0)

    def fsync_failure(label, rollback, directory):
        f = make_started(label, rollback)
        marker = f["txn"] / ("rolled-back.json" if rollback else "installed.json")
        result, rows = operation(f, label + "-initial-error", rollback, "fail-last-" + directory, 2)
        assert len(renames(rows)) == 3 and "injected_directory_fsync_failure" in result["error"]
        assert not marker.exists()
        final_hashes(f, rollback)
        before = sources(f)
        for i in (1, 2):
            result, rows = operation(f, label + "-persistent-" + str(i), rollback, "fail-" + directory, 2)
            assert "injected_directory_fsync_failure" in result["error"] and not renames(rows)
            assert any(r["event"] == "fsync_error" for r in rows) and not marker.exists()
            assert not any(r["event"] == "freeze_begin" and r["completion"] for r in rows)
            assert sources(f) == before
        _, recovered = operation(f, label + "-cleared", rollback)
        completion_barriers(f, rollback, recovered)
        assert sources(f) == before and not renames(recovered)
        saved_marker = state(marker)
        operation(f, label + "-completed-but-fsync-fails", rollback, "fail-" + directory, 2)
        assert state(marker) == saved_marker and sources(f) == before
        observations[label]["final"] = before
        return dict(last_rename_followed_by_EIO=True, persistent_retry_exit_codes=[2, 2],
                    only_cleared_fault_succeeds=True, existing_marker_does_not_bypass_barriers=True)

    def intent_exit(label, rollback, timing):
        f = make_started(label, rollback)
        intent = f["txn"] / ("rollback-intent.json" if rollback else "deploy-intent.json")
        before = sources(f)
        expected = 92 if timing == "before" else 94
        _, rows = operation(f, label + "-exit", rollback, "publish-" + timing + ":" + intent.name, expected)
        assert not renames(rows) and sources(f) == before
        temporaries = list(f["txn"].glob("." + intent.name + ".*"))
        if timing == "before":
            assert not intent.exists() and len(temporaries) == 1 and temporaries[0].stat().st_nlink == 1
            saved = {str(p): state(p) for p in [temporaries[0], *list((f["txn"] / ("restore" if rollback else "stage")).iterdir())]}
            if not rollback:
                value, retry = operation(f, label + "-blocked", expected=2)
                assert "incomplete_prepare_no_switch_permitted_use_new_transaction" in value["error"]
                assert not renames(retry) and sources(f) == before
                assert all(state(Path(p)) == s for p, s in saved.items())
                return dict(exit_code=92, unpublished_deploy_blocks_without_source_mutation=True)
        else:
            assert intent.stat().st_nlink == 1 and not temporaries
            saved_intent = state(intent)
        _, retry = operation(f, label + "-retry", rollback)
        assert len(renames(retry)) == 3
        first = next(i for i, r in enumerate(retry) if r["event"] == "source_rename")
        assert str(f["txn"]) in dirs(retry[:first]), "intent not persisted before source switch"
        if not rollback:
            assert str(f["txn"].parent) in dirs(retry[:first])
        completion_barriers(f, rollback, retry)
        final_hashes(f, rollback)
        if timing == "before":
            assert all(state(Path(p)) == s for p, s in saved.items())
            assert json.loads(intent.read_bytes())["stage_dir"] != "restore"
        else:
            assert state(intent) == saved_intent
        return dict(exit_code=expected, published_intent_single_link=True, retry_completed=True,
                    abandoned_prepublication_files_preserved=timing == "before")

    def marker_exit(label, rollback):
        f = make_started(label, rollback)
        marker = f["txn"] / ("rolled-back.json" if rollback else "installed.json")
        operation(f, label + "-exit", rollback, "publish-after:" + marker.name, 94)
        assert marker.stat().st_nlink == 1
        before, marker_before = sources(f), state(marker)
        _, rows = operation(f, label + "-retry", rollback)
        completion_barriers(f, rollback, rows)
        assert not renames(rows) and sources(f) == before and state(marker) == marker_before
        return dict(exit_code=94, existing_marker_and_both_rename_directories_fsynced=True)

    def r3_link_window(label):
        f = make_started(label, True, "r3")
        before = sources(f)
        operation(f, label + "-exit", True, "link-after:rollback-intent.json", 93)
        intent = f["txn"] / "rollback-intent.json"
        temporary, = list(f["txn"].glob(".rollback-intent.json.*"))
        assert state(intent) == state(temporary) and intent.stat().st_nlink == 2
        for i in (1, 2):
            value, rows = operation(f, label + "-blocked-" + str(i), True, expected=2)
            assert "not_bounded_regular_single_link" in value["error"]
            assert not renames(rows) and sources(f) == before
        return dict(exit_code=93, original_defect_reproduced=True, retry_exit_codes=[2, 2])

    def foreign_intent(label, rollback):
        f = make_started(label, rollback)
        name = "rollback-intent.json" if rollback else "deploy-intent.json"
        operation(f, label + "-exit", rollback, "publish-after:" + name, 94)
        intent = f["txn"] / name
        # Deliberately looks like an owned temporary; names alone confer no trust.
        other = f["txn"] / ("." + name + ".0123456789abcdef")
        os.link(intent, other)
        saved, before = state(intent), sources(f)
        for i in (1, 2):
            value, rows = operation(f, label + "-blocked-" + str(i), rollback, expected=2)
            assert "not_bounded_regular_single_link" in value["error"] and not renames(rows)
            assert state(intent) == state(other) == saved and sources(f) == before
        return dict(foreign_two_link_intent_preserved=True, retry_exit_codes=[2, 2])

    def foreign_file(label, rollback, where, kind):
        f = make_started(label, rollback)
        operation(f, label + "-exit", rollback, "rename-1" if where == "stage" else "rename-3", 91)
        if where == "stage":
            stage = (json.loads((f["txn"] / "rollback-intent.json").read_bytes())["stage_dir"] if rollback else "stage")
            remaining = [f["txn"] / stage / n for n in (sorted(D.NAMES) if rollback else D.NAMES)
                         if (f["txn"] / stage / n).exists()]
            assert len(remaining) == 2
            path = remaining[0]
        else:
            path = f["root"] / "10_scripts" / D.NAMES[0]
        other = path.with_suffix(".foreign")
        old = state(path)
        if kind == "link":
            os.link(path, other)
        else:
            shutil.copyfile(path, other)
            os.chmod(other, old["mode"])
            os.utime(other, ns=(old["mtime_ns"], old["mtime_ns"]))
            os.replace(other, path)
            assert state(path)["ino"] != old["ino"] and state(path)["sha256"] == old["sha256"]
        saved, before = state(path), sources(f)
        value, rows = operation(f, label + "-blocked", rollback, expected=2)
        assert ("not_bounded_regular_single_link" if kind == "link" else "foreign_or_changed_state") in value["error"]
        assert state(path) == saved and sources(f) == before and not renames(rows)
        if kind == "link":
            assert state(other) == saved
        return dict(foreign_state_preserved=True, target=where, mutation=kind, subsequent_source_renames=0)

    def publication_conflict(label, kind):
        f = make_started(label, True)
        before = sources(f)
        value, rows = operation(f, label + "-blocked", True, "appear-" + kind, 2)
        assert "frozen_path_appeared" in value["error"] and not renames(rows)
        assert sources(f) == before
        intent = f["txn"] / "rollback-intent.json"
        temporary, = list(f["txn"].glob(".rollback-intent.json.*"))
        assert temporary.stat().st_nlink == 1
        if kind == "symlink":
            assert intent.is_symlink() and not intent.exists()
        elif kind == "link":
            assert intent.stat().st_nlink == 2 and intent.read_bytes() == b"foreign hardlink must not be replaced\n"
        else:
            assert intent.read_bytes() == b"foreign intent must not be replaced\n"
        return dict(observed_destination_never_overwritten=True, kind=kind, temporary_preserved=True)

    def temporary_link(label):
        f = make_started(label, True)
        before = sources(f)
        value, rows = operation(f, label + "-blocked", True, "temporary-foreign-link", 2)
        assert "not_bounded_regular_single_link" in value["error"] and not renames(rows)
        assert sources(f) == before and not (f["txn"] / "rollback-intent.json").exists()
        temporary, = list(f["txn"].glob(".rollback-intent.json.*"))
        assert state(temporary) == state(f["txn"] / "foreign-temporary-link") and temporary.stat().st_nlink == 2
        return dict(temporary_link_rejected_before_publication=True, foreign_link_preserved=True)

    def check(label, callback, *args):
        try:
            detail = callback(label, *args)
        except Exception:
            cases.append(dict(name=label, passed=False, error=traceback.format_exc()))
        else:
            cases.append(dict(name=label, passed=True, detail=detail))
        print(json.dumps(cases[-1], sort_keys=True), flush=True)

    try:
        for rollback in (False, True):
            operation_name = "rollback" if rollback else "deploy"
            check("r3-" + operation_name + "-last-rename-control", last_rename, rollback, "r3")
        check("r3-intent-link-window-control", r3_link_window)
        for rollback in (False, True):
            prefix = "r4-" + ("rollback" if rollback else "deploy")
            check(prefix + "-last-rename", last_rename, rollback)
            for directory in ("target", "stage"):
                check(prefix + "-fsync-" + directory, fsync_failure, rollback, directory)
            for timing in ("before", "after"):
                check(prefix + "-intent-" + timing, intent_exit, rollback, timing)
            check(prefix + "-completion-publication", marker_exit, rollback)
            check(prefix + "-foreign-intent-link", foreign_intent, rollback)
            for where in ("source", "stage"):
                for kind in ("inode", "link"):
                    check(prefix + "-foreign-" + where + "-" + kind, foreign_file, rollback, where, kind)
        for kind in ("file", "symlink", "link"):
            check("r4-publication-appeared-" + kind, publication_conflict, kind)
        check("r4-publication-temporary-link", temporary_link)
        assert inventory(R3) == original, "frozen r3 bytes changed"
        assert all(digest(Path(p)) == h for p, h in pins.items()), "frozen material input changed"
        assert all(digest(dest / n) == digest((R3 if v == "r3" else HERE) / n)
                   for v, dest in tools.items() for n in TOOL_NAMES), "copied tool changed"
    finally:
        write_json(output / "state-observations.json", observations)
        write_json(output / "frozen-r3-inventory.json", original)
        shutil.rmtree(output / "scratch")
    value = dict(schema_version="g1g2_material_recovery_f1_f2_tests_v1", role="BUILDER_NOT_ACCEPTOR",
        at_utc=datetime.now(timezone.utc).isoformat(), cases=cases, commands=commands,
        status="FOCUSED_LOCAL_TESTS_PASSED" if all(c["passed"] for c in cases) else "FOCUSED_LOCAL_TESTS_FAILED",
        all_test_assertions_passed=all(c["passed"] for c in cases),
        r3_defect_control_groups=3, r4_regression_groups=len(cases) - 3,
        tool_hashes={n: digest(HERE / n) for n in TOOL_NAMES}, r3_tool_hashes=R3_PINS,
        test_source_sha256=digest(Path(__file__)), fixed_input_hashes=pins,
        frozen_r3_file_count=len(original), frozen_r3_unchanged=True,
        isolation=dict(os="macOS sandbox-exec", profile=PROFILE, inherited_by_tool_children=True,
            writes="NEW_OUTPUT_DIRECTORY_ONLY", network="DENIED_BY_OS_NO_NETWORK_PROBES",
            tool_audit="socket, subprocess, ctypes, spawn, exec and fork denied",
            real_cli_sitegate_flock_fsync_rename_link_process_exit=True,
            empty_xattrs_simulated=True, drain_receipts="SYNTHETIC_NOT_LIVE_SITE_PROOF"),
        fault_model="Real process exits and injected EIO at os.fsync on a directory; not host power loss",
        full_material_contracts_rerun=False, probe_executed=False, production_allowed=False,
        hub_access=False, network_calls=0, model_calls=0, agent_calls=0, external_sends=0,
        production_writes=False, acceptance=False,
        unproven=["Power-loss behavior", "Linux execution", "Actual consumer drain/cache retirement",
                  "Hub operation and transport", "Independent Gibbs review", "Mission acceptance"])
    write_json(output / "receipt.json", value)
    return 0 if value["all_test_assertions_passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir")
    parser.add_argument("--suite-child", action="store_true")
    parser.add_argument("--tool-child", action="store_true")
    parser.add_argument("--tools")
    parser.add_argument("--operation", choices=("deploy", "rollback"))
    parser.add_argument("--fault", default="none")
    parser.add_argument("--trace")
    args, cli = parser.parse_known_args()
    if args.tool_child:
        assert cli and cli[0] == "--"
        return tool_child(args, cli[1:])
    assert not cli and args.output_dir
    output = Path(args.output_dir)
    assert output.is_absolute() and output.parent.resolve() == HERE and output.name not in ("", ".", "..")
    if args.suite_child:
        return run_suite(output)
    assert sys.platform == "darwin" and shutil.which("sandbox-exec"), "current Mac sandbox required; no fallback"
    output.mkdir()
    argv = ["/usr/bin/sandbox-exec", "-D", "OUTPUT=" + str(output), "-p", PROFILE,
            sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--suite-child", "--output-dir", str(output)]
    result = subprocess.run(argv, capture_output=True, timeout=240, check=False,
        env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "PYTHONDONTWRITEBYTECODE": "1"})
    (output / "runner.stdout").write_bytes(result.stdout)
    (output / "runner.stderr").write_bytes(result.stderr)
    write_json(output / "invocation.json", dict(argv=argv, exit_code=result.returncode, os_sandbox=PROFILE))
    print(json.dumps(dict(output_dir=str(output), exit_code=result.returncode, production_allowed=False)))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
