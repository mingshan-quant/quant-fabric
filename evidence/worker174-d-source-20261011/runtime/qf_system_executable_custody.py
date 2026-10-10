"""Only fixed inbox PowerShell; no commands, changes, or general path exemption.

Keep native read-sharing-only handles until the existing Job finishes. Ordinary
custody remains single-link. Only absent embedded signatures may use the separate
installed-catalog representation; every trust/identity failure remains HELD.
Windows adapter requires actual onsite qualification; doubles are not that proof.
"""
import ctypes as C
from contextlib import ExitStack
import hashlib
import json
import os
import re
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
CATALOG_ROOT = r"C:\Windows\System32\CatRoot"
CATALOG_SUBSYSTEM = "f750e6c3-38ee-11d1-85e5-00c04fc295ee"
NOSIGNATURE = 0x800B0100
CRYPTSVC_SID = "S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459"


def catalog_path(value):
    """Only the local installed OS-component store; no task-supplied path."""
    need(isinstance(value, str) and len(value) < 260 and "\x00" not in value,
         "catalog_path_rejected")
    parent = CATALOG_ROOT + "\\{" + CATALOG_SUBSYSTEM + "}"
    p = PureWindowsPath(value)
    need(str(p) == value and str(p.parent).casefold() == parent.casefold()
         and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.~-]{0,123}\.cat", p.name, re.I)
         and ".." not in p.name, "catalog_path_rejected")
    return value


def catalog_path_diagnostic(value):
    """Bounded observation of THIS local CatalogInfo result, before refusal.

    This neither authorizes a path nor reads a catalog/secret/environment value.
    catalog_path remains the only gate. Its bounded filename rule includes the
    native OS package separator tilde. No normalization or
    synthetic counterexample can establish why a real Windows path was refused.
    """
    string=isinstance(value,str)
    length=len(value) if string else None
    inspectable=string and length<=4096
    parent=CATALOG_ROOT+'\\{'+CATALOG_SUBSYSTEM+'}'
    parsed=PureWindowsPath(value) if inspectable else None
    predicates={
        'is_string':string,
        'length_lt_260':length<260 if string else False,
        'no_nul':'\x00' not in value if inspectable else None,
        'canonical_spelling_unchanged':str(parsed)==value if parsed is not None else None,
        'parent_is_exact_installed_subsystem':str(parsed.parent).casefold()==parent.casefold() if parsed is not None else None,
        'filename_matches_cat_rule':bool(re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.~-]{0,123}\.cat',parsed.name,re.I)) if parsed is not None else None,
        'filename_has_no_dot_dot':'..' not in parsed.name if parsed is not None else None}
    encoded=value.encode('utf-16le',errors='surrogatepass') if inspectable else None
    return {'schema':'qf_catalog_info_path_observation_v2','source':'CryptCATCatalogInfoFromContext.CatalogInfo.path',
        'captured_before_validation':True,'raw_path':value[:1024] if string else None,
        'raw_path_type':type(value).__name__,'characters':length,
        'utf16_code_units':len(encoded)//2 if encoded is not None else None,
        'raw_path_truncated':bool(string and length>1024),'capture_character_limit':1024,
        'representation_sha256_utf16le':hashlib.sha256(encoded).hexdigest() if encoded is not None else None,
        'predicates':predicates,'first_failed_predicate':next((k for k,v in predicates.items() if v is not True),None),
        'diagnostic_only_not_authorization':True,'path_or_catalog_body_opened_by_observer':False}


def need(ok, reason):
    if not ok:
        raise CustodyError("system_executable_" + reason)


def validate_acl(owner, aces, *, installed_catalog_cryptsvc=False):
    need(owner in TRUSTED and isinstance(aces, list) and 0 < len(aces) <= 128, "unsafe_acl")
    for kind, flags, mask, sid in aces:
        need(kind in (0, 1), "unsupported_ace")
        # INHERIT_ONLY does not grant access to this object.
        if kind == 0 and not flags & 8 and mask & WRITE:
            need(sid in TRUSTED or (installed_catalog_cryptsvc is True and sid == CRYPTSVC_SID),
                 "untrusted_write_acl")


