# 目录迁移映射

唯一目标以[路线图](ROADMAP.md)第 12 条为准：明山 12-10 已批，按模块与领域分。根目录只有 6 个目录：

- `qf/`：全部代码，按模块分为 `trade` 交易执行、`strategy` 策略、`risk` 风控与仓位、`data` 数据与裁判账本、`research` 研究、`infra` 基础设施；
- `deploy/`、`tests/`、`docs/`、`tools/`、`third_party/`。

#1139 的四根方案（`charter/`、`judge/`、`trade/`、`lab/`，另议 `ops/`）作废。它建的骨架按下表并入。

每一项不只是搬：先定处置（保留、重塑、合并、归档、删除），重塑的按对标重写结构后再迁。归档指从目录树移除、留在 Git 历史并打标签，不硬删。

本表是计划，不改变现役加载路径。过审前不搬任何文件。过审后按批迁移：每批一个切片，消费者读回通过后才删旧路径；钱路最后迁；任何一批都不进入实盘恢复的关键路径。历史证据原文保留。

## 目录

| 现有 | 处置 | 理由 | 目标 | 先核什么 |
| --- | --- | --- | --- | --- |
| `executor/` | 重塑 | 现役钱路，54 个文件混放执行、风险、读源、报告，多代 `_v1`/`_v2` 并存 | `qf/trade/`；风险闸与仓位（`account_gate_v1.py`、`position_policy.py` 等）进 `qf/risk/`；被取代的旧版归档 | 钱路，最后迁；Hub 服务定义与签名制品里的路径 |
| `runtime/hub/` | 重塑 | 交易、数据、研究授权、缓存混在一处 | 按用途拆到 `qf/trade/`、`qf/data/`、`qf/infra/` | Hub 现役服务与恢复入口 |
| `runtime/api/` | 保留 | 单一职责的 API 服务 | `qf/infra/api/` | API 部署与镜像构建 |
| `producer/` | 合并 | 与 `core/producer/` 两套生产者并存 | 签包、合约、成本报价进 `qf/research/`；策略渲染（`freqai_*strategy*.py`）进 `qf/strategy/` | 研究在途任务、签包消费者 |
| `core/` | 合并 | 同上，与 `producer/` 按行为等价去重 | `qf/research/` | Mini 常驻循环的加载路径 |
| `schemas/` | 保留 | 跨进程契约，需要稳定位置 | `qf/data/schemas/` | 部署、外部与历史消费者 |
| `judge/` | 合并 | 只有基线门禁与路径清单两件，不成一个根 | `baseline_gate.py` 与 `baselines/` 进 `qf/risk/`；`path_manifest*` 进 `tools/` | CI 与 PR 模板引用 |
| `charter/` | 合并 | 只有宪法一页 | `CONSTITUTION.md` 进 `docs/`，README 删除 | 入口链接与 `tests/test_constitution_rules.py` |
| `trade/`、`lab/` | 删除 | 只有 #1139 建的骨架 README，无代码 | 有用的一两句并入 `qf/trade/`、`qf/research/` 的 README | 入口链接 |
| `agents/` | 归档 | `OPERATIONS.md` 是旧细则，规则已收进宪法 | Git 历史 | 入口链接与调度消费者 |
| `ops/` | 合并 | 只有预算配置一件 | `repository_budget/` 进 `tools/` | `tools/check_repository_budget.py` 的读取路径 |
| `tools/` | 重塑 | 61 个脚本，其中不少是一次性的现场与核证脚本 | 留在 `tools/` 的只放仍有调用者的可执行脚本；被代码 import 的模块进 `qf/`；一次性脚本归档 | 逐个查调用者与定时任务 |
| `deploy/` | 重塑 | `owner_r187/` 等一次性脚本与现役 systemd、Hermes 配置混放 | 留现役部署；一次性脚本归档 | Hub、Mini 实际加载的单元与路径 |
| `tests/` | 重塑 | 平铺上千个用例，钱路已知失败未清 | 按 `qf/` 模块分子目录，夹具随消费者；失败清单（#1156）逐条修复或删去对应已归档代码 | CI 必过检查的路径 |
| `docs/` | 重塑 | 现行说明与历史原件混放 | 只留现行说明（宪法、路线图、设计页）；`history/` 等原件归档并留索引 | 入口链接 |
| `third_party/` | 保留 | Freqtrade 依赖与补丁，位置由镜像构建决定 | 原处 | 镜像构建 |
| `.github/` | 保留 | GitHub 识别的路径 | 原处，另加 `CODEOWNERS` | |

## 根目录文件

| 现有 | 处置 | 理由 | 目标 | 先核什么 |
| --- | --- | --- | --- | --- |
| `README.md` | 重塑 | 入口页，迁完按新布局重写 | 原处 | |
| `AGENTS.md`、`CLAUDE.md` | 保留 | Codex 与 Claude Code 只从仓库根读取 | 原处 | |
| `.gitignore`、`.env.example` | 保留 | 构建与配置约定 | 原处 | |
| `GOALS.md` | 合并 | 目标与授权，属明山的文档 | `docs/` | `/goal`、外部任务与恢复脚本读回新路径后再迁 |
| `PIPELINE.md` | 重塑 | 长期接口说明，内容半过时 | 现行部分进 `docs/`，其余归档 | 与 `executor/read_projection_v1.py` 的投影入口一起切换 |
| `SOP.md`、`ROLES_SCOREBOARD.md` | 归档 | 规则已收进宪法 | Git 历史 | 入口链接与 Hermes 技能引用 |

迁完后，`ops/repository_budget/git-file-policy.json`（届时在 `tools/`）的 `allowed_roots` 收成上面 6 个加 `.github`。
