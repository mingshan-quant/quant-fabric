# R55：带仓滚动与机会持续重评——外部方法核证

席位：GPT 云端隔离外核。冻结 main：`c6f467f3db52e605e2b6016af286c44bfa34cc46`。独立判据先于外部资料和别席结论冻结于 `external_independent.md`（2026-12-03 06:47:07 UTC，SHA256 `937b2ce451f768fada0be9d1f1ca556e97664ca6019e60955c36d5e5d3e441bf`）。未读 Claude 原件；冻结后收到根席转述的周四排程争点，只作条件化日历反例。本报告不对未读的实际策略 exit 原件下结论。

## 结果

**成熟可用的方法是“持续维护机会/目标，订单只是执行尝试”，并让存量仓位持续保有自己的退出责任。** LEAN 有明确的预测→组合目标→风险→执行分层；Freqtrade 有订单超时、改价、初次入场确认等现成回调。两者都不能自动替代本项目的包有效期、订单原账与旧仓退出合同。[S1–S5]

本轮最强新反例在 Freqtrade **官方 2026.11 固定源码**：`confirm_trade_entry` 只在 `mode == "initial"` 调用；`handle_replace_order` 以 `mode="replace"` 再入 `execute_entry`，绕过这个确认回调。[S5] 因而“把新信号/包资格检验放在 confirm_trade_entry，就覆盖所有重挂”不成立。已直接执行官方 AST 路径：初次入场被拒、无下单；确认撤单后的重挂不调用确认而到达 `create_order`；撤单未确认则不重挂。

**范围限定：这不证明现役 quant-fabric 绕过风控。** 本席随后独立读了冻结 main 的 `executor/freqtrade_bootstrap.py`：自有 `enter` 包装已挂在 `FreqtradeBot.execute_entry`；自有 `order` 已挂在 `Exchange.create_order`，在原 create_order 前执行 `guard.validate_order` 和普通账户 `before_create`。应复用这条最终执行链补新的机会修订检查，不再另加一套拦截。实际节点加载仍由 Main 原件核定，代码存在不冒现场有效。[S11]

**价格没有跑远既不足以证明仍应下单，也不应成为订单失效后永久放弃机会的理由。** 八个离线反例已跑通，分别证明信号衰减、资金费变化、未知成交、部分成交、确认撤单后重获资格、保护止损分类、可执行成本变化和无谓改价丢队列。它们是合成逻辑反例，不是真实收益证据。

## 一、主证和适用边界

