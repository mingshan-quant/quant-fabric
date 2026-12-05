# 跨席独立复核：反馈换包反例与成本复算器
席位：云端 GPT·expiry_audit；场地：隔离 scratch；2026-12-03 23:57 JST。
本席未参与 cleanup/repro_pending_rotation.py、cost/cost_reprice.py、cost/reprice_counterexamples.py 的施工；本轮只读其源码并在自己的 expiry 目录复跑。未改被审源码、未发帖、未部署。

## 裁决
**允许将下列冻结版本作为研究核证材料纳入 PR。此结论不构成生产 GO、LIVE 整链通过或原三方案盈利结论。**
已发现的两项成本证据口径缺口由原施工者修正，本席按最终字节重新复跑。其余适用范围在下文明确，不增加新的生产放行步骤。

|被审文件|最终 SHA256|
|---|---|
|cleanup/repro_pending_rotation.py|71bfeba09719fa8cbe05cac95bddd2f603d15bec295af31713c6f28fdfee5493|
|cost/cost_reprice.py|8e13bfd15823c1c4e79e7893c2e22c325084ee9639196e07d2005844ad4da49b|
|cost/reprice_counterexamples.py|f1f0c0b6a91a8b6ecc09acea3a5e9964ab11ad0f4afb8f3fa7e16d2b44ba1b20|

## A. pending 反馈与换包

### 已复现
以 frozen main bf49c2d0289faf9b133043571f0c9f0e344c8a52 的真实 SQLite collector、Consumer、Feedback.publish、persist_feedback_snapshot 和 rotation 方法执行一次隔离复跑：
1. 研究反馈库持有实际 BEGIN IMMEDIATE 写锁，旧回合最终投递得到 SQLITE_BUSY / PENDING_RETRY，并保留原 pending。
2. DRYRUN 换包函数仍把旧回合标 STOPPED、转移选择并标 SELECTED；模拟 systemd stop 调用一次。
3. 向后继回合投递后，反馈事件仍为0，旧 pending 字节未变。
4. 显式用旧 record 重放后，事件数从0变3；后续重复投递只记 duplicates=3，未再加事件。

输出中 repaired.result.persisted=0 不表示修复无效：pending 先成功发布，函数紧接着投当前相同snapshot，返回的是后一次 duplicates=3。总事件0→3及pending删除才是本实验修复证据。脚本已写清这一点。

### 源码绑定
脚本在导入前硬校验6个关键原文件 SHA256，接受 --repo-root/--output。我另外用本席从Git独立取得的冻结 tree 校验 cleanup/source 下56份现有原件的 Git blob SHA1，56/56匹配，未通过重新改写原件来凑匹配。本次实跑使用的来源因此可定位到冻结Git。
portable 脚本的启动保护仅覆盖列出的6文件，不能将它描述为“每一项 Python 依赖都已硬绑定”。本次额外56份核同是本轮原件回执，后续若换checkout，应继续用冻结版本或核对应差额。

### TEST与LIVE边界
可直接陈述：**隔离 DRYRUN 已复现 pending 反馈不会阻止该次选择提交，后继路径不自动消费旧包pending。**
可附源码推断：native_test_rotation.py 的最终 persist_feedback_snapshot 调用在 LIVE/DRYRUN 共用部分，返回值未用于拦截随后的选择提交；LIVE若满足它额外的未决单、账户、准入和切换检查，会到达同一风险点。
不可陈述：本实验验证了LIVE整链、生产三条反馈已经丢失、Mini已经ACK，或当前现场仍存在这个pending。脚本对市场/账户/OS准备使用fixture，LIVE专有分支没有运行；实际反馈保留/补发必须依旧回合原件与Mini持久ACK核实。

相关原源码：
- https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/executor/native_test_rotation.py
- https://github.com/aba415319ming/quant-fabric/blob/bf49c2d0289faf9b133043571f0c9f0e344c8a52/executor/read_delivery_v1.py

## B. 成本复算器

