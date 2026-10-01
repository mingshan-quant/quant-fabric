"""Read the exact original Canonical and termination gates, once and bounded."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '10_scripts'))
import research_program_controller as controller
import research_program_review as review

path = ROOT / '11_packages/research_programs/economic-loop-c01-finite-governed-successor-10-run-02/active-program.json'
program = json.loads(path.read_bytes())
record = dict(schema_version='original_canonical_termination_gate_readback_v1',
    at=datetime.now(timezone.utc).isoformat(), model_calls=0, writes_production=False,
    builder_observation_not_independent_acceptance=True,
    program_sha256=controller.digest(program))
started = time.monotonic()
try:
    tasks, evidence = controller.canonical_program_rows(program, ROOT)
    record['canonical_elapsed_seconds'] = time.monotonic() - started
    record['task_rows'] = len(tasks)
    record['received_evidence_rows'] = len(evidence)
    began = time.monotonic()
    actual = review.reviewed_termination(ROOT, program, tasks, {}, received_evidence=evidence)
    record['termination_elapsed_seconds'] = time.monotonic() - began
    record['original_full_gate_pass'] = actual is not None
    record['actual_original_disposition_reference'] = actual[1] if actual else None
    record['task_commit_sequences'] = sorted({int(t['_v8_commit_seq']) for t in tasks if t['task_id'].endswith('-trial-001')})
    record['error'] = None
except Exception as exc:
    record['error'] = type(exc).__name__ + ':' + str(exc)
record['elapsed_seconds'] = time.monotonic() - started
out = HERE / 'original-review-gate-observations'
out.mkdir(exist_ok=True)
target = out / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
raw = (json.dumps(record, sort_keys=True, indent=2) + '\n').encode()
with target.open('xb') as stream:
    stream.write(raw)
print(json.dumps(dict(observation=str(target), sha256=hashlib.sha256(raw).hexdigest(), **record)))
