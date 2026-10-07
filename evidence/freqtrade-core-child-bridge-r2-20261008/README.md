# Core outer successor r2: polling cancellation before cleanup

Engineering candidate only, same Source24 Cloud task and original branch. This
bounded successor closes Hubble's reported P2 in published r1, without replacing
or editing r1 bytes or its custody/acceptance records. Main owns Worker integration.

## Concrete change

In `run_comparison_request`, a BaseException from child launch/polling is remembered
before entering the fallible `confirm_child_exit` finally block. If cleanup raises,
its exception is recorded under `secondary_failures` / `child_cleanup` and the first
cancellation object is rethrown. The original receipt's failure_type stays bound
to that first cancellation. An unconfirmed child exit stays UNKNOWN; successful
cleanup permits HELD, never comparison success. Cleanup is not retried here, and
no second child is spawned. A cleanup-only cancellation is still propagated.

Only this one top-level function changes. Fourteen other top-level functions,
the real cleanup helper, five r1 dependencies and the sole outer remain byte
identical. `SOURCE_DIFF.patch` contains the complete small source delta.
`SOURCE_INDEX.runtime_closure` retains exactly six names; outer is separately
indexed. The new manifest identifies all actual new-namespace members and its
actual payload commit. Do not reuse an r1 manifest identity for this new source.

## Selected evidence

Command from this candidate root:

    python -B delivery/tests/freqtrade_core_child_bridge_r2/test_poll_cleanup_cancel.py

Four selected cases passed with the real unchanged pinned cleanup helper and
only synthetic runtime validation, Popen/child and polling sleep doubles:

- Polling sleep KeyboardInterrupt followed by terminate SystemExit(73): first
  object identity preserved; secondary recorded; persisted UNKNOWN.
- Child poll KeyboardInterrupt followed by terminate SystemExit(73): same result.
- First cancellation followed by confirmed cleanup: persisted HELD and same object.
- Cleanup-only cancellation: propagated as SystemExit, UNKNOWN, not swallowed.

All cases assert one synthetic spawn and no additional child. No native engine,
live subprocess, Provider, Worker dispatch or old test suite was run. The original
published r1 counterexample was reproduced separately using the same helper:
SystemExit replaced KeyboardInterrupt, receipt UNKNOWN and no original primary.
Its full synthetic receipt and counters are preserved in this successor; r1 is
left unchanged. `TEST_RESULT.json` records both native command results immediately.

## Fixed interface and remaining qualification

Sole outer filename and ABI are unchanged:

    <oldC-python> -I -B <absolute-outer.py> --fixed-core-child <absolute-capsule.json> <capsule-sha256>

Outer consumes exactly one actual `run_comparison_request(request,
runtime_records, workspace_root)` return or raised exception. An r2 cancellation
becomes its existing EXCEPTION outcome with the original exception class. It
does not read receipt COMPLETE as a substitute return. RETURN exit0 does not
prove six-group equality or runtime qualification. Main supplies the new exact
comparison pin in the six-field capsule runtime_pins and pins outer separately.

This is not Windows qualification, upload proof or formal acceptance. Existing
gap BOUNDED_PROCESS_HAS_NO_JOB_ACTIVE_ZERO_RECEIPT remains, tree_exit_confirmed
is null. Main must qualify the existing atomic exclusive outcome publication,
actual whole-job exit, all bound originals/equalities and original ZIP receiver
receipt. No new OS filesystem/network sandbox is claimed. Main reports old queue
bbc91bc is custody only. New successor custody and independent review remain to
be performed through the original consumers; no queue is registered here.

Financial HELD, old costs UNKNOWN, original 001/002 and old failures are unchanged.
No merge, deployment, production changes, signing, paid calls or economic runs.
Current rules are SOP2.18 c664affee9b28ddb0887bb7d9f0ada3a57ef87aabb3dff2b620708e90db0b0d2;
PR4/SOP2.16 are separate historical baselines. Actual model routing NOT_EXPOSED.
