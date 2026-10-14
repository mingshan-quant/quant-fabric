# 有限issuer准备闭包与typed研究接续

本交付新增原Hermes intake的确定性request准备器。现役API/Worker187、277/180冻结包、旧HELD/FAILED/费用不变。它可独立在Main原Hub解释器以只读方式运行，不等D部署、FT2026.9或未来研究grant。输出不是authority/签署/资源/研究成功。

## 最小运行入口

运行目录仅需runtime的5件：prepare_deterministic_intake_request.py、intake_preparation_predicates.json，以及逐字节复用的research_deterministic_grant.py、research_development_supply_contract.py、hermes_deterministic_intake.py。支持CPython3.11+ Linux；作者仅在本环境限定fixture验证，实际Hub3.11.15执行由Main负责。必须以有限独立进程`python -B`运行，不能把准备器overlay到现役RUN/10_scripts或在API进程里导入。

`python -B runtime/prepare_deterministic_intake_request.py --root /opt/quant-fabric --spec-path 04_reports/<固定准备spec>.json --spec-sha256 <exact SHA256>`

spec精确7字段：manifest、p0、p1、p2、criteria、judge_runtime_attestation（均原{path,sha256}）和scope_before_sha256。前6引用必须是原04_reports下现存冻结文件；不给空默认。scope_before_sha256=null只适用于本次确证ABSENT，存在时为精确原字节SHA；无权限/不稳定/别名/UNKNOWN拒绝，不能填null。

先沿已有assembler冻结真实criteria/最终manifest，再绑定针对该manifest的真实三review、activity/raw refs及attestation。原subject/source和至少两reviewer、P2≠constructor、criteria先于construction、有限窗口/资源、Owner14122B、epoch/profile/材料引用继续原校验。编译器不生成PASS、人工身份、native父进程、scope receipt或grant。内部模型/费用UNKNOWN保持原activity字段，不补0。

exit0输出原request对象、精确request_utf8/bytes/SHA、scope前像及有界稳定读统计。Main机械落其request_utf8为新create-only04_reports文件，再由既有原native维护链执行intake；不要json重排冒原字节。exit2输出有限stage/predicate、原失败不变，不自动重试。准备输入最多512个文件/64MiB、单件≤1MiB；原各validator更小限制仍生效。所有嵌套读取核物理路径、单链、完整原字节身份、终轮stat稳定；写入、网络、子进程和SQLite调用拒绝。

## 有权入口和scope缺失

真实有权入口仍是原hermes_deterministic_intake.py的native_execution/enroll：保护activation、真实Hermes parent/interpreter/source、原signer、目标Registry、两锁、signing-attempt UNKNOWN占位、same-intent对账及scope CAS均不改。准备器只完成源准备和request绑定；实际Root/policy/loaded signer/Registry资格还由原controls/native_intake验证。

现役deterministic_research_issuer.json fresh ABSENT是Main现场事实。原enroll已经支持ABSENT初始化，不需要第二次Owner原则同意。待原原生登记生成receipt/pointer后，RUN profile中的research_deterministic_grant.py按原CLI operation=advance/issue/register执行。具体issuer_entry必须由已冻scope.consumer_load_profile的source_directory推导，不能写死旧10_scripts，更不能把Root/key持有或旧lastprogram=BUDGET_COMPLETE当新authority。

原advance在同有限已签epochplan内可确定性续批，无逐批付费LLM签字。首批max_epochs1/max_total_executions3不是持续供给闭合；后批需真实新材料和原治理跨委托后继、累计消耗carry。此缺口不增首3 DEVELOPMENT试验前置。旧过期子票、spent/未知费用及Root冻结评价不重写。

## 已存在可复用的typed链与真正工程缺口

各源码的完整SHA/size/函数位置见TYPED_GRAPH_SOURCE_INDEX.json（从已核四固定包读出，不作native资格）。

- strategy_file_name已有源验证：仅内联、精确class.py、三SHA一致、AST恰一类；无需删字段。缓存父准备已复用原Worker方法、现存离线cache及有限原生两文件写；缺 sealed Job/RAM与restricted child接线，当前仍HELD。
- 原preengine具备一次实际API回复、同task/claim/generation/params、5秒TTL、RAM/Job typed guard；不是issuer或资源生产者。合法续租/新helper阶段仍须新原生资源复核，不能把旧lease回复无期限延长。
- 原child/匿名pipe/四export/原metadata审计/父CP日账有源实现，但依赖新Job实现1eabb…；维护包保留shared180的258277…，不能覆盖它或只加hash白名单。需要版本隔离的Job/health/cost消费者图及实际父error/receipt/renew/result效果接线。
- operational v6负责有限正增长初始化、当前P/window、日账和config CAS；config明确research_IO_attached=false。必须前向接真实typed IO/资源生产者，不能凭维护采用签研究准入。
- 现partial资源producer的日增/compute/peak=null，公开shared180无live Job registry。原grant要求完整同节点canonical/auth/generation/source/90秒/06:00业务日，RAM25%、D余量max20GiB/2peak、单槽和日帽2e9。应消费真实已采用CP/day、原承诺cut、版本化Job/父效果；不能改partial标签、缺数值填0或要求整机未来恒定。
- 历史stale/退役不自动等于当日正在增长，也不释放旧存储义务；实际范围内的有效预留/UNKNOWN需保守占用或对应拒绝。原grant缺reservation字段默认为0的旧表达不是UNKNOWN释放证据。

FT2026.9正式迁移仍需官方tag/source、同策略/数据/成本回归、排空受影响lease、新Worker实际解释器/配置、新版任务被Hub消费及D结果三证。该采用没有由本包证明；现有合法FT2026.8研究可独立推进。Root frozen/OOS、预登记、去重/计数和cost后消费不因换版本升级。

## Main只需原内部提供的精确现场来源

source review不需要未来grant或新native成功。实际enroll/epoch适配需原finite_epoch_native_once.py（16977B/e810c455300acf97b261bcb35c1584d51f79abd6243805a1dd3cea01252247a5）、build_native_finite_epoch_config.py（a79fca5345d65a4657d417abbe053213f98837b7d3eb66abd62f7d5683048390）和zero_model_intake_ready.py现存原正文/配置ABI；本包没有这些正文，不声称其CLI已核。可以用Main现存原native链，不请求Owner搬件。

advance还需当前research_programs_v1.json的development_supply精确ref/schema/expiry/enabled/grant/preimage及scope绑定；只读这有限当前对象即可，旧lastprogram状态不代它。实际研究版需要最终Worker原字节/manifest、实际binding/CP/day及当前承诺/Job父窗口的完整生产者，不要用187维护或186 PARTIAL代替。

共享费用来源按时代保全：Oct09两个01按完整任务共享100、旧2.162688元UNKNOWN风险；Oct11 Owner第5节与本次Main明确业务日共享100及持续委托。真正付费分支必须消费现行有权decision、完整任务/06:00AsiaShanghai日标识、累计实付/预留/UNKNOWN、费率/请求界与剩余额度，不能续杯或把key/空间当无限资源。纯zero-model request/native治理不依赖旧paid子票，实际调用仍服从原权责。平台推理费用未取得账单，不声明总费用0。
