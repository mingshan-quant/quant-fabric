"""Fixed adoption handoff only; no CLI, transport, model or task submission."""

import base64
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
import time

import qf_worker_lifecycle as custody
import qf_harness_maintenance as guarded
import qf_factory_maintenance_snapshot as snapshot

CONTRACT = "qf-ft-adoption-handoff-observe-20261010-v1"
TASK_ID = "qf-freqtrade-adoption-20261010-handoff-observe-001"
WORK = guarded.WORK
ROOT = Path(r"D:\quant-fabric\_handoff\freqtrade-adoption-20261010")
READ_NAMES = ("README.md", "status.json")
SOURCES = ("local_worker_client.py", "qf_ft_adoption_handoff.py",
           "qf_worker_lifecycle.py", "qf_harness_maintenance.py",
           "qf_factory_maintenance_snapshot.py")
MAX_FILE = 128 * 1024
MAX_SOURCE = 2 * 1024 * 1024
MAX_SECONDS = 30
SCOPE = {"contract": CONTRACT, "task_id": TASK_ID, "node_id": "local-01",
         "root": str(ROOT), "read_names": list(READ_NAMES), "read_only": True,
         "write_scope": "NONE", "max_file_bytes": MAX_FILE,
         "no_model_call": True, "research_only": True, "trading_forbidden": True,
         "sources": list(SOURCES)}
PARAMS = {"maintenance_contract": CONTRACT, "read_only": True,
          "no_model_call": True, "research_only": True, "trading_forbidden": True,
          "live_forbidden": True, "deploy_forbidden": True}
_PLACEHOLDERS = ("", "[SET]", "[MISSING]", "[REDACTED]")
_ASSIGNMENT = re.compile(
    r"(?im)(?<![\w])(?P<key>[\w][\w .-]{0,127})[\"'`*_]*[ \t]*[:=][ \t]*")
# Bound the legacy URL-scheme quantifier, not hashes or opaque path components.
_TEXT_PATTERNS = (*guarded._SECRET_PATTERNS[:4],
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]{0,31}://[^\s/:@]+:[^\s/@]+@"),
    *guarded._SECRET_PATTERNS[5:])
_CODES = guarded._CODES | frozenset({
    "manifest_scope_required", "source_unbound", "source_mismatch",
    "package_binding_required", "package_changed", "runtime_identity_changed",
    "directory_required", "directory_changed", "system_token_required",
    "native_handle_required", "native_handle_unavailable", "nonfinite_json_rejected",
    "total_deadline_exceeded", "status_object_required", "file_changed",
})


def _reason(exc):
    if isinstance(exc, custody.CustodyError) and str(exc) in _CODES:
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "MISSING"
    if isinstance(exc, PermissionError):
        return "ACCESS_DENIED"
    return "UNREADABLE_REDACTED"


@contextmanager
def _native_hold(path, directory):
    """Deny write/delete sharing while checking a no-follow Windows handle."""
    custody._need(os.name == "nt", "native_handle_required")
    import ctypes as C
    from ctypes import wintypes as W
    kernel = C.WinDLL("kernel32", use_last_error=True)

    class Info(C.Structure):
        _fields_ = [("attributes", W.DWORD), ("created", W.FILETIME),
                    ("accessed", W.FILETIME), ("written", W.FILETIME),
                    ("volume", W.DWORD), ("size_high", W.DWORD),
                    ("size_low", W.DWORD), ("links", W.DWORD),
                    ("index_high", W.DWORD), ("index_low", W.DWORD)]

    kernel.CreateFileW.argtypes = (W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p,
                                   W.DWORD, W.DWORD, W.HANDLE)
    kernel.CreateFileW.restype = W.HANDLE
    kernel.GetFileInformationByHandle.argtypes = (W.HANDLE, C.POINTER(Info))
    kernel.GetFileInformationByHandle.restype = W.BOOL
    kernel.CloseHandle.argtypes = (W.HANDLE,)
    kernel.CloseHandle.restype = W.BOOL
    handle = kernel.CreateFileW(str(path), 0x80, 1, None, 3, 0x02200000, None)
    if handle == C.c_void_p(-1).value:
        code = C.get_last_error()
        if code in (2, 3):
            raise FileNotFoundError() from None
        if code == 5:
            raise PermissionError() from None
        raise custody.CustodyError("native_handle_unavailable") from None
    try:
        info = Info()
        custody._need(kernel.GetFileInformationByHandle(handle, C.byref(info)),
                      "native_handle_unavailable")
        custody._need(not info.attributes & 0x400, "reparse_path_rejected")
        custody._need(bool(info.attributes & 0x10) == directory, "directory_required")
        custody._need(directory or info.links == 1, "hardlink_rejected")
        yield
    finally:
        kernel.CloseHandle(handle)


