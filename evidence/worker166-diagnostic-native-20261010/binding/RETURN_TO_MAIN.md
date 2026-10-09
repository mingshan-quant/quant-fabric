#166 activation binding helper, prepared only

Status: PREPARED_NOT_EXECUTED. No actual166 receipt consumed, generation filled,
bound directory created, original caller changed, production write or task sent.

Main's future local command (not executed by this preparation):

```sh
python3 -I -S -B build_binding.py \
  --actual ../WORKER166_ACTUAL_<actual timestamp>.json \
  --actual-sha256 <Main-verified full original receipt SHA256>
```

There is no generation/PID/commit override. The helper derives those fields
from the supplied original receipt after its full hash is checked. A hash
binds Main's evidence, not a newly invented authentication/signature system.

It reuses165's checks for readonly reception, exact release identities,
publication raw bytes/pins, original ACTIVE_VERIFIED task, matching new
generation/PID/process start/nonce, activation checks, canonical supervisor
and reported SYSTEM. The SYSTEM result must belong to the same activation
task. It refuses missing/ambiguous/conflicting activation and164/165 generations.
Actual generation/commit/PID values are not predicted or embedded here.

Input caller is frozen worker166-d-once, manifest
cba6f98c4e1dd897b13b98651e2540d6f45c74ae9798c7faabc3b45736692679.
Future output is sibling worker166-d-once-bound, create-only. Existing
conflicting files are never overwritten; identical partial outputs can resume.
Its source transformation is only d_once.py GENERATION=None -> observed value.
DEPENDENCIES receives that generation, provenance and pending-review status.
collect/INPUT/seed/original profile/lineage stay byte-identical. The original
lineage's UNKNOWN is retained as preparation history, not retrospectively changed.

All unbound artifacts are preserved under prebinding/. Additional output is
the exact ACTUAL original, BINDING.json, two-file diff and complete bound manifest.
The helper creates no REVIEW, dryrun/ingest intent or dispatch permission.
No full caller tests are rerun at binding time. Faraday can review the two-file
diff, actual source identity and output manifest. Main then uses the unchanged
fresh/idle gate; activation can be captured while natural canary/governance runs.

Six pure tests pass: identity/generation refusals, ACTIVE_VERIFIED/process/nonce
consistency, raw publication and same-task SYSTEM linkage, unchanged caller body,
bounded transformation and no idle prerequisite. Synthetic fixtures exist only
in test memory. Neither helper main nor output writer was invoked by these tests.

Existing caller/package/publisher frozen manifests are unchanged. This helper
does not imply native D success, 2GB-window qualification or business acceptance.
