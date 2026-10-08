# Cloud Runtime R2 Narrow Independent Review

## Finding

**CRT-R2-F1 / P2: adjacent retirement uncertainty can still be reported as confirmed retirement.** In frozen `delivery/namespace_installer.py:281`, durable RETIRED.json can exist when an exception occurs after its write or during the final durability/return boundary. The original exception is preserved and the retirement handler at line285 writes RETIRE_UNKNOWN.json with state UNKNOWN. However, `inspect` at line243 checks RETIRED.json first, validates quarantine bytes, and returns RETIRED_CUSTODY_ONLY without examining RETIRE_UNKNOWN.json. Thus a contradictory success/uncertainty journal is promoted to confirmed retirement.

Independent case05 first stages a one-member synthetic tree, then injects an OSError immediately after the original durable RETIRED.json call. It proves the same primary exception is re-raised, both terminal files exist, RETIRE_UNKNOWN=UNKNOWN, but inspect=RETIRED_CUSTODY_ONLY. Quarantined bytes remain and no target restore/delete occurs. This is a receipt/recovery classification defect, not data-loss evidence. It was already possible in R1, was not previously qualified by its narrower pre-receipt-failure control, and is within this request's adjacent inspect/retire UNKNOWN scope. No whole-library re-review was performed.

`CRT_R2_F1_COUNTEREXAMPLE.json` and independent raw test05 persist precise reproduction. Return only this adjacent uncertainty-precedence correction to the original Cloud author: conflicting retirement terminal evidence must remain UNKNOWN and must not authorize confirmed-retirement semantics. Keep quarantine and the primary exception, prohibit restore/delete/retry, and add this exact after-receipt fault control. No author source was edited here.

## Stage Decision

**CRT-C1 CLOSED. QUALIFIED_LIMITED_CREATE_ONLY_STAGE_SOURCE_WITHOUT_RETIRE_OR_ACTIVATION.** The R2 publication-attempt flag now precedes rename; the exact original successful-rename/pre-return interruption records UNKNOWN and inspect UNKNOWN, preserving the first exception and target. A terminal-failure journal cannot retire. Pre-attempt failure stays HELD, attempted-but-not-visible publication stays UNKNOWN, and COMMITTED+failure-terminal is never promoted to success.

**Current onsite status is PENDING_MAIN_FIXED_PARENT_AND_LINUX_PROFILE_EVIDENCE, not unconditional Stage release.** Once Main establishes the precise prerequisites below, this source verdict permits only create-only materialization of the exact49-member R2 bundle with STAGED_NOT_ACCEPTED and activation=false. It does not permit retire/rollback until CRT-R2-F1 is repaired and independently closed. If Main requires the combined installer+rollback contract rather than a strictly stage-only action, that combined qualification remains NOT_QUALIFIED.

Genuine current Root/Registry signatures are **not a prerequisite for pure construction/custody staging**, because no Root grant, acceptance or activation is created by stage. They remain mandatory for the real entry/runtime/activation authority chain. Approval to build or stage must not be labelled approval to activate, execute history, research, provider calls or economic acceptance.

## Main's Exact Onsite Prerequisites

1. First observe the fixed short parent and target identities on the real Hub. If the exact reports parent `/opt/quant-fabric/04_reports/freqtrade-upgrade-capacity-20261007` is absent, Main may perform the separately authorized ordinary engineering creation of **only that new non-Root-configuration reports parent**, root-owned and protected. This review neither creates it nor infers its absence from a local fixture. Do not change Root/governance/canonical/API/activation pointer files, broadly chmod existing ancestors or substitute a different parent/target.
2. After creation, capture real canonical physical ancestor/parent resolution, no symlink aliases, uid/gid/mode, device/inode and expected_parent identity. The new leaf must be root-owned with no group/other write; mode0700 is the restrained option. Main must establish effective protection against noncooperating writers within the allowed trust domain, not merely a permission assertion. The same identity is checked before/after lock and before publish. Actual target `cost-source-namespace-r3` must be ABSENT; any existing empty/nonempty/link/unknown target is a refusal, not permission to replace.
3. Independently bind the real Linux interpreter/candidate49 pins and verify Linux renameat2(RENAME_NOREPLACE), exact-filesystem no-replace/directory fsync support and the actual protected-parent/profile. The author's Cloud Linux fixture is not proof for Main's Hub or filesystem. This Mac review uses an explicitly non-atomic single-process fixture adapter; it cannot supply native atomic/durability qualification. If native availability, lock, fsync or profile is unknown, Stage remains held.
4. Use only exact R2 installer SHA and its new construction/CAS definition; retain exclusive lock, bounded inventory, create-only/fsynced journal, preserved original exceptions, no automatic retries, overwrites or deletion. Consumers use the terminal **state field**, not the HELD.json filename; HELD never implies global target absence or automatic retry authority. Capture actual Stage result and failure/UNKNOWN evidence separately from acceptance. No retire/rollback operation or interpretation of uncertain retirement is qualified by this verdict.
5. Advisory flock and root-owned permissions are **not anti-hostile-root guarantees**. Hostile root, namespace undo, malicious same-uid writer, power-loss recovery and arbitrary concurrent consumers are outside the proof. Eventual retirement additionally needs explicit quiescence; inactive pointer alone is insufficient. The genuine Root/Registry/entry signatures and original activation-pointer CAS/resource/governance chain must be independently handled after custody, before runtime activation.

