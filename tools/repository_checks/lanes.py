"""Check repository lanes and test mirrors on a named Git tree. No imports from the project."""
import argparse
import json
from pathlib import PurePosixPath as Path
import subprocess
import tomllib


def git(*args):
    return subprocess.check_output(["git", *args])


def paths(ref):
    raw = git("ls-tree", "-rz", "--name-only", ref)
    return {s.decode() for s in raw.split(b"\0") if s}


def verified_inputs(ref, spec, base_spec, prior, files, moves):
    """A registered build directory is closed. Only its complete original blobs qualify."""
    plans = spec.get("build_inputs", {})
    base = base_spec.get("build_inputs", {})
    if base and plans != base:
        raise ValueError("build input registration changed")
    pending = spec.get("build_input_sources", {})
    if not set(pending.values()) <= spec["retiring"].keys():
        raise ValueError("only retiring lanes can supply build inputs")
    if not pending.keys() <= plans.keys():
        raise ValueError("unknown build input directory")
    registered = {}
    for directory, members in plans.items():
        top, slash, group = directory.partition("/")
        if (top not in spec["lanes"] or not group or Path(group).name != group
                or group in (".", "..") or not members):
            raise ValueError("invalid build input directory")
        source = pending.get(directory)
        if not source and directory not in base:
            raise ValueError("register inputs before moving")
        root = source or directory
        selected = {p for p in files if p.startswith((root + "/", directory + "/"))}
        expected = {}
        for filename, (installed, oid) in members.items():
            if (not installed or Path(installed).name != installed or installed in (".", "..")
                    or filename != (installed if Path(installed).suffix else installed + ".txt")):
                raise ValueError("invalid build input name")
            if source:
                path = "/".join((source, group, installed))
                if path not in prior:
                    raise ValueError("input missing at base")
            else:
                path = directory + "/" + filename
            expected[path] = ("100644", oid)
        if len(members) != len(expected) or selected != expected.keys():
            raise ValueError("incomplete or additional build input")
        if any(r["from"] in selected or r["to"] in selected for r in moves):
            raise ValueError("build inputs must have a single physical location")
        actual = {}
        for row in git("ls-tree", "-rz", ref, "--", root).split(b"\0"):
            if row:
                info, path = row.decode().split("\t", 1)
                mode, kind, oid = info.split()
                actual[path] = (mode, oid)
        if actual != expected:
            raise ValueError("build input mode or bytes changed")
        if not source:
            for filename in members:
                registered[directory + "/" + filename] = Path(filename).suffix
    return registered


def outside(files, spec, prior, registered=None):
    invalid = set()
    for name in files:
        top, slash, _ = name.partition("/")
        if not slash:
            if name not in spec["root"] and not (name in spec.get("retiring_root", []) and name in prior):
                invalid.add(name)
            continue
        lane = spec["lanes"].get(top)
        if lane is None and name in prior:
            lane = spec.get("retiring", {}).get(top)
        p = Path(name)
        types = lane["types"] if lane else ()
        if registered and name in registered:
            types = (registered[name],)
        if (p.suffix or p.name) not in types:
            invalid.add(name)
    return invalid


def unmatched(files):
    out = {}
    for path in files:
        if not path.startswith("tests/unit/"):
            continue
        p = Path(path)
        if p.suffix != ".py" or not (p.stem.startswith("test_") or p.stem.endswith("_test")):
            continue
        module = p.stem[5:] if p.stem.startswith("test_") else p.stem[:-5]
        dest = Path("qf", *p.parts[2:-1], module)
        targets = (str(dest) + ".py", str(dest / "__init__.py"))
        if not any(t in files for t in targets):
            out[path] = targets[0]
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("check", choices=("layout", "mirrors"))
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--base", help="during migration reject newly introduced violations")
    args = parser.parse_args()
    files = paths(args.ref)
    prior = paths(args.base) if args.base else files
    if args.check == "layout":
        spec = tomllib.loads(git("show", args.ref + ":layout.toml").decode())
        base_spec = (tomllib.loads(git("show", args.base + ":layout.toml").decode())
                     if args.base and "layout.toml" in prior else spec)
        mapping = "deploy/layout_map.json"
        moves = json.loads(git("show", args.ref + ":" + mapping).decode())["rules"] if mapping in files else []
        try:
            registered = verified_inputs(args.ref, spec, base_spec, prior, files, moves)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            print("layout.toml", error)
            return 1
        errors = outside(files, spec, prior, registered)
        if mapping in files:
            destinations = [r["to"] for r in moves]
            if not destinations or len(set(destinations)) != len(destinations):
                errors.add(mapping)
            errors.update(set(destinations) - files)
            errors.update(outside(destinations, spec, prior, registered))
            print("deploy map destinations", len(destinations))
        if args.base and "layout.toml" in prior:
            errors |= outside(files - prior, base_spec, prior, registered)
            additions = {k.split("/")[0] for k in files} - {k.split("/")[0] for k in prior}
            errors.update(additions)
            for table in ("lanes", "retiring", "root", "retiring_root"):
                if set(spec[table]) - set(base_spec[table]):
                    errors.add("layout.toml")
    else:
        missing = unmatched(files)
        errors = set(missing)
        print("unmatched total", len(missing))
    print(args.check, "tracked", len(files), "violations", len(errors))
    for name in sorted(errors):
        print(repr(name))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
