# 有效期与接替独立审查交付

## 结果
独立冻结在 expiry_independent.md（SHA256 8cb4b697836eb64765398dc3ce010569450c2bdc7ddfdc869f2a2e388e6885af）；之后才读取 Claude 两条原评论。
冻结 main bf49c2d0289faf9b133043571f0c9f0e344c8a52；#1064观察头7f2d6eb156bd209ad3b5b56789a1e87f10df3c45，仍draft/open。
21/21原函数最小反例通过；没有签包、下单、部署或GitHub发帖。当前5143完整签包、准入、实际加载配置未取得，具体时相与截止仍UNKNOWN。

## 三种期限：实际定义和默认值

|层次|原件与默认值|它限制什么|
|---|---|---|
|通用包|producer/manifest_v1.schema.json：expires_at必填、无default；producer/package_v1.py::build只收metadata；core/producer/pack_new.py::publish_frozen为generated+30d，再min(not_after)|签包可接收/新开时段；不是所有策略7d|
|开发包|core/producer/pack_new.py::_development_inputs读Mini root/freeze/development/<request_sha256>.json，schema=qf.native.development-package.v1，必填not_after；publish_development_sample把它原样传publish_frozen|若5143是DEVELOPMENT，实际7d应追该request原件；代码无统一7d default|
|准入|freqtrade_consumer.py::_publish_live_first：HOLDOUT/DEVELOPMENT取包截止，PROBE取min(包,plan.end)；_live_renewal_receipt取min(包,checkpoint截止)|资格与来源有效范围；receipt可比包更早结束|
|模型|freqai_research.py::render默认retrain_hours=1，expiration_hours=max(2,2*retrain)=2h；forward_paper_prepare.py::_checkpoint读实际配置，trained_timestamp+expiration_hours|特定FreqAI分支的已训练checkpoint；不能套用所有固定规则|
|新开实际门禁|execution_environment.py::entry_deadline=min(包expiry,LIVE准入valid_until)|新鲜control不能延长已过期包或资格|
|换包时钟|native_test_rotation.py::due：有仓/普通挂单不换；空仓后包到期、三笔已平、或最后有效成交/加载起72h可换；首单币→多币有特例；签名收口另有通路|它与有效期不是同一层|

## 对Claude两条评论逐项裁决

原评论：
- https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7381709022
- https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7381725347

|Claude判断/要求|独立裁决|反例、缺证或更快方案|
|---|---|---|
|5143入场只有12/10 10/11/12，准入13时截止|等待签包原件核准|Main2342—2345证实作者回报的切换/23:00零信号，不含上述完整规则。一次零信号不能推出下一周所有时相；需要strategy.py、params/config、manifest、准入字节。|
|这个包只有一个入场窗|条件性成立|若所引三点及截止经原件核实，则其有效期内只有该窗；尚不能把此条件当本轮独立已证事实。|
|每个周频包都这样；包与准入约7天|全称不成立，默认值说法有反例|通用发布默认30天；开发包not_after外给。必须指出具体request，而不是把这个包的7d推广成所有包。|
|13时之后一定停新开一周|过度确定|到期停相关新开成立；停多久取决于实际旧仓退出、已准入后继、72h/签名接替、故障与真实加载。不能由一个expiry推成必停一周。|
|固定规则不需按模型重训寿命管理|同意分类，但不等于所有时效可撤|Ridge绝对模型寿命不直接适用于固定规则。固定规则仍需独立包/准入截止和成本、输入、执行条件的原证；可以更长有效期，但应绑定可覆盖的决策窗与再验条件。|
|改成至少2周期+相位|可做候选，未证最优参数|至少要把实际闭合行情、入场日历、计划持有、准入min截止一起算。SOP目标是连续有效供给，不是固定追求某一包寿命；应比较较长期限与提前新供给的总成本/失配概率。|
|#1064必须上线才避免首断|不作为唯一前置|当前head只有规则输入/发布/校验，实际求值→净目标→订单/费用未闭。空仓时可用既有路径及合格后继先解决供给，避免把完整带仓架构当空仓接替前置。|
|若#1064赶不上，12/10 13时再签名收口|更早方案优先|在目前仍空仓阶段备好合格且覆盖后续决策窗的后继，用原签名空仓接替，或72h自然接替；这样不必先入场再按小时强制退出。需实时确认仍平且无未决、后继合格，不能只凭现在摘要。|
|同规则自动续签新准入|需分两类|已有RENEWAL仅接Ridge且HOLDOUT/RENEWAL前身、真新fit同寿命；DEVELOPMENT/PROBE明确拒。开发固定规则需要新开发request/新包/原准入通路，可复用未变同版证据，不倒写原包/原回执时间。|
|短周期成本撤回、反馈留存、#1065合入|本切片不新增结论|成本/反馈由另席原件核；不能仅因Claude自撤回就标我已复算。旧包必要反馈和ACK消费者未迁出前须保，但不因此扩大到所有冗余文件永久保留。|

