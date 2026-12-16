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


def outside(files, spec, prior):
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
        if not lane or (p.suffix or p.name) not in lane["types"]:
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
        errors = outside(files, spec, prior)
        mapping = "deploy/layout_map.json"
        if mapping in files:
            moves = json.loads(git("show", args.ref + ":" + mapping).decode())["rules"]
            destinations = [r["to"] for r in moves]
            if not destinations or len(set(destinations)) != len(destinations):
                errors.add(mapping)
            errors.update(set(destinations) - files)
            errors.update(outside(destinations, spec, prior))
            print("deploy map destinations", len(destinations))
        if args.base and "layout.toml" in prior:
            base_spec = tomllib.loads(git("show", args.base + ":layout.toml").decode())
            errors |= outside(files - prior, base_spec, prior)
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
