#!/usr/bin/env python3
"""Reproducible local evidence. No Hub, model, production or helper-pin changes.

python3 -I -B test_material_deployment.py --output-dir /absolute/NEW-run-directory
The output directory must be an immediate child of this delivery directory.
Tool subprocess writes are OS-confined to that directory, network is OS-denied.
The trusted driver writes fixtures/results there; the probe uses its own stricter
read-only sandbox, since macOS forbids nesting sandbox-exec. Three exact tool
copies operate on fixed local sources. The ONLY platform simulation is an empty
Linux xattr list; SiteGate, CLI, flock, fsync, hashes, rename and crash exits are real.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
BUNDLE = HERE.parents[1]
TOOLS = {
    "deploy_material.py": "7f8bba726ddbfb9ca53953eeffc4aba8ba1edfa51b23f41c171a6ce3b3e7e724",
    "rollback_material.py": "266affaaf9a1a021baa5ecda0a9cd3ce1f374b153fa7c44b3fcd9d74cf130bb4",
    "probe_material.py": "a8a42287a26a69e956ac63d539d5c5ef4b1980c593ce960055aca590693d7459",
}
HUB_HELPER = "615c6256415870839f35a421892de85b32b6bbb0362b4e8a1f72a29b0f471c0f"
WRAPPER = r"""
import errno, os, runpy, socket, sys
from pathlib import Path
sys.dont_write_bytecode = True
with socket.socket() as sock:
    if sock.connect_ex(('127.0.0.1', 9)) not in (errno.EPERM, errno.EACCES):
        raise RuntimeError('OS network denial absent')
mode = sys.argv.pop(1)
script = sys.argv.pop(1)
sys.path.insert(0, str(Path(script).parent))
os.listxattr = lambda path: []  # Explicit platform fixture, never installed.
names = {'research_material_projection.py', 'research_development_supply_contract.py', 'research_development_supply.py'}
original = os.replace
count = 0
def replace(source, target, *args, **kwargs):
    global count
    original(source, target, *args, **kwargs)
    if Path(target).parent.name == '10_scripts' and Path(target).name in names:
        count += 1
        if mode == 'rename-' + str(count):
            os._exit(91)
os.replace = replace
import deploy_material as D
freeze = D.freeze_json
def interrupted(path, value):
    if mode == 'rollback-prepare' and path.name == 'rollback-intent.json':
        os._exit(92)
    return freeze(path, value)
