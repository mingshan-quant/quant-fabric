# 目标 Codex Cloud 恢复：2026-10-03

本轮同 Mission，限定恢复执行入口，不重复 PR8 桥，不作生产接受或经济晋级。

## 已实际恢复

北京时间05:05:50，Dot通过当前原生cloud_threads.create创建目标任务 `01a0fe70-0613-7189-8f0a-9d0c94ae7024`，不是旧Setup/Edit或普通Work。新环境 `quant-fabric-recovery-20261003` 保留原quant-fabric环境和独有资产。

- 目标Shell在 `/workspace/quant-fabric` 读取main `d2c32a38ead77a7671b15984ce6178fd3017841a`，采用SOP-2.16工程副本，hash `f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e`。Drive当前新读取失败，未冒称刷新权威。
- 目标自身运行六项限定 `test_current_entry`，全部通过；未运行全仓测试、模型API、消息外发、Worker研究或资金动作。
- **Cloud自身**创建分支 `codex/cloud-executor-contrast-20261003`、commit/push `30b337bc398dd945c3a894511616959950474544`，随后git ls-remote、fetch及两文件hash读回一致。
- 提交后普通Shell在UTC21:11:54.244824 / 北京时间05:11:54.244824继续成功。另一次原生后续turn `01a0fe76-50f3-7571-ae4f-c9e1158d5ca8`保留，不重新创建任务。
- Mac在UTC21:13:50.629独立fetch/ls-remote/两blob核验一致，不代跑Cloud结果。

[Cloud原始记录](https://github.com/aba415319ming/quant-fabric/blob/30b337bc398dd945c3a894511616959950474544/docs/CLOUD_EXECUTOR_CONTRAST_20261003.md)在提交前成文，publication段仍保留当时未尝试状态。提交后补写失败未改原文件；最终publication/continuation以[原生收尾绑定回证](../evidence/cloud-executor-20261003/PUBLICATION_CONTINUATION_RECEIPT.json)为准，不静默改写原记录。

## 对照身份与适用边界

新Setup thread `01a0fe69-8415-709b-9622-c39fd8abd06d`；官方网页创建、仅选同一私有仓，restricted package_managers，无secret、环境变量或新权限。Setup完成12次命令、61项基础检查，保存隔离stdlib环境及启动规则，一次发布；它们只是前件，不是目标任务证明。

实际可选保存配置 `da433677-37a6-4798-a40b-7a38896306b7~asenvcfg_16ab866dff0c8191bd2947b30755c758`；发布版本 `3a1f79ff-83b7-4ed8-8c3d-e79ea062a5a6~cecfgver_6ac01bfe821c8191ab43588cc162b1c8`，Dot原生inventory/create绑定已核。目标实际runtime `ccarenv_b64_Y2NhcmVudl9hNjFhZTQ3NmQ2OWM4MTkxYjA0MTNlMmJkMTY0ZGY1Ng`；runtime内部没有独立暴露保存配置/版本映射。两层事实分别保留。

本机当前turn_context `gpt-6.1-sol/high`；Standard速度未暴露。Dot创建请求gpt-6.1-sol/high/default，目标界面显示高；目标后端实际模型/推理/费用未暴露，不以请求冒充实际计费。

## 根因证据与仍未修部分

旧设置会话04:06仍running/offline、无Shell，旧Edit曾发生 `exec-server transport disconnected`；二者不因Published或线程完成自动恢复。新鲜隔离绑定同一仓库/账号已能Shell和Git交付，说明不是所有Cloud执行或GitHub认证都不可用。**旧实例/执行连接生命周期障碍是定位层，平台内部根因仍未证；旧环境未修、未删除。**

[官方PR23867](https://github.com/openai/codex/pull/23867)为未来fresh websocket exec操作重建已断连接；不恢复旧process handles/stdio、不证明当前服务已加载该提交。未把它塞进量化代码，未认定同因。

保留发现：三份文档索引对应PR5前内容，未强行放行/改索引；Cloud PR查询GraphQL Forbidden后停止，无替代通道创建PR；提交后文档patch expected-lines失败、文件未变；空行格式警告保留。Git远端成功不表示任何平台拒绝自动解除。

原官方支持事件、Dot接收和知识发布的后续凭据单独追加；没有厂商内部修复结论。经济净增0，无merge、生产部署或正式Hermes裁决。R14/Source24等原资格与责任不因Cloud恢复被放行。

## 后续执行入口

新任务由Dot真实原生入口选择上述新保存配置，指定精确源commit及无竞争写面；当前main不会自动拥有PR8或本回证分支的文件。Cloud成果继续原GitHub→Hub暂存→适用验收/采用链，Mac SSH443为维修后备，不要求Cloud直连Hub。原环境独有未入仓资产继续保全，核完整保全前不退役。