def _installed_catalog_scope(path, directory, selected_catalog):
    """Only two fixed directories and the ONE native-selected catalog file.

    Not a recursive store exemption. Selection comes from native enumeration of
    the already-held member hash, never the task or the observation dictionary.
    """
    if type(path) is not str or type(directory) is not bool or type(selected_catalog) is not str:
        return False
    try:
        catalog_path(selected_catalog)
    except CustodyError:
        return False
    if str(PureWindowsPath(path)) != path:
        return False
    if directory:
        return path.casefold() in (CATALOG_ROOT.casefold(),
                                   str(PureWindowsPath(selected_catalog).parent).casefold())
    return path.casefold() == selected_catalog.casefold()


def _acl_note(native, **fields):
    """Best-effort bounded metadata only; never replace a primary refusal."""
    try:
        record = getattr(native, "_acl_observation", None)
        if isinstance(record, dict):
            record.update(fields)
    except BaseException as exc:
        try:
            native._acl_diagnostic_error_type = type(exc).__name__
        except BaseException:
            pass


def _acl_sid_observation(value):
    # Return a bounded SID spelling, never an account-name lookup or key/body.
    return value[:256] if type(value) is str else None


def _acl_policy_reason(exc):
    try:
        value = str(exc)
        if value in ("system_executable_unsafe_acl", "system_executable_unsupported_ace",
                     "system_executable_untrusted_write_acl"):
            return value
    except BaseException:
        pass
    return None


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


class TrustCatalog(C.Structure):
    _fields_ = [("size", U32), ("version", U32), ("catalog_path", C.c_wchar_p),
        ("member_tag", C.c_wchar_p), ("member_path", C.c_wchar_p),
        ("member_handle", PTR), ("hash", PTR), ("hash_size", U32),
        ("catalog_context", PTR), ("admin", PTR)]


