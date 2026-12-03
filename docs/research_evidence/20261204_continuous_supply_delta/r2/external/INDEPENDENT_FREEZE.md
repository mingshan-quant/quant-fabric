# 外部框架独立判断冻结

落点：`audit/r2/external/`。任务边界为官方文档/源码核对与可复取离线反例；不安装交易引擎、不接现场、不下单、不改生产代码。

## 独立性

本轮仅已读任务、用户授权、`audit/AGENTS.md` 与下列官方原件；未读本轮其他席位/模型结论。此处先冻结排序和推翻条件，后续证据增量列入报告。

## 初判

1. 保留已有 Freqtrade 实盘执行路径，新增薄层的策略目标聚合、资金归属和状态校验；当前整套迁移 LEAN/NautilusTrader/Hummingbot 不是最短验证路径。
2. 长期多策略常驻与目标仓位差额调仓是不同层级：常驻策略持续更新 signal/target，账户层统一做 portfolio construction/target netting，execution/OMS 按真仓及在途订单计算差额。不能把“支持多策略”推为自动支持同账户同 symbol 的资金归属和重启恢复。
3. Freqtrade 同 pair 单仓、杠杆模式独占账户约束是实在边界。若现策略依赖多进程同账户同 symbol 并发，必须改成单一账户写者/合并策略，或隔离真实子账户；`available_capital` 只是资金预算，不解决杠杆独占假设。
4. cvxportfolio 最适合先作为独立目标优化函数复用；Qlib 适合研究/滚动信号层；LEAN 的目标模型适合作接口参照；NautilusTrader 的虚拟仓/对账可作未来引擎候选；Hummingbot 的 controller/executor 和执行状态机可作执行设计参照。均不能未经适配当作 Freqtrade 插件。
5. 四项建议排序：先全候选影子账与真仓归属守恒，再小步调权，再验证风险/换手惩罚，最后按实测有条件启用 maker→taker。影子收益不等同可成交收益，maker 优先不保证成本更低。

## 推翻条件

- 若现 Freqtrade 单写者无法在可接受改动内表达净目标/部分减仓/重启归属，而某候选引擎在同交易所、同账户模式、同订单故障样本已通过对账和恢复实验，则重排迁移优先级。
- 若已有可靠的全候选、含成本、固定机会集影子账，且运行资金/在途守恒已证，则不重复建设，直接检验优化器或调权增益。
- 若凸优化器用预注册的 walk-forward 净收益/回撤/换手/约束违规评价，持续优于简单有上限的等权基线且输入可校准，则前移；若只改善回测毛收益，暂不采用。
- 若 maker→taker 在同决策时点、固定 deadline、同风险上限的真实执行样本中改善 implementation shortfall，且未增加未成交/追价/尾部风险，则采用；费率低或模拟成交好不构成推翻证据。
- 若官方源码或冻结版本与文档不符，以冻结源码、同环境可复取行为为准，不把最新版功能回填当前部署版本。

## 首批原件

- https://www.freqtrade.io/en/stable/faq/
- https://www.freqtrade.io/en/stable/leverage/
- https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/portfolio-construction/key-concepts
- https://nautilustrader.io/docs/latest/concepts/execution/reconciliation/
- https://www.cvxportfolio.com/en/stable/optimization_policies.html
- https://hummingbot.org/strategies/v2-strategies/

