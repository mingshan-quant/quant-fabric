"""Fixed Windows recon and package-authenticated handoff; no CLI or upload.

Main calls run_maintenance through the existing claimed Worker task and uploads
its returned evidence. The read_only request covers recon, NOT the three-file D
maintenance handoff. manifest.harness_maintenance must equal SCOPE exactly;
manifest.files must hash/size-bind the three assets and four executing sources.
No package identity helper that fetches manifests or walks all files is called.
This prepares a CodeBuddy receipt, never awakens or messages a CodeBuddy chat.
"""

import importlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import stat

import qf_worker_lifecycle as custody

CONTRACT = "qf-harness-maintenance-recon-20261008-v1"
TASK_ID = "qf-ft-upgrade-capacity-20261007-harness-recon-001"
WORK = Path(r"C:\quant-fabric\workers\local-01\work")
RECON = Path(r"C:\Users\v1784\CodeBuddy\20260729235716\recon-snapshot-20261008.md")
DESTINATION = Path(r"D:\quant-fabric\_maintenance\20261008\hub-handoff")
NAMESPACE = "harness-maintenance-20261008"
ASSETS = tuple(NAMESPACE + "/" + name for name in ("SOP.md", "SCOPE.md", "OFFICIAL.json"))
SOURCES = ("local_worker_client.py", "qf_harness_maintenance.py",
           "qf_worker_lifecycle.py", "deepseek_harness_canary.py")
MAX_TEXT = 128 * 1024
MAX_MANIFEST = 2 * 1024 * 1024
SCOPE = {"contract": CONTRACT, "task_id": TASK_ID, "node_id": "local-01",
         "namespace": NAMESPACE, "recon_path": str(RECON),
         "destination": str(DESTINATION), "read_only": True,
         "no_model_call": True, "research_only": True, "trading_forbidden": True,
         "write_scope": "handoff_assets_only"}
_PARAMS = {"maintenance_contract", "read_only", "no_model_call",
           "research_only", "trading_forbidden"}
_ENVELOPE = {"live_forbidden", "deploy_forbidden"}
_CODES = frozenset({
    "native_original_worker_required", "fixed_task_required", "fixed_params_required",
    "true_guards_required", "current_claim_required", "claim_changed",
    "original_work_required", "unsafe_windows_path", "release_namespace_required",
    "package_activation_binding_mismatch", "manifest_scope_mismatch",
    "manifest_files_malformed", "manifest_file_unbound", "package_source_mismatch",
    "asset_hash_or_size_mismatch", "package_changed", "text_utf8_required",
    "credential_like_content_redacted", "immutable_bytes_conflict",
    "handoff_readback_mismatch", "duplicate_json_key", "reparse_path_rejected",
    "hardlink_rejected", "nonregular_or_oversized_file", "file_changed_during_open",
    "file_changed_during_read", "process_field_rejected", "routing_read_scope_required",
})
_SECRET_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
    r"\b(?:Bearer|Basic)\s+[A-Za-z0-9+/_.=\-]{8,}",
    r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9\-]{12,}|AKIA[A-Z0-9]{16})\b",
    r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}",
    r"[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@",
    r"(?im)[\"'`]?\b(?:api[_ -]?key|access[_ -]?key(?:[_ -]?id)?|secret(?:[_ -]?key)?|client[_ -]?secret|password|passwd|pwd|(?:access|refresh|lease|auth)[_ -]?token|token|authorization|cookie|private[_ -]?key)[\"'`]?\s*[:=]\s*(?!\s*(?:\[\s*(?:SET|MISSING|REDACTED)\s*\]|null\b|none\b|false\b|[\"'](?:[\"']|\[REDACTED\])))[\"']?[^\s,;\]}]{3,}",
))


def _safe_text(raw):
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise custody.CustodyError("text_utf8_required") from None
    custody._need("\x00" not in text, "text_utf8_required")
    scan = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
    custody._need(not any(p.search(scan) for p in _SECRET_PATTERNS),
                  "credential_like_content_redacted")
    return text