class CatalogInfo(C.Structure):
    _fields_ = [("size", U32), ("path", C.c_wchar * 260)]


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
        need(C.sizeof(C.c_wchar) == 2 and C.sizeof(TrustFile) == 32
             and C.sizeof(TrustData) == 88 and C.sizeof(TrustCatalog) == 72
             and C.sizeof(CatalogInfo) == 524, "native_abi_mismatch")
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
        status = self.sid_string(pointer, C.byref(text)) if pointer else False
        _acl_note(self, sid_conversion={"called": bool(pointer), "returned_nonzero": bool(status),
            "last_error_supplementary": C.get_last_error() if hasattr(C, "get_last_error") else None})
        need(pointer and status, "sid_unavailable")
        try:
            return C.wstring_at(text)
        finally:
            self.free(text)

    def _cryptsvc_account(self, pointer):
        """One bounded native name check of THIS already-parsed service SID.

        No shell, account mutation, arbitrary SID search, retry or buffer growth.
        NULL uses the local-system translation interface; this is not a promise
        of an OS network sandbox or an inspection of the service executable.
        """
        lookup = _api(self.advapi, "LookupAccountSidW", C.c_int,
            [C.c_wchar_p, PTR, C.c_wchar_p, C.POINTER(U32), C.c_wchar_p, C.POINTER(U32), C.POINTER(U32)])
        name, domain = C.create_unicode_buffer(256), C.create_unicode_buffer(256)
        n, d, use = U32(256), U32(256), U32()
        status = lookup(None, pointer, name, C.byref(n), domain, C.byref(d), C.byref(use))
        bounded = bool(status) and 0 < n.value < 256 and 0 < d.value < 256
        matched = bounded and name.value.casefold() == "cryptsvc" and domain.value.casefold() == "nt service"
        _acl_note(self, cryptsvc_account_binding={"api": "LookupAccountSidW", "system_argument": None,
            "returned_nonzero": bool(status), "last_error_supplementary": C.get_last_error() if hasattr(C, "get_last_error") else None,
            "name_characters": n.value, "domain_characters": d.value, "sid_name_use": use.value,
            "buffers_within_bound": bounded, "expected_name_and_domain_matched": bool(matched),
            "returned_account_strings_exported": False})
        need(matched, "cryptsvc_account_binding_rejected")

    def acl(self, handle, *, installed_catalog_identity=None):
        scoped = installed_catalog_identity is not None
        if scoped:
            bound = getattr(self, "catalog_custody", None)
            selection = getattr(bound, "_selected_catalog", None)
            need(bound is not None and bound.native is self
                 and type(selection) is tuple and len(selection) == 2
                 and selection[1] == bound.executable_record[0]
                 and bound.executable_record[1] == PATH,
                 "catalog_selection_not_bound")
            need(type(installed_catalog_identity) is tuple and len(installed_catalog_identity) == 3,
                 "catalog_object_context_rejected")
            path, directory, before = installed_catalog_identity
            need(_installed_catalog_scope(path, directory, selection[0]), "catalog_object_scope_rejected")
            # Independently resolve the SAME held handle; context/diagnostics
            # cannot substitute another path, type, member or object identity.
            need(self.identity(handle, path, directory) == before, "catalog_object_identity_changed")
        owner, dacl, descriptor = PTR(), PTR(), PTR()
        phase = "GET_SECURITY_INFO"
        _acl_note(self, native_phase=phase, state="READING", policy_checked=False)
        status = self.security(handle, 1, 5, C.byref(owner), None, C.byref(dacl), None,
                               C.byref(descriptor))
        _acl_note(self, get_security_info_return_u32=int(status) & 0xffffffff)
        if status != 0:
            _acl_note(self, state="NATIVE_OR_PARSE_ERROR", failure_reason="system_executable_acl_unavailable")
        need(status == 0, "acl_unavailable")
        try:
            phase = "DACL_HEADER"
            _acl_note(self, native_phase=phase, dacl_present=bool(dacl.value))
            need(dacl.value, "null_dacl")
            header = C.string_at(dacl, 8)
            _, _, size, count, _ = struct.unpack("<BBHHH", header)
            _acl_note(self, acl_size_bytes=size, ace_count=count)
            need(8 <= size <= 65535 and 0 < count <= 128, "unsafe_acl")
            rows, ace_headers = [], []
            cryptsvc_bound = False
            for i in range(count):
                ace = PTR()
                phase = "GET_ACE"
                _acl_note(self, native_phase=phase, current_ace_index=i, current_ace=None, sid_conversion=None)
                status = self.ace(dacl, i, C.byref(ace))
                _acl_note(self, get_ace_returned_nonzero=bool(status),
                    get_ace_last_error_supplementary=C.get_last_error() if hasattr(C, "get_last_error") else None)
                need(status, "ace_unavailable")
                phase = "ACE_HEADER"
                kind, flags, length, mask = struct.unpack("<BBHI", C.string_at(ace, 8))
                item = {"index": i, "kind": kind, "flags": flags, "length_bytes": length,
                    "mask_u32": mask, "matched_write_bits_u32": mask & WRITE,
                    "inherit_only": bool(flags & 8), "sid": None, "sid_truncated": False}
                _acl_note(self, native_phase=phase, current_ace=item)
                need(kind in (0, 1) and length >= 16, "unsupported_ace")
                phase = "ACE_SID"
                _acl_note(self, native_phase=phase)
                parsed_sid = self._sid(ace.value + 8)
                item.update(sid=_acl_sid_observation(parsed_sid),
                    sid_truncated=type(parsed_sid) is str and len(parsed_sid) > 256)
                if scoped and kind == 0 and not flags & 8 and mask & WRITE and parsed_sid == CRYPTSVC_SID:
                    phase = "CRYPTSVC_ACCOUNT_BINDING"
                    _acl_note(self, native_phase=phase)
                    self._cryptsvc_account(ace.value + 8)
                    cryptsvc_bound = True
                rows.append((kind, flags, mask, parsed_sid)); ace_headers.append(item)
            phase = "OWNER_SID"
            _acl_note(self, native_phase=phase, current_ace_index=None, current_ace=None, sid_conversion=None)
            sid = self._sid(owner)
            phase = "POLICY"
            rejected = next((ace_headers[i] for i, (kind, flags, mask, value) in enumerate(rows)
                if kind == 0 and not flags & 8 and mask & WRITE and value not in TRUSTED
                and not (scoped and cryptsvc_bound and value == CRYPTSVC_SID)), None)
            _acl_note(self, native_phase=phase, owner_sid=_acl_sid_observation(sid),
                owner_sid_truncated=type(sid) is str and len(sid) > 256,
                owner_trusted=sid in TRUSTED, policy_checked=True,
                first_rejected_ace=rejected if sid in TRUSTED else None,
                acl_policy="NATIVE_SELECTED_INSTALLED_CATALOG_CRYPTSVC_WRITER_V2" if scoped else "ORIGINAL_FIXED_SYSTEM_WRITERS",
                cryptsvc_writer_bound=scoped and cryptsvc_bound)
            validate_acl(sid, rows, installed_catalog_cryptsvc=scoped and cryptsvc_bound)
            _acl_note(self, state="ACCEPTED", current_ace=None)
            return sid, rows
        except BaseException as exc:
            _acl_note(self, state="POLICY_REJECTED" if phase == "POLICY" else "NATIVE_OR_PARSE_ERROR",
                native_phase=phase, exception_type=type(exc).__name__, failure_reason=_acl_policy_reason(exc))
            raise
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

    def _signature_diagnostic(self, path, choice):
        return {
            "schema": "qf_offline_signature_diagnostic_v2", "fixed_path": path,
            "action_guid": "00aac56b-cd44-11d0-8cc2-00c04fc295ee",
            "policy": {"ui": 2, "revoke": 1, "choice": choice, "flags": 0x3080,
                "network_revocation": False, "catalog_evaluated": choice == 2},
            "abi": {"pointer_bytes": C.sizeof(PTR), "long_bytes": C.sizeof(C.c_int32),
                "wchar_bytes": C.sizeof(C.c_wchar), "trust_file_bytes": C.sizeof(TrustFile),
                "trust_data_bytes": C.sizeof(TrustData), "trust_catalog_bytes": C.sizeof(TrustCatalog),
                "catalog_info_bytes": C.sizeof(CatalogInfo),
                "trust_file_offsets": {n: getattr(TrustFile, n).offset for n, _ in TrustFile._fields_},
                "trust_data_offsets": {n: getattr(TrustData, n).offset for n, _ in TrustData._fields_}},
            "verify": None, "close": None, "state_present_after_verify": None,
            "signer_error_u32": None, "publisher_allowed": None,
            "verify_exception_type": None, "close_exception_type": None}

    def signature(self, handle):
        self.signature_evidence = diagnostic = self._signature_diagnostic(PATH, 1)
        diagnostic["catalog"] = None
        diagnostic["catalog_evaluated"] = False
        diagnostic["validation_basis"] = None
        file = TrustFile(C.sizeof(TrustFile), PATH, handle, None)
        try:
            publisher = self._verify_subject(file, 1, diagnostic)
        except CustodyError as exc:
            # Only absence of an embedded signature admits the OTHER signature
            # representation of the SAME held file. Trust/expiry/revocation,
            # publisher, CLOSE failure, API exceptions or arbitrary codes do not.
            status, close = diagnostic["verify"], diagnostic["close"]
            if not (str(exc) == "system_executable_offline_signature_rejected"
                    and status and status["hex_u32"] == "0x800B0100"
                    and close and close["accepted"]
                    and diagnostic["close_exception_type"] is None
                    and getattr(self, "catalog_custody", None) is not None):
                raise
            diagnostic["catalog_evaluated"] = True
            publisher = self._catalog_signature(handle, diagnostic)
            diagnostic["validation_basis"] = "CACHED_MICROSOFT_CATALOG_MEMBER"
        else:
            diagnostic["validation_basis"] = "CACHED_MICROSOFT_EMBEDDED"
        return publisher

    def _catalog_signature(self, handle, diagnostic):
        bound = self.catalog_custody
        catalog = diagnostic["catalog"] = {
            "schema": "qf_held_local_catalog_member_v1",
            "subsystem": CATALOG_SUBSYSTEM, "hash_algorithm": "SHA256",
            "member_hash_native_read_attempted": False, "member_hash": None,
            "member_hash_after": None, "member_tag": None,
            "installed_store_enumeration_only": True, "candidate_limit": 1,
            "catalog_path": None, "catalog_identity": None, "catalog_acl_sha256": None,
            "catalog_path_observation": None,
            "catalog_raw_sha256": None, "catalog_raw_size_bytes": None,
            "catalog_file_trust": None, "catalog_member_trust": None,
            "api_calls": [], "api_exception": None, "cleanup_errors": [],
            "admin_released": None, "catalog_context_released": None,
            "native_checks_returned_zero": False}
        functions = {
            "acquire": _api(self.trust, "CryptCATAdminAcquireContext2", C.c_int,
                [C.POINTER(PTR), PTR, C.c_wchar_p, PTR, U32]),
            "hash": _api(self.trust, "CryptCATAdminCalcHashFromFileHandle2", C.c_int,
                [PTR, PTR, C.POINTER(U32), PTR, U32]),
            "enumerate": _api(self.trust, "CryptCATAdminEnumCatalogFromHash", PTR,
                [PTR, PTR, U32, U32, C.POINTER(PTR)]),
            "info": _api(self.trust, "CryptCATCatalogInfoFromContext", C.c_int,
                [PTR, C.POINTER(CatalogInfo), U32]),
            "release_catalog": _api(self.trust, "CryptCATAdminReleaseCatalogContext", C.c_int,
                [PTR, PTR, U32]),
            "release_admin": _api(self.trust, "CryptCATAdminReleaseContext", C.c_int,
                [PTR, U32])}
        admin, selected, primary = PTR(), None, None

        def call(stage, *args):
            need(time.monotonic() < bound.deadline, "deadline")
            if hasattr(C, "set_last_error"):
                C.set_last_error(0)
            try:
                value = functions[stage](*args)
            except BaseException as exc:
                catalog["api_exception"] = {"stage": stage, "type": type(exc).__name__}
                raise
            catalog["api_calls"].append({"stage": stage, "nonzero": bool(value),
                "last_error_supplementary": C.get_last_error() if hasattr(C, "get_last_error") else None})
            return value

        def member_hash():
            bound._check_held()
            need(self.seek(handle, 0, None, 0), "seek_failed")
            size = U32()
            catalog["member_hash_native_read_attempted"] = True
            need(call("hash", admin, handle, C.byref(size), None, 0), "catalog_hash_size_failed")
            need(size.value == 32, "catalog_hash_algorithm_or_size")
            buf = (C.c_ubyte * 32)()
            need(self.seek(handle, 0, None, 0), "seek_failed")
            need(call("hash", admin, handle, C.byref(size), buf, 0) and size.value == 32,
                 "catalog_member_hash_failed")
            bound._check_held()
            return buf

        try:
            subsystem = (C.c_ubyte * 16).from_buffer_copy(uuid.UUID(CATALOG_SUBSYSTEM).bytes_le)
            need(call("acquire", C.byref(admin), subsystem, "SHA256", None, 0)
                 and admin.value, "catalog_admin_unavailable")
            first = member_hash()
            catalog["member_hash"] = bytes(first).hex()
            catalog["member_tag"] = bytes(first).hex().upper()
            selected = call("enumerate", admin, first, 32, 0, None)
            need(selected, "catalog_not_found_sha256")
            info = CatalogInfo(); info.size = C.sizeof(info)
            need(call("info", selected, C.byref(info), 0), "catalog_path_unavailable")
            try:
                returned_path=info.path
                catalog['catalog_path_observation']=catalog_path_diagnostic(returned_path)
            except BaseException as exc:
                catalog['catalog_path_observation']={'schema':'qf_catalog_info_path_observation_v2',
                    'state':'NATIVE_PATH_UNOBSERVABLE','exception_type':type(exc).__name__,
                    'diagnostic_only_not_authorization':True}
                raise
            path = catalog_path(returned_path)
            catalog["catalog_path"] = path
            record = bound._hold_catalog(path, member_handle=handle)
            cat_handle, _, _, identity, acl = record
            catalog["catalog_identity"] = identity
            catalog["catalog_acl_sha256"] = hashlib.sha256(json.dumps(
                acl, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            digest, size = self.digest(cat_handle, bound.deadline)
            need(size == identity[3], "catalog_read_size_mismatch")
            catalog["catalog_raw_sha256"], catalog["catalog_raw_size_bytes"] = digest, size
            # Bind the catalog bytes AND the member signature. A trusted catalog
            # signature alone is not evidence that this executable is a member.
            file_diag = catalog["catalog_file_trust"] = self._signature_diagnostic(path, 1)
            catalog_publisher = self._verify_subject(TrustFile(C.sizeof(TrustFile), path,
                cat_handle, None), 1, file_diag)
            member_diag = catalog["catalog_member_trust"] = self._signature_diagnostic(PATH, 2)
            subject = TrustCatalog(C.sizeof(TrustCatalog), 0, path, catalog["member_tag"],
                PATH, handle, C.cast(first, PTR), 32, None, admin)
            publisher = self._verify_subject(subject, 2, member_diag)
            need(publisher == catalog_publisher, "catalog_publisher_mismatch")
            again = member_hash()
            catalog["member_hash_after"] = bytes(again).hex()
            need(bytes(first) == bytes(again), "catalog_member_hash_changed")
            need(self.digest(cat_handle, bound.deadline) == (digest, size), "catalog_bytes_changed")
            bound._check_held()
            bound.catalog_digests.append((cat_handle, digest, size))
            # True means this native call returned all zero statuses; this is
            # never a claim of independent onsite candidate qualification.
            catalog["native_checks_returned_zero"] = True
            return publisher
        except BaseException as exc:
            primary = exc
            raise
        finally:
            first_cleanup = None
            for stage, args, field, acquired in (
                ("release_catalog", (admin, selected, 0), "catalog_context_released", selected),
                ("release_admin", (admin, 0), "admin_released", admin.value)):
                if not acquired:
                    continue
                try:
                    # Resource CLOSE is required even after deadline or cancellation.
                    ok = bool(functions[stage](*args))
                    catalog[field] = ok
                    need(ok, "catalog_cleanup_failed")
                except BaseException as exc:
                    catalog[field] = False
                    catalog["cleanup_errors"].append({"stage": stage, "type": type(exc).__name__})
                    if first_cleanup is None:
                        first_cleanup = exc
            if first_cleanup is not None:
                catalog["native_checks_returned_zero"] = False
                if primary is None:
                    raise first_cleanup

    def _verify_subject(self, subject, choice, diagnostic):
        """Same offline trust/publisher/cleanup policy for FILE and CATALOG."""
        verify = _api(self.trust, "WinVerifyTrust", C.c_int32, [PTR, PTR, C.POINTER(TrustData)])
        provider = _api(self.trust, "WTHelperProvDataFromStateData", PTR, [PTR])
        signer = _api(self.trust, "WTHelperGetProvSignerFromChain", C.POINTER(ProviderSigner), [PTR, U32, C.c_int, U32])
        name = _api(self.crypt, "CertGetNameStringW", U32, [PTR, U32, U32, PTR, C.c_wchar_p, U32])
        action = (C.c_ubyte * 16).from_buffer_copy(uuid.UUID("00aac56b-cd44-11d0-8cc2-00c04fc295ee").bytes_le)
        data = TrustData()
        data.size, data.ui, data.revoke, data.choice = C.sizeof(data), 2, 1, choice
        data.file, data.action, data.flags = C.cast(C.pointer(subject), PTR), 1, 0x1000 | 0x2000 | 0x80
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
        self.cleanup_errors, self.catalog_digests = [], []
        self._selected_catalog = None
        self.evidence = {"identity_basis": "HELD_NATIVE_HANDLE_READ_SHARE_ONLY",
            "fixed_path_only": True, "fixed_path": PATH, "sha256": None,
            "content_read": False, "content_read_attempted": False,
            "signature": "NOT_VERIFIED", "signature_diagnostic": None,
            "held_file_identity": None, "acl_sha256": None,
            "handles_closed": None, "cleanup_errors": self.cleanup_errors,
            "content_read_basis": "NOT_ATTEMPTED", "raw_content_exported": False,
            "acl_observation": None, "acl_failure": None, "acl_observation_count": 0,
            "acl_diagnostic_errors": []}

    def _read_acl(self, handle, path, directory, identity, stage):
        """Context for the SAME held handle; no new open/read/authorization."""
        record = {"schema": "qf_fixed_held_acl_observation_v1", "diagnostic_only_not_authorization": True,
            "held_handle_observed": True, "object_path": path, "directory": directory,
            "stage": stage, "identity_basis": "LAST_HELD_RECORD" if stage == "HELD_RECHECK" else "IDENTITY_READ_BEFORE_ACL",
            "identity": identity, "state": "READING", "owner_sid": None, "first_rejected_ace": None}
        p = PureWindowsPath(path)
        executable = set(PureWindowsPath(PATH).parents)
        catalog_parent = PureWindowsPath(CATALOG_ROOT) / ("{" + CATALOG_SUBSYSTEM + "}")
        catalog = set(catalog_parent.parents) | {catalog_parent}
        record["object_role"] = ("FIXED_EXECUTABLE" if p == PureWindowsPath(PATH) else
            "CATALOG_FILE" if not directory else
            "SHARED_ANCESTOR" if p in executable and p in catalog else
            "CATALOG_ANCESTOR" if p in catalog else "EXECUTABLE_ANCESTOR")
        try:
            self.evidence["acl_observation"] = record
            self.evidence["acl_observation_count"] += 1
            self.native._acl_observation = record
        except BaseException as exc:
            self._acl_diagnostic_error(exc)
        try:
            selection = self._selected_catalog
            if selection is not None and _installed_catalog_scope(path, directory, selection[0]):
                return self.native.acl(handle, installed_catalog_identity=(path, directory, identity))
            return self.native.acl(handle)
        except BaseException as exc:
            try:
                if record["state"] == "READING":
                    record.update(state="UNOBSERVED_NATIVE_OR_ADAPTER_EXCEPTION", exception_type=type(exc).__name__)
                if self.evidence["acl_failure"] is None: self.evidence["acl_failure"] = record
            except BaseException as diagnostic_exc:
                self._acl_diagnostic_error(diagnostic_exc)
            raise
        finally:
            try:
                self.native._acl_observation = None
                error = getattr(self.native, "_acl_diagnostic_error_type", None)
                if error is not None:
                    if len(self.evidence["acl_diagnostic_errors"]) < 8: self.evidence["acl_diagnostic_errors"].append(error)
                    self.native._acl_diagnostic_error_type = None
            except BaseException as exc:
                self._acl_diagnostic_error(exc)

    def _acl_diagnostic_error(self, exc):
        try:
            if len(self.evidence["acl_diagnostic_errors"]) < 8:
                self.evidence["acl_diagnostic_errors"].append(type(exc).__name__)
        except BaseException:
            pass

    def _check_held(self):
        need(time.monotonic() < self.deadline, "deadline")
        for handle, path, directory, before, acl in self.records:
            current_acl = None if acl is None else self._read_acl(handle, path, directory, before, "HELD_RECHECK")
            need(self.native.identity(handle, path, directory) == before and current_acl == acl,
                 "identity_or_acl_changed")

    def _hold_catalog(self, path, *, member_handle):
        catalog_path(path)
        need(self.native.catalog_custody is self and self.executable_record[1] == PATH
             and member_handle == self.executable_record[0], "catalog_selection_not_bound")
        # Reserve selection BEFORE fallible opens/ACLs. Even an early failure
        # cannot admit a second candidate or silently reset/retry this context.
        need(self._selected_catalog is None and not self.catalog_digests, "catalog_candidate_limit")
        self._selected_catalog = (path, member_handle)
        paths = list(reversed(PureWindowsPath(path).parents)) + [PureWindowsPath(path)]
        for p in paths:
            value, directory = str(p), str(p) != path
            existing = next((r for r in self.records if r[1].casefold() == value.casefold()), None)
            if existing:
                need(existing[2] == directory, "catalog_type_changed")
                continue
            handle = self.native.acquire(value, directory)
            self.stack.callback(self._close_handle, handle)
            identity = self.native.identity(handle, value, directory)
            need(directory or identity[3] <= 16 * 1024 * 1024, "catalog_size_bound")
            acl = None if p == PureWindowsPath(PureWindowsPath(path).anchor) else self._read_acl(handle, value, directory, identity, "CATALOG_FIRST_READ")
            self.records.append((handle, value, directory, identity, acl))
        self._check_held()
        return next(r for r in self.records if r[1].casefold() == path.casefold())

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
                acl = None if p == PureWindowsPath(PureWindowsPath(PATH).anchor) else self._read_acl(handle, path, directory, identity, "EXECUTABLE_FIRST_READ")
                self.records.append((handle, path, directory, identity, acl))
            handle = self.records[-1][0]
            self.evidence["held_file_identity"] = self.records[-1][3]
            self.evidence["acl_sha256"] = hashlib.sha256(json.dumps(
                self.records[-1][4], separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            self.executable_record = self.records[-1]
            self.native.catalog_custody = self
            publisher = self.native.signature(handle)
            self.evidence["content_read_attempted"] = True
            self.sha256, size = self.native.digest(handle, self.deadline)
            self.evidence["content_read"] = True
            self.evidence["content_read_basis"] = "RAW_SHA256_AFTER_VERIFIED_SIGNATURE"
            need(size == self.executable_record[3][3], "read_size_mismatch")
            self.check()
            self.evidence.update({"identity_basis": "HELD_NATIVE_HANDLE_READ_SHARE_ONLY",
                "sha256": self.sha256, "bytes": size, "link_count": self.executable_record[3][4],
                "content_read": True,
                "publisher": publisher, "signature": "CACHED_AUTHENTICODE_VALID",
                "revocation_freshness": "LOCAL_CACHE_ONLY_NOT_ONLINE_FRESHNESS",
                "acl_policy": "TRUSTED_SYSTEM_WRITERS_WITH_NATIVE_SELECTED_CATALOG_CRYPTSVC_V2"
                    if self._selected_catalog is not None else "TRUSTED_SYSTEM_WRITERS_ONLY",
                "fixed_path_only": True,
                "handles_closed": None, "cleanup_errors": self.cleanup_errors})
            self.evidence["signature_diagnostic"] = getattr(self.native, "signature_evidence", None)
            self.evidence["validation_basis"] = (self.evidence["signature_diagnostic"] or {}).get("validation_basis")
            catalog = (self.evidence["signature_diagnostic"] or {}).get("catalog") or {}
            self.evidence["native_member_hash_read_attempted"] = catalog.get("member_hash_native_read_attempted", False)
            return self
        except BaseException as exc:
            self.evidence["signature_diagnostic"] = getattr(getattr(self, "native", None), "signature_evidence", None)
            catalog = (self.evidence["signature_diagnostic"] or {}).get("catalog") or {}
            self.evidence["native_member_hash_read_attempted"] = catalog.get("member_hash_native_read_attempted", False)
            if self.evidence["native_member_hash_read_attempted"]:
                self.evidence["content_read_attempted"] = True
                self.evidence["content_read"] = self.evidence["content_read"] or catalog.get("member_hash") is not None
                self.evidence["content_read_basis"] = "NATIVE_CATALOG_MEMBER_HASH_ONLY"
            self.stack.close()
            self.evidence["handles_closed"] = not self.cleanup_errors
            exc.system_executable_diagnostics = self.evidence
            raise

    def check(self):
        self._check_held()
        digest, size = self.native.digest(self.executable_record[0], self.deadline)
        need(digest == self.sha256 and size == self.executable_record[3][3], "bytes_changed")
        for handle, digest, size in self.catalog_digests:
            need(self.native.digest(handle, self.deadline) == (digest, size), "catalog_bytes_changed")
        self._check_held()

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
