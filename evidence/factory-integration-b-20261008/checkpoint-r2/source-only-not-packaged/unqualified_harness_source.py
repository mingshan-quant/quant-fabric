"""One fixed, claimed Windows alpha candidate install, never production adoption.

Source-only sidecar: Main owns the future typed branch and ordinary result upload.
No work on import. manifest.harness_candidate_install must equal SCOPE exactly.
Existing READY is rehashed without execution; any other existing tree is HELD.
No retries, repairs, deletions, global installs, profiles, Web UI or model prompts.
Windows Jobs contain processes, NOT network or filesystem access. Registry flags
and a reviewed lock are not an egress sandbox; never claim that they are one.
"""

import base64
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import threading
import time
from urllib.parse import urlsplit, unquote

import qf_worker_lifecycle as custody
import qf_harness_maintenance as maintenance
from qf_process_scope import ProcessScope

CONTRACT = "qf-harness-candidate-install-20261008-v1"
TASK_ID = "qf-ft-upgrade-capacity-20261007-harness-install-001"
VERSION = "0.2.1-alpha.1"
PACKAGE = "@deepseek-ai/dsh"
REGISTRY = "https://registry.npmjs.org/"
TARBALL = REGISTRY + "@deepseek-ai/dsh/-/dsh-" + VERSION + ".tgz"
ROOT = Path(r"D:\quant-fabric\_maintenance\20261008\dsh-0.2.1-alpha.1")
WORK = Path(r"C:\quant-fabric\workers\local-01\work")
NODE_PATHS = (r"C:\Program Files\nodejs\node.exe", r"C:\Program Files (x86)\nodejs\node.exe")
OFFICIAL_SHA = "9bb28865873964325145f609fcff5ef2359e16d871d6b781efa1b25c033229b3"
SOP_SHA = "c664affee9b28ddb0887bb7d9f0ada3a57ef87aabb3dff2b620708e90db0b0d2"
SRI = "sha512-DJ8pwG/XqzwDrYQTgJXuIga6ku153Z4vJI/B3MzNtudVCkDaOf4O2pUQh1ToroLHPPe4mxhhFeNJ7ttNculqMw=="
SHA1 = "4f0727d2b8b62d798cfbb5d5df0c797671a3a888"
ASSET_DIR = "harness-maintenance-20261008"
SOURCES = ("local_worker_client.py", "qf_harness_candidate_install.py",
           "qf_harness_maintenance.py", "qf_worker_lifecycle.py",
           "deepseek_harness_canary.py", "qf_process_scope.py")
ASSETS = tuple(ASSET_DIR + "/" + name for name in ("SOP.md", "SCOPE.md", "OFFICIAL.json"))
LIMIT_SECONDS = 600
MAX_FILE = 128 * 1024 * 1024
MAX_LOCK = 16 * 1024 * 1024
MAX_FILES = 50000
MAX_DIRS = 20000
MAX_BYTES = 2 * 1024 ** 3
MAX_OUTPUT = 65536
SCOPE = {"contract": CONTRACT, "task_id": TASK_ID, "node_id": "local-01",
         "candidate": str(ROOT), "package_pin": PACKAGE + "@" + VERSION,
         "registry": REGISTRY, "root_integrity": SRI, "root_sha1": SHA1,
         "official_sha256": OFFICIAL_SHA, "sop_sha256": SOP_SHA,
         "trusted_node_paths": list(NODE_PATHS), "max_seconds": LIMIT_SECONDS,
         "max_attempts": 1, "write_scope": "isolated_candidate_only",
         "read_only": True, "no_model_call": True, "research_only": True,
         "trading_forbidden": True, "ignore_scripts": True,
         "profile_initialization": False, "web_boot": False}
PROJECT_BYTES = custody._encoded({"name": "qf-isolated-dsh-candidate", "version": "1.0.0",
                                  "private": True, "dependencies": {PACKAGE: VERSION}})
STAGES = ("node-version", "npm-lock", "npm-ci", "cli-version", "cli-help")
_PARAMS = {"maintenance_contract", "read_only", "no_model_call", "research_only", "trading_forbidden"}
_ENVELOPE = {"live_forbidden", "deploy_forbidden"}
_CODES = frozenset({
    "native_claimed_worker_required", "fixed_task_required", "fixed_params_required",
    "literal_true_guards_required", "current_claim_required", "claim_changed",
    "original_work_required", "release_namespace_required", "package_binding_required",
    "manifest_scope_required", "package_file_unbound", "package_file_mismatch",
    "official_pin_mismatch", "package_changed", "tool_changed", "trusted_node_required",
    "adjacent_npm_metadata_required", "unsupported_node_version", "installation_metadata_held",
    "total_deadline_exceeded", "candidate_parent_missing", "existing_candidate_held",
    "intent_binding_mismatch", "stage_failed", "stage_timeout", "stage_output_limit",
    "windows_job_required", "whole_job_exit_unknown", "pipe_cleanup_unknown",
    "output_capture_failed", "durable_launch_proof_missing", "footprint_bound",
    "unsafe_tree_path", "lock_schema_required", "lock_package_required",
    "lock_source_rejected", "lock_integrity_required", "root_sri_mismatch",
    "lock_changed", "tarball_integrity_mismatch", "installed_package_mismatch",
    "cli_version_mismatch", "cli_help_mismatch", "profile_write_rejected",
    "ready_receipt_mismatch", "ready_tree_mismatch", "immutable_bytes_conflict",
    "duplicate_json_key", "reparse_path_rejected", "hardlink_rejected",
    "nonregular_or_oversized_file", "file_changed_during_open", "file_changed_during_read",
    "unsafe_windows_path", "credential_like_content_redacted", "text_utf8_required",
    "REQUIRED_FILE_MISSING", "ACCESS_DENIED", "CANDIDATE_INSTALL_FAILED_REDACTED",
    "stage_receipt_persistence_failed",
    "job_creation_failed", "job_limits_failed", "job_assignment_failed", "thread_snapshot_failed",
    "primary_thread_resume_unconfirmed", "job_handle_unavailable", "process_scope_not_reusable",
})


