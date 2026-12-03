# S24外等待、签包与第二细筛槽：原件审计

## 结果与范围

- **结论：开发最小额与经济晋级已在核心Hub资格代码分开；当前真正要拆的是开发样本签名前的影子启动依赖、无消费者的分析等待，以及固定日历加码文字。** 30秒调度、自然标签成熟、未知订单/回执恢复及新鲜度检查应分别记账，不能全算人为等待。
- 用户本轮明确“合格即最小实盘；加码按真实扣费实绩收缩、不按固定天数；账户回撤熔断不变”。这是已生效的目标/授权变更，规则与实现应按其修订，无需再向用户要同一授权。Claude的“开发MDD×2折USDT”只是一种待验证预算起点，不能提升为用户指定常数。
- 冻结提交：`9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`。先读AGENTS/SOP/ROLES/GPT_REVIEW与原代码并写INDEPENDENT_FREEZE.md，然后才读#233评论7387627708、#949评论7387619177。未接现场、未交易、未留言、未修改Main共享文件。
- 35份取回代码/PIPELINE及5份入口/策略源码均核到与冻结Git tree相同blob SHA；见SOURCE_MANIFEST.json、ENTRY_MANIFEST.json。下面的函数/行号均指该提交；现场加载版本、资源读数、队列数和整链时延仍待Main原件，不能由Git推成现场事实。

## 一、签包至最小额：逐项等待与最小改法

