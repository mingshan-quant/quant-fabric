"""Freeze local Builder evidence only; never contact the Hub."""
import ast
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "v81_information_gain_controller.py"
digest = lambda data: hashlib.sha256(data).hexdigest()
old = (HERE / "preimage" / NAME).read_bytes()
new = (HERE / "candidate" / NAME).read_bytes()
preimage = json.loads((HERE / "preimage.json").read_bytes())
tests = json.loads((HERE / "tests.json").read_bytes())
assert digest(old) == preimage["source_sha256"]
assert tests["passed"] is True and tests["candidate_sha256"] == digest(new)
assert tests["test_sha256"] == digest((HERE / "test_frontier.py").read_bytes())
compile(new, NAME, "exec")
patch = "".join(difflib.unified_diff(old.decode().splitlines(True), new.decode().splitlines(True),
                                   fromfile="preimage/" + NAME, tofile="candidate/" + NAME))
with (HERE / "controller.patch").open("x") as stream: stream.write(patch)
paths = ["preimage.json", "preimage/" + NAME, "candidate/" + NAME,
         "controller.patch", "test_frontier.py", "tests.json", "EINSTEIN-DELTA.md", "prepare.py", "freeze.py"]
manifest = {name: {"sha256": digest((HERE / name).read_bytes()), "bytes": (HERE / name).stat().st_size}
            for name in paths}
receipt = {
    "mission": "CODEX-QUANT-ROOT-ASCENT-20260909",
    "record": "QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1",
    "status": "LOCAL_BUILDER_CANDIDATE_READY_FOR_MAIN_INTEGRATION",
    "formal_acceptance": "NOT_PERFORMED_HERMES_REVIEW_REQUIRED",
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "root_notation": "EXHAUSTION_SCOPE_OBSERVATION_GAP",
    "production_target": "/opt/quant-fabric/10_scripts/" + NAME,
    "expected_preimage_sha256": digest(old), "candidate_sha256": digest(new),
    "changes": "One existing controller: EXHAUSTED latest-report observation only; no state transition",
    "builder_tests_passed": tests["tests"],
    "functional_restore": "Exact original bytes and original actual AST branch behavior restored in isolation",
    "production_writes": 0, "state_or_trial_writes": 0, "economic_executions": 0,
    "new_candidate_or_admission": False, "model_calls": 0,
    "consumer": "Existing latest-report and observer route; addressed to Hermes governance, not a receipt",
    "remaining_checks": ["Main current-source CAS and full state attempted-ID check", "Natural observer output and Hermes scoped independent review"],
    "notification_to_einstein": "EINSTEIN-DELTA.md", "manifest": manifest,
}
with (HERE / "DELIVERY.json").open("x") as stream:
    json.dump(receipt, stream, indent=2, ensure_ascii=False)
print(json.dumps({"receipt": str(HERE / "DELIVERY.json"), "receipt_sha256": digest((HERE / "DELIVERY.json").read_bytes()),
                  "candidate_sha256": digest(new), "tests": tests["tests"]}, indent=2))
