# 目录迁移映射

目标是按写权限与故障责任归并到四个业务根：`charter/`（宪法）、`judge/`（裁判）、`trade/`（执行）、`lab/`（研究）。[#1137](https://github.com/quant-fabric-labs/quant-fabric/issues/1137) 第 14 项本轮裁定：**不设第五根**，四根即可。唯一待证的独立 `ops/` 候选是仓库预算门禁（`ops/repository_budget/`），待证其合入审批者后再定归属。此表是计划，不改变现役加载路径；每次移动先核实际消费者、部署和恢复，再在原任务记录采用及效果。历史证据原文保留。

| 现有目录 | 目标 | 顺序与边界 |
| --- | --- | --- |
| `GOALS.md` | `charter/GOALS.md` | 暂留根目录；`/goal`、外部任务和恢复脚本读回新路径后再迁。 |
| `agents/` | 按职责归 `charter/` 或各业务根 | 更新入口链接和调度消费者后迁移。 |
| `core/` | 按实际用途归 `lab/` 或 `trade/` | 逐模块确认消费者；钱路最后移动。 |
| `deploy/` | `trade/deploy/`（备份恢复随被恢复方归 `trade` 或 `judge`；研究调度归 `lab`） | 先核 Mini、Hub、备份和调度使用的实际路径。 |
| `docs/` | 现役说明随消费者进各根，历史原件归档 | 历史原件不改。 |
| `executor/` | `trade/executor/` | 钱路最后移动；非施工家族签 GO 才能合入（见 [trade/README.md](../trade/README.md)）。 |
| `ops/` | 本轮不设第五根；`ops/repository_budget/` 暂留原位 | 待证合入审批者后定归属。 |
| `producer/` | `lab/producer/` | 核研究在途和签包消费者后逐模块移动；与 `core/producer` 按职责与行为等价决定是否合并。 |
| `runtime/` | 按实际用途归 `lab/`、`trade/` 或 `judge/` | 先核运行节点和恢复路径；钱路最后移动。 |
| `schemas/` | 按生产者与消费者归 `trade/`、`judge/` 或 `lab/` | 先核部署、外部和历史消费者，逐个核兼容。 |
| `tests/` | 随被测模块进各根 | 夹具随消费者；历史证据按可恢复索引归档。 |
| `third_party/` | `trade/`（Freqtrade 依赖与补丁） | 先核镜像构建和补丁消费者。 |
| `tools/` | 按实际调用者归 `lab/`、`judge/` 或 `trade/` | 逐个迁移。 |
| `PIPELINE.md` | `lab/` | 与 `executor/read_projection_v1.py` 的投影入口，以及 `tools/validate_current_entry.py` 的 CURRENT_DOCS、`SOP.md`、`ROLES_SCOREBOARD.md` 中的路径引用一起切换。 |

`.github/` 是 GitHub 识别的特殊路径，保留。根目录其余文件先核引用后再移动；不得将目标目录写成已完成。各根写权见各自 README 第 5 行（[charter](../charter/README.md)、[judge](../judge/README.md)、[trade](../trade/README.md)、[lab](../lab/README.md)）。
