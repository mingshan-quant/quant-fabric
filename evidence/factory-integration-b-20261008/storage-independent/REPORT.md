# Storage R2 Independent Pure-Interface Review

## Findings

No blocking defect found within the requested R2 pure-interface scope and its
explicit original-consumer preconditions. Verdict:
PASS_WITH_EXPLICIT_CONSUMER_PRECONDITIONS / NOT_ADOPTED.

This reviewer did not implement the storage module or its Builder tests. The
reviewer's separate snapshot authorship does not cover this storage implementation.
Only this independent-r2 directory was written. No implementation, Builder test,
delivery manifest, README, R1 preimage or historical snapshot freeze was changed.

This is a scoped independent engineering result, not Registry consumption,
production acceptance, live-disk qualification or a new execution permission.

## Fixed Inputs

- Source: /Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs/runtime/worker/qf_research_storage_budget.py
  SHA256 93e621fad27c8bda942201d839c621f31bb72548acabb5c07561ffbce1965c80, 18176 bytes.
- Builder test: /Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/main-docs/tests/test_research_storage_budget.py
  SHA256 fcaf76e1710d3db5a8ac4d1121fc2144b27874484f15b2aac7f32302e9647be0, 26721 bytes.
- manifest-r2.json: SHA256 437b2c1ccfc3263ca8622f849b22dc452aeb7897f2d1af7c4c4cf8cae9d4f096.
- README.md: SHA256 2fecd1139f9eb727584538bd583ac45045de9947ef6ff812ff665c02a08291ad.

input-lock.json captures those bytes plus the unchanged manifest.json alias,
Builder report/log/diff, all five declared R1 preimages and the historical snapshot
freeze. R2 manifest identities matched. Raw source/test/manifest/README bytes were
saved under rawfreeze before testing. execution.json and freeze.json check input
identity preservation through the review; the original R1 43-test history remains.

## Boundary Ruling

Accept the corrected boundary: project != whole D. The decimal cap is exactly
2,000,000,000 bytes of project persistent net growth over the original consumer's
explicit controlled D-root union, excluding temporary allocations. It is neither
2 GiB nor all D used space, and does not invent a daily write-I/O cap.

Source lines 55-84 bind project/root identity; 150-165 keep project net distinct
from volume free-space delta; 262-289 require the original project's exact
boundary/current measurements. Same union, not a task-selected subset, must bind
baseline, current and pending project growth. Case/order/separator normalization
is pure Windows path metadata processing, not filesystem resolution.

Independent counterexamples demonstrate that unrelated D growth above 2 GB does
not consume the project cap, while unrelated release cannot hide project growth
over the cap. Entire D, non-D/UNC/parent escape, duplicate/overlapping roots and
more than 16 roots reject; a smaller task-selected union cannot replace the
original consumer scope. No whole-D persistent allocation measurement is required.

Temp exclusion is a sourced measurement contract, not an inferred directory-name
rule. The module cannot authenticate whether a claimed persistent_bytes actually
excludes temp; the actual measurement owner must prove attribution, full union,
resolved ownership and alias/hardlink/sparse/compression handling. Our fixture
excludes temp from the persistent net but includes its volume/peak pressure.
These fixture roots are not actual or newly configured project roots.

## Window And Unknowns

Source lines 87-107 use Asia/Shanghai half-open [06:00, next 06:00) windows.
Original timestamp/offset is retained. The first full business day starts at the
strictly next 06:00 after actual adoption, including adoption exactly at 06:00;
its end is one day later. ACTIVE_FULL_WINDOW means the window is active, not that
an entire compliant day has completed. Adoption itself is an externally supplied
fact, not something source creation or a test run establishes.

Independent tests cover microsecond boundary/UTC-offset equivalence, adoption
just before/exactly at/just after 06:00, partial/future/unadopted windows and
rollover. Cross-boundary interval facts are not prorated or silently reused as a
new day's baseline. Exact new-day 06:00 measured baseline is required.

Missing persistent values/basis/scope/project identity/source, bounds, pending,
reserve, replay coverage or current free space block; unknown net and counters
stay None, never zero. Explicit identical measured boundary snapshots can prove
zero. Changed equal-time snapshots cannot. Invalid bool/negative/float/string or
out-of-range byte values reject rather than coerce to zero.

## Pressure, Counters And Replay

Source lines 290-324 independently apply project growth and volume-space checks:

    max(0, project_net) + pending_project_growth + requested_growth <= 2000000000
    volume_free - pending_shared_D_peak - requested_aggregate_peak >= recovery_reserve

Either growth pressure OR space pressure blocks the requested task. Both blockers
can appear together. Equality passes, one byte over the cap or below the reserve
blocks. Shared-D pending peak affects headroom, not project growth. Peak must
cover persistent growth plus temp and replacement overlap; unknown, understated
or inconsistent peaks do not provide ALLOW. Negative net never creates extra
budget credit. Cleanup promises do not discount the space calculation.

Source lines 166-200 retain generated, write, signed persistent net, cleanup and
temp peak separately. Independent divergent counter fixtures preserve each
amount, leaving unsourced/mismatched/missing categories unknown; volume delta
never substitutes for persistent allocation or I/O.

Source lines 326-355 block task replay, same-task input conflict and cross-task
duplicate input regardless of RUNNING/COMPLETED/FAILED/UNKNOWN historical state.
Missing/incomplete/stale/future index evidence does not become an empty index;
257 entries reject. Replayed sample identity and nonincreasing intervals reject.
ALLOW creates no reservation. The existing consumer must serialize evaluation,
claim, pending allocations and execution; this review adds no ledger or queue.

## Verification Evidence

- Builder test rerun: 56 tests, exit 0, 0.027s, raw builder-stderr.txt.
- Independently authored tests: 29 tests, exit 0, 0.028s, raw independent-stderr.txt.
- execution.json retains actual interpreter, argv, cwd, UTC timestamps and output hashes.
- case-evidence.json retains synthetic original inputs, results and expected exceptions.
- No implementation inputs mutated; repeated pure calls return identical results.
- Pure-call audit observed no open/socket/subprocess/os side effects on the tested
  paths. Static imports were limited to datetime, pathlib, re and zoneinfo.

This was local macOS Python 3.13.3 execution. Standard-library module loading and
bounded local evidence capture are not disk measurement by the storage interface.
No repository-wide discovery, Worker start, network, paid/model call, actual
Windows access, production write, filesystem scan or deletion occurred.

## Remaining Qualification

Actual consumer adoption: NOT_ADOPTED. No live consumer receipt or live file
allocation measurements were supplied or verified in this review. Actual root
completeness/exclusions, boundary allocation, write/generated/cleanup/temp-peak
instrumentation, concurrency/recovery evidence and sustained full-day compliance
remain unqualified. Input strings labelled source are not execution proof.

Real adoption requires the existing original consumer to supply coherent sourced
facts and preserve the existing claim/index/pending ownership. It must handle
invalid-interface exceptions fail closed. This result authorizes no production
deployment, real disk cap claim, global research freeze or unrelated-work stop.
No scanner, ledger, daemon or competing consumer was created.

The prior pause was Main coordination, not Owner stopping storage. See
PAUSE_WORDING_CORRECTION.md. Historical PAUSED_BY_USER shorthand remains unchanged
in the old snapshot freeze and is explicitly not an Owner-stop attribution.
