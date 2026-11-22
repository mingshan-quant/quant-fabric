# 生产流水线

1. 假说与数据：Mac mini以行情、假说和已试集冻结小批；`candidate_generation`。
2. 实验与评价：Mini按冻结评价与成本实验，保留失败和缺数；`cost_verdict`。 历史候选的选择偏差可用[CSCV/PBO](tools/research_pbo.py)诊断。[前视与递归检查](core/producer/analysis_gate_v1.py)按对应策略的冻结结果核验。
3. 发布/Hub执行对账：Mini程序签包；Main工程固定发布；Hub验签收件、独立行情、执行风控对账；`package_signing`、`hub_intake`、`strategy_simulation`、`reconciliation_feedback`。
4. 反馈再决策：Mini先持久记录反馈与后继或NO_CHANGE决定，再准备ACK；后继实跑另证。`reconciliation_feedback`回到`candidate_generation`。

[管理职责](ROLES_SCOREBOARD.md)；Hub日常巡查由Hermes负责，独立核证按职责执行。

## 命名对照

|展示名|机器键|边界|
|---|---|---|
|Mac mini|Mini|研究|
|Hub|hub|执行中枢|
|Main|main|工程集成|
