# Verdict: **GO**

**审查对象**
- 被审 commit：`2b0997b56eb89d3be95ef4ce3eee296339a89723`
- 基线：`8dbabeb177d12251daeb2efe9d3c231cbd4cb2ed`（PR113 合入后的 actual Main）
- 风险档：high
- 范围：13 个变更路径的完整前后版本、62 份依赖原文、4 份 REFERENCE_ONLY（只核身份）、固定 R51 科学夹具依赖、28 条新跑日志、历史失败原件。
- 树：1364 个文件，`fe64bf93…`。前后两次绑定一致，HEAD 一致，status 为空。

**本结论不代表以下事项**
- 本次是全新审查，不继承 slice1、R2 或 private3f91 的任何 GO。
- 只覆盖本 slice 源码，不构成五项交付验收、24 小时窗、LIVE、真实 GitHub CI、平台分支保护、tag、发布或采用。
- 请求 effort 为 high，没有平台证明。

---

## 一、对前序阻断项（KR1 / 原 B1）的核验

### 1. typed 源不可用的范围
- `cost_application_runtime_v1.original_context` 只把 `str(exc)=="history_loaded_source_changed"` 的 ValueError 转成 `OriginalSourceUnavailable`；其他 ValueError 原样上抛。
- `OriginalSourceUnavailable` 是 `SourceError` 的子类，`frozen_state` 先显式 `raise` 它，因此不会被包装成 `FrozenStateError`。
- 三处调用都改走 `original_context`：`_local_baseline`、`original()`、`resolve()`。
- `loop.iteration`（poll）和 `ready_job`（admission）都先捕获 `OriginalSourceUnavailable`，再捕获 `SourceError`，子类在前，顺序正确。
- 以下情形保持原有的失败传播，日志已验证：
  - IO 故障：chain test_11 中的 `OSError`。
  - Core 状态故障：test_11 与 optional test 中的 `ValueError`。
  - frozen context 被篡改：test_15、packaging test_90，以及 optional 中的 `FrozenStateError`。

### 2. pending 意图收为 held reservation（`supply_core._finish_intent`）
只有同时满足以下条件，才把 pending 意图提交为 held 预留：
- generator 与 selection_rule 是 cost 原写者的固定值。
- 只有一个候选、一个 job，且去掉 `cost_freeze` 后候选与 job 完全相等。
- status 为 RESERVED，source_protocol 为 V3。
- batch_id 与 `intent["number"]` 以及 batch 本身都一致。
- 该 candidate_hash 尚未出现在 jobs 中。

任一条件不满足即抛 `cost_hold_original_intent_required`。test_malformed 验证了此时 state 字节不变。

满足条件时：
- `freeze/batchN.json` 写入完整原批，其中带 base64 冻结内容。
- job 只追加一次，状态为 `WAIT_HISTORY_BINDING`。
- 不新建策略、不重新编键、不执行。
- `cost_rule_slot` 和 `reevaluation_id` 继续占位，`reserve_locked` 不会再预留第二个。

### 3. 已完成结果不会重跑（`loop.ready_job`）
- 判定"已完成"的独立证据有五种：result.json 存在、`research_exit`、`ended_at`、`recovered_at`、`operation=PACKAGE_EXISTING_RESULT`。
- 已完成时必须同时满足：status 为 `WAIT_HISTORY_BINDING`、operation 正确、result 是普通文件且不是 symlink、哈希等于标记。否则抛 `FrozenStateError`。
- 测试覆盖了标记为 None、`{}`、OTHER、缺 hash、文件缺失、文件被改、标记与文件同时丢失（仅剩 `research_exit`），以及 recover 路径（仅剩 `recovered_at`）。全部不进入 runner。
- runner 本身对已存在的 result.json 也直接返回，构成第二道防线。

