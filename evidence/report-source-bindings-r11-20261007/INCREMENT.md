# R11: two independent R10 report-source counterexamples

Same original Cloud task and branch, same daily-report candidate write surface. R10 payload `c7b8ac399a87686c9c5171ff5d768c0a22a7431f` and metadata `c965f0c1e901a27b32089a3613da7e340145978b` remain frozen with the independent HOLD and historical failures. Source24 R5 remains untouched while its original Root coordinator performs separately applicable onsite qualification.

## Event clock qualification

The R10 blacklist omitted `observed_at` and `collected_at`. Both could be selected from an exact original without any business event clock, then enter a closed window and change its identity. Exact extraction alone was insufficient.

Both pure producer adapter and real getter now share `business_event_selector`. This ABI admits only explicit original `event_at`, `occurred_at` or `transition_at` fields, including bounded nested selectors. Observation, collection, receipt, read, generated, updated, mtime, generic time and unknown field semantics remain unsupported. No original timestamp is renamed or fabricated. A real native source using a different field needs an explicit source-semantic adapter/evidence, not a guessed blacklist extension or this candidate's future signature. Missing event semantics remain SOURCE_UNAVAILABLE and cannot contribute to closed-window facts.

## Current source state

The R10 first screen used the last index row for native/material status. Reversing one card's older created/newer blocked records changed display despite unchanged business identity.

R11 derives latest event per scoped task, parses actual event times and orders deterministically. It retains every original source record. At one maximum event time, equal statuses collapse only for current display; contradictory statuses remain a conflict and display UNKNOWN. The old ABI has no qualified original native version selector, so raw version fields/index IDs cannot choose a winner. Source IDs and reported conflicting statuses are retained for review. This derived current state is neither claim nor acceptance. Multiple scoped task states remain separately present in JSON; the bounded display uses a deterministic latest state.

Only `reporting_evidence.py` and `reporting_front.py` changed. The generator, collector and dimensions are byte-identical to frozen R10; historical getter/sender and causal provenance checks remain. Seven new selected tests passed (0.036s), covering producer/getter rejection, current-state permutations, equal-time conflict, duplicates and separate tasks. Author17/old suites and independent positive combinations were not rerun. First new invocation stopped at a display-string syntax error before any test body; `tests-initial-syntax.txt` preserves it. Corrected code compiled before the successful narrow test run.

## Explicit historical now

The original independent reviewer subsequently confirmed default real `generate` plus real `collect_snapshot` passed, with observed<collection-returned<generated. This is not a natural-entry blocker. Explicit historical `now` is not permission to backdate live reads: fresh real reads after that supplied offline clock still fail COLLECTION_COMPLETION_BEFORE_OBSERVATION. Historical replay must consume original sealed material/consistent offline collector data. R11 preserves the gate and all real read clocks; no causal weakening or production seal rewrite.

Runtime is the same complete five-member closure. Original current-entry/preimage/lock/CAS qualification and same-source current-report replay remain required before adoption, as in R10 `SOURCE_CONTRACT.md`. Original producer hooks and actual missing machine inputs stay unconnected. No sender, live pointer, producer publishing, Root/canonical/queue, claim, grant, signature, paid Provider/Worker or request001/request002 action occurred. Finance remains HELD, historical fees UNKNOWN. Original same independent reviewer should review only these affected boundaries; original Root/Mac retain actual integration.