| 主证 | 核实到的事实 | 本项目应借用的部分 |
|---|---|---|
| S1 LEAN Execution v2 | 执行模型接收风险调整后的目标数量；目标集合持续保留；已有持仓和挂单已满足目标时不再下单，减仓优先处理。 | 维护目标而非重放一次性的 buy 指令；新包不把账户重置为空。 |
| S2 LEAN 固定源码 | `OrderSizing` 用目标减 `ProjectedQuantity`；交易处理器从持仓和 open tickets 的 `QuantityRemaining` 构成预测仓位。 | 部分成交只扣未成交余量，不能扣原始整单数量，也不能漏挂单。 |
| S3 LEAN Alpha / Insight Manager | 预测有期限，可在预定期限前取消；风险退出若不取消仍活跃预测，组合模型可能再入同一仓位。 | 机会有效期与订单 TIF 分离；退出/失效必须更新机会状态，不能仅删除一个订单。 |
| S4 Freqtrade 2026.11 回调文档 | `unfilledtimeout` / timeout 回调先于改价；改价返回当前价可保留原单，返回空取消，改价撤换有每 K 线限制；部分成交单不走同样的替换。live 与回测回调粒度不同。 | 使用现有循环和回调；不能以一次K线回测代替真实重挂路径验证。 |
| S5 Freqtrade 2026.11 官方执行源码 | 初次确认并不覆盖 replace；撤单未确认阻止重挂；有部分成交时更新仓位并不把它当全撤成功。 | 公共增险资格应覆盖初次与重挂实际路径，且撤单后再核当前状态。 |
| S6 Binance General Info | 特定 503 响应是执行结果 UNKNOWN，可能已经成功，官方要求先查回执/订单状态以免重复。 | 保留原 intent 和订单身份，先对账，不能以“价格没变”换 ID 补单。 |
| S7 Binance USD-M Trade API | 普通单与条件单有不同查询/撤单接口及身份；client ID 只要求在 open orders 中唯一；条件父单有实际子订单身份；改价会重新排队。 | 本地持久幂等仍必需，原/子单只计一次；普通 openOrders 无法代替条件单核查。 |
| S8 Binance Market Data | 标记价接口带最新资金费和下次结算时间，fundingInfo 带调整后的费率上下限/周期，历史资金费另有结算记录。 | 价格不变仍可能改变完整成本；最新费率不可当成未来已确定实付费用。 |
| S9 Gârleanu–Pedersen 2013 原论文 | 在其成本与预测假设下，当前持仓、预测未来变化和交易成本共同决定动态目标；较快衰减预测不能靠一律慢交易解决。 | 持仓和信号衰减应进入决策；不是照搬论文参数或宣称币安获利。 |
| S10 Gould–Bonart 原论文 | 对十只 Nasdaq 股票，盘口队列不平衡对下一跳价格方向有预测力，效果随 tick 特征不同。 | 盘口状态可变而中间价不变；只适合作为待检执行信息，不能把股票预测结论当加密实盘收益。 |

一个必要修正：**不能把所有订单有符号数量机械相加。** LEAN 的这条源码是通用 projected holdings 算法；若把未触发的保护卖单也当成已计划卖出的入场承诺，持有 1、目标 1、保护卖单 −1 会算出再买 1。适配本项目时必须区分入场委托、退出委托、未触发保护单及条件父子单。该反例不依赖同币禁叠：目标没增就不该增仓，目标经规则明确增加时可以按新差额调整。这个修正是本席的工程推论与反例，不冒充 LEAN 原生保证。

## 二、最小可复跑反例

运行：`python3 r55/external_counterexamples.py`。原输出：`external_counterexamples_result.json`，结果 `PASS`，8 例。数值为人为构造，基准毛优势 20 bps，往返手续费 6 bps，持有期资金费 2 bps，净优势 12 bps。

| 反例 | 同样价格/已有状态 | 错规则的后果 | 可执行处理 |
|---|---|---|---|
| 信号过期 | 价格仍 100，剩余预测仅 2 bps | 继续买的预期净值 −6 bps | 旧信号失效；新评估可另立修订，不延长旧信号。 |
| 资金费变高 | 价格 100，资金费从 2 到 20 bps | 预期净值从 +12 到 −6 bps | 重新评估完整成本，成本条件恢复后可再评。 |
| 回应超时但已成交 | 目标 1、真实已买 1、本地结果未知 | 换 ID 重下后持有 2，多出 100 名义额 | 原单对账后 residual=0。 |
| 部分成交 | 目标 10、已持 4、原单剩 6 | 漏挂单会再买 6，最终 16；扣原始 10 又会错算 −4 | 只扣 `remaining=orig−filled`，新单为 0。 |
| 撤单后机会仍有效 | 旧单已确认全撤，价格 100，新评估有效 | 永久打入 expired 会错过当前正净优势机会 | 新修订建新执行尝试，仍挂接同一机会沿革。 |
| 保护单错算 | 持有 1，目标 1，95 才触发的保护卖单 1 | 机械净额算出再买 1 | 保护单不提供新开容量，继续原仓管理。 |
| 执行成本变高 | 参考价仍 100，价差/冲击额外 40 bps | 净优势变为 −28 bps | 判断实际可成交价和增量成本。 |
| 无谓改价丢队列 | 玩具 FIFO 中前方两单位，每步成交一单位 | 每步撤换 6 次仍未成交 | 保留有效原单第 3 步成交；这是队列逻辑例，不是实际 fill 预测。 |

