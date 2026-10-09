# Worker168 native D root diagnostic candidate

Author conclusion: a small, source-pinned diagnostic integration suitable for Main/Poincare review, NOT publication or Windows acceptance. All preparation was local to this directory. No Hub/Windows/Provider access, no task dispatch, no signatures or economic grant.

## Exact changes

1. Start with fixed167 `worker167-D-temp-candidate/built-canary-r2`: ZIP `2c8cef9e13bd8a4cede4d809e57ca9aac2b3ef97dad27f5c685bba2a69f67b34`, raw manifest `b55cac176da330c326a0f64737277efa90665652e98ebc64be7dac04211965ec`.
2. Change only two of 90 ZIP members: `local_worker_client.py` VERSION literal 167 -> 168; `qf_d_storage/sampler.py` -> reviewed R2 `4da46949a21967e830396814dff0ecc6c3e68640554f15595b268576886a4865`. Other 88 members byte-identical. `built/PRESERVATION.json` enumerates every before/after hash. No new members, USN closure, managed sampling, DSH R3 or FT carrier.
3. Normal package/source/version/time/file inventory metadata synchronization. New manifest OMITS `d_temp_initialization`: this new release must not reissue 167's explicit directory-maintenance intent. The original lifecycle code and 167 manifest/receipts remain unchanged. With no manifest intent, that code returns DISABLED (or an earlier identity HOLD) before native initialization; no directory or journal initialization. The unchanged canary can report UNKNOWN for 168 rather than reuse 167 success as fresh proof; its main health judgment is unchanged.
4. Mechanical 167 publisher migration to exact 167 preimage -> 168 candidate, same two locks, named no-replace, preserved preimages, phase-intent/CAS/reconciliation. New review scope is `native_D_root_readonly_diagnostic_only`, not maintenance or research.
5. Mechanical 167 caller migration to new task `qf-worker168-D-readonly-20261010-001`, new release pins and dedicated `worker168-d-once` namespace. Generation remains null / NOT_READY_GENERATION. Original owner/scope/CLI/maintenance010 helper/gate pins unchanged. Original exact task-domain SQL and 5s database bound retained. Existing or UNKNOWN intent is reconcile-only, not replay authorization.
6. Collector retains full original rows and evidence, including raw UTF-8 and `root_observations`; adds a 32MiB encoded complete-capture ceiling. Over limit: explicit `complete_capture_bound_no_field_truncation`, no partial capture presented as complete. Worker result remains independently bounded to 512KiB by the unchanged original submission check.

## Preserved meaning

Original eight policy roots, policy/descriptor bytes, scope identity, claim/lease custody, 8s native sampler budget, entry/depth/output limits, reparse/path/identity checks, COMPLETE/PARTIAL, UNKNOWN, checkpoint and 2GB admission algorithms are unchanged. Eight roots include strategies/data/backtest_results/evidence/temp/cache/freqai/hyperopt_results. No scope shrink, missing-root mkdir, absence-as-zero, fabricated fence or FIRST_WINDOW baseline.

The prior bootstrap's process/runtime observations retain their own existing bounds; this does NOT claim a new joint 8s whole-task deadline. No USN evidence or consistency proof is produced. Root/component errors now remain attributable; a PARTIAL observation remains PARTIAL with unknown total. Diagnostic outer success is not storage admission, DSH compatibility, FT acceptance, or a qualified 06:00 budget window.

`factory_maintenance_snapshot.public_artifact_profiles` and `windows_private_maintenance` metadata are preserved, as are `qf_research_profile_guard.mjs`/pins and all original profile/maintenance modules. They are not invoked by this task. The historical 010 task is neither copied as a new task nor rerun.

## Fixed identities

See `built/BUILD_RESULT.json` for full pins; `MANIFEST.json` is the complete delivery freeze.