def _safe_json(raw):
    value = custody._json(raw)
    custody._need(isinstance(value, dict), "manifest_files_malformed")
    # This is reviewed public cookie annotation, not a cookie credential value.
    cookie_annotation = {"defaultLifetimeDays": 30, "HttpOnly": True,
        "SameSite": "Strict", "Path": "/", "SecureOnBuiltinHTTP": False,
        "bindsHostAndPort": True}
    sensitive = re.compile(r"(?i)(api[_ -]?key|access[_ -]?key(?:[_ -]?id)?|"
        r"secret(?:[_ -]?key)?|client[_ -]?secret|password|passwd|pwd|"
        r"(?:access|refresh|lease|auth)[_ -]?token|token|authorization|cookie|private[_ -]?key)")
    pending = [(value, "", False, 0)]
    count = 0
    while pending:
        item, key, inherited, depth = pending.pop()
        count += 1
        custody._need(depth <= 64 and count <= 16384, "manifest_files_malformed")
        context = inherited or bool(sensitive.fullmatch(key))
        if sensitive.fullmatch(key) and isinstance(item, (dict, list)):
            custody._need(key.casefold() == "cookie" and isinstance(item, dict),
                          "credential_like_content_redacted")
        if isinstance(item, dict):
            if key.casefold() == "cookie":
                custody._need(set(item) == set(cookie_annotation) and
                    all(type(item[k]) is type(v) and item[k] == v
                        for k, v in cookie_annotation.items()), "credential_like_content_redacted")
            for child_key, child in item.items():
                _safe_text(child_key.encode("utf-8"))
                pending.append((child, child_key, context, depth + 1))
        elif isinstance(item, list):
            pending.extend((child, key, context, depth + 1) for child in item)
        elif isinstance(item, str):
            _safe_text(item.encode("utf-8"))
            if sensitive.fullmatch(key) or (context and key.casefold() in {"value", "content"}):
                custody._need(item in ("", "[SET]", "[MISSING]", "[REDACTED]"),
                              "credential_like_content_redacted")
    # Preserve original bytes/text; no serialization or source-content rewrite.
    text = raw.decode("utf-8")
    custody._need("\x00" not in text, "text_utf8_required")
    return text


def _windows_path(value):
    custody._need(isinstance(value, str) and 0 < len(value) <= 1024,
                  "unsafe_windows_path")
    drive, tail = ntpath.splitdrive(value)
    parts = re.split(r"[/\\]", tail)
    custody._need(re.fullmatch(r"[A-Za-z]:", drive) and tail.startswith(("/", "\\"))
                  and len(parts) <= 32 and not any(ord(c) < 32 for c in value)
                  and not any(c in tail for c in ':<>"|?*%!')
                  and not any(p in (".", "..") or p.endswith((" ", ".")) or
                      re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", p)
                      for p in parts if p), "unsafe_windows_path")
    return PureWindowsPath(value)


