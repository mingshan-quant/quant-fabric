"""Only fixed inbox PowerShell; no commands, changes, or general path exemption.

Keep native read-sharing-only handles until the existing Job finishes. Ordinary
custody remains single-link. Cached Authenticode failure is HELD, never a fallback.
Windows adapter requires actual onsite qualification; doubles are not that proof.
"""
import ctypes as C
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import PureWindowsPath
import struct
import time
import uuid

from qf_worker_lifecycle import CustodyError

PATH = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
TRUSTED = frozenset(("S-1-5-18", "S-1-5-32-544",
    "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"))
# Write data/append/EA/attributes/delete-child/delete/DACL/owner/generic write/all.
WRITE = 0x00000002 | 0x00000004 | 0x00000010 | 0x00000040 | 0x00000100 | 0x00010000 | 0x00040000 | 0x00080000 | 0x40000000 | 0x10000000
U32, U16, PTR = C.c_uint32, C.c_uint16, C.c_void_p


def need(ok, reason):
    if not ok:
        raise CustodyError("system_executable_" + reason)


def validate_acl(owner, aces):
    need(owner in TRUSTED and isinstance(aces, list) and 0 < len(aces) <= 128, "unsafe_acl")
    for kind, flags, mask, sid in aces:
        need(kind in (0, 1), "unsupported_ace")
        # INHERIT_ONLY does not grant access to this object.
        if kind == 0 and not flags & 8 and mask & WRITE:
            need(sid in TRUSTED, "untrusted_write_acl")


class FileInfo(C.Structure):
    _fields_ = [("attributes", U32), ("created", U32 * 2), ("accessed", U32 * 2),
        ("written", U32 * 2), ("volume", U32), ("size_hi", U32), ("size_lo", U32),
        ("links", U32), ("index_hi", U32), ("index_lo", U32)]


class TrustFile(C.Structure):
    _fields_ = [("size", U32), ("path", C.c_wchar_p), ("handle", PTR), ("subject", PTR)]


class TrustData(C.Structure):
    _fields_ = [("size", U32), ("policy", PTR), ("sip", PTR), ("ui", U32),
        ("revoke", U32), ("choice", U32), ("file", PTR), ("action", U32),
        ("state", PTR), ("url", C.c_wchar_p), ("flags", U32), ("context", U32), ("settings", PTR)]


class ProviderCert(C.Structure):
    # Only the documented prefix is dereferenced; no array pointer arithmetic.
    _fields_ = [("size", U32), ("cert", PTR)]


class ProviderSigner(C.Structure):
    _fields_ = [("size", U32), ("verify_time", U32 * 2), ("count", U32),
        ("chain", C.POINTER(ProviderCert)), ("kind", U32), ("signer", PTR),
        ("error", U32), ("counter_count", U32), ("counters", PTR), ("context", PTR)]


def _api(lib, name, result, args):
    function = getattr(lib, name)
    function.restype, function.argtypes = result, args
    return function


def trust_status(value):
    """WinVerifyTrust returns a LONG, not an HRESULT; only zero succeeds."""
    bits = int(value) & 0xffffffff
    symbols = {0: "ERROR_SUCCESS", 0x800B0100: "TRUST_E_NOSIGNATURE",
        0x800B0109: "CERT_E_UNTRUSTEDROOT", 0x80092013: "CRYPT_E_REVOCATION_OFFLINE"}
    return {"long_signed": C.c_int32(bits).value, "hex_u32": f"0x{bits:08X}",
        "symbol_hint": symbols.get(bits), "accepted": bits == 0}


def _trust_call(verify, action, data):
    # Supplementary thread-local last error is never the trust decision.
    if hasattr(C, "set_last_error"):
        C.set_last_error(0)
    value = verify(None, action, C.byref(data))
    last = C.get_last_error() if hasattr(C, "get_last_error") else None
    return dict(trust_status(value), last_error_supplementary=last)


