"""Path manifest check: the manifest is the only admission list for the repo.

Reports, for the current Git tree:
- unlisted: tracked files no manifest entry covers (should be 0);
- dangling: manifest entries whose path no longer exists;
- expired: the manifest's review_by date has passed;
- unreferenced: Python modules whose stem appears in no other tracked file.

Unreferenced is a cleanup lead, not proof: confirm on Mini/Hub before archiving.
Exit code 1 when unlisted or dangling is non-empty and --strict is given.
"""
import argparse, datetime, json, subprocess, sys
from pathlib import Path


def git(root, *args, ok=(0,)):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode not in ok:
        raise RuntimeError(f"git {args[0]} failed: {r.returncode}")
    return r.stdout


def covered(entry_path, files):
    if entry_path.endswith("/"):
        return {f for f in files if f.startswith(entry_path)}
    return {f for f in files if f == entry_path or f.startswith(entry_path + "/")}


def report(root, manifest_path, today=None):
    root = Path(root)
    manifest = json.loads((root / manifest_path).read_text())
    files = set(git(root, "ls-files").split("\n")) - {""}
    seen, dangling = set(), []
    for entry in manifest["entries"]:
        hit = covered(entry["path"], files)
        if not hit and entry["path"] != ".github":
            dangling.append(entry["path"])
        seen |= hit
    today = today or datetime.date.today()
    expired = datetime.date.fromisoformat(manifest["review_by"]) < today
    unreferenced = []
    stems = {}
    for f in files:
        if f.endswith(".py") and not Path(f).name.startswith(("test_", "__")):
            stems.setdefault(Path(f).stem, []).append(f)
    for stem, paths in sorted(stems.items()):
        hits = set(git(root, "grep", "-l", "-w", "-F", stem, ok=(0, 1)).split("\n")) - {""} if stem else set()
        if not (hits - set(paths)):
            unreferenced.extend(paths)
    return dict(schema="qf.path-manifest-report.v0", files=len(files),
                unlisted=sorted(files - seen - {manifest_path}), dangling=sorted(dangling),
                expired=expired, unreferenced=sorted(unreferenced))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--manifest", default="judge/path_manifest.json")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    r = report(a.root, a.manifest)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if a.strict and (r["unlisted"] or r["dangling"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