## Fixed Identity And Reuse

- metadata `8ec32da5a317b4e9dcfc9a778de73119ede3a93e`;
- payload `a161d88160b85fc01f58418392231862c8bc1216`;
- manifest SHA `7c257e79411121b6c1f2f88d3d5094e63fd45124e64c27ccc8d15487c0f3a6ad`;
- actual directory from fixed diff-tree: `evidence/source-namespace-runtime-r2-20261009`;
- installer SHA `c30f233c12893021cfb063329441638f102cb355db2c5c30651b6115e51d5d2b`;
- delivery13 files/139768 bytes, all hash/size verified;
-49 runtime members, exactly48 unchanged bodies verified against this reviewer's frozen R1 members; only namespace_installer.py changes;
- independent AST comparison confines changed functions to stage/inspect/retire. APIs, path/lock/inventory helpers and limits are unchanged;
- installation definition keeps consumer_migration_scope, readonly_entry_contract and required acceptance fields exact. Its five changed top fields are the installer CAS pin, changed-runtime record and successor/status metadata, not a rewritten signature;
- R1 evidence manifest `50f9a808b8b90ab1b2c92fb79c56d2310a7aa250f573a7475ac8b255e74e24ba` and Cloud R3 manifest `7121afb6b3653ad2ac485a171749623ee8b6574c94a44ef1eb2bedfef3711d39` remain unchanged. R1 CRT-C1 failure remains historical; it is not relabelled PASS. R3 drift closure is reused for unchanged sources, not a real Root/runtime claim. The separate readonly-method R2 is not rerun or merged here.

## Affected Tests And Recovery Evidence

The named9 affected author cases were independently rerun, exit0. Six independent cases, exit0, cover exact CRT-C1 primary-exception identity and raw/inspect UNKNOWN, pre-attempt versus ambiguous-attempt controls, COMMITTED+terminal refusal, retirement pre-receipt failure/quarantine, the new contradictory retirement fault, and existing-target/no-retry plus normal STAGED_NOT_ACCEPTED. Test05 PASS means CRT-R2-F1 reproduced, not that retirement recovery passed.

Both suites use actual frozen candidate bytes and owned synthetic roots only. The Linux no_replace function is replaced only in memory by a Mac single-process fixture adapter for remaining control flow. This is explicitly not native Linux atomic/race qualification. No author source/test edits occurred. Original16 and R3 suites were not rerun. The received `CRT_C1_NATIVE_REPLAY.json` records the author's one real Linux renameat2 fixture with synthetic post-return interruption; source pins and corresponding R1/R2 raw states are consistent, but remain author Cloud evidence rather than independently executed Main Hub profile proof.

A retire failure **before** RETIRED.json produces UNKNOWN and keeps quarantine, as previously observed. The new failure **after** that receipt becomes durable exposes the different precedence issue. Stage's repaired HELD/COMMITTED handling does not imply that retirement's RETIRED/RETIRE_UNKNOWN precedence is also repaired. Missing/partial records and primary errors must remain failures, never normal exit or signed acceptance.

## Freeze And Limits

Raw commands/results are saved in AUTHOR_RAW.txt, INDEPENDENT_RAW.txt, test/exit JSON and OBSERVATIONS.json. `INPUT_BINDING.json`, `VERIFIED_49_MEMBERS.json`, independent diff, definition checks, postcheck and evidence manifest bind this R2 separately. Reproduce case05 from `review_r2.py` using fresh output copies; do not run author fixture scripts or installer against real Root paths.

No fetch/checkout, full-library rg, source repair, Hub call, DB/canonical/provider/QQ/state/runtime/activation/Root signature, parent creation, production install or economic action was performed. Actual parent absence/root ownership/native filesystem qualification are Main's future onsite observations, not current reviewer evidence. Construction approval is not activation approval, and this stage-only source verdict is not a complete OS sandbox or rollback-suite qualification.
