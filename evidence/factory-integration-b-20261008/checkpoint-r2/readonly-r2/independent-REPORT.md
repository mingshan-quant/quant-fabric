# R2 Affected Independent Method Review

## Decision

**QUALIFIED_LIMITED_C1_C2_CLOSURE_AND_NATIVE_CONTROLLER_LOSS_AUTONOMOUS_CLEANUP_WITH_R1_LIMITED_REUSE.** The previously identified method prerequisites are closed within their stated scope. The method gate is sufficient for Main to perform one original installed-consumer `ReadOnlyPaths=/opt/quant-fabric/14_ledgers` validation using the unchanged original authentication/query chain and the conditions below. This is a method qualification, not evidence that the real query has run/succeeded, not deployment or formal production/economic/Hermes acceptance.

No new blocking defect was found in the two affected cleanup fixes or the supplied single loss observation. Author PASS was not adopted as the verdict: eight independently written offline tests executed the exact selected frozen R2 functions with inert fault mocks and independently cross-checked raw native output, projections, witness identity and terminal/cgroup evidence. All eight passed, exit0. R1's eight native cases were not rerun. Its independently verified 27-file manifest was hash-checked and reused with all old limits and WAL failure intact.

## C1 And C2 Closure

**C1:** `cleanup_client` independently attempts stop, kill and wait through nested finally blocks. The original stop `TimeoutExpired` counterexample now reaches client kill and wait, captures return -9 and preserves the stop exception, so method status stays held rather than silently normal. Additional inert poll error, kill failure, wait timeout and exhausted stop-budget cases preserve errors and fail-held; kill/poll faults do not skip wait. These are exact-function branch tests, not native fault injections or a guarantee that every kill/wait will succeed.

**C2:** `must_hold` rejects a known nonempty cgroup even with an empty recorded-live-PID list, unknown mapping, unknown PID observation, missing terminal proof, missing wait and deadline failure. The original cgroup-only residue now triggers the actual `run_cases` runtime gate, which stops after one case and never invokes the next. An exception from `run_case` similarly becomes unknown FAIL_HELD and blocks further launch. This is no longer only the builder's after-run assertion.

R2 controller SHA `9bdc9e92d4a6f8755b2d4f0d33dbd25fdc7c30e958d177ce4d30c5a08d525a8f`. Only cleanup_client/must_hold/run_cases AST definitions were executed locally; the native controller module and its top-level process/systemd workload were never imported or run.

## One Actual Controller-Loss Observation

The final manifest pins were verified and frozen before tests. Request-embedded native_controller/native_witness/native_suite/loss_fixture bodies are byte-exact to the frozen source files. Received `native-stdout.json` equals `EXECUTION.json.native`, and WITNESS_RETURN/RAW_TERMINAL/RAW_CGROUP equal their raw native witness projections. EXECUTION SHA `8c753fccf303f9e4b4a76170bff80829a050541fe74709ab1f7cb64a53b7c7ee` binds one attempt, SSH exit0, no transport timeout and no R1 replay.

Observed actors and order:

- controller196438 was live, then the outer native suite killed it with SIGKILL and waited, actual return -9;
- witness196439 is a separate sibling process/PGID, not the controller's finally handler. "Independent witness" means process independence, not independent authorship; this independent review is separate from the builder;
- service main196441 and different-session descendant196442 were both present in the measured same service cgroup before the loss;
- witness saw the controller gone and the service still active. No unit/client stop occurred at loss; no witness emergency stop appears. The original controller finally cannot run after SIGKILL;
- witness retained Unit.Ref, captured terminal service metadata, measured empty/absent exact cgroup and missing actor PIDs, then released the reference. Ref/Unref keeps metadata from early collection; no service restart/lifetime extension call appears;
- the outer suite's final stop is after witness completion, return5/Unit not loaded, not fabricated successful stop0 and not the cause of observed cleanup. Controller/witness cleanup errors are empty.

