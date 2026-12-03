# r57 粗→细筛源码急审：BY硬门已证，现役合格规则被挡未证

## 结论

**确有真实BY交接门，位置在 `tools/run_research_block.py` 的handoff与导出调用方；不是 `alpha_factory.py` 里的survives_fdr字段本身。** 已用当前源的原函数做无文件写入合成复算：成本后best=+1、p=0.0001，加入100个家族的全局BY分母后handoff.current为空；仅这一家族的控制为1条。证明“细筛前硬筛选”，**不证明当前已有正式前视、递归均PASS的S24实盘合格规则被挡**。

Main [2330原帖](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7373370290)的257,758/196/42标记，只证对应计数与已投递状态。当前满足“成本正、来源完整、未投递、与旧科学指纹不同”的具体候选数、正式前视/递归结果、加载代码/参数与首断，仍需Main原账核；不能由高题量或空槽代替。

## 源码身份与S24判据

本轮main：`739d5800c535570402d8f4c8f6ed92b3207fce7e`。提供的funnel_source副本各多一个末尾换行；仅在内存去这一字符后，Git blob核同下列当前主分支原件，正文行号不变。

|文件|当前blob|
|---|---|
|tools/vec_panel_screen.py|a32b80be3fdc731d7c2b2ed55290c3ba68e67287|
|tools/alpha_factory.py|f7b5282f2d44d3e37b25173dedea701d178d9f65|
|producer/generated_history_supply.py|38f1ea24b19599226177f4d978145e4f6849a78b|
|core/producer/research_generator.py|7b988830d3c4769c627e0ff1084ea635357a0cb8|
|tools/run_research_block.py（真实调用方）|762d617559210e7b8fe41ec59256171a450a3054|
|producer/macos_resident_host.py（真实交接消费者）|1e34d8a28456ecb816f51fb59607e93ded5f53fc|
|tools/research_batch.py（实际BY函数）|3aac949f955825f61f1e10b83651f01fe746c1c5|

