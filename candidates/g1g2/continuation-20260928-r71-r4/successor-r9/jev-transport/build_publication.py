#!/usr/bin/env python3
"""Create a small, deterministic original-evidence archive from explicit sources."""

from contextlib import ExitStack
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path, PurePosixPath
import socket
import subprocess
import sys
import tarfile
from unittest import mock


ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent
NAME = "jev-original-evidence-v1"
MAX_ARCHIVE_BYTES = 100_000
PREFIX = bytes((97, 112, 105, 107, 101, 121, 95))
SOURCES = (
    "jev-adoption/RECEIVED.md",
    "jev-adoption/ACTUAL_PROGRESS.md",
    "jev-adoption/frozen-runtime-v1.tar.gz",
    "jev-adoption/frozen-runtime-v1.manifest.json",
    "jev-adoption/comparison-results-v1.tar.gz",
    "jev-adoption/reviewed-runtime-r2.tar.gz",
    "jev-adoption/run_frozen_comparison.py",
    "jev-transport/jev_transport.py",
    "jev-transport/test_jev_transport.py",
    "jev-transport/test_runner.py",
    "jev-transport/runner-review-receipt.json",
    "jev-evaluation-review/actual-readout.md",
    "jev-evaluation-review/summary.json",
    "jev-evaluation-review/fixtures.v1.json",
    "jev-evaluation-review/build_requests.py",
    "jev-evaluation-review/scorer.py",
    "jev-evaluation-review/requests-calibration-v1/manifest.json",
    "jev-evaluation-review/requests-heldout-v1/manifest.json",
)
DEDUPLICATED = {
    "jev-transport/jev_transport.py": ("jev-adoption/frozen-runtime-v1.tar.gz", "jev_transport.py"),
    "jev-transport/test_jev_transport.py": ("jev-adoption/frozen-runtime-v1.tar.gz", "test_jev_transport.py"),
    "jev-transport/test_runner.py": ("jev-adoption/reviewed-runtime-r2.tar.gz", "test_runner.py"),
    "jev-adoption/run_frozen_comparison.py": ("jev-adoption/reviewed-runtime-r2.tar.gz", "run_frozen_comparison_r2.py"),
}
REFERENCES = {
    "jev-adoption/SOP-2.15.fresh.md": None,
    "jev-adoption/official-api.md": "https://docs.typesafe.ai/api.md",
    "jev-adoption/official-models.md": "https://docs.typesafe.ai/models.md",
    "jev-adoption/official-SKILL.md": "https://raw.githubusercontent.com/typesafe-ai/skills/main/skills/typesafe-ai/SKILL.md",
}
PINS = {
    "jev-adoption/frozen-runtime-v1.tar.gz": "4e8a79935e4a4140b649d28f04ba8c46600055459978ec48cd1afef504f59e94",
    "jev-adoption/comparison-results-v1.tar.gz": "85c09769877e8fc8aee3903d26628f640f94f7703f8773488d52a48b55e2f712",
    "jev-adoption/reviewed-runtime-r2.tar.gz": "bcf0f49249b6dc7bdfe5b3e882cfcc52d881794be82befdd132c49659b514d78",
    "jev-adoption/run_frozen_comparison.py": "d970d8d62c3f3527c632a6a943845e1a8dd2fd5e6050ecaebc35d80133e9555f",
    "jev-transport/jev_transport.py": "7686fb939597b2f981e1cd39a04317268ac929b45b262bd400713cb66c7f4dc2",
    "jev-transport/test_jev_transport.py": "b6f2178d93b2ce40ad39273a895f4bfe52b138c8c6ab4e4396f7be810d34221f",
    "jev-transport/test_runner.py": "d42ba1544b9225be365e1274be5cebff94dc56a4b4a754cfae91f74ea037d353",
    "jev-evaluation-review/fixtures.v1.json": "e5c772993bfcda1d643d2da5438ad7cf45af57fd3ec304eaa33eeb59b82a816b",
    "jev-adoption/SOP-2.15.fresh.md": "0182892f5f7d9c8591ef8716a6d0cc0565c863fdb118dae54f44d64ff82d2246",
}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()