### 官方 Freqtrade 路径复跑

运行：`python3 r55/external_freqtrade_path_probe.py`。原输出：`external_freqtrade_path_probe_result.json`。

直接从官方固定源码抽取未改动的 `execute_entry`、`handle_replace_order` AST；只替换钱包/撤单等边界依赖为明确 fixture，在 `exchange.create_order` 入口用异常停止，未调用交易所，未写交易库。

| 路径 | 确认回调次数 | 到达 create_order 次数 |
|---|---:|---:|
| initial，确认回调返回 False | 1 | 0 |
| handle_replace_order，撤单已确认，确认回调若被调用会返回 False | 0 | 1 |
| handle_replace_order，撤单未确认 | 0 | 0 |

源码定位：`freqtradebot.py` 第 1116 行限制 initial；第 1953–1961 行以 replace 再入；第 1135 行附近提交 `reduceOnly=False`。官方 snapshot 原样保存在 `external_sources/freqtradebot_2026_11.py`，其 Git blob 已与官方 API 返回值逐字节核同：`1087e90854d4b3233e05f23c9b80098538626b57`；SHA256 `fccf601681620af409b6d5e76b0fb1cf60fd99b10f8661c3c95d68a7cc9b463f`。完整 commit：`5defb92b6064de80c19c197f7d7668015118f4ba`。[S5]

**最小修复合同**：不要只把公共资格函数接到初次确认。重挂需在撤换前决定旧单是否继续有效，并在确认撤单后、创建增险新单前读同一份当前机会/包/账户修订；所有已启用的增险路径共用资格逻辑，保持减险、保护、对账走原路径。未在实际执行入口接入并实跑前，只是候选合同，不记已完成。无需为此开启加仓功能。

## 三、时间反例：已经过去的最后有效决策点不能补认

按根席已直读核时区的两条原件：[Main2316](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7369205199) 明确下一周频点为 12/10 09:00 JST、到期为 12/09 20:07 JST；[Main2296](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7363467096) 明确 09:00 那批。以根席冻结观察时刻 **2026-12-03 15:47 JST** 计算：到期前最后一个周四决策点是 **12/03 09:00，已经过去 6 小时 47 分**；下一个是 **12/10 09:00，在到期之后**。路径实验包含该日历断言。本席拿到的是根席原件核验回报与定位，未自行复取两条评论正文，不冒独立评论取证。

因此“现在安排到期前最后有效决策点退出”对这个时间组合不可执行。它既不能被追认成已执行，也不证明当前实际策略没有别的退出、止损或保护单。按旧仓实际 exit/stop 原件与已加载来源选可执行后继路径；该日期推导本身不授权新增强平。

## 四、更省的执行合同

以下是对现有职责的最小拆分建议，不要求换引擎、增审批、增加新晋级阈值或建立第二个写者。

### 1. 五种期限各管各的事

| 字段/概念 | 到期后处理 |
|---|---|
| 模型检查点绝对期限 | 按现规则停旧模型新开；Mini 的新有效检查点才提供新资格。 |
| 验签包/指令期限 | 不执行过期包；新包持久选为新开权威，不改旧包。 |
| 机会/预测有效期 | 新行情、条件破坏或期限结束后重评；有资格的新修订可继续同一机会沿革。 |
| 订单 TTL / TIF | 只终结该次委托；先确认撤单/成交，再决定下一尝试。 |
| HTTP recvWindow / 回执期限 | 只约束请求接收或传输；结果未知必须对账，不能把超时等同未成交。 |

机会记录无需大而全：沿现有持久账保存 `opportunity_id / revision / parent_revision`、包与策略来源、目标或冻结入场条件、期限、last_evaluated_at、下一触发条件、关联订单身份及终态理由即可。未成交、缺数、拒绝也留在既有分母，不建立平行交易账。