@contextmanager
def _parents(path):
    with ExitStack() as stack:
        identities = []
        for parent in reversed(path.parents):
            stack.enter_context(_native_hold(parent, True))
            custody._plain(parent)
            info = parent.lstat()
            custody._need(stat.S_ISDIR(info.st_mode), "directory_required")
            identities.append((parent, (info.st_dev, info.st_ino)))
        yield
        for parent, identity in identities:
            custody._plain(parent)
            info = parent.lstat()
            custody._need((info.st_dev, info.st_ino) == identity, "directory_changed")


def _read(path, limit):
    with _parents(path), _native_hold(path, False):
        return custody._read(path, limit)


def _safe_body(raw, *, is_json=False):
    # Reuse the explicit credential policy, not the snapshot's opaque/base64 veto.
    if not is_json:
        text = raw.decode("utf-8")
        scan = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)
        scan = re.sub(r'''(["'])(\[(?:SET|MISSING|REDACTED)\])\1''', r"\2", scan)
        custody._need("\x00" not in scan, "text_utf8_required")
        custody._need(not any(p.search(scan) for p in _TEXT_PATTERNS), "credential_like_content_redacted")
        # Inspect the whole assignment value: a placeholder prefix must not
        # conceal a suffix, and decorated/prefixed labels are still labels.
        for match in _ASSIGNMENT.finditer(scan):
            if snapshot._SECRET_KEY.search(match["key"]):
                value = scan[match.end():].splitlines()[0].strip().strip("\"'`") if scan[match.end():] else ""
                custody._need(value in (*_PLACEHOLDERS, "null", "none", "false"),
                              "credential_like_content_redacted")
        return
    raw.decode("utf-8")
    value = snapshot._strict_json(raw)
    custody._need(isinstance(value, dict), "status_object_required")
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                _safe_body(key.encode("utf-8"))
                if snapshot._SECRET_KEY.search(key):
                    custody._need(child is None or child is False or
                        (isinstance(child, str) and child in _PLACEHOLDERS),
                        "credential_like_content_redacted")
                pending.append(child)
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            _safe_body(item.encode("utf-8"))


def _claim(worker, task_id):
    claim = worker._current_claim_context
    custody._need(isinstance(worker.config, dict) and
        worker.config.get("current_task") == task_id and isinstance(claim, dict) and
        claim.get("task_id") == task_id and all(isinstance(claim.get(k), str) and
        0 < len(claim[k]) <= 256 and not any(ord(c) < 32 for c in claim[k])
        for k in ("claim_id", "lease_token", "worker_generation")) and
        claim["worker_generation"] == worker._runtime_instance_id, "current_claim_required")
    return {k: claim[k] for k in ("task_id", "claim_id", "lease_token", "worker_generation")}