def formatted(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode() + b"\n"


def scan(raw):
    require(PREFIX not in raw.lower(), "credential_prefix_scan_failed")
    require(b"-----BEGIN PRIVATE KEY-----" not in raw
            and b"-----BEGIN OPENSSH PRIVATE KEY-----" not in raw
            and b"-----BEGIN RSA PRIVATE KEY-----" not in raw, "private_key_scan_failed")


def safe_name(name):
    path = PurePosixPath(name)
    require(not path.is_absolute() and ".." not in path.parts, "unsafe_member_path")
    forbidden = {"__pycache__", "__MACOSX", ".DS_Store", ".env", "api.key"}
    require(not forbidden.intersection(path.parts), "excluded_member")
    require(path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".pyc",
                                       ".sqlite", ".sqlite3", ".db", ".log"}, "excluded_member")


def members(raw):
    result = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for item in archive:
            safe_name(item.name)
            require(item.isfile() and item.name not in result, "nonregular_or_duplicate_member")
            require(item.size <= 4_000_000 and len(result) < 200, "member_bound")
            content = archive.extractfile(item).read()
            scan(content)
            result[item.name] = content
    require(sum(map(len, result.values())) < 8_000_000, "archive_expansion_bound")
    return result


def describe(name, raw):
    return {"path": name, "bytes": len(raw), "sha256": sha(raw)}


