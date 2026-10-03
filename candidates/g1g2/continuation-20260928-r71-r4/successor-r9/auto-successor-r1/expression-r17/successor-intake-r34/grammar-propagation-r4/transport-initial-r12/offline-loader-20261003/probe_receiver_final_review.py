"""Independent receiver review, local fixtures only; never fetch/push or use Hub."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

receiver_path = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location("_receiver_review_exact_379e983", receiver_path)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)
assert hashlib.sha256(receiver_path.read_bytes()).hexdigest() == "52560ca7ed7822af24440460a6bd9a5ddefe7cab30f1ea91b0846497814cc3ee"
manifest_path = "candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/offline-loader-20261003/delivery-definition.json"
manifest_raw = Path(sys.argv[2]).read_bytes()
assert d.digest(manifest_raw) == "63c3f483c714d7a35214a0ac3335da40457b69dbead11af43ce1ccbc35bc4a04"
manifest = d.parse(manifest_raw)
packet = json.loads(Path(sys.argv[3]).read_bytes())
assert packet["commit"] == "c876eddbff45f901dde5e079e852dd845c897912"
assert manifest["commit"] == packet["source_commit"] == "e80bd30262d423217d51553b47fbdd0227e247f1"
assert manifest["tree"] == packet["tree"] == "141724acc11a3b884f9ebf32772738af3ef0a190"
bodies = {}
for row in packet["files"]:
    raw = row["content"].encode()
    assert len(raw) == row["size_bytes"] and d.digest(raw) == row["sha256"]
    bodies[row["path"]] = raw
assert set(bodies) == {f["path"] for f in manifest["files"]}
paths = [manifest_path, *bodies]
for path in paths:
    assert d.safe_path(path) == path
doc = {"schema": "quant-fabric/github-delivery-request/1", "repository": d.REPO,
       "repository_id": d.REPO_ID, "task_id": "source24-loader-offline-20261003",
       "branch": "codex/source24-loader-offline-20261003", "commit": packet["commit"],
       "manifest_path": manifest_path, "manifest_sha256": d.digest(manifest_raw),
       "scope": "engineering_custody_only", "production_execution": False}
d.request(doc, [], ["codex/"])


class PinnedSnapshot:
    # Only primitive ancestry/tree answers are supplied from separately verified
    # native GitHub metadata. validate_packet/stage/hash/file checks are real.
    # This is a local snapshot adapter, not real Hub Git fetching or a claim.
    def blob(self, commit, name):
        assert commit in (packet["commit"], packet["source_commit"])
        return manifest_raw if name == manifest_path else bodies[name]

    def ancestor(self, source, final):
        assert (source, final) == (packet["source_commit"], packet["commit"])
        return True

    def run(self, *args, **kwargs):
        assert args == ("rev-parse", packet["source_commit"] + "^{tree}")
        return 0, (packet["tree"] + "\n").encode()


with tempfile.TemporaryDirectory(prefix="receiver-review-actual-snapshot-") as tmp:
    root = Path(tmp).resolve()
    receipt = d.stage(PinnedSnapshot(), doc, root / "state", root / "reports")
    assert receipt == d.stage(PinnedSnapshot(), doc, root / "state", root / "reports")
    assert receipt["verified_files"] == 12
    assert receipt["status"] == "STAGED_VERIFIED_NOT_ACCEPTED"
    for key in ("production_execution", "independent_acceptance", "economic_evidence_created"):
        assert receipt[key] is False
    actual_package = {
        "status": "PASS_LOCAL_FIXED_C876_SNAPSHOT_STAGE_NOT_HUB_CUSTODY",
        "fixed_commit": packet["commit"], "verified_files": 12,
        "min_path_chars": min(map(len, paths)), "max_path_chars": max(map(len, paths)),
        "max_component_chars": max(len(part) for path in paths for part in path.split("/")),
        "max_file_bytes": max(map(len, bodies.values())), "total_payload_bytes": sum(map(len, bodies.values())),
        "backend": "pinned snapshot adapter with independently native-verified ancestry/tree",
        "Hub_or_remote_Git_used": False,
        "production_execution": False, "independent_acceptance": False, "economic_evidence_created": False,
    }

assert d.MAX_PATH == 250
print(json.dumps({"actual_package": actual_package, "maximum_path_chars": d.MAX_PATH, "supersedes_1024_extension": True}, sort_keys=True, indent=2))
