#!/usr/bin/env python3
"""OS-isolated, fresh-process, read-only frozen-fixture behavior probe.

Installed sources: python3 -B probe_material.py --bundle-root B \
    --scripts-dir /opt/quant-fabric/10_scripts
Local-only replay: python3 -B probe_material.py --bundle-root B --local-replay
After code rollback: same installed-source command with --expect baseline.

Stdout only. macOS sandbox-exec or Linux bwrap is mandatory; never installs it or
falls back to an unisolated run. Loads exact source bytes, not cached pyc. Runs
the unchanged 21-test class using pinned fixtures and actual selected modules,
plus both installed normal/recovery AST normalization call sites. No observer,
admission, service, model, Worker, allocation, publication or economic execution.
This is not proof that a running daemon has reloaded, nor live research evidence.
Three helper hashes are additional closure gates; no retained-helper fallback in
installed mode. Main must read their actual Hub identities before using the probe.
"""
import argparse
import ast
import base64
import copy
import errno
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import types
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy_material as D

TEST_SHA = "5e835e8a21da36fc85cb360f83ff99db184582023acb2ea7cfffc5695a057ff0"
FIXTURE_SHA = "47222308437feb48c7692b60ed137a350c18db3b3d94f1f0b70fe41c7f57724c"
HELPER_REVISION = "feasibility-detail-compat-r2"
PREVIOUS_FEASIBILITY_PIN = "56610023918b357d1560159cafdc07f24ec5975d11e9e704412e47582fd08143"
HELPERS = {
    "artifact_rebind_template.py": "e70a30c81969c6a48cccd04d2a79573b76ad498a68c5aea2f8cfb6f705d9d6d6",
    "research_proposal_feasibility.py": "615c6256415870839f35a421892de85b32b6bbb0362b4e8a1f72a29b0f471c0f",
    "research_proposal_guidance.py": "dadb3c63cacdcee41351d3d9211ab26c768790d7ece29116d53d06dc74d56615",
}
WATCHED = {}


def pinned(path, expected):
    raw, meta = D.read(path, expected)
    WATCHED[str(path)] = meta
    return raw


def module(name, path, expected):
    value = types.ModuleType(name)
    value.__file__ = str(path)
    sys.modules[name] = value
    exec(compile(pinned(path, expected), str(path), "exec"), value.__dict__)
    return value


def restrict():
    if sys.platform == "darwin":
        with socket.socket() as sock:
            code = sock.connect_ex(("127.0.0.1", 9))
        D.require(code in (errno.EPERM, errno.EACCES), "OS_network_denial_missing")
    elif sys.platform.startswith("linux"):
        D.require(os.environ.get("QF_PROBE_PARENT_NETNS")
                  and os.readlink("/proc/self/ns/net") != os.environ["QF_PROBE_PARENT_NETNS"],
                  "OS_network_namespace_missing")
        mounts = Path("/proc/self/mountinfo").read_text().splitlines()
        D.require(any(line.split()[4] == "/" and "ro" in line.split()[5].split(",")
                      for line in mounts), "OS_readonly_root_missing")
    else:
        raise ValueError("OS_sandbox_unsupported")
    def audit(event, args):
        if event == "open":
            mode, flags = args[1:3]
            D.require(not (isinstance(mode, str) and any(x in mode for x in "wax+"))
                      and not (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)),
                      "probe_write_denied")
        if (event.startswith(("socket.", "subprocess.", "ctypes.")) or event in {
                "os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "os.spawn",
                "os.remove", "os.rename", "os.link", "os.symlink", "os.mkdir", "os.rmdir",
                "os.chmod", "os.chown", "os.utime", "os.truncate", "os.setxattr", "os.removexattr", "sqlite3.connect"}):
            raise PermissionError("probe_side_effect_denied:" + event)
    sys.addaudithook(audit)


