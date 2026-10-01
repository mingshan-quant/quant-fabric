"""One-shot Linux read-only replay at the ORIGINAL root path. Never observe/dispatch.

Run only in a fresh process with Main's maintenance fence. The private mount
namespace retains absolute signature/ledger identities and borrows archives
read-only. No database, archive, or policy is copied or rewritten.
"""
import argparse
import importlib
import json
import os
from pathlib import Path
import site
import sqlite3
import subprocess
import sys
import sysconfig
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "10_scripts"))
import research_supply_versions as versions

READONLY_URI = None
_SQLITE_CONNECT = sqlite3.connect


def require_replay_sources(snapshot_spec):
    pins = {Path(row["path"]).name: row["sha256"] for row in snapshot_spec["sources"]}
    required = {"artifact_rebind_template.py", "canonical_delivery_registry.py", "active_root_contract.py"}
    versions.require(required <= set(pins), "missing_replay_sources:" + ",".join(sorted(required - set(pins))))
    # Main's exact read-only Hub observation, not a reconstructed helper.
    versions.require(pins["canonical_delivery_registry.py"] ==
        "e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff", "hub_registry_source_identity")


def file_identity(path):
    path = Path(path).resolve(strict=True)
    return {"path": str(path), "sha256": versions.sha(versions.raw_file(path, 67108864))}


def runtime_header():
    """Only the executing API interpreter's normal paths; never scan packages."""
    cfg = Path(sys.prefix) / "pyvenv.cfg"
    paths = sysconfig.get_paths()
    standard = [paths["stdlib"], paths["platstdlib"], sysconfig.get_config_var("DESTSHARED")]
    present = {str(Path(p).resolve()) for p in sys.path if p}
    dependencies = sorted({str(Path(p).resolve()) for p in site.getsitepackages()
                           if str(Path(p).resolve()) in present and Path(p).is_dir()})
    search = list(dict.fromkeys(str(Path(p).resolve()) for p in standard if p and Path(p).is_dir()))
    return {"executable": file_identity(sys.executable), "prefix": sys.prefix,
            "base_prefix": sys.base_prefix, "python_version": sys.version,
            "pyvenv_cfg": file_identity(cfg) if cfg.is_file() else None,
            "stdlib_paths": search, "dependency_paths": dependencies}


def verified_runtime(path, expected_sha):
    raw = versions.raw_file(path)
    versions.require(versions.sha(raw) == expected_sha, "runtime_manifest_pin")
    spec = json.loads(raw)
    versions.require(set(spec) == {"schema_version", "runtime", "modules"}
                     and spec["schema_version"] == "research_replay_runtime_v1", "runtime_schema")
    versions.require(spec["runtime"] == runtime_header(), "executing_api_runtime_changed")
    versions.require(isinstance(spec["modules"], dict) and len(spec["modules"]) <= 256, "runtime_module_bound")
    dependencies = [Path(p) for p in spec["runtime"]["dependency_paths"]]
    for name, ref in spec["modules"].items():
        versions.require(any(Path(ref["path"]).is_relative_to(p) for p in dependencies),
                         "runtime_module_not_installed_dependency:" + name)
        versions.require(ref == file_identity(ref["path"]), "runtime_module_identity:" + name)
    return spec


def verify_imported_dependencies(spec):
    """Bind actual module origins, not the whole venv or unexecuted packages."""
    paths = [Path(p) for p in spec["runtime"]["dependency_paths"]]
    observed = {}
    for name, module in tuple(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if file and any(Path(file).resolve().is_relative_to(p) for p in paths):
            observed[name] = file_identity(file)
            versions.require(spec["modules"].get(name) == observed[name],
                             "unbound_installed_dependency:" + name + ":" + str(file))
    return observed


def require_isolation(root, mount_namespace, network_namespace):
    versions.require(sys.platform == "linux", "linux_required")
    versions.require(os.readlink('/proc/self/ns/mnt') != mount_namespace,
                     "private_mount_namespace_required")
    versions.require(os.readlink('/proc/self/ns/net') != network_namespace,
                     "private_network_namespace_required")
    for path in (Path('/'), root, root / '10_scripts', root / '14_ledgers'):
        versions.require(os.statvfs(path).f_flag & os.ST_RDONLY, "readonly_mount_required:" + str(path))


def sqlite_authorizer(action, arg1, arg2, database, trigger):
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
               sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_RECURSIVE}
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def readonly_connect(database, *args, **kwargs):
    versions.require(not args and set(kwargs) <= {'uri', 'timeout'} and kwargs.get('uri') is True,
                     'sqlite_explicit_uri_true_required')
    versions.require(READONLY_URI is not None and database == READONLY_URI,
                     'sqlite_exact_readonly_uri_required')
    connection = _SQLITE_CONNECT(database, **kwargs)
    connection.execute('PRAGMA query_only=ON')
    connection.set_authorizer(sqlite_authorizer)
    return connection


def readonly_audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.fork",
            "os.forkpty", "os.exec", "os.posix_spawn"}:
        raise RuntimeError("replay forbids network/process: " + event)
    if event == "open":
        _, mode, flags = args
        if (mode and any(x in mode for x in "wax+")) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise RuntimeError("replay forbids writes")
    if event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink",
            "os.chmod", "os.chown", "os.utime", "os.truncate", "os.setxattr", "os.removexattr"}:
        raise RuntimeError("replay forbids mutation: " + event)
    if event == "sqlite3.connect":
        versions.require(READONLY_URI is not None and args[0] == READONLY_URI,
                         "sqlite_exact_readonly_uri_required")