| 原件、函数、条件 | 防何故障／适用范围 | 可否移除 | 最小改法与核验 |
|---|---|---|---|
| SOP S24首款；`executor/live_first_entry_v1.py:214 verified_holdout_decision(kind=DEVELOPMENT)`；`core/producer/pack_new.py:641 _development_inputs` | 开发窗净额严格为gross−2×commission+signed funding>0；绑定同代码、同数据、同引擎、两项PASS，防拿毛收益、别候选结果或旧检查冒资格 | **保留**。这里没有14天、30笔、七段条件 | 继续走DEVELOPMENT专门出口，不绕回完整经济晋级。净正前无真实收益保证，入场后按预算量真费实绩 |
| `live_first_entry_v1._holdout_diagnostics:161`；`analysis_gate_v1._require_pass:646` | 验lookahead原CSV、实际信号>0、无bias；recursive原输出与每币绑定；防“进程exit 0即PASS”、空样本PASS、前视/预热依赖 | **保留**，用户明确保两项；可自动并行，不能直接改PASS | 原始行情重算的可执行策略上跑，绑定候选/评价器/数据/引擎。失败留原件，别阻无关候选 |
| `producer/historical_panel_strategy.py:62/66/94`；`freqai_historical_run.py:94 coarse_panel_inputs` | 细筛使用预先冻结decision tape且BACKTEST_ONLY；这保护其研究语义，**不代表可实盘信号已完成** | 不是审批门，不能删BACKTEST_ONLY把tape直接带live | 共用表达式信号计算形成新执行策略，按闭合行情重算；逐决策一致性核验后，两项分析自动进原开发签包。此项与Main现包最小实盘并行 |
| `core/producer/analysis_gate_v1.py:15 AnalysisEvidenceRequired`；`loop.py:281–291 iteration` | 无分析原件则保留unsigned结果，避免误签；代码说明仅helper能显式恢复RESULT_READY，consumer不重试 | **资格检查保留，漏接自动消费者须修** | 已登记候选的双费净正结果落账后，幂等登记两项分析任务；两项PASS事件恢复原任务，进同版开发签包；原始结果不改。缺分析与分析失败分开，不用反复签包重试代分析 |
| `node_runtime_v1._inside_worker:793–824`；`analysis_gate_v1.select_pending_configured_test:67` | 老H9/执行多币/部分configured候选已有自动分析分支；configured选择器排除research_panel与reviewed development queue | **不能声称全仓没有自动分析**；缺口在新开发面板链 | 只补fine-panel消费者；复用已有同候选分析原件，不给所有研究批加新审批，不强制所有经济分层跑完才两项检查 |
| `node_runtime_v1.native_signer_profile:1204–1240` | FT11独立开发配置目前只接受`development_paper_shadow:true,development_sample_sha256,paper_engine`三字段；验证已采用的启动/纸面运行契约 | **属于残留上线前依赖，可按新令拆除**。不是14天等待，但会让已过S24者等待影子起动 | 为新开发样本增加无shadow的二字段独立配置`{development_sample_sha256,paper_engine}`；仍钉引擎与RAM签名器。不能只调用prospective=False而不改launcher，否则启动会拒绝 |
| `refresh_hub_status.native_prepare_forward_paper:1076–1097` → `pack_new.publish_development_sample:762` → `publish_frozen:568` | 上项配置决定prospective=True；provider未返回即WAIT_SHADOW。签前再取Root影子控制，控制≤15秒有效且同包、同策略、对账PASS | **新合格开发包移出前置**。其防的是执行契约/启动偏差，并非盈利等待 | 上述二字段配置识别为standalone，传prospective=False；沿原开发证据+受保护Hub receipt。执行器改版的同构冒烟/实质代码审查复用同版，不把逐包影子起动当放行。旧shadow已签/未知签名恢复仍查原件，不删旧绑定、不换包ID重签 |
| `pack_new.publish_frozen`验RAM signer、原子冻结、outbox容量、签名时效；`development_sample_outbox:813` | 防签错身份、断电半包、重复未知投递、磁盘写满、过期补单 | **保留**，都不是人工批准 | 自动消费当前合法请求和同一outbox；同版失败只修真实首断。原请求recover_only及截止期限不重置 |
| `executor/live_ctl.holdout_receipt:199` → `freqtrade_consumer.publish_live_holdout:780/_publish_live_first:790` → `protected_first_entry:464` | 包内字节不得给自己发Hub独立资格回执；Root核独立托管原件、profile、live scope/有效期；防自证/包替换 | **保留独立程序信任边界，可自动发证**，没有要求每候选Owner点击 | Main把既有受保护publisher串入同版自动流水；资格条件全满足即发receipt。新评价代码或Hub改动按既有实质审查一次；同版逐候选不审。当前已核到CLI与publisher，未核到全自动调用自然回执，不报“已打通” |
| `pack_new.package:879`：老native路径默认30笔，configured selection为1笔 | 老TEST/H9签包的样本条件，不是DEVELOPMENT独立入口 | **不应反向套到首次开发最小额**；可保旧历史语义 | 新开发包直接使用publish_development_sample；不要把所有旧package()的30改成0，防污染旧身份/经济资格 |
| SOP总则4、ROLES“代码审查Claude”①②④ | 独立复核真钱/Hub变动及新评价代码，防施工者自签缺陷；同版评价器已审复用 | **保留实质差额审查，拆逐批重复审/等满24h** | 24h是处理检查点，不是最低等待；可用独立Codex替代Opus不可用；同版有效GO立即用。工程排队不应向Owner重新索授权 |

## 二、S24外的时间、数据和资源条件

