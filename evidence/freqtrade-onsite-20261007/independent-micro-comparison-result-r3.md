# Micro r3 Execution Review

**HELD. No comparison-result or rerun qualification.** Exact remote wrapper/runtime/unit hashes match the reviewed r3 bindings.

## Finding M-R3-1

Baseline2026.8 child35813 exited2 at `qf_freqtrade_engineering_compare.py:212`, `engineering_compare:denied_events_present`; parent reports `child_nonzero`. Candidate2026.9 was not started. Both result files are absent.

The audit hook recorded at least one denial, raised PermissionError, and a caller caught it before the final gate. The code retains only event/reason in memory and persists neither on failure; no path is recorded. **The exact rejected operation cannot be recovered from this run.** This is expected fail-closed behavior, not evidence of a missing SDK dependency, cost disagreement or candidate regression. Reaching line212 means installed imports/version checks and synthetic calculations returned, but their results were neither saved nor validated.

Author handoff: add bounded, secret-safe failure diagnostics within existing scratch outputs; retain all guards. Cover swallowed denials and early import failures. Do not add system read exceptions or install dependencies without the actual denied operation. Exact request, capsule, runtime pins and negative-test inputs are in the JSON. A new attempt needs new reviewed hashes/output; never overwrite or restart r3.

## Actual Boundary Evidence

- Running wrapper: UID65534; private netns; root read-only; four recorded private roots unreadable; AF_INET creation errno97; outside-write errno30.
- `103844838159Z` observer actually sampled main PID35811 ten times during this same InvocationID, with verified transport-body hash. Kernel cgroup reads show512MiB/CPU50%/24tasks and no sampled OOM. This is main-process/cgroup evidence, not direct child-process inspection.
- `103716054447Z` ended before launch with zero active samples and is excluded. Missing post-exit counters are unobserved, not zero.

Only SSH/file reads and an offline AST callback counterexample were performed. The author's17 mocked/AST tests were not rerun and are not installed behavior. No restart, protection change, dependency install or production action.

Full commands, original small outputs, source hashes, qualification and limitations: `independent-micro-comparison-result-r3.json`.

