"""Materialize an explicit Cloud candidate; never activate or accept it."""
import argparse
import hashlib
import json
import os
from pathlib import Path


NAMESPACE = Path("04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-integration-r1")
PIN = "27cd9bb1ae29cddad51bd715f9c5735f9db42798be3415cadb44fbe497b058e9"
BINDING_PIN = "f38a2de010c07d506658d55e2a2faa19dfb80d31bfb36dd94a0017ee7343eac5"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, limit=1048576):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("physical_source")
    raw = path.read_bytes()
    if len(raw) > limit:
        raise ValueError("source_bound")
    return raw


def append_exact(path, raw):
    if path.exists():
        if read(path) != raw:
            raise ValueError("candidate_conflict")
        return False
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--custody", type=Path, required=True)
    args = parser.parse_args()
    root, custody = args.root, args.custody
    if root != Path("/opt/quant-fabric") or root.resolve() != root or root not in custody.parents:
        raise ValueError("fixed_root")
    raw = read(custody / "delivery-definition.json")
    if digest(raw) != PIN:
        raise ValueError("delivery_identity")
    definition = json.loads(raw)
    if (definition["production_execution"] is not False
            or definition["proposed_hub_mapping"]["namespace"] != str(NAMESPACE)):
        raise ValueError("candidate_only")
    sources = {}
    for row in definition["files"]:
        relative = Path(row["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("relative_source")
        body = read(custody / relative)
        if len(body) != row["size_bytes"] or digest(body) != row["sha256"]:
            raise ValueError("source_identity")
        sources.setdefault(row["sha256"], []).append((relative.name, body))
    binding_ref = definition["unsigned_binding"]
    binding_raw = read(custody / binding_ref["repo_path"])
    if digest(binding_raw) != BINDING_PIN or binding_ref["sha256"] != BINDING_PIN:
        raise ValueError("binding_identity")
    binding = json.loads(binding_raw)
    prepared = []
    for row in binding["files"]:
        path = Path(row["path"])
        matches = [body for name, body in sources.get(row["sha256"], []) if name == path.name]
        if path.parent != NAMESPACE or len(matches) != 1 or len(matches[0]) != row["bytes"]:
            raise ValueError("candidate_mapping")
        prepared.append((root / path, matches[0]))
    folder = root / NAMESPACE
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError("candidate_directory")
    for path, body in prepared:
        append_exact(path, body)
    append_exact(folder / "loader-binding-manifest.json", binding_raw)
    print(json.dumps(dict(status="CANDIDATE_MATERIALIZED_NOT_DEPLOYED",
        delivery_sha256=PIN, binding_sha256=BINDING_PIN, files=len(prepared),
        namespace=str(folder), production_execution=False, acceptance=False,
        task_dispatch=False, economic_result=False)))


if __name__ == "__main__":
    main()
