# 生产流水线

1. 假说与数据：Mini以行情、假说和已试集冻结小批，交评价程序（`candidate_generation`）。
2. 实验与评价：Mini按冻结成本评价并保留失败和缺数，签包程序读合格结果（`cost_verdict`），入场与加码依S24。历史候选的选择偏差可用[CSCV/PBO](tools/research_pbo.py)诊断。[前视与递归检查](core/producer/analysis_gate_v1.py)按对应策略的冻结结果核验。
3. 签包实载：Mini签包，Main固定发布，Hub验签后由执行程序加载（`package_signing`、`hub_intake`）。成交对账：Hub用独立行情执行、风控并对账；Mini反馈程序读交易与费用，备份还原读原账（`strategy_simulation`、`reconciliation_feedback`）。
4. 反馈决定：Mini持久记录反馈与后继或NO_CHANGE再准备ACK。生成程序依可用父反馈登记下一题（`reconciliation_feedback`→`candidate_generation`），后继实跑另验。

写入格式新旧并存时，先以两代样本核受影响读者（含备份还原），再切写者。

[管理职责](ROLES_SCOREBOARD.md)；Hub日常巡查由Hermes负责，独立核证按职责执行。

## 命名对照

|展示名|机器键|边界|
|---|---|---|
|Mac mini|Mini|研究|
|Hub|hub|执行中枢|
|Main|main|工程集成|
