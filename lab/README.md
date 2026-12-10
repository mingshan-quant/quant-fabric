# lab/ 研究

职责：出题、回测、粗筛、细测、前向与预测卡。产出只是候选，进实盘须经 `trade/` 的签名与审查。

谁能写：任一家族直接提交，自动测试通过即可合入，另一家族事后抽审；触及钱路或裁判的共享依赖时按 `trade/`、`judge/` 规则互签。

待迁入（等 [#1137](https://github.com/quant-fabric-labs/quant-fabric/issues/1137) 共识，逐批移动并改引用）：
- `producer/` 与 `core/`（`core/producer` 与 `producer` 重名，迁移时合一）
- 研究类 `tools/`（如 `alpha_factory.py`、`alpha_grammar.py`、`build_research_queue.py`）
- `PIPELINE.md`（`executor/read_projection_v1.py` 读取此路径，需随执行端一起改）

Mac mini 上 research01 与 runner 正在运行，迁移前先读回其加载路径。
