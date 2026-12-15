# 工程导航

入口与唯一规则：[AGENTS](../AGENTS.md)（规则只在[宪法](../AGENTS.md#宪法)）。[SOP](../SOP.md)、[职责](../ROLES_SCOREBOARD.md)、[PIPELINE](../PIPELINE.md)只剩待迁出的操作步骤，与 AGENTS 冲突时以 AGENTS 为准。

共享算法：[producer](../core/producer)、[runner](../qf/research/runner)；平台入口：[producer](../producer)、[executor](../qf/execution)。Mini执行见[Node入口](../qf/runtime/mini/node_runtime_v1.py)及[运行上下文](../qf/research/runtime_context_v1.py)；实际加载与业务读节点原账、观测时刻及原回执。

采用/恢复依S11/S28、[历史](HISTORY.md)、[重建](REBUILD.md)及原回执；软件退役与物理状态分报。

## Hub动作与本人边界

授权及本人事项只依[〇章授权](../AGENTS.md#授权只有明山能改)（原文与出处仍在[GOALS](../GOALS.md#授权)）。按具体动作、当前状态和实际平台边界判断，不能按“Root”“Parent”或脚本名字一概归类；以下案例只定位原件，不扩缩权限。

|动作|执行与依据|
|---|---|
|源码修复、隔离测试、冷装配、只读核证、既有授权内的普通维护|Main沿现有合法工具完成；维护前核有效进程、未知回执及影响，保在途与原账。不能把尚未完成的工程转成Owner行动卡。|
|会触及真实平台本人限制的最后金融启用或接续|Main先完成同环境准备与可验证范围；确需本人且对象就绪才给一张当前卡，说明具体依据、已跑范围及失败是否再按。不能借代理、调度或改名代做；已成功动作不重派。|
|目标或授权变更、AI技术争议|目标与授权由明山设定；AI技术争议由AI按[宪法第 20 条](../AGENTS.md#宪法)处理，不交明山。|
|r422：当次Main工程维护，随后原生命周期自动接替|[当次回证](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-6925099706)记载只维护已ON Parent组件，未新装钥或执行on/off/resume；其后新run实际加载并成交。这是当次执行事实，不能单凭“Main做过”推定未来任何金融动作均获平台许可。|
|r434：当次Owner完成LIVE接续|[已完成原卡](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-6938848478)保留当时“重新进入LIVE serve可能拉起真钱进程”的边界说明及预检；Owner执行后原Child保持。该卡已完成，不再派发；当时说明不能泛化成所有Parent维护都须本人，也不独立证明其它动作的平台边界。|

有新动作时只核受影响的实际分支与平台依据；历史执行者、Owner-only注释及旧行动卡均不能单独代替本次判定。无就绪本人事项就不发卡。
