"""Offline fault injection. Never mount, rename, mutate Registry or dispatch."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent / "versioned-integration"
sys.path.insert(0, str(CANDIDATE / "10_scripts"))
COUNTERS = {"write": 0, "network": 0, "process": 0}


def audit(event, args):
    kind = None
    if event.startswith("socket."):
        kind = "network"
    elif event in {"subprocess.Popen", "os.system", "os.fork", "os.forkpty", "os.exec", "os.posix_spawn"}:
        kind = "process"
    elif event == "open":
        _, mode, flags = args
        if (mode and any(x in mode for x in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            kind = "write"
    elif event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink", "os.chmod", "os.chown", "os.utime", "os.truncate", "sqlite3.connect"}:
        kind = "write"
    if kind:
        COUNTERS[kind] += 1
        raise RuntimeError("offline review: " + kind)


sys.addaudithook(audit)
import research_supply_versions as versions
import research_development_supply as supply
import research_proposal_interface as legacy


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


atomic = module("atomic_review", CANDIDATE / "atomic_code_exchange.py")
replay = module("replay_review", CANDIDATE / "replay_frozen07.py")
checks = []
observations = {}


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    checks.append(label)


def rejected(label, action, expected, fragment=None):
    try:
        action()
    except expected as exc:
        check(label, fragment is None or fragment in str(exc))
        return str(exc)
    raise AssertionError("unexpected success: " + label)


manifest = json.loads((CANDIDATE / "frozen-files.json").read_bytes())
before = {r["path"]: hashlib.sha256((CANDIDATE / r["path"]).read_bytes()).hexdigest() for r in manifest["files"]}
base = HERE.parent / "handoff-r9-settlement-20260929/sources"
policy_path = base / versions.POLICY_PATH
policy = json.loads(policy_path.read_bytes())
request = json.loads((policy_path.parent / "requests/001/request.json").read_bytes())
bindings = json.loads((CANDIDATE / "fixtures/bindings.json").read_bytes())
new_policy = {**policy, **bindings, "policy_id": "independent-version-probe"}
new_policy.pop("operational_allocation")
observations_for_model = [o for o in request["task"]["params"]["input_artifact"]["observations"] if o.get("kind") != "frozen_material_projection"]
for key in ("consumer_version", "material_contract"):
    for value in (None, {}, False, []):
        wrong = {**new_policy, key: value}
        with patch.object(legacy, "build_request") as fallback:
            rejected("reject malformed " + key + ":" + repr(value),
                lambda: supply._proposal_interface(wrong, CANDIDATE).build_request(CANDIDATE, wrong, 1, request["context"], observations_for_model),
                (versions.VersionDrift, legacy.InterfaceDrift))
            check("no legacy fallback for " + key + ":" + repr(value), not fallback.called)
for key in ("consumer_version", "material_contract"):
    missing = copy.deepcopy(new_policy)
    missing.pop(key)
    rejected("reject missing " + key, lambda: supply._proposal_interface(missing, CANDIDATE), versions.VersionDrift)
old = module("genuinely_loaded_old_supply", CANDIDATE / "reference-old07/10_scripts/research_development_supply.py")
with patch.dict(sys.modules, {"research_development_supply": old}):
    rejected("genuine old loaded module cannot satisfy new descriptor",
        lambda: versions.verify_current(CANDIDATE, new_policy), versions.VersionDrift, "current_loaded_identity")
rejected("missing canonical replay closure is explicit",
    lambda: replay.require_replay_sources(json.loads((CANDIDATE / "reference-old07/snapshot.json").read_bytes())),
    versions.VersionDrift, "missing_replay_sources:active_root_contract.py,canonical_delivery_registry.py")

# Simulate byte preimages and syscall outcomes only. No filesystem exchange.
root = Path("/review-virtual-root")
live = root / "10_scripts/research_development_supply.py"
staged = root / "staging/research_development_supply.py"
registry_path = root / "09_configs/research_programs_v1.json"
old_bytes, new_bytes = b"OLD_CODE", b"NEW_CODE"
sha = lambda raw: hashlib.sha256(raw).hexdigest()
registry = json.dumps({"development_supply": {"enabled": False}}).encode()
state = {live: old_bytes, staged: new_bytes, registry_path: registry}
behavior = {"rename_fails": True, "fsync_fails": False}
rename_calls, opens = [], []


def checked(path, expected):
    value = state[Path(path)]
    if sha(value) != expected:
        raise ValueError("exchange_preimage_mismatch:" + str(path))
    return value


class Rename:
    def __call__(self, firstfd, first, secondfd, second, flags):
        check("Linux RENAME_EXCHANGE flags", (firstfd, secondfd, flags) == (-100, -100, 2))
        rename_calls.append((os.fsdecode(first), os.fsdecode(second)))
        if behavior["rename_fails"]:
            return -1
        first, second = Path(os.fsdecode(first)), Path(os.fsdecode(second))
        state[first], state[second] = state[second], state[first]
        return 0


def fsync(fd):
    if behavior["fsync_fails"]:
        raise OSError(5, "injected post-exchange fsync failure")


def open_dir(path, flags):
    opens.append({"path": str(path), "flags": flags})
    return 90


stats = {live: SimpleNamespace(st_ino=1, st_dev=10), staged: SimpleNamespace(st_ino=2, st_dev=10)}
kwargs = {"live_sha256": sha(old_bytes), "staged_sha256": sha(new_bytes), "registry_sha256": sha(registry)}
with patch.object(atomic, "checked", side_effect=checked), patch.object(Path, "stat", lambda self, **kw: stats[self]), patch.object(atomic.sys, "platform", "linux"), patch.object(atomic.ctypes, "CDLL", return_value=SimpleNamespace(renameat2=Rename())), patch.object(atomic.ctypes, "get_errno", return_value=5), patch.object(atomic.os, "open", side_effect=open_dir), patch.object(atomic.os, "fsync", side_effect=fsync), patch.object(atomic.os, "close"):
    rejected("preimage failure before syscall", lambda: atomic.exchange(root, staged, **{**kwargs, "live_sha256": "0" * 64}), ValueError)
    check("preimage failure leaves both images and no syscall", state[live] == old_bytes and state[staged] == new_bytes and not rename_calls)
    rejected("rename failure propagates", lambda: atomic.exchange(root, staged, **kwargs), OSError)
    check("failed rename leaves both images", state[live] == old_bytes and state[staged] == new_bytes)
    behavior.update(rename_fails=False, fsync_fails=True)
    rejected("post-exchange fsync failure propagates", lambda: atomic.exchange(root, staged, **kwargs), OSError)
    check("fsync exception does not imply unswapped state", state[live] == new_bytes and state[staged] == old_bytes)
    calls = len(rename_calls)
    rejected("blind forward retry stops on preimages", lambda: atomic.exchange(root, staged, **kwargs), ValueError)
    check("blind retry does not exchange again", len(rename_calls) == calls)
    behavior["fsync_fails"] = False
    result = atomic.exchange(root, staged, **{**kwargs, "live_sha256": sha(new_bytes), "staged_sha256": sha(old_bytes)})
    check("reverse with inspected swapped hashes restores exact bytes", result["exchanged"] and state[live] == old_bytes and state[staged] == new_bytes)
    active_registry = json.dumps({"development_supply": {"enabled": True, "path": "new-policy.json", "sha256": "a" * 64}}).encode()
    state[registry_path] = active_registry
    calls = len(rename_calls)
    rejected("new active policy blocks exchange and rollback", lambda: atomic.exchange(root, staged, **{**kwargs, "registry_sha256": sha(active_registry)}), ValueError, "active_new_policy_blocks_code_exchange")
    check("active policy rejection leaves images untouched", len(rename_calls) == calls and state[live] == old_bytes)
observations["atomic_exchange"] = {"rename_calls": len(rename_calls), "open_paths": opens,
    "kernel_syscalls_run": False, "linux_forward_restore": "NOT_RUN",
    "content_fsync_by_primitive": "NONE_OBSERVED_ONLY_PARENT_DIRECTORIES"}

check("old07 policy raw hash unchanged", hashlib.sha256(policy_path.read_bytes()).hexdigest() == versions.POLICY_SHA)
after = {r["path"]: hashlib.sha256((CANDIDATE / r["path"]).read_bytes()).hexdigest() for r in manifest["files"]}
check("all frozen candidate files unchanged", before == after)
check("no side-effect attempt", not any(COUNTERS.values()))
print(json.dumps({"status": "LOCAL_DETERMINISTIC_REVIEW_NOT_LINUX_ACCEPTANCE",
    "checks_passed": len(checks), "checks": checks, "observations": observations,
    "counters": COUNTERS, "unchanged": True, "late_ingress": "API_HANDLER_NOT_IN_FROZEN_BUNDLE_NOT_TESTED"},
    ensure_ascii=False, indent=2))
