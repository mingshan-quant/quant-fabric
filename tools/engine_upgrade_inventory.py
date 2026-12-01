#!/usr/bin/env python3
"""List candidate places a Freqtrade engine upgrade must touch, before anyone rediscovers them.

Read-only and heuristic: the output is a checklist of candidates, never a claim
that a new engine is accepted. Two parts, both from originals:

1. Repository gates (Python AST, so comments are ignored and collections may
   span lines): comparisons against an engine version literal, collections
   (tuple/list/set/dict keys) holding version literals, and membership tests
   against a name bound to such a collection. Other version literals (default
   arguments, engine records) are listed as unclassified candidates. Quoted
   version literals in non-Python configuration are listed as candidates.
   Separately, report literal official image references and bare digests
   also named by an official image in the same scan.
2. Upstream surface (optional, needs both Freqtrade source trees): pinned SDK
   files (``executor.account_native_client``) that changed, unpinned upstream
   files our executor calls into, and every requirements*.txt pin change, with
   files missing on either side reported as UNKNOWN.

Usage:
  python3 tools/engine_upgrade_inventory.py [--new 2026.11]
      [--old-src DIR --new-src DIR]
"""
import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ("executor", "producer", "core", "runtime", "deploy", "tools")
CONFIG_SUFFIXES = (".json", ".toml", ".yaml", ".yml", ".sh", ".cfg", ".ini")
# Freqtrade calendar versions: YYYY.M or YYYY.MM, any year.
ENGINE = re.compile(r"20[0-9]{2}\.(?:1[0-2]|[1-9])")
# Quoted, also inside JSON-encoded strings (\"2026.9\").
QUOTED = re.compile(r"['\"](" + ENGINE.pattern + r")\\?['\"]")
DIGEST = r"sha256:[0-9a-f]{64}"
OFFICIAL_IMAGE = (r"(?:docker\.io/)?freqtradeorg/freqtrade"
                  r"(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?(?:@" + DIGEST + r")?")
IMAGE = re.compile(r"(?<![\w./:@-])(?:" + OFFICIAL_IMAGE + r"|@?" + DIGEST + r")(?![\w./:@-])")
CONFIG_PART = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[#;]|[^"'#;]+|.''')
# Upstream modules reached through the bot/exchange objects but not hash-pinned.
UNPINNED_CALLEES = {
    "price_to_precision": "exchange/exchange_utils.py",
    "amount_to_precision": "exchange/exchange_utils.py",
}
NOT_COVERED = [
    "indirect version tests beyond a name bound to a literal collection in the same file",
    "versions built at runtime (string formatting, arithmetic, values read from files)",
    "unpinned transitive dependencies of the official images",
    "image build profile actually used on each node (pass the matching requirements file)",
]


def _is_engine(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str) \
        and ENGINE.fullmatch(node.value) is not None


def _collection_versions(node):
    """Engine literals held directly by a tuple/list/set/dict (keys) inside node."""
    found = set()
    for sub in ast.walk(node):
        items = sub.keys if isinstance(sub, ast.Dict) else \
            sub.elts if isinstance(sub, (ast.Tuple, ast.List, ast.Set)) else ()
        found.update(e.value for e in items if e is not None and _is_engine(e))
    return found


def _targets(node):
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for t in targets:
        if isinstance(t, ast.Name):
            yield t.id
        elif isinstance(t, ast.Attribute):
            yield t.attr


def _python_files(root):
    for top in SCAN:
        base = root / top
        if base.is_dir():
            for path in sorted(base.rglob("*.py")):
                parts = set(path.relative_to(root).parts)
                if not parts & {"tests", "__pycache__"} and path.name != Path(__file__).name:
                    yield path


def _config_files(root):
    for top in SCAN:
        base = root / top
        if base.is_dir():
            for path in sorted(base.rglob("*")):
                parts = set(path.relative_to(root).parts)
                if path.is_file() and path.suffix in CONFIG_SUFFIXES and not parts & {"tests"}:
                    yield path


def _scan_python(tree):
    """Return {line: (kind, versions)} for one module; first classification wins."""
    collections, hits, covered = {}, {}, set()

    def cover(node):
        covered.update(id(sub) for sub in ast.walk(node) if _is_engine(sub))

    def add(line, kind, versions):
        if line not in hits:
            hits[line] = (kind, set(versions))
        else:
            hits[line][1].update(versions)

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            versions = _collection_versions(node.value)
            if versions:
                for name in _targets(node):
                    collections[name] = versions
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            direct = {s.value for s in sides if _is_engine(s)}
            held = set().union(*(_collection_versions(s) for s in sides
                                 if isinstance(s, (ast.Tuple, ast.List, ast.Set, ast.Dict))))
            named = set()
            if any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                for s in sides:
                    name = s.id if isinstance(s, ast.Name) else \
                        s.attr if isinstance(s, ast.Attribute) else None
                    named |= collections.get(name, set())
            if direct or held:
                add(node.lineno, "compare", direct | held)
                for side in sides:
                    if _is_engine(side) or isinstance(side, (ast.Tuple, ast.List, ast.Set, ast.Dict)):
                        cover(side)
            elif named:
                add(node.lineno, "membership_indirect", named)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Tuple, ast.List, ast.Set, ast.Dict)):
            versions = _collection_versions(node)
            if versions:
                add(node.lineno, "collection", versions)
                items = node.keys if isinstance(node, ast.Dict) else node.elts
                covered.update(id(e) for e in items if e is not None and _is_engine(e))
    for node in ast.walk(tree):
        if _is_engine(node) and id(node) not in covered:
            add(node.lineno, "unclassified", {node.value})
    return hits


