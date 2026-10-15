# Windows namespace recovery containment R3

This is a narrow forward revision of `9f3bcbe1792276e477bd8489d5181e991d6e9793`. It supersedes that delivery's **automatic old-reader restart**, not its exact ZIP/full namespace verifier, package, build, publisher, backend or helper-cleanup acceptance. Main alone handles actual integration. No Windows/native/production action was performed here.

## Changed behavior

`Transaction.rollback` is now containment-only, shared by ordinary failure and interrupted same-binding `recover`. After the original task is disabled, the owned marker is established, process closure and original locks qualify, and the old/new pointer comparison succeeds, it rechecks the exact bound config. Config drift refuses before pointer restoration. A matching config permits only exact old-pointer/absence restoration; the task remains disabled and the owned stop marker remains. Restoring a pointer is not a current-state-compatible restart.

The normal held status is `HELD_STATE_COMPATIBLE_RESTART_UNPROVEN`; errors retain `HELD_NO_FORCED_RESTART_OR_OVERWRITE` plus a finite `containment_predicate`. Both exit 2. The original failure is retained separately. No `Enable`/`Start` is reachable from rollback or recover. Completed successful adoption cannot be replayed as recovery. Held same-transaction recovery remains available within the original 64-record/56-prior-record bounds and can only re-establish containment; it never gains restart authority through repetition.

`Windows.recovery_preflight` now compares Probe's config SHA to the saved binding. It is called after stop/marker/closure/locks so a mismatch does not skip containment. The critical section also rereads the actual config bytes. Config is never restored to manufacture a match.

This revision deliberately offers **no LKG restart selector or compatibility override**. A later restart requires an applicable source-qualified complete namespace whose reader is compatible with the current retained state, current config recheck and original fences. No future native receipt, research grant or Owner action is needed to review this containment implementation. Native restart remains unimplemented here rather than guessed from a stale old-reader observation.

## Exact reuse and installation mapping

Use original fixed ZIP `36ad1d28224bac49c25d92291c699000384d7a3c010896ae3da8144dd6402119`, raw manifest `424a493dea94cba3a0426885e702ea00deabaaaa2e816e30ebd62a7036f7ca89`, semantic `0a09dbe016e8972ba89acffa4824695ea1a77682ba36d8ceef3094c85766f7d8`, and unchanged 305 members/165 nested. Do not edit Worker193/194/305 or use top-level Recover as installer.

For a future Main-qualified local recovery tool directory, `adopt_namespace.py` in this R3 directory replaces only that maintenance tool's prior same-named file. Co-locate the unchanged `maintenance_host_backend.ps1` and original byte-identical `BINDING_SCHEMA.json`. No Worker or package overlay is involved. CLI remains `verify`, `adopt`, `recover`; fixed-package CLI and binding fields are unchanged. The original R1 README CLI examples still apply, but every statement suggesting an automatic old Host restart is superseded by this document.

`SOURCE_DELTA.patch` and `AUTHOR_RESULTS.json` identify the five changed functions: Transaction.run, rollback, recover, Windows.recovery_preflight and main. All other executable function ASTs match R2. Backend and helper/ZIP/alias/lock code are unchanged. Prior applicable 89+11 source results are reused; obsolete restart assertions are superseded, not rerun or called passing.

## Verification and limitations

`python -B test_containment.py` executes only affected isolated fixtures. It extracts the previous explicit OS adapter class/setup without running its test suite. The two reference traces use the exact pinned195 custody helper's selected functions with explicit own-tempdir lifecycle/source-read/queue/preserve adapters. The old193 resume body is reconstructed mechanically from the pinned305 body and the exact original193->305 diff hunk. No Worker/app module, SDK, network, subprocess, native library or real task is invoked. Synthetic 530KiB is not a real Windows incident or economic result.

Coverage includes normal activation refusal and START_INTENT interruption, retained new-state originals and references, config drift on both paths, foreign pointer/marker, occupied original lock, first-error preservation, repeated held recovery, completed-success repetition refusal, original pointer absence, real Windows adapter's config comparison, and unchanged backend/binding/other ASTs. The first author fixture run failed before transaction because its synthetic Worker lacked `_active_task_state_path`; its source and finite failure record are preserved under `failures/author-fixture-1/`.

No PowerShell parser, CIM, actual ACL, Task, mutex, msvcrt lock, local/native activation or rollback was tested. Source acceptance is not native adoption, D/resource qualification, grant or economic acceptance. No claim/outbox/head/new state/config/charges are rewound. All original failures, Root, expired scopes, 17.760256CNY HELD/UNKNOWN, 100CNY/BJT-day and 2GB/day limits remain unchanged.
