# judge/ 裁判

职责：从交易所与执行器原样采集事实，写只追加的哈希链账本，算 G1、O1、G2 与记分，生成日报。

谁能写：Claude 家族与 OpenAI 家族都签 GO；采集逻辑变更需新旧版本并行对账一致后才切换。被记分方不能改自己的记分数据。

待迁入（等 [#1137](https://github.com/quant-fabric-labs/quant-fabric/issues/1137) 共识，逐批移动并改引用）：
- `tools/account_*.py` 等账户流水与钱包读数工具
- `schemas/` 中的账本与回执格式
- 日报生成（现由 Hermes 巡检承担）

本目录内容进入 Hub 实盘运行路径之前，不影响实盘。

路径清单：[path_manifest.json](path_manifest.json) 列出仓内每个路径服务哪个目标、归哪个根负责、下一步是保留、迁移、拆分、重写还是归档；`unlisted` 为空表示全仓已覆盖。清单是计划与复查依据，不是合并门禁（门禁与否待 #1137 第 18 项裁定）。

基线门禁：路径清单里标 `"baseline": true` 的路径（仓位管理器、策略流水线、执行）被 PR 改动时，须附 [judge/baselines/](baselines/README.md) 记录，[baseline_gate.py](baseline_gate.py) 在 CI 里判本次在我们自己的回放或回测上（扣手续费、资金费、滑点）是否胜过当前已知最好做法；迁移、重构以回放一致的证据过门。
