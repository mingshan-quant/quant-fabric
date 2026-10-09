"""One claimed SYSTEM Worker snapshot; returns evidence to the existing finalizer.

No CLI, commands, model, network, own files or handoff writes. This is a new
activated-manifest scope, not the completed harness recon001 scope. Directory
pages are consumed lazily; limits and rejected originals are explicit gaps.
"""

from collections import deque
import base64
import json
import math
import os
from pathlib import Path
import platform
import re
import stat
import time
from urllib.parse import unquote

import qf_harness_maintenance as guarded
import qf_worker_lifecycle as custody

CONTRACT = "qf-factory-maintenance-snapshot-20261009-v3"
TASK_ID = "qf-factory-integration-20261008-b-snapshot-003"
WORK = guarded.WORK
ROOTS = (Path(r"D:\quant-fabric\_maintenance\20261008"),
         Path(r"D:\quant-fabric\_handoff\harness-onboarding-20261008"))
SOURCES = ("local_worker_client.py", "qf_factory_maintenance_snapshot.py",
           "qf_worker_lifecycle.py", "qf_harness_maintenance.py",
           "deepseek_harness_canary.py")
MAX_DEPTH = 2
PAGE_SIZE = 64
MAX_ENTRIES = 256
MAX_FILE = 128 * 1024
MAX_CONTENT = 2 * 1024 * 1024
MAX_SECONDS = 60
_REVIEWED_ORIGINALS = (
    {"root_id": 0, "normalized_path": "hub-handoff/sop.md", "bytes": 48365,
     "sha256": "c664affee9b28ddb0887bb7d9f0ada3a57ef87aabb3dff2b620708e90db0b0d2"},
    {"root_id": 0, "normalized_path": "hub-handoff/scope.md", "bytes": 1020,
     "sha256": "cb69c93287016603bd7d238fafc59091119c65001455c179b9bf5df4929a28f1"},
    {"root_id": 0, "normalized_path": "reports/recon-snapshot.md", "bytes": 24441,
     "sha256": "9d3c9cda888f76baa4bdb729d9415a7593b14417a5d094b87bee159c8e9c8ab7"})
SCOPE = {"contract": CONTRACT, "task_id": TASK_ID, "node_id": "local-01",
         "roots": [str(p) for p in ROOTS], "read_only": True,
         "no_model_call": True, "research_only": True, "trading_forbidden": True,
         "worker_token_sid": "S-1-5-18", "write_scope": "NONE",
         "max_directory_depth": MAX_DEPTH, "page_size": PAGE_SIZE,
         "max_entries": MAX_ENTRIES, "max_file_bytes": MAX_FILE,
         "max_content_bytes": MAX_CONTENT, "max_seconds": MAX_SECONDS,
         "extensions": [".md", ".json", ".txt"], "sources": list(SOURCES),
         "validation_revision": "r5-metadata-before-body-custody", "strict_json": True,
         "rejected_entry_metadata": "NOFOLLOW_LSTAT_SAFE_PARENT_REDACTED_NAME_V1",
         "system_token_basis": "DIRECT_CURRENT_PROCESS_TOKEN",
         "encoded_content_policy": "EXACT_PUBLIC_PROFILE_OPAQUE_VETO_ONLY",
         "path_validation": "WINDOWS_SYNTAX_SECRET_NAMES_AND_UNKNOWN_OPAQUE_NAME_HOLD",
         "public_artifact_profiles": [dict(row) for row in _REVIEWED_ORIGINALS],
         "unreviewed_body_holds": [{"root_id": 0, "normalized_path": "hub-handoff/official.json"}],
         "hardlink_policy": "REJECT_NO_EXCEPTIONS"}
_PARAMS = {"maintenance_contract", "read_only", "no_model_call",
           "research_only", "trading_forbidden"}
_ENVELOPE = {"live_forbidden", "deploy_forbidden"}
_SECRET_NAME = re.compile(
    r"(?i)(credential|secret|password|passwd|private|token|session|cookie|auth|"
    r"env|log|"
    r"(?:^|[._\- ])keys?(?:$|[._\- ])|\.pem(?:$|\.)|\.pfx(?:$|\.)|"
    r"\.p12(?:$|\.)|id_rsa|id_ed25519|ssh|config|settings|账户|密码|凭据|密钥|令牌)")
