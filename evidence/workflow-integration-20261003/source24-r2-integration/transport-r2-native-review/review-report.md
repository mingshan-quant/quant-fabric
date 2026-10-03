# SOURCE24 R2 mapping review — independent Hermes acceptor report

Review id: source24-r2-mapping-review-20261003-r1
Session: 20261003_181604_ca1c52
Scope: SOURCE24_R2_MAPPING_REVIEW_ONLY
Decision: ACCEPTED_WITH_NOTES (mapping-only, no production effect)
Observed: 2026-10-03T10:23:51Z
Actor: original independent cloud-hub-01 / Hermes engineering acceptor — I did not implement this R2 or its preparation.

## 0. Scope boundary (read first)

This review is NOT SOURCE24_INITIAL_TRANSPORT_V2_HELD_CODE_SWITCH and must never satisfy that
deployer's exact-scope guard. The retained deployer still requires the heavy scope string; my
manifest declares SOURCE24_R2_MAPPING_REVIEW_ONLY, so it cannot be consumed as the code switch.

Four statuses are deliberately kept apart:

  mapping review .................. ACCEPTED_WITH_NOTES (limited to this scope)
  full held-switch qualification ... NOT GRANTED / not assessed as accepted
  deployment ...................... NOT PERFORMED
  runtime-v4 ...................... NOT QUALIFIED

No held switch, resource grant, runtime-v4 acceptance, economic/budget effect or request002
release is issued or inferable. qualification-construction.json was inspected as an unsigned,
NOT_SUBMITTABLE input, never as a signed manifest.

## 1. What was actually exercised (exit 0, read-only)

Command (run in the exact R2 candidate directory, inside the read-only
qf-native-transport-r2-review-20261003.service sandbox):

  /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B <scratch>/r2_review_probe2.py

Called: bindings.signed_paths(root, review_manifest), qualified_deploy.retained_functions(root),
qualified_deploy.native_helpers(root), runtime_plan.build(root).
NOT called, by design: deployer.main, drycheck, transact, phase_write, apply-held, rollback, restart.
stderr was empty; exit code 0. Raw output preserved at probe2.stdout / probe2.stderr / probe2.exit.

Source safety was reviewed before executing: a static AST scan of every module that gets
exec-loaded (R2 bindings/runtime_plan/qualified_deploy, rollout-r18 and layout-resume-r24
deploy_accepted.py, loader-integration-r1/installed_sources34.py) found no import-time I/O,
only `if __name__ == '__main__'` guards that cannot fire under module load.

## 2. Findings

1. Row binding — 19 runtime candidate rows + 8 existing physical dependencies = 27 rows. All 27
   independently recomputed sha256 values matched the manifest at their exact physical Hub paths.
   The custody-definition 19 rows are the same file set in git namespace; their sha set is
   identical to the manifest's 19 Hub rows.

2. Wrong physical path fails — substituting a repo/historical path (loader-reentry-r2) for the
   real bound path (loader-integration-r1) while keeping the byte-identical hash was rejected
   with `transport_mapping:signed_actual_path`. Byte identity does not satisfy path identity.

3. Exactly six mapping sites — live AST extraction over the frozen R1 deployer (whole-source SHA
   e197695d... enforced before extraction) counted one hit each for review_path, signed_paths,
   purpose_namespace, deployer_path, live_build and cas_path. Unexpected source shape fails
   closed. The retained set is exactly require/sha/encode/raw/checked/load/held_registry/
   acceptance/drycheck/lock_paths/guarded_recovery/transact.

4. Original guards preserved (source inspection; live execution is a held-switch obligation) —
   original Root/HMAC/latest-Registry acceptance reader via pending-consumer-r8/deployment/
   common.py, the four original locks, exclusive attempt (no automatic retry), byte CAS from
   prewrite_r14.py, Registry-last ordering after code readback, and guarded recovery extracted
   from deployment/deploy.py.

5. Real physical factory — native_helpers resolved the factory to
   .../loader-integration-r1/installed_sources34.py with sha c367980c..., and the exact original
   three service owners (quant-fabric-self-operating-daemon.service, cloud-hub-api.service,
   cloud-hub-api-tls.service). Quiescence was bound but never invoked.

6. Genuine defect repaired — the frozen R1 deployer's required_code names
   loader-reentry-r2/installed_sources34.py, which does not exist on the real Hub. R2 maps the
   factory to loader-integration-r1/, which exists with the same accepted bytes. R1 as written
   would fail its own signed required-code check on this Hub; the R2 change is a physical-path
   repair, not a byte change.

7. Plan reconstructs from existing Hub artifacts — runtime_plan.build succeeded: 24 original and
   24 replacement pins with exactly the three permitted replacements (research_development_supply.py,
   research_material_projection.py, research_supply_migration.py), four live launcher preimages
   matching the frozen plan (run.sh, run-tls.sh, /etc/cron.d observer, daemon drop-in), the three
   replacement descriptors, registry-before = 6837422a..., and request001 references read but never
   rebuilt.

8. Not the archive — the 19-member runtime custody subset is not the 51-member/696163-byte
   engineering archive (definition 7ae0a3f0..., metadata f3fce5f3..., payload d5e08e5b...). Old
   custody counts must not be inferred as this package. This is a custody version, not a new
   research identity or budget.

## 3. Honesty notes

* The earlier "CD MISMATCH 0/19" in this session was my own probe comparing git repo paths to
  physical Hub paths; the corrected namespace shows the sha sets are identical. No formula was
  changed to force a pass — the correction was the namespace, and the result is stated as such.
* `all_under_root: false` in probe output is a probe-builder artifact (relative Path values), not
  a finding; every bound path resolved and read at its exact physical location.
* The 8 Cloud mapping tests are supporting evidence only. Crypto acceptance, service restart and
  the runtime resource boundary were mocked. I do not present them as production proof.
* Independence is limited: the judge runtime mutated after the August freeze. No heterogeneous or
  cryptographic separation is claimed. Unchanged original signer and unchanged frozen criteria.

## 4. Obligations that were not exercised (and whose owner is external)

Real Root/HMAC/Registry acceptance; real service stop/drain/restart/readiness; live four-lock
acquisition, CAS and recovery; real Source60 factory.installed/recheck against actual Hub
preimages; runtime-v4 qualification and research admission. None of these can be created or
shortcut by this read-only review, and the native drycheck correctly stays unmet.

## 5. Next receiver

Original governance / onsite integrator (the sole Main-Mac integrator) and the original
responsible consumer chain. Remaining for full held-switch qualification: a current Hermes
exact-purpose engineering resource decision naming the R2 deployer namespace and SHA, a full
held-switch manifest with 27 signed rows plus original signature and latestRegistry with current
snapshots, and onsite verification of actual platform data. Runtime-v4 and research admission
remain separate later gates.

Distinguish carefully: acceptance signed != Registry consumed != deployed. Registry consumption
of any signature is a later operator action outside this sandbox; this review does not widen
permissions to force it.

## 6. Cost and integrity

0 economic executions, 0 Worker tasks, 0 paid calls, no production code write, no service
restart, no four-lock mutation, no old-receiver restore, no QQ/mail, no secret read by the
reviewer. Native model usage is real usage and is not a zero-cost claim or a research allocation.
An earlier incomplete native run in this session (exit 0, ended before the probe) is preserved
and its cost retained; it produced no acceptance and is not counted as evidence.
