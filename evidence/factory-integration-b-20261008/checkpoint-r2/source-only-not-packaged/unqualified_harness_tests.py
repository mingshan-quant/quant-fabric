"""Isolated fake filesystem/process/registry fixtures; no install or network."""
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime/worker"))
import deepseek_harness_canary as harness
import qf_harness_candidate_install as install
import qf_harness_maintenance as maintenance
import qf_process_scope as scope_module
import qf_worker_lifecycle as custody

WINDOWS_PATH = maintenance._windows_path
WORK_NATIVE = WINDOWS_PATH(str(install.WORK))
REAL_STAGE = install._run_stage


def job_proof(confirmed=True):
    return {"schema": "qf_process_scope_exit_v1", "platform": "windows_job",
            "tree_exit_confirmed": confirmed, "containment_established": True,
            "active_processes": 0 if confirmed else None, "close_succeeded": True,
            "status": "CONFIRMED" if confirmed else "UNKNOWN"}


def lock_fixture():
    return {"name": "qf-isolated-dsh-candidate", "version": "1.0.0", "lockfileVersion": 3,
        "requires": True, "packages": {"": {"dependencies": {install.PACKAGE: install.VERSION}},
            "node_modules/" + install.PACKAGE: {"version": install.VERSION,
                "resolved": install.TARBALL, "integrity": install.SRI}}}


class CandidateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "maintenance" / "candidate"
        self.root.parent.mkdir()
        self.work = self.base / "work"
        self.package = self.work / "worker_releases" / "Vfixture"
        self.package.mkdir(parents=True)
        self.worker = SimpleNamespace(node_id="local-01", work_dir=self.work,
            _runtime_instance_id="fixture-generation", config={"current_task": install.TASK_ID},
            _runtime_source_hash=custody._sha(b"worker fixture"),
            _current_claim_context={"task_id": install.TASK_ID, "claim_id": "fixture-claim",
                "worker_generation": "fixture-generation", "lease_token": "PRIVATE_FIXTURE_LEASE"})
        self.params = {"maintenance_contract": install.CONTRACT, "read_only": True,
            "no_model_call": True, "research_only": True, "trading_forbidden": True,
            "live_forbidden": True, "deploy_forbidden": True}
        self.tarball = b"synthetic official tarball fixture"
        self.sri = "sha512-" + base64.b64encode(hashlib.sha512(self.tarball).digest()).decode()
        self.sha1 = hashlib.sha1(self.tarball).hexdigest()
        official = {"selectedWindowsartifact": {"package": install.PACKAGE, "version": install.VERSION,
            "URLs": {"tarball": install.TARBALL}, "SHAprovider": {"sha512SRI": self.sri, "sha1": self.sha1}}}
        self.official = custody._encoded(official)
        self.sop = b"original SOP fixture"
        self.manifest = {"source_hash": self.worker._runtime_source_hash, "package_hash": "a" * 64,
                         "harness_candidate_install": dict(install.SCOPE), "files": []}
        for name in install.SOURCES:
            self.add_file(name, b"worker fixture" if name == "local_worker_client.py" else b"approved source fixture")
        for name, raw in zip(install.ASSETS, (self.sop, b"recon-stage only no permanent project prohibition", self.official)):
            self.add_file(name, raw)
        self.pointer = {"node_id": "local-01", "release_dir": str(self.package),
            "source_hash": self.worker._runtime_source_hash, "package_hash": "a" * 64}
        self.bind()
        self.node = self.base / "nodejs" / "node.exe"
        self.node.parent.mkdir()
        self.node.write_bytes(b"trusted node fixture")
        self.npm = self.node.parent / "node_modules/npm/bin/npm-cli.js"
        self.npm.parent.mkdir(parents=True)
        self.npm.write_bytes(b"#!/usr/bin/env node\nfixture")
        self.tools = {"node": self.node, "npm": self.npm,
            "pins": [{"path": self.node, "sha256": custody._sha(self.node.read_bytes()), "bytes": self.node.stat().st_size}],
            "public": {"node": str(self.node), "npm_cli": str(self.npm), "npm_version": "10.9.3",
                       "existing_dsh_version": "0.1.5-rc.1"}}
        self.calls = []
        patches = [mock.patch.object(install, "ROOT", self.root), mock.patch.object(install, "WORK", self.work),
            mock.patch.object(install, "SRI", self.sri), mock.patch.object(install, "SHA1", self.sha1),
            mock.patch.object(install, "OFFICIAL_SHA", custody._sha(self.official)),
            mock.patch.object(install, "SOP_SHA", custody._sha(self.sop)),
            mock.patch.object(install.platform, "system", return_value="Windows"),
            mock.patch.object(install, "__file__", str(self.package / "qf_harness_candidate_install.py")),
            mock.patch.object(maintenance, "__file__", str(self.package / "qf_harness_maintenance.py")),
            mock.patch.object(custody, "__file__", str(self.package / "qf_worker_lifecycle.py")),
            mock.patch.object(harness, "__file__", str(self.package / "deepseek_harness_canary.py")),
            mock.patch.object(scope_module, "__file__", str(self.package / "qf_process_scope.py")),
            mock.patch.object(maintenance, "_windows_path", side_effect=self.native),
            mock.patch.object(install, "_tools", return_value=self.tools),
            mock.patch.object(install, "_run_stage", side_effect=self.stage),
            mock.patch.object(install.subprocess, "Popen", side_effect=AssertionError("real process forbidden")),
            mock.patch.object(harness.urllib.request, "urlopen", side_effect=AssertionError("network forbidden"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def native(self, value):
        if isinstance(value, str) and value.startswith(str(self.work)):
            return WORK_NATIVE.joinpath(*Path(value).relative_to(self.work).parts)
        if value == str(self.root):
            return PureWindowsPath(install.SCOPE["candidate"])
        return WINDOWS_PATH(value)

    def add_file(self, name, raw):
        path = self.package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.manifest["files"].append({"path": name, "sha256": custody._sha(raw), "size_bytes": len(raw)})

    def bind(self):
        identity = custody._sha(json.dumps(self.manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
        self.pointer.update(manifest_identity_hash=identity, task_pinned_manifest_identity_hash=identity)
        (self.work / "active_worker_release.json").write_bytes(custody._encoded(self.pointer))
        (self.package / "worker_release_manifest.json").write_bytes(custody._encoded(self.manifest))

    def stage(self, stage, argv, env, worker, claim, context, tools, deadline, evidence):
        install._gate(worker, claim, context, tools, deadline)
        self.calls.append(stage)
        proof = {"stage": stage, "argv": list(argv), "status": "COMPLETED", "returncode": 0,
                 "first_cause": None, "whole_job": job_proof(), "pid": 321,
                 "window": "CREATE_NO_WINDOW", "shell": False}
        for suffix in ("intent", "launch", "receipt"):
            install._immutable(self.root / (stage + "." + suffix + ".json"), custody._encoded(proof))
        evidence["stages"].append(proof)
        if stage == "node-version":
            return b"v22.19.0\n", b""
        if stage == "npm-lock":
            (self.root / "project/package-lock.json").write_bytes(custody._encoded(lock_fixture()))
            (self.root / "project/package.json").write_text(json.dumps(custody._json(install.PROJECT_BYTES), indent=2) + "\n")
        if stage == "npm-ci":
            directory = self.root / "project/node_modules/@deepseek-ai/dsh"
            (directory / "lib").mkdir(parents=True)
            (directory / "package.json").write_bytes(custody._encoded({"name": install.PACKAGE,
                "version": install.VERSION, "bin": {"dsh": "lib/bin.js"}}))
            (directory / "lib/bin.js").write_bytes(b"#!/usr/bin/env node\nfixture")
            digest = hashlib.sha512(self.tarball).hexdigest()
            cached = self.root / "cache/_cacache/content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
            cached.parent.mkdir(parents=True)
            cached.write_bytes(self.tarball)
        if stage == "cli-version":
            return (install.VERSION + "\n").encode(), b""
        if stage == "cli-help":
            return b"Usage: dsh --help --version\n", b""
        return b"", b""

    def run_install(self, task_id=install.TASK_ID):
        result = install.run_install(task_id, self.params, worker=self.worker)
        self.assertNotIn("PRIVATE_FIXTURE_LEASE", json.dumps(result))
        return result

    def held_before_write(self):
        result = self.run_install()
        self.assertFalse(result["status_ok"], result)
        self.assertFalse(self.root.exists(), result)
        self.assertEqual(self.calls, [])
        return result

    def test_one_install_and_exact_ready_readback_no_reinstall(self):
        old_source = (self.package / "local_worker_client.py").read_bytes()
        result = self.run_install()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(self.calls, list(install.STAGES))
        self.assertEqual(result["ready"]["tarball"]["sha1"], self.sha1)
        self.assertEqual(result["ready"]["node_version"], "v22.19.0")
        self.assertFalse(result["read_only"])
        self.assertTrue(result["production_read_only"])
        self.assertFalse(result["old_dsh_replaced"])
        self.assertFalse(result["formal_freqtrade_default_modified"])
        self.assertFalse(result["result_accepted"])
        ready_raw = (self.root / "READY.json").read_bytes()
        second = self.run_install()
        self.assertTrue(second["status_ok"], second)
        self.assertEqual(second["commands_executed_this_call"], 0)
        self.assertFalse(second["candidate_directory_modified"])
        self.assertEqual(self.calls, list(install.STAGES))
        self.assertEqual((self.root / "READY.json").read_bytes(), ready_raw)
        self.assertEqual((self.package / "local_worker_client.py").read_bytes(), old_source)

    def test_exact_native_task_params_guards_and_claim(self):
        original = dict(self.params)
        for params in ({}, {**original, "path": "arbitrary"}, {**original, "command": "exec"},
                       {**original, "maintenance_contract": "wrong"}, None):
            self.params = params
            self.held_before_write()
        for key in original.keys() - {"maintenance_contract"}:
            for value in (False, 1, "true", None):
                self.params = {**original, key: value}
                self.held_before_write()
        self.params = original
        self.assertEqual(self.run_install(install.TASK_ID + "other")["first_cause"], "fixed_task_required")
        self.worker.config["current_task"] = "recon"
        self.assertEqual(self.held_before_write()["first_cause"], "current_claim_required")

    def test_claim_generation_lease_and_node_platform_required(self):
        original = dict(self.worker._current_claim_context)
        for key in original:
            self.worker._current_claim_context = {k: v for k, v in original.items() if k != key}
            self.held_before_write()
        self.worker._current_claim_context = {**original, "worker_generation": "old"}
        self.held_before_write()
        self.worker._current_claim_context = original
        self.worker.node_id = "other"
        self.assertEqual(self.held_before_write()["first_cause"], "native_claimed_worker_required")
        self.worker.node_id = "local-01"
        with mock.patch.object(install.platform, "system", return_value="Darwin"):
            self.held_before_write()

    def test_installer_scope_and_own_source_binding_required(self):
        self.manifest["harness_candidate_install"] = dict(install.SCOPE, max_attempts=2)
        self.bind()
        self.assertEqual(self.held_before_write()["first_cause"], "manifest_scope_required")
        self.manifest["harness_candidate_install"] = dict(install.SCOPE)
        self.bind()
        (self.package / "qf_harness_candidate_install.py").write_bytes(b"changed")
        self.assertEqual(self.held_before_write()["first_cause"], "package_file_mismatch")

    def test_original_asset_hash_not_prep_flags_is_authority_gate(self):
        (self.package / install.ASSETS[2]).write_bytes(b"changed official")
        self.assertEqual(self.held_before_write()["first_cause"], "package_file_mismatch")

    def test_unknown_existing_or_failed_tree_never_reinstalled(self):
        self.root.mkdir()
        (self.root / "unowned").write_bytes(b"retained")
        result = self.run_install()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["first_cause"], "existing_candidate_held")
        self.assertEqual((self.root / "unowned").read_bytes(), b"retained")
        self.assertEqual(self.calls, [])

    def test_ready_file_corruption_extra_files_and_unknown_job_block_reuse(self):
        first = self.run_install()
        self.assertTrue(first["status_ok"], first)
        extra = self.root / "unowned"
        extra.write_bytes(b"unknown")
        self.assertEqual(self.run_install()["first_cause"], "ready_tree_mismatch")
        extra.unlink()
        raw = (self.root / "READY.json").read_bytes()
        ready = custody._json(raw)
        ready["stages"][0]["whole_job"] = job_proof(False)
        (self.root / "READY.json").write_bytes(custody._encoded(ready))
        self.assertEqual(self.run_install()["first_cause"], "ready_receipt_mismatch")
        self.assertEqual(len(self.calls), 5)

    def test_stage_failure_and_held_intent_are_durable_no_retry(self):
        original = self.stage
        def fail(stage, *args):
            if stage == "npm-ci":
                raise install.InstallError("stage_timeout")
            return original(stage, *args)
        with mock.patch.object(install, "_run_stage", side_effect=fail):
            result = self.run_install()
        self.assertEqual(result["first_cause"], "stage_timeout")
        self.assertTrue((self.root / "intent.json").exists())
        held = custody._json((self.root / "HELD.json").read_bytes())
        self.assertEqual(held["first_cause"], "stage_timeout")
        before = list(self.calls)
        self.assertEqual(self.run_install()["first_cause"], "existing_candidate_held")
        self.assertEqual(before, self.calls)

    def test_close_error_preserves_firstcause_stage_receipt_and_held_intent(self):
        class BadClose(io.BytesIO):
            def close(self):
                super().close()
                raise OSError("PRIVATE_CLOSE_FIXTURE")
        proc = SimpleNamespace(pid=717, returncode=1, poll=lambda: 1,
                               stdout=BadClose(b""), stderr=io.BytesIO(b""))
        scope = SimpleNamespace(platform="windows_job", containment_established=True,
            launch=mock.Mock(return_value=proc), finish=mock.Mock(return_value=job_proof(False)))
        with mock.patch.object(install, "_run_stage", side_effect=REAL_STAGE), \
             mock.patch.object(install, "ProcessScope", return_value=scope):
            result = self.run_install()
        self.assertEqual(result["first_cause"], "stage_failed")
        self.assertEqual(len(result["stages"]), 1)
        self.assertEqual(result["stages"][0]["cleanup_errors"], ["pipe_close_failed"])
        receipt = custody._json((self.root / "node-version.receipt.json").read_bytes())
        held = custody._json((self.root / "HELD.json").read_bytes())
        self.assertEqual(receipt["first_cause"], "stage_failed")
        self.assertEqual(receipt, result["stages"][0])
        self.assertEqual(held["first_cause"], "stage_failed")
        self.assertFalse((self.root / "READY.json").exists())
        self.assertNotIn("PRIVATE_CLOSE_FIXTURE", json.dumps(result))
        scope.finish.assert_called_once()
        self.assertLessEqual(scope.finish.call_args.kwargs["timeout"], 2)
        self.assertEqual(self.run_install()["first_cause"], "existing_candidate_held")

    def test_failed_stage_receipt_write_reports_persistence_without_losing_cause(self):
        proc = SimpleNamespace(pid=718, returncode=1, poll=lambda: 1,
                               stdout=io.BytesIO(), stderr=io.BytesIO())
        scope = SimpleNamespace(platform="windows_job", containment_established=True,
            launch=mock.Mock(return_value=proc), finish=mock.Mock(return_value=job_proof(False)))
        original = install._immutable
        def reject_receipt(path, raw):
            if path.name == "node-version.receipt.json":
                raise OSError("PRIVATE_RECEIPT_FIXTURE")
            return original(path, raw)
        with mock.patch.object(install, "_run_stage", side_effect=REAL_STAGE), \
             mock.patch.object(install, "ProcessScope", return_value=scope), \
             mock.patch.object(install, "_immutable", side_effect=reject_receipt):
            result = self.run_install()
        self.assertEqual(result["first_cause"], "stage_failed")
        self.assertEqual(result["stages"][0]["receipt_persistence"], "UNKNOWN")
        held = custody._json((self.root / "HELD.json").read_bytes())
        self.assertEqual(held["stages"], result["stages"])
        self.assertFalse((self.root / "node-version.receipt.json").exists())
        self.assertNotIn("PRIVATE_RECEIPT_FIXTURE", json.dumps(result))

    def test_claim_change_before_next_stage_blocks(self):
        original = self.stage
        def change(stage, *args):
            result = original(stage, *args)
            if stage == "npm-lock":
                self.worker._current_claim_context["claim_id"] = "other"
            return result
        with mock.patch.object(install, "_run_stage", side_effect=change):
            result = self.run_install()
        self.assertEqual(result["first_cause"], "claim_changed")
        self.assertEqual(self.calls, ["node-version", "npm-lock"])

    def test_lock_must_be_reviewed_before_ci(self):
        original = self.stage
        def evil(stage, *args):
            result = original(stage, *args)
            if stage == "npm-lock":
                lock = lock_fixture()
                lock["packages"]["node_modules/" + install.PACKAGE]["resolved"] = "https://evil.invalid/pkg.tgz"
                (self.root / "project/package-lock.json").write_bytes(custody._encoded(lock))
            return result
        with mock.patch.object(install, "_run_stage", side_effect=evil):
            result = self.run_install()
        self.assertEqual(result["first_cause"], "lock_source_rejected")
        self.assertNotIn("npm-ci", self.calls)

    def test_original_tarball_bytes_and_profile_state_required(self):
        original = self.stage
        def tamper(stage, *args):
            result = original(stage, *args)
            if stage == "cli-help":
                (self.root / "dsh-home/booted-profile").write_bytes(b"not allowed")
            return result
        with mock.patch.object(install, "_run_stage", side_effect=tamper):
            result = self.run_install()
        self.assertEqual(result["first_cause"], "profile_write_rejected")
        self.assertFalse((self.root / "READY.json").exists())

    def test_child_environment_has_no_secrets_sessions_proxy_or_global_temp(self):
        with mock.patch.dict(os.environ, {"NPM_TOKEN": "private", "NODE_OPTIONS": "--require evil",
                "DSH_HOME": "production", "HTTPS_PROXY": "https://secret@proxy", "TEMP": "global"}):
            env = install._env(self.tools)
        self.assertNotIn("NPM_TOKEN", env)
        self.assertNotIn("NODE_OPTIONS", env)
        self.assertNotIn("HTTPS_PROXY", env)
        self.assertEqual(env["DSH_HOME"], str(self.root / "dsh-home"))
        self.assertEqual(env["TEMP"], str(self.root / "temp"))
        self.assertEqual(env["PATH"], str(self.node.parent))
        commands = install._argv(self.tools)
        self.assertTrue(all(command[0] == str(self.node) for command in commands))
        self.assertEqual(commands[1][1], str(self.npm))
        self.assertIn("--package-lock-only", commands[1])
        self.assertIn("--save-exact", commands[1])
        self.assertNotIn("--global", commands[1])
        for command in commands[1:3]:
            self.assertIn("--ignore-scripts", command)
            self.assertIn("--fetch-retries=0", command)

    def test_reparse_hardlink_and_resource_bounds(self):
        file = self.package / "qf_harness_candidate_install.py"
        file.unlink()
        backing = self.base / "backing"
        backing.write_bytes(b"approved source fixture")
        file.symlink_to(backing)
        self.assertEqual(self.held_before_write()["first_cause"], "reparse_path_rejected")
        file.unlink()
        os.link(backing, file)
        self.assertEqual(self.held_before_write()["first_cause"], "hardlink_rejected")
        file.unlink()
        with self.assertRaises(install.InstallError):
            install._hash_file(backing, 1, time.monotonic() + 10)


class LockAndVersionTests(unittest.TestCase):
    def declaration_lock(self, field, spec, name="nested"):
        lock = lock_fixture()
        lock["packages"]["node_modules/nested"] = {"version": "1.0.0",
            "resolved": "https://registry.npmjs.org/nested/-/nested-1.0.0.tgz",
            "integrity": install.SRI, field: {name: spec}}
        return custody._encoded(lock)

    def test_twelve_independent_hosted_git_declarations_rejected(self):
        rejected = 0
        for field in ("dependencies", "optionalDependencies", "peerDependencies"):
            for spec in ("github:example/dependency", "gitlab:example/dependency",
                         "bitbucket:example/dependency", "example/dependency"):
                with self.subTest(field=field, spec=spec), self.assertRaisesRegex(
                        install.InstallError, "lock_source_rejected"):
                    install._validate_lock(self.declaration_lock(field, spec))
                rejected += 1
        self.assertEqual(rejected, 12)

    def test_registry_ranges_tags_and_explicit_safe_aliases_remain_accepted(self):
        specs = ("1.0.0", "0.2.1-alpha.1", "^1.2.3", "~1.2", "*", "1.x", "1.2.*", "x",
            ">=1.0.0 <2.0.0", ">= 1.0.0 < 2.0.0", "1.0.0 - 2.3.4", "^1.0.0 || ^2.0.0",
            "v1.2.3", "1.2.3-beta.1+build.7", "latest", "next", "beta-1", "alpha.1",
            "npm:replacement@^1.0.0", "npm:@scope/package@~2.3.0", "npm:replacement@latest")
        for field in ("dependencies", "optionalDependencies", "peerDependencies"):
            for spec in specs:
                with self.subTest(field=field, spec=spec):
                    self.assertEqual(install._validate_lock(self.declaration_lock(field, spec))
                                     ["package_count"], 2)

    def test_other_sources_malformed_aliases_and_untyped_declarations_stay_held(self):
        specs = ("git+https://host.invalid/repo", "https://host.invalid/a.tgz", "file:../local",
            "link:local", "workspace:*", "git@host:owner/repo", "owner/repo#tag", "./local", "/local",
            "npm:replacement@github:owner/repo", "npm:replacement@owner/repo", "npm:replacement@file:local",
            "npm:@scope/package@npm:nested@1", "npm:replacement", "npm:replacement@", "npm:@scope@1",
            "npm:../escape@1", "npm:replacement@ ^1", "", " ", "1.*.3", "1.0.0 ||", "|| 1.0.0",
            "^", ">==1.0.0", "1.0.0;exec", "1\n2", "1\t2", None, 1, [], {}, "x" * 513)
        for field in ("dependencies", "optionalDependencies", "peerDependencies"):
            for spec in specs:
                with self.subTest(field=field, spec=spec), self.assertRaisesRegex(
                        install.InstallError, "lock_source_rejected"):
                    install._validate_lock(self.declaration_lock(field, spec))
        for name in ("owner/repo", "../local", "@scope/../escape", "name%2fescape"):
            with self.subTest(name=name), self.assertRaises(install.InstallError):
                install._validate_lock(self.declaration_lock("dependencies", "1.0.0", name))
    def test_node_floor_uses_actual_version_text(self):
        for version in (b"v22.19.0\n", b"v22.20.1", b"v24.0.0", b"v25.1.0"):
            install._node_version(version)
        for version in (b"v20.19.0", b"v22.18.9", b"v23.10.0", b"v24.0.0-beta", b"v24.0.0 secret"):
            with self.subTest(version=version), self.assertRaises(install.InstallError):
                install._node_version(version)

    def test_every_transitive_lock_source_integrity_checked(self):
        lock = lock_fixture()
        lock["packages"]["node_modules/other"] = {"version": "1.0.0",
            "resolved": "https://registry.npmjs.org/other/-/other-1.0.0.tgz", "integrity": install.SRI}
        self.assertEqual(install._validate_lock(custody._encoded(lock))["package_count"], 2)
        for url in ("https://evil.invalid/other/-/other.tgz", "http://registry.npmjs.org/other/-/other.tgz",
                    "https://user:secret@registry.npmjs.org/other/-/other.tgz",
                    "https://registry.npmjs.org/other/-/other.tgz?token=secret", "file:/outside",
                    "https://registry.npmjs.org/a/../other/-/other.tgz"):
            changed = copy.deepcopy(lock)
            changed["packages"]["node_modules/other"]["resolved"] = url
            with self.subTest(url=url), self.assertRaises(install.InstallError):
                install._validate_lock(custody._encoded(changed))
        for integrity in (None, "sha1-aaaa", "sha512-bad", install.SRI + " suffix"):
            changed = copy.deepcopy(lock)
            changed["packages"]["node_modules/other"]["integrity"] = integrity
            with self.assertRaises(install.InstallError):
                install._validate_lock(custody._encoded(changed))

    def test_lock_duplicates_links_bad_root_and_paths_rejected(self):
        for field, value in (("link", True), ("version", "0.2.0"), ("integrity", "sha512-" + "A" * 88)):
            lock = lock_fixture()
            lock["packages"]["node_modules/" + install.PACKAGE][field] = value
            with self.assertRaises(custody.CustodyError):
                install._validate_lock(custody._encoded(lock))
        with self.assertRaises(custody.CustodyError):
            install._validate_lock(b'{"packages":{},"packages":{}}')
        lock = lock_fixture()
        lock["packages"]["node_modules/../../outside"] = {"version": "1", "resolved": install.TARBALL,
            "integrity": install.SRI}
        with self.assertRaises(custody.CustodyError):
            install._validate_lock(custody._encoded(lock))


class RunnerTests(unittest.TestCase):
    def run_stage(self, *, confirmed=True, code=0, output=b"v24.0.0\n", cleanup_fault=None):
        class BadClose(io.BytesIO):
            def close(self):
                super().close()
                raise OSError("PRIVATE_CLOSE_FIXTURE")
        proc = SimpleNamespace(pid=777, returncode=code, stdout=io.BytesIO(output), stderr=io.BytesIO(b"private error tokenURL"))
        if cleanup_fault == "close":
            proc.stdout = BadClose(output)
            proc.stderr = BadClose(b"private error tokenURL")
        proc.poll = lambda: code
        scope = SimpleNamespace(platform="windows_job", containment_established=True,
                                finish=mock.Mock(return_value=job_proof(confirmed)))
        scope.launch = mock.Mock(return_value=proc)
        if cleanup_fault == "finish":
            scope.finish.side_effect = OSError("PRIVATE_FINISH_FIXTURE")
        real_thread = install.threading.Thread
        class CleanupThread:
            def __init__(self, *, target, args, daemon):
                self.target, self.args = target, args
            def start(self):
                self.target(*self.args)
            def join(self, timeout):
                if cleanup_fault == "join":
                    raise RuntimeError("PRIVATE_JOIN_FIXTURE")
            def is_alive(self):
                if cleanup_fault == "state":
                    raise RuntimeError("PRIVATE_STATE_FIXTURE")
                return False
        thread_factory = CleanupThread if cleanup_fault in ("join", "state") else real_thread
        evidence = {"stages": []}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "project").mkdir()
            with mock.patch.object(install, "ROOT", root), mock.patch.object(install, "_gate"), \
                 mock.patch.object(install, "ProcessScope", return_value=scope), \
                 mock.patch.object(install.threading, "Thread", side_effect=thread_factory):
                try:
                    install._run_stage("node-version", ["fixed-node.exe", "--version"], {}, None, {}, {}, {},
                                       time.monotonic() + 60, evidence)
                except install.InstallError:
                    pass
            receipt = custody._json((root / "node-version.receipt.json").read_bytes())
        self.assertNotIn("private error tokenURL", json.dumps(evidence))
        self.assertEqual(receipt, evidence["stages"][0])
        self.assertNotIn("PRIVATE_", json.dumps(evidence))
        return evidence["stages"][0], scope

    def test_actual_process_scope_signature_window_and_exit_proof(self):
        record, scope = self.run_stage()
        self.assertEqual(record["status"], "COMPLETED")
        self.assertEqual(record["pid"], 777)
        self.assertEqual(scope.launch.call_args.kwargs["creationflags"], 0x08000000)
        self.assertIs(scope.launch.call_args.kwargs["shell"], False)
        self.assertEqual(scope.launch.call_args.kwargs["stdin"], install.subprocess.DEVNULL)
        self.assertTrue(record["whole_job"]["tree_exit_confirmed"])
        scope.finish.assert_called_once()

    def test_unknown_owned_tree_never_passes_and_firstcause_preserved(self):
        record, _ = self.run_stage(confirmed=False)
        self.assertEqual(record["first_cause"], "whole_job_exit_unknown")
        record, _ = self.run_stage(confirmed=False, code=1)
        self.assertEqual(record["first_cause"], "stage_failed")
        self.assertFalse(record["whole_job"]["tree_exit_confirmed"])

    def test_close_cleanup_failure_on_success_is_held_and_both_streams_attempted(self):
        record, scope = self.run_stage(cleanup_fault="close")
        self.assertEqual(record["first_cause"], "pipe_cleanup_unknown")
        self.assertEqual(record["cleanup_errors"], ["pipe_close_failed", "pipe_close_failed"])
        self.assertEqual(record["status"], "HELD")
        scope.finish.assert_called_once()

    def test_job_cleanup_exception_keeps_stage_failure_and_receipt(self):
        record, scope = self.run_stage(code=1, cleanup_fault="finish")
        self.assertEqual(record["first_cause"], "stage_failed")
        self.assertIn("job_finish_failed", record["cleanup_errors"])
        self.assertFalse(record["whole_job"]["tree_exit_confirmed"])
        scope.finish.assert_called_once()

    def test_thread_cleanup_exceptions_cannot_skip_receipt_or_replace_firstcause(self):
        for fault, cleanup_code in (("join", "pipe_join_failed"), ("state", "pipe_state_unknown")):
            for exit_code in (0, 1):
                with self.subTest(fault=fault, exit_code=exit_code):
                    record, scope = self.run_stage(code=exit_code, cleanup_fault=fault)
                    self.assertIn(cleanup_code, record["cleanup_errors"])
                    self.assertEqual(record["first_cause"], "stage_failed" if exit_code else "pipe_cleanup_unknown")
                    self.assertEqual(record["status"], "HELD")
                    scope.finish.assert_called_once()

    def test_output_memory_bound_is_held_and_not_logged(self):
        record, _ = self.run_stage(output=b"x" * (install.MAX_OUTPUT + 1))
        self.assertEqual(record["first_cause"], "stage_output_limit")
        self.assertEqual(record["output_hash_semantics"], "BOUNDED_CAPTURE_NOT_FULL")

    def test_stage_timeout_cleans_whole_job_and_persists_original_cause(self):
        proc = SimpleNamespace(pid=777, returncode=None, poll=lambda: None,
                               stdout=io.BytesIO(), stderr=io.BytesIO())
        scope = SimpleNamespace(platform="windows_job", containment_established=True,
            finish=mock.Mock(return_value=job_proof()), launch=mock.Mock(return_value=proc))
        tick = iter(range(0, 1000, 10))
        evidence = {"stages": []}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "project").mkdir()
            with mock.patch.object(install, "ROOT", root), mock.patch.object(install, "_gate"), \
                 mock.patch.object(install, "ProcessScope", return_value=scope), \
                 mock.patch.object(install.time, "monotonic", side_effect=lambda: next(tick)), \
                 mock.patch.object(install.time, "sleep"), mock.patch.object(install, "_inventory"):
                with self.assertRaises(install.InstallError):
                    install._run_stage("node-version", ["fixed-node.exe", "--version"], {}, None, {}, {}, {},
                                       1000, evidence)
            receipt = custody._json((root / "node-version.receipt.json").read_bytes())
        self.assertEqual(receipt["first_cause"], "stage_timeout")
        self.assertTrue(receipt["whole_job"]["tree_exit_confirmed"])
        scope.finish.assert_called_once()

    def test_total_deadline_and_job_errors_are_finite_not_token_reflections(self):
        with self.assertRaises(install.InstallError):
            install._left(time.monotonic() - 1)
        self.assertEqual(install._reason(OSError("job_assignment_failed")), "job_assignment_failed")
        self.assertNotIn("secret", install._reason(OSError("token=secret")))


if __name__ == "__main__":
    unittest.main()
