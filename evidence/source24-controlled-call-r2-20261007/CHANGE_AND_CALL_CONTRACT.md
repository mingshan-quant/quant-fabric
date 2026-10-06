# t_9174d027 controlled-call R2: only two independent counterexamples

Continues the original task/branch. Frozen R1 payload b3ec7ad72bfd2ad46117394f9939b3023f2807ce
and metadata527f0c906449aac9571f865f9b7fd4502d003dfa are unchanged, including their
failures. R1 CALL_CONTRACT.md remains the original entry contract except for the
following explicitly versioned corrections. No actual native claim/Provider/Hub
mutation occurred. The Owner <=3CNY single request expires2026-10-07T04:00:00Z;
the deadline, task/body/target, consumed history and original role do not change.

1. After original native COMMIT, reserve_request checks expiry again. If commit
   crossed the deadline, it raises expired_after_commit_spent. The durable
   CONTROLLED_CLAIMED/WIRE_RESERVED events remain SPENT; no refund, rollback,
   restored ticket, replay or send permission. Task remains stickyblocked and
   ordinary task_runs remains empty. TaskBoundGuard also checks expiry after the
   original tracked connection has closed, immediately before its callback
   returns to the original952 send path. That closes the demonstrated software
   commit/close window; it is not a claim of nanosecond atomicity between a clock
   check and physical network I/O across machines.
2. One shared decision_problem validator is used by sdk_call.final_event and
   NativeOnce.collect_verified. Required fields: target_sha256 exactly33db5427…;
   classification from the existing three alternatives; reasons a nonempty array
   of nonblank strings; missing_real_inputs an array of nonblank strings (empty
   allowed); resource_applicability an object with nonblank string status and a
   nonempty reasons array of nonblank strings. The bounded prompt now supplies
   these types. Extra fields are retained. This validates completeness and target
   identity; it does not establish truth, issue a resource, or consume acceptance.
   Missing/wrong fields yield code2 and decision_complete=false plus a concrete
   decision_error. Raw Provider/SDK output and original decision object remain.
   Even original capture exit0 with complete SDK/Provider stop is downgraded if
   this decision is incomplete. Collect-only replay never reserves/runs/sends.

## Public output contract correction

The primary DeepSeek Chat Completions API page was returned in full by an official
domain web search in this turn. It specifies disabled thinking/none effort as
nonthinking, max_tokens as the generated-completion cap, context limits on input
plus generation, and reasoning_tokens as a completion usage breakdown. Thus the
explicit nonthinking max_tokens8192 conditional boundary has public contractual
support. The earlier open/guide timeout is preserved as a technical fetch failure,
not a permissions rejection or permanent missing input. See public-output-contract.json.
No enabled-thinking allowance is added. Actual native SDK final request still
requires original-role ZERO-EGRESS inspection. No actual charge was observed;
cash remains UNKNOWN, never0. A post-response usage check is not substituted for
the pre-send Provider contract. Missing usage is still retained as unknown.

## Next original-role step

Consume these two full runtime files together from their fixed R2 manifest, with
the unchanged exact952 BudgetGuard, f976 native transaction/connection/event
sources, and source717 native_capture. Original Dot/Mac authenticated role owns
actual installed/config/material binding and applicability. First perform the
existing zero-egress final-wire qualification with explicit disabled thinking,
max_tokens8192 and actual role system hash. This requires no future acceptance
of the target under review. If qualified while the same Owner approval remains
effective, use the original once-capture/blocked-card controlled entry from R1's
contract, timeout<=min(150,remaining deadline seconds), then collect only and
deliver the complete decision to the original governance consumer. Do not
unblock/default-dispatch/recreate the existing card, retry an expired/spent
reservation, extend approval, infer a financial grant, or release001/002.

## Selected verification only

python test_r2_boundaries.py > tests-r2.txt 2>&1: six tests pass. The R1 permissive
behaviors are reproduced with the unchanged R1 code on synthetic temporary WAL;
R2 refuses both. Tests use exact native write_txn/_append_event AST and original
capture parser/collector with the same explicit isolated dependency stubs as R1.
Socket and subprocess audit events are prohibited. No SDK/provider is started.
The previous19-case suite is NOT run. Source dependencies are references, not
re-exported historical bodies. QF_ONCE_R1 selects the exact R1 packet; its fixture
helpers accept the original QF_ONCE_* source paths for another isolated reviewer.
