# 目录迁移映射

按[路线图](ROADMAP.md)第 6 项及 #1220 分阶段实行。按 #1220 已复审方案收敛为 5 个内容根（`qf/ deploy/ tests/ docs/ tools/`），GitHub 工作流目录 `.github/` 另计；批量源路径改名与消费者行为调整分开验收。

- `qf/`：应用模块，分 7 个子包：`execution` 实盘执行、`strategy` 策略、`risk` 风控与仓位、`ledger` 账本（成交、资金流水、裁判记录）、`data` 数据与跨进程契约（`qf/data/contracts/` 放共享的签名协议、引擎身份与 schema）、`research` 研究、`runtime` 常驻服务、部署粘合与签包控制；
- `deploy/`、`tests/`、`docs/`、`tools/`；Freqtrade 补丁、依赖版本与许可证整组迁入 `deploy/freqtrade/`，同步构建、说明及恢复读者。是否归档另按真实消费者判断，不因取消独立根而删除。

#1139 的四根方案（`charter/`、`judge/`、`trade/`、`lab/`，另议 `ops/`）作废。它建的骨架按下表并入。

每项先定处置（保留、重塑、合并、归档、删除）及真实消费者。阶段 A 可先做已证等价的源路径搬迁，结构与行为重写留在阶段 B 的独立提交，不要求先完成全部重塑才搬。归档指从目录树移除、留在 Git 历史并打标签，不硬删。

本表不改变现役加载路径。阶段 A 的接口和证明方案经独审后可批量施工；下表“重塑”“钱路最后迁”指阶段 B 的结构、安装和运行行为，不拦 A 已证明等价的源路径搬迁。B 的钱路差额按宪法 18 事前审。两阶段均保研究与实盘连续，历史证据原文保留。

## 阶段 A：批量搬源，节点不换版

#1220 是阶段 A 的原项。云端 Claude 原作者负责映射和脚本，迁移切片席提交已审定名及新增差额，Main 只串行整合同写域；不新建迁移总队列，也不让一个未回帖暂停其他就绪工作。