### 2. 在现有 bot 循环里做有界重评

顺序：**先原单/持仓对账 → 核当前资格 → 计算目标差额 → 保留/撤销/替换/新建该次执行**。

- 新 K 线、新有效包、持仓/订单状态变化、当前成本跨预算、有效期或资金费结算临界点，触发受影响机会重评；循环读取现有数据，输入修订未变且未到下一时点时复用上次计算。不要新增调度或 WebSocket 来实现这一步。
- 模型研究、训练、重新评价仍在 Mini；Hub 只执行冻结规则、当前行情/成本及账户约束检查。若现有策略只输出布尔信号，不为这项功能强制新增 alpha 估计器；按原条件和成本预算重评，数值化剩余优势缺证记 UNKNOWN，既有 S24 资格不另造门槛。
- 有 UNKNOWN 回执，阻止相关增险重发并查原单。现役未接入目标调整的路径，对同币已有仓只能报适配能力缺口；这不是目标系统的永久限制。新稳定净目标合同下，目标未变不增，目标增加可按差额调整，目标减少或已签退役目标为零时按合同减仓；其他就绪币种继续。
- 同一目标的有效入场残单仍存在时，不重复提交差额。撤单确认前不得把其资金/数量视为释放；部分成交先更新真实仓位。条件单查询及父子身份必须一起核。
- 原单仍有效、价格未需调整时保留队列；改价只在冻结执行规则认为值得时发生。订单过期可以产生新尝试，但必须重新核当前资格、余额和原单终态。
- 初次建仓和重挂都在最后增险执行入口读回修订；评估到下单间若机会修订、包期限或账户状态变化，重算差额，而不是复用旧授权结果。退出和保护不依赖“新开剩余优势为正”。

普通非条件入场单的数量守恒为：`new_qty = target_qty − confirmed_holdings − Σ applicable_working_order_remaining`。相关未终结委托包含前包/前尝试，不能因为新 intent 生成就从账户投影消失；与新目标冲突的旧单先撤并对账，保护条件单另按其触发语义处理。这是数量合同，不是新开资格。现役同币拒绝只是当前接入能力边界，目标调整 adapter 就绪后应支持依法更新目标的增减差额。Freqtrade 的替换按剩余 stake 和新价格换算数量，不能直接把 stake 当 base quantity；position_policy 的单位/杠杆转换应继续复用。[S2、S5]

### 3. 带仓换包保持两个归属

`entry_authority` 指向新开使用的有效后继；每个存量仓保留其真实出生合同及来源。切换是一笔可恢复的持久决定。本轮 legacy 迁移可采用 `exit_policy_ref` 固定原策略/参数/数据退出责任，不能靠新开权威默默重写；这是一项迁移兼容政策。出生于新稳定净目标合同的仓位则可以由明确已签的新目标/退役 target=0 改变或关闭，不能被套上永久自然退出限制。仍有消费者的旧代码/数据继续保留；不兼容迁移针对具体差额验证，不用“全户必须先空仓”代替能力判断。[S1–S3；项目 S25/S31 仅说明既有路径边界]

## 五、一条待实测执行改进候选

**候选：按机会剩余有效性决定保留队列或改价，同时允许确认撤单后的有效机会重开。** 只用现有 signal、报价、订单、费用、资金费和时间戳；先不引入盘口预测模型。动因是官方 Binance 改价丢队列、Freqtrade 可保持原单，以及原论文中信号衰减/成本的权衡。[S4、S7、S9]

冻结对照：现行超时/重挂规则 vs 新规则，使用相同策略包、币种资格、风险预算和成本口径。按**所有原始机会**计分，而不是只选成交赢家：成交率与等待时长、撤单/成交比、信号失效后的错误成交、重复增险数、实际手续费/资金费/滑点、以及未成交机会损失（后者单列估计，不冒账户收益）。只使用触价即成交的 K 线回测不能验证队列改进；若只有 OHLCV，排队收益记 UNKNOWN。先用可复取的逐单回放/现有影子观察验证，不以新增长期采集系统作为实现前提。

