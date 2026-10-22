# 分支处置计划（候选，未删除）

来源：GitHub App实读完整45分支/35 PR；本PR会另增一个功能分支。总数与活动数分报，不改标签凑数。已开PR依赖10分支（含main）；其它生产/冷读消费者未核全，活动总数UNKNOWN。

目标：2026-10-25T00:00Z≤8、10-29T00:00Z≤5，原期限不重计。Main逐名核消费者及依赖，先给精确head建立不可变归档tag并验读回，再处置被取代分支；本PR不创建tag、不关闭在途、不删除。未知项先保留。归档tag仅保源码，不能代运行恢复。

原在途链：PR15→worker193-terminal-recovery；PR9→onsite-integration；PR8→PR7；PR4→PR3→PR2。先自顶核最终消费者决定合入/退役，保原失败/账/UNKNOWN，不将过时描述当当前执行。

| 分支 | head | 已证消费者/PR | 下一处置与门 |
|---|---|---|---|
| `codex/baseline-qualification-r1` | `06bedbda5770` | merged 1 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/cloud-engineering-step4` | `ebda68d7704f` | open 2; base of 3 | 保留在途/依赖；先核消费者终态 |
| `codex/cloud-executor-contrast-20261003` | `30b337bc398d` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/cloud-executor-incident-20261002` | `64c42014c514` | open 7; base of 8 | 保留在途/依赖；先核消费者终态 |
| `codex/collaboration-receipt-20261003` | `853146f3eb5a` | open 8 | 保留在途/依赖；先核消费者终态 |
| `codex/current-entry-sop216` | `87861f82bafa` | merged 5 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/current-mandate-entry-20261015` | `6fd474cc59c7` | merged 11 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/current-state-native-adoption-20261015` | `c0037051e9e7` | merged 14 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/default-entry-sop217-20261003` | `568d155258f7` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/docs-current-factory-20261014` | `32e5d6df38f2` | merged 10 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/dot-cloud-gap-receipt` | `4b786072811b` | merged 6 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/freqtrade-runtime-20261007` | `ca918c831487` | open 9 | 保留在途/依赖；先核消费者终态 |
| `codex/ft9-capsule-originals-20261015` | `c1090b578c01` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/hermes221-native-adoption-20261015` | `e92a9927a462` | merged 12 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/hub-deliveries` | `81df0ee9b102` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/hub-github-delivery-step4` | `092c33a51d00` | open 3; base of 4 | 保留在途/依赖；先核消费者终态 |
| `codex/hub-receipts` | `a5a56df72f7c` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/material-v2-r13-candidate` | `01de4660b520` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/native-epoch-once-minimal-r3-20261011` | `6c5adcb986f6` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/observer-cron-minimal-r1-20261011` | `30387aaf6f22` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/onsite-integration-20261006` | `9ffd4d1063f2` | UNKNOWN; base of 9 | 保留在途/依赖；先核消费者终态 |
| `codex/r7-canonical-readback-20261015-r1` | `8b8250523d9a` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r11-cp73-current-state-20261018` | `5ffce537fd39` | merged 17 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r11-cp80-current-state-20261018` | `4317e3bc0237` | merged 18 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r11-current-state-20261018-r1` | `9a5dfe2a0334` | merged 16 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-a3-resource-proof-20261021` | `e214237c4def` | merged 31,30 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-entry-source-sop220-20261020` | `6c0717daccfe` | merged 19 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-k-published-recovery-20261021` | `c6d367d589fc` | merged 32 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-m-runtime-source-20261022` | `f1ceae7d4f38` | merged 34,33 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-worker207-source-20261020` | `8db3740b80d4` | merged 22,21,20 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-worker209-lifecycle-20261020` | `bdbba2df36fe` | merged 23 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-worker210-fixed-defaults-20261020` | `04944a46aca3` | merged 24 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-worker211-volume-id-20261020` | `b4c2841882e8` | merged 25 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-worker212-owned-cli-source-20261021` | `2f1271da5fc3` | merged 26 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r19-worker213-activation-recovery-20261021` | `06950f2b0e9a` | merged 29,28,27 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r25-run102-source-20261022` | `194276e017a3` | merged 35 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/r72-recovery-notification` | `290b0b8ac468` | open 4 | 保留在途/依赖；先核消费者终态 |
| `codex/report-native-closure-r4-20261015` | `8c5e0efe9bab` | merged 13 | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/report-sdk216-source-20261015` | `76e9ac836442` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/source24-loader-offline-20261003` | `4e0370c9d5a6` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/worker193-terminal-archive-20261015` | `329507387c0f` | open 15 | 保留在途/依赖；先核消费者终态 |
| `codex/worker193-terminal-recovery-20261015` | `08d42a530c7d` | UNKNOWN; base of 15 | 保留在途/依赖；先核消费者终态 |
| `codex/worker195-legacy-recovery-20261015-r2` | `727690bb3ef9` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `codex/worker305-source-build-20261015` | `40ea1305bfaf` | UNKNOWN | 核运行/冷读引用→精确head归档tag并回读→依赖解除后提删 |
| `main` | `67be1b156181` | UNKNOWN; base of 7,2 | 保留main |

所有非main行共同责任者：Main串行裁定，Cloud/Git施工；tag/删除前必须逐项补消费者实证。缺证保持，不以本表签验收。Main应在目标前解决至少2个已证依赖分支的消费/退役，否则≤8未达如实记缺陷。
