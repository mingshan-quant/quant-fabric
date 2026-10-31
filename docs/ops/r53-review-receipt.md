# R53原生审查回执门禁（A2候选，尚未激活）

本检查器核对代码审查原件及当前发布范围，不调用模型或修改业务状态。此为工程完整性门禁，不是Claude平台签名/密码学认证或不可绕过平台保护。Main仍保完整原生stream与完整prompt在Mini受控目录，Git不收thinking、prompt或原流。

## 对象与阶段

snapshot读取可信外部base和被审commit：所有tracked成员（包括未改配置）逐blob SHA256后只存一个canonical根digest/数量；详细map仅base..reviewed全部改动的before/after与声明依赖。legacy无marker历史模式自动取存在的AGENTS/SOP/ROLES/PIPELINE/ENTRY索引；新三档snapshot显式加--review-tiers --render-format v2，仅自动取前四项，不以ENTRY索引作为现役入口依赖。不按敏感文件最后commit取范围。

同次目录docs/reviews/r53/<id>/只从被审source树中豁免六个精确数据文件：INPUT_SOURCES.json、process.json、native-init.json、native-result-meta.json、final.md、review-receipt.json；没有目录通配忽略。verify前六件必须先提交到当前HEAD，逐件读取git show原字节并与本机文件核同；仅untracked、只进index未提交、或dirty proof均拒绝。任何新生产/治理文件甚至放进此目录都拒绝。proof-only后续commit不改变subject digest；reviewed_commit必须是当前head祖先，当前完整根digest与全部base..HEAD差额重核。真实base必须由CI事件/可信发布调用端提供，不能取receipt自报base。

默认v1 render只把全部变更before/after＋声明/相关规则依赖完整字节帧放进本机私有输入，不让全仓源码进模型。CI只算全tree根digest，不声称看过私有prompt。二进制改动暂failclosed，需要另立有实际审查语义的合同；不静默漏掉。

v2须在snapshot显式--render-format v2，subject使用qf.r53.native-review-subject.v2及固定render_format，canonical hash同时绑定格式。私有输入含完整changed AFTER、完整声明依赖和每个changed路径的完整Git unified diff；before/after hash、字节数、Git mode及存在性仍逐件绑定。AFTER与diff可无损还原BEFORE，不省略整个base..reviewed差额。changed依赖的同一AFTER仅出现一次。NUL或非UTF8拒绝，不用binary摘要替代原内容；旧v1 renderer字节语义保持不变。

v2 diff只读已核Git对象：禁replace、外部diff/textconv、颜色和rename推断，固定literal pathspec、完整index、myers、三行context及输出前缀/符号；清GIT_DIFF_OPTS。仅去掉@@行坐标后的可选函数标题，保所有hunk坐标及context/新增/删除/EOF原字节；这不是逐字节原Git stdout，原stdout另留受控审查原件。生产不apply补丁；隔离测试反向apply后核原bytes/mode/存在性。Git版本留在原测试证据，工具变化导致exact render不同即拒绝，不回退成摘要。extract及verify-release均重算exact render、核完整stdin SHA；v2完整prompt超过200000B拒绝，预算包括指导和原始日志。未变模块复用或接口覆盖另需明确协议，本版不缩小scope。

Main原生Claude输入必须含render出的精确subject与字节帧。原生final的第一非空行须为`# Verdict: **GO**`（允许同义井号级别），末尾单独回：

```
INPUT_SOURCES.json SHA256: <真实subject canonical SHA256>
Blockers: 0
```

不可Main手工给旧final加这两行；旧审查不自动追认。extract从原stream只取唯一system/init和末尾唯一result，保result原始final UTF8文本与机器metadata（usage思考token计数不等于thinking正文），核session/model/modelUsage、tools/MCP空、dontAsk、无API key来源、完成无错、实际CLI请求effort。规则与明确白名单研究逻辑为Sonnet5.5/medium，执行、身份、版本采用、恢复及未列举代码默认Opus5.5/high；混合取实际最高，Main可升级不能降级。纯声明无消费者的已核边界才可CI_ONLY，不以文件扩展名断言没有消费者。真实内部effort没有独立平台回执，输出明确只是CLI requested effort＋init per-turn active，不冒平台attested。

Git过程receipt保存stdin/私有原流SHA与bytes、原生init/result/final链接；原流与prompt不上传。CI校这组small证据、当前source/config/artifact bytes，不冒CI已读取私有流；本机发布必须同一checker的verify-release，另提供私有prompt/stream重核完整帧、原生事件和raw final，并保回证。每件Git证据上限50000B；原stream上限64MiB、prompt16MiB只是本机读取边界，不进入Git。

