# 生产流水线

1. 假说与数据：Mini研究工蜂一号以行情、假说和已试集冻结小批；`candidate_generation`。
2. 实验与评价：Mini按冻结评价与成本实验，保留失败和缺数；`cost_verdict`。
3. 发布/Hub执行对账：Mini签名、Main固定发布；Hub验签收件、独立行情、执行风控并对账；`package_signing`、`hub_intake`、`strategy_simulation`、`reconciliation_feedback`。
4. 反馈再决策：Mini持久处置反馈、ACK后决定后继或NO_CHANGE；`reconciliation_feedback`回到`candidate_generation`。

[管理职责](ROLES_SCOREBOARD.md)；Hermes唯一巡查。以下旧键、视图及楼层字段供status_v1解析，不作验收或业务通过证据。

<!-- 解析兼容。
## 生产
| 工位键/展示名 | 负责者 | 输入 | 输出 | 完成标准 | 状态来源 |
|---|---|---|---|---|---|
| `candidate_generation` 假说 | Mini | 行情/已试集 | 冻结任务 | 去重/恢复 | task；一楼1 |
| `cost_verdict` 评价 | Mini | 候选/成本 | 裁决 | 原实验 | run |
| `package_signing` 签名 | Mini | 策略 | 包 | 合同验签 | package |
| `hub_intake` 收件 | Hub | 签名包 | 回执 | 幂等 | receipt；一楼2 |
| `strategy_simulation` 执行 | Hub | 包/闸门 | 订单 | 风控 | run；一楼3；一楼5 |
| `reconciliation_feedback` 反馈 | Hub/Mini | 订单 | 对账后继 | 持久处置 | reconcile；一楼4 |
## 管理
| `intake_feedback` 立项 | Owner/程序 | 目标 | 任务 | 授权 | command |
| `gpt_claude_review` 审查 | Claude | 具体问题 | 结论 | 职责限定 | review |
| `engineering_claim` 集成 | Main | 基线 | 代码 | 独占 | change |
| `release_regression` 发布 | Main | commit | 版本 | 必要测试 | CI |
| `evidence_followup` 采用 | Main | 版本 | 回执 | 实收 | receipt |
| `knowledge_adoption` 复用 | Main | 原证 | 记录 | 后效 | 01/02/03 |
| `next_improvement` 决策 | Mini | 反馈 | 后继 | 冻结假说 | task |
-->
<!-- views 生产 p1:数据与假说:candidate_generation,p2:成本回测:cost_verdict/backtest,p3:验证裁决:cost_verdict/verdict,p4:策略封装:package_signing,p5:中枢验收:hub_intake,p6:执行与风控:strategy_simulation,p7:对账与反馈:reconciliation_feedback -->
<!-- views 管理 m1:需求立项:intake_feedback,m2:施工联调:engineering_claim,m3:独立审计:gpt_claude_review,m4:发布上线:release_regression+evidence_followup,m5:知识沉淀:knowledge_adoption+next_improvement -->
<!-- edges p1>p2,p2>p3,p3>p4,p4>p5,p5>p6:中枢闸门,p6>p7,m1>m2,m2>m3,m3>m4,m4>m5,p3>p1:淘汰,p7>p1:反馈,p7>p6:独立运行 -->
<!-- bridges p*>m1:首断点,m4>p*:受影响复验 -->
<!-- topology mini>hub:签名HTTPS上行,hub>mini:GET游标响应,mini>hub:持久处置后ACK,hub>hermes:机器源,hermes>owner:原任务日报,main~mini:工程,main~hub:工程 -->

## 命名对照

|展示名|机器键|边界|
|---|---|---|
|研究工蜂一号|Mini|研究|
|Hub|hub|执行中枢|
|Main|main|工程集成|
