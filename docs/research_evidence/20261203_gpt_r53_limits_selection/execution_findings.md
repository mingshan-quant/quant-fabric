# R53：杠杆、持仓与同币多规则的执行合同

## 结果

冻结 main 的动态执行分支已取消旧 500 USDT 总额、50 USDT 单笔、1x 杠杆帽，并允许多币持仓。尚存的同币限制真实存在，且贯穿策略配置、加载校验、账户预留闸与最终订单闸；不能只把 position_adjustment_enable 改成 True。当前证据支持“已有稳定执行骨架和若干签名规则/策略类型”，不支持“任意规则数据均可直接驱动、同币多规则可共存的通用执行器”。现场加载与在途状态未取到，不把 Git 能力冒充已装已有效。

初始独立判断保存在 execution_independent.md，先于别席意见；截至本报告没有读取 Claude/GPT 评论或 PR 讨论。

## 版本与原件

- 项目：`aba415319ming/quant-fabric@3be0d1262476d83b2d4b90a40edfdbec31de5a44`。`execution_sources/source_manifest.json` 记录21个实际读取文件及 Git blob SHA，21/21核同。
- Freqtrade 官方：tag `2026.11` → commit `5defb92b6064de80c19c197f7d7668015118f4ba`。`freqtrade_2026_11/source_manifest.json` 中6个官方源码/文档 blob核同。网页 `/en/2026.11/` 在检索工具不可访问，改以该官方Git版本源码和同版docs为准，没有冒用2026.1/2026.3文档作同版证据。
- 没有安装/运行完整 Freqtrade；实际执行的是冻结项目纯算法与真实 AccountGate+临时SQLite，另含明确标注为 proposed 的纯净目标反例。未访问生产或密钥，未下单。

## 四种对象必须分开

|对象|身份与实际含义|本轮判断|
|---|---|---|
|交易所仓位|USD-M 单向模式按 symbol/positionSide=BOTH 汇总的带符号数量、均价、保证金与强平状态|同币多笔订单可以改变同一净仓，不天然产生多个可独立定杠杆的仓位。改双向会改变现行S25逐仓单向合同，本轮不做。|
|Freqtrade Trade|引擎内部持仓生命周期及订单集合|2026.11普通入场从白名单移除已有Trade的币；position adjustment可以给现有Trade追加/减少订单，不能在该Trade内更改杠杆。|
|订单|独立 clientOrderId/orderId、请求数量、累计成交、未成交余额和状态|多订单不等于多仓位；UNKNOWN不等于未成交，撤单请求不等于撤单终态。|
|规则贡献|规则版本/信号时刻/目标数量及分摊成交、费用、资金费和损益|这是项目需要建立的虚拟账与归因合同，不能把新建多个FT Trade当作已完成。净目标为零也不代表贡献与失败分母可删。|

官方Binance资料：

- New Order：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Order>（已跳转官方合并Trade页）。单向BOTH，双向LONG/SHORT；reduceOnly不能用于Hedge Mode。`newClientOrderId`只承诺当前挂单中唯一，跨重启持久幂等仍须自己的订单账。
- Initial Leverage：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Change-Initial-Leverage>。当前最大值按symbol的bracket 1 `initialLeverage`查询，不能再写死125倍。
- Brackets：<https://developers.binance.com/docs/derivatives/usds-margined-futures/account/rest-api/Notional-and-Leverage-Brackets>。杠杆还与名义规模分档及用户的notionalCoef有关；最大可选倍率不等于给定规模可用倍率。
- Position：<https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V3>。字段有symbol/positionSide、带符号positionAmt、entryPrice、isolatedWallet、liquidationPrice等。

官方FT同版原码：

- <https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/freqtradebot.py>：enter_positions排除已有Trade币种（810附近）；check_and_call_adjust_trade_position（937附近）；leverage在首次Trade外计算，现有Trade直接复用trade.leverage（1330附近）。
- <https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/docs/strategy-callbacks.md>：Adjust trade position；额外订单不计max_open_trades，回调需自有幂等/严格触发；回测每根K线与实盘约每5秒调用的频率差必须纳入评价。不能以回测一次/根直接证明实盘不重复。
- <https://github.com/freqtrade/freqtrade/blob/5defb92b6064de80c19c197f7d7668015118f4ba/freqtrade/configuration/config_validation.py>：_validate_unlimited_amount禁止max_open_trades与stake_amount同时unlimited；现有有限engine_stake_seed加动态回调符合该约束，seed不是订单资金帽。

## 哪些可以拆，哪些已有拆除，哪些必须保

