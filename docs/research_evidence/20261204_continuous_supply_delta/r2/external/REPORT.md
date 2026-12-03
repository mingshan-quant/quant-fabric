# 多策略常驻、目标净仓与外部框架核对

## 裁决

**保留现有 Freqtrade 单写者；先把目标、实仓、在途、归属与费用连成守恒账，再局部引入优化器。当前不整套迁移 LEAN、NautilusTrader 或 Hummingbot。** 这是针对“最短真实成交闭环”的工程判断，不是框架排名。未核现场版本、未部署、未交易；上游证据观察时刻为 2026-12-03 UTC，冻结源码及 blob SHA 见 `source_manifest.json`。

本席先冻结 `INDEPENDENT_FREEZE.md`，再查官方文档、官方 GitHub 和原论文；未读其他席位结论。下述离线反例已实跑；不将纸面支持、模拟成交或论文结论写成实盘普遍主流事实。

## 1. 正确术语与最小架构

| 想解决的事 | 合适术语 | 具体含义 |
|---|---|---|
| 多套策略长期持续计算 | Multi-strategy portfolio / multi-alpha system；long-running strategy/controller | 策略常驻产出信号，不意味着信号永不过期、仓位永不退出 |
| 把候选信号变成统一投资组合 | Portfolio construction / capital allocation / alpha combination | 分配同一份资金与风险预算，合并同 symbol 意图 |
| 目标仓位与当前仓位之间下差额 | Target-position execution / target-portfolio rebalancing | 目标是最终持仓数量或权重，不是“每次再买多少” |
| 同账户同品种汇成真仓 | Position netting / order netting | 账户只向交易所发送合并后的必要净交易 |
| 账内保留策略各自贡献 | Virtual positions / strategy sleeves / sub-portfolios；PnL attribution | 保存资金、持仓及费用归属；不是交易所独立子账户 |
| 接管订单生命周期 | OMS / EMS；execution reconciliation | 下单、部分成交、撤单、未知回执、恢复和对账 |