class Native:
    def __init__(self):
        need(os.name == "nt" and C.sizeof(PTR) == 8, "native_x64_required")
        # No current-directory DLL search.
        self.kernel = C.WinDLL(r"C:\Windows\System32\kernel32.dll", use_last_error=True)
        self.advapi = C.WinDLL(r"C:\Windows\System32\advapi32.dll", use_last_error=True)
        self.trust = C.WinDLL(r"C:\Windows\System32\wintrust.dll", use_last_error=True)
        self.crypt = C.WinDLL(r"C:\Windows\System32\crypt32.dll", use_last_error=True)
        self.open = _api(self.kernel, "CreateFileW", PTR, [C.c_wchar_p, U32, U32, PTR, U32, U32, PTR])
        self.close = _api(self.kernel, "CloseHandle", C.c_int, [PTR])
        self.info = _api(self.kernel, "GetFileInformationByHandle", C.c_int, [PTR, C.POINTER(FileInfo)])
        self.final = _api(self.kernel, "GetFinalPathNameByHandleW", U32, [PTR, C.c_wchar_p, U32, U32])
        self.read = _api(self.kernel, "ReadFile", C.c_int, [PTR, PTR, U32, C.POINTER(U32), PTR])
        self.seek = _api(self.kernel, "SetFilePointerEx", C.c_int, [PTR, C.c_int64, PTR, U32])
        self.security = _api(self.advapi, "GetSecurityInfo", U32,
            [PTR, U32, U32, C.POINTER(PTR), PTR, C.POINTER(PTR), PTR, C.POINTER(PTR)])
        self.sid_string = _api(self.advapi, "ConvertSidToStringSidW", C.c_int, [PTR, C.POINTER(PTR)])
        self.ace = _api(self.advapi, "GetAce", C.c_int, [PTR, U32, C.POINTER(PTR)])
        self.free = _api(self.kernel, "LocalFree", PTR, [PTR])

    def acquire(self, path, directory=False):
        handle = self.open(path, 0x00020000 | (0 if directory else 0x80000000),
                           3 if directory else 1, None, 3,
                           0x00200000 | (0x02000000 if directory else 0), None)
        need(handle not in (None, C.c_void_p(-1).value), "open_failed")
        return handle

    def identity(self, handle, path, directory=False):
        item, final = FileInfo(), C.create_unicode_buffer(1024)
        need(self.info(handle, C.byref(item)), "identity_unavailable")
        length = self.final(handle, final, 1024, 0)
        need(0 < length < 1024 and final.value.casefold() == ("\\\\?\\" + path).casefold(), "resolved_path_mismatch")
        need(not item.attributes & 0x400 and bool(item.attributes & 0x10) == directory, "reparse_or_type")
        size = (item.size_hi << 32) | item.size_lo
        need(directory or (0 < size <= 128 * 1024 * 1024 and 1 <= item.links <= 32), "size_or_links")
        return (item.volume, item.index_hi, item.index_lo, size, item.links,
                tuple(item.written), item.attributes)

    def _sid(self, pointer):
        text = PTR()
        need(pointer and self.sid_string(pointer, C.byref(text)), "sid_unavailable")
        try:
            return C.wstring_at(text)
        finally:
            self.free(text)

    def acl(self, handle):
        owner, dacl, descriptor = PTR(), PTR(), PTR()
        need(self.security(handle, 1, 5, C.byref(owner), None, C.byref(dacl), None,
                           C.byref(descriptor)) == 0, "acl_unavailable")
        try:
            need(dacl.value, "null_dacl")
            header = C.string_at(dacl, 8)
            _, _, size, count, _ = struct.unpack("<BBHHH", header)
            need(8 <= size <= 65535 and 0 < count <= 128, "unsafe_acl")
            rows = []
            for i in range(count):
                ace = PTR()
                need(self.ace(dacl, i, C.byref(ace)), "ace_unavailable")
                kind, flags, length, mask = struct.unpack("<BBHI", C.string_at(ace, 8))
                need(kind in (0, 1) and length >= 16, "unsupported_ace")
                rows.append((kind, flags, mask, self._sid(ace.value + 8)))
            sid = self._sid(owner)
            validate_acl(sid, rows)
            return sid, rows
        finally:
            if descriptor:
                self.free(descriptor)

    def digest(self, handle, deadline):
        need(self.seek(handle, 0, None, 0), "seek_failed")
        digest, total, buf, got = hashlib.sha256(), 0, C.create_string_buffer(65536), U32()
        while True:
            need(time.monotonic() < deadline, "deadline")
            need(self.read(handle, buf, len(buf), C.byref(got), None), "read_failed")
            if not got.value:
                break
            total += got.value
            need(total <= 128 * 1024 * 1024, "size_or_links")
            digest.update(buf.raw[:got.value])
        return digest.hexdigest(), total

    def signature(self, handle):
        self.signature_evidence = diagnostic = {
            "schema": "qf_offline_signature_diagnostic_v1", "fixed_path": PATH,
            "action_guid": "00aac56b-cd44-11d0-8cc2-00c04fc295ee",
            "policy": {"ui": 2, "revoke": 1, "choice": 1, "flags": 0x3080,
                "network_revocation": False, "catalog_evaluated": False},
            "abi": {"pointer_bytes": C.sizeof(PTR), "long_bytes": C.sizeof(C.c_int32),
                "wchar_bytes": C.sizeof(C.c_wchar), "trust_file_bytes": C.sizeof(TrustFile),
                "trust_data_bytes": C.sizeof(TrustData),
                "trust_file_offsets": {n: getattr(TrustFile, n).offset for n, _ in TrustFile._fields_},
                "trust_data_offsets": {n: getattr(TrustData, n).offset for n, _ in TrustData._fields_}},
            "verify": None, "close": None, "state_present_after_verify": None,
            "signer_error_u32": None, "publisher_allowed": None,
            "verify_exception_type": None, "close_exception_type": None}
        verify = _api(self.trust, "WinVerifyTrust", C.c_int32, [PTR, PTR, C.POINTER(TrustData)])
        provider = _api(self.trust, "WTHelperProvDataFromStateData", PTR, [PTR])
        signer = _api(self.trust, "WTHelperGetProvSignerFromChain", C.POINTER(ProviderSigner), [PTR, U32, C.c_int, U32])
        name = _api(self.crypt, "CertGetNameStringW", U32, [PTR, U32, U32, PTR, C.c_wchar_p, U32])
        action = (C.c_ubyte * 16).from_buffer_copy(uuid.UUID("00aac56b-cd44-11d0-8cc2-00c04fc295ee").bytes_le)
        file = TrustFile(C.sizeof(TrustFile), PATH, handle, None)
        data = TrustData()
        data.size, data.ui, data.revoke, data.choice = C.sizeof(data), 2, 1, 1
        data.file, data.action, data.flags = C.cast(C.pointer(file), PTR), 1, 0x1000 | 0x2000 | 0x80
        primary = None
        try:
            try:
                diagnostic["verify"] = _trust_call(verify, action, data)
            except BaseException as exc:
                diagnostic["verify_exception_type"] = type(exc).__name__
                raise
            finally:
                diagnostic["state_present_after_verify"] = bool(data.state)
            need(diagnostic["verify"]["accepted"], "offline_signature_rejected")
            p = provider(data.state)
            need(p, "signer_unavailable")
            s = signer(p, 0, False, 0)
            if s:
                diagnostic["signer_error_u32"] = int(s.contents.error)
            need(s and s.contents.error == 0 and 1 <= s.contents.count <= 32 and s.contents.chain, "signer_unavailable")
            text = C.create_unicode_buffer(256)
            length = name(s.contents.chain.contents.cert, 4, 0, None, text, 256)
            diagnostic["publisher_allowed"] = bool(1 < length <= 256 and text.value in ("Microsoft Windows", "Microsoft Corporation"))
            need(diagnostic["publisher_allowed"], "publisher_rejected")
            return text.value
        except BaseException as exc:
            primary = exc
            raise
        finally:
            data.action = 2
            try:
                diagnostic["close"] = _trust_call(verify, action, data)
                need(diagnostic["close"]["accepted"], "signature_cleanup_failed")
            except BaseException as exc:
                diagnostic["close_exception_type"] = type(exc).__name__
                if primary is None:
                    raise


