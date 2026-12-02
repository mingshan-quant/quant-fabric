# R52 独立冻结：稳定执行与真实成本反馈
冻结对象：aba415319ming/quant-fabric main `35d7d264d68c827184eb39d2f78a59c6f2d30438`。
席位：GPT 云端独立切片 /root/r52_runtime_feedback；没有 SSH、生产钥或下单能力；Main 持有现场及执行代码写域。本件为原件审查、隔离实验、接口建议，未改生产代码、未声称装机或真实成交。冻结时刻以本文件旁 manifest 的 UTC 为准。

## 读取边界
已读冻结 AGENTS、SOP、ROLES_SCOREBOARD、PIPELINE、docs/GPT_REVIEW 及下列源文件；任务状态只读 #233 正文和它指向的 Main 原帖 7354691614、7345592781、7344482666。未读 Claude 7354226205、PR1040 或其他席判断原文。Main 原帖引用的独审结论只作为 Main 报告，不据此自签。
注意：文件封存前 root 发来已冻结通知，附带转述一个待核命题“freeze_package_comparison 无调用”。这个命题不进入本独判的已证事实；以下源码实验、版本分层、止损阻点均已在收到转述前独立完成。调用覆盖不完整之处仍写缺证，后续对碰另件追加。

## 独立判断 1：最短接替路径
长期接口应为稳定的执行/恢复进程 + 验签版本化规则数据 + 每币统一净目标 + 原账户单写者，现有按包接替继续承担已授权取数，不把重构变成当前取数或首笔的新门槛。

当前事实：
- 签包结构仍含 strategy.py、params.json、config_fragment.json、evidence.json；manifest 哈希及签名、有效期是实有能力。稳定执行器仅接收规则数据不是当前已证能力。
- 冻结 consumer 的配置把 position_adjustment_enable 和 stoploss_on_exchange 设为 False；bootstrap 在 LIVE 启动再次强制这些边界。因而“多个 enter_tag 已能多规则分仓”“只启用 position adjustment 就成净额执行”均不成立。
- position_policy 已有单账户权益/可用资金、未反映预留、交易所数量精度/最小额、强平价在止损外等可复用能力；它按当前单候选/币做入场规划，不可直接当作已采用的多信号净额管理器。
- #233 原账2257 报告 03:26:49 JST 为同一 2026.11 live 回合准新开、对账 PASS、0单0成交，30币535条分析无入场信号；这是 Main 的现场报告，云未直读运行原件。新候选 b965066c 在纸盘身份/配置接替链上，不能声称已载或有实盘收益。

推荐给 Main 的连续切分：
1. 在原签名/收件/选择链先增加有限语法的规则数据合同和稳定适配器版本引用，复用已有寿命、nonce、保管和失败回执。固定解释器/执行器的发布版本独立于每次规则 revision，规则变化无需重启进程；最初只映射一个当前已支持规则，回放验证同输入输出等价。
2. Mini 先在共同资本、同机会窗生成每规则目标贡献；汇总后由同一 position_policy 输出每币净目标。Hub只执行已冻结规则，不让 AI 临场决定订单，也不在 Hub 重做研究。
3. 每币使用明确的基础资产数量或合同张数，冻结 `target_revision, effective_at, expires_at, rule_set_sha, capital_snapshot_sha, market_snapshot_sha, policy_sha`。按已确认持仓及活跃原单剩余量计算未下单差额；不能只做 target-current，否则部分成交/重启重复下单。
4. 旧单 UNKNOWN 时对原 client ID 查证；新 target 不能制造新 ID 绕过不明回执。转向先减少并核终态，再按原开仓条件建立反向；停新开仍允许退出。规则到期/停用不自动等于立刻清零旧仓，必须按冻结的存量退出归属处理。
5. 采用仍走 Main 原单写接替/独立审查。先验证重启、部分成交、撤单并发、乱序 revision、同币相反信号、资金争用，再现场小额读回；这些是该实现差额的核验项，不新增通用审批。

最小接口算例（仅代数，不是成交）：规则A目标+5、B目标−2，账户目标+3；确认持仓+2、原买单尚余+1，应新增0。撤单尚未确认不能把余量当0。此算例在 probe_feedback_layers.py 中保存。

推翻条件：
- Main给出当前已加载且可复取的多规则净目标消费者、同资本冲突/部分成交/未知回执原件，且上述目标在原执行进程无需换包即采用；则“待实现”须缩小到真正未覆盖差额。
- 隔离等价回放改变现役单规则下单/退出行为，或目标更新触发旧单身份丢失/重复风险，即拒绝该稳定适配器版本；继续原入口。

