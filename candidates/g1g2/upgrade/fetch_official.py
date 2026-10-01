"""Bounded public-source retrieval only; no SSH, install, or Hermes execution."""
import ast
import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request

B = Path(__file__).resolve().parent
OLD = "345cd2b057a452236de401d3534b8502a7465e8d"
NEW = "f97608f178d1ffeca59860195ab7da295f7c8e5f"
TAG = "v2026.9.24"
API = "https://api.github.com/repos/NousResearch/hermes-agent"
RAW = "https://raw.githubusercontent.com/NousResearch/hermes-agent"
OLD_SOURCE = B.parents[1] / "economic-loop-ascent-20260919/hermes-upgrade/candidate"
FILES = (
    "pyproject.toml", "uv.lock", "hermes_cli/__init__.py",
    "hermes_state.py", "hermes_state_common.py", "hermes_state_schema.py",
    "hermes_state_fts.py", "hermes_state_guard.py", "hermes_state_wal.py",
    "hermes_cli/subcommands/gateway.py", "hermes_cli/resource_limits.py",
    "hermes_cli/update_cmd.py", "hermes_cli/update_cmd_git.py",
    "hermes_cli/update_cmd_deps.py", "hermes_cli/update_cmd_config.py",
    "gateway/run.py", "gateway/config.py", "gateway/platforms/base.py",
    "gateway/platforms/qqbot/__init__.py", "gateway/platforms/qqbot/adapter.py",
    "gateway/platforms/qqbot/constants.py", "gateway/platforms/qqbot/utils.py",
    "gateway/cgroup_cleanup.py", "gateway/agent_cache_pressure.py",
    "cron/jobs.py", "cron/executions.py", "cron/scheduler.py",
    "cron/scheduler_script.py", "cron/scheduler_detached_worker.py",
    "tools/approval.py", "tools/approval_detection.py",
    "website/docs/getting-started/updating.md",
    "tests/gateway/test_qqbot.py", "tests/gateway/test_qqbot_scope_paths.py",
    "tests/gateway/test_qqbot_credential_isolation.py",
)


def fetch(url, cap=2_000_000):
    request = urllib.request.Request(url, headers={
        "User-Agent": "quant-fabric-scoped-upgrade-source-review",
        "Cache-Control": "no-cache", "Accept": "application/vnd.github+json"
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        if not response.url.startswith((API + "/", RAW + "/")):
            raise ValueError("Nonofficial redirect refused")
        raw = response.read(cap + 1)
        if len(raw) > cap:
            raise ValueError("Public file exceeds read cap")
        return raw, {"url": url, "resolved_url": response.url,
                     "http_date": response.headers.get("Date"),
                     "etag": response.headers.get("ETag"),
                     "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def write_once(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("Existing evidence differs: " + str(path))
    else:
        with path.open("xb") as handle:
            handle.write(raw)


def main():
    if (B / "official-evidence.json").exists():
        raise SystemExit("Evidence already exists; retain it. Explicitly select a new observation for refresh.")
    out = {"observed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
           "scope": "public source only", "production_mutated": False,
           "old_commit": OLD, "target_commit": NEW, "sources": {}, "files": {}}
    def api(name, endpoint):
        raw, receipt = fetch(API + endpoint)
        out["sources"][name] = receipt
        return json.loads(raw)
    release = api("latest_release", "/releases/latest")
    if release["tag_name"] != TAG or release["draft"] or release["prerelease"]:
        raise RuntimeError("Latest stable moved; inspect before selecting a candidate")
    ref = api("tag_ref", "/git/ref/tags/" + TAG)
    if ref["object"]["type"] != "tag":
        raise RuntimeError("Expected annotated tag")
    tag = api("annotated_tag", "/git/tags/" + ref["object"]["sha"])
    if tag["object"] != {"sha": NEW, "type": "commit", "url": API + "/git/commits/" + NEW}:
        raise RuntimeError("Peeled tag differs from candidate")
    commit = api("commit", "/git/commits/" + NEW)
    out["release"] = {k: release[k] for k in (
        "id", "tag_name", "name", "html_url", "published_at", "updated_at",
        "draft", "prerelease", "immutable", "target_commitish")}
    out["tag"] = tag
    out["commit"] = {k: commit[k] for k in ("sha", "tree", "parents", "message", "verification")}
    out["release_notes_summary"] = (
        "Rollup patch; full curated notes deferred to 0.22.0. Notes describe the "
        "0.21.4-to-0.21.5 window, not this host's full 0.21.3-to-0.21.5 migration."
    )
    head = subprocess.check_output(["git", "-C", str(OLD_SOURCE), "rev-parse", "HEAD"], text=True).strip()
    if head != OLD:
        raise RuntimeError("Local immutable baseline checkout moved")
    total = 0
    for name in FILES:
        old = subprocess.run(["git", "-C", str(OLD_SOURCE), "show", OLD + ":" + name], capture_output=True)
        if old.returncode:
            if name == "cron/executions.py":
                continue
            raise RuntimeError("Missing baseline file: " + name)
        if len(old.stdout) > 2_000_000:
            raise RuntimeError("Baseline file exceeds cap")
        payload, receipt = fetch(API + "/contents/" + name + "?ref=" + NEW, cap=3_000_000)
        content = json.loads(payload)
        if content.get("encoding") != "base64" or content.get("size", 2_000_001) > 2_000_000:
            raise RuntimeError("Unexpected public source encoding or size")
        raw = base64.b64decode(content["content"])
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if blob != content["sha"]:
            raise RuntimeError("Git blob identity mismatch")
        receipt.update({"api_response_sha256": receipt["sha256"],
                        "sha256": hashlib.sha256(raw).hexdigest(),
                        "bytes": len(raw), "git_blob_sha": blob,
                        "canonical_source_url": RAW + "/" + NEW + "/" + name})
        total += len(raw) + len(old.stdout)
        if total > 10_000_000:
            raise RuntimeError("Aggregate source cap reached")
        if name.endswith(".py"):
            ast.parse(raw, filename=name, feature_version=(3, 11))
        write_once(B / "sources/old" / name, old.stdout)
        write_once(B / "sources/new" / name, raw)
        out["files"][name] = {"new": receipt, "old": {
            "commit": OLD, "bytes": len(old.stdout),
            "sha256": hashlib.sha256(old.stdout).hexdigest()}, "changed": old.stdout != raw}
        print(json.dumps({"file": name, "changed": old.stdout != raw}), flush=True)
    out["downloaded_and_baseline_bytes"] = total
    write_once(B / "official-evidence.json", (json.dumps(out, indent=2) + "\n").encode())
    print(json.dumps({"tag": TAG, "commit": NEW, "files": len(out["files"]), "total_bytes": total}))


if __name__ == "__main__":
    main()
