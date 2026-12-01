#!/usr/bin/env python3
"""List what a Freqtrade engine upgrade must touch, before anyone rediscovers it.

Read-only. Two parts, both from originals:

1. Repository gates: every non-test line that branches on an engine version
   literal (``== '2026.10'``, ``in ('2026.9', '2026.10')`` ...). Each one is a
   place where a new engine is rejected or silently routed to an old branch.
2. Upstream surface (optional, needs two local Freqtrade source trees):
   the pinned SDK files (``executor.account_native_client``) that changed,
   other upstream files our executor calls into, and dependency pins whose
   major version moved.

Usage:
  python3 tools/engine_upgrade_inventory.py [--new 2026.11]
      [--old-src DIR --new-src DIR]
Exit code 0 always; the JSON on stdout is the inventory.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ("executor", "producer", "core", "runtime", "deploy", "tools")
VERSION = r"2026\.(?:[1-9]|1[0-2])"
LITERAL = re.compile(r"['\"](" + VERSION + r")['\"]")
# A comparison or membership test against a quoted engine version.
BRANCH = re.compile(
    r"(?:==|!=)\s*['\"]" + VERSION + r"['\"]"
    r"|['\"]" + VERSION + r"['\"]\s*(?:==|!=)"
    r"|\bin\s*[\(\[\{][^\)\]\}]*['\"]" + VERSION + r"['\"]")
# Upstream modules reached through the bot/exchange objects but not hash-pinned.
UNPINNED_CALLEES = {
    "price_to_precision": "exchange/exchange_utils.py",
    "amount_to_precision": "exchange/exchange_utils.py",
}


def _python_files(root):
    for top in SCAN:
        base = root / top
        if base.is_dir():
            for path in sorted(base.rglob("*.py")):
                parts = set(path.relative_to(root).parts)
                if not parts & {"tests", "__pycache__"} and path.name != Path(__file__).name:
                    yield path


def repository_gates(root, new_version=None):
    gates, files = [], {}
    for path in _python_files(root):
        rel = str(path.relative_to(root))
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            versions = sorted(set(LITERAL.findall(line)))
            # A comparison, or an acceptance list/map naming two or more engines.
            if not (BRANCH.search(line) or len(versions) >= 2):
                continue
            gates.append(dict(file=rel, line=number, versions=versions,
                              names_new=bool(new_version and new_version in versions),
                              text=line.strip()[:200]))
            files[rel] = files.get(rel, 0) + 1
    return dict(branch_lines=len(gates), files=len(files),
                per_file=dict(sorted(files.items(), key=lambda kv: (-kv[1], kv[0]))),
                open_for_new=None if new_version is None else
                sum(1 for g in gates if not g["names_new"]),
                gates=gates)


def _sha(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def _pins(text):
    pins = {}
    for line in text.splitlines():
        match = re.match(r"\s*([A-Za-z0-9_.\-\[\]]+)\s*==\s*([^;\s]+)", line)
        if match:
            pins[match[1].split("[")[0].lower()] = match[2]
    return pins


def _major(version):
    head = re.match(r"(\d+)", version)
    return int(head[1]) if head else None


def upstream_surface(old_src, new_src, pinned_files):
    old_src, new_src = Path(old_src), Path(new_src)
    pkg_old, pkg_new = old_src / "freqtrade", new_src / "freqtrade"
    pinned = {}
    for rel in sorted(pinned_files):
        a, b = _sha(pkg_old / rel), _sha(pkg_new / rel)
        pinned[rel] = "MISSING" if a is None or b is None else ("CHANGED" if a != b else "same")
    unpinned = {}
    for call, rel in sorted(UNPINNED_CALLEES.items()):
        a, b = _sha(pkg_old / rel), _sha(pkg_new / rel)
        if rel not in pinned_files:
            unpinned.setdefault(rel, {"calls": [], "status": None})
            unpinned[rel]["calls"].append(call)
            unpinned[rel]["status"] = "MISSING" if a is None or b is None else (
                "CHANGED" if a != b else "same")
    deps = []
    old_req, new_req = old_src / "requirements.txt", new_src / "requirements.txt"
    if old_req.exists() and new_req.exists():
        a, b = _pins(old_req.read_text()), _pins(new_req.read_text())
        for name in sorted(set(a) | set(b)):
            if a.get(name) != b.get(name):
                ma, mb = _major(a.get(name) or ""), _major(b.get(name) or "")
                deps.append(dict(name=name, old=a.get(name), new=b.get(name),
                                 major_moved=ma is not None and mb is not None and ma != mb))
    return dict(pinned_sdk=pinned, unpinned_callees=unpinned, dependencies=deps,
                pinned_changed=sorted(k for k, v in pinned.items() if v == "CHANGED"),
                major_moves=[d["name"] for d in deps if d["major_moved"]])


def _pinned_sdk_files(root):
    text = (root / "executor" / "account_native_client.py").read_text()
    # The 2026.10 pin set is the execution surface; read keys without importing.
    return sorted(set(re.findall(r"'((?:exchange|persistence|rpc|strategy)/[a-z_]+\.py|"
                                 r"freqtradebot\.py|wallets\.py|worker\.py)'\s*:\s*'[0-9a-f]{64}'",
                                 text)))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--new", help="engine version being introduced, e.g. 2026.11")
    p.add_argument("--old-src", help="Freqtrade source tree of the running engine")
    p.add_argument("--new-src", help="Freqtrade source tree of the new engine")
    a = p.parse_args(argv)
    root = Path(a.root)
    out = dict(schema="QF_ENGINE_UPGRADE_INVENTORY_V1", new=a.new,
               repository=repository_gates(root, a.new))
    if a.old_src and a.new_src:
        out["upstream"] = upstream_surface(a.old_src, a.new_src, _pinned_sdk_files(root))
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
