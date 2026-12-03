# 表达式面板原型与 S24 后等待审计

运行键：`GPT-EXPR-20261204T0310-JST`。基线 `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`。本轮由明山直接指定 GPT 写原型与一致性检查、Main 接签包与 Hub。只新增文件；不动 Main 共享安装器、签包、执行器、SOP，也未签包或交易。

## 结论先行

**有可审代码和已复现的阻断反例；没有实际候选 S24 或实盘完成回执。** `QFExpressionPanel` 从全池闭合行情重算，复用 `alpha_factory.Panel.eval` 和 `vec_panel_screen.book`。单文件构建器从原源码取闭包，可在现有策略文件大小边界内内嵌规则参数，不靠 Hub 转发任意 config。

同一开发窗的原决策带是比较原件，不是新策略的信号输入。时间对齐为研究执行行 r 对应 Freqtrade 决策 K 线 r−1，固定原候选相位。历史回测终点的人工平仓只在显式有限回放边界生效；不能把它当持续规则的每次数据末尾退出。

独立复核推翻了“直接复用原算子就保证递归一致”的假设：原 `ts_mean`、`ts_std`、`ts_corr` 及含 std 的字段可受很久以前的浮点累计影响，制造选币差异。它不是用 `allclose` 能接受的误差。原型保留原件语义，把反例单独给 Main 修同源算子；其他候选仍逐份并行推进，不等所有方法完成。

## 新增代码

| 文件 | 消费者与作用 |
|---|---|
| `tools/expression_panel.py` | 同源信号核心、固定时钟/全池缺数、单文件策略构建器 |
| `producer/expression_panel_strategy.py` | Freqtrade DataProvider 适配器；不读历史录制带 |
| `tools/check_expression_panel_parity.py` | 核原 PACKET、RECEIPT、行情成员哈希，逐个原决策比较币与方向 |
| `tests/test_expression_panel.py` | 原 export_fine_book 函数 AST 作为独立 oracle；合成数据不是盈利证据 |
| `tests/diagnostic_expression_panel_recursion.py` | 已知递归反例；发现离散决策变化退出 1，不能合并进“全绿”成绩 |

核心不下单、不调杠杆、不自发资格。适配器未接既有受保护 native hooks 时，LIVE stake 为 0。Main 必须复用现 `position_policy` 与一次性 AccountGate，不能把研究默认预算直接带入真钱。

## 最短复跑

在本 PR 检出目录（保留基线工具原件），已有 numpy/pandas 环境运行：

```bash
QF_TEST_FREQTRADE_INTERFACE=/absolute/freqtrade/strategy/interface.py python -m unittest discover -s tests -p test_expression_panel.py -v
python tests/diagnostic_expression_panel_recursion.py --source-root . --candidate-root . --output /tmp/expression-recursion.json
python tools/check_expression_panel_parity.py /absolute/original/fine-export --output /tmp/expression-parity.json
python -m tools.expression_panel --source-root . --spec /absolute/original/PanelSpec.json --output /tmp/qf-expression-strategy.py
python docs/research_evidence/20261204_expression_panel/gates/reproduce_wait_branches.py --source-root .
```

`PanelSpec.json` 必须从实际候选原件取值：expression、保持原顺序的 pairs、rebalance_hours、quantile、min_n、first_execution_ms。有限回放可显式给 last_execution_ms；持续规则不用历史数据末尾猜它。构建不会自动授予入场资格。真实候选完整命令、结果文件哈希及引擎身份应由 Main 原任务留存。

递归反例命令目前预期退出 1，应单独运行并保留失败原件。官方 dispatcher 单元的原件是 `freqtrade/freqtrade@2026.11:freqtrade/strategy/interface.py`，Git blob `2df5679398681559754b74559aae5154630f1149`；没取到该原件的默认运行会明确跳过这一项，不能称 16 项均执行。这个测试执行原函数 AST，其他 SDK 依赖仍用桩，并非安装版 Freqtrade 的集成测试。

`check_expression_panel_parity` 遇到原始资金费覆盖或真实 quote/count/taker 列未提供会报 `PARITY_UNAVAILABLE`；不零填、不用近似列顶替。标准导出 OHLCV 足以验证只用其字段的候选，扩展表达式需原 loader 的对应列。实际候选原 PACKET/RECEIPT/行情未提供到本席，因此本轮没有真实候选逐点通过记录。

## 独立反例与裁决

原 `alpha_factory` Git blob `f7b5282f2d44d3e37b25173dedea701d178d9f65`。13 币、2401 小时、seed 44：各币早期不同，最近 240 根完全相同。比较同一决策的全前缀与末 120 根。

