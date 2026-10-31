# Verdict: **GO**

- 被审 commit：`b45995b35c341129bc13c906560bd9e9d228fc12`（base `2bdfa878…`，source_tree 1413 文件 `f308e6a3…`）
- 审查范围：SOURCE-ONLY A R3。只审源码与随附原始证据，没有使用工具、写入或网络。
- 本 GO 的含义：仅表示 A 源码审查通过。它不是部署、采用、注册、执行、签名或上传许可，也不是经济证据。R2 的总裁决是 NO_GO，本轮没有继承其中任何 GO。
- 回执元数据：
  - 模型 claude-opus-5-5。ROLES 对状态/恢复类改动要求 Opus 5.5·high，实际 effort 以调用方记录为准，本文不自证。
  - 认证来源：claude.ai firstParty（pro），auth_status sha256 `dfc51ec6…`。

## 证据核验

| 项 | 判定 | 依据 |
|---|---|---|
| 测试与本 commit 绑定 | 接受 | Mac N/O 各跑 19 个测试，Core 跑 7 个，全部 OK。ARM 容器 localN/localO 各 19 个，OK。HEAD 与 source_commit 都是 `b45995b`，tracked 树前后一致。19 个测试名与源码逐一对上 |
| 未变库复用 | 接受（沿 R2 明示接受项） | 7 个库文件与旧 GO `2b0997…` 同 blob/sha，新调用的函数体已内联完整 |
| 消费者 | 接受 | grep 原文显示 `local_development` 只有 A 自己读写。`freeze/continuing` 只被 C 在 `continuing_plan.py:272` 按 pointer 的 plan_id 精确读取，`:372` 是 C 自己的写者，没有任何 glob 消费者 |
| 官方裁剪语义 | 接受 | 2026.9 的 `trim_dataframe` 使用 `<= stopdt`，即包含 stop 当日 00:00 那根 K 线 |
| CI 原始日志 | 缺，不阻本源码审 | 与 R2 接受口径一致。发布前须有本 commit 的确定性 CI 原始日志（S11） |

## R2 发现的处置（保留原分歧记录）

| R2 编号 | R3 状态 | 核验 |
|---|---|---|
| **F1［阻断］** | **已修（证实）** | 见下方 F1 详述 |
| **F2［中］** | 已修 | 见下方 F2 详述 |
| **F3［中］** | 已修，并加严预热 | 见下方 F3 详述 |

**F1 详述**
- `runtime_context_v1.py:346-355` 现在做两件事：
  1. 比较"除 binding 外逐项相等"，否则拒绝；
  2. 经 `local_plan` 校验后，返回冻结件里的 `binding.input_version`。
- `local_plan:389-399` 补齐了三项断言：`first_discovery_countable`、`historical_dedup`、`global_total_trials`。
- 测试覆盖：
  - `test_freeze_only_crash_recovers_same_plan_and_pointer` 断言 bound=V1、alias=True、计划文件字节不变；
  - `test_unbound_modified_claim_flags_are_never_adopted` 断言三项被篡改后均被拒，且计划文件和状态文件字节都不变。

**F2 详述**
- holdout、formal_qualification、funding_evidence 三项已进入 identity rule（`:204-207`）。
- `local_plan:398` 用 `identity == _local_identity(context)` 比对，所以代码侧改动会导致 plan_id 变化，并在 `:328` 被拒。

**F3 详述**
- `:180` 新增 `end-start < 2天` 即拒。
- `:178` 新增 `start-2天 <= 旧stop(20260731 00:00)` 即拒。
- 推算：
  - `20260802` 起的窗口，预热从 7/31 00:00 开始，恰好踩到包含在旧 OOS 内的 stop 那根 K 线，被拒（有测试）；
  - 最早合法起点是 `20260803`，预热从 8/1 起。
- 该条件也一并拒绝所有落在旧 IS/OOS 之前或之内的窗口。

## 发现（均非阻断）

### N1［低·待 Main 判定］"别名"不区分纯工程别名与评价规则变更
- **位置**：
  - identity 不含 rules，见 `producer/runtime_context_v1.py:204-209`；
  - 两条别名分支 `:330-335` 和 `:346-355`。
