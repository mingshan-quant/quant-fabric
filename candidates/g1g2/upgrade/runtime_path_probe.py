"""Main-owned Workbench read-only payload; emit locally, never auto-connect.

Uses only stdlib (Python >=3.6), with -I -S -B to skip site/venv hooks. Does
not execute a discovered Hermes interpreter, read credentials/environ/cmdline,
open databases, launch Hermes, query providers, or change a service/file.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import socket
import subprocess
import urllib.request

EXPECTED = {"instance-id": "i-j6c5p1lit9c8w4oq4wlr", "region-id": "cn-hongkong", "eipv4": "47.239.19.85"}
UNIT = "hermes-gateway-cloud-hub.service"
ROOT = Path("/opt/quant-fabric")


def bounded_read(path, cap=8192):
    with open(str(path), "rb") as handle:
        raw = handle.read(cap + 1)
    if len(raw) > cap:
        raise RuntimeError("Read cap exceeded")
    return raw.decode("utf-8", errors="replace")


def metadata_value(key):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://100.100.100.200/latest/meta-data/" + key, timeout=3) as response:
        value = response.read(129)
    if len(value) > 128:
        raise RuntimeError("Host metadata cap")
    return value.decode("ascii").strip()


def hostguard(hostname=None, fetch=None):
    hostname = socket.gethostname() if hostname is None else hostname
    if hostname != "cloud-hub-01":
        raise RuntimeError("Hostguard hostname mismatch; inventory not started")
    actual = {key: (fetch or metadata_value)(key) for key in EXPECTED}
    if actual != EXPECTED:
        raise RuntimeError("Hostguard metadata mismatch; inventory not started")
    return dict(actual, hostname=hostname)


def path_state(path):
    name = str(path)
    out = {"path": name, "lexical_exists": os.path.lexists(name), "target_exists": os.path.exists(name)}
    if os.path.islink(name):
        out["link_text"] = os.readlink(name)
    out["resolved_candidate"] = os.path.realpath(name)
    try:
        st = os.lstat(name)
        out.update(mode=oct(st.st_mode & 0o777), bytes=st.st_size, inode=st.st_ino)
    except OSError:
        pass
    return out


def bounded_names(path, cap=64):
    out = {"path": str(path), "entries": [], "truncated": False}
    try:
        with os.scandir(str(path)) as entries:
            for index, item in enumerate(entries):
                if index == cap:
                    out["truncated"] = True
                    break
                out["entries"].append({"name": item.name, "symlink": item.is_symlink(),
                                       "directory_no_follow": item.is_dir(follow_symlinks=False)})
    except OSError:
        out["unavailable"] = True
    return out


def service():
    keys = ("Id", "ActiveState", "SubState", "MainPID", "NRestarts", "ExecMainStartTimestamp",
            "WorkingDirectory", "FragmentPath", "DropInPaths", "KillMode", "ControlGroup")
    result = subprocess.run(["systemctl", "show", UNIT] + ["-p" + k for k in keys],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            universal_newlines=True, timeout=10)
    if result.returncode or len(result.stdout) > 65536:
        raise RuntimeError("Bounded systemctl read failed; no fallback/service action")
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def process_identity(pid, proc):
    if not str(pid).isdigit() or int(pid) <= 0:
        return {"pid": 0}
    base = Path(proc) / str(pid)
    out = {"pid": int(pid)}
    for name in ("exe", "cwd", "root"):
        try:
            out[name] = os.readlink(str(base / name))
        except OSError:
            out[name] = None
    out["exe_deleted"] = bool(out["exe"] and out["exe"].endswith(" (deleted)"))
    try:
        fields = bounded_read(base / "stat").rsplit(")", 1)[1].split()
        out["start_ticks"] = fields[19]
    except (OSError, IndexError):
        out["start_ticks"] = None
    return out


def collect(root=ROOT, proc=Path("/proc"), service_reader=service):
    root = Path(root)
    link = root / "06_services/hermes/hermes-agent"
    before = service_reader()
    first_link = path_state(link)
    first_process = process_identity(before.get("MainPID", "0"), proc)
    bases = [link]
    cwd = first_process.get("cwd")
    if cwd and not cwd.endswith(" (deleted)") and cwd.startswith(str(root / "06_services/hermes") + "/"):
        bases.append(Path(cwd))
    paths = [link, root / "06_services/hermes"]
    for base in bases:
        paths.extend(base / rel for rel in ("venv", ".venv", "venv/bin/python", "venv/bin/python3",
                                            ".venv/bin/python", ".venv/bin/python3", "venv/bin/hermes", ".venv/bin/hermes"))
    views = [path_state(path) for path in dict.fromkeys(paths)]
    pid = first_process["pid"]
    namespace_views = []
    if pid:
        for path in dict.fromkeys(paths):
            namespace_views.append(path_state(Path(proc) / str(pid) / "root" / str(path).lstrip("/")))
    after = service_reader()
    final_process = process_identity(after.get("MainPID", "0"), proc)
    return {
        "observed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "service": before, "process": first_process, "paths": views,
        "process_root_view_paths": namespace_views,
        "release_directory_names": bounded_names(root / "06_services/hermes"),
        "stable_identity_sample": before == after and first_process == final_process and first_link == path_state(link),
        "runtime_code_version": "NOT_READ", "custom_qq_guard_status": "NOT_READ",
        "production_writes": False, "credential_or_process_environment_reads": False,
        "hermes_started": False, "deployment_admission": False,
    }


def workbench_payload():
    source = bounded_read(Path(__file__), cap=32768)
    return (
        "PY=/usr/bin/python3\n"
        "[ -x \"$PY\" ] || { printf 'No /usr/bin/python3; stop without installing\\n' >&2; exit 2; }\n"
        "/usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C \"$PY\" -I -S -B - --main-workbench-readonly <<'QF_PATH_PROBE_20260926'\n"
        + source + "\nQF_PATH_PROBE_20260926\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--emit-workbench", action="store_true")
    actions.add_argument("--main-workbench-readonly", action="store_true")
    args = parser.parse_args()
    if args.emit_workbench:
        print(workbench_payload(), end="")
        return
    if not args.main_workbench_readonly:
        raise SystemExit("Disabled: use --emit-workbench locally; no connection attempted")
    identity = hostguard()
    result = collect()
    result["hostguard"] = identity
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