1. **冻结对象与定名**：固定真实 base/head、映射版本与输入树。映射显式列出源路径、目标路径、mode/type/blob 和原安装落点；复用 #1175、#1185–#1187 及已合切片的已审定名，按真实树处理已迁路径。映射审对新设或调整的目标根名、目录名逐词判断是否准确表达所含职责，保原已审名字的结论与来源，不重复逐文件审。未登记、重复目标、安装别名冲突即报错，不猜映射。防：名称误导消费者、覆盖文件或把同名模块装错。
2. **A0 读源合同**：物化旧布局只供文件、import 与仓内运行；Git 对象读取必须按真实提交 S 和映射解析实际源路径。`source_commit` 始终是 S，视图或临时提交身份另记，不冒原始源码身份。预算及根目录约束核真实树，不能用旧布局视图代替。先覆盖 CI 从已受保护 base 取裁判、预算、baseline、path_manifest 的 Git 读者，以及实际 `/goal` 与工作副本入口。防：文件在磁盘上存在而 `git show S:旧路径` 仍失败，或裁判核错树。
3. **A0 先贯通发布与恢复**：阶段 A 不替换现役节点发布，沿已固定提交和已验恢复件继续工作。纯改名合入前，A0 须贯通 Hub live release 构建器及 Mini `installation_plan`、`local_installation_plan`、`_verify_local_source` 链，从真实迁后提交 S 的旧布局视图出包，保持原安装成员名；Git 读源遵守第 2 条，`source_commit = S`。在隔离环境固定父提交 P 与临时纯改名提交 S，用同一构建器、输入生成两份包，逐项证明业务 payload 的成员名、mode、sha256 等价，并验各自源身份、安装清单及恢复读取。`source_commit`、映射版本等来源身份元数据的预期差额事前列明，分别对回真实 P/S；不要求新产 `SOURCE_MANIFEST` 与父包全字节相等，也不改身份凑等价。临时包不部署；现役原清单的字节不变证明仍按第 5 条。A 从首个迁后提交即可正常业务发布，不等下次安装器适配或整个 B 完成。防：紧急业务发布被迁移阻住，或新包缺件、身份失真、不能恢复。
4. **改名与改行为分提交**：宪法权威正文并入 `AGENTS.md`、入口链接和相关读者的调整属于内容提交，不纳入纯改名计数；原 CSV 中的该行及任何新增支撑件搬迁都随实际输入重新冻结映射和证明。A0 双布局及发布闭包先可验；脚本生成一个仅 R100 的纯改名提交，其 mode/type/blob 对紧邻父提交不变。入口、文档、策略清单和工作流的必要内容改动在独立提交中列明，最终可合入单元须全部入口可用。机械审只审含第 1 条语义定名的映射、生成器及证明，不逐文件重审；必要裁判与共享依赖差额按宪法 18。防：逻辑改动藏在大批改名中，或名称只过字节等价而未表达职责。
5. **三件证明分别绑定比较对象**：纯改名提交的逆向视图与紧邻父树逐 mode/type/blob 双向相等；完整候选在同解释器、输入及裁判下的测试结果集与冻结对照一致，保失败、未执行与缺件分母；Main 对同一现役 Hub/Mini 发布清单逐 sha256 读回不变。内容改动单列，不把纯改名证明扩称最终整树零差异。防：模式变化、漏测或现场换版被字节总数掩盖。
6. **在途与终态**：有效切片和未冲突施工继续；其已审内容可先按现行机制合入，映射随冻结树更新，或在阶段 A 完整纳入后再结原项。相同写域由 Main 整合，其余并行；不以“还有 open PR”要求全仓停等。源目录最终收敛为上述五根加 `.github/` 及已准根文件；阶段 A 可先完成已证等价的就绪映射，未决路径保原身份续接，不把部分搬迁报成最终收敛；阶段 B 按真实消费者推进 import、边界和安装行为，采用后再退旧入口，保历史与最后可运行恢复件。防：双路线重复施工、假清库存或搬迁中断业务。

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
| `charter/` | 合并 | 权威三十条应进入实际自动加载入口 | 宪法正文并入根 `AGENTS.md`，历史保留；README 在其读者迁出后归档 | 显式读取、校验器、测试与已装技能；两家真实 CLI 的有效加载来源 |
| `trade/`、`lab/` | 删除 | 只有 #1139 建的骨架 README，无代码 | 有用的一两句并入 `qf/execution/`、`qf/research/` 的 README | 入口链接 |
| `agents/` | 重塑 | `OPERATIONS.md` 仍承载助理游标、修订、任务接手及 UNKNOWN 投递规则 | 现行运行细节进 `docs/` 的对应入口，已由现行消费者承接的旧页入 Git 历史 | `producer/macos_backup_v1.py`、`tools/macos_claude_launch.py` 实际读写回执及原游标；缺证和接手分别验 |
| `ops/` | 合并 | 只有预算配置一件 | `repository_budget/` 进 `tools/` | `tools/check_repository_budget.py` 的读取路径 |
| `tools/` | 重塑 | 61 个脚本，其中不少是一次性的现场与核证脚本 | 留在 `tools/` 的只放仍有调用者的可执行脚本；被代码 import 的模块进 `qf/`；一次性脚本归档 | 逐个查调用者与定时任务 |
| `deploy/` | 重塑 | `owner_r187/` 等一次性脚本与现役 systemd、Hermes 配置混放 | 留现役部署；一次性脚本归档 | Hub、Mini 实际加载的单元与路径 |
| `tests/` | 重塑 | 平铺上千个用例，保留历史失败分母 | 按 `qf/` 模块分子目录，夹具随消费者；失败沿原编号修复，归档前保全旧版复跑 | `judge/baseline_gate.py` 与既有 claim 路径、`tools/cloud/validate-dev.sh`、测试仓根定位和 #1156 的实际选取。验证同名模块、收集错误和未执行数，保留 `tests/source_fixtures/` 的原代身份 |
| `docs/` | 重塑 | 现行说明与历史原件混放 | 只留现行说明（路线图、设计与操作页）；权威三十条在根 `AGENTS.md`；`history/` 等原件归档并留索引 | 入口链接 |
| `third_party/freqtrade/` | 整组迁 | 构建补丁、依赖版本与许可证属于同一构建输入 | `deploy/freqtrade/`；无现役及恢复消费者时另行归档 | 实际镜像构建、文档及恢复读者，原安装及恢复落点保持 |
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

1. **复用已审首片与旧树兼容**。`ops/repository_budget/` 到 `tools/repository_budget/` 的 #1185 映射和兼容读取作为 A0 输入；已合内容不重做，旧固定树仍可检查。`qf/` 随真实模块搬入，身份分开并取到实际路由前 `CODEOWNERS` 只作职责说明。防：空目录冒迁移、重复施工或丢失旧树入口。
2. **阶段 B 的模块边界由 CI 检查**：各实际消费者改为新包时，import-linter 按下表的允许依赖检查，表外一律禁止。A 的旧布局视图保持原有运行闭包，不把源路径搬完冒称跨域依赖已拆完。

   | 子包 | 可以 import |
   | --- | --- |
   | `data`（含 `contracts`） | 无（最底层） |
   | `ledger` | `data` |
   | `risk` | `data`、`ledger` |
   | `strategy` | `data` |
   | `execution` | `data`、`ledger`、`risk`、`strategy` |
   | `research` | `data`、`ledger`、`strategy` |
   | `runtime` | 全部 |

   要点是 `execution` 与 `research` 互不 import：钱路不加载研究编排，研究也不碰实盘能力。阶段 B 改 import 与模块边界时，现有交叉依赖在对应消费者切换前拆分，不作为 A 等价搬源的前置：`producer/nr_paper_runtime.py:15–16`、`core/producer/refresh_hub_status.py:691–700` 读的执行器纯身份与引擎实现，`executor/intake_v1.py:20–25` 读的签名协议，都先移进 `qf/data/contracts/`，paper 与实盘共用一份。另加一个启动检查：生产入口的加载闭包里不出现 `qf.research`。防：研究代码被钱路间接加载；实盘能力从研究路径被调用。
