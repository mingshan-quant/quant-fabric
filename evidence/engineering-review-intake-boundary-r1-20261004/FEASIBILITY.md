# 原工程 review 持久接收：源码可行性与封闭边界 r1

结论：现有源码足以复用技术捕获、防重复 attempt、互斥和中断恢复；不足以安全实现原Hermes对新持久工程review请求的资格/resource消费、领取及结果采用。领取/启动依赖停止在原合同源码缺失处。本包是可重复边界证明与精确原件需求，不是一个假接收器，也不是新grant、budget申请或已发生的review。

源码身份见 source-bindings.json：Git source PR8 ebe9c588e5f11a709602c637306358fb1bc654ae / 88e2aebb75bc8a462415690bdeb4ce9be9643557；工程分支接续d23a01553cfb486d12bb97e24dd6c2732b512830。main/rules和工程基线分证，不假定PR4已合main。原日报r2、Source24旧包和原7/7准备/route工件不改。

## 可复用与不能混用的实际接口

|已有源码/原件|已经证明|不能代证|
|---|---|---|
|tools/hub_github_delivery.py SHA52560ca7…|quant-fabric/hub-engineering-manifest/1，repo1400728485，32文件/8MB/250path；固定commit/tree/file hash托管|engineering_custody_only；不领取Hermes review，不签、不执行。request允许未知附加字段，对custody无害；新执行接收器不能把它们当argv|
|原capture native_run.py SHA7172269e…|task/source/run/attempt绑定、flock、预留意图、bounded stream-json、process/execution/receipt及collect；重复/并发/未知终止拒绝再跑|authorization_ref只是label，reserve不验证原治理资源；两个run可各记录相同label，因此不是全局资源扣次接口。capture_only_not_acceptance不代claim或Hermes接受|
|bounded_receiver_resource34_r2.py SHA2c11c792…|真实Root/签署/Registry/source24源验证、finite epoch库存/扣次/角色与恢复fence|epoch_contract固定FINITE_ALLOCATION_SETTLED，epoch_roles固定qualification/governance/acceptor；不是新工程收件池。当前receiver disabled，旧工程receiver过期，不可续票/退款/转名|
|choices-compat-r16/operating_resource.py SHAb0d68e61…与resource_runtime_r18.py SHAa59dc83a…|固定旧manifest、原config、历史扣次、期限、原签署及明确purpose|R18固定19+2/21及expression-r18两个purpose，继承原receiver期限；不是持续B的新scope/resource。未运行其prepare/run或完整实际Root validate|
|原launch_transport_r2_review.py及resource.json|已有合法一次review使用原capture→固定systemd→hermes chat；原意图已耗留证|resource issuer明写BUILDER_DISPATCH_CONFIGURATION_NOT_HERMES_GOVERNANCE_GRANT；不能把文字配置/过去一次合法启动搬成新适用grant|
|source24-source-proof固定intake preflight|job d786d873fc34 every10m/no_agent，script canonical_delivery_notification_dispatch.py，通知ACK；Git receiver启用custody；old receiver disabled|目前只给job路径，未给该脚本字节/hash或工程review消费入口。ACK及source34原签署不代新runtime/review资格|

上表是已发布只读原件的静态结论，未由Cloudfresh读取Hub。原parent-allocation envelope e1f03c8f…属于过期经济父票，旧debits不重算。有效successor12研究policy cd29b64e…与旧工程receiver分开：研究policy有效不证明余额或B工程scope，不将整个Mission说成过期。

## 阶段必须保持独立

1. 收到/暂存：真实GitHub custody manifest及Hub回证可证明字节在场。
2. 原Hermes领取：需要原实际工程接收协议与适用资格/resource消费绑定；现材料未证明。不以文件/ACK/下一接收人文字代claim。
3. 技术意图/预留：native_run的attempt ledger/manifest在启动前写入；不证明进程已经开始，也不代治理资源扣次。
4. 开始/未知：实际原生Popen/systemd及process证据才属于执行观察；预留后缺execution必须collect-only。启动与process.json写入之间可发生中断，未知副作用不能自动retry。
5. 成功或明确失败：原capture execution origin、exit/reason/raw完整性、绑定与单一result分别检查；timeout、duplicate_result和unknown不能变成成功。
6. 原结果消费/独验采用：capture receipt不代原签署/Registry/Root下的结果接受。需要原consumer合同，不新增第二canonical/经济账本。

## 新限定证明

PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_boundaries：13 tests PASS，0.022s，原生Shell chunk1afd82，exit0。测试执行精确原capture的reserve/locked_run/Lines/collect和精确抽出的custody/settlement纯字段接口，全部TemporaryDirectory；Popen和subprocess.run一律替换为拒绝。没有native child、Hermes、systemd、模型、paid、Worker或任何真实claim。恢复模拟明确mock已死wrapper；真实receipt仅为synthetic技术恢复文件，退出即清理，不是生产原件。

证明包括：任意label与跨run label记录不验证治理grant；同attempt/同label、并发和无终止证据均拒绝再跑；alive wrapper拒绝collect；无退出证据的repeat collect保留同一capture-only UNKNOWN、仍拒绝retry；duplicate result留issue；custody附加command不提供执行许可；工程事件不满足finite settlement合同。不是另写一套假grant/签署parser。

初次测试fixture遗漏原MAX_PATH与PurePosixPath依赖，产生NameError；失败原输出保留，补齐提取后通过。没有修改原capture、guard、生产代码，未跑任何旧套件。

## 唯一必要的下一原件依赖

missing-contracts.json列具体有界请求。首项是 /opt/quant-fabric/09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py 原字节及完整SHA/size；现资料只知路径，hash未发布，不能猜。沿它的实际调用关系给出已有工程review领取/resource消费/结果回传入口的准确路径、pin、callable和非秘密请求/资格/消费合同。如果没有这种入口，原提供者应明确NONE_EXISTS，不能拿settlement或Builder资源配置替代。补job d786d873fc34的单条非秘密引用绑定即可，不需要整份cron/config。

这不是要求审阅者未来自身signature/receipt先存在；缺的是实际验证/消费合同源码。新签署及适用资源仍属于以后原Hermes治理/采用阶段，本包不请求N、额度、费率、token数或新经济预算。原provider当前费率未证，不启动paid/Worker/001/002。持久权限、credential、安全配置变化留未来单独审批。

原件可由Dot/原Hermes/已有获准Hub只读来源接续，不需要新Mac任务或重启；A可关机不撤回，B闭环未完成。Cloud在补齐前不新增scheduler、trigger、Root路径、消息发送或control queue；仅向原工程分支发布此可审阅边界包，GitHub托管不代Hub/Hermes接收。