class InstallError(custody.CustodyError):
    pass


def _need(ok, code):
    if not ok:
        raise InstallError(code)


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _left(deadline):
    remaining = deadline - time.monotonic()
    _need(remaining > 0, "total_deadline_exceeded")
    return remaining


def _claim(worker):
    claim = worker._current_claim_context
    _need(isinstance(worker.config, dict) and worker.config.get("current_task") == TASK_ID and
          isinstance(claim, dict) and claim.get("task_id") == TASK_ID and
          all(isinstance(claim.get(k), str) and 0 < len(claim[k]) <= 256 and
              not any(ord(c) < 32 for c in claim[k])
              for k in ("claim_id", "lease_token", "worker_generation")) and
          claim["worker_generation"] == worker._runtime_instance_id, "current_claim_required")
    return {k: claim[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}


def _hash_file(path, limit, deadline):
    """Guarded streaming hash, including SHA-1/SHA-512 for the fixed npm tarball."""
    _left(deadline)
    custody._plain(path)
    before = path.lstat()
    _need(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= limit,
          "nonregular_or_oversized_file")
    signature = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    hashes = {name: hashlib.new(name) for name in ("sha256", "sha512", "sha1")}
    count = 0
    with path.open("rb") as stream:
        _need(signature(os.fstat(stream.fileno())) == signature(before), "file_changed_during_open")
        while True:
            _left(deadline)
            chunk = stream.read(min(1024 * 1024, limit + 1 - count))
            if not chunk:
                break
            count += len(chunk)
            _need(count <= limit, "nonregular_or_oversized_file")
            for hasher in hashes.values():
                hasher.update(chunk)
        _need(signature(os.fstat(stream.fileno())) == signature(before), "file_changed_during_read")
    custody._plain(path)
    _need(signature(path.lstat()) == signature(before) and count == before.st_size,
          "file_changed_during_read")
    return dict(bytes=count, **{k: h.hexdigest() for k, h in hashes.items()})


def _immutable(path, raw):
    custody._plain(path)
    if path.exists():
        _need(custody._read(path, MAX_LOCK) == raw, "immutable_bytes_conflict")
        return
    with path.open("xb") as stream:
        custody._plain(path)
        _need(os.fstat(stream.fileno()).st_nlink == 1, "hardlink_rejected")
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    custody._sync_dir(path.parent)
    _need(custody._read(path, MAX_LOCK) == raw, "immutable_bytes_conflict")


def _relative(name):
    _need(isinstance(name, str) and 0 < len(name) <= 1024 and "\\" not in name and
          not name.startswith("/") and "//" not in name, "unsafe_tree_path")
    maintenance._windows_path("D:\\" + name.replace("/", "\\"))
    return name


def _authenticate(worker, deadline):
    _need(maintenance._windows_path(str(worker.work_dir)) == maintenance._windows_path(str(WORK)),
          "original_work_required")
    custody._plain(Path(__file__))
    package = Path(__file__).parent
    native = maintenance._windows_path(str(package))
    _need(maintenance._windows_path(str(WORK)) / "worker_releases" in native.parents,
          "release_namespace_required")
    pointer_raw = custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)
    manifest_raw = custody._read(package / "worker_release_manifest.json", 2 * 1024 * 1024)
    pointer, manifest = custody._json(pointer_raw), custody._json(manifest_raw)
    _need(isinstance(pointer, dict) and isinstance(manifest, dict), "package_binding_required")
    identity = custody._sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode())
    _need(pointer.get("node_id") == "local-01" and
          maintenance._windows_path(pointer.get("release_dir")) == native and
          pointer.get("manifest_identity_hash") == identity == pointer.get("task_pinned_manifest_identity_hash")
          and all(isinstance(manifest.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", manifest[k]) and
                  pointer.get(k) == manifest[k] for k in ("source_hash", "package_hash")) and
          manifest["source_hash"] == worker._runtime_source_hash, "package_binding_required")
    _need(custody._encoded(manifest.get("harness_candidate_install")) == custody._encoded(SCOPE),
          "manifest_scope_required")
    files = manifest.get("files")
    _need(isinstance(files, list) and 0 < len(files) <= 10000, "package_file_unbound")
    entries, seen = {}, set()
    for entry in files:
        _need(isinstance(entry, dict), "package_file_unbound")
        name = _relative(entry.get("path"))
        _need(name.casefold() not in seen, "package_file_unbound")
        seen.add(name.casefold())
        if name in SOURCES + ASSETS:
            _need(type(entry.get("size_bytes")) is int and entry["size_bytes"] > 0 and
                  isinstance(entry.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]),
                  "package_file_unbound")
            entries[name] = entry
    _need(set(entries) == set(SOURCES + ASSETS), "package_file_unbound")
    pins = []
    for name, entry in entries.items():
        path = package / name
        digest = _hash_file(path, 4 * 1024 * 1024 if name in SOURCES else 128 * 1024, deadline)
        _need(digest["sha256"] == entry["sha256"] and digest["bytes"] == entry["size_bytes"],
              "package_file_mismatch")
        pins.append({"path": path, "sha256": digest["sha256"], "bytes": digest["bytes"]})
    _need(entries["local_worker_client.py"]["sha256"] == manifest["source_hash"] and
          entries[ASSETS[0]]["sha256"] == SOP_SHA and entries[ASSETS[2]]["sha256"] == OFFICIAL_SHA,
          "official_pin_mismatch")
    maintenance._safe_text(custody._read(package / ASSETS[0], 128 * 1024))
    maintenance._safe_text(custody._read(package / ASSETS[1], 128 * 1024))
    raw = custody._read(package / ASSETS[2], 128 * 1024)
    official = custody._json(maintenance._safe_json(raw).encode())
    artifact = official.get("selectedWindowsartifact", {})
    _need(artifact.get("package") == PACKAGE and artifact.get("version") == VERSION and
          artifact.get("URLs", {}).get("tarball") == TARBALL and
          artifact.get("SHAprovider", {}).get("sha512SRI") == SRI and
          artifact.get("SHAprovider", {}).get("sha1") == SHA1, "official_pin_mismatch")
    harness = importlib.import_module("deepseek_harness_canary")
    scope_module = importlib.import_module("qf_process_scope")
    _need(all(Path(module.__file__).parent == package
              for module in (custody, maintenance, harness, scope_module)), "package_binding_required")
    return {"package": package, "manifest_identity": identity, "pins": pins,
            "pointer_sha": custody._sha(pointer_raw), "manifest_sha": custody._sha(manifest_raw),
            "installer_sha": entries["qf_harness_candidate_install.py"]["sha256"], "harness": harness}