def _claim(worker):
    value = worker._current_claim_context
    custody._need(isinstance(worker.config, dict) and
                  worker.config.get("current_task") == TASK_ID and isinstance(value, dict)
                  and value.get("task_id") == TASK_ID and
                  all(isinstance(value.get(k), str) and 0 < len(value[k]) <= 256 and
                      not any(ord(c) < 32 for c in value[k])
                      for k in ("claim_id", "lease_token", "worker_generation")) and
                  value["worker_generation"] == worker._runtime_instance_id,
                  "current_claim_required")
    return {k: value[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}


def _unchanged_claim(worker, original):
    custody._need(_claim(worker) == original, "claim_changed")


def _release(worker):
    custody._need(_windows_path(str(worker.work_dir)) == _windows_path(str(WORK)),
                  "original_work_required")
    custody._plain(Path(__file__))
    package = Path(__file__).parent
    native = _windows_path(str(package))
    root = _windows_path(str(WORK)) / "worker_releases"
    custody._need(root in native.parents, "release_namespace_required")
    pointer_raw = custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)
    manifest_raw = custody._read(package / "worker_release_manifest.json", MAX_MANIFEST)
    pointer, manifest = custody._json(pointer_raw), custody._json(manifest_raw)
    custody._need(isinstance(pointer, dict) and isinstance(manifest, dict),
                  "package_activation_binding_mismatch")
    identity = custody._sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8"))
    custody._need(pointer.get("node_id") == "local-01" and
                  _windows_path(pointer.get("release_dir")) == native and
                  pointer.get("manifest_identity_hash") == identity ==
                  pointer.get("task_pinned_manifest_identity_hash") and
                  all(isinstance(manifest.get(k), str) and
                      re.fullmatch(r"[0-9a-f]{64}", manifest[k]) and
                      pointer.get(k) == manifest[k] for k in ("source_hash", "package_hash"))
                  and manifest["source_hash"] == worker._runtime_source_hash,
                  "package_activation_binding_mismatch")
    custody._need(manifest.get("harness_maintenance") == SCOPE and
                  custody._encoded(manifest["harness_maintenance"]) == custody._encoded(SCOPE),
                  "manifest_scope_mismatch")
    files = manifest.get("files")
    custody._need(isinstance(files, list) and 0 < len(files) <= 10000,
                  "manifest_files_malformed")
    entries, seen = {}, set()
    for item in files:
        custody._need(isinstance(item, dict) and isinstance(item.get("path"), str),
                      "manifest_files_malformed")
        name = item["path"]
        custody._need(name and "\\" not in name and not name.startswith("/") and
                      "//" not in name, "manifest_files_malformed")
        _windows_path("C:\\" + name.replace("/", "\\"))
        custody._need(name.casefold() not in seen, "manifest_files_malformed")
        seen.add(name.casefold())
        if name.casefold().startswith(NAMESPACE.casefold() + "/"):
            custody._need(name in ASSETS, "manifest_scope_mismatch")
        if name in (*SOURCES, *ASSETS):
            custody._need(type(item.get("size_bytes")) is int and item["size_bytes"] > 0
                          and isinstance(item.get("sha256"), str) and
                          re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
                          "manifest_file_unbound")
            entries[name] = item
    custody._need(set(entries) == set(SOURCES) | set(ASSETS), "manifest_file_unbound")
    for name in SOURCES:
        raw = custody._read(package / name, 4 * 1024 * 1024)
        custody._need(len(raw) == entries[name]["size_bytes"] and
                      custody._sha(raw) == entries[name]["sha256"], "package_source_mismatch")
        if name == "local_worker_client.py":
            custody._need(custody._sha(raw) == manifest["source_hash"], "package_source_mismatch")
    custody._need(Path(custody.__file__).parent == package, "package_source_mismatch")
    return package, entries, pointer_raw, manifest_raw, identity


def _package_unchanged(package, pointer_raw, manifest_raw):
    custody._need(custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)
                  == pointer_raw and custody._read(package / "worker_release_manifest.json",
                  MAX_MANIFEST) == manifest_raw, "package_changed")


def _process(harness):
    cwd = str(Path.cwd())
    _windows_path(cwd)
    custody._need(len(cwd) <= 1024, "process_field_rejected")
    _safe_text(cwd.encode("utf-8"))
    system = harness._is_system_process()
    return {"cwd": cwd, "pid": os.getpid(),
            "service_identity": "SYSTEM_TOKEN_CONFIRMED" if system else "SYSTEM_NOT_CONFIRMED",
            "token_sid": "S-1-5-18" if system else "NOT_EXPORTED_UNCONFIRMED",
            "identity_basis": "CURRENT_PROCESS_TOKEN_NOT_ENVIRONMENT_OR_SERVICE_QUERY"}


