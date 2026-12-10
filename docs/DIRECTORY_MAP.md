# 目录迁移映射

唯一目标以[路线图](ROADMAP.md)第 12 条为准：明山 12-10 已批，按模块与领域分。根目录只有 6 个目录：

- `qf/`：全部代码，分 7 个子包：`execution` 实盘执行、`strategy` 策略、`risk` 风控与仓位、`ledger` 账本（成交、资金流水、裁判记录）、`data` 数据与跨进程契约（`qf/data/contracts/` 放共享的签名协议、引擎身份与 schema）、`research` 研究、`runtime` 常驻服务、部署粘合与签包控制；
- `deploy/`、`tests/`、`docs/`、`tools/`、`third_party/`。

#1139 的四根方案（`charter/`、`judge/`、`trade/`、`lab/`，另议 `ops/`）作废。它建的骨架按下表并入。

每一项不只是搬：先定处置（保留、重塑、合并、归档、删除），重塑的按对标重写结构后再迁。归档指从目录树移除、留在 Git 历史并打标签，不硬删。

本表是计划，不改变现役加载路径。过审前不搬任何文件。过审后按下面“怎么迁”一片一片做；钱路最后迁；任何一片都不进入实盘恢复的关键路径。历史证据原文保留。

## 目录

| 现有 | 处置 | 理由 | 目标 | 先核什么 |
| --- | --- | --- | --- | --- |
| `executor/` | 重塑 | 现役钱路，54 个文件混放执行、风险、读源、报告，多代 `_v1`/`_v2` 并存 | `qf/execution/`；风险闸与仓位（`account_gate_v1.py`、`position_policy.py` 等）进 `qf/risk/`；账本读写进 `qf/ledger/`；研究与 paper 共用的纯身份、执行引擎描述进 `qf/data/contracts/`；被取代的旧版归档 | 钱路，最后迁；Hub 服务定义与签名制品里的路径 |
| `runtime/hub/` | 重塑 | 交易、数据、研究授权、缓存混在一处 | 按用途拆到 `qf/execution/`、`qf/data/`、`qf/runtime/` | Hub 现役服务与恢复入口 |
| `runtime/api/` | 保留 | 单一职责的 API 服务 | `qf/runtime/api/` | API 部署与镜像构建 |
| `producer/` | 合并 | 与 `core/producer/` 两套生产者并存；同名只有 `contract_v1.py`，先比对差异与调用者 | 签名线协议与 `contract_v1.py` 进 `qf/data/contracts/`；签包控制进 `qf/runtime/`；研究编排与成本报价进 `qf/research/`；策略渲染（`freqai_*strategy*.py`）进 `qf/strategy/` | 研究在途任务、签包消费者 |
| `core/` | 合并 | 同上，与 `producer/` 按行为等价去重 | `qf/research/` | Mini 常驻循环的加载路径；`core/runner/research_item.py` 被 `producer/node_runtime_v1.py`、`runtime_context_v1.py` 按路径加载 |
| `schemas/` | 保留 | 跨进程契约，需要稳定位置 | `qf/data/contracts/` | 部署、外部与历史消费者 |
| `judge/` | 合并 | 只有基线门禁与路径清单两件，不成一个根 | `baseline_gate.py`、`baselines/` 与 `path_manifest*` 进 `tools/repository_checks/`（它们是仓库检查，不是账户风控） | 分两片：搬文件那片的工作流仍从 base 的旧路径取门禁；该片进 main 后，再单独改 `baseline-gate.yml`、`path-cleanup.yml` 取新路径。两片里选中的门禁字节都来自已受保护的提交，取不到基准源就失败，不回退到候选 PR 的副本 |
| `charter/` | 合并 | 只有宪法一页 | `CONSTITUTION.md` 进 `docs/`，README 删除 | 入口链接与 `tests/test_constitution_rules.py` |
| `trade/`、`lab/` | 删除 | 只有 #1139 建的骨架 README，无代码 | 有用的一两句并入 `qf/execution/`、`qf/research/` 的 README | 入口链接 |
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
| `AGENTS.md`、`CLAUDE.md` | 保留 | 两个 CLI 从仓库根起发现入口说明，根上的入口最稳；Claude Code 是否连带读 AGENTS 视版本与设置而定，`CLAUDE.md` 可显式写 `@AGENTS.md` | 原处 | 改动后在 Mini 实际使用的 CLI 版本上读回加载结果 |
| `.gitignore`、`.env.example` | 保留 | 构建与配置约定 | 原处 | |
| `GOALS.md` | 合并 | 目标与授权，属明山的文档 | `docs/` | `/goal`、外部任务与恢复脚本读回新路径后再迁 |
| `PIPELINE.md` | 重塑 | 长期接口说明，内容半过时 | 现行部分进 `docs/`，其余归档 | 先分开三件：仓内路径、公共制品名、现场发布映射。`executor/read_projection_v1.py:40–57` 只是允许的制品名，路径由调用方的 `artifact_files` 给；`api_v1.py:179–239` 现行注册不含它，不算硬依赖 |
| `SOP.md`、`ROLES_SCOREBOARD.md` | 归档 | 规则已收进宪法 | Git 历史 | 入口链接与 Hermes 技能引用；`SOP.md` 第 24 行的租约、锁与未知回执细则先找到现行代码或文档承载，再归档 |

