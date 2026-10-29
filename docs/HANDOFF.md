# R51工程接班｜原账232固定回证

2026-10-29T08:40:33Z，任务 `r51-mini-main-20261029` 在同一原账上完成 231→232 原子认领，唯一工程 Main 为 `mac-mini/qfmain`。Mini 的 claim、串行 status 和全文读回一致；Root 于 2026-10-29T08:42:39Z 持久回证，只有一条 committed claim 审计事件，`pending_write_present=false`。原231的19个受保护顶层字段不变，仅 `revision`、`updated_utc`、`engineering_handoff`、`current_engineering_writer` 改变。

这是工程接入与原账接班回证，不将整项交付1标为完成。工程写权不代 producer 业务写权；研究工蜂迁移尚未切换，切换后唯一24小时观察窗未开始，当时Windows可信SSH未核；R53已停止该接入路线，不再作为迁移前提。最新规则与授权按[AGENTS](../AGENTS.md)及01原话续接；下方 A0 冻结记录描述当时旧 Main，不能解释为当前 Mini Main 冻结。

## 原账与固定回证

| 对象 | 固定位置 | bytes / SHA256 |
|---|---|---|
| 封存原231（保留不改） | `/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/A0_20261028T121104Z/post-seal/closeout-231/OPERATING_LEDGER.json` | 557007 / `870304f3fe8858971ba9c5abfb2bb346ee148031542e4f8de1eb5d5a91b6b15b` |
| 已核232权威账 | `/var/lib/quant-fabric-r51-engineering/OPERATING_LEDGER.json` | 442485 / `e8f72470ef888f9ba2fc2ab670c7dc55d30659c8f2af647638771d60db39816b` |
| Root持久回证 | `/root/qf-r51-access-f10933f08cba/main-claim-232-root-readback.json` | 1721 / `ebdb594935e1349af55e5e646b298f34aaf5b66c8d0db8946285a1c0bbe25320` |

认领回执 `33dcf78d9d08d687aeba7a480e6a3898613376a26652f9d4d724380474f23499`；任务绑定请求指纹 `37d171db95c3b86f0350e44bdc1b899090e498fd08ae54e29d0cbe0693a453c8`。原账中历史 `prior_machine_CAS_lease=NOT_IMPLEMENTED_NOT_CLAIMED` 保留为历史事实，不冒写旧CAS已实现。

Mini 原证基目录为 `/Users/macmini/.local/state/quant-fabric/R51-20261029`：

- `received/hub-custody/ledger231.json`：封存原231全文，与上表原字节一致。
- `received/R51-HUB-MAIN-CLAIM-232-ROOT-READBACK-20261029.json`：Root持久回证，与上表1721字节原件一致。
- `working/r51-native-ssh-runner/evidence/p443-ledger-claim.stdout`：853B / SHA256 `44c20062e9c2596ea24922cbda15ff967c019835050611a450bd164ccc23304c`。
- `working/r51-native-ssh-runner/evidence/p443-ledger-status-after-claim-serial-r1.stdout`：1111B / SHA256 `8bb15c90ee1ca55b295a253f1070662d0d854aafeeb29249a13e57e1234d80a5`。
- `working/r51-native-ssh-runner/evidence/p443-ledger-read-after-claim-serial-r1.stdout`：已核232全文，与上表442485字节原件一致。三项对应的 `.result.json` 均完整退出0。此前并行 postread 的 `transaction_busy` / `audit_busy` 拒绝原证保留，未重发 claim。

## A0历史｜当时等待Owner另令Mini接收

以下保留 A0 资料封口时点记录；“Mini尚未实收”“责任移交待Owner另令”“无机器CAS声明”及旧 Main 冻结均为当时状态，R51当前工程接班以上方232固定回证为准。

仅临时解冻资料保管、交接文档和本机工程触发收口；不触达Mini，不改Windows/Hub业务、账户、密钥或订单，不续旧施工。完成本轮发布后重新冻结；Mini尚未实收，不签迁移完成。

### 原账与检查点所在位置
资料截止：2026-10-28T12:11:04Z；索引封口：2026-10-28T12:40:38.688530Z。229/230均从Hub原字节解析，不能按编号猜最新或用当前账冒旧版。
- 229原账：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/OPERATING_LEDGER.json
- 229检查点：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/CHECKPOINT229_DELTA.json
- 230原账：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/final-checkpoint230/OPERATING_LEDGER.json
- 230检查点：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/final-checkpoint230/CHECKPOINT230_DELTA.json
- 最终manifest：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/A0_20261028T121104Z/INDEX.json
- manifest SHA256：89cf26412cfdf51c70a612d1acc8964846a962856afce54ee6e54985b2811534

INDEX逐项映射引用、旧R19/S路径、Hub/Git对象及bytes/SHA256。530记录均核；旧manifest不改；旧pin桥接与发布回执另存post-seal。

### 源码、缺件与恢复
基线084a753979fe40842c700aa9c9c46b507d2c6234。原31件候选保留commit32e40cb488ea6537ef7606a99c50ac1045f5fb27；另31件旧工作树必要源码/测试已秘密检查并保全commit b0587e6542154516270652ee54870f3f06916ab9、分支codex/a0-preserved-source-20261028。本次保全不新增部署或采用；历史采用看原回执，勿自动执行。历史差额保原状。
必要已存交接资料本机独有0、现有文件缺件0；R45原文/两处Claude纠错尚未取得，仍为Owner转贴待核，不冒签名。Windows3065B前置原件仍在Windows；初始/最终迁移快照未做，这些不是本轮Mac保管缺件。
恢复依INDEX/RESTORE_PATH_MAP，保组合源码原字节，不伪造旧目录。

### 访问、定时与责任
Hub既有管理入口root@47.239.19.85:443，项目/opt/quant-fabric；ED25519指纹SHA256:76NCOFuOPqyu/5wpdmao9AIbGXVwtTr1qk3WFI5x5HQ。资料目录0700、文件0600，仅已获准项目管理者可读；Mini须独立授权，不复制旧私钥/OAuth、不关闭主机核验、不继承root权限。
r41工程自动化已正式删除，原定义/历史保留；知识拉取plist已移出LaunchAgents，加载项不存在，Owner cron无项目条目，可触发工程定时0。通信守护保留；Dot旧暂停、Cloud不建替代定时。
Main本轮资料封口后工程冻结/只读备用；责任移交待Owner另令及Mini实收，无机器CAS声明。Windows业务/钥/日报保持，真钱不开；SOP与业务成绩不改。详情[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。