[S24当前原文](https://github.com/aba415319ming/quant-fabric/blob/739d5800c535570402d8f4c8f6ed92b3207fce7e/SOP.md)首款是开发窗双倍手续费、资金费后净正，前视及递归通过，可在留出确认前受保护开发签包；不加码、不算经济资格。适用多重检验、30笔/七段及14天净正前向写在经济晋级/加码款，14天明确不管初次入场。故不能把全局BY或“经济资格”当所有开发细筛唯一出口，也不能把粗筛净正直接当S24已合格。

## 精确函数与性质

|入口|源码事实|性质/判断|
|---|---|---|
|vec_panel_screen.family_verdict_details/bounded_verdict，L556–593|计算BEATS/NOT/UNKNOWN及p界；incomplete_null_evidence L564–572写excludes_promotion|此模块本身没有细筛派发。统计标签/边界，不是从本文件直接下单或签包的门。|
|alpha_factory.factory，L1230–1249、1264–1280|相关性大于rho_max标REDUNDANT，仍留row但不入family坐标；BY写survives_fdr；effective_ids只要NEW/COMPLETE且family非UNKNOWN，不要求survives_fdr|相关性代表选择不是严格同一试验去重，可能排除相关但净额更高的row；需评价误杀，不冒S24资格。BY在此仅字段。|
|run_research_block.by_survivors/handoff_of，L654–676|全局每个screened家族（含缺p者）计m，B.bh(...,'by')选集；current仅选集且每块只取best|**真出口门**。不是“只是排序”。同块其余成本正坐标也没有自动出口。|
|run_research_block.current_handoff/export_fine_book，L685–698、1306–1309|重算当前BY成员；请求question不在current即抛fine_question_outside_current_handoff|即使旧记录曾入survivors.jsonl，后来退出当前BY也被拒。来源/指纹校验是必要边界；BY成员资格是另一项可改方法，不能混删校验。|
|macos_resident_host相应细筛分支，L650–652、667–681|投递前再次确认在handoff；只遍历handoff中未有投递标记的expr，按p取min，再调用--fine-export；粗筛child未结束时L667先return|证实上述门有交接消费者。42项均有标记时自然无新任务；不能只重复投这42项。child阻等待时长须现场时间线，不从源码猜97%原因。|
|run_research_block.allocation_pool，L939–965|family_beats/by_survivor影响资源排名；默认family_beats不改变handoff|纯排序支路；只改steer-on解不了BY出口。|
|generated_history_supply._screen_calculate/_evaluate_block，L937、1041；_coarse_fine_plan L1810|笔数小于campaign minimum_trades先INSUFFICIENT，即使净正；只有ADVANCE且过同笔数线入fine|第二条native路径有真实笔数门，无BY。minimum_trades的当前实载值UNKNOWN；research_generator L28的30只是示例，不可冒现场值。按S24首款，它不是初次实盘明列条件。|
|generated_history_supply._coarse_fine_handoff L1840–1860；_automatic_handoff L2081–2201|非automatic等scope结清后nsmallest(maximum_survivors)；automatic按已完块流转、块内净额排序、全声明/分profile额度用一次，既有配方不再消耗名额|容量与代表选择，不是经济资格；当前额度是否已耗尽UNKNOWN。若已耗尽仍空槽，需重分配原声明的容量，而非改试验身份凑新增。|
|research_generator._trial_id L389–393、生成循环L778–783；generated_history_supply._coarse_register_fine L1819–1838|选择配额不进科学试验ID；已登记科学配方返回EXISTING/RECIPE_EXISTS|正确去重。旧READY已登记不应靠改名重跑；需新机制/参数/实际输入指纹及原资格与失败链。|

## 最小合成反例（已复算PASS）

从当前原源提取并执行 `research_batch.bh` 和 `run_research_block` 的 `decode_log/family_test_id/screened/select_family_result/family_results/by_survivors/survivor_row/handoff_of`；合成输入在内存，未写源码、未开原账或现场。序列化/摘要绑定使用本地纯函数；没有运行正式收据或签包的全套校验。

- 家族A：DONE、best.net_usdt=+1、p=0.0001；其余99家族DONE、p=1，各自科学spec不同。
- m=100时BY首位阈值 `0.05/(100*H100)=0.00009638781798698003`，低于9999抽样时最小p=0.0001；无更晚排序位可通过，实际 `handoff.current=[]`。
- 仅A的合成控制m=1，current有1条且best仍+1。此控制只是证明门的因果作用，不建议删失败分母。
- 因出口L1307从空current取question，L1309必拒。正式前视/递归、真实费率、实际存在的同类正候选均未由此证明。
- native另一可复放输入：minimum_trades=30、29笔、exact_net=+1，L1041判INSUFFICIENT，L1810不能交fine。代码分支确定；本轮未运行其SDK，不冒现场已发生。

## 交Main原审2/10的最短差额

**BY继续作为统计/经济置信标记和可复用排序依据；另让成本正、来源完整、科学机制或实际指纹不同的DEV-only候选沿原队列进入细筛/因果检查，不把全局BY作为唯一出口。** 正式前视/递归、成本、原生产审查与S24签包条件继续由原消费者完成；未达经济资格不加码。保全全部试验/失败与BY分母，不回写旧结论，不改名重跑，不硬Top-N或每日固定数。

Main先用当前日志做一个最小判别：从同一冻结prefix找一条COMPLETE、完整成本后正、未投递且非同科学配方、未入BY的原question；核其原row/输入/费用，向现有export入口只读预检至拒绝位置，记具体ID和原因。找到才有“现成开发候选被门挡”的实证；找不到就报0/UNKNOWN，继续外部新题，不用高题量代资格。

更快粒度：原生automatic已有“每个已完成块立刻交接”（L2143–2144、3293–3294），可复用；普通路径等scope结清不应泛化到新DEV流。新增出口优先消费**已持久完成的具体坐标/原收据**，与BY后续统计并行，不等全部家族或整轮完；仍保原输入冻结、去重、原子收件和实际消费者读回。若要缩到块内成员，现L1719–1724要求完整块收口，不能未经同等证据便读未封口文件；本轮不急写新合同或无消费者旁路。

唯一现场待补：当前实际加载版本/调用参数，42个标记所绑定的handoff与收据，current中剩余新question及BY外成本正分母，native minimum_trades/maximum_survivors及已用额度。这些交Main原项，不抢Main/867施工，不发帖。

