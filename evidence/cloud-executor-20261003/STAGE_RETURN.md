# Codex Cloud 目标执行恢复交付

原 Mission：CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926。本轮恢复范围已取得真实目标执行与工程托管证明；不是整个 G1/G2 完成、正式生产接受或盈利证明。业务日期：北京时间2026-10-03，原UTC为10月2日。

## 已恢复的正确入口

- 新环境 quant-fabric-recovery-20261003，一次创建/发布；旧环境、旧失败、独有未入仓资产均保留，未退役。
- Dot 使用其实际 cloud_threads.create 创建目标任务 01a0fe70-0613-7189-8f0a-9d0c94ae7024。保存配置 da433677-37a6-4798-a40b-7a38896306b7~asenvcfg_16ab866dff0c8191bd2947b30755c758；发布版本 3a1f79ff-83b7-4ed8-8c3d-e79ea062a5a6~cecfgver_6ac01bfe821c8191ab43588cc162b1c8。创建请求与目标runtime分别留证，不伪造内部映射。
- 目标 Shell 实际读取 /workspace/quant-fabric、main d2c32a38ead77a7671b15984ce6178fd3017841a、SOP-2.16工程执行副本37119B/SHA f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e，六项限定 test_current_entry 全通过。
- Cloud 自身创建分支 codex/cloud-executor-contrast-20261003、自行 commit/push 30b337bc398dd945c3a894511616959950474544；远端读回两文件hash匹配，随后 UTC21:11:54.244824 / 北京时间05:11:54.244824 Shell继续成功。后续原生turn 01a0fe76-50f3-7571-ae4f-c9e1158d5ca8完成，不以Setup测试代目标任务。
- Mac独立fetch/hash核验，不代跑Cloud结果。Cloud原文的提交前publication段保留，其提交后证据以 PUBLICATION_CONTINUATION_RECEIPT.json 和原生 target-task-native-history.json 为准。

## Dot 与既有 Hub 链的实际采用

- Dot实际创建、独立GitHub读回，原官方支持事件已追加新对照，原生browser发送/读回记录见 dot-support-followup-native.json。没有新工单号、没有厂商内部根因答复，不借他案14998585。
- 沿PR8工程分支保留Cloud提交历史，交付carrier eacf54ca497160fcbe171216a6682cb0820151bc，manifest cf7e3bb7393aebd36822e1b6f6346cfb332b6a757f166b96d2fc75c618ca8024。
- 原codex/hub-deliveries控制分支19c59c5c2b3329479c9ab6f2559f5b89755dbf70只替换一个已完成的活动槽，原请求另存历史；没有第二scheduler、第二任务执行器或新经济票。
- 原hub_cognitive_observer自然周期 UTC21:30:02 / 北京时间05:30:02触发，COMPLETED；Hub UTC21:30:11.611504接收两Cloud原件，delivery_identity 9b467300330270a0e95118efe3ecd4a39db1b540709af4e27041762a7968163e。
- feedback commit f85cbb2918d32b1d6b736e38a444851645cd25cf；远端和Hub原件同SHA 7f9f515ea47555fbdd3807821acdd2eede2e185294568c752e413f27eaf08642。状态STAGED_VERIFIED_NOT_ACCEPTED，生产执行/独立接受/经济增量均false。
- Dot于UTC21:33独立读回新Hub同身份receipt并更新PR7原支持评论5952637713；其原已有事件/两小时兜底责任链继续。Google01本轮新来源已由原归档接收者实际发布、metadata及全文fetch核验，后文列精确覆盖，不把消息送达替代发布。

## 根因定位、失败保全与仍未完成

旧Setup/Edit running/offline、exec-server transport disconnected不因Published自动恢复。同账号、同仓库新绑定成功，定位到旧实例/执行连接生命周期，而不是证明所有Cloud或GitHub认证失败。平台内部根因、旧版本实际加载与PR23867关联仍未证。

PR23867官方机制是后续fresh websocket exec连接重建，不恢复旧process handle/stdio，不自动重放；未装入量化源码。旧UNKNOWN请求37fdb…未重建，Source24/request001/002和已耗研究票没有复活。

三份旧文档索引陈旧保留；Cloud PR查询GraphQL Forbidden后停止，没有通过其它渠道创建同PR。提交后文档patch未命中、空行格式警告保留。不宣称全仓完整性/恢复测试通过。旧独有资产完整导出范围未证，故保留旧环境。

本轮模型：Mac当前turn_context gpt-6.1-sol/high，Standard未独立暴露；Dot创建请求gpt-6.1-sol/high/default，目标界面高，目标后端计费身份与模型总成本未暴露。没有新Jev或其它外部付费API调用。

## 托管、资源与后继

- GitHub：Cloud原件30b337b、原生收尾绑定2f675d1、工程carrier eacf54c；未自动合main或替Hermes签接受。
- Hub：04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r72-research-continuation-20261002/cloud-executor-recovery-20261003-r1/；上传后逐文件hash校验另存，不复制live数据库。
- Google：Dot原归档接收者已实际upload/fetch/metadata读回本轮新01来源索引1Q8wcJxfLUBBIZOJFUY-KY2VkDa7DflPz，parent1wdRiIE_6JuX11L4tEW72pMBI0QxcN-Cn，11856B，SHA6128e8023437950b0c4602a8ce8fd99d0e7b276f466ccd6f469ee2913a76472c，UTC21:32:14.286发布；覆盖恢复说明全文、Cloud两原件身份及提交后原生receipt索引，来源截止UTC21:29:53，稍后Hub自然回证另列，不改写旧来源、不称全量归档。Mac原连接器transport error保留；此前02/403拒绝不重试/代写。
- Obsidian：本轮恢复摘要已写并读回，CLOUD_EXECUTOR_RECOVERY_20261003.md，含新Hub/Google时点，SHA 6fa34d64f8815ecb7f5aa34780b3384550e1dd8a5432e19ebd994381dd126f0c；不是全量原件备份。
- 当前Hub API/Hermes服务active；同文件系统Used33090555904B、Available6855696384B、83%。本轮只有小型工件，未清理生产staged、记忆或恢复集，75%硬线不恢复。
- R14/H66/Source24原资格、Hermes原治理、工蜂任务与经济研究责任不因Cloud恢复自动放行或转移。新增经济Evidence=0，无资金动作。

下一普通Cloud工程可由Dot直接选择新保存配置并固定精确commit/写面；Cloud工程通过原GitHub持久交付。Mac SSH443仍为维修后备，Cloud不依赖Mac代执行Shell。旧实例平台问题由原官方支持事件承接；Google本轮新来源读回由已接收的Dot归档责任接续。无需Owner重复登录、重建仓库、搬任务或为可选截图解锁Mac。
