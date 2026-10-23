"""Opt-in producer-signed text Source for Main review only; not mounted by API.

No actual filename policy exists until Harness inventory is read and Main freezes
it. This module has no permissive/default policy and is not imported by the API.
Never imports, executes or extracts uploaded source into a runtime or Git tree.
"""
from datetime import datetime, timezone
import asyncio
import fcntl
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import struct
import tempfile
import unicodedata
import zipfile

from producer.contract_v1 import ContractError, canonical, sha256, strict_json, utc, verify

PATH = "/api/research/source"
DOMAIN = "qf.engineering.source.v1"
HEADER = b"x-qf-engineering-envelope"
MAX_ARCHIVE = 2_000_000
MAX_FILE = 256_000
MAX_MANIFEST = 50_000
MAX_ENTRIES = 64
MAX_SOURCES = 8
MAX_STORE = 16_000_000
MAX_NONCES = 1024
BODY_TIMEOUT = 30
RESERVE = 512 * 1024**2
MANIFEST = "SOURCE_MANIFEST.json"
ENVELOPE_KEYS = frozenset({"schema_version", "domain", "method", "path", "producer_id", "generated_at",
                         "nonce", "archive_sha256", "archive_bytes", "manifest_sha256", "signature"})
MANIFEST_KEYS = frozenset({"schema_version", "source_kind", "base_source_set_sha256", "entrypoints", "files"})
ROLES = frozenset({"code", "template", "dependency", "startup", "test", "test_fixture"})
EXTENSIONS = frozenset({".py", ".ps1", ".cmd", ".bat", ".sh", ".json", ".toml", ".yml", ".yaml",
                        ".ini", ".cfg", ".md", ".txt", ".lock", ".sql", ".js", ".html", ".css"})
FORBIDDEN = frozenset({"keys", "key", "credentials", "credential", "accounts", "account", "secrets", "secret",
    "venv", ".venv", "site-packages", "data", "logs", "log", "cache", ".cache", "__pycache__", ".git"})
HEX = re.compile(r"[0-9a-f]{64}\Z")
SENSITIVE_LITERAL = re.compile(r"(?im)[\"']?(?:private_key(?:_hex)?|api_key|api_secret|(?:[a-z0-9]+_)*token|secret|password|account(?:_id|_name)?)[\"']?\s*[:=]\s*[\"']([^\"'\r\n]*)[\"']")


def need(condition, reason):
    if not condition:
        raise ContractError(reason)


def path_name(value):
    need(type(value) is str and 0 < len(value.encode("utf-8")) <= 240 and "\\" not in value
         and not any(ord(c) < 32 or c in ":\x7f" for c in value), "source_path")
    p = PurePosixPath(value)
    need(not p.is_absolute() and str(p) == value and all(x not in ("", ".", "..") for x in value.split("/")), "source_path")
    parts = [x.casefold() for x in p.parts]
    need(not any(x in FORBIDDEN or x == ".env" or x.endswith((".pem", ".key", ".pfx", ".sqlite", ".sqlite3", ".db", ".log", ".pyc")) for x in parts)
         and p.suffix.casefold() in EXTENSIONS, "source_forbidden_file")
    need(not any(x.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *["COM"+str(i) for i in range(1, 10)], *["LPT"+str(i) for i in range(1, 10)]}
                 or x.endswith((".", " ")) for x in p.parts), "source_windows_path")
    return value


