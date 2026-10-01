"""Build an additive evidence candidate against the exact installed v1 guard.

No qualification override, cleanup, network access, or D73 dependency.
"""

import argparse
import difflib
import hashlib
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "hub-fresh-20260929/7-pre_mutation_consumer_proof.py"
SOURCE_SHA256 = "21462bcf9f703388bbf06d9fb8ec5355348aab8cb0ff8635487ec3355649f2a0"
HUB_SOURCE = "/opt/quant-fabric/10_scripts/pre_mutation_consumer_proof.py"
CANDIDATE = HERE / "legacy_pre_mutation_consumer_proof_candidate.py"
PATCH = HERE / "legacy-uv-reference-evidence.patch"

# These are complete document pins, not permission-bearing field-name rules.
EVIDENCE_FUNCTION = r'''
def _old_uv_reference_evidence(target, record, root):
    """Type observed literals without inferring what an application reads.

    This function never changes the consumer sets, unknowns, or safe decision.
    A historical manifest can still be consumed by a live restore operation.
    """
    mission = root / "04_reports" / "CODEX-QUANT-ROOT-ASCENT-20260909"
    targets = {mission / "hermes-upgrade" / "cache",
               mission / "integrated-20260912" / "hermes-upgrade" / "cache"}
    if target not in targets:
        return None
    pins = {
        "7748ec0880e34428f7371fc0d1d7db3aa8723db88c79c66eb67e3221d88e5951": (
            "INVENTORY_LITERAL", ("/selected_paths/*/*/path",)),
        "860e0bb4d0932ef54125c81a5c5d9178602f7dfa885f82a8568d280afef22967": (
            "HARDLINK_OBSERVATION_LITERAL", ("/resource_graph/cross_bucket_hardlink_edges/*/a",)),
        "48a07a8c83e2bd6f1aa3502e8bc4761bd82c41c8995a7898431fb3dba4748628": (
            "COMPLETED_PURGE_RECEIPT_LITERAL", ("/items/*/original_cache",)),
        "2374fb6bd0a93ff75f107efaa3785ccb1ab70a7b09639393232ef19076d405a6": (
            "COMPLETED_OPERATION_LITERAL", ("/groups/*/targets/*",)),
        "fe4f1fd17c6de31153d051ffdbca0345129bd3057ab1f10471d1d36ffd863644": (
            "RECOVERY_MANIFEST_LITERAL", ("/group/targets/*", "/items/*/path")),
        "1a4c24ce6b66b724b112307e825a2cafb30cff5806e01ab2572c03bbfacc7307": (
            "EMBEDDED_PURGE_RECEIPT_LITERAL", (
                "/registry-charges-readback.json/value/capacity~1cache-archive-purge-receipt.json/items/*/original_cache",)),
        "c90213b9754918465e28f9e202c5540a9ee298bf081efbf495046d953754150c": (
            "INVENTORY_LITERAL", ("/largest/*/1", "/symlinks/*/path", "/symlinks/*/target", "/buckets/*")),
    }
    result = {
        "path": record["path"], "sha256": record["sha256"],
        "origins": sorted(set(record.get("origins", []) + [record["origin"]])),
        "kind": "UNCLASSIFIED_TEXT_REFERENCE",
        "dependency_status": "UNKNOWN_READER_BEHAVIOR",
        "retirement_qualified": False, "blocks_mutation": True,
    }
    pin = record["sha256"]
    if pin not in pins or hashlib.sha256(record["text"].encode("utf-8")).hexdigest() != pin:
        return result
    kind, patterns = pins[pin]
    patterns = [tuple(pattern.split("/")[1:]) for pattern in patterns]
    matches = []
    counts = {}
    member_names = 0

    def add_match(parts):
        pattern = next((p for p in patterns if len(p) == len(parts)
                        and all(a == "*" or a == b for a, b in zip(p, parts))), None)
        if pattern is None:
            return False
        matches.append("/" + "/".join(parts))
        key = "/" + "/".join(pattern)
        counts[key] = counts.get(key, 0) + 1
        return True

    try:
        data = json.loads(record["text"])
        stack = [((), data)]
        nodes = 0
        while stack:
            parts, value = stack.pop()
            nodes += 1
            if nodes > 200000 or len(parts) > 128:
                return result
            if isinstance(value, dict):
                for key, child in value.items():
                    child_parts = parts + (key.replace("~", "~0").replace("/", "~1"),)
                    if str(target) in key:
                        if not add_match(child_parts):
                            return result
                        member_names += 1
                    stack.append((child_parts, child))
            elif isinstance(value, list):
                stack.extend((parts + (str(i),), child) for i, child in enumerate(value))
            elif isinstance(value, str) and _path_mentions(target, value):
                if not add_match(parts):
                    return result
    except (ValueError, TypeError, RecursionError):
        return result
    if not matches:
        return result
    result.update({
        "kind": kind, "literal_count": len(matches),
        "member_name_count": member_names,
        "field_counts": dict(sorted(counts.items())),
        "pointers_sha256": _json_digest(sorted(matches)),
        "pointer_samples": sorted(matches)[:2],
    })
    if kind == "RECOVERY_MANIFEST_LITERAL":
        result["dependency_status"] = "UNKNOWN_READER_AND_RESTORE_OBLIGATION"
    return result


'''


