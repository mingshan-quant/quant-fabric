# R58：Main 的最短接线与验点

基线 main `25e028f08be389aaa9bd9f0a2354fb02833223fa`；GPT 仅施工新选择器、原 panel 可选观测参数及测试。Main 独写下列实际消费者。本件不是现场采用回执。

## 首断与最短接法

旧 `run_research_block.handoff_of` 只送全局 BY 内每块一个 best；`export_fine_book` 再要求 current_handoff 成员；`macos_resident_host.Coarse.tick_fine` 发布前再查同一列表，且按最小 p 选题。只增加粗筛/第二槽或只换排序都不能解开这一入口。原 `run_block` 还会把已算完但族统计 UNKNOWN 的块记 WAIT/VERDICT_UNKNOWN，不能再用 DONE 一刀拒绝其中 COMPLETE 的单题。

1. **已有 source journal → 新分配器。** 从同一个冻结 `blocks.jsonl` 前缀，用原 `family_results` 选择实际生效 family 结果，原 `bound_receipt_bytes` 读原 receipt；将 `(line, raw_bytes)` 交 `development_funnel.select_for_fine`。只有原 DONE 或原 SCREENED/WAIT_VERDICT_UNKNOWN 下的 COMPLETE/NEW alpha 坐标参与。传原消费账中已交和在跑 question IDs；`per_family_k` 取当轮实际细筛资源预算，消费后下一轮续取，不是永久题数上限。旧 BY/统计有效数保留原口径，不改历史 receipt 或失败分母。
2. **`export_fine_book` 接原完整坐标。** DEV 出口验证被选 question/receipt/block/spec/inputs/完整 row，不再要求它属于全局 BY 的 current 列表，也不要求 statistical `effective_ids`。`row.status` 限上述两种来源；现有 expr/rebalance/quantile、源文件哈希、闭合K线证明和实际资金费导出原验继续。原 WAIT/VERDICT_UNKNOWN 的 `input_fingerprint` 是 `_null_result_fingerprint(original_fp)`，重算输入后应用同一个原包装比较；不能与裸 `inputs_of` 结果直接比，也不能改原 fingerprint。保留 `qualification=NOT_GRANTED`，不把细筛输入当 S24 通过。
3. **Host 两次消费者同时改。** 出题时按 `fine_priority`（确定的数字）选，不再 `min(row['p'])`；p 可为 None。发布前核已冻结原 receipt/科学题/请求身份仍有效，不重新以 BY 或新 TopK 名单排除已在途原请求；重复请求沿原发布标识恢复。原交付 marker 和真实细筛账去重，不能换一个新ID重送旧题。原 `if self.child is not None:return None` 仅阻本 Host 的粗筛子进程期间启动导出；能否放开要复用现有预算/只读快照说明并行输入边界，不能停掉有效粗筛来制造细筛忙碌。
4. **中筛是诊断/排序，先接可用 DEV 入口。** `middle_screen` 复用原 `vec_panel_screen.run(fees='turnover')`，在同次计算追加 `order_trace`。手续费=冻结账户/场所报价费率×2（明确是报价估计，不冒真实已付佣金）；资金费按原精确结算事件和方向计算。原引擎持仓数量调整已经是差额；其保守 short 重新担保关闭/重开仍是两腿，不能事后相抵掉收费或最小单检查。
5. **最小单缺口不得假装成交。** `filters_at(symbol,time)` 需返回该时点适用市场单过滤器的已钉来源、有效区间、step/min_qty/min_notional/可选max_qty。原连续数量不符合精度/最小额，或缺历史有效元数据，返回 UNKNOWN 与模型诊断，交正式 SDK 处理；不抬高订单、不享用被拒订单的收益。真正净目标相抵在上游无订单/quantity=0，最小额不约束规则数。`executable_net_usdt` 始终 None，表明这个1x采样模型不证明真实可执行收益或经济资格。

