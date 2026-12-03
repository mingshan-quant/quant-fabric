# R58 漏斗差额非施工者审查

席位：GPT 云端独立规范/代码核证子席；未参与本候选实现。先从 main 原件冻结规范判断后才读别席；在编码前曾提供论文口径与应防故障，非完全盲审。本报告不把同团队独立复算冒称异模型、Mini 或现场核证。

## 冻结范围与结论

**GO：限开发细筛候选分配模块及原面板计算的可选观测差额；不是已接入、ARM64 通过或实盘采用 GO。**

| 文件 | 审定 SHA256 |
|---|---|
| core/producer/development_funnel.py | 8bde89ff99dee4ad3cf47b52aa101407d353cdd2e5da64f6249e6ea9090bc636 |
| tools/vec_panel_screen.py | 746d578cf14848c6d34eb4c0b6824be244bf6e1655aa4400aea627c88dab2f40 |
| tests/test_development_funnel.py | 47b6bb852b6684eae3c6834680bca99644f997da6eba68d3e76c796e90015787 |

原件对照为 main `25e028f08be389aaa9bd9f0a2354fb02833223fa` 的 `run_research_block.py`、`vec_panel_screen.py`、`alpha_factory.py`、`research_batch.py` 与 `macos_resident_host.py`。完整阅读三个候选文件、与原 Vec 的全部 diff，以及所涉粗筛产物、科学身份、原消费者分支。

## 独立反例：v1 三处失败，v2 已修

1. **统计 UNKNOWN 仍偷偷成为开发细筛门。** 原 main `run_block` 的真实控制分支在已完成 SCREENED 但零假设结果 UNKNOWN 时，返回 `WAIT/VERDICT_UNKNOWN`；`family_results` 明确承认这类已筛结果。v1 只收 DONE，合成但结构与原件相同的三个 COMPLETE 坐标全部被 `receipt_not_done` 丢弃。v2 受限接纳原 `QF_ALPHA_FACTORY_V1` + SCREENED + `WAIT/VERDICT_UNKNOWN`，只选 COMPLETE/NEW 行，其他缺输入 WAIT 仍不冒完成。它保留原账状态、统计资格和包装后的 input_fingerprint。
2. **同刻平/开两腿被过滤器净掉。** 原引擎对短仓重新担保按两腿收费；v1 过滤器却把同币同刻 `EXIT +0.01`、`ENTRY -0.01`（价格 100、最低额 5）合成零，回 `PASS_MODEL_AMOUNTS`、检查订单 0。模型确实有一个仅 1 单位金额的 ENTRY，不能冒作没有订单。v2 直接审原引擎已算的每个执行腿；真正差额为零应由上游产生零或不产生订单，不事后抹去已收费的两腿。
3. **上界被冒成精确统计量。** `p_upper_bound=True,p=.1,p_low=.01,p_high=.1` 在 v1 被压成 `[.1,.1]`，v2 保原 `[.01,.1]`。非最佳坐标没有保留的 null 原件时仍记 UNKNOWN，不盗用族最佳的 p。

作者逐项接受并修正，本席没有直接改作者代码。失败版本副本保留于本地 `funnel_review/v1`，失败结果和成功结果均保留，不改失败账。

## 可复跑验证

```bash
python r58/funnel_review_probe.py --source-root r58/funnel_work --original-root r58/funnel_source
PYTHONPATH=r58/funnel_work python -m unittest discover -s r58/funnel_work/tests -p test_development_funnel.py -v
```

- 独立 probe：v1 **23/26**、v2 **26/26**。三失败与上述三反例一一对应。
- 作者用例由本席重跑：**21/21**。
- Probe 对原 `run_block` 只取该函数真实 AST，本体未改；数据加载与上游返回值明确是合成接缝，不冒整厂实跑。
- Probe 在 2 种价格/信号路径 × 3 个费率上直接对比原 Vec 与新 Vec；6 组原输出和原 stats 不变，6 组真实模型订单 trace 的费与 gross−fee−funding 守恒。
- 另验：原始 receipt 与行绑定、坏件不拖无关族、按科学身份去重、消费后 K 外候选继续排到、未见 null 按可能超越计入上界、旧最佳 p 不借给其他坐标、真实零差额无订单、步进不提高目标凑单、未来过滤器不用于过去。
- 本环境默认 Python 无 pytest；本席未把全部旧 pytest 集写成通过。上述直接原函数对照覆盖本差额观测不改原行为的实际风险。

## Main 必须联动的真实接入点

1. `tools/run_research_block.py`：在原 `family_results` + `bound_receipt_bytes` 取得的同一 journal 前缀上调用新选择器，保原 BY 显著性/失败分母；不要只改 handoff 名字或重跑旧题。
2. 同文件 `export_fine_book`：DEV 候选重验时复算同一选择器，保原 question、receipt、输入和行字段匹配。原 `status == DONE` 检查须认识受限的统计 WAIT；当前 UNKNOWN 族的输入指纹用原 `_null_result_fingerprint` 包装，按原契约比对，不改写原指纹。
3. `producer/macos_resident_host.py::tick_fine`：启动前和发布前均用同一个 DEV 分配源；现代码 `questions.append((row['p'],...)); min(questions)` 不接受混合 None/float，接 DEV 时按其 `fine_priority` 等明确顺序取，不能把诊断 p 当入场门。交付标记仍以原 question/receipt 防重复，下一轮传已交/在做身份后自然取 K 外候选。
4. 中筛接入时使用冻结的真实费率来源估计，`fee_bps` 为**未翻倍的原报价费率**，函数内乘 2 一次；不能把已加压的粗筛费率再误认为原账户费率。保同次计算 trace 和成本来源，未知过滤器/步进记模型待复核，不把模型金额提高到最低额凑单。

## 已证明与尚未证明

已证明上述模块的选择/绑定/诊断行为与新旧计算观测差额；没有证明 257,758 个现场粗筛中有多少能新交付、细筛实际吞吐提高多少，也没有证明收益改善。该中筛复用原 1 倍资金、采样保证金与短仓重新担保模型；`executable_net_usdt` 永远为 None，保模型净额供诊断，不能当实盘或交易所可执行净收益。过滤器不匹配时不重放拒单后的仓位路径，因此不能用该净额签经济资格。

下一验只需 Main 在同窗交首个此前未被 BY 放入、科学身份未消费的候选：分配 → 原出口 → 常驻领取 → 新细筛结果各有同 question/receipt 原件；同步记录有效 CPU/墙钟，才可判产能后效。已具备 S24 的签包/实盘链继续并行，不等这项现场产量观察。