_SECRET_FIELDS = (
    r"(?:api[_ -]?key|access[_ -]?key(?:[_ -]?id)?|secret(?:[_ -]?key)?|"
    r"client[_ -]?secret|password|passwd|pwd|(?:access|refresh|lease|auth)[_ -]?token|"
    r"token|authorization|cookie|private[_ -]?key|credentials?|session(?:[_ -]?id)?|"
    r"signing[_ -]?key|账户|密码|凭据|密钥|令牌)")
_SECRET_KEY = re.compile(_SECRET_FIELDS, re.IGNORECASE)
_SECRET_FIELD = re.compile(r"[\"'`]?\b" + _SECRET_FIELDS +
    r"[\"'`]?\s*[:=]\s*(?P<value>\[(?:SET|MISSING|REDACTED)\]|"
    r'"[^"\r\n]*"|\'[^\'\r\n]*\'|[^\s,;}\]]+)', re.IGNORECASE)
_ENCODED_TOKEN = re.compile(r"(?<![A-Za-z0-9+/_=\-])([A-Za-z0-9+/_\-]{4,512}={0,2})"
                            r"(?![A-Za-z0-9+/_=\-])")
_SYNTAX = re.compile(r'''(?:https?://[^\s<>"'`]+|[A-Za-z]:[\\/][^\s<>"'`]+)''')
_COMPONENT = re.compile(r"(?<![A-Za-z0-9+_=\-])([A-Za-z0-9+_\-]{4,512}={0,2})(?![A-Za-z0-9+_=\-])")
_CODES = guarded._CODES | frozenset({"system_token_required", "manifest_scope_required",
    "package_binding_required", "source_unbound", "source_mismatch", "directory_changed",
    "directory_hardlink_rejected", "directory_required", "total_deadline_exceeded",
    "runtime_identity_changed", "opaque_encoded_content_redacted", "nonfinite_json_rejected"})
_ROOT_FAILURES = frozenset({"claim_changed", "package_changed", "total_deadline_exceeded",
    "current_claim_required", "runtime_identity_changed", "system_token_required"})


def _reason(exc):
    if isinstance(exc, custody.CustodyError) and str(exc) in _CODES:
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "MISSING"
    if isinstance(exc, PermissionError):
        return "ACCESS_DENIED"
    return "UNREADABLE_REDACTED"


def _scan_plain(text):
    scan = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
    # Hold encoded/opaque long runs before the legacy unbounded URL regex.
    custody._need(not re.search(r"[A-Za-z0-9+./_=\-]{513}", scan, re.IGNORECASE),
                  "credential_like_content_redacted")
    guarded._safe_text(text.encode("utf-8"))
    for match in _SECRET_FIELD.finditer(scan):
        value = match["value"].strip().rstrip(",;").strip().strip("\"'")
        custody._need(value in ("", "[SET]", "[MISSING]", "[REDACTED]", "null", "none", "false"),
                      "credential_like_content_redacted")