def load_module(name, relative, raw):
    path = BASE / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def check_recompute(payload, nested):
    runtime = nested["jev-adoption/frozen-runtime-v1.tar.gz"]
    results = nested["jev-adoption/comparison-results-v1.tar.gz"]
    r2 = nested["jev-adoption/reviewed-runtime-r2.tar.gz"]
    fixture = json.loads(payload["jev-evaluation-review/fixtures.v1.json"])
    summary = json.loads(payload["jev-evaluation-review/summary.json"])
    receipt = json.loads(payload["jev-transport/runner-review-receipt.json"])
    frozen_manifest = json.loads(payload["jev-adoption/frozen-runtime-v1.manifest.json"])
    require(frozen_manifest["archive_sha256"] == sha(payload["jev-adoption/frozen-runtime-v1.tar.gz"]),
            "frozen_archive_pin")
    require({x["path"] for x in frozen_manifest["files"]} == set(runtime), "frozen_member_set")
    for item in frozen_manifest["files"]:
        require(describe(item["path"], runtime[item["path"]]) == item, "frozen_member_hash")
    require(runtime["jev_transport.py"] == payload["jev-transport/jev_transport.py"]
            and runtime["test_jev_transport.py"] == payload["jev-transport/test_jev_transport.py"],
            "frozen_transport_mismatch")
    for member, source in (
        ("run_frozen_comparison_r2.py", "jev-adoption/run_frozen_comparison.py"),
        ("test_runner.py", "jev-transport/test_runner.py"),
        ("actual-readout.md", "jev-evaluation-review/actual-readout.md"),
        ("comparison-summary.json", "jev-evaluation-review/summary.json"),
    ):
        require(r2[member] == payload[source], "r2_source_mismatch")
    require(receipt["reviewed_source"]["sha256"] == sha(payload["jev-adoption/run_frozen_comparison.py"])
            and receipt["review_tests"]["sha256"] == sha(payload["jev-transport/test_runner.py"])
            and receipt["verification"]["tests_passed"] == 28
            and receipt["verification"]["exit_code"] == 0
            and receipt["official_acceptance"] is False, "review_receipt_mismatch")
    builder = load_module("build_requests", "jev-evaluation-review/build_requests.py",
                          payload["jev-evaluation-review/build_requests.py"])
    scorer = load_module("scorer", "jev-evaluation-review/scorer.py",
                         payload["jev-evaluation-review/scorer.py"])
    request_count = 0
    for split in ("calibration", "heldout"):
        original = runtime["requests/" + split + "/manifest.json"]
        require(original == payload["jev-evaluation-review/requests-" + split + "-v1/manifest.json"],
                "request_manifest_mismatch")
        manifest = json.loads(original)
        require(manifest["source_sha256"] == builder.source_hashes(), "scorer_builder_source_pin")
        expected = {item["qid"]: item for item in manifest["requests"]}
        actual = set()
        for case in fixture["cases"]:
            if case["split"] != split:
                continue
            request = builder.request_for(fixture, case)
            if request is None:
                continue
            qid, raw = request
            item = expected[qid]
            require(raw == runtime["requests/" + split + "/" + item["file"]]
                    and sha(raw) == item["sha256"] and len(raw) == item["bytes"], "request_recompute")
            actual.add(qid)
        require(actual == set(expected), "request_identity_set")
        request_count += len(actual)
    record_names = sorted(n for n in results if n.startswith("runtime-v1/execution-records/"))
    records = [json.loads(results[n]) for n in record_names]
    require(len(records) == request_count == 18, "record_count")
    require(all(r["transport_receipt"]["status"] == "success" for r in records), "live_status")
    predictions, report = scorer.score(fixture, records, "all")
    report_hash = sha(builder.encoded(report) + b"\n")
    require(report_hash == summary["audit"]["score_report_sha256"], "score_recompute_hash")
    require(sha(results["runtime-v1/paid-state-v1/ledger.jsonl"]) == summary["audit"]["ledger_sha256"],
            "ledger_hash")
    heldout = report["splits"]["heldout"]
    require(heldout["jev_raw"]["all_case_yield"]["numerator"] == 11
            and heldout["baseline"]["all_case_yield"]["numerator"] == 9
            and heldout["jev_raw"]["n"] == 12, "summary_recompute")
    account = report["accounting_all_records_including_unknown_and_duplicates"]
    require(account["cost_usd_total"] == summary["operations"]["computed_cost_usd"]
            and account["usage_known_subtotals"]["input_tokens"] == 22697, "accounting_recompute")
    require(len(results) == summary["audit"]["archive_members_verified"] == 40, "result_member_count")
    components = {
        "/comparator_contract/question_template": sha(canonical(fixture["comparator_contract"]["question_template"])),
        "/baseline_specification": sha(canonical(fixture["baseline_specification"])),
    }
    return {
        "request_bytes_recomputed": request_count,
        "original_result_members_verified": len(results),
        "predictions_recomputed": len(predictions),
        "score_report_sha256_recomputed": report_hash,
        "heldout_correct": {"jev": 11, "b1": 9, "denominator": 12},
        "matched_coverage_correct": heldout["matched_coverage"],
        "question_and_baseline_json_pointers_sha256": components,
        "fixture_component_encoding": "sorted compact UTF-8 JSON, no trailing newline",
        "full_report_included": False,
    }


