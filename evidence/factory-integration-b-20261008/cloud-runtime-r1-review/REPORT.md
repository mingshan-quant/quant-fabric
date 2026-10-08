# Independent Cloud Runtime Candidate Review

## Blocking Finding

**CRT-C1 / P2: stage's post-rename, pre-flag exception window can write HELD for an already published target.** Frozen `delivery/namespace_installer.py:197` calls `no_replace(body, target)` and only at line198 sets `published=True`. An asynchronous exception after successful rename but before that assignment enters the BaseException handler; line208 classifies solely from the still-false flag and persists `HELD.json` with `state=HELD`, although the target tree exists and body is gone.

Independent test02 injects KeyboardInterrupt immediately after the fixture rename returns. It reproduces target bytes present, no COMMITTED receipt, HELD.json=HELD. Subsequent original `inspect` returns UNKNOWN and no overwrite/retry occurs. Thus **inspection is conservative and no data-loss or acceptance bypass is alleged**, but the authoritative journal violates the declared post-publish-uncertainty=UNKNOWN definition. A Python asynchronous signal/exception window is the issue; this was not an observed native crash on Cloud.

`CRT_C1_COUNTEREXAMPLE.json`, `INDEPENDENT_RAW_02.txt`, and `review.py` test02 preserve exact reproduction. No author bytes were edited. Return this narrow repair to the original Cloud author: mark publication attempt/uncertainty before the critical rename or otherwise conservatively classify an ambiguous publication outcome as UNKNOWN. Do not repair by deleting/retrying/overwriting the target. Recheck this exact gap plus normal pre-publish refusal and post-publish failure controls; no full-project rewrite is needed.

## Decision

**NOT_QUALIFIED_FOR_CREATE_ONLY_STAGING_JOURNAL_FAILURE_BOUNDARY_PENDING_CRT_C1.** Construction/member integrity and the narrow entry definition have limited offline evidence, but do not release the combined staging candidate for installation/activation. Actual Linux atomic operation/profile qualification and original Root/signature/runtime acceptance remain separate prerequisites, not covered by this review or supplied as fixtures. The prior Cloud R3 drift-closure qualification is preserved and reused only for byte-identical migration/version sources. Pasteur readonly-method R2 is separate and was not repeated or merged into this verdict.

Fixed delivery:

- metadata `069f968a02727c6df50f190ce0c3b76c67cffb4e`;
- payload `c67cec42a14c2767112089477d6a5945a7ea29e0`;
- manifest SHA256 `244c7232c1ba0c6794867e2e73137eda65ea46d6cc84e3137b26a40fc332da5d`;
- exact directory found by git ls-tree/diff-tree: `evidence/source-namespace-runtime-r1-20261009`;
- installer SHA `d850926d9c43fd7ab5583c519331f21bd13432a5e3de79c3047f5b8fc3bba6f2`;
- rendered entry SHA `1405e2d5b69f2b183b1ba7e021038ab2de5450912d95a47133a4b2560a723506`;
- generated binding SHA `799910101bb14b7db251e0fabb2bbb44ec607a83c9cd2316adf4b73e8f786d46`.

No checkout/fetch by this reviewer or whole-repository rg was used. All source capture uses git show at exact fixed commits and declared reference paths.

## Member And Test Evidence

Delivery16 manifest members total176289 bytes verify hash/size. All49 runtime members verify exact bytes and Python syntax, including42 historical source bodies fetched only from their SOURCE_INDEX original commit/path/SHA and7 new entry/control/installer members. No copied reference is substituted with fixture source. The49 set is exactly40 flat modules plus2 shared math under source/, and7 members outside that closure. `VERIFIED_49_MEMBERS.json` preserves each identity. The old R3 migration body is byte-exact, SHA `92e730c5e987ed7067de3154c818f4ba92419ce7738b5c90e34dd1083965fa00`; versions SHA `5fc33ee322dd2020b53537718121cfea6bc1be5e565a46f6015bc88f17987caf` remains unchanged. R3 evidence manifest SHA `7121afb6b3653ad2ac485a171749623ee8b6574c94a44ef1eb2bedfef3711d39` remains unchanged; its qualification is not recomputed as genuine Root acceptance here.

The named16 author tests were independently rerun, exit0, with the actual42 bodies and genuine R3 prepare code under synthetic Root/policy. A further6 independent cases pass, including the intentional CRT-C1 failure predicate, full49 custody materialization, failed retirement quarantine, absent-target preimage/empty-target inode preservation, hardlink/normalized-path rejection and rendered entry/signing-stage separation. PASS of the fault-predicate test confirms a defect, not a production PASS.