def _tools(context, deadline):
    harness = context["harness"]
    def read_file(value, limit, keep=False):
        path = Path(str(maintenance._windows_path(value)))
        custody._plain(path)
        result = harness._routing_file(str(path), limit, keep)
        custody._plain(path)
        _left(deadline)
        return result
    def exists(value):
        path = Path(str(maintenance._windows_path(value)))
        custody._plain(path)
        return path.is_file()
    try:
        route = harness._routing_installation(os.environ, harness.shutil.which, read_file, exists,
                                              node_lookup=harness._routing_node_lookup)
    except (harness.RoutingIdentityError, OSError, ValueError):
        raise InstallError("installation_metadata_held") from None
    node = Path(str(maintenance._windows_path(route["node"])))
    _need(maintenance._windows_path(str(node)) in [maintenance._windows_path(p) for p in NODE_PATHS],
          "trusted_node_required")
    npm_root = node.parent / "node_modules" / "npm"
    npm_cli = npm_root / "bin" / "npm-cli.js"
    npm_metadata = custody._json(custody._read(npm_root / "package.json", 262144))
    _need(isinstance(npm_metadata, dict) and npm_metadata.get("name") == "npm" and
          isinstance(npm_metadata.get("version"), str) and
          re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", npm_metadata["version"]) and
          npm_metadata.get("bin", {}).get("npm") == "bin/npm-cli.js", "adjacent_npm_metadata_required")
    pins = [{"path": Path(item["path"]), "sha256": item["sha256"], "bytes": item["bytes"]}
            for item in route["files"]]
    for path in (npm_cli, npm_root / "package.json"):
        record = _hash_file(path, 4 * 1024 * 1024, deadline)
        pins.append({"path": path, "sha256": record["sha256"], "bytes": record["bytes"]})
    _need(custody._read(npm_cli, 4 * 1024 * 1024).splitlines()[0] == b"#!/usr/bin/env node",
          "adjacent_npm_metadata_required")
    public = {"node": str(node), "npm_cli": str(npm_cli), "npm_version": npm_metadata["version"],
              "existing_dsh_version": route["dsh_version"],
              "launcher": route["launcher"], "files": [dict(path=str(p["path"]),
                 sha256=p["sha256"], bytes=p["bytes"]) for p in pins],
              "trust_basis": "OBSERVED_PROGRAMFILES_INSTALLATION_NOT_UPSTREAM_SIGNATURE"}
    maintenance._safe_text(custody._encoded(public))
    return {"node": node, "npm": npm_cli, "pins": pins, "public": public}