## 更快且更小的缺陷修正候选

原件已复现：EntryGuard用较早准入截止；native_test_rotation.consider在约733与827行两次due调用却仅用record.expires_at。
构造：包未来1h、准入现在到期、加载才1h、0仓0挂单0闭合交易。
- EntryGuard.allow：前1s PASS，准入等于now即entry_control_closed，尽管control仍新鲜有效。
- due(...package expiry)：None；due(...entry_deadline(record))：EXPIRED_PACKAGE_FLAT。
- 加入持仓或开放订单：两者仍None，不触发强平/切换。

候选补丁entry_deadline_candidate.patch仅一import+两处LIVE传参；未修改共享源码、未提交、未部署。DRYRUN仍沿原参数。补丁语法已验；完整监管器/SQLite切换/现场加载未验。建议交原施工者合并进原项并用原snapshot做整链回归，不另起生产写者。若5143包与准入截止相同，则此反例不影响它。

## 无需等12/10的现有接替路径

native_test_rotation.py::due在72h前1秒返回None，恰72h空仓无挂单返回NO_FILL_72_HOURS。持仓或挂单仍None。
若Main所报12/03 22:37 JST为实际clock、之后持续零成交，时点约12/06 22:37 JST；实际native_rotation_clock.json/loaded_runtime.json及已填订单时间才是准绳，有新成交时后移。
这不是“空仓即自动换包”。现役若为30币，也不会走first_multi单币特例。

更早可走已有签名空仓接替：live_retirement_v1.verify_retirement校验原写者、合格PREPARED后继及其准入/账户/策略范围；它没有“必须有持仓”的要求；producer/live_retirement_signer_v1要求签署时execute_at仍在未来；到时consider只有确认平仓无普通挂单才置SIGNED_RETIREMENT_FLAT。本轮仅源码核此路径，没有制造签名或现场切换。

建议承接顺序：
1. Main读回5143原签包/准入，确定真实决策时相、包/准入/模型三类截止以及当前是否仍平。
2. 原签包方在现有身份和S24条件下备好覆盖后续决策窗的有效后继；当前开发包不能直接拿RENEWAL专路延寿。
3. 合格后继可用且实时空仓无未决时，优先原签名空仓接替；否则已有72h或到期空仓路径。没有合格后继时不得冒接替已就绪。
4. #1064持续完成带仓规则求值与净目标、原单恢复、费用归属；它解决后续更广的在仓迁移，与上面空仓供给并行。

## 实验与复跑

portable脚本：expiry_probe.py；portable结果：expiry_probe_results_portable.json，21/21。
独立阅读阶段原17项结果：expiry_probe_results_independent.json，其SHA256仍为eb9353ccb918775fe5ddab65b73537a2da50b7b20013cb059ef1bdabd4df52b6。
命令：python expiry_probe.py --repo-root /path/to/bf49c2d-checkout --output /path/to/expiry_results.json
需要Python及pandas；脚本启动核7个关键原文件SHA256，版本不符即退出。仅抽取原函数/原策略class body、synthetic时钟和隔离临时control，无真实签名/SDK/网络/订单。不能将21/21当完整#1064生产通过。
源码出处统一前缀：https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/

## 缺件与验点

必须补5143完整digest、manifest/zip四文件、runs.record/input binding、live_entry_receipts/<digest>.json；其独立freeze/evaluation/registration及development request not_after；实际加载/动态gate/rotation_clock原件。若有模型，再要native注册表+导出+配置+metadata。
下一验点是将Main返回原件的签名/摘要/版本与本表核同，并按真实有效deadline算未来两个入场窗和所需供给。该原件请求由根席承接，不需要明山本人再授权。

