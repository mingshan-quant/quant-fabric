# 日内机制取数与成本复算交付

冻结工程源：`bf49c2d0289faf9b133043571f0c9f0e344c8a52`。只在云端离线读源、取公共市场数据和复算，无生产、订单、密钥、排程、PR或发帖动作。

## 结果与缺件

独立判断先写到同级 `../cost_independent.md`，SHA-256 `e6976f34b5a25ad3c3aa680fa9a54d4e6e1214fa90f464fc112e482136d058a2`，其后才读 Claude #949 7381709022/7381725347。原判断中开仓费率尾数是手工转写，后续 Decimal 精算更正为 **4.999997129164915817505239036 bp/边**，双倍 **9.999994258329831635010478072 bp/边**；原冻结稿保留，此处更正不改变约10bp结论。

|对象|固定分母|原可读结果|约10bp/边＋逐币历史价差后的正数/最好值|
|---|---:|---|---|
|1h订单流|100项|每边10bp：0/100正；每边5bp也0/100|0/100是Main近似10bp原报；严格实测双费＋价差、本席逐笔复算及best仍缺原数组|
|4h订单流|100项|每边10bp：0/100正；每边5bp：4/100正|同上，不能把5bp的4项当双费胜者|
|24h订单流|100项|35bp/边best −76.03 USDT；据最大值为负推0/100|UNKNOWN / UNKNOWN|
|168h订单流|100项|35bp/边26/100正，best +64.59 USDT|UNKNOWN / UNKNOWN|
|单组周调仓|三方案之一|70bp/边及原结算资金费：+109.31 USDT|UNKNOWN|
|七组错峰持一周|三方案之一|同口径+19.49 USDT|UNKNOWN|
|每日全换|三方案之一|同口径−199.77 USDT|UNKNOWN|

本研究需要的“正数”为冻结候选总净额严格大于0，best为同组冻结候选最大净USDT。离线脚本实际只对调用者提供的候选数组计算：expected_candidate_count只能核数量，不能证明冻结ID全集没有“漏一项、换一项”；因此脚本best明确称provided candidates，冻结全集完整性仍需上游原账认证。不能拿净收益率、单笔最好值或净额最大的一周替代。100项是同机制网格，不能计100个独立假说；七组持仓不是7次独立成功。三方案的600USDT是名义预算，实际平均敞口不同，不代表风险已匹配。

本轮未取得节点 ledger2303/2305/2308 的逐项及逐腿文件、冻结评价代码/资本路径、逐symbol的账户费率原件及同窗bid/ask。已检索冻结Git tree和同宿主scratch；旧本地数据未充当前。原三方案输入缺件以 `original_three_schemes_missing.json` 留存，脚本产 `original_three_schemes_unknown.json`：总分母3、完整0、UNKNOWN 3，正数总数与best均null，不把UNKNOWN算负数。

旧ETH/SOL 191平仓、382费用腿的3.2964bp是另一样本。新三笔开仓总成交名义45.1088259USDT、实费0.02255440USDT、均taker；只支持该样本，不能铺成30币账户费率表。计划快照至成交的有利差额0.02054610USDT不等于bid/ask价差。

## 可直接复跑

```bash
cd /workspace/scratch/e4133de00b75/cost
python reprice_counterexamples.py
python cost_reprice.py synthetic_input.json --output synthetic_cli_output.json
python cost_reprice.py original_three_schemes_missing.json --output original_three_schemes_unknown.json
python mechanism_probe.py
```

Python只用标准库。`reprice_counterexamples_results.json`为13个合成会计及证据边界反例；合成的1/3正、best +0.1 USDT不是市场结果。`mechanism_probe_results.json`为公共样本时钟/特征检查，无PnL。

## cost_reprice.py 输入合同

`synthetic_input.json`是完整字段示范。实件须提供：冻结expected_candidate_count及全candidate_id；每腿BUY/SELL、symbol、quantity、price、毫秒时间、流动性、来源；symbol及maker/taker同范围的实付费/成交名义观察；完整带符号资金费及其原件；所有字段用十进制字符串。

- `price_basis=MID`：每腿price必须精确等于该腿合格quote的(bid+ask)/2，不能把开盘代理套进另一个时刻的中价。仅用taker跨价模型，BUY按ask、SELL按bid；价差每腿扣一次半差，**手续费也按该买卖价对应名义收取**。只是一档侵价成本，未模拟更深冲击/未成交。
- `price_basis=EXECUTED`：毛价差直接由真实买卖成交价现金流复算，执行价差已在其中，spread额外扣0；手续费按真实成交名义压力×2。不得从含费用的net再次扣费。
- funding保原带符号现金流一次；同毫秒持仓归属/资金费分配必须由原冻结评价器先证明。脚本不猜资金费、费率或缺quote。
- MID quote必须同symbol、非未来、满足输入显式max_quote_age_ms，kind为HISTORICAL_MATCHED；最新快照拒当历史。费率不可跨币/跨maker-taker填空。组合未闭合、缺腿、丢候选、缺资金费覆盖都不能冒成完整净额。
- 输出全分母、完整/UNKNOWN数、已证正数下界/可能上界、每腿费用拆分；有任一UNKNOWN时全组positive_count/best置null。相同预算不宣称相同风险。
- 来源检查仅拒空值及UNKNOWN/MISSING等明显占位，不证明来源真实性。冻结候选ID全集、原件真实性、资金费完整覆盖及归属由上游原账/调用者认证，输出provenance_validation逐项明示；COMPLETE_COST_ESTIMATE只指所提供输入的计算完整。新增反例证明：相同数量更换ID无法靠expected_count识别，因此只报provided数组的best，不冒冻结全集已独立认证。