def repository_gates(root, new_version=None):
    gates, unparsed, files, scanned = [], [], {}, 0
    images = set()
    for path in _python_files(root):
        rel = str(path.relative_to(root))
        text = path.read_text(errors="replace")
        scanned += 1
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            unparsed.append(dict(file=rel, error=str(exc)))
            continue
        lines = text.splitlines()
        nonliteral = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr)
                      for part in node.values}
        nonliteral.update(id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in nonliteral and IMAGE.fullmatch(node.value)):
                images.add((rel, node.lineno, node.value))
        for number, (kind, versions) in sorted(_scan_python(tree).items()):
            gates.append(dict(file=rel, line=number, kind=kind, versions=sorted(versions),
                              mentions_target=bool(new_version and new_version in versions),
                              text=lines[number - 1].strip()[:200] if number <= len(lines) else ""))
            if kind != "unclassified":
                files[rel] = files.get(rel, 0) + 1
    config = []
    for path in _config_files(root):
        rel = str(path.relative_to(root))
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            versions = sorted(set(QUOTED.findall(line)))
            if versions:
                config.append(dict(file=rel, line=number, versions=versions, text=line.strip()[:200]))
            if path.suffix != ".json":
                markers = "#;" if path.suffix in (".cfg", ".ini") else "#"
                for part in CONFIG_PART.finditer(line):
                    if part[0] in markers:
                        line = line[:part.start()]
                        break
            images.update((rel, number, match[0]) for match in IMAGE.finditer(line))
    # A bare Docker ID alone does not identify its repository.
    official_digests = {image.rsplit("@", 1)[1] for _, _, image in images
                        if "/" in image and "@" in image}
    image_candidates = [dict(file=file, line=line, image=image) for file, line, image in sorted(images)
                        if "/" in image or image.lstrip("@") in official_digests]
    branches = [g for g in gates if g["kind"] != "unclassified"]
    kinds = {}
    for g in gates:
        kinds[g["kind"]] = kinds.get(g["kind"], 0) + 1
    return dict(
        scope=dict(directories=list(SCAN), python_files=scanned, unparsed=unparsed,
                   config_suffixes=list(CONFIG_SUFFIXES), not_covered=NOT_COVERED),
        branch_lines=len(branches), files=len(files), by_kind=kinds,
        per_file=dict(sorted(files.items(), key=lambda kv: (-kv[1], kv[0]))),
        # Lines that never name the target. Naming it is not acceptance either
        # (``v != '2026.11'`` names it and still rejects it): both are review candidates.
        candidates_without_target_literal=None if new_version is None else
        sum(1 for g in branches if not g["mentions_target"]),
        gates=gates, config_candidates=config, image_candidates=image_candidates)


