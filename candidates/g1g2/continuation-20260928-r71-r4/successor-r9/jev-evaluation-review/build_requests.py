#!/usr/bin/env python3
"""Offline only: freeze-checked, gold-free Jev request construction."""
import argparse
import hashlib
import json
from pathlib import Path

MODEL = "jev-1.13.0"
MAX_BYTES = 16384
FIXTURE_SHA256 = "e5c772993bfcda1d643d2da5438ad7cf45af57fd3ec304eaa33eeb59b82a816b"
ROOT = Path(__file__).resolve().parent
LABELS = ("ALIGNED", "MISMATCH", "MISSING_CONTEXT")


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def load_fixtures(path):
    raw = Path(path).read_bytes()
    if digest(raw) != FIXTURE_SHA256:
        raise ValueError("fixture freeze mismatch; do not silently relabel or retune v1")
    return json.loads(raw)


def output_path(path):
    result = Path(path).resolve()
    if not result.is_relative_to(ROOT):
        raise ValueError("outputs must stay inside jev-evaluation-review")
    return result


def request_for(fixture, case):
    if case["route"] != "SEMANTIC":
        return None
    state = dict(case["state"])
    state["shared_semantics"] = fixture["shared_semantics"]
    question = fixture["comparator_contract"]["question_template"]
    qid = "q_" + digest(encoded({"state": state, "question": question,
                                "model": MODEL}))[:24]
    body = {"model": MODEL, "state": state, "questions": {qid: question}}
    raw = encoded(body) + b"\n"
    if len(raw) > MAX_BYTES:
        raise ValueError(f"{qid}: {len(raw)} bytes exceeds {MAX_BYTES}; no truncation")
    return qid, raw


def source_hashes():
    return {name: digest((ROOT / name).read_bytes())
            for name in ("build_requests.py", "scorer.py")}


def build(input_path, output_dir, split="all"):
    fixture = load_fixtures(input_path)
    directory = output_path(output_dir)
    if directory.exists():
        raise ValueError("output directory must be new; refuse stale or overwritten requests")
    requests, skipped = [], 0
    for case in fixture["cases"]:
        if split != "all" and case["split"] != split:
            continue
        request = request_for(fixture, case)
        if request is None:
            skipped += 1
        else:
            requests.append(request)
    if len({qid for qid, _ in requests}) != len(requests):
        raise ValueError("duplicate semantic request identity")
    manifest = {
        "schema": "qf_jev_requests_v1", "model": MODEL,
        "fixture_sha256": FIXTURE_SHA256,
        "question_sha256": digest(encoded(fixture["comparator_contract"]["question_template"])),
        "baseline_sha256": digest(encoded(fixture["baseline_specification"])),
        "source_sha256": source_hashes(), "skipped_no_api_count": skipped,
        "requests": [{"qid": qid, "file": f"request_{qid}.json",
                      "sha256": digest(raw), "bytes": len(raw)} for qid, raw in requests],
    }
    directory.mkdir(parents=True)
    for qid, raw in requests:
        (directory / f"request_{qid}.json").write_bytes(raw)
    (directory / "manifest.json").write_bytes(encoded(manifest) + b"\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="frozen fixtures JSON filepath")
    parser.add_argument("--output-dir", required=True, help="new directory inside evaluator directory")
    parser.add_argument("--split", choices=("all", "calibration", "heldout"), default="all")
    args = parser.parse_args()
    try:
        manifest = build(args.input, args.output_dir, args.split)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps({"requests": len(manifest["requests"]),
                      "skipped_no_api": manifest["skipped_no_api_count"],
                      "max_request_bytes": max((x["bytes"] for x in manifest["requests"]), default=0),
                      "question_sha256": manifest["question_sha256"],
                      "baseline_sha256": manifest["baseline_sha256"], "api_calls": 0}, indent=2))


if __name__ == "__main__":
    main()