## 两类机制与样本

以下是候选研究输入，不是已获经济资格。单BTC、约4日样本仅作可取数/因果特征检查，已见样本登记为开发数据，不能冒留出。

### A. OI扩张转收缩 × 主动成交压力后的衰竭

现有r57已提“24h OI增长＋资金费为正＋价格走弱”的拥挤解除，不能再当全新家族重计。本次新增的可判别差额是**状态转换**：此前4小时数量OI扩张，最近1小时OI转收缩，且该小时价格变化与主动成交方向相同；主张这段去杠杆压力可能衰竭，随后反向，固定持有4h。反例臂沿原方向，另用同流量/收益但去掉OI转换的对照。只有同窗完整成本下相对原r57/去OI对照有增量，才值得采用；先查原总试验账科学身份。

用数量OI而非美元OI，避免价格本身抬高美元OI。OI结束时间与K线开盘时间不同；全部等待共同小时结束后再多一小时，缺端点不前填。固定延后不能证明历史真实发布时间，PIT仍UNKNOWN。机制含义是推演；OI下降不是已证强平。

本轮97条OI和97条永续K线，形成92个OI转换可评特征，16个非零信号，**未计算持有收益**。这些不是16次成交或独立成功。

### B. 现货—永续价量分歧后的价格追赶

同币同期现货与永续收盘收益差、主动成交不平衡差方向一致时，给永续一个随现货相对变化方向的信号，固定持有4h；与“仅永续流量”和反向信号做同机会对照。现货只作数据输入，执行仍为原USD-M单写者，不引入现货买卖腿或双腿carry。论文说明跨市场价格发现会随市场与时段变化，**不证明现货永远领先，更不证明该4h规则赚钱**。

冻结alpha_factory/alpha_grammar已有永续taker_imb，但所读字段未含spot与spot/perp差；mark_price_deviation旧profile是成交价对mark价，不是本机制。r57是OI条件化，不是本机制。因此B相对所核现役字段有新数据/命题差额，仍须Main查总试验账去重，不能断言全历史从未做过。

本轮97条spot＋97条futures同窗，95个对齐决策、38个非零信号；95个决策逐点截断输入复算相同。未计算PnL，未跑原生前视/递归、未验证报价深度/账户费率。premium97条、funding30条留作后续成本/机制控制，不再把普通mark偏离或资金费水平当新增机制。

## 官方最短取数路径与字节回执

冻结endTime=`1796306399999`（2026-12-03 13:59:59.999 UTC）。`sample_receipt.json`保6次端点、参数、行数、响应文本hash与文件hash。保存的是**Binance连接器原文本响应加1个LF**，不是HTTP wire字节；未声称有HTTP响应头。5类历史输入统一endTime，bookTicker另有自身时间，不能用于旧三方案历史重估。

|输入|官方GET路径|本轮参数/行数|
|---|---|---|
|数量OI|https://fapi.binance.com/futures/data/openInterestHist|BTCUSDT, period=1h, limit=97, endTime；97行|
|永续K线/主动成交量|https://fapi.binance.com/fapi/v1/klines|BTCUSDT, interval=1h, limit=97, endTime；97行|
|现货K线/主动成交量|https://api.binance.com/api/v3/klines|BTCUSDT, interval=1h, timeZone=0, limit=97, endTime；97行|
|premium|https://fapi.binance.com/fapi/v1/premiumIndexKlines|同上永续参数；97行|
|实际资金费事件|https://fapi.binance.com/fapi/v1/fundingRate|BTCUSDT, limit=30, endTime；30行|
|最新一档|https://fapi.binance.com/fapi/v1/ticker/bookTicker|BTCUSDT；1行，仅现时诊断|

OI官方最近1个月，单次上限500，无成交期可能缺记录，不前填。长历史spot/perp可取官方日/月ZIP及CHECKSUM；2025起spot档案时间戳为微秒，本次REST响应是毫秒，不能不经声明混用。

### 可复取来源

- [Main原账2303：四周期原测及分母](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7365886712)
- [Main原账2304：三笔实际开仓费](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7366170642)
- [Main原账2305：200项5/10bp敏感性](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7366551224)
- [Main原账2308：三方案六周原测](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7367549456)
- [旧191笔实费范围](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7345592781)
- [冻结alpha_factory](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/tools/alpha_factory.py)，[旧mark偏离profile](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/producer/research_profiles/mark_price_deviation_reversion.json)，[r57 OI原研究](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/docs/research_evidence/20261203_gpt_r57_goal_funnel/external_mechanism.md)。9份保存源码/规则的Git blob已核同，见source_pins_verified.json。
- [Binance Futures官方市场数据](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)，[Spot官方市场数据](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market)，[官方公共历史档案说明](https://github.com/binance/binance-public-data)。
- [BIS原研究Crypto carry](https://www.bis.org/publications/working-paper-1087-crypto-carry)，[Makarov/Schoar原论文Price Discovery in Cryptocurrency Markets](https://www.aeaweb.org/articles?id=10.1257/pandp.20191020)。两者提供机制背景，不给本配方盈利背书。

## 与Claude对照后的处置

Claude 7381725347已撤回“这批1h/4h失败主要因为成本假设”的全称推断，与本席独立结果一致，不重争。其关于24h/168h/错峰的真实成本缺口仍成立。是否要延长规则寿命/强制何时收口不在本成本切片写域；不能从费用结论导出新的实盘期限或处置命令。

下一验点：Main取回冻结原件后先复现原35/70bp数至0.01USDT，再把同symbol实费×2及同窗报价逐腿带入；不等待此缺件阻塞新机制的数据对齐与离线登记。现有新BTC样本不能替代三方案旧窗口。
