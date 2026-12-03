# 入场授权到期不应直接清掉存量目标

## 00:27 JST 新头复核：旧问题已修，继续核实际增量

Main 已在 `07f84e63` 保留到期贡献，`558ef957f72d2caea61347d485494deed89df3a4` 的对应源 blob 为 `bd03b4bfda15c6b77c1ebdc259776ce401d00e56`。本席复跑确认旧自动 CLOSE 反例在该差额已修，不再把它列为当前缺陷。

新原函数反例是 A 到期且其目标 1 已实际持有；B 仍有效，当前有 long 信号、批准数量 1。净目标 2 减实际持仓 1 后的 +1 属于 B，但 `expired * change > 0` 使整笔 ADD 变成 WAIT_RULE_ENTRY_AUTHORITY。全有效、相同贡献与持仓的独立合成对照为 ADD。另两项控制通过：到期旧持仓保持 AT_TARGET；真实空仓时不补已到期 A 的旧目标。

```bash
python /path/to/evidence/net_expiry/review_delta.py \
  --source-root /path/to/558ef957-checkout \
  --output /tmp/net_expiry_delta.json
```

`review_delta.py` 复用本目录 `probe.py` 的原件提取器，校验新 blob 后执行原函数。`delta_result.json` 保留全部实际输出。此处的批准数量是 planner 输入假设，不冒真实账户资金批准或下单。不能为放开新 B 而取消“不得补旧 A”的控制；需要按原持仓/成交归属与有效新贡献分清可执行增量。

同一冻结头还存在调用链缺口：Worker 输入只给未过期 source；其下的 evaluator 只对这些 source 计算原 entry/exit，所以保留旧贡献尚未证明旧退出继续。最终 target Wire 的 ENTRY 又调用旧 writer 的 entry_deadline，故“首份策略到期后能读取新包”尚不等于“有效新规则能发单”。这两点分别需要旧退出和实际 create 边界判别，已交 [#1064 差额评论](https://github.com/aba415319ming/quant-fabric/pull/1064#issuecomment-7383193297)。

## 已复现的反例

冻结 [#1064 dfa8634a169e063d0608b2a73a28a7afcb5fd0a4](https://github.com/aba415319ming/quant-fabric/tree/dfa8634a169e063d0608b2a73a28a7afcb5fd0a4)。原 `executor/live_net_targets.py::apply_rule_decision` 第 48–49 行按到期过滤规则；第 69–110 行重建贡献并把旧币目标补零；原 `reconcile_rule_targets` 把这个差额判为 `CLOSE`。

最小输入为同一修订下的 A/B 两规则：A 原已持有 1 ETH，B 无信号；下一小时均无退出，仍为 `AT_TARGET`。再下一小时仅 A 的入场有效期过去，B 仍有效，规则修订未变、没有退出信号或签名收口，结果变为目标 0、剩余差额 −1、`CLOSE`。这是原函数的合成反例，不是现场已发生的平仓。

原 [main S25/S31](https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/SOP.md)规定到期停新开、存量沿原退出。故入口资格与持仓规则生命周期必须区分：新开不准不等于把原贡献删掉。保留旧目标也不足以闭环，还要保留原退出规则、原成交与订单身份、费用归属；实际退役走其明确授权。

本席已在 [#1064 原评论](https://github.com/aba415319ming/quant-fabric/pull/1064#issuecomment-7382985351) 当轮交反例。Main 正在同域施工，本 PR 仅交探针，不另开生产实现。当前空仓可以省去旧三仓迁移；不能据此省掉装机后持仓跨到期的正确语义。

## 复跑

在原仓冻结 `dfa8634a169e063d0608b2a73a28a7afcb5fd0a4` 的只读 checkout 上：

```bash
python /path/to/evidence/net_expiry/probe.py \
  --source-root /path/to/dfa8634a-checkout \
  --output /tmp/net_expiry_result.json
```

探针校验四个 Git blob 后，提取并执行原 `apply_rule_decision`、`reconcile_rule_targets`、原金额解析、摘要、UTC 与账户对账函数。没有用本席重写的算法替代原实现，没有连接交易所、加载 SDK、签新包或改变真实账。`result.json` 留完整合成输入、前后目标、账户计划与原件哈希。

判别结果：保留 A/B 修订、没有退出或收口时，A 到期只关其新开；既有 A 贡献和原退出继续，B 的有效新信号仍可正常并入。Main 修复后的测试应包括独立过期、明确退役与自然退出三种不同事件；新头只审受影响差额。