def _runtime(worker, package):
    native = guarded._windows_path
    custody._need(platform.system() == "Windows" and worker.node_id == "local-01" and
        native(str(worker.work_dir)) == native(str(WORK)) and
        native(str(WORK)) / "worker_releases" in native(str(package)).parents,
        "native_original_worker_required")
    client = sys.modules[type(worker).__module__]
    for module, name in ((client, "local_worker_client.py"),
                         (custody, "qf_worker_lifecycle.py"),
                         (guarded, "qf_harness_maintenance.py"),
                         (snapshot, "qf_factory_maintenance_snapshot.py")):
        custody._need(Path(module.__file__) == package / name, "source_mismatch")
    custody._need(Path(__file__) == package / "qf_ft_adoption_handoff.py", "source_mismatch")
    sid = snapshot._native_system_sid()
    custody._need(sid == "S-1-5-18", "system_token_required")
    version = client.VERSION
    custody._need(isinstance(version, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version),
                  "runtime_identity_changed")
    custody._need(isinstance(worker._runtime_instance_id, str) and
        re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", worker._runtime_instance_id),
        "runtime_identity_changed")
    return {"node_id": worker.node_id, "worker_version": version,
            "runtime_instance_id": worker._runtime_instance_id,
            "source_sha256": worker._runtime_source_hash,
            "work_dir": str(worker.work_dir), "process_id": os.getpid(),
            "worker_token_sid": sid}


