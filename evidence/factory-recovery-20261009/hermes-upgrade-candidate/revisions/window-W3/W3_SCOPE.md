# W3: failure cleanup and honest service-generation observation

W2/C1/P1/R4 fixed bytes are preserved. This is not a production execution or
independent GO. Main remains the sole window executor; no service, cron, pointer,
live HOME, database or credential was modified by this revision.

## Exact delta

The primary exception is recorded durably as FAILED_KEEP_STOPPED before child
cleanup. Subsequent signal/wait/receipt/close failures have separate cleanup_errors;
the original exception is re-raised rather than replaced by ESRCH. A failed receipt
write is NOT called durable success; it is retained as a cleanup error when possible.

Each Popen child is started in its own session and bound immediately to a Linux
pidfd before any poll/reap. Signals use pidfd_send_signal on that child only, not
kill/killpg of a numeric PID that could have been reused. Failure to acquire an
owned handle never falls back to killing by number. Actual Hub pidfd support was
exercised by the real-child tests. The fixed 3.11 maintenance interpreter is used.

Cleanup has a total 4-second TERM/reap + KILL/reap budget (2+2); every wait receives
a finite remaining timeout. ESRCH is recorded, and wait must still establish
reaping. If not reaped, terminal state is WINDOW_EXIT_HELD_NATIVE_CHILD_NOT_REAPED,
with primary_error, cleanup_errors, native_child and native_cleanup retained. The
Main ingress fence is not released, no services are restarted, and no retry is
automatically launched. This bound concerns child cleanup, not an assertion that
filesystem fsync or arbitrary kernel uninterruptible I/O has a userspace hard bound.

The .pid.json records spawned PID/PGID, phase, start time and /proc starttime ticks.
Its initial pidfd_bound=false precedes handle acquisition; the durable
*_CHILD_PIDFD_BOUND event and native_child in the window receipt record successful
binding. A later process must not use these PID numbers as authority to kill.
Main reconciles the birth identity, actual native process/descendants and R4 journal
before deciding a next phase. Do not restart snapshot/cutover or remove TX evidence.

Even OWN_CHILD_REAPED does not certify absence of all descendants. R4's migration
bwrap retains its existing --die-with-parent behavior; W3 does not expand R4 or
claim a new whole-process-tree kill proof. Main's persistent fence and reconciliation
remain necessary. This avoids signalling an unrelated process group to obtain a
misleading cleanup-success flag.

The service observer still records active PID and raw executable path. It now
records expected_exe, interpreter_path_match and generation_match:
- mismatched/deleted interpreter: generation_match=false and explicit MISMATCH event;
- same path: generation_match=null, NOT_PROVEN_BY_PATH_ONLY, never automatic true.
Actual service namespace/source and business health still require Main's inspection.
whole_upgrade_accepted remains false. Entry identity is compared to the imported
fixed maintenance_window.py, not an assumed independently adopted root mirror.

W3 also recognizes its own revisions/window-W3 layout; root and frozen layouts
derive the same B. The unsigned window template pins the new W3 entry hash only;
alias bindings and all existing approval/fence semantics are retained.

## Directed evidence

test_cleanup.py reuses Boole's exact exception/finally AST-boundary technique and
the active-old-interpreter/new-pointer counterexample without changing Boole's
files. It covers ESRCH, bounded waits, unreaped HELD, no signal without owned pidfd,
already reaped children, receipt failure, mismatch/unknown observation and layout.
Real Hub subprocesses cover TERM-responsive and TERM-ignoring/KILL cases; only
test-owned children are signalled. REAL_CHILD_RESULTS.json preserves timings and
return codes. Mac lacks Linux pidfd; that real-child case is skipped there, not
claimed passed. The initial local mocking limitation is retained separately.

No full native R4 migration or production service invocation was repeated. Alias,
C1/P1 and R4/PM independent qualifications are reused at their existing scopes.
The previous review-cli-R1 targets W2 and is historical after W2 HOLD; Main must
use W3-specific pins/actual review-window binding rather than its old W2 entry pin.