**中筛接入的实际位置：** Main 在 `export_fine_book` 原 `L.load`、`A.Panel.eval(expression)` 之后已经持有 ms/open/close/qvol/原资金费/known/signal/eligible；复用这些数组调用 `middle_screen`，不二次取数据或另训练。输入手续费须是已钉基础报价费率，不能把已经翻倍的粗筛 `spec.fee_bps` 再误当基础费率。将结果按原 question+receipt 绑定到原派发记录：`MODEL_COMPLETE` 用 `model_net_usdt` 与 `model_fees_usdt/model_funding_paid_usdt` 作同模型成本排序；`UNKNOWN` 以 `reason/filter_audit.problems/unknown_legs` 分流到原正式 SDK细筛或具体缺件修复，不因诊断未知抹掉这道题。`fine_priority` 仍是可恢复的具体派发顺序；不改源题/分母，不把 `model_net_usdt` 当实际利润或准入。接线后才算选择器→中筛→正式细筛消费，本 PR 本身没有已上线调用者。

**并行首阻核法：** 原 Host 第667行共享子进程判断仍在；新选择器不会自动让粗细同时满槽。Main 以同一次实际粗块完成→导出→原 native READY/RUNNING的时间记录判别其贡献；先消费已完成原receipt的安全只读快照，不能为了忙碌率杀运行中的有效粗块。

最小调用形状（接在原消费者中，不新建服务/队列）：

```python
from core.producer.development_funnel import select_for_fine

raw = read_log_bytes(state / "blocks.jsonl")
selected = family_results(decode_log(raw, state / "blocks.jsonl"))
records = [(line, bound_receipt_bytes(state, line)) for line in selected.values()
           if screened(line)]
allocation = select_for_fine(records, per_family_k=measured_dispatch_budget,
                             delivered=delivered_question_ids, running=running_question_ids)
# bind frozen prefix SHA + chosen original receipt to the existing request;
# resume that request by identity rather than reranking/reissuing it.
for candidate in allocation["current"]:
    consume_development_candidate(candidate)  # Main's original exporter/Host entry
```

`consume_development_candidate` 是此文对 Main 原出口接线的占位名，仓库没有这个已上线函数；不得照此声称消费者已经接通。

## 本轮验收

- GPT：原 receipt 适配、非 BY/非 best 独立题、族统计 UNKNOWN 完整坐标、原科学去重、继续领取、收费/资金费守恒、保守两腿过滤器反例；冻结字节交非施工者审。
- Main 下一自然验点：报实际采用 commit/tag、队列原 source SHA；**原42项之外**具体新 question →导出→READY→RUNNING→DECIDED，各阶段分别计。若0新题，列逐原因计数（已投、科学重复、行未完成、缺费用/数据、无可导出坐标），不以空跑填忙碌率。
- 中筛价格/资金费模型、所用费率来源、过滤器缺口与执行 SDK 差异分别报。第一批正式 SDK 对照有反例即修中筛，不把模型 UNKNOWN 或未解决的研究方法审查挡无关的已合格最小额通路。
- 经济资格/最小实盘签包/现场净目标/自然成交费回流是后续各自原验收；本 PR 不宣称资金或盈利改善。

## 已实测与缺证

合成云微测257,758行/50族/K4选200题约3.63秒；30币721小时、29个日频决策点中筛16次均值0.0235秒，最慢0.0254秒（不含数据读取与信号生成）。不是Mini实际吞吐，不是257,758条新发现。历史原始null未保存的坐标只作启发式排序，分数UNKNOWN，不宣称DSR或已全局去偏。

新21项unittest已过；原main与候选默认V.run的32个同输入结果/旧stats逐值完全相同。原test_vec_panel_screen.py需pytest；当前云默认Python缺pytest，原套件未执行，保留原失败，不以自建假pytest代验。Mini ARM64/官方SDK与实际增产仍由Main原入口核。