## 独立判断 2：交易所止损的实际首断
方向可做，不能只把 stoploss_on_exchange 改 True。冻结源码有三处明确合同差额：
- executor/freqtrade_consumer.py 的 native_config 写 False。
- executor/freqtrade_bootstrap.py LIVE加载边界拒绝非False；只包装 Exchange.create_order 来建立原请求上下文。
- executor/live_orders_v1.py WireJournal.create_once 只允许 limit/market，lookup 使用普通 origClientOrderId，缺条件单身份及查询/撤单合同。

已读官方 Freqtrade tag 2026.11 原件：Binance futures映射 market→stop_market；Exchange.create_stoploss 是独立方法，直接调用低层 _api.create_order；其 futures 路径带 reduceOnly=True。Binance适配器已写 stoploss_query_requires_stop_flag=True 和 stoploss_algo_order_info_id=actualOrderId，requirements钉 ccxt==4.5.94。官方功能存在不等于项目受保管入口已接通；本云未核 Hub 所载 upstream 文件/CCXT哈希。

隔离实验 probe_stop_wire.py 调用冻结项目真实 WireJournal，不触网：
- 无原上下文的 stop_market：live_wire_original_operation_required。
- 已有原上下文的 stop_market：live_wire_order_type。
- 两例 vendor_create_calls=0，persisted_orders=0。
由此冻结的“只开配置”方案无效；不是下结论说 Binance/Freqtrade 不支持止损。

官方 Binance 当前合同核到：条件单走 POST /fapi/v1/algoOrder，使用 clientAlgoId、algoId；查询还要关联实际触发的 actualOrderId。quantity+reduceOnly 与 closePosition 的两种语义不可混用，closePosition=true不能再带quantity/reduceOnly。触发价的MARK_PRICE/CONTRACT_PRICE和priceProtect须冻结；priceProtect可因价差条件延迟触发。这些官方接口事实仅用于合同设计。

最短落点：Main扩展原单写者/原journal的“保护退出”操作及条件单身份；连同查询、撤销、触发后实际订单/成交归属、重启恢复、与正常退出竞态一起接到原对账。不另起守护下单器。规则止损距离继续经position_policy计算，不把账户风险参数和交易所触发价混为一数；先在同版官方接口无钥fixture回放，现场是否有效要以交易所实际保护单读回为证。按#233现行约定，首笔前给可验证方案/拒因但不把止损改造设成新的首笔门槛。

推翻条件：
- 当前已载扩展版给出条件单从原授权上下文→唯一clientAlgoId→algoId→actualOrderId→实际fill及资金/订单对账的全链原件，则项目接口缺口已闭。
- 部分退出后保护数量大于存量、旧保护单留存覆盖新epoch、普通退出与保护并发反向开仓、unknown后换ID重发，任一反例即否该实现。

## 独立判断 3：真实费用接收存在；比较/后继必须另证
实际调用链：
`core/producer/loop.py SideWork(native=True).tick → native_sidework → refresh_hub_status.native_cycle → consume_feedback.receive_transport_page → _round_execution / _economic_disposition → Store持久处置 → transport_ack_request → confirm_transport_ack`。
回放推进另由loop._native_before_registered调用advance_bar_replay；没有把receive+ACK冒充后继执行。

Hub实付成本来源：
`executor/live_account_v1.py _order`按symbol/orderId取普通订单+userTrades，数量与终态核齐；`_funding`按同币真实fill起讫取FUNDING_FEE流水，要求本地native funding一致才冻结完整原件；`executor/feedback_v1.py rounds/round_execution`在完整venue原件时输出实付佣金、资金费、fill价格/数量。
LIVE净额从真实fill realizedPnl减USDT commission再加带符号funding；非USDT费用或混币费用缺换汇证据时净额UNKNOWN，不拿配置费率冒实付费用。该事实与旧DRYRUN cost_feedback_v1 / cost_feedback_projection_v1 的配置费率观测是不同层。

核心版本判断：
- consume_feedback._round_execution明确接受2026.9/.10/.11/UNKNOWN。2026.11不是整条回流死路。
- freeze_package_comparison/_comparison的旧固定协议确实钉2026.10、research-01、60m、LONG、30笔及三族。它只约束该协议，不涵盖后面的NR/FROZEN_BAR_REPLAY/FROZEN_GENERATED_RETURN_PAPER协议；后者从结果或签包读取engine，并做同版绑定。
- 是否有真实候选在签包前登记哪一协议、调用者是否仍在使用某个冻结函数，须沿实际包装分支证明。仅发现旧版本字符串、函数定义或单个下游消费者都不足以宣布整个闭环死/活。
- 没有冻结比较/回放规则时真实费用照存、NO_CHANGE照ACK，不自动产生经济后继；30币当前包的Main原帖2216明确报告此范围。真实自然成交后效仍未到。

