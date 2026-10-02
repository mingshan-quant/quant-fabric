# Cloud executor contrast — 20261003

This is one bounded recovery record for `CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926`. This task actually executed Shell and the six permitted current-entry tests. All six passed. This is engineering execution evidence; GitHub publication and Hub custody/acceptance remain separate stages. No production or economic result is claimed.

## Identity and binding

- Delegating Dot/source thread: `01a0f1a4-492a-7010-a3dd-900d27fb90f7`.
- Actual exposed Cloud thread: `01a0fe70-0613-7189-8f0a-9d0c94ae7024`, read from `CODEX_THREAD_ID`.
- Actual runtime environment: `ccarenv_b64_Y2NhcmVudl9hNjFhZTQ3NmQ2OWM4MTkxYjA0MTNlMmJkMTY0ZGY1Ng`, exposed by environment context, successful wait-for-environment response and `CODEX_ENVIRONMENT_ID`. Observed hostname: `e332988c4832`.
- Execution surface: `functions.exec → tools.exec_command`, Bash; checkout `/workspace/quant-fabric`. Python 3.12.14; Git 2.52.0.
- Separate task, turn, Activity and executor IDs are not exposed. Actual model, reasoning effort and tier are not exposed; requested GPT-6.1 Sol / High / Standard is not proof.
- Assignment says environment `quant-fabric-recovery-20261003`, selected saved config `da433677-37a6-4798-a40b-7a38896306b7~asenvcfg_16ab866dff0c8191bd2947b30755c758`, catalog version `3a1f79ff-83b7-4ed8-8c3d-e79ea062a5a6~cecfgver_6ac01bfe821c8191ab43588cc162b1c8`, repository `github-1400728485`, ref `main`. Runtime does not independently expose that config/version/name mapping. No other environment was selected or created.

## Baseline, rules and preservation

Initial checkout was clean on local branch `work` at `d2c32a38ead77a7671b15984ce6178fd3017841a`; origin/main and live `git ls-remote` matched that exact expected baseline. Origin is `https://github.com/aba415319ming/quant-fabric.git`. Local branch/worktree/log/status/diff checks found no existing task branch or changes; remote branch lookup also returned no task branch. The two record paths did not exist. The branch `codex/cloud-executor-contrast-20261003` was then created successfully, without overwriting any existing work.

Read `AGENTS.md`, `README.md`, `docs/CURRENT_STATE.md`, `docs/OPERATING_BOUNDARIES.md`, prior `docs/DOT_CLOUD_FIRST_TASK_RECEIPT.md`, and the repository SOP execution copy. Adopted SOP-2.16: `docs/sop/OPERATING_PROFILE_SOP-2.16.md`, 37119 bytes, SHA256 `f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e`. Reads occurred approximately 2026-10-02 21:06–21:07 UTC (2026-10-03 05:06–05:07 Asia/Shanghai). Initial combined output was truncated; omitted SOP passages were read again by ranges. Source metadata in the repository records Drive ID `1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m`, modified 2026-10-02T07:59:21.701Z. No denied Drive material was retried; live Drive freshness is unverified. Narrow delegation controls the writable scope. No repository `.agents` directory exists; `/workspace/.agents` is empty.

## Actual checks and failures

First non-destructive command at `/workspace` proved Python/Git/Shell availability but each of three Git checks returned `fatal: not a git repository (or any of the parent directories): .git`; final exit was 128. That action stopped without a write. `ls -la /workspace` and `rg --files` located the nested checkout in the same environment. A later path inventory also reported `rg: .agents: No such file or directory (os error 2)`; the correct workspace directory was inspected without changing it. Neither is a transport disconnect or uncertain write.

After reading the permitted test file to verify its standard-library-only, read-only behavior, executed exactly:

```sh
python -B tests/test_current_entry.py -v
```

At 2026-10-02T21:07:23.122657Z, exit 0; six tests in 0.002 s, measured whole subprocess 0.084616 s, ended 21:07:23.207271Z. Passing tests: `test_current_homepage`, `test_gates_preserved`, `test_history_not_permanent`, `test_local_links`, `test_no_cloud_or_acceptance_preclaim`, `test_sop_exact_identity`. No broad discovery, project API imports or additional test suites ran. Setup thread `01a0fe69-8415-709b-9622-c39fd8abd06d` and its reported 61 checks are antecedent information, not this task's execution.

Prewrite checks at 21:07:44.609492–21:07:45.537823 UTC again found a clean worktree, baseline remote main and absent remote/local target branch. The remote lookup took 0.903233 s. Detailed command outcomes and timings are in [the dedicated JSON evidence](CLOUD_EXECUTOR_CONTRAST_20261003.json).

## Three stale document-integrity entries

Read `evidence/source-manifest.json` (SHA256 `d688dc6532fbb5d66a071cee5a30087bc1fc9c96e228544ebd14461b046d49ad`) and independently compared the selected indexed current-entry files at 2026-10-02T21:07:08.169109Z. This is a narrow document comparison, not a full repository integrity audit. These are recorded mismatches, not accepted current integrity values; the source index and old records remain untouched.

| File | Indexed bytes / SHA256 | Actual bytes / SHA256 |
| --- | --- | --- |
| AGENTS.md | 4009 / `5ec2e92d9b4c94c75355952cb15d40687e4593c72c0eed2d8c3a8fe08fc29c9e` | 4203 / `c7c883786002f47253e8b9697af34b553db5bf9ea42b38936203bdaf1db9089c` |
| README.md | 5304 / `bba084156aa4ebfb850e2ebb5c6af71375737a89c918c391807b01f792b181b1` | 3754 / `c951c0e2009724a7992485de13dfb9e1fa911a4439cf3580856c1721bb14e2d3` |
| docs/OPERATING_BOUNDARIES.md | 5173 / `3f8ea48f97332e5f44dd10a0cde227d8431bdd087dde6ab2c79ae85dc8f128d4` | 1670 / `badcd933d71c218461b11a6c5d15e5f8d5a798046279a7c323d690ef02b13365` |

## Publication and custody

Publication has not yet been attempted at initial record creation. The next authorized step is a docs-only commit/push, exact remote verification and ordinary Shell continuation in this same task. A later verification receipt will preserve actual outcomes; final commit identity and artifact hashes are returned in the task response to avoid a self-referential hash claim. Any PR must remain draft; no merge or deployment.

This provides a concrete contrast with the old UNKNOWN creation receipt: this thread has executed Shell and bounded checks. It does not diagnose that old failure, establish model superiority or prove the complete Dot→Cloud→GitHub→Hub loop. GitHub delivery becomes evidence for the existing Hub custody chain; no Hub staging, acceptance, independent signature or Registry consumption has occurred in this task. No new qualified economic evidence was generated, and monetary cost is unknown.

No production source, deployment manifests, old records/indexes, credentials, permissions, network configuration, QQ/email, external model APIs, Worker dispatch, trading or large data copies were changed or invoked. Mac/Hermes occupied implementation, Source24, request002, old environments and UNKNOWN request `37fdb3f9-ddf4-4f48-86e0-65b06ac9be18` remain untouched. This task's only file writes are this Markdown record and its dedicated JSON evidence (plus ordinary Git branch/commit/publication metadata). Parent/Dot and the original integrator retain downstream custody responsibility.

