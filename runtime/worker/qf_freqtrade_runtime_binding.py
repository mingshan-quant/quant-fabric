"""Candidate runtime routing, not admission, installation or a scheduler.

Only ``runtime_profile`` is task-selectable. All other inputs to this module
come from the authenticated package / approved installation and original-run
custody records, NEVER from task params. READY proves installation only.
Callers retain claim, independent acceptance, data and financial gates.

resolve_runtime_binding is pure. read_runtime_binding does read-only native
checks, without importing Freqtrade or spawning a process. Neither makes dirs.
The child command checks actual imports before entering the engine. ACLs and
exclusive claims must prevent concurrent mutation; this is not a sandbox.
"""

import hashlib
import json
import platform
import re
from pathlib import Path, PureWindowsPath

import qf_freqtrade_staged_upgrade as staged


PROFILE = "freqtrade-" + staged.TAG + "-staged-v1"
WORKSPACE_ROOT = PureWindowsPath(r"D:\quant-fabric\freqtrade-runtime")
LEGACY_RESULTS_ROOT = PureWindowsPath(r"C:\quant-fabric\freqtrade\user_data\backtest_results")
PATH_OPTIONS = frozenset({"install_path", "repo_dir", "venv_path", "python_exe",
                          "user_data_path", "data_path", "config_path", "strategy_path",
                          "strategies_path", "backtest_results_path", "results_root",
                          "candidate_path", "candidate_root", "runtime_binding"})


def _need(condition, reason):
    if not condition:
        raise ValueError("freqtrade_runtime_binding:" + reason)


def _digest(value):
    return staged._sha(staged._json_bytes(value))


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _profile(profile):
    _need(profile == PROFILE, "unsupported_profile")


def task_profile(params):
    """An absent profile leaves ALL legacy behavior to the existing client."""
    if "runtime_profile" not in params:
        return None
    profile = params["runtime_profile"]
    _profile(profile)
    _need(not PATH_OPTIONS.intersection(params), "task_path_override_forbidden")
    return profile


def _identity(policy, request):
    request, _ = staged.validate_request({"versioned_upgrade": request}, policy)
    _need(request.get("source_mode") == "prepared_archive", "git_route_not_supported")
    _need(_hash(policy.get("package_manifest_identity")), "packaged_policy_required")
    contract = {key: value for key, value in request.items()
                if key not in ("attempt_id", "recovery_from")}
    contract["prepared_archive"] = dict(policy["prepared_archive"])
    identity = _digest(contract)
    candidate = staged._windows_path(policy["candidate_root"]) / (
        staged.TAG + "-" + identity[:20] + "-" + request["attempt_id"])
    return contract, identity, candidate


