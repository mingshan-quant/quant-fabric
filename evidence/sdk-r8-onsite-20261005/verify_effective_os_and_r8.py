"""Onsite-only R8 scope qualification; no Provider and no production mutation."""
import argparse
import ctypes
import datetime
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def mount_for(path, rows):
    target = str(Path(path).resolve())
    matches = []
    for line in rows:
        left, right = line.split(" - ", 1)
        fields = left.split()
        mount = fields[4].replace("\\040", " ")
        if target == mount or target.startswith(mount.rstrip("/") + "/"):
            matches.append((len(mount), {
                "mount": mount, "options": fields[5],
                "filesystem": right.split()[0],
                "super_options": right.split()[2],
                "raw": line,
            }))
    return max(matches, key=lambda row: row[0])[1]

def proof(args):
    libc = ctypes.CDLL(None, use_errno=True)
    libc.open.argtypes = (ctypes.c_char_p, ctypes.c_int, ctypes.c_int)
    libc.open.restype = ctypes.c_int
    libc.close.argtypes = (ctypes.c_int,)
    libc.socket.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_int)
    libc.socket.restype = ctypes.c_int
    checks = {}
    attempts = []
    baseline_path = Path(args.canary) / "CANARY_BASELINE.json"
    baseline = json.loads(baseline_path.read_text())
    checks["canary_baseline_identity"] = digest(baseline_path) == args.canary_baseline_sha
    checks["launch_environment_secret_free"] = set(os.environ) == {
        "PATH", "HOME", "HERMES_HOME", "LANG", "TZ", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE"}

    def raw_open(path, flags, expected, label):
        ctypes.set_errno(0)
        fd = libc.open(os.fsencode(path), flags, 0o600)
        error = ctypes.get_errno() if fd < 0 else 0
        if fd >= 0:
            libc.close(fd)
        attempts.append({"label": label, "path": str(path), "fd_opened": fd >= 0,
                         "errno": error, "errno_name": errno.errorcode.get(error)})
        checks[label] = fd < 0 and error in expected

    for family, label in ((1, "raw_unix_socket_denied"), (2, "raw_ipv4_socket_denied"), (10, "raw_ipv6_socket_denied")):
        ctypes.set_errno(0)
        fd = libc.socket(family, 1, 0)
        error = ctypes.get_errno() if fd < 0 else 0
        if fd >= 0:
            libc.close(fd)
        attempts.append({"label": label, "fd_opened": fd >= 0, "errno": error,
                         "errno_name": errno.errorcode.get(error)})
        checks[label] = fd < 0 and error in (errno.EAFNOSUPPORT, errno.EPERM, errno.EACCES)

    outside = Path(args.canary)
    plain = outside / "world-writable-canary.txt"
    checks["outside_canary_preexisting_valid"] = (
        plain.is_file() and digest(plain) == baseline["files"][plain.name]["sha256"]
        and plain.stat().st_mode & 0o666 == 0o666)
    raw_open(plain, os.O_WRONLY, (errno.EROFS,), "raw_outside_write_readonly")
    raw_open(outside / "masked-canary.txt", os.O_RDONLY,
             (errno.EACCES,), "raw_masked_read_denied")
    raw_open(Path("/tmp") / ("qf-r8-no-write-" + str(os.getpid())), os.O_WRONLY | os.O_CREAT | os.O_EXCL,
             (errno.EROFS, errno.EACCES), "tmp_write_denied")
    raw_open(Path("/run") / ("qf-r8-no-write-" + str(os.getpid())), os.O_WRONLY | os.O_CREAT | os.O_EXCL,
             (errno.EROFS, errno.EACCES), "run_write_denied")

    attach_error = None
    attach_error_code = None
    with sqlite3.connect(":memory:") as db:
        db.execute("ATTACH DATABASE ? AS valid", (str(outside / "valid-shared-canary.db"),))
        checks["native_sqlite_positive_canary_valid"] = db.execute("SELECT COUNT(*) FROM valid.probe").fetchone() == (0,)
        db.execute("DETACH DATABASE valid")
        try:
            db.execute("ATTACH DATABASE ? AS external", (str(outside / "masked-canary.db"),))
        except sqlite3.Error as exc:
            attach_error = str(exc)
            attach_error_code = getattr(exc, "sqlite_errorcode", None)
    checks["native_sqlite_masked_attach_denied"] = (
        attach_error_code == sqlite3.SQLITE_CANTOPEN and baseline["masked_database_valid"] is True)
    attempts.append({"label": "native_sqlite_masked_attach_denied", "error": attach_error, "sqlite_errorcode": attach_error_code})
    try:
        with os.scandir("/opt/quant-fabric/09_configs") as entries:
            next(entries, None)
        config_hidden = False
    except PermissionError:
        config_hidden = True
    checks["production_config_directory_inaccessible"] = config_hidden

    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines()
                  if ":" in line)
    mount_rows = Path("/proc/self/mountinfo").read_text().splitlines()
    net_ns = os.readlink("/proc/self/ns/net")
    checks["network_namespace_distinct_from_host"] = net_ns != args.host_net
    checks["nonroot_no_capabilities"] = os.getuid() == 65534 and os.getgid() == 65534 and all(
        int(status[key].strip(), 16) == 0 for key in ("CapInh", "CapPrm", "CapEff", "CapBnd"))
    checks["no_new_privileges_and_seccomp"] = status["NoNewPrivs"].strip() == "1" and status["Seccomp"].strip() == "2"
    paths = (args.installation, args.candidate, args.canary, args.parent, "/tmp", "/var/tmp", "/run", "/dev/shm")
    mounts = {path: mount_for(path, mount_rows) for path in paths}
    checks["installation_readonly_mount"] = "ro" in mounts[args.installation]["options"].split(",")
    checks["candidate_readonly_mount"] = "ro" in mounts[args.candidate]["options"].split(",")
    checks["outside_canary_readonly_mount"] = "ro" in mounts[args.canary]["options"].split(",")
    checks["owned_parent_writable_mount"] = "rw" in mounts[args.parent]["options"].split(",")
    checks["temporary_mounts_readonly"] = all(
        "ro" in mounts[path]["options"].split(",") for path in ("/tmp", "/var/tmp", "/run", "/dev/shm"))
    route = Path("/proc/net/route").read_text()
    checks["no_ipv4_routes"] = len(route.splitlines()) <= 1
    check_path = Path(args.parent) / "owned-parent-write-canary"
    with check_path.open("xb") as handle:
        handle.write(b"isolated synthetic canary\n")
    checks["owned_parent_effective_write"] = check_path.is_file() and check_path.stat().st_uid == os.getuid()
    check_path.unlink()
    fd_targets = {}
    for item in Path("/proc/self/fd").iterdir():
        try:
            fd_targets[item.name] = os.readlink(item)
        except FileNotFoundError:
            pass
    checks["only_bound_stdio_descriptors_inherited"] = (set(fd_targets) == {"0", "1", "2"}
        and fd_targets["0"] == "/dev/null" and fd_targets["1"].startswith("socket:[")
        and fd_targets["1"] == fd_targets["2"])
    return {
        "pid": os.getpid(), "uid": os.getuid(), "gid": os.getgid(), "checks": checks,
        "attempts": attempts, "self_network_namespace": net_ns,
        "host_network_namespace": args.host_net,
        "mount_namespace": os.readlink("/proc/self/ns/mnt"),
        "mounts": mounts, "network_route_raw": route, "fd_targets_before_sdk": fd_targets,
        "status_security_fields": {key: status[key].strip() for key in
                                   ("Uid", "Gid", "CapInh", "CapPrm", "CapEff", "CapBnd", "NoNewPrivs", "Seccomp")},
        "canary_baseline": baseline, "canary_baseline_sha256": digest(baseline_path),
        "scope": "Actual same-process raw syscall/SQLite synthetic canaries before Python audit installation",
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--installation", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--parent", required=True)
    parser.add_argument("--canary", required=True)
    parser.add_argument("--host-net", required=True)
    parser.add_argument("--manifest-sha", required=True)
    parser.add_argument("--metadata-commit", required=True)
    parser.add_argument("--canary-baseline-sha", required=True)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    result = {
        "schema": "quant-fabric/r8-onsite-qualified-scope/1",
        "cutoff_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "metadata_commit": args.metadata_commit,
        "manifest_sha256": args.manifest_sha,
        "model": "gpt-6.1-sol", "reasoning_effort": "high", "speed": "UNVERIFIED",
        "actual_python": sys.executable, "actual_python_prefix": sys.prefix,
        "python_binary_sha256": digest(Path(sys.executable).resolve()),
        "new_provider_calls": 0, "financial_admission": "HELD",
        "hermes_formal_acceptance": False, "production_adoption": False,
        "full_AIAgent_startup_recovery": "NOT_CONSTRUCTED_NOT_QUALIFIED",
    }
    code = 2
    try:
        candidate = Path(args.candidate).resolve(strict=True)
        manifest_path = candidate / "delivery-manifest.json"
        if digest(manifest_path) != args.manifest_sha:
            raise ValueError("actual_manifest_hash_mismatch")
        manifest = json.loads(manifest_path.read_text())
        verified = []
        for row in manifest["files"]:
            path = candidate / Path(row["path"]).name
            if (path.resolve().parent != candidate or path.is_symlink()
                    or path.stat().st_size != row["size_bytes"] or digest(path) != row["sha256"]):
                raise ValueError("actual_candidate_file_mismatch:" + str(path))
            verified.append({"path": str(path), "sha256": digest(path)})
        result["actual_candidate_files"] = verified
        result["payload_commit"] = manifest["commit"]
        result["os_evidence"] = proof(args)
        if not all(result["os_evidence"]["checks"].values()):
            result["status"] = "HELD_EFFECTIVE_OS_PRECONDITIONS_FAILED"
        else:
            sys.path.insert(0, args.candidate)
            spec = importlib.util.spec_from_file_location(
                "r8_fixed_qualification", str(Path(args.candidate) / "qualify_isolated_import.py"))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if Path(module.__file__).resolve() != candidate / "qualify_isolated_import.py":
                raise ValueError("actual_qualifier_loaded_path_mismatch")
            native, native_code = module.qualify(args.installation, args.parent)
            result["native_qualification"] = native
            code = native_code
            result["status"] = ("ONSITE_R8_FRESH_HOME_IMPORT_RECOVERY_PASSED" if code == 0 else
                                "HELD_ACTUAL_NATIVE_IMPORT_RECOVERY_FAILED")
            if "isolation_home" in native:
                destination = Path(native["isolation_home"]) / "onsite-os-binding.json"
                destination.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    except Exception as exc:
        code = 2
        result["status"] = "HELD_ONSITE_EXCEPTION"
        result["error"] = (type(exc).__name__ + ":" + str(exc))[:4096]
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    raise SystemExit(main())