def canonical_terminal_scope(root, task_ids):
    """Bounded original outbox lookup, not a copied database or caller report."""
    deadline = time.monotonic() + 10
    uri = (root / "14_ledgers/v8_canonical_core.sqlite3").as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=5) as connection:
        connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        rows = connection.execute(
            "SELECT payload_json FROM outbox WHERE ledger_path=? AND "
            "(instr(payload_json,?)>0 OR instr(payload_json,?)>0) LIMIT 201",
            (str(root / "14_ledgers/tasks.jsonl"), versions.POLICY_ID, versions.POLICY_DIGEST)).fetchall()
    versions.require(0 < len(rows) <= 200, "canonical_scope_bound")
    versions.require({json.loads(row[0]).get("task_id") for row in rows} == set(task_ids),
                     "unexpected_07_associated_task")
    return {"scope": "original task ledger rows mentioning exact07 id or policy digest",
            "rows_checked": len(rows), "only_task_ids": sorted(task_ids)}


def replay_in_view(root):
    import research_development_supply as supply
    import research_proposal_interface as interface
    import research_development_successor07 as successor
    policy, records = versions.settled07_records(root)
    plan = supply.load(root / successor.INTENT_PATH)
    registry = supply.load(root / supply.REGISTRY)
    successor.verify_operational_policy(root, policy, registry, for_admission=False)
    # Source validation remains the original exact disk AND loaded-source check.
    successor.qualification(root, plan["bindings"], policy, live=True)
    interface.verify_interface(root, policy)
    template = supply.load(supply.checked(root, policy["template"]))
    results = []
    for sequence, (request, decision, _) in enumerate(records, 1):
        supply.validate_policy(policy, supply.timestamp(request["created_at"]))
        rebuilt = interface.build_request(root, policy, sequence, request["context"], template["model_observations"])
        versions.require(rebuilt == request["task"], "original_request_replay")
        history = supply.canonical_request(root, rebuilt["task_id"], policy["canonical_floor"])
        received = supply.received_proposal(root, request, history)
        versions.require(received["status"] == "RECEIVED"
                         and received["reference"] == decision["source_reference"], "canonical_result_replay")
        try:
            interface.validate_received(root, policy, request, received["model"])
        except ValueError as exc:
            versions.require(str(exc) == decision["reason"], "original_rejection_replay")
        else:
            raise versions.VersionDrift("expected original rejection")
        results.append({"task_id": rebuilt["task_id"], "reason": decision["reason"]})
    scope = canonical_terminal_scope(root, [r["task_id"] for r in results])
    return {"status": "READ_ONLY_HISTORICAL_REPLAY", "results": results, "canonical_scope": scope,
            "admission": False, "dispatch": False, "acceptance": False, "economic_result": None}


def main():
    global READONLY_URI
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--runtime-manifest", required=True, type=Path)
    parser.add_argument("--runtime-sha256", required=True)
    parser.add_argument("--isolated-child", action='store_true')
    parser.add_argument("--host-mount-namespace")
    parser.add_argument("--host-network-namespace")
    args = parser.parse_args()
    versions.require(args.snapshot == args.root / versions.CUSTODY, "fixed_retired_snapshot_location")
    snapshot = versions.snapshot_sources(args.snapshot, args.manifest_sha256)
    require_replay_sources(snapshot)
    policy, _ = versions.settled07_records(args.root)
    versions.verify_terminal_custody(args.root, policy)
    runtime = verified_runtime(args.runtime_manifest, args.runtime_sha256)
    if not args.isolated_child:
        versions.require(sys.platform == 'linux', 'linux_required')
        command = ['/usr/bin/bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
                   '--unshare-net', '--unshare-pid', '--die-with-parent',
                   '--ro-bind', str(args.snapshot / '10_scripts'), str(args.root / '10_scripts'),
                   '--chdir', '/', sys.executable, '-B', str(Path(__file__).resolve()), *sys.argv[1:],
                   '--isolated-child', '--host-mount-namespace', os.readlink('/proc/self/ns/mnt'),
                   '--host-network-namespace', os.readlink('/proc/self/ns/net')]
        completed = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
        sys.stdout.buffer.write(completed.stdout)
        sys.stderr.buffer.write(completed.stderr)
        raise SystemExit(completed.returncode)
    versions.require(args.host_mount_namespace and args.host_network_namespace, 'host_namespace_identity_required')
    require_isolation(args.root, args.host_mount_namespace, args.host_network_namespace)
    READONLY_URI = (args.root / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro'
    # No current source search path or in-process module replacement.
    sys.path[:] = [str(args.root / "10_scripts")] + runtime["runtime"]["stdlib_paths"] + runtime["runtime"]["dependency_paths"]
    importlib.invalidate_caches()
    sqlite3.connect = readonly_connect
    sys.addaudithook(readonly_audit)
    result = replay_in_view(args.root)
    result["runtime_modules"] = verify_imported_dependencies(runtime)
    result["runtime_manifest_sha256"] = args.runtime_sha256
    result['isolation'] = {'root_readonly': True, 'network_namespace_isolated': True,
                           'sqlite_exact_uri_and_query_only': True, 'subprocess_after_isolation': False}
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
