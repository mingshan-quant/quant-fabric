# B工程review边界：历史源码补齐修订 r2

本修订只纠正 r1 的源码缺失判断，原包的字节、失败与13项测试回证保留。原包 payload 为 `53ec39d8d8a9317c53611e6633ec207f425080e5`，metadata 为 `8de5859a909ded788f26bc1297ee605a7edab7c3`；具体前像哈希见 source-bindings.json。上一轮答复回到了已完成的policy/window任务，未完成本次修订；该错答不作为B完成证据。

## 已找回的具体源与实际边界

五份源码均从 PR8 精确 commit `ebe9c588e5f11a709602c637306358fb1bc654ae` 实际读取，核验原UTF-8字节数、SHA及Git blob身份；完整路径/pin见 source-bindings.json。没有导入、执行它们，也未把历史源码说成现役安装身份。

- 初始 notifier：11855B，SHA `f99a846828ff4c82516ba7b2a67c3ceb3a86637d1ba7a14564d7aabcef3fb061`。main 第178行使用锁，调用 Registry refresh，发送通知、ACK后再次 refresh。通知走 Hermes send；它不生成独验、P0/P1/P2或工程claim。
- 已发布 Registry：53334B，SHA `e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff`。refresh 第1256行调用 consume_acceptances（第1043行），后者调用 acceptance_contract_errors（第420行），检查已有acceptance签署、审阅者、manifest/Root及P0/P1/P2绑定；不合格记录拒绝，合格记录 CANONICAL_ACCEPTED。这是已有签署结果consumer源码，不能继续称其缺源，也不表示原Hermes已自动开始独审。
- 初始 Registry：53178B，SHA `0461dbc3cb243adf37a12d738d05dd34ffb0f9d26621f648f4d8bf88c1d63510`。它与已发布Runtime Registry是不同版本，不能互换当前安装pin。
- 历史 notification-r2 deploy：7645B，SHA `f8c4e2d4ec1582244d4905d2ab3e108efde29bf1f0e826a3652d8c9ac0022e16`。静态guard要求10_scripts通知alias解析到09_configs/hermes/scripts的文件；仅证明历史部署合同，未运行deploy或核当前alias。
- 历史prechange notifier：6791B，SHA `5d066bbd75de158151e2a95f1edbb05306991f901dc0a7c39aa17812122a924f`，与该deploy的BASE pin一致。不能将BASE或另一历史版本填成当前installed SHA。

所以 r1 FEASIBILITY 表中的“只给job路径、未给脚本字节/hash”、第6阶段笼统“需要原consumer合同”、末节“首项必须重新给通知脚本正文”，以及 missing-contracts 的整段缺源判断，应按本修订收窄为：**历史源码可用，实际现役路径/哈希/大小/绑定未核；工程request到资格、资源验证/预留/扣次、native start/claim的实际接口仍未供给。**

## 剩余最小输入

missing-contracts.json r2给出有界请求。先供现役notifier（含alias）、Registry、active-root代码及实际选中的Root对象的resolved path/hash/size，job d786d873fc34唯一一行的非秘密绑定，以及已有工程claim/资源验证扣次入口的真实callable和合同形状。已知源hash匹配时只供元数据，不再传正文。当前Root对象路径由原安装loader确定，本包不猜前缀或新增schema。

工程入口的不存在只能由原获准现场来源按实际scope/time/call链证实 NONE_EXISTS，不能由Git找不到推断。通知refresh消费已签结果不能填补工程领取和资源扣次启动边；capture的authorization label、spent历史资源及Builder配置仍不代新适用治理资格。

收到/custody、claim/治理资源消费、capture意图、实际启动、终止/UNKNOWN、原签署结果消费继续分别取证。未来自身receipt不是构造/审阅前置；本修订不构造grant、receiver或新资源，不要求新付费/经济预算。

本轮仅固定源读取、静态审阅及小文档/索引发布读回；工程测试 NOT_RUN。原13/15测试、policy候选、r2日报与全部历史包不修改；无Hub探测、cron/control队列变更、消息发送、签署、merge、deploy、Worker、模型、001/002。B闭环仍未完成，下一输入由Dot/原Hermes/已有获准Hub来源承担，不新开Mac任务或重启。
