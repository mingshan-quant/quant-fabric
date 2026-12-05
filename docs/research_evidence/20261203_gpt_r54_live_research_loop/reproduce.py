"""Re-run R54 evidence from pinned Git objects or hash-checked local snapshots.

Only reads repository objects, writes an isolated temporary directory, and runs
the three offline probes. It does not use credentials, production files,
network calls, a trading client, or the mutable repository working tree.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
FROZEN = "25b0892a8f83fc2995da01687f7d5190e7de3a33"


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--repo-root", type=Path)
    source.add_argument("--snapshot-root", type=Path)
    args = parser.parse_args()
    records = json.loads((HERE / "reproduction_sources.json").read_text())
    if records["frozen_commit"] != FROZEN:
        raise ValueError("unexpected_frozen_commit")
    with tempfile.TemporaryDirectory(prefix="quant_fabric_r54_") as name:
        target = Path(name)
        for row in records["files"]:
            path = row["repo_path"]
            if args.repo_root:
                raw = subprocess.run(
                    ["git", "-C", str(args.repo_root.resolve()), "show", FROZEN + ":" + path],
                    check=True, capture_output=True,
                ).stdout
            else:
                raw = (args.snapshot_root.resolve() / row["snapshot_path"]).read_bytes()
            if blob(raw) != row["git_blob_sha1"]:
                raise ValueError("frozen_git_blob_mismatch:" + path)
            destination = target / row["snapshot_path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
        for filename in ("feedback_source_git_manifest.json", "position_replay.py",
                         "feedback_probe.py", "supply_probe.py"):
            shutil.copyfile(HERE / filename, target / filename)
        completed = []
        for script in ("position_replay.py", "feedback_probe.py", "supply_probe.py"):
            run = subprocess.run([sys.executable, str(target / script)],
                                 cwd=target, capture_output=True, text=True)
            print(run.stdout, end="")
            print(run.stderr, end="", file=sys.stderr)
            if run.returncode:
                raise SystemExit(run.returncode)
            completed.append(script)
        print(json.dumps({"frozen_commit": FROZEN,
                          "verified_materializations": len(records["files"]),
                          "completed_offline_probes": completed,
                          "live_evidence": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