def _workspace(identity, task_id):
    _need(isinstance(task_id, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", task_id),
          "invalid_task_id")
    # One full digest keeps the existing compact metadata path below 200 chars.
    # Hash exact IDs: sanitization and Windows case folding must not collide.
    return WORKSPACE_ROOT / hashlib.sha256((identity + "\0" + task_id).encode("ascii")).hexdigest()


def _same_path(value, expected):
    return staged._windows_path(value) == expected


def _loaded_identity(loaded, candidate):
    _need(isinstance(loaded, dict), "loaded_identity_missing")
    _need(all(loaded.get(key) == staged.TAG for key in
              ("version", "module_version", "client_version")), "loaded_version_mismatch")
    expected = {"module_path": candidate / "repo/freqtrade/__init__.py",
                "client_path": candidate / "repo/ft_client/freqtrade_client/__init__.py",
                "prefix": candidate / ".venv",
                "executable": candidate / ".venv/Scripts/python.exe"}
    _need(all(_same_path(loaded.get(key), path) for key, path in expected.items()),
          "loaded_path_mismatch")
    version = loaded.get("python")
    _need(isinstance(version, list) and len(version) == 3 and
          all(type(part) is int for part in version) and tuple(version[:2]) >= (3, 11),
          "invalid_python_version")
    _need(staged._windows_path(loaded.get("base_prefix")) != candidate / ".venv",
          "not_a_venv")


def resolve_runtime_binding(profile, *, policy=None, request=None, receipt=None,
                            ready_state=None, task_id=None):
    """Pure resolver; inputs are trusted records, not an authorization token.

None means no profile and returns None, so the client uses its unchanged legacy
layout. Any explicit unknown profile fails. Receipt is the install evidence
object (not its transport envelope); ready_state is the parsed state.json.
"""
    if profile is None:
        return None
    _profile(profile)
    contract, identity, candidate = _identity(policy, request)
    _need(isinstance(ready_state, dict) and ready_state.get("status") == "READY", "ready_required")
    _need(ready_state.get("identity") == identity and ready_state.get("contract") == contract,
          "ready_identity_mismatch")
    _need(isinstance(receipt, dict) and receipt.get("status_ok") is True and
          receipt.get("install_success") is True and
          receipt.get("phase") == "CANDIDATE_READY_NOT_ACTIVATED", "successful_receipt_required")
    _need(receipt.get("request_identity") == identity and receipt.get("source") == contract and
          _same_path(receipt.get("candidate_path"), candidate), "receipt_identity_mismatch")
    _need(_hash(receipt.get("local_policy_sha256")), "receipt_policy_identity_missing")
    _need(not receipt.get("recovery_lock_retained"), "retained_lock")
    for key in ("loaded", "dependency_manifests", "pip_freeze_sha256", "generated_metadata_sha256"):
        _need(ready_state.get(key) is not None and ready_state.get(key) == receipt.get(key),
              "receipt_ready_mismatch:" + key)
    for key in ("pip_freeze_sha256", "generated_metadata_sha256"):
        _need(_hash(ready_state[key]), "invalid_hash:" + key)
    _loaded_identity(ready_state["loaded"], candidate)
    workspace = _workspace(identity, task_id)
    userdir = workspace / "user_data"
    paths = {
        "install_base": workspace, "repo_dir": candidate / "repo", "venv_path": candidate / ".venv",
        "python_exe": candidate / ".venv/Scripts/python.exe",
        "freqtrade_exe": candidate / ".venv/Scripts/freqtrade.exe",
        "freqtrade_client_exe": candidate / ".venv/Scripts/freqtrade-client.exe",
        "user_data_path": userdir, "data_path": userdir / "data",
        "strategies_path": userdir / "strategies", "config_path": userdir / "config_quant_fabric_public.json",
        "backtest_results_path": userdir / "backtest_results",
        "logs_path": workspace / "logs", "reports_path": workspace / "reports",
    }
    return {"runtime_profile": profile, "task_id": task_id, "request_identity": identity,
            "candidate_path": str(candidate), "workspace": str(workspace),
            "cwd": str(workspace), "layout": {key: str(path) for key, path in paths.items()},
            "source_commit": staged.COMMIT, "freqtradebot_sha256": staged.BOT_SHA256,
            "version": staged.TAG, "volume_id": contract["volume_id"],
            "install_policy_sha256": receipt["local_policy_sha256"],
            "current_policy_sha256": _digest(policy), "source_readonly_required": True}


def recovery_results_root(profile, *, original_task_id=None, policy=None, request=None,
                          request_identity=None):
    """Resolve from original-run custody, never today's default or a task path.

Recovery does not require an executable READY candidate: exports remain
recoverable after engine loss. Existing recovery still verifies capsule pins.
"""
    if profile is None:
        _need(request_identity is None, "legacy_identity_conflict")
        return str(LEGACY_RESULTS_ROOT)
    _profile(profile)
    _, identity, _ = _identity(policy, request)
    _need(request_identity == identity, "recovery_identity_mismatch")
    return str(_workspace(identity, original_task_id) / "user_data/backtest_results")


def _read_json(path, limit, expected_sha256):
    staged._assert_plain(path)
    _need(path.is_file() and path.stat().st_size <= limit, "missing_or_oversized_record")
    raw = path.read_bytes()
    _need(staged._sha(raw) == expected_sha256, "ready_hash_mismatch")
    return json.loads(raw, object_pairs_hook=staged._unique_json)


def read_runtime_binding(profile, *, policy=None, request=None, receipt=None,
                         ready_sha256=None, task_id=None, observed_volume_id=None):
    """Read-only Windows adapter. policy MUST be load_packaged_policy(worker).

ready_sha256 must be pinned in the accepted installation/custody record, not
computed and trusted by the caller from arbitrary current disk bytes. The
current volume identity comes from the existing onsite volume check.
"""
    if profile is None:
        return None
    _profile(profile)
    _need(platform.system() == "Windows", "native_windows_required")
    _, _, candidate_path = _identity(policy, request)
    _need(observed_volume_id == policy["volume_id"], "volume_identity_mismatch")
    _need(_hash(ready_sha256), "trusted_ready_hash_required")
    candidate = staged._local_path(str(candidate_path))
    staged._assert_plain(candidate, tree=True)
    _need(not (candidate.parent / ".staged-upgrade.lock").exists(), "retained_lock")
    state_path = candidate / "state.json"
    state = _read_json(state_path, 1024 * 1024, ready_sha256)
    binding = resolve_runtime_binding(profile, policy=policy, request=request, receipt=receipt,
                                      ready_state=state, task_id=task_id)
    _, manifest_raw, files = staged._archive_inputs(policy)
    manifest_path = candidate / "source-manifest.json"
    _need(manifest_path.is_file() and staged._file_sha(manifest_path) ==
          policy["prepared_archive"]["manifest_sha256"], "preserved_manifest_changed")
    _need(staged._file_sha(candidate / "source.patch") == staged.PATCH_SHA256, "patch_changed")
    generated = staged._archive_source_check(candidate / "repo", files, installed=True)
    _need(_digest(generated) == state["generated_metadata_sha256"], "generated_metadata_changed")
    expected_deps = {name: files[name]["sha256"] for name in
                     staged.REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml")}
    _need(state["dependency_manifests"] == expected_deps, "dependency_manifests_changed")
    freeze = staged._windows_path(state.get("pip_freeze_path"))
    _need(freeze.parent.parent == candidate_path / "logs" and
          re.fullmatch(r"[0-9a-f]{32}", freeze.parent.name) and
          freeze.name == "dependencies.freeze.txt", "freeze_path_escape")
    freeze_path = candidate / "logs" / freeze.parent.name / freeze.name
    _need(freeze_path.is_file() and freeze_path.stat().st_size <= staged.MAX_MANIFEST_BYTES and
          staged._file_sha(freeze_path) == state["pip_freeze_sha256"], "freeze_record_changed")
    venv = candidate / ".venv"
    _need((venv / "Scripts/python.exe").is_file() and (venv / "pyvenv.cfg").is_file(), "venv_missing")
    _need((venv / "pyvenv.cfg").stat().st_size <= 65536, "venv_config_too_large")
    cfg = (venv / "pyvenv.cfg").read_text(encoding="utf-8")
    settings = dict(line.lower().strip().split("=", 1) for line in cfg.splitlines() if "=" in line)
    _need({key.strip(): value.strip() for key, value in settings.items()}.get(
        "include-system-site-packages") == "false", "system_site_packages_forbidden")
    workspace = staged._local_path(binding["workspace"])
    staged._assert_plain(workspace, tree=True)
    # Launch-time checks bind critical imports and the previously verified records.
    checks = {str(candidate_path / "state.json"): ready_sha256,
              str(candidate_path / "source-manifest.json"): staged._sha(manifest_raw),
              str(candidate_path / ".venv/pyvenv.cfg"): staged._file_sha(venv / "pyvenv.cfg"),
              str(candidate_path / ".venv/Scripts/python.exe"): staged._file_sha(venv / "Scripts/python.exe")}
    for name in ("freqtrade/__init__.py", "freqtrade/__main__.py", staged.BOT_FILE,
                 "ft_client/freqtrade_client/__init__.py"):
        _need(name in files, "entrypoint_missing")
        checks[str(candidate_path / "repo" / name)] = files[name]["sha256"]
    binding.update(ready_sha256=ready_sha256, launch_checks=checks,
                   expected_loaded=dict(state["loaded"]), verified_files=len(files))
    return binding


# -I excludes cwd/PYTHONPATH/user site; -B prevents source bytecode writes.
# Do not insert repo into sys.path: a wrong editable install must be rejected,
# not concealed by overriding its import mapping. The installed pair must work.
_BOOTSTRAP = r'''import hashlib, importlib.metadata as metadata, importlib.util, json, pathlib, runpy, stat, sys
p = json.loads(sys.argv[1])
def need(ok, reason):
    if not ok:
        raise RuntimeError('freqtrade_runtime_binding:' + reason)
def plain(path):
    for item in list(reversed(path.parents)) + [path]:
        info = item.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not (getattr(info, 'st_file_attributes', 0) & 0x400), 'reparse_path')
        need(not stat.S_ISREG(info.st_mode) or info.st_nlink == 1, 'hardlink')
for name, digest in p['checks'].items():
    path = pathlib.Path(name)
    plain(path)
    need(hashlib.sha256(path.read_bytes()).hexdigest() == digest, 'launch_file_changed')
need(sys.flags.isolated == 1 and sys.dont_write_bytecode, 'isolation_required')
plain(pathlib.Path(p['cwd']))
need(pathlib.Path.cwd().resolve() == pathlib.Path(p['cwd']).resolve(), 'cwd_mismatch')
e = p['loaded']
need(pathlib.Path(sys.executable).resolve() == pathlib.Path(e['executable']).resolve(), 'executable_mismatch')
need(pathlib.Path(sys.prefix).resolve() == pathlib.Path(e['prefix']).resolve(), 'prefix_mismatch')
need(pathlib.Path(sys.base_prefix).resolve() == pathlib.Path(e['base_prefix']).resolve(), 'base_prefix_mismatch')
need(list(sys.version_info[:3]) == e['python'], 'python_mismatch')
for name, key in (('freqtrade', 'module_path'), ('freqtrade_client', 'client_path')):
    spec = importlib.util.find_spec(name)
    need(spec is not None and spec.origin is not None and pathlib.Path(spec.origin).resolve() == pathlib.Path(e[key]).resolve(), key + '_mismatch')
import freqtrade, freqtrade_client
need(pathlib.Path(freqtrade.__file__).resolve() == pathlib.Path(e['module_path']).resolve(), 'module_path_mismatch')
need(pathlib.Path(freqtrade_client.__file__).resolve() == pathlib.Path(e['client_path']).resolve(), 'client_path_mismatch')
need(freqtrade.__version__ == e['module_version'] == metadata.version('freqtrade') == e['version'], 'version_mismatch')
need(metadata.version('freqtrade-client') == e['client_version'], 'client_version_mismatch')
mode = sys.argv[2]
if mode == 'probe':
    print(json.dumps(e, sort_keys=True))
else:
    sys.argv = ['freqtrade'] + sys.argv[3:]
    if mode == 'offline':
        # Explicit fixed package file, not cwd or arbitrary launcher selection.
        module = runpy.run_path(p['metadata_path'])
        module['install_from_env']()
    runpy.run_module('freqtrade', run_name='__main__')
'''


def runtime_command(binding, *arguments, probe=False, offline=False, package_manifest=None):
    """Build argv only; existing client runs it with cwd=binding['cwd'].

For offline mode pass the authenticated active Worker manifest. The fixed
metadata helper is executed only after its hash and runtime imports validate.
Do not pass a task-specified launcher. This command is not task admission.
"""
    _need(binding.get("runtime_profile") == PROFILE and binding.get("launch_checks") and
          binding.get("expected_loaded"), "read_verified_binding_required")
    _need(not (probe and (offline or arguments)), "probe_arguments_forbidden")
    _need(probe or (arguments and arguments[0] in ("backtesting", "--version")), "unsupported_command")
    payload = {"checks": dict(binding["launch_checks"]), "loaded": binding["expected_loaded"],
               "cwd": binding["cwd"]}
    if offline:
        name = "qf_freqtrade_offline_metadata.py"
        path = Path(__file__).resolve().parent / name
        rows = [row for row in (package_manifest or {}).get("files", []) if row.get("path") == name]
        staged._assert_plain(path)
        _need(len(rows) == 1 and _hash(rows[0].get("sha256")) and
              staged._file_sha(path) == rows[0]["sha256"], "offline_helper_unbound")
        payload["checks"][str(path)] = rows[0]["sha256"]
        payload["metadata_path"] = str(path)
    return [binding["layout"]["python_exe"], "-I", "-B", "-c", _BOOTSTRAP,
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
            "probe" if probe else "offline" if offline else "engine", *map(str, arguments)]


def runtime_environment(binding, inherited, task_environment=None):
    """Use only OS essentials plus explicit client-validated QF task values."""
    env = {key: value for key, value in inherited.items() if key.upper() in
           {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"}}
    for key, value in (task_environment or {}).items():
        _need(key.startswith("QF_") and isinstance(value, str), "unapproved_task_environment")
        env[key] = value
    workspace = PureWindowsPath(binding["workspace"])
    for key, suffix in (("TEMP", "temp"), ("TMP", "temp"), ("HOME", "home"),
                        ("USERPROFILE", "home"), ("APPDATA", "home/roaming"),
                        ("LOCALAPPDATA", "home/local")):
        env[key] = str(workspace / suffix)
    env["PATH"] = str(PureWindowsPath(binding["layout"]["python_exe"]).parent)
    return env
