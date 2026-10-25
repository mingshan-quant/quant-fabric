"""Fixed-audience engineering handoff CLI; never executes or imports Source."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import sys
import tempfile
import zipfile
import zlib
from producer.contract_v1 import ContractError, canonical, sha256, sign, strict_json, utc
from producer import engineering_inventory_v1 as inv
from producer.pairing_client_v1 import build_read_envelope, encode_read_header

PRODUCER = "local-01-qfthin"
PUBLIC_KEY = "75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26"
HOST, PORT = "47.239.19.85", 18080
CA_SHA256 = "a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11"
SOURCE_PATH, SOURCE_DOMAIN = "/api/research/source", "qf.engineering.source.v1"
STATUS_PATH, INDEX_PATH = "/api/research/status", "/api/research/artifacts"
POLICY_NAME = "source_file_policy.json"
LIMIT, SOURCE_LIMIT, KEY_LIMIT = 50_000, 2_000_000, 8192
STATUS_LOGICAL_LIMIT, STATUS_GZIP_RATIO = 256 * 1024, 64
REPARSE = 0x400
HASH = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
POLICY_KEYS = frozenset(("schema_version", "policy_state", "producer_id", "source_commit",
    "inventory_sha256", "generated_at", "expires_at", "files", "entrypoints"))
SPEC_KEYS = frozenset(("source_version", "files", "entrypoints", "runtime_dependencies"))
SENSITIVE = re.compile(r"""(?im)["']?(?:private_key(?:_hex)?|api_key|api_secret|(?:[a-z0-9]+_)*token|secret|password|account(?:_id|_name)?)["']?\s*[:=]\s*["']([^"'\r\n]*)["']""")

SAFE_ERRORS = frozenset(('ascii_object_keys_required',
 'client_absolute_path_required',
 'client_archive_limit',
 'client_arguments',
 'client_artifact_file_hash',
 'client_artifact_index',
 'client_artifact_index_hash',
 'client_artifact_metadata',
 'client_artifact_pin',
 'client_ca_format',
 'client_ca_hash',
 'client_duplicate_path',
 'client_engineering_status',
 'client_file_boundary',
 'client_file_changed',
 'client_file_limit',
 'client_http_rejected',
 'client_inventory_policy_hash',
 'client_inventory_source_limit',
 'client_inventory_spec',
 'client_key_algorithm',
 'client_key_format',
 'client_key_identity',
 'client_manifest_limit',
 'client_output_exists_changed',
 'client_output_name_or_limit',
 'client_path_alias',
 'client_policy_authenticated_bytes',
 'client_policy_entrypoints',
 'client_policy_expired',
 'client_policy_file_set',
 'client_policy_files',
 'client_policy_hash',
 'client_policy_inventory',
 'client_policy_role',
 'client_policy_schema',
 'client_policy_waiting_inventory',
 'client_policy_window',
 'client_public_compatibility_unknown',
 'client_public_encoding',
 'client_public_http_rejected',
 'client_public_quote_binding',
 'client_public_request_scope',
 'client_public_response_limit',
 'client_public_rules',
 'client_public_symbol_duplicate',
 'client_public_symbols_missing',
 'client_public_transport_unknown',
 'client_quote_source_time',
 'client_quote_source_time_skew',
 'client_receipt_binding',
 'client_receipt_fields',
 'client_relative_path',
 'client_reparse_or_symlink',
 'client_request_limit',
 'client_request_scope',
 'client_response_duplicate_key',
 'client_response_encoding',
 'client_response_json',
 'client_response_limit',
 'client_status_gzip_invalid',
 'client_status_gzip_limit',
 'client_resume_file_hash',
 'client_resume_manifest',
 'client_resume_zip',
 'client_root_directory',
 'client_sensitive_content',
 'client_source_changed_since_inventory',
 'client_source_opaque',
 'client_source_utf8',
 'client_status_invalid',
 'client_transport_unknown',
 'client_windows_file_info',
 'client_windows_file_open',
 'duplicate_key',
 'float_or_constant_forbidden',
 'illegal_unicode',
 'invalid_json',
 'invalid_utc',
 'inventory_dependency_binding',
 'inventory_dependency_limit',
 'inventory_document_schema',
 'inventory_duplicate_path',
 'inventory_entrypoint_binding',
 'inventory_entrypoint_limit',
 'inventory_entrypoint_schema',
 'inventory_file_limit',
 'inventory_file_metadata',
 'inventory_file_schema',
 'inventory_forbidden_path',
 'inventory_nonce',
 'inventory_path',
 'inventory_producer',
 'inventory_runtime_dependency',
 'inventory_runtime_limit',
 'inventory_signature_format',
 'inventory_source_byte_limit',
 'inventory_version',
 'json_bytes_or_limit',
 'json_depth',
 'manifest_class_or_test',
 'manifest_expired_or_future',
 'manifest_file_entry',
 'manifest_file_hash',
 'manifest_file_set',
 'manifest_file_size',
 'manifest_identity',
 'manifest_object_required',
 'manifest_schema',
 'market_decimal_invalid',
 'market_decimal_positive_required',
 'market_decimal_string_required',
 'market_filter_duplicate',
 'market_filters_required',
 'market_identity_or_type',
 'market_minimum_exceeds_cap',
 'market_object_required',
 'market_quantity_invalid',
 'market_quote_or_cap',
 'market_quote_stale_or_future',
 'market_reserve_format',
 'market_reserve_range',
 'market_rule_or_decimal_invalid',
 'market_rules_stale_or_future',
 'market_step_lattice_unsupported',
 'pairing_challenge_schema',
 'pairing_handoff_bytes',
 'pairing_handoff_owner_hash_mismatch',
 'pairing_nonce',
 'pairing_object_required',
 'pairing_phase',
 'pairing_producer_identity',
 'pairing_public_key_format',
 'pairing_sample_producer',
 'public_key_format',
 'read_auth_nonce',
 'read_auth_producer_scope',
 'read_auth_request_binding',
 'read_auth_schema',
 'signature_format',
 'signature_invalid',
 'signed_object_required',
 'summary_body_fields',
 'summary_body_hash',
 'summary_counter',
 'summary_counts_or_text',
 'summary_date',
 'summary_identity',
 'summary_object_required',
 'summary_schema',
 'summary_time_window',
 'unsafe_integer',
 'unsupported_json_value',
 'utc_z_required'))

def need(ok, reason):
    if not ok: raise ContractError(reason)

def now(): return datetime.now(timezone.utc)
def stamp(value=None): return (value or now()).isoformat(timespec="seconds").replace("+00:00", "Z")
def _info(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns,
            st.st_nlink, st.st_mode, getattr(st, "st_file_attributes", 0))
def _no_reparse(st):
    need(not stat.S_ISLNK(st.st_mode) and not getattr(st, "st_file_attributes", 0) & REPARSE,
         "client_reparse_or_symlink")
def _absolute(path):
    p = Path(path)
    need(p.is_absolute(), "client_absolute_path_required")
    need(p.resolve(strict=True) == p, "client_path_alias")
    current = Path(p.anchor)
    for part in p.parts[1:]:
        current = current / part; _no_reparse(current.lstat())
    return p

def _read_posix(root, parts, maximum):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    directory = os.open(root, flags | os.O_DIRECTORY); handles = [directory]
    try:
        for part in parts[:-1]:
            directory = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory); handles.append(directory)
        fd = os.open(parts[-1], flags, dir_fd=directory); handles.append(fd)
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= maximum,
             "client_file_boundary")
        raw = bytearray()
        while len(raw) <= maximum:
            chunk = os.read(fd, min(65536, maximum + 1 - len(raw)))
            if not chunk: break
            raw.extend(chunk)
        after = os.fstat(fd); linked = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
        need(_info(before) == _info(after) == _info(linked) and len(raw) == before.st_size, "client_file_changed")
        return bytes(raw)
    finally:
        for fd in reversed(handles): os.close(fd)

