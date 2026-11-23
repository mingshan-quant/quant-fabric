# 生产流水线

1. 假说与数据：Mac mini以行情、假说和已试集冻结小批；`candidate_generation`。
2. 实验与评价：Mini按冻结评价与成本实验，保留失败和缺数；`cost_verdict`。 历史候选的选择偏差可用[CSCV/PBO](tools/research_pbo.py)诊断。[前视与递归检查](core/producer/analysis_gate_v1.py)按对应策略的冻结结果核验。
3. 发布/Hub执行对账：Mini程序签包；Main工程固定发布；Hub验签收件、独立行情、执行风控对账；`package_signing`、`hub_intake`、`strategy_simulation`、`reconciliation_feedback`。
4. 反馈再决策：Mini先持久记录反馈与后继或NO_CHANGE决定，再准备ACK；后继实跑另证。`reconciliation_feedback`回到`candidate_generation`。

[管理职责](ROLES_SCOREBOARD.md)；Hub日常巡查由Hermes负责，独立核证按职责执行。

## 跨环接续

沿已有包摘要、交易或反馈 ID，从上一段产物追到下一段的实际读取与决定。遇阻在[原队列](https://github.com/aba415319ming/quant-fabric/issues/233)对应项连起最后已证原件、首个未完成的读者和下一次可验证的业务事件。若各段有不同等待原因，分别核其入口，继续领取无依赖的就绪项。

写入格式变更、旧新数据将共存时，先用两类样本验证受影响的读者。例如 Hub 增加日志表，Mini 备份应能选取并还原新格式空库及旧库。Main 据依赖顺序切现场，后效依 [AGENTS](AGENTS.md)⑨在自然样本复核。读者仍拒收或结果恶化，回原项修正或撤回，复测同一断点。

## 命名对照

|展示名|机器键|边界|
|---|---|---|
|Mac mini|Mini|研究|
|Hub|hub|执行中枢|
|Main|main|工程集成|
