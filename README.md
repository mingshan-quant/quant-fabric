# quant-fabric 源码基线

本仓库是现有分布式量化系统的阶段性源码冻结与可追溯交接，不是新系统上线、生产验收或实盘授权。当前私有仓库 ID 为 `1400728485`；旧仓库 `1400610610` 仅作历史来源，不代替当前基线。

## 当前授权与接续

同一 Mission `CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926` 继续。最新明确任务授权优先于旧基线范围条目：已授权继续 G1/G2 工程、Cloud / Dots 工程交接及有效治理下的有界研究。基线阶段的 Cloud / Dots / 新服务 / 模型调用 / 生产禁用描述是历史范围，不是永久规则，也不自动许可任意启动、调用或生产写入。

研究仍须绑定实际有效的治理 grant、资源账目、期限、范围与领取，业务同意不是机器 grant。`spent65` / H65 不续杯、不退款、不重置，不复活已耗或过期子票；有真实上级可分配资源时才沿原 Hermes 治理链形成新的有界分配。平台受拒 `02` / `403`、凭据、冻结评价、费用、独验与 Owner 资金/交易边界保持。

普通同范围持续委托持续至 Owner 撤销或实质改范围，不因聊天结束或有限单任务 grant 到期自动撤销；有限单任务 grant 仍按实际对象的额度、期限和范围约束执行。审阅者本轮结束后才产生的自身 receipt / signature / Registry 消费不是本轮启动/审阅的循环前提；这不免除合法输入、独验、签署和正式消费，也不允许 Builder 补签。