def text_only(raw):
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeError:
        raise ContractError("source_utf8_required") from None
    need(not text.startswith("\ufeff") and not any(ord(c) < 32 and c not in "\r\n\t" for c in text), "source_text_only")
    need(not re.search(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----", text), "source_sensitive_content")
    for match in SENSITIVE_LITERAL.finditer(text):
        value = match[1]
        need(not value or value in ("REDACTED", "CHANGEME", "SYNTHETIC") or value.startswith(("${", "<", "ENV:")), "source_sensitive_content")
    need(not re.search(r"https?://[^\s/@:]+:[^\s/@]+@", text), "source_sensitive_content")
    return text


def protected_dir(path):
    p = Path(path).absolute()
    need(p.parent.resolve(strict=True) == p.parent, "source_review_parent_boundary")
    p.mkdir(mode=0o700, exist_ok=True)
    st = p.lstat()
    need(p.resolve(strict=True) == p and stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid()
         and not st.st_mode & 0o077, "source_review_directory")
    return p


def write_once(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw); stream.flush(); os.fsync(fd)
    finally:
        os.close(fd)
    parent_fd = os.open(Path(path).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(parent_fd)
    finally: os.close(parent_fd)


def publish_nonce(path, raw):
    """Publish one complete binding without overwriting any previous nonce."""
    fd, name = tempfile.mkstemp(prefix=".nonce-stage-", dir=Path(path).parent)
    stage = Path(name)
    try:
        with os.fdopen(fd, "wb", closefd=False) as stream:
            stream.write(raw); stream.flush(); os.fsync(fd)
        # A hard crash before this link can leave only an unpublished tempfile.
        # After the link, the canonical nonce always names a complete binding.
        os.link(stage, path, follow_symlinks=False)
        parent_fd = os.open(Path(path).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try: os.fsync(parent_fd)
        finally: os.close(parent_fd)
    finally:
        os.close(fd)
        stage.unlink(missing_ok=True)


def read_small(path, maximum=MAX_MANIFEST):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o077
             and st.st_size <= maximum, "source_review_file_boundary")
        raw = os.read(fd, maximum + 1)
        need(len(raw) == st.st_size, "source_review_file_changed")
        return raw
    finally:
        os.close(fd)


class SourceReviewReceiver:
    def __init__(self, directory, key_lookup, *, producer_id, frozen_files=None, policy_state="AWAITING_HARNESS_INVENTORY", clock=None, free_bytes=None):
        need(policy_state == "FROZEN_BY_MAIN" and type(frozen_files) is dict and 0 < len(frozen_files) < MAX_ENTRIES,
             "source_inventory_not_frozen")
        need(type(producer_id) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", producer_id), "source_producer_scope")
        for name, role in frozen_files.items():
            path_name(name)
            need(role in ROLES and name != MANIFEST, "source_frozen_file_role")
        normalized = [unicodedata.normalize("NFC", n).casefold() for n in frozen_files]
        need(len(set(normalized)) == len(normalized), "source_path_collision")
        self.files, self.producer_id, self.key_lookup = dict(frozen_files), producer_id, key_lookup
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.directory = protected_dir(protected_dir(directory) / producer_id)
        self.sources = protected_dir(self.directory / "sources")
        self.nonces = protected_dir(self.directory / "nonces")
        self.free_bytes = free_bytes or (lambda: shutil.disk_usage(self.directory).free)

    def authenticate(self, raw):
        e = strict_json(raw, limit=4096)
        need(type(e) is dict and set(e) == ENVELOPE_KEYS and canonical(e) == raw, "source_auth_schema")
        need(type(e["schema_version"]) is int and e["schema_version"] == 1 and e["domain"] == DOMAIN
             and e["method"] == "POST" and e["path"] == PATH and e["producer_id"] == self.producer_id, "source_auth_binding")
        need(type(e["archive_bytes"]) is int and 0 < e["archive_bytes"] <= MAX_ARCHIVE, "source_archive_limit")
        need(type(e["nonce"]) is str and re.fullmatch(r"[0-9a-f]{32}", e["nonce"])
             and all(type(e[k]) is str and HEX.fullmatch(e[k]) for k in ("archive_sha256", "manifest_sha256")), "source_auth_fields")
        need(0 <= (self.clock() - utc(e["generated_at"])).total_seconds() <= 300, "source_auth_time")
        verify(e, self.key_lookup(self.producer_id))
        return e

    def validate_archive(self, raw, envelope):
        need(type(raw) is bytes and len(raw) == envelope["archive_bytes"] and len(raw) <= MAX_ARCHIVE, "source_archive_size")
        need(sha256(raw) == envelope["archive_sha256"], "source_archive_hash")
        need(raw.startswith(b"PK\x03\x04") and len(raw) >= 22 and raw[-22:-18] == b"PK\x05\x06"
             and raw[-2:] == b"\0\0", "source_zip_boundary")
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                infos = archive.infolist()
                need(not archive.comment and 1 < len(infos) <= MAX_ENTRIES, "source_zip_count")
                names, normal, total = set(), set(), 0
                for item in infos:
                    need(item.orig_filename == item.filename and "\x00" not in item.orig_filename,
                         "source_zip_member")
                    name = item.filename
                    if name != MANIFEST:
                        path_name(name)
                    kind = stat.S_IFMT(item.external_attr >> 16)
                    need(not item.is_dir() and kind in (0, stat.S_IFREG) and not item.flag_bits & 1
                         and not item.extra and not item.comment
                         and item.compress_type == zipfile.ZIP_STORED
                         and item.compress_size == item.file_size, "source_zip_member")
                    folded = unicodedata.normalize("NFC", name).casefold()
                    need(name not in names and folded not in normal, "source_zip_duplicate")
                    names.add(name); normal.add(folded)
                    need(0 <= item.file_size <= (MAX_MANIFEST if name == MANIFEST else MAX_FILE), "source_file_limit")
                    total += item.file_size
                need(total <= MAX_ARCHIVE and names == set(self.files) | {MANIFEST}, "source_zip_inventory")
                manifest_raw = archive.read(MANIFEST)
                need(sha256(manifest_raw) == envelope["manifest_sha256"], "source_manifest_hash")
                manifest = strict_json(manifest_raw, limit=MAX_MANIFEST)
                need(type(manifest) is dict and set(manifest) == MANIFEST_KEYS
                     and canonical(manifest) == manifest_raw and type(manifest["schema_version"]) is int
                     and manifest["schema_version"] == 1 and manifest["source_kind"] == "producer_core", "source_manifest_schema")
                base = manifest["base_source_set_sha256"]
                need(type(base) is str and (base == "" or HEX.fullmatch(base)), "source_base_hash")
                entries = manifest["entrypoints"]
                need(type(entries) is list and 0 < len(entries) <= 16 and all(type(p) is str and p in self.files for p in entries)
                     and len(set(entries)) == len(entries), "source_entrypoints")
                rows = manifest["files"]
                need(type(rows) is list and len(rows) == len(self.files), "source_manifest_files")
                listed = set()
                for row in rows:
                    need(type(row) is dict and set(row) == {"path", "role", "bytes", "sha256"}, "source_manifest_file")
                    name = row["path"]
                    need(type(name) is str and name in self.files and name not in listed and row["role"] == self.files[name]
                         and type(row["bytes"]) is int and 0 <= row["bytes"] <= MAX_FILE
                         and type(row["sha256"]) is str and HEX.fullmatch(row["sha256"]), "source_manifest_file")
                    body = archive.read(name)
                    need(len(body) == row["bytes"] and sha256(body) == row["sha256"], "source_file_hash")
                    text_only(body); listed.add(name)
                return manifest_raw
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, UnicodeError, struct.error, EOFError):
            raise ContractError("source_zip_invalid") from None

    def receive(self, raw_envelope, raw):
        envelope = self.authenticate(raw_envelope)
        manifest_raw = self.validate_archive(raw, envelope)
        digest = envelope["archive_sha256"]
        target = self.sources / digest
        nonce_path = self.nonces / (envelope["nonce"] + ".json")
        fd = os.open(self.directory / "source.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            need(stat.S_ISREG(os.fstat(fd).st_mode) and os.fstat(fd).st_uid == os.geteuid(), "source_lock_boundary")
            fcntl.flock(fd, fcntl.LOCK_EX)
            need(not any(p.name.startswith(".source-stage-") for p in self.directory.iterdir()),
                 "source_incomplete_review_requires_local_reconcile")
            if nonce_path.exists():
                need(strict_json(read_small(nonce_path))["archive_sha256"] == digest, "source_nonce_replay")
            else:
                need(len(list(self.nonces.iterdir())) < MAX_NONCES, "source_nonce_capacity")
            if target.exists():
                need(target.resolve(strict=True) == target and target.is_dir(), "source_existing_boundary")
                receipt = strict_json(read_small(target / "receipt.json"))
                need(receipt["archive_sha256"] == digest and receipt["manifest_sha256"] == envelope["manifest_sha256"]
                     and receipt["receipt_id"] == "source-" + sha256((self.producer_id + ":" + digest).encode())
                     and sha256(read_small(target / "archive.zip", MAX_ARCHIVE)) == digest
                     and read_small(target / "manifest.json") == manifest_raw, "source_existing_binding")
                duplicate = True
            else:
                folders = list(self.sources.iterdir())
                need(all(p.is_dir() and p.resolve(strict=True) == p for p in folders), "source_store_boundary")
                used = sum(len(read_small(p / "archive.zip", MAX_ARCHIVE)) + len(read_small(p / "manifest.json")) for p in folders)
                need(len(folders) < MAX_SOURCES and used + len(raw) + len(manifest_raw) <= MAX_STORE, "source_store_capacity")
                receipt = {"receipt_id": "source-" + sha256((self.producer_id + ":" + digest).encode()),
                    "archive_sha256": digest, "manifest_sha256": envelope["manifest_sha256"], "status": "RECEIVED_FOR_REVIEW"}
                duplicate = False
            if not duplicate or not nonce_path.exists():
                need(self.free_bytes() - len(raw) - len(manifest_raw) - 8192 >= RESERVE, "source_disk_reserve")
            # Reserve only after complete validation. The nonce binding is atomic;
            # an orphan source stage still needs explicit local reconciliation.
            if not nonce_path.exists():
                publish_nonce(nonce_path, canonical({"archive_sha256": digest}))
            if not duplicate:
                stage = Path(tempfile.mkdtemp(prefix=".source-stage-", dir=self.directory))
                try:
                    write_once(stage / "archive.zip", raw)
                    write_once(stage / "manifest.json", manifest_raw)
                    write_once(stage / "receipt.json", canonical(receipt))
                    os.rename(stage, target)
                    dfd = os.open(self.sources, os.O_RDONLY | os.O_DIRECTORY)
                    try: os.fsync(dfd)
                    finally: os.close(dfd)
                finally:
                    if stage.exists(): shutil.rmtree(stage)
            return {**receipt, "duplicate": duplicate}
        finally:
            os.close(fd)


async def bounded_body(request, *, maximum=MAX_ARCHIVE):
    try:
        async with asyncio.timeout(BODY_TIMEOUT):
            data = bytearray()
            async for chunk in request.stream():
                need(len(data) + len(chunk) <= maximum, "source_archive_limit")
                data.extend(chunk)
            return bytes(data)
    except TimeoutError:
        raise ContractError("source_transport_timeout") from None


def source_router(receiver=None, *, inventory_receiver=None):
    """Candidate APIRouter only. Main must opt in after real inventory freeze."""
    from fastapi import APIRouter, HTTPException, Request
    routes = APIRouter()
    if inventory_receiver is not None:
        from executor.engineering_inventory_v1 import add_inventory_route
        add_inventory_route(routes, inventory_receiver)
    if receiver is None:
        return routes

    @routes.post(PATH)
    async def source_review(request: Request):
        try:
            need(request.url.scheme == "https" and not request.scope.get("query_string"), "source_https_no_query")
            need(request.headers.get("content-type", "").split(";", 1)[0] == "application/zip"
                 and request.headers.get("content-encoding", "identity") == "identity", "source_content_type")
            headers = [v for k, v in request.scope["headers"] if k.lower() == HEADER]
            need(len(headers) == 1, "source_auth_header")
            receiver.authenticate(headers[0])
            return receiver.receive(headers[0], await bounded_body(request))
        except ContractError as error:
            reason = str(error)
            code = 413 if "limit" in reason or "capacity" in reason or reason == "source_disk_reserve" else 409 if reason == "source_nonce_replay" else 422
            if reason == "source_transport_timeout": code = 408
            if reason.startswith("source_auth") or reason in ("producer_not_registered", "signature_invalid"):
                code = 401
            raise HTTPException(status_code=code, detail=reason) from None
        except (OSError, KeyError):
            raise HTTPException(status_code=503, detail="source_review_storage_unavailable") from None
    return routes
