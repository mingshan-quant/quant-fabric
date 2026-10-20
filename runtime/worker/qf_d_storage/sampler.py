"""One-shot bounded metadata sampler. Native Windows backend uses relative handles."""
import ctypes
from ctypes import wintypes as w
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import time
import uuid

if __package__:
    from .consumer import digest, encoded, require, scope_identity
else:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from qf_d_storage.consumer import digest, encoded, require, scope_identity

MAX_ENTRIES = 2048
MAX_DEPTH = 16
MAX_OUTPUT = 512 * 1024
PUBLIC_ERRORS = frozenset({
    "sample_deadline", "reparse_rejected", "hardlink_rejected", "allocation_unknown",
    "cross_volume_rejected", "unsupported_volume", "volume_bytes_unknown",
    "controlled_root_not_directory", "aliased_object_rejected", "entry_limit",
    "depth_limit", "invalid_entry_name", "handle_limit", "stream_metadata_truncated",
    "stream_metadata_unknown", "named_stream_allocation_not_qualified",
    "stream_metadata_offset", "stream_metadata_unavailable", "volume_guid_unknown",
    "volume_filesystem_unknown", "volume_space_unknown", "deleted_object_rejected",
    "directory_empty_response", "directory_record_truncated", "directory_name_truncated",
    "directory_offset_invalid", "object_changed_during_sample", "handle_close_failed",
    "relative_single_component_required", "entry_name_bound", "fixed_drive_required",
})


def public_error(error, fallback):
    reason = str(error)
    if reason in PUBLIC_ERRORS:
        return reason
    for prefix in ("NtCreateFile:0x", "directory_query:0x"):
        if reason.startswith(prefix):
            code = reason[len(prefix):]
            if 1 <= len(code) <= 8 and all(c in "0123456789abcdef" for c in code):
                return prefix + code
    return fallback


def utc():
    return datetime.now(timezone.utc).isoformat()


def reject_named_streams(raw):
    """Unnamed allocation alone is not a full file count if ADS are present."""
    offset = 0
    while True:
        require(offset + 24 <= len(raw), "stream_metadata_truncated")
        next_offset = int.from_bytes(raw[offset:offset + 4], "little")
        length = int.from_bytes(raw[offset + 4:offset + 8], "little")
        require(length > 0 and length % 2 == 0 and offset + 24 + length <= len(raw),
                "stream_metadata_unknown")
        name = raw[offset + 24:offset + 24 + length].decode("utf-16-le")
        require(name == "::$DATA", "named_stream_allocation_not_qualified")
        if not next_offset:
            return
        require(next_offset >= 24 + length, "stream_metadata_offset")
        offset += next_offset


