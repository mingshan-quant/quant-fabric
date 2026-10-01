"""Explicit sanitized publication contract. No recursive discovery or upload."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

MISSION = "CODEX-QUANT-ROOT-ASCENT-20260909"
FOLDER = "19r4lwCLfx6p9HggPqLWTmXv1kClrU70V"
MAX_BYTES = 65536
SCHEMA = "quant-knowledge-publication/v1"
HEADER = "<!-- quant-handoff "
SECRET_PATTERNS = [
    r"-----BEGIN [^-]*PRIVATE KEY-----",
    r"(?i)\b(?:access_token|refresh_token|client_secret|api_key|password|authorization)\b[\"']?\s*[=:]\s*[\"']?\S+",
    r"\bAIza[A-Za-z0-9_-]{30,}", r"\bsk-[A-Za-z0-9_-]{20,}",
    r"\bya29\.[A-Za-z0-9_-]+", r"(?i)\bBearer\s+[A-Za-z0-9_.-]+",
    r"(?i)(?:vless|vmess|trojan)://", r"https?://[^/\s]+:[^/@\s]+@",
]


class ContractError(Exception):
    pass


def digest(content):
    return hashlib.sha256(content).hexdigest()


def scan(content):
    if not isinstance(content, bytes) or not 1 <= len(content) <= MAX_BYTES:
        raise ContractError("CONTENT_SIZE_REJECTED")
    try:
        text = content.decode("utf-8")
    except UnicodeError:
        raise ContractError("CONTENT_ENCODING_REJECTED") from None
    if "\x00" in text or any(re.search(pattern, text) for pattern in SECRET_PATTERNS):
        raise ContractError("SENSITIVE_CONTENT_REJECTED")
    return text


def metadata_valid(meta):
    if (not isinstance(meta, dict) or meta.get("schema") != SCHEMA or meta.get("mission") != MISSION
            or meta.get("classification") != "sanitized-publication"
            or meta.get("canonical") is not False or meta.get("designated_by") != "main"
            or type(meta.get("revision")) is not int or not 1 <= meta["revision"] <= 1000000000):
        raise ContractError("PUBLICATION_METADATA_REJECTED")
    return meta


def validate_document(content, suffix=".md"):
    text = scan(content)
    try:
        if suffix == ".md":
            line = text.splitlines()[0]
            if not line.startswith(HEADER) or not line.endswith(" -->"):
                raise ContractError("HANDOFF_HEADER_REQUIRED")
            meta = json.loads(line[len(HEADER):-4])
        elif suffix == ".json":
            meta = json.loads(text)
        else:
            raise ContractError("DOCUMENT_TYPE_REJECTED")
        if not isinstance(meta, dict):
            raise ContractError("PUBLICATION_METADATA_REJECTED")
        return metadata_valid(meta)
    except (ValueError, IndexError):
        raise ContractError("DOCUMENT_PARSE_REJECTED") from None


def bounded_read(path, limit=MAX_BYTES):
    path = Path(path).absolute()
    if path.resolve() != path or not path.is_file():
        raise ContractError("REFERENCE_NOT_PLAIN_FILE")
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if os.fstat(stream.fileno()).st_size > limit:
            raise ContractError("CONTENT_SIZE_REJECTED")
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ContractError("CONTENT_SIZE_REJECTED")
    return content


def load_projection(manifest_path):
    path = Path(manifest_path).absolute()
    try:
        manifest = json.loads(bounded_read(path))
    except ValueError:
        raise ContractError("MANIFEST_PARSE_REJECTED") from None
    metadata_valid(manifest)
    if manifest.get("drive_folder_id") != FOLDER:
        raise ContractError("FOLDER_NOT_DESIGNATED")
    refs = manifest.get("documents")
    if not isinstance(refs, list) or not 1 <= len(refs) <= 4:
        raise ContractError("BOUNDED_REFS_REQUIRED")
    docs, keys, names = [], set(), set()
    for ref in refs:
        if (not isinstance(ref, dict) or not {"key", "path", "sha256"}.issubset(ref)
                or set(ref) - {"key", "path", "sha256", "drive_file_id"}):
            raise ContractError("EXPLICIT_REFERENCE_REQUIRED")
        name, key = ref["path"], ref["key"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.(md|json)", name):
            raise ContractError("REFERENCE_PATH_REJECTED")
        if re.search(r"(?i)secret|credential|token|auth|raw|session|transcript", name):
            raise ContractError("REFERENCE_PATH_REJECTED")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", key):
            raise ContractError("REFERENCE_KEY_REJECTED")
        if name in names or key in keys:
            raise ContractError("DUPLICATE_REFERENCE")
        names.add(name)
        keys.add(key)
        content = bounded_read(path.parent / name)
        meta = validate_document(content, Path(name).suffix)
        if meta["revision"] != manifest["revision"] or digest(content) != ref["sha256"]:
            raise ContractError("REFERENCE_REVISION_OR_HASH_MISMATCH")
        file_id = ref.get("drive_file_id")
        if file_id is not None and (not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,128}", file_id)):
            raise ContractError("DRIVE_BINDING_REJECTED")
        docs.append({"key": key, "name": name, "content": content,
                     "sha256": digest(content), "revision": meta["revision"], "drive_file_id": file_id})
    return manifest, docs


def atomic_write(path, content):
    path = Path(path)
    if path.is_symlink() or path.parent.resolve() != path.parent.absolute():
        raise ContractError("WRITE_PATH_REJECTED")
    fd, tmp = tempfile.mkstemp(prefix=".handoff-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, str(path))
        parent_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(path, data):
    atomic_write(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