def inputs(args):
    bundle = D.physical(Path(args.bundle_root))
    prior = bundle.parent / "economic-loop-ascent-20260919/continuation-01/r48-continuation/r55-successor-closure"
    scripts = bundle / "research/candidate" if args.local_replay else D.physical(Path(args.scripts_dir))
    hashes = D.SOURCE if args.expect == "candidate" else D.BASE
    if args.local_replay and args.expect == "baseline":
        scripts = bundle / "fresh-source/10_scripts"
    deps = bundle / "fresh-dependencies/10_scripts" if args.local_replay else scripts
    helper_paths = {n: scripts / n for n in HELPERS}
    if args.local_replay:
        helper_paths = {n: prior / "build-r9/candidate" / n for n in HELPERS}
        helper_paths["artifact_rebind_template.py"] = bundle / "fresh-report/10_scripts/artifact_rebind_template.py"
        helper_paths["research_proposal_feasibility.py"] = bundle / "continuation-20260928-r71-r3/hub-readback/research_proposal_feasibility.py"
    for name, path in helper_paths.items():
        module(Path(name).stem, path, HELPERS[name])
    P = module("research_material_projection", scripts / D.NAMES[0], hashes[D.NAMES[0]])
    C = module("research_development_supply_contract", scripts / D.NAMES[1], hashes[D.NAMES[1]])
    supply = pinned(scripts / D.NAMES[2], hashes[D.NAMES[2]])
    M = module("research_development_materializer", deps / "research_development_materializer.py",
               D.DEPS["research_development_materializer.py"])
    DSL = module("deterministic_hypothesis_dsl", deps / "deterministic_hypothesis_dsl.py",
                 D.DEPS["deterministic_hypothesis_dsl.py"])
    old = bundle / "fresh-source/10_scripts"
    old_p = module("baseline_projection", old / D.NAMES[0], D.BASE[D.NAMES[0]])
    old_c = module("baseline_contract", old / D.NAMES[1], D.BASE[D.NAMES[1]])
    test_path = bundle / "research/test_feature_scope.py"
    tests = ast.parse(pinned(test_path, TEST_SHA), str(test_path))
    fixture = D.decode(pinned(prior / "material-source.json", FIXTURE_SHA))
    policy_path = bundle / "fresh-dependencies/11_packages/research_supply/economic-loop-c01-governed-successor-05/policy.json"
    policy = D.decode(pinned(policy_path, "fe8458b74d9b17f9786c306af91d3ba422d1007bfa2d3412e3d511218f835218"))
    registry = D.decode(pinned(old.parent / "09_configs/research_programs_v1.json",
                              "558fb6d6cd066e82f76455ce933a442f5c9e0fc0d6e22f3b7a3d7650ad0ea42b"))
    ref = registry["development_supply"]["initial_material"]
    descriptor = D.decode(pinned(bundle / "fresh-dependencies" / ref["path"], ref["sha256"]))
    D.require(ref["sha256"] == "2b764d79dbc68eb009fef79dfb93d8e474d58a1e44fe6021e20ab7e2b12150c0",
              "frozen_descriptor_identity")
    for name in D.NAMES:
        pinned(bundle / "research/candidate" / name, D.SOURCE[name])
    def restart_module(name, path):
        D.require(path == bundle / "research/candidate/research_material_projection.py", "unexpected_test_module")
        return module(name, scripts / D.NAMES[0], hashes[D.NAMES[0]])
    env = dict(__name__="frozen_feature_scope_tests", base64=base64, copy=copy, io=io,
               json=json, Path=Path, sys=sys, unittest=unittest, patch=patch, zipfile=zipfile,
               HERE=bundle / "research", FRESH=old, POLICY_PATH=policy_path, POLICY=policy,
               P=P, C=C, OLD_P=old_p, OLD_C=old_c, M=M, DSL=DSL, F=fixture, module=restart_module)
    # Unchanged test methods; omit only their original path-mutating import bootstrap.
    nodes = [n for n in tests.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))
             and n.name in ("reference", "FeatureScopeTests")]
    D.require(len(nodes) == 2, "test_class_boundary")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(test_path), "exec"), env)
    cls = env["FeatureScopeTests"]
    cls.setUpClass()
    for name, raw in zip(("bundle", "manifest", "task"), cls.raw):
        D.require(D.sha(raw) == descriptor["source_inputs"][name]["sha256"], "fixture_source_pin:" + name)
    return cls, supply, P, C, M, DSL, policy


