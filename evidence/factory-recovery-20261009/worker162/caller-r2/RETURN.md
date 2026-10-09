# Fixed009 caller-r2 successor delta

Only the caller is superseded. Original162 delivery index92af6256, all69 indexed
files, package/custody/publisher/common/pool/collector and failed008 remain intact.
Main reports162 publication at2026-10-09 13:46:28 BJT, pending native activation;
this builder did not publish or independently sample that production state.
009 has not been dispatched per Main. No future result is supplied here.

## Narrow repair

1. A dryrun must explicitly have canonical_transaction=null and
   post_write_confirmations=[]. A transaction/confirmation or missing field
   fails closed, preserving the intent/result for reconciliation, not retry.
2. Before ingest intent, under the original invocation009.lock, re-read original
   stdout/stderr against full hashes from the successful dryrun result. Re-parse
   stdout using accepted(raw,dryrun), compare actual manifest/evidence_path with
   the saved result and require RETURNED_CONFIRMED/returncode0/no canonical commit
   plus exact intent mode/task/contract. Tampering or inconsistency stops before
   a bootstrap call or ingest intent.

The original pool gate, same-generation condition, source pins, original task
input and budget, UNKNOWN handling and Main-only issuance remain unchanged.
The shared lock is operational mutual exclusion, not a global atomic task-id
dedup claim. No automatic retry was added.

## Adoption without overwriting the frozen caller

Keep this directory at worker162-candidate/caller-r2. The revised runner imports
the unchanged parent common/pool modules. Input, review, lock, intent/result and
collector locations remain the original worker162-candidate directory.

Independent009 review retains161 schema. Only
caller_sha256.run_maintenance009.py changes to the r2 file hash; other three
caller bindings and package/input pins remain unchanged. Main must place the
actual independent review in parent review/maintenance-ingestion-162.json.
REVIEW_REQUIREMENTS_R2.json is a requirements template, NOT an issued verdict.
The old caller will reject that new runner hash, preventing accidental use.

After real native162 convergence and independent009 qualification, Main alone
may use the original pinned Hub Python:

```sh
python -B caller-r2/run_maintenance009.py --review-sha256 ACTUAL_REVIEW_FULL_SHA256
python -B caller-r2/run_maintenance009.py --review-sha256 ACTUAL_REVIEW_FULL_SHA256 --ingest
```

These commands were NOT executed. The second requires confirmed, byte-verified
dryrun. A WAIT_POOL return3 before any intent permits a later manual reassessment
of changed state; any existing call intent/UNKNOWN requires read-only reconcile.
Do not delete an intent or run both caller generations. Collection remains the
unchanged parent collect_maintenance009_r2.py bound to the actual ingest intent.

## Evidence

29 offline builder tests passed, including the two actual reviewer counterexample
classes, missing/null fields, stderr/result/hash drift, original pool/lock/
generation/duplicate/UNKNOWN and collector controls. Fake subprocess responses
only: no SSH, network/provider, real bootstrap, task, model or production writes.
The old fixture incorrectly included ingest-like transaction/confirmation data
in a dryrun. The r2 fixture fixes that shape and explicitly preserves it as a
negative counterexample. Passing tests do not issue independent qualification.

Original Ampere counterexamples are referenced by exact source/hash in the new
index, not copied or overwritten. Main owns publication, activation observation,
one-time009 issuance and eventual Git commit. Git plan is proposed only; native009
and its independent outcome remain awaiting real evidence. No repo changes.
