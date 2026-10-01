"""Freeze local helper inventory, not a runtime/acceptance receipt."""
import ast
import json
from pathlib import Path

from artifact_rebind_template import sha
from fixture_inputs import HERE, inputs
from research_development_materializer import encoded


def main():
    tests = json.loads((HERE/"test-results.json").read_bytes())
    if not tests["passed"]:
        raise ValueError("builder_tests_not_passing")
    files = []
    for p in sorted(HERE.iterdir()):
        if p.name in {"delivery-manifest.json"} or not p.is_file():
            continue
        raw = p.read_bytes()
        if p.suffix == ".py":
            ast.parse(raw,filename=str(p))
        files.append({"path":p.name,"sha256":sha(raw),"bytes":len(raw)})
    manifest = {"schema_version":"local_helper_builder_delivery_v1",
        "scope":"CONTINUATION-01/supply-materializer", "builder_status":"READY_FOR_MAIN_INTEGRATION",
        "files":files, "template_inputs":inputs()[1], "production_changes":False,
        "dispatch":False, "economic_evidence_delta":0, "independent_acceptance":False,
        "tests":tests, "next_consumer":"Main CONTINUATION-01 supply publication transaction"}
    raw = encoded(manifest)
    target = HERE/"delivery-manifest.json"
    if target.exists() and target.read_bytes() != raw:
        raise ValueError("frozen_delivery_conflict; preserve and issue explicit successor")
    if not target.exists(): target.write_bytes(raw)
    print(json.dumps({"path":str(target),"sha256":sha(raw),"files":len(files),"tests":tests["tests"]}))


if __name__ == "__main__":
    main()
