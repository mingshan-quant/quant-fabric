# Fee R5 Mechanism Delta: Static Limited Review

收口范围：Main固定接收目录cloud-cost-review-r5，metadata53b257446cca7cb5f009990891f2962e0361d1e1，manifest声明payload1a17a65c638210009321f0966e217255210e93d4。本次为**源码窄核，未运行R5测试/SDK/Provider/原signer或Registry**；Cloud15 synthetic pass是作者记录，不冒称本审复跑。原失败/R3反例及旧原件保留；D-R2报告不重做。

## 已确认修项

**[P2] 角色/Root权限与本批评价标准没有被完整分型校验。** cost_review_scope.py:59-60只读manifest/criteria/attestation并解析JSON；65-80核reviewer_permission身份/期限及两份原record的hash存在，未核criteria对这四源码/本次delivery的适用scope，也未验证原consumer-verification内容实际表达何种角色核验。fixture甚至把同一个synthetic evidence当criteria、attestation及原验证record，只能证明机械接口可运行，不能成为真实权限或评价标准采用证据。

原hub_canonical_accept.py:71-85在manifest.frozen_review_criteria_required!=true时明确LEGACY_ACCEPTANCE_CONTRACT并不采用传入criteria；true时90-115走原V9-R2兼容合同固定criteria_id/hash/Root/时序。Main新增真实原件已说明该标准是V9-R2 COMPATIBILITY ONLY、禁止worker package/task emission，不能机械挪成此次新源码/研究统一标准；false legacy也不能宣称新冻结标准已采用。

**最小修正交原Cloud作者：** 在新scope successor明确绑定本批实际标准的schema/scope、Root/目标manifest/四source identities及真实冻结时点；区分原签署消费者的legacy或V9-R2分支，拒绝“无适用标准却宣称新冻结标准”以及scope/标准/目标错配。不能改历史兼容合同、Root或倒造标准冻结时刻。若原消费者只支持legacy，此模式如实标legacy，当前本批标准的采用须由适用的有源检查/manifest绑定说明，不冒称原兼容分支已验证。标准何时冻结依其真实合同，不强造未来acceptance先有或回填为早于既有源码构造。

**[P2 applicability / 当前禁止资格背书] 固定旧R3 pins必须前向重绑定。** cost_review_scope.py:16-20仍固定supply534c984c...以及pubf573014b.../cashflow50fa8bb8.../contracte7fa0d4f...；load_scope:51-56、prepared_request及send边界拒绝源漂移，decision:140-144也锁这些hash。因此它只针对该旧集合，不是Main已实际Hub通过的R4 payload63ae32bf18a75ac43de497c05655c2d810c2b065及其后续material资格。本报告不把R4继续叫当前FAILED；旧R3 canonical_claim反例仍是其旧记录。等原Cloud源修复冻结后按**实际四source/材料/manifest/标准**更新scope及adjacent pins，不重用旧付费review当新source接受。新hash尚未在本审读到，不编造。

## reviewer_permission不是新不存在的签发门

qf_existing_hermes_acceptor_qualification_v1是此适配器的**有源资格载体格式**，不是原stock consumer自动输出的同名grant。可由Main/原有权集成者把当前有效Root V9-R1（Main提供30efd540...）、真实Owner100完整任务授权、原Hermes角色/runtime/resource事实及实际原consumer核验回据确定性绑定到目标manifest和任务期限。原格式没有要求其authority record必须是未来目标签署，也没有要求新平台issuer；不能把本批target acceptance/p0-p1-p2完成作为prepare资格前置。

但不能用Builder自行写independent=true、存在一个hash文件或claim成功来填实资格。原record/verifier的真实角色/Root/任务/范围需由原合法消费者/操作者确认并保全；当前load_scope的读hash不是该核验。Owner100提供工程独审授权，不自动产生策略/机器grant。原Root角色权限可用与“V9-R2历史标准不适用本批”并不矛盾。本审未签、未读取密钥，也不代Main构造生产carrier。

## 可复用机制及限制

已源码核：prepare不创建SDK/send预约，完整四源及evidence进private prompt，262144B请求硬限；CLI固定state/adjacent source；独审stage16384 total output/2228224micro-CNY，复用同完整任务/原共享账，无授未用五次容量。原原生入口依旧0tool/单iteration/0retry、nonstream；Provider stop与SDK final content hash匹配才形成非acceptance capture。未以本次未跑测试背书完整financial/wire行为；旧R4/4R30实际核验由Main原证据复用。

源码可见每个review物理边界的scope/request再核与原ledger reservation，独占stage/attempt/consume intent防隐式重放，UNKNOWN风险保留，不从本地退出推断Provider停计费。formal consume是另一步，只调用固定原signer及Registry、读回存储签署和匹配Registry行，不在模块生成HMAC。部分signer/Registry失败保全HELD/UNKNOWN和独占intent；不会自动二次支出或自动重签。实际操作绝不能在本审执行。

**限定结论：可复用机制的静态设计可继续准备；当前固定R5不授真实paid执行/正式资格/签署GO。** 优先修本批标准与permission原核验语义边界、重绑定当前R4/material源，随后只核该明确delta；不等待Cloud app-server恢复来完成本次源码窄核，也不扩大成全资格总审。

核过cost_review_scope.py全文、native_cost_review.py全文、native_governance_shared.py全文、task_authority.py全文；shared_peak_send原Provider读回/final-hash判定及review调用点；task_ledger/ledger_recovery新增stage/continuation调用点；原signer review_controls及Registry project格式。未运行原signer/keys、未全扫原Registry/项目/历史账。全部本审写入限cost-review-r5-independent-review。