def collect(scope, backend, *, seconds=8, clock=time.monotonic, timestamp=utc):
    """No file contents. Backends own handles; all are closed on partial/error."""
    require(type(seconds) in (int, float) and 0 < seconds <= 8, "sample_time_limit")
    scope_hash = scope_identity(scope)
    start, started_at = clock(), timestamp()
    deadline = start + seconds
    handles, records, gaps, seen = [], [], [], set()
    root_observations = []
    volume, allocated = None, 0

    def bounded():
        require(clock() < deadline, "sample_deadline")

    def hold(handle):
        handles.append(handle)
        return handle

    def checked_info(handle):
        bounded()
        info = backend.info(handle)
        require(info["reparse"] is False, "reparse_rejected")
        require(info["directory"] or info["links"] == 1, "hardlink_rejected")
        require(type(info["allocated_bytes"]) is int and info["allocated_bytes"] >= 0,
                "allocation_unknown")
        require(info["volume_id"] == volume["volume_id"], "cross_volume_rejected")
        return info

    try:
        root = hold(backend.open_volume("D:"))
        volume = backend.volume(root)
        require(volume["filesystem"] in ("NTFS", "ReFS") and volume["drive_type"] == 3,
                "unsupported_volume")
        require(type(volume["capacity_bytes"]) is int and type(volume["free_bytes"]) is int,
                "volume_bytes_unknown")
        queue = []
        for root_index, path in enumerate(scope["persistent_roots"]):
            current = root
            observation = {"root_index": root_index, "path": str(PureWindowsPath(path)),
                           "stage": "ROOT_OPEN", "status": "NOT_PROBED",
                           "component_index": None, "component": None,
                           "last_verified_parent": {"volume_id": volume["volume_id"],
                                                    "file_id": None}}
            root_observations.append(observation)
            if clock() >= deadline:
                observation.update(status="NOT_PROBED_DEADLINE")
                gaps.append({"stage": "ROOT_OPEN", "root_index": root_index,
                             "reason": "sample_deadline"})
                continue
            try:
                for component_index, part in enumerate(PureWindowsPath(path).parts[1:]):
                    observation.update(component_index=component_index, component=part)
                    bounded()
                    current = hold(backend.open_child(current, part))
                    info = checked_info(current)
                    require(info["directory"], "controlled_root_not_directory")
                    observation["last_verified_parent"] = {
                        "volume_id": info["volume_id"], "file_id": info["file_id"]}
                observation.update(status="OPENED", stage="ROOT_OPEN_COMPLETE")
                queue.append((current, str(PureWindowsPath(path)), 0))
            except (ValueError, OSError, KeyError, TypeError) as error:
                reason = public_error(error, "root_open_error")
                native_status = None
                prefix = "NtCreateFile:0x"
                if reason.startswith(prefix):
                    code = reason[len(prefix):]
                    if 1 <= len(code) <= 8 and all(c in "0123456789abcdef" for c in code):
                        native_status = "0x" + code
                # This is a returned status, not proof of absence or zero bytes.
                observation.update(status="OPEN_FAILED_MISSING_STATUS" if native_status in
                                   {"0xc0000034", "0xc000003a"} else "OPEN_FAILED",
                                   error_type=type(error).__name__, native_status=native_status)
                gaps.append({"stage": "ROOT_OPEN", "root_index": root_index,
                             "component_index": observation["component_index"],
                             "reason": reason, "type": type(error).__name__})
        while queue:
            handle, path, depth = queue.pop()
            info = checked_info(handle)
            key = (info["volume_id"], info["file_id"])
            require(key not in seen, "aliased_object_rejected")
            seen.add(key)
            require(len(records) < MAX_ENTRIES, "entry_limit")
            records.append({"path": path, **info})
            allocated += info["allocated_bytes"]
            if info["directory"]:
                require(depth < MAX_DEPTH, "depth_limit")
                for name in backend.entries(handle):
                    bounded()
                    require(name not in ("", ".", "..") and "\\" not in name
                            and "/" not in name, "invalid_entry_name")
                    child = hold(backend.open_child(handle, name))
                    checked_info(child)
                    queue.append((child, str(PureWindowsPath(path) / name), depth + 1))
                    require(len(handles) <= MAX_ENTRIES + MAX_DEPTH * 16 + 1, "handle_limit")
        # Handles remain pinned until the final pass. Namespace changes or
        # allocation changes are unknown, not silently attributed as zero.
        for handle in handles:
            bounded()
            backend.verify_unchanged(handle)
    except (ValueError, OSError, KeyError, TypeError) as error:
        gaps.append({"reason": public_error(error, "sample_error"), "type": type(error).__name__})
    finally:
        for handle in reversed(handles):
            try:
                backend.close(handle)
            except OSError:
                gaps.append({"reason": "handle_close_failed"})
    observed_at = timestamp()
    result = {"schema": "controlled_D_allocated_sample_candidate_v1",
              "sample_id": uuid.uuid4().hex, "scope_sha256": scope_hash,
              "started_at": started_at, "observed_at": observed_at,
              "duration_seconds": clock() - start, "volume": volume,
              "status": "PARTIAL" if gaps else "COMPLETE",
              "allocated_bytes": None if gaps else allocated,
              "observed_subset_allocated_bytes": allocated,
              "basis": "native_handle_allocation_not_logical_length",
              "consistency": "requires_original_all_project_writer_fence",
              "records": records, "gaps": gaps, "root_observations": root_observations,
              "generated_bytes": None, "write_bytes": None,
              "cleanup_bytes": None, "temp_peak_bytes": None,
              "backup_created": False, "volume_delta_is_project_growth": False}
    if len(encoded(result)) > MAX_OUTPUT:
        result.update(status="PARTIAL", allocated_bytes=None, records=[], root_observations=[],
                      gaps=[{"reason": "output_limit"}])
    return result


