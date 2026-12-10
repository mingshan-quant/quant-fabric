# 目录迁移映射

目标是按写权限与故障责任归并到四个业务根：`charter/`（宪法）、`judge/`（裁判）、`trade/`（执行）、`lab/`（研究）。是否另设 `ops/` 为第五根，在 [#1137](https://github.com/quant-fabric-labs/quant-fabric/issues/1137) 第 14 项按实际依赖清单裁定。此表是计划，不改变现役加载路径；每次移动先核实际消费者、部署和恢复，再在原任务记录采用及效果。历史证据原文保留。

| 现有目录 | 目标 | 顺序与边界 |
| --- | --- | --- |
| `GOALS.md` | `charter/GOALS.md` | 已迁入；根 `GOALS.md` 暂留为指向它的符号链接，等 `/goal`、外部任务和恢复脚本读回新路径后再收。 |
| `agents/` | 按职责归 `charter/` 或各业务根 | 更新入口链接和调度消费者后迁移。 |
| `core/` | 按实际用途归 `lab/` 或 `trade/` | 逐模块确认消费者；钱路最后移动。 |
| `deploy/` | `trade/deploy/`（备份、调度等待第五根裁定） | 先核 Mini、Hub、备份和调度使用的实际路径。 |
| `docs/` | 现役说明随消费者进各根，历史原件归档 | 历史原件不改。 |
| `executor/` | `trade/executor/` | 钱路最后移动，变更上线前由非施工者复核。 |
| `ops/` | 待第 14 项裁定：并入各根或成为第五根 | 预算配置先留原位。 |
| `producer/` | `lab/producer/` | 核研究在途和签包消费者后逐模块移动；与 `core/producer` 按职责与行为等价决定是否合并。 |
| `runtime/` | 按实际用途归 `lab/`、`trade/` 或 `judge/` | 先核运行节点和恢复路径；钱路最后移动。 |
| `schemas/` | 按生产者与消费者归 `trade/`、`judge/` 或 `lab/` | 先核部署、外部和历史消费者，逐个核兼容。 |
| `tests/` | 随被测模块进各根 | 夹具随消费者；历史证据按可恢复索引归档。 |
| `third_party/` | `trade/`（Freqtrade 依赖与补丁） | 先核镜像构建和补丁消费者。 |
| `tools/` | 按实际调用者归 `lab/`、`judge/` 或 `trade/` | 逐个迁移。 |
| `PIPELINE.md` | `lab/` | 与 `executor/read_projection_v1.py` 的投影入口一起切换。 |

`.github/` 是 GitHub 识别的特殊路径，保留。根目录其余文件先核引用后再移动；不得将目标目录写成已完成。