若声明artifact_entries，CI及发布都必须有当前实际artifact_root，逐字节核精确成员集合；缺字节/多成员/错hash拒绝。没有artifacts只证明source scope，不冒构建产物或现场采用。workflow建议是source-only入口：有artifact声明而未供给实际build输出会failclosed，必须在可信既有流水线增加数据输出交接后才可采用；不新造上传桥，也不执行PR构建代码。

## 外部冻结与bootstrap

extract/verify均要求调用端传入独立冻结checker SHA；不得从当前PR/receipt取期望值自证GO。workflow建议用只读pull_request_target（基于已合入base workflow），只checkout读取PR内容，不执行PR源码/测试/脚本。唯一执行的checker从外部固定CONTROL_COMMIT取blob并与Repo variable的SHA核同，两个变量由Main先按独立冻结Opus高审对象配置，不能由PR自行修改。Python/actions用现有固定pins。

新workflow在合并前不会作为target workflow执行；不能说新分支已经生效。A2由外部已审控制bootstrap：先真实Opus/high与本机verify-release，通过后将两个control变量切到已审checker并双读回，再合并新workflow；候选checker兼容旧verify入口。合并后再绑定实际可达Main/tag并核CI分级与固定pin。没有新认证服务、新密钥或新平台签名。即使如此，能改base workflow/Repo变量/关闭required check的授权管理员仍可绕，受Main唯一治理与审查约束，非密码学防绕。

历史v2 bootstrap曾沿旧acacf控制完成（不是本A2当前发布顺序）：旧v1完整render在200000B内审候选，新gate此时只作数据/隔离测试对象；原生Opus/high后由旧控制extract并过旧CI，实际main仍用旧控制verify-release，再切换现有CONTROL_REF/CHECKER_SHA变量并读回。不得由新gate自证采用。可信runner只import旧冻结控制，不import候选gate；子Python显式-B防导入cache。控制变量不从PR或receipt取期望，不新增授权入口。

旧六件不修改、不重签。新verifier先核当前外部self-pin；仅v1另外接受唯一固定旧extractor acacf9fda42dd9aa3562f3409d47cd3151ad9a3cf3767b9b8d27719137e48733，来源9dc8de33b7e277fdf49ec00366102054e0084387；不是任意CLI白名单。无marker的历史v2另兼容唯一固定fce extractor；新marker v2只接受当前pin。新extract只写当前pin且载荷均限200000B；历史v1私有验证不追溯加限。两路仍完整跑native、身份/argv/effort、source_unchanged、alltracked树、六件和私有原件检查；旧false、伪final或dirty不获豁免。原v1私有prompt逐字节兼容由旧控制生成的隔离原件回归验证，不把旧GO当新差额GO。

源与配置依赖仅在受审Git/artifact scope内；活机器未入Git的配置、秘密、Owner平台会话身份不能被此CI神奇认证。它们的来源hash/适用授权仍须Main原生输入与现场回证，不把工程门禁冒部署/真钱许可。

## 已提交的工程映射（启用与部署另验）

- review_receipt_gate.py → tools/r53_review_receipt_gate.py
- test_review_receipt_gate.py → tests/test_r53_review_receipt_gate.py
- DESIGN.md → docs/ops/r53-review-receipt.md
- 新增.github/workflows/r53-review-receipt.yml，entry-contract同时运行当前门禁测试；ROLES原文不改。
- docs/ops/r53-review-pointer.json由Main在审前创建真实receipt_dir并入被审source，故指针也受根digest和diff审查；不是豁免文件。

本A2至多7源码/依赖路径＋6small证据；原单件/根导航/总路径预算均不放宽，实际PR还须总预算核。本合同描述源码候选；实际生效须原生审查GO、发布、固定控制变量及回读，不能从文件存在推断采用。

风险前缀只是待审政策下限，不能机械证明业务实际风险分类已完整；Main仍须按实际资金/账户/身份/订单/密钥等影响在审前升级风险。不得把声明ordinary当降低已知高风险的依据，具体分类表也属首次Opus冻结对象。


## r1来源收口（候选，未独审/采用）

原生init与result都必须fast_mode_state=off；每个modelUsage条目必须provider=firstParty且canonicalModel与受审风险对应的完整model相同，不接受空条目。过程记录明确fast_mode_disabled=true、api_fallback=false、credential_copies=false。这些是原生metadata及工程过程约束，不声称平台密码学证明。