def _gate(worker, claim, context, tools, deadline):
    _left(deadline)
    _need(_claim(worker) == claim, "claim_changed")
    _need(custody._sha(custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)) ==
          context["pointer_sha"] and custody._sha(custody._read(context["package"] /
          "worker_release_manifest.json", 2 * 1024 * 1024)) == context["manifest_sha"], "package_changed")
    for code, pins in (("package_changed", context["pins"]), ("tool_changed", tools["pins"])):
        for pin in pins:
            record = _hash_file(pin["path"], MAX_FILE, deadline)
            _need(record["sha256"] == pin["sha256"] and record["bytes"] == pin["bytes"], code)


def _inventory(root, deadline, hashes=True, exclude=()):
    custody._plain(root)
    pending, seen, files, directories, total, checked_total = [root], set(), [], 0, 0, 0
    while pending:
        _left(deadline)
        directory = pending.pop()
        directories += 1
        _need(directories <= MAX_DIRS, "footprint_bound")
        custody._plain(directory)
        with os.scandir(directory) as entries:
            for entry in entries:
                _left(deadline)
                path = Path(entry.path)
                custody._plain(path)
                relative = _relative(path.relative_to(root).as_posix())
                _need(relative.casefold() not in seen, "unsafe_tree_path")
                seen.add(relative.casefold())
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                    continue
                _need(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_FILE, "footprint_bound")
                checked_total += info.st_size
                _need(checked_total <= MAX_BYTES and len(files) < MAX_FILES, "footprint_bound")
                if relative in exclude:
                    continue
                total += info.st_size
                record = {"path": relative, "bytes": info.st_size}
                if hashes:
                    record["sha256"] = _hash_file(path, MAX_FILE, deadline)["sha256"]
                files.append(record)
    return {"files": sorted(files, key=lambda f: f["path"]), "directory_count": directories,
            "file_count": len(files), "total_bytes": total}


