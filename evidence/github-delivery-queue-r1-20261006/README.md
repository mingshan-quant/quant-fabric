# Retained queue, one custody delivery per cycle

The original receiver admits up to eight queue requests but then rejects any
queue longer than one. This candidate preserves every request and processes
the first pending identity in queue order, at most once per 45-second cycle.
The minimum interval is 300 seconds. The original observer remains the caller;
no observer, scheduler, credentials, queue, permissions or production paths
are changed by this delivery.

All request shapes and task bindings are checked before any payload dispatch.
Different identities for the same task refuse the cycle, including a conflict
after the first pending entry. Identical duplicates denote the same identity.
Completed identities are skipped only with the original binding, receipt,
published marker and intact staged request/manifest/payload evidence. The
published commit pin is the original receiver's fsynced completion record;
skipping does not make a new remote verification claim. Drift refuses the
cycle instead of silently skipping corrupted custody evidence.

Missing completion evidence stays pending. The existing stage/publish recovery
path checks immutable remote feedback, restores its original receipt timestamp
if the local receipt was lost, and detects a successful push whose local marker
was never written. A timeout remains FAILED_CLOSED and pending until recovery;
it is never success, acceptance, a refund or a new model permission. All
completed requests cause no payload fetch, stage, publish or new receipt.
The control queue is only read and never rewritten, removed or reordered.

The candidate is based on the exact installed source SHA52560ca7ed7822af24440460a6bd9a5ddefe7cab30f1ea91b0846497814cc3ee.
The current candidates/g1g2 prefix, MAX_PATH250,32-file/8MB caps and disposable
delivery-refspec correction are retained. Only stage's existing receipt check
is extracted for reuse; publish, Git, bounded_process, locking and packet
validation retain their exact AST. The separate engineering-intake r5
timeout/interrupted fix is untouched. Future-receiver r5 is a separate
research/qualification backend, not a custody-queue repair to install here.

Verification uses explicit synthetic packets/state and FakeGit. The real
run/stage/publish functions execute; subprocess/network execution is blocked.
Fifteen tests pass, including the original singleton counterexample, retained
old + fresh delivery, all-done no-op, identity conflict, late conflict, duplicate
identity, remote-success/push-timeout recovery, unavailable feedback, lost
receipt recovery, conflicting remote receipt, local evidence drift, symlink,
queue cap/invalid request/lineage, lock/interval/deadline and unchanged functions.

Run only these new tests, providing the fixed original source for comparison:

```sh
QF_QUEUE_PARENT=/path/to/ebe9c588/tools/hub_github_delivery.py \
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_queue
```

tests-first.txt records the actual first run:15 tests/0.177s/exit0 on Cloud
Python3.12.14. Actual Hub interpreter/observer qualification and independent
technical review remain for the original Mac/Hermes integration chain. No live
queue/probe replay or old suite ran. The old queue blob ea166be6ebde8ada6a69f6fb6f3ab8f0edcf9aec
and the rejected temporary queue replacement remain historical evidence.

After independent review, Mac can install this exact source through the
existing authorized process, preserve config/state, and observe one genuine
unattended append/return through the original observer. That future test has
not run here. Custody is STAGED_VERIFIED_NOT_ACCEPTED; it proves neither Hermes
claim nor governance decision. Current rules are SOP2.18; old2.16 checkout
and PR4 engineering lineage remain distinct historical sources.