def main():
    output_names = (NAME + ".tar.gz", NAME + ".inventory.json", NAME + ".SHA256SUMS")
    require(all(not (ROOT / name).exists() for name in output_names), "refuse_overwrite_publication")
    snapshot = {}
    for name in (*SOURCES, *REFERENCES):
        path = BASE / name
        require(path.is_file() and not path.is_symlink(), "source_not_regular")
        raw = path.read_bytes()
        scan(raw)
        if name in PINS:
            require(sha(raw) == PINS[name], "source_pin_mismatch")
        snapshot[name] = raw
    payload = {name: snapshot[name] for name in SOURCES}
    nested = {name: members(raw) for name, raw in payload.items() if name.endswith(".tar.gz")}
    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(socket, "create_connection", side_effect=RuntimeError("network_forbidden")))
        stack.enter_context(mock.patch.object(subprocess, "Popen", side_effect=RuntimeError("subprocess_forbidden")))
        verification = check_recompute(payload, nested)
    readme = (ROOT / "publication-README.zh-CN.md").read_bytes()
    scan(readme)
    inventory = {
        "schema": "jev_original_evidence_publication_v1",
        "archive": NAME + ".tar.gz",
        "scope": "SHADOW_ONLY_NO_HARD_GATE",
        "official_acceptance": False,
        "canonical_changes": False,
        "economic_claim": "NONE",
        "packager_api_calls": 0,
        "hub_or_google_access": False,
        "credential_prefix_scan": {"matches": 0, "nested_members_scanned": True, "matching_content_printed": False},
        "original_sources": [dict(describe(n, payload[n]),
                                 archive_locator="::".join(DEDUPLICATED[n]) if n in DEDUPLICATED else n)
                             for n in sorted(payload)],
        "main_observations_not_original_receipts": {
            "source": "jev-adoption/ACTUAL_PROGRESS.md",
            "source_sha256": sha(payload["jev-adoption/ACTUAL_PROGRESS.md"]),
            "reported_r2_replay_time_bjt": "2026-09-29T07:36:41.976199+08:00",
            "reported_reused_by_split": [6, 12],
            "reported_exit_codes": [0, 0],
            "reported_new_paid_attempts": 0,
            "reported_unchanged_ledger_sha256": "1e9aeae8f06cb4e2db10e48b3db5175b56c4b558ded92a42d0b1ce5454064fbd",
            "remote_original_receipt": "jev-adoption-20260929/r2-replay-receipt.json",
            "reported_receipt_sha256": "736e179501e968c6eb9295e5f94efa0ff0c47ff5638a1f8c0ca7a41125e450b0",
            "remote_receipt_bytes_included": False,
            "remote_receipt_independently_verified_here": False,
        },
        "reference_only_not_copied": [dict(describe(n, snapshot[n]), url=REFERENCES[n])
                                    for n in sorted(REFERENCES)],
        "nested_archive_members": {n: [describe(k, v) for k, v in sorted(group.items())]
                                   for n, group in sorted(nested.items())},
        "offline_recompute": verification,
        "publication_readme": describe("README.zh-CN.md", readme),
        "omitted": ["large repeated score report", "databases", "project history",
                    "credentials", "personal billing data", "Mac session logs", "screenshots", "pycache"],
    }
    inventory_raw = formatted(inventory)
    for name, (archive_name, member_name) in DEDUPLICATED.items():
        require(payload[name] == nested[archive_name][member_name], "deduplicated_source_mismatch")
        del payload[name]
    payload["README.zh-CN.md"] = readme
    payload["SOURCE_INVENTORY.json"] = inventory_raw
    payload["SOURCE_SHA256SUMS"] = "".join(sha(raw) + "  " + name + "\n"
                                          for name, raw in sorted(payload.items())).encode()
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", filename="", mtime=0, compresslevel=9) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for name, raw in sorted(payload.items()):
                safe_name(name)
                scan(raw)
                info = tarfile.TarInfo(name)
                info.size, info.mode, info.mtime = len(raw), 0o644, 0
                archive.addfile(info, io.BytesIO(raw))
    archive_raw = buffer.getvalue()
    require(len(archive_raw) <= MAX_ARCHIVE_BYTES, "publication_size_limit")
    require(members(archive_raw) == payload, "outer_archive_roundtrip")
    require(all((BASE / name).read_bytes() == raw for name, raw in snapshot.items()),
            "source_changed_during_packaging")
    sums = (sha(archive_raw) + "  " + output_names[0] + "\n"
            + sha(inventory_raw) + "  " + output_names[1] + "\n"
            + sha(readme) + "  publication-README.zh-CN.md\n").encode()
    for name, raw in zip(output_names, (archive_raw, inventory_raw, sums)):
        with (ROOT / name).open("xb") as target:
            target.write(raw)
    print(json.dumps({"archive": output_names[0], "bytes": len(archive_raw),
                      "sha256": sha(archive_raw), "top_level_file_members": len(payload),
                      "nested_file_members": sum(map(len, nested.values())),
                      "source_bytes_unchanged": True, "credential_prefix_matches": 0,
                      "request_recompute_count": 18, "score_report_hash_matches": True,
                      "api_calls": 0, "official_acceptance": False}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print(json.dumps({"status": "FAILED", "detail": "publication_validation_failed",
                          "matching_content_printed": False}))
        raise SystemExit(2)