The same service Id and InvocationID `947d2f2c37364c57babf83ebf16f31e7` bind active and terminal observations. Actual terminal is `Result=timeout`, `ActiveState=failed`, `SubState=failed`, `MainPID=0`, `ExecMainCode=2`, `ExecMainStatus=15`. This is **CLD_KILLED / SIGTERM15**, not normal exit0, not normal exit2, and not inferred from RuntimeMax configuration. Descendant waitstatus was not captured; no SIGKILL attribution is invented.

Manager properties observed are RuntimeMax5s, TimeoutStop1s, KillMode=control-group and inactive-or-failed collection. Witness completed in6.120942s and the native suite in6.339445s, within the witness15s budget. Initial cgroup mapping mount30/device0:27/root inode1 and exact group/path match the final mapping. Before members are exactly main196441/descendant196442; afterwards mapping remains known and the cgroup path is absent with pids[]. Controller/client/main/descendant proc observations are all MISSING, not just zombies or unit-not-found. This is complete cleanup evidence for the fixed observed service/process set, not a host-wide or future residual audit.

The loss fixture parent reports ledger R_OK=true/W_OK=false and DB W_OK=false. Main and descendant share the unit mount namespace. Descendant confirms original filter SHA `2d54aeca439d5e534b9de08adead5270e7c26cc7f6ed12fb54737def82c14734`,147 instructions, NNP1/Seccomp2 and wal_present_qualified=false. This particular R2 descendant uses the fixed **parent interpreter**, not the original reader venv; the original cold-reader/rollback evidence is reused only from R1. No claim of a new real-reader/DB SQL test is made.

## Main's One Original-Consumer Validation

The narrow prerequisites no longer require another full matrix or new native fault injection. Main retains responsibility for the next actual integration:

1. Use the original installed wrapper with its original root/release/source pins, original authenticated query/transaction chain, a fresh query ID and no old query replay. R2 helpers are a qualification fixture, not a replacement installed consumer or arbitrary program-launch API.
2. Keep bounded systemd service lifetime/stop/no-restart/cgroup cleanup, original absolute consumer/child deadlines and FAIL_HELD unknown/residual handling. Record actual wrapper/service and child exits plus response validation. R2 loss's expected timeout is not a success code for the real consumer. Merely marking unit inactive cannot replace original child terminal0/response/source binding checks.
3. Verify the actual parent namespace preserves existing authorized feedback/cache writable destinations; R1 proved only an owned fixture marker write, not that business cycle. Retain ledger RO and original cold child147-op guard/NNP. No chmod, guard removal, DB copy or new canonical is qualified.
4. Preserve WAL error as UNKNOWN, actual failures and gaps. A failed/unknown query is valid evidence and must not be relabelled success. This method qualification does not assert natural observer adoption, complete feedback/Git/CAS success, or production/economic acceptance.

## Remaining Limits

Not tested: actual SSH/transport disconnect, entire outer suite or witness death, reboot, native stop-timeout/cgroup-residue fault injection, real Canonical content/header/SQL/journal mode, actual original receiver/Git/CAS cycle, hostile-root or arbitrary cgroup escape, complete OS sandbox, or Atomic DB snapshot. Offline C1/C2 closures must not be described as native fault qualification. The single observed independent witness/autonomous manager cleanup satisfies the requested narrow controller-loss prerequisite, not every communication or power-loss scenario. Original R1 WAL `SQLITE_IOERR_SHMMAP` remains failed/UNKNOWN, not retested or patched.

## Frozen Delivery

Original WAITING.md and its pending STATUS.json remain unchanged historical records; this RESULT.json is the new completed verdict. All25 R2 frozen author inputs are byte-postchecked; reused R1 manifest remains unchanged. `INDEPENDENT_COMMAND.json`, `INDEPENDENT_RAW.txt`, `TEST_RESULT.json`, observations and manifest preserve precise local reproduction. Run only selected frozen function tests in `review_r2.py`, with inert mocks and fresh output when reproducing; do not execute author native scripts.

No Hub/network/native rerun, real DB open/query, installed source change, deployment, model, QQ, external publication or signature occurred. Local test audit hook restricts effects to this output surface; it is not an OS sandbox claim. Main owns subsequent real-query execution and integration, not this reviewer.