### 数值口径已核
MID模式的gross以mid价差计算，每腿另扣一次实际bid/ask半价差；BUY按ask、SELL按bid的金额计2倍手续费。EXECUTED模式价格已含穿价，额外spread扣减为0。两种相同执行路径的净值一致。
不对半价差再次乘2，不把双倍手续费又加一次原手续费，原signed funding只计一次。原反例中的非对称报价进一步证明手续费分母用执行方向价格，而非全部mid。

原施工者最终13项反例独立复跑全部通过；本席另写8项检查也全部通过：
- 缺fee、缺fee notional、负fee输入均不产出完整正数；
- 缺资金费覆盖保持UNKNOWN；
- 任一标的残仓使该候选UNKNOWN，不用闭合现金流冒未实现利润；
- 全集有UNKNOWN时positive_count和best_net保持null，已知正数只记lower_bound；
- 同候选重复funding event ID、重复leg ID拒绝；
- 明显UNKNOWN来源占位拒绝。

原三方案缺件输入重新运行得到：denominator=3，complete=0，unknown=3，positive_count=null，best_net_usdt=null。没有把Main旧摘要收益或合成1/3正结果冒成三方案实测。

### 已纠正的问题
初审版本 cost_reprice.py SHA256 bc8eca82bf8d6b61128d1f09c426a9e3183f5a5b55a704d9a78595ccb5e3a0f3：
1. source='UNKNOWN'仍接受，合成输入可输出1/3正。原施工者现已拒UNKNOWN/MISSING等明显占位，本席复跑为0 complete、3 UNKNOWN、positive_count=null。
2. expected_candidate_count只验证数量，不能验证冻结候选ID全集；旧best_definition却称all_frozen_candidates。原施工者现改为all_provided_candidates，并输出provenance_validation明确三项上游断言：来源真实性、冻结ID集合完整性、资金费覆盖。本席复核该差额。

同数替换ID仍可能改变结果，这是输入计算器的明示边界：它不会自动找回未提供的失败候选。对真实研究比较，应由上游冻结登记提供候选ID集合、完整腿、原资金费与费用来源，不能凭候选数相等就宣布冻结分母齐全。本次PR里的缺件结果未越过这个边界。

### 来源hash与经济边界
cost_reprice CLI把input_sha256与script_sha256写入输出，可复算相同输入和实现；这证明计算绑定，不证明source字符串所指原件已经认证。当前明确标UPSTREAM_CALLER_ATTESTED，没有把来源有效性假装成代码已验。
COMPLETE_COST_ESTIMATE仅是所提供成本组件完整；市场冲击、未成交机会、流动性容量未估计，统一capital_budget也不证明风险可比。输出已保NOT_ESTIMATED、risk_adjusted_comparability=UNKNOWN、qualification=NOT_EVALUATED。这些结果不能用于直接签经济资格或下单。

## 复跑与交付原件

pending复跑：
python cleanup/repro_pending_rotation.py --repo-root cleanup/source --output expiry/cross_pending_rotation_results.json

独立cost检查：
python expiry/cross_cost_checks.py --cost-root cost --output expiry/cross_cost_checks_final_results.json

原三方案：
python cost/cost_reprice.py cost/original_three_schemes_missing.json --output expiry/cross_original_schemes_unknown.json

原13项counterexamples的独立复跑采用同字节副本放在expiry/cross_cost_final，避免重写被审目录中的生成结果。最终脚本hash与被审文件相同。

供PR选用的本席文件：
- expiry/cross_review.md：本裁决。
- expiry/cross_review_pins.json：被审文件和本轮结果hash。
- expiry/cross_pending_rotation_results.json：独立pending复跑。
- expiry/cross_cleanup_source_check.json：56份原件Git blob核同。
- expiry/cross_cost_original_checks_final.json：原13项独立重跑结果。
- expiry/cross_cost_checks.py：本席8项附加检查，可接任意明确cost-root。
- expiry/cross_cost_checks_final_results.json：附加8/8及来源边界反例。
- expiry/cross_original_schemes_unknown.json：原三方案仍UNKNOWN的独立运行。

本轮原13项和附加8项不是21个完全独立机制试验；两者有覆盖重叠，分别记13/13与8/8，不能累计为经济样本或发现数。

