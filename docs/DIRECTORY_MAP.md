# 目录迁移映射

唯一目标以[路线图](ROADMAP.md)第 12 条为准：明山 12-10 已批，按模块与领域分。根目录只有 6 个目录：

- `qf/`：全部代码，按模块分为 `trade` 交易执行、`strategy` 策略、`risk` 风控与仓位、`data` 数据与裁判账本、`research` 研究、`infra` 基础设施；
- `deploy/`、`tests/`、`docs/`、`tools/`、`third_party/`。

#1139 的四根方案（`charter/`、`judge/`、`trade/`、`lab/`，另议 `ops/`）作废。它建的骨架按下表并入。

本表是计划，不改变现役加载路径。过审前不搬任何文件。过审后按批迁移：每批一个切片，消费者读回通过后才删旧路径；钱路最后迁；任何一批都不进入实盘恢复的关键路径。历史证据原文保留。

## 目录

| 现有 | 目标 | 先核什么 |
| --- | --- | --- |
| `executor/` | `qf/trade/`。风险闸与仓位（`account_gate_v1.py`、`position_policy.py` 等）进 `qf/risk/` | 钱路，最后迁；Hub 服务定义与签名制品里的路径 |
| `runtime/hub/` | 按用途分到 `qf/trade/`、`qf/data/`、`qf/infra/`，逐文件定 | Hub 现役服务与恢复入口 |
| `runtime/api/` | `qf/infra/api/` | API 部署与镜像构建 |
| `producer/` | 签包、合约与成本报价进 `qf/research/`；策略渲染（`freqai_*strategy*.py`）进 `qf/strategy/` | 研究在途任务、签包消费者 |
| `core/` | `qf/research/`（`core/producer` 与 `producer/` 按行为等价决定是否合并） | Mini 常驻循环的加载路径 |
| `schemas/` | `qf/data/schemas/` | 部署、外部与历史消费者 |
| `judge/` | `baseline_gate.py` 与 `baselines/` 进 `qf/risk/`；`path_manifest*` 进 `tools/` | CI 与 PR 模板引用 |
| `charter/` | `CONSTITUTION.md` 进 `docs/`；README 删除 | 入口链接与 `tests/test_constitution_rules.py` |
| `trade/`、`lab/` | 只有 README：内容并入 `qf/trade/`、`qf/research/` 的 README 后删除 | 入口链接 |
| `agents/` | `OPERATIONS.md` 进 `docs/` | 入口链接与调度消费者 |
| `ops/` | `repository_budget/` 进 `tools/` | `tools/check_repository_budget.py` 的读取路径 |
| `tools/` | 留；只放可执行脚本，被代码 import 的模块迁入 `qf/` | 逐个查调用者 |
| `deploy/`、`tests/`、`docs/`、`third_party/` | 留 | `tests/` 按 `qf/` 模块分子目录，夹具随消费者 |
| `.github/` | 留（GitHub 识别的路径），另加 `CODEOWNERS` | |

## 根目录文件

| 现有 | 目标 | 先核什么 |
| --- | --- | --- |
| `README.md`、`.gitignore`、`.env.example` | 留 | |
| `AGENTS.md`、`CLAUDE.md` | 留：Codex 与 Claude Code 只从仓库根读取 | |
| `GOALS.md` | `docs/` | `/goal`、外部任务与恢复脚本读回新路径后再迁 |
| `PIPELINE.md` | `docs/` | 与 `executor/read_projection_v1.py` 的投影入口一起切换 |
| `SOP.md`、`ROLES_SCOREBOARD.md` | `docs/`，或在内容收进宪法后归档 | 入口链接 |

迁完后，`ops/repository_budget/git-file-policy.json` 的 `allowed_roots` 收成上面 6 个加 `.github`。
