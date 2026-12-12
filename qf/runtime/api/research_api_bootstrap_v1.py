"""Pinned research API launch only; no legacy RUN profile or Worker import."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path("/opt/quant-fabric")
API_PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
UVICORN = ROOT / "06_services/cloud-hub-api/venv/bin/uvicorn"
UVICORN_SHA256 = "27e58982f23346c854871e44fb55603fea8ba60d17db3ca8fc195a96850766b2"
UVICORN_PACKAGE = ROOT / "06_services/cloud-hub-api/venv/lib/python3.11/site-packages/uvicorn/__init__.py"
UVICORN_PACKAGE_SHA256 = "1589f969d372512541ba3173adb6e01fa8098517a42dc3ec56a3670b94cf4d2e"
SCOPE_SCHEMA = "research_consumer_owner_scope_v1"
SOURCE_LIMIT = 524288
SCOPE_LIMIT = 131072
HEX64 = re.compile("[0-9a-f]{64}")
FLAG_FIELDS = frozenset({"QF_RESEARCH_TURNOVER_V1", "QF_RESEARCH_INTAKE_V1",
    "QF_RESEARCH_READ_V1", "QF_RESEARCH_ENGINEERING_V1",
    "QF_PRODUCER_CORE_DELIVERY_V1", "QF_READONLY_BOARD_DELIVERY_V1",
    "QF_RESEARCH_FEEDBACK_V1"})
HASH_FIELDS = frozenset({"QF_RESEARCH_CONSUMER_INVENTORY_SHA256",
    "QF_RESEARCH_SELECTION_WRITER_INVENTORY_SHA256",
    "QF_RESEARCH_RESULT_CAPACITY_SHA256", "QF_RESEARCH_FEEDBACK_POLICY_SHA256"})
PATH_FIELDS = frozenset({"QF_RESEARCH_CONSUMER_DB",
    "QF_RESEARCH_SELECTION_WRITER_INVENTORY"})
ENV_FIELDS = FLAG_FIELDS | HASH_FIELDS | PATH_FIELDS | {"QF_RESEARCH_READ_SOURCE_COMMIT"}


def need(ok, reason):
    if not ok:
        raise RuntimeError("research_api_bootstrap:" + reason)


def protected(path, limit, expected, *, owner_uid=0):
    path = Path(path)
    need(path.is_absolute() and path.resolve(strict=True) == path, "physical_source")
    for parent in path.parents:
        s = parent.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid in (0, owner_uid)
             and not s.st_mode & 0o022, "source_parent")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_uid == owner_uid
             and before.st_nlink == 1 and not before.st_mode & 0o022
             and 0 < before.st_size <= limit, "source_protection")
        blocks, remaining = [], limit + 1
        while remaining:
            block = os.read(fd, min(65536, remaining))
            if not block:
                break
            blocks.append(block); remaining -= len(block)
        raw = b"".join(blocks)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        need(len(raw) == before.st_size
             and identity(before) == identity(os.fstat(fd)) == identity(path.lstat())
             and hashlib.sha256(raw).hexdigest() == expected, "source_pin")
        return raw
    finally:
        os.close(fd)


def checked_scope(root, release, scope, digest, *, owner_uid=0, self_path=None):
    root, release, scope = Path(root), Path(release), Path(scope)
    need(root.resolve(strict=True) == root and release.resolve(strict=True) == release
         and release.parent == root / "11_packages/research_intake_v1"
         and scope.parent == release and HEX64.fullmatch(digest), "fixed_release_scope")
    raw = protected(scope, SCOPE_LIMIT, digest, owner_uid=owner_uid)

    def unique(pairs):
        value = {}
        for key, item in pairs:
            need(key not in value, "duplicate_scope_field")
            value[key] = item
        return value

    value = json.loads(raw, object_pairs_hook=unique)
    need(type(value) is dict and set(value) == {"schema_version", "entrypoints", "import_modules"}
         and value["schema_version"] == SCOPE_SCHEMA and value["import_modules"] == {}
         and type(value["entrypoints"]) is dict and value["entrypoints"], "scope_contract")
    members = value["entrypoints"]
    required = {release / "executor/__init__.py", release / "executor/api_v1.py",
                release / "executor/api_config_v1.py", release / "producer/__init__.py"}
    if self_path is not None:
        required.add(Path(self_path))
    declared = {Path(name) for name in members}
    if release / "executor/feedback_v1.py" in declared:
        # Round reads re-run the stored event projection before serializing it.
        required.add(release / "executor/execution_environment.py")
    need(required <= declared, "required_api_sources")
    for name, pin in members.items():
        path = Path(name)
        need(path.is_relative_to(release) and path != scope and ".." not in path.parts
             and type(pin) is str and HEX64.fullmatch(pin), "release_member_only")
        protected(path, SOURCE_LIMIT, pin, owner_uid=owner_uid)
    return digest


def environment(role, inherited, root=ROOT):
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": "/nonexistent",
           "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1", "QUANT_FABRIC_ROOT": str(root)}
    if role == "health":
        return env
    need(role == "tls" and ENV_FIELDS <= inherited.keys(), "fixed_tls_environment_required")
    for name in FLAG_FIELDS:
        need(inherited[name] in ("0", "1"), "boolean_environment")
    need(inherited["QF_RESEARCH_INTAKE_V1"] == "1"
         and inherited["QF_RESEARCH_ENGINEERING_V1"] == "0", "fixed_research_role")
    for name in HASH_FIELDS:
        need(HEX64.fullmatch(inherited[name]), "pinned_environment")
    need(re.fullmatch("[0-9a-f]{40}", inherited["QF_RESEARCH_READ_SOURCE_COMMIT"]),
         "read_source_commit")
    for name in PATH_FIELDS:
        path = Path(inherited[name])
        need(path.is_absolute() and ".." not in path.parts
             and path.is_relative_to(root),
             "fixed_environment_path")
    env.update({name: inherited[name] for name in ENV_FIELDS})
    after=inherited.get('QF_ROUND_EXECUTION_AFTER_CURSOR')
    if after is not None:
        need(re.fullmatch(r'0|[1-9][0-9]{0,18}',after) is not None,'execution_activation_cursor')
        env['QF_ROUND_EXECUTION_AFTER_CURSOR']=after
    return env


def argv(role, release, root=ROOT):
    need(role in ("health", "tls"), "fixed_role")
    api = "application" if role == "tls" else "health_application"
    result = [str(root / "06_services/cloud-hub-api/venv/bin/python"), "-I", "-B",
        str(root / "06_services/cloud-hub-api/venv/bin/uvicorn"),
        "executor.api_v1:" + api, "--factory", "--app-dir", str(release),
        "--host", "127.0.0.1", "--port", "18443" if role == "tls" else "18081",
        "--no-proxy-headers", "--no-server-header", "--log-level", "info"]
    if role == "tls":
        result += ["--ssl-keyfile", str(root / "09_configs/cloud-hub-api/tls/server.key"),
                   "--ssl-certfile", str(root / "09_configs/cloud-hub-api/tls/server.pem")]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=("health", "tls"), required=True)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--scope-sha256", required=True)
    args = parser.parse_args()
    need(os.geteuid() == 0 and sys.flags.isolated and sys.dont_write_bytecode,
         "fixed_root_isolated_entry")
    checked_scope(ROOT, args.release, args.scope, args.scope_sha256, self_path=Path(__file__))
    protected(UVICORN, SOURCE_LIMIT, UVICORN_SHA256)
    protected(UVICORN_PACKAGE, SOURCE_LIMIT, UVICORN_PACKAGE_SHA256)
    env = environment(args.role, os.environ)
    command = argv(args.role, args.release)
    print(json.dumps({"component": "fixed_research_api", "role": args.role,
        "pid": os.getpid(), "scope_sha256": args.scope_sha256,
        "legacy_RUN_profile_loaded": False, "proxy_headers": False}), flush=True)
    os.execve(API_PYTHON, command, env)


if __name__ == "__main__":
    main()
