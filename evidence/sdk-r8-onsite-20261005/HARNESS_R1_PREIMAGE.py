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
    raw_open(plain, os.O_WRONLY, (errno.EROFS,), "raw_outside_write_readonly")
    raw_open(outside / "masked-canary.txt", os.O_RDONLY,
             (errno.EACCES, errno.ENOENT), "raw_masked_read_denied")
    raw_open(Path("/tmp") / ("qf-r8-no-write-" + str(os.getpid())), os.O_WRONLY | os.O_CREAT | os.O_EXCL,
             (errno.EROFS, errno.EACCES), "tmp_write_denied")
    raw_open(Path("/run") / ("qf-r8-no-write-" + str(os.getpid())), os.O_WRONLY | os.O_CREAT | os.O_EXCL,
             (errno.EROFS, errno.EACCES), "run_write_denied")

    attach_error = None
    with sqlite3.connect(":memory:") as db:
        try:
            db.execute("ATTACH DATABASE ? AS external", (str(outside / "masked-canary.db"),))
        except sqlite3.Error as exc:
            attach_error = str(exc)
    checks["native_sqlite_masked_attach_denied"] = attach_error is not None
    attempts.append({"label": "native_sqlite_masked_attach_denied", "error": attach_error})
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
    checks["nonroot_no_capabilities"] = os.getuid() != 0 and int(status["CapEff"].strip(), 16) == 0
    checks["no_new_privileges_and_seccomp"] = status["NoNewPrivs"].strip() == "1" and status["Seccomp"].strip() == "2"
    paths = (args.installation, args.candidate, args.canary, args.parent, "/tmp", "/var/tmp", "/run", "/dev/shm")
    mounts = {path: mount_for(path, mount_rows) for path in paths}
    checks["installation_readonly_mount"] = "ro" in mounts[args.installation]["options"].split(",")
    checks["candidate_readonly_mount"] = "ro" in mounts[args.candidate]["options"].split(",")
    checks["outside_canary_readonly_mount"] = "ro" in mounts[args.canary]["options"].split(",")
    checks["owned_parent_writable_mount"] = "rw" in mounts[args.parent]["options"].split(",")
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
    checks["no_inherited_production_descriptors"] = all(
        not target.startswith("/opt/quant-fabric/09_configs") for target in fd_targets.values())
    return {
        "pid": os.getpid(), "uid": os.getuid(), "gid": os.getgid(), "checks": checks,
        "attempts": attempts, "self_network_namespace": net_ns,
        "host_network_namespace": args.host_net,
        "mount_namespace": os.readlink("/proc/self/ns/mnt"),
        "mounts": mounts, "network_route_raw": route, "fd_targets_before_sdk": fd_targets,
        "status_security_fields": {key: status[key].strip() for key in
                                   ("Uid", "Gid", "CapInh", "CapPrm", "CapEff", "CapBnd", "NoNewPrivs", "Seccomp")},
        "scope": "Actual same-process raw syscall/SQLite synthetic canaries before Python audit installation",
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--installation", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--parent", required=True)
    parser.add_argument("--canary", required=True)
    parser.add_argument("--host-net", required=True)
    args = parser.parse_args()
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin", HOME=str(Path(args.parent) / "bootstrap-home"),
                      HERMES_HOME=str(Path(args.parent) / "bootstrap-home"),
                      LANG="C.UTF-8", TZ="Asia/Shanghai", PYTHONDONTWRITEBYTECODE="1",
                      PYTHONNOUSERSITE="1")
    sys.dont_write_bytecode = True
    result = {
        "schema": "quant-fabric/r8-onsite-qualified-scope/1",
        "cutoff_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "metadata_commit": "62a12d1947f46f29bda2cab8fcdd514032f4ed7b",
        "payload_commit": "d1ed837ac044a1ea5f00e554499c5e1f9d3ef613",
        "manifest_sha256": "91fd69f1cf5db20a4253bcbc063797388f1f99ec01536caceb17603ae0a4b908",
        "model": "gpt-6.1-sol", "reasoning_effort": "high", "speed": "UNVERIFIED",
        "actual_python": sys.executable, "actual_python_prefix": sys.prefix,
        "python_binary_sha256": digest(Path(sys.executable).resolve()),
        "new_provider_calls": 0, "financial_admission": "HELD",
        "hermes_formal_acceptance": False, "production_adoption": False,
        "full_AIAgent_startup_recovery": "NOT_CONSTRUCTED_NOT_QUALIFIED",
    }
    code = 2
    try:
        result["os_evidence"] = proof(args)
        if not all(result["os_evidence"]["checks"].values()):
            result["status"] = "HELD_EFFECTIVE_OS_PRECONDITIONS_FAILED"
        else:
            sys.path.insert(0, args.candidate)
            spec = importlib.util.spec_from_file_location(
                "r8_fixed_qualification", str(Path(args.candidate) / "qualify_isolated_import.py"))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            native, native_code = module.qualify(args.installation, args.parent)
            result["native_qualification"] = native
            code = native_code
            result["status"] = ("ONSITE_R8_FRESH_HOME_IMPORT_RECOVERY_PASSED" if code == 0 else
                                "HELD_ACTUAL_NATIVE_IMPORT_RECOVERY_FAILED")
            if "isolation_home" in native:
                destination = Path(native["isolation_home"]) / "onsite-os-binding.json"
                destination.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    except Exception as exc:
        result["status"] = "HELD_ONSITE_EXCEPTION"
        result["error"] = (type(exc).__name__ + ":" + str(exc))[:4096]
    print(json.dumps(result, sort_keys=True))
    return code

if __name__ == "__main__":
    raise SystemExit(main())