def _scan_encoded(text, *, reviewed=False, _depth=0):
    # Decode for checking only; the return text and SHA always bind original bytes.
    scan = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
    opaque = bool(re.search(r"\\x[0-9a-fA-F]{2}|%[0-9a-fA-F]{2}", scan))
    escaped = scan
    for _ in range(3):
        decoded = unquote(re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m[1], 16)), escaped),
                          errors="strict")
        _scan_plain(decoded)
        if decoded == escaped:
            break
        escaped = decoded
    else:
        custody._need(not re.search(r"\\x[0-9a-fA-F]{2}|%[0-9a-fA-F]{2}", escaped),
                      "opaque_encoded_content_redacted")
    tokens = {(match[1], match.start(1), match.end(1)) for match in _ENCODED_TOKEN.finditer(scan)}
    # Inspect payload components as well as whole runs, without granting syntax exemptions.
    for span in _SYNTAX.finditer(scan):
        start, end = span.span()
        tokens.update((match[1], start + match.start(1), start + match.end(1))
                      for match in _COMPONENT.finditer(scan[start:end]))
    for token, start, end in sorted(tokens, key=lambda item: (item[1], item[2])):
        hexadecimal = bool(re.fullmatch(r"[0-9a-fA-F]+", token) and len(token) % 2 == 0)
        try:
            decoded = (bytes.fromhex(token) if hexadecimal else
                       base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True))
        except ValueError:
            continue
        try:
            decoded_text = decoded.decode("utf-8")
        except UnicodeError:
            decoded_text = None
        if decoded_text is not None:
            # Binary-looking numeric identities may coincidentally decode to NUL.
            # Strip it only in the candidate scan so embedded credentials still fail.
            candidate = decoded_text.replace("\x00", "")
            _scan_plain(candidate)
            decoded_key = candidate.split("=", 1)[0].split(":", 1)[0].strip(" \"'`")
            custody._need(not _SECRET_KEY.fullmatch(decoded_key), "credential_like_content_redacted")
            if candidate and all(c.isprintable() or c in "\r\n\t" for c in candidate):
                custody._need(_depth < 3, "opaque_encoded_content_redacted")
                _scan_encoded(candidate, reviewed=True, _depth=_depth + 1)
        # Canonical binary SHA identities are not treated as opaque base64 blobs.
        binary_sha = hexadecimal and len(token) == 64 and (
            decoded_text is None or not decoded_text.isprintable())
        printable_encoding = decoded_text is not None and decoded_text.isprintable()
        if not (binary_sha or (len(token) < 16 and not printable_encoding)):
            opaque = True
    # Finish every credential scan before applying the format-only profile exemption.
    custody._need(reviewed or not opaque, "opaque_encoded_content_redacted")


def _safe_text(raw, *, reviewed=False):
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise custody.CustodyError("text_utf8_required") from None
    _scan_plain(text)
    _scan_encoded(text, reviewed=reviewed)
    return text


def _strict_json(raw):
    value = custody._json(raw)
    pending, count = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        count += 1
        custody._need(depth <= 64 and count <= 16384, "manifest_files_malformed")
        if isinstance(item, float):
            custody._need(math.isfinite(item), "nonfinite_json_rejected")
        elif isinstance(item, dict):
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
    return value


def _safe_json(raw, *, reviewed=False):
    text = _safe_text(raw, reviewed=reviewed)
    value = _strict_json(raw)
    # The old validator expects an object; wrapping is for validation only.
    # Original text and its SHA always come from raw, never this serialization.
    guarded._safe_json(raw if isinstance(value, dict) else custody._encoded({"snapshot": value}))
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if _SECRET_KEY.search(key):
                    custody._need(value is None or value is False or
                        (isinstance(value, str) and value in ("", "[SET]", "[MISSING]", "[REDACTED]")),
                        "credential_like_content_redacted")
                pending.append(value)
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            _safe_text(item.encode("utf-8"), reviewed=reviewed)
    return text


