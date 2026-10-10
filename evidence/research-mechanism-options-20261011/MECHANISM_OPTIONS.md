# 三机制家族候选表

状态：仅供原 Cloud 选材与按原接口构造候选；不是实际 catalog、签署、grant、任务或运行结果。本轮只读本地原件和公开一手来源，无 Hub 探测、SDK/Provider、行情复制、信号计算或经济试验。身份、精确字段和源码 SHA 见 [MECHANISM_OPTIONS.json](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/hermes-upgrade/zero-model-research-ready-r1/MECHANISM_OPTIONS.json)。

## 新事实与边界

- Main 正文时间为 **2026-10-10T20:04:01.805712+00:00，即10月11日04:04:01 BJT**，不能用文件名0405代替。当前 custody 为6883B、SHA `4c3ef320179caabfd2c19c18ffdbedac996e4202331344f7fbf0816199926607`，对应旧Git；economic consumer 为20938B、SHA `1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6`。原7152B假设的差异已定位，不再是未知现场依赖；原失败不改，不把源码身份称为实际结果已消费。
- 固定manifest9958B、ZIP458020B于03:55:50 BJT同SHA；沿既有3成员证明，不再重算。9984 futures + 9984 mark + 1248 funding，240预热、9744评价；不是48预览。
- 全部候选共用已暴露的BTC/USDT:USDT、1h、20250601-20260712开发样本。新机制不等于新样本，重分折也不恢复独立OOS。
- [最新Owner第6节](/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/source-reception-20261011/OWNER_SOURCE.txt:53)要求至少3机制家族；本表给出3个可区分、可证伪假设，**不是3个优势、3个获准任务或3次严格评价已完成**。机制不同不代表收益统计独立。

## 排序

按现有可执行材料、追加工程量及信息价值排序，不按预期盈利，不是派发顺序；F2/F3不用等F1为正。

| 顺位 | 家族 | 与现有basis关系 | 现有可表达性 | 首先改变的判断 |
|---|---|---|---|---|
| 1 / F1 | 合约成交价/mark偏离收敛 | 同族，复用现成固定候选 | 已渲染并全量跑过特征，真实引擎/现金流未跑 | mark条件比纯价格方向是否增加价值 |
| 2 / F2 | 纯价格时序动量 | 异族，不以mark/basis作信号 | 已有close与滞后pct_change/fresh_true；新合同/源码待原编译器生成 | 是否应扩大不依赖basis的方向延续供给 |
| 3 / F3 | 短时冲击反转 | 异族，短冲击均值回归；不是同周期F2机械翻向 | 已有close、prior rolling_z；新合同/源码待生成 | 可见反弹究竟可交易，还是被成本/延迟吞掉 |

### F1：保留旧候选，但不把mark当可交易现货

令行t的 `p=close[t-1]`、`m=mark_close[t-1]`、`b=p/m-1`、`db=diff(b)`、`r=pct_change(p,1)`。沿现成合同：新出现 `b<0,db>0,r>0` 做多；反向做空；多头在 `b>=0 or r<0` 退出，空头对称。风险项沿原合同，不能静默调参。

可核代码：原Git `f514328c42ba35bd17f1c8d22ec1bcad53877352:evidence/g1-full-material-consumer-r2-20261007/fixtures/rendered-strategy.py`，SHA `8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de`。2026-10-07T03:04:55Z原件只证9984行特征及800/106入场谓词事件，不是成交。

