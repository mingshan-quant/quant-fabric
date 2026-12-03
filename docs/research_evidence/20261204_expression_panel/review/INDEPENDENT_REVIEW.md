# 表达式面板独立复核

席位：GPT 独立测试/复核席；未修改表达式核心、策略或共享算子，仅写一致性检查器、测试和证据。原件从 `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e` 取源；先冻结 `INDEPENDENT_PREIMPLEMENTATION.json`，后才读实现席判断及候选源码。本报告尚不对应新完整 Git commit；对应文件 SHA 见 `REVIEW_MANIFEST.json`，根席形成完整 head 后需核同。

## 结论

**PARTIAL：闭合信号与单文件打包原型可交 Main 继续集成；递归一致性已有实证反例，不签真实 SDK、S24、live 采用或收益 GO。**

基础单元检查当前 16 项通过。独立递归诊断是另一条必须同时读的结果：12 个对照/挑战表达式中，6 个发生真实多空集合变化，诊断退出码 1，`RECURSION_COUNTEREXAMPLE.json` 保留每个表达式的原数和两侧持仓。不存在“全部测试通过”的结论；普通单元测试成功不能覆盖该失败。

## 已证范围

1. 测试直接从原 `tools/run_research_block.py` 取 `export_fine_book` 的 AST，原样执行完整函数，未复制其预算带生成/选币循环。仅以确定性原始数组和文件适配 archive/receipt I/O。12 个代表表达式 × 11 个原带点（含终态）共 132 点通过。
2. 13 币矩阵保留冻结列序；`qvol=volume*close`、24h 活跃资格、min_n、floor(n*q)、并列排序、互斥多空、全相等无书、NaN/缺币/缺小时均有测试。缺币不会静默缩小冻结列表，仍按原 V.book 在剩余有效列上决定，并返回 unavailable 原因。
3. 非周一/非 00:00 起点验证了相位按 first_execution_ms 冻结；decision candle open + 1h 对齐 executable open。有限回放末尾 flat 只有显式 last_execution_ms 才发生，连续计算不会因输入末行自动平仓。
4. 原前缀对追加及扰动未来价格的全部旧点保持一致。普通异质行情的足量滚动尾窗与长历史结果一致；后述退化反例推翻其普遍化结论。
5. 同 timestamp 改写纯核心会重算。官方 `interface.py::_analyze_ticker_internal` 原 AST 进一步验证：True 时同 last_date 两次只分析一次且进入清信号分支；候选改 False 后，跨币修订导致两次全 13 币读取，本币 date 不变而 enter_long 从 1 纠正为 0。依赖构造、validator、传输被 stub，因此只称原 dispatcher 分支和实际候选回调单元验证，不称安装 SDK 集成通过。
6. 实际适配器单元验证正确 next-hour 信号、提前/过期拒绝、LIVE 无现行 position_policy 绑定时 stake=0；并未执行订单。
7. 生成件在 `python -I` 隔离子进程中运行，未导入 tools/alpha_factory/vec_panel_screen/panel_from_pit 仓库模块；11 个请求点的 score、side 和状态与源码核心完整相等。只有 IStrategy 导入桩，不是完整 SDK。打包 AST 原算子有固定 Git blob 校验。
8. 时区与 datetime64 的 ms/us/ns 单位等价测试通过；错误时钟、重复、乱序、无时区、原带/原文件字节改写均被拒绝。

## 已证递归缺陷：不能以浮点容差掩盖

合成条件：seed=44，2401 小时 × 13 币，前段不同，末 240 根 close/volume 完全相同；同一个决策分别用全历史和末 120 根，后者足够覆盖所有受测窗口。

| 表达式 | 全历史 vs 尾窗多空 | 最大 score 差 |
|---|---|---:|
| ret_1h、ret_24h、log_qvol、delta(ret_24h,6)、ts_rank(log_qvol,24) | 本例完全相同 | 0 |
| ts_mean(ret_1h,24) | READY 有多空 vs NO_BOOK | 2.32e-16 |
| ts_std(ret_1h,24) | READY 有多空 vs NO_BOOK | 4.50e-16 |
| rvol_24h | READY 有多空 vs NO_BOOK | 3.51e-16 |
| ts_corr(ret_1h,log_qvol,24) | READY 有多空 vs NO_BOOK | 1.04e-13 |
| ts_mean(log_qvol,72) | READY 有多空 vs NO_BOOK | 3.55e-15 |
| ts_std(log_qvol,72) | READY 有多空 vs NO_BOOK | 5.30e-15 |

