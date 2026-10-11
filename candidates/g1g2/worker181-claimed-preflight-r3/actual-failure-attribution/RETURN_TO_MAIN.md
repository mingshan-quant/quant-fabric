# Worker181 R3 single-failure attribution

Status: **SOURCE_DIAGNOSTIC_LOSS_PROVEN; ONSITE_INNER_FAILURE_NOT_UNIQUELY_IDENTIFIED**.
Local read-only investigation only. No new Windows task, production/Cloud edit, package rebuild, Provider call or outbound message.

## Actual, Not Inferred

- Task: `qf-r10r2-claimed-preflight181-r3-20261011-001`; canonical7422 registration ->7426 claim/running ->7427 failed/result.
- Claim UTC2026-10-11T14:33:05.179731+00:00 -> result14:33:09.756173+00:00, elapsed4.576442s. This is a returned failure, not a task timeout. Elapsed time is not a per-stage trace.
- Actual181 generation `a7a8bc970939433883f6b39a81654ad9`, VERIFIED/node-bound producer, release identity comparisons MATCH, lease_fence_match.
- Private3448B result SHA `108593e5ad653b41b31a68f6cf3106c3d873d659fae790ad2efea17284505c0d`. Original remains only at:
  `/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1/actual-capture1/PRIVATE_RESULT.json`
- Projection11901B SHA `556b750699bedfd3d34202771829df820172e94d50edf1cc50ed464e95d79fc7`, same capture directory `runlogs/capture-1/stdout`.
- Actual caller INPUT1506B SHA `cafdbad0bfb13a1c67ab9fa6c36ecaa850360799d014475c7aef7fa199e0be14`, same caller directory `bundle/preflight/INPUT.json`.
- Raw private result has no source_predicates key. Projection substitutes {}. Empty failure_reason comes from the ordinary autonomy default, not an observed empty exception message. No raw result, token or arbitrary child output copied into this handoff.

## Source-Proven Localization

All W/module line numbers below refer to exact ZIP members:
`/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/windows-adoption/host177-handoff/release181-preflight-preparation-r3/local-worker-client_windows_v1.1.23.181.zip`
ZIP SHA `b4a4af459252a17a7e77f0631370e9f4324ec431d4968e818b8d3d810b4d9b82`; W SHA `ea7ef0f21e065c41fc1c29f6f3f1be8b546b3d7197df78ef3f36e67d7ca848f7`.

1. W:2986-2994 writes RUNNING active-state and runtime identity, then imports the selected v3 module **before** its inner try. The unique summary literal at2998, with these actual details, locates the caught exception inside `run_D_source_preflight(self, task)` at2996. It is not an initial active-state write failure or initial v3 import failure under this exact dispatch source. Later reads/rechecks can still fail.
2. v3:101-114 validates contract, unadopted state, action, reads custody and package/loaded source, then locks;125-130 invokes bounded native pages/checkpoint read;142-156 observes memory/compute/lifecycle paths;181-193 performs submission and terminal guards. The result contains no stage distinguishing these.
3. Custody: W1045-1082 + v3:32-45 do not inherently disagree. W stores the full passed task, no token stripping; claim context is drawn from the same task (W2833-2858). The claim token is not present in this local projection; local testing uses a clearly synthetic token, never the actual token.
4. Package: `qf_d_readonly_bootstrap.package_materials`:94-181 uses the claimed package ref and actual executing source, not a global D binding ref. It checks manifest/closure/descriptor/policy/11-root extension. v3:48-98 then verifies actual loaded shared modules/methods. Correct request pins plus actual package bytes pass these code paths in the bounded local fixture; native path objects/access on Windows remain unproven.
5. Memory/compute ValueError is converted to an UNKNOWN observation by v3:134-142. Such an error alone is not this outward generic held result; an earlier/later uncaught guard can still be its cause.
6. Native child path has a second information-loss boundary: `qf_d_project_native_pages_absence.NativePages.call`:65-70 maps any nonzero return/negative tree proof/timeout result to `native_page_child_unproven`. The inner code/process facts are not included in this task result. No actual child status or failing operation/root was captured here.

## Minimal Reproducible Counterexample

`reproduce.py` executes exact AST-selected Worker methods, actual v3/readonly/bootstrap/shared modules and exact123 ZIP members/manifest. It uses real local active-state serialization, not the prior WorkerDouble writer. It stops before NativePages construction and denies network/process/ctypes loading. Scratch writes are local-only and removed.

