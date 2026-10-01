# 基线交接

## 身份与证据入口

- 当前私有 quant-fabric 仓库 ID：`1400728485`；历史仓库 ID：`1400610610`。不混同仓库、旧目录、现役部署及候选。
- Source of Truth：`evidence/source-manifest.json`，支持文件 hash 见 `evidence/support-artifacts.json`，不按目录推断身份。源码分支 `main` / `codex/material-v2-r13-candidate`，计划 tag `source-baseline-20261002-bjt`；最终 pins 由 Main receipt 补入，不预称发布。
- Mac 项目根 `master` 无提交，Hub 项目根无 Git。首次源码基线只能记录真实本次导入，不能追造历史提交、迁移链或 PR。
- Hermes vendor 上游：`0.21.5` / `f97608f178d1ffeca59860195ab7da295f7c8e5f`，既有 Git 干净；项目补丁身份另列。保全现役 staged 路径及最小恢复依赖。
- Freqtrade 上游：`2026.8` / `9f10e357a93c1dcf10c2a2b367659214d89c073e`，真实 `third_party/freqtrade/project.patch` 已取得。历史第三方 Git commits 按 manifest 保留引用及外部原件；旧不完整/无 Git 安装的外部 delta 需审查，不声称全部 vendor 补丁保全，不伪造 Owner 历史。
- Mac GitHub SSH 443 身份 `aba415319ming` 与精确主机密钥已由当前交接确认，本次文档工作不重新执行远程检查。
- [原 SOP 入口](https://drive.google.com/file/d/1Fy42Fv9ZV-ptE9ZeXpSzkrQYRk3Asu-m/view)：保持原 ID，以正文 SOP-2.15 及内容身份为准。
- [最新状态入口](https://drive.google.com/file/d/1YY-uCiiktp3uj_TG1KzmxjHX-4XhR95q/view)：既有状态截至 2026-10-02 03:24 北京时间。正文 SHA256 `9ff7ade975a83ebf353ace65ada37c088c88750a01578ad5a18d16134d1401c3`；这是来源已记录的读回身份，不冒称本次重新下载。

## 冻结状态分列

| 对象 | 已有证据 | 尚未证明或禁止推导 |
| --- | --- | --- |
| 初始材料 / 既有 Hermes 发布 | 已有限定接受与发布 | 不覆盖后续全部候选或整批完成 |
| successor-12 | 实际登记、首提案 Worker 返回并被拒；第二提案传输被拒 | 新有效经济结果仍 0，不是盈利证据 |
| 材料 V2 / R13 C1-C4 | 29 项隔离检查及限定技术复核 | 未部署，不代替正式签署 / Registry 消费 |
| H65 | 原生 exit 0、完整捕获，outcome `NATIVE_SUCCESS_NOT_ACCEPTANCE` | 未签署、未 Registry 登记；原 65 次上级复核预算耗尽 |
| 本源码基线 | 阶段源码冻结合同与文档 | 导出/校验/clone 由主任务另取证，不是生产接受 |

整批仍 `PARTIAL`。既有服务运行不证明剩余工程自动接续；历史失败、负结果、费用与消费记录保持原样，不重置经济或昂贵调用预算。

## 主任务交付清单

下列逐项由主任务按实际结果签收；本文件不预填完成状态。

1. 按 manifest 核 `runtime/hub`（Hub `10_scripts`）、`runtime/api`、`runtime/worker` 当前包、`schemas`、`candidates/g1g2` 唯一源码及 `archive/mac-source` 自有历史源码；原路径/版本以 entries 与 aliases 为准，不用占位称谓。不同字节版本和重复来源映射保留。
2. 核已捕获 `deploy/requirements-api-snapshot.txt`、`deploy/requirements-hermes-snapshot.txt`、`deploy/systemd/`、Hermes pyproject/uv.lock、第三方元数据和 `docs/SOP-2.15.md` / 状态快照。两份凭据审查文件见 `evidence/publication-quarantine.json`；不发布内容，外部原件保留，原始源码未删除。
3. 在克隆外 `.work` 准备 Python 3.11 实际 venv；显式运行标准库 `tools/baseline_guard.py verify ROOT` / `scan ROOT` 及 `tests/test_baseline_guard.py`，取得实际输出、退出码和覆盖范围。
4. 按 [REBUILD.md](REBUILD.md) 用 `tools/materialize_sources.py --source-prefix ORIGINAL --out NEW` 向全新 `.work` 子目录恢复已收录源码/别名，不部署；静态编译 `runtime` / `candidates` / `archive`。必要依赖安装不永久禁止，API 全环境重建可选，先核 Python 3.11/平台/预算。业务测试须逐项审查副作用，不批量发现或导入。
5. Main 使用已验证的原生 Git SSH443/既有密钥进行独立 clone 和隔离测试，最终 receipt 记录真实 commit、分支/tag pins 与完整性证明；不得操作 Mac 根 Git、给 Hub 根初始化 Git 或制造首基线假 PR。
6. 分别报告源码导出、静态验证、依赖捕获、选定测试、clone、生产部署、独立接受和 Registry 消费。缺一项写清缺口，不拿相邻证据代替。

## 接续规则

Mac 工程、Hub canonical/Hermes 轻运营与适用独验、Windows local-01 Worker/Harness/Freqtrade 的当前分工保持，Windows 不部署 Hermes，CodeBuddy 只应急；角色不是永久绑定。

已批准普通同范围工作直接继续，保留既有变更；新秘密、权限或资源门槛独立核实。未来有意义的源码变更走 PR，附范围、测试、风险及必要恢复证据。Cloud 第 3 步须证明隔离设置、秘密权限、网络与存储预算，不由源码交付替代。此轮不启用 Cloud / Dots / 实盘，不新增 scheduler、agents 或服务，不调用模型或发送 QQ。

G1 持续提升真实成本后盈利能力而非保证盈利；G2 递归学习服务 G1/O1，不取得 Root/canonical 资金/交易权。原北京时间 `06:00` 封口、`06:05` 日报窗口不变；未发生的下一自然投递不预写通过。