def _native_system_sid():
    """Read this process token directly; never trust a preloaded canary object."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                         wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel.GetCurrentProcess.argtypes = ()
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    handle, sid_text = wintypes.HANDLE(), wintypes.LPWSTR()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(handle)):
        return None
    try:
        length = wintypes.DWORD()
        advapi.GetTokenInformation(handle, 1, None, 0, ctypes.byref(length))
        if not ctypes.sizeof(ctypes.c_void_p) <= length.value <= 4096:
            return None
        buffer = ctypes.create_string_buffer(length.value)
        if not advapi.GetTokenInformation(handle, 1, buffer, length, ctypes.byref(length)):
            return None
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(sid_text)):
            return None
        return sid_text.value
    finally:
        if sid_text:
            kernel.LocalFree(ctypes.cast(sid_text, ctypes.c_void_p))
        kernel.CloseHandle(handle)


def _claim(worker):
    # Same original-Worker current claim/generation binding, with this fixed task.
    value = worker._current_claim_context
    custody._need(isinstance(worker.config, dict) and
        worker.config.get("current_task") == TASK_ID and isinstance(value, dict) and
        value.get("task_id") == TASK_ID and all(isinstance(value.get(k), str) and
        0 < len(value[k]) <= 256 and not any(ord(c) < 32 for c in value[k])
        for k in ("claim_id", "lease_token", "worker_generation")) and
        value["worker_generation"] == worker._runtime_instance_id, "current_claim_required")
    return {k: value[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}


def _release(worker):
    custody._need(guarded._windows_path(str(worker.work_dir)) ==
                  guarded._windows_path(str(WORK)), "original_work_required")
    custody._plain(Path(__file__))
    package = Path(__file__).parent
    native = guarded._windows_path(str(package))
    custody._need(guarded._windows_path(str(WORK)) / "worker_releases" in native.parents,
                  "package_binding_required")
    pointer_raw = custody._read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)
    manifest_raw = custody._read(package / "worker_release_manifest.json", guarded.MAX_MANIFEST)
    pointer, manifest = _strict_json(pointer_raw), _strict_json(manifest_raw)
    custody._need(isinstance(pointer, dict) and isinstance(manifest, dict), "package_binding_required")
    identity = custody._sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8"))
    custody._need(pointer.get("node_id") == "local-01" and
        guarded._windows_path(pointer.get("release_dir")) == native and
        pointer.get("manifest_identity_hash") == identity == pointer.get("task_pinned_manifest_identity_hash") and
        all(isinstance(manifest.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", manifest[k]) and
            pointer.get(k) == manifest[k] for k in ("source_hash", "package_hash")) and
        manifest["source_hash"] == worker._runtime_source_hash, "package_binding_required")
    custody._need(custody._encoded(manifest.get("factory_maintenance_snapshot")) ==
                  custody._encoded(SCOPE), "manifest_scope_required")
    files = manifest.get("files")
    custody._need(isinstance(files, list) and 0 < len(files) <= 10000, "source_unbound")
    pins, seen = {}, set()
    for item in files:
        custody._need(isinstance(item, dict) and isinstance(item.get("path"), str), "source_unbound")
        name = item["path"]
        custody._need(name and "\\" not in name and not name.startswith("/") and "//" not in name,
                      "source_unbound")
        guarded._windows_path("C:\\" + name.replace("/", "\\"))
        custody._need(name.casefold() not in seen, "source_unbound")
        seen.add(name.casefold())
        if name in SOURCES:
            custody._need(type(item.get("size_bytes")) is int and 0 < item["size_bytes"] <= MAX_CONTENT and
                          isinstance(item.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
                          "source_unbound")
            pins[name] = {"bytes": item["size_bytes"], "sha256": item["sha256"]}
    custody._need(set(pins) == set(SOURCES), "source_unbound")
    custody._need(sum(p["bytes"] for p in pins.values()) <= MAX_CONTENT, "source_unbound")
    file_keys = {}
    for name in SOURCES:
        pin = pins[name]
        file_keys[name] = custody._key((package / name).lstat())
        raw = custody._read(package / name, pin["bytes"])
        custody._need(len(raw) == pin["bytes"] and custody._sha(raw) == pin["sha256"] and
            custody._key((package / name).lstat()) == file_keys[name], "source_mismatch")
    custody._need(pins["local_worker_client.py"]["sha256"] == manifest["source_hash"], "source_mismatch")
    custody._need(all(Path(module.__file__) == package / name for module, name in
        ((custody, "qf_worker_lifecycle.py"), (guarded, "qf_harness_maintenance.py"))), "source_mismatch")
    custody._need(Path(__file__).name == "qf_factory_maintenance_snapshot.py", "source_mismatch")
    sid = _native_system_sid()
    custody._need(sid == "S-1-5-18", "system_token_required")
    return {"package": package, "pins": pins, "pointer_raw": pointer_raw,
            "manifest_raw": manifest_raw, "manifest_identity": identity,
            "runtime_source_hash": manifest["source_hash"], "system_sid": sid, "file_keys": file_keys,
            "pointer_key": custody._key((WORK / "active_worker_release.json").lstat()),
            "manifest_key": custody._key((package / "worker_release_manifest.json").lstat())}


def _runtime_identity(worker, context):
    try:
        work_matches = guarded._windows_path(str(worker.work_dir)) == guarded._windows_path(str(WORK))
    except (custody.CustodyError, TypeError, AttributeError):
        raise custody.CustodyError("runtime_identity_changed") from None
    custody._need(platform.system() == "Windows" and worker.node_id == "local-01" and
        worker._runtime_source_hash == context["runtime_source_hash"] and
        work_matches and
        Path(__file__) == context["package"] / "qf_factory_maintenance_snapshot.py" and
        Path(custody.__file__) == context["package"] / "qf_worker_lifecycle.py" and
        Path(guarded.__file__) == context["package"] / "qf_harness_maintenance.py",
        "runtime_identity_changed")


def _check_package(context, sources):
    if sources:
        for name in SOURCES:
            pin = context["pins"][name]
            raw = custody._read(context["package"] / name, pin["bytes"])
            custody._need(len(raw) == pin["bytes"] and custody._sha(raw) == pin["sha256"], "package_changed")
        custody._need(_native_system_sid() == context["system_sid"] == "S-1-5-18", "system_token_required")
    # Closing observations follow ALL source reads, including their callbacks.
    manifest_path = context["package"] / "worker_release_manifest.json"
    pointer_path = WORK / "active_worker_release.json"
    custody._need(custody._read(manifest_path, guarded.MAX_MANIFEST) == context["manifest_raw"] and
        custody._read(pointer_path, custody.MAX_CURRENT_BYTES) == context["pointer_raw"], "package_changed")
    for path, key in ((manifest_path, context["manifest_key"]), (pointer_path, context["pointer_key"])):
        custody._plain(path)
        custody._need(custody._key(path.lstat()) == key, "package_changed")
    if sources:
        for name in SOURCES:
            path = context["package"] / name
            custody._plain(path)
            custody._need(custody._key(path.lstat()) == context["file_keys"][name], "package_changed")


def _gate(worker, claim, context, deadline, *, sources=False):
    custody._need(time.monotonic() < deadline, "total_deadline_exceeded")
    _runtime_identity(worker, context)
    custody._need(_claim(worker) == claim, "claim_changed")
    try:
        _check_package(context, sources)
    except (OSError, custody.CustodyError) as exc:
        if isinstance(exc, custody.CustodyError) and str(exc) in _ROOT_FAILURES:
            raise
        raise custody.CustodyError("package_changed") from None
    _runtime_identity(worker, context)
    custody._need(_claim(worker) == claim, "claim_changed")
    custody._need(time.monotonic() < deadline, "total_deadline_exceeded")


def _directory(path):
    custody._plain(path)
    info = path.lstat()
    custody._need(stat.S_ISDIR(info.st_mode), "directory_required")
    # POSIX directory link counts include children; Windows directory hardlinks do not.
    custody._need(os.name != "nt" or info.st_nlink == 1, "directory_hardlink_rejected")
    return custody._key(info)


def _metadata(path):
    # Validate the containing path before observing the final entry. lstat does
    # not open/follow its body; final-entry custody is still enforced by _entry.
    custody._plain(path.parent)
    info = path.lstat()
    return info, {"bytes": info.st_size, "mtime_ns": info.st_mtime_ns,
                  "device": info.st_dev, "file_id": info.st_ino, "links": info.st_nlink,
                  "kind": "SYMLINK" if stat.S_ISLNK(info.st_mode) else
                      "DIRECTORY" if stat.S_ISDIR(info.st_mode) else
                      "FILE" if stat.S_ISREG(info.st_mode) else "OTHER",
                  "symbolic_link": stat.S_ISLNK(info.st_mode),
                  "reparse_point": bool(getattr(info, "st_file_attributes", 0) & 0x400),
                  "file_attributes": getattr(info, "st_file_attributes", None),
                  "metadata_basis": "LSTAT_NO_BODY_NOT_PHYSICAL_CUSTODY_ACCEPTANCE"}


def _diagnostic_name(record, path, root, name):
    # Revealing a rejected entry's name is independent of opening its body.
    # A failed name scan never replaces the original physical-custody refusal.
    try:
        custody._need(not _SECRET_NAME.search(name), "credential_like_content_redacted")
        guarded._windows_path(str(path))
        _scan_plain(name)
        _scan_encoded(name)
        record.update(path=str(path.relative_to(root)), name_validation="SAFE_NAME_OBSERVED")
    except custody.CustodyError as exc:
        record.update(name_validation="REDACTED", name_hold_reason=_reason(exc))


def _gap(evidence, root_id, code, record_id=None):
    evidence["coverage"]["gaps"].append({"root_id": root_id, "reason": code, "record_id": record_id})


def _collect(evidence, gate):
    queue = deque()
    coverage = evidence["coverage"]
    for root_id, root in enumerate(ROOTS):
        gate()
        record = {"root_id": root_id, "path": str(root), "state": "UNREADABLE",
                  "enumeration_state": "NOT_STARTED"}
        evidence["roots"].append(record)
        try:
            guarded._windows_path(str(root))
            _, metadata = _metadata(root)
            record.update(metadata)
            key = _directory(root)
            record["state"] = "PRESENT"
            queue.append((root_id, root, root, 0, key))
        except (OSError, custody.CustodyError) as exc:
            reason = _reason(exc)
            record.update(state="MISSING" if isinstance(exc, FileNotFoundError) else "UNREADABLE", reason=reason)
            _gap(evidence, root_id, reason)
            if isinstance(exc, custody.CustodyError):
                raise
    while queue:
        gate()
        root_id, root, directory, depth, expected = queue.popleft()
        if coverage["entries_observed"] >= MAX_ENTRIES:
            _gap(evidence, root_id, "GLOBAL_ENTRY_LIMIT")
            for pending_root in sorted({item[0] for item in queue}):
                _gap(evidence, pending_root, "GLOBAL_ENTRY_LIMIT")
            break
        try:
            custody._need(_directory(directory) == expected, "directory_changed")
            with os.scandir(directory) as iterator:
                exhausted = False
                while not exhausted:
                    gate()
                    custody._need(_directory(directory) == expected, "directory_changed")
                    ids = []
                    for _ in range(min(PAGE_SIZE, MAX_ENTRIES - coverage["entries_observed"])):
                        try:
                            entry = next(iterator)
                        except StopIteration:
                            exhausted = True
                            break
                        coverage["entries_observed"] += 1
                        record_id = coverage["entries_observed"]
                        ids.append(record_id)
                        _entry(evidence, root_id, root, directory, entry.name, depth,
                               record_id, queue, gate)
                    custody._need(_directory(directory) == expected, "directory_changed")
                    if ids:
                        evidence["pages"].append({"root_id": root_id,
                            "directory": str(directory.relative_to(root)) or ".", "depth": depth,
                            "record_ids": ids, "exhaustion_observed": exhausted})
                    if coverage["entries_observed"] >= MAX_ENTRIES and not exhausted:
                        _gap(evidence, root_id, "GLOBAL_ENTRY_LIMIT_EXHAUSTION_NOT_PROVEN")
                        break
                if depth == 0:
                    evidence["roots"][root_id]["enumeration_state"] = "EXHAUSTED" if exhausted else "ENTRY_LIMIT"
        except (OSError, custody.CustodyError) as exc:
            if isinstance(exc, custody.CustodyError) and str(exc) in _ROOT_FAILURES:
                raise
            reason = _reason(exc)
            if depth == 0:
                evidence["roots"][root_id].update(state="UNREADABLE", reason=reason,
                    enumeration_state="UNAVAILABLE", metadata_presence_observed=True)
            _gap(evidence, root_id, reason)
            if depth == 0 and isinstance(exc, custody.CustodyError):
                raise
    coverage["enumeration_complete"] = not any(g["reason"] not in {
        "SECRET_METADATA_ONLY", "EXTENSION_METADATA_ONLY", "CONTENT_REDACTED",
        "FILE_SIZE_LIMIT", "TOTAL_CONTENT_LIMIT", "NONREGULAR_METADATA_ONLY",
        "INVALID_TEXT_OR_JSON"} for g in coverage["gaps"])
    coverage["scope_complete"] = not coverage["gaps"]


def _entry(evidence, root_id, root, directory, name, depth, record_id, queue, gate):
    record = {"record_id": record_id, "root_id": root_id, "depth": depth,
              "path": "[REDACTED]", "state": "METADATA_ONLY", "content_opened": False}
    evidence["discoveries"].append(record)
    try:
        custody._need(isinstance(name, str) and name not in ("", ".", "..") and
                      len(name) <= 255 and not any(c in name for c in "/\\"), "unsafe_windows_path")
        path = directory / name
        guarded._windows_path(str(path))
        info, metadata = _metadata(path)
        record.update(metadata)
        _diagnostic_name(record, path, root, name)
        # Original reparse/hardlink protection still precedes all body reads.
        custody._plain(path)
        key = _directory(path) if stat.S_ISDIR(info.st_mode) else None
        if key is not None:
            custody._need(key == custody._key(info), "directory_changed")
        if _SECRET_NAME.search(name):
            _gap(evidence, root_id, "SECRET_METADATA_ONLY", record_id)
            return
        guarded._windows_path(str(path))
        _scan_plain(name)
        _scan_encoded(name)
        record["path"] = str(path.relative_to(root))
        if stat.S_ISDIR(info.st_mode):
            if depth < MAX_DEPTH:
                queue.append((root_id, root, path, depth + 1, key))
                record["state"] = "DIRECTORY_QUEUED"
            else:
                record["state"] = "DEPTH_LIMIT"
                _gap(evidence, root_id, "DIRECTORY_DEPTH_LIMIT", record_id)
            return
        if not stat.S_ISREG(info.st_mode):
            _gap(evidence, root_id, "NONREGULAR_METADATA_ONLY", record_id)
            return
        if path.suffix.casefold() not in SCOPE["extensions"]:
            _gap(evidence, root_id, "EXTENSION_METADATA_ONLY", record_id)
            return
        relative = path.relative_to(root).as_posix().casefold()
        if any(row["root_id"] == root_id and row["normalized_path"] == relative
               for row in SCOPE["unreviewed_body_holds"]):
            record["state"] = "UNREVIEWED_BODY_HELD"
            _gap(evidence, root_id, "UNREVIEWED_BODY_HELD", record_id)
            return
        if info.st_size > MAX_FILE:
            _gap(evidence, root_id, "FILE_SIZE_LIMIT", record_id)
            return
        coverage = evidence["coverage"]
        if info.st_size > MAX_CONTENT - coverage["content_bytes_read"]:
            _gap(evidence, root_id, "TOTAL_CONTENT_LIMIT", record_id)
            return
        gate()
        # Reserve the observed bytes before read, so failed reads cannot refill budget.
        coverage["content_bytes_read"] += info.st_size
        record["content_read_attempted"] = True
        raw = custody._read(path, info.st_size)
        custody._need(custody._key(path.lstat()) == custody._key(info), "file_changed_during_read")
        record.update(content_opened=True, sha256=custody._sha(raw), bytes=len(raw),
                      evidence_role="ORIGINAL_DOCUMENT_NOT_EXECUTION_PROOF")
        reviewed = any(row["root_id"] == root_id and row["normalized_path"] == relative and
                       row["bytes"] == len(raw) and row["sha256"] == record["sha256"]
                       for row in _REVIEWED_ORIGINALS)
        try:
            text = (_safe_json if path.suffix.casefold() == ".json" else _safe_text)(raw, reviewed=reviewed)
        except (custody.CustodyError, ValueError, UnicodeError, RecursionError) as exc:
            record.update(state="CONTENT_HELD_REDACTED", content_hold_reason=_reason(exc))
            _gap(evidence, root_id, "CONTENT_REDACTED", record_id)
            return
        record.update(state="ORIGINAL_READ", original_text=text,
                      format=path.suffix.casefold()[1:], historical_bytes_rewritten=False,
                      original_validation="REVIEWED_HASH_AND_SECRET_GUARD" if reviewed else "UNKNOWN_BYTES_VALIDATED")
        coverage["originals_returned"] += 1
        gate()
    except (OSError, custody.CustodyError) as exc:
        if isinstance(exc, custody.CustodyError) and str(exc) in _ROOT_FAILURES:
            raise
        record.update(state="UNREADABLE_OR_UNSAFE", reason=_reason(exc))
        _gap(evidence, root_id, _reason(exc), record_id)


def run_snapshot(task_id, params, *, worker):
    evidence = {"contract": CONTRACT, "task_id": TASK_ID, "status_ok": False,
        "phase": "VALIDATING", "result_accepted": False, "legacy_fallthrough_allowed": False,
        "read_only": True, "no_model_call": True, "research_only": True, "trading_forbidden": True,
        "commands_executed": False, "network_used": False, "own_files_created": False,
        "maintenance_directory_modified": False, "codebuddy_write_surface_modified": False,
        "owner_qq_report_is_execution_proof": False, "roots": [], "pages": [], "discoveries": [],
        "coverage": {"scope_complete": False, "enumeration_complete": False,
            "entries_observed": 0, "content_bytes_read": 0, "originals_returned": 0,
            "gaps": [], "limits": {k: SCOPE[k] for k in ("max_directory_depth", "page_size",
                "max_entries", "max_file_bytes", "max_content_bytes")},
            "consistency": "BOUNDED_OBSERVATIONS_NOT_ATOMIC_FILESYSTEM_SNAPSHOT"}}
    deadline = time.monotonic() + MAX_SECONDS
    try:
        custody._need(isinstance(params, dict) and _PARAMS <= set(params) <= _PARAMS | _ENVELOPE and
                      params["maintenance_contract"] == CONTRACT, "fixed_params_required")
        custody._need(all(params[k] is True for k in set(params) - {"maintenance_contract"}),
                      "true_guards_required")
        custody._need(task_id == TASK_ID, "fixed_task_required")
        custody._need(platform.system() == "Windows" and worker.node_id == "local-01",
                      "native_original_worker_required")
        claim = _claim(worker)
        evidence["failure_stage"] = "PACKAGE_AUTHENTICATION"
        context = _release(worker)
        gate = lambda: _gate(worker, claim, context, deadline)
        gate()
        evidence.update(claim_verified=True, claim_id_sha256=custody._sha(claim["claim_id"].encode()),
            worker_generation_sha256=custody._sha(claim["worker_generation"].encode()),
            package_manifest_identity_hash=context["manifest_identity"],
            package_manifest_sha256=custody._sha(context["manifest_raw"]), source_pins=context["pins"],
            process={"pid": os.getpid(), "token_sid": context["system_sid"], "service_identity": "SYSTEM_TOKEN_CONFIRMED",
                     "identity_basis": "DIRECT_CURRENT_PROCESS_TOKEN_NOT_PRELOADED_HELPER"})
        evidence["failure_stage"] = "FIXED_ORIGINAL_READ"
        _collect(evidence, gate)
        _gate(worker, claim, context, deadline, sources=True)
        evidence.update(status_ok=True, phase="SNAPSHOT_OBSERVED_NOT_ACCEPTANCE", failure_stage=None)
    except (custody.CustodyError, OSError, ValueError, KeyError, TypeError, AttributeError,
            ImportError, RecursionError) as exc:
        evidence.update(phase="SNAPSHOT_HELD", failure_reason=_reason(exc))
        evidence["coverage"].update(scope_complete=False, enumeration_complete=False)
        evidence["coverage"]["originals_withheld"] = evidence["coverage"]["originals_returned"]
        evidence["coverage"]["originals_returned"] = 0
        _gap(evidence, None, evidence["failure_reason"])
        # No authenticated result is released after claim/package drift.
        evidence["pages"], evidence["discoveries"] = [], []
    return evidence


run_maintenance = run_snapshot
