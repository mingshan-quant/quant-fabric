# R53 别席差额核证：资金费符号、净额与杠杆

范围：本席先完成execution_independent.md独判和execution_repro.py原实验后，才读取Claude原帖；原独判/原实验不改。本差额不触碰生产，也不创建订单。

被核原帖：<https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7364921338>，直接由GitHub comment API读取。created_at=updated_at=`2026-12-03T01:57:17Z`。主张包括“多空并存只会多付两边的手续费和资金费”及“杠杆不会让一个规则更赚或更亏，只放大结果和回撤”。

## 结论

1. **“两边都付资金费”应更正。**同一USD-M合约、同一资金费结算时刻、相等标记名义额的多空腿，一边支付、一边收取；理论signed funding净额为零。一般不等额时，净资金费等于同一时刻净名义仓的资金费。实际交易账仍逐笔对账，不以理论零覆盖结算时差、头寸不等、舍入或异常。
2. **同币净目标执行方向可以保留，但需限定合同与机制。**同合约线性敞口可聚合；不同信号的入场、退出、止损和寿命须保在规则贡献账。同标的的现货/永续、不同到期合约或不同场所并不是同一个可直接抵销的经济头寸，不能用该全称排除carry/basis研究。
3. **杠杆的线性结论只对固定敞口路径与线性成本成立。**同保证金放大名义额，在成交/持仓时刻完全相同、同费率、线性冲击、没有强平或资金约束改变路径的假设下，价格PnL、手续费及signed funding同比放大；这不能创造每单位名义额的预测优势。但账户复利结果、强平/止损先后、分档与容量并不普遍保持同一盈亏符号。原句若解释为“实际账户最终不会从赚变亏”则不成立。
4. **固定名义额时也不能说杠杆只影响一个无害的占用数字。**固定数量/成交价与同费率下，交易费、未改变路径时的价格PnL和资金费不随所选倍数变化；所需初始保证金不同，抵押/强平条件仍可能改变。项目仍须保已冻结的强平价在止损之外检查。

## 官方原文与链接

- Binance Academy《Funding Fees》，页面更新2026-08-27：<https://www.binance.com/en/academy/glossary/funding-fees>。原文短摘：“When the rate is positive, long position holders pay short position holders.” 负费率则由空方向多方支付。正负费率都不是双方同时支付。
- Binance《Introduction to Binance Futures Funding Rates》，页面更新2026-03-06：<https://www.binance.com/en/support/faq/detail/360033525031>。公式原文：“Funding Amount = Nominal Value of Positions * Funding Rate”。名义额按结算标记价格与数量计算；仅结算时持仓发生收付，Binance不另收资金费服务费。
- Binance《What Is Hedge Mode and How to Use It?》，页面更新2026-01-21：<https://www.binance.com/en/support/faq/detail/360041513552>。原文短摘：“In One-way Mode, you can only hold positions in one direction under one Futures contract.” 下一段说明相反方向会互相抵销或减少数量；Hedge Mode才可同时保留同合约LONG/SHORT两边。项目S25仍是单向，此为合同说明，不是变更模式建议。
- 官方Position API：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V3>。返回symbol/positionSide、带符号positionAmt、entryPrice、isolatedWallet、liquidationPrice；说明交易所仓位与规则/订单ID不是同一对象。
- Binance保证金公式：<https://www.binance.com/en/support/faq/detail/4f83b65d83654b5e933f85ef12bf769d>。Hedge模式按长短两侧保证金需求求和；单向模式按净方向及买卖挂单确定。因此对同合约等额锁仓，净额执行通常节省手续费与保证金占用，而非“两边资金费都省掉”。
- Binance强平协议，页面更新2026-11-16：<https://www.binance.com/en/support/faq/detail/360033525271>。使用标记价核强平/未实现盈亏，当抵押加已实现/未实现PnL低于维持保证金触发强平。实际路径随融资和抵押变化，不能用终点线性PnL冒充完整策略结果。
- Binance自身的现货/永续资金费套利机制：<https://www.binance.com/en/support/faq/detail/f330e17d6fc04679b9b21d6f9350e787>。其做法为现货与永续之间持有相反方向以收取资金费；这里两腿是不同市场。该资料只反驳“任何多空并存都无机制价值”，不证明本项目已有合格carry/basis策略。

## 最小算例（本机Python Decimal已计算，无交易）

### 资金费并非两边都付

同一USD-M合约、同一结算点、相同标记名义额10000 USDT、资金费率+0.01%：

|项目|signed现金流|
|---|---:|
|多头资金费|-1 USDT|
|空头资金费|+1 USDT|
|合计|0 USDT|

若多10000、空6000，则合计-0.4 USDT；单向净多4000同样-0.4。公式为 `funding_cashflow = -rate × (long_notional - short_notional)`，仅对同合约、同结算价与时刻成立。

另假定每腿开平都按相同10000名义额、单次交易费率0.04%（**合成假设，不是账户真实费率**），两腿共四次成交，手续费16 USDT。无头寸的净目标方案没有这四笔手续费。因此正确批评是无经济目的的同合约锁仓通常徒增成交费/占用；资金费不是双边成本。

### 同向聚合是敞口恒等式，不等于可以丢掉规则

2单位在100建多、3单位在110建多，聚合5单位，均价106；价格120时，分别PnL `2×20 + 3×10=70`，聚合PnL `5×(120−106)=70`。若两规则退出时刻不同，执行器必须继续保存各规则目标变化并调整总数量；不能把两套规则直接退成一套退出逻辑。

### 杠杆可改变复利盈亏符号

两期每单位敞口收益预先给定为+10%、−9%，已经扣除设定的线性成本；每期按当期权益固定倍数再平衡，不设强平/额外费用：

- 1倍：`1.10×0.91−1 = +0.001`，即 **+0.1%**。
- 2倍：`1.20×0.82−1 = −0.016`，即 **−1.6%**。

这是复利数学反例，不是实盘策略收益或当前风险建议；它不否定“同一笔固定保证金、固定路径下美元PnL线性缩放”，但直接否定把该条件性结论扩大为账户最终盈亏符号不变。实际强平、维持保证金分档、市场冲击和资金约束会进一步改变路径。

## 与本轮采用的关系

保留Claude支持净目标和要求读取现役包规则/实际杠杆的部分；修正资金费双边成本的错误，给杠杆与同向聚合加上述条件。没有根据profile推定现场杠杆。Main现场3仓与超时比例来自root另行核过的原帖，本席本差额未复取，故不追加现场结论。

必要后续只有实际消费者的合同核验：相同合约的净目标与规则贡献、signed funding逐笔核对、实际加载仓位算法/杠杆、相同冻结回撤与完整成本下的可比结果。该更正不创造加码资格、不改变S24最小额取样身份。