def _read_windows(root, parts, maximum):
    # Keep every ancestor open without FILE_SHARE_WRITE/DELETE. The final file
    # handle owns a stable read; OPEN_REPARSE_POINT never follows a link.
    import ctypes
    from ctypes import wintypes
    import msvcrt
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    api.CreateFileW.restype = wintypes.HANDLE
    api.GetFileInformationByHandle.argtypes = (wintypes.HANDLE, wintypes.LPVOID)
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    class Info(ctypes.Structure):
        _fields_ = [("attrs", wintypes.DWORD), ("creation", wintypes.FILETIME),
            ("access", wintypes.FILETIME), ("write", wintypes.FILETIME),
            ("volume", wintypes.DWORD), ("size_hi", wintypes.DWORD), ("size_lo", wintypes.DWORD),
            ("links", wintypes.DWORD), ("index_hi", wintypes.DWORD), ("index_lo", wintypes.DWORD)]
    handles = []
    def opened(path, directory):
        handle = api.CreateFileW(str(path), 0x80 if directory else 0x80000000,
            1, None, 3, 0x00200000 | (0x02000000 if directory else 0), None)
        need(handle != wintypes.HANDLE(-1).value, "client_windows_file_open")
        handles.append(handle); info = Info()
        need(api.GetFileInformationByHandle(handle, ctypes.byref(info)), "client_windows_file_info")
        need(not info.attrs & REPARSE and bool(info.attrs & 0x10) == directory, "client_reparse_or_symlink")
        if not directory:
            need(info.links == 1 and (info.size_hi << 32 | info.size_lo) <= maximum, "client_file_boundary")
        return handle
    try:
        current = Path(root.anchor); opened(current, True)
        for part in root.parts[1:]:
            current = current / part; opened(current, True)
        for part in parts[:-1]:
            current = current / part; opened(current, True)
        handle = opened(current / parts[-1], False)
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY); handles.pop()
        try:
            before = os.fstat(fd); raw = bytearray()
            while len(raw) <= maximum:
                chunk = os.read(fd, min(65536, maximum + 1 - len(raw)))
                if not chunk: break
                raw.extend(chunk)
            need(_info(before) == _info(os.fstat(fd)) and len(raw) == before.st_size, "client_file_changed")
            return bytes(raw)
        finally: os.close(fd)
    finally:
        for handle in reversed(handles): api.CloseHandle(handle)

