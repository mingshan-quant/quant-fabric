# judge/ 裁判

职责：从交易所与执行器原样采集事实，写只追加的哈希链账本，算 G1、O1、G2 与记分，生成日报。

谁能写：Claude 家族与 OpenAI 家族都签 GO；采集逻辑变更需新旧版本并行对账一致后才切换。被记分方不能改自己的记分数据。

待迁入（等 [#1137](https://github.com/quant-fabric-labs/quant-fabric/issues/1137) 共识，逐批移动并改引用）：
- `tools/account_*.py` 等账户流水与钱包读数工具
- `schemas/` 中的账本与回执格式
- 日报生成（现由 Hermes 巡检承担）

本目录内容进入 Hub 实盘运行路径之前，不影响实盘。
