"""Build/POST signed files using an existing local key; never generates a key."""
from pathlib import Path
import io
import os
import ssl
import stat
import urllib.request
import zipfile

from producer.contract_v1 import FILES, ContractError, canonical, sha256, sign, strict_json


def load_local_key(path: Path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    path = Path(path)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or path.is_symlink() or st.st_size != 32:
        raise ContractError("existing_raw_ed25519_key_required")
    if os.name == "posix" and st.st_mode & 0o077:
        raise ContractError("private_key_permissions")
    # On Windows CodeBuddy must separately verify the private-key ACL under its
    # actual account. POSIX mode bits are not evidence of a Windows ACL.
    return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def build(directory: Path, metadata: dict, private_key) -> bytes:
    directory = Path(directory)
    data = {}
    for name in sorted(FILES):
        p = directory / name
        if p.is_symlink() or not p.is_file() or not 0 < p.stat().st_size <= 1_000_000:
            raise ContractError("producer_source_file_boundary")
        data[name] = p.read_bytes()
    value = dict(metadata)
    value["files"] = {n: {"bytes": len(b), "sha256": sha256(b)} for n, b in data.items()}
    manifest = sign(value, private_key)
    from producer.contract_v1 import validate_manifest
    validate_manifest(manifest)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(data.items()):
            z.writestr(name, raw)
        z.writestr("manifest.json", canonical(manifest))
    return output.getvalue()


def post(url: str, raw: bytes, ca_file: Path, *, summary=False):
    from urllib.parse import urlsplit
    u = urlsplit(url)
    expected = "/api/research/daily_summary" if summary else "/api/research/package"
    if u.scheme != "https" or u.username or u.password or u.query or u.fragment or u.path != expected:
        raise ContractError("fixed_https_endpoint_required")
    if len(raw) > (50_000 if summary else 2_000_000):
        raise ContractError("post_byte_limit")
    context = ssl.create_default_context(cafile=str(ca_file))
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ContractError("redirect_forbidden")
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect,
                                    urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(url, data=raw, method="POST", headers={
        "Content-Type": "application/json" if summary else "application/zip"})
    with op.open(request, timeout=30) as response:
        return strict_json(response.read(50_001))
