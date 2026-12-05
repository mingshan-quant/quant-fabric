# R53｜30币、周频与产能核证结论

冻结工程：`aba415319ming/quant-fabric@3be0d1262476d83b2d4b90a40edfdbec31de5a44`。只读云端，不是Main，无现场读取、交易、密钥或GitHub写入。初判与推翻条件见 `selection_independent.md`。初判前沿队列链接误读一条Claude审计的情况已明示；本报告依据均另取直接源码及Main原件，不称完全未混读。

## 1. 可以直接回答用户的话

**现在的“30币、周四09:00 JST”是一个已冻结、已装机、按最小额采集真实成本的开发候选；没有已取得的同口径证据证明它胜过60/100币或日频。现有证据确实支持继续挑战，而不支持把当前参数固化成长期最优。**

- 现役身份：Main2214直接读回 `live-499299f7ea72b20d8719a2a3234fca55`／包 `49a1aa265192ab6464417e8bf0735bc8e4acbc7fa9ee41ed2a2c05f036e45daf`／源 `8d53c348d40bd2547d2f8f6e1867e2d14e3cddf9`，是Freqtrade2026.11、30币、开发最小额取数，未获经济资格。[Main2214](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7345135396)
- 30是签包币池，不是30个同时持仓。Main2296：30币候选09:00触发12个请求，3笔真实成交、9个60秒内未提交；实际三仓不是中性，净多名义15.0784 USDT。[Main2296](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7363467096)
- “09:00一次”应理解为候选调仓相位。系统每小时持续分析30币，并非一周只工作一次；11:00无信号与继续管旧仓是另外的事实。[Main2300](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7365087717)
- SOP总则1明确币数/周期/频率不锁死；S6目标为全部USD-M永续含退市。30不是授权上限，现役不能不经新的冻结和验签直接扩白名单。[SOP](https://github.com/aba415319ming/quant-fabric/blob/3be0d1262476d83b2d4b90a40edfdbec31de5a44/SOP.md)

## 2. 源码解释了哪些事，哪些仍缺证

冻结`tools/run_research_block.py`第133行的工厂起点是`rebalances=[24,168], quantile=.2`，并非只搜索周频；`enumerate_blocks`第344–378行把外部传入的固定pool及窗口、费率、资本、参数写入科学身份。因此当前源码本身没有“自动挑全球流动性前30”的证据，不能这样向用户解释。

`tools/vec_panel_screen.py`第150–178行：入池活跃条件是过去24根K线报价成交额为正、当前开盘有效；再按有限分数排序取上下分位，平分按列次序。这是交易活动过滤，不等于交易所当时合资格或按流动性排名前30。

`export_fine_book`第1329–1382行：冻结原pool和expression，调仓从开发window起点开始每period小时取一次；写包保留`period_hours`和逐次名单。与Main原2063“便携版持续按原周相位”和开发1/15–2/28相吻合，因此**周四00:00 UTC很可能是开发窗起点的冻结相位；这属于源码与Main记录合成的推断，不是已取到现役完整生成源码后的证明**。[Main2063](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7307361640)

现役完整表达式、30名单的选池源、便携策略源码和冻结登记仍在Main原件`R2063_PORTABLE_R2_VERIFIED.json`及后续原包。公开Git中的`QFHistoricalPanel`是旧一多一空历史回测器，不能当作现役8199bd3d。

**已做最小源码实算**：用冻结`book`函数、全合格单调分数，仅核语义：

|观察币池|同样q=.2的目标多/空|总目标|
|---|---:|---:|
|30|6 / 6|12|
|60|12 / 12|24|
|100|20 / 20|40|

这不是收益实验。它发现一个重要混杂：只扩pool而保q=.2，也会扩大目标持仓数。要回答“多看币是否好”，应固定目标多空数量和总资本；要回答“多持仓是否好”，另立共享资本实验，不能把两件事混在同一优势结论。

## 3. 已有同口径比较到底证明什么

|原件|冻结条件和结果|可用结论|
|---|---|---|
|[Main1669](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7246140028)|2024固定8币、同资金/成本/行情/引擎，唯一差额24h→168h；成交173→69，换手24,830.89→9,819.67，手续费34.76→13.75；计1bp/边估计执行后净−168.33→−94.24 USDT|这个旧配方周频少亏74.09，双方都负；不能外推现役30或更大池|
|[Main2225](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7347503393)|同30币同FT2026.11，2025Q4仅周三→原开发周四；双费+12.00→−42.20，精确资金费后仍一正一负|相位敏感，09:00/周四未证最优；不能用已看Q4再挑星期|
|[Main2199](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7340030618)|30币同开发窗、资金费率8h/24h族，36坐标16有效，35bp模型；全轮换最优−51.26，换手计费最优−16.88|只否定该批族/参数/费用条件，不能否定全部日频|
|[Main2033](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7300188937)|资金费/动量/量价三式，同30币6个共同周、600USDT；70bp/边净30.38/15.37/33.57|6个时间样本，只是已见开发诊断，72腿不是72个独立周样本|

**未取到：现役同表达式、同资本、同费用、同可见窗、同PIT选池规则的30/60/100×日/周六臂结果。不能回答为“系统已证明30周频最好”。**

## 4. 产能确有推进，完整日量仍不能冒报

|窗口|原件读数|解释|
|---|---|---|
|12/01 12:08|30币上线三自然页，504有效坐标；单根滚动24h1,413|从4币配置扩大至30，并真实落账；当时细筛仍缺。[Main2027](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7299383392)|
|12/02 11:11:55前12h|23,829净新，前等长12h20,898；CPU7,052.40vs12,216.45秒，工作组成变了|可报已观测12h改善；3/7日45,636只是覆盖下界。[Main2139](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7332603458)|
|12/02相邻1h|7,919→8,610，CPU2,941.409→2,936.902秒|墙钟+8.73%，不能外推成达成全天19万/20万。[Main2199](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7340030618)|
|12/02 22:20以后|自动交件并基准/双费两档RESULT→DECIDED；12/03 02:19/02:21继续两档终态并自动收下一份|下游消费实际接通，属于自治/工程后效，未赋经济资格。[Main2221](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7346688221) [Main2247](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7353254070)|

计量源码明确科学ID去重与完整原收据核同，重跑/费用重评不计新增；`independent_clusters`只描述块内冗余，不可跨块加成独立假说。全局跨页高度相关曾有原件：24个后页ID的rho>0.7、最高0.9999974，Main2063已明确当时产量只能称ID口径。这不意味着当前仍未修，但**不能跳过当前全局去冗余消费者读回来直接称十万独立假说**。

当前最具体的限制：
1. **新数据读者与冻结区间**：Main2263新行情日筛还读旧卷，直接切现卷会被冻结区间差异拒；整网首段需要914小时。数据已采集≠评价已完成。[Main2263](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7356196946)
2. **完整数据质量与可得性**：PIT上市/退市/流动性、精确资金费结算标记、同窗滑点与未成交仍需补；原开发116个动作与现有两份盘口0/116匹配。[Main2108](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7316837928)
3. **执行产能**：12请求3成交9过期，延长到90秒的乐观上界也7/12；不能靠更多币解决单槽与行情时延，更不能据此放松既有保护。
4. **算力/磁盘是否已满**：缺当前同窗宿主/VM/容器硬额、实占核/18、RSS峰值、I/O与下游READY完整表，不能说“钱/机器不足”或“CPU还有很多空余”。SOP/PIPELINE允许以实际有效吞吐同轮升档，不要求按日慢爬。

## 5. 下一最小实验及所需原件

**A：先做30币的日/周纯频率对照，复用现有无钥评估器。** Main提取现役冻结表达式/30名单/参数/开发原输入哈希/精确资金费与原数量政策，只把重平衡24h/168h作为差额；共同起止、总资本、持仓数、小时盯市、实际换手收费、双费与相同滑点/未成交模型保持一致。已见1/15–2/28和2025Q4只作诊断，不再称未见验证；新未见窗原登记未改变。

**B：60/100先作数据覆盖与资源小批量。** 延续现有`producer.pit_history`原manifest/collect/status，按历史可得资格与冻结流动性规则构造嵌套30/60/100，不用今天活跃币名单回填历史。报告每池时间覆盖、退市/停牌/缺小时、原结算费率与标记价、任务状态、下载字节、读入峰值和消费者支持。然后固定6多6空与共同资本，再做30/60/100×24/168六臂；若改持仓数，另列q=.2扩仓诊断。

**C：用原生逐笔重放消掉执行混杂。** 首先匹配原30周频基线逐笔，不匹配就只记实现诊断；匹配后报净权益、最大回撤、换手、费用、资金费、成交/拒绝/未知机会、名义敞口与尾部暴露；不因增币扩大资本。总检验分母包含全部六臂与已试失败。经济晋级照原S24和PIPELINE，研究先行不增加审批门槛。

**谁取什么**：Main独占现场负责`R2063_PORTABLE_R2_VERIFIED.json`、现役签包冻结声明/30名单、R2027的`public_pit_root`和MANIFEST/原收据、当前成本原件、同窗24h粗细筛账与资源原件；云子席可对这份脱敏冻结包复算和独审。未提供原始数组和完整策略，本云无法诚实给出收益胜负；没有用合成行情充真实实验。

## 6. 官方数据核证与实现复用

- [Binance public-data官方](https://github.com/binance/binance-public-data/blob/master/README.md)：日/月档及每档SHA256 CHECKSUM；历史档可能修订，因此固定原字节和校验值，不用重下载结果覆盖旧身份。
- [Binance官方Market Data](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)：资金费历史给原`fundingTime`、`fundingRate`、结算`markPrice`；应分页保全原时点，不能统一假定8h。exchangeInfo明确是当前交易规则和币信息，不能证明历史PIT资格。
- 冻结`producer/pit_history.py`已保留退市及未知合约类型，归档发现不赋PIT资格；支持分批、并行下载、原账和校验哈希。缺口应接现有采集消费者，不再另建调度或研究账。

网页检索已见ref（root引用前须自行open/find）：`turn949639254view2`／`turn431477222view2`（官方数据）、`turn431477222view0`（funding）、`turn431477222view1`（current exchangeInfo）。

