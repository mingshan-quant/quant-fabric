# 目录迁移映射

目标是逐步归并到 `research/`、`trading/`、`ops/`、`docs/`、`tests/`，根目录保留 GOALS、AGENTS、CLAUDE、README 四份入口。此表是计划，不改变现役加载路径；每次移动先核实际消费者、部署和恢复，再在原任务记录采用及效果。历史证据原文保留。

| 现有目录 | 目标 | 顺序与边界 |
| --- | --- | --- |
| `agents/` | `ops/agents/` | 更新入口链接和调度消费者后迁移。 |
| `core/` | 按实际用途归 `research/` 或 `trading/` | 逐模块确认消费者；钱路最后移动。 |
| `deploy/` | `ops/deploy/` | 先核 Mini、Hub、备份和调度使用的实际路径。 |
| `docs/` | `docs/` | 保留，历史原件不改。 |
| `executor/` | `trading/executor/` | 钱路最后移动，变更上线前由非施工者复核。 |
| `governance/` | `ops/repository_budget/` | 现行配置已在新位置；旧配置仅保留于历史提交，由工具兼容读取。 |
| `ops/` | `ops/` | 保留。 |
| `producer/` | `research/producer/` | 核研究在途和签包消费者后逐模块移动。 |
| `runtime/` | 按实际用途归 `research/`、`trading/` 或 `ops/` | 先核运行节点和恢复路径；钱路最后移动。 |
| `schemas/` | 按消费者归 `research/`、`trading/` 或 `ops/` | 现有六个文件；先核部署、外部和历史消费者，未核完前保留。 |
| `tests/` | `tests/` | 保留，随被测模块调整引用。 |
| `third_party/` | 按实际用途归 `research/`、`trading/` 或 `ops/` | 先核镜像构建和补丁消费者。 |
| `tools/` | 按实际用途归 `research/`、`trading/` 或 `ops/` | 按工具的实际调用者逐个迁移。 |

`.github/` 是 GitHub 识别的特殊路径，保留。根目录其余文件先核引用后再移动；不得将目标目录写成已完成。
