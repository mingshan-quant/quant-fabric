# Worker138 and API repair scope

Observed 2026-10-07 19:04 Asia/Shanghai. Partial maintenance, not final acceptance.

## Actual State

- Original Windows 2026.9 D-volume candidate finished at 18:17:18.659. Exact 17213-byte receipt SHA256 `b2709dee837e2d27b453bab502f8a8c999c8fe04e9c47853d0c3cd9bcd09178f` reached canonical commit5971, `382ab2fb763b62b3d773d6422a6f09a928e70ea23e2a78981ca45779b686b7ed`. This is evidence reception, not task-result settlement or research-runtime activation.
- The API falsely released the original installer at18:07:34 despite a lease renewed to18:22:22. Original task remains `stale_current_task`; late result received409. Do not reset the claim, reinstall, synthesize a result or discard the original outbox. `INSTALL_ORIGINAL_RESULT_RECOVERY.md` in the Hub evidence root describes the remaining exact reconciliation requirement.
- Worker138 publication18:58:29 was followed by native self-update task `worker-self-update-local-01-001-120`; registration19:00:45 and19:00:47 heartbeat show generation `1313bf9e197948229c1c969c82540026`, PID1824, package/source identity matching `worker138-candidate-build.json`. Startup governance completed; lease continuity and fixed candidate observation are still pending at this snapshot.
- Windows Freqtrade research routing remains2026.8. Candidate observation returns newly measured custody, not previously accepted READY, current CLI behavior or economic qualification. The runtime-binding module is pure integration preparation; it is not yet connected to backtesting or recovery handlers.
- Hub Freqtrade2026.9 remains scoped to previously recorded import/material consumers. Old2026.8 runtime and recovery evidence remain intact.

## Repair and Independent Findings

Worker138 fixes an actual evidence-outbox bug: raw payload JSON and retry metadata shared a glob; the old flusher treated the payload as metadata and added error/attempt fields. New scanning requires the exact contained sibling sidecar and preserves original payload/claim. Existing corrupted originals are not retroactively cleaned.

Independent review rejected unpublished137 because it stranded valid relative outbox paths.138 preserves containment while accepting the existing queue writer's relative paths; real queue/failure/success/replay tests cover this counterexample.137 remains rejected and was never published.138's exact code-publication qualification is attached; it is not a Hermes signature, native observation or original task settlement.

The API guard prevents the legacy600-second heuristic from releasing active/fenced/versioned installers. Its first one-file deployment failed because the bootstrap pins API bytes in an owner contract. Both APIs restarted repeatedly; exact old bytes were restored18:25:08 and stable samples18:25:13/18/23 plus a new Worker heartbeat confirmed recovery. This was a real short API interruption, not zero-impact work; Hermes was not restarted. The new API source in this branch is still a candidate at19:04. Complete owner/4-launcher successor binding has separate independent technical qualification; production transaction and formal Hermes/Registry reception remain distinct and pending. Frozen old acceptance is not rewritten.

Hub micro r3 actually ran18:38:45-56 in the protected unit. Old2026.8 child failed `denied_events_present`, with denial detail lost by that candidate's failure path. New2026.9 child was not launched. Protection worked; this is not evidence of new-version cost disagreement. See the attached independent result review. Original Cloud owns the diagnostic/full-core successor, not a concurrent Mac rewrite.

## Sources and Custody

Hub root for complete small originals, packages, preimages and raw output:
`/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007/`.

Google01 Owner original: file `1Trds43z2JUTSxT7Du64X2OoZS-SDJuoY`,10430B, SHA256 `8f4fe6e4abf945fb8b325e62c82134b14929ab4268e1ad643270c99eb9e41b95`; full raw readback matched. Native source message `01a11557-fb09-7ff1-b796-f399523cb88e`, original Mac thread. No historic authority rewritten.

Immutable18:35 partial stage: Google01 `17hqtk8lASuWPknoKIMzcg2ycKixGWvef`,5495B, SHA256 `fd6d54cc739d54576f5793a058df4e6d2024c2f6b09e4d8c8e2a134a66f5ce88`; full raw readback matched. It predates subsequent138 and micro observations. Obsidian coverage must be checked separately.

SOP2.18 unchanged. No denied02 write, new paid grant, financial operation, original research replay, maintenance reopening or five-minute automation. New economic results0. Existing expired governance/financial and research gates remain separate; engineering code publication does not clear them.

Main owns onsite/client/API integration. Original Cloud `01a0fea2-92db-7268-a6ac-326d6661102f` owns core/cashflow candidates. Dots `01a0f1a4-492a-7010-a3dd-900d27fb90f7` was sent the new stage and native-governance reception request; a send receipt is not final operating acceptance. Unfinished manual integration still depends on Main; do not claim it runs after Mac disconnects.