def _routing(harness):
    # Read the helper's bounded installation closure, never its Node probe.
    def exists(value):
        path = Path(str(_windows_path(value)))
        custody._plain(path)
        try:
            return stat.S_ISREG(path.lstat().st_mode)
        except FileNotFoundError:
            return False

    def read_file(value, limit, keep=False):
        path = Path(str(_windows_path(value)))
        allowed = {"dsh.cmd": 8192, "package.json": 262144,
                   "bin.js": 4194304, "node.exe": 134217728}
        custody._need(path.name.lower() in allowed and
                      0 < limit <= allowed[path.name.lower()], "routing_read_scope_required")
        custody._plain(path)
        record = harness._routing_file(str(path), limit, keep)
        custody._plain(path)
        return record

    try:
        route = harness._routing_installation(
            os.environ, harness.shutil.which, read_file, exists,
            node_lookup=harness._routing_node_lookup)
        fields = {key: route[key] for key in ("contract", "launcher", "anchor", "node",
                  "dsh_version", "launcher_grammar", "delegate_grammar", "launcher_basis",
                  "node_basis", "package_authenticity")}
        for key in ("launcher", "anchor", "node"):
            _windows_path(fields[key])
        fields["files"] = [{key: item[key] for key in ("role", "path", "sha256", "bytes")}
                           for item in route["files"]]
        custody._need(len(fields["files"]) <= 5, "process_field_rejected")
        _safe_text(json.dumps(fields).encode("utf-8"))
        return dict(fields, status_ok=True, no_model_call=True, read_only=True,
                    effective_routing="NOT_PROBED_REQUIRES_NODE_EXECUTION", loaded_model="NOT_BOOTED")
    except (harness.RoutingIdentityError, FileNotFoundError, PermissionError):
        return {"status_ok": False, "failure_reason": "ROUTING_METADATA_UNAVAILABLE_REDACTED",
                "no_model_call": True, "read_only": True, "loaded_model": "NOT_BOOTED",
                "effective_routing": "NOT_PROBED_REQUIRES_NODE_EXECUTION",
                "machine_installation_absent": "NOT_ASSERTED",
                "fixed_v1784_metadata": _user_metadata()}


def _user_metadata():
    """Fallback existence/metadata, NOT the service's effective selected route."""
    records = []
    for directory in (r"C:\Users\v1784\AppData\Roaming\npm",
                      r"C:\Users\v1784\AppData\Local\npm"):
        for relative, limit in (("dsh.cmd", 8192),
                (r"node_modules\@deepseek-ai\dsh\package.json", 262144)):
            path = Path(str(_windows_path(directory + "\\" + relative)))
            record = {"path": str(path), "effective_route": "NOT_ASSERTED"}
            try:
                custody._plain(path)
                raw = custody._read(path, limit)
                record.update(exists=True, sha256=custody._sha(raw), bytes=len(raw))
                if relative.endswith(".json"):
                    value = custody._json(raw)
                    custody._need(isinstance(value, dict) and value.get("name") == "@deepseek-ai/dsh"
                        and isinstance(value.get("version"), str) and
                        re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]{1,64})?", value["version"]),
                        "manifest_files_malformed")
                    record.update(package_name=value["name"], version=value["version"])
            except FileNotFoundError:
                record.update(exists=False, state="FIXED_PATH_MISSING_NOT_MACHINE_ABSENCE")
            except (custody.CustodyError, OSError, ValueError, TypeError, AttributeError):
                record.update(state="FIXED_METADATA_HELD_REDACTED")
            records.append(record)
    return records


def _copy_immutable(path, raw, evidence):
    custody._plain(path)
    if path.exists():
        custody._need(custody._read(path, MAX_TEXT) == raw, "immutable_bytes_conflict")
        return "EXISTING_IDENTICAL"
    # O_EXCL has no overwrite window; a crash leaves a held partial file.
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        custody._need(custody._read(path, MAX_TEXT) == raw, "immutable_bytes_conflict")
        return "EXISTING_IDENTICAL"
    evidence["maintenance_directory_modified"] = True
    evidence["created_files"].append(path.name)
    with os.fdopen(fd, "wb") as stream:
        custody._plain(path)
        custody._need(os.fstat(stream.fileno()).st_nlink == 1, "hardlink_rejected")
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    custody._sync_dir(path.parent)
    return "CREATED"