新增必需本机私有输入--auth-status，取同次原生claude auth status的未修改原始JSON。extract和verify-release都核其完整原字节SHA256与process.auth_status_snapshot一致；只把source、SHA及loggedIn/authMethod/apiProvider/subscriptionType四个公共字段带入Git。要求claude.ai、firstParty、已登录且订阅pro/max/team/enterprise；本轮实收来源是pro。CLI 2.1.308的auth status不提供apiKeySource；不补造该字段，原生init必须独立明确无API key来源。若auth status实际带该字段且为API来源，亦拒绝。原始auth快照不进入六件Git证据，不复制邮件、组织或凭证。CI只能核所保存安全字段与引用hash，不会取得/认证私有auth快照；本机发布另核原字节。此层仍是工程来源声明，不冒Claude平台签名或当前登录身份无法伪造。

verify-release新增--auth-status，三份私有输入(prompt/stream/auth-status)缺一拒绝。原生final与metadata从stream原样提取，不能为旧审查补字段或补footer。原r1的25项和本轮实际测试日志分别保留；不能把历史通过冒作修改后通过，采用前核本次固定源的真实回执。

## 实际调用与发布范围

argv只接受固定只读CLI flags与枚举值，指令仅走stdin；不允许位置指令、bare、fallback、MCP自定义配置、settings或扩目录。safe-mode、restricted、tools空、strict-mcp及空setting-sources禁用定制，原生init仍须独立核tools/MCP空与无API来源；Fast与firstParty在原生init/result再核。外层sandbox仅允许与init.cwd相同目录的固定sandbox-profile.sb，不复制任意启动参数；过程回执拒绝未知字段。使用该外层时capture必须先计算并记录process.sandbox_profile_sha256，运行后核原文件未变；extract读取该私有原文件再次核hash，CI只核hash存在且为64位小写十六进制，verify-release按原argv路径读实际文件核同。profile及其正文留本机，不增加第七件Git证据；未使用sandbox外层不得声称此hash绑定。

Git读取统一禁replace引用，并逐blob核Git对象SHA-1及内容SHA256；verify-release必须在实际打tag/采用的main提交上运行，HEAD须等于调用端指定head。PR检查还核base等于当前main tip；Main合并前重核base，合并后对真实树再次执行同一发布检查。只允许保留reviewed_commit祖先关系的merge commit或fast-forward，禁止squash/rebase合并；若改写历史须重新取得针对新对象的原生审查，不能改旧回执。source-only回执不证明构建产物或现场已加载。

默认未列举源码、执行/适配/运行/部署/治理及门禁测试为high；少数已列明研究/看板/规则工具允许medium，完整表以checker常量为准。HISTORY与现役规则导航至少medium；嵌套agent/skill、requirements与受保护前缀大小写别名high。删除降为CI_ONLY只准ordinary声明源且剩余树无可见消费者/动态发现；high绝不降档。仓外消费者不可见，真实树不确定即保守拒免审。

R6精确例外：固定docs/ops/r53-review-pointer.json仅在其reviewed after实际Git字节恰等于canon({receipt_dir:本subject.receipt_dir})且为普通100644文件时，不由pointer路径单独提升风险。它仍在完整source tree/diff内；错目录、额外键、非canonical字节、删除或其他高风险改动均不获豁免。README+合法pointer可ordinary，producer+pointer仍high，Main仍按真实影响升级。源帧拒绝任何行首<<<并展示实际Git mode，不可伪造证据帧。

## A2新CI入口（本修订候选；未声称控制变量或CI已激活）

verify-tiers先核self-pin、实际base/head、完整head大小写折叠路径与目录碰撞、隐藏index/dirty/untracked，再分类。新增路径与head中未改文件碰撞也拒绝；Mac测试用真实Git index/blob/tree plumbing构造，不跳测。CI_ONLY是真实无模型/无六件分支，只证明本次源码分类，不授产物/运行/资金权限；medium/high仍完整核六件/native/来源/模型最高档，不能只给分类结论。

新CI入口只接受带精确tier_policy的新捕获；无marker仅准HISTORICAL_TIER_SUBJECTS内20个已逐schema/dir/reviewed/base核定的精确INPUT_SOURCES SHA（19历史＋A1）。这不是免native/source等检查；测试夹具只mock membership，不进入生产表。旧verify/verify-release继续核历史恢复，不受此新CI准入限制。新捕获未带marker即使六件真实，也不得借旧legacy通道进入新CI。

r53-review-receipt仅运行外部CONTROL_REF/SHA核同checker的verify-tiers，不运行PR脚本或指针内命令；entry-contract保新旧断言真实normal/O执行。两工作流的触发/权限/命令/pin结构有正负断言。候选实现未包含候选digest复用、无关Main变化免审、远程asset或任意URL加载；这些仍待后续独立真实差额，不以A1/A2 GO拼合放行。