| Item | SHA256 |
| --- | --- |
| ZIP (1,762,852 bytes) | `4d9d792ba3502d6880dceb34af62d3122f7537a0dfa7fcf6abbab92b1d6997be` |
| Worker source | `490e2ab0e03d230856f911e45755faba6cb47cda8ea833d1c08eb10cea4e712f` |
| Raw package manifest | `201ab3d3be70e9664735b917e2220d08653071d1071c2e837e05ef5826dc3d61` |
| Canonical manifest identity | `7d71cb31b7e36ee4735300ca5b4ba65845033c3f669d2c5f6def814d5e1c6951` |
| Diagnostic seed | `d3bdedb628da6fd9b654c4a5a87a3e685e555933dcbfde191aaf1ff1bc90ad39` |
| Policy (unchanged) | `ac12b02b1ab76811a2dd16fb7733d36a121ffd435232401c07dbe788bf07844c` |
| Descriptor (unchanged) | `211d5e7ecabc45298dbde0d01e2e9945d7ca64e09086177758adc1fb17715589` |
| Package binding index | `40033af3bb5e1c3307d3b0cb7f2ef66868c9e2b9701e1c36244fa3255040dcfa` |

## Review reuse and testing

Actual sampler independent RESULT is included at `built/SAMPLER_SOURCE_REVIEW.json`, SHA `2f6996062c870a223b5b49d3032dfa9fa31238b409935ea9418d12bf89fe409f`: LIMITED_GO_SAMPLER_ROOT_DIAGNOSTIC_REDACTION_R2, source only. It is not represented as acceptance of this new package/publisher/caller.

`FINAL_TEST_RESULTS.json`: 18/18 PASS, pure/isolated. Covers reproducible ZIP/exact delta, actual original package-material reader against this installed-layout fixture, pin failure, eight root observations, shared sampler deadline, PARTIAL nonadmission, real original autonomy/submit fields and full 512KiB envelope, retained root observations on compact fallback, explicit oversized root-list rejection, full canonical/evidence readback, no generation/UNKNOWN retry, task-domain dedupe, exact params, prior generation rejection, no-intent lifecycle, publisher CAS/recovery/idempotence/occupancy/review rejection. Initial 17-test receipt remains historical. No full old regression suite or native Windows test is claimed.

Reproduce locally: `python3 -B prepare.py --generated-at 2026-10-09T21:43:59Z` (create-only identical readback). Run isolated integration tests: `python3 -B test_integration.py` (prints only; no frozen receipt overwrite).

## Main-only next actions after independent review

`STAGING_INDEX.json` lists precise local source -> proposed Hub destination, hashes and unresolved review inputs. Nothing has been staged by this collaborator.

1. Poincare reviews sampler integration, metadata intent omission, package closure, publisher scope and caller/collector delta. `publisher/review/results.json` deliberately absent; `REVIEW_REQUIREMENTS.NOT_ACCEPTED.json` is a schema reference, not a signature. Main rechecks actual canonical167 pair, fresh idle and 168 named occupancy. No name reservation is claimed.
2. Stage exact publisher inputs create-only to the proposed `worker168-publisher` directory, then Main alone invokes `python3 -B publish_worker168.py --review-sha256 ACTUAL_REVIEW_SHA`. This is a publication command, NOT an author-executed dryrun. Existing transaction state must be preserved on interruption.
3. After genuine natural activation: locally run `python3 -B bind_activation.py --actual /absolute/WORKER168_ACTUAL_TIMESTAMP.private.json --actual-sha256 ACTUAL_SHA`. It requires exact four identities, new generation, original ACTIVE_VERIFIED/SYSTEM activation evidence. Writes only a new `caller-bound` subtree; no production calls. Private raw outbox is not copied/exported, only input hash and selected activation identity. Prior unbound history is retained.
4. Have the actual generation delta reviewed using `caller-unbound/REVIEW_REQUIREMENTS.NOT_ACCEPTED.json` outside the fixed input manifest. Main stages the six exact bound caller inputs plus real `REVIEW.json` to the fixed Hub `worker168-d-once` directory. Then `python3 -B d_once.py --mode dryrun --review-sha256 ACTUAL_CALLER_REVIEW_SHA`; only a separately authorized Main invocation changes mode to `ingest`. Four identities, real generation, fresh idle/latest/durable and original gate are rechecked before intent and again before the original CLI. No guessed generation or bypass.
5. Main collects using `python3 -B collect.py --intent-sha256 ACTUAL_INGEST_INTENT_SHA`; UNKNOWN requires explicit `--reconcile-unknown`, never redispatch. Raw task/evidence may contain lease data: retain private complete capture and share only selected nonsecret diagnostic fields. Collector stdout is just path/hash/counts, not payload.

Remaining facts are finite: real independent integration review, canonical/name/idle check at publication, actual activation identity, bound-caller review and final native root observation. No new issuer or economic qualification is invented. Missing roots or stale claims still produce an honest held/partial observation and never authorize writes.