推翻条件：增险重复或过期来源入场一次；旧仓退出责任丢失一次；相同输入下增加无谓撤换；成本后机会收益/时延没有改善或恶化。更低 CPU/撤单数是工程后效，不能直接计 G1 已盈利。本席只证了逻辑和官方调用路径，未完成生产采用或真实收益验证。

## 主源 URL 与版本

- **S1** LEAN execution v2：https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/execution/key-concepts
- **S2a** LEAN OrderSizing 固定源码：https://github.com/QuantConnect/Lean/blob/bbcf0cbc645931a276c63f0833f48812c1e2e738/Common/Orders/OrderSizing.cs （blob `88e601980addaaa4e74085c9e41df96a3b9ab1c2`）
- **S2b** LEAN projected holdings 实现：https://github.com/QuantConnect/Lean/blob/bbcf0cbc645931a276c63f0833f48812c1e2e738/Engine/TransactionHandlers/BrokerageTransactionHandler.cs （blob `5cdbdeb224418b13d9b904f854e3d94697aa95a2`；`GetProjectedHoldings` 使用 `QuantityRemaining`）
- **S3a** Alpha 生命周期：https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/alpha/key-concepts
- **S3b** Insight Manager：https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/insight-manager
- **S4** Freqtrade 2026.11 固定回调文档：https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/docs/strategy-callbacks.md （blob `8ade6103b9cef5d8e7be39b0ed22153fd349fb6a`）；可浏览对照 https://www.freqtrade.io/en/stable/strategy-callbacks/ 。版本化站点直开不可达，版本证明来自官方 Git tag API 与固定 commit，不能只以 stable 冒版本证据。
- **S5** Freqtrade 2026.11 执行源码：https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/freqtradebot.py
- **S6** Binance UNKNOWN 合同：https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info
- **S7** Binance 当前 USD-M 订单合同：https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade （本轮旧版 New-Order/New-Algo-Order URL 均跳至这页；查 New Order、Query Order、New Algo Order、Query Algo Order、Current All Algo Open Orders、Modify Order 小节）
- **S8** Binance 当前行情/资金费合同：https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data （Mark Price / Get Funding Rate Info / Get Funding Rate History）
- **S9** Gârleanu, N. & Pedersen, L. H. (2013), Dynamic Trading with Predictable Returns and Transaction Costs, Journal of Finance 68(6), 2309–2340, DOI `10.1111/jofi.12080`。作者原论文：https://w4.stern.nyu.edu/facdir/lpederse/papers/DynamicTrading.pdf （已打开全文；机制见摘要/§II，商品期货示例及限定见 §III/Table II；未把其历史净 Sharpe 搬作本项目收益）。
- **S10** Gould, M. D. & Bonart, J. (2015), Queue Imbalance as a One-Tick-Ahead Price Predictor in a Limit Order Book：https://arxiv.org/abs/1512.03492 ；原论文全文 https://arxiv.org/pdf/1512.03492 。
- **S11** quant-fabric 冻结 main 当前包装：https://github.com/aba415319ming/quant-fabric/blob/c6f467f3db52e605e2b6016af286c44bfa34cc46/executor/freqtrade_bootstrap.py （目标源码清单 blob `80010c7b8bc36fc6a8615127daef5727a8f3322e`；`enter` 第 1369 行，`order` 第 1570 行附近，挂接第 1641/1643 行；本席已直接读源码，未核现场加载）。

检索时刻：2026-12-03；网页来源用于当前文档合同，固定 Git commit 用于可复算实现。根席对外引用前需自行打开相应网页；网页无法抓取的 Git 原件可通过 GitHub connector 的固定 commit fetch_file 复取。本文没有改变生产代码、订单、密钥或现役授权。
