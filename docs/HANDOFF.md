# A0交接资料预检｜等待Owner另令Mini接收

仅临时解冻资料保管、交接文档和本机工程触发收口；不触达Mini，不改Windows/Hub业务、账户、密钥或订单，不续旧施工。完成本轮发布后重新冻结；Mini尚未实收，不签迁移完成。

## 原账与检查点所在位置
资料截止：2026-10-28T12:11:04Z；索引封口：2026-10-28T12:40:38.688530Z。229/230均从Hub原字节解析，不能按编号猜最新或用当前账冒旧版。
- 229原账：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/OPERATING_LEDGER.json
- 229检查点：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/CHECKPOINT229_DELTA.json
- 230原账：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/final-checkpoint230/OPERATING_LEDGER.json
- 230检查点：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/final-checkpoint230/CHECKPOINT230_DELTA.json
- 最终manifest：/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/A0_20261028T121104Z/INDEX.json
- manifest SHA256：89cf26412cfdf51c70a612d1acc8964846a962856afce54ee6e54985b2811534

INDEX逐项映射引用、旧R19/S路径、Hub/Git对象及bytes/SHA256。530记录均核；旧manifest不改，后续回执独立追加post-seal，不自引用。

## 源码、缺件与恢复
原业务源码与规则不切换；基线084a753979fe40842c700aa9c9c46b507d2c6234。原31件候选保留commit32e40cb488ea6537ef7606a99c50ac1045f5fb27；另31件旧工作树必要源码/测试已秘密检查并保全commit b0587e6542154516270652ee54870f3f06916ab9、分支codex/a0-preserved-source-20261028。均未合生产/部署/采用，不自动执行。历史差额保原状。
必要已存交接资料本机独有0、现有文件缺件0；R45原文/两处Claude纠错尚未取得，仍为Owner转贴待核，不冒签名。Windows3065B前置原件仍在Windows；初始/最终迁移快照未做，这些不是本轮Mac保管缺件。
恢复依INDEX/RESTORE_PATH_MAP，保组合源码原字节，不伪造旧目录。

## 访问、定时与责任
Hub既有管理入口root@47.239.19.85:443，项目/opt/quant-fabric；ED25519指纹SHA256:76NCOFuOPqyu/5wpdmao9AIbGXVwtTr1qk3WFI5x5HQ。资料目录0700、文件0600，仅已获准项目管理者可读；Mini须独立授权，不复制旧私钥/OAuth、不关闭主机核验、不继承root权限。
r41工程自动化已正式删除，原定义/历史保留；知识拉取plist已移出LaunchAgents，加载项不存在，Owner cron无项目条目，可触发工程定时0。通信守护保留；Dot旧暂停、Cloud不建替代定时。
Main本轮资料封口后工程冻结/只读备用；责任移交待Owner另令及Mini实收，无机器CAS声明。Windows业务/钥/日报保持，真钱不开；SOP与业务成绩不改。详情[02](https://drive.google.com/file/d/1qsrLm6tpgKmN-vxbxAIKIu2fqib5U1bl/view)。