def _sha(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except (FileNotFoundError, IsADirectoryError):
        return None


def _status(a, b):
    return "UNKNOWN" if a is None or b is None else ("CHANGED" if a != b else "same")


def _requirements(text):
    """Every requirement line as name -> specifier (markers kept); other lines kept verbatim."""
    specs, other = {}, set()
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.\-]*)(?:\[[^\]]*\])?\s*(.*)", line)
        if match is None or line.startswith("-") or "://" in line:
            other.add(line)
            continue
        specs[match[1].lower().replace("_", "-")] = re.sub(r"\s+", "", match[2])
    return specs, other


def _exact(spec):
    match = re.fullmatch(r"==([^,;]+)(?:;.*)?", spec or "")
    return match[1] if match else None


def _major(version):
    head = re.match(r"(\d+)", version or "")
    return int(head[1]) if head else None


def upstream_surface(old_src, new_src, pinned_files):
    old_src, new_src = Path(old_src), Path(new_src)
    for tree in (old_src, new_src):
        if not (tree / "freqtrade").is_dir():
            raise ValueError("freqtrade_source_tree_required:" + str(tree))
    pkg_old, pkg_new = old_src / "freqtrade", new_src / "freqtrade"
    pinned = {rel: _status(_sha(pkg_old / rel), _sha(pkg_new / rel)) for rel in sorted(pinned_files)}
    unpinned = {}
    for call, rel in sorted(UNPINNED_CALLEES.items()):
        if rel not in pinned_files:
            entry = unpinned.setdefault(rel, {"calls": [], "status": None})
            entry["calls"].append(call)
            entry["status"] = _status(_sha(pkg_old / rel), _sha(pkg_new / rel))
    requirements, deps, unparsed = {}, [], []
    names = sorted({p.name for t in (old_src, new_src) for p in t.glob("requirements*.txt")})
    for name in names:
        a_path, b_path = old_src / name, new_src / name
        if not (a_path.is_file() and b_path.is_file()):
            requirements[name] = "UNKNOWN"
            continue
        raw_a, raw_b = a_path.read_bytes(), b_path.read_bytes()
        if raw_a == raw_b:
            requirements[name] = "same"
            continue
        # Bytes decide CHANGED; the parsed detail below may still be incomplete.
        requirements[name] = "CHANGED"
        (a, other_a), (b, other_b) = (_requirements(raw_a.decode(errors="replace")),
                                      _requirements(raw_b.decode(errors="replace")))
        changed = [n for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)]
        for n in changed:
            ea, eb = _exact(a.get(n)), _exact(b.get(n))
            ma, mb = _major(ea), _major(eb)
            deps.append(dict(file=name, name=n, old=a.get(n), new=b.get(n),
                             exact_pins=ea is not None and eb is not None,
                             # None: a range or a one-sided change, not classified.
                             major_moved=(ma != mb) if ma is not None and mb is not None else None))
        lines = sorted(other_a ^ other_b)
        if lines or not changed:
            unparsed.append(dict(file=name, lines=lines,
                                 note="changed lines outside parsed requirements" if lines else
                                 "bytes differ with no requirement change parsed (comments/format?)"))
    if not names:
        requirements["requirements*.txt"] = "UNKNOWN"
    return dict(pinned_sdk=pinned, unpinned_callees=unpinned, requirements_files=requirements,
                dependencies=deps, requirements_unparsed_changes=unparsed,
                pinned_changed=sorted(k for k, v in pinned.items() if v == "CHANGED"),
                unknown=sorted([k for k, v in pinned.items() if v == "UNKNOWN"]
                               + [k for k, v in unpinned.items() if v["status"] == "UNKNOWN"]
                               + [k for k, v in requirements.items() if v == "UNKNOWN"]),
                major_moves=sorted({d["name"] for d in deps if d["major_moved"]}))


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
    if bool(a.old_src) != bool(a.new_src):
        p.error("--old-src and --new-src must be given together")
    if a.new and not ENGINE.fullmatch(a.new):
        p.error("--new must look like YYYY.M")
    root = Path(a.root)
    out = dict(schema="QF_ENGINE_UPGRADE_INVENTORY_V2", heuristic=True, new=a.new,
               repository=repository_gates(root, a.new))
    out["upstream"] = upstream_surface(a.old_src, a.new_src, _pinned_sdk_files(root)) \
        if a.old_src else "NOT_REQUESTED"
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