## 怎么迁

每条写明防哪种损失。

1. **切片 0 只建骨架**：`qf/` 与 7 个子包的 `__init__.py`、根上的 `pyproject.toml`（仓库成为可安装包）、`git-file-policy.json` 的 `allowed_roots` 加 `qf`、`.github/CODEOWNERS`。不搬任何现有文件。防：第一个搬迁 PR 被预算检查拦下。CODEOWNERS 现在所有席位共用一个账号，只能先写负责席的注释，等席位有独立账号才生效。
2. **模块边界由 CI 检查**：import-linter 按下表的允许依赖检查，表外一律禁止。

   | 子包 | 可以 import |
   | --- | --- |
   | `data`（含 `contracts`） | 无（最底层） |
   | `ledger` | `data` |
   | `risk` | `data`、`ledger` |
   | `strategy` | `data` |
   | `execution` | `data`、`ledger`、`risk`、`strategy` |
   | `research` | `data`、`ledger`、`strategy` |
   | `runtime` | 全部 |

   要点是 `execution` 与 `research` 互不 import：钱路不加载研究编排，研究也不碰实盘能力。现有的交叉依赖先拆再迁：`producer/nr_paper_runtime.py:15–16`、`core/producer/refresh_hub_status.py:691–700` 读的执行器纯身份与引擎实现，`executor/intake_v1.py:20–25` 读的签名协议，都先移进 `qf/data/contracts/`，paper 与实盘共用一份。另加一个启动检查：生产入口的加载闭包里不出现 `qf.research`。防：研究代码被钱路间接加载；实盘能力从研究路径被调用。
3. **去掉拼路径**：每片迁入 `qf/` 时，把本片的 `sys.path.insert` 改成包内 import（main 现有 159 个 `.py` 这样拼路径）。防：搬一个目录后静默加载到错的文件。
4. **验收看部署件，不看仓库**：节点不从仓库运行（Hub 跑 `/opt/quant-fabric/06_services/` 部署副本，Mini 以 `-I -B` 跑发布目录的 `resident_host.py`）。`resident_host.py verify` 只核主机与配置，不加载 Mini 代码（发布件缺源码它也通过），不能单独作验收。每片部署前用新布局构建发布目录，从一个陌生工作目录用节点实际的解释器加 `-I -B` 加载本片安装后的闭包，并调用受影响的真实读者；缺任何一个实际运行的源文件时这一步必须失败。再加 Hub 启动自检，读回全过才算完成。不用整套现场部署代替这一步。防：仓库里看着对，下一次部署节点起不来。
5. **先装包，再谈转发**：`-I` 模式忽略 PYTHONPATH，旧路径的转发件只有在 `qf` 已装进节点 venv 后才能 import 到它。转发件只给仍从仓库按路径直接调用的工具脚本，形式为 `runpy.run_module(..., run_name="__main__")`，被导入时用 `sys.modules[__name__] = importlib.import_module(...)`，不用 `from x import *`。Freqtrade 策略目录里不放转发件。防：模块状态出现两份；同名策略类被加载两次。
6. **先分清只改源路径还是也改安装路径**：每片写明是哪种。安装映射不等于源路径（`producer/node_runtime_v1.py:93–97` 把 `core/producer/contract_v1.py` 装成 `producer/contract_v1.py`，把 `producer/contract_v1.py` 装成 `producer/signed_wire_contract_v1.py`），备份与恢复另有成员路径限制（`macos_backup_v1.py:359–388`，改到 `qf/research/` 下即便重算清单也拒为 `SOURCE_SCOPE`）。源路径迁移时保持旧的安装落点；要改安装路径，先让备份与恢复的读者同时认新旧两种，再切写者，并用原任务、清单、恢复读者和上一版制品做回退验证。旧任务身份与旧签名证据不改写。防：迁完后备份恢复不了，或旧制品被判为无效。
7. **按文件内容自校验的件整组搬并重签**：例如 `executor/freqtrade_bootstrap.py:165`、`account_native_root.py:186–190`、`freqtrade_supervisor.py:581`、`freqtrade_consumer.py:1102`、`freqtrade_native_supervisor.py:2019`、`producer/freqai_research.py:1308`、`freqai_fit_observation.py:80`、`freqai_frozen_strategy.py:230`、`backtest_observation.py:159`。钱路与研究切片先列出本片全部此类文件，整组一起搬，走正常签包链重签，另一家族事前 GO（宪法“改动怎么进”）。防：摘要变了或同目录文件找不到，执行器拒绝启动。
8. **搬迁 PR 只改名**：`git diff -M` 应只显示 R100 改名，加 import 行和校验摘要的更新；行为改动另开 PR。防：逻辑改动藏在上千行改名里没人看见。
9. **不碰在途 PR 的文件**：迁移时避开开着的 PR 改到的文件，等它们合入或关闭。防：两边同时改同一文件互相覆盖。

本表合入前不迁 `executor/`、`runtime/`、`core/`、`producer/`、`deploy/` 的任何切片；切片 0 可以先做。

迁完后，`ops/repository_budget/git-file-policy.json`（届时在 `tools/`）的 `allowed_roots` 收成上面 6 个加 `.github`。