`ts_mean(cs_rank(ret_1h),6)` 在这一反例未变；这只说明本例未证伪，不能推断整个族已过。首个均值例全历史 long=P11/P02，short=P06/P03，尾窗全部为空。原 `A._ref/_moments` 以首个 finite 为参照并作全前缀 cumsum；改变启动历史改变舍入残差，`V.book` 又以严格大小和全等判定交易。因此这是原共享算子的离散选择缺陷，不是新适配器复制错误。

修正应由共享算子写域承接，并对粗筛、细筛、live 同版消费；若算法变化应登记新方法/候选身份、重生证据并保留旧失败，不可把旧带或小数容差改成通过。也可研究精确固定前缀状态方案，但现候选未实现，不能假设 DataProvider 滚动窗口拥有该状态。

## 原生调用链与未证部分

已读官方 DataProvider、lookahead、recursive、interface 源码：回测 callback 的原始 peer 数据按 slice_date 严格小于 timeframe cutoff；LIVE/Dry-run 走 ohlcv。候选每次 populate 取整个冻结池，计算时只用目标闭合条以前的输入。真实交易所缓存何时提供闭合条、全池刷新与下一根真实开盘成交，仍须 Main 用实际冻结 SDK/配置跑。

官方 RecursiveAnalysis 只选首币最后一行比指标；因此其结果应与本次全池 side 比较分证，不能用首币小数方差替代整个截面交易一致性。真实 `lookahead-analysis`/`recursive-analysis` 未在云端执行（没有可导入 freqtrade），真实 PACKET/RECEIPT、原采集 panel、签包与账户全部未提供。

`check_expression_panel_parity.py` 可直接读 Main 的原 fine export 目录，校验 PACKET→RECEIPT、每个 path_member 的长度及 SHA，再用原 OHLCV 重算逐点对照；输出 PARITY_PASS/FAIL/UNAVAILABLE。它不会读带作 live 信号。原导出缺资金费 known 覆盖、quote_volume/count/taker 真实额外列时明确 UNAVAILABLE，不猜 8h 覆盖，不以 proxy 充真实流量。

当前 LIVE stake=0 是明示止步；最短下一步由 Main 绑定既有 position_policy 与签包/安装消费者，不新增时长等待。信号原型可继续施工；已证递归失败不阻无关就绪候选，但禁止冒该候选经济/采用通过。

## 复跑

基础测试（16 项，包含官方 dispatcher 原 AST）：优先用 `QF_TEST_FREQTRADE_INTERFACE` 指定原件，其次尝试已安装 Freqtrade 的 interface.py，再尝试冻结 checkout 原件及本次切片 fallback。原件 Git blob 必须为 `2df5679398681559754b74559aae5154630f1149`，版本不同明确失败，必须重新审查后改 pin。本 PR 不复制整份第三方源码。原文件缺失时该一项会明确 skip，应报“15 passed + 1 skipped”，不能报“16 项全跑”。

```bash
QF_TEST_SOURCE_ROOT=/workspace/scratch/48ad96244375/r3/source QF_TEST_CANDIDATE_ROOT=/workspace/scratch/48ad96244375/r3/impl QF_TEST_FREQTRADE_INTERFACE=/workspace/scratch/48ad96244375/r3/official/interface.py python /workspace/scratch/48ad96244375/r3/check/tests/test_expression_panel.py
```

已知递归反例（当前预期退出 1，必须独立报告；不是 expectedFailure 绿化）：

```bash
python /workspace/scratch/48ad96244375/r3/check/tests/diagnostic_expression_panel_recursion.py --source-root /workspace/scratch/48ad96244375/r3/source --candidate-root /workspace/scratch/48ad96244375/r3/impl --output /workspace/scratch/48ad96244375/r3/check/RECURSION_COUNTEREXAMPLE.json
```

Main 在实际冻结 checkout 中对原导出目录运行 `python tools/check_expression_panel_parity.py <原导出目录> --source-root <冻结checkout>`。此命令本云已以合成导出原件跑通，但真实目录结果 UNKNOWN。

原件缓存曾由另一席重取同一 Git 内容，初冻文件与当前若干源码仅尾部少一换行；已逐文件核 `sha256(current+b'\n')` 与初冻相等，未发生代码差额。最终文件 SHA 和实际测试输出分别在 REVIEW_MANIFEST.json、BASE_TEST_OUTPUT.txt。