def stable_read(root, relative, maximum):
    root = _absolute(root); need(stat.S_ISDIR(root.lstat().st_mode), "client_root_directory")
    need(type(relative) is str and relative and "\\" not in relative and ":" not in relative
         and not relative.startswith("/") and all(p not in ("", ".", "..") for p in relative.split("/")),
         "client_relative_path")
    before = []; current = root
    for part in relative.split("/"):
        current = current / part; st = current.lstat(); _no_reparse(st); before.append((current, _info(st)))
    raw = (_read_windows if os.name == "nt" else _read_posix)(root, relative.split("/"), maximum)
    for path, original in before:
        st = path.lstat(); _no_reparse(st); need(_info(st) == original, "client_file_changed")
    need(len(raw) <= maximum, "client_file_limit")
    return raw

def local_read(path, maximum):
    p = _absolute(path); return stable_read(p.parent, p.name, maximum)

def text_only(raw):
    try: text = raw.decode("utf-8", "strict")
    except UnicodeError: raise ContractError("client_source_utf8") from None
    need(not text.startswith("\ufeff") and not any(ord(c) < 32 and c not in "\r\n\t" for c in text),
         "client_source_opaque")
    need(not re.search(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----", text), "client_sensitive_content")
    for match in SENSITIVE.finditer(text):
        value = match[1]
        need(not value or value in ("REDACTED", "CHANGEME", "SYNTHETIC")
             or value.startswith((chr(36)+"{", "<", "ENV:")), "client_sensitive_content")
    need(not re.search(r"https?://[^\s/@:]+:[^\s/@]+@", text), "client_sensitive_content")
    return text

def read_key(path, form, expected_public=PUBLIC_KEY):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    raw = local_read(path, KEY_LIMIT)
    try:
        if form == "raw32":
            need(len(raw) == 32, "client_key_format"); key = Ed25519PrivateKey.from_private_bytes(raw)
        elif form == "hex":
            value = raw.decode("ascii").strip(); need(bool(HASH.fullmatch(value)), "client_key_format")
            key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(value))
        elif form == "pem":
            key = serialization.load_pem_private_key(raw, password=None)
            need(isinstance(key, Ed25519PrivateKey), "client_key_algorithm")
        else: raise ContractError("client_key_format")
    except (UnicodeError, ValueError, TypeError):
        raise ContractError("client_key_format") from None
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    need(public == expected_public, "client_key_identity")
    return key

def build_inventory(root, spec_raw):
    spec = strict_json(spec_raw)
    need(type(spec) is dict and set(spec) == SPEC_KEYS and type(spec["files"]) is list
         and 0 < len(spec["files"]) <= inv.MAX_FILES, "client_inventory_spec")
    files = []; folded = set(); total = 0
    import unicodedata
    for row in spec["files"]:
        need(type(row) is dict and set(row) == {"path", "role", "version"}, "client_inventory_spec")
        name = inv.path_name(row["path"]); norm = unicodedata.normalize("NFC", name).casefold()
        need(norm not in folded, "client_duplicate_path"); folded.add(norm)
        body = stable_read(root, name, inv.MAX_FILE); text_only(body)
        total += len(body); need(total <= inv.MAX_SOURCE_BYTES, "client_inventory_source_limit")
        files.append({**row, "bytes": len(body), "sha256": sha256(body)})
    return inv.inventory_document(source_version=spec["source_version"], files=files,
        entrypoints=spec["entrypoints"], runtime_dependencies=spec["runtime_dependencies"])

def validate_policy(raw, *, expected_sha256, source_commit, current=None):
    need(type(expected_sha256) is str and HASH.fullmatch(expected_sha256)
         and sha256(raw) == expected_sha256, "client_policy_hash")
    value = strict_json(raw)
    need(type(value) is dict and set(value) == POLICY_KEYS and type(value["schema_version"]) is int
         and value["schema_version"] == 1 and value["producer_id"] == PRODUCER
         and value["source_commit"] == source_commit and type(source_commit) is str
         and COMMIT.fullmatch(source_commit), "client_policy_schema")
    current = current or now()
    start, end = utc(value["generated_at"]), utc(value["expires_at"])
    need(0 < (end-start).total_seconds() <= 7 * 86400, "client_policy_window")
    need(start <= current < end, "client_policy_expired")
    need(value["policy_state"] == "FROZEN_BY_MAIN", "client_policy_waiting_inventory")
    files = value["files"]; entries = value["entrypoints"]
    need(type(files) is dict and 0 < len(files) <= inv.MAX_FILES and type(entries) is list
         and 0 < len(entries) <= 16 and all(type(p) is str and p in files and files[p] in ("code", "startup", "test") for p in entries)
         and len(set(entries)) == len(entries), "client_policy_files")
    need(type(value["inventory_sha256"]) is str and HASH.fullmatch(value["inventory_sha256"]),
         "client_policy_inventory")
    for name, role in files.items():
        inv.path_name(name); need(role in inv.ROLES, "client_policy_role")
    return value

def build_source(root, inventory_raw, policy):
    inventory = inv.validate_document(inventory_raw)
    need(sha256(inventory_raw) == policy["inventory_sha256"], "client_inventory_policy_hash")
    expected = {row["path"]: row for row in inventory["files"]}
    need(set(expected) == set(policy["files"])
         and {r["path"]: r["role"] for r in inventory["files"]} == policy["files"], "client_policy_file_set")
    need([x["path"] for x in inventory["entrypoints"]] == policy["entrypoints"], "client_policy_entrypoints")
    bodies = {}; rows = []
    for name in sorted(expected):
        body = stable_read(root, name, inv.MAX_FILE); text_only(body); row = expected[name]
        need(len(body) == row["bytes"] and sha256(body) == row["sha256"], "client_source_changed_since_inventory")
        bodies[name] = body; rows.append({k: row[k] for k in ("path", "role", "bytes", "sha256")})
    manifest = canonical({"schema_version": 1, "source_kind": "producer_core",
        "base_source_set_sha256": policy["inventory_sha256"], "entrypoints": policy["entrypoints"], "files": rows})
    need(len(manifest) <= LIMIT, "client_manifest_limit"); output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name, body in [("SOURCE_MANIFEST.json", manifest), *bodies.items()]:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = (stat.S_IFREG | 0o644) << 16; info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, body)
    raw = output.getvalue(); need(len(raw) <= SOURCE_LIMIT, "client_archive_limit")
    return raw, manifest