def _env(tools):
    node_directory = str(tools["node"].parent)
    return {"SystemRoot": r"C:\Windows", "WINDIR": r"C:\Windows", "PATH": node_directory,
            "PATHEXT": ".EXE", "HOME": str(ROOT / "home"), "USERPROFILE": str(ROOT / "home"),
            "APPDATA": str(ROOT / "home" / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(ROOT / "home" / "AppData" / "Local"),
            "TEMP": str(ROOT / "temp"), "TMP": str(ROOT / "temp"), "DSH_HOME": str(ROOT / "dsh-home"),
            "npm_config_cache": str(ROOT / "cache"), "npm_config_userconfig": str(ROOT / "user.npmrc"),
            "npm_config_globalconfig": str(ROOT / "global.npmrc"), "npm_config_registry": REGISTRY,
            "npm_config_fetch_retries": "0", "npm_config_ignore_scripts": "true",
            "npm_config_audit": "false", "npm_config_fund": "false", "NO_COLOR": "1", "CI": "true"}


def _argv(tools):
    node, npm = str(tools["node"]), str(tools["npm"])
    flags = ["--ignore-scripts", "--no-audit", "--no-fund", "--registry=" + REGISTRY,
             "--cache=" + str(ROOT / "cache"), "--userconfig=" + str(ROOT / "user.npmrc"),
             "--globalconfig=" + str(ROOT / "global.npmrc"), "--prefix=" + str(ROOT / "project"),
             "--fetch-retries=0", "--fetch-timeout=90000", "--loglevel=error"]
    entry = str(ROOT / "project" / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js")
    return ((node, "--version"), tuple([node, npm, "install", "--package-lock-only", "--save-exact",
                                      *flags, PACKAGE + "@" + VERSION]),
            tuple([node, npm, "ci", *flags]), (node, entry, "--version"), (node, entry, "--help"))


def _run_stage(stage, argv, env, worker, claim, context, tools, deadline, evidence):
    _gate(worker, claim, context, tools, deadline)
    cwd = ROOT / "project"
    record = {"stage": stage, "argv": list(argv), "cwd": str(cwd), "started_at_utc": _utc(),
              "window": "CREATE_NO_WINDOW", "shell": False, "pid": None, "status": "HELD",
              "first_cause": None, "whole_job": None, "cleanup_errors": []}
    _immutable(ROOT / (stage + ".intent.json"), custody._encoded(record))
    scope, proc, readers = None, None, []
    parts = {"stdout": bytearray(), "stderr": bytearray()}
    counts = {"stdout": 0, "stderr": 0}
    overflow, capture_error = threading.Event(), threading.Event()
    def drain(stream, name):
        try:
            while chunk := stream.read(4096):
                counts[name] += len(chunk)
                if len(parts[name]) + len(chunk) > MAX_OUTPUT:
                    overflow.set()
                else:
                    parts[name].extend(chunk)
        except (OSError, ValueError):
            capture_error.set()
    stage_deadline = min(deadline - 3, time.monotonic() + (30 if stage in
                        ("node-version", "cli-version", "cli-help") else 240))
    try:
        _need(stage_deadline > time.monotonic(), "total_deadline_exceeded")
        scope = ProcessScope()
        _need(scope.platform == "windows_job", "windows_job_required")
        proc = scope.launch(list(argv), cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, close_fds=True,
            creationflags=0x08000000)
        record["pid"] = proc.pid
        _need(scope.containment_established, "windows_job_required")
        _immutable(ROOT / (stage + ".launch.json"), custody._encoded(record))
        for name in parts:
            thread = threading.Thread(target=drain, args=(getattr(proc, name), name), daemon=True)
            thread.start()
            readers.append(thread)
        next_scan = time.monotonic()
        while proc.poll() is None:
            _need(time.monotonic() < stage_deadline, "stage_timeout")
            _need(not overflow.is_set(), "stage_output_limit")
            _need(_claim(worker) == claim, "claim_changed")
            if time.monotonic() >= next_scan:
                _inventory(ROOT, deadline, hashes=False)
                next_scan = time.monotonic() + 2
            time.sleep(min(.05, max(0, stage_deadline - time.monotonic())))
        record["returncode"] = proc.returncode
        _need(proc.returncode == 0, "stage_failed")
    except Exception as exc:
        record["first_cause"] = _reason(exc)
    finally:
        if scope is not None:
            try:
                record["whole_job"] = scope.finish(timeout=min(2, max(0, deadline - time.monotonic())))
            except Exception:
                record["whole_job"] = {"status": "UNKNOWN", "tree_exit_confirmed": False}
                record["cleanup_errors"].append("job_finish_failed")
        for reader in readers:
            try:
                reader.join(timeout=min(.2, max(0, deadline - time.monotonic())))
            except Exception:
                record["cleanup_errors"].append("pipe_join_failed")
        readers_alive = False
        for reader in readers:
            try:
                readers_alive = reader.is_alive() or readers_alive
            except Exception:
                readers_alive = True
                record["cleanup_errors"].append("pipe_state_unknown")
        if readers_alive:
            record["first_cause"] = record["first_cause"] or "pipe_cleanup_unknown"
        if proc is not None and not readers_alive:
            for name in parts:
                try:
                    stream = getattr(proc, name)
                    if stream is not None:
                        stream.close()
                except Exception:
                    record["cleanup_errors"].append("pipe_close_failed")
        proof = record["whole_job"] or {}
        if not isinstance(proof, dict):
            proof = record["whole_job"] = {"status": "UNKNOWN", "tree_exit_confirmed": False}
        if not (proof.get("platform") == "windows_job" and proof.get("tree_exit_confirmed") is True
                and proof.get("containment_established") is True and proof.get("active_processes") == 0
                and proof.get("close_succeeded") is True):
            record["first_cause"] = record["first_cause"] or "whole_job_exit_unknown"
        if record["cleanup_errors"]:
            record["first_cause"] = record["first_cause"] or "pipe_cleanup_unknown"
        if overflow.is_set() or capture_error.is_set():
            record["first_cause"] = record["first_cause"] or ("stage_output_limit"
                if overflow.is_set() else "output_capture_failed")
        record.update(finished_at_utc=_utc(), stdout_bytes=counts["stdout"], stderr_bytes=counts["stderr"],
            stdout_sha256=custody._sha(bytes(parts["stdout"])), stderr_sha256=custody._sha(bytes(parts["stderr"])),
            output_hash_semantics="FULL_CAPTURE" if not (overflow.is_set() or capture_error.is_set())
                                  else "BOUNDED_CAPTURE_NOT_FULL")
        record["status"] = "COMPLETED" if record["first_cause"] is None else "HELD"
        evidence["stages"].append(record)
        try:
            _immutable(ROOT / (stage + ".receipt.json"), custody._encoded(record))
        except Exception:
            record["first_cause"] = record["first_cause"] or "stage_receipt_persistence_failed"
            record.update(status="HELD", receipt_persistence="UNKNOWN")
    _need(record["first_cause"] is None, record["first_cause"] or "stage_failed")
    return bytes(parts["stdout"]), bytes(parts["stderr"])


def _node_version(raw):
    text = raw.decode("ascii").strip()
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", text)
    _need(match is not None, "unsupported_node_version")
    major, minor, _ = map(int, match.groups())
    _need((major == 22 and minor >= 19) or major >= 24, "unsupported_node_version")
    return text


def _sri(value):
    _need(isinstance(value, str) and value.startswith("sha512-"), "lock_integrity_required")
    try:
        digest = base64.b64decode(value[7:], validate=True)
    except ValueError:
        raise InstallError("lock_integrity_required") from None
    _need(len(digest) == 64 and base64.b64encode(digest).decode() == value[7:], "lock_integrity_required")
    return digest


_REGISTRY_NAME = re.compile(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*")
_RANGE_PART = r"(?:0|[1-9][0-9]{0,8}|[xX*])"
_RANGE_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_RANGE_WILDCARD = r"[xX*]"
_RANGE_IDENTIFIER = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_RANGE_VERSION = (r"v?(?:" + _RANGE_NUMBER + r"\." + _RANGE_NUMBER + r"\." + _RANGE_NUMBER +
    r"(?:-" + _RANGE_IDENTIFIER + r")?(?:\+" + _RANGE_IDENTIFIER + r")?|" +
    _RANGE_NUMBER + r"(?:\.(?:" + _RANGE_NUMBER + r"(?:\." + _RANGE_PART + r")?|" +
    _RANGE_WILDCARD + r"(?:\." + _RANGE_WILDCARD + r")?))?|" +
    _RANGE_WILDCARD + r"(?:\." + _RANGE_WILDCARD + r"){0,2})")


def _registry_range_or_tag(value):
    # Deliberately narrower than npm-package-arg: unsupported forms stay HELD.
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,63}", value):
        return True
    clauses = value.split("||")
    if len(clauses) > 8:
        return False
    for clause in clauses:
        clause = clause.strip(" ")
        if re.fullmatch(_RANGE_VERSION + r" +\- +" + _RANGE_VERSION, clause):
            continue
        clause = re.sub(r"(<=|>=|[<>=~^]) +", r"\1", clause)
        tokens = [part for part in clause.split(" ") if part]
        if not tokens or len(tokens) > 8 or not all(re.fullmatch(
                r"(?:<=|>=|[<>=~^])?" + _RANGE_VERSION, part) for part in tokens):
            return False
    return True


def _registry_spec(value):
    if (not isinstance(value, str) or not 0 < len(value) <= 512 or value != value.strip(" ") or
            any(ord(c) < 32 or ord(c) > 126 for c in value)):
        return False
    if value.startswith("npm:"):
        alias = re.fullmatch(r"npm:((?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*)@(.+)", value)
        return bool(alias and len(alias[1]) <= 214 and alias[2] == alias[2].strip(" ") and
                    _registry_range_or_tag(alias[2]))
    return _registry_range_or_tag(value)


def _validate_lock(raw):
    lock = custody._json(raw)
    project = custody._json(PROJECT_BYTES)
    _need(isinstance(lock, dict) and lock.get("lockfileVersion") == 3 and
          set(lock) <= {"name", "version", "lockfileVersion", "requires", "packages"} and
          lock.get("name") == project["name"] and lock.get("version") == project["version"],
          "lock_schema_required")
    packages = lock.get("packages")
    _need(isinstance(packages, dict) and 1 < len(packages) <= 10000 and
          isinstance(packages.get(""), dict) and packages[""].get("dependencies") == {PACKAGE: VERSION},
          "lock_package_required")
    _need(set(packages[""]) <= {"name", "version", "private", "dependencies"}, "lock_package_required")
    root_name = "node_modules/" + PACKAGE
    _need(root_name in packages, "lock_package_required")
    seen = set()
    for location, metadata in packages.items():
        if not location:
            continue
        _relative(location)
        _need(location.startswith("node_modules/") and location.casefold() not in seen and
              isinstance(metadata, dict) and ("link" not in metadata or metadata["link"] is False) and
              isinstance(metadata.get("version"), str), "lock_package_required")
        seen.add(location.casefold())
        resolved = metadata.get("resolved")
        _need(isinstance(resolved, str), "lock_source_rejected")
        url = urlsplit(resolved)
        decoded = unquote(url.path)
        _need(url.scheme == "https" and url.netloc == "registry.npmjs.org" and
              not url.query and not url.fragment and "/-/" in decoded and decoded.endswith(".tgz") and
              not any(p in (".", "..") for p in decoded.split("/")) and
              not any(c in decoded for c in "\\\r\n\x00"), "lock_source_rejected")
        _sri(metadata.get("integrity"))
        for field in ("dependencies", "optionalDependencies", "peerDependencies"):
            declarations = metadata.get(field, {})
            _need(isinstance(declarations, dict) and all(isinstance(k, str) and len(k) <= 214 and
                  _REGISTRY_NAME.fullmatch(k) and _registry_spec(v)
                  for k, v in declarations.items()), "lock_source_rejected")
    root = packages[root_name]
    _need(root.get("version") == VERSION and root.get("resolved") == TARBALL and
          root.get("integrity") == SRI, "root_sri_mismatch")
    return {"sha256": custody._sha(raw), "bytes": len(raw), "package_count": len(packages) - 1,
            "root_integrity": SRI, "all_sources": "HTTPS_NPM_REGISTRY_TARBALLS",
            "all_integrities": "CANONICAL_SHA512", "lockfile_version": 3}


def _tarball(deadline):
    digest = _sri(SRI).hex()
    path = ROOT / "cache" / "_cacache" / "content-v2" / "sha512" / digest[:2] / digest[2:4] / digest[4:]
    record = _hash_file(path, MAX_FILE, deadline)
    _need(record["sha512"] == digest and record["sha1"] == SHA1, "tarball_integrity_mismatch")
    return dict(record, path=str(path), verification="ACTUAL_CACHE_CONTENT_SHA1_SHA512_AND_SHA256")


def _installed(deadline):
    directory = ROOT / "project" / "node_modules" / "@deepseek-ai" / "dsh"
    raw = custody._read(directory / "package.json", 262144)
    package = custody._json(raw)
    _need(isinstance(package, dict) and package.get("name") == PACKAGE and
          package.get("version") == VERSION and package.get("bin") == {"dsh": "lib/bin.js"},
          "installed_package_mismatch")
    entry = directory / "lib" / "bin.js"
    _need(custody._read(entry, 4 * 1024 * 1024).splitlines()[0].rstrip() == b"#!/usr/bin/env node",
          "installed_package_mismatch")
    return {"name": PACKAGE, "version": VERSION, "package_json_sha256": custody._sha(raw),
            "entry": str(entry), "entry_sha256": _hash_file(entry, 4 * 1024 * 1024, deadline)["sha256"]}


def _ready_identity(context, tools):
    return {"contract": CONTRACT, "task_id": TASK_ID, "candidate": str(ROOT),
            "scope_sha256": custody._sha(custody._encoded(SCOPE)), "installer_sha256": context["installer_sha"],
            "official_sha256": OFFICIAL_SHA, "sop_sha256": SOP_SHA,
            "tools_sha256": custody._sha(custody._encoded(tools["public"]))}


def _reconcile(context, tools, deadline):
    custody._plain(ROOT)
    _need(not (ROOT / "HELD.json").exists(), "existing_candidate_held")
    _need((ROOT / "READY.json").is_file(), "existing_candidate_held")
    raw = custody._read(ROOT / "READY.json", MAX_LOCK)
    ready = custody._json(raw)
    _need(isinstance(ready, dict) and ready.get("identity") == _ready_identity(context, tools) and
          ready.get("status") == "IMMUTABLE_READY" and custody._encoded(ready) == raw,
          "ready_receipt_mismatch")
    stages = ready.get("stages")
    _need(isinstance(stages, list) and [s.get("stage") for s in stages] == list(STAGES),
          "ready_receipt_mismatch")
    for stage in stages:
        proof = stage.get("whole_job", {})
        _need(stage.get("status") == "COMPLETED" and stage.get("first_cause") is None and
              stage.get("returncode") == 0 and proof.get("platform") == "windows_job" and
              proof.get("tree_exit_confirmed") is True and proof.get("close_succeeded") is True and
              proof.get("active_processes") == 0 and proof.get("containment_established") is True and
              custody._read(ROOT / (stage["stage"] + ".receipt.json"), MAX_LOCK) == custody._encoded(stage),
              "ready_receipt_mismatch")
    inventory_raw = custody._read(ROOT / "installed-inventory.json", MAX_LOCK)
    _need(custody._sha(inventory_raw) == ready.get("inventory_sha256"), "ready_receipt_mismatch")
    actual = _inventory(ROOT, deadline, exclude=("READY.json", "installed-inventory.json"))
    _need(actual == custody._json(inventory_raw), "ready_tree_mismatch")
    _need(_validate_lock(custody._read(ROOT / "project" / "package-lock.json", MAX_LOCK)) == ready.get("lock")
          and _installed(deadline) == ready.get("installed") and _tarball(deadline) == ready.get("tarball"),
          "ready_receipt_mismatch")
    _node_version(ready.get("node_version", "").encode())
    return ready, custody._sha(raw)


def _reason(exc):
    if isinstance(exc, (custody.CustodyError, OSError, RuntimeError)) and str(exc) in _CODES:
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "REQUIRED_FILE_MISSING"
    if isinstance(exc, PermissionError):
        return "ACCESS_DENIED"
    return "CANDIDATE_INSTALL_FAILED_REDACTED"


def run_install(task_id, params, *, worker):
    deadline = time.monotonic() + LIMIT_SECONDS
    evidence = {"contract": CONTRACT, "status_ok": False, "phase": "VALIDATING", "candidate": str(ROOT),
        "read_only": False, "production_read_only": True, "no_model_call": True, "research_only": True,
        "trading_forbidden": True, "candidate_directory_modified": False, "stages": [],
        "max_seconds": LIMIT_SECONDS, "attempts_allowed": 1, "autoretry": False,
        "production_routing_modified": False, "formal_freqtrade_default_modified": False,
        "global_temp_modified": False, "global_path_modified": False, "old_dsh_replaced": False,
        "profile_initialization_invoked": False, "web_boot_invoked": False, "result_accepted": False,
        "network_sandbox": "NOT_CLAIMED_WINDOWS_JOB_IS_PROCESS_CONTAINMENT_ONLY"}
    owned = False
    try:
        _need(platform.system() == "Windows" and worker.node_id == "local-01", "native_claimed_worker_required")
        _need(task_id == TASK_ID, "fixed_task_required")
        _need(isinstance(params, dict) and _PARAMS <= set(params) <= _PARAMS | _ENVELOPE and
              params.get("maintenance_contract") == CONTRACT, "fixed_params_required")
        _need(all(params[k] is True for k in set(params) - {"maintenance_contract"}),
              "literal_true_guards_required")
        claim = _claim(worker)
        evidence["failure_stage"] = "AUTHENTICATING_PACKAGE"
        context = _authenticate(worker, deadline)
        evidence["failure_stage"] = "RESOLVING_EXISTING_TOOLS"
        tools = _tools(context, deadline)
        evidence.update(package_manifest_identity=context["manifest_identity"], tools=tools["public"],
            claim_id_sha256=custody._sha(claim["claim_id"].encode()),
            generation_sha256=custody._sha(claim["worker_generation"].encode()))
        maintenance._windows_path(str(ROOT))
        custody._plain(ROOT)
        _gate(worker, claim, context, tools, deadline)
        if ROOT.exists():
            evidence["failure_stage"] = "RECONCILING_EXISTING_CANDIDATE"
            ready, digest = _reconcile(context, tools, deadline)
            _gate(worker, claim, context, tools, deadline)
            evidence.update(status_ok=True, phase="EXISTING_READY_VERIFIED_NOT_REINSTALLED",
                ready_sha256=digest, ready=ready, failure_stage=None, commands_executed_this_call=0)
            return evidence
        _need(ROOT.parent.is_dir(), "candidate_parent_missing")
        ROOT.mkdir()  # Exclusive ownership: any collision remains an unknown held tree.
        owned = True
        evidence["candidate_directory_modified"] = True
        intent = {"identity": _ready_identity(context, tools), "status": "ONE_ATTEMPT_DURABLE_INTENT",
                  "started_at_utc": _utc(), "claim_id_sha256": evidence["claim_id_sha256"],
                  "generation_sha256": evidence["generation_sha256"], "stages": list(STAGES)}
        _immutable(ROOT / "intent.json", custody._encoded(intent))
        for name in ("project", "home", "dsh-home", "temp", "cache"):
            (ROOT / name).mkdir()
        for directory in (ROOT / "home" / "AppData" / "Roaming", ROOT / "home" / "AppData" / "Local"):
            directory.mkdir(parents=True)
        for path in (ROOT / "user.npmrc", ROOT / "global.npmrc", ROOT / "project" / ".npmrc"):
            _immutable(path, b"")
        _immutable(ROOT / "project" / "package.json", PROJECT_BYTES)
        env = _env(tools)
        evidence["child_environment_keys"] = sorted(env)
        commands = _argv(tools)
        evidence["failure_stage"] = STAGES[0]
        out, _ = _run_stage(STAGES[0], commands[0], env, worker, claim, context, tools, deadline, evidence)
        node_version = _node_version(out)
        evidence["failure_stage"] = STAGES[1]
        _run_stage(STAGES[1], commands[1], env, worker, claim, context, tools, deadline, evidence)
        lock_raw = custody._read(ROOT / "project" / "package-lock.json", MAX_LOCK)
        lock = _validate_lock(lock_raw)
        _need(custody._encoded(custody._json(custody._read(ROOT / "project" / "package.json", 262144)))
              == PROJECT_BYTES,
              "lock_package_required")
        _immutable(ROOT / "reviewed-lock.json", lock_raw)
        evidence["failure_stage"] = STAGES[2]
        _run_stage(STAGES[2], commands[2], env, worker, claim, context, tools, deadline, evidence)
        _need(custody._read(ROOT / "project" / "package-lock.json", MAX_LOCK) == lock_raw, "lock_changed")
        tarball, installed = _tarball(deadline), _installed(deadline)
        _inventory(ROOT, deadline, hashes=False)
        evidence["failure_stage"] = STAGES[3]
        out, _ = _run_stage(STAGES[3], commands[3], env, worker, claim, context, tools, deadline, evidence)
        version_text = maintenance._safe_text(out).strip()
        _need(version_text in (VERSION, "v" + VERSION, "dsh " + VERSION, "dsh v" + VERSION,
                               PACKAGE + " " + VERSION), "cli_version_mismatch")
        evidence["failure_stage"] = STAGES[4]
        out, _ = _run_stage(STAGES[4], commands[4], env, worker, claim, context, tools, deadline, evidence)
        help_text = maintenance._safe_text(out)
        _need("--help" in help_text and "--version" in help_text, "cli_help_mismatch")
        _need(not any((ROOT / "dsh-home").iterdir()), "profile_write_rejected")
        _gate(worker, claim, context, tools, deadline)
        inventory = _inventory(ROOT, deadline, exclude=("READY.json", "installed-inventory.json"))
        inventory_raw = custody._encoded(inventory)
        _immutable(ROOT / "installed-inventory.json", inventory_raw)
        ready = {"identity": _ready_identity(context, tools), "status": "IMMUTABLE_READY", "node_version": node_version,
            "lock": lock, "tarball": tarball, "installed": installed, "stages": evidence["stages"],
            "inventory_sha256": custody._sha(inventory_raw), "footprint": {k: inventory[k]
                for k in ("file_count", "directory_count", "total_bytes")}, "finished_at_utc": _utc(),
            "acceptance": "CANDIDATE_ONLY_NOT_PRODUCTION_OR_MODEL_QUALIFICATION"}
        _immutable(ROOT / "READY.json", custody._encoded(ready))
        verified, digest = _reconcile(context, tools, deadline)
        _gate(worker, claim, context, tools, deadline)
        evidence.update(status_ok=True, phase="IMMUTABLE_READY_NOT_ACCEPTANCE", ready=verified,
            ready_sha256=digest, failure_stage=None, commands_executed_this_call=5)
    except Exception as exc:
        evidence.update(status_ok=False, phase="HELD_NO_AUTORETRY", first_cause=_reason(exc))
        if owned:
            try:
                _immutable(ROOT / "HELD.json", custody._encoded({"contract": CONTRACT,
                    "first_cause": evidence["first_cause"], "failure_stage": evidence.get("failure_stage"),
                    "stages": evidence["stages"], "status": "HELD_NO_REPAIR_OR_REINSTALL", "at_utc": _utc()}))
            except Exception:
                evidence["held_intent_persistence"] = "UNKNOWN_REQUIRES_ORIGINAL_CUSTODY_REVIEW"
    return evidence
