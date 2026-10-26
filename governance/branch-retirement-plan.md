# 分支处置与恢复索引

本文件记录源码退休决定；动态状态以[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)和原机器账为准。原10-25≤8、10-29≤5期限不重计，旧逾期保留。[旧45分支候选表](https://github.com/aba415319ming/quant-fabric/blob/2cb00372d03284c98a82524ac50499063b7dc0dd/governance/branch-retirement-plan.md)保留原字节。

## R44已执行处置

2026-10-26T16:24:03Z，全部远端分支4个；本索引功能分支另计。PR85合并后观察8个，随后自顶退休下列4头。每头先精确注解tag、远端peeled SHA读回、完整恢复tar流核验，再带旧SHA保护删除ref；本地工作树、未跟踪件与运行物保持。

| 已退休分支 | 完整commit | 恢复tag |
|---|---|---|
| codex/worker193-terminal-archive-20261015 | 329507387c0fee2994082ae35d5997f4e52eb451 | archive-r44-worker193-terminal-archive-20261015-329507387c0f |
| codex/worker193-terminal-recovery-20261015 | 08d42a530c7d40247f051bdd6d61cbef70869730 | archive-r44-worker193-terminal-recovery-20261015-08d42a530c7d |
| codex/freqtrade-runtime-20261007 | ca918c831487a206da8be77b628d1b65dd784524 | archive-r44-freqtrade-runtime-20261007-ca918c831487 |
| codex/onsite-integration-20261006 | 9ffd4d1063f2a90eba5b64b73044aae4b266fa77 | archive-r44-onsite-integration-20261006-9ffd4d1063f2 |

[PR15](https://github.com/aba415319ming/quant-fabric/pull/15)与[PR9](https://github.com/aba415319ming/quant-fabric/pull/9)按被214/thin替代关闭，均未合并。旧qualification、outbox、HELD/UNKNOWN、租约、费用和失败账不变；PR15的19件不在总归档953或现main，已独立保全。

## 继续保留的消费者

| 分支 | 有源消费者 |
|---|---|
| main | 集成基线；发布与现场采用分别验收 |
| codex/hub-deliveries | Hub原receiver的request_branch，控制commit为81df0ee9b102b4f2d0fa91687dc14cb6f2acac7f |
| codex/hub-receipts | 原receiver反馈发布分支，保留幂等回执 |
| codex/source24-loader-offline-20261003 | 原8项工程托管队列仍引用；固定commit核验不替代浮动branch取件 |

现场范围为原receiver配置、缓存控制头、8项队列、17件托管回执和当前214注册投影，无四个退休名的在途匹配。Core695、Native396和Hermes0222按固定源码/制品运行；原队列保留，STAGED_VERIFIED_NOT_ACCEPTED不改称业务接受。

原件指针：OPERATING_LEDGER revision204；Root r44-482-old-four-branch-current-consumers-readonly.stdout.json；Main r44-old-four-exact-archive/RESULT.json与REF_RETIREMENT_RESULT.json。历史main-docs工作树及两件未跟踪Harness安装源保持原位。

## 后续规则

未来提交与PR用中文`[工位:中文名]`，必需CI失败不合并；发布仍需固定来源和实际采用。GitHub General已读回Automatically delete head branches启用，PR85合并后head已消失，未重复改设置。

当前私仓classic保护页面明确提示规则不会执行，须迁至GitHub Team或Enterprise组织账户；虽有admin，main保护仍未生效。此平台缺口保原证，权限/套餐条件变化后原位核验。

以后删除仍逐项核PR、运行、恢复和冷读消费者，精确保源、远端回读、自顶收口；tag冲突保持并核实，不强移。归档只保源码，运行物仍按14完整日及无引用条件处置，物理净回收另测。