def resume_source(archive_raw, inventory_raw, policy):
    inventory = inv.validate_document(inventory_raw)
    need(sha256(inventory_raw) == policy["inventory_sha256"], "client_inventory_policy_hash")
    files = {row["path"]: row for row in inventory["files"]}
    need(set(files) == set(policy["files"]) and {k: v["role"] for k, v in files.items()} == policy["files"]
         and [x["path"] for x in inventory["entrypoints"]] == policy["entrypoints"], "client_policy_file_set")
    expected = canonical({"schema_version": 1, "source_kind": "producer_core",
        "base_source_set_sha256": policy["inventory_sha256"], "entrypoints": policy["entrypoints"],
        "files": [{k: files[name][k] for k in ("path", "role", "bytes", "sha256")} for name in sorted(files)]})
    need(0 < len(archive_raw) <= SOURCE_LIMIT and archive_raw.startswith(b"PK\x03\x04")
         and archive_raw[-22:-18] == b"PK\x05\x06" and archive_raw[-2:] == b"\0\0", "client_resume_zip")
    try:
        with zipfile.ZipFile(io.BytesIO(archive_raw)) as archive:
            infos = archive.infolist()
            need(len(infos) == len(files) + 1 and not archive.comment, "client_resume_zip")
            seen = set()
            for item in infos:
                name = item.filename
                need(item.orig_filename == name and name not in seen and name in set(files) | {"SOURCE_MANIFEST.json"}
                     and not item.is_dir() and not item.flag_bits & 1 and not item.extra and not item.comment
                     and item.compress_type == zipfile.ZIP_STORED and item.compress_size == item.file_size
                     and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                     and item.file_size <= (LIMIT if name == "SOURCE_MANIFEST.json" else inv.MAX_FILE), "client_resume_zip")
                seen.add(name)
            need(archive.read("SOURCE_MANIFEST.json") == expected, "client_resume_manifest")
            for name, row in files.items():
                body = archive.read(name); text_only(body)
                need(len(body) == row["bytes"] and sha256(body) == row["sha256"], "client_resume_file_hash")
    except (zipfile.BadZipFile, KeyError, EOFError, RuntimeError, NotImplementedError):
        raise ContractError("client_resume_zip") from None
    return archive_raw, expected