class WindowsHandles:
    """No traversal via pathname after opening D; children use NtCreateFile.

    Native behavior is NOT validated on Windows by the macOS fixture suite.
    Directory and file sharing deny writes/deletes while those handles are held;
    missing/access-denied is partial. The consumer still supplies a whole-interval
    all-writer fence, because acquiring a set of handles is not an atomic snapshot.
    """
    def __init__(self):
        require(os.name == "nt", "native_windows_required")
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.nt = ctypes.WinDLL("ntdll")
        self.initial = {}
        self.k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                                       w.DWORD, w.DWORD, w.HANDLE]
        self.k.CreateFileW.restype = w.HANDLE
        self.k.GetFileInformationByHandleEx.argtypes = [w.HANDLE, ctypes.c_int,
                                                        ctypes.c_void_p, w.DWORD]
        self.k.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD]
        self.k.GetVolumeInformationByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.LPWSTR, w.DWORD]
        self.k.GetDiskFreeSpaceExW.argtypes = [w.LPCWSTR, ctypes.c_void_p,
                                              ctypes.c_void_p, ctypes.c_void_p]
        self.k.GetDriveTypeW.argtypes = [w.LPCWSTR]
        self.k.CloseHandle.argtypes = [w.HANDLE]

    def query(self, handle, kind, structure):
        value = structure()
        if not self.k.GetFileInformationByHandleEx(handle, kind, ctypes.byref(value), ctypes.sizeof(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    def open_volume(self, drive):
        # Only this fixed anchor uses a pathname; no arbitrary root is opened by path.
        require(drive == "D:", "fixed_drive_required")
        handle = self.k.CreateFileW("D:\\", 0x80, 7, None, 3, 0x02200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.initial[handle] = self.raw_info(handle)
        except Exception:
            self.k.CloseHandle(handle)
            raise
        return handle

    def open_child(self, parent, name):
        require(name not in ("", ".", "..") and not any(x in name for x in "\\/:\x00"),
                "relative_single_component_required")
        class Unicode(ctypes.Structure):
            _fields_ = [("Length", w.USHORT), ("MaximumLength", w.USHORT), ("Buffer", w.LPWSTR)]
        class Attributes(ctypes.Structure):
            _fields_ = [("Length", w.ULONG), ("RootDirectory", w.HANDLE),
                        ("ObjectName", ctypes.POINTER(Unicode)), ("Attributes", w.ULONG),
                        ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]
        class IoStatus(ctypes.Structure):
            _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]
        buf = ctypes.create_unicode_buffer(name)
        size = len(name.encode("utf-16-le"))
        require(size <= 65532, "entry_name_bound")
        unicode = Unicode(size, size + 2, ctypes.cast(buf, w.LPWSTR))
        attrs = Attributes(ctypes.sizeof(Attributes), parent, ctypes.pointer(unicode),
                           0x1040, None, None)  # OBJ_CASE_INSENSITIVE | OBJ_DONT_REPARSE
        handle, status = w.HANDLE(), IoStatus()
        call = self.nt.NtCreateFile
        call.restype = w.LONG
        call.argtypes = [ctypes.POINTER(w.HANDLE), w.ULONG, ctypes.POINTER(Attributes),
                         ctypes.POINTER(IoStatus), ctypes.c_void_p, w.ULONG, w.ULONG,
                         w.ULONG, w.ULONG, ctypes.c_void_p, w.ULONG]
        code = call(ctypes.byref(handle), 0x100081, ctypes.byref(attrs), ctypes.byref(status),
                    None, 0, 1, 1, 0x00200020, None, 0)
        if code < 0:
            raise OSError("NtCreateFile:" + hex(code & 0xffffffff))
        try:
            self.initial[handle.value] = self.raw_info(handle.value)
        except Exception:
            self.k.CloseHandle(handle)
            raise
        return handle.value

    def raw_info(self, handle):
        class Standard(ctypes.Structure):
            _fields_ = [("AllocationSize", ctypes.c_longlong), ("EndOfFile", ctypes.c_longlong),
                        ("NumberOfLinks", w.DWORD), ("DeletePending", ctypes.c_ubyte),
                        ("Directory", ctypes.c_ubyte)]
        class Basic(ctypes.Structure):
            _fields_ = [("Creation", ctypes.c_longlong), ("Access", ctypes.c_longlong),
                        ("Write", ctypes.c_longlong), ("Change", ctypes.c_longlong), ("Attributes", w.DWORD)]
        class Identity(ctypes.Structure):
            _fields_ = [("VolumeSerial", ctypes.c_ulonglong), ("FileId", ctypes.c_ubyte * 16)]
        class Compression(ctypes.Structure):
            _fields_ = [("Size", ctypes.c_longlong), ("Format", w.USHORT),
                        ("Unit", ctypes.c_ubyte), ("Chunk", ctypes.c_ubyte),
                        ("Cluster", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte * 3)]
        std, basic, identity = self.query(handle, 1, Standard), self.query(handle, 0, Basic), self.query(handle, 18, Identity)
        if not std.Directory:
            streams = ctypes.create_string_buffer(65536)
            require(self.k.GetFileInformationByHandleEx(handle, 7, streams, len(streams)) != 0,
                    "stream_metadata_unavailable")
            reject_named_streams(streams.raw)
        size = self.query(handle, 8, Compression).Size if basic.Attributes & 0xa00 else std.AllocationSize
        return {"volume_serial": identity.VolumeSerial, "file_id": bytes(identity.FileId).hex(),
                "directory": bool(std.Directory), "links": std.NumberOfLinks,
                "reparse": bool(basic.Attributes & 0x400), "delete_pending": bool(std.DeletePending),
                "allocated_bytes": size, "logical_bytes": std.EndOfFile,
                "write_time": basic.Write, "change_time": basic.Change}

    def volume(self, handle):
        path, filesystem = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(32)
        length = self.k.GetFinalPathNameByHandleW(handle, path, len(path), 1)
        require(0 < length < len(path) and path.value.startswith("\\\\?\\Volume{"), "volume_guid_unknown")
        require(self.k.GetVolumeInformationByHandleW(handle, None, 0, None, None, None,
                filesystem, len(filesystem)) != 0, "volume_filesystem_unknown")
        free, capacity, total_free = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        require(self.k.GetDiskFreeSpaceExW(path.value, ctypes.byref(free), ctypes.byref(capacity),
                ctypes.byref(total_free)) != 0, "volume_space_unknown")
        self.volume_id = path.value
        return {"volume_id": path.value, "capacity_bytes": capacity.value,
                "free_bytes": free.value, "filesystem": filesystem.value,
                "drive_type": self.k.GetDriveTypeW("D:\\"),
                "physical_volume_not_backup": True}

    def info(self, handle):
        value = self.raw_info(handle)
        anchor_serial = next(iter(self.initial.values()))["volume_serial"]
        require(value["volume_serial"] == anchor_serial, "cross_volume_rejected")
        require(not value["delete_pending"], "deleted_object_rejected")
        return {**value, "volume_id": self.volume_id}

    def entries(self, handle):
        class IoStatus(ctypes.Structure):
            _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]
        call = self.nt.NtQueryDirectoryFile
        call.restype = w.LONG
        call.argtypes = [w.HANDLE, w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.POINTER(IoStatus), ctypes.c_void_p, w.ULONG, ctypes.c_int,
                         ctypes.c_ubyte, ctypes.c_void_p, ctypes.c_ubyte]
        buffer, status, restart = ctypes.create_string_buffer(65536), IoStatus(), True
        while True:
            code = call(w.HANDLE(handle), None, None, None, ctypes.byref(status), buffer,
                        len(buffer), 12, False, None, restart)  # FileNamesInformation
            restart = False
            unsigned = code & 0xffffffff
            if unsigned == 0x80000006:
                return
            require(code >= 0, "directory_query:" + hex(unsigned))
            raw, offset = buffer.raw[:status.Information], 0
            require(raw, "directory_empty_response")
            while True:
                require(offset + 12 <= len(raw), "directory_record_truncated")
                next_offset = int.from_bytes(raw[offset:offset + 4], "little")
                length = int.from_bytes(raw[offset + 8:offset + 12], "little")
                require(length % 2 == 0 and offset + 12 + length <= len(raw), "directory_name_truncated")
                name = raw[offset + 12:offset + 12 + length].decode("utf-16-le")
                if name not in (".", ".."):
                    yield name
                if not next_offset:
                    break
                require(next_offset >= 12 + length, "directory_offset_invalid")
                offset += next_offset

    def verify_unchanged(self, handle):
        require(self.raw_info(handle) == self.initial[handle], "object_changed_during_sample")

    def close(self, handle):
        require(self.k.CloseHandle(w.HANDLE(handle)) != 0, "handle_close_failed")


def bounded_native_sample(scope, seconds=8, *, temp_directory=None):
    """Child deadline prevents a blocked native metadata call blocking the Worker.

    No shell/PowerShell/network. Caller must already own the original boundary.
    Process launch and OS kill scheduling still require native qualification.
    """
    require(os.name == "nt", "native_windows_required")
    require(type(seconds) in (int, float) and 0 < seconds <= 8, "sample_time_limit")
    scope_identity(scope)
    environment = {"SystemRoot": os.environ["SystemRoot"]}
    if temp_directory is not None:
        from .checkpoint import plain
        path = PureWindowsPath(temp_directory)
        require(path.is_absolute() and path.drive.upper() == "D:" and ".." not in path.parts
                and any(PureWindowsPath(root) == path or PureWindowsPath(root) in path.parents
                        for root in scope["persistent_roots"]), "sampler_temp_outside_original_D_scope")
        plain(Path(temp_directory))
        require(Path(temp_directory).is_dir(), "sampler_existing_D_temp_required")
        environment.update(TEMP=temp_directory, TMP=temp_directory, TMPDIR=temp_directory)
    started = time.monotonic()
    child = subprocess.Popen([sys.executable, "-I", "-B", os.path.abspath(__file__), "--native-child"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             creationflags=0x08000000,
                             env=environment)
    try:
        stdout, stderr = child.communicate(encoded(scope), timeout=max(0.01, seconds - (time.monotonic() - started)))
        require(child.returncode == 0 and len(stdout) <= MAX_OUTPUT and len(stderr) <= 4096,
                "native_child_failed_or_output_bound")
        return json.loads(stdout)
    except subprocess.TimeoutExpired:
        child.kill()
        try:
            child.communicate(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
        reaped = child.poll() is not None
        return {"schema": "controlled_D_allocated_sample_candidate_v1", "sample_id": uuid.uuid4().hex,
                "scope_sha256": scope_identity(scope), "started_at": None, "observed_at": utc(),
                "status": "PARTIAL", "allocated_bytes": None, "volume": None, "records": [],
                "gaps": [{"reason": "native_child_deadline", "child_pid": child.pid}],
                "duration_seconds": time.monotonic() - started,
                "child_reaped": reaped,
                "original_child_reconciliation_required": not reaped}


if __name__ == "__main__":
    require(sys.argv[1:] == ["--native-child"], "explicit_native_child_only")
    raw = sys.stdin.buffer.read(16385)
    require(len(raw) <= 16384, "scope_input_limit")
    print(encoded(collect(json.loads(raw), WindowsHandles())).decode("ascii"))
