#!/usr/bin/env python3
"""Reproduce R53 in a new directory from verified Git blobs; never trades.

Use an existing local quant-fabric checkout containing the frozen commit, or
the original verified source snapshot. No network, credentials or production
paths are used. The output directory must not already exist.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


BASE = Path(__file__).resolve().parent
REF = "3be0d1262476d83b2d4b90a40edfdbec31de5a44"


def blob_id(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def main():
    if sys.flags.optimize:
        raise SystemExit("Run without -O/PYTHONOPTIMIZE: the frozen diagnostic uses assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--checkout", type=Path)
    source.add_argument("--source-snapshot", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.output_dir:
        work = args.output_dir.resolve()
        work.mkdir(parents=True, exist_ok=False)
    else:
        work = Path(tempfile.mkdtemp(prefix="quant-fabric-r53-"))
    groups = [
        ("execution_sources", "source_manifest.json", "sha"),
        ("statistics_sources", "manifest.json", "git_blob_sha1"),
    ]
    verified = []
    for directory, manifest, key in groups:
        manifest_path = BASE / directory / manifest
        data = json.loads(manifest_path.read_text())
        rows = data if isinstance(data, list) else data["files"]
        destination = work / directory
        destination.mkdir()
        shutil.copyfile(manifest_path, destination / manifest)
        for row in rows:
            relative = Path(row["path"])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Non-relative source path in manifest")
            if args.checkout:
                raw = subprocess.run(
                    ["git", "-C", str(args.checkout.resolve()), "cat-file", "blob",
                     REF + ":" + relative.as_posix()],
                    check=True, capture_output=True,
                ).stdout
            else:
                raw = (args.source_snapshot.resolve() / directory / relative).read_bytes()
            if blob_id(raw) != row[key]:
                raise ValueError("Frozen source mismatch: " + str(relative))
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(raw)
        verified.append({"group": directory, "files": len(rows)})
    for name in ("execution_repro.py", "selection_bias_experiment.py"):
        shutil.copyfile(BASE / name, work / name)
    execution = subprocess.run(
        [sys.executable, "-E", str(work / "execution_repro.py")],
        check=True, capture_output=True, text=True,
    )
    (work / "execution_repro_output.json").write_text(execution.stdout)
    statistics = subprocess.run(
        [sys.executable, "-E", str(work / "selection_bias_experiment.py"), "--output",
         str(work / "selection_bias_results.json")],
        check=True, capture_output=True, text=True,
    )
    (work / "selection_bias_stdout.txt").write_text(statistics.stdout)
    pbo = subprocess.run(
        [sys.executable, "-E", str(work / "statistics_sources/tools/research_pbo.py"),
         str(work / "pbo_synthetic_input.json"), "--partitions", "8"],
        check=True, capture_output=True, text=True,
    )
    (work / "pbo_cli_output.json").write_text(pbo.stdout)
    original = json.loads((BASE / "execution_repro_output.json").read_text())
    actual = json.loads(execution.stdout)
    if original != actual:
        raise ValueError("Execution diagnostic differs from recorded result")
    original = json.loads((BASE / "selection_bias_results.json").read_text())
    actual = json.loads((work / "selection_bias_results.json").read_text())
    environments = {"recorded": original.pop("environment"), "current": actual.pop("environment")}
    for result in (original, actual):
        result["frozen_repo_pbo_execution"].pop("input_path", None)
    if original != actual:
        raise ValueError("Synthetic diagnostic differs from recorded result")
    cli_result = json.loads(pbo.stdout)
    columns = json.loads((work / "pbo_synthetic_input.json").read_text())["columns"]
    if cli_result.pop("columns") != columns:
        raise ValueError("PBO CLI changed column identity")
    if cli_result != actual["frozen_repo_pbo_execution"]["output"]:
        raise ValueError("PBO CLI differs from the frozen function result")
    report = {"source_ref": REF, "output_dir": str(work), "verified_sources": verified,
              "execution_checks": 11, "recorded_results_match": True,
              "pbo_cli_matches_function": True, "environments": environments,
              "production_execution": False}
    (work / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
