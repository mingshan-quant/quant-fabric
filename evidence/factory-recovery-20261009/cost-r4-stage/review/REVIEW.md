# R4 Fixed Stage Independent Review

Current decision: LIMITED_FIXED_R4_STAGE_GO after the narrow R2 recheck below. Original HELD report and all associated evidence are preserved under held-r1/; the R1 text below is historical, not an active blocker.

## R2 closure

Main changed only the fallback profile receiver to actual_profile and a nonempty-str requirement. Wrapper SHA256 is 8dc2b6211dece87ec8f3c7319e268ab3fc700f5eace6531f4c061529b3fb481d. Stage/body/materialization identities are unchanged. Exact diff against the preserved R1 wrapper was verified.

Three narrow rechecks (eight fixture cases) pass: successful fast finish via the new profile; six missing/malformed profile cases fail closed; ordinary observed-running path remains successful. R4-STAGE-F1 is closed for this fixed source. No prior cost23+8 or entire custody suite was rerun. r2/TEST_RESULTS.json and r2/TEST_RAW.txt preserve the new output; held-r1/ preserves the old failure and source preimage. The final RESULTS.json binds both generations.

This technical GO allows Main to proceed under its existing separately authorized create-only scope and actual prerequisites. It is not actual Linux/systemd isolation, native rename/concurrency/durability, cgroup cleanup or Hub readback qualification. Main must verify these in the real bounded window, preserve partial journals, and avoid automatic reruns. No activation, signatures, grants, business imports or paid calls are covered.

## Preserved R1 finding history
Scope: fixed 51-file custody and new three-group adapter/wrapper, not activation or governance.
Only review/ was written. Main candidate bytes were not modified. No Hub, native systemd, model, network, fee, canonical or production action.

## One blocking counterexample (R4-STAGE-F1)

run_native.py:94 reads receipt['actual_process_profile']['systemctl'] when its running observation missed MainPID/ControlGroup.
stage.py:148 actually writes receipt['actual_profile'] (a string).
The independently reproduced valid fast-completion branch has native_client_returncode=0, client_reaped_returncode=0 and a new-format NATIVE_STAGE.json, but returns postcheck:KeyError, evidence_success=false and exit1.
The fixture substitutes Popen/systemctl/cgroup lookup; it proves this Python receiver mismatch, not actual Linux or process cleanup.

Minimal Main repair: read the actual new receipt profile and validate the expected field shape and owned ControlGroup before the existing cgroup cleanup verification. Do not map native failure to success or default a missing group. Recheck the fast-finish path plus malformed/missing profile rejection and the ordinary observed-running path. No need to rerun the old 23+8 cost tests.
Until fixed, do not run capture/native staging based on this result. There is no present production failure: none was executed in this review.

## Verified scope retained

- 43+5+3 members, 1114742 bytes. Archive e6f38962acff4f8a814fae288081ba3bd810d205519cd5f90edf323a3b940f25.
- R4 source-control/consumer_version.json retains 71775595e4887d37281b73ae68fc53025f95add7cb4de91fab6e2eb64ab326f5; all20 descriptor pins match the new scope.
- Inline cost_binding.scope, activation_plan.source_namespace and the previously reviewed fixed scope agree.
- R2 owner and seam owner remain fixed packet bytes at their respective sibling paths. Original R3 readonly entry, binding, owner and lock-contract were not blindly copied.
- Installer bytes remain 7e3e69924f894192c46ee4946a872580c23026a3b1f6dda771d26fc89c9b73d1; only independent module TARGET/TOP_FILES bindings differ.
- Three groups use independent module state and the same old maintenance lock; no outer nested lock.
- Each group stage/inspect/fixture-retire succeeds; existing target is rejected; wrong-group journal, escaped relative path and modified member bytes are rejected.
- First group remains committed when second publication fails. Publication uncertainty stays UNKNOWN, no third group is executed by the fixture.
- A KeyboardInterrupt after COMMITTED leaves UNKNOWN dominant, with both records retained and target replay refused.
- Wrapper changes relative to original R3 are exactly OUT, UNIT and helper; this does not establish compatibility with the new receipt shape.
- prepare.py original KeyError record remains preserved. Corrected delivery_member source is consistent with fixed controller bytes.
- Before/after controls are preservation checks only; they do not alter activation_plan's frozen before hash.

Nine isolated checks passed, including the expected failing-wrapper counterexample. This is not nine production acceptance checks.
Local rename adapter uses single-process target absence + os.rename, not a proof of Linux RENAME_NOREPLACE/concurrency/durability.
The native fixture and actual OS protection/limits, parent identity, cleanup and full onsite readback remain Main's later qualifications.
No actual stage.py stage() driver or business candidate was executed.

Fixed hashes and detailed reproduction output: TEST_RESULTS.json, TEST_RAW.txt, checks.py.
