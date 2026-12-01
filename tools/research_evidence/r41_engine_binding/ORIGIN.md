# R41 PR981 frozen engine binding counterexample

- Source: PR #981 head `4b25734d0117f0bdeb63cc3c73f291483ba85576`.
- Code-only repair: `7331817b7e9ff7251b2f852d3322729a3ba9b227`. This is a 7-line addition in producer/runtime_context_v1.py; it is for Main to absorb into the existing PR, not an independent deployment or new PR.
- Patch SHA256: `70f3e4ab44a010306c143e46f5e555c04911944f0e6fb2a6521497668e0e70c9`.
- Reproduction SHA256: `98efb04a8e360f97d83070f925b3920857f1610045d6076be0d3dff6a91b292d`.
- Before output SHA256: `b3e0b6f2b11b2d902255a9f8c92be6720253794e671e92c981f7b4ddf77d6b26`; after: `43d35959c3424eb3df008c7b792942d5c7096b70bbe5d4bb8c65eae6f707b6a3`.

## Finding and result

The original queue reserves a frozen plan, but runner_context does not bind its engine to the active verified runtime before Loop publishes STARTING and opens the two runner logs. Both cross-version directions reach dispatch. The later worker result check rejects the mismatch after execution-file creation; a retry can then require reconciliation of those files.

The repair moves the existing plan/profile predicate ahead of these mutations while retaining the existing late result check. It keeps legacy 2026.10 digest compatibility. For matching 10/10 and 11/11 cases, the existing path still reaches dispatch. For 10/11 and 11/10 it now raises local_result_engine_binding while the queue remains RESERVED and the attempt directory contains no files.

## Reproduce

Use a complete checkout at the source or code-only repair commit, and run:

```sh
QF_R41_SRC=/absolute/path/to/checkout python /absolute/path/to/reservation_business_repro.py
```

The script uses existing public-cache fixtures and the actual make_native_plan, publish, preregister_fresh, reserve, policy/source/plan/job bindings, and run_research functions. It separately checks the installed source paths and 14 loaded-file hashes in an isolated Python interpreter. For the final dispatch-boundary probe, platform/package metadata, resource admission, child environment and child Popen are controlled stand-ins; no actual ARM engine or child process is launched. All mutable queue state and files are temporary fixture state.

Both source and repaired runs were independently repeated by GPT root on 2026-12-01. A separate non-implementing GPT-6.2 Astra Ultra subagent matched three source Git blobs and independently compared the old/new predicates over 24 combinations, including legacy missing digest and new-engine wrong/missing digests: decisions matched. Those 24 predicate cases are distinct from the four business-path runs stored here.

This is a narrowly scoped cloud source/offline verification, not an ARM test, whole-PR approval, field adoption, restored production run, or LIVE GO. Main remains the sole field adopter. The existing exact-head and first real no-key job evidence remain the field acceptance points.
