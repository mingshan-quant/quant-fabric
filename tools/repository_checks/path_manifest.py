"""Path manifest check: the manifest is the only admission list for the repo.

Reports, for the current Git tree:
- unlisted: tracked files no manifest entry covers (should be 0);
- dangling: manifest entries whose path no longer exists;
- expired: the manifest's review_by date has passed;
- unreferenced: Python modules whose stem appears in no other tracked file, none of
  whose top-level class names does either (a config can load a strategy by class
  name alone, #1333), and that have no registered outside consumer ("consumer" on
  their manifest entry).

Unreferenced is a cleanup lead, not proof: Hub and Mini run deployed copies under
other paths (cron, systemd, launchd), so check the deployed paths before archiving.
Exit code 1 when unlisted or dangling is non-empty and --strict is given.
"""
import argparse, ast, datetime, json, subprocess, sys
from pathlib import Path


# Both tree generations (DIRECTORY_MAP rule 1): judge/ now, tools/repository_checks/ after the move.
MANIFEST_PATHS = ("judge/path_manifest.json", "tools/repository_checks/path_manifest.json")


def git(root, *args, ok=(0,)):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode not in ok:
        raise RuntimeError(f"git {args[0]} failed: {r.returncode}")
    return r.stdout


def covered(entry_path, files):
    if entry_path.endswith("/"):
        return {f for f in files if f.startswith(entry_path)}
    return {f for f in files if f == entry_path or f.startswith(entry_path + "/")}


def default_manifest(root):
    found = [p for p in MANIFEST_PATHS if (Path(root) / p).is_file()]
    if len(found) != 1:
        raise RuntimeError("expected exactly one path manifest, found: " + (", ".join(found) or "none"))
    return found[0]


def class_names(root, path, revision):
    """Top-level class names of a module; short names are skipped as too common to prove use."""
    text = git(root, "show", "HEAD:" + path) if revision else (Path(root) / path).read_text(errors="replace")
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    return [n.name for n in tree.body if isinstance(n, ast.ClassDef) and len(n.name) >= 6]


def report(root, manifest_path=None, today=None):
    root = Path(root)
    manifest_path = manifest_path or default_manifest(root)
    manifest = json.loads((root / manifest_path).read_text())
    index = root / git(root, "rev-parse", "--git-path", "index").rstrip("\n")
    # The CI compatibility view has a real HEAD but is built without a checkout.
    revision = () if index.is_file() else ("HEAD",)
    tracked = (git(root, "ls-tree", "-rz", "--name-only", *revision, ok=(0, 128))
               if revision else git(root, "ls-files", "-z"))
    files = set(tracked.split("\0")) - {""}
    physical_by_name = {path: path for path in files}
    outside = set()
    if "layout.toml" in files:
        import tomllib
        spec = tomllib.loads((root / "layout.toml").read_text())
        roots = set(spec["root"] + spec["retiring_root"])
        lanes = set(spec["lanes"]) | set(spec["retiring"])
        outside = {f for f in files if (f.split("/")[0] not in lanes if "/" in f else f not in roots)}
    layout_path = root / "deploy/layout_map.json"
    if layout_path.is_file() or manifest_path == MANIFEST_PATHS[1]:
        layout = json.loads(layout_path.read_text())
        if layout.get("schema") != 1 or not layout.get("rules"):
            raise RuntimeError("physical manifest requires the Stage A layout map")
        for rule in layout["rules"]:
            if rule["to"] in files:
                physical_by_name[rule["from"]] = rule["to"]
    seen, dangling = set(), []
    for entry in manifest["entries"]:
        hit = {physical_by_name[name] for name in covered(entry["path"], physical_by_name)}
        if not hit and entry["path"] != ".github":
            dangling.append(entry["path"])
        seen |= hit
    today = today or datetime.date.today()
    expired = datetime.date.fromisoformat(manifest["review_by"]) < today
    unreferenced = []
    external = {physical_by_name.get(e["path"], e["path"]) for e in manifest["entries"] if e.get("consumer")}
    stems = {}
    for f in files:
        if f.endswith(".py") and not Path(f).name.startswith(("test_", "__")):
            stems.setdefault(Path(f).stem, []).append(f)
    def elsewhere(word, paths):
        hits = git(root, "grep", "-l", "-w", "-F", "-e", word, *revision, ok=(0, 1)) if word else ""
        hits = {path.removeprefix("HEAD:") if revision else path for path in hits.splitlines()}
        return bool(hits - set(paths) - {manifest_path})

    for stem, paths in sorted(stems.items()):
        if elsewhere(stem, paths):
            continue
        for p in paths:
            if p in external or any(elsewhere(name, [p]) for name in class_names(root, p, revision)):
                continue
            unreferenced.append(p)
    return dict(schema="qf.path-manifest-report.v0", files=len(files),
                unlisted=sorted((files - seen - {manifest_path}) | outside), dangling=sorted(dangling),
                expired=expired, unreferenced=sorted(unreferenced))


def markdown(r):
    """Weekly cleanup issue body: counts first, then each lead list."""
    lines = [f"路径清单周检：{r['files']} 个文件；未登记 {len(r['unlisted'])}，悬空 {len(r['dangling'])}，"
             f"清单{'已过' if r['expired'] else '未过'}复查期，无引用模块线索 {len(r['unreferenced'])}。", ""]
    for key, title in (("unlisted", "未登记（须补清单或归档）"), ("dangling", "悬空条目（须删条目）"),
                       ("unreferenced", "无引用模块（线索；归档前按 Hub、Mini 的部署路径核 cron、systemd、launchd 调用）")):
        if r[key]:
            lines += [f"**{title}**", *[f"- `{x}`" for x in r[key]], ""]
    lines.append("清理一律以 PR 归档（不硬删），对方家族 GO 后合入。")
    return "\n".join(lines)


def findings(r):
    return bool(r["unlisted"] or r["dangling"] or r["expired"] or r["unreferenced"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--manifest", default=None, help="default: the one manifest under judge/ or tools/repository_checks/")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--markdown", action="store_true", help="print the weekly cleanup issue body")
    a = ap.parse_args()
    r = report(a.root, a.manifest)
    print(markdown(r) if a.markdown else json.dumps(r, ensure_ascii=False, indent=1))
    if a.strict and (r["unlisted"] or r["dangling"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