### 4. 可选源等待不阻塞普通研究
- `replenish` 的 pending 集合不含 `WAIT_HISTORY_BINDING`，所以 held 的 cost job 不阻塞普通补货。
- test_pending 验证了下一批 B11 能正常生成。
- test_old_manifest、test_reserved、test_completed 验证了普通 job 95/94 仍被分派。

### 5. 首次失败原件已保留
- 已逐份核对：RESULT_READY 反例 R2（`known_source_unavailable_escapes_loop=true`）、marker 前失败、recovered 前失败、110 失败日志。
- 现在 check-09/11/12/21/24/25 对同一批断言全部通过。

---

## 二、有限旧作者回执（IR）

`result_delivery.validate_receipt` 的检查：
- 只有在本地 `allowed_receipt_producers` 中的 origin 才可能被接受。名单要求：list 或 tuple、不超过 8 项、ID 符合正则、无重复。
- 另需满足：`origin != row.producer_id`、`duplicate is True`、receipt_id 由 origin 加 result_sha256 计算。
- 新增 `digest(canonical(row.result)) == row.result_sha256` 检查。
- Hub 响应字段无法扩大范围。

三处调用使用同一个 validator 和同一份本地策略：
- delivery：`upload_once` 在签名器和网络之前读取策略，非法策略直接拒绝。
- 后继观测：`feedback_state.successor_observation` 的异常被收容为 UNKNOWN。
- IR 留存：`save_state` 的 eligible 回调异常被收容为 `ClosureUnavailable`，job 保持 inline。

其他核对：
- 撤回策略后计数回到 0，旧 receipt 文件不删除。
- 不新增 L4、G2 或执行资格。
- 原 110 失败的延期断言现已实现并通过（check-09/21/24/25）。

---

## 三、钉住值与不变量

- `l0_run_files_v1.PINS["supply_core.py"]` 为 `6ff4511…`，等于 after 字节。
- `512e31ff` 和 `ddd64655` 未变。
- `_CURRENT_SCIENCE_S` 未变；supply_core 只改了 `save_state` 和 `_finish_intent`，不涉及科学函数与常量（check-07/08 验证）。
- `LEGACY_71_IDENTITY` 未变，old71 仍按 `l0_legacy_native_mapping_changed` 拒绝（check-09/21）。
- `release_template.json` 未改。当前树上的 R51 构建器按 `cost_application_source_pin` 拒绝（check-00），旧模板没有被重新签发。
- OOS 合并：
  - 两个方法、helper、setUp、模块前缀和 19 个 assert/fail 调用，字面与 AST 都和 7f6e 相等。
  - 原 8 个 cost 测试未改。
  - M1 保持全局 IDLE，分支 `oos_semantic_wait` 为 UNKNOWN。
- workflow：
  - 只把临时 OOS 文件的 normal 与 -O 两条命令替换为 optional 的 normal 与 -O，其余命令未删。
  - `fetch-depth: 0` 和夹具 paths 保留，FrozenScienceCI 通过。
- pointer：63 字节 canonical JSON，与 subject 的 receipt_dir 一致。
- Pack、Gate、runner 与 Main 字节相等。签名、上传、资金、订单、风控代码均未触及。

---

## 四、非阻断发现

### M1（Medium）｜已完成并 held 的 cost 结果没有任何释放路径，等待说明与事实不符

**位置**
- `core/producer/loop.py`，iteration 打包异常分支（约 L240-250）与 ready_job 的 completed 分支（约 L160-172）。
- `core/producer/cost_application_runtime_v1.py`，`source_wait`（约 L48-52）。

**反例**
1. cost job 为 RESULT_READY，打包时触发 typed 异常，被置为 `WAIT_HISTORY_BINDING` 且带 `PACKAGE_EXISTING_RESULT`。
2. 之后旧源被恢复。
3. iteration 的打包循环只处理 RESULT_READY 和 PACK_ERROR；ready_job 对已完成的 job 只做 `continue`。
4. 结果因此永远不会被打包。
5. 但 `release_condition` 写的是 "restore the exact reviewed original history source"，暗示恢复源即可解除，这与 S14"等待须列真实解除条件和负责程序"不符。