隔离实跑 probe_feedback_layers.py 的结果：
1. 输入合成2026.11 LIVE原件，本地账故意写净益999、费用77/88，而真实venue原件为毛收益2、佣金0.04+0.0408、资金费−0.03；实际投影净额1.8892，证实走venue证据而非本地净益字段。
2. 同一payload实际持久接收、NO_CHANGE/FROZEN_COMPARISON_NOT_REGISTERED，native_net_profit仍1.8892；签名ACK重复生成字节相同，确认后cursor=1，后继0。
3. 放入旧2026.10比较规则后，同2026.11费用仍接收，比较记COMPARABLE_NATIVE_FIELDS_INSUFFICIENT；未误算进旧版样本。
4. 非USDT费用净额UNKNOWN；venue费用证明未完整时不产生ROUND_CLOSED；未列入版本合同的2026.12被拒。以上全部synthetic，无真实交易、无生产状态修改。

推翻条件：
- 对冻结main复跑上述probe而2026.11无法持久接收/ACK，或成本被改写为配置费率，即推翻当前“接收存在”。
- Main提供同包/同引擎/同父反馈ID的事前规则、持久决定及下一研究真实领取/完成原件，即把对应“后继缺证”升级为已证；不能用别包、旧引擎、无费用模拟充数。
- 若未注册比较也能生成经济胜出/加码，或新引擎费用被计入旧版比较，按真实反例修消费边界。

## 多信号归因、调权与退役接口
每币净额交易只有一套交易所成交事实。保留两种账：实际账户的fill/fee/funding流水；冻结分配方法下的每规则归因/影子反事实。后一种不叫真实每规则成交。
- 实付事件保venue/account/symbol/order/trade/income唯一身份；传输sequence与交易身份分开；保quote和费用asset，缺转换证据不补猜。
- 签名目标保每规则贡献向量及组合资本/风险预算。成交后按预先冻结的分配法回记真实净订单份额；净额内部抵消没有真实成交，不能虚构佣金或独立盈利腿。
- 资金费按结算时刻真实净持仓及当时冻结归因权重分配，并核对所有分配之和等于账户现金流水。当前按trade窗口求symbol funding适合原同币单仓合同；新增多规则共享净仓后需审时间归属，不能为每个虚拟策略重复计整笔资金费。
- 调权/退役用同资本、同机会网格、净成本后的增量与相关性、样本不确定性；保持固定评价点/适用序贯规则。工程回放吻合仅证明实现一致，不等于经济胜出或全族淘汰。
- 信号失效、停新开、风险减配、经济退役分列原因；旧仓退出政策及必要恢复件仍在。经济替换/加码沿现行S24；首次最小额采样另行允许。

外部对照：LEAN以portfolio target经过风险调整交execution model，未成交余量参与下单差额；Nautilus明确虚拟position与交易所net position可不同。采用其接口分层思想比迁移整套运行栈更短；是否换栈以后以同题成本/正确性/后效比较，不因现系统限制排除。均仅引用官方文档。

## 证据与可复跑定位
本地目录：`r52/runtime/sources/`（冻结项目源）、`r52/runtime/upstream/freqtrade2026_11/`（官方tag源）。
实验命令：
```sh
python r52/runtime/probe_feedback_layers.py
python r52/runtime/probe_stop_wire.py
```
结果：`r52/runtime/probe_feedback_layers.result.json`、`r52/runtime/probe_stop_wire.result.json`。
Main原帖：
- https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7354691614
- https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7345592781
- https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7344482666
工程原件均可由 https://github.com/aba415319ming/quant-fabric/blob/35d7d264d68c827184eb39d2f78a59c6f2d30438/ 加相对路径复取，逐文件blob身份见manifest。
官方：
- https://github.com/freqtrade/freqtrade/blob/2026.11/freqtrade/exchange/exchange.py
- https://github.com/freqtrade/freqtrade/blob/2026.11/freqtrade/exchange/binance.py
- https://github.com/freqtrade/freqtrade/blob/2026.11/requirements.txt
- https://www.freqtrade.io/en/stable/stoploss/
- https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade
- https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/execution/key-concepts
- https://nautilustrader.io/docs/latest/concepts/execution/

