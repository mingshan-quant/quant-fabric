# 首次入仓历史快照 · 入仓覆盖与外部保管

下表记录首次入仓时的路径和保管分工。现役入口见 [README](../README.md)，在途事项见[#233](https://github.com/aba415319ming/quant-fabric/issues/233)。

本次导入不删除外部原件，不迁移控制面，不使 GitHub 成为任务队列或经济真值。

| 对象 | 权威位置与保留理由 | 仓库覆盖 |
| --- | --- | --- |
| Hub 项目自有现役脚本、API、Worker 发行源码、schema | `/opt/quant-fabric/10_scripts`、`06_services/cloud-hub-api`、`11_packages/local-worker-client_windows_v1`、`15_schemas` | `runtime/`、`schemas/`，逐文件来源/hash |
| Mac 未提交自有差异与历史候选 | 原项目目录与 `.codex-work` / `.codex_work` | 所有筛选出的唯一源码及重复来源映射；未接受的代码仍为候选 |
| 市场行情、资金费、指标及研究输入原件 | 原 Hub/Worker 数据与正式 artifact 路径，由原消费者保管 | 代码、合同与现有证据索引；不复制大行情 |
| 任务、canonical、经济结果、费用及失败历史 | Hub `02_tasks`、`03_evidence`、`14_ledgers`、`04_reports` | 时点状态与索引；不导入活账本或改历史 |
| Hermes 记忆、会话与活 SQLite | Hub `09_configs/hermes` 受控状态 | 无数据库副本；第三方版本/锁与项目工具代码 |
| 真实凭据、私钥、HMAC/CA 签署密钥、OAuth | 原受控目录，权限和既有引用不变 | 无凭据正文；仅配置示例和秘密位置职责 |
| 安装环境、缓存、大日志与恢复集 | Hub `06_services`、`05_logs`、`08_backups` 与对应 Windows 发行目录 | 依赖快照、安装来源、systemd 定义和恢复要求，不复制环境 |

[evidence/source-manifest.json](https://github.com/aba415319ming/quant-fabric/blob/953039b6d9741f0029e42eed7b3328ba97aabf25/evidence/source-manifest.json) 是完整筛选清单：`entries` 为入仓内容，`aliases` 为同字节多来源，`vendor_installations` 为第三方 Git/局部快照关系，`exclusions` 为明确排除。[evidence/publication-quarantine.json](https://github.com/aba415319ming/quant-fabric/blob/953039b6d9741f0029e42eed7b3328ba97aabf25/evidence/publication-quarantine.json) 保留两份疑似凭据字面量源码的位置和 hash，不含值；原件仍在原路径，不能当作安全模板运行。六项防泄漏匹配字串按精确 hash/行/规则核验，不通用放行。

历史审计引用不代表现役依赖。此批仅保管基线，不退役环境、不清理原始文件、不启动新研究；原生产返修义务继续。

Hub `/` 于本批采样为总量 41,881,894,912 B、已用 32,399,159,296 B、可用 7,547,092,992 B、df 82%；这是空间快照，不是净瘦身成绩。完整时间与资源在 [evidence/topology-snapshot.json](https://github.com/aba415319ming/quant-fabric/blob/953039b6d9741f0029e42eed7b3328ba97aabf25/evidence/topology-snapshot.json)。

Windows 最后可核注册为 UTC 2026-09-28 00:11:27（北京时间 08:11:27）：Worker 自报 Windows 10、8 逻辑核、15.804 GiB、1.1.23.132。OS 口述 Windows 11 与上报标签不互相覆盖；该旧注册不能证明当前在线、当前磁盘或当前模型。此批没有直连 Windows。安装日期缺证写未证，不用 mtime 替代。

## 第三步 Cloud / Dots 准备缺口

本次仅第二步入仓。后续执行环境须单独核可用平台、支持地区、Python/平台兼容、setup、私有仓读取、网络/资源与费用上限、最小秘密注入和结果消费者。不可把 Hub 的凭据全量放进 Cloud；离线核验可以无秘密执行，生产部署/经济资源/验收资格仍沿原授权和实际注册。Dots 未部署；无新增付费 GitHub 服务。