这些术语有明确官方用例：[LEAN 的多 Alpha→PortfolioTarget](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/portfolio-construction/key-concepts)、[Nautilus 的虚拟仓与场所 OMS](https://nautilustrader.io/docs/latest/concepts/positions/)、[Hummingbot 的常驻 controller 与有限生命周期 executor](https://hummingbot.org/strategies/v2-strategies/)。不存在一个可把全部能力自动包办的“永久策略”标准开关。

对账户、合约乘数和时点统一后，最小计算是：

`账户目标 Q* = Σ策略已分配目标 q_s*`

`待下数量 ΔQ = Q* − 已确认真仓 Q − 仍可能成交订单的带符号剩余数量 R`

它还需通过现有 `position_policy`、交易所过滤器与订单状态机。目标更新时不能把“已请求撤单”当“已撤销”；旧单结果未知先对原单，不能用新 ID 重发差额。最低数量、步长、合约面值、杠杆前 stake 与数量的换算交 adapter，不能由公式省略。

官方源码实证：LEAN `OrderSizing.GetUnorderedQuantity()` 用目标减 `GetProjectedHoldings(...).ProjectedQuantity`；`BrokerageTransactionHandler.GetProjectedHoldings()` 汇总真实持仓及每笔开放订单的 `QuantityRemaining`。`ImmediateExecutionModel.Execute()` 再下剩余量。**LEAN 默认 `PortfolioConstructionModel.GetTargetInsights()` 只取同 symbol 最新活跃 insight，并不会自动叠加每个 Alpha**；需自定义合并。上述函数的冻结链接在 manifest。官方生成的 API 源码页仍展示旧式直接减 holdings/open orders，冻结 Git 已换成 projected holdings；本报告按冻结 Git 判读。

## 2. 哪些能拿来用，哪些现在不迁

| 框架 | 当前最有用部件 | 复用方式与裁决 |
|---|---|---|
| **Freqtrade（已有）** | 当前交易所执行、Trade/Order 数据库、`adjust_trade_position()`、trade custom data | **继续用。** 薄 adapter 接账户目标，保同 pair 单 Trade 约束。调仓回调可增减，但输入是杠杆前 stake、正负相对于 Trade 方向，不能直接喂带符号合约目标；反转需明确处理旧 Trade 结束与新 Trade。 |
| **cvxportfolio** | `SinglePeriodOptimization`、`FullCovariance`、`TransactionCost`、换手/参与率约束 | **最适合局部复用 Python 优化计算。** `execute(h, market_data=None)` 可绕开其市场数据服务；仍需自供预测及当前数据、统一周期/单位、从金额转合约量，并适配永续资金费、保证金和现有执行约束。股票默认成本模型不能直接充作币安永续成本。 |
| **LEAN** | Alpha→PortfolioConstruction→Risk→Execution 分层；目标与 projected holdings | **借接口和算法边界；现在不迁整引擎。** 类依赖 LEAN 的算法、证券、持仓与交易管理对象，不是 Freqtrade 插件。多 Alpha 同 symbol 合并与策略归属仍需设计。 |
| **NautilusTrader** | strategy/venue OMS、虚拟 position、事件缓存、执行对账 | **未来执行后端候选。** 对账户状态管理的表达更直接，但需交易所 adapter、状态/归属迁移和恢复验证；不能为了“支持多策略”现在另开第二写者。 |
| **Qlib** | 数据/特征/模型研究、滚动 online model 管理、信号→目标/交易决策 | **研究侧按需复用；不当现成实盘 OMS。** 适配 24/7 数据、永续品种/成本、模型输出与现有候选身份。官方 `TopkDropoutStrategy.generate_trade_decision()` 对多列信号只取第一列；不能当现成多 Alpha 合成器。 |
| **Hummingbot** | 多 controller、`OrderExecutor`、部分成交/撤单处理、controller 级持仓归档 | **借执行状态机；暂不整迁。** 这些部件依赖其 connector、MarketDataProvider、事件及 recorder。即使移入 Hummingbot，统一资金预算、同 symbol 意图合并及账本迁移也必须验证，不能凭“多个 controller”就宣布已解决。 |

边界原件：Freqtrade [FAQ](https://www.freqtrade.io/en/stable/faq/) 明确每 pair 一仓；[杠杆文档](https://www.freqtrade.io/en/stable/leverage/) 明确杠杆交易假设独占账户，不能两 bot 共用；[回调文档](https://www.freqtrade.io/en/stable/strategy-callbacks/) 说明仓位调整与部分成交替换语义。`available_capital` 的预算分摊不消除该杠杆假设。冻结 Binance adapter 明确不支持 Hedge Mode，且 PO 在其支持的 time-in-force 列表内。

局部库依据：[cvxportfolio 优化策略](https://www.cvxportfolio.com/en/stable/optimization_policies.html)、[成本](https://www.cvxportfolio.com/en/stable/costs.html)、[约束](https://www.cvxportfolio.com/en/stable/constraints.html)；[Qlib Online Serving](https://qlib.readthedocs.io/en/latest/component/online.html) 描述的是训练任务、模型上线和信号准备，不能据此推断交易所订单恢复已具备。Qlib/Hummingbot 的相关冻结函数见 manifest。

## 3. 真仓、归属与重启不能混成一件事

必须能对上三层：①交易所真实净仓/真实手续费与资金费；②策略分账（分配资金、虚仓、实际成本归属）；③独立候选的反事实影子收益。候选影子可用自己的假设成交与成本，但不能加总冒充账户实收。

**Nautilus 的官方文档直接提示：多策略可持有同账户同品种的缓存仓位，交易所却只报告账户净仓；恢复外部状态时偏好每 account/instrument 一个 claiming strategy。** 能恢复净仓不等于能推回各 sleeve 原归属。[官方对账](https://nautilustrader.io/docs/latest/concepts/execution/reconciliation/)

恢复也不是各引擎无条件自带：

- LEAN 重启重新跑 Initialize；经 broker 可恢复现金/仓位，开放订单取决于 broker 支持；策略内部状态需自行保存并重建。[部署/持久化](https://www.quantconnect.com/docs/v2/cloud-platform/live-trading/deployment)
- Nautilus 配 backing cache 可持久订单/仓位事件；策略 `on_save` 不是连续 checkpoint，官方说明 crash/SIGKILL 可丢自上次保存后的策略状态。不能把配置了 Redis/Postgres 当作一切已耐崩溃。[Live Node 配置](https://nautilustrader.io/docs/latest/how_to/configure_live_trading/)
- Freqtrade 支持 `Trade.set_custom_data/get_custom_data` 入库；可存小型策略版本/归属引用，但这本身不实现跨策略分账。重启不能只依赖内存字典。[持久 custom data](https://www.freqtrade.io/en/stable/strategy-advanced/)
- Hummingbot 已检视 `_initialize_cached_performance()`、`_load_position_from_db()`、`store_all_positions()`：有按 controller 归档/重载路径；后者从聚合净仓重建，不能据此认定活跃 executor 在任意崩溃点都可无损恢复。

“未来不停仓升级”可实现的目标应是：**升级不为换代码强制平仓**。稳定保存目标 epoch、策略版本、资金分配、fill/trade ID、订单关联、在途预留与归属账；旧仓继续绑定其适用退出规则。研究/权重模块可先影子替换，账户写者保持唯一。更换交易引擎仍可能需要受控重启和短暂停新开；不能许诺所有升级零停机。重启必须先读回真仓/未决单并恢复原账，不能用“净仓为零”推断无虚拟义务。

## 4. 四项建议的裁决与最小采用条件

| 建议 | 裁决 | 下个能改变决定的验证 |
|---|---|---|
| **全候选影子记账** | 优先。对已登记、冻结版本且数据可用的机会集记完整分母：入选/未选、被预算/同币占用挡住、缺数、过期、失败均留身份；影子收益与实际归属账分列。全候选不是无限跑所有历史模型。 | 同一时点全部候选，检查事后选择是否漏败者；用相同价格/费用口径复算，真实成交样本校准未成交与滑点，不能用触价即全成交证明 maker 优势。 |
| **按实绩小步调权** | 可采用受约束的渐进更新思想，但先确保实绩与影子可比较。用净收益、回撤/相关性、容量与样本不确定性，不按最近胜率追涨。 | 冻结基准权重、更新周期、评价窗和换手成本；比较冻结权重与小步更新的前向净收益/回撤。示意 `a_next=(1−η)a_old+η*a_candidate`，η/约束应由数据及现行风险政策确定，不凭空宣布最优。 |
| **风险与换手惩罚优化器** | 局部试验有价值，不作最短真实成交的前置。先 single-period，足够后再考虑 multi-period。 | 固定输入，比较简单有约束基线与 `预期收益−风险惩罚−交易成本−持仓成本`；无可信预期收益时可先做目标跟踪+风险/换手惩罚，不能把排名分数当收益率。优化改进须计求解失败、延迟、不可行、交易单位取整与保守 fallback。 |
| **maker 先挂后 taker** | 条件化执行策略；不能永久默认“更省”。普通 limit 不保证 maker，须确认 post-only/GTX 映射及拒绝处理。 | 同决策时点、同目标/期限/风险预算比较含未成交机会成本的 implementation shortfall、完成率与尾部成本；明确撤单确认后按最终残量补单。安全退出不能因等待省手续费而无期限延后。 |

优化器依据为 Boyd 等原论文 [Multi-Period Trading via Convex Optimization](https://web.stanford.edu/~boyd/papers/cvx_portfolio.html)：它优化给定预测下的收益/风险/交易和持仓成本，论文明确没有解决预测本身；“凸问题求得全局最优”不等于“全球最赚钱策略”。Cont/Kukanov 原论文 [Optimal order placement in limit order markets](https://arxiv.org/abs/1210.1625) 把费用、队列、流量和成交偏好共同纳入订单配置，不支持只按 maker/taker 费率决策。

Hummingbot 冻结 `OrderExecutor.control_limit_chaser()` 等待 pending cancel，`process_order_canceled_event()` 保存部分成交，`place_open_order()` 用目标减累计已成交重新定量；`LIMIT_CHASER` 映射 `LIMIT_MAKER`。**它不是现成的“超时必转 taker 且总成本更低”保证。** Freqtrade 调价回调对部分成交和取消失败另有语义，应按真实加载版本验证。Binance [订单 API](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Order) 列出 GTX 及 origQty/executedQty 等订单字段；剩量须据最终成交/撤单状态计算，实际 maker 身份与手续费以成交回报确认。

## 5. 已跑反例：净额能省外部成交，却不能省掉归属账

命令：`python audit/r2/external/netting_counterexample.py`。输出见 `netting_counterexample.result.json`，状态 **PASS**。这是假设价格、假设费率下的精确分数运算；不是币安费率断言、回测收益或现场恢复演练。

线性永续、乘数 1，账户权益 1000，A/B 各分配 500；价格 100 时 A 目标 +1，B 目标 −0.8，实际仅买 +0.2。假设单边费率 0.1%，实际开仓费 **0.02**；把两候选当独立交易，影子开仓费合计 **0.18**。两种成本都可各有用途，但不能相互冒用。

价格到 110、假设资金费率 0.01% 后，实账权益 **1001.9778**。按事先规定的归属方法：A **509.969**，B **492.0088**，合计与实账相等；实际手续费只归属一次。若两策略都领取整个账户盈利，会重复申报 **3.9556**，而真实增益只有 **1.9778**。

更强的反例：此时 **B 退出虚拟空仓，而 A 保持 +1，账户目标从 +0.2 增为 +1，必须外部再买 +0.8**。这个“策略退出”实际增加账户多头，不能机械地标 reduce-only。交易所只看到 +0.2，也无法区分原分账是 `(A=+1,B=−0.8)` 还是 `(A=+0.2,B=0)`。因此相反 sleeve 必须有明确风险预算、退出/内部转移规则及持久归属原账；当前未具备时，同 symbol 先保持既有一仓规则，候选仍可全部影子比较。

其他已跑结果：

- 目标 10，真仓 4，开放买单剩 6：正确新单为 0。部分成交后撤单期间又成交 1，最终真仓 7：应补 3；若按旧剩量 4 补，最终仓位变 11。
- 买 1、到达中价 100：立即 taker 总成本 **100.060005**；maker 先成交 20%、剩余在涨价后 taker，总成本 **100.2000798**。后者手续费更少（0.0420798<0.050005），全部执行成本却多 **0.1400748**。需要比全成本，不能只比佣金。
- 胜率 80%、平均赢 1、平均亏 5、每笔成本 0.1：期望 **−0.3/笔**。胜率不是盈利指标。
- 两策略各买 0.4、共同品种可承受本次交易量 0.5：各自看都合格，合计 0.8 超容量。策略数增加不自动增加资金、盘口容量或独立机会。

## 6. 下一验点与重开条件

下一步只需在现有目标消费者的同环境离线入口回放三件事：**同币相反目标/退出导致增仓、partial-fill→cancel race、重启保归属与费用守恒**；有可复用原证则直接复用。将此接口与影子账接到当前最短真实成交路径，按现规则保管有效在途，不等全平台重构。

若 Freqtrade 适配在同账户模式下实测不可表达所需目标，或状态恢复成本持续高于候选后端，才以相同故障样本比较 Nautilus/LEAN/Hummingbot 并重排迁移。若已有可信全候选影子和归属账，不重复建账；直接检验小步调权/优化器。maker→taker 只有在可比实际样本改善全成本且未恶化风险/完成率时前移。上述条件与初始冻结一致。

### 最有用的六个官方入口

1. [Freqtrade 杠杆账户独占约束](https://www.freqtrade.io/en/stable/leverage/)
2. [LEAN 多 Alpha 与 PortfolioTarget 合成边界](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/portfolio-construction/key-concepts)
3. [NautilusTrader 执行对账与 split NETTING ownership](https://nautilustrader.io/docs/latest/concepts/execution/reconciliation/)
4. [cvxportfolio 可独立执行的优化策略](https://www.cvxportfolio.com/en/stable/optimization_policies.html)
5. [Qlib Online Serving 的实际职责](https://qlib.readthedocs.io/en/latest/component/online.html)
6. [Hummingbot OrderExecutor 冻结源码](https://github.com/hummingbot/hummingbot/blob/3351adad0a09f6a57a202219d3e52fe794672421/hummingbot/strategy_v2/executors/order_executor/order_executor.py)