def build():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("installed guard source pin mismatch")
    original = raw.decode("utf-8")
    candidate = original
    replacements = [
        ("    if key in records:\n        return\n",
         "    if key in records:\n"
         "        origins = records[key].setdefault(\"origins\", [records[key][\"origin\"]])\n"
         "        if origin not in origins:\n            origins.append(origin)\n        return\n"),
        ('records[key] = {"path": path, "text": text, "sha256": digest, "origin": origin}',
         'records[key] = {"path": path, "text": text, "sha256": digest, "origin": origin, "origins": [origin]}'),
        ('"origin": record["origin"], "text": record["text"]}',
         '"origin": record["origin"], "origins": sorted(set(record.get("origins", []) + [record["origin"]])), "text": record["text"]}'),
        ('generation = _json_digest([{"path": x["path"], "sha256": x["sha256"]} for x in controls])',
         'generation = _json_digest([{"path": x["path"], "sha256": x["sha256"], "origins": x["origins"]} for x in controls])'),
        ('def prove_before_mutate(path, operation, root=ROOT, classification="UNKNOWN", declared_role="cleanup_target"):',
         EVIDENCE_FUNCTION + 'def prove_before_mutate(path, operation, root=ROOT, classification="UNKNOWN", declared_role="cleanup_target"):'),
        ('    text_refs = []\n    import_refs = []',
         '    text_refs = []\n    reference_evidence = []\n    import_refs = []'),
        ('        if _path_mentions(path, record["text"]):\n            text_refs.append(record["path"])',
         '        if _path_mentions(path, record["text"]):\n            text_refs.append(record["path"])\n'
         '            evidence = _old_uv_reference_evidence(path, record, root)\n'
         '            if evidence is not None:\n                reference_evidence.append(evidence)'),
        ('"origin": x["origin"]} for x in surface["files"]]',
         '"origin": x["origin"], "origins": sorted(set(x.get("origins", []) + [x["origin"]]))} for x in surface["files"]]'),
        ('        "consumers": consumers,\n',
         '        "consumers": consumers,\n        "reference_evidence": reference_evidence,\n'),
    ]
    for before, after in replacements:
        if candidate.count(before) != 1:
            raise ValueError("source anchor is not unique: " + before[:80])
        candidate = candidate.replace(before, after, 1)
    compile(candidate, str(CANDIDATE), "exec")
    patch = "".join(difflib.unified_diff(
        original.splitlines(keepends=True), candidate.splitlines(keepends=True),
        fromfile="a/10_scripts/pre_mutation_consumer_proof.py",
        tofile="b/10_scripts/pre_mutation_consumer_proof.py"))
    return candidate, patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    candidate, patch = build()
    if args.write:
        for path, text in ((CANDIDATE, candidate), (PATCH, patch)):
            if path.is_symlink():
                raise ValueError("refusing symlink output")
            path.write_text(text, encoding="utf-8")
    else:
        assert CANDIDATE.read_text() == candidate
        assert PATCH.read_text() == patch
    print("source=" + SOURCE_SHA256)
    print("candidate=" + hashlib.sha256(candidate.encode()).hexdigest())
    print("patch=" + hashlib.sha256(patch.encode()).hexdigest())


if __name__ == "__main__":
    main()