def _authenticate(worker):
    package = Path(__file__).parent
    runtime = _runtime(worker, package)
    pointer_raw = _read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES)
    manifest_raw = _read(package / "worker_release_manifest.json", guarded.MAX_MANIFEST)
    pointer, manifest = map(snapshot._strict_json, (pointer_raw, manifest_raw))
    custody._need(isinstance(pointer, dict) and isinstance(manifest, dict), "package_binding_required")
    identity = custody._sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8"))
    custody._need(pointer.get("node_id") == "local-01" and
        guarded._windows_path(pointer.get("release_dir")) == guarded._windows_path(str(package)) and
        pointer.get("manifest_identity_hash") == identity == pointer.get("task_pinned_manifest_identity_hash") and
        all(isinstance(manifest.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", manifest[k]) and
            pointer.get(k) == manifest[k] for k in ("source_hash", "package_hash")) and
        manifest["source_hash"] == runtime["source_sha256"] and
        manifest.get("worker_version") in (runtime["worker_version"], "V" + runtime["worker_version"]),
        "package_binding_required")
    custody._need(custody._encoded(manifest.get("freqtrade_adoption_handoff")) == custody._encoded(SCOPE),
                  "manifest_scope_required")
    files = manifest.get("files")
    custody._need(isinstance(files, list) and 0 < len(files) <= 10000, "source_unbound")
    required = set(SOURCES)
    pins, seen = {}, set()
    for item in files:
        custody._need(isinstance(item, dict) and isinstance(item.get("path"), str), "source_unbound")
        name = item["path"]
        custody._need(name and not name.startswith("/") and not name.endswith("/") and
            "\\" not in name and "//" not in name and name.casefold() not in seen, "source_unbound")
        guarded._windows_path("C:\\" + name.replace("/", "\\"))
        seen.add(name.casefold())
        if name in required:
            custody._need(type(item.get("size_bytes")) is int and
                0 < item["size_bytes"] <= MAX_SOURCE and
                isinstance(item.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
                "source_unbound")
            pins[name] = {"size_bytes": item["size_bytes"], "sha256": item["sha256"]}
    custody._need(set(pins) == required, "source_unbound")
    custody._need(pins["local_worker_client.py"]["sha256"] == manifest["source_hash"], "source_mismatch")
    context = {"package": package, "runtime": runtime, "pins": pins,
               "manifest_raw": manifest_raw, "pointer_raw": pointer_raw,
               "identity": identity, "package_hash": manifest["package_hash"]}
    paths = [package / name for name in SOURCES] + [
        package / "worker_release_manifest.json", WORK / "active_worker_release.json"]
    context["file_keys"] = {path: custody._key(path.lstat()) for path in paths}
    _check_package(context)
    return context


def _bound_read(context, name):
    pin = context["pins"][name]
    raw = _read(context["package"] / name, pin["size_bytes"])
    custody._need(len(raw) == pin["size_bytes"] and custody._sha(raw) == pin["sha256"],
                  "source_mismatch")
    return raw


def _check_package(context):
    for name in SOURCES:
        _bound_read(context, name)
    custody._need(_read(WORK / "active_worker_release.json", custody.MAX_CURRENT_BYTES) ==
        context["pointer_raw"] and _read(context["package"] / "worker_release_manifest.json",
        guarded.MAX_MANIFEST) == context["manifest_raw"], "package_changed")
    for path, key in context["file_keys"].items():
        custody._plain(path)
        custody._need(custody._key(path.lstat()) == key, "package_changed")


def _gate(worker, claim, context, deadline):
    custody._need(time.monotonic() < deadline, "total_deadline_exceeded")
    custody._need(_claim(worker, claim["task_id"]) == claim, "claim_changed")
    custody._need(_runtime(worker, context["package"]) == context["runtime"], "runtime_identity_changed")
    _check_package(context)
    custody._need(_runtime(worker, context["package"]) == context["runtime"], "runtime_identity_changed")
    custody._need(_claim(worker, claim["task_id"]) == claim, "claim_changed")
    custody._need(time.monotonic() < deadline, "total_deadline_exceeded")


def _observe(gate):
    records = []
    for name in READ_NAMES:
        gate()
        record = {"name": name, "path": str(ROOT / name)}
        try:
            raw = _read(ROOT / name, MAX_FILE)
            record.update(bytes=len(raw), sha256=custody._sha(raw))
            _safe_body(raw, is_json=name.endswith(".json"))
            record.update(state="PRESENT", original_base64=base64.b64encode(raw).decode("ascii"))
        except (OSError, ValueError, UnicodeError, RecursionError) as exc:
            reason = _reason(exc)
            record.update(state="MISSING" if reason == "MISSING" else "REJECTED", reason=reason)
        gate()
        records.append(record)
    return records


def run_handoff(task_id, params, *, worker):
    """Return small evidence for Main's existing finalizer, never call it here."""
    evidence = {"status_ok": False, "phase": "HELD", "records": [], "missing": [],
                "engine_started": False, "no_model_call": True, "trading_forbidden": True,
                "production_config_modified": False, "read_only": True, "write_scope": "NONE"}
    try:
        custody._need(isinstance(params, dict) and custody._encoded(params) == custody._encoded(PARAMS),
                      "fixed_params_required")
        custody._need(task_id == TASK_ID, "fixed_task_required")
        evidence.update(contract=CONTRACT, task_id=task_id)
        deadline = time.monotonic() + MAX_SECONDS
        claim = _claim(worker, task_id)
        context = _authenticate(worker)
        gate = lambda: _gate(worker, claim, context, deadline)
        gate()
        evidence.update(worker_identity=dict(context["runtime"]),
            package_manifest_identity_hash=context["identity"],
            package_manifest_sha256=custody._sha(context["manifest_raw"]),
            package_hash=context["package_hash"], source_pins=context["pins"],
            claim_id_sha256=custody._sha(claim["claim_id"].encode()),
            worker_generation_sha256=custody._sha(claim["worker_generation"].encode()))
        evidence["records"] = _observe(gate)
        gate()
        evidence["missing"] = [r["path"] for r in evidence["records"] if r["state"] == "MISSING"]
        rejected = any(r["state"] == "REJECTED" for r in evidence["records"])
        evidence.update(status_ok=not rejected, phase="OBSERVED",
            originals_complete=all(r["state"] == "PRESENT" for r in evidence["records"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        # Suppress all originals after a claim/package fence failure.
        evidence.update(status_ok=False, phase="HELD", first_cause=_reason(exc),
                        records=[], missing=[], originals_complete=False)
    return evidence