def site_probes(cls, supply, P, C, M, DSL, policy):
    fixture = cls()
    fixture.spec = copy.deepcopy(cls.v1)
    fixture.spec.update(contract=P.FEATURE_CONTRACT, feature_bindings=[dict(kind="informative", component="mark",
        pair="BTC/USDT:USDT", timeframe="1h", candle_type="mark", fmt="mark_{column}",
        method_name="populate_informative_0", columns=["close"])])
    fixture.spec["selector"]["bars"] = 48
    projection = fixture.build()
    scope = projection["feature_scope"]
    contract = dict(schema_version="deterministic_hypothesis_dsl_v2", research_only=True,
        live_forbidden=True, deploy_forbidden=True, dry_run_forbidden=True, timeframe="1h",
        startup_candle_count=240, can_short=True,
        runtime_inputs=dict(informative_columns=["mark_close"], informative_pairs=copy.deepcopy(scope["informative_pairs"]),
            sidecar_fields=[], data_quality=dict(schema_version="feature_sidecar_data_quality_v2",
            missing_value_policy="propagate_missing_no_fill", sidecar_payload_schema="quant_fabric_feature_sidecar_v2")),
        features=[dict(name="mark_change", source=dict(kind="informative", column="mark_close", lag_buckets=1),
                       transforms=[dict(op="difference", periods=1)])],
        signals=dict(enter_long=dict(op="gt", feature="mark_change", value=0), enter_short=None,
                     exit_long=dict(op="lt", feature="mark_change", value=0), exit_short=None),
        risk=dict(stoploss=-0.05, minimal_roi={"0": 0.05}))
    variants = {"declared": contract}
    for name in ("undeclared_column", "foreign_pair", "unbound_renderer"):
        value = copy.deepcopy(contract)
        if name == "undeclared_column":
            value["runtime_inputs"]["informative_columns"] = ["mark_open"]
            value["features"][0]["source"]["column"] = "mark_open"
        elif name == "foreign_pair":
            value["runtime_inputs"]["informative_pairs"][0]["pair"] = "ETH/USDT:USDT"
        else:
            value["runtime_inputs"]["informative_pairs"][0]["method_name"] = "populate_informative_unbound"
        variants[name] = value
    sites = []
    for node in ast.walk(ast.parse(supply)):
        if isinstance(node, ast.Try):
            for i, statement in enumerate(node.body):
                if (isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Call)
                        and isinstance(statement.value.func, ast.Name) and statement.value.func.id == "normalize_proposal"):
                    D.require(i == 2, "changed_normalization_site")
                    sites.append((statement.lineno, compile(ast.Module(body=node.body[:3], type_ignores=[]),
                                                           "<installed-normalization-site>", "exec")))
    D.require(len(sites) == 2, "normal_and_recovery_sites_missing")
    results = []
    manifest, task = [json.loads(raw) for raw in cls.raw[1:]]
    for line, code in sites:
        for visible in (False, True):
            for name, value in variants.items():
                model = dict(abstain=False, mechanism_class="fixture", hypothesis="No economic execution",
                    uncertainty="Unproven", falsifiers=["Fixture only"], freqtrade_followup=dict(execution_contract=value,
                    experiment_kind="MECHANISM", fresh_reason="Read-only frozen-scope contract check", information_source="fixture"))
                env = dict(request={"context": {"material_projection": projection}}, received={"model": model},
                    keys=set(), visible=visible, normalize_proposal=C.normalize_proposal,
                    validate_execution_contract=DSL.validate_execution_contract)
                try:
                    exec(code, env)
                    M._validate_dsl(env["proposal"]["execution_contract"], DSL, task["params"], manifest, policy["risk_limits"])
                except ValueError as exc:
                    D.require(name != "declared" and str(exc).startswith("proposal_feature_scope_"), "unexpected_scope_failure:" + str(exc))
                    outcome = "rejected"
                else:
                    D.require(name == "declared", "scope_escape:" + name)
                    outcome = "accepted"
                results.append(dict(line=line, publication_visible=visible, case=name, outcome=outcome))
    return results


def run(args):
    restrict()
    cls, supply, P, C, M, DSL, policy = inputs(args)
    if args.expect == "candidate":
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(cls)
    else:
        class BaselineTests(cls):
            def setUp(self):
                self.spec = copy.deepcopy(self.v1)
        suite = unittest.TestSuite(BaselineTests(name) for name in (
            "test_v1_bytes_preserved", "test_accepted_rejected_round_lossless_view_is_preserved",
            "test_accepted_benign_annotation_normalization_is_preserved"))
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    sites = site_probes(cls, supply, P, C, M, DSL, policy) if args.expect == "candidate" else []
    for path, meta in WATCHED.items():
        D.matches(Path(path), meta)
    output = {"status": "FROZEN_FIXTURE_BEHAVIOR_OK" if result.wasSuccessful() else "BEHAVIOR_FAILED",
              "mode": "LOCAL_REPLAY_NOT_DEPLOYMENT" if args.local_replay else "SELECTED_INSTALLED_SOURCE_BYTES",
              "expect": args.expect, "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "test_output": stream.getvalue(), "normalization_sites": sites, "source_identities": WATCHED,
              "helper_revision": HELPER_REVISION, "previous_feasibility_pin": PREVIOUS_FEASIBILITY_PIN,
              "os_network_and_file_write_denial": True, "model_worker_observer_calls": 0,
              "governance_registration": False, "daemon_import_cache_proven": False,
              "live_research_proven": False, "acceptance": False}
    print(D.encoded(output).decode(), end="")
    return 0 if result.wasSuccessful() else 1


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bundle-root", required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--scripts-dir")
    group.add_argument("--local-replay", action="store_true")
    p.add_argument("--expect", choices=("candidate", "baseline"), default="candidate")
    p.add_argument("--_isolated", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    try:
        if args._isolated:
            return run(args)
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), *sys.argv[1:], "--_isolated"]
        env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "PYTHONDONTWRITEBYTECODE": "1"}
        if sys.platform == "darwin":
            sandbox = shutil.which("sandbox-exec")
            D.require(sandbox, "sandbox-exec_required")
            command = [sandbox, "-p", "(version 1)(allow default)(deny network*)(deny file-write*)", *command]
        elif sys.platform.startswith("linux"):
            sandbox = shutil.which("bwrap")
            D.require(sandbox, "bwrap_required_no_unsafe_fallback")
            env["QF_PROBE_PARENT_NETNS"] = os.readlink("/proc/self/ns/net")
            command = [sandbox, "--die-with-parent", "--unshare-net", "--ro-bind", "/", "/",
                       "--proc", "/proc", "--dev", "/dev", "--", *command]
        else:
            raise ValueError("OS_sandbox_unsupported")
        return subprocess.run(command, env=env, timeout=120, check=False).returncode
    except Exception as exc:
        print(D.encoded({"status": "PROBE_BLOCKED_OR_FAILED", "error": str(exc),
                        "acceptance": False, "live_research_proven": False}).decode(), end="")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