def source_request(raw, manifest, signer, *, generated_at=None, nonce=None):
    envelope = sign({"schema_version": 1, "domain": SOURCE_DOMAIN, "method": "POST", "path": SOURCE_PATH,
        "producer_id": PRODUCER, "generated_at": generated_at or stamp(), "nonce": nonce or secrets.token_hex(16),
        "archive_sha256": sha256(raw), "archive_bytes": len(raw), "manifest_sha256": sha256(manifest)}, signer)
    return {"method": "POST", "path": SOURCE_PATH,
        "headers": {"content-type": "application/zip", inv.HEADER: canonical(envelope).decode("ascii")}, "body": raw}

def response_json(raw):
    def pairs(rows):
        value = {}
        for key, item in rows:
            need(key not in value, "client_response_duplicate_key"); value[key] = item
        return value
    def invalid(_): raise ContractError("client_response_json")
    try: return json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=pairs, parse_constant=invalid)
    except (UnicodeError, ValueError, RecursionError):
        raise ContractError("client_response_json") from None

def _decode_status_gzip(wire):
    """Same bounded stdlib decoder as the adopted resident status reader.

    Kept in this fixed eight-file client closure: runtime helpers are not an
    installation dependency. Artifacts and POST responses never use this path.
    """
    limit = min(STATUS_LOGICAL_LIMIT, len(wire) * STATUS_GZIP_RATIO)
    decoded = bytearray(); stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        for start in range(0, len(wire), 4096):
            chunk = wire[start:start + 4096]
            while chunk:
                decoded.extend(stream.decompress(chunk, limit - len(decoded) + 1))
                need(len(decoded) <= limit, "client_status_gzip_limit")
                need(not stream.unused_data, "client_status_gzip_invalid")
                chunk = stream.unconsumed_tail
        need(stream.eof, "client_status_gzip_invalid")
    except zlib.error:
        raise ContractError("client_status_gzip_invalid") from None
    raw = bytes(decoded)
    value = response_json(raw)
    try:
        expected = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    except (UnicodeError, ValueError):
        raise ContractError("client_response_json") from None
    need(raw == expected, "client_status_gzip_invalid")
    return raw

class FixedHTTPS:
    def __init__(self, ca_file, signer):
        raw = local_read(ca_file, LIMIT); need(sha256(raw) == CA_SHA256, "client_ca_hash")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED; context.minimum_version = ssl.TLSVersion.TLSv1_2
        try: context.load_verify_locations(cadata=raw.decode("ascii"))
        except (UnicodeError, ssl.SSLError): raise ContractError("client_ca_format") from None
        self.context, self.signer = context, signer

    def request(self, method, path, headers=None, body=b""):
        allowed = (method == "POST" and path in (inv.PATH, SOURCE_PATH)) or (method == "GET" and (path in (STATUS_PATH, INDEX_PATH) or bool(
            re.fullmatch(r"/api/research/artifacts/[0-9a-f]{40}/[A-Za-z0-9_.-]{1,100}", path))))
        need(allowed and method in ("GET", "POST") and ((method == "GET" and not body)
             or (method == "POST" and path in (inv.PATH, SOURCE_PATH))), "client_request_scope")
        need(len(body) <= (SOURCE_LIMIT if path == SOURCE_PATH else LIMIT), "client_request_limit")
        status_get = method == "GET" and path == STATUS_PATH
        headers = dict(headers or {})
        if status_get:
            headers = {k:v for k,v in headers.items() if k.lower() != "accept-encoding"}
            headers["Accept-Encoding"] = "gzip"
        connection = http.client.HTTPSConnection(HOST, PORT, timeout=30, context=self.context)
        try:
            connection.request(method, path, body=body or None, headers=headers)
            response = connection.getresponse()
            need(200 <= response.status < 300, "client_http_rejected")
            encodings = [v.strip().lower() for k,v in response.getheaders()
                         if k.lower() == "content-encoding"]
            need(len(encodings) <= 1, "client_response_encoding")
            encoding = encodings[0] if encodings else "identity"
            need(encoding == "identity" or status_get and encoding == "gzip", "client_response_encoding")
            raw = response.read(LIMIT + 1); need(len(raw) <= LIMIT, "client_response_limit")
            return _decode_status_gzip(raw) if encoding == "gzip" else raw
        except (OSError, http.client.HTTPException):
            raise ContractError("client_transport_unknown") from None
        finally: connection.close()

    def read(self, path):
        value = build_read_envelope(producer_id=PRODUCER, path=path,
            generated_at=stamp(), nonce=secrets.token_hex(16), private_key=self.signer)
        return self.request("GET", path, {"x-qf-read-envelope": encode_read_header(value)})

