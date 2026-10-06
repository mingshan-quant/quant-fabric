# Runtime visibility r2: two independent counterexamples

Same original Cloud task/branch. This successor changes only the pure projector
for the two r1 independent findings. Frozen r1 payload800c21cd and metadata
a62656f8, its original tests, fixtures, source bindings and SQL helper remain
unchanged. `negative-reproduction.json` preserves exact frozen-source results:
counts=[] raises unhandled AttributeError; a missing requested task produces
coverage_complete=true/active_header_count=0 without query scope.

Counts now require a JSON object with exactly operations/other/economic, each
a nonnegative integer no larger than2^63-1. Missing/null/list/string/boolean,
float, extra/missing keys or invalid values yield the existing explicit UNKNOWN
window with null counts and a fixed coverage/count gap. No missing field defaults
to zero. Legitimate integer zero still needs the original covered closed window.
The stdin CLI returns this explicit UNKNOWN JSON normally, without traceback or
input/body echo; it still executes no commands or source readers.

Canonical output always adds `query_scope`: requested IDs, observed IDs, missing
requested IDs, mode and count scope. A requested ID without an observed latest
task header adds REQUESTED_TASK_HEADER_NOT_OBSERVED, sets coverage_complete=false
and active_header_count=null. This applies to mixed subsets and unavailable or
invalid source. Found terminal-only subset zero remains legitimate and labeled
REQUESTED_TASK_IDS_ONLY. Unfiltered counts apply only to available bounded
canonical headers. `system_total_coverage=false` in both cases: neither is a
whole-system zero. task_header_count remains an explicitly scoped observed count.

Existing status/hash/clock/privacy validation, task/result/claim association,
research ceiling, fee/account UNKNOWN and readonly SQL contract are retained.
Only a two-site33-line diff is introduced; see runtime_delta_from_r1.patch.
Interface schema /1 remains additive; a consumer must display query_scope with
counts and may not discard the missing-request gap or relabel subset zero.

Run just the new cases from this directory:

```sh
python test_review_counterexamples.py
```

Nine tests passed in0.113s, including the two frozen r1 reproductions, malformed
counts, values/defaults, covered zero, all-missing/mixed filters, legitimate subset
zero, source absence/conflict and stdin output. They load only pinned synthetic
r1 input and pure frozen projector. No old20+1 suite, SQL, production/source
reader, observer, services, Provider or Worker was invoked. The example missing
selection output is synthetic offline evidence, not a live task lookup.

Runtime closure: new candidate/runtime_visibility.py plus the already frozen r1
canonical_headers.py (7124B/90f19133...). Do not duplicate/relabel that helper;
the original integrator must explicitly bind its import to the new projector
path/hash. Exact original dependency identities are in source-index.json. The
original mode=ro+query_only, dedicated connection, fixed fields/budgets and OS/WAL
qualifications still apply; this repair changes none of them. Actual consumer
binding, natural snapshot return, independent review and onsite GO remain
unverified. The candidate does not require its own future receipt to be built.

This is engineering custody only. Mac remains onsite integrator and parent/Dot
owns the control queue. Reported communication-r4 adoption is a separate event;
no installer or control path was changed here. Finance remains HELD, historical
fees UNKNOWN; no Root, production, signature, budget,001 or002 operation.