| 原件与条件 | 防何故障／性质 | 决定与最小替代 |
|---|---|---|
| SOP S24两处“≥14天净正前向影子”，并与30笔/七段/L2/L4/五折/多重检验/Hub模拟串成加码条件 | 意在限制噪声/选择过拟合下放大；固定14天不直接证明成本后优势，且用户已明确改授权 | **删除固定天数作为加码条件**。经济“已证”标签仍须诚实；加码消费者改为真实扣费净实绩的收缩估计、相关性及策略损失预算，欠样更小权重，不按天等。30/七段等研究标签不得偷回加码硬门；若继续作为特定研究质量要求，明文限制适用消费 |
| `forward_paper_eligibility.read_plan:358,392,407`；`node_research_current.json:96` | 14天等号绑定原已注册TEST比较窗；WAIT_SAMPLE核原minimum_completed_paper_rounds；原配置<14完整日可UNKNOWN | **不是现开发live分支**。不可直接把旧冻结14改成0或延长旧窗口凑样。保旧试验结果/分母；新资金消费解除对它依赖，新方法另登记，并行观察 |
| PIPELINE §2：共同机会至少30、区间优势下界>ε | 只约束“已证胜”及经济替换，防小样本误宣胜；原文明确不约束首次最小额 | 保诚实比较口径，不给初次入场或收缩分配新增等待。小样本可低风险实测，结论为未证；按实际净贡献和预算决定配置，不冒显著胜出 |
| `native_test_rotation.due:51`：3平仓或72h无成交且flat | 原包轮换节奏；已到期先于3/72判断，首个多币及签退役另有直达分支。不是首次资格 | **无需等72h才能走已存在签退役/空仓接替**。用当前合格签包走原签名收口，保无仓/无未结单/对账。若需新通用“合格到达即优先接替”分支，作为调度实质差额；不强平、不反复替换同一run |
| `native_test_rotation.consider:754`、`live_ctl.on:320`、S37：06:30–07:30 JST硬窗口 | 原意应是避日报采集/发布；本切片未复取能支持整整一小时禁止的事故原件，代码也非按真实忙状态判断 | **提出拆固定钟点**。复用已有选择/发布锁及实际日报快照事务的互斥，具体事务在做才短等；业务管理不停。若拿不到真实资源冲突原件，没有理由把就绪合格包挡一小时 |
| `loop.native_resident:1000–1023`、`SideWork.start:88`：非PROGRESS及sidework每30秒 | 控制CPU/IO请求频率，有进展研究立即下一轮；属于程序时效 | 保有界poll；可用现进程事件唤醒消除结果落账后最多一个poll等待，不新建调度层。不能把30秒推为“必须30秒资格期” |
| `macos_resident_host.CoarseMonitor.defer_fine:597`：2^failures×interval，最多16×interval | 防同坏输出/暂时依赖失败密集重试；旧结果身份保留 | 保故障退避；新证据或依赖已修时在原身份下立即重试，未变故障才退避。Main同域“导出延迟”改动在审，交其原项核是否已经修复，不能并开第二写者 |
| `throughput.decide:90–95`：低档回升须3次安全采样，30% RAM、磁盘1.2倍、CPU差10 | 防临界压力振荡，是资源迟滞；不是盈利/资格等待 | 可同轮连续实时安全样本确认，不按天爬档。若本次代表负载证实硬界及业务延迟正常，可缩为直接按实时压力准入；保回退条件。与PIPELINE“不另造回升状态机”存在需要对齐差额 |
| `throughput.decide:97–175`；`history_policy:32` | 多子容器按实际HostConfig全额预算；active cohort用`floor((vm_free-parent_memory)/per_child)-active`，源码承认可二次计已占RAM | **可优化，但不可直接砍掉承诺**。先同步父/每子cgroup当前working-set与完整未使用承诺，或在原HostConfig真实收紧子上限并同步slot_policy，或扩VM。锁内算新额度并冻结身份；UNKNOWN不抵扣旧占用 |
| `native_history_host.slot_policy:266/_create:404`；`freqai_historical_run.prepare:1448/claim_slot:1403` | Host实际创建内存/CPU须等于调度声明；唯一原账槽claim；防声明低限额却创建高限额、重复在途 | 保等值及单写，不把QF_RESEARCH_HISTORY_SLOTS数字加到2就叫2槽可用。必须读回HostConfig/active/additional及实际第二次claim |
| `freqai_historical_run.execute:1651`：历史未知request/exit等inspect，单槽360s检查点；dual slot直接HostDispatched | 防未知create/start重做同试验、竞争原锁；是恢复状态，不是无故等待 | 保同IDinspect、不可超时换ID重跑；可确定未启动/已终态后原子结账立刻释放。第二槽不应被已知其他槽长任务独占原journal writer |
| S25/S26及`position_policy.native_plan/minimum_entry_quantity`、`live_ctl.on` | 单writer、实时账户/行情、交易所最小量网格、未知订单、资金可用、强平价在stop外；20s账户等TTL属于新鲜度 | **保留**。策略预算不能替代身份/去重/对账与未知订单处置；停新开不停止存量退出/撤单。不要把过时行情“多等到新数据”称审批 |
| 策略周界/相位、闭合K线、FreqAI标签成熟 | 周界是策略定义；闭合K线/可见标签防未来数据泄漏。两者不是同类等待 | 日/时决策作为新变体并行重测，过S24即进入同出口；不原地改旧冻结策略。未闭合K线或未来标签不能用预算“替代真实数据” |