- [R72 恢复与研究交接](docs/R72_RECOVERY_AND_RESEARCH_HANDOFF.md)：截至 2026-10-02 09:48 北京时间，研究首阻塞与实际下一接收者。
- [2026-10-02 已记录 R72 状态](docs/R72_PRODUCTION_RECEIVING_20261002.md)：含 09:55 自然读回与 10:09:58 通知 ACK；ACK 不等于正式签署，当时 R13 / Source24 接受与研究领取仍未证。
- [03:24 归档基线](docs/STATUS_20261002_0324_BJT.md)：保留历史状态，不代替后续 R72 状态或实时检查。
- [Cloud 工程入口](docs/CLOUD_ENGINEERING.md)与[本任务采用的 SOP-2.18 固定副本](https://github.com/aba415319ming/quant-fabric/blob/568d155258f7a7fd1961c68dd07926b9d5186cea/docs/sop/OPERATING_PROFILE_SOP-2.18.md)：复用已建 GitHub 交付桥，暂存不是执行或接受，不走 Cloud 直连绕过拒绝；[SOP-2.16 历史副本](docs/sop/OPERATING_PROFILE_SOP-2.16.md)与[SOP-2.15 归档副本](docs/SOP-2.15.md)只作历史来源。

2026-10-02 历史接续：Dot 持久线程 `01a0f1a4-492a-7010-a3dd-900d27fb90f7` 已识别且消息已接受，当时 Cloud 任务尚未证明；集成者当时读取 SOP 来源修改时点为 `2026-10-02T07:59:21.701Z`。原 Source24 Cloud 任务现已实际继续工程与固定交付；当前任务、代码提交、SOP2.18 读入及适用范围见[本轮接续记录](CURRENT_CONTINUATION.md)。Mac 仍是唯一现场集成者，Cloud 不竞争生产写面，不把托管、技术复核或文档更新称为生产接受。

目标导航复用固定 `568d155…` 成果中的[十二个目标地址](https://github.com/aba415319ming/quant-fabric/blob/568d155258f7a7fd1961c68dd07926b9d5186cea/README.md#十二个目标地址)，地址原样保留；该文档候选尚未由 main 采用。唯一推荐施工窗口为 `TASK-Source24-loader-validation`；`ENV-quant-fabric-cloud-template` 是环境配置窗口的建议名称，Published 表示模板保存，不是工程领取或执行。已完成历史窗口标记 Archive；本次只记录分工，不宣称平台窗口已改名或归档。

## 目标与职责

- **G1**：近期深化加密货币合约的真实成本后盈利能力，持续发现、验证、采用和提升优势；再依据可验证机会、能力和资源扩展加密货币、区块链与 Web3。首笔盈利或单个策略不是终点。成果需适用费用、未用于调优的数据和真实运行证据，不以加本金、扩范围或多做交易冒充提升。
- **G2**：证据驱动的全系统递归学习与改进，服务 G1 和 O1（减少 Owner 日常介入），涵盖研究、代码、评估、恢复与知识采用。更多日志、调用或更贵模型不自动算改进。
- Mac 负责工程；Hub 承载 canonical、Hermes 轻运营与适用的独立复核；Windows `local-01` 承载 Worker 传输、Harness 研究及 Freqtrade 量化，不安装 Hermes，CodeBuddy 仅应急。职责可经批准调整，不是永久身份。

## 导出布局

源码 Source of Truth 是 [source-manifest.json](evidence/source-manifest.json) 的来源、内容身份、状态与别名映射，不是目录名。支持文件以 [support-artifacts.json](evidence/support-artifacts.json) 核对；完成状态仍以主任务实际校验回执为准。

| 路径 | 来源与用途 |
| --- | --- |
| `runtime/hub/` | Hub `10_scripts` 的项目源码 |
| `runtime/api/` | 当前 API 源码 |
| `runtime/worker/` | 当前 Worker 包源码；原始位置与版本见 manifest |
| `schemas/` | 实际使用的合同与结构定义 |
| `candidates/g1g2/` | G1/G2 完整唯一源码；保持版本、来源和未部署身份 |
| `archive/mac-source/` | Mac 自有历史源码；不当作现役部署 |
| `third_party/` | 第三方版本身份、许可证、已取得补丁和依赖定义 |
| `deploy/` | 已捕获 API/Hermes requirements 快照和现役 systemd 定义，仅供重建参考 |
| `evidence/` | 来源 manifest、支持文件身份、拓扑快照及发布隔离记录 |
| `docs/` | 本文档集、SOP-2.15 与既有状态快照 |
| `tools/` | 标准库离线校验器及按 manifest 恢复去重别名的工具 |

不收录独有凭据、活数据库、原始市场数据、大型环境、日志或大型备份。唯一源码去重须保留全部来源映射，不能丢弃版本差异、历史负结果、费用或消费记录。

原始源码没有删除（manifest `originals_deleted=false`）。两份需真实凭据审查的文件按 [publication-quarantine.json](evidence/publication-quarantine.json) 隔离，不发布内容，仓库外原件保留；这不是无损完整收录全部原件的声明。`tools/materialize_sources.py --source-prefix ORIGINAL --out NEW` 可将已收录源码及去重别名恢复到全新的 `.work` 子目录，仅为本地重建，不是部署。

Freqtrade `2026.8` 上游固定 `9f10e357a93c1dcf10c2a2b367659214d89c073e`，已有真实 `third_party/freqtrade/project.patch`；Hermes 已捕获 `pyproject.toml` / `uv.lock`。历史第三方 Git commit 按 manifest 保留引用与外部原件，不据此伪造 Owner 历史。部分旧安装不完整且无 Git 基线，其外部 delta 仍需审查，不能宣称全部 vendor 补丁已保全。

## 归档冻结时点状态

状态依据既有交接与 2026-10-02 03:24 北京时间入口，不是本次文档任务重新连接生产取得的实时证明。

- 初始材料及既有 Hermes 发布范围已接受；Hermes 上游为 `0.21.5` / `f97608f178d1ffeca59860195ab7da295f7c8e5f`，vendor Git 干净。上游干净不等于所有项目补丁已接受，现役 staged 路径保持不动。
- successor-12 已有真实登记及首提案返回；首提案被拒，第二提案传输被拒，新增有效经济结果仍为 `0`。
- 材料 V2 / R13 C1-C4 为未部署候选；29 项隔离检查及限定技术复核不是正式签署或 Registry 接受。
- H65 原生 `exit 0` 但未签署、未 Registry 登记；65 次上级复核预算已耗尽，基线导入不重置预算或退款。
- 归档时整批仍为 `PARTIAL`；当时基线导入不启用 Cloud、Dots、真实交易、模型调用或任何新服务。后续范围按上方当前授权与适用门槛执行，不追溯改写这份基线。

## 阅读与验收

先读 [操作边界](docs/OPERATING_BOUNDARIES.md)，按 [离线重建](docs/REBUILD.md) 核对，再用 [交接清单](docs/HANDOFF.md) 分别报告源码冻结、克隆证明和生产接受。代理须遵守 [AGENTS.md](AGENTS.md)。

[原 SOP 共享入口](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view) 保持原 ID，以正文版本与内容身份为准；[03:24 归档共享入口](https://drive.google.com/file/d/1YY-uCiiktp3uj_TG1KzmxjHX-4XhR95q/view) 保留当时未完成事项。最新已记录状态见上方 R72 入口；均非本次联网读回，仓库脱敏快照不替代权威来源。

首次基线按真实导入记录交付，不伪造历史提交或 PR；以后有意义的变更使用 PR，附范围、测试、风险和必要恢复证据。

2026-10-02 基线记录的源码分支为 `main` 与 `codex/material-v2-r13-candidate`；基线 tag 计划为 `source-baseline-20261002-bjt`。最终 commit/tag pins 及原生 SSH443 clone、隔离测试回执由 Main 补入最终交付 receipt；本文不预称已完成。