- `ts_mean(ret_1h,24)` 全前缀选多 P11/P02、空 P06/P03；末 120 根为并列 `NO_BOOK`。最大横截面分差仅约 3.70e−16，却造成真实的下单方向变化。
- 这个夹具上 `ts_std`、`ts_corr`、`rvol_24h` 等另外出现同类差异。`ret_1h/ret_24h/log_qvol/delta/ts_rank` 对照保持逐分数相同；这不是对其全部可能输入的资格保证。
- 最小修法：Main 在原算子采用窗口自身确定性归约，分块控制内存；算子身份变化后重生证据。不能只在适配器改算法仍声称与粗筛同源，也不能保留旧 PASS。
- 官方 recursive 分析与本全池离散决策检查互补；本席未运行官方 SDK，不把自写诊断命名为 SDK PASS。

## Main 的接入点与交审范围

1. `producer/contract_v1.py` 保持原四个 payload 文件；使用构建器生成单 `strategy.py`。`freqtrade_consumer.config_for` 不转发 `qf_expression_panel`，因此规则参数内嵌到同一签名源码；冲突配置拒绝。
2. 原 `freqtrade_bootstrap.install_hooks` 已替换 stake/leverage 回调，可沿用；`VOL_STOP_SIGNAL_V1` 的实际预算语义需与本规则绑定。不要冒用要求专有字段的 `RULE_PROBE` 或 `FORECAST` 契约。
3. 在最终构建的同一策略、同一候选身份、同一行情和官方固定引擎上做 S24。原带选币相同不证明实际持仓、净差额换手、费用和资金费净值相同；本原型不继承原 tape 的盈利结论。
4. 两项分析 PASS 与自身双费资金费净正落账后，现 DEVELOPMENT 出口自动签发；Main 接既有受保护资格回执与 Hub。修改评价器/真钱执行代码做一次实质差额独审，同版候选不重复人工审批。
5. 采用后回实际 `signed_at → Hub_verified_at → next_legal_signal_at → first_order_at/first_fill_at`。本轮已请求 Main 提供实际候选原件和时刻；未收到不能承诺下一笔几点下。

每份实际生成物仍受 `executor/intake_v1.validate_contents` 的 50,000 字节上限；本轮 44 KB 只是夹具产物，不代表任意大币池都能装入。源码/API已修 `process_only_new_candles=False`，因为官方 dispatcher 仅凭本币时间戳可能漏过跨币晚到的数据；先保证重算正确，CPU负担按实际全池运行计量，不以单元速度冒现场容量。

## 等待拆除：已有原函数复现

完整逐项清单见 `gates/S24_WAIT_AUDIT.md`；原源码定位与 pin 在两个 manifest，不重复复制仓库已有代码。

- **新开发样本签前影子依赖**：`native_signer_profile` 拒绝无 `development_paper_shadow:true` 的独立配置；`native_prepare_forward_paper → publish_development_sample → publish_frozen` 可返回 WAIT_SHADOW。建议 Main 给新开发样本二字段独立配置，prospective=False，保留独立 S24 证据、Root 回执和原签名恢复；不是删除所有签名校验。
- **分析漏接**：保留两项检查，补新面板正数结果到幂等分析任务、PASS 恢复原任务的消费者。旧 H9/部分 configured 分支已有自动分析，不重造全仓流程。
- **固定日历条件**：14 天是现加码条文，不是 DEVELOPMENT 最小额条件；依明山最新指令改为实际扣费证据收缩和策略损失预算。06:30–07:30 切换硬窗口未取得具体事故原件，提出以实际资源锁替代。策略级预算字段在现 policy 尚未消费，不能只改 SOP 后报生效。2×开发 MDD 是示例，不擅自设成生产常数。
- **第二槽**：原 `throughput.decide` 可给 RESOURCE_READY 而 additional=0；复现夹具显示父/已有子完整额度重复扣已占内存的路径。390 MiB 未被本席实测；Main 应按同类负载真实峰值同步实际 HostConfig 和调度声明，或扩 VM，读回第二个真实 claim。
- **保留**：签名、TTL、闭合行情、未知单恢复、实时账户/费用、最小手数与账户回撤控制。这些都防具体故障，不是日历等待。

## 今日路径与验点

本 PR 不阻挡现有空仓签名接替，也不阻挡三份既有规则的每日/每小时新变体独立 S24。Main 按候选逐份列签发时刻与下一合法信号，合格即走现有通路；不等 12/10，不等 #1064，不为凑实单放松 TTL。

本席 03:40 JST 验点交可复跑原型、独立反例、等待审计和 PR。请 Main 收到即取真实候选运行，目标 03:50 JST 在原项回首个结果或首断、原件和下一验点；这是本席交接要求，未收到 Main ACK 前不是其完成承诺。#1064 的现场采用、第二槽和实单回执均由 Main/Mini 原任务核。

每轮只用原有落账时刻算正数→两项→签包→Hub→首单耗时和去重等候数；缺字段记 UNKNOWN，不拿“有进程”“8份以上”或合成正数替代实际供给。
