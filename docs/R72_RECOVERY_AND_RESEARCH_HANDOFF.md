# R72恢复通知返修与研究接续

任务沿用 CODEX-QUANT-ROOT-ASCENT-20260909 / g1g2-ascent-20260926；不是新的主项目。
事实截止：2026-10-02 09:48，北京时间。原始UTC另存机器回证。

## 已实际完成

09:40:55在原publication-writer.lock内完成两文件CAS切换，不停服务、不换令牌、不修改历史state。
consumer SHA-256：c1d503c470fed478478ada41c47bef7e6a3a01fd0ffa878650d3ae6a3f79dab0。
目录分页器 SHA-256：cf518e0104b40b540ef10c32327095a9b84fac5d92e915e18422b522242092a3。

旧通知以每小时变化的令牌文件inode/mtime/size当恢复身份。原SQLite实际助手消息证明四条同文：
05:35:51、06:45:39、07:45:48、08:45:40；第一条是恢复，后三条为重复。工具输出中引用该文字不算发送。
新版本按故障episode去重，保留旧确认和审计；真正新故障及恢复可通知。
发送前持久化intent，UNKNOWN/SENDING不盲重试，交付不明明确留待对账；不是exactly-once送达承诺。
健康VERIFIED关闭故障episode与通知是否送达分离。模糊旧态不伪造确认；缺issuance身份不以mtime兜底提醒。

09:45:33原自然周期VERIFIED、readback_verified=true，schema已自然迁移到knowledge-notices/v2。
相对消息水位107584，同文恢复消息新增0。09:47:53核四项核心服务均active。
这是生产采用和首个自然周期证明，不是操作系统重启或长期零回归证明。

目录真实180项分两页读取成功，预算不是把100改成另一个目录总量常数：100/页、200页/10000项、60秒、
单页256KiB/累计16MiB；预算耗尽、重复ID/token、incompleteSearch和异常都不返回部分VERIFIED。
SDK解码前网络响应的内存不在上述字节预算证明范围内。

## 复核和恢复

未参与实现的Halley进行了限定独立技术复核，首轮NO_GO的三项问题已修；后续精确哈希GO另存原回证。
Mac：19通知+19分页+3部署隔离行为通过；另44基线guard通过。
Hub Python3.11：41项通过、0跳过。真实QQ、邮箱、认证探测在测试中禁止。
功能恢复测试实际验证原程序行为回到value=1，并核writer竞争、生产漂移与候选漂移拒绝。
这不是整个旧研究链或Hermes canonical签署。Hermes正式接受及Registry消费必须另有原件，不能由此自签。
恢复方式：先核当前两文件仍等于本次reviewed SHA，再用同一部署脚本--rollback及已保存preimage；
不恢复旧数据库，不覆盖后来的state/token/记忆。不在健康生产强做回滚试验。

## 45分钟不是OAuth换码耗时

04:38:54.860入口至05:24:16.920真实授权链接为45分22秒；首条助手记录前24分52秒。
原日志存在RemoteProtocolError的第2/3次重试、ReadError/ConnectionResetError第2次重试，
以及249088/250222接近上下文容量记录。原记录有上下文重放副本，按消息身份区分，不能重复计调用。
这支持模型/会话/重试与重复勘查占用链路，尚无完整TTFT/每段网络时间，不能精确全部归给模型。
本人回调05:29:08到已落盘换码05:29:35.791为27.79秒。
以后真实续授权复用现成google_oauth_loopback_receiver.py --prepare-only及官方换码/检查入口，
只加载当前issuance、pending和本次receipt；不用重查历史聊天、生成第二套OAuth或自动代本人同意。
当前授权健康，不执行任何续授权步骤。

## 研究真实首阻塞和接收范围

successor-12正式登记有效至10月7日21:49:29。第一份idea-01真实返回，10月1日22:15:28按
declared_features_not_executed:basis_mean,basis_std拒绝；消耗10455tokens/1个真实模型请求保留。
初始政策最多2提案/1经济执行/2400Worker秒，不把未用经济槽当提案退款或新预算。
当前requests目录实际仅001；第二份运输尚未形成真实派单、无证据表明额外付费。
Worker生命周期快照健康且无当前claim，不能把它算正在研究。

H65真实退出0，但明确未签、未登记：actor-owned verifier的R4根路径和L3模板pin有错，
且要求自身退出后才产生的receipt/signature/consumption在审阅中已存在，发生阶段混淆。
其有效核验保留，不能用旧28/5或33项复述冒充实测；也不能由Builder补签。
限定工程resource-v2共65原生意图已耗，期限10月2日06:22:08已过。上层配置期限15:27:28
是另一对象，不等于失效子票可复活。新的合法有界收尾需要沿原Hermes责任链办理，不能原样重跑H65。
运输V2的Source24资格、真实加载器及生产CAS接受仍缺。旧Source60签署不覆盖新三文件。
本次不把论文、运输测试或通知修复计为新经济结果；新增经济Evidence=0，实盘优势未证。

准确下一接收者：原Hermes治理/适用独验与Registry，处理原R13剩余和新运输资格；之后才可
让未消耗的适用研究资源经Hub→Worker/Harness/Freqtrade执行。该未部署分支不得声称已后台自转。

## 通信、资源和知识

Mac SSH443已用于本次生产切换、读回和双向传输；Workbench是后备，不再排障或要求绑定Mac公网IP。
已完成GitHub custody桥不改：PR2 ebda68d...和PR3保持draft/unmerged。Cloud通过GitHub指定
branch/commit/manifest交付，Hub30分钟observer暂存/回证；暂存不是执行或生产接受。
当前研究卡在资格与运输，不是30分钟GitHub轮询。缺少时延收益证据，不新增高频拉取或Cloud直连。
Dots仅有可使用的Published环境和GitHub任务/回证入口，未证明实际绑定或运行。

09:12同挂载点U=32474079232B、可用7472173056B、df82%；75%硬线不恢复。
本次代码包小于100KiB，仅两份小型preimage；不复制活数据库/巨大控制图，不按staged/旧版本名清空。
约85%压力/90%应急规则与原容量消费者保持，保留唯一证据/记忆/恢复能力。

现会话日志证实gpt-6.1-sol/high；speed/service_tier未暴露，Standard不能写成已证。
Jev本次0新增调用，未造节省算力成绩；原影子结论不重做。材料、资金和验收边界不改。

本机原文、独审、测试、部署与自然周期分别留证，Hub/Google01/GitHub/Obsidian各自覆盖另取读回。
受拒02与旧403目标未尝试；小型已获准新来源正常归档。Google成功不等于全库镜像。
06:00之后增量只进入下一适用窗口，保留06:00封口/06:05排期与七维定义。