**附带影响**
- 只要存在 held cost job，`l0_refinement.check_parent_terminal` 和 `l0_run_files._admission_state` 都不接受 `WAIT_HISTORY_BINDING`。
- 结果是 L0 续研一直停在 `continuing_wait`。不会崩溃；由于 KR4（Mini 上 L0 本来就 fail-closed），当前没有实际影响。

**最小修法**
- 对 `PACKAGE_EXISTING_RESULT` 写单独的 `release_condition`，例如"需另行审查的显式打包恢复；本 slice 未实现"，并指明负责程序。
- slice3 或 Native42 中二选一：
  - 实现"源恢复且 result 哈希一致时，只重试打包、绝不执行"；
  - 或者明确决定 L0 终态集合如何对待 held cost job。

### L1（Low）｜first_received_at 的"不可变"在本地没有跨次强制

**位置**：`core/producer/result_delivery.py`，`upload_once` 中的 `row.update(status="VERIFIED",receipt=doc,…)`（约 L200）。

**反例**
1. row 已经是 VERIFIED，带回执 A（first_received_at 为 08:01）。
2. 维护操作把它改为 RETRY。
3. Hub 返回 duplicate 回执 B，first_received_at 为 09:00，其余字段合法。
4. 校验通过，row 中的回执被替换为 B，IR 和后继观测随即以 B 为准。
5. A 的文件仍在磁盘上，没有删除，但 row 不再指向它。

这不是本 diff 引入的回归，原作者路径一直如此；但与本次 scope 中"immutable first_received_at"的表述不完全一致。

**最小修法**：row 已有 receipt 时，要求新回执的 receipt_id 和 first_received_at 与旧值相等，否则记 `receipt_identity`，不覆盖。

### L2（Low，基线已有）｜CI paths 过滤未包含 cost 夹具

**位置**：`.github/workflows/research-interface-v1.yml` 的 paths（L3-110）。

**反例**：只修改 `tests/fixtures/r41_cost_application_RULE.synthetic_schema.json` 或 `r41_cost_quote_units.synthetic.json` 时不会触发 CI。chain 测试和 optional 测试都依赖这两个文件。

**修法**：加入 `tests/fixtures/r41_cost_*.json`。

### L3（Low，基线已有）｜cost 打包遇到非 typed 异常仍会终止整个循环

**位置**：`loop.py` 打包异常分支中的 `raise`。

**反例**
1. 源可用，但 `freeze/result_delivery.json` 未启用。这是 local-only 时的默认状态。
2. 此时 `pack_new.package` 对 cost 结果抛 `BlockingIOError("cost_only_original_result_delivery_required…")`。
3. 异常被 `raise`，resident 循环每轮都在这里崩溃。

**当前为何不可达**：local-only 没有 Hub status 缓存，`cost_source_present` 为假，cost job 不会被预留；在 Mini 上旧清单也必然先触发 typed 异常。

**要求**：启用 cost 分支前，这类异常须改为 cost 分支内的等待，不能终止循环。

### I1（Info，保留设计分歧）｜已完成结果的标记或字节损坏会让整个循环停止

ready_job 在这种情况下抛 `FrozenStateError`。本审查接受"持久状态损坏属于 Core 故障"，与 packaging test_90/91 的语义一致。另一种读法是 S5 的"cost 失败只暂停 cost"，按那种读法这里也应只暂停 cost 分支。两种立场都保留。

---

## 五、已知风险与证据缺口（保持原条件，本 slice 不计阻断）