D.freeze_json = interrupted
sys.argv[0] = script
runpy.run_path(script, run_name='__main__')
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def run_tests(output):
    if sys.platform != "darwin":
        raise RuntimeError("This evidence runner supports the current local Mac only; Linux is unverified")
    scratch = output / "scratch"
    scratch.mkdir()
    copied = scratch / "tools"
    copied.mkdir()
    for name, expected in TOOLS.items():
        if digest(HERE / name) != expected:
            raise RuntimeError("Frozen tool changed: " + name)
        (copied / name).write_bytes((HERE / name).read_bytes())
    sys.path.insert(0, str(copied))
    import deploy_material as D
    import probe_material as P
    prior = BUNDLE.parent / "economic-loop-ascent-20260919/continuation-01/r48-continuation/r55-successor-closure"
    sources = {name: BUNDLE / ("fresh-source" if name in D.BASE else "fresh-dependencies") / "10_scripts" / name
               for name in D.BASE | D.DEPS}
    for name in P.HELPERS:
        sources[name] = (BUNDLE / "fresh-report/10_scripts" / name if name == "artifact_rebind_template.py"
                         else prior / "build-r9/candidate" / name)
    sources["research_proposal_feasibility.py"] = HERE.parent / "hub-readback/research_proposal_feasibility.py"
    inputs = {str(path): digest(path) for path in sources.values()}
    for name, expected in (D.BASE | D.DEPS | P.HELPERS).items():
        if inputs[str(sources[name])] != expected:
            raise RuntimeError("Pinned local fixture changed: " + name)
    for name, expected in D.SOURCE.items():
        path = BUNDLE / "research/candidate" / name
        if digest(path) != expected:
            raise RuntimeError("Candidate changed: " + name)
        inputs[str(path)] = expected
    cases, commands, observations, limitations = [], [], {}, []

    def command(label, argv, expected=0):
        if Path(argv[3]).name != "probe_material.py":
            profile = '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath (param "OUTPUT")))'
            argv = ["/usr/bin/sandbox-exec", "-D", "OUTPUT=" + str(output), "-p", profile, *argv]
        result = subprocess.run(argv, capture_output=True, timeout=120, check=False)
        stdout, stderr = output / (label + ".stdout"), output / (label + ".stderr")
        stdout.write_bytes(result.stdout)
        stderr.write_bytes(result.stderr)
        commands.append(dict(label=label, argv=argv, exit_code=result.returncode,
                             expected_exit_code=expected, stdout=stdout.name, stderr=stderr.name))
        if result.returncode != expected:
            raise AssertionError(label + ": unexpected exit " + str(result.returncode))
        return json.loads(result.stdout) if result.stdout else None

    def fixture(label):
        root = scratch / label
        scripts = root / "10_scripts"
        scripts.mkdir(parents=True)
        (root / "14_ledgers").mkdir()
        (root / D.LOCK).write_bytes(b"fixture original runtime lock\n")
        for name, path in sources.items():
            (scripts / name).write_bytes(path.read_bytes())
        for name in ("allocation.json", "evidence.jsonl"):
            (root / "14_ledgers" / name).write_bytes(b"fixture business state must not change\n")
        return root, copied / ("txn-" + label)

    def state(root):
        return {name: D.read(root / "10_scripts" / name)[1] for name in D.BASE | D.DEPS}

    def receipt(root, label, change=None):
        # These files are explicitly synthetic read evidence, not Hub facts.
        evidence = {}
        for key in D.EVIDENCE:
            path = root / (key + ".json")
            if not path.exists():
                write_json(path, {"fixture_only": True, "not_site_evidence": key})
            evidence[key] = dict(path=str(path), sha256=digest(path))
        lock = (root / D.LOCK).stat()
        now = time.time_ns()
        value = dict(schema_version="g1g2_material_drain_receipt_v1", root=str(root),
            maintenance_id="LOCAL_TEST_ONLY_" + root.name, observed_at_ns=now,
            valid_until_ns=now + 120_000_000_000,
            lock=dict(path=str(root / D.LOCK), dev=lock.st_dev, ino=lock.st_ino),
            source_paths={n: str(root / "10_scripts" / n) for n in D.BASE | D.DEPS},
            source_hashes={n: info["sha256"] for n, info in state(root).items()},
            consumer_scope=["fixture-observer", "fixture-self-operating-daemon-ingestion"],
            entrypoints_paused=True, cached_consumers_drained=True,
            pause_release="EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE", inflight=[], exited_pids=[], evidence=evidence)
        if change:
            change(value)
        path = root / (label + ".receipt.json")
        write_json(path, value)
        return path, value

    def operation(root, txn, label, rollback=False, crash="none", expected=0, change=None):
        proof, value = receipt(root, label, change)
        argv = [sys.executable, "-I", "-B", "-c", WRAPPER, crash,
                str(copied / ("rollback_material.py" if rollback else "deploy_material.py")),
                "--root", str(root), "--transaction-dir", str(txn),
                "--maintenance-id", value["maintenance_id"], "--quiescence-proof", str(proof),
                "--proof-sha256", digest(proof)]
        if not rollback:
            argv += ["--bundle-root", str(BUNDLE)]
        return command(label, argv, expected)

    def probe(root, label, expect):
        value = command(label, [sys.executable, "-I", "-B", str(copied / "probe_material.py"),
            "--bundle-root", str(BUNDLE), "--scripts-dir", str(root / "10_scripts"), "--expect", expect])
        if value["errors"] or value["failures"] or not value["os_network_and_file_write_denial"]:
            raise AssertionError("behavior probe failed")
        return {key: value[key] for key in ("tests", "errors", "failures", "status", "expect")} | {
            "scope_cases": len(value["normalization_sites"])}

    def check(name, callback):
        try:
            detail = callback()
        except Exception as exc:
            cases.append(dict(name=name, passed=False, error=type(exc).__name__ + ": " + str(exc)))
        else:
            cases.append(dict(name=name, passed=True, detail=detail))

    def lifecycle():
        root, txn = fixture("lifecycle")
        before = state(root)
        baseline = probe(root, "baseline-probe", "baseline")
        operation(root, txn, "install")
        installed = state(root)
        operation(root, txn, "install-repeat")
        assert state(root) == installed
        candidate = probe(root, "candidate-probe", "candidate")
        operation(root, txn, "rollback", rollback=True)
        restored = state(root)
        operation(root, txn, "rollback-repeat", rollback=True)
        assert state(root) == restored
        for n in D.NAMES:
            assert all(before[n][k] == restored[n][k] for k in ("sha256", "mode", "uid", "gid", "mtime_ns"))
        assert all(before[n] == installed[n] == restored[n] for n in D.DEPS)
        for n in ("allocation.json", "evidence.jsonl"):
            assert (root / "14_ledgers" / n).read_bytes() == b"fixture business state must not change\n"
        observations["lifecycle"] = dict(before=before, installed=installed, restored=restored)
        return dict(baseline=baseline, candidate=candidate, restored=probe(root, "restored-probe", "baseline"))

    def crash_case(index, recovering_rollback=False):
        label = ("rollback" if recovering_rollback else "deploy") + "-crash-" + str(index)
        root, txn = fixture(label)
        if recovering_rollback:
            operation(root, txn, label + "-install")
        operation(root, txn, label, rollback=recovering_rollback, crash="rename-" + str(index), expected=91)
        partial = state(root)
        operation(root, txn, label + "-resume", rollback=recovering_rollback)
        expected = D.BASE if recovering_rollback else D.SOURCE
        assert {n: row["sha256"] for n, row in state(root).items()} == expected | D.DEPS
        if not recovering_rollback:
            operation(root, txn, label + "-restore", rollback=True)
        assert {n: row["sha256"] for n, row in state(root).items()} == D.BASE | D.DEPS
        observations[label] = dict(partial=partial, restored=state(root))
        return dict(actual_process_exit=91, resume_and_restore=True)

    def foreign():
        root, txn = fixture("foreign-state")
        operation(root, txn, "foreign-install")
        path = root / "10_scripts" / D.NAMES[1]
        other = path.with_suffix(".foreign")
        other.write_bytes(path.read_bytes())
        os.replace(other, path)
        before = state(root)
        result = operation(root, txn, "foreign-rollback", rollback=True, expected=2)
        assert state(root) == before and "foreign_or_changed_state" in result["error"]
        return dict(same_bytes_foreign_inode_preserved=True)

    def receipt_negatives():
        root, txn = fixture("bad-receipts")
        edits = {
            "expired": lambda x: x.update(observed_at_ns=0, valid_until_ns=1),
            "future": lambda x: x.update(observed_at_ns=time.time_ns() + 60_000_000_000),
            "inflight": lambda x: x.update(inflight=["fixture-running"]),
            "unpaused": lambda x: x.update(entrypoints_paused=False),
            "old-process": lambda x: x.update(exited_pids=[os.getpid()]),
            "missing-evidence": lambda x: x["evidence"].pop("consumer_source_trace"),
            "wrong-source": lambda x: x["source_hashes"].update({D.NAMES[0]: "0" * 64}),
        }
        before = state(root)
        for label, edit in edits.items():
            operation(root, txn, "receipt-" + label, expected=2, change=edit)
            assert state(root) == before and not txn.exists()
        return dict(rejections=list(edits), source_mutations=0)

    def partial_restore_preparation():
        root, txn = fixture("rollback-prepare")
        operation(root, txn, "prepare-install")
        before = state(root)
        operation(root, txn, "prepare-crash", rollback=True, crash="rollback-prepare", expected=92)
        assert state(root) == before
        abandoned = {str(p): digest(p) for p in (txn / "restore").iterdir()}
        operation(root, txn, "prepare-retry", rollback=True)
        operation(root, txn, "prepare-repeat", rollback=True)
        assert all(digest(Path(p)) == h for p, h in abandoned.items())
        assert {n: row["sha256"] for n, row in state(root).items()} == D.BASE | D.DEPS
        return dict(actual_process_exit=92, retry="RESTORED", abandoned_staging_preserved=True)

    try:
        compatibility = command("feasibility-compatibility", [sys.executable, "-I", "-B", str(HERE / "test_feasibility_compat.py")])
        cases.append(dict(name="fresh_feasibility_compatibility", passed=compatibility["errors"] == compatibility["failures"] == 0,
                          detail={k: compatibility[k] for k in ("tests", "errors", "failures", "old_pin", "new_pin", "supply_call_sites")}))
        unit = command("embedded-unit-tests", [sys.executable, "-I", "-B", str(copied / "rollback_material.py"),
                       "--self-test", "--bundle-root", str(BUNDLE)])
        cases.append(dict(name="embedded_transaction_tests", passed=unit["failures"] == unit["errors"] == 0, detail=unit))
        check("baseline_install_repeat_restore_behavior", lifecycle)
        for index in (1, 2, 3):
            check("deploy_exit_after_rename_" + str(index), lambda i=index: crash_case(i))
            check("rollback_exit_after_rename_" + str(index), lambda i=index: crash_case(i, True))
        check("foreign_same_bytes_new_inode_preserved", foreign)
        check("real_SiteGate_negative_receipts", receipt_negatives)
        check("rollback_prepare_exit_recovers_without_overwriting_staging", partial_restore_preparation)
        for path, expected in inputs.items():
            assert digest(Path(path)) == expected, "source changed during tests"
        for name, expected in TOOLS.items():
            assert digest(HERE / name) == digest(copied / name) == expected
    finally:
        shutil.rmtree(scratch)
    write_json(output / "state-observations.json", observations)
    value = dict(schema_version="g1g2_material_builder_local_receipt_v1", role="BUILDER_NOT_ACCEPTOR",
        at_utc=datetime.now(timezone.utc).isoformat(),
        status="LOCAL_TESTED_NOT_PRODUCTION_ACCEPTED" if all(x["passed"] for x in cases) else "LOCAL_TESTS_FAILED_DO_NOT_DEPLOY",
        production_allowed=False, bounded_local_tests_complete=all(x["passed"] for x in cases),
        cases=cases, commands=commands, tool_hashes=TOOLS,
        test_source_sha256=digest(Path(__file__)), source_identities=inputs,
        isolation=dict(os="macOS sandbox-exec", network="TOOL_SUBPROCESSES_DENIED",
                       writes="TOOL_SUBPROCESSES_OUTPUT_ONLY; PROBE_READ_ONLY; TRUSTED_DRIVER_OUTPUT_FIXTURES_AND_RESULTS",
                       real_cli_sitegate_flock_fsync_rename_process_exit=True, empty_linux_xattrs_simulated=True),
        helper_pin_changed=True, fresh_hub_helper=dict(source="MAIN_RETURNED_SOURCE_LOCALLY_HASH_VERIFIED",
            previous_pin=P.PREVIOUS_FEASIBILITY_PIN, current_pin=P.HELPERS["research_proposal_feasibility.py"],
            fresh_reported=HUB_HELPER, compatibility="BOUNDED_LOCAL_TESTS_ONLY"), tool_limitations=limitations,
        unproven=["Linux runtime and bwrap execution", "Actual source-traced daemon/admission drain",
                  "Hub execution of revised probe", "Governance registration and independent readback",
                  "Authorized live research evidence", "Independent acceptance"],
        hub_access=False, model_calls=0, production_writes=False, production_ledger_writes=False,
        fixture_ledger_sentinels=True,
        all_test_assertions_passed=all(x["passed"] for x in cases))
    write_json(output / "receipt.json", value)
    return 0 if value["all_test_assertions_passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    output = Path(args.output_dir)
    if not output.is_absolute() or output.parent.resolve() != HERE or output.name in ("", ".", ".."):
        parser.error("Output must be a new immediate child directory of this delivery")
    if args.child:
        return run_tests(output)
    if sys.platform != "darwin" or not shutil.which("sandbox-exec"):
        parser.error("Local Mac sandbox-exec required; no unisolated fallback")
    output.mkdir()
    argv = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
            "--output-dir", str(output), "--child"]
    result = subprocess.run(argv, capture_output=True, timeout=300, check=False,
        env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "PYTHONDONTWRITEBYTECODE": "1"})
    (output / "runner.stdout").write_bytes(result.stdout)
    (output / "runner.stderr").write_bytes(result.stderr)
    print(json.dumps(dict(output_dir=str(output), test_exit_code=result.returncode, production_allowed=False)))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