## 三、按真实实绩加码的最小可执行合同

此项是AI在已给授权内的方法施工，不是新请示。应沿现position_policy与原账实现，不能仅在SOP改文字后声称已生效。

1. **每个策略/同源后继持久身份一份损失预算。** 首单前记录候选、证据版本、策略资本尺度、预算USDT、净损失口径和触发动作。旧亏损随真实策略连续性保留，换包/重启/小改名不归零。
2. **真实净实绩包含**真实成交佣金、资金费、与冻结参考价的执行偏差、未平仓盯市及撤单/未成交机会。实际已结与估计/缺失分列，账齐才能把正收益用于扩大；若缺失，只继续既有最小尺度或减配，不为等日历冻结其他合格候选。
3. **收缩按信息量而非日数。** 例如`mu_shrunk = w(information)*mu_observed`，样本越少/相关越高/搜索选择越多，w越低；可用冻结先验/风险惩罚控制起步。这个表达式是方法建议，参数须由当前可比结果定，不能宣称某个固定w或“30笔必充分”已被实测证明。配置由同一position_policy消费，不由AI临场挑买卖。
4. **加码受预算控制而非一次正数。** 真费净贡献和收缩估计改善才增加风险预算/权重；恶化先减、到事前损失预算停该策略新开，存量依原规则退出。账户历史权益高点与原回撤阈值保持原值，组合相关风险和在途承诺不得重复花预算。
5. **开发MDD×2仅是候选预算标尺。** 先按实际最小下单粒度、共同资本和费用映射；非线性取整/仓位重叠会使线性缩放不成立。MDD=0、极少样本或缺全路径时，不能得到0损失风险或无穷容忍；用已冻结的有限风险额度/stop损失与成本估计形成有效起步预算，明确它是工程选择，后续真费实绩收缩。
6. **最小可下单额也可能超剩余预算。** 此时合法动作是拒该新开并继续其他候选，不是削掉交易所过滤器或扩大账户授权。该阻点应显示“最小合法单的预估损失>剩余策略预算”，不显示“等14天”。
7. **不等方法整套长实验才能首入。** 初次仍是S24两项PASS+双费净正+最小单+既有账户控制；新预算合同按同构最小例证与实质差额独审接入。其复杂统计增强可继续并行，不把统计研究完成冒充首次资格前置。

现`position_policy.dynamic_policy/validate_policy`精确字段仅覆盖账户drawdown、信号TTL、并发、算法等，未包含上述策略级损失/实绩收缩合同；`native_plan`按信号、波动、止损分配。故这里是**待施工**，非已生效现场保护。代码新字段需同步protected profile、校验和实际消费，不能只给策略对象加属性。

## 四、第二细筛槽的具体执行边界

390MiB只能证明该次该负载的观测，未给出峰值采集范围、币数/时间跨度/策略类型、父/子边界，不能据此宣布512MiB足够所有细筛。也不能因此继续一律按4GiB永久闲置。

最小有界路线：

- 拿当前计划马上要跑的同类细筛，记录完整阶段peak memory、数据范围、并发组合、OOM事件及Hub/反馈/前向业务延迟；复用已完成原样本，不补无用演练。
- 若同类负载真实峰值和尾部余量支持较小child cap，改**实际**子容器Memory与`QF_RESEARCH_HISTORY_SLOTS`的memory_bytes一起钉版；声明值单改会被Host拒绝。
- 若当前完整承诺装不下两个容器，使用更大VM配置。宿主、VM、parent、child四层分报，扩VM不声称宿主凭空扩内存。
- 同一准入锁内扣尚未使用承诺，核`safe_concurrency`、`history_active_children`、`history_additional_children`和原账第二个claim，读回两个真实容器及其任务身份。
- 推翻：第二槽导致OOM、交换/IO抖动、业务时效劣化，或同窗有效细筛完成/墙钟不增；立即退最近已核配置。扩槽后的失败/资源剪枝仍入分母，不计新研究成功。