[Binance官方定义](https://www.binance.com/en/support/faq/detail/360033525071)说明mark是派生估值参考、实际盈亏用成交价。本候选因此是相对参考价偏离假设，不是spot-perp双腿套利；当前页面也不证明整个历史窗口的mark公式一致，更不证明偏离必收敛。
**必要字段**：futures OHLCV/UTC、同pair同周期mark close/UTC、真实持仓与资金费。还需实际引擎informative merge与成交现金流资格。
**可证伪对照**：去掉mark条件、仅保留同lag价格方向；无持仓；额外延后一根K线。旧基线仅沿原canonical结果复用，不复活旧票。新对照同风险/成本并记试验数。
**结果用途**：若mark没有扣成本增量，降低该复杂同族优先级；若收益仅存在于假定mark成交价，淘汰该解释。区间跨0是证据不足，不改阈值追正。

### F2：价格动量，不把论文历史结论搬成当前优势

最小新规则建议：`R_t=close[t-1]/close[t-169]-1`，168h回看；`fresh_true(R>0)` 多、`fresh_true(R<0)` 空；多在R<=0退出，空在R>=0退出，仍受共同ROI/stop约束。不假定同根即时反手。

[Liu与Tsyvinski，NBER WP24877](https://www.nber.org/papers/w24877)的加密资产时序动量研究提供动机。本轮读的是官方索引摘要，直接全文未取得；168h滚动永续规则不是论文原组合的复刻，参数不来自本样本调优，也没有净收益保证。
**必要字段**：futures close/volume/UTC和用于执行的OHLC；资金费与引擎所需mark仍参与成本，不用于信号。
**表达映射**：`candle close lag1 -> pct_change(periods=168, fill_method=None) -> fresh_true/comparison`。原源码支持；JSON给出非派发的精确DSL片段。尚未编译/验证完整新合同、未生成新策略hash。
**可证伪对照**：无持仓、同名义long-only市场漂移参考、同168h翻向对照、额外一根延迟。比较净收益、方向拆分、换手和持仓时长，不能只报总回报。
**参数纪律**：基准168h；如进入邻域验证，事前限定120/168/216h，均在240预热内，每次均计数。均是本表建议，不是已接受参数合同。
**结果用途**：分辨独立价格方向是否足以替代basis复杂条件；若仅市场上涨解释或成本/邻域不支持，不晋级、不换名字复试。

### F3：短时冲击反转，只测可见价格模式

令 `r_t=close[t-1]/close[t-2]-1`，以此前168个r、排除当前r的均值/标准差计算z；标准差0或缺失则不出信号。新出现z<-2做多、z>2做空；多在滞后小时收益>=0退出，空在<=0退出，或由共同ROI/stop退出。不虚构尚无DSL算子的固定持仓小时数。

[Nagel，Evaporating Liquidity](https://www.nber.org/papers/w17653)讨论股票短期反转与流动性供给收益的联系；本轮依据官方摘要，不作全文复现。这只提供机制动机，不能外推为小时BTC流动性溢价。
**必要字段**：既有OHLCV/UTC、prior168小时收益、真实资金费/成本。OHLCV足够表达预测规则，但没有L2/逐笔/盘口价差，不能证明订单流成因或maker可成交性。
**表达映射**：`close lag1 -> pct_change(1) -> rolling_z(window=168,min_periods=168,baseline_lag=1)`；168基准和|z|>2为未调优建议。可事前限定阈值邻域1.5/2/2.5，固定窗口，逐次计数。
**可证伪对照**：无持仓；完全同冲击事件/阈值/风险的顺势方向对照；额外一根延迟与显式成本压力。该顺势对照不是第四族。
**结果用途**：区分冲击延续与衰减、价格图形与可交易净结果。若只靠同根已知收盘成交、漏资金费或假maker返佣成立，否证；事件数不足则保留未决，不强造正结论。

## 共同时间、成本与评价

- 标记时间是UTC bar open，不是close可得时刻。现有lag1使行t特征最多用t-1价格；行t信号须在其收盘完成，按引擎下一根可成交时点执行，不能回填到已知价格。[Freqtrade官方说明](https://www.freqtrade.io/en/stable/strategy-customization/)支持这一一般语义，具体固定引擎仍需原适用资格。保留signal-row已闭合volume>0检查；无未来merge或补值。
- 记录事件时间、实际/未证可得时间、信号完成、下单可用与成交时间。历史归档哈希不证明当年发布时间/修订历史。
- 原funding数据是settlement，不能当结算前forecast；manifest存在1000ms内网格对齐。临界持仓的真实结算时刻/归属政策须原消费者核，不能挑有利方向。官方[funding-history字段](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)亦区分fundingTime与fundingRate。本轮未调用数据API。
- 原开发假设：每边fee/slippage各0.0005，stake100USDT、1x、初始10000、单持仓；不是当前交易所费率证明。新规则共同risk可显式提议沿原stop=-0.05、ROI0:0.05，不代表生产修改。费用按实际双边名义额，funding按持仓signed settlement，不二次计入native PnL。
- **严格成本缺项**：旧stress只加倍滑点，额外fee/funding设0是原声明，不等于最新Owner“双倍不利成本”。给Cloud的明确待绑定建议为双倍费用+滑点、资金费debit加倍而credit不增加；不能冒称原消费者已经支持或已采纳。实际费用、资金费、计算/数据/运营成本未知保持null/UNKNOWN。
- 同一旧样本上的3族比较仍是开发证据。严格评价沿Owner原标准：至少5折时序walk-forward、跨折持仓/标签隔离、成本压力、参数邻域、lookahead/recursive、保留集冻结、全试验计数、跨批α<=0.05与相关性调整后的95%净优势下界>0；默认100笔，不足延长前向或按事前>=80%功效等价方案。不能为了达标事后下调。
- 严格批次抽max(1,ceil(10%数量))及所有拟晋级者，另一实现复算现金流/成本并重放信号；同代码异机不算独立。工程错误、经济否证、证据不足分列，负结果必须被原下一选择消费者使用。

## 不为凑家族制造资料

资金费/现货对冲carry缺可交易spot、borrow、双腿账本和结算前forecast，不能用mark替代；同广义溢价族也不自动算第四独立族。订单流/清算压力缺L2/taker/OI/真实清算历史，跨截面缺时点一致的多币种及上市退市集合；总volume不是买卖失衡、一个BTC不是截面。均列为条件解除后的供给方向，不本轮发采集任务。

## 原Cloud接续

只把本表当素材，不直接喂入`validate_catalog`。沿既有原Git读取固定候选/成本原件，按原schema由程序生成身份与结构，绑定实际parent/证据或原schema允许的无父新机制分类、fresh_reason、去重键、source/runtime/engine、data/成本、真实grant/claim/lease/Host/D/RAM。不随手把F2/F3挂到basis父系，不伪造issuer或资源。
原manifest的research_identity仍是旧throttle12；新候选只通过原消费者许可的绑定复用数据字节，不能改旧manifest或把旧strategy hash当新合同。
普通源码/字段缺件交Cloud原作者和Main内部补齐；不问Owner、不改Cloud源码、不派任务。原SDK/HOME诊断或全体升级2026.9不是三族选材的共同前置。全部经济结果当前均为null。

复核范围：只核原件hash、源码算子/时点映射、来源与文档一致性；不把静态可表达性冒充已渲染、已验证引擎或已消费收益。