- **KR2/KR3**：以下事项都属于 slice3 的强制前置，在此之前不得启用任何 key、签名或包：
  - 同冻结输入的严格 Gate。
  - `AnalysisEvidenceRequired` / `WAIT_ANALYSIS` 调度。
  - 第二次数据解析。
  - 旧签名证据的不可变投影。
  - continuingL0/plan 的修正。
  - runner CLI 修正（`--cache none`、缺 datadir 和 timerange）。
- 当前 Pack 在 `full_package_candidates` 或 light 未启用时，仍可能以 lookahead/recursive 为 UNKNOWN 签策略包，违反 R53§4。由于签名与上传保持禁用，本 slice 不触发。
- **N3**：Native R2 对畸形 result 的 typed 形状拒绝仍属 slice3。本 diff 没有修复它，也没有声称修复。
- **E1**：同一原始配置下的真实 lookahead/recursive 分析原件为 NEEDS_EVIDENCE。派生配置探针不算资格证据。
- **E3**：3363 条全量语料为 UNKNOWN。
- **KR4**：Mini 上 L0、旧 R41 history、V2/pair 选择器全部 fail-closed，需在 Native42/Host43 中解决。

---

## 六、分歧（保留）

- **D1｜真实 CI**：28 条检查不覆盖 isolated-contract 的其余约 90 条命令，以及 test_r51_core_layout 全量（这里只跑了一个方法）。
  - 本次新增的 `validate_receipt` body 哈希检查和 `save_state` 的策略读取，可能影响未运行的测试，例如 continuing_delivery、capacity、turnover、retention 兼容性。
  - 沿用 R2 的 D1 立场：真实 CI 不是本源码 GO 的条件，但按既有流程，合并前必须取得 2b09（或其同字节合并对象）上全部 job 的绿色原始日志。
  - private137 和旧 0fcf 的日志只作历史参考，不能冒充当前结果。
- **D2｜scope 措辞**：Main 写"immutable first_received_at"，我判为本地未强制（L1），不同意把它算作已实现的不变量。
- **D3｜KR1 的定级**：最早的 Core 审查判为阻断，R1 和 R2 下调。本 slice 已关闭其 typed 部分，前次各审查的原判保留不改。

---

## 本次可能漏检/误报/建议新增检查

**可能漏检**
- isolated-contract 的其余测试，以及 r51 CoreLayout 全量，没有在 2b09 上运行。新的 body 哈希校验可能让使用伪造 `result_sha256` 的合成 row 从"可归档"变为 protected，从而使断言失败。
- 无法独立核对 2b09 相对 3f91 的逐字节一致性，只能依赖 Main 的集成回执和 Supply 哈希的一致性。
- SideWork 线程与主循环 held 路径的并发：两者都在 core-write 锁下，但没有并发测试。
- 行号为手工估算，可能有 ±5 行偏差。

**可能误报**
- M1：如果 slice3 已规划显式的打包恢复，且 S14 投影另行标注了等待原因，可降为 Info。
- L1：如果 Hub 侧已保证 duplicate 回执的 first_received_at 恒定，且维护流程从不把 VERIFIED 改回 RETRY，可降为 Info。

**建议新增检查**
1. 已完成 held cost 结果：在源恢复后，`iteration` 不执行且不打包，并且投影中的 `release_condition` 不得声称"恢复源即可解除"。
2. 已有 VERIFIED 回执的 row 遇到 first_received_at 不同的 duplicate 时必须拒绝的反例。
3. workflow paths 自检：所有被 CI 内测试读取的 `tests/fixtures/*` 必须被 paths 覆盖。
4. 在 local-only 且 result_delivery 未启用的前提下，cost RESULT_READY 遇到非 typed 打包异常时，循环不得终止（slice3 修复后加入）。
5. 固定反例集建议新增一条："held 等待标记的解除条件写成源恢复，实际上没有任何释放路径"。

INPUT_SOURCES.json SHA256: 5f8d50aa454ac2d0c0a47457ce5bea73d1c6dca1d9a0b9728ed6d41a978731e5
Blockers: 0