|限制/机制|冻结源码原件|判定与具体替代|
|---|---|---|
|固定1倍/50/500|position_policy.LEGACY_POLICY；allocation；bootstrap.price、order的is_dynamic分支|schema2分支已绕开；不要仅凭旧常量误报。只在无消费者且上一恢复件仍可用时退旧。现场是否schema2仍需加载原件。|
|固定同时持仓数|consumer.config_for/max_open_trades=-1；bootstrap.init|已开放。别把max_pending_intents=1等同最多1仓。|
|并发提交=1|position_policy.dynamic_policy；AccountGate.__init__、_entry_reason|目前是持久预留与未知单防重，先保。实测ORDER_KNOWN不占未确认槽，已有多币持仓不需改此槽。只有出现可测提交吞吐瓶颈，才比较有限并发与串行；不能为了“并行”引入多写者。|
|同币不叠|SOP S25；consumer.config_for=False；bootstrap.init硬验；account_gate SAME_PAIR_ALREADY_OWNED；bootstrap.order aggregate_position_limit|这是限制表达力的真实边界，但直接删有错单反例。先给单写者增加规则贡献+净目标+部分成交归因合同，迁消费者后再退对应同币拦截。|
|持仓内更改杠杆|FT2026.11 get_valid_enter_price_and_stake现有Trade分支|官方引擎能力边界；需单独适配，不由调整回调返回值实现。最小候选先冻结一Trade期间的杠杆，改变目标敞口用数量表达。|
|固定算法allowlist|position_policy.dynamic_policy只接受VOL_STOP_SIGNAL_V1、FORECAST_HORIZON_EXPOSURE_V1及REGISTERED_RETURN_RULE_MINIMUM_V1；consumer._policy_strategy特定绑定|可把经过冻结检验的算法/参数/目标写为签名数据；先明确版本化schema与已批准操作集合，不能把任意代码执行改名为“数据驱动”。|
|订单/反馈幂等与未知回执|AccountGate.reserve_intent/begin_submit/unknown；third_party project.patch|保。UNKNOWN在121秒后仍不能新开第二次提交许可，已经实测。|
|余量/费用与账户可用余额|AccountGate._entry_reason；position_policy.allocation/native_plan|保真实资金守恒；available已经扣交易所保证金，只扣未反映本地预留及新增费用，不能再扣一次已持保证金。|
|止损外强平、实时过滤器、回撤阈值、签名/时效/当前run/单写|position_policy及AccountGate对应分支|逐项保其具体失败防守；该策略/规则变化要在同合同测试，不新增泛化审批。|

## 实测和可跑反例

命令：`python execution_repro.py`（在本目录或任意目录运行均可；只用Python标准库，来源目录随脚本携带）。原输出为 execution_repro_output.json，共11项PASS。

1. 实际动态allocation在合成权益10000、权重9、交易所最高20场景选择10倍，名义89108.91089，证明没有1/50/500硬帽。只是纯算法探针，没有经济资格、最小额、完整native过滤器或下单通过含义。
2. 相同输入只把可用最大杠杆从8改到20，margin-first名义敞口从71428.57143变为89108.91089；notional-first两者都保持8991.008991，融资倍数8/10。故“放开融资帽”与“保持风险不变”不能混同。现役分支要查实际算法。
3. 真实AccountGate：第1单RESERVED时第2币WAIT；第1单有orderId转ORDER_KNOWN后，第2币可RESERVED再ORDER_KNOWN；单提交槽不等于单持仓。
4. 同币新intent仍被SAME_PAIR_ALREADY_OWNED挡住；重复begin_submit、重新构造AccountGate后均不会再给submit_once=True。
5. UNKNOWN经过121秒、刷新账户观测后仍保原预留；不会因为信号过期重发新ID。
6. proposed反例：规则A目标3、B目标2，已成交2、挂单剩3，正确新delta=0；把5当每轮订单会越买越多。确认撤单终态后新delta才=3；UNKNOWN返回WAIT。
7. proposed反向：净多3改目标净空2，先reduceOnly卖3，终态且平仓对账后再新开卖2，不能把减仓当卖5直接透支反开。
8. proposed同向归因：合并成交2按A:B=3:2分成1.2/0.8，费用0.02分成0.012/0.008，总量/费用守恒。只证明这一算例；反向规则净抵、资金费/滑点/PNL、FT适配未完成。

## 对“稳定执行器+签名规则数据”的最低具体合同

一个规则版本提供：rule_id、版本/内容hash、机制/参数、有效期、点时币清单、目标数量或明确的风险预算→数量转换、成本口径、融资规则、取样/加码资格及原冻结评价链接。执行器以账户单写锁读取同一账户观测版、活跃规则目标版和持久订单账，算符号净目标；订单身份绑定目标修订、symbol与执行序号，重试查询原单。每个fill只消费一次并在贡献账分配；部分成交、撤单、未知、到期、规则退出和反向必须有显式状态。

净目标候选式是 `sum(rule_target_qty) - actual_position_qty - signed_pending_remaining_qty`；只有已确定状态的pending可入算，UNKNOWN先核原单。这个式子不是完整交易系统：不同规则相反目标、止损冲突、风险预算冲突、净额收益与虚拟分账差异、资金费分摊仍须先冻结合同；不能把各规则的独立模拟收益相加冒充真实账户收益。

实际最小改法可以先限定同币同方向多规则、单Trade固定杠杆，使用原生position adjustment做delta。先复用现有单写/预留/幂等/账户闸，把同币判定改成允许同一聚合owner的调整；新规则不是新writer。根据真实收益和故障/延迟再决定是否扩为相反方向净抵。这个顺序是实现假设，需非施工者按冻结差额实测。

## 资格和后效

S24允许满足开发双费净正、前视/递归PASS的冻结候选先走最小可下单额取数，不需要把14天影子前置初次入场；未有经济资格不加码。扩大币数、杠杆空间或同币规则不能跳过这一区分。

本轮能计的是代码边界与反例取证完成；没有G1利润改善证据，没有G2采用后可比改善证据，没有现场已加载证明。Main下一验点：提供实际加载profile、签包算法、FT runtime/源码hash和同币原失败事件；若现场已非这里的限制，按实际原件修正。本报告没有请求增加资金、权限或Owner行动。