**Host qualification caveat:** this reviewer runs on Mac, not Linux. The candidate's renameat2 function was replaced only in the in-memory test harness by a single-process fixture adapter (lexists check then os.rename) so the remaining transaction paths could be exercised. This adapter is NOT atomic, is NOT a source repair, and proves no hostile race, Linux RENAME_NOREPLACE availability or native transaction durability. All16 local author-test passes and6 independent cases must be read with that limitation. Author's fixed original Linux16-test output remains captured separately; it is builder evidence, not independent native qualification. Test sources were not edited.

The generated actual entry was separately started only with an invalid CLI mode. It exits1, stdout empty, `fixed_cli` error before `run`/ROOT reads. This is actual negative exit evidence, not accepted entry execution. No signed/good-path runtime entry or real history was executed.

## Definition Boundaries Checked

- **Paths:** Root/parent physical resolution, no symlink file/directory, O_NOFOLLOW, regular nlink1, normalized relative member names and closed inventory checks are present. Bounds64 files/8MiB total/512KiB per file constrain the primitive. Main must still restrict its caller to this exact49 graph; the primitive itself accepts smaller pinned member sets and is not a signature verifier. No arbitrary live path was supplied.
- **Preimage and lock:** expected parent device/inode/mode/owner state is checked before and after advisory nonblocking lock. ABSENT target is checked before journal creation. Candidate Linux no_replace uses RENAME_NOREPLACE without overwrite fallback. Protected-parent ownership/mount/interpreter and exclusion of noncooperating writers remain onsite conditions; flock plus hashes is not an OS fence or atomic filesystem snapshot.
- **Journal:** INTENT/PREPARED/COMMITTED are create-only/fsynced, staged directory trees closed before rename, errors raised rather than normal success returned. COMMITTED-write failure after the flag correctly yields UNKNOWN. SIGKILL can leave incomplete records and is not automatically resumed. CRT-C1 is the narrower asynchronous exception before the flag, which differs from that authored test.
- **Retirement/rollback:** only an unchanged, unactivated custody tree can move to private retired quarantine. Active namespace pointer or byte/state drift refuses retirement. An injected RETIRED-receipt failure after the move leaves the quarantine, returns/inspects UNKNOWN, and performs no restore/delete. This is not rollback of Root, active pointers, old v4 or signed acceptance. Caller must exclude in-flight consumers; pointer absence alone cannot prove quiescence.
- **Construction versus acceptance:** the rendered entry equals the template with only binding SHA substituted; generated binding scope equals definition scope, owner entry SHA binds exact entry, and accepted manifest requires both exact namespace scope and readonly_entry_contract. Construction does not need a future own receipt and does not create a signed wrapper, grant, activation pointer or Root signature.
- **Runtime entry:** fixed --history task-ID syntax, one-call process restriction, binding/physical/Root refs, pointer activation, R3 preparation, old/new acceptance reconsumption and signed entry contract are checked before cost actor invocation. Entry closes observed read state before/after mapped resolve and history, revalidates namespace/pointer after history and bounds serialized output. Source review plus missing-activation tests do not prove genuine signature execution, canonical24/Source60/runtime or real history. Parent Python read checks do not replace a protected Linux profile/interpreter qualification.

## Reproduction And Preservation

`review.py freeze` captured fixed Git inputs into delivery/members/workspace-fixture. `AUTHOR_COMMAND.json`/`AUTHOR_RAW.txt` contain the16-test rerun; `INDEPENDENT_COMMAND_02.json`/`INDEPENDENT_RAW_02.txt` contain final6 tests; initial5-case raw output remains separately preserved. `ENTRY_NEGATIVE.json` and stdout/stderr preserve actual fixed-CLI refusal. Use only fresh output copies for replays to preserve the manifest; do not invoke construction/staging against any live Root.

A reviewer setup failure used PR4 instead of each descriptor's explicit git_commit; `FREEZE_SETUP_ATTEMPT_01.json` records it as an independent fixture-setup error, not a candidate failure. It was corrected to fixed INPUT_BINDINGS original_descriptors[].git_commit and hash-verified; no fallback mutable checkout was used.

All original failed candidates, R3 evidence and fixed Cloud source bytes remain unchanged. No real Root/state/ledger/SQLite, provider, QQ, Worker, signature, payment, deployment, activation or economic run occurred. Native Linux atomic/CAS/durability, genuine Root/Registry acceptance and actual caller activation-pointer CAS are NOT_QUALIFIED by this delivery. Stage custody and signatures/runtime authority must remain separate.