3. **分阶段去掉拼路径**：A 的物化视图保持旧 import 和根定位语义；B 随实际消费者改 `sys.path.insert`、`parents[N]` 为包内 import 与明确根入口，复验受影响闭包。防：搬目录后静默加载错件；不将这些行为改动混进 R100 提交。
4. **按阶段验实际消费者**：A 证明同一现役部署件未变，不为搬源反复部署；B 改安装或行为时核发布闭包。节点不从仓库运行（Hub 跑 `/opt/quant-fabric/06_services/` 部署副本，Mini 以 `-I -B` 跑发布目录的 `resident_host.py`）。`resident_host.py verify` 只核主机与配置，不加载 Mini 代码（发布件缺源码它也通过），不能单独作验收。每片部署前用新布局构建发布目录，从一个陌生工作目录用节点实际的解释器加 `-I -B` 加载本片安装后的闭包，并调用受影响的真实读者；缺任何一个实际运行的源文件时这一步必须失败。再加 Hub 启动自检，读回全过才算完成。不用整套现场部署代替这一步。防：仓库里看着对，下一次部署节点起不来。
5. **阶段 B 先装包再切消费者**：A 的旧布局视图不要求现役先装 `qf` 或新增转发件。B 改用新包时，`-I` 模式忽略 PYTHONPATH，旧路径的转发件只有在 `qf` 已装进节点 venv 后才能 import 到它。转发件只给仍从仓库按路径直接调用的工具脚本，形式为 `runpy.run_module(..., run_name="__main__")`，被导入时用 `sys.modules[__name__] = importlib.import_module(...)`，不用 `from x import *`。Freqtrade 策略目录里不放转发件。防：模块状态出现两份；同名策略类被加载两次。
6. **先分清只改源路径还是也改安装路径**：每片写明是哪种。安装映射不等于源路径（`producer/node_runtime_v1.py:93–97` 把 `core/producer/contract_v1.py` 装成 `producer/contract_v1.py`，把 `producer/contract_v1.py` 装成 `producer/signed_wire_contract_v1.py`），备份与恢复另有成员路径限制（`macos_backup_v1.py:359–388`，改到 `qf/research/` 下即便重算清单也拒为 `SOURCE_SCOPE`）。源路径迁移时保持旧的安装落点；要改安装路径，先让备份与恢复的读者同时认新旧两种，再切写者，并用原任务、清单、恢复读者和上一版制品做回退验证。旧任务身份与旧签名证据不改写。防：迁完后备份恢复不了，或旧制品被判为无效。
7. **阶段 B 改安装闭包时整组校验并新签**。A 保持原安装落点与现役字节，不重签、不改写原清单及签名。B 若改变安装层级、清单键或发布闭包，按已审签包程序生成新制品与新签名，追加保留原件；钱路另核 `executor/live_ctl.py` 对发布清单键及发布根的绑定、`runtime/hub/qf_live.sh` 的路径、执行器已加载清单。改安装层级或清单键属钱路行为变更，单独用现役发布副本的闭包验证和另一家族事前 GO。防止摘要或发布根不符导致执行器拒绝启动。
8. **纯改名提交只改名**：`git diff -M` 只显示 R100 且 mode/type/blob 不变；import、入口元数据和校验规则内容改动另提交，分别绑定证明。防：逻辑变化藏在改名中，或把有内容差额的提交误称全等价。
9. **只串行冲突面**：冻结在途 PR 的 base/head 与写域，Main 整合实际冲突；重命名感知重基后只核新差额和本片消费者，其他工作照常。无需等所有在途 PR 合完或关闭。防：覆盖施工，同时避免无关串行等待。

本表合入后按阶段 A 合同批量迁源；阶段 B 按实际消费者完成结构与行为调整。所有现役活动、原始账、失败和恢复件保留，钱路运行或安装差额不借机械迁移免审。

迁完后，`ops/repository_budget/git-file-policy.json`（届时在 `tools/`）的 `allowed_roots` 按真实已迁完的路径收成上面五个加 `.github`；迁移期间显式保留尚有消费者的过渡项，不用最终根数提前封死合法在途。