def validate_receipt(value, kind, digest, manifest_sha256=None):
    field = "inventory_sha256" if kind == "inventory" else "archive_sha256"
    prefix = "inventory-" if kind == "inventory" else "source-"
    need(type(value) is dict and value.get("status") == "RECEIVED_FOR_REVIEW"
         and value.get(field) == digest
         and value.get("receipt_id") == prefix + sha256((PRODUCER + ":" + digest).encode()), "client_receipt_binding")
    if kind == "source":
        need(type(value.get("manifest_sha256")) is str and HASH.fullmatch(value["manifest_sha256"])
             and (manifest_sha256 is None or value["manifest_sha256"] == manifest_sha256), "client_receipt_binding")
    keys = {"receipt_id", field, "status"} | ({"manifest_sha256"} if kind == "source" else set())
    need(set(value) <= keys | {"duplicate"} and ("duplicate" not in value or type(value["duplicate"]) is bool), "client_receipt_fields")
    return {k: value[k] for k in keys}

def remote_receipt(status_raw, kind, digest):
    status = response_json(status_raw)
    engineering = status.get("engineering_receipts") if type(status) is dict else None
    if type(engineering) is not dict or engineering.get("state") != "AVAILABLE": return "UNKNOWN", None
    rows = engineering.get("inventories" if kind == "inventory" else "sources")
    need(type(rows) is list and len(rows) <= 8, "client_engineering_status")
    field = "inventory_sha256" if kind == "inventory" else "archive_sha256"
    for row in rows:
        if type(row) is dict and row.get(field) == digest:
            return "CHECKED", validate_receipt(row, kind, digest)
    return "CHECKED", None

def submit(transport, request, kind, manifest_sha256=None):
    digest = sha256(request["body"]); state = "UNKNOWN"
    try:
        observed = transport.read(STATUS_PATH)
    except ContractError as error:
        need(str(error) in ("client_transport_unknown", "client_http_rejected"), "client_status_invalid")
        found = None
    else:
        state, found = remote_receipt(observed, kind, digest)
    if found:
        validate_receipt(found, kind, digest, manifest_sha256)
        return {"remote_state": state, "receipt": found, "posted": False}
    raw = transport.request(request["method"], request["path"], request["headers"], request["body"])
    receipt = validate_receipt(response_json(raw), kind, digest, manifest_sha256)
    return {"remote_state": state, "receipt": receipt, "posted": True}

def fetch_artifact(transport, *, source_commit, index_sha256, name):
    need(type(source_commit) is str and COMMIT.fullmatch(source_commit)
         and type(index_sha256) is str and HASH.fullmatch(index_sha256)
         and type(name) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name), "client_artifact_pin")
    raw_index = transport.read(INDEX_PATH); need(sha256(raw_index) == index_sha256, "client_artifact_index_hash")
    index = response_json(raw_index)
    need(type(index) is dict and index.get("schema_version") == 1 and index.get("source_commit") == source_commit
         and type(index.get("files")) is dict and name in index["files"], "client_artifact_index")
    row = index["files"][name]; path = "/api/research/artifacts/" + source_commit + "/" + name
    need(type(row) is dict and set(row) == {"url", "bytes", "sha256"} and row.get("url") == path and type(row.get("bytes")) is int
         and 0 <= row["bytes"] <= LIMIT and type(row.get("sha256")) is str and HASH.fullmatch(row["sha256"]),
         "client_artifact_metadata")
    body = transport.read(path)
    need(len(body) == row["bytes"] and sha256(body) == row["sha256"], "client_artifact_file_hash")
    return body, {"source_commit": source_commit, "index_sha256": index_sha256, "path": path, **row}

