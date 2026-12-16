# 基线对比记录

改仓位管理器、策略流水线或执行模块（路径清单里 `"baseline": true` 的条目）的 PR，必须在这里新增或更新一份 `qf.baseline-claim.v0` 记录，`tools/repository_checks/baseline_gate.py` 在 CI 里判：

- `improvement`：写明当前已知最好做法的来源与指标，和本次在我们自己的回放或回测上（含手续费、资金费、滑点）的指标；扣费净收益须超过基线加预测卡通过线，最大回撤不得更差。只复现或照搬基线的，用基线自身数字比，过不了。
- `equivalence`：迁移、重构等不改行为的改动，附回放输出一致的证据。
- `fix`：恢复、兼容、备份、错误状态等修复，不必提高收益；`tests` 列出本 PR 新增或改动、在 base 失败而在 head 通过的回归测试（须在 tests/ 下且在本 PR diff 内，门禁核对；“base 失败”由审查方复跑核对），附证据。

本门禁只查路径覆盖与记录格式（输出 `verifies: paths_and_claim_format_only`），不证明效果：不跑 fix 测试的新旧对照、不比 equivalence 两边输出、不核 improvement 数字是否同一输入。实质放行由未施工方从固定 base/head 复跑原件判。

```json
{
 "schema": "qf.baseline-claim.v0",
 "module": "executor/position_policy.py",
 "kind": "improvement",
 "baseline": {"source": "现行 main 的定仓 + 文献中最好的扣费定仓做法", "metrics": {"net_return_after_costs": 0.012, "max_drawdown": 0.08}},
 "candidate": {"metrics": {"net_return_after_costs": 0.019, "max_drawdown": 0.07}},
 "pass_line": {"min_net_gain": 0.003},
 "data": {"method": "replay", "window": "Hub 成交回放 2026-10-01..2026-12-01", "costs": {"fees": true, "funding": true, "slippage": true}},
 "evidence": "<提交>:<回放输出路径>"
}
```
