# 目录迁移映射

按[路线图](ROADMAP.md)第 6 项分批实行。目标为 6 个项目根，GitHub 工作流目录 `.github/` 另计。

- `qf/`：应用模块，分 7 个子包：`execution` 实盘执行、`strategy` 策略、`risk` 风控与仓位、`ledger` 账本（成交、资金流水、裁判记录）、`data` 数据与跨进程契约（`qf/data/contracts/` 放共享的签名协议、引擎身份与 schema）、`research` 研究、`runtime` 常驻服务、部署粘合与签包控制；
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
| `producer/` | 合并 | 先比对同名 `contract_v1.py` 和 `engineering_inventory_v1.py` 的行为与调用者 | 签名线协议与 `contract_v1.py` 进 `qf/data/contracts/`；签包控制进 `qf/runtime/`；研究编排与成本报价进 `qf/research/`；策略渲染（`freqai_*strategy*.py`）进 `qf/strategy/` | 研究在途任务、签包消费者与 `producer/node_installation_v1.json` 逐路径白名单；迁 `producer/` 或 `core/` 的切片都要重验 |
| `core/` | 合并 | 同上，与 `producer/` 按行为等价去重 | `qf/research/` | Mini 常驻循环的加载路径；`core/runner/research_item.py` 被 `producer/node_runtime_v1.py`、`runtime_context_v1.py` 按路径加载 |
| `schemas/` | 分流 | 契约和历史去重种子有不同读者 | schema 进 `qf/data/contracts/`；`canonical_delivery_seed_20260723.json` 原字节进 `deploy/hub/migrations/` | 部署从新源路径提供同一字节，保留 `09_configs/schemas/` 的安装落点，再用 `runtime/hub/canonical_delivery_registry.py` 核历史登记与去重结果 |
| `judge/` | 合并 | 只有基线门禁与路径清单两件，不成一个根 | `baseline_gate.py`、`baselines/` 与 `path_manifest*` 进 `tools/repository_checks/`（它们是仓库检查，不是账户风控） | 分两片：搬文件那片的工作流仍从 base 的旧路径取门禁；该片进 main 后，再单独改 `baseline-gate.yml`、`path-cleanup.yml` 取新路径。两片里选中的门禁字节都来自已受保护的提交，取不到基准源就失败，不回退到候选 PR 的副本 |
| `charter/` | 合并 | 只有宪法一页 | `CONSTITUTION.md` 进 `docs/`，README 删除 | 入口链接与 `tests/test_constitution_rules.py` |
| `trade/`、`lab/` | 删除 | 只有 #1139 建的骨架 README，无代码 | 有用的一两句并入 `qf/execution/`、`qf/research/` 的 README | 入口链接 |
| `agents/` | 重塑 | `OPERATIONS.md` 仍承载助理游标、修订、任务接手及 UNKNOWN 投递规则 | 现行运行细节进 `docs/` 的对应入口，已由现行消费者承接的旧页入 Git 历史 | `producer/macos_backup_v1.py`、`tools/macos_claude_launch.py` 实际读写回执及原游标；缺证和接手分别验 |
| `ops/` | 合并 | 只有预算配置一件 | `repository_budget/` 进 `tools/` | `tools/check_repository_budget.py` 的读取路径 |
| `tools/` | 重塑 | 61 个脚本，其中不少是一次性的现场与核证脚本 | 留在 `tools/` 的只放仍有调用者的可执行脚本；被代码 import 的模块进 `qf/`；一次性脚本归档 | 逐个查调用者与定时任务 |
| `deploy/` | 重塑 | `owner_r187/` 等一次性脚本与现役 systemd、Hermes 配置混放 | 留现役部署；一次性脚本归档 | Hub、Mini 实际加载的单元与路径 |
| `tests/` | 重塑 | 平铺上千个用例，保留历史失败分母 | 按 `qf/` 模块分子目录，夹具随消费者；失败沿原编号修复，归档前保全旧版复跑 | `judge/baseline_gate.py` 与既有 claim 路径、`tools/cloud/validate-dev.sh`、测试仓根定位和 #1156 的实际选取。验证同名模块、收集错误和未执行数，保留 `tests/source_fixtures/` 的原代身份 |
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
| `SOP.md`、`ROLES_SCOREBOARD.md` | 分流归档 | 宪法承接规则；值守细节和角色发布仍有消费者 | 值守细节、角色操作入现行入口，其余进 Git 历史 | 租约、锁、未知回执和 Hermes 的职责发布逐项换读；核 `deploy/hermes/SOUL.md` 与 `cron-hub-operations` 已装技能的角色投影，再归档旧页 |

## 怎么迁

每条写明防哪种损失。

1. **首片迁有实际读者的预算配置**。`ops/repository_budget/` 到 `tools/repository_budget/`，配置字节不变，`tools/check_repository_budget.py` 在两代固定树上都要能读取。`qf/` 包跟随首个实际迁入的模块及其安装方式。身份分开并取到 GitHub 实际路由前，`CODEOWNERS` 只作职责说明。防止空目录提前加入预算，也保住旧树的检查入口。旧路径兼容到期即删：检查器按 `tools/`、`ops/`、`governance/` 的顺序找配置；两个旧路径各按自己的读者退役：开着的 PR 头里都不再有 `ops/repository_budget/`（`gh api` 列出 open PR 后逐个查树）时删 `ops/`；`governance/` 还被 `tests/test_repository_budget.py` 用来复查迁移前的固定旧树，等这类历史复查读者退役，或改由可复跑的固定旧版检查器接手后再删。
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
7. **按文件内容自校验的件整组搬并重签**。钱路另核 `executor/live_ctl.py` 对发布清单键及发布根的绑定、`runtime/hub/qf_live.sh` 的路径、执行器已加载清单。改安装层级或清单键属钱路行为变更，单独用现役发布副本的闭包验证和另一家族事前 GO。防止摘要或发布根不符导致执行器拒绝启动。
8. **搬迁 PR 只改名**：`git diff -M` 应只显示 R100 改名，加 import 行和校验摘要的更新；行为改动另开 PR。防：逻辑改动藏在上千行改名里没人看见。
9. **不碰在途 PR 的文件**：迁移时避开开着的 PR 改到的文件，等它们合入或关闭。防：两边同时改同一文件互相覆盖。

本表合入后逐片迁移，先处理有消费者的非钱路文件。所有现役活动和恢复件保留，钱路迁址排最后。

迁完后，`tools/repository_budget/git-file-policy.json` 的 `allowed_roots` 收成上面 6 个加 `.github`。
