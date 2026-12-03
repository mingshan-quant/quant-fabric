# R57：目标追踪、漏斗首断与最小判别原件

本席是GPT云端研究复核席，不是Mini/Hub现场Main。独立判断先发#949评论7373033686，随后读取Claude7372770812。用户本轮已贴候选目标文本；不冒完全未见稿。工程原件先冻main `58f0998ba4594731c9d840a39555badee8ec766a`，18:12前刷新至`739d5800c535570402d8f4c8f6ed92b3207fce7e`，重读AGENTS并核差额：#1060只改真实成交ID完整性和对应测试，本轮容量切片原文件未变。

## 已交付

- `goal_submission.txt`：本席提交稿，G1/O1/G2和必要防守原句保留。
- **最终推荐只用`goal_recommended.txt`**：Claude主体加实质修正，完整逐处对照在`goal_comparison_root.md`。前置独立子稿`goal_own.txt`保留供核轨迹，不是推荐稿；它仍有后来被实验推翻的影子分摊表述。
- `sprint.md`：四项冲刺，已回#233原审4、审2/10、审5/6/8等原项，含Main/GPT分工、JST期限、逐项验收；队列正文由Main承接，发帖不冒已移到正文队首。
- `hygiene_review.md`：九类清理清单、实际读到的当前tip/PR反例、现场旧数与缺件。没有冒称本席已删两台机器残留。
- `attribution_findings.md`及脚本：同一净仓、同一费用、两种严格守恒分摊排名相反；影子负收益有时改善同资本组合回撤；影子正收益也可能因资本挤占降低组合利润。不是市场盈利验证，不增首次最小额前置。
- `funnel_capacity_probe.py`：冻结原函数证实剩余资源容量被当总并发上限。合成18核例仍有4.4核/38GiB余力，一个已满冻结预算的子任务存在时，原函数拒开可容的第二子任务。未证明它就是16:44现场第二槽空闲的原因。
- `external_mechanism.md`：新增OI增量条件化拥挤解除命题，避开已否决资金费8h/24h及已停双腿。公开取数30个小时OI、10个结算资金费与一份标记/指数快照；只核字段和时钟，没有收益或资格结论。

## 当前漏斗：已验证与未验证分开

|段|直接原件及已核事实|当前缺件／下一步|
|---|---|---|
|出题→粗筛|Main16:44报告24小时去重253445，已超十万阶段下限|不能由一道题数推合格策略数；题源继续扩不同机制/字段/周期/币池，失败分母保留。|
|粗筛→细筛|报告196细筛，槽1 32分42秒、槽2零；现READY同配方已有登记|本席未读节点JSON，缺同窗逐题谱系和资源拒开原件；现源码另有可复现容量计数缺陷，修它不冒现场原因已证。|
|细筛→签包|报告经济资格0；Hub已有3份PREPARED有效开发候选|经济资格0不等于首次最小额资格0。沿原资格与回执，不加14天等候或经济胜出前置。|
|签包→实盘|Main17:57:58报告旧写者3仓、0普通挂单、PASS，5143仍PREPARED|**当前G1已证首断**：新规则到真实Root/Worker/最终订单/费用来源未贯通。#1059只证明选择和旧退出隔离回放，不能冒采用。|
|实盘→加减平|Main2327 SDK隔离分支已可达；原守卫有来源/同币加仓等拒绝原件|要更新真实消费路径，净目标扣现仓与在途；反向确认平仓后下一循环可续开，不等周频。|
|成交→归因|原单费用函数存在；#1060修重复成交ID导致错误净额，现main已合|合入不等于现场；多规则费用、资金费、虚拟交接与原事件关联须由真实消费者读回。|
|归因→出题|原成本/反馈消费者存在，但部分仅配置费用模型，不能冒LIVE归因|保父事件、同资本组合贡献与影子分账；原消费者形成下批调整或NO_CHANGE，再核实际消费，不新造无人调用框架。|

## 真正需要改的三句话

1. 影子净利或会计分摊不能单独决定规则加码/退役；采用真实成本后组合贡献及风险，方法在仓库验证。
2. 最小交易额属于合成后的实际净订单，规则权重不能逐条乘最低金额凑交易或虚增充值需求。
3. 满负荷是可执行有效工作和实际消费者吞吐，不是重跑同题、凑CPU或强造订单。

固定执行器、签名规则数据、同账簿净额、合格规则尽快小额并入均同意。净目标架构可参考[QuantConnect官方执行模型](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/execution/key-concepts)，其处理持仓加未决订单已等于目标的情况；[Freqtrade官方回调](https://www.freqtrade.io/en/stable/strategy-callbacks/)提供持仓增减能力。这支持采用方向，不证明任何本地补丁已落地或在所有条件下全球最优。

## 复跑

在仓库根运行，使用Python标准库；公开原响应已固定，无网络、账户、密钥或下单：

```bash
python docs/research_evidence/20261203_gpt_r57_goal_funnel/attribution_probe.py
python docs/research_evidence/20261203_gpt_r57_goal_funnel/attribution_counterexamples.py
python docs/research_evidence/20261203_gpt_r57_goal_funnel/attribution_strong_probe.py
python docs/research_evidence/20261203_gpt_r57_goal_funnel/funnel_capacity_probe.py
python docs/research_evidence/20261203_gpt_r57_goal_funnel/external_mechanism_probe.py
```

`attribution_probe`的25项分为18项冻结/历史原函数行为和7项数学算例，不是25次真实交易；另12项合成断言和加强反例单报。历史`target_delta_prototype.py`不在冻结main，只作离线原型，来源blob在pins中。源复制用于无网复跑，逐文件验证Git blob和SHA256；不是新生产读者。

## 原件索引与限制

独立冻帖：[7373033686](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7373033686)。
自拟：[7373306444](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7373306444)。
对照及合并：[7373337364](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7373337364)。
队列原项：[7373389453](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7373389453)；互督完整冲刺：[7373390019](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7373390019)。

Main2326/2327/2328/2329和Claude原评论保在`source_comments.json`。节点原账本席未直读；只保Main原帖中的路径、哈希与原观察时点，不拿转述冒节点亲验。没有修改平台/goal，没有删除原账、失败记录或现役策略。没有把试验通过、合入或留言当成装机采用。


## 18:42增量与可移植复跑

PR #1063于12/03 18:35 JST开出，代码提交704abb60只改两处生产文件和一个测试。`funnel_capacity_delivery.md`与`capacity_review_v3.md`分别保施工/非施工范围，源码25项与独立22项通过；RAM仍保守，未声称现场改善。被推翻v1的差额补丁、CPU/RAM原输出和审查保留。

`goal_funnel_probe.py --source-root /path/to/checkout`可复跑当前BY出口真门；`capacity_review_replay.py --source-root /path/to/PR1063/checkout`可复跑22项独立检查。两者校验源身份、合成输入/夹具范围均明示。两份冻结原测试按原字节存为`.py.txt`并在pins注明archive_path，避免当新测试收集；原路径和Git blob仍保留。

Main2330更新18:05滚动粗筛257758、细筛196；18:28原观察器#1060/#1061已实际加载，原写者仍管3仓，3份候选仍PREPARED。18:36互督回证已复跑归因反例并采用三项工程判断，未改明山/goal；原Root/Worker/最后发单仍待贯通。原帖全文在`latest_main_receipts.json`，这些是Main现场原帖，不冒本席直接读节点。