- **反例**：
  1. 复制出 V2，只改 `rules.json` 的 `keep_rules`（或 `costs`），config 和数据都不变。
  2. 由于 identity 和 plan_id 不变，`local_context(V2)` 能通过（它只校验 ranges 和 engine）。
  3. 调用返回成功，`alias_of_existing=True`，`bound=V1`。
- **影响**：回执本身是真实的，V2 的评价也永远不会被使用，所以不构成错报或静默改评价。但"工程别名"的语义被放宽到了评价变更，运维可能误以为新评价已登记。
- **最小修法**：在两条别名分支里比较 `_local_binding(context)["evaluation_sha256"]` 与冻结的 `binding.evaluation_sha256`。不相等时：
  - 要么 raise `local_alias_evaluation_changed`，
  - 要么在回执里加 `evaluation_changed:true`。
  
  并补一例测试。

### N2［低］拒绝路径之前已推进状态高水位
- **位置**：`:345` 先执行 `historical_base(observe=True)`，之后才在 `:348-350` 比较既有计划文件。
- **反例**：pointer 丢失、计划文件被篡改，同时原95中某条已合法变为 PACKAGED。此时调用会以 reconciliation 拒绝，但 `local_original95_status.json` 已被原子改写。
- **影响**：写入的只是单调、合法的观察，不是重置，现有测试因状态不变而未暴露。但这与"拒绝即不写"的直觉不一致。
- **最小修法**：把 `:345` 移到 `:346-350` 的比较之后。或者在文档中明示高水位观察不受拒绝影响。

### N3［低·可用性］非本地 R41 计划也受 100KB 上限约束
- **位置**：`:281-283`。大小检查发生在判断 version 前缀之前。
- **反例**：现场如果存在大于 100KB 的 R41 continuing 计划，A 会以 `local_unbound_plan_bound` 拒绝登记。这是 fail-closed，但属于误拒。
- **最小修法**：先读前缀再限界，或给出现场文件尺寸原证（B/Host）。

### N4［低·健壮性］pointer 为非 dict 时抛 AttributeError 而非 ValueError
- **位置**：`:328` 的 `pointer.get`。
- **影响**：fail-closed，不影响安全，只是错误类型不统一。

### N5［流程］缺本 commit 的 CI 原始日志
- 属于发布前置条件（S11）。另外，workflow 只在 `pull_request` 时触发，Host 采用前须取到本 commit 对应的那次运行原文。

## 本次可能漏检/误报/建议新增检查

- **可能漏检**
  - 现场原 config 能否通过 R3 的 `execution_config`，本审沿用 R2 的接受结论。如果 R2→R3 之间 `execution_config` 有改动，该接受不自动延续；Host 登记前须用现场原件再跑一次（fail-closed，不影响安全）。
  - `closed_jobs_v1.save/load` 和 `_finish_intent` 的函数体未内联，按字节复用旧 GO。
  - 测试中 `S.replenish`/`keep_validation_options` 的完整函数体未内联。它们只作测试反证，不是 A 的调用。
  - F5 hash 映射、实际加载身份和 manifest 覆盖 C/S/I/H，按约定属于 B/Host，未审。
- **可能误报**：N1 若 Main 认定"评价由 binding 冻结已足够"，可撤回为设计选择。N3 若现场没有 R41 计划文件，则无实际影响。
- **建议新增检查**
  1. 最早合法边界正例：`20260803-20260805` 应能登记。
  2. 评价变更别名的测试（对应 N1）。
  3. 恢复分支遇到"语义相等但非 canonical 字节"的计划文件时，钉住的是原字节且字节不改。
  4. 拒绝路径下，高水位文件字节不变（对应 N2）。
  5. 用现场大小的 R41 计划文件夹具验证 N3。
  6. CI 中断言 workflow 实际运行的 commit 等于被审 commit。

INPUT_SOURCES.json SHA256: d398deb89abf332fddededc67fa5303919f94befc3da5d127a057063a9c45d53
Blockers: 0