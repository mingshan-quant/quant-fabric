"""Reachability report: which tracked files a live entry point can reach (#1190).

Edges come from Python imports, path literals, bare file names and quoted class names
(a config that loads a strategy by class), matched against
both the physical path and the old name in deploy/layout_map.json. A path that matches more
than one file links to all of them, so a mistake keeps a file rather than drops it.

Roots, in order of strength:
- live: .github/workflows, deploy/, the root entry files, and files whose manifest
  entry names a consumer; a test reached from CI stays a test;
- manual: other tools/ scripts with a __main__ entry;
- test: tests/**/test_*.py and conftest.py.

Every file gets the strongest root that reaches it, or "none". Hub and Mini still
install files that no in-repo record lists (#1190 item 2), so "none" is a cleanup
lead, not proof. Report only: the exit code is 0 unless the input is invalid.

--paths gives the stage-B first screen (#1220): one row per tracked path with its sha256,
class (reached, unreached, undecided), one route from an entry, readers, importing tests,
manifest entry, gaps and the money, recovery or licence rows a person must read.
"""
import argparse, ast, json, re, subprocess, sys
from collections import defaultdict
from pathlib import Path

LAYOUT = "deploy/layout_map.json"
MANIFESTS = ("tools/repository_checks/path_manifest.json", "judge/path_manifest.json")
TEXT = (".py", ".sh", ".yml", ".yaml", ".json", ".md", ".service", ".conf", ".toml",
        ".txt", ".env", ".sql", ".cfg", ".ini", "")
TOKEN = re.compile(r"[A-Za-z0-9_.\-/]*[A-Za-z0-9_\-]/[A-Za-z0-9_.\-/]+")
FILENAME = re.compile(r"(?<![\w./-])[A-Za-z0-9_][A-Za-z0-9_.\-]*\.(?:py|json|sh|md|ya?ml|sql|toml|txt|conf|service)\b")
STRENGTH = ("live", "manual", "test")
LOADER = re.compile(r"\b(?:glob|rglob|iterdir|listdir|scandir|walk)\(")
QUOTED_NAME = re.compile(r"""["']([A-Za-z_][A-Za-z0-9_]{5,})["']""")  # a class loaded by name


def tracked(root, commit):
    out = subprocess.run(["git", "-C", str(root), "ls-tree", "-rz", "--name-only", commit],
                         capture_output=True, check=True).stdout.decode()
    return sorted(p for p in out.split("\0") if p)


def blob(root, commit, path):
    return subprocess.run(["git", "-C", str(root), "show", f"{commit}:{path}"],
                          capture_output=True, check=True).stdout


class Index:
    def __init__(self, files, renames):
        self.names = defaultdict(set)      # any known name -> physical files
        self.modules = defaultdict(set)    # dotted suffix -> physical files
        self.dirs = defaultdict(set)       # directory name -> physical files under it
        for f in files:
            for name in {f, renames.get(f, f)}:
                self.names[name].add(f)
                parts = name.split("/")
                for i in range(1, len(parts)):
                    self.dirs["/".join(parts[:i])].add(f)
                if name.endswith(".py"):
                    mod = name[:-3].split("/")
                    if mod[-1] == "__init__":
                        mod = mod[:-1]
                    for i in range(len(mod)):
                        self.modules[".".join(mod[i:])].add(f)
        self.base = defaultdict(set)       # file name -> files, for Path(...) / "x.py"
        for name, owners in list(self.names.items()):
            self.base[name.rsplit("/", 1)[-1]] |= owners
        self.suffix = defaultdict(set)     # trailing two-or-more components -> files
        for name, owners in list(self.names.items()):
            parts = name.split("/")
            for i in range(1, len(parts) - 1):
                self.suffix["/".join(parts[i:])] |= owners

    def path(self, token, from_code):
        token = token.strip("./").rstrip("/")
        hit = self.names.get(token) or self.suffix.get(token)
        if hit:
            return hit
        # A directory only counts from code or config with at least two components:
        # a handbook naming qf/ does not install all of qf/.
        if from_code and token.count("/") >= 1:
            return self.dirs.get(token, set())
        return set()

    def named(self, value):
        """Files a string names outright: no directory expansion."""
        value = value.strip("./")
        if "/" in value:
            return self.names.get(value) or self.suffix.get(value, set())
        return self.base.get(value, set())

    def literal(self, value):
        """A quoted file name or a joined Path chain like ("hub", "x.py")."""
        if "/" in value:
            return self.path(value, True)
        if re.fullmatch(r"[A-Za-z0-9_.\-]+\.[A-Za-z0-9]{1,8}", value):
            return self.base.get(value, set())
        return set()

    def module(self, name):
        found = set()
        while name:
            found |= self.modules.get(name, set())
            if found:
                return found
            name = name.rpartition(".")[0]
        return found


