# Native collection outcome repair, r5

R4 treated an observed child exit 0 with complete raw/result files as normal
capture even when execution.reason was timeout or interrupted. The pinned
capture's RUN exit interpretation is 124 for timeout and 128+signal (143 for
SIGTERM) for interrupted, before inspecting the child's exit code. Its collect
mode may successfully read those artifacts; successful collection does not mean
a normal native run. The two r4 errors are reproduced and retained in the new
counterexample evidence; r3/r4 and all original report/bundle bytes are unchanged.

R5 adds one condition: execution.reason must be exactly `exited` before entering
CAPTURED_AWAITING_ACCEPTANCE. Missing, unknown, malformed and abnormal reasons
with exit 0 are CAPTURE_FAILED. A native_exit_code of None remains UNKNOWN under the
existing rule. Origin, child exit, raw completeness, result availability and
observed-start checks stay intact. CAPTURED_AWAITING_ACCEPTANCE still requires
real independent acceptance later; no capture state is itself acceptance.

Only test_collect_outcomes was run: 9 tests pass. Its 36 saved records include
two original r4 failures and 31 replay cases. The pinned original capture
identity/lock/collect/finalize/Lines/exit_code implementations are used on
explicitly synthetic temporary files. Existing UNKNOWN/RESERVING/CLAIMED/
DISPATCH_REQUESTED records are seeded only as state-machine inputs. Admission,
resource and invocation projection boundaries are doubles, never valid grants
or signatures; full live authorization is not tested. Reserve, execute, submit,
submission-window and alive probes are forbidden, with zero calls on all
recorded replays. No native child, provider request, signature or money exists.
The first test import's bracket syntax error is preserved in tests-first.txt;
it was fixed before tests ran. Old report/bridge/receiver suites were not rerun.

```sh
QF_INTAKE_R4=/path/to/engineering-review-intake-r4 \
QF_INTAKE_CAPTURE=/path/to/native_run.py \
PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_collect_outcomes
```

Actual backend applicability is now a demonstrated conflict, not a request to
fill a cost field in the old configuration. Mac's current delegation reports a
fresh SSH read of immutable upper a753...: 15149B, no native_review_cost_bound,
expiry 2026-10-02T07:27:28Z. Cloud has not independently read that upper body or
the forthcoming independent review stdout. Both real guard branches lock that
same upper hash and limit resource deadline to upper expiry; an unexpired fresh
start under it is impossible now. The unchanged candidate also requires an
actual original upper cost authorization. Editing role/template, adding a cost
field to old bytes, extending the old ticket or choosing a new resource ID
cannot repair this. Future use needs original-governance versioned adaptation,
genuine applicable resources and independent entry/runtime qualification; none
is constructed or granted here. See applicability-conflict and migration definition.

This delivery is engineering_custody_only on the existing Cloud task/branch.
The proposed notifier is reused unchanged from its fixed r2 Git identity;
existing Root/Registry/guard/capture remain their original identities. No queue,
Hub, Worker, paid/native/provider call, deployment, merge, signature or 001/002
action occurs. GitHub custody and passing collector fixtures are not production
acceptance or proof that the current old backend can start/recover this entry.