def run_maintenance(task_id, params, *, worker):
    evidence = {"contract": CONTRACT, "status_ok": False, "phase": "VALIDATING",
                "result_accepted": False, "read_only": False, "recon_read_only": True,
                "production_read_only": True,
                "no_model_call": True, "research_only": True, "trading_forbidden": True,
                "write_scope": str(DESTINATION), "maintenance_directory_modified": False,
                "created_files": [], "handoff": [], "production_config_modified": False,
                "global_temp_modified": False, "codebuddy_chat_awakened": False}
    try:
        custody._need(platform.system() == "Windows" and worker.node_id == "local-01",
                      "native_original_worker_required")
        custody._need(task_id == TASK_ID, "fixed_task_required")
        custody._need(isinstance(params, dict) and _PARAMS <= set(params) <= _PARAMS | _ENVELOPE
                      and params["maintenance_contract"] == CONTRACT, "fixed_params_required")
        custody._need(all(params[k] is True for k in set(params) - {"maintenance_contract"}),
                      "true_guards_required")
        claim = _claim(worker)
        evidence["failure_stage"] = "PACKAGE_AUTHENTICATION"
        package, entries, pointer_raw, manifest_raw, identity = _release(worker)
        harness = importlib.import_module("deepseek_harness_canary")
        custody._need(Path(harness.__file__).parent == package, "package_source_mismatch")
        evidence.update(maintenance_claim_verified=True,
                        claim_id_sha256=custody._sha(claim["claim_id"].encode()),
                        worker_generation_sha256=custody._sha(claim["worker_generation"].encode()),
                        package_manifest_identity_hash=identity,
                        package_manifest_sha256=custody._sha(manifest_raw))
        evidence["failure_stage"] = "RECON_READ"
        raw = custody._read(RECON, MAX_TEXT)
        evidence["recon"] = {"path": str(RECON), "sha256": custody._sha(raw), "bytes": len(raw)}
        evidence["recon"]["original_text"] = _safe_text(raw)
        evidence["failure_stage"] = "ASSET_VERIFICATION"
        assets = {}
        for name in ASSETS:
            raw = custody._read(package / name, MAX_TEXT)
            custody._need(len(raw) == entries[name]["size_bytes"] and
                          custody._sha(raw) == entries[name]["sha256"], "asset_hash_or_size_mismatch")
            (_safe_json if name.endswith(".json") else _safe_text)(raw)
            assets[Path(name).name] = raw
        evidence["failure_stage"] = "PROCESS_AND_ROUTING_OBSERVATION"
        evidence["process"] = _process(harness)
        evidence["routing"] = _routing(harness)
        evidence["failure_stage"] = "HANDOFF_PREFLIGHT"
        _windows_path(str(DESTINATION))
        custody._plain(DESTINATION)
        for name, raw in assets.items():
            target = DESTINATION / name
            custody._plain(target)
            if target.exists():
                custody._need(custody._read(target, MAX_TEXT) == raw, "immutable_bytes_conflict")
        _unchanged_claim(worker, claim)
        _package_unchanged(package, pointer_raw, manifest_raw)
        evidence["failure_stage"] = "HANDOFF_COPY_AND_READBACK"
        if not DESTINATION.exists():
            evidence["maintenance_directory_modified"] = True
            DESTINATION.mkdir(parents=True, exist_ok=True)
        custody._plain(DESTINATION)
        for name, raw in assets.items():
            _unchanged_claim(worker, claim)
            _package_unchanged(package, pointer_raw, manifest_raw)
            target = DESTINATION / name
            state = _copy_immutable(target, raw, evidence)
            readback = custody._read(target, MAX_TEXT)
            custody._need(readback == raw, "handoff_readback_mismatch")
            evidence["handoff"].append({"path": str(target), "state": state,
                "sha256": custody._sha(raw), "bytes": len(raw),
                "readback_sha256": custody._sha(readback), "readback_bytes": len(readback)})
        _unchanged_claim(worker, claim)
        _package_unchanged(package, pointer_raw, manifest_raw)
        evidence.update(status_ok=True, phase="MAINTENANCE_COMPLETED_NOT_ACCEPTANCE",
                        failure_stage=None, codebuddy_receipt="PREPARED_NOT_CHAT_DELIVERED")
    except (custody.CustodyError, OSError, ValueError, KeyError, TypeError, AttributeError,
            ImportError, RecursionError) as exc:
        reason = str(exc) if isinstance(exc, custody.CustodyError) else ""
        evidence.update(phase="MAINTENANCE_HELD", failure_reason=(reason if reason in _CODES
                        else "MAINTENANCE_FAILED_REDACTED"))
        if isinstance(exc, FileNotFoundError):
            evidence["failure_reason"] = "REQUIRED_FILE_MISSING"
        elif isinstance(exc, PermissionError):
            evidence["failure_reason"] = "REQUIRED_FILE_ACCESS_DENIED"
    return evidence