## 五、正结果到入场：本轮可报告与缺口

**本切片没有现场原件，不能报0或“无限”来填队列/时延。** Claude评论的“8份以上”“小时级”是别席陈述/预期，未由本席逐候选复取；root可合并Main当前证据，但必须带来源时刻。代码层能证30秒poll和WAIT_SHADOW分支，不能推出所有前置阶段耗时。

每份正数候选至少记录以下原有事件的时间和版本，不另造审批表：

`positive_result_persisted_at → executable_rule_ready_at → analyses_queued_at → lookahead_pass_at/recursive_pass_at → development_request_ready_at → signed_at → Hub_verified_at → protected_receipt_at → selected_at → next_legal_signal_at → first_order_at/first_fill_at`。

并列报：

- 双费净正唯一候选数；
- 原始可执行策略待齐、两项待排/在跑/PASS/FAIL、待签/待receipt/已合格待空仓或信号数量；
- 正数→两项排队、两项完成→签包、签包→Hub前置齐备的实际p50/最大值；样本少时逐项原数，缺项UNKNOWN；
- “前置齐备”与“实际首单”分开，后者可能自然等策略合法信号，不能拿账户0仓冒充缺陷也不能拿进程活着冒充自治；
- 每个等待写具体故障/解除条件/责任程序/下检，不说笼统“待确认”。

## 六、对别席意见的处置与推翻条件

- 同意开发两项通过即最小live、不加盈利影子期；进一步找到**真实签前影子启动依赖**，具体改法见第一表，不能只改文字。
- 同意tape细筛与实时表达式执行有断点；反对“全仓都没有自动前视/递归”式扩大，旧native H9/多币/configured确有分支；新面板专门补齐即可。
- “S24每份分钟级”“前置无限变小时级”本席不认定为已实测；本轮应从各候选原事件算真实耗时。
- 03:02 Main“0仓/0单、PASS”是现场来源陈述，本席无现场读取，不越权当本人实证。空仓接替原通路若已实证可直接复用，无需等#1064或新影子。
- 任一合格新包可被现有签退役路径立即接替，则不能再把72h当必然首阻；仍要修自动选择的目标行为时仅改该分支。
- 任一新自动串联消费者能提供同候选完整自然回执，则撤回对应“接线未证”，不另建重复工具。
- 方法变更若真费净绩效/自治时延/资源成本不改善或恶化，按预算减配、回退/换法；同版旧失败分母和亏损保留。

## 七、已跑的最小源码反例与归属

命令（纯离线、无钥、无账户、无网络）：

```bash
python docs/research_evidence/20261204_expression_panel/gates/reproduce_wait_branches.py --source-root .
```

实际退出0，原输出在REPRO_OUTPUT.json。测试先验被测文件Git blob，再抽取原函数AST执行；外部依赖仅做显式fixture替身，所以这是源码分支复现，不能冒充安装/生产端到端。

- **影子阻断复现**：原native_signer_profile接受三字段`development_paper_shadow:true`配置；同候选删除该字段即原函数抛`native_ft11_forward_paper_policy`。原_prepare_shadow_signing在provider未就绪时返回None arm，publish_frozen第568–569行将其消费为WAIT_SHADOW。
- **资源双算复现**：全为明确synthetic fixture。VM24GiB、父4GiB、子4GiB，初始准入预算2槽；一个active且VM available11GiB时，原decide返回`RESOURCE_READY`但additional=0。若同刻父working-set1GiB、子working-set390MiB，扣未使用承诺后的参考余额为4.380859375GiB；这只示范已占用RAM又被全额扣一次，**不证明应当准入，更不证明390MiB是通用峰值**。额外恢复余量、实际峰值和业务时效仍需Main实测。

归属：Main修改native_signer_profile/refresh_hub_status开发独立配置及原受保护发布闭包、现场采用与资源HostConfig；GPT本切片只交原件与最小反例。表达式可执行信号及细筛结果消费者由根席既定研究写域施工，与Main已有导出延迟/多规则runtime工作并行，不同域重复写者为0。

本稿冻结于上述旧head的源码证据；后续新head另出差额复核，不倒改本稿的原判断。

