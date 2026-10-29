"""Build the exact Mini source closure from one Git commit; never adopt it."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

HELPERS = {"closed_jobs_v1.py", "cost_quote_units_v2.py", "cost_quote_window_v2.py",
           "l0_downstream_selector_v2.py", "l0_pair_selector_v1.py", "l0_refinement_v1.py",
           "l0_run_files_v1.py", "l0_vectorized_v1.py", "node_installation_v1.json", "node_runtime_v1.py"}


def build(repo, commit, output):
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("mini_fixed_commit_required")
    repo, output = Path(repo), Path(output)
    if output.exists():
        raise ValueError("mini_build_output_must_be_new")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), "--no-replace-objects", *args], timeout=10)
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("mini_commit_object_required")
    policy = json.loads(git("show", commit + ":producer/node_installation_v1.json"))
    names = policy["source_files"]
    if type(names) is not list or len(names) != len(set(names)) or not 1 <= len(names) <= 128:
        raise ValueError("mini_source_file_set")
    files = {}
    for name in names:
        path = Path(name)
        allowed = (name.startswith("core/producer/") and len(path.parts) == 3 and path.suffix == ".py"
                   or name.startswith("core/dashboard/") and len(path.parts) == 3 and path.suffix == ".py"
                   or name == "core/runner/research_item.py" or name == "PIPELINE.md"
                   or name == "adapters/macos/run_local_factory.py"
                   or path.parent.as_posix() == "producer" and path.name in HELPERS)
        if not allowed or path.is_absolute() or ".." in path.parts:
            raise ValueError("mini_source_boundary")
        row = git("ls-tree", "-z", commit, "--", name).split(b"\0")
        if len(row) != 2 or not row[0].startswith((b"100644 blob ", b"100755 blob ")):
            raise ValueError("mini_regular_git_source")
        raw = git("show", commit + ":" + name)
        if not 0 < len(raw) <= 262144:
            raise ValueError("mini_source_byte_bound")
        target = name.removeprefix("core/") if name.startswith("core/") else "dashboard/PIPELINE.md" if name == "PIPELINE.md" else name
        if target in files:
            raise ValueError("mini_source_target_collision")
        files[target] = raw
    required = {"producer/loop.py", "runner/research_item.py", "producer/runtime_context_v1.py",
                "producer/analysis_gate_v1.py", "producer/public_market_proxy_v1.py", "adapters/macos/run_local_factory.py"}
    if not required <= set(files):
        raise ValueError("mini_runtime_dependency_missing")
    manifest = {"schema_version": 1, "source_commit": commit,
                "kind": "MINI_LOCAL_RESEARCH_CANDIDATE_NOT_ADOPTED",
                "files": {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                          for name, raw in sorted(files.items())}}
    output.mkdir(parents=True)
    for name, raw in files.items():
        target = output/name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    encoded = (json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
    (output/"NODE_SOURCE_MANIFEST.json").write_bytes(encoded)
    return {"state": "BUILT_NOT_STARTED", "source_commit": commit, "files": len(files),
            "source_manifest_sha256": hashlib.sha256(encoded).hexdigest(), "output": str(output)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_root, args.source_commit, args.output), sort_keys=True))