class PowerShellCustody:
    def __init__(self, path, deadline):
        need(str(path) == PATH, "fixed_path_required")
        self.deadline, self.stack, self.records = deadline, ExitStack(), []
        self.cleanup_errors = []
        self.evidence = {"identity_basis": "HELD_NATIVE_HANDLE_READ_SHARE_ONLY",
            "fixed_path_only": True, "fixed_path": PATH, "sha256": None,
            "content_read": False, "content_read_attempted": False,
            "signature": "NOT_VERIFIED", "signature_diagnostic": None,
            "held_file_identity": None, "acl_sha256": None,
            "handles_closed": None, "cleanup_errors": self.cleanup_errors}

    def _close_handle(self, handle):
        try:
            if not self.native.close(handle):
                self.cleanup_errors.append("handle_close_failed")
        except BaseException:
            self.cleanup_errors.append("handle_close_unknown")

    def __enter__(self):
        try:
            self.native = Native()
            paths = list(reversed(PureWindowsPath(PATH).parents)) + [PureWindowsPath(PATH)]
            for p in paths:
                path, directory = str(p), str(p) != PATH
                handle = self.native.acquire(path, directory)
                self.stack.callback(self._close_handle, handle)
                identity = self.native.identity(handle, path, directory)
                # A volume root is not a replaceable path component. Its default
                # create-directory ACE need not prohibit other unrelated users.
                acl = None if p == PureWindowsPath(PureWindowsPath(PATH).anchor) else self.native.acl(handle)
                self.records.append((handle, path, directory, identity, acl))
            handle = self.records[-1][0]
            self.evidence["held_file_identity"] = self.records[-1][3]
            self.evidence["acl_sha256"] = hashlib.sha256(json.dumps(
                self.records[-1][4], separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            publisher = self.native.signature(handle)
            self.evidence["content_read_attempted"] = True
            self.sha256, size = self.native.digest(handle, self.deadline)
            self.evidence["content_read"] = True
            need(size == self.records[-1][3][3], "read_size_mismatch")
            self.check()
            self.evidence.update({"identity_basis": "HELD_NATIVE_HANDLE_READ_SHARE_ONLY",
                "sha256": self.sha256, "bytes": size, "link_count": self.records[-1][3][4],
                "content_read": True,
                "publisher": publisher, "signature": "CACHED_AUTHENTICODE_VALID",
                "revocation_freshness": "LOCAL_CACHE_ONLY_NOT_ONLINE_FRESHNESS",
                "acl_policy": "TRUSTED_SYSTEM_WRITERS_ONLY", "fixed_path_only": True,
                "handles_closed": None, "cleanup_errors": self.cleanup_errors})
            self.evidence["signature_diagnostic"] = getattr(self.native, "signature_evidence", None)
            return self
        except BaseException as exc:
            self.evidence["signature_diagnostic"] = getattr(getattr(self, "native", None), "signature_evidence", None)
            self.stack.close()
            self.evidence["handles_closed"] = not self.cleanup_errors
            exc.system_executable_diagnostics = self.evidence
            raise

    def check(self):
        need(time.monotonic() < self.deadline, "deadline")
        for handle, path, directory, before, acl in self.records:
            current_acl = None if acl is None else self.native.acl(handle)
            need(self.native.identity(handle, path, directory) == before and current_acl == acl, "identity_or_acl_changed")
        digest, size = self.native.digest(self.records[-1][0], self.deadline)
        need(digest == self.sha256 and size == self.records[-1][3][3], "bytes_changed")

    def __exit__(self, kind, value, traceback):
        try:
            if kind is None:
                self.check()
        finally:
            self.stack.close()
            if hasattr(self, "evidence"):
                self.evidence["handles_closed"] = not self.cleanup_errors
        if kind is None:
            need(not self.cleanup_errors, "handle_cleanup_unknown")
        return False