**9 cases met their asserted expectation:**
- Correct original request + Worker methods + package/source checks reach the first native boundary; same direct body also reaches it.
- Claim-context drift, closed instance lock and wrong manifest pin each reject with their own original guard code.
- Yet the three failures become identical five-field held details through the original W2998 catch. Running the original autonomy methods makes them **equal to all fields of this actual private details object**. Its SHA is `20fd09664b1f9a2cf0882fd869c1f1e889368b1503efbffb5346204b4bf1fba8`.
- Already-bound DIO and replaced loaded ProcessScope.launch remain rejected.
- Exact NativePages.call with an inert nonzero-child/no-timeout return rejects with native_page_child_unproven. No child was executed; this is not the real child's returncode.

Thus information loss is a concrete source defect. These negatives are not assertions that the actual claim, lock, manifest or native child was defective. The positive fixture does not prove the real Windows prefix passed.

Explicit doubles: synthetic nonsecret token/held-lock object; clock fixed within recorded lease; inert runtime-identity writer/logger; one D-temp is_dir result; native construction stop. No NTFS query, Windows ABI, real loaded process, actual config initialization or concurrent heartbeat was reproduced.

Command (local only, no source edits):
`python3 -B "/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/deterministic-grant-intake-20261011/read-only/run-role-live-preparation/claimed-preflight181-r3-failure-r1/reproduce.py"`

## Proven Gap Versus Remaining Unknown

**Proven:** W2997-2998 discards the original error code/stage; it returns before outer error archival at W3169-3173. W2891-2903/2877-2888 then fills empty failure_reason and generic retry wording. That wording is not a retry instruction. Later COMMITTING/result custody preserves the already-redacted result (W13324-13331), not a hidden original exception. No basis to demand another broad log/active-state read to recover the discarded code.

**Not proven:** actual in-memory DIO state; active-state path reparse/read-race or context drift at the read instant; Windows executing/imported path identity; per-read source guard; native head/journal/directory failure; terminal path/checkpoint/custody change. No single-root, permissions, timeout, missing-directory or source-tamper diagnosis is asserted. The outer VERIFIED attestation authenticates result custody/release identity, not successful execution of every internal guard.

## Smallest Cloud Handoff, Not a Patch Here

Reuse existing `qf_d_readonly_bootstrap.diagnostic_failure`:321-336, with a source-fixed, finite stage/code set for this v3 call. Preserve failure and every guard. Do not export arbitrary exception text, traceback, argv, environment, names or raw stderr; do not turn UNKNOWN into zero/PASS.

If native child failure is encountered, the same bounded path needs a structured no-secret phase/operation/code and returncode/timeout/tree-exit projection, with source identity; a fixed root ordinal only when actually reached. This closes the two information-loss points together rather than inventing a diagnostic service or broad scan. Cloud owns implementation and new source pins; Main decides any later native action. **No redispatch/retry/rebuild is authorized by this report.**

Author14 / package14 / prior independent source tests retain their stated scope. Cloud verification/run.py Full fixture replaces package and native boundaries and calls pre.run directly; package test_release181.py uses an inert selected-handler/WorkerDouble for dispatch composition. Neither was an actual Windows full invocation, so none supersedes this7427 failure.

## Frozen Investigation Files

- `reproduce.py`:13347B SHA `c75b8c2b8776d411a1dfd46c376310081aa5ffcdd39e0a205dff80c2bb8f6c72`
- `REPRO_RESULTS.json`:3394B SHA `3edf4a1349850536105f7de6d3fca501df32f9332d39ee311e67501b0ab59d07`
- v3 ZIP source SHA `14a855bcdf2172e48a81cbb8e3807d48d8cbfcbf43cbb6af011f322d866fe971`
- bootstrap ZIP source SHA `aa018c2793799263bc8eb2b2fcbc747ecb23e9fd9602a917f00d6293cce18658`
- readonly ZIP source SHA `28950ec72e594a4670c847ea1521603eea7ad1bd97e0b2ebe3412404224338d3`
- native-pages-absence ZIP source SHA `c63c3f4f9653775bbdf47550d3fa062785e755c866ca71dc6a6dbdef9145c7cb`

Source-specific verification and repro only; new economic results0. Actual Provider calls0; inference cost not asserted free. Frozen181, Cloud source, private originals and old failure remain unchanged.
