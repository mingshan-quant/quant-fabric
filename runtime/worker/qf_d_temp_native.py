"""Fixed D directory handles only; no command runner or general path API."""
import ctypes as C
import os
import re

TARGET = r"D:\quant-fabric\workers\local-01\temp"
PARTS = ("quant-fabric", "workers", "local-01", "temp")
U32, U16, H = C.c_uint32, C.c_uint16, C.c_void_p


class Held(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def need(ok, code):
    if not ok:
        raise Held(code)


class Unicode(C.Structure):
    _fields_ = [("Length", U16), ("MaximumLength", U16), ("Buffer", H)]


class Attributes(C.Structure):
    _fields_ = [("Length", U32), ("RootDirectory", H),
                ("ObjectName", C.POINTER(Unicode)), ("Attributes", U32),
                ("SecurityDescriptor", H), ("SecurityQualityOfService", H)]


class IoStatus(C.Structure):
    _fields_ = [("Status", C.c_size_t), ("Information", C.c_size_t)]


class AttributeTag(C.Structure):
    _fields_ = [("Attributes", U32), ("ReparseTag", U32)]


class FileId(C.Structure):
    _fields_ = [("VolumeSerialNumber", C.c_uint64), ("FileId", C.c_ubyte * 16)]


class Native:
    """Only opens D root, then fixed single names relative to held parents.

    Share READ only: deny preexisting/new write and delete opens for the held
    directories. NtCreateFile returns the newly created object's handle in the
    same operation, avoiding the mkdir/reopen ownership gap.
    """
    def __init__(self):
        need(os.name == "nt", "WINDOWS_REQUIRED")
        self.k = C.WinDLL("kernel32", use_last_error=True)
        self.n = C.WinDLL("ntdll", use_last_error=True)
        spec = {
            "CreateFileW": ([C.c_wchar_p, U32, U32, H, U32, U32, H], H),
            "CloseHandle": ([H], C.c_int32),
            "GetDriveTypeW": ([C.c_wchar_p], U32),
            "QueryDosDeviceW": ([C.c_wchar_p, C.c_wchar_p, U32], U32),
            "GetVolumeNameForVolumeMountPointW": ([C.c_wchar_p, C.c_wchar_p, U32], C.c_int32),
            "GetFinalPathNameByHandleW": ([H, C.c_wchar_p, U32, U32], U32),
            "GetFileInformationByHandleEx": ([H, C.c_int, H, U32], C.c_int32),
            "SetFileInformationByHandle": ([H, C.c_int, H, U32], C.c_int32),
            "GetVolumeInformationByHandleW": ([H, C.c_wchar_p, U32, H, H, H, C.c_wchar_p, U32], C.c_int32),
        }
        for name, (args, result) in spec.items():
            fn = getattr(self.k, name)
            fn.argtypes, fn.restype = args, result
        self.n.NtCreateFile.argtypes = [C.POINTER(H), U32, C.POINTER(Attributes),
            C.POINTER(IoStatus), H, U32, U32, U32, U32, H, U32]
        self.n.NtCreateFile.restype = C.c_int32
        self.volume = None
        self.device = None

    def _mapping(self):
        need(self.k.GetDriveTypeW("D:\\") == 3, "D_NOT_FIXED_LOCAL_VOLUME")
        device = C.create_unicode_buffer(1024)
        need(self.k.QueryDosDeviceW("D:", device, len(device)), "D_DEVICE_QUERY_FAILED")
        need(re.fullmatch(r"\\Device\\HarddiskVolume[0-9]+", device.value) is not None,
             "D_ALIAS_OR_NETWORK_REJECTED")
        volumes = []
        for drive in ("D:\\", "C:\\"):
            value = C.create_unicode_buffer(128)
            need(self.k.GetVolumeNameForVolumeMountPointW(drive, value, len(value)),
                 "VOLUME_ID_QUERY_FAILED")
            need(re.fullmatch(r"\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\}\\", value.value) is not None,
                 "VOLUME_ID_INVALID")
            volumes.append(value.value)
        need(volumes[0].casefold() != volumes[1].casefold(), "D_ALIASES_C_VOLUME")
        return volumes[0], device.value

    def mapping_unchanged(self):
        need(self._mapping() == (self.volume, self.device), "D_MAPPING_CHANGED")

    def root(self):
        self.volume, self.device = self._mapping()
        handle = self.k.CreateFileW("D:\\", 0x1000a0, 1, None, 3,
                                    0x02000000 | 0x00200000, None)
        need(handle not in (None, C.c_void_p(-1).value), "D_ROOT_OPEN_FAILED")
        try:
            row = self.inspect(handle, 0)
            filesystem = C.create_unicode_buffer(32)
            need(self.k.GetVolumeInformationByHandleW(handle, None, 0, None, None,
                    None, filesystem, len(filesystem)), "D_FILESYSTEM_QUERY_FAILED")
            need(filesystem.value in {"NTFS", "ReFS"}, "D_FILESYSTEM_UNSUPPORTED")
            self.mapping_unchanged()
            return handle, dict(row, volume_guid=self.volume, filesystem=filesystem.value)
        except BaseException:
            self.close(handle)
            raise

    def inspect(self, handle, depth):
        attrs, identity = AttributeTag(), FileId()
        need(self.k.GetFileInformationByHandleEx(handle, 9, C.byref(attrs), C.sizeof(attrs)),
             "DIRECTORY_ATTRIBUTES_UNAVAILABLE")
        need(attrs.Attributes & 0x10 and not attrs.Attributes & 0x400 and not attrs.ReparseTag,
             "NON_DIRECTORY_OR_REPARSE")
        need(self.k.GetFileInformationByHandleEx(handle, 18, C.byref(identity), C.sizeof(identity)),
             "DIRECTORY_ID_UNAVAILABLE")
        final = C.create_unicode_buffer(512)
        count = self.k.GetFinalPathNameByHandleW(handle, final, len(final), 1)
        expected = self.volume + "\\".join(PARTS[:depth])
        need(0 < count < len(final) and final.value.rstrip("\\").casefold()
             == expected.rstrip("\\").casefold(), "DIRECTORY_PATH_CHANGED")
        return {"depth": depth, "volume_serial": identity.VolumeSerialNumber,
                "file_id": bytes(identity.FileId).hex()}

    def _child(self, parent, depth, create):
        need(type(depth) is int and 1 <= depth <= len(PARTS), "FIXED_COMPONENT_REQUIRED")
        name = PARTS[depth - 1]
        buffer = C.create_unicode_buffer(name)
        string = Unicode(len(name.encode("utf-16-le")), len(name.encode("utf-16-le")) + 2,
                         C.cast(buffer, H))
        attrs = Attributes(C.sizeof(Attributes), parent, C.pointer(string), 0x40, None, None)
        handle, status = H(), IoStatus()
        # FILE_CREATE never overwrites; FILE_OPEN never creates. No share-write/delete.
        code = self.n.NtCreateFile(C.byref(handle), 0x1000a0 | (0x10000 if create else 0),
            C.byref(attrs), C.byref(status), None, 0x10, 1, 2 if create else 1,
            0x1 | 0x20 | 0x00200000, None, 0)
        unsigned = code & 0xffffffff
        if code < 0:
            if unsigned in {0xc0000034, 0xc000003a} and not create:
                return None
            if unsigned == 0xc0000035 and create:
                raise Held("CREATE_COLLISION")
            raise Held("DIRECTORY_CREATE_FAILED" if create else "DIRECTORY_OPEN_FAILED")
        if status.Information != (2 if create else 1):
            self.close(handle.value)
            raise Held("DIRECTORY_DISPOSITION_UNKNOWN")
        return handle.value

    def open_child(self, parent, depth):
        return self._child(parent, depth, False)

    def create_child(self, parent, depth):
        return self._child(parent, depth, True)

    def remove_owned_empty(self, handle, identity):
        # OS atomically rejects nonempty directories; deletion is by owned handle,
        # never by a re-resolved pathname and never recursive.
        need(self.inspect(handle, identity["depth"]) == identity, "CLEANUP_ID_CHANGED")
        delete = C.c_ubyte(1)
        if not self.k.SetFileInformationByHandle(handle, 4, C.byref(delete), C.sizeof(delete)):
            return "KEPT_NOT_EMPTY_OR_UNCONFIRMED"
        return "DELETE_PENDING_SAME_EMPTY_OBJECT"

    def close(self, handle):
        need(bool(self.k.CloseHandle(handle)), "HANDLE_CLOSE_UNCONFIRMED")


def initialize(native, verify, result):
    """One finite transaction; crashes leave only the external UNKNOWN intent."""
    opened, created, completed = [], [], False
    try:
        verify()
        handle, volume = native.root()
        opened.append(handle)
        result["volume"] = volume
        for depth in range(1, 5):
            verify()
            native.mapping_unchanged()
            parent = opened[-1]
            native.inspect(parent, depth - 1)
            child = native.open_child(parent, depth)
            new = child is None
            if new:
                verify()
                result.setdefault("creation_attempts", []).append(depth)
                child = native.create_child(parent, depth)
            opened.append(child)
            # A failed inspection must never authorize rollback of an unknown ID.
            try:
                identity = native.inspect(child, depth)
            except Exception:
                if new:
                    result.setdefault("created_identity_unknown_kept", []).append(depth)
                raise
            if new:
                created.append((child, identity))
            result["directories"].append(dict(identity, created=new))
            need(identity["volume_serial"] == volume["volume_serial"], "CROSS_VOLUME_REJECTED")
        verify()
        native.mapping_unchanged()
        for row, handle in zip(result["directories"], opened[1:]):
            need(native.inspect(handle, row["depth"]) == {k: row[k] for k in
                 ("depth", "volume_serial", "file_id")}, "DIRECTORY_ID_CHANGED")
        completed = True
        result.update(status="COMPLETED", code="CREATED" if created else "ALREADY_DIRECTORY",
                      directory_ready=True)
    finally:
        if not completed:
            for handle, identity in reversed(created):
                try:
                    outcome = native.remove_owned_empty(handle, identity)
                except Exception:
                    outcome = "KEPT_IDENTITY_OR_CLEANUP_UNKNOWN"
                result["cleanup"].append({"depth": identity["depth"], "outcome": outcome})
                try:
                    native.close(handle)
                    opened.remove(handle)
                except Exception:
                    result["cleanup"].append({"depth": identity["depth"], "outcome": "CLOSE_UNKNOWN"})
        for handle in reversed(opened):
            try:
                native.close(handle)
            except Exception:
                result.update(status="HELD", code="HANDLE_CLOSE_UNCONFIRMED", directory_ready=False)