def save(directory, name, raw):
    need(re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", name) and len(raw) <= SOURCE_LIMIT, "client_output_name_or_limit")
    directory = Path(directory); need(directory.is_absolute(), "client_absolute_path_required"); directory.mkdir(mode=0o700, parents=False, exist_ok=True); directory = _absolute(directory)
    target = directory / name
    if target.exists() or target.is_symlink():
        need(local_read(target, SOURCE_LIMIT) == raw, "client_output_exists_changed"); return target
    fd, temporary = tempfile.mkstemp(prefix=".qf-stage-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream: stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.link(temporary, target, follow_symlinks=False)
    finally: Path(temporary).unlink(missing_ok=True)
    return target

def _transport(args): return FixedHTTPS(args.ca_file, read_key(args.key_file, args.key_format))

PUBLIC_HOST = "fapi.binance.com"
PUBLIC_INFO = "/fapi/v1/exchangeInfo"
PUBLIC_QUOTE = "/fapi/v1/ticker/bookTicker?symbol="
PUBLIC_LIMIT = 2_000_000

class PublicHTTPS:
    """Public exchange data only; no Hub credentials, proxies or order paths."""
    def __init__(self):
        self.context = ssl.create_default_context()
        self.context.check_hostname = True
        self.context.verify_mode = ssl.CERT_REQUIRED
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2

    def read(self, path, maximum):
        need((path == PUBLIC_INFO and maximum == PUBLIC_LIMIT) or
             (path in (PUBLIC_QUOTE+"ETHUSDT", PUBLIC_QUOTE+"BNBUSDT") and maximum == 4096),
             "client_public_request_scope")
        connection = http.client.HTTPSConnection(PUBLIC_HOST, 443, timeout=30, context=self.context)
        try:
            connection.request("GET", path, headers={"Accept":"application/json", "Cache-Control":"no-cache"})
            response = connection.getresponse()
            need(200 <= response.status < 300, "client_public_http_rejected")
            need(response.getheader("content-encoding","identity") == "identity", "client_public_encoding")
            body = response.read(maximum + 1)
            need(len(body) <= maximum, "client_public_response_limit")
            return body
        except (OSError, http.client.HTTPException):
            raise ContractError("client_public_transport_unknown") from None
        finally:
            connection.close()

def _quote_source_time(value):
    # Integer milliseconds only; never give an old quote a new receipt time.
    need(type(value) is int and 946684800000 <= value <= 4102444800000,
         "client_quote_source_time")
    return datetime.fromtimestamp(value // 1000, timezone.utc).replace(microsecond=(value % 1000)*1000)

def refresh_compatibility(transport, *, clock=None):
    from producer.market_compatibility_v1 import evaluate
    clock = clock or now
    raw = transport.read(PUBLIC_INFO, PUBLIC_LIMIT)
    rules_received = clock()
    info = response_json(raw)
    need(type(info) is dict and type(info.get("symbols")) is list and len(info["symbols"]) <= 5000,
         "client_public_rules")
    selected = {}
    for item in info["symbols"]:
        if type(item) is dict and item.get("symbol") in ("ETHUSDT","BNBUSDT"):
            need(item["symbol"] not in selected, "client_public_symbol_duplicate")
            selected[item["symbol"]] = item
    need(set(selected) == {"ETHUSDT","BNBUSDT"}, "client_public_symbols_missing")
    attempts = []
    for symbol in ("ETHUSDT","BNBUSDT"):
        quote_raw = transport.read(PUBLIC_QUOTE + symbol, 4096)
        received = clock()
        quote = response_json(quote_raw)
        need(type(quote) is dict and quote.get("symbol") == symbol, "client_public_quote_binding")
        source = _quote_source_time(quote.get("time"))
        need(0 <= (received-source).total_seconds() <= 30, "client_quote_source_time_skew")
        provenance = {"rules_response_sha256":sha256(raw), "quote_response_sha256":sha256(quote_raw),
            "rules_observed_at":rules_received.isoformat().replace("+00:00","Z"),
            "quote_observed_at":source.isoformat().replace("+00:00","Z"),
            "quote_received_at":received.isoformat().replace("+00:00","Z"),
            "exchange_info_server_time_ms":str(info["serverTime"]) if type(info.get("serverTime")) is int and 0 <= info["serverTime"] <= 2**53-1 else "UNKNOWN",
            "rules_time_semantics":"HTTP_FETCH_TIME_NOT_RULE_CHANGE_TIME",
            "engine_mapping":"SEPARATE_ACTUAL_FT_CCXT_RECEIPT_REQUIRED"}
        try:
            result = evaluate(selected[symbol], quote, rules_observed_at=provenance["rules_observed_at"],
                quote_observed_at=provenance["quote_observed_at"], now=clock())
        except ContractError as error:
            # Stale/unknown/transport errors do not establish ETH incompatibility.
            need(str(error) in {"market_minimum_exceeds_cap", "market_quantity_invalid",
                 "market_step_lattice_unsupported"}, "client_public_compatibility_unknown")
            attempts.append({"symbol":symbol,"decision":"INCOMPATIBLE","reason":str(error),**provenance})
            continue
        attempts.append({**result,**provenance})
        return {"state":"PUBLIC_RULES_COMPATIBLE_ONLY","selected":symbol,"attempts":attempts,
            "test_live_authorization":False,"no_order_sent":True}
    return {"state":"BLOCKED_INCOMPATIBLE","selected":"NONE","attempts":attempts,
        "test_live_authorization":False,"no_order_sent":True}


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        raise ContractError("client_arguments")


def cli(argv=None):
    parser = SafeParser(description="Registered producer engineering handoff; no research execution.")
    sub = parser.add_subparsers(dest="operation", required=True)
    for operation in ("inventory", "source", "fetch", "feedback"):
        p = sub.add_parser(operation); p.add_argument("--outbox", required=True)
        p.add_argument("--key-file", required=True); p.add_argument("--key-format", required=True, choices=("raw32", "hex", "pem"))
        p.add_argument("--ca-file", required=True)
        if operation in ("inventory", "source"): p.add_argument("--root", required=True)
        if operation == "inventory":
            group = p.add_mutually_exclusive_group(required=True)
            group.add_argument("--spec"); group.add_argument("--resume-file")
            p.add_argument("--prepare-only", action="store_true")
        if operation == "source":
            p.add_argument("--inventory-file", required=True); p.add_argument("--policy-file", required=True)
            p.add_argument("--policy-sha256", required=True); p.add_argument("--source-commit", required=True)
            p.add_argument("--prepare-only", action="store_true"); p.add_argument("--resume-archive")
            p.add_argument("--index-sha256")
        if operation == "fetch":
            p.add_argument("--source-commit", required=True); p.add_argument("--index-sha256", required=True)
            p.add_argument("--name", required=True)
    public = sub.add_parser("compat-refresh")
    public.add_argument("--outbox", required=True)
    args = parser.parse_args(argv)
    if args.operation == "compat-refresh":
        result = refresh_compatibility(PublicHTTPS())
        raw = canonical(result); save(args.outbox, "compatibility-" + sha256(raw) + ".json", raw)
        return result
    if args.operation == "inventory":
        raw = local_read(args.resume_file, LIMIT) if args.resume_file else build_inventory(args.root, local_read(args.spec, LIMIT))
        inv.validate_document(raw)
        digest = sha256(raw); save(args.outbox, "inventory-" + digest + ".json", raw)
        if args.prepare_only: return {"state": "PREPARED_NOT_SENT", "inventory_sha256": digest}
        key = read_key(args.key_file, args.key_format); transport = FixedHTTPS(args.ca_file, key)
        request = inv.inventory_request(raw, producer_id=PRODUCER, generated_at=stamp(),
            nonce=secrets.token_hex(16), signer=key)
        result = submit(transport, request, "inventory")
    elif args.operation == "source":
        policy_raw = local_read(args.policy_file, LIMIT)
        policy = validate_policy(policy_raw, expected_sha256=args.policy_sha256, source_commit=args.source_commit)
        transport = None
        if not args.prepare_only:
            need(type(args.index_sha256) is str and HASH.fullmatch(args.index_sha256), "client_artifact_pin")
            key = read_key(args.key_file, args.key_format); transport = FixedHTTPS(args.ca_file, key)
            fresh, _ = fetch_artifact(transport, source_commit=args.source_commit,
                index_sha256=args.index_sha256, name=POLICY_NAME)
            need(fresh == policy_raw, "client_policy_authenticated_bytes")
            validate_policy(fresh, expected_sha256=args.policy_sha256, source_commit=args.source_commit)
        inventory_raw = local_read(args.inventory_file, LIMIT)
        raw, manifest = resume_source(local_read(args.resume_archive, SOURCE_LIMIT), inventory_raw, policy) if args.resume_archive else build_source(args.root, inventory_raw, policy)
        digest = sha256(raw); save(args.outbox, "source-" + digest + ".zip", raw)
        save(args.outbox, "manifest-" + digest + ".json", manifest)
        if args.prepare_only:
            return {"state": "PREPARED_NOT_SENT", "archive_sha256": digest, "manifest_sha256": sha256(manifest)}
        validate_policy(policy_raw, expected_sha256=args.policy_sha256, source_commit=args.source_commit)
        request = source_request(raw, manifest, key); result = submit(transport, request, "source", sha256(manifest))
    elif args.operation == "fetch":
        body, receipt = fetch_artifact(_transport(args), source_commit=args.source_commit,
            index_sha256=args.index_sha256, name=args.name)
        save(args.outbox, args.name, body); digest = sha256(body)
        save(args.outbox, "download-" + digest + ".json", canonical(receipt))
        return {"state": "DOWNLOADED_VERIFIED", "sha256": digest, "bytes": len(body), "source_commit": args.source_commit}
    else:
        raw = _transport(args).read(STATUS_PATH); value = response_json(raw); digest = sha256(raw)
        save(args.outbox, "feedback-" + digest + ".json", raw)
        return {"state": "READ_ONLY_RECEIVED", "sha256": digest, "bytes": len(raw),
            "engineering_receipts": "AVAILABLE" if type(value) is dict and
                type(value.get("engineering_receipts")) is dict and value["engineering_receipts"].get("state") == "AVAILABLE" else "UNKNOWN"}
    safe = {"state": "RECEIVED_FOR_REVIEW", "kind": args.operation, **result}
    save(args.outbox, "receipt-" + digest + ".json", canonical({"kind": args.operation, "receipt": result["receipt"]})); return safe

def main():
    try:
        print(json.dumps(cli(), ensure_ascii=False, sort_keys=True)); return 0
    except ContractError as error:
        code = str(error)
        allowed = code in SAFE_ERRORS
        print(json.dumps({"state": "WAITING" if code in ("client_policy_waiting_inventory", "client_policy_expired") else "NOT_COMPLETED",
            "reason": code if allowed else "client_validation_failed"}), file=sys.stderr)
        return 3 if code in ("client_policy_waiting_inventory", "client_policy_expired") else 2
    except OSError:
        print('{"state":"NOT_COMPLETED","reason":"client_io_unavailable"}', file=sys.stderr); return 2
    except Exception:
        print('{"state":"NOT_COMPLETED","reason":"client_failure"}', file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())

