# quant-fabric

明山的分布式量化研究与工程项目。私有仓库 `aba415319ming/quant-fabric`，ID `1400728485`；同一Mission：`CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926`。

## G1 / G2 / O1

- **G1**：持续发现、验证、采用并提升真实成本后的盈利能力。当前深化加密货币合约研究，再依据可验证机会、执行能力与资源扩展。开发、独立验证、前向与实盘收益分列，不以增加本金、回测或交易数量代证。
- **G2**：服务G1的全系统递归改进。发现问题与机会，提出可推翻的改法，试验、独立评价、采用或退出，再用后续任务的结果、成本和回归检验效果。
- **O1**：减少明山日常管理和传话；持久接收、实际执行与合法消费分别取证，通知成功不等于后台工作已运行。

## 先从这里接棒

1. 阅读 [AGENTS.md](AGENTS.md) 和 [操作边界](docs/OPERATING_BOUNDARIES.md)。
2. 核对 [SOP-2.19共享权威](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view) 与 [工程执行快照](docs/sop/OPERATING_PROFILE_SOP-2.19.md) 的内容身份。Drive仍为共享权威；发布与各端采用、实际运行效果分别验证。
3. 阅读 [当前状态与精确接棒](docs/CURRENT_STATE.md)，核更晚原件、部署与在途，不将静态文件当实时事实。
4. 从任务指定commit取得候选。`main`入口修订不代表未合并PR代码已经存在或生产接受。

## 当前架构

| 执行者 | 当前职责 |
| --- | --- |
| Dot | 持续跨端牵引、发现断点、委派并追到采用和后继；Cloud任务须有真实ID与运行回证 |
| Codex Cloud | 适用云端工程、隔离验证、GitHub版本交付，不默认能直连Hub |
| Mac本地Codex | SSH443现场集成与生产关联返修，至真实移交前保持唯一集成责任 |
| cloud-hub-01 / Hermes | 唯一原生产治理、研究接续、适用独验、工蜂调度和发布；轻中枢 |
| Windows local-01 | Worker领取运输，DeepSeek Harness研究/工程，Freqtrade量化；无Hermes，CodeBuddy仅应急 |

复用 `API → claim/lease → Harness或Freqtrade → result/evidence → Hub消费`。
Cloud工程优先走 `GitHub指定commit/manifest → Hub暂存 → 适用独验/采用 → 回证`；暂存不是远程执行或接受。三台独立机器，不从SSH到Hub推导可操作工蜂，不新增第二总控，不竞争写面。

## 来源与重建

[源码来源](evidence/source-manifest.json)、[支持材料](evidence/support-artifacts.json)、[重建说明](docs/REBUILD.md)、[交接清单](docs/HANDOFF.md)、[外存索引](docs/EXTERNAL_STORAGE.md) 与 [版本关系](docs/VERSION_RELATIONSHIP.md) 保留。自有代码、候选、测试、依赖与恢复定义、小型夹具、安全索引入仓；凭据、活数据库、大行情、大日志、大恢复材料留受控存储。源码/clone成功不代替运行证明。

## 当前规则与历史范围

首次基线的Cloud/Dots、新服务、模型调用和生产禁用是历史单次任务范围，**不是永久规则**；Git历史和原件保留。当前明确委托允许同范围工程接续，不自动授予任意调用、生产写入、无限预算或金融权限。

研究须绑定实际有效grant、资源、期限、范围和领取；旧spent65/H65不重置、不退款、不复活。平台拒绝、受拒02/403、凭据、冻结评价、独验和恢复边界保持，Builder不自签。真实资金由Owner控制并采用明确规则与限额的交易系统承担，未证优势不称盈利或实盘就绪。

业务时间北京时间，原UTC/偏移保留，日报06:00封口、06:05投递。[SOP-2.15](docs/SOP-2.15.md) 与 [03:24基线](docs/STATUS_20261002_0324_BJT.md) 是历史来源，不是当前停工令。
