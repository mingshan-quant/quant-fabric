"""Single-file Linux exchange; caller owns the maintenance/restart fence.

New additive modules and complete old code custody must already be installed
and hash-qualified. This primitive does not install files or change Registry.
"""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys

OLD_POLICY = "11_packages/research_supply/economic-loop-c01-governed-successor-07/policy.json"
OLD_POLICY_SHA = "7b50c3dc83e1cb8ff8ac1425a2e27a5696f664e9f0d36cc0ec43a9e3c7f379bc"


def checked(path, expected):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError("physical_bounded_file_required")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("exchange_preimage_mismatch:" + str(path))
    return raw


def exchange(root, staged, *, live_sha256, staged_sha256, registry_sha256):
    """Reverse with identical paths and swapped code hashes under the SAME fence.

No active new policy may exist at either exchange. A post-rename fsync failure
may mean the exchange happened: inspect both hashes before any recovery call.
No multi-file or non-atomic fallback is provided.
"""
    root, staged = Path(root), Path(staged)
    live = root / "10_scripts/research_development_supply.py"
    checked(live, live_sha256)
    checked(staged, staged_sha256)
    registry = json.loads(checked(root / "09_configs/research_programs_v1.json", registry_sha256))
    current = registry.get("development_supply") or {}
    if current.get("enabled") is True:
        if {k: current.get(k) for k in ("path", "sha256")} != {"path": OLD_POLICY, "sha256": OLD_POLICY_SHA}:
            raise ValueError("active_new_policy_blocks_code_exchange")
        checked(root / OLD_POLICY, OLD_POLICY_SHA)
    if live == staged or live.stat().st_ino == staged.stat().st_ino and live.stat().st_dev == staged.stat().st_dev:
        raise ValueError("distinct_code_files_required")
    if live.stat().st_dev != staged.stat().st_dev:
        raise ValueError("same_filesystem_required")
    if sys.platform != "linux":
        raise RuntimeError("linux_renameat2_required")
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise RuntimeError("atomic_exchange_unavailable_no_sequential_fallback")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(live), -100, os.fsencode(staged), 2) != 0:
        raise OSError(ctypes.get_errno(), "atomic supply exchange")
    for parent in {live.parent, staged.parent}:
        fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return {"exchanged": True, "rollback": "swap hash arguments; fresh consumers required"}
