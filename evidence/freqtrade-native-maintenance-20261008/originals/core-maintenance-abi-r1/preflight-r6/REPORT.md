# Maint001 preflight candidate r6

Status: candidate, not independently qualified, not packaged/published/installed.
Only core adapter and its dedicated tests changed. Original Maint001 is failed
preparation evidence, not a permission/engine failure and not a task to replay.

## Fresh local findings

- Read original 1017-byte result; SHA 642aa1506cb15b0a02b630787b03a129b1854586c410b7035bef7a9923971d76.
  phase HELD_PREPARATION, FileNotFoundError, launch_attempted=false, no binding.
  This confines failure to prepare_maintenance before it returned. It does not
  identify the missing file. The original result and reception records are unchanged.
- Actual145 ZIP: 58 unique members, exact external manifest membership, all SHA
  checks match. Its core bytes exactly equal preserved 7d6; current client,
  observation, staged, process and health equal the archived145 originals.
- Core prepare reads package/worker_release_manifest.json; observation._package_inputs
  reads the SAME filename (observation source line130). Staged policy loader also
  uses it. Client self-update writes that generated file after extracting and
  checking all package members (client source line12218). Absence from the ZIP
  itself is expected, not proof of an installed missing manifest.
- No manifest-filename or ZIP custody mismatch was found. Local bytes cannot
  establish installed filesystem presence at 23:49:22. Health417 success is
  historical candidate/source evidence; it does not prove all old-C inputs or
  future filesystem state. Old C paths match client._freqtrade_layout defaults
  (line4391), but a default is not an observation of their current existence.
- Core additionally hashes C old Python and the 12 original source pins, both D
  Python/source profile inputs, and Cloud delivery custody. FileNotFoundError
  could also arise in shared preparation checks. No specific missing input,
  alternative venv, or reinstall is inferred.
- No Windows direct connection, Root collector execution, native child, engine,
  upload, API call, task, reinstall, version bump or production change was made.

## Candidate delta

Add result.preparation_diagnostic before preparation. Includes bounded stage,
observed source_hash, hex claim_id, claim_generation and worker_generation,
plus identity_validated (initially false). Package/manifest identities appear
only after existing current_context validation passes. This is an observation
at that validation point, NOT a current-lease guarantee or settlement authority.

Instance-local reader instrumentation retains observation's budgets, symlink,
stability and hash checks. It exposes only project-relative path aliases:
package/, old_source/, candidate/, worker/active_worker_release.json and
task_workspace/. Unknown/outside paths become null; raw exception messages,
filenames, lease tokens and environment are never used for this diagnostic.
Stage is reset across contract/platform/identity/delivery/shared observation/
READY/runtime C+D/source/final rechecks and workspace/capsule/intent/launch.
Input operation status is ATTEMPTED, COMPLETED or FAILED; COMPLETED means the
last read succeeded, not that it caused a later uninstrumented helper failure.
Delegated helper internal reads not using the shared reader may remain stage-only.

No path selection or fallback changed. No relaxed pins, checks, admission,
tree proof, all36 exact equalities, final persistence or strict two-ACK
settlement changed. Cloud/provider pins remain actual145 pins; Cloud's future
delivery remains its author's scope. This patch diagnoses the gap; it does NOT
claim the physical missing input is fixed.

## Integration and remaining proof

Main's existing run_maintenance return/full JSON upload carries the additional
field; no new route/uploader call is required. Keep the original001 failure and
VERIFIED fence intact. No automatic retry or reuse of001 is authorized here.
An independently reviewed future engineering successor may include this source;
there is no claim of146 qualification, release or engine success.

To locate the old failure without replay, Main's existing authorized readonly
collector would need installed presence/size/SHA observations of the exact
active145 package manifest and its members, active release pointer binding,
fixed old-C interpreter and 12 pinned source inputs, and fixed READY candidate
inputs. No arbitrary file/environment content is needed. If no such existing
observation identifies the missing input, the specific physical cause remains
UNKNOWN; do not replace that gap with a guessed manifest filename.

## Verification

83 explicitly isolated tests PASS; no engine/native subprocess executed.
Includes seven missing-input cases, stale claim, unknown helper failing after a
successful read, escaped/unmapped paths, actual reader FNF/hash rejection and
pre-execution capsule write failure. Existing tree/persistence/ACK negatives
remain passing. An initial real-reader test hit macOS /var's symlink protection;
its failed log is preserved. Only the temp fixture root was canonicalized; the
production reader checks were not weakened.

From repo:
```sh
python3 -B -W error::ResourceWarning tests/test_freqtrade_core_maintenance.py --cloud-fixture '/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/core-maintenance-abi-r1/cloud-r2' --bridge-fixture '/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/core-maintenance-abi-r1/cloud-delivery-r5/cloud-payload' -v
```

Core SHA: 97c89ec3912c5ebd4b866cd63935e7815248d04c04708c49236ba08cf75ca559
Tests SHA: 635790a2e4e35f690170c1db121dec1fdad050f98892e6eaf6f2362ce16ca551

package-audit.json records exact read input and preimage hashes. tests.log records
the successful run. Independent reviewer must inspect this exact source, not
the old7d6 or a later Cloud-pins delta. Source/test freeze does not grant deployment.