def chain(node):
    """String parts of a Path(...) / "a" / "b" expression, in order."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return chain(node.left) + chain(node.right)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    return []


def imports(source):
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return set(), set(), False
    names, literals, main = set(), set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.update(f"{node.module}.{a.name}" for a in node.names)
            names.add(node.module)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            parts = chain(node)
            for i in range(len(parts)):
                literals.add("/".join(parts[i:]))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            literals.add(node.value)
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+", node.value):
                names.add(node.value)          # importlib / runpy by dotted name
        elif (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)
              and node.left.id == "__name__"):
            main = True
    return names, literals, main


def graph(root, commit="HEAD"):
    """Files, edges, roots and per-kind closures at one commit."""
    root = Path(root)
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", commit + "^{commit}"],
                            capture_output=True, text=True, check=True).stdout.strip()
    files = tracked(root, commit)
    present = set(files)
    renames = {}
    if LAYOUT in present:
        layout = json.loads(blob(root, commit, LAYOUT))
        renames = {r["to"]: r["from"] for r in layout["rules"] if r["to"] in present}
    index = Index(files, renames)
    edges, mains, literals_of, opaque, loaders = {}, set(), {}, set(), set()
    imported = defaultdict(set)    # import edges only: what a test actually executes
    defined, quoted = defaultdict(set), {}   # class name -> files; strings each file holds
    for f in files:
        if not f.endswith(TEXT) or f == LAYOUT:
            edges[f] = set()
            opaque.add(f)
            continue
        raw = blob(root, commit, f)
        if b"\0" in raw[:8192]:
            edges[f] = set()
            opaque.add(f)
            continue
        text = raw.decode("utf-8", "replace")
        code = not f.endswith(".md")
        out = set()
        if f.endswith(".py"):
            names, literals, main = imports(text)
            literals_of[f] = literals
            if LOADER.search(text):
                loaders.add(f)
            if not (names or literals or main) and text.strip():
                try:
                    ast.parse(text)
                except (SyntaxError, ValueError):
                    opaque.add(f)
            quoted[f] = literals
            try:
                classes_in = [n.name for n in ast.parse(text).body if isinstance(n, ast.ClassDef)]
            except (SyntaxError, ValueError):
                classes_in = []
            for name in classes_in:
                if len(name) >= 6:              # shorter names are too common to prove a load
                    defined[name].add(f)
            if main:
                mains.add(f)
            for name in names:
                imported[f] |= index.module(name)
            out |= imported[f]
            for value in literals:
                hit = index.literal(value)
                out |= hit
                # A file that names a .py file outright usually runs or loads it: a test
                # runs the script, a module execs a source it reads by its exact name.
                imported[f] |= {t for t in index.named(value) if t.endswith(".py")} - {f}
        if code and not f.endswith(".py"):
            quoted[f] = set(QUOTED_NAME.findall(text))
        for token in TOKEN.findall(text):
            out |= index.path(token, code)
            if f.startswith("tests/"):
                imported[f] |= {t for t in index.named(token) if t.endswith(".py")}
        for name in FILENAME.findall(text):      # "matches x_v1.schema.json" in a docstring
            out |= index.base.get(name, set())
        out.discard(f)
        edges[f] = out
    # A config or module can load a strategy or model by its class name alone (#1333):
    # freqtrade's "strategy": "QFFrozen4hPaper" never names the module that defines it.
    for f, values in quoted.items():
        for value in values & defined.keys():
            edges[f] |= defined[value] - {f}
    consumers = set()
    for manifest in (m for m in MANIFESTS if m in present):
        for entry in json.loads(blob(root, commit, manifest)).get("entries", []):
            if entry.get("consumer"):
                consumers |= index.path(entry["path"], True) | index.names.get(entry["path"], set())
    roots = {
        "live": {f for f in files if f.startswith((".github/workflows/", "deploy/")) or "/" not in f}
        | consumers,
        "manual": {f for f in mains if f.startswith("tools/")},
        "test": {f for f in files if f.startswith("tests/")
                 and Path(f).name.startswith(("test_", "conftest")) and f.endswith(".py")},
    }

    def closure(start, skip=()):
        seen, stack = set(start), list(start)
        while stack:
            for nxt in edges[stack.pop()]:
                if nxt not in seen and not nxt.startswith(skip):
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    # CI runs tests, but a test is never what Hub or Mini executes.
    reach = {kind: closure(roots[kind], () if kind == "test" else ("tests/",)) for kind in STRENGTH}
    kind_of = {f: next((k for k in STRENGTH if f in reach[k]), "none") for f in files}
    return {"commit": commit, "files": files, "edges": edges, "roots": roots, "reach": reach,
            "kind_of": kind_of, "closure": closure, "literals": literals_of, "opaque": opaque,
            "manifests": {m: json.loads(blob(root, commit, m)) for m in MANIFESTS if m in present},
            "renames": renames, "loaders": loaders, "imported": imported, "root": root}


def report(root, commit="HEAD"):
    g = graph(root, commit)
    files, roots, reach, kind_of, closure = g["files"], g["roots"], g["reach"], g["kind_of"], g["closure"]
    active = reach["live"] | reach["manual"]
    dead_tests = sorted(t for t in roots["test"]
                        if not (closure({t}) - {t}) & (active - roots["test"]))
    counts = defaultdict(int)
    for kind in kind_of.values():
        counts[kind] += 1
    return {
        "schema": "qf.reachability.v1", "commit": g["commit"], "files": len(files),
        "counts": {k: counts[k] for k in (*STRENGTH, "none")},
        "unreached": sorted(f for f, k in kind_of.items() if k == "none"),
        "test_only": sorted(f for f, k in kind_of.items() if k == "test" and not f.startswith("tests/")),
        "tests_without_active_target": dead_tests,
    }


# Stage-B first screen (#1220, #1334 V3 section 3). Machine evidence only: a person still
# reads every row outside class "reached" and every money, recovery or licence row.
CONTENT_ROOTS = ("qf/", "deploy/", "tests/", "docs/", "tools/", ".github/")
MANUAL = (("money", ("qf/execution/", "executor/", "qf/runtime/hub/", "runtime/hub/", "qf/risk/")),
          ("recovery", ("deploy/", "qf/runtime/mini/backup", "tools/repository_layout.py")),
          ("licence", ("third_party/",)))


def _manifest_entry(manifests, names):
    best = None
    for doc in manifests.values():
        for entry in doc.get("entries", []):
            name = entry.get("path", "")
            prefix = name if name.endswith("/") else name + "/"
            if any(path == name or path.startswith(prefix) for path in names):
                if best is None or len(name) > len(best.get("path", "")):
                    best = entry
    return best


def inventory(root, commit="HEAD"):
    """One row per tracked path; row count equals the tracked-file count."""
    import hashlib
    g = graph(root, commit)
    files, edges, roots, reach, kind_of = g["files"], g["edges"], g["roots"], g["reach"], g["kind_of"]
    readers = defaultdict(set)
    for f, outs in edges.items():
        for t in outs:
            readers[t].add(f)
    # One shortest route from the strongest root kind, so a reviewer sees why a path is kept.
    via = {}
    for kind in STRENGTH:
        skip = () if kind == "test" else ("tests/",)
        frontier = sorted(roots[kind])
        for f in frontier:
            via.setdefault(f, (kind, f, 0))
        while frontier:
            nxt = []
            for f in frontier:
                for t in sorted(edges[f]):
                    if t not in via and not t.startswith(skip):
                        via[t] = (kind, via[f][1], via[f][2] + 1)
                        nxt.append(t)
            frontier = nxt
    tests_of = defaultdict(set)    # tests that import the file, directly or through imports
    for t in sorted(roots["test"]):
        seen, stack = {t}, [t]
        while stack:
            for nxt in g["imported"].get(stack.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
                    tests_of[nxt].add(t)
    active = reach["live"] | reach["manual"]
    loaded_dirs = set()            # directory names an active file lists or globs at run time
    for f in active & g["loaders"]:
        for value in g["literals"].get(f, ()):
            if re.fullmatch(r"[A-Za-z0-9_.\-]+", value) and "." not in value:
                loaded_dirs.add(value)
    rows, counts, by_root = [], defaultdict(int), defaultdict(lambda: defaultdict(int))
    for f in files:
        raw = blob(g["root"], g["commit"], f)
        kind = kind_of[f]
        gaps = []
        if kind == "none":
            # Imports are matched by name, so only data files can hide behind a directory scan.
            dynamic = [] if f.endswith(".py") else [d for d in f.split("/")[:-1] if d in loaded_dirs]
            undecided = f in g["opaque"] or bool(dynamic)
            cls = "undecided" if undecided else "unreached"
            if dynamic:
                gaps.append("directory_named_in_code:" + "/".join(dynamic))
            if f in g["opaque"]:
                gaps.append("not_parsed")
        else:
            cls = "reached"
        if kind == "test" and not f.startswith("tests/"):
            gaps.append("test_only")
        if f.endswith(".py") and not f.startswith("tests/") and kind in ("live", "manual") \
                and not tests_of.get(f):
            gaps.append("no_test")
        if f in roots["test"] and not (g["closure"]({f}) - {f}) & (active - roots["test"]):
            gaps.append("test_without_active_target")
        entry = _manifest_entry(g["manifests"], {f, g["renames"].get(f, f)})
        if entry is None:
            gaps.append("no_manifest_entry")
        manual = [name for name, prefixes in MANUAL if f.startswith(prefixes)]
        if Path(f).name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
            manual.append("licence")
        top = next((r for r in CONTENT_ROOTS if f.startswith(r)), "root_file" if "/" not in f
                   else "old_root:" + f.split("/")[0])
        kind_via = via.get(f)
        rows.append({
            "path": f, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "root": top,
            "class": cls, "reach": kind,
            "entry": None if kind_via is None else {"kind": kind_via[0], "root": kind_via[1],
                                                    "hops": kind_via[2]},
            "readers": len(readers[f]), "reader_sample": sorted(readers[f])[:5],
            "tests": len(tests_of.get(f, ())), "test_sample": sorted(tests_of.get(f, ()))[:3],
            "manifest": None if entry is None else {k: entry.get(k) for k in ("path", "goal", "owner",
                                                                               "status", "consumer")},
            "manual_review": sorted(set(manual)), "gaps": gaps,
        })
        counts[cls] += 1
        by_root[top][cls] += 1
    if len(rows) != len(files) or sum(counts.values()) != len(files):
        raise ValueError("inventory_not_conserved")
    return {
        "schema": "qf.first-screen.v1", "commit": g["commit"], "files": len(files),
        "classes": {c: counts[c] for c in ("reached", "unreached", "undecided")},
        "by_root": {r: dict(v) for r, v in sorted(by_root.items())},
        "manual_review": sum(1 for r in rows if r["manual_review"] or r["class"] != "reached"),
        "not_measured": "hosted full-suite coverage (waits for CI quota, #1244)",
        "paths": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".")
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--paths", action="store_true", help="stage-B first screen: one row per path")
    args = parser.parse_args(argv)
    try:
        result = (inventory if args.paths else report)(args.root, args.commit)
    except (subprocess.CalledProcessError, ValueError, KeyError) as exc:
        print(f"reachability_input_error: {type(exc).__name__}", file=sys.stderr)
        return 2
    json.dump(result, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
